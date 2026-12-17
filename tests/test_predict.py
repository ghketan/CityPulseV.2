import joblib
import numpy as np
import pandas as pd
import pytest
from citypulse import crash_data as cd
from citypulse import predict
from citypulse import severity as sv
from citypulse.paths import ARTIFACTS
from sklearn.calibration import CalibratedClassifierCV
from synthetic_crash import make_synthetic_crash

needs_traffic_model = pytest.mark.skipif(
    not (ARTIFACTS / "traffic_model.joblib").exists(),
    reason="run python -m citypulse.train_traffic first",
)
needs_crash_model = pytest.mark.skipif(
    not (ARTIFACTS / "severity_model.joblib").exists(),
    reason="run python -m citypulse.train_crash first",
)


@pytest.fixture(scope="module")
def traffic_bundle():
    return joblib.load(ARTIFACTS / "traffic_model.joblib")


@pytest.fixture(scope="module")
def synthetic_crash_bundle(tmp_path_factory):
    p = tmp_path_factory.mktemp("pred_crash") / "syn.csv"
    make_synthetic_crash(300).to_csv(p, index=False)
    d, _ = cd.prepare(cd.load(p))
    train, _, _ = sv.time_split(d)
    cats, nums = sv.feature_columns(d, "report_time")
    Xtr = sv.design(train, cats, nums)
    yb_tr = np.asarray(train["severity_code"] == "1", dtype=int)
    y3_tr = np.asarray(sv.encode_target(pd.Series(train["severity_code"]), "3class"), dtype=int)
    cal = CalibratedClassifierCV(
        sv.make_model("random_forest", cats, nums, {"n_estimators": 30, "min_samples_leaf": 3}),
        method="sigmoid",
        cv=2,
    ).fit(Xtr, yb_tr)
    mode_m = sv.make_model("random_forest", cats, nums, {"n_estimators": 30, "min_samples_leaf": 3}).fit(Xtr, y3_tr)
    return {
        "fatal_model": cal,
        "mode_model": mode_m,
        "class_names": ["Fatal", "Grievous", "Minor/none"],
        "cats": cats,
        "nums": nums,
        "mode": "3class",
        "threshold": 0.15,
        "categories": {c: sorted(Xtr[c].unique().tolist()) for c in cats},
        "shap_background": Xtr.iloc[:50],
    }


def _valid_crash_input(bundle: dict) -> dict:
    inp = {c: bundle["categories"][c][0] for c in bundle["cats"]}
    inp.update({"hour": 14, "month": 6, "dow": 2, "chainage_km": 180.0, "Number_of_Vehicles": 2})
    return inp


@needs_traffic_model
def test_forecast_returns_sensible_output_and_drivers(traffic_bundle):
    r = traffic_bundle["routes"][0]
    out = predict.forecast_traffic(traffic_bundle, r, [30.0] * 30, "2026-12-01 10:00", 10.0)
    assert 5 < out["predicted_minutes"] < 80
    assert 0.0 <= out["interval_90pct"][0] < out["predicted_minutes"] < out["interval_90pct"][1]
    assert out["congestion_class"] in ("free-flowing", "moderate", "heavy")
    assert out["n_lags_supplied"] == 30
    assert out["has_full_lags"] is False
    assert out["lag_tier"] == "day_24h"
    assert isinstance(out["partial_lag_warning"], str) and "Partial-lag" in out["partial_lag_warning"]
    assert len(out["drivers"]) == 5
    assert {"feature", "value", "shap_impact", "direction"} <= set(out["drivers"][0])

    # Full 168 lags should clear partial-lag warning
    full = predict.forecast_traffic(traffic_bundle, r, [30.0] * 168, "2026-12-01 10:00", 10.0)
    assert full["has_full_lags"] is True
    assert full["lag_tier"] == "full_168h"
    assert full["partial_lag_warning"] is None

    # Gap markers and explicit IST/UTC timezone offsets must work identically to naive IST
    assert predict.parse_durations_input("28, na, 32") == [28.0, None, 32.0]
    g_naive = predict.forecast_traffic(traffic_bundle, r, [28.0, None, 32.0], "2026-12-01 10:00", 10.0)
    g_ist = predict.forecast_traffic(traffic_bundle, r, [28.0, None, 32.0], "2026-12-01T10:00:00+05:30", 10.0)
    g_utc = predict.forecast_traffic(traffic_bundle, r, [28.0, None, 32.0], "2026-12-01T04:30:00Z", 10.0)
    assert g_naive["predicted_minutes"] == pytest.approx(g_ist["predicted_minutes"], abs=1e-9)
    assert g_naive["predicted_minutes"] == pytest.approx(g_utc["predicted_minutes"], abs=1e-9)
    assert g_naive["n_observed_readings"] == 2
    with pytest.raises(ValueError, match="most recent"):
        predict.forecast_traffic(traffic_bundle, r, [28.0, 30.0, None], "2026-12-01 10:00", 10.0)


