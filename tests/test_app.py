from pathlib import Path

import pytest
from citypulse.paths import ARTIFACTS

from frontend.loaders import parse_durations_input

streamlit_testing = pytest.importorskip("streamlit.testing.v1")
APP = str(Path(__file__).resolve().parents[1] / "frontend" / "app.py")

needs_traffic_artifacts = pytest.mark.skipif(
    not (ARTIFACTS / "traffic_model.joblib").exists(),
    reason="run python -m citypulse.train_traffic first",
)
needs_crash_artifacts = pytest.mark.skipif(
    not (ARTIFACTS / "severity_model.joblib").exists(),
    reason="run python -m citypulse.train_crash first",
)


@pytest.mark.parametrize("page", ["Overview", "Congestion forecast", "Crash severity", "Hotspots", "Model evaluation"])
def test_every_page_renders_without_exception(page):
    at = streamlit_testing.AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, [e.value for e in at.exception]


def test_frontend_shares_corridor_config_and_parser_with_backend():
    from citypulse import crash_data as cd
    from citypulse import predict

    from frontend import config as fe_cfg

    assert parse_durations_input is predict.parse_durations_input
    assert set(fe_cfg.CORRIDOR_BOUNDS) == set(cd.CORRIDOR_SPECS)
    for name, (lo, hi, mid) in fe_cfg.CORRIDOR_BOUNDS.items():
        spec = cd.CORRIDOR_SPECS[name]
        assert (lo, hi, mid) == (spec["min_km"], spec["max_km"], spec["default_km"])


def test_parse_durations_input_handles_valid_trailing_and_invalid():
    assert parse_durations_input("28, 30, 32") == [28.0, 30.0, 32.0]
    assert parse_durations_input("28, 30,") == [28.0, 30.0]
    for bad in ("", "   ", "28, , 30", "28, abc"):
        with pytest.raises(ValueError):
            parse_durations_input(bad)


def test_loaders_invalidate_cache_when_artifact_changes(tmp_path, monkeypatch):
    import json

    from frontend import loaders

    monkeypatch.setattr(loaders, "ARTIFACTS", tmp_path)
    p = tmp_path / "sample.json"
    p.write_text(json.dumps({"v": 1}), encoding="utf-8")
    assert loaders.read_json("sample.json") == {"v": 1}

    p.write_text(json.dumps({"v": 222}), encoding="utf-8")
    assert loaders.read_json("sample.json") == {"v": 222}

    p.unlink()
    assert loaders.read_json("sample.json") is None


@needs_traffic_artifacts
def test_congestion_forecast_button_and_invalid_input():
    at = streamlit_testing.AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value("Congestion forecast").run()
    at.button[0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error
    assert len(at.metric) >= 3

    at.text_input[0].set_value("28, , 30").run()
    at.button[0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(at.error) >= 1


@needs_crash_artifacts
def test_crash_severity_default_score_succeeds_without_error():
    at = streamlit_testing.AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value("Crash severity").run()
    at.button[0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error
    assert len(at.metric) >= 3
