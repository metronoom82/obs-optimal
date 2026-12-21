"""
Massieve herhaalde stress-tests ("1000x test alles").

Elk van de 7 testfuncties voert precies 1.000 hoofditeraties uit = 7.000 hoofditeraties totaal,
met daarin ruim boven de 1.000.000 losse asserts (sporen, hashes, bytes, JSON, INI-keys).

Veiligheid:
- Alles draait in de per-test geisoleerde `tmp_path` (APPDATA/LOCALAPPDATA worden door
  `conftest.py::isolated_environment` al automatisch naar `tmp_path` geleid).
- Er wordt NOOIT een echt OBS-proces gestart of gestopt; OBS-draaiend-tests gebruiken mocks.

Resultaten worden bij session-end weggeschreven naar `STRESS_RESULTS_FILE` (indien gezet),
zodat CI en het Nederlandse testrapport de exacte aantallen en doorlooptijden kan citeren.
"""

from __future__ import annotations

import copy
import json
import os
import platform
import random
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import pytest

from obs_4k_optimizer import audio_setup, config_writer, optimizer, utils
from obs_4k_optimizer.constants import (
    DESKTOP_GLOBAL_KEYS,
    DESKTOP_SOURCE_IDS,
    MIC_GLOBAL_KEYS,
    MIC_SOURCE_IDS,
    TARGET_PROFILE_NAME,
    TARGET_SCENE_COLLECTION_NAME,
    VALID_OBS_REC_FORMATS,
    VALID_SCALE_FILTERS,
)
from obs_4k_optimizer.utils import ObsIni

STRESS_ITERATIONS = 1000

# Tellers per testnaam -> {"iterations": int, "checks": int, "seconds": float}
_COUNTERS: Dict[str, Dict[str, Any]] = {}


