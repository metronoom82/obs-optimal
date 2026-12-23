"""
Tests voor de audio-extra: instelbare 4-sporen routing, filterketens en
Application Audio Capture (Discord/spel) — legacy 3-sporen model blijft exact
onveranderd (dat wordt elders al afgedekt; hier alleen de nieuwe paden).

Dekt:
- build_audio_settings met `routing` (maskers, RecTracks, num_tracks, 4 namen).
- normalize_routing / normalize_filter_cfg / normalize_app_capture (validatie + clamps).
- Voorkeuren roundtrip in preferences.json (nieuwe sleutels + wissen met null).
- validate_audio_tracks voor het routing-model.
- Scene-toepassing: Discord App-capture bron + scene-item, filterketens in
  verwerkingsvolgorde (gain -> compressor -> limiter), idempotent, FLV single-track.
- End-to-end apply_all_settings + verify_config met routing op de obs_tree-fixture.
- API GET/POST /api/audio voor het uitgebreide model (incl. 400-validatie).
"""

import json
from pathlib import Path
from typing import Dict

import pytest
from fastapi.testclient import TestClient

from obs_4k_optimizer import audio_setup, config_writer, optimizer, utils
from obs_4k_optimizer.api_server import app
from obs_4k_optimizer.constants import (
    APP_CAPTURE_SOURCE_ID,
    DEFAULT_ROUTING,
    DISCORD_SOURCE_NAME,
    DISCORD_SOURCE_UUID,
    FILTER_NAME_SUFFIX,
    GAME_SOURCE_NAME,
    GAME_SOURCE_UUID,
    TARGET_PROFILE_NAME,
)

NEW_NAMES = ["Game", "Microfoon", "Mic + Discord", "Alles"]
NEW_ROUTING = {"game": [1, 4], "mic": [2, 3, 4], "discord": [3, 4]}


@pytest.fixture
def client():
    return TestClient(app)


def make_new_settings(**audio_overrides) -> Dict:
    scan = {
        "profile": "high",
        "gpus": [{"name": "NVIDIA GeForce RTX 3060", "vendor": "NVIDIA", "vram_mb": 12288}],
        "encoders": ["nvenc_h264", "nvenc_hevc", "x264"],
    }
    s = optimizer.determine_settings(scan, {"profile": "high"})
    base = {
        "routing": NEW_ROUTING,
        "track_names": NEW_NAMES,
        "filters": {"enabled": True, "preset": "standaard"},
        "app_capture": {"discord_enabled": True, "discord_process": "Discord.exe", "game_process": ""},
    }
    base.update(audio_overrides)
    s["audio"] = audio_setup.build_audio_settings(base=base)
    ok, errs = optimizer.validate_settings(s)
    assert ok, errs
    return s


def scene_by_name(scene_data: Dict) -> Dict:
    out = {}
    for src in scene_data.get("sources", []):
        if isinstance(src, dict):
            out[src.get("name", "")] = src
    return out


# ---------------------------------------------------------------- build/validatie


def test_build_audio_settings_routing_model():
    cfg = audio_setup.build_audio_settings(
        base={"routing": NEW_ROUTING, "track_names": NEW_NAMES}
    )
    assert cfg["rec_tracks"] == 15          # bits 1|2|4|8 = alle 4 sporen
    assert cfg["mic_mixers"] == 14          # 2+4+8 = sporen 2,3,4
    assert cfg["desktop_mixers"] == 9       # 1+8 = sporen 1,4
    assert cfg["discord_mixers"] == 12      # 4+8 = sporen 3,4
    assert cfg["num_tracks"] == 4
    assert cfg["track_names"] == NEW_NAMES
    assert cfg["routing"] == NEW_ROUTING
    ok, errs = audio_setup.validate_audio_tracks(cfg)
    assert ok, errs


def test_build_audio_settings_legacy_zonder_routing_ongewijzigd():
    cfg = audio_setup.build_audio_settings(
        base={"include_mix": True, "track_names": ["Microfoon", "Systeemgeluid", "Mix"]}
    )
    assert cfg["routing"] is None
    assert cfg["rec_tracks"] == 7 and cfg["mic_mixers"] == 5 and cfg["desktop_mixers"] == 6
    assert cfg["num_tracks"] == 3 and len(cfg["track_names"]) == 3


def test_validate_audio_tracks_routing_fout_rec_tracks():
    cfg = audio_setup.build_audio_settings(base={"routing": NEW_ROUTING, "track_names": NEW_NAMES})
    cfg["rec_tracks"] = 7  # sabotage
    ok, errs = audio_setup.validate_audio_tracks(cfg)
    assert not ok and any("RecTracks" in e for e in errs)


