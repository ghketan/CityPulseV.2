"""Hotspots view: highway section selector, 1-km chainage strip chart, permutation check, and DBSCAN comparison."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.components import render_corridor_strip_chart, unavailable
from frontend.config import SECTION_CSV_TAG
from frontend.loaders import read_csv_artifact


def render(crash: dict | None) -> None:
    st.title("Highway hotspots (fixed 1-km bins vs 1-D DBSCAN)")
    if not crash or not crash.get("hotspots"):
        unavailable("Hotspot results", "Run `python -m citypulse.train_crash <csv>`.")
        return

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

    tag = SECTION_CSV_TAG.get(sec)
    bins_df = read_csv_artifact(f"hotspots_bins_{tag}.csv") if tag else None
    if bins_df is None and "fixed_1km_bins" in h:
        bins_df = pd.DataFrame(h["fixed_1km_bins"]["top_by_count"])
    if bins_df is not None and len(bins_df) > 0:
        st.subheader("Corridor strip chart (1-km chainage bins, >= 5 crashes)")
        render_corridor_strip_chart(bins_df)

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
            if fb.get("top_by_count"):
                st.dataframe(pd.DataFrame(fb["top_by_count"]), width="stretch", hide_index=True)
            else:
                st.caption("No 1-km bins meet the minimum crash threshold.")
        with t2:
            if fb.get("top_by_severe_low95_min10"):
                st.dataframe(pd.DataFrame(fb["top_by_severe_low95_min10"]), width="stretch", hide_index=True)
            else:
                st.caption("No 1-km bins have at least 10 crashes.")
        st.caption(
            "Crash-density stability: bins ranked by prior-year crash count; measures share of next-year crashes "
            "captured vs 10 / active bins. Tests whether crash density persists (not severity). NH-2 has only one test year (2017)."
        )
        if fb.get("stability_top10"):
            st.dataframe(pd.DataFrame(fb["stability_top10"]), width="stretch", hide_index=True)
        else:
            st.caption("Not enough prior years to evaluate bin stability.")

    st.subheader("Method 2: 1-D DBSCAN (eps = 0.5 km, min_samples = 5)")
    seg_csv = read_csv_artifact(f"hotspots_{tag}.csv") if tag else None
    if seg_csv is not None and len(seg_csv) > 0:
        st.write(
            f"{len(seg_csv)} segments found (full table loaded from `hotspots_{tag}.csv`). "
            "On dense corridors, fixed-radius DBSCAN chains crashes into multi-kilometre segments."
        )
        st.dataframe(seg_csv, width="stretch", hide_index=True)
    elif h.get("segments"):
        st.write(
            f"{h['n_segments']} segments found; top 15 shown. "
            "On dense corridors, fixed-radius DBSCAN chains crashes into multi-kilometre segments."
        )
        st.dataframe(pd.DataFrame(h["segments"]), width="stretch", hide_index=True)
    else:
        st.caption("No DBSCAN segments found.")
    st.caption("DBSCAN stability: `captured_share` should beat `random_expected_share`; chaining can push both near 1.0.")
    if h.get("stability"):
        st.dataframe(pd.DataFrame(h["stability"]), width="stretch", hide_index=True)
    else:
        st.caption("Not enough prior years to evaluate DBSCAN stability.")
