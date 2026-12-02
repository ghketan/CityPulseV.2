"""Model evaluation view: traffic baselines vs models + rolling CV, crash hold-out + confusion matrices + calibration."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.components import (
    render_confusion_matrix,
    render_reliability_chart,
    unavailable,
)


def render(traffic: dict | None, crash: dict | None) -> None:
    st.title("Model evaluation")
    if traffic:
        served_t = traffic.get("served_model", "lightgbm")
        n_test_t = traffic.get("split", {}).get("n_test", "?")
        st.subheader(f"Traffic: final untouched 8-week block (n = {n_test_t}, served = `{served_t}`)")
        vs_typ = traffic.get("final_test_vs_typical_by_hour", {})
        rows = []
        for m, v in traffic["final_test"].items():
            d_pers = v.get("mae_diff_vs_ref")
            ci_pers = v.get("mae_diff_ci95")
            tv = vs_typ.get(m, {})
            d_typ = tv.get("mae_diff_vs_ref")
            ci_typ = tv.get("mae_diff_ci95")
            rows.append({
                "Model": f"{m} (served)" if m == served_t else m,
                "MAE (min)": round(v["mae"], 3),
                "MAE 95% CI": f"{v['mae_ci95'][0]:.2f} to {v['mae_ci95'][1]:.2f}",
                "vs Persistence (95% CI)": f"{d_pers:+.2f} ({ci_pers[0]:+.2f} to {ci_pers[1]:+.2f})" if d_pers is not None and ci_pers else "ref",
                "vs Typical/hr (95% CI)": f"{d_typ:+.2f} ({ci_typ[0]:+.2f} to {ci_typ[1]:+.2f})" if d_typ is not None and ci_typ else ("ref" if m == "typical_by_hour" else "—"),
                "RMSE (min)": round(v.get("rmse", float("nan")), 3),
                "Macro-F1 (3 classes)": round(v["congestion_class"]["macro_f1"], 3),
            })
        st.dataframe(pd.DataFrame(rows).sort_values("MAE (min)"), width="stretch", hide_index=True)

        cv_block = traffic.get("rolling_origin_cv")
        if cv_block:
            with st.expander("Rolling-origin CV on dev (4 × 28-day folds used for model selection)"):
                cv_rows = []
                for name, configs in cv_block.get("models", {}).items():
                    if not configs:
                        continue
                    best_cfg = min(configs, key=lambda r: r["mean_mae"])
                    cv_rows.append({
                        "Model": name,
                        "Type": "ML model",
                        "Mean CV MAE (min)": round(best_cfg["mean_mae"], 3),
                        "Fold MAEs": ", ".join(f"{x:.2f}" for x in best_cfg["fold_mae"]),
                    })
                for name, bval in cv_block.get("baselines", {}).items():
                    cv_rows.append({
                        "Model": name,
                        "Type": "Baseline",
                        "Mean CV MAE (min)": round(bval["mean_mae"], 3),
                        "Fold MAEs": ", ".join(f"{x:.2f}" for x in bval["fold_mae"]),
                    })
                st.dataframe(pd.DataFrame(cv_rows).sort_values("Mean CV MAE (min)"), width="stretch", hide_index=True)

        for n in traffic.get("notes", []):
            st.caption("• " + n)
    else:
        unavailable("Traffic evaluation", "Run `python -m citypulse.train_traffic`.")

    st.divider()
    if crash:
        st.subheader(f"Crash severity: time hold-out (n_train = {crash['n_train']}, n_test = {crash['n_test']})")
        st.write(f"Target mode chosen by the pre-agreed rule: **{crash['target_mode']}**")
        eval_rows = []
        for fs, v in crash["models"].items():
            th = v["time_holdout"]
            fr_rec = th["fatal_recall"]
            fr_pre = th["fatal_precision"]
            f1_ci = th.get("macro_f1_ci95_row_bootstrap")
            w95 = fr_rec.get("wilson95")
            w95_txt = f" ({w95[0]:.2f}–{w95[1]:.2f})" if w95 and len(w95) == 2 else ""
            eval_rows.append({
                "Feature set": "Report-time (post-crash triage)" if fs == "report_time" else "Context-only (pre-crash negative result)",
                "Selected model": v["selected"]["model"],
                "Train CV macro-F1": round(v["random_cv_macro_f1_on_train"], 3),
                "Hold-out macro-F1": round(th["macro_f1"], 3),
                "Macro-F1 95% CI": f"{f1_ci[0]:.3f} to {f1_ci[1]:.3f}" if f1_ci else "n/a",
                "Majority baseline": round(th["majority_baseline_macro_f1"], 3),
                "Fatal recall (Wilson 95%)": f"{fr_rec['k']}/{fr_rec['n']}{w95_txt}",
                "Fatal precision": f"{fr_pre['k']}/{fr_pre['n']} ({fr_pre['value']:.1%})" if fr_pre.get("value") is not None else "n/a",
            })
        st.dataframe(pd.DataFrame(eval_rows), width="stretch", hide_index=True)

        cm_labels = ["Fatal", "Grievous", "Minor/none"] if crash["target_mode"] == "3class" else ["Non-Fatal", "Fatal"]
        cm_cols = st.columns(max(1, len(crash["models"])))
        for idx, (fs, v) in enumerate(crash["models"].items()):
            th = v["time_holdout"]
            title = f"{'Report-time' if fs == 'report_time' else 'Context-only'} confusion matrix (`{v['selected']['model']}`)"
            with cm_cols[idx % 2]:
                render_confusion_matrix(th.get("confusion_matrix", []), cm_labels, title)

        with st.expander("Crash repeated stratified CV leaderboards (train period only)"):
            for fs, v in crash["models"].items():
                lb = v.get("leaderboard_train_repeated_stratified_cv")
                if lb:
                    st.markdown(f"**{'Report-time' if fs == 'report_time' else 'Context-only'}**")
                    lb_rows = [
                        {
                            "Model": r["model"],
                            "CV macro-F1": round(r["cv_macro_f1_mean"], 4),
                            "CV std": round(r["cv_macro_f1_std"], 4),
                            "Params": str(r["params"]),
                        }
                        for r in lb
                    ]
                    st.dataframe(pd.DataFrame(lb_rows), width="stretch", hide_index=True)

        fr = crash.get("fatal_risk", {})
        if "reliability_calibrated" in fr:
            st.subheader("Fatal-risk probability calibration (before vs after, held-out year)")
            sel_bin = fr.get("selected_binary_model", {}).get("model", "model")
            st.write(
                f"Model: **`{sel_bin}`** | Uncalibrated Brier **{fr['brier_uncalibrated']:.4f}** → "
                f"Sigmoid-calibrated **{fr['brier_sigmoid_calibrated']:.4f}** "
                f"(constant-prevalence baseline **{fr['brier_constant_prevalence_baseline']:.4f}**)."
            )
            render_reliability_chart(fr["reliability_calibrated"], fr.get("reliability_uncalibrated"))
            if fr.get("calibration_note"):
                st.caption(fr["calibration_note"])
        for note in crash.get("notes", []):
            st.caption("• " + note)
    else:
        unavailable("Crash evaluation", "Run `python -m citypulse.train_crash <csv>`.")
