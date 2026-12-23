"""
Live test-suite voor de gebouwde Windows `OBS4KOptimizer.exe` (draaien op Windows!).

Wat dit script doet (alles tegen de ECHTE `dist\\OBS4KOptimizer.exe`):
1. Controleert PE-header (`MZ` + `PE\\0\\0` + AMD64 machine `0x8664`), SHA256 en kopieert de `.exe`
   naar een volledig lege map (`standalone/`, zonder `app/dist` of `.py` bestanden ernaast!) zodat
   bewezen is dat het frontend dashboard IN de `.exe` zit en niet toevallig vanaf disk wordt gelezen.
2. Test CLI flags (`--version`, `--help`, `--audio-guide`, `--port` grenswaarden, onbekende vlag) met de
   standaard Windows encoding (we forceren bewust GEEN PYTHONIOENCODING=utf-8!).
3. Simuleert dubbelklikken op de `.exe` (0 CLI-argumenten!) en bewijst dat het dashboard dan op
   `http://127.0.0.1:8090` draait, inclusief SPA-fallback, JS-bundles en JSON 404 op onbekende `/api/...`.
4. Test poortgedrag: hergebruik van een al draaiende eigen instantie (exit 0) en poortconflict met een
   vreemd programma (exit != 0, Nederlandse poortmelding, geen Traceback).
5. Voert een echte `/api/scan` uit op de Windows-runner.
6. Loopt 1000x de volledige keten `/api/optimize` -> `/api/apply` -> schijfcontrole -> `/api/reset`
   (en eist dat ALLE originele bestanden byte-identiek blijven en de '4K Optimizer' profielmap/scene
   volledig opgeruimd zijn).
7. Start een EIGEN dummy-proces met naam `obs64.exe` (een kopie van PowerShell die alleen slaapt —
   dit is NIET OBS Studio en OBS Studio wordt nooit gestart/gesloten!) en test:
   - `/api/status` meldt `obs_running: True`
   - 1000x `POST /api/apply` en 1000x `POST /api/reset` worden allemaal netjes geweigerd (HTTP 200,
     `success=False`, Nederlandse melding over OBS sluiten) met NUL byte-wijziging op schijf
   - CLI `--auto --yes` en `--reset` van de `.exe` weigeren ook (exitcode != 0, geen Traceback)
   - Na het netjes sluiten van alleen dat eigen dummy-proces ziet `/api/status` weer `obs_running: False`.
8. Test 1000x `POST /api/audio` + 1000x `GET /api/status` tegen de draaiende `.exe`.
9. Test het Nederlandse React-dashboard ECHT in Chromium via Playwright tegen de `.exe`:
   klikt door Systeemscan -> Optimalisatie -> Audio Setup (vult 3 spoorlabels in en slaat op!) ->
   Configuratie -> 'Back-up maken & Configuratie toepassen' (controleert dat die labels in basic.ini landen!)
   -> 'Terug naar originele staat' (controleert byte-identieke originele hashes!) -> start dummy `obs64.exe`
   en controleert dat de badge 'OBS draait' en disabled knop 'Sluit OBS eerst af' zichtbaar worden.

ISOLATIE: ALLE `.exe`-processen krijgen `APPDATA`, `LOCALAPPDATA`, `USERPROFILE` en `HOME` in een
tijdelijke testmap. Originele profielen/scenes worden nooit gewijzigd. Dit script stopt of herstart
NOOIT OBS Studio (het sluit uitsluitend zijn eigen Popen-handles van OBS4KOptimizer.exe en zijn eigen
gekoppelde dummy-processen).
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent

RESULTS: List[Dict[str, Any]] = []
LOOP_STATS: Dict[str, Dict[str, Any]] = {}
INFO: Dict[str, Any] = {}
START_TIME = time.perf_counter()

# Alle door ONS gestarte processen bijhouden om uitsluitend deze netjes op te ruimen.
OWN_PROCS: List[subprocess.Popen] = []
_OPEN_LOG_HANDLES: List[Any] = []


def now_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def log(msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)


def record(category: str, name: str, passed: bool, details: Any = "", duration_s: Optional[float] = None) -> bool:
    entry = {
        "category": category,
        "name": name,
        "passed": bool(passed),
        "details": details if isinstance(details, str) else json.dumps(details, ensure_ascii=False, default=str),
    }
    if duration_s is not None:
        entry["duration_s"] = round(duration_s, 3)
    RESULTS.append(entry)
    tag = "PASS" if passed else "FAIL"
    short_details = entry["details"]
    if len(short_details) > 600:
        short_details = short_details[:600] + "..."
    print(f"[{tag}] ({category}) {name}" + (f" -> {short_details}" if short_details else ""), flush=True)
    return bool(passed)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def dir_sha256_map(root: Path) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if not root.exists():
        return out
    for p in sorted(root.rglob("*")):
        if p.is_file():
            out[p.relative_to(root).as_posix()] = sha256_file(p)
    return out


def safe_clean_dir(folder: Path) -> None:
    """Verwijder inhoud van een door ons aangemaakte tijdelijke map zonder met rmtree te lopen."""
    if not folder.exists():
        return
    for child in sorted(folder.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        try:
            if child.is_symlink() or child.is_file():
                child.unlink(missing_ok=True)
            elif child.is_dir():
                child.rmdir()
        except OSError:
            pass
    try:
        folder.rmdir()
    except OSError:
        pass


def close_own_process(proc: subprocess.Popen, label: str = "") -> None:
    """
    Sluit UITSLUITEND het proces dat WIJ zelf in OWN_PROCS hebben gestart (en diens directe
    child-proces, omdat PyInstaller --onefile een bootloader + een apart Python-kindproces start).
    Raakt NOOIT OBS Studio: we filteren expliciet op onze eigen procesnaam en OWN_PROCS PIDs.
    """
    try:
        own_pids = {p.pid for p in OWN_PROCS}
        if proc.pid not in own_pids:
            return
        targets: List[Any] = []
        try:
            import psutil
            try:
                root_p = psutil.Process(proc.pid)
                # Kinderen eerst (dat is het kindproces dat de webserver poort vasthoudt!)
                for child in root_p.children(recursive=True):
                    try:
                        nm = child.name().lower()
                        if nm.startswith("obs4koptimizer") or child.pid in own_pids:
                            targets.append(child)
                    except Exception:
                        pass
            except Exception:
                pass
        except Exception:
            pass

        for t in list(targets):
            try:
                if t.is_running():
                    t.terminate()
            except Exception:
                pass
        try:
            if proc.poll() is None:
                proc.terminate()
        except Exception:
            pass

        # Wacht tot iedereen gestopt is, daarna pas evt. harde stop op ALLEEN deze eigen PIDs:
        import psutil
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            alive = []
            for t in targets:
                try:
                    if t.is_running() and t.status() != psutil.STATUS_ZOMBIE:
                        alive.append(t)
                except Exception:
                    pass
            proc_alive = proc.poll() is None
            if not alive and not proc_alive:
                break
            time.sleep(0.3)

        for t in targets:
            try:
                if t.is_running():
                    t.kill()
            except Exception:
                pass
        try:
            if proc.poll() is None:
                proc.kill()
        except Exception:
            pass
        try:
            proc.wait(timeout=15)
        except Exception:
            pass
    except Exception as e:
        log(f"Let op bij sluiten van eigen testproces {label or proc.pid}: {e}")


def cleanup_all_own() -> None:
    for proc in reversed(OWN_PROCS):
        close_own_process(proc, f"pid={proc.pid}")
    for fh in _OPEN_LOG_HANDLES:
        try:
            fh.close()
        except Exception:
            pass
    _OPEN_LOG_HANDLES.clear()


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def port_is_free(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return False
    except OSError:
        return True


def wait_port_free(port: int, timeout: float = 30.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if port_is_free(port):
            return True
        time.sleep(0.4)
    return port_is_free(port)


def http_call(base: str, method: str, path: str, payload: Any = None, timeout: float = 45.0) -> Tuple[int, Any, str]:
    url = f"{base}{path}"
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = resp.headers.get("Content-Type", "")
            body = resp.read()
            status = int(resp.status)
    except urllib.error.HTTPError as e:
        status = int(e.code)
        ctype = e.headers.get("Content-Type", "") if e.headers else ""
        body = e.read()
    except urllib.error.URLError as e:
        raise ConnectionError(f"HTTP niet bereikbaar op {url}: {e}") from e

    text = body.decode("utf-8", errors="replace")
    if "application/json" in ctype.lower() or (text.strip().startswith("{") or text.strip().startswith("[")):
        try:
            return status, json.loads(text), ctype
        except Exception:
            return status, text, ctype
    return status, text, ctype


def build_fake_obs_tree(obs_dir: Path) -> Dict[str, bytes]:
    """Bouw een geisoleerde, realistische OBS-profiel/scene collectie onder tmp APPDATA."""
    pdir = obs_dir / "basic" / "profiles" / "Original"
    sdir = obs_dir / "basic" / "scenes"
    pdir.mkdir(parents=True, exist_ok=True)
    sdir.mkdir(parents=True, exist_ok=True)

    global_text = (
        "[Basic]\nProfile=Original\nProfileDir=Original\n"
        "SceneCollection=Original\nSceneCollectionFile=Original.json\n"
        "[General]\nLanguage=nl-NL\nPre26Defaults=true\n"
    )
    (obs_dir / "global.ini").write_bytes(global_text.encode("utf-8"))

    basic_text = (
        "# Originele OBS profielconfig - blijft altijd byte-identiek!\n"
        "[General]\nName=Original\n"
        "[Output]\nMode=Simple\n"
        "[SimpleOutput]\nFilePath=C:/Users/test/Videos\n"
        "[AdvOut]\nFilenameFormatting=%CCYY-%MM-%DD %hh-%mm-%ss\nRecFormat2=mp4\n"
        "[Video]\nBaseCX=1920\nBaseCY=1080\nOutputCX=1920\nOutputCY=1080\nFPSCommon=30\n"
        "[Audio]\nSampleRate=48000\nChannelSetup=Stereo\n"
    )
    (pdir / "basic.ini").write_bytes(basic_text.encode("utf-8"))
    (pdir / "recordEncoder.json").write_bytes(json.dumps({"keep_me": "bewaar_mij", "preset": "fast"}, indent=2).encode("utf-8"))
    (pdir / "service.json").write_bytes(b'{"type": "rtmp_common", "settings": {}}\n')

    scene_payload = {
        "name": "Original",
        "current_scene": "Hoofd",
        "sources": [
            {"name": "Microfoon", "id": "wasapi_input_capture", "mixers": 63, "settings": {}},
            {"name": "Systeemgeluid", "id": "wasapi_output_capture", "mixers": 63, "settings": {}},
            {"name": "Webcam", "id": "dshow_input", "mixers": 63, "settings": {}},
            {"name": "Game Capture", "id": "game_capture", "mixers": 63, "settings": {}},
        ],
        "AuxAudioDevice1": {"name": "Mic/Aux", "id": "wasapi_input_capture", "mixers": 63, "settings": {}},
        "DesktopAudioDevice1": {"name": "Desktop", "id": "wasapi_output_capture", "mixers": 63, "settings": {}},
    }
    (sdir / "Original.json").write_bytes((json.dumps(scene_payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

    orig_map: Dict[str, bytes] = {}
    for f in sorted(obs_dir.rglob("*")):
        if f.is_file():
            orig_map[f.relative_to(obs_dir).as_posix()] = f.read_bytes()
    return orig_map


def parse_ini_value(text: str, section: str, key: str) -> Optional[str]:
    cur = None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            cur = s[1:-1]
            continue
        if cur == section and "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            if k.strip() == key:
                return v
    return None


# ---------------------------------------------------------------------------
# Hardware-scenario's voor tests tegen de echte .exe (Worden via /api/optimize
# los van echte of gemodelleerde hardware netjes door determine_settings berekend!)
# ---------------------------------------------------------------------------

def synthetic_scans() -> List[Dict[str, Any]]:
    cases = [
        ("NVIDIA GeForce RTX 3060", "NVIDIA", 12288, ["obs_nvenc_h264_tex", "obs_nvenc_hevc_tex", "obs_x264"], "AMD Ryzen 7 5800X", 16, 32),
        ("NVIDIA GeForce RTX 4090", "NVIDIA", 24576, ["obs_nvenc_h264_tex", "obs_nvenc_hevc_tex", "obs_nvenc_av1_tex", "obs_x264"], "Intel(R) Core(TM) i9-13900K", 32, 64),
        ("AMD Radeon RX 6800 XT", "AMD", 16384, ["h264_texture_amf", "h265_texture_amf", "obs_x264"], "AMD Ryzen 7 5800X3D", 16, 32),
        ("Intel(R) Arc(TM) A770 Graphics", "Intel", 16384, ["obs_qsv11_v2", "obs_qsv11_hevc", "obs_x264"], "Intel(R) Core(TM) i5-13600K", 20, 32),
        ("Intel(R) UHD Graphics 630", "Intel", 1024, ["obs_qsv11_v2", "obs_x264"], "Intel(R) Core(TM) i5-8400", 6, 16),
        ("Geen dedicated GPU", "Unknown", 0, ["obs_x264"], "AMD Ryzen 5 3600", 12, 16),
    ]
    out = []
    for gname, vendor, vram, encs, cpu, cores, ram in cases:
        gpu = {"name": gname, "vendor": vendor, "vram_mb": vram, "vram_gb": round(vram / 1024.0, 2)}
        out.append({
            "platform": "win32",
            "os": "Windows 11 (testprofiel)",
            "cpu": {"name": cpu, "cores": cores, "threads": cores, "logical_cores": cores},
            "cpu_name": cpu,
            "cpu_cores": cores,
            "ram_gb": ram,
            "gpus": [gpu],
            "gpu": gpu,
            "gpu_name": gname,
            "gpu_vendor": vendor,
            "vram_gb": gpu["vram_gb"],
            "encoders": list(encs),
        })
    return out


def start_server(exe: Path, port: int, env: Dict[str, str], cwd: Path, logs_dir: Path, tag: str, double_click: bool = False) -> Tuple[subprocess.Popen, Path, str]:
    log_path = logs_dir / f"server_{tag}_{port}.log"
    fh = open(log_path, "wb")
    _OPEN_LOG_HANDLES.append(fh)
    cmd = [str(exe)]
    if not double_click:
        cmd += ["--serve", "--port", str(port)]
    if "--no-browser" not in cmd and not double_click:
        cmd.append("--no-browser")
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        env=env,
        stdout=fh,
        stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )
    OWN_PROCS.append(proc)
    base = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 120.0
    last_err = ""
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            tail = log_path.read_bytes().decode("utf-8", errors="replace")[-3000:]
            raise RuntimeError(f"Server ({tag}) stopte vroeg met exitcode {proc.returncode}.\nLog:\n{tail}")
        try:
            status, body, _ = http_call(base, "GET", "/api/status", timeout=3.0)
            if status == 200 and isinstance(body, dict) and body.get("name") == "OBS 4K Optimizer":
                log(f"Server '{tag}' luistert op {base} (klaar na max {int(120 - (deadline - time.monotonic()))}s).")
                return proc, log_path, base
        except Exception as e:
            last_err = str(e)
        time.sleep(0.5)
    raise TimeoutError(f"Server ({tag}) antwoordde niet binnen 120s op {base}. Laatste fout: {last_err}")


def run_cli(exe: Path, args: List[str], env: Dict[str, str], cwd: Path, timeout: float = 150.0) -> Tuple[int, str, float]:
    t0 = time.perf_counter()
    cp = subprocess.run(
        [str(exe)] + args,
        cwd=str(cwd),
        env=env,
        capture_output=True,
        timeout=timeout,
    )
    dt = time.perf_counter() - t0
    out = (cp.stdout + b"\n" + cp.stderr).decode("utf-8", errors="replace")
    return int(cp.returncode), out, dt


def main() -> int:
    t_start = time.perf_counter()
    INFO["script_started_utc"] = now_iso()
    INFO["host_platform"] = platform.platform()
    INFO["host_python"] = sys.version.split()[0]
    INFO["is_windows"] = sys.platform == "win32"

    if sys.platform != "win32":
        print("FOUT: scripts/windows_exe_test.py moet op Windows draaien om de echte Windows .exe te testen.", flush=True)
        return 2

    exe_env_path = os.environ.get("OBS4K_EXE")
    if exe_env_path:
        exe_src = Path(exe_env_path).resolve()
    else:
        exe_src = (REPO_ROOT / "dist" / "OBS4KOptimizer.exe").resolve()

    out_dir = Path(os.environ.get("TEST_RESULTS_DIR") or (REPO_ROOT / "test_output")).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    logs_dir = out_dir / "logs"
    shots_dir = out_dir / "screenshots"
    logs_dir.mkdir(parents=True, exist_ok=True)
    shots_dir.mkdir(parents=True, exist_ok=True)

    work_root = Path(tempfile.mkdtemp(prefix="obs4k_live_win_test_"))
    appdata = work_root / "appdata"
    localappdata = work_root / "localappdata"
    userprofile = work_root / "userprofile"
    for d in (appdata, localappdata, userprofile, work_root / "standalone", work_root / "empty_cwd"):
        d.mkdir(parents=True, exist_ok=True)

    obs_dir = appdata / "obs-studio"
    orig_bytes_map = build_fake_obs_tree(obs_dir)
    orig_sha_map = dir_sha256_map(obs_dir)
    INFO["isolated_appdata"] = str(appdata)
    INFO["isolated_localappdata"] = str(localappdata)
    INFO["work_root"] = str(work_root)
    INFO["origin_obs_sha256_map"] = orig_sha_map

    INFO["exe_path"] = str(exe_src)
    target_pdir = obs_dir / "basic" / "profiles" / "4K Optimizer"
    target_scene = obs_dir / "basic" / "scenes" / "4K Optimizer.json"

    base_env = os.environ.copy()
    # BELANGRIJK: Zet BEWUST geen PYTHONIOENCODING=utf-8 en haal PYTHONUTF8 weg uit het env van de .exe,
    # zodat de .exe met de standaard Windows console-encoding (CP1252/CP850) draait zoals bij de eindgebruiker!
    base_env.pop("PYTHONIOENCODING", None)
    base_env.pop("PYTHONUTF8", None)
    base_env["APPDATA"] = str(appdata)
    base_env["LOCALAPPDATA"] = str(localappdata)
    base_env["USERPROFILE"] = str(userprofile)
    base_env["HOME"] = str(userprofile)
    base_env["OBS4K_NO_BROWSER"] = "1"

    # Extra veiligheids-check: nooit naar echte runnerprofielen schrijven
    real_appdata = os.environ.get("APPDATA", "")
    assert str(appdata) != real_appdata, "Isolatie mislukt: test APPDATA is gelijk aan systeem APPDATA!"
    assert str(work_root) in str(obs_dir)

    try:
        # =====================================================================
        # 1. Binary PE-verificatie en standalone kopie
        # =====================================================================
        t0 = time.perf_counter()
        exists_ok = exe_src.is_file()
        record("Binary", "OBS4KOptimizer.exe bestaat op dist", exists_ok, str(exe_src))
        if not exists_ok:
            raise FileNotFoundError(f"Te testen .exe bestaat niet: {exe_src}")

        raw_head = exe_src.read_bytes()[:4096]
        is_mz = raw_head[:2] == b"MZ"
        pe_off = int.from_bytes(raw_head[0x3C:0x40], "little") if len(raw_head) >= 0x40 else 0
        is_pe = pe_off + 6 <= len(raw_head) and raw_head[pe_off:pe_off + 4] == b"PE\x00\x00"
        machine = int.from_bytes(raw_head[pe_off + 4:pe_off + 6], "little") if is_pe else 0
        is_x64 = machine == 0x8664
        size_bytes = exe_src.stat().st_size
        exe_sha = sha256_file(exe_src)
        INFO.update({
            "exe_sha256": exe_sha,
            "exe_size_bytes": size_bytes,
            "exe_is_mz": is_mz,
            "exe_is_pe": is_pe,
            "exe_machine_hex": hex(machine),
            "exe_is_amd64": is_x64,
        })
        record("Binary", "Echte Windows PE executable (MZ + PE\\0\\0) voor x86-64 (AMD64), niet ELF", is_mz and is_pe and is_x64, {
            "mz": is_mz, "pe": is_pe, "machine_hex": hex(machine), "size_mb": round(size_bytes / (1024 * 1024), 2), "sha256": exe_sha,
        }, time.perf_counter() - t0)

        exe_standalone = work_root / "standalone" / "OBS4KOptimizer.exe"
        shutil.copy2(str(exe_src), str(exe_standalone))
        standalone_only_exe = [p.name for p in (work_root / "standalone").iterdir()]
        record("Binary", "Standalone kopie staat ALLEEN in een lege map (geen app/dist of Python naast de exe)", standalone_only_exe == ["OBS4KOptimizer.exe"], standalone_only_exe)

        # =====================================================================
        # 2. CLI flags (zonder forceren van UTF-8 encoding -> Windows-default!)
        # =====================================================================
        for label, args, expected_exit in [
            ("--version geeft versie 1.0.0", ["--version"], 0),
            ("--help toont alle vlaggen", ["--help"], 0),
            ("--audio-guide toont Nederlandse audio-uitleg zonder crash op Windows console-encoding", ["--audio-guide"], 0),
        ]:
            t0 = time.perf_counter()
            code, out, dt = run_cli(exe_standalone, args, base_env, work_root / "empty_cwd", timeout=180.0)
            ok = (code == expected_exit) and ("Traceback (most recent call last)" not in out)
            extra = True
            if label.startswith("--version"):
                extra = "1.0.0" in out
            elif label.startswith("--help"):
                extra = all(k in out for k in ("--serve", "--auto", "--reset", "--port"))
            elif label.startswith("--audio-guide"):
                extra = ("MKV" in out or "spoor" in out.lower())
            record("CLI", label, ok and extra, f"exit={code}, duur={dt:.2f}s, sample={out[:260]!r}", dt)

        for label, args, needle in [
            ("--port 99999 (ongeldig poortnummer) geeft nette NL melding zonder Traceback", ["--serve", "--port", "99999", "--no-browser"], "poort"),
            ("--port 0 (ongeldig poortnummer) geeft nette NL melding zonder Traceback", ["--serve", "--port", "0", "--no-browser"], "poort"),
        ]:
            code, out, dt = run_cli(exe_standalone, args, base_env, work_root / "empty_cwd", timeout=120.0)
            ok = code != 0 and needle in out.lower() and "Traceback" not in out
            record("CLI", label, ok, f"exit={code}, melding={out[-300:]!r}", dt)

        code, out, dt = run_cli(exe_standalone, ["--bestaat-helemaal-niet"], base_env, work_root / "empty_cwd", timeout=120.0)
        record("CLI", "Onbekende vlag geeft nette argparse fout (exit!=0, geen Traceback)", code != 0 and "Traceback" not in out, f"exit={code}", dt)

        # =====================================================================
        # 3. Dubbelklik-simulatie (geen argumenten -> poort 8090!) vanuit lege cwd
        # =====================================================================
        assert wait_port_free(8090, timeout=10), "Poort 8090 was bezet op de CI-runner voor de dubbelklik-test!"
        # Deze ene start test de dubbelklik-feature (venster openen) -> OBS4K_NO_BROWSER MOET uit.
        env_dc = dict(base_env)
        env_dc.pop("OBS4K_NO_BROWSER", None)
        dc_proc, dc_log, dc_base = start_server(
            exe_standalone, 8090, env_dc, work_root / "empty_cwd", logs_dir, "dubbelklik_8090", double_click=True
        )
        st_code, st_body, _ = http_call(dc_base, "GET", "/api/status")
        record("Dubbelklik (0 args -> 8090)", "/api/status antwoordt op http://127.0.0.1:8090/api/status met juiste naam en obs_running=False",
               st_code == 200 and isinstance(st_body, dict) and st_body.get("name") == "OBS 4K Optimizer" and st_body.get("obs_running") is False,
               st_body)

        for route in ("/", "/scan", "/optimize", "/configure", "/audio"):
            code, body, ctype = http_call(dc_base, "GET", route, timeout=15.0)
            html_ok = code == 200 and "text/html" in ctype.lower() and 'id="root"' in body
            record("Dubbelklik SPA (in .exe zelf!)", f"GET {route} geeft ingebouwd React HTML (SPA-fallback, geen externe map nodig)", html_ok, f"HTTP {code}, ctype={ctype}, len={len(body)}")

        code, html_root, _ = http_call(dc_base, "GET", "/")
        import re
        m_js = re.search(r'src="(/assets/[^"]+\.js)"', html_root if isinstance(html_root, str) else "")
        if m_js:
            js_code, js_body, js_ctype = http_call(dc_base, "GET", m_js.group(1), timeout=20.0)
            record("Dubbelklik JS-bundle in .exe", f"Gebundelde React/JS asset {m_js.group(1)} zit IN de .exe (>100 KB)", js_code == 200 and len(js_body) > 100000 and "javascript" in js_ctype.lower(), f"HTTP {js_code}, bytes={len(js_body)}")
        else:
            record("Dubbelklik JS-bundle in .exe", "Script src /assets/*.js gevonden in index.html", False, html_root[:300] if isinstance(html_root, str) else str(html_root)[:300])

        code404, body404, ctype404 = http_call(dc_base, "GET", "/api/dit-endpoint-bestaat-niet")
        ok404 = code404 == 404 and "application/json" in ctype404.lower() and isinstance(body404, dict)
        record("Dubbelklik API 404", "Onbekend /api/... pad geeft 404 JSON (niet index.html!)", ok404, f"HTTP {code404}, ctype={ctype404}")

        # Nieuwe feature: dubbelklik opent een los Edge-app-venster (msedge --app=...:8090),
        # NIET een gewone browsertab. Gescheiden profiel (--user-data-dir) zodat het proces
        # met de --app-argumenten zichtbaar blijft en het eigen Edge-profiel onaangeroerd blijft.
        ps_probe = (
            "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'msedge.exe' "
            "-and $_.CommandLine -like '*--app=http://127.0.0.1:8090*' } | ForEach-Object { $_.ProcessId }"
        )
        edge_pids: List[str] = []
        edge_deadline = time.monotonic() + 30.0
        while time.monotonic() < edge_deadline:
            try:
                pr = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps_probe],
                    capture_output=True, text=True, timeout=30,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                edge_pids = [ln.strip() for ln in (pr.stdout or "").splitlines() if ln.strip().isdigit()]
                if edge_pids:
                    break
            except Exception:
                pass
            time.sleep(1.0)
        edge_detail = f"gevonden msedge pid's met --app-URL: {edge_pids}"
        if not edge_pids:
            # Diagnostiek voor de volgende run: laat álle msedge-commando's zien (max 5, afgekapt).
            try:
                ps_all = (
                    "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'msedge.exe' } | "
                    "ForEach-Object { $_.CommandLine }"
                )
                pr_all = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps_all],
                    capture_output=True, text=True, timeout=30,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                all_cmds = [ln.strip()[:300] for ln in (pr_all.stdout or "").splitlines() if ln.strip()][:5]
                edge_detail += f"; alle msedge-commando's: {all_cmds}"
            except Exception as e:
                edge_detail += f"; diagnostiek mislukt: {e}"
        record("Dubbelklik venster", "Dubbelklik opent het dashboard in een los Edge-app-venster (msedge --app=... :8090) i.p.v. een browsertab",
               bool(edge_pids), edge_detail)

        # Ruim het test-venster weer op (best-effort; eigen testproces, geen taakbeheer-functies)
        if edge_pids:
            try:
                subprocess.run(
                    ["powershell", "-NoProfile", "-Command",
                     "Stop-Process -Id " + ",".join(edge_pids) + " -Force -ErrorAction SilentlyContinue"],
                    capture_output=True, text=True, timeout=30,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except Exception:
                pass

        close_own_process(dc_proc, "dubbelklik server op 8090")
        record("Dubbelklik opruimen", "Poort 8090 komt weer vrij na sluiten van ons eigen testproces", wait_port_free(8090, timeout=45), "")

        # =====================================================================
        # 4. Hoofdserver starten op vrije poort (vanuit standalone map) + hergebruik/poortconflict
        # =====================================================================
        srv_port = free_port()
        srv_proc, srv_log, base = start_server(exe_standalone, srv_port, base_env, work_root / "empty_cwd", logs_dir, "main_api")

        # Hergebruik: 2e instantie op dezelfde poort moet exit 0 geven en 1e blijft draaien
        # (--no-browser: op de CI-runner mag dit geen extra Edge-venster openen)
        code2, out2, dt2 = run_cli(exe_standalone, ["--serve", "--port", str(srv_port), "--no-browser"], base_env, work_root / "empty_cwd", timeout=120.0)
        still_ok, _, _ = http_call(base, "GET", "/api/status")
        record("Poortgedrag", "2e instantie op eigen draaiend dashboardpoort hergebruikt de 1e en stopt met exit 0 (geen Traceback)",
               code2 == 0 and "Traceback" not in out2 and still_ok == 200,
               f"2e exit={code2}, output={out2[-250:]!r}", dt2)

        # Poort bezet door ander programma (kale socket van dit script)
        sock_busy = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock_busy.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock_busy.bind(("127.0.0.1", 0))
        sock_busy.listen(1)
        busy_p = int(sock_busy.getsockname()[1])
        try:
            code3, out3, dt3 = run_cli(exe_standalone, ["--serve", "--port", str(busy_p), "--no-browser"], base_env, work_root / "empty_cwd", timeout=120.0)
            ok3 = code3 != 0 and "poort" in out3.lower() and "Traceback" not in out3
            record("Poortgedrag", "Poort bezet door vreemd programma -> exit!=0, Nederlandse poortmelding, geen Traceback",
                   ok3, f"exit={code3}, melding={out3[-300:]!r}", dt3)
        finally:
            sock_busy.close()

        # =====================================================================
        # 5. Echte systeemscan op Windows via de .exe
        # =====================================================================
        t0 = time.perf_counter()
        sc_code, scan_real, _ = http_call(base, "GET", "/api/scan", timeout=240.0)
        scan_dt = time.perf_counter() - t0
        scan_ok = sc_code == 200 and isinstance(scan_real, dict) and isinstance(scan_real.get("encoders"), list)
        gpu_summary: List[str] = []
        if isinstance(scan_real, dict):
            for g in (scan_real.get("gpus") or []):
                if isinstance(g, dict):
                    gpu_summary.append(str(g.get("name", "?")))
            if not gpu_summary and isinstance(scan_real.get("gpu"), dict):
                gpu_summary.append(str(scan_real["gpu"].get("name", "?")))
        cpu_info = ""
        if isinstance(scan_real, dict):
            cobj = scan_real.get("cpu")
            if isinstance(cobj, dict):
                cpu_info = str(cobj.get("name", cobj.get("model", "?")))
            else:
                cpu_info = str(scan_real.get("cpu_name", cobj or "?"))
        INFO["real_scan_summary"] = {"cpu": cpu_info, "gpus": gpu_summary, "encoders": scan_real.get("encoders") if isinstance(scan_real, dict) else None, "scan_duration_s": round(scan_dt, 2)}
        record("Live hardware-scan op Windows", "GET /api/scan op de .exe geeft echte hardwareinfo (encoders lijst) zonder crash",
               scan_ok, INFO["real_scan_summary"], scan_dt)

        # =====================================================================
        # 6. 1000x volledige keten: /api/optimize -> /api/apply -> check -> /api/reset
        # =====================================================================
        log("START 1000x LIVE /api/optimize -> /api/apply -> /api/reset keten tegen de .exe (OBS dicht)...")
        t_loop = time.perf_counter()
        scenarios = synthetic_scans()
        formats = ["mkv", "mp4", "mov", "flv", "hybrid_mp4", "fragmented_mp4", "mkv", "mp4", "mov", "mkv"]
        fps_choices = [60, 30, 120, 60, 30]
        res_choices = ["3840x2160", "2560x1440", "1920x1080"]
        ok_cycles = 0
        loop_failed_err = ""
        backups_root = localappdata / "OBS4KOptimizer" / "backups"
        used_backup_dirs: List[Path] = []
        flv_cycles = 0
        non_flv_cycles = 0
        baseline_resets = 0

        try:
            for i in range(1000):
                # Gebruik voor 85% van de loops de ECHTE scan van de runner (realistisch!) en voor 15%
                # ook gesynthetiseerde hardware-pools om NVENC/AMF/QSV/x264 encoder-keuzes te dekken.
                sc_data = scan_real if (i % 20 < 17 and isinstance(scan_real, dict) and "encoders" in scan_real) else scenarios[i % len(scenarios)]
                prefs = {
                    "record_format": formats[i % len(formats)],
                    "include_mix": (i % 3 != 0),
                    "target_fps": fps_choices[i % len(fps_choices)],
                    "target_resolution": res_choices[i % len(res_choices)],
                }
                # Soms expliciet een profiel meegeven
                if i % 4 == 0:
                    prefs["profile"] = ["high", "medium", "low", "igpu", "software"][i % 5]

                o_code, opt, _ = http_call(base, "POST", "/api/optimize", {"scan_result": sc_data, "preferences": prefs}, timeout=60.0)
                if o_code != 200 or not isinstance(opt, dict) or not isinstance(opt.get("output"), dict):
                    raise AssertionError(f"Iteratie {i}: /api/optimize HTTP {o_code}: {str(opt)[:400]}")

                a_code, app_res, _ = http_call(base, "POST", "/api/apply", opt, timeout=60.0)
                if a_code != 200 or not isinstance(app_res, dict) or app_res.get("success") is not True:
                    raise AssertionError(f"Iteratie {i}: /api/apply faalde (HTTP {a_code}): {str(app_res)[:500]}")
                bdir = Path(str(app_res["backup_dir"]))
                used_backup_dirs.append(bdir)

                # Schijfcontrole direct in het testscript (NIET via de tool):
                basic_file = target_pdir / "basic.ini"
                if not basic_file.is_file() or not (target_pdir / "recordEncoder.json").is_file():
                    raise AssertionError(f"Iteratie {i}: basic.ini of recordEncoder.json ontbreekt op schijf!")
                if (target_pdir / "record.ini").exists():
                    raise AssertionError(f"Iteratie {i}: verboden record.ini gevonden!")
                btxt = basic_file.read_bytes().decode("utf-8-sig")
                rec_format2 = parse_ini_value(btxt, "AdvOut", "RecFormat2")
                exp_fmt = str(opt["output"]["format"]).lower()
                if rec_format2 != exp_fmt:
                    raise AssertionError(f"Iteratie {i}: RecFormat2={rec_format2!r} != verwacht {exp_fmt!r}")
                if parse_ini_value(btxt, "AdvOut", "RecFormat") is not None:
                    raise AssertionError(f"Iteratie {i}: RecFormat (zonder 2) gevonden!")
                scale_type = parse_ini_value(btxt, "Video", "ScaleType")
                if scale_type != "lanczos" and scale_type != str(opt["video"].get("downscale_filter", "")).lower():
                    raise AssertionError(f"Iteratie {i}: ongeldige ScaleType {scale_type!r}")

                # Originele bestanden op Original moeten byte-identiek zijn!
                for rel, content in orig_bytes_map.items():
                    if rel != "global.ini":
                        cur_b = (obs_dir / rel).read_bytes()
                        if cur_b != content:
                            raise AssertionError(f"Iteratie {i}: origineel bestand {rel} is gewijzigd tijdens apply!!")

                # Audio tracknamen meekomen
                t1name = parse_ini_value(btxt, "AdvOut", "Track1Name")
                exp_t1 = opt["audio"]["track_names"][0]
                if t1name != exp_t1:
                    raise AssertionError(f"Iteratie {i}: Track1Name {t1name!r} != {exp_t1!r}")

                sc_copy = json.loads(target_scene.read_text(encoding="utf-8-sig"))
                if sc_copy.get("name") != "4K Optimizer":
                    raise AssertionError(f"Iteratie {i}: scene collectie naam klopt niet")
                if exp_fmt == "flv":
                    flv_cycles += 1
                    if parse_ini_value(btxt, "AdvOut", "FLVTrack") != "1":
                        raise AssertionError(f"Iteratie {i}: FLVTrack != 1 bij FLV!")
                    for src in sc_copy.get("sources", []):
                        if src.get("id") in ("wasapi_input_capture", "wasapi_output_capture") and src.get("mixers") != 1:
                            raise AssertionError(f"Iteratie {i}: FLV mixers != 1 op {src.get('name')}")
                else:
                    non_flv_cycles += 1

                # Reset: elke 10e cyclus een dubbele apply + baseline reset {}, anders expliciet deze back-up herstellen
                if i % 10 == 9:
                    prefs2 = dict(prefs, record_format="mkv", target_fps=30)
                    o2_code, opt2, _ = http_call(base, "POST", "/api/optimize", {"scan_result": sc_data, "preferences": prefs2}, timeout=60.0)
                    if o2_code != 200:
                        raise AssertionError(f"Iteratie {i}: tweede optimize faalde")
                    a2_code, app2, _ = http_call(base, "POST", "/api/apply", opt2, timeout=60.0)
                    if a2_code != 200 or app2.get("success") is not True:
                        raise AssertionError(f"Iteratie {i}: tweede apply faalde: {app2}")
                    used_backup_dirs.append(Path(str(app2["backup_dir"])))
                    r_code, rb_res, _ = http_call(base, "POST", "/api/reset", {}, timeout=60.0)
                    if r_code != 200 or not isinstance(rb_res, dict) or rb_res.get("success") is not True:
                        raise AssertionError(f"Iteratie {i}: baseline /api/reset {{}} faalde: {rb_res}")
                    baseline_resets += 1
                else:
                    bid = bdir.name
                    r_code, rb_res, _ = http_call(base, "POST", "/api/reset", {"backup_id": bid}, timeout=60.0)
                    if r_code != 200 or not isinstance(rb_res, dict) or rb_res.get("success") is not True:
                        raise AssertionError(f"Iteratie {i}: /api/reset (backup_id={bid}) faalde: {rb_res}")

                now_sha = dir_sha256_map(obs_dir)
                if now_sha != orig_sha_map:
                    diff_extra = sorted(set(now_sha) - set(orig_sha_map))[:5]
                    diff_missing = sorted(set(orig_sha_map) - set(now_sha))[:5]
                    raise AssertionError(f"Iteratie {i}: originele staat NIET byte-identiek na reset! extra={diff_extra} missing={diff_missing}")
                if target_pdir.exists() or target_scene.exists():
                    raise AssertionError(f"Iteratie {i}: 4K Optimizer bestanden/map bestonden nog na reset!")

                ok_cycles += 1
                if (i + 1) % 100 == 0:
                    log(f"  ... {i + 1}/1000 volledige apply+reset cycli geslaagd ({time.perf_counter() - t_loop:.1f}s)")

        except Exception as e:
            loop_failed_err = f"{e}\n{traceback.format_exc()}"
            log(f"1000x apply/reset loop faalde in iteratie {ok_cycles}: {e}")

        # Ruim onze tijdelijke back-upmapjes op uit de ISOLATIE-map zodat de runner schoon blijft
        for bd in used_backup_dirs:
            try:
                if str(backups_root) in str(bd) and bd.is_dir():
                    safe_clean_dir(bd)
            except Exception:
                pass

        LOOP_STATS["live_exe_http_apply_and_reset_cycles"] = {
            "requested": 1000, "completed": ok_cycles, "seconds": round(time.perf_counter() - t_loop, 2),
            "flv_cycles_checked": flv_cycles, "non_flv_cycles_checked": non_flv_cycles,
            "double_apply_plus_one_baseline_reset_cycles": baseline_resets,
            "all_cycles_restored_original_sha256_byte_identical": ok_cycles == 1000,
        }
        record("1000x .exe apply/reset", "1000x /api/optimize -> /api/apply -> schijfverify -> /api/reset op de .exe: na elke run byte-identieke originele staat",
               ok_cycles == 1000 and loop_failed_err == "", loop_failed_err or f"{ok_cycles}/1000 geslaagd; FLV-cycli={flv_cycles}; baseline-resets={baseline_resets}; duur={LOOP_STATS['live_exe_http_apply_and_reset_cycles']['seconds']}s")

        # =====================================================================
        # 7. Dummy obs64.exe -> harde blokkade via de live .exe (1000x apply + 1000x reset)
        # =====================================================================
        dummy_obs_dir = work_root / "dummy_obs_proces"
        dummy_obs_dir.mkdir(parents=True, exist_ok=True)
        ps_src = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        dummy_exe = dummy_obs_dir / "obs64.exe"
        shutil.copy2(str(ps_src), str(dummy_exe))
        dummy_log_path = logs_dir / "dummy_obs64_stdout.log"
        dummy_fh = open(dummy_log_path, "wb")
        _OPEN_LOG_HANDLES.append(dummy_fh)

        st_pre, st_pre_body, _ = http_call(base, "GET", "/api/status")
        record("OBS-draait detectie", "Vóór start dummy obs64.exe meldt .exe /api/status obs_running=False",
               st_pre == 200 and st_pre_body.get("obs_running") is False, st_pre_body)

        dummy_proc = subprocess.Popen(
            [str(dummy_exe), "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", "Start-Sleep -Seconds 1200"],
            stdout=dummy_fh, stderr=subprocess.STDOUT, cwd=str(work_root),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        OWN_PROCS.append(dummy_proc)

        try:
            st_dur = 0.0
            seen_running = False
            last_st = None
            t_d = time.monotonic()
            while time.monotonic() - t_d < 60.0:
                code, body, _ = http_call(base, "GET", "/api/status", timeout=5.0)
                last_st = body
                if code == 200 and isinstance(body, dict) and body.get("obs_running") is True:
                    seen_running = True
                    st_dur = time.monotonic() - t_d
                    break
                time.sleep(0.5)

            record("OBS-draait detectie (echte psutil op Windows procesnaam obs64.exe)", "Onze .exe detecteert zelfstandig een draaiend proces genaamd 'obs64.exe' (dummy powershell kopie, GEEN OBS Studio)",
                   seen_running, f"obs_running=True via /api/status in {st_dur:.2f}s; pid={dummy_proc.pid}; last_status={last_st}")

            log("START 1000x /api/apply + 1000x /api/reset terwijl dummy obs64.exe DRAAIT (moeten ALLEMAAL geweigerd worden)...")
            dirty_before = dir_sha256_map(obs_dir)
            t_block = time.perf_counter()
            ok_b_apply = 0
            ok_b_reset = 0
            block_err = ""
            try:
                for i in range(1000):
                    prefs_b = {"record_format": ["mkv", "mp4", "flv"][i % 3], "include_mix": (i % 2 == 0)}
                    sc_b = scenarios[i % len(scenarios)]
                    _, opt_b, _ = http_call(base, "POST", "/api/optimize", {"scan_result": sc_b, "preferences": prefs_b}, timeout=30.0)
                    ca, ra, _ = http_call(base, "POST", "/api/apply", opt_b, timeout=30.0)
                    errs_a = " ".join(str(x) for x in (ra.get("errors") or [ra.get("message", "")])) if isinstance(ra, dict) else str(ra)
                    if ca == 200 and isinstance(ra, dict) and ra.get("success") is False and "obs" in errs_a.lower():
                        ok_b_apply += 1
                    else:
                        raise AssertionError(f"Blok-apply {i} werd NIET geweigerd zoals verwacht! HTTP {ca}: {ra}")

                    cr, rr, _ = http_call(base, "POST", "/api/reset", {} if i % 2 else {"backup_id": "iets"}, timeout=30.0)
                    errs_r = " ".join(str(x) for x in (rr.get("errors") or [rr.get("message", "")])) if isinstance(rr, dict) else str(rr)
                    if cr == 200 and isinstance(rr, dict) and rr.get("success") is False and "obs" in errs_r.lower():
                        ok_b_reset += 1
                    else:
                        raise AssertionError(f"Blok-reset {i} werd NIET geweigerd zoals verwacht! HTTP {cr}: {rr}")

                    if (i + 1) % 250 == 0:
                        log(f"  ... {i + 1}/1000 geweigerde applies + {i + 1}/1000 geweigerde resets terwijl OBS-nnaam draait")
            except Exception as e:
                block_err = f"{e}\n{traceback.format_exc()}"

            # Check dat NIETS is veranderd aan schijf (zelfs geen extra bestand aangemaakt!)
            dirty_after = dir_sha256_map(obs_dir)
            disk_untouched = dirty_before == dirty_after and not target_pdir.exists() and not target_scene.exists()
            LOOP_STATS["live_exe_http_blocked_while_obs_running"] = {
                "requested_apply": 1000, "blocked_apply_ok": ok_b_apply,
                "requested_reset": 1000, "blocked_reset_ok": ok_b_reset,
                "seconds": round(time.perf_counter() - t_block, 2),
                "disk_bytes_and_files_unchanged": disk_untouched,
            }
            record("1000x OBS-draait API-blokkade", "Tegen de live .exe terwijl obs64.exe draait: 1000x /api/apply + 1000x /api/reset geweigerd (HTTP 200, success=False, NL melding), 0 bytes veranderd",
                   ok_b_apply == 1000 and ok_b_reset == 1000 and disk_untouched and block_err == "",
                   block_err or f"apply_geweigerd={ok_b_apply}/1000, reset_geweigerd={ok_b_reset}/1000, schijf_ongewijzigd={disk_untouched}")

            # CLI --auto --yes en --reset via de .exe terwijl dummy draait
            c_a, out_a, dt_a = run_cli(exe_standalone, ["--auto", "--yes"], base_env, work_root / "empty_cwd", timeout=180.0)
            record("CLI blokkade bij OBS draait", "CLI `.exe --auto --yes` weigert bij obs_running=True (exit!=0, Nederlandse OBS melding, geen Traceback)",
                   c_a != 0 and "obs" in out_a.lower() and "Traceback" not in out_a and dir_sha256_map(obs_dir) == dirty_before,
                   f"exit={c_a}, duur={dt_a:.1f}s, tail={out_a[-260:]!r}", dt_a)

            c_r, out_r, dt_r = run_cli(exe_standalone, ["--reset", "--yes"], base_env, work_root / "empty_cwd", timeout=180.0)
            record("CLI blokkade bij OBS draait", "CLI `.exe --reset` weigert bij obs_running=True (exit!=0, Nederlandse OBS melding, geen Traceback)",
                   c_r != 0 and "obs" in out_r.lower() and "Traceback" not in out_r and dir_sha256_map(obs_dir) == dirty_before,
                   f"exit={c_r}, duur={dt_r:.1f}s, tail={out_r[-260:]!r}", dt_r)

        finally:
            close_own_process(dummy_proc, "dummy obs64.exe (powershell kopie van onszelf)")
            # Verwijder dummy exe bestand uit eigen map zodat niets achterblijft:
            try:
                dummy_exe.unlink(missing_ok=True)
            except Exception:
                pass

        # Na sluiten dummy moet live server weer obs_running=False zien:
        recovered_false = False
        t_r2 = time.monotonic()
        while time.monotonic() - t_r2 < 30.0:
            _, b, _ = http_call(base, "GET", "/api/status")
            if isinstance(b, dict) and b.get("obs_running") is False:
                recovered_false = True
                break
            time.sleep(0.5)
        record("OBS-draait detectie dynamisch", "Direct nadat het eigen dummy-obs64.exe proces stopt, meldt de draaiende .exe weer obs_running=False (zonder tool herstart)",
               recovered_false, f"obs_running False hersteld={recovered_false} in {time.monotonic() - t_r2:.2f}s")

        # =====================================================================
        # 8. 1000x Audio Setup POST + 1000x status endpoint loops tegen de .exe
        # =====================================================================
        t_a = time.perf_counter()
        audio_ok = 0
        audio_err = ""
        try:
            for i in range(1000):
                inc = (i % 2 == 0)
                names = [f"Mic {i}", f"Systeemgeluid {i}", f"Mix {i} 🎙"]
                pa, ra, _ = http_call(base, "POST", "/api/audio", {"include_mix": inc, "track_names": names}, timeout=20.0)
                if pa == 200 and isinstance(ra, dict) and ra.get("success") is True and ra.get("track_names") == names and ra.get("include_mix") is inc:
                    audio_ok += 1
                else:
                    raise AssertionError(f"POST /api/audio faalde bij i={i}: HTTP {pa} {ra}")
        except Exception as e:
            audio_err = f"{e}\n{traceback.format_exc()}"
        LOOP_STATS["live_exe_http_audio_post"] = {"requested": 1000, "completed": audio_ok, "seconds": round(time.perf_counter() - t_a, 2)}
        record("1000x Audio Setup API", "1000x POST /api/audio naar de .exe met wisselende labels & mix-keuze -> 1000x opgeslagen & exact teruggelezen",
               audio_ok == 1000 and audio_err == "", audio_err or f"{audio_ok}/1000 geslaagd in {LOOP_STATS['live_exe_http_audio_post']['seconds']}s")

        t_s = time.perf_counter()
        stat_ok = 0
        stat_err = ""
        try:
            for i in range(1000):
                ps_, rs_, _ = http_call(base, "GET", "/api/status", timeout=20.0)
                if ps_ == 200 and isinstance(rs_, dict) and rs_.get("name") == "OBS 4K Optimizer" and rs_.get("obs_running") is False:
                    stat_ok += 1
                else:
                    raise AssertionError(f"GET /api/status gaf ongeldig antwoord bij i={i}: {ps_} {rs_}")
        except Exception as e:
            stat_err = f"{e}\n{traceback.format_exc()}"
        LOOP_STATS["live_exe_http_status_polls"] = {"requested": 1000, "completed": stat_ok, "seconds": round(time.perf_counter() - t_s, 2)}
        record("1000x status endpoint", "1000x GET /api/status tegen de live .exe (obs_running=False gedurende alle 1000 polls)", stat_ok == 1000 and stat_err == "", stat_err or f"{stat_ok}/1000 geslaagd in {LOOP_STATS['live_exe_http_status_polls']['seconds']}s")

        # Reset audio prefs naar standaard om overige browser-test niet te verrassen (is anyway overschreven)
        http_call(base, "POST", "/api/audio", {"include_mix": True, "track_names": ["Microfoon", "Systeemgeluid", "Mix"]}, timeout=20.0)

        # =====================================================================
        # 9. Echte Chromium browser-test (Playwright) tegen de draaiende .exe!
        # =====================================================================
        log("Start Playwright Chromium E2E test tegen het Nederlandse dashboard van de .exe...")
        run_playwright_suite(base, obs_dir, orig_bytes_map, orig_sha_map, target_pdir, target_scene, work_root, logs_dir, shots_dir, synthetic_scans(), ps_src)

        # Sluit onze hoofdserver netjes af en controleer serverlog op onverwachte tracebacks
        close_own_process(srv_proc, "hoofdtestserver .exe")
        srv_log_text = srv_log.read_bytes().decode("utf-8", errors="replace")
        traceback_hits = srv_log_text.count("Traceback (most recent call last)")
        INFO["main_server_log_size_bytes"] = len(srv_log_text)
        record("Stabiliteit serverlog .exe", "Logbestand van de 9 lang meedraaiende .exe-server bevat 0 onbehandelde Python tracebacks",
               traceback_hits == 0, f"Aantal tracebacks in log: {traceback_hits}")

    except Exception as e:
        tb = traceback.format_exc()
        log(f"Kritieke onderbreking in .exe-testscript: {e}")
        record("Algemene fout", "De volledige .exe testreeks liep zonder crash door", False, f"{e}\n{tb[-2500:]}")
    finally:
        cleanup_all_own()
        INFO["script_finished_utc"] = now_iso()
        INFO["total_test_script_seconds"] = round(time.perf_counter() - t_start, 2)
        write_reports(out_dir)
        # Verwijder geïsoleerde tijdelijke OBS-data alleen als alles klaar is (of laat in temp staan voor debug)
        log(f"Werkmap voor naspeuren tijdens CI-run staat in: {work_root} (tijdelijke runner-map)")

    failed = [r for r in RESULTS if not r["passed"]]
    log(f"KLAAR: {len(RESULTS) - len(failed)}/{len(RESULTS)} groepschecks geslaagd, {len(failed)} gefaald. Zie {out_dir / 'windows_exe_test_report.txt'}")
    return 0 if not failed else 1


def run_playwright_suite(
    base: str,
    obs_dir: Path,
    orig_bytes_map: Dict[str, bytes],
    orig_sha_map: Dict[str, str],
    target_pdir: Path,
    target_scene: Path,
    work_root: Path,
    logs_dir: Path,
    shots_dir: Path,
    scenarios: List[Dict[str, Any]],
    ps_src: Path,
) -> None:
    cat = "Browser E2E (Playwright + .exe)"
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        record(cat, "Playwright importeerbaar in testomgeving", False, str(e))
        return

    page_errors: List[str] = []
    dummy_proc: Optional[subprocess.Popen] = None
    dummy_path: Optional[Path] = None

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
            context = browser.new_context(viewport={"width": 1440, "height": 960}, locale="nl-NL")
            page = context.new_page()
            page.set_default_timeout(120000)
            page.on("pageerror", lambda exc: page_errors.append(str(exc)))

            t0 = time.perf_counter()
            page.goto(base + "/", wait_until="domcontentloaded", timeout=90000)
            nav_loc = page.locator("nav")
            nav_loc.first.wait_for(state="visible", timeout=90000)
            lang = page.get_attribute("html", "lang")
            record(cat, "Dashboard geladen vanuit de .exe en <html lang='nl'> aanwezig", lang == "nl", f"lang={lang}, url={page.url}")

            for nav_label in ("Dashboard", "Systeemscan", "Optimalisatie", "Configuratie", "Audio Setup"):
                cnt = nav_loc.get_by_role("button", name=nav_label, exact=True).count()
                if cnt < 1:
                    # Soms staat label als tekst in button met subtekst; zoek non-exact fallback:
                    cnt = nav_loc.get_by_role("button", name=nav_label).count()
                record(cat, f"Navigatieknop '{nav_label}' zichtbaar in dashboard", cnt >= 1, f"count={cnt}")

            # Open Systeemscan via verse pagina in deze schone browsercontext -> Scan.tsx start automatisch runScan().
            with page.expect_response(lambda r: r.url.endswith("/api/scan") and r.request.method == "GET", timeout=240000) as r_scan_info:
                page.goto(base + "/scan", wait_until="domcontentloaded", timeout=60000)
            scan_resp_code = r_scan_info.value.status
            record(cat, "Browser navigeerde naar /scan en kreeg echte scan-response (HTTP 200) van de .exe", scan_resp_code == 200, f"HTTP {scan_resp_code}")
            page.wait_for_function(
                """() => Array.from(document.querySelectorAll('button')).some(b => b.innerText.includes('Naar Optimalisatie') && !b.disabled)""",
                timeout=240000,
            )
            page.screenshot(path=str(shots_dir / "01_systeemscan.png"), full_page=True)
            record(cat, "Systeemscan in browser voltooid (echte /api/scan van de .exe via klik/nav)", True, f"Naar Optimalisatie knop is enabled ({time.perf_counter() - t0:.1f}s)")

            # Klik naar Optimalisatie -> wacht tot instellingen berekend zijn (Naar Configureren enabled)
            page.locator("button", has_text="Naar Optimalisatie").first.click()
            page.wait_for_url("**/optimize", timeout=30000)
            page.wait_for_function(
                """() => Array.from(document.querySelectorAll('button')).some(b => (b.innerText.includes('Naar Configureren') || b.innerText.includes('Naar Configuratie')) && !b.disabled)""",
                timeout=120000,
            )
            page.screenshot(path=str(shots_dir / "02_optimalisatie.png"), full_page=True)
            record(cat, "Optimalisatie pagina berekende instellingen via de .exe API", True, page.url)

            # Klik naar Audio Setup via sidebar (echte SPA navigatie behoudt React context + sessionStorage)
            nav_loc.get_by_role("button", name="Audio Setup").first.click()
            page.wait_for_url("**/audio", timeout=30000)
            # Uitgebreid 4-sporen model: 4 naamvelden (aria-label 'Naam spoor N') + routing-matrix.
            game_val = "Game BrowserTest 4K"
            mic_val = "Mic BrowserTest 4K"
            disc_val = "DiscordMix BrowserTest 4K"
            all_val = "Alles BrowserTest 4K"
            page.wait_for_function(
                """() => Array.from(document.querySelectorAll('button')).some(b => b.innerText.includes('Audio voorkeuren opslaan') && !b.disabled)""",
                timeout=60000,
            )
            page.get_by_label("Naam spoor 1", exact=True).fill(game_val)
            page.get_by_label("Naam spoor 2", exact=True).fill(mic_val)
            page.get_by_label("Naam spoor 3", exact=True).fill(disc_val)
            page.get_by_label("Naam spoor 4", exact=True).fill(all_val)

            with page.expect_response(lambda r: r.url.endswith("/api/audio") and r.request.method == "POST", timeout=60000) as r_audio:
                page.locator("button", has_text="Audio voorkeuren opslaan").first.click()
            ra_json = r_audio.value.json()
            audio_saved_ok = (
                r_audio.value.status == 200
                and ra_json.get("success") is True
                and ra_json.get("track_names") == [game_val, mic_val, disc_val, all_val]
                and isinstance(ra_json.get("routing"), dict)
                and ra_json.get("rec_tracks") == 15
            )
            page.screenshot(path=str(shots_dir / "03_audio_setup.png"), full_page=True)
            record(cat, "Audio Setup: 4 spoor-namen + instelbare routing opgeslagen via POST /api/audio van de .exe (RecTracks=15)",
                   audio_saved_ok, f"Antwoord={ra_json}")

            # Navigeer via sidebar naar Configuratie -> settings moeten behouden blijven (sessionStorage/context)
            nav_loc.get_by_role("button", name="Configuratie").first.click()
            page.wait_for_url("**/configure", timeout=30000)
            apply_btn = page.locator("button", has_text="Back-up maken & Configuratie toepassen").first
            apply_btn.wait_for(state="visible", timeout=30000)
            apply_is_enabled = apply_btn.is_enabled()

            with page.expect_response(lambda r: r.url.endswith("/api/apply") and r.request.method == "POST", timeout=120000) as r_apply:
                apply_btn.click()
            apply_json = r_apply.value.json()
            page.screenshot(path=str(shots_dir / "04_na_apply.png"), full_page=True)

            # Controleer schijf vanuit Python (onafhankelijk van browser!):
            basic_p = target_pdir / "basic.ini"
            btxt = basic_p.read_bytes().decode("utf-8-sig") if basic_p.is_file() else ""
            track1_written = parse_ini_value(btxt, "AdvOut", "Track1Name")
            track2_written = parse_ini_value(btxt, "AdvOut", "Track2Name")
            track3_written = parse_ini_value(btxt, "AdvOut", "Track3Name")
            track4_written = parse_ini_value(btxt, "AdvOut", "Track4Name")
            rectracks_written = str(parse_ini_value(btxt, "AdvOut", "RecTracks") or "")
            orig_still_ok = all((obs_dir / rel).read_bytes() == content for rel, content in orig_bytes_map.items() if rel != "global.ini")
            rec_file_ok = (target_pdir / "recordEncoder.json").is_file() and not (target_pdir / "record.ini").exists()

            # Scène-kopie: Discord App-capture bron + onze filterketen aanwezig?
            scene_txt = target_scene.read_bytes().decode("utf-8-sig") if target_scene.is_file() else ""
            scene_discord_ok = "Discord (OBS4KOptimizer)" in scene_txt and "wasapi_process_output_capture" in scene_txt
            scene_filter_ok = "Gain (OBS4KOptimizer)" in scene_txt and "Limiter (OBS4KOptimizer)" in scene_txt

            record(cat, "Klik 'Back-up maken & Configuratie toepassen' -> success=True; Track1..4Name + RecTracks=15 in basic.ini; Discord App-capture bron + filterketen in de scène-kopie!",
                   apply_is_enabled and apply_json.get("success") is True
                   and track1_written == game_val and track2_written == mic_val
                   and track3_written == disc_val and track4_written == all_val
                   and rectracks_written == "15"
                   and scene_discord_ok and scene_filter_ok
                   and orig_still_ok and rec_file_ok,
                   {
                       "apply_success": apply_json.get("success"),
                       "Track1Name": track1_written, "Track2Name": track2_written,
                       "Track3Name": track3_written, "Track4Name": track4_written,
                       "RecTracks": rectracks_written,
                       "scene_discord_source": scene_discord_ok, "scene_filters": scene_filter_ok,
                       "orig_files_intact": orig_still_ok, "recordEncoder_json_ok": rec_file_ok,
                   })

            # Nu één keer opnieuw klikken zodat er twee gestapelde back-ups zijn, daarna testen we onze knop 'Terug naar originele staat'!
            page.wait_for_function(
                """() => Array.from(document.querySelectorAll('button')).some(b => b.innerText.includes('Back-up maken & Configuratie toepassen') && !b.disabled)""",
                timeout=120000,
            )
            apply_btn2 = page.locator("button", has_text="Back-up maken & Configuratie toepassen").first
            with page.expect_response(lambda r: r.url.endswith("/api/apply") and r.request.method == "POST", timeout=120000) as r_apply2:
                apply_btn2.click()
            apply2_json = r_apply2.value.json()

            page.wait_for_function(
                """() => Array.from(document.querySelectorAll('button')).some(b => b.innerText.includes('Terug naar originele staat') && !b.disabled)""",
                timeout=120000,
            )
            rb_btn = page.locator("button", has_text="Terug naar originele staat").first
            with page.expect_response(lambda r: r.url.endswith("/api/reset") and r.request.method == "POST", timeout=120000) as r_reset:
                rb_btn.click()
            reset_json = r_reset.value.json()
            page.screenshot(path=str(shots_dir / "05_na_originele_staat_terugzetten.png"), full_page=True)
            after_rb_sha = dir_sha256_map(obs_dir)
            pdir_gone = not target_pdir.exists() and not target_scene.exists()
            record(cat, "Klik 'Terug naar originele staat' na 2 applies in browser -> 1 klik brengt ALLES byte-identiek terug naar origineel!",
                   apply2_json.get("success") is True and reset_json.get("success") is True and after_rb_sha == orig_sha_map and pdir_gone,
                   {"reset_success": reset_json.get("success"), "sha256_identiek_aan_begin": after_rb_sha == orig_sha_map, "4K_map_en_scene_weg": pdir_gone})

            # Nu dummy obs64.exe starten en in de browser bevestigen dat OBS-draait badge + disabled knop verschijnen!
            d_dir = work_root / "dummy_pw"
            d_dir.mkdir(parents=True, exist_ok=True)
            dummy_path = d_dir / "obs64.exe"
            shutil.copy2(str(ps_src), str(dummy_path))
            dummy_fh = open(logs_dir / "dummy_pw_stdout.log", "wb")
            _OPEN_LOG_HANDLES.append(dummy_fh)
            dummy_proc = subprocess.Popen(
                [str(dummy_path), "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", "Start-Sleep -Seconds 1200"],
                stdout=dummy_fh, stderr=subprocess.STDOUT, cwd=str(d_dir),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            OWN_PROCS.append(dummy_proc)

            # Wacht tot backend ziet dat obs64 draait
            saw_true_api = False
            deadline = time.monotonic() + 60.0
            while time.monotonic() < deadline:
                _, sbody, _ = http_call(base, "GET", "/api/status", timeout=5.0)
                if isinstance(sbody, dict) and sbody.get("obs_running") is True:
                    saw_true_api = True
                    break
                time.sleep(0.5)

            # Herlaad /configure pagina in browser zodat refreshStatus de OBS-status ophaalt:
            page.goto(base + "/configure", wait_until="domcontentloaded", timeout=60000)
            badge_ok = False
            try:
                page.get_by_text("OBS draait — sluit OBS voor Apply", exact=False).first.wait_for(state="visible", timeout=60000)
                badge_ok = True
            except Exception:
                badge_ok = False

            apply_blocked = page.get_by_test_id("apply-submit-button")
            apply_blocked.wait_for(state="visible", timeout=30000)
            btn_txt = (apply_blocked.inner_text() or "").strip()
            btn_disabled = apply_blocked.is_visible() and apply_blocked.is_disabled() and "Sluit OBS eerst af" in btn_txt
            sha_before_btn_click = dir_sha256_map(obs_dir)
            apply_blocked.evaluate("(el) => el.click()")
            time.sleep(0.5)
            btn_click_no_effect = dir_sha256_map(obs_dir) == sha_before_btn_click
            page.screenshot(path=str(shots_dir / "06_obs_draait_geblokkeerd_in_browser.png"), full_page=True)
            record(cat, "Zolang dummy obs64.exe draait toont de .exe UI badge 'OBS draait — sluit OBS voor Apply' en is de hoofd-Apply-knop disabled ('Sluit OBS eerst af om toe te passen') zonder effect bij klik",
                   saw_true_api and badge_ok and btn_disabled and btn_click_no_effect,
                   f"api_obs_running={saw_true_api}, badge={badge_ok}, hoofdknop_disabled={btn_disabled}, knoptekst={btn_txt!r}, klik_zonder_effect={btn_click_no_effect}")

            close_own_process(dummy_proc, "Playwright dummy obs64.exe")
            dummy_proc = None
            try:
                dummy_path.unlink(missing_ok=True)
            except Exception:
                pass

            # Controleer eindstatus opnieuw via browser status API
            st_fin, st_bfin, _ = http_call(base, "GET", "/api/status")
            record(cat, "Na sluiten van dummy obs64.exe ziet de .exe weer obs_running=False",
                   st_fin == 200 and st_bfin.get("obs_running") is False, st_bfin)

            browser.close()

    except Exception as e:
        tb = traceback.format_exc()
        record(cat, "Playwright E2E flow doorliep zonder uitzondering", False, f"{e}\n{tb[-2000:]}")
    finally:
        if dummy_proc is not None:
            close_own_process(dummy_proc, "Playwright dummy opruiming in finally")

    record(cat, "Browser JavaScript runtime had 0 ongehandelde pageerror-exceptions tijdens de hele gebruikersflow",
           len(page_errors) == 0, {"page_errors_count": len(page_errors), "samples": page_errors[:5]})


def write_reports(out_dir: Path) -> None:
    passed_count = sum(1 for r in RESULTS if r["passed"])
    failed_items = [r for r in RESULTS if not r["passed"]]
    summary_doc = {
        "environment": {
            "os": "Windows (GitHub Actions windows-latest runner)",
            "platform_string": INFO.get("host_platform"),
            "test_script_python": INFO.get("host_python"),
        },
        "timing": {
            "started_utc": INFO.get("script_started_utc"),
            "finished_utc": INFO.get("script_finished_utc"),
            "duration_seconds": INFO.get("total_test_script_seconds"),
        },
        "executable": {
            "sha256": INFO.get("exe_sha256"),
            "size_bytes": INFO.get("exe_size_bytes"),
            "is_pe_x64": bool(INFO.get("exe_is_mz") and INFO.get("exe_is_pe") and INFO.get("exe_is_amd64")),
        },
        "overall": {
            "group_checks_total": len(RESULTS),
            "group_checks_passed": passed_count,
            "group_checks_failed": len(failed_items),
            "all_passed": len(failed_items) == 0,
        },
        "real_scan_on_runner": INFO.get("real_scan_summary"),
        "loops_against_live_exe": LOOP_STATS,
        "checks": RESULTS,
    }
    (out_dir / "windows_exe_test_results.json").write_text(json.dumps(summary_doc, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        "TESTVERSLAG — OBS4KOptimizer.exe (live getest op Windows)",
        "=" * 78,
        f"Datum/tijd (UTC): {INFO.get('script_started_utc')} t/m {INFO.get('script_finished_utc')}",
        f"Omgeving: {INFO.get('host_platform')} (Python van testrunner: {INFO.get('host_python')})",
        f"Executable SHA256: {INFO.get('exe_sha256')}",
        f"Executable grootte: {INFO.get('exe_size_bytes')} bytes ({round((INFO.get('exe_size_bytes') or 0)/(1024*1024), 2)} MB)",
        f"Echte Windows PE x86-64: {bool(INFO.get('exe_is_mz') and INFO.get('exe_is_pe') and INFO.get('exe_is_amd64'))}",
        f"Groepschecks: {passed_count}/{len(RESULTS)} geslaagd ({len(failed_items)} gefaald)",
        "",
        "LOOPS UITGEVOERD TEGEN DE LIVE .EXE:",
    ]
    for k, v in LOOP_STATS.items():
        lines.append(f"  - {k}: {json.dumps(v, ensure_ascii=False)}")
    lines.append("")
    lines.append("RESULTATEN PER TESTGROEP:")
    for r in RESULTS:
        mark = "OK  " if r["passed"] else "FAIL"
        lines.append(f"  [{mark}] ({r['category']}) {r['name']}")
        lines.append(f"         Details: {r['details']}")
    (out_dir / "windows_exe_test_report.txt").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
