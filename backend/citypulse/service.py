"""Backend service facade for CityPulse frontends and API adapters (see FRONTEND_SPEC.md).

Centralizes artifact paths, readiness/health checks, past-moment replay, plain-English
explanations, risk-band mapping, and validated prediction calls.
"""
from __future__ import annotations

import json
import logging
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from . import codebook, explain, paths, predict
from . import crash_data as cd
from .traffic_data import DATA_TIMEZONE, normalize_local_timestamp
from .traffic_features import build_features

_LOG = logging.getLogger(__name__)

ARTIFACT_FILES = {
    "traffic_results": "traffic_results.json",
    "traffic_model": "traffic_model.joblib",
    "traffic_predictions": "traffic_test_predictions.csv",
    "traffic_replay_history": "traffic_replay_history.csv",
    "traffic_profile": "traffic_profile.csv",
    "routes": "routes.csv",
    "crash_results": "severity_results.json",
    "crash_model": "severity_model.joblib",
    "hotspots_bins_nh9": "hotspots_bins_nh9.csv",
    "hotspots_bins_nh2": "hotspots_bins_nh2.csv",
}

CORE_TRAFFIC_KEYS = (
    "traffic_results",
    "traffic_model",
    "traffic_predictions",
    "traffic_profile",
    "routes",
)
CORE_CRASH_KEYS = (
    "crash_results",
    "crash_model",
    "hotspots_bins_nh9",
    "hotspots_bins_nh2",
)

# Cache artifact structural validation by (path, mtime_ns, size) so readiness probes stay fast.
_VALIDATION_CACHE: dict[str, tuple[tuple[int, int], bool, str | None, dict[str, Any]]] = {}


def artifact_path(name: str, artifacts_dir: Path | None = None) -> Path:
    base = artifacts_dir if artifacts_dir is not None else paths.ARTIFACTS
    return base / name


def file_signature(path: Path) -> tuple[int, int] | None:
    """Return (mtime_ns, size) for cache invalidation, or None if missing."""
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def load_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def load_csv(path: Path, parse_dates: tuple[str, ...] | None = None) -> pd.DataFrame | None:
    try:
        return pd.read_csv(path, parse_dates=list(parse_dates) if parse_dates else None)
    except (OSError, ValueError, pd.errors.ParserError, pd.errors.EmptyDataError):
        return None


def load_joblib(path: Path) -> dict[str, Any] | None:
    try:
        return joblib.load(path)
    except (OSError, ValueError, TypeError, EOFError, KeyError, AttributeError, ModuleNotFoundError) as exc:
        _LOG.warning("Failed to load joblib artifact %s: %s: %s", path, type(exc).__name__, exc)
        return None


def get_corridor_specs() -> dict[str, cd.CorridorSpec]:
    return cd.CORRIDOR_SPECS


def hotspot_bins_filename(section: str) -> str | None:
    spec = cd.CORRIDOR_SPECS.get(section)
    return f"hotspots_bins_{spec['csv_tag']}.csv" if spec else None


def hotspot_segments_filename(section: str) -> str | None:
    spec = cd.CORRIDOR_SPECS.get(section)
    return f"hotspots_{spec['csv_tag']}.csv" if spec else None


