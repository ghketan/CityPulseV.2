"""Backend service facade for CityPulse frontends and API adapters (see FRONTEND_SPEC.md).

Centralizes artifact paths, readiness/health checks, past-moment replay, plain-English
explanations, risk-band mapping, and validated prediction calls.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

from . import codebook, paths, predict
from . import crash_data as cd

_LOG = logging.getLogger(__name__)

ARTIFACT_FILES = {
    "traffic_results": "traffic_results.json",
    "traffic_model": "traffic_model.joblib",
    "traffic_predictions": "traffic_test_predictions.csv",
    "traffic_profile": "traffic_profile.csv",
    "routes": "routes.csv",
    "crash_results": "severity_results.json",
    "crash_model": "severity_model.joblib",
}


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


def health_status(artifacts_dir: Path | None = None) -> dict[str, Any]:
    """Report backend artifact availability and served model names for frontend status indicators."""
    base = artifacts_dir if artifacts_dir is not None else paths.ARTIFACTS
    present = {key: (base / fname).exists() for key, fname in ARTIFACT_FILES.items()}
    traffic_ready = all(present[k] for k in ("traffic_results", "traffic_model", "traffic_predictions", "routes"))
    crash_ready = all(present[k] for k in ("crash_results", "crash_model"))

    t_json = load_json(base / ARTIFACT_FILES["traffic_results"]) if present["traffic_results"] else None
    c_json = load_json(base / ARTIFACT_FILES["crash_results"]) if present["crash_results"] else None
    served_traffic = t_json.get("served_model") if isinstance(t_json, dict) else None
    served_crash = (
        c_json.get("fatal_risk", {}).get("selected_binary_model", {}).get("model")
        if isinstance(c_json, dict)
        else None
    )
    core_keys = ("traffic_results", "traffic_model", "traffic_predictions", "routes", "crash_results", "crash_model")
    missing = [ARTIFACT_FILES[k] for k in core_keys if not present[k]]
    return {
        "artifacts_dir": str(base),
        "traffic_ready": traffic_ready,
        "crash_ready": crash_ready,
        "all_ready": traffic_ready and crash_ready,
        "served_traffic_model": served_traffic,
        "served_crash_model": served_crash,
        "missing_artifacts": missing,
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
    if p >= high_cut:
        level = "High"
        tone = "high"
    elif p >= thr:
        level = "Elevated"
        tone = "elevated"
    else:
        level = "Low"
        tone = "low"
    per_100 = round(p * 100)
    base_per_100 = round(float(prevalence) * 100) if prevalence is not None else None
    triage_action = (
        "Flag for priority emergency response screening."
        if p >= thr
        else "Below the priority screening cut-off; follow standard response checks."
    )
    return {
        "level": level,
        "tone": tone,
        "probability": p,
        "per_100": per_100,
        "baseline_per_100": base_per_100,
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


def explain_crash_in_words(drivers: list[dict[str, Any]], max_items: int = 4) -> list[dict[str, str]]:
    """Convert top crash SHAP drivers into plain-English up/down factor items using verified codebook labels."""
    items: list[dict[str, str]] = []
    for d in drivers[:max_items]:
        feat = str(d.get("feature", ""))
        impact = float(d.get("shap_impact", 0.0))
        col_label = codebook.crash_column_label(feat)
        raw_val = d.get("value")
        if feat in codebook.CRASH_CODE_LABELS:
            val_label = codebook.format_crash_value(feat, raw_val)
        elif feat == "chainage_km" and raw_val is not None:
            val_label = f"km {float(raw_val):.1f}"
        elif feat == "hour" and raw_val is not None:
            val_label = f"{round(float(raw_val)):02d}:00"
        elif feat == "Number_of_Vehicles" and raw_val is not None:
            val_label = f"{round(float(raw_val))} vehicle(s)"
        else:
            val_label = "Not recorded" if raw_val is None else str(raw_val)
        effect = "Raised risk" if impact >= 0 else "Lowered risk"
        items.append({
            "direction": "up" if impact >= 0 else "down",
            "effect": effect,
            "text": f"**{col_label}** ({val_label}) {effect.lower()} relative to an average crash.",
        })
    return items


def replay_traffic_moment(
    bundle: dict[str, Any],
    preds_df: pd.DataFrame,
    route_code: str,
    target_time: pd.Timestamp,
    distance_km: float,
    lookback_hours: int = 12,
) -> dict[str, Any]:
    """Reconstruct real recent hourly actuals for a past test moment so users get a forecast with zero typing."""
    sub = preds_df.dropna(subset=["target_time"]).copy()
    sub = sub[sub["route_code"] == route_code].sort_values("target_time")
    match = sub[sub["target_time"] == target_time]
    if len(match) == 0:
        raise ValueError(f"No stored replay reading for route {route_code} at {target_time}.")
    row = match.iloc[0]

    # Reconstruct past hourly actuals up to origin = target_time - horizon (1h).
    horizon = int(bundle.get("horizon", 1))
    origin = target_time - pd.Timedelta(hours=horizon)
    prior = sub[sub["target_time"] <= origin].tail(max(24, lookback_hours))
    history = prior[["target_time", "target"]].rename(columns={"target_time": "time", "target": "minutes"})

    # Use stored served forecast if available for exact replay consistency; also run local SHAP via predict.
    served_col = "served" if "served" in row.index else ("lightgbm_l1_cat" if "lightgbm_l1_cat" in row.index else "lightgbm")
    recent_vals = history["minutes"].astype(float).tolist()
    if len(recent_vals) < 2:
        recent_vals = [float(row["persistence"]), float(row["persistence"])]
    last_ts = str(history["time"].iloc[-1]) if len(history) else str(origin)
    live_out = predict.forecast_traffic(bundle, route_code, recent_vals[-168:], last_ts, distance_km)

    pred_min = float(row[served_col]) if served_col in row.index and pd.notna(row[served_col]) else live_out["predicted_minutes"]
    lo = max(0.0, pred_min + float(bundle["interval"][0]))
    hi = max(lo, pred_min + float(bundle["interval"][1]))
    ff = float(bundle["free_flow"][route_code])
    delay = pred_min / ff
    status_idx = 0 if delay < 1.3 else (1 if delay < 1.7 else 2)
    status_name = ["Smooth", "Slowing", "Heavy"][status_idx]

    return {
        "route_code": route_code,
        "target_time": target_time,
        "origin_time": origin,
        "predicted_minutes": pred_min,
        "interval_90pct": [lo, hi],
        "actual_minutes": float(row["target"]),
        "persistence_minutes": float(row["persistence"]) if "persistence" in row.index and pd.notna(row["persistence"]) else None,
        "typical_minutes": float(row["typical_by_hour"]) if "typical_by_hour" in row.index and pd.notna(row["typical_by_hour"]) else None,
        "free_flow_minutes": ff,
        "delay_index": delay,
        "status": status_name,
        "history": history.tail(lookback_hours).reset_index(drop=True),
        "drivers": live_out["drivers"],
        "why_sentences": explain_traffic_in_words(live_out["drivers"]),
    }
