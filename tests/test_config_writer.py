"""
Tests voor Fase 1 (config_writer.py en OBS-bestandsmodel).

Dekt:
- Harde blokkade van apply en rollback zolang OBS draait (niets verandert op schijf).
- Schrijven naar echte bestanden (basic.ini + recordEncoder.json, nooit record.ini).
- Apart profiel '4K Optimizer' en scene-kopie met 'mixers'; originele bestanden byte-identiek.
- INI-formaat compatibel met OBS's eigen parser (Key=Value zonder spaties, '%' blijft behouden).
- Echte manifest-back-up en byte-identieke rollback (ook twee runs achter elkaar).
"""

import json
import re
from pathlib import Path
from typing import Dict

import pytest

from obs_4k_optimizer import audio_setup, config_writer, optimizer, utils
from obs_4k_optimizer.constants import TARGET_PROFILE_NAME


def make_settings(profile_level: str = "medium", include_mix: bool = True) -> Dict:
    scan = {
        "profile": profile_level,
        "gpus": [{"name": "NVIDIA GeForce RTX 3060", "vendor": "NVIDIA", "vram_mb": 12288}],
        "encoders": ["nvenc_h264", "nvenc_hevc", "x264"],
    }
    s = optimizer.determine_settings(scan, {"profile": profile_level})
    s["audio"] = audio_setup.build_audio_settings(
        base={"include_mix": include_mix, "track_names": ["Microfoon", "Systeemgeluid", "Mix"]}
    )
    ok, errs = optimizer.validate_settings(s)
    assert ok, errs
    return s


def test_apply_refused_when_obs_running(obs_running, obs_tree):
    obs_dir = obs_tree.obs_dir
    before_all = obs_tree.sha256_map()
    s = make_settings()

    res = config_writer.apply_all_settings(s)

    assert res["success"] is False
    assert res["errors"], "Foutmelding moet worden meegegeven"
    joined = " ".join(res["errors"]).lower()
    assert "obs" in joined and ("sluit" in joined or "draait" in joined or "actief" in joined)
    # Nul veranderingen en geen enkele backupmap aangemaakt!
    assert obs_tree.sha256_map() == before_all
    assert not (utils.get_obs_config_dir() / "basic" / "profiles" / TARGET_PROFILE_NAME).exists()
    assert not (obs_tree.profile_dir.parent / TARGET_PROFILE_NAME).exists()
    backups_root = utils.get_backups_root()
    assert not backups_root.exists() or not list(backups_root.iterdir())


def test_rollback_refused_when_obs_running(obs_running, obs_tree, monkeypatch: pytest.MonkeyPatch):
    # Maak een fake manifestmap klaar in de geïsoleerde LOCALAPPDATA, zonder een echt OBS-bestand aan te raken.
    fake_backup = obs_tree.obs_dir.parent.parent / "localappdata" / "OBS4KOptimizer" / "backups" / "fake_1"
    fake_backup.mkdir(parents=True)
    (fake_backup / "manifest.json").write_text(
        json.dumps({"profile_dir": str(obs_tree.obs_dir / "fake_prof"), "files": [], "profile_dir_existed_before": False}),
        encoding="utf-8",
    )
    before = obs_tree.sha256_map()
    rb = config_writer.rollback_last_backup()
    assert rb["success"] is False
    assert rb["errors"] and "obs" in rb["errors"][0].lower()
    assert obs_tree.sha256_map() == before


