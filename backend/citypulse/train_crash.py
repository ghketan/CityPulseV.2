"""Crash severity + hotspots. Run: python -m citypulse.train_crash [path/to/Accdataset_hk_PS_BAEL_Combined.csv]"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import joblib
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.dummy import DummyClassifier
from sklearn.metrics import brier_score_loss, confusion_matrix
from sklearn.model_selection import StratifiedKFold, cross_val_predict

from . import crash_data as cd
from . import evaluation as ev
from . import explain
from . import hotspots as hs
from . import severity as sv
from .paths import ARTIFACTS, CRASH_CSV, SEED


def run(csv_path=CRASH_CSV, out_dir=ARTIFACTS, save_model=True) -> dict:
    t0 = time.time()
    out_dir = Path(out_dir)
    out_dir.mkdir(exist_ok=True, parents=True)
    raw = cd.load(csv_path)
    d, prep = cd.prepare(raw)
    audit = cd.audit(raw, d)
    train, test, split_info = sv.time_split(d)
    dropped_unknown_sec = int(((d["date"].notna()) & (d["section"] < 0)).sum())
    mode, test_counts = sv.choose_target_mode(test["severity_code"])
    res = {"prepare": prep, "audit": audit, "time_split": split_info, "target_mode": mode,
           "dropped_unknown_section_rows": dropped_unknown_sec,
           "test_counts_3class": {k: int(v) for k, v in test_counts.items()}, "n_train": len(train), "n_test": len(test)}

    out = {}
    for fset in ("report_time", "context_only"):
        cats, nums = sv.feature_columns(d, fset)
        Xtr, Xte = sv.design(train, cats, nums), sv.design(test, cats, nums)
        ytr, yte = sv.encode_target(train["severity_code"], mode), sv.encode_target(test["severity_code"], mode)
        board = sv.select_model(["logreg", "random_forest", "hist_gbm", "lightgbm", "voting_ensemble"], cats, nums, Xtr, ytr)
        best = board[0]
        model = sv.make_model(best["model"], cats, nums, best["params"]).fit(Xtr, ytr)
        pred = model.predict(Xte)
        base = DummyClassifier(strategy="most_frequent").fit(Xtr, ytr).predict(Xte)
        labels = sorted(ytr.unique())
        f1, f1ci = ev.bootstrap_metric(yte.to_numpy(), pred, lambda a, b, lbls=labels: ev.macro_f1(a, b, labels=lbls))
        fatal_idx = 0 if mode == "3class" else 1
        fatal_true = (yte.to_numpy() == fatal_idx)
        k = int(((pred == fatal_idx) & fatal_true).sum())
        n = int(fatal_true.sum())
        prec_den = int((pred == fatal_idx).sum())
        out[fset] = {
            "features": {"categorical": cats, "numeric": nums},
            "leaderboard_train_repeated_stratified_cv": board[:6],
            "selected": {"model": best["model"], "params": best["params"]},
            "random_cv_macro_f1_on_train": best["cv_macro_f1_mean"],
            "time_holdout": {
                "macro_f1": f1, "macro_f1_ci95_row_bootstrap": f1ci,
                "majority_baseline_macro_f1": ev.macro_f1(yte.to_numpy(), base, labels=labels),
                "fatal_recall": {"k": k, "n": n, "value": (k / n if n else None), "wilson95": ev.wilson_interval(k, n)},
                "fatal_precision": {"k": k, "n": prec_den, "value": (k / prec_den if prec_den else None)},
                "confusion_matrix": confusion_matrix(yte, pred, labels=labels).tolist(), "confusion_labels": [int(x) for x in labels],
            },
        }
        if fset == "report_time":
            served = (cats, nums, best, model, Xtr, ytr, Xte, yte)
    res["models"] = out
    res["notes"] = [
        "Report-time features (nature of accident, vehicle types, vehicle count) are only known after a crash is reported: frame this model as post-crash triage / severity screening, not crash prevention. Causes, casualty counts and accident classification are excluded as outcome/post-incident fields.",
        "Context-only features (location, road, intersection, weather, time, chainage) test pre-crash predictability; low Fatal recall is reported plainly as a negative result.",
        "Time hold-out = latest calendar year of each highway section. Random-CV scores on train are shown only to expose optimism.",
        "Row-bootstrap macro-F1 and Brier intervals ignore dependence between crashes and are lower bounds on uncertainty.",
    ]

    # ---- Fatal-risk model: dedicated binary CV, calibration, threshold, SHAP on served model ----
    cats, nums, _, mode_model, Xtr, _, Xte, _ = served
    yb_tr = (train["severity_code"] == "1").astype(int)
    yb_te = (test["severity_code"] == "1").astype(int).to_numpy()
    fatal_train = int(yb_tr.sum())
    risk = {"fatal_train": fatal_train, "fatal_test": int(yb_te.sum()), "test_fatal_prevalence": float(yb_te.mean()) if len(yb_te) else None}
    if fatal_train >= 10 and yb_te.sum() >= 1:
        bin_board = sv.select_model(["logreg", "random_forest", "hist_gbm", "lightgbm", "voting_ensemble"], cats, nums, Xtr, yb_tr)
        bin_best = bin_board[0]
        cal_est = lambda: CalibratedClassifierCV(sv.make_model(bin_best["model"], cats, nums, bin_best["params"]), method="sigmoid", cv=3)
        yb_tr_arr = np.asarray(yb_tr, dtype=int)
        raw_m = sv.make_model(bin_best["model"], cats, nums, bin_best["params"]).fit(Xtr, yb_tr_arr)
        cal = cal_est().fit(Xtr, yb_tr_arr)
        p_raw, p_cal = raw_m.predict_proba(Xte)[:, 1], cal.predict_proba(Xte)[:, 1]
        p_base = np.full(len(yb_te), yb_tr.mean())
        oof = cross_val_predict(cal_est(), Xtr, yb_tr,
                                cv=StratifiedKFold(n_splits=min(5, fatal_train), shuffle=True, random_state=SEED), method="predict_proba")[:, 1]
        thr = max(np.unique(np.quantile(oof, np.linspace(0.5, 0.99, 50))),
                  key=lambda t: _fbeta(yb_tr.to_numpy(), (oof >= t).astype(int), 2.0))
        pk = (p_cal >= thr)
        brier_cal, brier_cal_ci = ev.bootstrap_metric(yb_te, p_cal, lambda a, b: float(brier_score_loss(a, b)))
        brier_base = float(brier_score_loss(yb_te, p_base))
        brier_diff, brier_diff_ci = ev.bootstrap_metric(
            yb_te, np.column_stack([p_cal, p_base]),
            lambda a, b: float(brier_score_loss(a, b[:, 0]) - brier_score_loss(a, b[:, 1])),
        )
        k_hit = int((pk & (yb_te == 1)).sum())
        n_fatal = int(yb_te.sum())
        n_flag = int(pk.sum())
        prec = (k_hit / n_flag) if n_flag else None
        prev = float(yb_te.mean())
        lift = (prec / prev) if (prec is not None and prev > 0) else None
        shap_bg = Xtr.sample(min(100, len(Xtr)), random_state=SEED)
        shap_global = explain.global_shap_crash(cal, Xte, background=shap_bg)
        shap_stability = explain.shap_fold_stability(cal, Xte, max_rows=150, background=shap_bg, top_k=5)
        risk.update({
            "selected_binary_model": {"model": bin_best["model"], "params": bin_best["params"],
                                      "cv_macro_f1_mean": bin_best["cv_macro_f1_mean"]},
            "brier_uncalibrated": float(brier_score_loss(yb_te, p_raw)),
            "brier_sigmoid_calibrated": brier_cal,
            "brier_sigmoid_calibrated_ci95_row_bootstrap": brier_cal_ci,
            "brier_constant_prevalence_baseline": brier_base,
            "brier_diff_calibrated_minus_baseline": brier_diff,
            "brier_diff_ci95_row_bootstrap": brier_diff_ci,
            "reliability_uncalibrated": sv.reliability(yb_te, p_raw),
            "reliability_calibrated": sv.reliability(yb_te, p_cal),
            "alert_threshold_from_train_oof_f2": float(thr),
            "alert_recall": {"k": k_hit, "n": n_fatal, "value": (k_hit / n_fatal if n_fatal else None), "wilson95": ev.wilson_interval(k_hit, n_fatal)},
            "alert_precision": {"k": k_hit, "n": n_flag, "value": prec, "wilson95": ev.wilson_interval(k_hit, n_flag)},
            "alert_lift_over_random": lift,
            "alert_rate_share_of_test": float(pk.mean()),
            "shap_global_mean_abs_fatal_risk": shap_global,
            "shap_fold_stability": shap_stability,
            "calibration_note": "Sigmoid (Platt) calibration chosen because isotonic overfits small samples. Judge both the paired Brier CI vs constant prevalence and the monotonicity of the reliability quintiles.",
        })
        if save_model:
            class_names = ["Fatal", "Grievous", "Minor/none"] if mode == "3class" else ["Non-Fatal", "Fatal"]
            joblib.dump({
                "fatal_model": cal,
                "mode_model": mode_model,
                "class_names": class_names,
                "cats": cats,
                "nums": nums,
                "mode": mode,
                "threshold": float(thr),
                "categories": {c: sorted(Xtr[c].unique().tolist()) for c in cats},
                "shap_background": shap_bg,
            }, out_dir / "severity_model.joblib")
    else:
        risk["skipped"] = "too few Fatal cases in the training period to calibrate (needs >= 10 train and >= 1 test)"
    res["fatal_risk"] = risk

    # ---- hotspots ----
    hot = {}
    for s, g in d.groupby("section"):
        if s < 0:
            continue
        name = cd.SECTION_NAMES.get(s, str(s))
        tag = "nh9" if s == 0 else "nh2"
        seg = hs.find_segments(g)
        bins_all = hs.find_fixed_bins(g, bin_km=1.0, min_crashes=5)
        bins_sev = bins_all[bins_all["crashes"] >= 10].sort_values(["severe_rate_low95", "crashes"], ascending=False)
        hot[name] = {
            "corridor_summary": hs.corridor_summary(g, bin_km=1.0),
            "segments": seg.head(15).to_dict("records"),
            "n_segments": len(seg),
            "stability": hs.stability(g),
            "fixed_1km_bins": {
                "n_bins_min5_crashes": len(bins_all),
                "top_by_count": bins_all.head(15).to_dict("records"),
                "top_by_severe_low95_min10": bins_sev.head(15).to_dict("records"),
                "severity_permutation_test": hs.severe_bin_permutation_test(g, bin_km=1.0, min_crashes=10, n_perm=1000, seed=SEED),
                "stability_top10": hs.bin_stability(g, bin_km=1.0, top_k=10),
            },
        }
        seg.to_csv(out_dir / f"hotspots_{tag}.csv", index=False)
        bins_all.to_csv(out_dir / f"hotspots_bins_{tag}.csv", index=False)
    res["hotspots"] = hot
    geo = [c for c in d.columns if c.lower() in ("latitude", "lat", "longitude", "lon", "lng")]
    res["coordinates_present_columns"] = geo
    res["runtime_seconds"] = round(time.time() - t0, 1)
    (out_dir / "severity_results.json").write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    return res


def _fbeta(y, p, beta):
    tp = int(((p == 1) & (y == 1)).sum()); fp = int(((p == 1) & (y == 0)).sum()); fn = int(((p == 0) & (y == 1)).sum())
    if tp == 0:
        return 0.0
    pr, rc = tp / (tp + fp), tp / (tp + fn)
    return (1 + beta**2) * pr * rc / (beta**2 * pr + rc)


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else CRASH_CSV
    r = run(path)
    print(json.dumps({"mode": r["target_mode"], "n_train": r["n_train"], "n_test": r["n_test"],
                      "audit_unreviewed": r["audit"]["unreviewed_columns_need_owner_decision"],
                      "time_holdout": {k: v["time_holdout"]["macro_f1"] for k, v in r["models"].items()}}, indent=1))
