"""End-to-end integration tests verifying frontend/ is cleanly attached to backend/citypulse/."""
from __future__ import annotations

import pytest
from citypulse import service
from citypulse.paths import ARTIFACTS

from frontend import config as fe_config
from frontend import loaders as fe_loaders

needs_all_artifacts = pytest.mark.skipif(
    not service.health_status()["all_ready"],
    reason="run train_traffic and train_crash first",
)


def test_service_health_reports_missing_artifacts_in_empty_dir(tmp_path):
    st = service.health_status(artifacts_dir=tmp_path)
    assert st["traffic_ready"] is False
    assert st["crash_ready"] is False
    assert st["all_ready"] is False
    assert set(st["missing_artifacts"]) == set(service.ARTIFACT_FILES.values())


def test_frontend_config_and_hotspot_filenames_match_backend_service():
    specs = service.get_corridor_specs()
    assert set(fe_config.CORRIDOR_BOUNDS) == set(specs)
    for sec, spec in specs.items():
        assert service.hotspot_bins_filename(sec) == f"hotspots_bins_{spec['csv_tag']}.csv"
        assert service.hotspot_segments_filename(sec) == f"hotspots_{spec['csv_tag']}.csv"
    assert service.hotspot_bins_filename("UNKNOWN") is None
    assert service.hotspot_segments_filename("UNKNOWN") is None


@needs_all_artifacts
def test_end_to_end_backend_frontend_contract_on_real_artifacts():
    health = fe_loaders.get_backend_health()
    assert health["all_ready"] is True
    assert health["served_traffic_model"] is not None
    assert health["served_crash_model"] is not None
    assert health["artifacts_dir"] == str(ARTIFACTS)

    # Traffic end-to-end through service + frontend loaders
    t_bundle = fe_loaders.get_traffic_bundle()
    routes = fe_loaders.get_routes()
    preds = fe_loaders.get_traffic_predictions()
    assert t_bundle is not None and routes is not None and preds is not None
    route_code = t_bundle["routes"][0]
    dist = float(t_bundle["route_distances"][route_code])
    fc = service.forecast_from_text(t_bundle, route_code, "28, 30, 33, 35, 36, 34", "2026-12-01 10:00", dist)
    assert fc["predicted_minutes"] > 0
    assert len(fc["drivers"]) == 5

    # Crash end-to-end through service + frontend loaders across BOTH highway corridors
    c_bundle = fe_loaders.get_crash_bundle()
    assert c_bundle is not None
    for sec, (lo_km, hi_km, mid_km) in fe_config.CORRIDOR_BOUNDS.items():
        assert lo_km < mid_km < hi_km
        inp = {c: c_bundle["categories"][c][0] for c in c_bundle["cats"]}
        inp.update({"hour": 14, "month": 6, "dow": 2, "chainage_km": mid_km, "Number_of_Vehicles": 2})
        res = service.score_crash(c_bundle, inp)
        assert res["section"] == sec
        assert sum(res["probabilities"].values()) == pytest.approx(1.0, abs=1e-6)
        assert len(res["drivers"]) == 5
        assert fe_loaders.get_hotspot_bins(sec) is not None
        assert fe_loaders.get_hotspot_segments(sec) is not None
