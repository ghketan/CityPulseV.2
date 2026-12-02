"""Backend service facade attaching `frontend/` cleanly to `backend/citypulse/`.

Centralizes artifact paths, readiness/health checks, cached-friendly file signatures,
and validated prediction calls so the frontend never duplicates backend filenames or parsing logic.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

from . import crash_data as cd
from . import paths, predict

ARTIFACT_FILES = {
    "traffic_results": "traffic_results.json",
    "traffic_model": "traffic_model.joblib",
    "traffic_predictions": "traffic_test_predictions.csv",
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
    except (OSError, ValueError, TypeError, EOFError, KeyError, AttributeError, ModuleNotFoundError):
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
    missing = [fname for key, fname in ARTIFACT_FILES.items() if not present[key]]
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
