"""Static UI configuration, domain bounds, and visual labels for CityPulse frontend."""
from __future__ import annotations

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

# (min_km, max_km, default_mid_km) matching backend/citypulse/crash_data.py VALID_CHAINAGE_RANGES
CORRIDOR_BOUNDS = {
    "NH-9 Pune-Solapur": (140.0, 260.0, 195.0),
    "NH-2 Barwa-Adda-Panagarh": (390.0, 530.0, 455.0),
}

SECTION_CSV_TAG = {
    "NH-9 Pune-Solapur": "nh9",
    "NH-2 Barwa-Adda-Panagarh": "nh2",
}

SIDEBAR_DISCLAIMER = (
    "Historical replay only. Not live data. Academic demonstration, not an operational system."
)
