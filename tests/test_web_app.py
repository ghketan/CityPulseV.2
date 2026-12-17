"""End-to-end ASGI tests for the CityPulse Starlette API and Stitch frontend."""
from __future__ import annotations

import json
import socket
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import anyio
import pytest
from citypulse import api, service

import run as launcher


def _asgi_request(
    app: Any,
    method: str,
    path: str,
    query_string: str = "",
    json_body: dict[str, Any] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    """Invoke a Starlette ASGI app directly without requiring httpx."""
    body_bytes = json.dumps(json_body).encode("utf-8") if json_body is not None else b""
    headers: list[tuple[bytes, bytes]] = [(b"host", b"testserver")]
    if json_body is not None:
        headers.append((b"content-type", b"application/json"))
        headers.append((b"content-length", str(len(body_bytes)).encode("ascii")))

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": query_string.encode("utf-8"),
        "headers": headers,
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }

    sent = False
    done_event = anyio.Event()
    status_code = 500
    resp_headers: dict[str, str] = {}
    chunks: list[bytes] = []

    async def receive() -> dict[str, Any]:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body_bytes, "more_body": False}
        await done_event.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = int(message["status"])
            for k, v in message.get("headers", []):
                resp_headers[k.decode("latin1").lower()] = v.decode("latin1")
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))
            if not message.get("more_body", False):
                done_event.set()

    async def _run() -> None:
        await app(scope, receive, send)

    anyio.run(_run)
    return status_code, resp_headers, b"".join(chunks)


def _get_json(app: Any, path: str, query_string: str = "") -> tuple[int, dict[str, Any]]:
    status, _, body = _asgi_request(app, "GET", path, query_string=query_string)
    return status, json.loads(body.decode("utf-8"))


