"""Cached, mtime-aware, UTF-8-safe artifact loaders and input parsers for the CityPulse dashboard."""
from __future__ import annotations

import json
from pathlib import Path

import joblib
import pandas as pd
import streamlit as st
from citypulse.paths import ARTIFACTS


def _file_sig(p: Path) -> tuple[int, int] | None:
    """Return (mtime_ns, size) so Streamlit caches automatically invalidate when artifacts change on disk."""
    try:
        st_stat = p.stat()
    except OSError:
        return None
    return (st_stat.st_mtime_ns, st_stat.st_size)


@st.cache_data
def _load_json_cached(path_str: str, sig: tuple[int, int]):
    del sig  # cache key only
    try:
        return json.loads(Path(path_str).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


@st.cache_data
def _load_csv_cached(path_str: str, sig: tuple[int, int], parse_dates: tuple[str, ...] | None):
    del sig  # cache key only
    try:
        return pd.read_csv(path_str, parse_dates=list(parse_dates) if parse_dates else None)
    except (OSError, ValueError, pd.errors.ParserError, pd.errors.EmptyDataError):
        return None


@st.cache_resource
def _load_model_cached(path_str: str, sig: tuple[int, int]):
    del sig  # cache key only
    try:
        return joblib.load(path_str)
    except (OSError, ValueError, TypeError, EOFError, KeyError, AttributeError, ModuleNotFoundError):
        return None


def read_json(name: str):
    p = ARTIFACTS / name
    sig = _file_sig(p)
    return _load_json_cached(str(p), sig) if sig is not None else None


def read_csv_artifact(name: str, parse_dates: tuple[str, ...] | None = None):
    p = ARTIFACTS / name
    sig = _file_sig(p)
    return _load_csv_cached(str(p), sig, parse_dates) if sig is not None else None


def read_model(name: str):
    p = ARTIFACTS / name
    sig = _file_sig(p)
    return _load_model_cached(str(p), sig) if sig is not None else None


def parse_durations_input(txt: str) -> list[float]:
    """Parse comma-separated hourly travel times in minutes with clear error messages."""
    if not txt or not txt.strip():
        raise ValueError("enter at least 2 comma-separated travel times in minutes")
    raw_tokens = [tok.strip() for tok in txt.split(",")]
    if raw_tokens and raw_tokens[-1] == "":
        raw_tokens = raw_tokens[:-1]
    if any(tok == "" for tok in raw_tokens):
        raise ValueError("remove empty entries between commas")
    try:
        return [float(tok) for tok in raw_tokens]
    except ValueError:
        raise ValueError("durations must be comma-separated numbers (minutes)")
