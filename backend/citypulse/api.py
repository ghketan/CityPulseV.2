"""Thin Starlette web API + static SPA server wrapping `backend/citypulse/service.py`.

Exposes the REST contract defined in `FRONTEND_SPEC.md` and serves the Stitch-based
frontend from `frontend/` on the same origin (zero CORS issues, zero duplicate ML logic).
"""
from __future__ import annotations

import asyncio
import json
import math
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from typing import Any

import pandas as pd
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import codebook, paths, service
from .traffic_data import DATA_TIMEZONE, normalize_local_timestamp

FRONTEND_DIR = paths.ROOT / "frontend"
ASSETS_DIR = FRONTEND_DIR / "assets"

DEFAULT_MAX_BODY_BYTES = 64 * 1024  # 64 KiB cap before JSON parsing on inference routes
DEFAULT_INFERENCE_RATE_LIMIT = 60  # requests per window per client
DEFAULT_INFERENCE_RATE_WINDOW = 60.0  # seconds
DEFAULT_INFERENCE_WORKERS = 2

# Lightweight mtime/size-keyed artifact cache so retrained artifacts reload automatically.
_CACHE: dict[str, tuple[tuple[int, int] | None, Any]] = {}


class _PayloadTooLargeError(Exception):
    """Raised when an incoming request body exceeds the configured byte limit."""


class _SlidingWindowRateLimiter:
    """Thread-safe per-client sliding-window rate limiter with bounded key cardinality."""

    def __init__(self, max_requests: int = DEFAULT_INFERENCE_RATE_LIMIT, window_seconds: float = DEFAULT_INFERENCE_RATE_WINDOW):
        self.max_requests = int(max_requests)
        self.window_seconds = float(window_seconds)
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}

    def check(self, client_key: str) -> tuple[bool, int]:
        """Return `(allowed, retry_after_seconds)` for `client_key`."""
        if self.max_requests <= 0:
            return True, 0
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            # Periodically prune stale client keys to avoid unbounded memory growth.
            if len(self._hits) > 2048:
                stale = [k for k, dq in self._hits.items() if not dq or dq[-1] < cutoff]
                for k in stale:
                    del self._hits[k]
            dq = self._hits.setdefault(client_key, deque())
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= self.max_requests:
                retry_after = max(1, math.ceil(dq[0] + self.window_seconds - now))
                return False, retry_after
            dq.append(now)
            return True, 0


def _client_key(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "").strip()
    if fwd:
        first = fwd.split(",", 1)[0].strip()
        if first:
            return first
    if request.client and request.client.host:
        return str(request.client.host)
    return "unknown"


def _enforce_rate_limit(request: Request, bucket: str) -> JSONResponse | None:
    limiter: _SlidingWindowRateLimiter | None = getattr(request.app.state, "rate_limiter", None)
    if limiter is None:
        return None
    allowed, retry_after = limiter.check(f"{bucket}:{_client_key(request)}")
    if not allowed:
        return JSONResponse(
            {"error": "Rate limit exceeded for inference endpoint. Please wait and try again."},
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )
    return None


async def _read_json_dict(request: Request, max_bytes: int | None = None) -> dict[str, Any]:
    """Read and parse a JSON object body while enforcing a hard byte limit before parsing."""
    limit = int(max_bytes if max_bytes is not None else getattr(request.app.state, "max_body_bytes", DEFAULT_MAX_BODY_BYTES))
    cl_header = request.headers.get("content-length")
    if cl_header is not None:
        try:
            if int(cl_header) > limit:
                raise _PayloadTooLargeError(f"Request body exceeds the {limit}-byte limit.")
        except ValueError:
            pass

    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        if not chunk:
            continue
        total += len(chunk)
        if total > limit:
            raise _PayloadTooLargeError(f"Request body exceeds the {limit}-byte limit.")
        chunks.append(chunk)

    raw = b"".join(chunks)
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError("Request body must be valid JSON.") from exc
    if not isinstance(payload, dict):
        raise TypeError("Request body must be a JSON object.")
    return payload


