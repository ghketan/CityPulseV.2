"""End-to-end backend service & codebook contract tests (ready for any frontend client)."""
from __future__ import annotations

import pytest
from citypulse import codebook, predict, service
from citypulse.paths import ARTIFACTS

needs_all_artifacts = pytest.mark.skipif(
    not service.health_status()["all_ready"],
    reason="run train_traffic and train_crash first",
)


def test_service_health_reports_missing_artifacts_in_empty_dir(tmp_path):
    st = service.health_status(artifacts_dir=tmp_path)
    assert st["traffic_ready"] is False
    assert st["crash_ready"] is False
    assert st["all_ready"] is False
    assert set(st["missing_artifacts"]) <= set(service.ARTIFACT_FILES.values())
    assert len(st["missing_artifacts"]) == 6


def test_corridor_specs_and_hotspot_filenames():
    specs = service.get_corridor_specs()
    for sec, spec in specs.items():
        assert spec["min_km"] < spec["default_km"] < spec["max_km"]
        assert service.hotspot_bins_filename(sec) == f"hotspots_bins_{spec['csv_tag']}.csv"
        assert service.hotspot_segments_filename(sec) == f"hotspots_{spec['csv_tag']}.csv"
    assert service.hotspot_bins_filename("UNKNOWN") is None
    assert service.hotspot_segments_filename("UNKNOWN") is None


def test_codebook_labels_and_undocumented_code_guard():
    for col, label in codebook.CRASH_COLUMN_LABELS.items():
        assert "_" not in label, f"{col} label still has underscore: {label}"
    assert codebook.format_crash_value("Accident_Location_A", "1") == "Urban area"
    assert codebook.format_crash_value("Road_Feature_E", "4") == "Four+ lanes (with central divider)"
    assert codebook.format_crash_value("Nature_of_Accident_B1", "7b") == "Hit pedestrian"
    assert codebook.format_crash_value("Nature_of_Accident_B1", "7C") == "Hit parked vehicle"
    assert codebook.format_crash_value("Weather_Conditions_H", "2") == "Mist or fog"
    assert codebook.format_crash_value("Weather_Conditions_H", "NA") == "Not recorded"
    for col, code in [("Road_Feature_E", "5"), ("Road_Feature_E", "9"), ("Intersection_Type_G", "7"), ("Nature_of_Accident_B1", "7")]:
        assert not codebook.is_documented_code(col, code)
        assert "not documented" in codebook.format_crash_value(col, code).lower()


def test_risk_bands_and_duration_parser():
    levels = [service.risk_band(p, 0.077, prevalence=0.091)["level"] for p in (0.0, 0.03, 0.076, 0.077, 0.11, 0.25, 1.0)]
    assert levels == ["Low", "Low", "Low", "Elevated", "Elevated", "High", "High"]
    # Threshold-below-prevalence transparency
    near_avg = service.risk_band(0.084, 0.077, prevalence=0.091)
    assert near_avg["display_label"] == "Priority screen"
    assert near_avg["threshold_note"] is not None
    assert near_avg["per_100_exact"] == 8.4
    above_avg = service.risk_band(0.11, 0.077, prevalence=0.091)
    assert above_avg["display_label"] == "Elevated"
    assert above_avg["threshold_note"] is None
    # Human formatting for numeric crash features
    assert codebook.format_crash_feature_value("month", 11.0) == "November"
    assert codebook.format_crash_feature_value("dow", 5.0) == "Saturday"
    assert codebook.format_crash_feature_value("hour", 22.0) == "22:00"
    assert codebook.format_crash_feature_value("Number_of_Vehicles", 1.0) == "1 vehicle"
    assert predict.parse_durations_input("28, 30, 32") == [28.0, 30.0, 32.0]
    assert predict.parse_durations_input("28, 30,") == [28.0, 30.0]
    for bad in ("", "   ", "28, , 30", "28, abc"):
        with pytest.raises(ValueError):
            predict.parse_durations_input(bad)


@needs_all_artifacts
def test_end_to_end_backend_service_on_real_artifacts():
    health = service.health_status()
    assert health["all_ready"] is True
    assert health["served_traffic_model"] is not None
    assert health["served_crash_model"] is not None
    assert health["artifacts_dir"] == str(ARTIFACTS)

    t_bundle = service.load_joblib(service.artifact_path(service.ARTIFACT_FILES["traffic_model"]))
    routes = service.load_csv(service.artifact_path(service.ARTIFACT_FILES["routes"]))
    preds = service.load_csv(
        service.artifact_path(service.ARTIFACT_FILES["traffic_predictions"]),
        parse_dates=("target_time",),
    )
    assert t_bundle is not None and routes is not None and preds is not None
    route_code = t_bundle["routes"][0]
    dist = float(t_bundle["route_distances"][route_code])
    fc = service.forecast_from_text(t_bundle, route_code, "28, 30, 33, 35, 36, 34", "2026-12-01 10:00", dist)
    assert fc["predicted_minutes"] > 0
    assert len(fc["drivers"]) == 5

    clean = preds.dropna(subset=["target_time"])
    route_preds = clean.loc[clean["route_code"] == route_code].sort_values(by="target_time")
    rep = service.replay_traffic_moment(t_bundle, preds, route_code, route_preds["target_time"].iloc[-5], dist)
    assert rep["predicted_minutes"] > 0 and rep["actual_minutes"] > 0
    assert len(rep["why_sentences"]) >= 1

    c_bundle = service.load_joblib(service.artifact_path(service.ARTIFACT_FILES["crash_model"]))
    assert c_bundle is not None
    for pname, preset in codebook.CRASH_PRESETS.items():
        res = service.score_crash(c_bundle, preset["values"])
        assert res["section"] == preset["section"], pname
        assert sum(res["probabilities"].values()) == pytest.approx(1.0, abs=1e-6)
        assert len(service.explain_crash_in_words(res["drivers"])) >= 1
        bins_name = service.hotspot_bins_filename(preset["section"])
        segs_name = service.hotspot_segments_filename(preset["section"])
        assert bins_name is not None and service.load_csv(service.artifact_path(bins_name)) is not None
        assert segs_name is not None and service.load_csv(service.artifact_path(segs_name)) is not None
