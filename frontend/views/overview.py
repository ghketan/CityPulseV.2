"""Overview view: dataset summaries, served models, citations, leakage audit summary, and limits."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.components import unavailable


def render(traffic: dict | None, crash: dict | None) -> None:
    st.title("CityPulse")
    st.write(
        "Explainable analytics for short-term travel-time forecasting and highway crash severity. "
        "The two parts use **unrelated datasets** (Bangalore city routes vs two Indian national-highway sections)."
    )
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Traffic data")
        if traffic and "data_quality" in traffic:
            q = traffic["data_quality"]
            served_t = traffic.get("served_model", "lightgbm")
            first_ts = str(q.get("first_timestamp", ""))[:10]
            last_ts = str(q.get("last_timestamp", ""))[:10]
            st.write(
                f"{q.get('routes', '?')} Bangalore routes, {first_ts} to {last_ts}. "
                f"Median reading gap {q.get('median_gap_minutes', 60):.0f} min, so forecasts are **1 hour ahead**. "
                f"{q.get('hourly_missing_share', 0):.0%} of hourly slots have no reading. "
                f"Served model (selected by rolling-origin CV): **`{served_t}`**."
            )
        else:
            unavailable("Traffic results", "Run `python -m citypulse.train_traffic`.")
        st.caption(
            "Source: Bangalore Traffic dataset, M. Shantaram (2026), CC BY 4.0. "
            "Values are Google Maps travel-time estimates, not sensor counts."
        )
    with c2:
        st.subheader("Crash data")
        if crash:
            fr_sel = crash.get("fatal_risk", {}).get("selected_binary_model", {}).get("model", "n/a")
            dropped = crash.get("dropped_unknown_section_rows", 0)
            st.write(
                f"{crash['prepare']['rows']} records ({dropped} unknown-section rows excluded from split). "
                f"Training period **{crash['n_train']}** rows; time hold-out **{crash['n_test']}** rows. "
                f"Served Fatal-risk screening model: **`{fr_sel}`** (sigmoid-calibrated)."
            )
        else:
            unavailable(
                "Crash results",
                "Run `python -m citypulse.train_crash path/to/Accdataset_hk_PS_BAEL_Combined.csv`.",
            )
        st.caption(
            "Source: Zenodo 10.5281/zenodo.7773156, CC BY 4.0 "
            "(NHAI and IL&FS Engineering data, two national-highway sections)."
        )

    if crash and "audit" in crash:
        audit = crash["audit"]
        with st.expander("Crash leakage audit summary"):
            st.write(
                f"Used features: **{len(audit['used_as_features'])}** | "
                f"Excluded post-incident/outcome: **{len(audit['excluded_post_incident_or_outcome'])}** | "
                f"Excluded sparse (>99.7% missing): **{len(audit.get('excluded_too_sparse', []))}** | "
                f"Unreviewed columns: **{len(audit['unreviewed_columns_need_owner_decision'])}**."
            )
            audit_rows = (
                [{"Column": c, "Disposition": "Used (pre/report-time)"} for c in audit["used_as_features"]]
                + [{"Column": c, "Disposition": "Excluded (post-incident / outcome)"} for c in audit["excluded_post_incident_or_outcome"]]
                + [{"Column": c, "Disposition": "Excluded (>99.7% missing)"} for c in audit.get("excluded_too_sparse", [])]
            )
            st.dataframe(pd.DataFrame(audit_rows), width="stretch", hide_index=True)

    st.divider()
    st.subheader("Scope & limits")
    st.markdown(
        "- **Historical replay only**: no live feeds, authentication, or operational deployment.\n"
        "- **No cross-dataset linkage**: Bangalore traffic routes and NH-9/NH-2 highway crashes are completely separate datasets.\n"
        "- **SHAP is not causation**: local and global drivers show model reliance, not causal risk factors."
    )
