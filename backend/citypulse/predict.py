"""Validated prediction entry points used by the dashboard and tests."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import crash_data as cd
from . import explain
from .evaluation import CLASS_EDGES, CLASS_NAMES
from .traffic_features import build_features

NUMERIC_BOUNDS = {
    "hour": (0, 23),
    "month": (1, 12),
    "dow": (0, 6),
    "Number_of_Vehicles": (1, 30),
}
MODE_3CLASS_NAMES = ["Fatal", "Grievous", "Minor/none"]


def _in_valid_corridor(km: float) -> bool:
    return any(lo <= km <= hi for lo, hi in cd.VALID_CHAINAGE_RANGES)


def _corridor_name(km: float) -> str:
    return cd.SECTION_NAMES[1] if km > cd.SECTION_SPLIT_KM else cd.SECTION_NAMES[0]


def _to_float(value, field_msg: str) -> float:
    if value is True or value is False:
        raise ValueError(f"{field_msg} (booleans are not allowed)")
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(field_msg) from exc


def parse_durations_input(txt: str) -> list[float]:
    """Parse comma-separated hourly travel times in minutes with clear error messages."""
    if not isinstance(txt, str) or not txt.strip():
        raise ValueError("enter at least 2 comma-separated travel times in minutes")
    raw_tokens = [tok.strip() for tok in txt.split(",")]
    if raw_tokens and raw_tokens[-1] == "":
        raw_tokens = raw_tokens[:-1]
    if any(tok == "" for tok in raw_tokens):
        raise ValueError("remove empty entries between commas")
    return [_to_float(tok, "durations must be comma-separated numbers (minutes)") for tok in raw_tokens]


def forecast_traffic(
    bundle: dict,
    route_code: str,
    durations: list,
    last_hour: str,
    distance_km: float,
    top_drivers: int = 5,
) -> dict:
    """Forecast travel time `horizon` hours ahead with empirical 90% interval and local SHAP drivers.

    `durations`: recent hourly travel times in minutes, oldest first, last one observed at `last_hour`.
    """
    if route_code not in bundle["routes"]:
        raise ValueError(f"unknown route {route_code!r}")
    if isinstance(durations, (str, bytes)) or not hasattr(durations, "__iter__"):
        raise ValueError("durations must be a sequence of numbers (minutes)")
    vals = [_to_float(v, "durations must be numbers (minutes)") for v in durations]
    if not (2 <= len(vals) <= 400):
        raise ValueError("provide between 2 and 400 hourly durations")
    if any((not np.isfinite(v)) or v < 1 or v > 300 for v in vals):
        raise ValueError("each duration must be between 1 and 300 minutes")
    dist = _to_float(distance_km, "distance_km must be a number")
    if not np.isfinite(dist) or not (0.5 <= dist <= 100.0):
        raise ValueError("distance must be between 0.5 and 100 km")
    if not isinstance(last_hour, (str, pd.Timestamp)) or (isinstance(last_hour, str) and not last_hour.strip()):
        raise ValueError("last_hour must be a valid timestamp string or Timestamp")
    try:
        end = pd.Timestamp(last_hour).floor("h")
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid timestamp {last_hour!r}") from exc
    if pd.isna(end):
        raise ValueError(f"invalid timestamp {last_hour!r}")

    idx = pd.date_range(end=end, periods=len(vals), freq="h")
    frame = pd.DataFrame({"hour": idx, "duration": vals, "distance": dist, "route_code": route_code})
    feats = build_features(frame, horizon=bundle["horizon"], require_target=False)
    row = feats.iloc[[-1]].assign(route_id=bundle["routes"].index(route_code))

    pred = float(bundle["model"].predict(row[bundle["features"]])[0])
    lo = max(0.0, pred + float(bundle["interval"][0]))
    hi = max(lo, pred + float(bundle["interval"][1]))
    ff = float(bundle["free_flow"][route_code])
    delay = pred / ff
    cls = int(np.digitize(delay, CLASS_EDGES))
    drivers = explain.local_shap_traffic(bundle["model"], row, bundle["features"], top_k=top_drivers)

    return {
        "predicted_minutes": pred,
        "interval_90pct": [lo, hi],
        "congestion_class": CLASS_NAMES[cls],
        "delay_index": delay,
        "target_time": str(end + pd.Timedelta(hours=bundle["horizon"])),
        "n_lags_supplied": len(vals),
        "has_full_lags": len(vals) >= 168,
        "drivers": drivers,
    }


def predict_fatal_risk(bundle: dict, inputs: dict, top_drivers: int = 5) -> dict:
    """Score calibrated post-crash Fatal risk, return probabilities summing to 1, and local SHAP drivers."""
    if not isinstance(inputs, dict):
        raise TypeError("inputs must be a dict")
    cats, nums = bundle["cats"], bundle["nums"]
    row = {}
    for c in cats:
        if c not in inputs or inputs[c] is None:
            raise ValueError(f"missing field {c}")
        v = str(inputs[c]).strip()
        if v not in bundle["categories"][c]:
            raise ValueError(f"{c}: {v!r} is not a value seen in the training data")
        row[c] = v

    for c in nums:
        if c not in inputs or inputs[c] is None:
            raise ValueError(f"missing field {c}")
        x = _to_float(inputs[c], f"{c} must be a number")
        if not np.isfinite(x):
            raise ValueError(f"{c} must be a finite number")
        if c == "chainage_km":
            if not _in_valid_corridor(x):
                ranges_txt = " or ".join(f"{lo:.0f}-{hi:.0f} km" for lo, hi in cd.VALID_CHAINAGE_RANGES)
                raise ValueError(f"chainage_km ({x}) must lie within a studied corridor ({ranges_txt})")
        else:
            lo, hi = NUMERIC_BOUNDS.get(c, (-1e9, 1e9))
            if not (lo <= x <= hi):
                raise ValueError(f"{c} must be between {lo} and {hi}")
        row[c] = x

    X = pd.DataFrame([row])[cats + nums]
    probs_bin = bundle["fatal_model"].predict_proba(X)[0]
    p_non_fatal, p_fatal = float(probs_bin[0]), float(probs_bin[1])

    severity_probs = None
    if bundle.get("mode_model") is not None and bundle.get("mode") == "3class":
        p3 = bundle["mode_model"].predict_proba(X)[0]
        names = bundle.get("class_names", MODE_3CLASS_NAMES)
        severity_probs = {name: float(val) for name, val in zip(names, p3)}

    drivers = explain.local_shap_crash(
        bundle["fatal_model"],
        X,
        top_k=top_drivers,
        background=bundle.get("shap_background"),
    )

    section = _corridor_name(row["chainage_km"]) if "chainage_km" in row else None
    threshold = float(bundle["threshold"])
    return {
        "fatal_risk_probability": p_fatal,
        "probabilities": {"Non-Fatal": p_non_fatal, "Fatal": p_fatal},
        "severity_class_probabilities": severity_probs,
        "alert": bool(p_fatal >= threshold),
        "threshold": threshold,
        "section": section,
        "drivers": drivers,
    }
