"""Load, clean and regularise the Bangalore traffic readings (CC BY 4.0, M. Shantaram 2026).

The raw file is Google-Maps travel-time estimates per route, not road-sensor speeds.
"""
from __future__ import annotations

import pandas as pd

from .paths import ROUTES_CSV, TRAFFIC_CSV

DATA_TIMEZONE = "Asia/Kolkata"
REQUIRED = ["date", "time", "route_code", "duration", "distance"]
MAX_PLAUSIBLE_KMH = 120.0  # urban/expressway estimate above this is treated as a data error


def normalize_local_timestamp(ts_input, tz: str = DATA_TIMEZONE) -> pd.Timestamp:
    """Parse a timestamp and normalize it to timezone-naive wall-clock time in `tz` (IST for Bangalore)."""
    if isinstance(ts_input, bool) or not isinstance(ts_input, (str, pd.Timestamp)):
        raise ValueError(f"invalid timestamp {ts_input!r}")  # noqa: TRY004
    if isinstance(ts_input, str) and not ts_input.strip():
        raise ValueError(f"invalid timestamp {ts_input!r}")
    try:
        ts = pd.Timestamp(ts_input)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid timestamp {ts_input!r}") from exc
    if pd.isna(ts):
        raise ValueError(f"invalid timestamp {ts_input!r}")
    if ts.tzinfo is not None:
        ts = ts.tz_convert(tz).tz_localize(None)
    return ts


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
    """Place each reading into its causal hourly bucket (H - 1h, H] and preserve raw `obs_ts`.

    Every reading assigned to grid hour `H` was observed at or before `H` (`obs_ts <= hour`),
    preventing future observations from leaking backward into an earlier clock hour. When
    multiple readings fall in the same bucket, the latest reading observed by `H` is kept.

    Returns a full hourly grid per route; hours with no reading have NaN duration/distance and NaT obs_ts.
    """
    d = df.copy()
    d["hour"] = d["ts"].dt.ceil("h")
    d = d.sort_values(["route_code", "hour", "ts"]).drop_duplicates(["route_code", "hour"], keep="last")
    d = d.rename(columns={"ts": "obs_ts"})
    out = []
    for route, g in d.groupby("route_code"):
        idx = pd.date_range(g["hour"].min(), g["hour"].max(), freq="h")
        g = g.set_index("hour")[["obs_ts", "duration", "distance"]].reindex(idx)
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
