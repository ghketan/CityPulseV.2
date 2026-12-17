"""Validated prediction entry points used by the dashboard and tests."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import crash_data as cd
from . import explain
from .evaluation import CLASS_EDGES, CLASS_NAMES
from .traffic_data import DATA_TIMEZONE, normalize_local_timestamp
from .traffic_features import build_features

MISSING_DURATION_TOKENS = {"na", "n/a", "nan", "null", "none", "missing", "-"}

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


def _resolve_section(raw: object) -> str | None:
    """Resolve a user-supplied section name or corridor tag to its canonical section name, or None if invalid."""
    s = str(raw).strip().lower()
    if not s:
        return None
    for sec, spec in cd.CORRIDOR_SPECS.items():
        if s == sec.lower() or s == spec["csv_tag"].lower():
            return sec
    return None


def _select_lag_tier(n_lags: int) -> tuple[str, str]:
    if n_lags >= 168:
        return "168", "full_168h"
    if n_lags >= 24:
        return "24", "day_24h"
    if n_lags >= 12:
        return "12", "half_day_12h"
    if n_lags >= 6:
        return "6", "short_6h"
    return "2", "minimal_2h"


def _to_float(value, field_msg: str) -> float:
    if value is True or value is False:
        raise ValueError(f"{field_msg} (booleans are not allowed)")
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(field_msg) from exc


def parse_durations_input(txt: str) -> list[float | None]:
    """Parse comma-separated hourly travel times in minutes (allowing explicit `na` gap markers)."""
    if not isinstance(txt, str) or not txt.strip():
        raise ValueError("enter at least 2 comma-separated travel times in minutes")
    raw_tokens = [tok.strip() for tok in txt.split(",")]
    if raw_tokens and raw_tokens[-1] == "":
        raw_tokens = raw_tokens[:-1]
    if any(tok == "" for tok in raw_tokens):
        raise ValueError("remove empty entries between commas")
    parsed: list[float | None] = []
    for tok in raw_tokens:
        if tok.lower() in MISSING_DURATION_TOKENS:
            parsed.append(None)
        else:
            parsed.append(_to_float(tok, "durations must be comma-separated numbers (minutes) or 'na' for missing hours"))
    return parsed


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
    Missing hours may be represented as `None` / `NaN`, provided the final reading is observed.
    """
    if route_code not in bundle["routes"]:
        raise ValueError(f"unknown route {route_code!r}")
    if isinstance(durations, (str, bytes)) or not hasattr(durations, "__iter__"):
        raise ValueError("durations must be a sequence of numbers (minutes)")
    vals: list[float] = []
    for v in durations:
        if v is None or (isinstance(v, float) and np.isnan(v)):
            vals.append(float("nan"))
        else:
            num = _to_float(v, "durations must be numbers (minutes)")
            if (not np.isfinite(num)) or num < 1 or num > 300:
                raise ValueError("each duration must be between 1 and 300 minutes")
            vals.append(num)
    if not (2 <= len(vals) <= 400):
        raise ValueError("provide between 2 and 400 hourly durations")
    observed_count = sum(1 for v in vals if np.isfinite(v))
    if observed_count < 2:
        raise ValueError("provide at least 2 observed hourly durations")
    if not np.isfinite(vals[-1]):
        raise ValueError("the most recent hourly duration cannot be missing")
    dist = _to_float(distance_km, "distance_km must be a number")
    if not np.isfinite(dist) or not (0.5 <= dist <= 100.0):
        raise ValueError("distance must be between 0.5 and 100 km")
    route_dists = bundle.get("route_distances") or {}
    if route_code in route_dists:
        route_med = float(route_dists[route_code])
        bounds = (bundle.get("route_distance_bounds") or {}).get(route_code)
        if bounds and len(bounds) == 2:
            lo_d = max(0.5, min(float(bounds[0]) * 0.85, route_med * 0.6))
            hi_d = min(100.0, max(float(bounds[1]) * 1.15, route_med * 1.5))
        else:
            lo_d = max(0.5, route_med * 0.5)
            hi_d = min(100.0, route_med * 2.0)
        if not (lo_d <= dist <= hi_d):
            raise ValueError(
                f"distance_km ({dist:.1f} km) is inconsistent with route {route_code!r} "
                f"(typical {route_med:.1f} km; expected {lo_d:.1f}-{hi_d:.1f} km)"
            )
    tz = str(bundle.get("timezone", DATA_TIMEZONE))
    end = normalize_local_timestamp(last_hour, tz=tz)

    idx = pd.date_range(end=end, periods=len(vals), freq="h")
    frame = pd.DataFrame({"hour": idx, "duration": vals, "distance": dist, "route_code": route_code})
    feats = build_features(frame, horizon=bundle["horizon"], require_target=False)
    row = feats.iloc[[-1]].assign(route_id=bundle["routes"].index(route_code))

    pred = float(bundle["model"].predict(row[bundle["features"]])[0])
    tier_key, tier_label = _select_lag_tier(len(vals))
    partial_intervals = bundle.get("partial_lag_intervals") or {}
    interval_offsets = partial_intervals.get(tier_key, bundle["interval"])
    lo = max(0.0, pred + float(interval_offsets[0]))
    hi = max(lo, pred + float(interval_offsets[1]))
    ff = float(bundle["free_flow"][route_code])
    delay = pred / ff
    cls = int(np.digitize(delay, CLASS_EDGES))
    drivers = explain.local_shap_traffic(bundle["model"], row, bundle["features"], top_k=top_drivers)

    has_full = len(vals) >= 168
    partial_maes = bundle.get("partial_lag_mae") or {}
    expected_mae = float(partial_maes[tier_key]) if tier_key in partial_maes else None
    full_mae = float(partial_maes["168"]) if "168" in partial_maes else None
    partial_warning = None
    if not has_full:
        missing_parts = []
        if len(vals) < 24:
            missing_parts.append("24-hour")
        missing_parts.append("7-day")
        missing_txt = " & ".join(missing_parts)
        mae_note = (
            f" Validation MAE widens from ~{full_mae:.2f} min (168h) to ~{expected_mae:.2f} min at this lag depth, and the 90% range is adjusted accordingly."
            if (expected_mae is not None and full_mae is not None)
            else " Accuracy is lower than the full-lag benchmark because longer seasonal lags are unavailable."
        )
        partial_warning = (
            f"Partial-lag mode ({len(vals)} of 168 hourly slots supplied, {observed_count} observed; missing {missing_txt} lags).{mae_note}"
        )

    return {
        "predicted_minutes": pred,
        "interval_90pct": [lo, hi],
        "congestion_class": CLASS_NAMES[cls],
        "delay_index": delay,
        "target_time": str(end + pd.Timedelta(hours=bundle["horizon"])),
        "timezone": tz,
        "n_lags_supplied": len(vals),
        "n_observed_readings": observed_count,
        "has_full_lags": has_full,
        "lag_tier": tier_label,
        "expected_mae_minutes": expected_mae,
        "partial_lag_warning": partial_warning,
        "distance_km": dist,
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

    section = _corridor_name(row["chainage_km"]) if "chainage_km" in row else None
    if "section" in inputs and inputs["section"] is not None and str(inputs["section"]).strip() != "":
        raw_sec = inputs["section"]
        resolved = _resolve_section(raw_sec)
        if resolved is None:
            valid_list = ", ".join(f"{sec!r} ({spec['csv_tag']!r})" for sec, spec in cd.CORRIDOR_SPECS.items())
            raise ValueError(f"unknown section {raw_sec!r}; expected one of {valid_list}")
        if section is not None and resolved != section:
            raise ValueError(
                f"section {raw_sec!r} does not match chainage_km={row['chainage_km']} (which lies on {section!r})"
            )

    X = pd.DataFrame([row])[cats + nums]
    probs_bin = bundle["fatal_model"].predict_proba(X)[0]
    p_non_fatal, p_fatal = float(probs_bin[0]), float(probs_bin[1])

    severity_probs = None
    severity_class_note = None
    if bundle.get("mode_model") is not None and bundle.get("mode") == "3class":
        p3 = bundle["mode_model"].predict_proba(X)[0]
        names = bundle.get("class_names", MODE_3CLASS_NAMES)
        severity_probs = {name: float(val) for name, val in zip(names, p3)}
        severity_class_note = (
            "Uncalibrated, class-balanced 3-class Random Forest scores (useful for comparing Grievous vs. Minor/none; "
            "always use the sigmoid-calibrated binary Fatal probability above for actual fatality risk)."
        )

    drivers = explain.local_shap_crash(
        bundle["fatal_model"],
        X,
        top_k=top_drivers,
        background=bundle.get("shap_background"),
    )
    shap_base = explain.crash_shap_base_probability(bundle["fatal_model"], bundle.get("shap_background"))

    threshold = float(bundle["threshold"])
    return {
        "fatal_risk_probability": p_fatal,
        "probabilities": {"Non-Fatal": p_non_fatal, "Fatal": p_fatal},
        "severity_class_probabilities": severity_probs,
        "severity_class_note": severity_class_note,
        "alert": bool(p_fatal >= threshold),
        "threshold": threshold,
        "section": section,
        "shap_base_probability": shap_base,
        "shap_space": "calibrated_probability",
        "drivers": drivers,
    }
