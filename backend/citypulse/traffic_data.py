"""Load, clean and regularise the Bangalore traffic readings (CC BY 4.0, M. Shantaram 2026).

The raw file is Google-Maps travel-time estimates per route, not road-sensor speeds.
"""
from __future__ import annotations

import pandas as pd

from .paths import ROUTES_CSV, TRAFFIC_CSV

REQUIRED = ["date", "time", "route_code", "duration", "distance"]
MAX_PLAUSIBLE_KMH = 120.0  # urban/expressway estimate above this is treated as a data error


def load_raw(path=TRAFFIC_CSV) -> pd.DataFrame:
    df = pd.read_csv(path)
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"traffic file is missing columns: {missing}")
    df["ts"] = pd.to_datetime(df["date"].astype(str) + " " + df["time"].astype(str), errors="coerce")
    return df.sort_values(["route_code", "ts"]).reset_index(drop=True)


def clean(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Remove invalid timestamps, duplicates, and implausible rows; return cleaned frame and count report."""
    report = {"rows_in": len(df)}
    df = df.copy()
    bad_ts = df["ts"].isna()
    report["dropped_invalid_timestamps"] = int(bad_ts.sum())
    df = df[~bad_ts]
    df["duration"] = pd.to_numeric(df["duration"], errors="coerce")
    df["distance"] = pd.to_numeric(df["distance"], errors="coerce")
    df = df.drop_duplicates(["route_code", "ts"])
    report["after_dedup"] = len(df)
    df = df[(df["duration"] > 0) & (df["distance"] > 0)].copy()
    report["after_positive_check"] = len(df)
    df["speed_kmh"] = df["distance"] / df["duration"] * 60.0
    bad = df["speed_kmh"] > MAX_PLAUSIBLE_KMH
    report["dropped_implausible_speed"] = int(bad.sum())
    df = df[~bad].copy()
    report["rows_out"] = len(df)
    return df, report


def to_hourly(df: pd.DataFrame) -> pd.DataFrame:
    """Snap each reading to the nearest whole hour; keep the reading closest to that hour.

    Returns a full hourly grid per route; hours with no reading have NaN duration/distance.
    """
    d = df.copy()
    d["hour"] = d["ts"].dt.round("h")
    d["offset"] = (d["ts"] - d["hour"]).abs()
    d = d.sort_values(["route_code", "hour", "offset"]).drop_duplicates(["route_code", "hour"])
    out = []
    for route, g in d.groupby("route_code"):
        idx = pd.date_range(g["hour"].min(), g["hour"].max(), freq="h")
        g = g.set_index("hour")[["duration", "distance"]].reindex(idx)
        g.index.name = "hour"
        g["route_code"] = route
        out.append(g.reset_index())
    return pd.concat(out, ignore_index=True)


def load_routes(path=ROUTES_CSV) -> pd.DataFrame:
    r = pd.read_csv(path)
    return r[["route_code", "label_short", "label_full"]]


def data_quality_report(raw: pd.DataFrame, hourly: pd.DataFrame, clean_report: dict) -> dict:
    gaps = raw.groupby("route_code")["ts"].diff().dt.total_seconds() / 60
    return {
        "clean_report": clean_report,
        "routes": int(raw["route_code"].nunique()),
        "first_timestamp": str(raw["ts"].min()),
        "last_timestamp": str(raw["ts"].max()),
        "median_gap_minutes": float(gaps.median()),
        "gaps_over_6h": int((gaps > 360).sum()),
        "longest_gap_hours": float(gaps.max() / 60),
        "hourly_grid_rows": len(hourly),
        "hourly_missing_share": float(hourly["duration"].isna().mean()),
        "weather_missing_share": float(raw["temp"].isna().mean()) if "temp" in raw else None,
    }
