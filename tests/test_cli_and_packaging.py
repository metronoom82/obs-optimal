"""
Tests voor Fase 2 (CLI en __main__), Fase 4 (Windows scripts, packaging, setup.py)
en opt-in WebSocket robuustheid.
"""

import os
import subprocess
import sys
from pathlib import Path
from typing import Dict

import pytest

REPO = Path(__file__).resolve().parents[1]
PYTHON_TOOL = REPO / "python_tool"


def make_env(tmp_path: Path) -> Dict[str, str]:
    env = os.environ.copy()
    extra_paths = [str(PYTHON_TOOL)]
    # Neem bestaande PYTHONPATH over (bv. map met geinstalleerde fastapi/psutil in de sandbox)
    if env.get("PYTHONPATH"):
        extra_paths.extend(env["PYTHONPATH"].split(os.pathsep))
    env["PYTHONPATH"] = os.pathsep.join(extra_paths)
    env["APPDATA"] = str(tmp_path / "appdata")
    env["LOCALAPPDATA"] = str(tmp_path / "localappdata")
    env["PYTHONIOENCODING"] = "utf-8"
    Path(env["APPDATA"]).mkdir(parents=True, exist_ok=True)
    Path(env["LOCALAPPDATA"]).mkdir(parents=True, exist_ok=True)
    return env


@pytest.mark.parametrize(
    "args",
    [
        ["-m", "obs_4k_optimizer", "--help"],
        ["-m", "obs_4k_optimizer.main", "--help"],
    ],
)
def test_cli_help_via_both_module_entrypoints(args, tmp_path: Path):
    proc = subprocess.run(
        [sys.executable, *args],
        cwd=str(PYTHON_TOOL),
        env=make_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=40,
    )
    assert proc.returncode == 0, f"CLI failed: {proc.stdout}\n{proc.stderr}"
    out = proc.stdout + proc.stderr
    assert "--scan" in out and "--auto" in out and "--serve" in out


def test_cli_audio_guide_works(tmp_path: Path):
    proc = subprocess.run(
        [sys.executable, "-m", "obs_4k_optimizer", "--audio-guide"],
        cwd=str(PYTHON_TOOL),
        env=make_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=40,
    )
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"
    assert "Spoor 1" in proc.stdout or "spoor 1" in proc.stdout
    assert "RecTracks" in proc.stdout


def test_cli_scan_works_on_tmp_appdata(tmp_path: Path):
    proc = subprocess.run(
        [sys.executable, "-m", "obs_4k_optimizer", "--scan"],
        cwd=str(PYTHON_TOOL),
        env=make_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=60,
    )
    combined = proc.stdout + proc.stderr
    assert "Traceback" not in combined, f"CLI gaf een traceback:\n{combined}"
    assert proc.returncode == 0
    assert "Systeem scannen" in proc.stdout or "Besturingssysteem" in proc.stdout


def test_cli_reset_refuses_when_obs_running_simulated(tmp_path: Path):
    script = (
        "from obs_4k_optimizer import utils, main\n"
        "utils.is_obs_running = lambda: True\n"
        "raise SystemExit(main.main(['--reset']))\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(PYTHON_TOOL),
        env=make_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=40,
    )
    assert proc.returncode != 0, "Rollback via CLI moet falen (niet-exit 0) wanneer OBS draait"
    assert "Traceback" not in proc.stderr


def test_cli_auto_refuses_when_obs_running_even_with_yes(tmp_path: Path):
    script = (
        "from obs_4k_optimizer import utils, main\n"
        "utils.is_obs_running = lambda: True\n"
        "raise SystemExit(main.main(['--auto', '--yes']))\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(PYTHON_TOOL),
        env=make_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode != 0, "Zelfs --yes mag OBS-draait blokkade NIET omzeilen"
    combined = proc.stdout + proc.stderr
    assert "Traceback" not in combined
    assert "OBS" in combined


# =============================================================================
# Statische verificatie van Windows-scripts en packaging-bestanden
# =============================================================================

def test_start_bat_uses_venv_and_poll_and_never_kills_processes():
    content = (REPO / "START.bat").read_text(encoding="utf-8").lower()
    assert "taskkill" not in content
    assert "netstat" not in content, "START.bat moet niet meer via netstat processen killen"
    assert "obs4k" not in ""  # placeholder no-op; de echte checks hieronder:
    assert "/api/status" in content
    assert "-m obs_4k_optimizer --serve" in content
    assert "8090" in content
    assert "start" in content and "http://127.0.0.1:8090" in content
    assert ".venv" in content
    assert "powershell" in content, "START.bat moet pollen op geslaagde HTTP-status vóór browser wordt geopend"


def test_install_bat_creates_venv():
    raw = (REPO / "INSTALL.bat").read_text(encoding="utf-8")
    low = raw.lower()
    assert "python -m venv .venv" in low or "python -m venv" in low
    assert ".venv\\scripts\\python.exe" in low.replace("/", "\\") or ".venv\\scripts\\python.exe" in low
    assert "requirements.txt" in low
    assert "pushd" in low and "python_tool" in low


def test_build_bat_uses_paths_and_add_data_correctly():
    content = (REPO / "build.bat").read_text(encoding="utf-8")
    assert "PyInstaller" in content
    assert "--paths python_tool" in content
    assert "--add-data" in content and ("app\\dist;app/dist" in content or "app/dist;app/dist" in content)
    assert "python_tool\\build_entry.py" in content
    # Niet het losse main.py aan PyInstaller geven (breekt package-imports)!
    assert "obs_4k_optimizer\\main.py" not in content


def test_requirements_are_runtime_only_with_win32_markers():
    for req_file in (REPO / "requirements.txt", PYTHON_TOOL / "requirements.txt"):
        assert req_file.is_file(), f"{req_file} ontbreekt"
        text = req_file.read_text(encoding="utf-8")
        lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
        body = "\n".join(lines).lower()
        assert "pyinstaller" not in body
        assert "pytest" not in body
        wmi_lines = [ln for ln in lines if ln.lower().startswith("wmi")]
        win32_lines = [ln for ln in lines if ln.lower().startswith("pywin32")]
        assert wmi_lines and "sys_platform" in wmi_lines[0].lower() and "win32" in wmi_lines[0].lower()
        assert win32_lines and "sys_platform" in win32_lines[0].lower() and "win32" in win32_lines[0].lower()

    dev_text = (REPO / "requirements-dev.txt").read_text(encoding="utf-8").lower()
    for pkg in ("pytest", "httpx", "pyinstaller"):
        assert pkg in dev_text, f"{pkg} ontbreekt in requirements-dev.txt"


def test_setup_py_points_to_repo_and_build_entry_exists():
    setup_py = (PYTHON_TOOL / "setup.py").read_text(encoding="utf-8")
    assert "https://github.com/metronoom82/obs-optimal" in setup_py
    assert "jouw-repo" not in setup_py
    be = PYTHON_TOOL / "build_entry.py"
    assert be.is_file()
    assert "from obs_4k_optimizer.main import main" in be.read_text(encoding="utf-8")