def test_normalize_routing_krinkt_en_vult_aan():
    r = audio_setup.normalize_routing(
        {"mic": [9, 2, 2, "x", True], "discord": "junk"}  # True is int-vervals: wordt genegeerd? nee: int(True)=1
    )
    # True -> int(True)==1 wordt geaccepteerd als spoor 1 (int-cast), 9 en "x" vallen af,
    # duplicaten worden verwijderd, ontbrekende soorten vallen terug op de standaard.
    assert r["mic"] == [1, 2], r["mic"]
    assert r["game"] == list(DEFAULT_ROUTING["game"])
    assert r["discord"] == list(DEFAULT_ROUTING["discord"])
    r2 = audio_setup.normalize_routing({"mic": [], "game": [1], "discord": [3, 4]})
    assert r2["mic"] == []


def test_normalize_filter_cfg_clamps_en_presets():
    cfg = audio_setup.normalize_filter_cfg(
        {"enabled": True, "preset": "strak",
         "sources": {"mic": {"gain_db": 999, "ratio": 0.1, "threshold_db": "junk"}}}
    )
    assert cfg["preset"] == "strak"
    mic = cfg["sources"]["mic"]
    assert mic["gain_db"] == 30.0            # geclamd naar OBS max (gain filter: -30..30)
    assert mic["ratio"] == 1.0               # geclamd naar OBS min (1..32)
    assert mic["threshold_db"] == -20.0      # "junk" -> presetwaarde strak
    # standaard-preset waarden zijn aanwezig voor game/discord
    assert cfg["sources"]["game"]["limiter_db"] == -1.0
    assert audio_setup.normalize_filter_cfg(None) is None
    assert audio_setup.normalize_filter_cfg({"preset": "onbekend"})["preset"] == "standaard"


def test_normalize_app_capture_schoont_procesnamen_op():
    ac = audio_setup.normalize_app_capture(
        {"discord_enabled": False, "discord_process": "  Discord.exe:evil/../x  ", "game_game": 1}
    )
    assert ac["discord_enabled"] is False
    assert ":" not in ac["discord_process"] and "/" not in ac["discord_process"]
    assert ac["discord_process"].startswith("Discord.exe")
    assert ac["game_process"] == ""
    # default zonder config
    d = audio_setup.normalize_app_capture({})
    assert d == {"discord_enabled": True, "discord_process": "Discord.exe", "game_process": ""}


def test_track_names_drie_of_vier():
    assert len(audio_setup.clean_track_names(["a", "b", "c"])) == 3
    names4 = audio_setup.clean_track_names(["a", "b", "c", "d"])
    assert names4 == ["a", "b", "c", "d"]
    # lege 4e naam wordt opgevuld met de standaard "Alles"
    filled = audio_setup.clean_track_names(["a", "b", "c", "  "])
    assert len(filled) == 4 and filled[3] == "Alles"


# ---------------------------------------------------------------- voorkeuren


