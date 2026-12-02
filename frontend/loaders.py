"""Cached, UTF-8-safe artifact loaders and input parsers for the CityPulse dashboard."""
from __future__ import annotations

import json

import joblib
import pandas as pd
import streamlit as st

from citypulse.paths import ARTIFACTS


@st.cache_data
def read_json(name: str):
    p = ARTIFACTS / name
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


@st.cache_data
def read_csv_artifact(name: str, parse_dates: tuple[str, ...] | None = None):
    p = ARTIFACTS / name
    if not p.exists():
        return None
    try:
        return pd.read_csv(p, parse_dates=list(parse_dates) if parse_dates else None)
    except Exception:
        return None


@st.cache_resource
def read_model(name: str):
    p = ARTIFACTS / name
    if not p.exists():
        return None
    try:
        return joblib.load(p)
    except Exception:
        return None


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
