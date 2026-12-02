"""Static UI configuration derived from backend domain definitions for CityPulse frontend."""
from __future__ import annotations

from citypulse.crash_data import CORRIDOR_SPECS

PAGES = [
    "Overview",
    "Congestion forecast",
    "Crash severity",
    "Hotspots",
    "Model evaluation",
]

DOW_LABELS = {
    0: "Monday (0)",
    1: "Tuesday (1)",
    2: "Wednesday (2)",
    3: "Thursday (3)",
    4: "Friday (4)",
    5: "Saturday (5)",
    6: "Sunday (6)",
}

# Derived directly from backend/citypulse/crash_data.py CORRIDOR_SPECS so bounds cannot drift.
CORRIDOR_BOUNDS: dict[str, tuple[float, float, float]] = {
    name: (spec["min_km"], spec["max_km"], spec["default_km"])
    for name, spec in CORRIDOR_SPECS.items()
}

SECTION_CSV_TAG: dict[str, str] = {name: spec["csv_tag"] for name, spec in CORRIDOR_SPECS.items()}

SIDEBAR_DISCLAIMER = (
    "Historical replay only. Not live data. Academic demonstration, not an operational system."
)
