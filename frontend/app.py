"""CityPulse dashboard entry point attached to `backend/citypulse/service.py`.

Run:
    python run.py
    # or: streamlit run frontend/app.py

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
from frontend.loaders import get_backend_health, get_crash_results, get_traffic_results
from frontend.views import congestion, evaluation, hotspots, overview, severity

st.set_page_config(page_title="CityPulse", layout="wide")


def main() -> None:
    traffic = get_traffic_results()
    crash = get_crash_results()
    health = get_backend_health()

    page = st.sidebar.radio("Page", PAGES)
    st.sidebar.divider()
    st.sidebar.markdown("**Backend connection**")
    if health["traffic_ready"]:
        st.sidebar.caption(f"Traffic engine: Ready (`{health['served_traffic_model'] or 'model'}`)")
    else:
        st.sidebar.caption("Traffic engine: Artifacts missing")
    if health["crash_ready"]:
        st.sidebar.caption(f"Crash engine: Ready (`{health['served_crash_model'] or 'model'}`)")
    else:
        st.sidebar.caption("Crash engine: Artifacts missing")
    st.sidebar.divider()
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
