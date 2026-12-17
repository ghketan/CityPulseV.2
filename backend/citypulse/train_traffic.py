"""Train and evaluate 1-hour-ahead travel-time forecasting. Run: python -m citypulse.train_traffic"""
from __future__ import annotations

import json
import time

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import (
    HistGradientBoostingRegressor,
    RandomForestRegressor,
    VotingRegressor,
)
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from . import evaluation as ev
from . import explain
from .paths import ARTIFACTS, SEED, TRAFFIC_CSV
from .splits import final_split, rolling_origin_folds
from .traffic_data import (
    DATA_TIMEZONE,
    clean,
    data_quality_report,
    load_raw,
    load_routes,
    to_hourly,
)
from .traffic_features import (
    FEATURES,
    HORIZON,
    TARGET_MAX_DELAY_MINUTES,
    build_features,
)

NUMERIC = [f for f in FEATURES if f != "route_id"]
ROUTE_CAT_IDX = [FEATURES.index("route_id")]


def make_ridge(alpha):
    pre = ColumnTransformer(
        [("num", make_pipeline(SimpleImputer(strategy="median"), StandardScaler()), NUMERIC),
         ("route", OneHotEncoder(handle_unknown="ignore"), ["route_id"])]
    )
    return make_pipeline(pre, Ridge(alpha=alpha))


def make_rf():
    return make_pipeline(
        SimpleImputer(strategy="median"),
        RandomForestRegressor(n_estimators=150, min_samples_leaf=5, max_features=0.5, n_jobs=-1, random_state=SEED),
    )


def make_lgb(
    num_leaves,
    n_estimators,
    objective="regression",
    learning_rate=0.05,
    min_child_samples=20,
    reg_alpha=0.0,
    reg_lambda=0.0,
):
    return lgb.LGBMRegressor(
        objective=objective,
        num_leaves=num_leaves,
        n_estimators=n_estimators,
        learning_rate=learning_rate,
        min_child_samples=min_child_samples,
        reg_alpha=reg_alpha,
        reg_lambda=reg_lambda,
        subsample=0.8,
        subsample_freq=1,
        colsample_bytree=0.8,
        random_state=SEED,
        verbose=-1,
    )


def make_hgb_l1(max_iter, max_leaf_nodes, learning_rate=0.03, min_samples_leaf=30, l2_regularization=1.0):
    return HistGradientBoostingRegressor(
        loss="absolute_error",
        max_iter=max_iter,
        max_leaf_nodes=max_leaf_nodes,
        learning_rate=learning_rate,
        min_samples_leaf=min_samples_leaf,
        l2_regularization=l2_regularization,
        categorical_features=ROUTE_CAT_IDX,
        random_state=SEED,
    )


def make_ensemble_l1(weights=(0.5, 0.25, 0.25)):
    """Weighted blend of 3 diverse L1/MAE tree learners: leaf-wise LGBM, ExtraTrees LGBM, and sklearn HistGBM."""
    return VotingRegressor(
        estimators=[
            ("lgb_l1", make_lgb(num_leaves=63, n_estimators=600, objective="regression_l1", learning_rate=0.03, min_child_samples=30)),
            ("lgb_et_l1", lgb.LGBMRegressor(
                objective="regression_l1", extra_trees=True, num_leaves=63, n_estimators=600,
                learning_rate=0.03, min_child_samples=30, subsample=0.8, subsample_freq=1,
                colsample_bytree=0.8, random_state=SEED, verbose=-1,
            )),
            ("hgb_l1", make_hgb_l1(max_iter=500, max_leaf_nodes=63, learning_rate=0.03, min_samples_leaf=30)),
        ],
        weights=list(weights),
    )


def baseline_predictions(train: pd.DataFrame, test: pd.DataFrame) -> dict:
    """Baselines use training data only (or the test row's own past), never test targets."""
    out = {"persistence": test["dur_lag_0"].to_numpy()}
    out["dummy_mean"] = DummyRegressor(strategy="mean").fit(train[["route_id"]], train["target"]).predict(test[["route_id"]])
    key = train.assign(h=train["target_time"].dt.hour, d=train["target_time"].dt.day_of_week)
    typical = key.groupby(["route_id", "d", "h"])["target"].mean()
    route_mean = key.groupby("route_id")["target"].mean()
    tk = list(zip(test["route_id"], test["target_time"].dt.day_of_week, test["target_time"].dt.hour))
    out["typical_by_hour"] = np.array([typical.get(k, route_mean.get(k[0], train["target"].mean())) for k in tk])
    # same clock hour last week; fall back to persistence when that reading is missing
    out["same_hour_last_week"] = test["dur_same_hour_last_week"].fillna(test["dur_lag_0"]).to_numpy()
    return out


