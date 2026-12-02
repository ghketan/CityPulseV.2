import json

import numpy as np
import pandas as pd
import pytest
from citypulse import crash_data as cd
from citypulse import hotspots as hs
from citypulse import severity as sv
from citypulse.train_crash import run
from synthetic_crash import make_synthetic_crash


@pytest.fixture(scope="module")
def prepared(tmp_path_factory):
    p = tmp_path_factory.mktemp("crash") / "synthetic.csv"
    make_synthetic_crash(500).to_csv(p, index=False)
    raw = cd.load(p)
    d, rep = cd.prepare(raw)
    return p, raw, d, rep


def test_prepare_parses_dates_sections_and_severity(prepared):
    _, _, d, rep = prepared
    assert rep["date_parse_rate"] == 1.0
    assert set(d["section"].unique()) == {0, 1}
    assert d.loc[d["section"] == 0, "chainage_km"].max() < cd.SECTION_SPLIT_KM
    assert set(d["severity_code"]) <= set(cd.SEVERITY_NAMES)


def test_prepare_handles_excel_dates_and_chainage_quirks():
    raw = pd.DataFrame({
        "Date": ["41518", "74503", "15/06/2017", "42703"],
        "Time_of_Accident": ["13:00", "08:30", "22:15", "11:00"],
        "Accident_Location_A_Chainage_km": ["187.6", "423+760", "438500", "574.1"],
        "Accident_Severity_C": ["1", "2", "3", "3"],
    })
    d, rep = cd.prepare(raw)
    assert str(d["date"].iloc[0])[:10] == "2013-09-01"
    assert pd.isna(d["date"].iloc[1])  # 2103 typo nulled
    assert str(d["date"].iloc[2])[:10] == "2017-06-15"
    assert rep["dates_out_of_range_nulled"] == 1
    assert np.isclose(d["chainage_km"].iloc[0], 187.6)
    assert np.isclose(d["chainage_km"].iloc[1], 423.760)
    assert pd.isna(d["chainage_km"].iloc[2])  # meter-scale outlier nulled
    assert pd.isna(d["chainage_km"].iloc[3])  # out-of-corridor stray 574.1 km nulled
    assert rep["chainage_out_of_range_nulled"] == 2


def test_no_excluded_or_outcome_column_is_ever_a_feature(prepared):
    _, _, d, _ = prepared
    for fset in ("report_time", "context_only"):
        cats, nums = sv.feature_columns(d, fset)
        assert not (set(cats + nums) & set(cd.EXCLUDED_COLS)), fset
        X = sv.design(d, cats, nums)
        assert not (set(X.columns) & set(cd.EXCLUDED_COLS))


def test_audit_flags_unreviewed_column(prepared):
    _, raw, d, _ = prepared
    a = cd.audit(raw, d)
    assert "Mystery_Column" in a["unreviewed_columns_need_owner_decision"]
    assert "Classification_of_Accident_C1" in a["excluded_post_incident_or_outcome"]


def test_time_split_uses_latest_year_per_section(prepared):
    _, _, d, _ = prepared
    train, test, _info = sv.time_split(d)
    for s, g in d.groupby("section"):
        last = g["year"].max()
        assert (test[test["section"] == s]["year"] == last).all()
        assert (train[train["section"] == s]["year"] < last).all()
    assert len(train) + len(test) == len(d.dropna(subset=["date"]))


def test_time_split_refuses_single_year_section():
    df = pd.DataFrame({"date": pd.to_datetime(["2015-01-01", "2015-02-01"]), "year": [2015, 2015], "section": [0, 0]})
    with pytest.raises(ValueError):
        sv.time_split(df)


def test_time_split_excludes_unknown_section_rows_from_train():
    df = pd.DataFrame({
        "date": pd.to_datetime(["2015-01-01", "2016-01-01", "2018-06-01"]),
        "year": [2015, 2016, 2018],
        "section": [0, 0, -1],
    })
    train, test, _ = sv.time_split(df)
    assert bool((train["section"] >= 0).all())
    assert bool((test["section"] >= 0).all())
    assert 2018 not in train["year"].values


def test_merged_coverage_km_does_not_double_count_overlapping_buffers():
    # Two segments whose +/- 0.5 km buffers overlap: [9.5, 11.5] and [10.8, 12.5] -> merged [9.5, 12.5] = 3.0 km
    cov = hs._merged_coverage_km([(9.5, 11.5), (10.8, 12.5)], lo_bound=0.0, hi_bound=50.0)
    assert cov == pytest.approx(3.0)
    # Clamping to corridor bounds
    cov_clamped = hs._merged_coverage_km([(-1.0, 5.0)], lo_bound=0.0, hi_bound=3.0)
    assert cov_clamped == pytest.approx(3.0)