def test_apply_writes_real_files_and_keeps_originals_byte_identical(obs_closed, obs_tree, monkeypatch: pytest.MonkeyPatch):
    # Bewijs dat de oude gevaarlijke copy_tree(rmtree)-helper NIET wordt gebruikt.
    def explode_copy_tree(*args, **kwargs):
        raise AssertionError("utils.copy_tree mag niet worden gebruikt voor apply/rollback!")

    monkeypatch.setattr(utils, "copy_tree", explode_copy_tree, raising=False)

    s = make_settings("high", include_mix=True)
    s["audio"] = audio_setup.build_audio_settings(
        base={"include_mix": True, "track_names": ["Stem links", "Game-geluid", "Samen"]}
    )
    res = config_writer.apply_all_settings(s)

    assert res["success"] is True, res["errors"]
    assert res["config_found"] is True
    assert res["profile_dir"] is not None and res["scene_collection"] is not None
    assert isinstance(res["steps"], list) and all("name" in st for st in res["steps"])

    # Back-upmap met echte manifest
    assert res["backup_dir"] is not None
    backup_dir = Path(res["backup_dir"])
    assert backup_dir.is_dir()
    manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["files"], "Manifest moet bestandspaden bevatten"
    for entry in manifest["files"]:
        assert "path" in entry and "existed_before" in entry and "backup_file" in entry

    # Profielmap
    prof4k = obs_tree.obs_dir / "basic" / "profiles" / TARGET_PROFILE_NAME
    assert prof4k.is_dir()
    basic_path = prof4k / "basic.ini"
    assert basic_path.is_file()

    raw = basic_path.read_text(encoding="utf-8")
    # OBS's eigen INI-parser leest 'Key = Value' met spaties als deel van key/value!
    assert " = " not in raw, f"Gebruik Key=Value zonder spaties rond '=':\n{raw}"
    assert "Name=4K Optimizer" in raw
    assert "%CCYY-%MM-%DD %hh-%mm-%ss" in raw, "Percent-tokens in FilenameFormatting moeten behouden blijven"
    assert "Mode=Advanced" in raw
    assert "RecFormat2=mkv" in raw
    assert not re.search(r"^RecFormat=", raw, flags=re.MULTILINE), "RecFormat bestaat niet in OBS; gebruik RecFormat2!"
    assert not re.search(r"^RecRateControl=", raw, flags=re.MULTILINE)
    assert f"RecEncoder={s['output']['obs_encoder']}" in raw
    assert "RecTracks=7" in raw  # 1 + 2 + 4 = 7 (tracks 1, 2, 3)
    assert "Track1Name=Stem links" in raw
    assert "Track2Name=Game-geluid" in raw
    assert "Track3Name=Samen" in raw
    assert "ScaleType=lanczos" in raw
    assert "ChannelSetup=Stereo" in raw
    assert "ChannelSetup=2.0" not in raw
    assert "SampleRate=48000" in raw

    # recordEncoder.json is plat en bevat encoder_settings + gemergde bron-keys, zonder record.ini!
    rec_enc_path = prof4k / "recordEncoder.json"
    assert rec_enc_path.is_file()
    rec_data = json.loads(rec_enc_path.read_text(encoding="utf-8"))
    assert rec_data["keep_me"] == "bewaar_dit_veld"
    for k, v in s["output"]["encoder_settings"].items():
        assert rec_data[k] == v, f"recordEncoder.json key {k} kwam niet overeen"

    # Geen 'record.ini' aangemaakt (niet in origineel en niet in 4K Optimizer)!
    assert not (prof4k / "record.ini").exists()
    assert not (obs_tree.profile_dir / "record.ini").exists()
    assert not list(obs_tree.obs_dir.rglob("record.ini"))

    # Originele bestanden byte-identiek
    for p, b in obs_tree.original_files.items():
        assert p.read_bytes() == b, f"Origineel bestand is gewijzigd: {p}"

    # global.ini bijgewerkt naar het nieuwe profiel (user.ini bestond niet -> global.ini)
    g_text = obs_tree.global_ini.read_text(encoding="utf-8")
    assert f"Profile={TARGET_PROFILE_NAME}" in g_text
    assert f"ProfileDir={TARGET_PROFILE_NAME}" in g_text
    assert f"SceneCollection={TARGET_SCENE_NAME}" in g_text
    assert f"SceneCollectionFile={TARGET_SCENE_NAME}.json" in g_text

    # Scene-kopie bevat mixers op de juiste bronnen en laat andere bronnen/mappen ongemoeid
    scene_copy_path = obs_tree.scene_file.parent / f"{TARGET_SCENE_NAME}.json"
    assert scene_copy_path.is_file()
    sc = json.loads(scene_copy_path.read_text(encoding="utf-8"))
    assert sc["name"] == TARGET_SCENE_NAME
    assert sc["current_scene"] == "Hoofd"

    by_name = {src["name"]: src for src in sc["sources"]}
    assert by_name["Microfoon"]["mixers"] == 5  # spoor 1 + spoor 3
    assert by_name["Microfoon USB"]["mixers"] == 5
    assert by_name["Game-geluid"]["mixers"] == 6  # spoor 2 + spoor 3
    assert by_name["Bureaublad audio extra"]["mixers"] == 6
    # Scene-container en andere bronnen niet aanpassen
    assert by_name["Een geneste scene"]["mixers"] == 63
    assert by_name["Een geneste scene"]["settings"]["items"] == [{"name": "Microfoon"}, {"name": "Webcam"}]
    assert by_name["Webcam"]["mixers"] == 63
    assert by_name["Schermopname"]["mixers"] == 63
    assert len(sc["sources"]) == 7
    assert sc["DesktopAudioDevice1"]["mixers"] == 6
    assert sc["DesktopAudioDevice1"]["settings"] == {"device_id": "default"}
    assert sc["AuxAudioDevice1"]["mixers"] == 5

    ok_ver, ver_errs = config_writer.verify_config(s, obs_dir=obs_tree.obs_dir)
    assert ok_ver is True, ver_errs


