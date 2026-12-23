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


def test_start_bat_opent_edge_venster_met_browser_terugval():
    """START.bat opent het dashboard in een los Edge-venster (msedge --app=) met browser-terugval."""
    content = (REPO / "START.bat").read_text(encoding="utf-8").lower()
    assert "--app=" in content, "START.bat moet msedge --app= gebruiken voor een los venster"
    assert "msedge.exe" in content, "START.bat moet msedge.exe zoeken"
    assert "call :open_dashboard" in content, "START.bat moet de gedeelde open-subroutine aanroepen"
    # Terugvalpad aanwezig (gewone browser-open als Edge ontbreekt)
    assert 'start "" "%app_url%"' in content


def test_serve_flags_browser_en_no_browser():
    """--browser (default browser) en --no-browser (niets openen) blijven bestaan naast venster-default."""
    from obs_4k_optimizer.main import parse_arguments

    a_default = parse_arguments(["--serve"])
    assert a_default.serve and not a_default.browser and not a_default.no_browser
    a_browser = parse_arguments(["--serve", "--browser"])
    assert a_browser.browser
    a_none = parse_arguments(["--serve", "--no-browser"])
    assert a_none.no_browser


def test_open_dashboard_valt_terug_op_browser_zonder_edge(monkeypatch):
    """Zonder Edge (bijv. Linux of Edge weg) opent open_dashboard gewoon de default browser."""
    import webbrowser

    from obs_4k_optimizer import main as main_mod

    assert main_mod._find_edge_executable() is None, "Zonder Windows mag er geen Edge worden gevonden"

    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda u: opened.append(u) or True)
    result = main_mod.open_dashboard("http://127.0.0.1:8090")
    assert result == "browser"
    assert opened == ["http://127.0.0.1:8090"]


def test_open_dashboard_opent_edge_venster(monkeypatch, tmp_path):
    """Met Edge beschikbaar opent open_dashboard een los --app-venster met eigen profiel."""
    import subprocess as subprocess_mod
    import webbrowser

    from obs_4k_optimizer import main as main_mod

    fake_edge = tmp_path / "msedge.exe"
    fake_edge.write_text("", encoding="utf-8")
    popen_calls = []

    class _FakeProc:
        returncode = None

    def fake_popen(cmd, **kwargs):
        popen_calls.append((list(cmd), kwargs))
        return _FakeProc()

    monkeypatch.setattr(main_mod.sys, "platform", "win32")
    monkeypatch.setattr(main_mod, "_find_edge_executable", lambda: str(fake_edge))
    monkeypatch.setattr(subprocess_mod, "Popen", fake_popen)

    result = main_mod.open_dashboard("http://127.0.0.1:8090")
    assert result == "venster"
    assert popen_calls, "Popen moet met msedge worden aangeroepen"
    cmd, kwargs = popen_calls[0]
    assert cmd[0] == str(fake_edge)
    assert "--app=http://127.0.0.1:8090" in cmd
    assert any(str(a).startswith("--user-data-dir=") for a in cmd), "Eigen profiel vereist (gescheiden van gebruikers-Edge)"
    # Geen consolevenster van het kindproces
    assert kwargs.get("stdout") is subprocess_mod.DEVNULL

    # --browser-force: geen Edge-poging, gewoon de browser
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda u: opened.append(u))
    popen_calls.clear()
    assert main_mod.open_dashboard("http://127.0.0.1:8090", prefer_window=False) == "browser"
    assert popen_calls == []
    assert opened == ["http://127.0.0.1:8090"]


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
