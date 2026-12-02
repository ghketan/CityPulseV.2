"""Static UI configuration derived from backend/citypulse/service.py."""
from __future__ import annotations

from citypulse import service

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

_SPECS = service.get_corridor_specs()
CORRIDOR_BOUNDS: dict[str, tuple[float, float, float]] = {
    name: (spec["min_km"], spec["max_km"], spec["default_km"])
    for name, spec in _SPECS.items()
}

SECTION_CSV_TAG: dict[str, str] = {name: spec["csv_tag"] for name, spec in _SPECS.items()}

SIDEBAR_DISCLAIMER = (
    "Historical replay only. Not live data. Academic demonstration, not an operational system."
)