TARGET_SCENE_NAME = TARGET_PROFILE_NAME


def test_mix_off_sets_rec_tracks_3_and_mixers_1_2(obs_closed, obs_tree):
    s = make_settings("medium", include_mix=False)
    res = config_writer.apply_all_settings(s)
    assert res["success"] is True, res["errors"]

    prof4k = obs_tree.obs_dir / "basic" / "profiles" / TARGET_PROFILE_NAME
    raw = (prof4k / "basic.ini").read_text(encoding="utf-8")
    assert "RecTracks=3" in raw
    assert "ChannelSetup=Stereo" in raw

    scene_copy = obs_tree.scene_file.parent / f"{TARGET_SCENE_NAME}.json"
    sc = json.loads(scene_copy.read_text(encoding="utf-8"))
    by_name = {x["name"]: x for x in sc["sources"]}
    assert by_name["Microfoon"]["mixers"] == 1
    assert by_name["Game-geluid"]["mixers"] == 2
    assert sc["DesktopAudioDevice1"]["mixers"] == 2
    assert sc["AuxAudioDevice1"]["mixers"] == 1


def test_rollback_restores_exact_bytes_and_removes_new_files(obs_closed, obs_tree, monkeypatch: pytest.MonkeyPatch):
    before_hashes = obs_tree.sha256_map()
    s = make_settings("medium", include_mix=True)

    applied = config_writer.apply_all_settings(s)
    assert applied["success"] is True
    after_apply_hashes = obs_tree.sha256_map()
    assert after_apply_hashes != before_hashes

    # Ook hier geldt: als OBS nu draait, mag rollback NIET uitgevoerd worden.
    monkeypatch.setattr(utils, "is_obs_running", lambda: True)
    rb_blocked = config_writer.rollback_last_backup()
    assert rb_blocked["success"] is False
    assert obs_tree.sha256_map() == after_apply_hashes

    # Nu sluit de gebruiker OBS -> rollback moet byte-identiek zijn.
    monkeypatch.setattr(utils, "is_obs_running", lambda: False)
    rb = config_writer.rollback_last_backup()
    assert rb["success"] is True, rb["errors"]
    assert rb["restored"] > 0

    assert obs_tree.sha256_map() == before_hashes, "Na rollback moeten de bestanden exact gelijk zijn aan voor de apply!"
    # Lege mappen van het nieuwe profiel moeten weg zijn; originele mappen blijven staan.
    assert not (obs_tree.obs_dir / "basic" / "profiles" / TARGET_PROFILE_NAME).exists()
    assert not (obs_tree.scene_file.parent / f"{TARGET_SCENE_NAME}.json").exists()
    assert obs_tree.profile_dir.exists()


