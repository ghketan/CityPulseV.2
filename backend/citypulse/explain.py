"""SHAP explainability (global and per-prediction) and probability-calibration helpers.

Supports single estimators, sklearn Pipelines, CalibratedClassifierCV, VotingRegressor,
and VotingClassifier ensembles. Explanations describe model reliance, not causal mechanisms.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import shap
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import VotingClassifier, VotingRegressor
from sklearn.pipeline import Pipeline


def reliability_bins(y_true, p, bins: int = 5) -> list[dict]:
    """Quantile-binned reliability table comparing mean predicted probability vs observed rate."""
    p = np.asarray(p, dtype=float)
    y_true = np.asarray(y_true, dtype=float)
    if len(p) == 0:
        return []
    edges = np.unique(np.quantile(p, np.linspace(0, 1, bins + 1)))
    if len(edges) < 2:
        return [{"mean_predicted": float(p.mean()), "observed_rate": float(y_true.mean()), "n": len(p)}]
    idx = np.clip(np.digitize(p, edges[1:-1]), 0, len(edges) - 2)
    return [
        {
            "mean_predicted": float(p[idx == b].mean()),
            "observed_rate": float(y_true[idx == b].mean()),
            "n": int((idx == b).sum()),
        }
        for b in range(len(edges) - 1)
        if (idx == b).any()
    ]


def _extract_positive_class_shap(sv) -> np.ndarray:
    """Normalize SHAP output across versions/models to a 2-D array (n_samples, n_features) for class 1."""
    if isinstance(sv, list):
        sv = sv[1] if len(sv) > 1 else sv[0]
    arr = np.asarray(sv, dtype=float)
    if arr.ndim == 3:
        arr = arr[:, :, 1] if arr.shape[2] > 1 else arr[:, :, 0]
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    return arr


def _strip_prefix(name: str) -> str:
    return name.split("__", 1)[-1]


def _aggregate_ohe_shap(sv: np.ndarray, transformed_names: list[str], raw_features: list[str]) -> tuple[np.ndarray, list[str]]:
    """Aggregate one-hot encoded column SHAP values back to their original raw feature names."""
    clean_names = [_strip_prefix(n) for n in transformed_names]
    if clean_names == list(raw_features):
        return sv, list(raw_features)

    by_len = sorted(raw_features, key=len, reverse=True)
    agg = np.zeros((sv.shape[0], len(raw_features)), dtype=float)
    raw_idx = {f: i for i, f in enumerate(raw_features)}
    for j, cname in enumerate(clean_names):
        matched = None
        if cname in raw_idx:
            matched = cname
        else:
            for rf in by_len:
                if cname.startswith(rf + "_"):
                    matched = rf
                    break
        if matched is not None:
            agg[:, raw_idx[matched]] += sv[:, j]
    return agg, list(raw_features)


def _norm_weights(weights, n: int) -> list[float]:
    if weights is None:
        return [1.0 / n] * n
    w = [float(x) for x in weights]
    total = sum(w) or 1.0
    return [x / total for x in w]


def _pipeline_shap_matrix(
    pipe: Pipeline,
    X: pd.DataFrame,
    background: pd.DataFrame | None = None,
    probability_space: bool = False,
) -> tuple[np.ndarray, list[str]]:
    """Compute class-1 SHAP matrix for a sklearn Pipeline (preprocessor + tree or linear classifier)."""
    enc, clf = pipe.steps[0][1], pipe.steps[-1][1]
    raw_features = list(X.columns)
    Xt_raw = enc.transform(X)
    if hasattr(Xt_raw, "toarray"):
        Xt_raw = Xt_raw.toarray()
    t_names = list(enc.get_feature_names_out())
    Xt = pd.DataFrame(Xt_raw, columns=[_strip_prefix(n) for n in t_names])

    if hasattr(clf, "coef_"):
        bg_df = background if background is not None else X
        bg_raw = enc.transform(bg_df)
        if hasattr(bg_raw, "toarray"):
            bg_raw = bg_raw.toarray()
        ex = shap.LinearExplainer(clf, bg_raw)
        sv = _extract_positive_class_shap(ex.shap_values(Xt_raw))
    else:
        if probability_space and background is not None:
            try:
                bg_raw = enc.transform(background)
                if hasattr(bg_raw, "toarray"):
                    bg_raw = bg_raw.toarray()
                ex = shap.TreeExplainer(clf, data=bg_raw, model_output="probability")
                sv = _extract_positive_class_shap(ex(Xt_raw).values)
            except (ValueError, TypeError, RuntimeError, AttributeError, AssertionError):
                ex = shap.TreeExplainer(clf)
                sv = _extract_positive_class_shap(ex(Xt).values)
        else:
            ex = shap.TreeExplainer(clf)
            sv = _extract_positive_class_shap(ex(Xt).values)

    return _aggregate_ohe_shap(sv, t_names, raw_features)


def _positive_proba(model, df: pd.DataFrame) -> np.ndarray:
    """Return class-1 predicted probabilities from a classifier or fitted fold calibrator."""
    proba = np.asarray(model.predict_proba(df), dtype=float)
    if proba.ndim == 2 and proba.shape[1] > 1:
        return proba[:, 1]
    return proba.reshape(-1)


def _calibrated_permutation_shap(
    model,
    X: pd.DataFrame,
    background: pd.DataFrame,
    max_bg: int = 40,
    seed: int = 42,
) -> tuple[np.ndarray, float]:
    """Compute exact-additive antithetic permutation Shapley values directly on `model.predict_proba`.

    Every background row in `bg_sub` is paired with one forward and one reversed feature permutation,
    so the resulting attributions satisfy `expected_prob + sum(shap_values) == model.predict_proba(x)[:, 1]`
    for every explained row (calibrated probability space).
    """
    cols = list(X.columns)
    n_rows, n_feats = X.shape
    if n_rows == 0 or n_feats == 0:
        return np.zeros((n_rows, n_feats), dtype=float), 0.0

    bg_sub = background[cols].iloc[:max_bg].reset_index(drop=True)
    n_bg = len(bg_sub)
    num_cols = [c for c in cols if pd.api.types.is_numeric_dtype(X[c])]
    bg_vals = bg_sub.to_numpy(dtype=object)
    base_preds = _positive_proba(model, bg_sub)
    base_mean = float(base_preds.mean())
    row_preds = _positive_proba(model, X[cols])

    rng = np.random.default_rng(seed)
    perms: list[np.ndarray] = []
    bg_idxs: list[int] = []
    for bi in range(n_bg):
        p = rng.permutation(n_feats)
        perms.append(p)
        bg_idxs.append(bi)
        perms.append(p[::-1])
        bg_idxs.append(bi)
    n_perms = len(perms)

    out = np.zeros((n_rows, n_feats), dtype=float)
    if n_feats == 1:
        out[:, 0] = row_preds - base_mean
        return out, base_mean

    # Process rows in small batches to keep peak memory low while amortizing sklearn/LightGBM call overhead.
    steps_per_perm = n_feats - 1
    rows_per_explained = n_perms * steps_per_perm
    chunk_rows = max(1, min(n_rows, 3000 // max(1, rows_per_explained)))

    X_vals = X[cols].to_numpy(dtype=object)
    for start in range(0, n_rows, chunk_rows):
        stop = min(n_rows, start + chunk_rows)
        n_chunk = stop - start
        mat = np.empty((n_chunk * rows_per_explained, n_feats), dtype=object)
        ptr = 0
        for r_idx in range(start, stop):
            x_val = X_vals[r_idx]
            for p, bi in zip(perms, bg_idxs):
                cur = bg_vals[bi].copy()
                for step in range(steps_per_perm):
                    cur[p[step]] = x_val[p[step]]
                    mat[ptr] = cur
                    ptr += 1
        df_batch = pd.DataFrame(mat, columns=cols)
        for c in num_cols:
            df_batch[c] = df_batch[c].astype(float)
        preds = _positive_proba(model, df_batch).reshape(n_chunk, n_perms, steps_per_perm)

        for local_i, r_idx in enumerate(range(start, stop)):
            phi = np.zeros(n_feats, dtype=float)
            px = float(row_preds[r_idx])
            for p_i, (p, bi) in enumerate(zip(perms, bg_idxs)):
                prev = float(base_preds[bi])
                for step in range(steps_per_perm):
                    cur_p = float(preds[local_i, p_i, step])
                    phi[p[step]] += cur_p - prev
                    prev = cur_p
                phi[p[steps_per_perm]] += px - prev
            out[r_idx] = phi / n_perms

    return out, base_mean


def _crash_shap_matrix(
    model,
    X: pd.DataFrame,
    background: pd.DataFrame | None = None,
    probability_space: bool = False,
    max_bg: int = 40,
) -> tuple[np.ndarray, list[str]]:
    """Compute SHAP values for a Pipeline, VotingClassifier, or fitted CalibratedClassifierCV ensemble.

    For `CalibratedClassifierCV`, explains the calibrated probability function directly when
    a background sample is supplied (so attributions sum to calibrated probability minus baseline).
    """
    if isinstance(model, CalibratedClassifierCV):
        bg = background if (background is not None and len(background) >= 2) else (X if len(X) >= 2 else None)
        if bg is not None:
            mat, _ = _calibrated_permutation_shap(model, X, bg, max_bg=max_bg)
            return mat, list(X.columns)
        mats = []
        names = list(X.columns)
        for cc in model.calibrated_classifiers_:
            mat, names = _crash_shap_matrix(cc.estimator, X, background=background, probability_space=probability_space)
            mats.append(mat)
        return np.mean(mats, axis=0), names
    if isinstance(model, VotingClassifier):
        weights = _norm_weights(model.weights, len(model.estimators_))
        names = list(X.columns)
        acc = None
        for est, w in zip(model.estimators_, weights):
            mat, names = _crash_shap_matrix(est, X, background=background, probability_space=True)
            acc = w * mat if acc is None else acc + w * mat
        return acc, names
    return _pipeline_shap_matrix(model, X, background=background, probability_space=probability_space)


def _traffic_shap_matrix(model, X: pd.DataFrame) -> np.ndarray:
    """Compute exact TreeSHAP matrix for a single tree regressor or weighted VotingRegressor ensemble."""
    if isinstance(model, VotingRegressor):
        weights = _norm_weights(model.weights, len(model.estimators_))
        acc = None
        for est, w in zip(model.estimators_, weights):
            sv = np.asarray(shap.TreeExplainer(est).shap_values(X), dtype=float)
            if sv.ndim == 1:
                sv = sv.reshape(1, -1)
            acc = w * sv if acc is None else acc + w * sv
        return acc
    sv = np.asarray(shap.TreeExplainer(model).shap_values(X), dtype=float)
    if sv.ndim == 1:
        sv = sv.reshape(1, -1)
    return sv


def global_shap_traffic(model, X_sample: pd.DataFrame, features: list[str]) -> dict[str, float]:
    """Global mean |SHAP| (in minutes) for the served traffic forecasting model or ensemble."""
    sv = _traffic_shap_matrix(model, X_sample[features])
    means = np.abs(sv).mean(axis=0).round(4).tolist()
    return dict(sorted(zip(features, means), key=lambda kv: -kv[1]))


def local_shap_traffic(model, row: pd.DataFrame, features: list[str], top_k: int = 5) -> list[dict]:
    """Per-prediction top SHAP drivers (in minutes) for a single traffic forecast row."""
    sv = _traffic_shap_matrix(model, row[features])
    vals = sv[0]
    drivers = []
    for feat, impact in zip(features, vals.tolist()):
        raw_val = row[feat].iloc[0]
        val_out = None if pd.isna(raw_val) else (round(float(raw_val), 3) if isinstance(raw_val, (int, float, np.number)) else str(raw_val))
        drivers.append({
            "feature": feat,
            "value": val_out,
            "shap_impact": round(float(impact), 4),
            "direction": "increases_travel_time" if impact >= 0 else "decreases_travel_time",
        })
    drivers.sort(key=lambda d: -abs(d["shap_impact"]))
    return drivers[:top_k]


def global_shap_crash(model, X: pd.DataFrame, max_rows: int = 200, background: pd.DataFrame | None = None) -> dict[str, float]:
    """Global mean |SHAP| in calibrated probability space for the served crash Fatal-risk model."""
    X_sub = X.iloc[:max_rows]
    sv, names = _crash_shap_matrix(model, X_sub, background=background, max_bg=20)
    means = np.abs(sv).mean(axis=0).round(4).tolist()
    return dict(sorted(zip(names, means), key=lambda kv: -kv[1]))


def shap_fold_stability(
    model: CalibratedClassifierCV,
    X: pd.DataFrame,
    max_rows: int = 100,
    background: pd.DataFrame | None = None,
    top_k: int = 5,
) -> list[dict]:
    """Measure calibrated-probability feature-importance stability across CV folds of CalibratedClassifierCV."""
    if not isinstance(model, CalibratedClassifierCV) or not getattr(model, "calibrated_classifiers_", None):
        return []
    X_sub = X.iloc[:max_rows]
    bg = background if (background is not None and len(background) >= 2) else X_sub
    fold_dicts: list[dict[str, float]] = []
    names = list(X_sub.columns)
    for cc in model.calibrated_classifiers_:
        sv, _ = _calibrated_permutation_shap(cc, X_sub, bg, max_bg=16)
        means = np.abs(sv).mean(axis=0).tolist()
        fold_dicts.append(dict(zip(names, means)))
    n_folds = len(fold_dicts)
    features = list(fold_dicts[0].keys())
    fold_ranks = []
    for fd in fold_dicts:
        ordered = [f for f, _ in sorted(fd.items(), key=lambda kv: -kv[1])]
        fold_ranks.append({f: r + 1 for r, f in enumerate(ordered)})

    rows = []
    for f in features:
        vals = [fd[f] for fd in fold_dicts]
        ranks = [fr[f] for fr in fold_ranks]
        rows.append({
            "feature": f,
            "mean_abs_shap": round(float(np.mean(vals)), 4),
            "std_abs_shap": round(float(np.std(vals)), 4),
            "min_rank": min(ranks),
            "max_rank": max(ranks),
            "top_k_folds": f"{sum(r <= top_k for r in ranks)}/{n_folds}",
        })
    return sorted(rows, key=lambda r: -r["mean_abs_shap"])


def local_shap_crash(
    model,
    X_row: pd.DataFrame,
    top_k: int = 5,
    background: pd.DataFrame | None = None,
) -> list[dict]:
    """Per-prediction top SHAP drivers in calibrated probability space for a single crash input."""
    sv, names = _crash_shap_matrix(model, X_row, background=background, max_bg=40)
    vals = sv[0]
    drivers = []
    for feat, impact in zip(names, vals.tolist()):
        raw_val = X_row[feat].iloc[0]
        val_out = None if pd.isna(raw_val) else (round(float(raw_val), 3) if isinstance(raw_val, (int, float, np.number)) else str(raw_val))
        drivers.append({
            "feature": feat,
            "value": val_out,
            "shap_impact": round(float(impact), 4),
            "direction": "increases_fatal_risk" if impact >= 0 else "decreases_fatal_risk",
        })
    drivers.sort(key=lambda d: -abs(d["shap_impact"]))
    return drivers[:top_k]


def crash_shap_base_probability(model, background: pd.DataFrame | None, max_bg: int = 40) -> float | None:
    """Return the baseline expected calibrated probability over the SHAP background sample."""
    if background is None or len(background) == 0:
        return None
    return float(_positive_proba(model, background.iloc[:max_bg]).mean())