async def _run_in_inference_pool(request: Request, func, *args, **kwargs) -> Any:
    """Execute blocking model inference or SHAP computation on the app's bounded thread pool."""
    executor: ThreadPoolExecutor | None = getattr(request.app.state, "inference_executor", None)
    if executor is None:
        workers = int(getattr(request.app.state, "max_inference_workers", DEFAULT_INFERENCE_WORKERS))
        executor = ThreadPoolExecutor(max_workers=max(1, workers), thread_name_prefix="citypulse-infer")
        request.app.state.inference_executor = executor
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(executor, partial(func, *args, **kwargs))


def _clean_value(val: Any) -> Any:
    """Recursively convert NaN/Inf/numpy/pandas scalars into strict JSON-safe primitives."""
    if isinstance(val, dict):
        return {str(k): _clean_value(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_clean_value(v) for v in val]
    if isinstance(val, pd.Timestamp):
        return val.isoformat()
    if isinstance(val, bool):
        return val
    if isinstance(val, float):
        if math.isnan(val) or math.isinf(val):
            return None
        return val
    if hasattr(val, "item") and callable(val.item):
        return _clean_value(val.item())
    if pd.isna(val) if not isinstance(val, (str, bytes)) else False:
        return None
    return val


def _json_ok(payload: Any, status_code: int = 200) -> JSONResponse:
    return JSONResponse(_clean_value(payload), status_code=status_code)


def _json_error(message: str, status_code: int = 400, detail: Any = None) -> JSONResponse:
    body: dict[str, Any] = {"error": message}
    if detail is not None:
        body["detail"] = _clean_value(detail)
    return JSONResponse(body, status_code=status_code)


def _cached_load(key: str, path: Path, loader) -> Any:
    sig = service.file_signature(path)
    if sig is None:
        _CACHE.pop(key, None)
        return None
    cached = _CACHE.get(key)
    if cached is not None and cached[0] == sig:
        return cached[1]
    data = loader(path)
    if data is not None:
        _CACHE[key] = (sig, data)
    return data


def _artifacts_dir(request: Request) -> Path:
    custom = getattr(request.app.state, "artifacts_dir", None)
    return Path(custom) if custom is not None else paths.ARTIFACTS


def _get_json(adir: Path, key: str) -> dict[str, Any] | None:
    p = service.artifact_path(service.ARTIFACT_FILES[key], adir)
    return _cached_load(f"{adir}:{key}", p, service.load_json)


def _get_csv(adir: Path, filename: str, parse_dates: tuple[str, ...] | None = None) -> pd.DataFrame | None:
    p = service.artifact_path(filename, adir)
    return _cached_load(f"{adir}:csv:{filename}", p, lambda fp: service.load_csv(fp, parse_dates=parse_dates))


def _get_joblib(adir: Path, key: str) -> dict[str, Any] | None:
    p = service.artifact_path(service.ARTIFACT_FILES[key], adir)
    return _cached_load(f"{adir}:{key}", p, service.load_joblib)


def _slugify_preset(title: str) -> str:
    low = title.lower()
    if "pedestrian" in low or "night" in low:
        return "night-pedestrian"
    if "rear-end" in low or "daytime" in low:
        return "day-rearend"
    if "fog" in low or "overturn" in low:
        return "fog-overturn"
    return "".join(ch if ch.isalnum() else "-" for ch in low).strip("-")


async def api_health(request: Request) -> Response:
    adir = _artifacts_dir(request)
    status = await _run_in_inference_pool(request, service.health_status, adir)
    return _json_ok(status)


async def api_ready(request: Request) -> Response:
    adir = _artifacts_dir(request)
    status = await _run_in_inference_pool(request, service.health_status, adir)
    code = 200 if status.get("all_ready") else 503
    return _json_ok(status, status_code=code)


async def api_summary(request: Request) -> Response:
    adir = _artifacts_dir(request)
    health = await _run_in_inference_pool(request, service.health_status, adir)
    t_res = _get_json(adir, "traffic_results")
    c_res = _get_json(adir, "crash_results")
    routes_df = _get_csv(adir, service.ARTIFACT_FILES["routes"])
    return _json_ok({
        "health": health,
        "traffic": t_res,
        "crash": c_res,
        "n_routes": len(routes_df) if routes_df is not None else 0,
        "codebook_source": codebook.CODEBOOK_SOURCE,
    })


async def api_traffic_routes(request: Request) -> Response:
    adir = _artifacts_dir(request)
    routes_df = _get_csv(adir, service.ARTIFACT_FILES["routes"])
    preds_df = _get_csv(adir, service.ARTIFACT_FILES["traffic_predictions"], parse_dates=("origin", "target_time"))
    if routes_df is None or preds_df is None:
        return _json_error(
            "Traffic forecast artifacts are not ready yet. Run `python -m citypulse.train_traffic` first.",
            status_code=503,
        )

    valid_preds = preds_df.dropna(subset=["target_time"]).copy()
    valid_preds["date_str"] = valid_preds["target_time"].dt.strftime("%Y-%m-%d")
    valid_preds["hour_int"] = valid_preds["target_time"].dt.hour

    routes_out: list[dict[str, Any]] = []
    for _, row in routes_df.iterrows():
        rc = str(row["route_code"])
        sub = valid_preds[valid_preds["route_code"] == rc].sort_values("target_time")
        dates_map: dict[str, list[int]] = {}
        for dt_str, grp in sub.groupby("date_str", sort=True):
            dates_map[str(dt_str)] = sorted({int(h) for h in grp["hour_int"].tolist()})
        dates_sorted = sorted(dates_map.keys())
        default_date = dates_sorted[-1] if dates_sorted else None
        # Choose a busy evening/peak reading on the default date if available, else the last hour.
        default_hour = None
        peak_time = None
        if len(sub):
            served_col = "served" if "served" in sub.columns else "target"
            peak_row = sub.loc[sub[served_col].idxmax()]
            peak_time = {
                "date": peak_row["target_time"].strftime("%Y-%m-%d"),
                "hour": int(peak_row["target_time"].hour),
                "target_time": peak_row["target_time"].isoformat(),
                "minutes": float(peak_row[served_col]),
            }
            if default_date and dates_map.get(default_date):
                hrs = dates_map[default_date]
                default_hour = 18 if 18 in hrs else hrs[-1]

        routes_out.append({
            "route_code": rc,
            "label_short": str(row.get("label_short", rc)),
            "label_full": str(row.get("label_full", rc)),
            "median_distance_km": float(row["median_distance_km"]) if pd.notna(row.get("median_distance_km")) else 10.0,
            "min_date": dates_sorted[0] if dates_sorted else None,
            "max_date": dates_sorted[-1] if dates_sorted else None,
            "default_date": default_date,
            "default_hour": default_hour,
            "peak_moment": peak_time,
            "available_hours_by_date": dates_map,
        })

    return _json_ok({"routes": routes_out})


async def api_traffic_replay(request: Request) -> Response:
    adir = _artifacts_dir(request)
    bundle = _get_joblib(adir, "traffic_model")
    preds_df = _get_csv(adir, service.ARTIFACT_FILES["traffic_predictions"], parse_dates=("origin", "target_time"))
    history_df = _get_csv(adir, service.ARTIFACT_FILES["traffic_replay_history"], parse_dates=("hour", "obs_ts"))
    routes_df = _get_csv(adir, service.ARTIFACT_FILES["routes"])
    t_res = _get_json(adir, "traffic_results")
    if bundle is None or preds_df is None or routes_df is None:
        return _json_error("Traffic model artifacts are unavailable.", status_code=503)

    route_code = request.query_params.get("route_code", "").strip()
    target_time_raw = request.query_params.get("target_time", "").strip()
    window = request.query_params.get("window", "3d").strip().lower()

    if not route_code:
        route_code = str(routes_df["route_code"].iloc[0])

    route_match = routes_df[routes_df["route_code"] == route_code]
    if len(route_match) == 0:
        return _json_error(f"Unknown Bangalore route: {route_code!r}", status_code=400)
    route_row = route_match.iloc[0]
    dist_km = float(route_row["median_distance_km"]) if pd.notna(route_row.get("median_distance_km")) else 10.0

    tz = str(bundle.get("timezone", DATA_TIMEZONE))
    sub = preds_df.dropna(subset=["target_time"]).copy()
    sub["target_time"] = pd.to_datetime(sub["target_time"], errors="coerce")
    sub = sub.dropna(subset=["target_time"])
    if sub["target_time"].dt.tz is not None:
        sub["target_time"] = sub["target_time"].dt.tz_convert(tz).dt.tz_localize(None)
    sub = sub[sub["route_code"] == route_code].sort_values("target_time")
    if len(sub) == 0:
        return _json_error(f"No stored replay readings found for route {route_code!r}.", status_code=404)

    if target_time_raw:
        try:
            target_ts = normalize_local_timestamp(target_time_raw, tz=tz)
        except ValueError:
            return _json_error(f"Invalid target_time: {target_time_raw!r}", status_code=400)
    else:
        target_ts = sub["target_time"].iloc[-1]

    # If exact timestamp isn't stored, prefer the same date+hour, then nearest reading on the same date.
    if len(sub[sub["target_time"] == target_ts]) == 0:
        same_day = sub[sub["target_time"].dt.date == target_ts.date()]
        if len(same_day) > 0:
            same_hour = same_day[same_day["target_time"].dt.hour == target_ts.hour]
            pool = same_hour if len(same_hour) > 0 else same_day
            nearest_idx = (pool["target_time"] - target_ts).abs().idxmin()
            target_ts = pool.loc[nearest_idx, "target_time"]
        else:
            return _json_error(f"No stored replay reading for route {route_code} at {target_ts}.", status_code=404)

    try:
        replay = await _run_in_inference_pool(
            request,
            service.replay_traffic_moment,
            bundle,
            preds_df,
            route_code,
            target_ts,
            dist_km,
            lookback_hours=12,
            history_df=history_df,
        )
    except ValueError as exc:
        return _json_error(str(exc), status_code=400)

    hist_records = [
        {
            "time": pd.Timestamp(r["time"]).isoformat(),
            "hour_label": pd.Timestamp(r["time"]).strftime("%H:%M"),
            "minutes": float(r["minutes"]) if pd.notna(r["minutes"]) else None,
            "observed": bool(r["observed"]) if "observed" in r.index else pd.notna(r["minutes"]),
        }
        for _, r in replay["history"].iterrows()
    ]

    # Expert multi-week comparison series ending at target_ts.
    window_days = {"3d": 3, "1w": 7, "2w": 14, "8w": 56}.get(window, 3)
    start_ts = target_ts - pd.Timedelta(days=window_days)
    win_df = sub[(sub["target_time"] >= start_ts) & (sub["target_time"] <= target_ts)].copy()
    # Downsample gracefully if 8w (> 300 points) to keep SVG snappy while preserving peaks.
    if len(win_df) > 240:
        step = max(1, len(win_df) // 240)
        win_df = win_df.iloc[::step]

    model_cols = [
        c for c in ("served", "persistence", "typical_by_hour", "ensemble_l1", "hist_gbm_l1", "lightgbm_l1", "lightgbm")
        if c in win_df.columns
    ]
    series_rows = []
    for _, r in win_df.iterrows():
        item: dict[str, Any] = {
            "time": pd.Timestamp(r["target_time"]).isoformat(),
            "actual": float(r["target"]) if pd.notna(r["target"]) else None,
        }
        for mc in model_cols:
            item[mc] = float(r[mc]) if pd.notna(r[mc]) else None
        series_rows.append(item)

    # Enrich drivers with plain-English feature labels.
    drivers_out = []
    for d in replay["drivers"]:
        feat = str(d.get("feature", ""))
        drivers_out.append({
            "feature": feat,
            "label": codebook.traffic_feature_label(feat),
            "value": d.get("value"),
            "shap_impact": float(d.get("shap_impact", 0.0)),
        })

    # Find highest-congestion hour on the current date for "Jump to peak hour".
    day_sub = sub[sub["target_time"].dt.date == target_ts.date()]
    served_col = "served" if "served" in day_sub.columns else "target"
    day_peak_hour = int(day_sub.loc[day_sub[served_col].idxmax(), "target_time"].hour) if len(day_sub) else int(target_ts.hour)

    return _json_ok({
        "route_code": route_code,
        "label_short": str(route_row.get("label_short", route_code)),
        "label_full": str(route_row.get("label_full", route_code)),
        "distance_km": dist_km,
        "target_time": replay["target_time"].isoformat(),
        "origin_time": replay["origin_time"].isoformat(),
        "timezone": replay.get("timezone", tz),
        "horizon_minutes": replay.get("horizon_minutes"),
        "date": replay["target_time"].strftime("%Y-%m-%d"),
        "hour": int(replay["target_time"].hour),
        "day_of_week": int(replay["target_time"].day_of_week),
        "day_peak_hour": day_peak_hour,
        "predicted_minutes": replay["predicted_minutes"],
        "interval_90pct": replay["interval_90pct"],
        "actual_minutes": replay["actual_minutes"],
        "persistence_minutes": replay["persistence_minutes"],
        "typical_minutes": replay["typical_minutes"],
        "free_flow_minutes": replay["free_flow_minutes"],
        "delay_index": replay["delay_index"],
        "status": replay["status"],
        "history": hist_records,
        "recent_durations_168h": replay.get("recent_durations_168h", []),
        "drivers": drivers_out,
        "why_sentences": replay["why_sentences"],
        "served_model": t_res.get("served_model") if isinstance(t_res, dict) else "lightgbm_l1_cat",
        "expert_window": window,
        "expert_models": model_cols,
        "expert_series": series_rows,
        "shap_global": t_res.get("shap_global_mean_abs", {}) if isinstance(t_res, dict) else {},
    })


async def api_traffic_profile(request: Request) -> Response:
    adir = _artifacts_dir(request)
    prof_df = _get_csv(adir, service.ARTIFACT_FILES["traffic_profile"])
    if prof_df is None:
        return _json_error("Traffic profile (`traffic_profile.csv`) is not available yet.", status_code=503)

    route_code = request.query_params.get("route_code", "").strip()
    if route_code:
        sub = prof_df[prof_df["route_code"] == route_code]
    else:
        sub = prof_df
    if len(sub) == 0:
        return _json_error(f"No usual-pattern profile found for route {route_code!r}.", status_code=404)

    cells = [
        {
            "dow": int(r["dow"]),
            "hour": int(r["hour"]),
            "median_minutes": float(r["median_minutes"]),
            "mean_minutes": float(r["mean_minutes"]),
            "n": int(r["n"]),
        }
        for _, r in sub.iterrows()
    ]
    return _json_ok({"route_code": route_code, "cells": cells})


async def api_traffic_forecast(request: Request) -> Response:
    limited = _enforce_rate_limit(request, "traffic_forecast")
    if limited is not None:
        return limited

    adir = _artifacts_dir(request)
    bundle = _get_joblib(adir, "traffic_model")
    if bundle is None:
        return _json_error("Traffic model artifact is unavailable.", status_code=503)

    try:
        payload = await _read_json_dict(request)
    except _PayloadTooLargeError as exc:
        return _json_error(str(exc), status_code=413)
    except (ValueError, TypeError) as exc:
        return _json_error(str(exc), status_code=400)

    route_code_in = str(payload.get("route_code", ""))
    route_dists = bundle.get("route_distances") or {}
    if "distance_km" in payload and payload["distance_km"] is not None and str(payload["distance_km"]).strip() != "":
        raw_dist = payload["distance_km"]
    elif route_code_in in route_dists:
        raw_dist = float(route_dists[route_code_in])
    else:
        raw_dist = 10.0

    try:
        out = await _run_in_inference_pool(
            request,
            service.forecast_from_text,
            bundle=bundle,
            route_code=route_code_in,
            durations_text=str(payload.get("durations_text", "")),
            last_hour=str(payload.get("last_hour", "2026-11-18 17:00")),
            distance_km=float(raw_dist),
            top_drivers=int(payload.get("top_drivers", 5)),
        )
    except (ValueError, TypeError) as exc:
        return _json_error(str(exc), status_code=400)

    ff = float(bundle["free_flow"][str(payload.get("route_code"))])
    delay = float(out["delay_index"])
    status_name = "Smooth" if delay < 1.3 else ("Slowing" if delay < 1.7 else "Heavy")
    drivers_out = [
        {
            "feature": str(d.get("feature", "")),
            "label": codebook.traffic_feature_label(str(d.get("feature", ""))),
            "value": d.get("value"),
            "shap_impact": float(d.get("shap_impact", 0.0)),
        }
        for d in out["drivers"]
    ]
    return _json_ok({
        **out,
        "status": status_name,
        "free_flow_minutes": ff,
        "drivers": drivers_out,
        "why_sentences": service.explain_traffic_in_words(out["drivers"]),
    })


async def api_crash_metadata(request: Request) -> Response:
    adir = _artifacts_dir(request)
    bundle = _get_joblib(adir, "crash_model")
    c_res = _get_json(adir, "crash_results")
    if bundle is None:
        return _json_error(
            "Crash severity model artifact is unavailable. Run `python -m citypulse.train_crash` first.",
            status_code=503,
        )

    corridors = []
    for section_name, spec in service.get_corridor_specs().items():
        corridors.append({
            "section": section_name,
            "tag": spec["csv_tag"],
            "min_km": spec["min_km"],
            "max_km": spec["max_km"],
            "default_km": spec["default_km"],
        })

    fields: dict[str, dict[str, Any]] = {}
    for col in bundle["cats"]:
        raw_codes = list(bundle["categories"].get(col, []))
        options = [
            {
                "code": code,
                "label": codebook.format_crash_value(col, code),
                "documented": codebook.is_documented_code(col, code),
            }
            for code in raw_codes
        ]
        fields[col] = {
            "label": codebook.crash_column_label(col),
            "options": options,
        }

    presets = []
    for title, spec in codebook.CRASH_PRESETS.items():
        section = spec["section"]
        corr = service.get_corridor_specs().get(section)
        presets.append({
            "slug": _slugify_preset(title),
            "title": title,
            "section": section,
            "corridor_tag": corr["csv_tag"] if corr else "nh2",
            "values": dict(spec["values"]),
        })

    fatal_meta = c_res.get("fatal_risk", {}) if isinstance(c_res, dict) else {}
    return _json_ok({
        "corridors": corridors,
        "fields": fields,
        "presets": presets,
        "threshold": float(bundle["threshold"]),
        "prevalence": float(fatal_meta.get("test_fatal_prevalence", 0.0906)),
        "served_model": fatal_meta.get("selected_binary_model", {}).get("model", "voting_ensemble"),
        "brier_diff": fatal_meta.get("brier_diff_calibrated_minus_baseline"),
        "codebook_source": codebook.CODEBOOK_SOURCE,
    })


async def api_crash_score(request: Request) -> Response:
    limited = _enforce_rate_limit(request, "crash_score")
    if limited is not None:
        return limited

    adir = _artifacts_dir(request)
    bundle = _get_joblib(adir, "crash_model")
    c_res = _get_json(adir, "crash_results")
    if bundle is None:
        return _json_error("Crash severity model artifact is unavailable.", status_code=503)

    try:
        payload = await _read_json_dict(request)
    except _PayloadTooLargeError as exc:
        return _json_error(str(exc), status_code=413)
    except (ValueError, TypeError) as exc:
        return _json_error(str(exc), status_code=400)

    try:
        out = await _run_in_inference_pool(
            request,
            service.score_crash,
            bundle,
            payload,
            top_drivers=int(payload.get("top_drivers", 6)),
        )
    except (ValueError, TypeError) as exc:
        return _json_error(str(exc), status_code=400)

    fatal_meta = c_res.get("fatal_risk", {}) if isinstance(c_res, dict) else {}
    prevalence = fatal_meta.get("test_fatal_prevalence")
    fold_stability = fatal_meta.get("shap_fold_stability", [])
    band = service.risk_band(out["fatal_risk_probability"], out["threshold"], prevalence=prevalence)
    factors = service.explain_crash_in_words(out["drivers"], max_items=4, fold_stability=fold_stability)

    section_name = out.get("section")
    corridor_tag = None
    if section_name and section_name in service.get_corridor_specs():
        corridor_tag = service.get_corridor_specs()[section_name]["csv_tag"]

    stab_map = {str(r["feature"]): r for r in fold_stability if isinstance(r, dict) and "feature" in r}
    drivers_out = []
    for d in out["drivers"]:
        feat = str(d.get("feature", ""))
        raw_val = d.get("value")
        val_label = codebook.format_crash_feature_value(feat, raw_val)
        srow = stab_map.get(feat)
        top_k_folds = str(srow.get("top_k_folds", "")) if srow else None
        is_stable = None
        if top_k_folds and "/" in top_k_folds:
            ns, ds = top_k_folds.split("/", 1)
            try:
                is_stable = int(ns) == int(ds)
            except ValueError:
                is_stable = None
        drivers_out.append({
            "feature": feat,
            "label": codebook.crash_column_label(feat),
            "value": raw_val,
            "value_label": val_label,
            "shap_impact": float(d.get("shap_impact", 0.0)),
            "top_k_folds": top_k_folds,
            "is_stable": is_stable,
        })

    return _json_ok({
        **out,
        "corridor_tag": corridor_tag,
        "band": band,
        "factor_items": factors,
        "drivers": drivers_out,
        "expert": {
            "served_model": fatal_meta.get("selected_binary_model", {}).get("model", "voting_ensemble"),
            "brier_uncalibrated": fatal_meta.get("brier_uncalibrated"),
            "brier_calibrated": fatal_meta.get("brier_sigmoid_calibrated"),
            "brier_diff": fatal_meta.get("brier_diff_calibrated_minus_baseline"),
            "shap_global": fatal_meta.get("shap_global_mean_abs_fatal_risk", {}),
            "shap_fold_stability": fatal_meta.get("shap_fold_stability", {}),
        },
    })


async def api_hotspots(request: Request) -> Response:
    adir = _artifacts_dir(request)
    tag = request.path_params.get("tag", "").lower().strip()
    section_match = None
    for sec, spec in service.get_corridor_specs().items():
        if spec["csv_tag"] == tag:
            section_match = sec
            break
    if section_match is None:
        return _json_error(f"Unknown highway tag {tag!r}. Use 'nh9' or 'nh2'.", status_code=404)

    c_res = _get_json(adir, "crash_results")
    bins_name = service.hotspot_bins_filename(section_match)
    segs_name = service.hotspot_segments_filename(section_match)
    bins_df = _get_csv(adir, bins_name) if bins_name else None
    segs_df = _get_csv(adir, segs_name) if segs_name else None
    if c_res is None or bins_df is None:
        return _json_error("Highway hotspot artifacts are unavailable.", status_code=503)

    hs_all = c_res.get("hotspots", {})
    hs_sec = hs_all.get(section_match, {})
    bins_records = [
        {
            "start_km": float(r["start_km"]),
            "end_km": float(r["end_km"]),
            "km": round(float(r["start_km"])),
            "crashes": int(r["crashes"]),
            "severe": int(r["severe"]),
            "severe_rate": float(r["severe_rate"]),
            "severe_rate_low95": float(r["severe_rate_low95"]),
            "above_corridor_severe_rate": bool(r["above_corridor_severe_rate"]),
        }
        for _, r in bins_df.sort_values("start_km").iterrows()
    ]
    segs_records = (
        [
            {
                "start_km": float(r["start_km"]),
                "end_km": float(r["end_km"]),
                "length_km": float(r["length_km"]),
                "crashes": int(r["crashes"]),
                "severe": int(r["severe"]),
                "severe_rate": float(r["severe_rate"]),
                "severe_rate_low95": float(r["severe_rate_low95"]),
            }
            for _, r in segs_df.iterrows()
        ]
        if segs_df is not None
        else []
    )

    # Also return compact summary for the other corridor so Expert multiple-testing compares both cleanly.
    all_testing = {
        sec: {
            "tag": service.get_corridor_specs()[sec]["csv_tag"],
            "corridor_summary": hs_all.get(sec, {}).get("corridor_summary", {}),
            "severity_permutation_test": hs_all.get(sec, {}).get("fixed_1km_bins", {}).get("severity_permutation_test", {}),
            "stability_top10": hs_all.get(sec, {}).get("fixed_1km_bins", {}).get("stability_top10", []),
        }
        for sec in service.get_corridor_specs()
        if sec in hs_all
    }

    return _json_ok({
        "tag": tag,
        "section": section_match,
        "corridor_spec": service.get_corridor_specs()[section_match],
        "corridor_summary": hs_sec.get("corridor_summary", {}),
        "fixed_1km_bins": hs_sec.get("fixed_1km_bins", {}),
        "dbscan_stability": hs_sec.get("stability", []),
        "bins": bins_records,
        "segments": segs_records,
        "all_corridors_audit": all_testing,
        "coordinates_present_columns": c_res.get("coordinates_present_columns", []),
    })


async def serve_spa(request: Request) -> Response:
    index_path = FRONTEND_DIR / "index.html"
    if not index_path.exists():
        return JSONResponse({"error": "frontend/index.html not found"}, status_code=404)
    return FileResponse(index_path, media_type="text/html; charset=utf-8")


async def api_not_found(request: Request) -> Response:
    return _json_error(f"Unknown API endpoint: {request.url.path}", status_code=404)


def create_app(
    artifacts_dir: Path | None = None,
    max_body_bytes: int = DEFAULT_MAX_BODY_BYTES,
    inference_rate_limit: int = DEFAULT_INFERENCE_RATE_LIMIT,
    inference_rate_window: float = DEFAULT_INFERENCE_RATE_WINDOW,
    max_inference_workers: int = DEFAULT_INFERENCE_WORKERS,
) -> Starlette:
    """Create the CityPulse Starlette ASGI application."""
    routes: list = [
        Route("/api/v1/health", api_health, methods=["GET"]),
        Route("/api/v1/ready", api_ready, methods=["GET"]),
        Route("/api/v1/summary", api_summary, methods=["GET"]),
        Route("/api/v1/traffic/routes", api_traffic_routes, methods=["GET"]),
        Route("/api/v1/traffic/replay", api_traffic_replay, methods=["GET"]),
        Route("/api/v1/traffic/profile", api_traffic_profile, methods=["GET"]),
        Route("/api/v1/traffic/forecast", api_traffic_forecast, methods=["POST"]),
        Route("/api/v1/crash/metadata", api_crash_metadata, methods=["GET"]),
        Route("/api/v1/crash/score", api_crash_score, methods=["POST"]),
        Route("/api/v1/hotspots/{tag:str}", api_hotspots, methods=["GET"]),
        Route("/api/{rest:path}", api_not_found),
    ]
    if ASSETS_DIR.exists():
        routes.append(Mount("/assets", app=StaticFiles(directory=str(ASSETS_DIR)), name="assets"))

    # Serve the SPA shell for all 5 frontend routes.
    for spa_path in ("/", "/traffic", "/crash-triage", "/stretches", "/help"):
        routes.append(Route(spa_path, serve_spa, methods=["GET"]))

    @asynccontextmanager
    async def _lifespan(app_instance: Starlette):
        yield
        executor = getattr(app_instance.state, "inference_executor", None)
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)
            app_instance.state.inference_executor = None

    app = Starlette(routes=routes, lifespan=_lifespan)
    if artifacts_dir is not None:
        app.state.artifacts_dir = artifacts_dir
    app.state.max_body_bytes = int(max_body_bytes)
    app.state.max_inference_workers = max(1, int(max_inference_workers))
    app.state.rate_limiter = _SlidingWindowRateLimiter(
        max_requests=inference_rate_limit,
        window_seconds=inference_rate_window,
    )
    app.state.inference_executor = ThreadPoolExecutor(
        max_workers=app.state.max_inference_workers,
        thread_name_prefix="citypulse-infer",
    )
    return app


app = create_app()
