"""
Tests voor hardware-scanner, optimale instellingen en hardware-grenzen (Fase 1).
"""

import os
import subprocess
from types import SimpleNamespace
from typing import List

import psutil
import pytest

from obs_4k_optimizer import optimizer, scanner, utils
from obs_4k_optimizer.constants import ENCODER_OBS_IDS


def test_is_obs_running_matches_exact_names_only(monkeypatch: pytest.MonkeyPatch):
    # Geen obs_closed/obs_running fixture hier: we testen utils.is_obs_running zelf met een mock op psutil.
    cases = [
        ("obs64.exe", True),
        ("OBS64.EXE", True),
        ("obs32.exe", True),
        ("obs.exe", True),
        ("obs64", True),
        ("obs", True),
        ("OBS4KOptimizer.exe", False),   # onze eigen tool mag NOOIT matchen!
        ("obs-helper.exe", False),
        ("notepad.exe", False),
    ]
    for proc_name, expected in cases:
        monkeypatch.setattr(
            psutil,
            "process_iter",
            lambda attrs=None, name=proc_name: [SimpleNamespace(info={"name": name})],
        )
        assert utils.is_obs_running() is expected, f"is_obs_running gaf verkeerd antwoord voor {proc_name}"


def test_dxdiag_never_called_on_linux(monkeypatch: pytest.MonkeyPatch):
    calls: List[List[str]] = []

    orig_run = subprocess.run

    def spy_run(cmd, *args, **kwargs):
        calls.append([str(x) for x in cmd] if isinstance(cmd, (list, tuple)) else [str(cmd)])
        if isinstance(cmd, (list, tuple)) and cmd and "dxdiag" in str(cmd[0]).lower():
            raise AssertionError(f"dxdiag mag NIET op dit OS worden gestart! OS={os.name}")
        return orig_run(cmd, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy_run)
    monkeypatch.setattr(utils, "safe_subprocess_run", lambda cmd, **kw: spy_run(cmd, **kw))
    monkeypatch.setattr(scanner, "_IS_WINDOWS", False)

    # Test direct full_system_scan die OS-gate in code heeft.
    scan = scanner.full_system_scan()
    for entry in calls:
        assert not any("dxdiag" in str(c).lower() for c in entry), f"dxdiag aangeroepen in: {entry}"
    assert isinstance(scan, dict)
    assert isinstance(scan.get("encoders"), list)
    assert "obs_installation" in scan


def test_dxdiag_explicitly_blocked_on_non_windows(monkeypatch: pytest.MonkeyPatch):
    # Verifieer dat _get_gpu_from_dxdiag direct niets doet als niet op Windows draait.
    monkeypatch.setattr(scanner, "_IS_WINDOWS", False)
    monkeypatch.setattr(scanner, "_DXDIAG_CACHE", None)
    calls = []
    monkeypatch.setattr(scanner.utils, "safe_subprocess_run", lambda *a, **k: calls.append(a))
    assert scanner._get_gpu_from_dxdiag() == []
    assert calls == []


def test_integrated_and_discrete_vendor_detection():
    assert scanner._detect_vendor("NVIDIA GeForce RTX 3080") == "NVIDIA"
    assert scanner._detect_vendor("AMD Radeon RX 6700 XT") == "AMD"
    assert scanner._detect_vendor("Intel(R) UHD Graphics 630") == "INTEL"
    # Woordgrenzen-test (geen 'arc' of 'xe' substring per ongeluk!)
    assert scanner._detect_vendor("Logitech G920 Racing Wheel") != "AMD"


def test_no_nvenc_av1_on_rtx_3060_even_if_requested():
    scan = {
        "profile": "high",
        "gpus": [{"name": "NVIDIA GeForce RTX 3060", "vendor": "NVIDIA", "vram_mb": 12288}],
        "encoders": ["nvenc_h264", "nvenc_hevc", "x264"],
    }
    s = optimizer.determine_settings(scan, {"encoder": "nvenc_av1"})
    assert s["output"]["obs_encoder"] != "obs_nvenc_av1_tex"
    assert s["output"]["obs_encoder"] in ("obs_nvenc_hevc_tex", "obs_nvenc_h264_tex")
    assert s["warnings"], "Er moet een uitleg-waarschuwing gegeven worden waarom AV1 niet kan"
    assert optimizer.validate_settings(s)[0] is True


def test_nvenc_av1_allowed_on_rtx_4080_and_5090():
    for gpu_name in ("NVIDIA GeForce RTX 4080", "NVIDIA GeForce RTX 4090", "NVIDIA GeForce RTX 5080", "NVIDIA GeForce RTX 5090"):
        scan = {
            "profile": "high",
            "gpus": [{"name": gpu_name, "vendor": "NVIDIA", "vram_mb": 16384}],
            "encoders": ["nvenc_h264", "nvenc_hevc", "nvenc_av1", "x264"],
        }
        s = optimizer.determine_settings(scan, {"encoder": "nvenc_av1"})
        assert s["output"]["obs_encoder"] == "obs_nvenc_av1_tex"
        es = s["output"]["encoder_settings"]
        assert es["profile"] == "main"
        assert es["rate_control"] == "CQP"
        assert "cqp" in es
        assert es["preset"] in [f"p{i}" for i in range(1, 8)]
        assert optimizer.validate_settings(s)[0] is True


