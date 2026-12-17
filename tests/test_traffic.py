import numpy as np
import pandas as pd
import pytest
from citypulse import evaluation as ev
from citypulse import fetch_data
from citypulse.splits import final_split, rolling_origin_folds
from citypulse.traffic_data import clean, to_hourly
from citypulse.traffic_features import FEATURES, HORIZON, build_features


def hourly_frame(n=400, seed=0):
    rng = np.random.default_rng(seed)
    hours = pd.date_range("2026-01-01", periods=n, freq="h")
    return pd.DataFrame({"hour": hours, "duration": 20 + 5 * np.sin(np.arange(n) / 3) + rng.normal(0, 1, n),
                         "distance": 10.0, "route_code": "R1"})


def test_features_use_only_past_data():
    """Changing any value AFTER origin t must not change the features at t (shift/leakage test)."""
    h = hourly_frame()
    base = build_features(h, require_target=False).set_index("origin")
    t = h["hour"].iloc[200]
    h2 = h.copy()
    h2.loc[h2["hour"] > t, "duration"] += 100.0
    alt = build_features(h2, require_target=False).set_index("origin")
    cols = [c for c in FEATURES if c != "route_id"]
    # pyrefly: ignore[no-matching-overload]
    pd.testing.assert_series_equal(base.loc[t, cols].astype(float), alt.loc[t, cols].astype(float), check_names=False)


def test_target_is_future_duration_and_lags_are_past():
    h = hourly_frame()
    f = build_features(h).set_index("origin")
    t = h["hour"].iloc[100]
    d = h.set_index("hour")["duration"]
    assert f.loc[t, "target"] == pytest.approx(d[t + pd.Timedelta(hours=HORIZON)])
    assert f.loc[t, "dur_lag_3"] == pytest.approx(d[t - pd.Timedelta(hours=3)])
    assert f.loc[t, "dur_same_hour_yesterday"] == pytest.approx(d[t + pd.Timedelta(hours=HORIZON) - pd.Timedelta(hours=24)])


def test_final_split_and_rolling_folds_are_chronological():
    f = build_features(hourly_frame(2500))
    dev, test, start = final_split(f, test_days=14)
    assert bool(dev["target_time"].max() <= start)
    assert bool(start < test["target_time"].min())
    dev = dev.reset_index(drop=True)
    folds = list(rolling_origin_folds(dev, n_folds=3, fold_days=14))
    assert len(folds) == 3
    for tr, te, s, e in folds:
        assert dev.loc[tr, "target_time"].max() <= s < dev.loc[te, "target_time"].min()
        assert dev.loc[te, "target_time"].max() <= e


def test_clean_drops_implausible_speed_and_duplicates():
    raw = pd.DataFrame({"route_code": ["a", "a", "b"], "ts": pd.to_datetime(["2026-01-01 10:00"] * 2 + ["2026-01-01 10:00"]),
                        "duration": [20, 20, 2], "distance": [10.0, 10.0, 10.0]})
    out, rep = clean(raw)
    assert rep["dropped_implausible_speed"] == 1  # 10 km in 2 min = 300 km/h
    assert len(out) == 1


def test_to_hourly_uses_causal_ceiling_preserves_obs_ts_and_keeps_gaps():
    ts = pd.to_datetime(["2026-01-01 10:12", "2026-01-01 11:10", "2026-01-01 13:14"])
    raw = pd.DataFrame({"route_code": "a", "ts": ts, "duration": [20, 22, 25], "distance": 10.0})
    h = to_hourly(raw)
    assert list(h["hour"].dt.hour) == [11, 12, 13, 14]
    assert h["duration"].isna().tolist() == [False, False, True, False]
    observed = h.dropna(subset=["obs_ts"])
    assert bool((observed["obs_ts"] <= observed["hour"]).all())
    assert observed["obs_ts"].tolist() == ts.tolist()


