import lightgbm as lgb
import numpy as np
import pandas as pd
import pytest
from citypulse import crash_data as cd
from citypulse import explain
from citypulse import severity as sv
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import HistGradientBoostingRegressor, VotingRegressor
from synthetic_crash import make_synthetic_crash


def test_reliability_bins_handles_normal_constant_and_empty():
    assert explain.reliability_bins([], []) == []
    const = explain.reliability_bins([0, 1, 0, 1], [0.5, 0.5, 0.5, 0.5])
    assert len(const) == 1 and const[0]["n"] == 4
    bins = explain.reliability_bins([0, 0, 0, 1, 1, 1], [0.1, 0.2, 0.3, 0.7, 0.8, 0.9], bins=3)
    assert sum(b["n"] for b in bins) == 6
    assert bins[0]["observed_rate"] < bins[-1]["observed_rate"]


@pytest.mark.parametrize("kind,params", [
    ("logreg", {"C": 1.0}),
    ("random_forest", {"n_estimators": 20, "min_samples_leaf": 3}),
    ("hist_gbm", {"max_iter": 30, "max_leaf_nodes": 15, "learning_rate": 0.1, "min_samples_leaf": 10, "l2_regularization": 1.0}),
    ("lightgbm", {"n_estimators": 20, "num_leaves": 7, "learning_rate": 0.1, "min_child_samples": 5}),
    ("voting_ensemble", {"weights": [1, 1, 1]}),
])
def test_crash_global_and_local_shap_work_on_calibrated_models(tmp_path, kind, params):
    p = tmp_path / "syn.csv"
    make_synthetic_crash(250).to_csv(p, index=False)
    d, _ = cd.prepare(cd.load(p))
    cats, nums = sv.feature_columns(d, "report_time")
    X = sv.design(d, cats, nums)
    y = np.asarray(d["severity_code"] == "1", dtype=int)
    cal = CalibratedClassifierCV(sv.make_model(kind, cats, nums, params), method="sigmoid", cv=2).fit(X, y)

    bg = X.iloc[:40]
    import warnings
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        g = explain.global_shap_crash(cal, X.iloc[:50], background=bg)
        loc = explain.local_shap_crash(cal, X.iloc[[0]], top_k=4, background=bg)
    shap_lgb_warns = [w for w in caught if "LightGBM binary classifier" in str(w.message)]
    assert shap_lgb_warns == []
    assert set(g) == set(cats + nums)
    assert all(v >= 0.0 for v in g.values())
    assert len(loc) == 4
    assert all(d_item["feature"] in set(cats + nums) for d_item in loc)

    if kind == "random_forest":
        stab = explain.shap_fold_stability(cal, X.iloc[:30], max_rows=30, background=bg, top_k=5)
        assert len(stab) == len(cats + nums)
        assert all(row["min_rank"] <= row["max_rank"] for row in stab)
        assert all(row["top_k_folds"].endswith("/2") for row in stab)


def test_calibrated_crash_shap_sums_to_calibrated_probability(tmp_path):
    """Calibrated SHAP contributions must explain the calibrated classifier output (base + sum == p_cal)."""
    p = tmp_path / "syn_cal.csv"
    make_synthetic_crash(250).to_csv(p, index=False)
    d, _ = cd.prepare(cd.load(p))
    cats, nums = sv.feature_columns(d, "report_time")
    X = sv.design(d, cats, nums)
    y = np.asarray(d["severity_code"] == "1", dtype=int)
    cal = CalibratedClassifierCV(sv.make_model("voting_ensemble", cats, nums, {"weights": [1, 1, 1]}), method="sigmoid", cv=2).fit(X, y)

    bg = X.iloc[:30]
    row = X.iloc[[5]]
    p_cal = float(cal.predict_proba(row)[0, 1])
    base = explain.crash_shap_base_probability(cal, bg, max_bg=40)
    assert base is not None
    all_drivers = explain.local_shap_crash(cal, row, top_k=len(cats + nums), background=bg)
    assert base + sum(item["shap_impact"] for item in all_drivers) == pytest.approx(p_cal, abs=1e-3)


def test_traffic_global_and_local_shap():
    rng = np.random.default_rng(0)
    f1 = rng.normal(0, 1, 80)
    f2 = rng.normal(0, 1, 80)
    f3 = rng.normal(0, 1, 80)
    X = pd.DataFrame({"f1": f1, "f2": f2, "f3": f3})
    y = 3.0 * f1 - 0.5 * f2 + rng.normal(0, 0.1, 80)
    m = lgb.LGBMRegressor(n_estimators=20, num_leaves=7, random_state=0, verbose=-1).fit(X, y)
    g = explain.global_shap_traffic(m, X, ["f1", "f2", "f3"])
    assert next(iter(g)) == "f1"
    loc = explain.local_shap_traffic(m, X.iloc[[0]], ["f1", "f2", "f3"], top_k=2)
    assert len(loc) == 2
    assert loc[0]["direction"] in ("increases_travel_time", "decreases_travel_time")

    ens = VotingRegressor([
        ("lgb", lgb.LGBMRegressor(n_estimators=20, num_leaves=7, random_state=0, verbose=-1)),
        ("hgb", HistGradientBoostingRegressor(max_iter=20, max_leaf_nodes=7, random_state=0)),
    ], weights=[0.6, 0.4]).fit(X, y)
    g_ens = explain.global_shap_traffic(ens, X, ["f1", "f2", "f3"])
    assert next(iter(g_ens)) == "f1"
    loc_ens = explain.local_shap_traffic(ens, X.iloc[[0]], ["f1", "f2", "f3"], top_k=3)
    assert len(loc_ens) == 3