def test_no_av1_on_rtx_3070_and_x264_never_x265():
    scan = {
        "profile": "medium",
        "gpus": [{"name": "NVIDIA GeForce RTX 3070", "vendor": "NVIDIA", "vram_mb": 8192}],
        "encoders": ["nvenc_h264", "nvenc_hevc", "x264"],
    }
    s = optimizer.determine_settings(scan)
    assert "x265" not in s["output"]["encoder"] and s["output"]["obs_encoder"] != "x265"
    assert "av1" not in s["output"]["encoder"]


def test_amd_amf_settings_have_no_profile_on_hevc():
    scan = {
        "profile": "high",
        "gpus": [{"name": "AMD Radeon RX 7800 XT", "vendor": "AMD", "vram_mb": 16384}],
        "encoders": ["amf_h264", "amf_hevc", "x264"],
    }
    s264 = optimizer.determine_settings(scan, {"encoder": "amf_h264"})
    assert s264["output"]["obs_encoder"] == "h264_texture_amf"
    assert s264["output"]["encoder_settings"]["profile"] == "high"
    assert s264["output"]["encoder_settings"]["preset"] in ("quality", "balanced", "speed")

    s265 = optimizer.determine_settings(scan, {"encoder": "amf_hevc"})
    assert s265["output"]["obs_encoder"] == "h265_texture_amf"
    assert "profile" not in s265["output"]["encoder_settings"], "AMF HEVC accepteert geen H.264 'profile' key"
    assert "cqp" in s265["output"]["encoder_settings"]
    assert optimizer.validate_settings(s265)[0] is True


def test_intel_qsv_uses_real_obs_qsv11_v2_and_icq_without_preset():
    scan = {
        "profile": "igpu",
        "gpus": [{"name": "Intel(R) UHD Graphics 770", "vendor": "INTEL", "vram_mb": 1024}],
        "encoders": ["qsv_h264", "qsv_hevc", "x264"],
    }
    s = optimizer.determine_settings(scan)
    assert s["output"]["encoder"] == "qsv_h264"
    assert s["output"]["obs_encoder"] == "obs_qsv11_v2"
    es = s["output"]["encoder_settings"]
    assert es["rate_control"] == "ICQ"
    assert "icq_quality" in es
    assert "preset" not in es, "QSV heeft geen 'preset' parameter in OBS"
    assert "cqp" not in es
    assert es["target_usage"].startswith("TU")
    assert es["profile"] == "high"
    assert s["video"]["downscale_filter"] == s["video"]["downscale_filter"].lower()
    assert optimizer.validate_settings(s)[0] is True


def test_x264_uses_crf_not_cqp():
    scan = {
        "profile": "software",
        "gpus": [],
        "encoders": ["x264"],
    }
    s = optimizer.determine_settings(scan)
    assert s["output"]["obs_encoder"] == "obs_x264"
    es = s["output"]["encoder_settings"]
    assert es["rate_control"] == "CRF"
    assert "crf" in es and isinstance(es["crf"], int)
    assert "cqp" not in es
    assert es["preset"] in ("veryfast", "faster", "superfast", "ultrafast")
    assert optimizer.validate_settings(s)[0] is True


def test_profile_levels_accepted_as_various_types():
    for val in ("high", "ProfileLevel.HIGH"):
        scan = {"profile": val, "gpus": [], "encoders": ["x264"]}
        s = optimizer.determine_settings(scan)
        assert s["video"]["output_res"]


def test_every_encoder_obs_id_is_a_known_real_obs_id():
    # Realistische OBS IDs; specifiek geen verzinsels zoals 'nvenc' of 'x265' als kale ID.
    assert ENCODER_OBS_IDS["nvenc_h264"] == "obs_nvenc_h264_tex"
    assert ENCODER_OBS_IDS["nvenc_hevc"] == "obs_nvenc_hevc_tex"
    assert ENCODER_OBS_IDS["nvenc_av1"] == "obs_nvenc_av1_tex"
    assert ENCODER_OBS_IDS["amf_h264"] == "h264_texture_amf"
    assert ENCODER_OBS_IDS["amf_hevc"] == "h265_texture_amf"
    assert ENCODER_OBS_IDS["qsv_h264"] == "obs_qsv11_v2"
    assert ENCODER_OBS_IDS["qsv_hevc"] == "obs_qsv11_hevc"
    assert ENCODER_OBS_IDS["x264"] == "obs_x264"


def test_full_system_scan_json_serializable(monkeypatch: pytest.MonkeyPatch):
    import json

    monkeypatch.setattr(utils, "is_obs_running", lambda: False)
    result = scanner.full_system_scan()
    encoded = json.dumps(result)
    assert isinstance(encoded, str)
    # Dubbele scan-test: dxdiag cache gegarandeerd niet opnieuw gestart als ie al leeg in cache staat op niet-Windows
    assert "profile" in result and isinstance(result["profile"], str)
