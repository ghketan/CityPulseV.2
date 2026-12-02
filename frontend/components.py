"""Reusable UI notices and Altair visualizations shared across CityPulse views."""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st


def unavailable(what: str, how: str) -> None:
    st.warning(f"{what} is not available. {how}")


def render_driver_chart(drivers: list[dict], unit_label: str) -> None:
    """Render per-prediction SHAP drivers as a diverging Altair bar chart + PyArrow-safe table."""
    if not drivers:
        return
    df = pd.DataFrame(drivers)
    df["value"] = df["value"].map(lambda v: "missing" if v is None or pd.isna(v) else str(v))
    chart = (
        alt.Chart(df)
        .mark_bar()
        .encode(
            x=alt.X("shap_impact:Q", title=f"SHAP impact ({unit_label})"),
            y=alt.Y("feature:N", sort=alt.SortField(field="shap_impact", order="descending"), title="Feature"),
            color=alt.condition(alt.datum.shap_impact >= 0, alt.value("#d62728"), alt.value("#1f77b4")),
            tooltip=["feature:N", "value:N", alt.Tooltip("shap_impact:Q", format="+.4f"), "direction:N"],
        )
        .properties(height=180)
    )
    st.altair_chart(chart, width="stretch")
    st.dataframe(df[["feature", "value", "shap_impact", "direction"]], width="stretch", hide_index=True)
    st.caption("Local SHAP drivers explain what the model relied on for this specific input, not causal effects.")


def render_reliability_chart(cal_rows: list[dict], uncal_rows: list[dict] | None = None) -> None:
    """Render before-vs-after calibration reliability curve with y=x reference diagonal."""
    if not cal_rows and not uncal_rows:
        return
    frames = []
    if uncal_rows:
        u = pd.DataFrame(uncal_rows).assign(series="Uncalibrated")
        frames.append(u)
    if cal_rows:
        c = pd.DataFrame(cal_rows).assign(series="Sigmoid-calibrated")
        frames.append(c)
    df = pd.concat(frames, ignore_index=True)
    max_v = max(float(df["mean_predicted"].max()), float(df["observed_rate"].max()), 0.25)
    diag = pd.DataFrame({"x": [0.0, max_v], "y": [0.0, max_v]})
    ref_line = (
        alt.Chart(diag)
        .mark_line(strokeDash=[4, 4], color="gray")
        .encode(
            x=alt.X("x:Q", title="Mean predicted probability"),
            y=alt.Y("y:Q", title="Observed Fatal rate"),
        )
    )
    pts = (
        alt.Chart(df)
        .mark_line(point=True)
        .encode(
            x="mean_predicted:Q",
            y="observed_rate:Q",
            color=alt.Color(
                "series:N",
                title="Curve",
                scale=alt.Scale(
                    domain=["Sigmoid-calibrated", "Uncalibrated"],
                    range=["#1f77b4", "#ff7f0e"],
                ),
            ),
            strokeDash=alt.StrokeDash(
                "series:N",
                scale=alt.Scale(
                    domain=["Sigmoid-calibrated", "Uncalibrated"],
                    range=[[1, 0], [5, 3]],
                ),
                legend=None,
            ),
            tooltip=[
                alt.Tooltip("series:N", title="Curve"),
                alt.Tooltip("mean_predicted:Q", title="Mean predicted", format=".1%"),
                alt.Tooltip("observed_rate:Q", title="Observed rate", format=".1%"),
                alt.Tooltip("n:Q", title="Crashes in bin"),
            ],
        )
    )
    st.altair_chart((ref_line + pts).properties(height=270), width="stretch")


REQUIRED_STRIP_COLS = {"start_km", "end_km", "crashes", "severe", "severe_rate", "severe_rate_low95"}


def render_corridor_strip_chart(bins_df: pd.DataFrame) -> None:
    """Render 1-D km-chainage strip/bar chart of crash counts colored by severe share."""
    if bins_df is None or len(bins_df) == 0 or not REQUIRED_STRIP_COLS.issubset(bins_df.columns):
        return
    strip = (
        alt.Chart(bins_df)
        .mark_bar(size=6)
        .encode(
            x=alt.X("start_km:Q", title="Chainage (km)", scale=alt.Scale(zero=False)),
            y=alt.Y("crashes:Q", title="Crashes per 1-km bin"),
            color=alt.Color("severe_rate:Q", title="Severe share", scale=alt.Scale(scheme="yelloworangered")),
            tooltip=[
                alt.Tooltip("start_km:Q", title="Start km"),
                alt.Tooltip("end_km:Q", title="End km"),
                alt.Tooltip("crashes:Q", title="Crashes"),
                alt.Tooltip("severe:Q", title="Severe (Fatal+Grievous)"),
                alt.Tooltip("severe_rate:Q", title="Severe share", format=".1%"),
                alt.Tooltip("severe_rate_low95:Q", title="Wilson low 95%", format=".1%"),
            ],
        )
        .properties(height=240)
    )
    st.altair_chart(strip, width="stretch")
    st.caption("No latitude/longitude coordinates exist in the Zenodo CSV; hotspots are localized along 1-D km chainage.")


def render_confusion_matrix(cm: list[list[int]], labels: list[str], title: str) -> None:
    if not cm or len(cm) != len(labels):
        return
    st.markdown(f"**{title}**")
    cm_df = pd.DataFrame(
        cm,
        index=[f"Actual {l}" for l in labels],
        columns=[f"Pred {l}" for l in labels],
    )
    st.dataframe(cm_df, width="stretch")
