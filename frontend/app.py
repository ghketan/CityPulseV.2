"""CityPulse dashboard entry point.

Run: streamlit run frontend/app.py

Displays only saved artifacts from `artifacts/`. Missing or unreadable artifacts show explicit unavailable states.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "backend")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import streamlit as st

from frontend.config import PAGES, SIDEBAR_DISCLAIMER
from frontend.loaders import read_json
from frontend.views import congestion, evaluation, hotspots, overview, severity

st.set_page_config(page_title="CityPulse", layout="wide")


def main() -> None:
    traffic = read_json("traffic_results.json")
    crash = read_json("severity_results.json")

    page = st.sidebar.radio("Page", PAGES)
    st.sidebar.caption(SIDEBAR_DISCLAIMER)

    if page == "Overview":
        overview.render(traffic, crash)
    elif page == "Congestion forecast":
        congestion.render(traffic)
    elif page == "Crash severity":
        severity.render(crash)
    elif page == "Hotspots":
        hotspots.render(crash)
    else:
        evaluation.render(traffic, crash)


if __name__ == "__main__":
    main()
