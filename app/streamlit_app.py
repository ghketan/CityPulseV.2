"""CityPulse dashboard. Run: streamlit run app/streamlit_app.py

Shows only saved artifacts and real data files. Missing or unreadable artifacts show an explicit unavailable state.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import altair as alt
import joblib
import pandas as pd
import streamlit as st

from citypulse import predict
from citypulse.paths import ARTIFACTS

st.set_page_config(page_title="CityPulse", layout="wide")

DOW_LABELS = {0: "Monday (0)", 1: "Tuesday (1)", 2: "Wednesday (2)", 3: "Thursday (3)",
              4: "Friday (4)", 5: "Saturday (5)", 6: "Sunday (6)"}
CORRIDOR_BOUNDS = {
    "NH-9 Pune-Solapur": (140.0, 260.0, 195.0),
    "NH-2 Barwa-Adda-Panagarh": (390.0, 530.0, 455.0),
}
SECTION_CSV_TAG = {
    "NH-9 Pune-Solapur": "nh9",
    "NH-2 Barwa-Adda-Panagarh": "nh2",
}


@st.cache_data
def read_json(name: str):
    p = ARTIFACTS / name
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


@st.cache_data
def read_csv_artifact(name: str, parse_dates: tuple[str, ...] | None = None):
    p = ARTIFACTS / name
    if not p.exists():
        return None
    try:
        return pd.read_csv(p, parse_dates=list(parse_dates) if parse_dates else None)
    except Exception:
        return None


@st.cache_resource
def read_model(name: str):
    p = ARTIFACTS / name
    if not p.exists():
        return None
    try:
        return joblib.load(p)
    except Exception:
        return None


def unavailable(what: str, how: str):
    st.warning(f"{what} is not available. {how}")


def parse_durations_input(txt: str) -> list[float]:
    if not txt or not txt.strip():
        raise ValueError("enter at least 2 comma-separated travel times in minutes")
    raw_tokens = [tok.strip() for tok in txt.split(",")]
    # Allow a harmless trailing comma, but reject empty middle tokens like "28, , 30"
    if raw_tokens and raw_tokens[-1] == "":
        raw_tokens = raw_tokens[:-1]
    if any(tok == "" for tok in raw_tokens):
        raise ValueError("remove empty entries between commas")
    try:
        return [float(tok) for tok in raw_tokens]
    except ValueError:
        raise ValueError("durations must be comma-separated numbers (minutes)")


def render_driver_chart(drivers: list[dict], unit_label: str):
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


def render_reliability_chart(rel_rows: list[dict]):
    if not rel_rows:
        return
    df = pd.DataFrame(rel_rows)
    max_v = max(float(df["mean_predicted"].max()), float(df["observed_rate"].max()), 0.25)
    diag = pd.DataFrame({"x": [0.0, max_v], "y": [0.0, max_v]})
    ref_line = (
        alt.Chart(diag)
        .mark_line(strokeDash=[4, 4], color="gray")
        .encode(x=alt.X("x:Q", title="Mean predicted probability"), y=alt.Y("y:Q", title="Observed Fatal rate"))
    )
    pts = (
        alt.Chart(df)
        .mark_line(point=True, color="#1f77b4")
        .encode(
            x="mean_predicted:Q",
            y="observed_rate:Q",
            tooltip=[
                alt.Tooltip("mean_predicted:Q", title="Mean predicted", format=".1%"),
                alt.Tooltip("observed_rate:Q", title="Observed rate", format=".1%"),
                alt.Tooltip("n:Q", title="Crashes in bin"),
            ],
        )
    )
    st.altair_chart((ref_line + pts).properties(height=260), width="stretch")


traffic = read_json("traffic_results.json")
crash = read_json("severity_results.json")
page = st.sidebar.radio("Page", ["Overview", "Congestion forecast", "Crash severity", "Hotspots", "Model evaluation"])
st.sidebar.caption("Historical replay only. Not live data. Academic demonstration, not an operational system.")

if page == "Overview":
    st.title("CityPulse")
    st.write(
        "Explainable analytics for short-term travel-time forecasting and highway crash severity. "
        "The two parts use **unrelated datasets** (Bangalore city routes vs two Indian national-highway sections)."
    )
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Traffic data")
        if traffic:
            q = traffic["data_quality"]
            served_t = traffic.get("served_model", "lightgbm")
            st.write(
                f"{q['routes']} Bangalore routes, {q['first_timestamp'][:10]} to {q['last_timestamp'][:10]}. "
                f"Median reading gap {q['median_gap_minutes']:.0f} min, so forecasts are **1 hour ahead**. "
                f"{q['hourly_missing_share']:.0%} of hourly slots have no reading. "
                f"Served model (selected by rolling-origin CV): **`{served_t}`**."
            )
        else:
            unavailable("Traffic results", "Run `python -m citypulse.train_traffic`.")
        st.caption("Source: Bangalore Traffic dataset, M. Shantaram (2026), CC BY 4.0. Values are Google Maps travel-time estimates, not sensor counts.")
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
            unavailable("Crash results", "Run `python -m citypulse.train_crash path/to/Accdataset_hk_PS_BAEL_Combined.csv`.")
        st.caption("Source: Zenodo 10.5281/zenodo.7773156, CC BY 4.0 (NHAI and IL&FS Engineering data, two national-highway sections).")
    st.divider()
    st.subheader("Scope & limits")
    st.markdown(
        "- **Historical replay only**: no live feeds, authentication, or operational deployment.\n"
        "- **No cross-dataset linkage**: Bangalore traffic routes and NH-9/NH-2 highway crashes are completely separate datasets.\n"
        "- **SHAP is not causation**: local and global drivers show model reliance, not causal risk factors."
    )

elif page == "Congestion forecast":
    st.title("Travel-time forecast, 1 hour ahead (Historical replay)")
    bundle = read_model("traffic_model.joblib")
    routes = read_csv_artifact("routes.csv")
    preds = read_csv_artifact("traffic_test_predictions.csv", parse_dates=("target_time",))
    if not bundle or routes is None or preds is None or traffic is None:
        unavailable("The traffic forecast artifacts", "Run `python -m citypulse.train_traffic`.")
    else:
        names = dict(zip(routes["route_code"], routes["label_short"]))
        route_dists = bundle.get("route_distances", {})
        if not route_dists and "median_distance_km" in routes.columns:
            route_dists = dict(zip(routes["route_code"], routes["median_distance_km"]))

        code = st.selectbox("Route (Bangalore)", bundle["routes"], format_func=lambda c: names.get(c, c))
        if code is None:
            st.stop()
        p = preds[preds["route_code"] == code].set_index("target_time").sort_index()
        served_name = traffic.get("served_model", bundle.get("model_name", "lightgbm"))
        pred_col = "served" if "served" in p.columns else (served_name if served_name in p.columns else "lightgbm")

        st.subheader(f"Held-out final block: actual vs `{served_name}` forecast")
        if len(p) == 0:
            unavailable(f"Held-out predictions for route {code}", "Re-run `python -m citypulse.train_traffic`.")
        else:
            days = st.slider("Days to show", 2, 21, 7)
            view = p[p.index >= p.index.max() - pd.Timedelta(days=days)][["target", pred_col, "persistence"]]
            view.columns = ["Actual (min)", f"{served_name} forecast", "Persistence baseline"]
            st.line_chart(view)
            st.caption(f"Historical replay on untouched test-period rows. n = {len(p)} hourly forecasts for this route.")

        st.subheader("Try a forecast (illustrative input)")
        txt = st.text_input("Recent hourly travel times in minutes, oldest first (at least 2)", "28, 30, 33, 35, 36, 34")
        c1, c2 = st.columns(2)
        last = c1.text_input("Time of the last reading (YYYY-MM-DD HH:MM)", "2026-12-01 10:00")
        raw_dist = route_dists.get(code, 10.3)
        default_dist = float(raw_dist) if raw_dist is not None and pd.notna(raw_dist) else 10.3
        default_dist = min(100.0, max(0.5, default_dist))
        dist = c2.number_input("Route distance (km)", min_value=0.5, max_value=100.0, value=default_dist, step=0.1, key=f"dist_{code}")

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

        with st.expander(f"Global drivers of `{served_name}` (mean |SHAP| in minutes)"):
            st.bar_chart(pd.Series(traffic["shap_global_mean_abs"]).head(10))
            st.caption("SHAP describes what the model uses, not what causes congestion.")

elif page == "Crash severity":
    st.title("Post-crash triage: Fatal-risk screening score")
    bundle = read_model("severity_model.joblib")
    if not bundle or not crash:
        unavailable("The crash severity model", "Run `python -m citypulse.train_crash <csv>` once the crash data file is present.")
    else:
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
                        st.markdown("**3-class severity probabilities (uncalibrated RF, sum = 100%)**")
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
                st.write(
                    f"Screening alert rule (threshold {fr['alert_threshold_from_train_oof_f2']:.4f}): "
                    f"recall **{ar['k']}/{ar['n']}** ({ar['k']/ar['n']:.1%}), precision **{ap['k']}/{ap['n']}** ({ap['value']:.1%}), "
                    f"flags {fr['alert_rate_share_of_test']:.1%} of crashes (**{fr['alert_lift_over_random']:.2f}× lift** over random)."
                )
            if "reliability_calibrated" in fr:
                st.caption("Reliability curve & quintiles (monotonic rise is the main evidence of probability ordering):")
                rc1, rc2 = st.columns(2)
                with rc1:
                    render_reliability_chart(fr["reliability_calibrated"])
                with rc2:
                    st.dataframe(pd.DataFrame(fr["reliability_calibrated"]), width="stretch", hide_index=True)

        if "shap_global_mean_abs_fatal_risk" in fr:
            st.subheader("Global drivers (SHAP on served calibrated model, post-crash features)")
            st.bar_chart(pd.Series(fr["shap_global_mean_abs_fatal_risk"]).head(10))
            st.caption("SHAP describes what the model uses, not what causes fatal crashes.")

elif page == "Hotspots":
    st.title("Highway hotspots (fixed 1-km bins vs 1-D DBSCAN)")
    if not crash or not crash.get("hotspots"):
        unavailable("Hotspot results", "Run `python -m citypulse.train_crash <csv>`.")
    else:
        sec = st.selectbox("Highway section", list(crash["hotspots"]))
        if sec is None:
            st.stop()
        h = crash["hotspots"][sec]
        if "corridor_summary" in h:
            cs = h["corridor_summary"]
            st.info(
                f"Corridor baseline ({sec}): **{cs['crashes']}** crashes, **{cs['severe']}** severe "
                f"({cs['severe_definition']}) = **{cs['severe_rate']:.1%}** "
                f"(Wilson 95% CI {cs['severe_rate_wilson95'][0]:.1%} to {cs['severe_rate_wilson95'][1]:.1%}) "
                f"across {cs['active_1km_bins']} active 1-km bins. Judge segment severe rates against this baseline."
            )

        # Strip / corridor bar chart along km chainage (no lat/lon coordinates in CSV)
        tag = SECTION_CSV_TAG.get(sec)
        bins_df = read_csv_artifact(f"hotspots_bins_{tag}.csv") if tag else None
        if bins_df is None and "fixed_1km_bins" in h:
            bins_df = pd.DataFrame(h["fixed_1km_bins"]["top_by_count"])
        if bins_df is not None and len(bins_df) > 0:
            st.subheader("Corridor strip chart (1-km chainage bins, >= 5 crashes)")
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

        if "fixed_1km_bins" in h:
            fb = h["fixed_1km_bins"]
            st.subheader("Method 1: Fixed 1-km bins (prevents corridor chaining)")
            pt = fb.get("severity_permutation_test")
            if pt and pt.get("bins_tested", 0) > 0:
                verdict = (
                    "confirmed above corridor average"
                    if pt.get("confirmed_severe_hotspots")
                    else "candidates only (not confirmed above chance after multiple-testing correction)"
                )
                st.caption(
                    f"Multiple-testing check on severe-share bins (n>=10, {pt['bins_tested']} bins tested): "
                    f"{pt['observed_passing_wilson95']} pass unadjusted Wilson low95 vs {pt['shuffled_mean_passing']:.2f} expected under shuffled labels "
                    f"(perm p = {pt['permutation_p_value']:.3f}; BH-FDR q<0.05 passing = {pt['bh_fdr_passing_q05']}, min q = {pt['bh_fdr_min_q']:.3f}) — **{verdict}**."
                )
            t1, t2 = st.tabs(["Top 15 by crash count", "Top 15 candidate bins by severe share (low95, n>=10)"])
            with t1:
                st.dataframe(pd.DataFrame(fb["top_by_count"]), width="stretch", hide_index=True)
            with t2:
                st.dataframe(pd.DataFrame(fb["top_by_severe_low95_min10"]), width="stretch", hide_index=True)
            st.caption("Crash-density stability: bins ranked by prior-year crash count; measures share of next-year crashes captured vs 10 / active bins. Tests whether crash density persists (not severity). NH-2 has only one test year (2017).")
            st.dataframe(pd.DataFrame(fb["stability_top10"]), width="stretch", hide_index=True)

        st.subheader("Method 2: 1-D DBSCAN (eps = 0.5 km, min_samples = 5)")
        st.write(f"{h['n_segments']} segments found; top 15 shown. On dense corridors, fixed-radius DBSCAN chains crashes into multi-kilometre segments.")
        st.dataframe(pd.DataFrame(h["segments"]), width="stretch", hide_index=True)
        st.caption("DBSCAN stability: `captured_share` should beat `random_expected_share`; chaining can push both near 1.0.")
        st.dataframe(pd.DataFrame(h["stability"]), width="stretch", hide_index=True)

else:
    st.title("Model evaluation")
    if traffic:
        served_t = traffic.get("served_model", "lightgbm")
        n_test_t = traffic.get("split", {}).get("n_test", "?")
        st.subheader(f"Traffic: final untouched 8-week block (n = {n_test_t}, served = `{served_t}`)")
        rows = [
            {
                "Model": f"{m} (served)" if m == served_t else m,
                "MAE (min)": round(v["mae"], 3),
                "MAE 95% CI": f"{v['mae_ci95'][0]:.2f} to {v['mae_ci95'][1]:.2f}",
                "RMSE (min)": round(v.get("rmse", float("nan")), 3),
                "Macro-F1 (3 classes)": round(v["congestion_class"]["macro_f1"], 3),
            }
            for m, v in traffic["final_test"].items()
        ]
        st.dataframe(pd.DataFrame(rows).sort_values("MAE (min)"), width="stretch", hide_index=True)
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
            eval_rows.append({
                "Feature set": "Report-time (post-crash triage)" if fs == "report_time" else "Context-only (pre-crash negative result)",
                "Selected model": v["selected"]["model"],
                "Train CV macro-F1": round(v["random_cv_macro_f1_on_train"], 3),
                "Hold-out macro-F1": round(th["macro_f1"], 3),
                "Macro-F1 95% CI": f"{f1_ci[0]:.3f} to {f1_ci[1]:.3f}" if f1_ci else "n/a",
                "Majority baseline": round(th["majority_baseline_macro_f1"], 3),
                "Fatal recall (Wilson 95%)": f"{fr_rec['k']}/{fr_rec['n']} ({fr_rec['wilson95'][0]:.2f}–{fr_rec['wilson95'][1]:.2f})",
                "Fatal precision": f"{fr_pre['k']}/{fr_pre['n']} ({fr_pre['value']:.1%})" if fr_pre["value"] is not None else "n/a",
            })
        st.dataframe(pd.DataFrame(eval_rows), width="stretch", hide_index=True)

        cm_labels = ["Fatal", "Grievous", "Minor/none"] if crash["target_mode"] == "3class" else ["Non-Fatal", "Fatal"]
        cm_cols = st.columns(2)
        for idx, (fs, v) in enumerate(crash["models"].items()):
            th = v["time_holdout"]
            title = "Report-time confusion matrix" if fs == "report_time" else "Context-only confusion matrix"
            cm = th.get("confusion_matrix")
            if cm and len(cm) == len(cm_labels):
                with cm_cols[idx % 2]:
                    st.markdown(f"**{title}** (`{v['selected']['model']}`)")
                    cm_df = pd.DataFrame(cm, index=[f"Actual {l}" for l in cm_labels], columns=[f"Pred {l}" for l in cm_labels])
                    st.dataframe(cm_df, width="stretch")

        fr = crash.get("fatal_risk", {})
        if "reliability_calibrated" in fr:
            st.subheader("Fatal-risk probability calibration (held-out year)")
            st.write(
                f"Uncalibrated Brier **{fr['brier_uncalibrated']:.4f}** → Sigmoid-calibrated **{fr['brier_sigmoid_calibrated']:.4f}** "
                f"(constant-prevalence baseline **{fr['brier_constant_prevalence_baseline']:.4f}**)."
            )
            render_reliability_chart(fr["reliability_calibrated"])
    else:
        unavailable("Crash evaluation", "Run `python -m citypulse.train_crash <csv>`.")
