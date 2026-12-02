"""Crash severity view: post-crash triage form, calibrated probabilities, local SHAP, and calibration curve."""
from __future__ import annotations

import pandas as pd
import streamlit as st
from citypulse import predict

from frontend.components import (
    render_driver_chart,
    render_reliability_chart,
    unavailable,
)
from frontend.config import CORRIDOR_BOUNDS, DOW_LABELS
from frontend.loaders import read_model


def render(crash: dict | None) -> None:
    st.title("Post-crash triage: Fatal-risk screening score")
    bundle = read_model("severity_model.joblib")
    if not bundle or not crash:
        unavailable(
            "The crash severity model",
            "Run `python -m citypulse.train_crash <csv>` once the crash data file is present.",
        )
        return

    st.info(
        "Post-crash triage / screening research only (not crash prevention): nature of accident and vehicle types "
        "are only known after a crash is reported. Illustrative inputs are not predictions for a real incident."
    )
    section = st.selectbox("Highway section (constrains valid km chainage)", list(CORRIDOR_BOUNDS))
    if section is None:
        st.stop()
    lo_km, hi_km, mid_km = CORRIDOR_BOUNDS[section]

    vals = {}
    cols = st.columns(3)
    for i, c in enumerate(bundle["cats"]):
        vals[c] = cols[i % 3].selectbox(c, bundle["categories"][c])

    num_offset = len(bundle["cats"])
    for i, c in enumerate(bundle["nums"]):
        col = cols[(i + num_offset) % 3]
        if c == "hour":
            vals[c] = col.slider("Hour of crash (0–23)", 0, 23, 14)
        elif c == "month":
            vals[c] = col.slider("Month (1–12)", 1, 12, 6)
        elif c == "dow":
            vals[c] = col.selectbox("Day of week", list(DOW_LABELS), index=2, format_func=lambda k: DOW_LABELS[k])
        elif c == "chainage_km":
            vals[c] = col.number_input(
                f"Chainage km ({lo_km:.0f}–{hi_km:.0f})",
                min_value=lo_km,
                max_value=hi_km,
                value=mid_km,
                step=0.5,
                key=f"chainage_{section}",
            )
        elif c == "Number_of_Vehicles":
            vals[c] = col.number_input("Number of vehicles (1–30)", min_value=1, max_value=30, value=2, step=1)
        else:
            vals[c] = col.number_input(c, value=1.0)

    mode_model_name = crash.get("models", {}).get("report_time", {}).get("selected", {}).get("model", "3-class model")
    if st.button("Score"):
        try:
            r = predict.predict_fatal_risk(bundle, vals)
            m1, m2, m3 = st.columns(3)
            m1.metric("Fatal-risk probability (calibrated)", f"{r['fatal_risk_probability']:.1%}")
            m2.metric("Triage status", "Screening alert" if r["alert"] else "No alert", delta=f"Threshold {r['threshold']:.3f}")
            m3.metric("Corridor", r.get("section") or section)

            prob_cols = st.columns(2)
            with prob_cols[0]:
                st.markdown("**Binary calibrated probabilities (sum = 100%)**")
                st.dataframe(
                    pd.DataFrame([{"Class": k, "Probability": f"{v:.1%}"} for k, v in r["probabilities"].items()]),
                    width="stretch",
                    hide_index=True,
                )
            if r.get("severity_class_probabilities"):
                with prob_cols[1]:
                    st.markdown(f"**3-class severity probabilities (`{mode_model_name}`, sum = 100%)**")
                    st.dataframe(
                        pd.DataFrame([{"Class": k, "Probability": f"{v:.1%}"} for k, v in r["severity_class_probabilities"].items()]),
                        width="stretch",
                        hide_index=True,
                    )
            st.markdown("**Top per-prediction SHAP drivers (Fatal-risk model)**")
            render_driver_chart(r.get("drivers", []), unit_label="log-odds / margin")
        except ValueError as e:
            st.error(f"Input rejected: {e}")

    fr = crash.get("fatal_risk", {})
    if "skipped" in fr:
        st.warning(f"Calibration skipped: {fr['skipped']}")
    elif "brier_sigmoid_calibrated" in fr:
        st.subheader("Calibration and screening performance (held-out year)")
        sel_bin = fr.get("selected_binary_model", {}).get("model", "model")
        b_diff = fr.get("brier_diff_calibrated_minus_baseline")
        b_ci = fr.get("brier_diff_ci95_row_bootstrap")
        ci_txt = f" (diff {b_diff:+.4f}, 95% CI {b_ci[0]:+.4f} to {b_ci[1]:+.4f})" if b_ci is not None else ""
        st.write(
            f"Model: **`{sel_bin}`**. Brier score: sigmoid-calibrated **{fr['brier_sigmoid_calibrated']:.4f}** "
            f"vs constant-prevalence baseline {fr['brier_constant_prevalence_baseline']:.4f}{ci_txt} "
            f"(uncalibrated {fr['brier_uncalibrated']:.4f}; n_test = {crash['n_test']}, Fatal = {fr['fatal_test']})."
        )
        if "alert_precision" in fr and fr.get("alert_lift_over_random") is not None:
            ar, ap = fr["alert_recall"], fr["alert_precision"]
            rec_pct = f"{ar['k'] / ar['n']:.1%}" if ar.get("n") else "n/a"
            prec_pct = f"{ap['value']:.1%}" if ap.get("value") is not None else "n/a"
            st.write(
                f"Screening alert rule (threshold {fr['alert_threshold_from_train_oof_f2']:.4f}): "
                f"recall **{ar['k']}/{ar['n']}** ({rec_pct}), precision **{ap['k']}/{ap['n']}** ({prec_pct}), "
                f"flags {fr['alert_rate_share_of_test']:.1%} of crashes (**{fr['alert_lift_over_random']:.2f}× lift** over random)."
            )
        if "reliability_calibrated" in fr:
            st.caption("Reliability curve (uncalibrated vs sigmoid-calibrated) & calibrated quintiles:")
            rc1, rc2 = st.columns(2)
            with rc1:
                render_reliability_chart(fr["reliability_calibrated"], fr.get("reliability_uncalibrated"))
            with rc2:
                st.dataframe(pd.DataFrame(fr["reliability_calibrated"]), width="stretch", hide_index=True)
        if fr.get("calibration_note"):
            st.caption(fr["calibration_note"])

    if "shap_global_mean_abs_fatal_risk" in fr:
        st.subheader("Global drivers (SHAP on served calibrated model, post-crash features)")
        st.bar_chart(pd.Series(fr["shap_global_mean_abs_fatal_risk"]).head(10))
        st.caption("SHAP describes what the model uses, not what causes fatal crashes.")
    if fr.get("shap_fold_stability"):
        with st.expander("SHAP importance stability across CV folds"):
            st.dataframe(pd.DataFrame(fr["shap_fold_stability"]), width="stretch", hide_index=True)
            st.caption("Shows mean |SHAP|, fold std, rank range, and how many CV folds place each feature in the top 5.")