def _validate_artifact(key: str, path: Path) -> tuple[bool, str | None, dict[str, Any]]:
    """Validate that an artifact exists, loads cleanly, and exposes the expected schema/model contract."""
    sig = file_signature(path)
    cache_key = f"{key}:{path}"
    if sig is None:
        _VALIDATION_CACHE.pop(cache_key, None)
        return False, "missing", {}
    cached = _VALIDATION_CACHE.get(cache_key)
    if cached is not None and cached[0] == sig:
        return cached[1], cached[2], cached[3]

    ok = False
    err: str | None = None
    meta: dict[str, Any] = {}

    if key == "traffic_results":
        data = load_json(path)
        if isinstance(data, dict) and isinstance(data.get("served_model"), str) and isinstance(data.get("final_test"), dict):
            ok = True
            meta["served_traffic_model"] = data.get("served_model")
        else:
            err = "invalid traffic_results.json structure"
    elif key == "traffic_model":
        bundle = load_joblib(path)
        if (
            isinstance(bundle, dict)
            and hasattr(bundle.get("model"), "predict")
            and isinstance(bundle.get("features"), list)
            and len(bundle["features"]) > 0
            and isinstance(bundle.get("routes"), list)
            and len(bundle["routes"]) > 0
            and isinstance(bundle.get("free_flow"), dict)
            and isinstance(bundle.get("interval"), (list, tuple))
            and len(bundle["interval"]) == 2
            and isinstance(bundle.get("horizon"), int)
            and not isinstance(bundle.get("horizon"), bool)
        ):
            ok = True
        else:
            err = "invalid traffic_model.joblib bundle"
    elif key == "traffic_predictions":
        df = load_csv(path, parse_dates=("origin", "target_time"))
        req = {"route_code", "origin", "target_time", "target"}
        if df is not None and len(df) > 0 and req.issubset(df.columns) and df["target_time"].notna().any():
            ok = True
        else:
            err = "invalid traffic_test_predictions.csv schema or empty"
    elif key == "traffic_replay_history":
        df = load_csv(path, parse_dates=("hour", "obs_ts"))
        req = {"route_code", "hour", "duration"}
        if df is not None and len(df) > 0 and req.issubset(df.columns):
            ok = True
        else:
            err = "invalid traffic_replay_history.csv schema or empty"
    elif key == "traffic_profile":
        df = load_csv(path)
        req = {"route_code", "dow", "hour", "median_minutes", "mean_minutes", "n"}
        if df is not None and len(df) > 0 and req.issubset(df.columns):
            ok = True
        else:
            err = "invalid traffic_profile.csv schema or empty"
    elif key == "routes":
        df = load_csv(path)
        req = {"route_code", "label_short", "label_full"}
        if df is not None and len(df) > 0 and req.issubset(df.columns):
            ok = True
        else:
            err = "invalid routes.csv schema or empty"
    elif key == "crash_results":
        data = load_json(path)
        if isinstance(data, dict) and isinstance(data.get("fatal_risk"), dict) and isinstance(data.get("hotspots"), dict):
            ok = True
            meta["served_crash_model"] = data.get("fatal_risk", {}).get("selected_binary_model", {}).get("model")
        else:
            err = "invalid severity_results.json structure"
    elif key == "crash_model":
        bundle = load_joblib(path)
        thr = bundle.get("threshold") if isinstance(bundle, dict) else None
        if (
            isinstance(bundle, dict)
            and hasattr(bundle.get("fatal_model"), "predict_proba")
            and isinstance(bundle.get("cats"), list)
            and isinstance(bundle.get("nums"), list)
            and isinstance(bundle.get("categories"), dict)
            and isinstance(thr, (int, float))
            and not isinstance(thr, bool)
            and math.isfinite(float(thr))
        ):
            ok = True
        else:
            err = "invalid severity_model.joblib bundle"
    elif key in ("hotspots_bins_nh9", "hotspots_bins_nh2"):
        df = load_csv(path)
        req = {"start_km", "end_km", "crashes", "severe", "severe_rate", "severe_rate_low95", "above_corridor_severe_rate"}
        if df is not None and len(df) > 0 and req.issubset(df.columns):
            ok = True
        else:
            err = f"invalid {path.name} schema or empty"
    else:
        ok = True

    _VALIDATION_CACHE[cache_key] = (sig, ok, err, meta)
    return ok, err, meta