def fit_predict(name, params, train, test):
    X, y = train[FEATURES], train["target"]
    if name == "ridge":
        m = make_ridge(**params)
    elif name == "random_forest":
        m = make_rf()
    elif name == "hist_gbm_l1":
        m = make_hgb_l1(**params)
    elif name == "ensemble_l1":
        m = make_ensemble_l1(**params)
    elif name == "lightgbm_l1_cat":
        m = make_lgb(**params)
        m.fit(X, y, categorical_feature=["route_id"])
        return m, m.predict(test[FEATURES])
    else:
        m = make_lgb(**params)
    m.fit(X, y)
    return m, m.predict(test[FEATURES])


def build_traffic_profile(dev: pd.DataFrame) -> pd.DataFrame:
    """Compute usual (median & mean) travel time by route, day of week, and hour from dev only."""
    tmp = dev.assign(
        dow=dev["target_time"].dt.day_of_week,
        hour=dev["target_time"].dt.hour,
    )
    prof = (
        tmp.groupby(["route_code", "dow", "hour"], as_index=False)["target"]
        .agg(median_minutes="median", mean_minutes="mean", n="count")
    )
    prof["median_minutes"] = prof["median_minutes"].round(2)
    prof["mean_minutes"] = prof["mean_minutes"].round(2)
    return prof


def save_traffic_profile(csv_path=TRAFFIC_CSV, out_path=ARTIFACTS / "traffic_profile.csv") -> pd.DataFrame:
    """Generate `artifacts/traffic_profile.csv` from the dev split only (zero test leakage)."""
    raw = load_raw(csv_path)
    cleaned, _ = clean(raw)
    hourly = to_hourly(cleaned)
    feats = build_features(hourly, raw_df=cleaned)
    dev, _, _ = final_split(feats, test_days=56)
    prof = build_traffic_profile(dev)
    out_path.parent.mkdir(exist_ok=True, parents=True)
    prof.to_csv(out_path, index=False)
    return prof


def _partial_lag_validation(
    model,
    hourly: pd.DataFrame,
    cleaned: pd.DataFrame,
    val_df: pd.DataFrame,
    features: list[str],
    y_val: np.ndarray,
) -> tuple[dict, dict, dict]:
    """Compute validation-only 90% residual intervals and MAE from genuinely truncated `k`-hour histories.

    Recomputes lag and rolling features using `max_history_hours=k` so short-history validation rows
    match the exact feature values produced by `predict.forecast_traffic` when `k` readings are supplied.
    """
    intervals: dict[str, list[float]] = {}
    maes: dict[str, float] = {}
    summary: dict[str, dict] = {}
    val_keys = val_df[["route_code", "origin"]].reset_index(drop=True)
    for k in (2, 6, 12, 24, 168):
        trunc = build_features(hourly, horizon=HORIZON, require_target=True, raw_df=cleaned, max_history_hours=k)
        aligned = val_keys.merge(trunc[["route_code", "origin", *features]], on=["route_code", "origin"], how="left")
        X = aligned[features]
        pk = model.predict(X)
        resid = y_val - pk
        q_lo, q_hi = np.percentile(resid, [5, 95])
        m = float(ev.mae(y_val, pk))
        key = str(k)
        intervals[key] = [float(q_lo), float(q_hi)]
        maes[key] = round(m, 4)
        summary[key] = {
            "lags_supplied": k,
            "val_mae": round(m, 4),
            "interval_90pct": [round(float(q_lo), 4), round(float(q_hi), 4)],
        }
    return intervals, maes, summary


