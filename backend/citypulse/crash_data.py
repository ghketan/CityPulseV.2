"""Crash data (Zenodo 10.5281/zenodo.7773156, CC BY 4.0). Column names follow the authors' published code.

Everything here fails loudly if the CSV does not look as expected, because the column list was learned
from the authors' script, not from the file itself.
"""
from __future__ import annotations

from typing import TypedDict

import numpy as np
import pandas as pd

from .paths import CRASH_CSV

TARGET = "Accident_Severity_C"  # codes 1 Fatal, 2 Grievous injury, 3 Minor injury, 4 No injury
SEVERITY_NAMES = {"1": "Fatal", "2": "Grievous", "3": "Minor", "4": "No injury"}

# Known when an emergency report comes in (used as features).
CONTEXT_COLS = ["Accident_Location_A", "Road_Feature_E", "Road_Condition_F", "Intersection_Type_G", "Weather_Conditions_H"]
REPORT_COLS = ["Nature_of_Accident_B1", "Vehicle_Type_Involved_J_V1", "Vehicle_Type_Involved_J_V2", "Number_of_Vehicles"]
# Describe the outcome or are recorded after investigation: never used as features.
EXCLUDED_COLS = (
    ["Classification_of_Accident_C1", "Classification_of_Accident_C2", "Classification_of_Accident_C3"]
    + [f"Causes_D{i}" for i in range(1, 6)]
    + ["Number_of_Casualties_Fatel", "Number_of_Casualties_GrievousInjury", "Number_of_Casualties_MinorInjury",
       "Number_of_Casualties_NotInjured", "Number_of_Casualties", "Remarks", "Accident_Index", "Sl No", TARGET]
)
# Secondary report fields with >99.7% missing values in the Zenodo file (1-9 non-null rows out of 3,253).
SPARSE_EXCLUDED_COLS = [
    "Nature_of_Accident_B2", "Nature_of_Accident_B3",
    "Vehicle_Type_Involved_J_V3", "Vehicle_Type_Involved_J_V4",
]
CHAINAGE = "Accident_Location_A_Chainage_km"
SECTION_SPLIT_KM = 300.0  # NH-9 Pune-Solapur is km 144-249; NH-2 Barwa-Panagarh is km 398-521 (record page)
SECTION_NAMES = {0: "NH-9 Pune-Solapur", 1: "NH-2 Barwa-Adda-Panagarh"}
VALID_YEAR_MIN, VALID_YEAR_MAX = 2000, 2025
# Documented corridor bounds with a small buffer (NH-9 km 144-252; NH-2 km 398-521); catches meter typos & 574.1 stray.
VALID_CHAINAGE_RANGES = ((140.0, 260.0), (390.0, 530.0))
class CorridorSpec(TypedDict):
    min_km: float
    max_km: float
    default_km: float
    csv_tag: str


# Single source of truth for corridor bounds, UI default midpoints, and hotspot artifact tags.
CORRIDOR_SPECS: dict[str, CorridorSpec] = {
    SECTION_NAMES[0]: {"min_km": 140.0, "max_km": 260.0, "default_km": 195.0, "csv_tag": "nh9"},
    SECTION_NAMES[1]: {"min_km": 390.0, "max_km": 530.0, "default_km": 455.0, "csv_tag": "nh2"},
}


def _parse_dates(series: pd.Series) -> tuple[pd.Series, int]:
    """Parse either Excel serial day numbers (used in the Zenodo CSV) or day-first date strings."""
    num = pd.to_numeric(series, errors="coerce")
    is_excel = num.notna() & (num >= 1) & (num <= 100000)
    dates = pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")
    if is_excel.any():
        dates.loc[is_excel] = pd.to_datetime(num.loc[is_excel], unit="D", origin="1899-12-30")
    if (~is_excel).any():
        dates.loc[~is_excel] = pd.to_datetime(series.loc[~is_excel], dayfirst=True, errors="coerce")
    bad_year = dates.notna() & ((dates.dt.year < VALID_YEAR_MIN) | (dates.dt.year > VALID_YEAR_MAX))
    n_bad_year = int(bad_year.sum())
    if n_bad_year:
        dates.loc[bad_year] = pd.NaT
    return dates, n_bad_year


