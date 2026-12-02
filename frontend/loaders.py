"""Cached, mtime-aware frontend loaders backed by `backend/citypulse/service.py`."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st
from citypulse import service
from citypulse.paths import ARTIFACTS
from citypulse.predict import parse_durations_input

__all__ = [
    "ARTIFACTS",
    "get_backend_health",
    "get_crash_bundle",
    "get_crash_results",
    "get_hotspot_bins",
    "get_hotspot_segments",
    "get_routes",
    "get_traffic_bundle",
    "get_traffic_predictions",
    "get_traffic_results",
    "parse_durations_input",
    "read_csv_artifact",
    "read_json",
    "read_model",
]


@st.cache_data
def _load_json_cached(path_str: str, sig: tuple[int, int]):
    del sig
    return service.load_json(Path(path_str))


@st.cache_data
def _load_csv_cached(path_str: str, sig: tuple[int, int], parse_dates: tuple[str, ...] | None):
    del sig
    return service.load_csv(Path(path_str), parse_dates=parse_dates)


@st.cache_resource
def _load_model_cached(path_str: str, sig: tuple[int, int]):
    del sig
    return service.load_joblib(Path(path_str))


def read_json(name: str) -> dict[str, Any] | None:
    p = ARTIFACTS / name
    sig = service.file_signature(p)
    return _load_json_cached(str(p), sig) if sig is not None else None


def read_csv_artifact(name: str, parse_dates: tuple[str, ...] | None = None) -> pd.DataFrame | None:
    p = ARTIFACTS / name
    sig = service.file_signature(p)
    return _load_csv_cached(str(p), sig, parse_dates) if sig is not None else None


def read_model(name: str) -> dict[str, Any] | None:
    p = ARTIFACTS / name
    sig = service.file_signature(p)
    return _load_model_cached(str(p), sig) if sig is not None else None


def get_backend_health() -> dict[str, Any]:
    return service.health_status(artifacts_dir=ARTIFACTS)


def get_traffic_results() -> dict[str, Any] | None:
    return read_json(service.ARTIFACT_FILES["traffic_results"])


def get_crash_results() -> dict[str, Any] | None:
    return read_json(service.ARTIFACT_FILES["crash_results"])


def get_traffic_bundle() -> dict[str, Any] | None:
    return read_model(service.ARTIFACT_FILES["traffic_model"])


def get_crash_bundle() -> dict[str, Any] | None:
    return read_model(service.ARTIFACT_FILES["crash_model"])


def get_routes() -> pd.DataFrame | None:
    return read_csv_artifact(service.ARTIFACT_FILES["routes"])


def get_traffic_predictions() -> pd.DataFrame | None:
    return read_csv_artifact(service.ARTIFACT_FILES["traffic_predictions"], parse_dates=("target_time",))


def get_hotspot_bins(section: str) -> pd.DataFrame | None:
    fname = service.hotspot_bins_filename(section)
    return read_csv_artifact(fname) if fname else None


def get_hotspot_segments(section: str) -> pd.DataFrame | None:
    fname = service.hotspot_segments_filename(section)
    return read_csv_artifact(fname) if fname else None