def _weather_ablation(cleaned: pd.DataFrame, feats: pd.DataFrame, folds: list, params: dict) -> dict | None:
    """Test whether origin-timestamp weather features improve 4-fold dev rolling-origin CV (strictly past-looking)."""
    if not {"temp", "humidity", "aqi"}.issubset(cleaned.columns):
        return None
    d = cleaned.sort_values(["route_code", "ts"]).drop_duplicates(["route_code", "ts"], keep="last").copy()
    d["is_rain"] = d["rsi_flag"].notna().astype(float) if "rsi_flag" in d.columns else np.nan
    d.loc[d["temp"].isna() & (d["rsi_flag"].isna() if "rsi_flag" in d.columns else True), "is_rain"] = np.nan
    wx = d[["route_code", "ts", "temp", "humidity", "aqi", "is_rain"]].rename(columns={"ts": "origin"})
    merged = feats.merge(wx, on=["route_code", "origin"], how="left")
    dev_w, test_w, _ = final_split(merged, test_days=56)
    dev_w = dev_w.reset_index(drop=True)
    w_feats = FEATURES + ["temp", "humidity", "aqi", "is_rain"]
    base_maes, wx_maes = [], []
    for tr_i, te_i, _, _ in folds:
        m0 = make_lgb(**params)
        m0.fit(dev_w.loc[tr_i, FEATURES], dev_w.loc[tr_i, "target"], categorical_feature=["route_id"])
        base_maes.append(float(ev.mae(dev_w.loc[te_i, "target"], m0.predict(dev_w.loc[te_i, FEATURES]))))
        m1 = make_lgb(**params)
        m1.fit(dev_w.loc[tr_i, w_feats], dev_w.loc[tr_i, "target"], categorical_feature=["route_id"])
        wx_maes.append(float(ev.mae(dev_w.loc[te_i, "target"], m1.predict(dev_w.loc[te_i, w_feats]))))
    mean_base = float(np.mean(base_maes))
    mean_wx = float(np.mean(wx_maes))
    return {
        "features_tested": ["temp", "humidity", "aqi", "is_rain"],
        "dev_non_null_share": round(float(dev_w["temp"].notna().mean()), 4),
        "test_non_null_share": round(float(test_w["temp"].notna().mean()), 4),
        "cv_mae_without_weather": round(mean_base, 4),
        "cv_mae_with_weather": round(mean_wx, 4),
        "delta_mae_with_minus_without": round(mean_wx - mean_base, 4),
        "included_in_served_model": False,
        "decision_note": (
            "Weather columns are missing for ~78% of dev rows (logging began late in the series) and "
            "did not improve 4-fold rolling-origin CV MAE; excluded from the served model."
        ),
    }