def test_second_apply_and_rollback_restores_first_run_state(obs_closed, obs_tree):
    s1 = make_settings("medium", include_mix=True)
    r1 = config_writer.apply_all_settings(s1)
    assert r1["success"] is True

    prof4k = obs_tree.obs_dir / "basic" / "profiles" / TARGET_PROFILE_NAME
    b1 = (prof4k / "basic.ini").read_bytes()
    e1 = (prof4k / "recordEncoder.json").read_bytes()
    sc1 = (obs_tree.scene_file.parent / f"{TARGET_SCENE_NAME}.json").read_bytes()
    g1 = obs_tree.global_ini.read_bytes()

    s2 = make_settings("igpu", include_mix=False)
    r2 = config_writer.apply_all_settings(s2)
    assert r2["success"] is True, r2["errors"]
    assert r1["backup_dir"] != r2["backup_dir"], "Elke run krijgt een eigen back-upmap (geen overwrite in dezelfde seconde)"
    assert (prof4k / "basic.ini").read_bytes() != b1

    rb2 = config_writer.rollback_last_backup(backup_dir=r2["backup_dir"])
    assert rb2["success"] is True, rb2["errors"]
    assert (prof4k / "basic.ini").read_bytes() == b1
    assert (prof4k / "recordEncoder.json").read_bytes() == e1
    assert (obs_tree.scene_file.parent / f"{TARGET_SCENE_NAME}.json").read_bytes() == sc1
    assert obs_tree.global_ini.read_bytes() == g1

    # Originele profielen en scene-collecties zijn door geen van beide runs geraakt.
    for p, b in obs_tree.original_files.items():
        assert p.read_bytes() == b


def test_apply_with_existing_user_ini_keeps_global_ini_untouched(obs_closed, obs_tree):
    user_ini = obs_tree.obs_dir / "user.ini"
    user_ini.write_bytes(
        b"[Basic]\nProfile=Original\nProfileDir=Original\nSceneCollection=Original\nSceneCollectionFile=Original.json\n"
    )
    orig_user_bytes = user_ini.read_bytes()

    s = make_settings("medium", include_mix=True)
    res = config_writer.apply_all_settings(s)
    assert res["success"] is True, res["errors"]

    # global.ini bleef byte-identiek omdat user.ini bestond en gebruikt werd
    assert obs_tree.global_ini.read_bytes() == obs_tree.original_global_bytes

    u_text = user_ini.read_text(encoding="utf-8")
    assert f"Profile={TARGET_PROFILE_NAME}" in u_text
    assert f"ProfileDir={TARGET_PROFILE_NAME}" in u_text
    assert f"SceneCollection={TARGET_SCENE_NAME}" in u_text

    rb = config_writer.rollback_last_backup()
    assert rb["success"] is True
    assert user_ini.read_bytes() == orig_user_bytes


def test_apply_on_nonexistent_obs_dir_fails_cleanly(obs_closed, tmp_path: Path):
    target = tmp_path / "niet-bestaande-obs-map"
    res = config_writer.apply_all_settings(make_settings(), obs_dir=target)
    assert res["success"] is False
    assert res["config_found"] is False
    assert res["errors"]
    assert not target.exists(), "apply mag de niet-bestaande doelmap niet eens aanmaken bij mislukking"


def test_rollback_without_backups_returns_clean_error(obs_closed):
    rb = config_writer.rollback_last_backup()
    assert rb["success"] is False
    assert rb["errors"]


def test_locations_global_ini_respected(obs_closed, obs_tree, tmp_path: Path):
    # Stel OBS heeft [Locations] Profiles op een bestaande andere map staan -> dan schrijft OBS daarheen.
    loc_root = tmp_path / "custom-obs-root"
    custom_profiles = loc_root / "obs-studio" / "basic" / "profiles"
    custom_src = custom_profiles / "CustomOrig"
    custom_src.mkdir(parents=True)
    (custom_src / "basic.ini").write_bytes(obs_tree.profile_dir.joinpath("basic.ini").read_bytes())

    g = obs_tree.global_ini.read_text(encoding="utf-8")
    g += f"\n[Locations]\nProfiles={loc_root.as_posix()}\n"
    obs_tree.global_ini.write_text(g, encoding="utf-8")

    assert utils.get_profiles_root(obs_tree.obs_dir) == custom_profiles

    s = make_settings("medium", include_mix=True)
    res = config_writer.apply_all_settings(s)
    assert res["success"] is True, res["errors"]
    # Nieuwe profielmap staat onder de aangepaste profiles-root!
    assert Path(res["profile_dir"]).parent == custom_profiles


def test_missing_user_or_global_ini_not_initialized(obs_closed, tmp_path: Path):
    bare = tmp_path / "obs-studio"
    bare.mkdir()
    res = config_writer.apply_all_settings(make_settings(), obs_dir=bare)
    assert res["success"] is False
    assert res["config_found"] is False