def test_build_features_enforces_causal_origin_and_strict_horizon_target():
    # 10:12 -> 11:12 is 60 min (valid 1h target); 11:12 -> 11:40 is 28 min (must NOT be selected);
    # 11:12 -> 12:12 is 60 min (valid 1h target).
    raw = pd.DataFrame({
        "route_code": "R1",
        "ts": pd.to_datetime([
            "2026-01-01 09:12",
            "2026-01-01 10:12",
            "2026-01-01 11:12",
            "2026-01-01 11:40",
            "2026-01-01 12:12",
        ]),
        "duration": [18.0, 20.0, 22.0, 99.0, 26.0],
        "distance": 10.0,
    })
    hourly = to_hourly(raw)
    feats = build_features(hourly, horizon=1, require_target=True, raw_df=raw)
    assert len(feats) >= 2
    assert bool((feats["origin"] <= feats["grid_hour"]).all())
    assert bool((feats["target_time"] >= feats["origin"] + pd.Timedelta(hours=1)).all())
    # Target for origin 10:12 must be 11:12 (22.0), never 11:40 (99.0).
    row_1012 = feats[feats["origin"] == pd.Timestamp("2026-01-01 10:12")].iloc[0]
    assert row_1012["target"] == pytest.approx(22.0)
    assert row_1012["target_time"] == pd.Timestamp("2026-01-01 11:12")
    assert row_1012["horizon_minutes"] == pytest.approx(60.0)


def test_partial_history_validation_features_match_custom_forecast_features():
    """Truncated-history validation features must match features computed directly from `k` supplied readings."""
    h = hourly_frame(220, seed=7)
    t_idx = 200
    origin_ts = h["hour"].iloc[t_idx]
    for k in (2, 6, 12, 24, 168):
        trunc_all = build_features(h, horizon=1, require_target=False, max_history_hours=k)
        val_row = trunc_all[trunc_all["origin"] == origin_ts][FEATURES].iloc[0]

        # Build the exact same k-reading slice that custom forecasting passes to build_features.
        sub = h.iloc[t_idx - k + 1 : t_idx + 1].copy().reset_index(drop=True)
        custom_row = build_features(sub, horizon=1, require_target=False)[FEATURES].iloc[-1]
        pd.testing.assert_series_equal(
            val_row.astype(float),
            custom_row.astype(float),
            check_names=False,
            atol=1e-12,
            rtol=1e-12,
        )


def test_verify_raw_fails_without_expected_hash_and_on_substitute_file(tmp_path):
    # Substitute traffic routes CSV with no local manifest must FAIL (verified against tracked manifest).
    (tmp_path / "csv-routes-bangalore.csv").write_text("route_code,label_short,label_full\nFAKE,Fake,Fake\n", encoding="utf-8")
    rep_sub = fetch_data.verify_raw(tmp_path)
    assert rep_sub["csv-routes-bangalore.csv"]["sha256_ok"] is False
    assert rep_sub["csv-routes-bangalore.csv"]["ok"] is False

    # Missing manifest explicitly passed must ALSO fail rather than returning sha256_ok=True.
    rep_missing = fetch_data.verify_raw(tmp_path, checksums_path=tmp_path / "NO_SUCH_MANIFEST.sha256")
    assert rep_missing["csv-routes-bangalore.csv"]["sha256_ok"] is False
    assert rep_missing["csv-routes-bangalore.csv"]["ok"] is False
    assert rep_missing["csv-routes-bangalore.csv"]["reason"] == "missing_expected_sha256"


def test_wilson_interval_known_values():
    lo, hi = ev.wilson_interval(0, 10)
    assert lo == 0.0 and hi == pytest.approx(0.2775, abs=1e-3)
    lo, hi = ev.wilson_interval(5, 10)
    assert (lo, hi) == pytest.approx((0.2366, 0.7634), abs=1e-3)


def test_block_bootstrap_detects_better_model_and_no_difference():
    rng = np.random.default_rng(1)
    days = np.repeat(np.arange(30), 24)
    base = np.abs(rng.normal(3, 1, len(days)))
    res = ev.day_block_bootstrap({"persistence": base, "better": base - 1.0, "same": base.copy()}, days, n_boot=500)
    assert res["better"]["mae_diff_ci95"][1] < 0
    assert res["same"]["mae_diff_ci95"] == [0.0, 0.0]


def test_build_features_rejects_invalid_horizon_and_empty_bootstraps_are_safe():
    h = hourly_frame(50)
    with pytest.raises(ValueError, match="horizon"):
        build_features(h, horizon=25)
    assert ev.day_block_bootstrap({"m": np.array([])}, np.array([])) == {}
    pt, ci = ev.bootstrap_metric([], [], ev.mae)
    assert np.isnan(pt) and all(np.isnan(x) for x in ci)