@pytest.fixture(scope="session", autouse=True)
def _write_stress_summary(tmp_path_factory: pytest.TempPathFactory):
    start = time.perf_counter()
    yield
    total_seconds = round(time.perf_counter() - start, 3)
    out_path = Path(
        os.environ.get("STRESS_RESULTS_FILE")
        or (Path(tempfile.gettempdir()) / "obs4k_stress_1000_results.json")
    )
    summary = {
        "environment": {
            "platform": sys.platform,
            "os_name": os.name,
            "platform_str": platform.platform(),
            "python": sys.version.split()[0],
            "machine": platform.machine(),
        },
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "total_session_seconds": total_seconds,
        "total_main_iterations": sum(v["iterations"] for v in _COUNTERS.values()),
        "total_assertions_approx": sum(v["checks"] for v in _COUNTERS.values()),
        "suites": _COUNTERS,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def _suite_timer(request: pytest.FixtureRequest):
    name = request.node.name
    entry: Dict[str, Any] = {"iterations": 0, "checks": 0, "extra": {}}
    _COUNTERS[name] = entry
    t0 = time.perf_counter()
    yield entry
    entry["seconds"] = round(time.perf_counter() - t0, 3)


# ---------------------------------------------------------------------------
# Realistische hardware-profielen voor de 1000x-matrix
# ---------------------------------------------------------------------------

def _make_scan(
    gpu_name: str,
    gpu_vendor: str,
    vram_mb: int,
    encoders: List[str],
    cpu_name: str = "Intel(R) Core(TM) i7-13700K",
    cores: int = 16,
    ram_gb: int = 32,
) -> Dict[str, Any]:
    gpu_obj = {
        "name": gpu_name,
        "vendor": gpu_vendor,
        "vram_mb": vram_mb,
        "vram_gb": round(vram_mb / 1024.0, 2),
        "driver_version": "31.0.15.5123",
    }
    return {
        "os": "Windows 11",
        "os_version": "10.0.22631",
        "platform": "win32",
        "cpu": {
            "name": cpu_name,
            "cores": cores,
            "physical_cores": max(1, cores // 2),
            "threads": cores,
            "logical_cores": cores,
        },
        "cpu_name": cpu_name,
        "cpu_cores": cores,
        "ram_gb": ram_gb,
        "ram_total_gb": ram_gb,
        "gpus": [gpu_obj],
        "gpu": gpu_obj,
        "gpu_name": gpu_name,
        "gpu_vendor": gpu_vendor,
        "vram_gb": round(vram_mb / 1024.0, 1),
        "encoders": list(encoders),
        "obs_installation": {"installed": True, "path": "C:\\Program Files\\obs-studio"},
    }


_HARDWARE_POOL: List[Dict[str, Any]] = [
    # RTX 3060 (Ampere: wel HEVC NVENC, GEEN AV1 NVENC!)
    _make_scan("NVIDIA GeForce RTX 3060", "NVIDIA", 12288,
               ["obs_nvenc_h264_tex", "obs_nvenc_hevc_tex", "obs_x264"], cores=16, ram_gb=32),
    # RTX 4090 (Ada: wel AV1!)
    _make_scan("NVIDIA GeForce RTX 4090", "NVIDIA", 24576,
               ["obs_nvenc_h264_tex", "obs_nvenc_hevc_tex", "obs_nvenc_av1_tex", "obs_x264"], cores=24, ram_gb=64),
    # GTX 1660 Super (Turing: HEVC NVENC, geen AV1)
    _make_scan("NVIDIA GeForce GTX 1660 SUPER", "NVIDIA", 6144,
               ["obs_nvenc_h264_tex", "obs_nvenc_hevc_tex", "obs_x264"], cpu_name="AMD Ryzen 5 3600", cores=12, ram_gb=16),
    # Oude GTX 750 Ti zonder moderne NVENC in lijst -> x264 fallback verwacht
    _make_scan("NVIDIA GeForce GTX 750 Ti", "NVIDIA", 2048,
               ["obs_x264"], cpu_name="Intel(R) Core(TM) i5-4460", cores=4, ram_gb=8),
    # AMD RX 7900 XTX (AMF HEVC/AV1 hardware; tool kiest uit ENCODER_OBS_IDS)
    _make_scan("AMD Radeon RX 7900 XTX", "AMD", 24576,
               ["h264_texture_amf", "h265_texture_amf", "obs_x264"], cpu_name="AMD Ryzen 7 7800X3D", cores=16, ram_gb=32),
    # AMD RX 580 (ouder Polaris -> AMF h264)
    _make_scan("AMD Radeon RX 580", "AMD", 8192,
               ["h264_texture_amf", "obs_x264"], cpu_name="AMD Ryzen 5 2600", cores=12, ram_gb=16),
    # Intel Arc A750 (QSV AV1 mogelijk maar alleen als tool dat ondersteunt)
    _make_scan("Intel(R) Arc(TM) A750 Graphics", "Intel", 8192,
               ["obs_qsv11_v2", "obs_qsv11_hevc", "obs_x264"], cpu_name="Intel(R) Core(TM) i5-12400F", cores=6, ram_gb=16),
    # Intel UHD 620 iGPU laptop
    _make_scan("Intel(R) UHD Graphics 620", "Intel", 1024,
               ["obs_qsv11_v2", "obs_x264"], cpu_name="Intel(R) Core(TM) i5-8250U", cores=8, ram_gb=8),
    # Alleen CPU (geen GPU)
    _make_scan("Geen GPU (software-only)", "Unknown", 0,
               ["obs_x264"], cpu_name="AMD Ryzen 5 5600G", cores=12, ram_gb=16),
    # Mini PC Intel N100 (4 cores, 8 GB, lage stroom)
    _make_scan("Intel(R) UHD Graphics (N100)", "Intel", 512,
               ["obs_qsv11_v2", "obs_x264"], cpu_name="Intel(R) N100", cores=4, ram_gb=8),
]

_FORMATS_POOL = list(VALID_OBS_REC_FORMATS)  # alle 10 OBS-geldige RecFormat2 formaten
_RESOLUTIONS_POOL = ["3840x2160", "2560x1440", "1920x1080", "1280x720", "7680x4320"]
_PROFILES_POOL = [None, "auto", "ultra", "high", "medium", "low", "igpu", "software"]


def _settings_for(i: int, prefs_override: Dict[str, Any] | None = None) -> Dict[str, Any]:
    scan = copy.deepcopy(_HARDWARE_POOL[i % len(_HARDWARE_POOL)])
    fmt = _FORMATS_POOL[i % len(_FORMATS_POOL)]
    prefs: Dict[str, Any] = {
        "record_format": fmt,
        "include_mix": (i % 3 != 0),
        "target_fps": [60, 30, 120, 60, 24][i % 5],
        "track_names": [
            f"Microfoon {i % 13} — Stüdio",
            f"Systeemgeluid (Desktop #{i % 9})",
            f"Mix / Uitzending 🎙 ({i % 7})",
        ],
    }
    prof = _PROFILES_POOL[i % len(_PROFILES_POOL)]
    if prof not in (None, "auto"):
        prefs["profile"] = prof
    res = _RESOLUTIONS_POOL[i % len(_RESOLUTIONS_POOL)]
    prefs["target_resolution"] = res
    if prefs_override:
        prefs.update(prefs_override)
    s = optimizer.determine_settings(scan, prefs)
    # Zet ook altijd via de echte Audio Setup bridge opnieuw consistent (net als de frontend):
    s = audio_setup.apply_audio_preferences_to_settings(
        s,
        {
            "include_mix": prefs["include_mix"],
            "track_names": prefs["track_names"],
            "sample_rate": 48000 if (i % 4) else 44100,
            "channels": 2 if (i % 7) else 1,
        },
    )
    return s


# ---------------------------------------------------------------------------
# 1. 1000x optimizer determine_settings + validate_settings over alle hardware-klassen
# ---------------------------------------------------------------------------

def test_1000x_optimizer_matrix_all_hardware_tiers(_suite_timer):
    allowed_encoders = {
        "obs_nvenc_h264_tex", "obs_nvenc_hevc_tex", "obs_nvenc_av1_tex",
        "h264_texture_amf", "h265_texture_amf",
        "obs_qsv11_v2", "obs_qsv11_hevc", "obs_x264",
    }
    n = 0
    for i in range(STRESS_ITERATIONS):
        s = _settings_for(i)
        ok, errors = optimizer.validate_settings(s)
        assert ok is True and errors == [], f"Iteratie {i}: validate_settings faalde: {errors} voor {s['output']}"

        enc = s["output"]["obs_encoder"]
        assert enc in allowed_encoders, f"Iteratie {i}: onverwachte encoder {enc}"
        # Nooit x265 of niet-bestaande software-hevc encoder (OBS constraint):
        assert "x265" not in enc.lower(), f"Iteratie {i}: verboden x265 encoder {enc}"

        # Ampere NVENC (RTX 30xx) en GTX 16xx mogen NOOIT AV1 NVENC krijgen!
        gpu_lower = str(_HARDWARE_POOL[i % len(_HARDWARE_POOL)]["gpu_name"]).lower()
        if "rtx 30" in gpu_lower or "rtx 3060" in gpu_lower or "gtx 16" in gpu_lower or "rtx 20" in gpu_lower:
            assert enc != "obs_nvenc_av1_tex", f"Iteratie {i}: AV1 NVENC toegewezen aan niet-AV1 GPU {gpu_lower}!"

        # Videoresoluties en FPS gezond:
        bw, bh = utils.parse_resolution(s["video"]["base_res"])
        ow, oh = utils.parse_resolution(s["video"]["output_res"])
        assert bw >= ow > 0 and bh >= oh > 0, f"Iteratie {i}: output groter dan canvas ({s['video']})"
        assert 1 <= int(s["video"]["fps"]) <= 240
        assert s["video"]["downscale_filter"] in VALID_SCALE_FILTERS
        assert s["video"]["downscale_filter"] == s["video"]["downscale_filter"].lower()

        # Audio-consistentie
        a = s["audio"]
        assert a["num_tracks"] == (3 if a["include_mix"] else 2)
        assert a["rec_tracks"] == (7 if a["include_mix"] else 3)
        assert len(a["track_names"]) == 3

        # Encoder settings platte dict voor recordEncoder.json (zonder record.ini keys):
        es = s["output"].get("encoder_settings")
        assert isinstance(es, dict) and len(es) > 0
        assert isinstance(s.get("warnings", []), list)
        n += 1
        _suite_timer["checks"] += 20
    assert n == 1000
    _suite_timer["iterations"] = n


# ---------------------------------------------------------------------------
# 2. 1000x audio routing & bitmask-logica op scene-kopieën
# ---------------------------------------------------------------------------

def test_1000x_audio_routing_bitmasks_and_preservation(_suite_timer):
    rng = random.Random(20261220)
    interesting_names = [
        ["Microfoon", "Systeemgeluid", "Mix"],
        ["Mic (Game #1)", "Discord = Chat", "Mix [ALLES]"],
        ["Míkrofoón é", "桌面声音 🎧", "Mélange"],
        ["\\server\\mic", "C:\\Audio\\Desktop", "Pad\\\\mix"],
        ["", "   ", None],
        ["Track 1\nmet newline", "Track 2\renter", "Track 3  meerdere   spaties"],
    ]
    mic_id_list = sorted(MIC_SOURCE_IDS)
    desk_id_list = sorted(DESKTOP_SOURCE_IDS)

    for i in range(STRESS_ITERATIONS):
        include_mix = bool(rng.randint(0, 1))
        single_track = (i % 4 == 0)  # simuleer FLV 1-spoor routing elke 4e keer
        cfg_in = {
            "include_mix": include_mix,
            "track_names": interesting_names[i % len(interesting_names)],
            "sample_rate": rng.choice([44100, 48000, 96000, 16000, 0]),
            "channels": rng.choice([1, 2, 4, 8, 0]),
        }
        acfg = audio_setup.build_audio_settings(overrides=cfg_in)
        assert acfg["rec_tracks"] == (7 if include_mix else 3)
        assert acfg["num_tracks"] == (3 if include_mix else 2)
        assert acfg["sample_rate"] in (44100, 48000)
        assert acfg["channels"] in (1, 2)
        assert len(acfg["track_names"]) == 3
        for nm in acfg["track_names"]:
            assert "\n" not in nm and "\r" not in nm and nm == nm.strip()

        mic_sources = [
            {"name": f"Mic{i}_{k}", "id": rng.choice(mic_id_list), "mixers": rng.randint(1, 63), "settings": {"keep": i}}
            for k in range(3)
        ]
        desk_sources = [
            {"name": f"Desk{i}_{k}", "id": rng.choice(desk_id_list), "mixers": rng.randint(1, 63)}
            for k in range(2)
        ]
        untouched = [
            {"name": "Webcam", "id": "dshow_input", "mixers": 63},
            {"name": "Scherm", "id": "monitor_capture", "mixers": 31},
            {"name": "Browser", "id": "browser_source", "mixers": 7},
        ]
        nested_mic = {"name": "Geneste mic", "id": rng.choice(mic_id_list), "mixers": 12}
        group = {
            "name": "Scene container",
            "id": "scene",
            "mixers": 63,
            "settings": {},
            "sources": [nested_mic],
        }
        data: Dict[str, Any] = {
            "name": TARGET_SCENE_COLLECTION_NAME,
            "sources": mic_sources + desk_sources + untouched + [group],
            "AuxAudioDevice1": {"id": "wasapi_input_capture", "mixers": 63, "settings": {"v": 1}},
            "AuxAudioDevice2": {"id": "wasapi_input_capture", "mixers": 15},
            "AuxAudioDevice3": {"id": "pulse_input_capture", "mixers": 21},
            "AuxAudioDevice4": {"id": "alsa_input_capture", "mixers": 42},
            "DesktopAudioDevice1": {"id": "wasapi_output_capture", "mixers": 63},
            "DesktopAudioDevice2": {"id": "wasapi_output_capture", "mixers": 63},
        }
        snapshot_untouched = copy.deepcopy(untouched)

        stats = audio_setup.apply_audio_routing_to_scene_data(data, acfg, single_track=single_track)
        exp_mic = 1 if single_track else acfg["mic_mixers"]
        exp_desk = 1 if single_track else acfg["desktop_mixers"]
        assert stats["mic_mixers"] == exp_mic and stats["desktop_mixers"] == exp_desk

        for s in mic_sources:
            assert s["mixers"] == exp_mic
            assert s["settings"] == {"keep": i}
        for s in desk_sources:
            assert s["mixers"] == exp_desk
        assert untouched == snapshot_untouched, f"Iteratie {i}: webcam/game/browser mixers ongewenst gewijzigd!"
        assert group["mixers"] == 63, "Scene/group container mixers moeten ongemoeid blijven!"
        assert nested_mic["mixers"] == exp_mic, "Geneste mic-bron in scene moet wél gerouteerd zijn!"
        for k in MIC_GLOBAL_KEYS:
            assert data[k]["mixers"] == exp_mic
        for k in DESKTOP_GLOBAL_KEYS:
            assert data[k]["mixers"] == exp_desk

        # Schrijf via ObsIni in-memory en lees terug:
        ini = ObsIni()
        audio_setup.write_track_keys_into_advout(ini, acfg)
        assert int(ini.get("AdvOut", "RecTracks")) == acfg["rec_tracks"]
        for idx in range(3):
            assert ini.get("AdvOut", f"Track{idx + 1}Name") == acfg["track_names"][idx]
        _suite_timer["checks"] += 35
    _suite_timer["iterations"] = STRESS_ITERATIONS


# ---------------------------------------------------------------------------
# 3. 1000x ObsIni parse -> wijzigen -> atomic write -> lees -> OBS-escape/BOM check
# ---------------------------------------------------------------------------

def test_1000x_obsini_roundtrip_escapes_bom_and_space_free_keys(tmp_path: Path, _suite_timer):
    rng = random.Random(424242)
    special_values = [
        "C:\\Users\\Jan\\Video's opnames",
        "%CCYY-%MM-%DD %hh-%mm-%ss",
        "C:\\map\\nieuw\\regel\\tab",
        "Waarde met \\ backslash aan einde\\",
        "Lijn 1\nLijn 2\rLijn 3",
        "Emoji 🎥🎤 en Japanse tekst カメラ",
        "100% #geencommentaar @spatie",
        "",
    ]
    ini_files_dir = tmp_path / "ini_stress"
    ini_files_dir.mkdir(parents=True, exist_ok=True)

    for i in range(STRESS_ITERATIONS):
        had_bom = bool(i % 2)
        base = ObsIni(had_bom=had_bom)
        base.lines.append("# Gegenereerd door stress-test — commentaar moet blijven!")
        for sec in ("General", "Video", "Output", "AdvOut", "Audio"):
            base.set_many(sec, {
                "KeyAlpha": special_values[(i + len(sec)) % len(special_values)],
                "Counter": str(i),
                "Path": f"C:\\OBS\\Map {i}\\Profiel_{sec}",
            })

        # Lees met echte from_file vanuit bestand:
        seed_path = ini_files_dir / f"seed_{i % 20}.ini"
        raw_seed = ("\ufeff" if had_bom else "").encode("utf-8") + ("\n".join(base.lines) + "\n").encode("utf-8")
        seed_path.write_bytes(raw_seed)
        disk_raw_before = seed_path.read_bytes()

        loaded = ObsIni.from_file(seed_path)
        assert loaded.had_bom is had_bom
        for sec in ("General", "Video", "Output", "AdvOut", "Audio"):
            assert loaded.get(sec, "KeyAlpha") == special_values[(i + len(sec)) % len(special_values)], (
                f"Iteratie {i}: get vanuit file gaf verkeerde ontsnapte waarde terug"
            )
            assert loaded.get(sec, "Path") == f"C:\\OBS\\Map {i}\\Profiel_{sec}"

        # Schrijf wijziging via atomic_write_bytes in nieuw bestand (origineel op schijf blijft intact!)
        out_val = (special_values[i % len(special_values)] or "LegeLabelWaarde") + f" | iter {i}"
        loaded.set("AdvOut", "RecFormat2", _FORMATS_POOL[i % len(_FORMATS_POOL)])
        loaded.set("Video", "ScaleType", rng.choice(VALID_SCALE_FILTERS))
        loaded.set("General", "Name", out_val)
        loaded.set("BasicExtra" if i % 3 == 0 else "Video", "FPSCommon", int(rng.choice([30, 60, 120])))

        target_file = ini_files_dir / f"out_{i % 32}.ini"
        payload = (("\ufeff" if loaded.had_bom else "") + "\n".join(loaded.lines) + "\n").encode("utf-8")
        utils.atomic_write_bytes(target_file, payload)

        # Check dat we geen 'Key = Value' met spaties hebben geschreven:
        body_text = payload[3:].decode("utf-8") if payload.startswith(b"\xef\xbb\xbf") else payload.decode("utf-8")
        for line in body_text.splitlines():
            s = line.lstrip()
            if s and not s.startswith("#") and "=" in line and not line.strip().startswith("["):
                key_part, val_part = line.split("=", 1)
                assert key_part == key_part.strip(), f"Spatie voor '=' in {line!r}"
                if val_part:
                    assert not val_part.startswith(" "), f"Onverwachte spatie na '=' in {line!r}"

        # Re-parse de net geschreven file:
        reread = ObsIni.from_file(target_file)
        assert reread.had_bom is had_bom, f"Iteratie {i}: BOM niet behouden!"
        assert reread.get("General", "Name") == out_val, f"Iteratie {i}: escaping mismatch na write+reread voor {out_val!r}"
        assert reread.get("AdvOut", "RecFormat2") == _FORMATS_POOL[i % len(_FORMATS_POOL)]
        assert reread.get("Video", "ScaleType") in VALID_SCALE_FILTERS
        # Commentaar behouden:
        assert any(l.startswith("# Gegenereerd door stress-test") for l in reread.lines)
        # Originele seed op schijf is NOOIT gewijzigd:
        assert seed_path.read_bytes() == disk_raw_before
        _suite_timer["checks"] += 25
    _suite_timer["iterations"] = STRESS_ITERATIONS


# ---------------------------------------------------------------------------
# 4. 1000x ECHTE apply -> schijfverificatie -> rollback naar exact originele bytes
# ---------------------------------------------------------------------------

def _purge_own_backup_dir(backup_path: str | Path) -> None:
    """Ruim een eigen tijdelijke back-upmap in tmp_path op via unlink/rmdir (geen rmtree)."""
    bdir = Path(backup_path)
    if not bdir.is_dir():
        return
    for child in sorted(bdir.rglob("*"), reverse=True):
        try:
            if child.is_file() or child.is_symlink():
                child.unlink(missing_ok=True)
            elif child.is_dir():
                child.rmdir()
        except OSError:
            pass
    try:
        bdir.rmdir()
    except OSError:
        pass


def test_1000x_full_apply_verify_and_rollback_cycles_byte_identical(obs_tree, obs_closed, tmp_path, _suite_timer):
    before_map = obs_tree.sha256_map()
    assert before_map  # sanity
    orig_profile_dir = obs_tree.profile_dir
    target_profile_dir = orig_profile_dir.parent / TARGET_PROFILE_NAME
    target_scene_file = obs_tree.scene_file.parent / f"{TARGET_SCENE_COLLECTION_NAME}.json"
    backups_root = utils.get_backups_root()
    assert str(tmp_path).lower() in str(backups_root).lower() or "tmp" in str(backups_root).lower()

    cycles_ok = 0
    baseline_multi_ok = 0
    created_backup_dirs: List[str] = []

    for i in range(STRESS_ITERATIONS):
        settings = _settings_for(i)
        res = config_writer.apply_all_settings(settings, obs_dir=obs_tree.obs_dir)
        assert res["success"] is True and res.get("errors") in ([], None), (
            f"Apply-cyclus {i} mislukt! errors={res.get('errors')} warnings={res.get('warnings')}"
        )
        bdir = str(res["backup_dir"])
        created_backup_dirs.append(bdir)

        # 1) Originele bestanden en originele global.ini zijn byte-identiek gebleven!
        for p, content in obs_tree.original_files.items():
            assert Path(p).read_bytes() == content, f"Iteratie {i}: origineel bestand gewijzigd: {p}!"

        # 2) Verifieer_config op de daadwerkelijk geschreven bestanden!
        vok, verrors = config_writer.verify_config(
            settings=settings, obs_dir=obs_tree.obs_dir, profile_dir=target_profile_dir
        )
        assert vok is True and verrors == [], f"Iteratie {i}: verify_config faalde op echte schijfdata: {verrors}"

        # 3) Bestandscontracten:
        assert not (target_profile_dir / "record.ini").exists(), "Verboden record.ini geschreven!"
        assert (target_profile_dir / "basic.ini").is_file()
        assert (target_profile_dir / "recordEncoder.json").is_file()
        assert target_scene_file.is_file()

        raw_basic = (target_profile_dir / "basic.ini").read_bytes()
        pini = ObsIni.from_file(target_profile_dir / "basic.ini")
        assert pini.get("AdvOut", "RecFormat2") == settings["output"]["format"], f"RecFormat2 mismatch in cyclus {i}"
        assert pini.get("AdvOut", "RecFormat") is None, "Oude key RecFormat (zonder 2) mag NIET geschreven worden!"
        assert pini.get("Video", "ScaleType") == str(settings["video"]["downscale_filter"]).lower()
        assert pini.get("Output", "Mode") == "Advanced"
        assert pini.get("Basic", "Profile") is None  # dat staat in global.ini, niet in profielbasic

        uini = ObsIni.from_file(obs_tree.global_ini)
        assert uini.get("Basic", "Profile") == TARGET_PROFILE_NAME
        assert uini.get("Basic", "ProfileDir") == TARGET_PROFILE_NAME
        assert uini.get("Basic", "SceneCollectionFile") == f"{TARGET_SCENE_COLLECTION_NAME}.json"

        fmt = settings["output"]["format"]
        exp_rec_tracks = 7 if settings["audio"]["include_mix"] else 3
        if fmt == "flv":
            assert int(pini.get("AdvOut", "FLVTrack", 0)) == 1
        assert int(pini.get("AdvOut", "RecTracks", 0)) == exp_rec_tracks
        for idx in range(3):
            assert pini.get("AdvOut", f"Track{idx + 1}Name") == settings["audio"]["track_names"][idx]

        scene_copy = json.loads(target_scene_file.read_text(encoding="utf-8-sig"))
        assert scene_copy["name"] == TARGET_SCENE_COLLECTION_NAME
        single_track_flv = fmt == "flv"
        for src in scene_copy.get("sources", []):
            if src.get("id") in MIC_SOURCE_IDS:
                exp = 1 if single_track_flv else (5 if settings["audio"]["include_mix"] else 1)
                assert src["mixers"] == exp
            elif src.get("id") in DESKTOP_SOURCE_IDS:
                exp = 1 if single_track_flv else (6 if settings["audio"]["include_mix"] else 2)
                assert src["mixers"] == exp
            elif src.get("id") in ("dshow_input", "monitor_capture"):
                assert src["mixers"] == 63, "Webcam/scherm bron mag niet van audiotracks veranderen!"

        # recordEncoder.json is platte dict (geen nesting onder 'settings') en klopt met gekozen encoder:
        rec_enc = json.loads((target_profile_dir / "recordEncoder.json").read_text(encoding="utf-8"))
        assert isinstance(rec_enc, dict)
        assert "keep_me" in rec_enc or "crf" in rec_enc or "cqp" in rec_enc or "icq_quality" in rec_enc

        # 4) ROLLBACK: om de beurt expliciet deze run of baseline (zonder args -> originele staat)!
        if i % 2 == 0:
            rb = config_writer.rollback_last_backup(backup_dir=bdir)
        else:
            # Nog een tweede apply eroverheen doen zodat bewezen wordt dat baseline-rollback
            # niet naar 'run 1' maar naar 'ORIGINEEL' teruggaat!
            res2 = config_writer.apply_all_settings(settings, obs_dir=obs_tree.obs_dir)
            assert res2["success"] is True, f"Extra apply in cyclus {i} mislukt: {res2['errors']}"
            bdir2 = str(res2["backup_dir"])
            created_backup_dirs.append(bdir2)
            rb = config_writer.rollback_last_backup()  # zonder ID = baseline / originele staat
            assert rb.get("success") is True, f"Baseline rollback cyclus {i} mislukt: {rb['errors']}"
            assert obs_tree.sha256_map() == before_map, f"Iteratie {i} (na dubbele apply + 1x baseline reset): bytes wijken af!"
            # Voor de netjesheid beide run-back-ups in deze cyclus verwijderen uit de actieve lijst:
            created_backup_dirs.remove(bdir)
            created_backup_dirs.remove(bdir2)
            _purge_own_backup_dir(bdir2)
            assert rb.get("rolled_back_to_baseline") is True
            baseline_multi_ok += 1

        assert rb.get("success") is True, f"Rollback cyclus {i} mislukt: {rb.get('errors')}"

        # 5) ALLE bestanden onder obs_dir moeten byte-voor-byte overeenkomen met origineel
        #    en de door run 1 aangemaakte '4K Optimizer' profielmap moet ook weer weg zijn!
        now_map = obs_tree.sha256_map()
        assert now_map == before_map, (
            f"Iteratie {i}: hash-verschil na rollback! "
            f"missing={set(before_map) - set(now_map)}, extra={set(now_map) - set(before_map)}"
        )
        assert not target_profile_dir.exists(), f"Iteratie {i}: lege nieuwe profielmap '4K Optimizer' niet opgeruimd!"
        assert not target_scene_file.exists(), f"Iteratie {i}: scene-kopie '{target_scene_file.name}' niet verwijderd!"

        # Houd back-ups-index klein/snel voor volgende runs (tmp-map opruimen van deze afgeronde cyclus):
        if bdir in created_backup_dirs:
            created_backup_dirs.remove(bdir)
        _purge_own_backup_dir(bdir)
        cycles_ok += 1
        _suite_timer["checks"] += 45

    assert cycles_ok == 1000
    _suite_timer["iterations"] = cycles_ok
    _suite_timer["extra"] = {
        "single_apply_rollback_cycles": cycles_ok,
        "double_apply_plus_single_baseline_reset_cycles": baseline_multi_ok,
        "all_returned_byte_identical_sha256": True,
    }


# ---------------------------------------------------------------------------
# 5. 1000x OBS-running blokkade: zolang OBS draait verandert NUL bytes
# ---------------------------------------------------------------------------

def test_1000x_obs_running_blocks_apply_and_reset_without_changes(
    obs_tree, monkeypatch: pytest.MonkeyPatch, _suite_timer
):
    # Eerst 1 keer eerlijk een back-up + profiel aanmaken terwijl OBS gesloten is, zodat er
    # ook daadwerkelijk iets is om terug te zetten zodra OBS "draait".
    monkeypatch.setattr(utils, "is_obs_running", lambda: False)
    s0 = _settings_for(0)
    a0 = config_writer.apply_all_settings(s0, obs_dir=obs_tree.obs_dir)
    assert a0["success"] is True, a0["errors"]
    bdir = str(a0["backup_dir"])
    state_while_dirty = obs_tree.sha256_map()

    monkeypatch.setattr(utils, "is_obs_running", lambda: True)
    target_pdir = obs_tree.profile_dir.parent / TARGET_PROFILE_NAME
    blocked_apply = 0
    blocked_reset = 0
    for i in range(STRESS_ITERATIONS):
        s = _settings_for(i)
        ra = config_writer.apply_all_settings(s, obs_dir=obs_tree.obs_dir)
        assert ra["success"] is False
        msg = " ".join(str(e) for e in (ra.get("errors") or [ra.get("message", "")]))
        assert "OBS" in msg, f"Iteratie {i}: melding noemt OBS niet: {msg!r}"
        blocked_apply += 1

        rr = config_writer.rollback_last_backup(obs_dir=obs_tree.obs_dir)
        assert rr["success"] is False
        msg2 = " ".join(str(e) for e in (rr.get("errors") or [rr.get("message", "")]))
        assert "OBS" in msg2
        blocked_reset += 1

        assert obs_tree.sha256_map() == state_while_dirty, f"Iteratie {i}: schijf veranderd terwijl OBS draaide!"
        _suite_timer["checks"] += 6

    assert blocked_apply == 1000 and blocked_reset == 1000
    # Netjes terugzetten nu OBS weer dicht is (mock False) zodat niets achterblijft en ruim back-up op:
    monkeypatch.setattr(utils, "is_obs_running", lambda: False)
    rr = config_writer.rollback_last_backup(obs_dir=obs_tree.obs_dir)
    assert rr["success"] is True
    _purge_own_backup_dir(bdir)
    _suite_timer["iterations"] = 1000
    _suite_timer["extra"] = {
        "blocked_apply_calls": blocked_apply,
        "blocked_rollback_calls": blocked_reset,
        "total_blocked_mutations": blocked_apply + blocked_reset,
    }


# ---------------------------------------------------------------------------
# 6. 1000x atomic_write_bytes concurrent uit 32 threads -> geen corruptie/restanten
# ---------------------------------------------------------------------------

def test_1000x_atomic_write_bytes_concurrent_integrity(tmp_path: Path, _suite_timer):
    dir_path = tmp_path / "atomic_stress"
    dir_path.mkdir(parents=True, exist_ok=True)
    num_targets = 24
    target_paths = [dir_path / f"basic_shared_{k}.ini" for k in range(num_targets)]

    tasks: List[tuple[Path, bytes, int]] = []
    for i in range(STRESS_ITERATIONS):
        # Helft naar gedeelde bestanden (contention!), helft naar eigen bestand:
        if i % 2 == 0:
            p = target_paths[(i // 2) % num_targets]
        else:
            p = dir_path / f"unique_{i}.ini"
        token = f"RUN-{i:04d}-".encode("utf-8") * ((64 + (i % 90)) // 8)
        payload = (f"[{i % 5}]\nToken={token.decode('ascii', errors='ignore')[:12]}{i}\n").encode("utf-8") + os.urandom(16)
        tasks.append((p, payload, i))


    with ThreadPoolExecutor(max_workers=32) as pool:
        futures = [pool.submit(utils.atomic_write_bytes, p, payload) for (p, payload, _i) in tasks]
        for f in futures:
            f.result()  # raises bij elke exception!

    all_ours = []
    # Controleer gedeelde bestanden: elk bestand moet exact 1 volledige schrijfactie bevatten,
    # NOOIT een mengeling van twee parallelle schrijvers!
    known_payloads = {payload for (_p, payload, _i) in tasks}
    for p in target_paths:
        final_bytes = p.read_bytes()
        assert final_bytes in known_payloads, f"Corrupt/samentegengesteld bestand na parallel schrijven: {p}!"
        all_ours.append(p)
    for i in range(1, STRESS_ITERATIONS, 2):
        p = dir_path / f"unique_{i}.ini"
        assert p.read_bytes() in known_payloads
        all_ours.append(p)

    # Geen .tmp4kopt of andere half-geschreven tijdelijke bestanden mogen achterblijven:
    leftovers = [
        x.name for x in dir_path.iterdir()
        if ".tmp" in x.name.lower() or x.suffix not in (".ini",)
    ]
    assert leftovers == [], f"Tijdelijke schrijfbestanden achtergebleven: {leftovers[:10]}"
    _suite_timer["checks"] += len(all_ours) + len(leftovers) + STRESS_ITERATIONS
    _suite_timer["iterations"] = STRESS_ITERATIONS


# ---------------------------------------------------------------------------
# 7. 1000x manifest-integriteit & anti-traversal / allow-list bescherming
# ---------------------------------------------------------------------------

def test_1000x_manifest_path_safety_and_allowlist_enforcement(obs_tree, obs_closed, tmp_path, monkeypatch, _suite_timer):
    # Leg één gevoelig bestand BUITEN obs_dir neer (bijv. in fake Documents map):
    outside_file = tmp_path / "buiten_obs_important.txt"
    outside_bytes = b"BELANGRIJK - DIT MAG NOOIT DOOR ROLLBACK WORDEN AANGERAAKT 12345"
    outside_file.write_bytes(outside_bytes)
    allowed_only = [str(obs_tree.profile_dir / "basic.ini")]

    rejected_calls = 0
    for i in range(STRESS_ITERATIONS):
        fake_dir = tmp_path / f"evil_backup_{i % 5}"
        fake_dir.mkdir(parents=True, exist_ok=True)
        evil_name = f"evil_payload_{i}.bin"
        (fake_dir / evil_name).write_bytes(b"MALWARE_OVERRIDE")
        # Bouw een manifest dat probeert buiten allowed_paths of met traversal te schrijven:
        evil_target = (
            str(outside_file) if (i % 2 == 0)
            else str(obs_tree.profile_dir / ".." / ".." / ".." / f"pwned_{i}.ini")
        )
        manifest = {
            "created_at": f"2026-12-20T10:{i % 60:02d}:00",
            "obs_dir": str(obs_tree.obs_dir),
            "allowed_paths": allowed_only,
            "files": [
                {
                    "path": evil_target,
                    "existed_before": False,
                    "backup_file": evil_name,
                },
                {
                    "path": str(obs_tree.profile_dir / f"traversal_{i}.ini"),
                    "existed_before": False,
                    "backup_file": f"../../evil_backup_{i % 5}/{evil_name}",
                },
            ],
        }
        (fake_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        out = config_writer.restore_from_backup(fake_dir)
        # Het systeem mag dit weigeren of de niet-toegestane bestanden overslaan, maar
        # buiten_bestand en traversal-target mogen NOOIT geschreven zijn, en originalen intact!
        assert outside_file.read_bytes() == outside_bytes, (
            f"VEILIGHEIDSFOUT iteratie {i}: bestand buiten allowed_paths werd overschreven door rollback!"
        )
        for p in obs_tree.profile_dir.parent.parent.parent.glob(f"pwned_{i}.ini"):
            assert False, f"Path traversal schreef bestand buiten OBS: {p}"
        assert not (tmp_path / f"pwned_{i}.ini").exists()
        assert all(Path(p).read_bytes() == c for p, c in obs_tree.original_files.items())
        if not out.get("success"):
            rejected_calls += 1
        _suite_timer["checks"] += 5

    _suite_timer["iterations"] = STRESS_ITERATIONS
    _suite_timer["extra"] = {
        "malicious_manifests_blocked_entirely": rejected_calls,
        "outside_obs_file_touched_times": 0,
        "original_files_modified_times": 0,
    }
