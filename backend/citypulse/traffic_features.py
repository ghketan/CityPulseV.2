"""Leakage-safe features for forecasting travel time `horizon` hours ahead.

Every feature at forecast origin t uses only data observed at or before t.
When raw observation timestamps (`obs_ts`) are present, `origin` is the exact
raw observation timestamp, every input is strictly observed at or before `origin`,
and the target is defined relative to `origin` (`origin + horizon <= target_time <= origin + horizon + max_delay`).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

LAGS = [0, 1, 2, 3, 6, 12, 24]
HORIZON = 1  # hours; the data is hourly for most of its history (see BUILD_PLAN REV-004)
TARGET_MAX_DELAY_MINUTES = 15  # strict 1h cutoff: target observed in [origin + horizon, origin + horizon + 15m]
FEATURES = (
    [f"dur_lag_{k}" for k in LAGS]
    + ["dur_same_hour_yesterday", "dur_same_hour_last_week"]
    + ["roll_mean_3", "roll_mean_6", "roll_mean_24", "roll_std_6"]
    + ["distance", "target_hour_sin", "target_hour_cos", "target_dow_sin", "target_dow_cos",
       "target_is_weekend", "route_id"]
)


def _match_targets_from_raw(
    origins: pd.Series,
    raw_route: pd.DataFrame,
    horizon: int,
    target_max_delay_min: int,
) -> tuple[np.ndarray, pd.Series, np.ndarray]:
    """For each origin timestamp, pick the earliest raw reading in [origin + horizon, origin + horizon + delay]."""
    n = len(origins)
    targets = np.full(n, np.nan, dtype=float)
    horizon_mins = np.full(n, np.nan, dtype=float)
    target_times = pd.Series(pd.NaT, index=origins.index, dtype="datetime64[ns]")

    if len(raw_route) == 0:
        return targets, target_times, horizon_mins

    rr = raw_route.sort_values("ts")
    ts_all = rr["ts"].to_numpy(dtype="datetime64[ns]")
    dur_all = rr["duration"].to_numpy(dtype=float)

    valid_mask = origins.notna().to_numpy()
    orig_vals = origins.to_numpy(dtype="datetime64[ns]")
    lo_delta = np.timedelta64(horizon * 60, "m")
    hi_delta = np.timedelta64(horizon * 60 + target_max_delay_min, "m")

    valid_idx = np.flatnonzero(valid_mask)
    if len(valid_idx) == 0:
        return targets, target_times, horizon_mins

    o_valid = orig_vals[valid_idx]
    i_lo = np.searchsorted(ts_all, o_valid + lo_delta, side="left")
    i_hi = np.searchsorted(ts_all, o_valid + hi_delta, side="right")

    matched_ts = np.full(len(valid_idx), np.datetime64("NaT", "ns"), dtype="datetime64[ns]")
    for pos, idx in enumerate(valid_idx):
        a, b = int(i_lo[pos]), int(i_hi[pos])
        if a < b:
            targets[idx] = dur_all[a]
            matched_ts[pos] = ts_all[a]
            horizon_mins[idx] = float((ts_all[a] - orig_vals[idx]) / np.timedelta64(1, "m"))
    target_times.iloc[valid_idx] = pd.to_datetime(matched_ts)
    return targets, target_times, horizon_mins


def build_features(
    hourly: pd.DataFrame,
    horizon: int = HORIZON,
    require_target: bool = True,
    raw_df: pd.DataFrame | None = None,
    target_max_delay_min: int = TARGET_MAX_DELAY_MINUTES,
    max_history_hours: int | None = None,
) -> pd.DataFrame:
    if not isinstance(horizon, int) or isinstance(horizon, bool) or not (1 <= horizon <= 24):
        raise ValueError("horizon must be an integer between 1 and 24 hours")
    if max_history_hours is not None and (
        not isinstance(max_history_hours, int) or isinstance(max_history_hours, bool) or max_history_hours < 2
    ):
        raise ValueError("max_history_hours must be an integer >= 2 or None")

    routes = sorted(hourly["route_code"].unique())
    route_id = {r: i for i, r in enumerate(routes)}
    has_obs_ts = "obs_ts" in hourly.columns
    raw_by_route = (
        {rc: g[["ts", "duration"]].copy() for rc, g in raw_df.groupby("route_code")}
        if raw_df is not None
        else {}
    )

    k_lim = max_history_hours
    frames = []
    for route, g in hourly.groupby("route_code"):
        g = g.sort_values("hour").reset_index(drop=True)
        d = g["duration"]
        origin_ts = g["obs_ts"] if has_obs_ts else g["hour"]
        f = pd.DataFrame({"route_code": route, "grid_hour": g["hour"], "origin": origin_ts})
        for lag in LAGS:
            if k_lim is not None and lag >= k_lim:
                f[f"dur_lag_{lag}"] = np.nan
            else:
                f[f"dur_lag_{lag}"] = d.shift(lag)

        # same clock hour as the TARGET time: yesterday = origin+h-24, last week = origin+h-168
        yday_lag = 24 - horizon
        week_lag = 168 - horizon
        f["dur_same_hour_yesterday"] = np.nan if (k_lim is not None and yday_lag >= k_lim) else d.shift(yday_lag)
        f["dur_same_hour_last_week"] = np.nan if (k_lim is not None and week_lag >= k_lim) else d.shift(week_lag)

        w3 = 3 if k_lim is None else min(3, k_lim)
        w6 = 6 if k_lim is None else min(6, k_lim)
        w24 = 24 if k_lim is None else min(24, k_lim)
        f["roll_mean_3"] = d.rolling(w3, min_periods=2).mean() if w3 >= 2 else np.nan
        f["roll_mean_6"] = d.rolling(w6, min_periods=3).mean() if w6 >= 3 else np.nan
        f["roll_mean_24"] = d.rolling(w24, min_periods=12).mean() if w24 >= 12 else np.nan
        f["roll_std_6"] = d.rolling(w6, min_periods=3).std() if w6 >= 3 else np.nan
        ffill_lim = 3 if k_lim is None else min(3, k_lim - 1)
        f["distance"] = g["distance"].ffill(limit=ffill_lim) if ffill_lim > 0 else g["distance"]

        # Cyclical calendar features always depend only on forecast target (origin + horizon), never peeking at actual target_obs_ts.
        forecast_tt = origin_ts + pd.Timedelta(hours=horizon)
        f["target_hour_sin"] = np.sin(2 * np.pi * forecast_tt.dt.hour / 24)
        f["target_hour_cos"] = np.cos(2 * np.pi * forecast_tt.dt.hour / 24)
        f["target_dow_sin"] = np.sin(2 * np.pi * forecast_tt.dt.day_of_week / 7)
        f["target_dow_cos"] = np.cos(2 * np.pi * forecast_tt.dt.day_of_week / 7)
        f["target_is_weekend"] = (forecast_tt.dt.day_of_week >= 5).astype(int)
        f["route_id"] = route_id[route]

        if has_obs_ts and raw_df is not None:
            targets, tgt_times, h_mins = _match_targets_from_raw(
                origin_ts, raw_by_route.get(route, pd.DataFrame(columns=["ts", "duration"])), horizon, target_max_delay_min
            )
            f["target"] = targets
            f["target_time"] = tgt_times.fillna(forecast_tt)
            f["horizon_minutes"] = h_mins
        elif has_obs_ts:
            next_obs = g["obs_ts"].shift(-horizon)
            next_dur = d.shift(-horizon)
            delta_min = (next_obs - origin_ts).dt.total_seconds() / 60.0
            valid_tgt = (delta_min >= horizon * 60.0) & (delta_min <= horizon * 60.0 + target_max_delay_min)
            f["target"] = next_dur.where(valid_tgt)
            f["target_time"] = next_obs.where(valid_tgt, forecast_tt)
            f["horizon_minutes"] = delta_min.where(valid_tgt)
        else:
            f["target_time"] = forecast_tt
            f["target"] = d.shift(-horizon)
            f["horizon_minutes"] = float(horizon * 60)

        frames.append(f)

    out = pd.concat(frames, ignore_index=True)
    # a forecast needs the current reading (with known origin) and a known target when required
    subset = ["origin", "dur_lag_0", "target"] if require_target else ["origin", "dur_lag_0"]
    out = out.dropna(subset=subset).reset_index(drop=True)
    return out
