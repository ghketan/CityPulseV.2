"""Congestion forecast view: Bangalore 13-route historical replay + interactive 1h forecast with local SHAP."""
from __future__ import annotations

import pandas as pd
import streamlit as st
from citypulse import predict

from frontend.components import render_driver_chart, unavailable
from frontend.loaders import parse_durations_input, read_csv_artifact, read_model


def render(traffic: dict | None) -> None:
    st.title("Travel-time forecast, 1 hour ahead (Historical replay)")
    bundle = read_model("traffic_model.joblib")
    routes = read_csv_artifact("routes.csv")
    preds = read_csv_artifact("traffic_test_predictions.csv", parse_dates=("target_time",))
    if not bundle or routes is None or preds is None or traffic is None:
        unavailable("The traffic forecast artifacts", "Run `python -m citypulse.train_traffic`.")
        return

    if not {"route_code", "label_short"}.issubset(routes.columns):
        unavailable("Route metadata (missing required columns)", "Re-run `python -m citypulse.train_traffic`.")
        return

    names = dict(zip(routes["route_code"], routes["label_short"]))
    route_dists = bundle.get("route_distances", {})
    if not route_dists and "median_distance_km" in routes.columns:
        route_dists = dict(zip(routes["route_code"], routes["median_distance_km"]))

    if not bundle.get("routes"):
        unavailable("Traffic model route list", "Re-run `python -m citypulse.train_traffic`.")
        return

    code = st.selectbox("Route (Bangalore)", bundle["routes"], format_func=lambda c: names.get(c, c))
    if code is None:
        st.stop()

    served_name = traffic.get("served_model", bundle.get("model_name", "lightgbm"))
    if "target_time" not in preds.columns or "route_code" not in preds.columns:
        unavailable("Held-out predictions schema", "Re-run `python -m citypulse.train_traffic`.")
        return
    clean_preds = preds.dropna(subset=["target_time"])
    p = clean_preds[clean_preds["route_code"] == code].set_index("target_time").sort_index()
    pred_col = "served" if "served" in p.columns else (served_name if served_name in p.columns else "lightgbm")

    st.subheader(f"Held-out final block: actual vs `{served_name}` forecast")
    if len(p) == 0 or not {"target", pred_col, "persistence"}.issubset(p.columns):
        unavailable(f"Held-out predictions for route {code}", "Re-run `python -m citypulse.train_traffic`.")
    else:
        ctrl1, ctrl2 = st.columns([3, 1])
        days = ctrl1.slider("Days to show", 2, 21, 7)
        show_typ = ctrl2.checkbox("Show typical-by-hour baseline", value=False)
        cols = ["target", pred_col, "persistence"]
        col_labels = ["Actual (min)", f"{served_name} forecast", "Persistence baseline"]
        if show_typ and "typical_by_hour" in p.columns:
            cols.append("typical_by_hour")
            col_labels.append("Typical by hour")
        view = p[p.index >= p.index.max() - pd.Timedelta(days=days)][cols].copy()
        view.columns = col_labels
        if len(view) > 0:
            st.line_chart(view)
        st.caption(f"Historical replay on untouched test-period rows. n = {len(p)} hourly forecasts for this route.")

    st.subheader("Try a forecast (illustrative input)")
    txt = st.text_input("Recent hourly travel times in minutes, oldest first (at least 2)", "28, 30, 33, 35, 36, 34")
    c1, c2 = st.columns(2)
    last = c1.text_input("Time of the last reading (YYYY-MM-DD HH:MM)", "2026-12-01 10:00")
    raw_dist = route_dists.get(code, 10.3)
    default_dist = float(raw_dist) if raw_dist is not None and pd.notna(raw_dist) else 10.3
    default_dist = min(100.0, max(0.5, default_dist))
    dist = c2.number_input(
        "Route distance (km)",
        min_value=0.5,
        max_value=100.0,
        value=default_dist,
        step=0.1,
        key=f"dist_{code}",
    )

    if st.button("Forecast"):
        try:
            durations = parse_durations_input(txt)
            out = predict.forecast_traffic(bundle, code, durations, last, dist)
            m1, m2, m3 = st.columns(3)
            m1.metric("Forecast (1h ahead)", f"{out['predicted_minutes']:.1f} min", help=f"Target time: {out['target_time']}")
            m2.metric("90% empirical interval", f"{out['interval_90pct'][0]:.1f} – {out['interval_90pct'][1]:.1f} min")
            m3.metric("Congestion class", out["congestion_class"], delta=f"Delay index {out['delay_index']:.2f}×")
            if not out.get("has_full_lags", False):
                st.caption(
                    f"Empirical residual interval from validation fold (not a guarantee). "
                    f"Only {out['n_lags_supplied']} hourly values were supplied, so longer-lag features (24h / 168h) are missing."
                )
            else:
                st.caption("Empirical residual interval from validation fold (not a guarantee). Full lag history supplied.")
            st.markdown("**Top per-prediction SHAP drivers**")
            render_driver_chart(out.get("drivers", []), unit_label="minutes")
        except ValueError as e:
            st.error(f"Input rejected: {e}")

    global_shap = traffic.get("shap_global_mean_abs")
    if global_shap:
        with st.expander(f"Global drivers of `{served_name}` (mean |SHAP| in minutes)"):
            st.bar_chart(pd.Series(global_shap).head(10))
            st.caption("SHAP describes what the model uses, not what causes congestion.")