def _post_json(app: Any, path: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    status, _, body = _asgi_request(app, "POST", path, json_body=payload)
    return status, json.loads(body.decode("utf-8"))


@pytest.mark.parametrize("route", ["/", "/traffic", "/crash-triage", "/stretches", "/help"])
def test_spa_routes_serve_stitch_shell(route: str) -> None:
    app = api.create_app()
    status, headers, body = _asgi_request(app, "GET", route)
    text = body.decode("utf-8")
    assert status == 200
    assert "text/html" in headers.get("content-type", "")
    assert "CityPulse" in text
    assert "expert-mode-toggle" in text
    assert "/assets/js/app.js" in text


@pytest.mark.parametrize(
    "asset_path",
    [
        "/assets/styles.css",
        "/assets/js/app.js",
        "/assets/js/core.js",
        "/assets/js/pages/home.js",
        "/assets/js/pages/traffic.js",
        "/assets/js/pages/crash.js",
        "/assets/js/pages/stretches.js",
        "/assets/js/pages/help.js",
    ],
)
def test_frontend_static_assets_served(asset_path: str) -> None:
    app = api.create_app()
    status, _, body = _asgi_request(app, "GET", asset_path)
    assert status == 200
    assert len(body) > 200


def test_missing_artifacts_return_clean_unavailable_responses(tmp_path: Path) -> None:
    app = api.create_app(artifacts_dir=tmp_path)

    status, health = _get_json(app, "/api/v1/health")
    assert status == 200
    assert health["all_ready"] is False
    assert len(health["missing_artifacts"]) >= 7

    ready_status, ready_payload = _get_json(app, "/api/v1/ready")
    assert ready_status == 503
    assert ready_payload["all_ready"] is False

    for endpoint in ("/api/v1/traffic/routes", "/api/v1/traffic/profile", "/api/v1/crash/metadata", "/api/v1/hotspots/nh9"):
        st, payload = _get_json(app, endpoint)
        assert st == 503
        assert "error" in payload


def test_ready_endpoint_rejects_corrupt_bundle_and_missing_profile(tmp_path: Path) -> None:
    import joblib

    (tmp_path / "traffic_results.json").write_text('{"served_model": "lgb", "final_test": {}}', encoding="utf-8")
    joblib.dump({}, tmp_path / "traffic_model.joblib")
    (tmp_path / "traffic_test_predictions.csv").write_text(
        "route_code,origin,target_time,target\nR1,2026-11-01 10:00:00,2026-11-01 11:00:00,20\n",
        encoding="utf-8",
    )
    (tmp_path / "routes.csv").write_text("route_code,label_short,label_full\nR1,Short,Full\n", encoding="utf-8")
    app = api.create_app(artifacts_dir=tmp_path)
    st, payload = _get_json(app, "/api/v1/ready")
    assert st == 503
    assert payload["traffic_ready"] is False
    assert "traffic_model.joblib" in payload["invalid_artifacts"]
    assert "traffic_profile.csv" in payload["missing_artifacts"]


def test_unknown_api_route_returns_404() -> None:
    app = api.create_app()
    status, payload = _get_json(app, "/api/v1/does-not-exist")
    assert status == 404
    assert "error" in payload


@pytest.mark.skipif(not service.health_status()["all_ready"], reason="Trained artifacts required")
def test_live_api_summary_and_traffic_endpoints() -> None:
    app = api.create_app()

    st, summary = _get_json(app, "/api/v1/summary")
    assert st == 200
    assert summary["health"]["all_ready"] is True
    assert summary["n_routes"] == 13

    st_ready, ready = _get_json(app, "/api/v1/ready")
    assert st_ready == 200
    assert ready["all_ready"] is True

    st, rdata = _get_json(app, "/api/v1/traffic/routes")
    assert st == 200
    assert len(rdata["routes"]) == 13
    first = rdata["routes"][0]

    st, replay = _get_json(app, "/api/v1/traffic/replay", urlencode({"route_code": first["route_code"], "window": "3d"}))
    assert st == 200
    assert replay["status"] in {"Smooth", "Slowing", "Heavy"}
    assert len(replay["history"]) >= 1
    assert isinstance(replay["recent_durations_168h"], list) and len(replay["recent_durations_168h"]) >= 2
    assert len(replay["why_sentences"]) >= 1
    assert len(replay["drivers"]) >= 1

    # Explicit IST (+05:30) and UTC (Z) timestamps on non-exact minutes must normalize cleanly without TypeError.
    date_part = replay["date"]
    hr = int(replay["hour"])
    st_tz, rep_tz = _get_json(
        app,
        "/api/v1/traffic/replay",
        urlencode({"route_code": first["route_code"], "target_time": f"{date_part}T{hr:02d}:00:00+05:30"}),
    )
    assert st_tz == 200
    assert rep_tz["target_time"] == replay["target_time"]

    import pandas as pd
    utc_iso = pd.Timestamp(replay["target_time"], tz="Asia/Kolkata").tz_convert("UTC").isoformat().replace("+00:00", "Z")
    st_utc, rep_utc = _get_json(
        app,
        "/api/v1/traffic/replay",
        urlencode({"route_code": first["route_code"], "target_time": utc_iso}),
    )
    assert st_utc == 200
    assert rep_utc["target_time"] == replay["target_time"]

    st, prof = _get_json(app, "/api/v1/traffic/profile", urlencode({"route_code": first["route_code"]}))
    assert st == 200
    assert len(prof["cells"]) == 168

    # Custom forecast: valid (omitted distance_km defaults to route median), partial-lag warning, & invalid
    st, fc = _post_json(
        app,
        "/api/v1/traffic/forecast",
        {
            "route_code": first["route_code"],
            "durations_text": "20, 22, 24, 25, 26",
            "last_hour": "2026-11-18 17:00",
        },
    )
    assert st == 200
    assert fc["predicted_minutes"] > 0
    assert fc["has_full_lags"] is False
    assert fc["partial_lag_warning"] is not None

    st_bad, bad_payload = _post_json(
        app,
        "/api/v1/traffic/forecast",
        {
            "route_code": first["route_code"],
            "durations_text": "only_one_bad_value",
            "last_hour": "2026-11-18 17:00",
            "distance_km": 10.0,
        },
    )
    assert st_bad == 400
    assert "error" in bad_payload


@pytest.mark.skipif(not service.health_status()["crash_ready"], reason="Crash artifacts required")
def test_live_api_crash_metadata_presets_and_hotspots() -> None:
    app = api.create_app()

    st, meta = _get_json(app, "/api/v1/crash/metadata")
    assert st == 200
    assert len(meta["corridors"]) == 2
    assert len(meta["presets"]) == 3

    # Verify undocumented codes are explicitly labeled and never guessed
    rf_opts = {o["code"]: o for o in meta["fields"]["Road_Feature_E"]["options"]}
    if "5" in rf_opts:
        assert "meaning not documented" in rf_opts["5"]["label"]
        assert rf_opts["5"]["documented"] is False

    # Every preset scores cleanly with probabilities summing to 1
    for preset in meta["presets"]:
        st_s, out = _post_json(app, "/api/v1/crash/score", preset["values"])
        assert st_s == 200
        assert abs(out["probabilities"]["Fatal"] + out["probabilities"]["Non-Fatal"] - 1.0) < 1e-6
        assert out["band"]["level"] in {"Low", "Elevated", "High"}
        assert out["band"]["display_label"] in {"Low", "Priority screen", "Elevated", "High risk"}
        assert isinstance(out["severity_class_note"], str)
        assert len(out["factor_items"]) >= 1

    # Mismatched section must be rejected with 400
    bad_sec = dict(meta["presets"][0]["values"])
    bad_sec["section"] = "NH-9 Pune-Solapur"  # preset 0 is on NH-2 (km 465)
    st_sec, sec_err = _post_json(app, "/api/v1/crash/score", bad_sec)
    assert st_sec == 400
    assert "does not match" in sec_err["error"]

    # Hotspots for both corridors (bins with >= 5 crashes) + invalid tag
    for tag, min_bins in (("nh9", 80), ("nh2", 100)):
        st_h, hs = _get_json(app, f"/api/v1/hotspots/{tag}")
        assert st_h == 200
        assert len(hs["bins"]) >= min_bins
        assert hs["corridor_summary"]["crashes"] > 1000
        assert "coordinates_present_columns" in hs

    st_404, _ = _get_json(app, "/api/v1/hotspots/nh99")
    assert st_404 == 404


def test_launcher_finds_next_free_port_when_busy() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        busy_port = blocker.getsockname()[1]

        chosen = launcher.find_available_port("127.0.0.1", busy_port)
        assert chosen is not None
        assert chosen > busy_port


@pytest.mark.skipif(not service.health_status()["all_ready"], reason="Trained artifacts required")
def test_inference_body_limit_and_rate_limiting() -> None:
    app = api.create_app(max_body_bytes=256, inference_rate_limit=2, inference_rate_window=60.0)
    # Oversized JSON payload must fail with 413 before parsing.
    st_big, err_big = _post_json(
        app,
        "/api/v1/traffic/forecast",
        {"route_code": "R", "durations_text": "20," * 200},
    )
    assert st_big == 413
    assert "limit" in err_big["error"].lower()

    # Rate limiter triggers 429 with Retry-After header after limit is exhausted.
    st1, _ = _post_json(app, "/api/v1/traffic/forecast", {"route_code": "BAD", "durations_text": "20, 21"})
    assert st1 == 400
    st2, hdrs2, body2 = _asgi_request(
        app, "POST", "/api/v1/traffic/forecast", json_body={"route_code": "BAD", "durations_text": "20, 21"}
    )
    assert st2 == 429
    assert "retry-after" in hdrs2
    assert "rate limit" in json.loads(body2.decode("utf-8"))["error"].lower()

