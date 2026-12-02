"""Metrics and uncertainty helpers shared by the traffic and crash pipelines."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import f1_score

from .paths import SEED

CLASS_NAMES = ["free-flowing", "moderate", "heavy"]
CLASS_EDGES = (1.3, 1.7)  # delay index = duration / route free-flow; thresholds are a design choice


def free_flow_by_route(train: pd.DataFrame, q: float = 0.10) -> dict:
    return train.groupby("route_code")["target"].quantile(q).to_dict()


def congestion_class(duration, route_codes, free_flow: dict) -> np.ndarray:
    ff = np.array([free_flow[r] for r in route_codes])
    delay = np.asarray(duration) / ff
    return np.digitize(delay, CLASS_EDGES)


def mae(y, p) -> float:
    return float(np.mean(np.abs(np.asarray(y) - np.asarray(p))))


def rmse(y, p) -> float:
    return float(np.sqrt(np.mean((np.asarray(y) - np.asarray(p)) ** 2)))


def day_block_bootstrap(abs_err_by_model: dict, days, n_boot: int = 2000, ref: str = "persistence"):
    """Moving-block (whole-day) bootstrap so autocorrelated hours are resampled together.

    Returns, per model, MAE with a 95% CI and the paired MAE difference vs `ref` with a 95% CI.
    """
    rng = np.random.default_rng(SEED)
    days = np.asarray(days)
    uniq = np.unique(days)
    if len(uniq) == 0:
        return {}
    pos = {d: np.where(days == d)[0] for d in uniq}
    n_by_day = np.array([len(pos[d]) for d in uniq], dtype=float)
    sums = {m: np.array([e[pos[d]].sum() for d in uniq]) for m, e in abs_err_by_model.items()}
    boot_idx = rng.integers(0, len(uniq), size=(n_boot, len(uniq)))
    out = {}
    nb = n_by_day[boot_idx].sum(axis=1)
    for m, s in sums.items():
        point = s.sum() / n_by_day.sum()
        boots = s[boot_idx].sum(axis=1) / nb
        row = {"mae": float(point), "mae_ci95": [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))]}
        if ref in sums and m != ref:
            d = s - sums[ref]
            row["mae_diff_vs_ref"] = float(d.sum() / n_by_day.sum())
            bd = d[boot_idx].sum(axis=1) / nb
            row["mae_diff_ci95"] = [float(np.percentile(bd, 2.5)), float(np.percentile(bd, 97.5))]
        out[m] = row
    return out


def macro_f1(y_true, y_pred, labels=None) -> float:
    return float(f1_score(y_true, y_pred, average="macro", labels=labels, zero_division=0))


def wilson_interval(k: int, n: int, z: float = 1.96):
    """Wilson score interval for a proportion k/n (used for recall with small n)."""
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    denom = 1 + z**2 / n
    centre = (p + z**2 / (2 * n)) / denom
    half = z * np.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / denom
    return (float(max(0.0, centre - half)), float(min(1.0, centre + half)))


def bootstrap_metric(y_true, y_pred, fn, n_boot: int = 1000):
    """Percentile bootstrap CI for a metric fn(y_true, y_pred), resampling rows."""
    rng = np.random.default_rng(SEED)
    y_true, y_pred = np.asarray(y_true), np.asarray(y_pred)
    n = len(y_true)
    if n == 0:
        return float("nan"), [float("nan"), float("nan")]
    vals = []
    for _ in range(n_boot):
        i = rng.integers(0, n, n)
        vals.append(fn(y_true[i], y_pred[i]))
    return float(fn(y_true, y_pred)), [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]
