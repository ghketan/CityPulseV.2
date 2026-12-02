"""Leakage-safe features for forecasting travel time `horizon` hours ahead.

Every feature at forecast origin t uses only data observed at or before t.
The target is the duration at t + horizon on the hourly grid.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

LAGS = [0, 1, 2, 3, 6, 12, 24]
HORIZON = 1  # hours; the data is hourly for most of its history (see BUILD_PLAN REV-004)
FEATURES = (
    [f"dur_lag_{k}" for k in LAGS]
    + ["dur_same_hour_yesterday", "dur_same_hour_last_week"]
    + ["roll_mean_3", "roll_mean_6", "roll_mean_24", "roll_std_6"]
    + ["distance", "target_hour_sin", "target_hour_cos", "target_dow_sin", "target_dow_cos",
       "target_is_weekend", "route_id"]
)


def build_features(hourly: pd.DataFrame, horizon: int = HORIZON, require_target: bool = True) -> pd.DataFrame:
    if not isinstance(horizon, int) or isinstance(horizon, bool) or not (1 <= horizon <= 24):
        raise ValueError("horizon must be an integer between 1 and 24 hours")
    routes = sorted(hourly["route_code"].unique())
    route_id = {r: i for i, r in enumerate(routes)}
    frames = []
    for route, g in hourly.groupby("route_code"):
        g = g.sort_values("hour").reset_index(drop=True)
        d = g["duration"]
        f = pd.DataFrame({"route_code": route, "origin": g["hour"]})
        for k in LAGS:
            f[f"dur_lag_{k}"] = d.shift(k)
        # same clock hour as the TARGET time: yesterday = origin+h-24, last week = origin+h-168
        f["dur_same_hour_yesterday"] = d.shift(24 - horizon)
        f["dur_same_hour_last_week"] = d.shift(168 - horizon)
        f["roll_mean_3"] = d.rolling(3, min_periods=2).mean()
        f["roll_mean_6"] = d.rolling(6, min_periods=3).mean()
        f["roll_mean_24"] = d.rolling(24, min_periods=12).mean()
        f["roll_std_6"] = d.rolling(6, min_periods=3).std()
        f["distance"] = g["distance"].ffill(limit=3)
        tt = g["hour"] + pd.Timedelta(hours=horizon)
        f["target_time"] = tt
        f["target_hour_sin"] = np.sin(2 * np.pi * tt.dt.hour / 24)
        f["target_hour_cos"] = np.cos(2 * np.pi * tt.dt.hour / 24)
        f["target_dow_sin"] = np.sin(2 * np.pi * tt.dt.day_of_week / 7)
        f["target_dow_cos"] = np.cos(2 * np.pi * tt.dt.day_of_week / 7)
        f["target_is_weekend"] = (tt.dt.day_of_week >= 5).astype(int)
        f["route_id"] = route_id[route]
        f["target"] = d.shift(-horizon)
        frames.append(f)
    out = pd.concat(frames, ignore_index=True)
    # a forecast needs the current reading and a known target
    subset = ["dur_lag_0", "target"] if require_target else ["dur_lag_0"]
    out = out.dropna(subset=subset).reset_index(drop=True)
    return out
