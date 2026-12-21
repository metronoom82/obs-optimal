"""
Tests voor Fase 3: FastAPI backend (`api_server.py`) en frontend-serving.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from obs_4k_optimizer import config_writer, utils
from obs_4k_optimizer.api_server import app, find_frontend_dist
from obs_4k_optimizer.constants import APP_NAME, TARGET_PROFILE_NAME


@pytest.fixture
def client():
    return TestClient(app)


def sample_scan():
    return {
        "profile": "high",
        "gpus": [{"name": "NVIDIA GeForce RTX 4070", "vendor": "NVIDIA", "vram_mb": 12288, "load_percent": 0, "driver_version": "1", "architecture": "Ada"}],
        "cpu": {"name": "Test CPU", "physical_cores": 8, "logical_cores": 16},
        "ram": {"total_gb": 32, "available_gb": 20},
        "encoders": ["nvenc_h264", "nvenc_hevc", "x264"],
    }


def test_status_returns_200(client):
    resp = client.get("/api/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["name"] == APP_NAME
    assert isinstance(data["obs_running"], bool)
    assert isinstance(data["version"], str)


def test_optimize_returns_settings_directly_without_wrapping(client):
    resp = client.post("/api/optimize", json={"scan_result": sample_scan(), "preferences": {"profile": "high"}})
    assert resp.status_code == 200, resp.text
    s = resp.json()
    assert "video" in s and "output" in s and "audio" in s
    assert "settings" not in s or s.get("video") is not None
    assert "obs_encoder" in s["output"]
    assert "data" not in s, "api/optimize moet de instellingen direct teruggeven (niet in 'data' of 'settings' verpakt)"


def test_optimize_with_minimal_scan_or_empty_body_still_200(client):
    # Lege body -> server mag dan een verse scan doen en settings geven (200).
    resp = client.post("/api/optimize", json={})
    assert resp.status_code == 200, resp.text
    assert "output" in resp.json()


def test_apply_http_200_and_success_false_when_obs_running(obs_running, obs_tree, client):
    before = obs_tree.sha256_map()
    resp = client.post("/api/apply", json={"foo": "bar"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is False
    assert "data" not in body, "Geen dubbele {success, data} wrapping!"
    assert body["errors"]
    assert obs_tree.sha256_map() == before


def test_apply_http_200_and_success_false_on_validation_error(obs_closed, obs_tree, client):
    before = obs_tree.sha256_map()
    resp = client.post("/api/apply", json={"video": {"fps": 999}})
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is False
    assert body["errors"]
    assert obs_tree.sha256_map() == before


def test_apply_called_once_and_writes_correctly(obs_closed, obs_tree, client, monkeypatch: pytest.MonkeyPatch):
    calls = []
    original_apply = config_writer.apply_all_settings

    def counted_apply(settings, *args, **kwargs):
        calls.append(settings)
        return original_apply(settings, *args, **kwargs)

    monkeypatch.setattr(config_writer, "apply_all_settings", counted_apply)

    opt_resp = client.post("/api/optimize", json={"scan_result": sample_scan()})
    assert opt_resp.status_code == 200
    settings = opt_resp.json()

    resp = client.post("/api/apply", json=settings)
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True, body["errors"]
    assert len(calls) == 1, "POST /api/apply moet apply_all_settings precies één keer aanroepen"
    assert body["backup_dir"]
    assert (obs_tree.obs_dir / "basic" / "profiles" / TARGET_PROFILE_NAME / "recordEncoder.json").is_file()


def test_backups_list_and_reset_endpoints(client, obs_closed, obs_tree):
    # Zonder backups moet /api/reset ook gewoon HTTP 200 geven met success=False (nooit 500!).
    r0 = client.post("/api/reset", json={})
    assert r0.status_code == 200, r0.text
    assert r0.json()["success"] is False

    # Lege body POST (curl -X POST zonder -d) mag ook geen 422/500 geven.
    r0b = client.post("/api/reset")
    assert r0b.status_code == 200, r0b.text

    b_list0 = client.get("/api/backups")
    assert b_list0.status_code == 200
    assert isinstance(b_list0.json(), list)

    s = client.post("/api/optimize", json={"scan_result": sample_scan()}).json()
    a = client.post("/api/apply", json=s)
    assert a.json()["success"] is True

    b_list1 = client.get("/api/backups")
    assert b_list1.status_code == 200
    assert len(b_list1.json()) >= 1

    # Rollback met OBS draaiend -> HTTP 200, success False!
    orig_flag = utils.is_obs_running
    utils.is_obs_running = lambda: True
    try:
        rb_blocked = client.post("/api/reset", json={})
        assert rb_blocked.status_code == 200
        assert rb_blocked.json()["success"] is False
    finally:
        utils.is_obs_running = orig_flag

    rb = client.post("/api/reset", json={})
    assert rb.status_code == 200
    assert rb.json()["success"] is True
    assert obs_tree.global_ini.read_bytes() == obs_tree.original_global_bytes


def test_audio_preferences_flow_actually_used_by_apply(client, obs_closed, obs_tree):
    g = client.get("/api/audio")
    assert g.status_code == 200
    g_data = g.json()
    assert isinstance(g_data["include_mix"], bool)
    assert isinstance(g_data["track_names"], list) and len(g_data["track_names"]) == 3

    p = client.post(
        "/api/audio",
        json={"include_mix": False, "track_names": ["Stem opgenomen", "PC-geluid", "Mix groep"]},
    )
    assert p.status_code == 200, p.text
    p_data = p.json()
    assert p_data["success"] is True
    assert p_data["include_mix"] is False
    assert p_data["track_names"] == ["Stem opgenomen", "PC-geluid", "Mix groep"]

    # Opgeslagen voorkeur zit in preferences.json onder get_app_data_dir()
    prefs_file = utils.get_app_data_dir() / "preferences.json"
    assert prefs_file.is_file()

    # determine_settings zonder extra audio voorkeuren moet de opgeslagen audio-voorkeuren oppikken,
    # en apply_all_settings moet die dan echt in basic.ini en scene-kopie wegschrijven!
    s = client.post("/api/optimize", json={"scan_result": sample_scan()}).json()
    assert s["audio"]["include_mix"] is False
    assert s["audio"]["track_names"][:2] == ["Stem opgenomen", "PC-geluid"]
    assert s["audio"]["num_tracks"] == 2

    res = config_writer.apply_all_settings(s)
    assert res["success"] is True
    basic_raw = (Path(res["profile_dir"]) / "basic.ini").read_text(encoding="utf-8")
    assert "RecTracks=3" in basic_raw
    assert "Track1Name=Stem opgenomen" in basic_raw
    assert "Track2Name=PC-geluid" in basic_raw


def test_audio_post_invalid_payload_gives_4xx_not_500(client):
    bad = client.post("/api/audio", json={"include_mix": True, "track_names": ["Slechts één"]})
    assert 400 <= bad.status_code < 500
    bad2 = client.post("/api/audio", json={"track_names": ["ok", "", "drie"]})
    assert 400 <= bad2.status_code < 500


@pytest.mark.parametrize("path", ["/", "/scan", "/optimize", "/configure", "/audio", "/onbekende-spa-route"])
def test_spa_routes_return_index_html_on_refresh(client, path: str):
    dist = find_frontend_dist()
    if not (dist / "index.html").is_file():
        pytest.skip("app/dist/index.html is nog niet gebouwd")
    resp = client.get(path)
    assert resp.status_code == 200, f"F5 op {path} gaf {resp.status_code}"
    assert "text/html" in resp.headers.get("content-type", "")
    assert 'id="root"' in resp.text
    # Controleer dat assets met absolute root pad geladen worden (base '/')
    assert 'src="/assets/' in resp.text


def test_unknown_api_route_returns_404_json(client):
    resp = client.get("/api/bestaat-echt-niet")
    assert resp.status_code == 404
    assert "application/json" in resp.headers.get("content-type", "")
    assert isinstance(resp.json(), dict)


def test_built_js_asset_is_served(client):
    dist = find_frontend_dist()
    assets = dist / "assets"
    if not assets.is_dir():
        pytest.skip("Geen assets map gevonden")
    js_files = sorted(assets.glob("*.js"))
    assert js_files, "Minstens één gebouwd JS bestand aanwezig in app/dist/assets"
    resp = client.get(f"/assets/{js_files[0].name}")
    assert resp.status_code == 200
    assert "javascript" in resp.headers.get("content-type", "")


def test_websocket_client_import_and_safe_test():
    from obs_4k_optimizer import websocket_client

    assert not hasattr(websocket_client, "model")
    c = websocket_client.OBSWebSocketClient(port=1)  # poort 1: connect faalt direct/netjes
    assert c.connect() is False
    assert c.is_connected() is False
    out = websocket_client.test_websocket_connection(port=1)
    assert out["success"] is False