@needs_traffic_model
def test_forecast_rejects_route_inconsistent_distance(traffic_bundle):
    # Airport Expy is ~34.3 km; passing 3 km must fail route-consistency validation
    if "XJG4+7J|5PX4+HQ" in traffic_bundle["routes"]:
        with pytest.raises(ValueError, match="inconsistent with route"):
            predict.forecast_traffic(traffic_bundle, "XJG4+7J|5PX4+HQ", [50.0, 52.0, 55.0], "2026-12-01 10:00", 3.0)


@needs_traffic_model
@pytest.mark.parametrize("bad", [
    {"route_code": "NOPE"},
    {"durations": [30]},
    {"durations": [30, -5]},
    {"durations": [30, "abc"]},
    {"durations": "30,31"},
    {"distance_km": -3},
    {"distance_km": None},
    {"distance_km": float("nan")},
    {"last_hour": ""},
    {"last_hour": "not-a-date"},
    {"last_hour": 12345},
    {"durations": [True, False]},
    {"distance_km": True},
])
def test_forecast_rejects_malformed_input(traffic_bundle, bad):
    kw = {"route_code": traffic_bundle["routes"][0], "durations": [30, 31], "last_hour": "2026-12-01 10:00", "distance_km": 10}
    kw.update(bad)
    with pytest.raises(ValueError):
        predict.forecast_traffic(traffic_bundle, **kw)


def test_predict_fatal_risk_returns_normalized_probabilities_and_drivers(synthetic_crash_bundle):
    inp = _valid_crash_input(synthetic_crash_bundle)
    out = predict.predict_fatal_risk(synthetic_crash_bundle, inp)
    assert 0.0 <= out["fatal_risk_probability"] <= 1.0
    assert sum(out["probabilities"].values()) == pytest.approx(1.0, abs=1e-6)
    assert out["probabilities"]["Fatal"] == pytest.approx(out["fatal_risk_probability"], abs=1e-6)
    assert out["severity_class_probabilities"] is not None
    assert sum(out["severity_class_probabilities"].values()) == pytest.approx(1.0, abs=1e-6)
    assert isinstance(out["severity_class_note"], str) and "uncalibrated" in out["severity_class_note"].lower()
    assert out["section"] == "NH-9 Pune-Solapur"
    assert isinstance(out["alert"], bool)
    assert len(out["drivers"]) == 5
    assert {"feature", "value", "shap_impact", "direction"} <= set(out["drivers"][0])


@pytest.mark.parametrize("override", [
    {"hour": 25},
    {"hour": -1},
    {"month": 13},
    {"dow": 7},
    {"Number_of_Vehicles": 0},
    {"Number_of_Vehicles": "two"},
    {"chainage_km": 1.0},      # outside both NH-9 and NH-2 corridors
    {"chainage_km": 350.0},    # gap between NH-9 and NH-2
    {"chainage_km": float("nan")},
    {"hour": True},
    {"Road_Condition_F": "UNSEEN_CATEGORY"},
    {"section": "NH-9"},                        # ambiguous / unknown section string
    {"section": "NH-2 Barwa-Adda-Panagarh"},    # disagrees with chainage_km=180.0 (NH-9)
])
def test_predict_fatal_risk_rejects_malformed_input(synthetic_crash_bundle, override):
    inp = _valid_crash_input(synthetic_crash_bundle)
    inp.update(override)
    with pytest.raises(ValueError):
        predict.predict_fatal_risk(synthetic_crash_bundle, inp)


def test_predict_fatal_risk_rejects_missing_field(synthetic_crash_bundle):
    inp = _valid_crash_input(synthetic_crash_bundle)
    del inp["hour"]
    with pytest.raises(ValueError, match="missing field"):
        predict.predict_fatal_risk(synthetic_crash_bundle, inp)


@needs_crash_model
def test_predict_fatal_risk_on_saved_artifact():
    bundle = joblib.load(ARTIFACTS / "severity_model.joblib")
    inp = _valid_crash_input(bundle)
    out = predict.predict_fatal_risk(bundle, inp)
    assert sum(out["probabilities"].values()) == pytest.approx(1.0, abs=1e-6)
    assert len(out["drivers"]) == 5