def test_prefs_roundtrip_nieuw_model_en_wissen(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    saved = audio_setup.save_audio_preferences(
        {"routing": NEW_ROUTING, "track_names": NEW_NAMES,
         "filters": {"enabled": True, "preset": "zacht"},
         "app_capture": {"discord_enabled": True, "discord_process": "Discord.exe",
                         "game_process": "game.exe"}}
    )
    assert saved["saved"] is True and saved["rec_tracks"] == 15
    back = audio_setup.load_audio_preferences()
    assert back["routing"] == NEW_ROUTING
    assert back["filters"]["preset"] == "zacht"
    assert back["app_capture"]["game_process"] == "game.exe"

    # Gedeeltelijke update behoudt routing; expliciet null wist alles.
    audio_setup.save_audio_preferences({"include_mix": False, "track_names": ["x", "y", "z"]})
    mid = audio_setup.load_audio_preferences()
    assert mid["routing"] == NEW_ROUTING and mid["include_mix"] is False

    audio_setup.save_audio_preferences(
        {"routing": None, "filters": None, "app_capture": None,
         "include_mix": True, "track_names": ["Microfoon", "Systeemgeluid", "Mix"]}
    )
    cleared = audio_setup.load_audio_preferences()
    assert cleared["routing"] is None and cleared["filters"] is None and cleared["app_capture"] is None


# ---------------------------------------------------------------- scene-toepassing


def base_scene() -> Dict:
    return {
        "name": "Original",
        "current_scene": "Hoofd",
        "sources": [
            {"name": "Microfoon", "id": "wasapi_input_capture", "mixers": 63, "settings": {}},
            {"name": "Game-geluid", "id": "wasapi_output_capture", "mixers": 63},
            {"name": "Webcam", "id": "dshow_input", "mixers": 63, "settings": {"res": "1280x720"}},
            {
                "name": "Hoofd",
                "id": "scene",
                "settings": {"items": [{"name": "Microfoon", "id": 1}]},
            },
        ],
        "AuxAudioDevice1": {"name": "Microfoon/Aux", "id": "wasapi_input_capture", "mixers": 63},
        "DesktopAudioDevice1": {"name": "Bureaubladgeluid", "id": "wasapi_output_capture", "mixers": 63},
    }


def test_scene_routing_maskers_discord_bron_en_filters():
    cfg = audio_setup.build_audio_settings(
        base={"routing": NEW_ROUTING, "track_names": NEW_NAMES,
              "filters": {"enabled": True, "preset": "standaard"},
              "app_capture": {"discord_enabled": True, "discord_process": "Discord.exe"}}
    )
    scene = base_scene()
    stats = audio_setup.apply_audio_routing_to_scene_data(scene, cfg)

    assert stats["model"] == "routing"
    assert stats["app_capture_created"] == 1
    by = scene_by_name(scene)
    assert by["Microfoon"]["mixers"] == 14
    assert by["Game-geluid"]["mixers"] == 9
    assert scene["AuxAudioDevice1"]["mixers"] == 14
    assert scene["DesktopAudioDevice1"]["mixers"] == 9
    # Niet-audio bronnen blijven ongemoeid
    assert by["Webcam"]["mixers"] == 63

    # Discord App-capture bron: juiste id/settings/uuid/masker + keten
    d = by[DISCORD_SOURCE_NAME]
    assert d["id"] == APP_CAPTURE_SOURCE_ID
    assert d["uuid"] == DISCORD_SOURCE_UUID
    assert d["settings"] == {"window": "::Discord.exe", "priority": 2}
    assert d["mixers"] == 12
    assert [f["id"] for f in d["filters"]] == ["gain_filter", "compressor_filter", "limiter_filter"]
    # standaard-preset: discord gain -6 dB, ratio 3, limiter ceiling -1 dB
    assert d["filters"][0]["settings"] == {"db": -6.0}
    assert d["filters"][1]["settings"]["ratio"] == 3.0
    assert d["filters"][1]["settings"]["sidechain_source"] == "none"
    assert d["filters"][2]["settings"] == {"threshold": -1.0, "release_time": 60}

    # Scene-item: bestaat, is zichtbaar en verwijst met uuid+naam
    items = scene_by_name(scene)["Hoofd"]["settings"]["items"]
    match = [i for i in items if i.get("name") == DISCORD_SOURCE_NAME]
    assert len(match) == 1
    assert match[0]["source_uuid"] == DISCORD_SOURCE_UUID
    assert match[0]["visible"] is True
    assert isinstance(match[0]["id"], int) and match[0]["id"] > 1

    # Mic-bron draagt ook onze keten (verwerkingsvolgorde!)
    assert [f["id"] for f in by["Microfoon"]["filters"]] == [
        "gain_filter", "compressor_filter", "limiter_filter"
    ]


def test_scene_routing_idempotent_zonder_dubbelingen():
    cfg = audio_setup.build_audio_settings(
        base={"routing": NEW_ROUTING, "track_names": NEW_NAMES,
              "filters": {"enabled": True, "preset": "standaard"}}
    )
    scene = base_scene()
    audio_setup.apply_audio_routing_to_scene_data(scene, cfg)
    stats2 = audio_setup.apply_audio_routing_to_scene_data(scene, cfg)
    assert stats2["app_capture_created"] == 0
    by = scene_by_name(scene)
    assert sum(1 for n in by if n == DISCORD_SOURCE_NAME) == 1
    items = by["Hoofd"]["settings"]["items"]
    assert sum(1 for i in items if i.get("name") == DISCORD_SOURCE_NAME) == 1
    # filters niet verdubbeld
    assert len(by["Microfoon"]["filters"]) == 3


def test_scene_routing_filtersuit_houdt_gebruikersfilters():
    cfg_on = audio_setup.build_audio_settings(
        base={"routing": NEW_ROUTING, "track_names": NEW_NAMES,
              "filters": {"enabled": True, "preset": "standaard"}}
    )
    cfg_off = audio_setup.build_audio_settings(
        base={"routing": NEW_ROUTING, "track_names": NEW_NAMES,
              "filters": {"enabled": False, "preset": "uit"}}
    )
    scene = base_scene()
    scene["sources"][0]["filters"] = [{"id": "noise_gate_filter", "name": "Eigen gate"}]
    audio_setup.apply_audio_routing_to_scene_data(scene, cfg_on)
    by = scene_by_name(scene)
    assert any(f["name"].endswith(FILTER_NAME_SUFFIX) for f in by["Microfoon"]["filters"])

    audio_setup.apply_audio_routing_to_scene_data(scene, cfg_off)
    by2 = scene_by_name(scene)
    assert [f["name"] for f in by2["Microfoon"]["filters"]] == ["Eigen gate"]
    # discord bron bestaat nog maar heeft geen filters meer
    assert "filters" not in by2[DISCORD_SOURCE_NAME]


def test_scene_routing_spelproces_en_discord_uit():
    cfg = audio_setup.build_audio_settings(
        base={"routing": NEW_ROUTING, "track_names": NEW_NAMES,
              "app_capture": {"discord_enabled": False, "discord_process": "Discord.exe",
                              "game_process": "mijnspel.exe"}}
    )
    scene = base_scene()
    stats = audio_setup.apply_audio_routing_to_scene_data(scene, cfg)
    by = scene_by_name(scene)
    assert DISCORD_SOURCE_NAME not in by
    g = by[GAME_SOURCE_NAME]
    assert g["settings"] == {"window": "::mijnspel.exe", "priority": 2}
    assert g["mixers"] == 9  # game-masker sporen 1 en 4
    assert stats["app_capture_created"] == 1


def test_scene_routing_flv_single_track_forceert_masker_1():
    cfg = audio_setup.build_audio_settings(base={"routing": NEW_ROUTING, "track_names": NEW_NAMES})
    scene = base_scene()
    stats = audio_setup.apply_audio_routing_to_scene_data(scene, cfg, single_track=True)
    by = scene_by_name(scene)
    assert by["Microfoon"]["mixers"] == 1
    assert by["Game-geluid"]["mixers"] == 1
    assert by[DISCORD_SOURCE_NAME]["mixers"] == 1
    assert stats["mic_mixers"] == 1 and stats["discord_mixers"] == 1


def test_scene_routing_lege_discord_spooren_maken_geen_bron():
    cfg = audio_setup.build_audio_settings(
        base={"routing": {"game": [1, 4], "mic": [2, 3, 4], "discord": []},
              "track_names": NEW_NAMES}
    )
    scene = base_scene()
    stats = audio_setup.apply_audio_routing_to_scene_data(scene, cfg)
    assert DISCORD_SOURCE_NAME not in scene_by_name(scene)
    assert stats["app_capture_created"] == 0


# ---------------------------------------------------------------- end-to-end apply


def test_apply_end_to_end_met_routing(obs_closed, obs_tree):
    s = make_new_settings()
    res = config_writer.apply_all_settings(s)
    assert res["success"] is True, res.get("errors")

    ini = utils.ObsIni.from_file(Path(res["profile_dir"]) / "basic.ini")
    assert ini.get("AdvOut", "RecTracks") == "15"
    assert ini.get("AdvOut", "Track1Name") == "Game"
    assert ini.get("AdvOut", "Track4Name") == "Alles"

    scene_path = Path(res["scene_collection_path"])
    scene_data = json.loads(scene_path.read_text(encoding="utf-8-sig"))
    by = scene_by_name(scene_data)
    assert DISCORD_SOURCE_NAME in by
    assert by[DISCORD_SOURCE_NAME]["settings"]["window"] == "::Discord.exe"
    assert any(f["name"] == f"Gain{FILTER_NAME_SUFFIX}" for f in by["Microfoon"].get("filters", []))

    # verify_config groen (inclusief scene-inhoudscontrole)
    ok, errs = config_writer.verify_config(s, obs_dir=obs_tree.obs_dir)
    assert ok, errs

    # Originele bestanden byte-identiek
    for path, expected in obs_tree.original_files.items():
        assert path.read_bytes() == expected, f"Origineel gewijzigd: {path}"

    # Rollback brengt alles byte-identiek terug
    rb = config_writer.rollback_last_backup()
    assert rb["success"] is True, rb.get("errors")
    for path, expected in obs_tree.original_files.items():
        assert path.read_bytes() == expected


def test_apply_end_to_end_met_spelproces_verifieert(obs_closed, obs_tree):
    s = make_new_settings(
        app_capture={"discord_enabled": True, "discord_process": "Discord.exe",
                     "game_process": "spelletje.exe"}
    )
    res = config_writer.apply_all_settings(s)
    assert res["success"] is True, res.get("errors")
    scene_data = json.loads(Path(res["scene_collection_path"]).read_text(encoding="utf-8-sig"))
    by = scene_by_name(scene_data)
    assert by[GAME_SOURCE_NAME]["settings"] == {"window": "::spelletje.exe", "priority": 2}
    ok, errs = config_writer.verify_config(s, obs_dir=obs_tree.obs_dir)
    assert ok, errs


# ---------------------------------------------------------------- API


def test_api_audio_get_breidt_uit_en_blijft_legacy(client):
    g = client.get("/api/audio").json()
    assert set(g.keys()) >= {"include_mix", "track_names", "routing", "filters", "app_capture"}
    # verse voorkeuren -> legacy defaults (3 namen, geen routing)
    assert g["track_names"] == ["Microfoon", "Systeemgeluid", "Mix"]
    assert g["routing"] is None and g["filters"] is None and g["app_capture"] is None


def test_api_audio_post_volledig_nieuw_model(client):
    payload = {
        "routing": NEW_ROUTING,
        "track_names": NEW_NAMES,
        "filters": {"enabled": True, "preset": "strak"},
        "app_capture": {"discord_enabled": True, "discord_process": "Discord.exe",
                        "game_process": "game.exe"},
    }
    r = client.post("/api/audio", json=payload)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["success"] is True
    assert data["track_names"] == NEW_NAMES
    assert data["routing"] == NEW_ROUTING
    assert data["filters"]["preset"] == "strak"
    assert data["app_capture"]["game_process"] == "game.exe"
    assert data["rec_tracks"] == 15 and data["num_tracks"] == 4

    g = client.get("/api/audio").json()
    assert g["routing"] == NEW_ROUTING
    assert g["filters"]["preset"] == "strak"


def test_api_audio_post_deeltelijke_routing_behoudt_rest(client):
    client.post("/api/audio", json={"routing": NEW_ROUTING, "track_names": NEW_NAMES})
    r = client.post("/api/audio", json={"routing": {"mic": [1]}})
    assert r.status_code == 200, r.text
    g = client.get("/api/audio").json()
    assert g["routing"]["mic"] == [1]
    assert g["routing"]["game"] == [1, 4]     # behouden
    assert g["routing"]["discord"] == [3, 4]  # behouden


def test_api_audio_post_validatie_400(client):
    assert client.post("/api/audio", json={"routing": "junk"}).status_code == 400
    assert client.post("/api/audio", json={"routing": {"mic": [99]}}).status_code == 400
    assert client.post("/api/audio", json={"routing": {"bogus": [1]}}).status_code == 400
    assert client.post("/api/audio", json={"track_names": ["a", "b", "c", "d", "e"]}).status_code == 400
    assert client.post(
        "/api/audio", json={"filters": {"preset": "knallend"}}
    ).status_code == 400
    assert client.post("/api/audio", json={"app_capture": 42}).status_code == 400
    # expliciet wissen met null mag wel
    assert client.post(
        "/api/audio", json={"routing": None, "filters": None, "app_capture": None}
    ).status_code == 200


def test_api_optimize_pikt_opgeslagen_routing_op(client):
    client.post("/api/audio", json={"routing": NEW_ROUTING, "track_names": NEW_NAMES,
                                    "filters": {"enabled": True, "preset": "standaard"}})
    scan = {
        "profile": "high",
        "gpus": [{"name": "NVIDIA GeForce RTX 4070", "vendor": "NVIDIA", "vram_mb": 12288}],
        "cpu": {"name": "Test CPU", "physical_cores": 8, "logical_cores": 16},
        "ram": {"total_gb": 32, "available_gb": 20},
        "encoders": ["nvenc_h264", "nvenc_hevc", "x264"],
    }
    s = client.post("/api/optimize", json={"scan_result": scan}).json()
    assert s["audio"]["routing"] == NEW_ROUTING
    assert s["audio"]["rec_tracks"] == 15
    assert s["audio"]["track_names"] == NEW_NAMES
    assert s["audio"]["filters"]["preset"] == "standaard"
    assert s["audio"]["app_capture"]["discord_process"] == "Discord.exe"


# ---------------------------------------------------------------- CLI-guide


def test_audio_guide_routing_toont_nieuwe_spooren():
    guide = audio_setup.generate_audio_routing_guide(
        prefs={"routing": NEW_ROUTING, "track_names": NEW_NAMES,
               "filters": {"enabled": True, "preset": "standaard"},
               "app_capture": {"discord_enabled": True, "discord_process": "Discord.exe"}}
    )
    assert "RecTracks = 15" in guide
    assert "Application Audio Capture" in guide
    assert "Spoor 4" in guide
    assert "Discord" in guide
    assert "automatische" in guide  # Discord-instellingentip