def test_target_mode_rule_is_binary_when_rare_class_is_small():
    few = pd.Series(["1"] * 5 + ["2"] * 40 + ["3"] * 60)
    many = pd.Series(["1"] * 25 + ["2"] * 40 + ["3"] * 60)
    assert sv.choose_target_mode(few)[0] == "binary"
    assert sv.choose_target_mode(many)[0] == "3class"
    assert set(sv.encode_target(many, "3class").unique()) == {0, 1, 2}


def test_hotspots_recover_planted_cluster_and_beat_random(prepared):
    _, _, d, _ = prepared
    g = d[d["section"] == 0]
    seg = hs.find_segments(g)
    assert len(seg) >= 1
    hot = 144.4 + (249.0 - 144.4) * 0.3
    assert bool(((seg["start_km"] <= hot + 0.5) & (seg["end_km"] >= hot - 0.5)).any())
    st = hs.stability(g)
    assert st and all(r["captured_share"] > r["random_expected_share"] for r in st if r["segments"])


def test_fixed_1km_bins_and_corridor_summary_recover_planted_hotspot(prepared):
    _, _, d, _ = prepared
    g = d[d["section"] == 0]
    cs = hs.corridor_summary(g)
    assert cs["crashes"] == len(g)
    assert 0.0 <= cs["severe_rate_wilson95"][0] <= cs["severe_rate"] <= cs["severe_rate_wilson95"][1] <= 1.0
    bins = hs.find_fixed_bins(g, bin_km=1.0, min_crashes=5)
    hot = 144.4 + (249.0 - 144.4) * 0.3
    assert len(bins) >= 1
    assert bool(((bins["start_km"] <= hot) & (bins["end_km"] >= hot)).any())
    bst = hs.bin_stability(g, bin_km=1.0, top_k=10)
    assert bst and all(r["captured_share"] > r["random_expected_share"] for r in bst)
    pt = hs.severe_bin_permutation_test(g, bin_km=1.0, min_crashes=5, n_perm=50, seed=42)
    assert pt["bins_tested"] >= 1
    assert 0.0 < pt["permutation_p_value"] <= 1.0
    assert 0.0 <= pt["bh_fdr_min_q"] <= 1.0


def test_full_pipeline_runs_on_synthetic_and_reports_required_fields(prepared, tmp_path):
    p, *_ = prepared
    res = run(p, out_dir=tmp_path, save_model=True)
    th = res["models"]["report_time"]["time_holdout"]
    assert {"macro_f1", "fatal_recall", "majority_baseline_macro_f1", "confusion_matrix"} <= set(th)
    assert th["fatal_recall"]["wilson95"][0] <= th["fatal_recall"]["wilson95"][1]
    assert "Mystery_Column" in res["audit"]["unreviewed_columns_need_owner_decision"]
    if "skipped" not in res["fatal_risk"]:
        assert "brier_diff_ci95_row_bootstrap" in res["fatal_risk"]
        assert "reliability_uncalibrated" in res["fatal_risk"]
        assert "reliability_calibrated" in res["fatal_risk"]
        assert "shap_fold_stability" in res["fatal_risk"]
        assert "alert_precision" in res["fatal_risk"]
        assert "alert_lift_over_random" in res["fatal_risk"]
    for sec in res["hotspots"].values():
        assert "corridor_summary" in sec
        assert "fixed_1km_bins" in sec
    assert (tmp_path / "severity_results.json").exists()
    json.loads((tmp_path / "severity_results.json").read_text())


def test_fetch_data_verifies_checksums_and_flags_missing(tmp_path):
    from citypulse import fetch_data as fd

    f1 = tmp_path / "csv-traffic-bangalore.csv"
    f1.write_text("a,b\n1,2\n", encoding="utf-8")
    h1 = fd.file_hash(f1, "sha256")
    (tmp_path / "CHECKSUMS.sha256").write_text(f"{h1}  csv-traffic-bangalore.csv\n", encoding="utf-8")

    rep = fd.verify_raw(tmp_path)
    assert rep["csv-traffic-bangalore.csv"]["ok"] is True
    assert rep["csv-routes-bangalore.csv"]["exists"] is False
    assert rep["Accdataset_hk_PS_BAEL_Combined.csv"]["ok"] is False