def _parse_chainage(series: pd.Series) -> tuple[pd.Series, int]:
    """Parse km chainage; handles numeric km and 'km+m' notation (e.g. '423+760' -> 423.760).
    Values outside the documented NH-9 / NH-2 corridor bounds (e.g. meter-scale typos or stray km 574.1) are nulled."""
    s = series.astype(str).str.strip()
    ch = pd.to_numeric(s, errors="coerce")
    plus = ch.isna() & s.str.match(r"^\d+\+\d+$")
    if plus.any():
        parts = s.loc[plus].str.split("+", expand=True)
        ch.loc[plus] = parts[0].astype(float) + parts[1].astype(float) / 1000.0
    in_corridor = pd.Series(False, index=ch.index)
    for lo, hi in VALID_CHAINAGE_RANGES:
        in_corridor |= (ch >= lo) & (ch <= hi)
    bad = ch.notna() & (~in_corridor)
    n_bad = int(bad.sum())
    if n_bad:
        ch.loc[bad] = np.nan
    return ch, n_bad


def load(path=CRASH_CSV) -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str)
    df.columns = [c.strip() for c in df.columns]
    need = [TARGET, "Date", "Time_of_Accident", CHAINAGE]
    missing = [c for c in need if c not in df.columns]
    if missing:
        raise ValueError(f"crash file is missing expected columns {missing}; found {list(df.columns)}")
    return df


def prepare(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Return (frame with derived columns, report). Handles Excel serial dates and day-first date strings."""
    d = df.copy()
    d["date"], n_bad_year = _parse_dates(d["Date"])
    report = {
        "rows": len(d),
        "date_parse_rate": float(d["date"].notna().mean()),
        "dates_out_of_range_nulled": n_bad_year,
    }
    t = pd.to_datetime(d["Time_of_Accident"], errors="coerce", format="mixed")
    d["hour"] = t.dt.hour
    report["hour_parse_rate"] = float(d["hour"].notna().mean())
    d["chainage_km"], n_bad_ch = _parse_chainage(d[CHAINAGE])
    report["chainage_parse_rate"] = float(d["chainage_km"].notna().mean())
    report["chainage_out_of_range_nulled"] = n_bad_ch
    d["section"] = np.where(d["chainage_km"] > SECTION_SPLIT_KM, 1, 0)
    d.loc[d["chainage_km"].isna(), "section"] = -1
    d["year"] = d["date"].dt.year
    d["month"] = d["date"].dt.month
    d["dow"] = d["date"].dt.day_of_week
    d["severity_code"] = d[TARGET].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    d = d[d["severity_code"].isin(SEVERITY_NAMES)].copy()
    report["rows_with_valid_severity"] = len(d)
    report["rows_with_valid_date"] = int(d["date"].notna().sum())
    return d, report


def audit(df: pd.DataFrame, prepared: pd.DataFrame) -> dict:
    """Column audit: which columns exist, which are used, excluded, or unreviewed."""
    cols = list(df.columns)
    used = [c for c in CONTEXT_COLS + REPORT_COLS if c in cols]
    excluded = [c for c in EXCLUDED_COLS if c in cols]
    sparse_excluded = [c for c in SPARSE_EXCLUDED_COLS if c in cols]
    known = set(used) | set(excluded) | set(sparse_excluded) | {
        "Date", "Time_of_Accident", CHAINAGE, "Day_of_Week", "Accident_Location_A_Chainage_km_RoadSide",
    }
    unreviewed = [c for c in cols if c not in known]
    return {
        "columns": cols,
        "missing_share": {c: float(df[c].isna().mean()) for c in cols},
        "used_as_features": used,
        "excluded_post_incident_or_outcome": excluded,
        "excluded_too_sparse": sparse_excluded,
        "unreviewed_columns_need_owner_decision": unreviewed,
        "expected_but_absent": [c for c in CONTEXT_COLS + REPORT_COLS if c not in cols],
        "date_range_by_section": {SECTION_NAMES.get(s, "unknown"): [str(g["date"].min()), str(g["date"].max())]
                                  for s, g in prepared.groupby("section")},
        "severity_counts_by_section": {SECTION_NAMES.get(s, "unknown"): g["severity_code"].map(SEVERITY_NAMES).value_counts().to_dict()
                                       for s, g in prepared.groupby("section")},
        "duplicate_rows": int(df.duplicated().sum()),
    }
