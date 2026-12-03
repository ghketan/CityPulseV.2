"""Verified codebook for crash and traffic features.

Crash category labels are verified directly from the dataset authors' published mapping script:
Zenodo 10.5281/zenodo.7879331 (CC BY 4.0, humera-k/RF_Accident_Severity,
`Accident_Severity_Prediction_Modeling_RF_Code.py`), accompanying dataset 10.5281/zenodo.7773156.

Any code present in the CSV that does NOT appear in the authors' codebook is never guessed;
`format_crash_value()` labels it explicitly as `"Code <x> (meaning not documented)"`.
"""
from __future__ import annotations

CODEBOOK_SOURCE = (
    "Zenodo 10.5281/zenodo.7879331 (CC BY 4.0, authors' mapping for dataset 10.5281/zenodo.7773156)"
)

MONTH_NAMES: dict[int, str] = {
    1: "January", 2: "February", 3: "March", 4: "April",
    5: "May", 6: "June", 7: "July", 8: "August",
    9: "September", 10: "October", 11: "November", 12: "December",
}

DAY_NAMES: dict[int, str] = {
    0: "Monday", 1: "Tuesday", 2: "Wednesday", 3: "Thursday",
    4: "Friday", 5: "Saturday", 6: "Sunday",
}

CRASH_COLUMN_LABELS: dict[str, str] = {
    "Accident_Location_A": "Area type",
    "Road_Feature_E": "Lane layout",
    "Road_Condition_F": "Road shape",
    "Intersection_Type_G": "Junction type",
    "Weather_Conditions_H": "Weather",
    "Nature_of_Accident_B1": "Type of crash",
    "Vehicle_Type_Involved_J_V1": "Primary vehicle",
    "Vehicle_Type_Involved_J_V2": "Second vehicle or party",
    "Number_of_Vehicles": "Vehicles involved",
    "chainage_km": "Highway milestone (km)",
    "hour": "Hour of day",
    "month": "Month",
    "dow": "Day of week",
}

TRAFFIC_FEATURE_LABELS: dict[str, str] = {
    "dur_lag_0": "most recent travel time",
    "dur_lag_1": "travel time 1 hour earlier",
    "dur_lag_2": "travel time 2 hours earlier",
    "dur_lag_3": "travel time 3 hours earlier",
    "dur_lag_6": "travel time 6 hours earlier",
    "dur_lag_12": "travel time 12 hours earlier",
    "dur_lag_24": "travel time 24 hours earlier",
    "dur_same_hour_yesterday": "same clock hour yesterday",
    "dur_same_hour_last_week": "same clock hour last week",
    "roll_mean_3": "3-hour average travel time",
    "roll_mean_6": "6-hour average travel time",
    "roll_mean_24": "24-hour average travel time",
    "roll_std_6": "recent travel-time swings (6h)",
    "distance": "route length",
    "target_hour_sin": "time of day",
    "target_hour_cos": "time of day",
    "target_dow_sin": "day of week",
    "target_dow_cos": "day of week",
    "target_is_weekend": "weekday vs. weekend",
    "route_id": "specific Bangalore route",
}

# Verified directly from Zenodo 10.5281/zenodo.7879331 (`Accident_Severity_Prediction_Modeling_RF_Code.py`).
_VEHICLE_MAP: dict[str, str] = {
    "1": "Car / Jeep / Van",
    "2": "SUV",
    "3": "Bus",
    "4": "Mini Bus",
    "5": "Truck",
    "6": "Two-wheeler",
    "7": "Three-wheeler",
    "8": "Bicycle",
    "9": "Pedestrian",
    "10": "Tractor",
    "11": "Unknown vehicle",
    "12": "Animal",
    "13": "Fixed object",
    "14": "Light commercial vehicle (LCV)",
    "15": "Multi-axle heavy vehicle (MAV)",
}

CRASH_CODE_LABELS: dict[str, dict[str, str]] = {
    "Accident_Location_A": {
        "1": "Urban area",
        "2": "Rural area",
        "3": "Unallocated area",
    },
    "Road_Feature_E": {
        "1": "Single lane",
        "2": "Two lanes",
        "3": "Three+ lanes (no central divider)",
        "4": "Four+ lanes (with central divider)",
        # Codes 5 and 9 appear in CSV but are absent from authors' codebook -> marked undocumented.
    },
    "Road_Condition_F": {
        "1": "Straight road",
        "2": "Slight curve",
        "3": "Sharp curve",
        "4": "Flat road",
        "5": "Gentle incline",
        "6": "Steep incline",
        "7": "Hump / speed bump",
        "8": "Dip in road",
    },
    "Intersection_Type_G": {
        "1": "T-junction",
        "2": "Y-junction",
        "3": "Four-arm junction",
        "4": "Staggered junction",
        "5": "Roundabout",
        "6": "Uncontrolled junction",
        # Codes 7, 8, 9, 10 appear in CSV but are absent from authors' codebook -> marked undocumented.
    },
    "Weather_Conditions_H": {
        "1": "Fine / clear",
        "2": "Mist or fog",
        "3": "Cloudy",
        "4": "Light rain",
        "5": "Heavy rain",
        "6": "Hail or sleet",
        "7": "Snow",
        "8": "Strong wind",
        "9": "Dust storm",
        "10": "Very hot",
        "11": "Very cold",
        "12": "Other extreme weather",
    },
    "Nature_of_Accident_B1": {
        "1": "Overturning",
        "2": "Head-on collision",
        "3": "Rear-end collision",
        "4": "Side-swipe / brush",
        "5": "Right-turn collision",
        "6": "Skidding",
        "7a": "Hit cyclist",
        "7b": "Hit pedestrian",
        "7c": "Hit parked vehicle",
        "7d": "Hit fixed object",
        "7e": "Wrong-side driving",
        "7f": "Hit animal",
        "7g": "Hit two-wheeler",
        "7h": "Other / unknown",
        "7i": "Fallen down",
        "8": "Overtaking collision",
        "9": "Left-turn collision",
        # Bare code "7" appears in CSV without a sub-letter -> marked undocumented.
    },
    "Vehicle_Type_Involved_J_V1": _VEHICLE_MAP,
    "Vehicle_Type_Involved_J_V2": _VEHICLE_MAP,
}