def health_status(artifacts_dir: Path | None = None) -> dict[str, Any]:
    """Validate backend artifact presence, loadability, and structure for health and readiness checks."""
    base = artifacts_dir if artifacts_dir is not None else paths.ARTIFACTS
    valid_map: dict[str, bool] = {}
    served_traffic: str | None = None
    served_crash: str | None = None
    missing: list[str] = []
    invalid: list[str] = []
    artifact_details: dict[str, dict[str, Any]] = {}

    core_keys = CORE_TRAFFIC_KEYS + CORE_CRASH_KEYS
    for key, fname in ARTIFACT_FILES.items():
        fp = base / fname
        exists = fp.exists()
        ok, err, meta = _validate_artifact(key, fp) if exists else (False, "missing", {})
        valid_map[key] = ok
        if meta.get("served_traffic_model") is not None:
            served_traffic = str(meta["served_traffic_model"])
        if meta.get("served_crash_model") is not None:
            served_crash = str(meta["served_crash_model"])
        if key in core_keys:
            if not exists:
                missing.append(fname)
            elif not ok:
                invalid.append(fname)

        if exists:
            try:
                st = fp.stat()
                artifact_details[fname] = {
                    "exists": True,
                    "valid": ok,
                    "error": err,
                    "size_kb": round(st.st_size / 1024.0, 1),
                    "updated_at": datetime.fromtimestamp(st.st_mtime, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                }
            except OSError:
                artifact_details[fname] = {"exists": True, "valid": ok, "error": err, "size_kb": None, "updated_at": None}
        else:
            artifact_details[fname] = {"exists": False, "valid": False, "error": "missing", "size_kb": None, "updated_at": None}

    traffic_ready = all(valid_map[k] for k in CORE_TRAFFIC_KEYS)
    crash_ready = all(valid_map[k] for k in CORE_CRASH_KEYS)
    return {
        "artifacts_dir": str(base),
        "traffic_ready": traffic_ready,
        "crash_ready": crash_ready,
        "all_ready": traffic_ready and crash_ready,
        "served_traffic_model": served_traffic,
        "served_crash_model": served_crash,
        "missing_artifacts": missing,
        "invalid_artifacts": invalid,
        "artifact_details": artifact_details,
    }


def forecast_from_text(
    bundle: dict[str, Any],
    route_code: str,
    durations_text: str,
    last_hour: str,
    distance_km: float,
    top_drivers: int = 5,
) -> dict[str, Any]:
    """Parse user duration text and run validated 1-hour-ahead traffic forecast with local SHAP."""
    durations = predict.parse_durations_input(durations_text)
    return predict.forecast_traffic(bundle, route_code, durations, last_hour, distance_km, top_drivers=top_drivers)


def score_crash(bundle: dict[str, Any], inputs: dict[str, Any], top_drivers: int = 5) -> dict[str, Any]:
    """Run validated calibrated post-crash Fatal-risk scoring with local SHAP."""
    return predict.predict_fatal_risk(bundle, inputs, top_drivers=top_drivers)


def risk_band(prob: float, threshold: float, prevalence: float | None = None) -> dict[str, Any]:
    """Map calibrated Fatal-risk probability to a 3-level plain-English screening band covering [0, 1]."""
    p = max(0.0, min(1.0, float(prob)))
    thr = max(1e-6, min(1.0, float(threshold)))
    high_cut = max(thr * 1.6, 0.14)
    prev = float(prevalence) if prevalence is not None else None
    if p >= high_cut:
        level = "High"
        tone = "high"
        display_label = "High risk"
    elif p >= thr:
        level = "Elevated"
        tone = "elevated"
        # Distinguish recall-priority alerts that still sit below the highway average.
        display_label = "Priority screen" if (prev is not None and p < prev) else "Elevated"
    else:
        level = "Low"
        tone = "low"
        display_label = "Low"

    per_100 = round(p * 100)
    per_100_exact = round(p * 100.0, 1)
    base_per_100 = round(prev * 100) if prev is not None else None
    base_per_100_exact = round(prev * 100.0, 1) if prev is not None else None

    if prev is None:
        relative_to_average = None
    elif p >= prev * 1.1:
        relative_to_average = "above"
    elif p >= prev * 0.85:
        relative_to_average = "near"
    else:
        relative_to_average = "below"

    threshold_note = None
    if prev is not None and thr <= p < prev:
        threshold_note = (
            f"Flagged because {per_100_exact:.1f}% crosses the recall-focused screening cut-off "
            f"({thr * 100:.1f}%), even though it remains near the {base_per_100_exact:.1f}% highway average."
        )

    triage_action = (
        "Flag for priority emergency response screening."
        if p >= thr
        else "Below the priority screening cut-off; follow standard response checks."
    )
    return {
        "level": level,
        "display_label": display_label,
        "tone": tone,
        "probability": p,
        "per_100": per_100,
        "per_100_exact": per_100_exact,
        "baseline_per_100": base_per_100,
        "baseline_per_100_exact": base_per_100_exact,
        "relative_to_average": relative_to_average,
        "threshold_note": threshold_note,
        "alert": p >= thr,
        "threshold": thr,
        "high_cutoff": high_cut,
        "triage_action": triage_action,
    }


def explain_traffic_in_words(drivers: list[dict[str, Any]], max_items: int = 3) -> list[str]:
    """Convert top traffic SHAP drivers into concise plain-English bullet sentences."""
    sentences: list[str] = []
    seen_labels: set[str] = set()
    for d in drivers:
        label = codebook.traffic_feature_label(str(d.get("feature", "")))
        if label in seen_labels:
            continue
        seen_labels.add(label)
        impact = float(d.get("shap_impact", 0.0))
        if abs(impact) < 0.05:
            continue
        val = d.get("value")
        val_txt = f" ({val:.0f} min)" if isinstance(val, (int, float)) and "dur_" in str(d.get("feature", "")) else ""
        direction = "pushed the estimate up" if impact > 0 else "pulled the estimate down"
        sentences.append(f"The **{label}**{val_txt} {direction} by about **{abs(impact):.1f} min**.")
        if len(sentences) >= max_items:
            break
    if not sentences:
        sentences.append("No single factor dominated; the forecast stays close to the route's typical travel time.")
    return sentences


def explain_crash_in_words(
    drivers: list[dict[str, Any]],
    max_items: int = 4,
    fold_stability: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Convert top crash SHAP drivers into plain-English up/down factor items using verified codebook labels."""
    stab_map: dict[str, dict[str, Any]] = {}
    if isinstance(fold_stability, list):
        for row in fold_stability:
            if isinstance(row, dict) and "feature" in row:
                stab_map[str(row["feature"])] = row

    items: list[dict[str, Any]] = []
    for d in drivers[:max_items]:
        feat = str(d.get("feature", ""))
        impact = float(d.get("shap_impact", 0.0))
        col_label = codebook.crash_column_label(feat)
        val_label = codebook.format_crash_feature_value(feat, d.get("value"))
        effect = "Raised risk" if impact >= 0 else "Lowered risk"
        srow = stab_map.get(feat)
        top_k_folds = str(srow.get("top_k_folds", "")) if srow else None
        is_stable = None
        if top_k_folds and "/" in top_k_folds:
            num_s, den_s = top_k_folds.split("/", 1)
            try:
                is_stable = int(num_s) == int(den_s)
            except ValueError:
                is_stable = None
        item: dict[str, Any] = {
            "feature": feat,
            "direction": "up" if impact >= 0 else "down",
            "effect": effect,
            "text": f"**{col_label}** ({val_label}) {effect.lower()} relative to an average crash.",
        }
        if top_k_folds is not None:
            item["top_k_folds"] = top_k_folds
            item["is_stable"] = is_stable
        items.append(item)
    return items


def _build_replay_history_series(
    route_code: str,
    origin: pd.Timestamp,
    preds_sub: pd.DataFrame,
    history_df: pd.DataFrame | None,
    lookback_hours: int = 12,
    max_fill_hours: int = 168,
) -> tuple[pd.DataFrame, list[float | None]]:
    """Build gap-preserving hourly history ending at `origin` for chart display and custom fill."""
    end_grid = origin.ceil("h")
    start_grid = end_grid - pd.Timedelta(hours=max(max_fill_hours, lookback_hours) - 1)
    full_grid = pd.date_range(start_grid, end_grid, freq="h")

    obs_by_grid: dict[pd.Timestamp, tuple[pd.Timestamp, float]] = {}
    if history_df is not None and len(history_df) > 0 and {"route_code", "hour", "duration"}.issubset(history_df.columns):
        hsub = history_df[history_df["route_code"] == route_code].copy()
        hsub["hour"] = pd.to_datetime(hsub["hour"], errors="coerce")
        if "obs_ts" in hsub.columns:
            hsub["obs_ts"] = pd.to_datetime(hsub["obs_ts"], errors="coerce")
        else:
            hsub["obs_ts"] = hsub["hour"]
        hsub = hsub[(hsub["hour"] >= start_grid) & (hsub["hour"] <= end_grid)]
        for _, hr in hsub.iterrows():
            obs_t = hr["obs_ts"] if pd.notna(hr["obs_ts"]) else hr["hour"]
            if pd.notna(hr["duration"]) and pd.notna(obs_t) and obs_t <= origin:
                obs_by_grid[pd.Timestamp(hr["hour"])] = (pd.Timestamp(obs_t), float(hr["duration"]))
    else:
        # Fallback when traffic_replay_history.csv is not supplied (e.g. unit test fixtures).
        if "origin" in preds_sub.columns:
            prior_o = preds_sub.dropna(subset=["origin"]).copy()
            prior_o["origin"] = pd.to_datetime(prior_o["origin"], errors="coerce")
            dur_col = "dur_lag_0" if "dur_lag_0" in prior_o.columns else ("persistence" if "persistence" in prior_o.columns else None)
            if dur_col is not None:
                for _, pr in prior_o[prior_o["origin"] <= origin].iterrows():
                    if pd.notna(pr[dur_col]):
                        ot = pd.Timestamp(pr["origin"])
                        gh = ot.ceil("h")
                        if start_grid <= gh <= end_grid:
                            obs_by_grid[gh] = (ot, float(pr[dur_col]))
        for _, pr in preds_sub[preds_sub["target_time"] <= origin].iterrows():
            if pd.notna(pr["target"]):
                tt = pd.Timestamp(pr["target_time"])
                gh = tt.ceil("h")
                if start_grid <= gh <= end_grid and gh not in obs_by_grid:
                    obs_by_grid[gh] = (tt, float(pr["target"]))

    # Ensure the origin reading itself is represented at `end_grid` if present in `preds_sub`.
    if end_grid not in obs_by_grid and "origin" in preds_sub.columns:
        exact_o = preds_sub[pd.to_datetime(preds_sub["origin"], errors="coerce") == origin]
        if len(exact_o):
            dur_col = "dur_lag_0" if "dur_lag_0" in exact_o.columns else ("persistence" if "persistence" in exact_o.columns else None)
            if dur_col is not None and pd.notna(exact_o.iloc[0][dur_col]):
                obs_by_grid[end_grid] = (origin, float(exact_o.iloc[0][dur_col]))

    records = []
    for gh in full_grid:
        if gh in obs_by_grid:
            obs_t, val = obs_by_grid[gh]
            records.append({"grid_hour": gh, "time": obs_t, "minutes": val, "observed": True})
        else:
            records.append({"grid_hour": gh, "time": gh, "minutes": np.nan, "observed": False})
    grid_df = pd.DataFrame(records)

    # Gap-preserving recent_durations_168h: start at first observed reading within the 168h window,
    # keeping internal gaps as None (never compressing gaps or duplicating persistence).
    fill_slice = grid_df.tail(max_fill_hours).reset_index(drop=True)
    obs_indices = fill_slice.index[fill_slice["observed"]].tolist()
    if obs_indices:
        trimmed = fill_slice.iloc[obs_indices[0]:]
        recent_168: list[float | None] = [
            round(float(v), 1) if pd.notna(v) else None for v in trimmed["minutes"].tolist()
        ]
    else:
        recent_168 = []

    hist_window = grid_df.tail(lookback_hours).reset_index(drop=True)
    return hist_window[["time", "minutes", "observed"]], recent_168


def replay_traffic_moment(
    bundle: dict[str, Any],
    preds_df: pd.DataFrame,
    route_code: str,
    target_time: pd.Timestamp,
    distance_km: float,
    lookback_hours: int = 12,
    history_df: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Replay a stored test forecast and explain the exact same feature row with gap-preserving history."""
    tz = str(bundle.get("timezone", DATA_TIMEZONE))
    target_ts = normalize_local_timestamp(target_time, tz=tz)

    sub = preds_df.dropna(subset=["target_time"]).copy()
    sub["target_time"] = pd.to_datetime(sub["target_time"], errors="coerce")
    sub = sub.dropna(subset=["target_time"])
    if sub["target_time"].dt.tz is not None:
        sub["target_time"] = sub["target_time"].dt.tz_convert(tz).dt.tz_localize(None)
    sub = sub[sub["route_code"] == route_code].sort_values("target_time")
    match = sub[sub["target_time"] == target_ts]
    if len(match) == 0:
        raise ValueError(f"No stored replay reading for route {route_code} at {target_ts}.")
    row = match.iloc[0]

    horizon = int(bundle.get("horizon", 1))
    if "origin" in row.index and pd.notna(row["origin"]):
        origin = normalize_local_timestamp(pd.Timestamp(row["origin"]), tz=tz)
    else:
        origin = target_ts - pd.Timedelta(hours=horizon)

    history, recent_168 = _build_replay_history_series(
        route_code=route_code,
        origin=origin,
        preds_sub=sub,
        history_df=history_df,
        lookback_hours=lookback_hours,
        max_fill_hours=168,
    )

    features = list(bundle["features"])
    if all(f in row.index for f in features):
        # Generate both displayed forecast and SHAP explanation from the EXACT saved feature row.
        feat_dict = {f: (float(row[f]) if pd.notna(row[f]) else np.nan) for f in features}
        feat_dict["route_id"] = int(row["route_id"]) if pd.notna(row["route_id"]) else bundle["routes"].index(route_code)
        feat_row = pd.DataFrame([feat_dict])[features]
        pred_min = float(bundle["model"].predict(feat_row)[0])
        drivers = explain.local_shap_traffic(bundle["model"], feat_row, features, top_k=5)
    else:
        # Fallback for legacy prediction frames without saved features: build gap-preserving grid and
        # derive BOTH prediction and explanation from the same reconstructed feature row.
        if recent_168 and recent_168[-1] is not None:
            idx = pd.date_range(end=origin, periods=len(recent_168), freq="h")
            vals = [float(v) if v is not None else np.nan for v in recent_168]
        else:
            idx = pd.date_range(end=origin, periods=1, freq="h")
            vals = [float(row["persistence"]) if "persistence" in row.index and pd.notna(row["persistence"]) else float(row["target"])]
        frame = pd.DataFrame({"hour": idx, "duration": vals, "distance": float(distance_km), "route_code": route_code})
        feat_row = build_features(frame, horizon=horizon, require_target=False).iloc[[-1]].assign(
            route_id=bundle["routes"].index(route_code)
        )
        pred_min = float(bundle["model"].predict(feat_row[features])[0])
        drivers = explain.local_shap_traffic(bundle["model"], feat_row, features, top_k=5)

    lo = max(0.0, pred_min + float(bundle["interval"][0]))
    hi = max(lo, pred_min + float(bundle["interval"][1]))
    ff = float(bundle["free_flow"][route_code])
    delay = pred_min / ff
    status_idx = 0 if delay < 1.3 else (1 if delay < 1.7 else 2)
    status_name = ["Smooth", "Slowing", "Heavy"][status_idx]
    horizon_min = (
        float(row["horizon_minutes"])
        if "horizon_minutes" in row.index and pd.notna(row["horizon_minutes"])
        else round(float((target_ts - origin).total_seconds() / 60.0), 1)
    )

    return {
        "route_code": route_code,
        "target_time": target_ts,
        "origin_time": origin,
        "timezone": tz,
        "horizon_minutes": horizon_min,
        "predicted_minutes": pred_min,
        "interval_90pct": [lo, hi],
        "actual_minutes": float(row["target"]),
        "persistence_minutes": float(row["persistence"]) if "persistence" in row.index and pd.notna(row["persistence"]) else None,
        "typical_minutes": float(row["typical_by_hour"]) if "typical_by_hour" in row.index and pd.notna(row["typical_by_hour"]) else None,
        "free_flow_minutes": ff,
        "delay_index": delay,
        "status": status_name,
        "history": history,
        "recent_durations_168h": recent_168,
        "drivers": drivers,
        "why_sentences": explain_traffic_in_words(drivers),
    }