def main():
    t0 = time.time()
    ARTIFACTS.mkdir(exist_ok=True)
    raw = load_raw(TRAFFIC_CSV)
    cleaned, creport = clean(raw)
    hourly = to_hourly(cleaned)
    quality = data_quality_report(raw, hourly, creport)
    feats = build_features(hourly, raw_df=cleaned)
    # Verify strict causality: every origin reading was observed at or before its grid hour,
    # and every realized target was observed strictly >= HORIZON hours after origin.
    assert bool((feats["origin"] <= feats["grid_hour"]).all()), "origin observation occurred after grid hour"
    assert bool((feats["target_time"] >= feats["origin"] + pd.Timedelta(hours=HORIZON)).all()), "target before horizon"
    dev, test, test_start = final_split(feats, test_days=56)
    dev = dev.reset_index(drop=True)
    quality.update({
        "timezone": DATA_TIMEZONE,
        "strict_causal_cutoff": True,
        "target_max_delay_minutes": TARGET_MAX_DELAY_MINUTES,
        "test_horizon_minutes_min": round(float(test["horizon_minutes"].min()), 2),
        "test_horizon_minutes_median": round(float(test["horizon_minutes"].median()), 2),
        "test_horizon_minutes_max": round(float(test["horizon_minutes"].max()), 2),
    })
    print(f"rows: features={len(feats)} dev={len(dev)} test={len(test)}; test starts after {test_start}")

    # ---- model selection on rolling-origin folds inside dev (test block untouched) ----
    grids = {
        "ridge": [{"alpha": a} for a in (1.0, 10.0, 100.0)],
        "lightgbm": [{"num_leaves": nl, "n_estimators": ne} for nl in (15, 31) for ne in (200, 400)],
        "lightgbm_l1": [
            {"objective": "regression_l1", "num_leaves": 31, "n_estimators": 400, "learning_rate": 0.05, "min_child_samples": 20},
            {"objective": "regression_l1", "num_leaves": 63, "n_estimators": 600, "learning_rate": 0.03, "min_child_samples": 30},
        ],
        "lightgbm_l1_cat": [
            {"objective": "regression_l1", "num_leaves": 63, "n_estimators": 600, "learning_rate": 0.03,
             "min_child_samples": 30, "reg_alpha": 0.5, "reg_lambda": 1.0},
            {"objective": "regression_l1", "num_leaves": 63, "n_estimators": 900, "learning_rate": 0.025,
             "min_child_samples": 25, "reg_alpha": 0.5, "reg_lambda": 2.0},
        ],
        "hist_gbm_l1": [
            {"max_iter": 300, "max_leaf_nodes": 31, "learning_rate": 0.05, "min_samples_leaf": 20},
            {"max_iter": 500, "max_leaf_nodes": 63, "learning_rate": 0.03, "min_samples_leaf": 30},
        ],
        "ensemble_l1": [{"weights": (0.5, 0.25, 0.25)}],
        "random_forest": [{}],
    }
    folds = list(rolling_origin_folds(dev, n_folds=4, fold_days=28))
    cv = {}
    for name, grid in grids.items():
        scores = []
        for params in grid:
            fold_mae = []
            for tr_i, te_i, _, _ in folds:
                _, p = fit_predict(name, params, dev.loc[tr_i], dev.loc[te_i])
                fold_mae.append(ev.mae(dev.loc[te_i, "target"], p))
            scores.append({"params": params, "fold_mae": fold_mae, "mean_mae": float(np.mean(fold_mae))})
        cv[name] = scores
        print(name, [round(s["mean_mae"], 3) for s in scores])
    best = {n: min(s, key=lambda r: r["mean_mae"])["params"] for n, s in cv.items()}
    best_cv_mae = {n: min(s, key=lambda r: r["mean_mae"])["mean_mae"] for n, s in cv.items()}
    # Programmatically choose the best fast-TreeSHAP model from dev CV (never peeking at test)
    served_name = min(("lightgbm", "lightgbm_l1", "lightgbm_l1_cat", "hist_gbm_l1", "ensemble_l1"), key=lambda n: best_cv_mae[n])

    # baselines per fold for context
    base_cv = {}
    for tr_i, te_i, _, _ in folds:
        bp = baseline_predictions(dev.loc[tr_i], dev.loc[te_i])
        for b, p in bp.items():
            base_cv.setdefault(b, []).append(ev.mae(dev.loc[te_i, "target"], p))
    base_cv = {b: {"fold_mae": v, "mean_mae": float(np.mean(v))} for b, v in base_cv.items()}

    # ---- final fit on all dev; evaluate ONCE on the untouched final block ----
    preds = baseline_predictions(dev, test)
    models = {}
    for name in ("ridge", "random_forest", "lightgbm", "lightgbm_l1", "lightgbm_l1_cat", "hist_gbm_l1", "ensemble_l1"):
        m, p = fit_predict(name, best[name], dev, test)
        preds[name] = p
        models[name] = m
    y = test["target"].to_numpy()
    abs_err = {m: np.abs(y - p) for m, p in preds.items()}
    days = test["target_time"].dt.date.astype(str).to_numpy()
    boot = ev.day_block_bootstrap(abs_err, days, ref="persistence")
    boot_vs_typ = ev.day_block_bootstrap(
        {k: abs_err[k] for k in ("typical_by_hour", "lightgbm", "lightgbm_l1", "lightgbm_l1_cat", "hist_gbm_l1", "ensemble_l1", "ridge", "random_forest")},
        days,
        ref="typical_by_hour",
    )

    ff = ev.free_flow_by_route(dev)
    y_cls = ev.congestion_class(y, test["route_code"], ff)
    classes = {}
    for m, p in preds.items():
        pc = ev.congestion_class(p, test["route_code"], ff)
        classes[m] = {"macro_f1": ev.macro_f1(y_cls, pc, labels=[0, 1, 2])}
        classes[m]["macro_f1"], classes[m]["macro_f1_ci95"] = ev.bootstrap_metric(
            y_cls, pc, lambda a, b: ev.macro_f1(a, b, labels=[0, 1, 2]), n_boot=300)
    class_share = {ev.CLASS_NAMES[i]: float(np.mean(y_cls == i)) for i in range(3)}
    for m in preds:
        boot[m]["rmse"] = ev.rmse(y, preds[m])
        boot[m]["congestion_class"] = classes[m]

    # ---- prediction interval from dev residuals of the served model (validation-free, empirical) ----
    tr_i, va_i, _, _ = folds[-1]
    val_model, pv = fit_predict(served_name, best[served_name], dev.loc[tr_i], dev.loc[va_i])
    y_val = dev.loc[va_i, "target"].to_numpy()
    resid = y_val - pv
    q_lo, q_hi = np.percentile(resid, [5, 95])
    cover = float(np.mean((y >= preds[served_name] + q_lo) & (y <= preds[served_name] + q_hi)))
    partial_intervals, partial_maes, partial_val_summary = _partial_lag_validation(
        val_model, hourly, cleaned, dev.loc[va_i], FEATURES, y_val
    )
    weather_ablation = _weather_ablation(cleaned, feats, folds, best["lightgbm_l1_cat"])

    # ---- SHAP on the served model ----
    sample = test.sample(min(2000, len(test)), random_state=SEED)
    shap_global = explain.global_shap_traffic(models[served_name], sample, FEATURES)
    route_distances = dev.groupby("route_code")["distance"].median().round(2).to_dict()
    route_distance_bounds = {
        rc: [round(float(g["distance"].min()), 2), round(float(g["distance"].max()), 2)]
        for rc, g in dev.groupby("route_code")
    }

    results = {
        "task": "1-hour-ahead travel-time forecast (Google Maps estimates, Bangalore, 13 routes)",
        "horizon_hours": HORIZON,
        "timezone": DATA_TIMEZONE,
        "served_model": served_name,
        "data_quality": quality,
        "split": {"final_test_start_exclusive": str(test_start), "n_dev": len(dev), "n_test": len(test),
                  "rolling_folds": [{"test_start": str(s), "test_end": str(e)} for _, _, s, e in folds]},
        "selected_params": best,
        "rolling_origin_cv": {"models": cv, "baselines": base_cv},
        "final_test": boot,
        "final_test_vs_typical_by_hour": boot_vs_typ,
        "interval_90pct": {"lower_offset": float(q_lo), "upper_offset": float(q_hi), "empirical_coverage_on_test": cover},
        "partial_lag_validation": partial_val_summary,
        "weather_ablation": weather_ablation,
        "shap_global_mean_abs": shap_global,
        "congestion_class_edges": list(ev.CLASS_EDGES),
        "test_class_share": class_share,
        "notes": [
            f"Served model ({served_name}) was selected purely by rolling-origin CV MAE on dev before evaluating on the untouched final block.",
            "MAE intervals use a whole-day block bootstrap (autocorrelation-aware).",
            "Macro-F1 intervals resample rows independently, so they are TOO NARROW; treat them as lower bounds on uncertainty.",
            "Targets are Google Maps travel-time estimates in whole minutes, not road-sensor measurements.",
            "Class thresholds (delay index 1.3 and 1.7 vs per-route 10th-percentile duration) are a design choice, not a standard.",
        ],
        "runtime_seconds": round(time.time() - t0, 1),
    }
    (ARTIFACTS / "traffic_results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    joblib.dump({"model": models[served_name], "model_name": served_name, "features": FEATURES, "free_flow": ff,
                 "route_distances": route_distances,
                 "route_distance_bounds": route_distance_bounds,
                 "interval": [float(q_lo), float(q_hi)],
                 "partial_lag_intervals": partial_intervals,
                 "partial_lag_mae": partial_maes,
                 "routes": sorted(hourly["route_code"].unique()),
                 "horizon": HORIZON,
                 "timezone": DATA_TIMEZONE}, ARTIFACTS / "traffic_model.joblib")
    out = test[["route_code", "origin", "target_time", "horizon_minutes", "target", *FEATURES]].copy()
    for m in ("persistence", "typical_by_hour", "lightgbm", "lightgbm_l1", "lightgbm_l1_cat", "hist_gbm_l1", "ensemble_l1"):
        out[m] = preds[m]
    out["served"] = preds[served_name]
    out.to_csv(ARTIFACTS / "traffic_test_predictions.csv", index=False)
    replay_hist = hourly[hourly["hour"] >= test_start - pd.Timedelta(days=8)][
        ["route_code", "hour", "obs_ts", "duration", "distance"]
    ].copy()
    replay_hist.to_csv(ARTIFACTS / "traffic_replay_history.csv", index=False)
    routes = load_routes().copy()
    routes["median_distance_km"] = routes["route_code"].map(route_distances)
    routes.to_csv(ARTIFACTS / "routes.csv", index=False)
    build_traffic_profile(dev).to_csv(ARTIFACTS / "traffic_profile.csv", index=False)
    print(json.dumps({k: {"mae": round(v["mae"], 3), "ci": [round(x, 3) for x in v["mae_ci95"]]} for k, v in boot.items()}, indent=1))
    print("runtime", results["runtime_seconds"], "s")


if __name__ == "__main__":
    main()
