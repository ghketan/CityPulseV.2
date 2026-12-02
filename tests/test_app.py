from pathlib import Path

import pytest

from citypulse.paths import ARTIFACTS

streamlit_testing = pytest.importorskip("streamlit.testing.v1")
APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")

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


@needs_traffic_artifacts
def test_congestion_forecast_button_and_invalid_input():
    at = streamlit_testing.AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value("Congestion forecast").run()
    # Valid default click
    at.button[0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error
    assert len(at.metric) >= 3

    # Malformed input shows clean error, no exception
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