# One-click illustrative presets using verified codes from the Zenodo dataset.
CRASH_PRESETS: dict[str, dict] = {
    "Night highway crash: pedestrian / two-wheeler": {
        "section": "NH-2 Barwa-Adda-Panagarh",
        "values": {
            "Accident_Location_A": "2",
            "Road_Feature_E": "4",
            "Road_Condition_F": "1",
            "Intersection_Type_G": "NA",
            "Weather_Conditions_H": "1",
            "Nature_of_Accident_B1": "7b",
            "Vehicle_Type_Involved_J_V1": "5",
            "Vehicle_Type_Involved_J_V2": "9",
            "hour": 22,
            "month": 11,
            "dow": 5,
            "chainage_km": 465.0,
            "Number_of_Vehicles": 1,
        },
    },
    "Daytime rear-end: car and truck on divided highway": {
        "section": "NH-9 Pune-Solapur",
        "values": {
            "Accident_Location_A": "2",
            "Road_Feature_E": "4",
            "Road_Condition_F": "1",
            "Intersection_Type_G": "NA",
            "Weather_Conditions_H": "1",
            "Nature_of_Accident_B1": "3",
            "Vehicle_Type_Involved_J_V1": "1",
            "Vehicle_Type_Involved_J_V2": "5",
            "hour": 14,
            "month": 6,
            "dow": 2,
            "chainage_km": 195.0,
            "Number_of_Vehicles": 2,
        },
    },
    "Foggy morning overturning: single vehicle": {
        "section": "NH-2 Barwa-Adda-Panagarh",
        "values": {
            "Accident_Location_A": "2",
            "Road_Feature_E": "4",
            "Road_Condition_F": "2",
            "Intersection_Type_G": "NA",
            "Weather_Conditions_H": "2",
            "Nature_of_Accident_B1": "1",
            "Vehicle_Type_Involved_J_V1": "1",
            "Vehicle_Type_Involved_J_V2": "NA",
            "hour": 6,
            "month": 1,
            "dow": 0,
            "chainage_km": 430.0,
            "Number_of_Vehicles": 1,
        },
    },
}


def crash_column_label(col: str) -> str:
    return CRASH_COLUMN_LABELS.get(col, col.replace("_", " "))


def traffic_feature_label(feat: str) -> str:
    return TRAFFIC_FEATURE_LABELS.get(feat, feat.replace("_", " "))


def format_crash_value(col: str, code: object) -> str:
    """Return verified human-readable label for a crash code, or an honest undocumented marker."""
    if code is None:
        return "Not recorded"
    s = str(code).strip()
    if s in ("", "NA", "nan", "<NA>"):
        return "Not recorded"
    table = CRASH_CODE_LABELS.get(col)
    if table is None:
        return s
    # Case-insensitive lookup handles minor capitalization differences like '7C' vs '7c'.
    if s in table:
        return table[s]
    lower = s.lower()
    if lower in table:
        return table[lower]
    return f"Code {s} (meaning not documented)"


def is_documented_code(col: str, code: str) -> bool:
    s = str(code).strip()
    if s in ("", "NA", "nan", "<NA>"):
        return True
    table = CRASH_CODE_LABELS.get(col, {})
    return s in table or s.lower() in table


def format_crash_feature_value(feat: str, raw_val: object) -> str:
    """Format any crash feature value (categorical code or numeric field) into human-readable text."""
    if raw_val is None:
        return "Not recorded"
    if feat in CRASH_CODE_LABELS:
        return format_crash_value(feat, raw_val)
    try:
        num = float(raw_val)
    except (TypeError, ValueError):
        return str(raw_val)
    if feat == "chainage_km":
        return f"km {num:.1f}"
    if feat == "hour":
        return f"{round(num):02d}:00"
    if feat == "month":
        return MONTH_NAMES.get(round(num), str(round(num)))
    if feat == "dow":
        return DAY_NAMES.get(round(num), str(round(num)))
    if feat == "Number_of_Vehicles":
        n = round(num)
        return f"{n} vehicle" if n == 1 else f"{n} vehicles"
    return str(raw_val)
