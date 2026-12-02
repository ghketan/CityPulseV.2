"""Crash severity classification with a leakage-audited feature set, time-aware evaluation, calibration and SHAP."""
from __future__ import annotations

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    RandomForestClassifier,
    VotingClassifier,
)
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import RepeatedStratifiedKFold, cross_val_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder, StandardScaler

from . import crash_data as cd
from . import explain
from .paths import SEED

NUMERIC = ["hour", "month", "dow", "chainage_km", "Number_of_Vehicles"]
MIN_RARE_CLASS_TEST = 20  # pre-agreed rule (BUILD_PLAN REV-003): fewer rare cases -> Fatal vs non-Fatal


def feature_columns(d: pd.DataFrame, feature_set: str):
    base = [c for c in cd.CONTEXT_COLS if c in d.columns]
    rep = [c for c in cd.REPORT_COLS if c in d.columns]
    cats = base + ([c for c in rep if c != "Number_of_Vehicles"] if feature_set == "report_time" else [])
    nums = ["hour", "month", "dow", "chainage_km"] + (["Number_of_Vehicles"] if feature_set == "report_time" and "Number_of_Vehicles" in d.columns else [])
    return cats, nums


def design(d: pd.DataFrame, cats, nums) -> pd.DataFrame:
    X = pd.DataFrame(index=d.index)
    for c in cats:
        X[c] = d[c].fillna("NA").astype(str).str.strip().replace({"nan": "NA", "": "NA", "<NA>": "NA"})
    for c in nums:
        X[c] = pd.to_numeric(d[c], errors="coerce")
    return X


def time_split(d: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Per section, the latest calendar year is the test block; earlier years train.

    Rows with missing dates or unknown highway section (section < 0) are excluded so
    future-year unknown-section records never leak into training. Needs >= 2 years per section.
    """
    d = d.dropna(subset=["date"])
    d = d[d["section"] >= 0]
    test_mask = pd.Series(False, index=d.index)
    info = {}
    for s, g in d.groupby("section"):
        yrs = sorted(g["year"].unique())
        if len(yrs) < 2:
            raise ValueError(f"section {cd.SECTION_NAMES.get(s, s)} has one calendar year only; no time-aware hold-out possible")
        test_mask.loc[g.index[g["year"] == yrs[-1]]] = True
        info[cd.SECTION_NAMES.get(s, str(s))] = {"train_years": [int(y) for y in yrs[:-1]], "test_year": int(yrs[-1])}
    return d[~test_mask], d[test_mask], info


def choose_target_mode(y_test_codes: pd.Series):
    three = y_test_codes.map({"1": "Fatal", "2": "Grievous", "3": "Minor/none", "4": "Minor/none"})
    counts = three.value_counts().to_dict()
    ok = all(counts.get(k, 0) >= MIN_RARE_CLASS_TEST for k in ("Fatal", "Grievous", "Minor/none"))
    return ("3class" if ok else "binary"), counts


def encode_target(codes: pd.Series, mode: str) -> pd.Series:
    if mode == "3class":
        return codes.map({"1": 0, "2": 1, "3": 2, "4": 2}).astype(int)  # 0 Fatal, 1 Grievous, 2 Minor/none
    return (codes == "1").astype(int)  # 1 = Fatal


def make_model(kind, cats, nums, params):
    if kind == "voting_ensemble":
        rf = make_model("random_forest", cats, nums, {"n_estimators": 300, "min_samples_leaf": 8})
        hgb = make_model("hist_gbm", cats, nums, {
            "max_iter": 200, "max_leaf_nodes": 31, "learning_rate": 0.03,
            "min_samples_leaf": 20, "l2_regularization": 2.0,
        })
        lgbm = make_model("lightgbm", cats, nums, {
            "n_estimators": 150, "num_leaves": 15, "learning_rate": 0.05, "min_child_samples": 5,
        })
        return VotingClassifier(
            estimators=[("rf", rf), ("hist_gbm", hgb), ("lightgbm", lgbm)],
            voting="soft",
            weights=params.get("weights"),
        )
    if kind == "logreg":
        pre = ColumnTransformer([
            ("c", OneHotEncoder(handle_unknown="ignore"), cats),
            ("n", make_pipeline(SimpleImputer(strategy="median"), StandardScaler()), nums),
        ])
        return make_pipeline(pre, LogisticRegression(class_weight="balanced", max_iter=2000, random_state=SEED, **params))
    if kind == "hist_gbm":
        enc = ColumnTransformer([
            ("c", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=np.nan), cats),
            ("n", "passthrough", nums),
        ])
        cat_idx = list(range(len(cats))) if cats else None
        clf = HistGradientBoostingClassifier(
            class_weight="balanced",
            categorical_features=cat_idx,
            random_state=SEED,
            **params,
        )
        return make_pipeline(enc, clf)
    enc = ColumnTransformer([("c", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1), cats),
                             ("n", "passthrough", nums)])
    if kind == "random_forest":
        clf = RandomForestClassifier(class_weight="balanced_subsample", random_state=SEED, n_jobs=-1, **params)
    else:
        clf = lgb.LGBMClassifier(class_weight="balanced", random_state=SEED, verbose=-1, **params)
    return make_pipeline(enc, clf)


GRID = {
    "logreg": [{"C": c} for c in (0.1, 1.0, 10.0)],
    "random_forest": [{"n_estimators": 300, "min_samples_leaf": m} for m in (1, 3, 8)],
    "hist_gbm": [
        {"max_iter": 200, "max_leaf_nodes": 15, "learning_rate": 0.05, "min_samples_leaf": 20, "l2_regularization": 2.0},
        {"max_iter": 200, "max_leaf_nodes": 31, "learning_rate": 0.03, "min_samples_leaf": 20, "l2_regularization": 2.0},
    ],
    "lightgbm": [{"n_estimators": n, "num_leaves": l, "learning_rate": 0.05, "min_child_samples": 5} for n in (150, 300) for l in (7, 15)],
    "voting_ensemble": [{"weights": [1, 1, 1]}],
}


def select_model(kinds, cats, nums, X, y, n_splits=5, n_repeats=2):
    """Repeated stratified CV on the TRAIN period only (macro-F1). Returns the leaderboard."""
    min_class = int(y.value_counts().min())
    k = max(2, min(n_splits, min_class))
    cv = RepeatedStratifiedKFold(n_splits=k, n_repeats=n_repeats, random_state=SEED)
    board = []
    for kind in kinds:
        for params in GRID[kind]:
            sc = cross_val_score(make_model(kind, cats, nums, params), X, y, cv=cv, scoring="f1_macro")
            board.append({"model": kind, "params": params, "cv_macro_f1_mean": float(sc.mean()), "cv_macro_f1_std": float(sc.std()), "cv_folds": len(sc)})
    return sorted(board, key=lambda r: -r["cv_macro_f1_mean"])


def reliability(y_true, p, bins=5):
    return explain.reliability_bins(y_true, p, bins=bins)


def shap_fatal(model, X: pd.DataFrame, max_rows=500, background: pd.DataFrame | None = None):
    """Global mean |SHAP| of the served model's Fatal-risk output."""
    return explain.global_shap_crash(model, X, max_rows=max_rows, background=background)
