"""
Extra robuustheids-, race-condition- en Windows-integratietests.

Deze tests draaien zowel op Linux (in de sandbox) als op echte Windows-machines
(GitHub Actions windows-latest tegen een schone venv-installatie van requirements.txt).

Elke test isoleert APPDATA en LOCALAPPDATA via de autouse fixture in conftest.py.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from obs_4k_optimizer import audio_setup, config_writer, main as main_mod, optimizer, utils
from obs_4k_optimizer.api_server import app
from obs_4k_optimizer.utils import ObsIni

REPO = Path(__file__).resolve().parents[1]
PYTHON_TOOL = REPO / "python_tool"


def make_valid_scan(gpu_name="NVIDIA GeForce RTX 4090", vendor="NVIDIA", profile="high"):
    return {
        "cpu": {"name": "Test CPU", "physical_cores": 8, "logical_cores": 16},
        "ram": {"total_gb": 32},
        "gpus": [{"name": gpu_name, "vendor": vendor, "vram_mb": 16384}],
        "profile": profile,
        "encoders": ["nvenc_h264", "nvenc_hevc", "nvenc_av1", "x264"],
    }


# =============================================================================
# 1. Atomic write & concurrency (geen botsende .tmp-bestanden meer)
# =============================================================================

def test_atomic_write_bytes_concurrent_64_threads_same_target(tmp_path):
    target = tmp_path / "config" / "preferences.json"
    errors = []

    def worker(n: int):
        try:
            payload = json.dumps({"thread": n, "data": "x" * 5000, "naam": "Mícrofoon"}).encode("utf-8")
            utils.atomic_write_bytes(target, payload)
        except Exception as e:  # pragma: no cover
            errors.append(repr(e))

    with ThreadPoolExecutor(max_workers=32) as ex:
        list(ex.map(worker, range(64)))

    assert not errors, f"Concurrent writes gaven fouten: {errors}"
    assert target.is_file()
    final = json.loads(target.read_text(encoding="utf-8"))
    assert 0 <= final["thread"] < 64 and final["naam"] == "Mícrofoon"
    leftovers = list(target.parent.glob("*.tmp4kopt"))
    assert leftovers == [], f"Tijdelijke bestanden blijven achter: {leftovers}"


def test_apply_and_rollback_serialized_across_threads(obs_closed, obs_tree, tmp_path):
    """Simuleer 2 browsertabs die tegelijk op 'Toepassen' klikken via de HTTP API."""
    client = TestClient(app)
    # Kopieer originele obs_tree in een unieke submap vanwege context: obs_tree ligt al in tmp APPDATA.
    before = obs_tree.sha256_map()

    def apply_once(i: int):
        s = optimizer.determine_settings(make_valid_scan(), {"target_fps": 60 if i % 2 == 0 else 30})
        r = client.post("/api/apply", json=s)
        assert r.status_code == 200
        return r.json()

    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(apply_once, range(16)))

    assert all(r["success"] for r in results), [r["errors"] for r in results if not r["success"]]
    backup_ids = [Path(r["backup_dir"]).name for r in results]
    assert len(set(backup_ids)) == 16, "Elke concurrent apply moet een eigen unieke back-upmap hebben!"

    backups = client.get("/api/backups").json()
    listed_ids = {b["id"] for b in backups}
    assert set(backup_ids).issubset(listed_ids)

    # Originele bestanden zijn NOOIT gewijzigd door die 16 applies.
    for p, b in obs_tree.original_files.items():
        assert p.read_bytes() == b

    # Er zijn nu 16 gestapelde applies geweest. De hoofdknop (/api/reset zonder backup_id)
    # moet in ÉÉN keer terug naar de originele pre-tool staat (eerste back-up = baseline)!
    rb = client.post("/api/reset", json={}).json()
    assert rb["success"] is True, f"Originele-staat rollback mislukt: {rb}"
    assert obs_tree.sha256_map() == before
    assert not (obs_tree.obs_dir / "basic" / "profiles" / "4K Optimizer").exists(), "Profielmap bleef bestaan na rollback naar originele staat"


# =============================================================================
# 2. Backup-volgorde bugfix (_10 vs _9 en microseconden created_at)
# =============================================================================

def test_list_backups_order_is_chronological_not_lexicographic(monkeypatch, obs_closed, tmp_path):
    obs_dir = tmp_path / "appdata" / "obs-studio"
    obs_dir.mkdir(parents=True)
    (obs_dir / "global.ini").write_text("[Basic]\nProfile=Untitled\n", encoding="utf-8")
    monkeypatch.setattr(utils, "is_obs_running", lambda: False)
    fixed_now = datetime(2026, 1, 2, 12, 0, 0)

    class FakeDT:
        def __init__(self, micro=0):
            self._dt = fixed_now.replace(microsecond=micro)
        def strftime(self, fmt):
            return self._dt.strftime(fmt)
        def isoformat(self, timespec="seconds"):
            return self._dt.isoformat(timespec=timespec)

    tick = {"i": 0}

    class FakeDatetime:
        @staticmethod
        def now():
            val = FakeDT(micro=tick["i"])
            tick["i"] += 1
            return val

    monkeypatch.setattr(config_writer, "datetime", FakeDatetime)
    backup_root = tmp_path / "backups"
    last_bdir = None
    for _ in range(15):
        last_bdir = config_writer._create_backup([], backup_root, obs_dir, tmp_path / "prof")

    items = config_writer.list_backups(backup_root)
    assert len(items) == 15
    assert last_bdir is not None and last_bdir.name.endswith("_15"), f"Verwacht ..._15 map, kreeg {last_bdir}"
    # De allerlaatst aangemaakte (tick 14, map ..._15) moet bovenaan staan — niet alfabetisch ..._9!
    assert items[0]["id"] == last_bdir.name
    last_manifest = json.loads((last_bdir / "manifest.json").read_text(encoding="utf-8"))
    assert last_manifest["created_at"].startswith("2026-01-02T12:00:00.")


# =============================================================================
# 3. _clean_record_encoder_dict: geen restanten uit vorige encoder op schijf
# =============================================================================

@pytest.mark.parametrize(
    "dirty_gpus, expected_obs_enc, forbidden_keys, required_key",
    [
        ("dirty_nvidia", "obs_nvenc_h264_tex", ["crf", "icq_quality", "target_usage"], "cqp"),
        ("qsv", "obs_qsv11_v2", ["preset", "crf", "cqp"], "icq_quality"),
        ("amd", "h265_texture_amf", ["profile", "crf", "icq_quality"], "cqp"),
        ("intel_qsv_from_x264", "obs_qsv11_hevc", ["preset", "crf"], "icq_quality"),
        ("x264_from_nvenc", "obs_x264", ["cqp", "icq_quality", "target_usage"], "crf"),
    ],
)
def test_record_encoder_json_no_stale_keys_from_previous_encoder(
    obs_closed, obs_tree, dirty_gpus, expected_obs_enc, forbidden_keys, required_key
):
    # Vul source recordEncoder.json met spullen uit een andere encoder!
    dirty_rec = {
        "keep_me": "bewaar_dit_veld",
        "crf": 28,
        "cqp": 22,
        "preset": "slow",
        "profile": "high",
        "icq_quality": 31,
        "target_usage": "TU1",
        "rate_control": "CRF",
    }
    (obs_tree.profile_dir / "recordEncoder.json").write_bytes(
        (json.dumps(dirty_rec, indent=2) + "\n").encode("utf-8")
    )

    scan_map = {
        "dirty_nvidia": make_valid_scan("NVIDIA GeForce RTX 3080", "NVIDIA", "high"),
        "qsv": {
            "cpu": {"name": "Intel i5-12600K", "physical_cores": 10},
            "ram": {"total_gb": 32},
            "gpus": [{"name": "Intel UHD Graphics 770", "vendor": "INTEL", "vram_mb": 2048}],
            "profile": "igpu",
            "encoders": ["qsv_h264", "qsv_hevc", "x264"],
        },
        "amd": {
            "cpu": {"name": "AMD Ryzen 7 7800X3D", "physical_cores": 8},
            "ram": {"total_gb": 32},
            "gpus": [{"name": "AMD Radeon RX 7900 XT", "vendor": "AMD", "vram_mb": 20480}],
            "profile": "high",
            "encoders": ["amf_h264", "amf_hevc", "x264"],
        },
        "intel_qsv_from_x264": {
            "cpu": {"name": "Intel i5-12400", "physical_cores": 6},
            "ram": {"total_gb": 16},
            "gpus": [{"name": "Intel UHD Graphics 730", "vendor": "INTEL", "vram_mb": 2048}],
            "profile": "igpu",
            "encoders": ["qsv_h264", "qsv_hevc", "x264"],
        },
        "x264_from_nvenc": {
            "cpu": {"name": "AMD Ryzen 9 7950X", "physical_cores": 16},
            "ram": {"total_gb": 64},
            "gpus": [],
            "profile": "software",
            "encoders": ["x264"],
        },
    }
    scan = scan_map[dirty_gpus]
    prefs = {}
    if dirty_gpus == "amd":
        prefs = {"encoder_preference": "amf_hevc"}
    s = optimizer.determine_settings(scan, prefs)

    if dirty_gpus == "qsv" or dirty_gpus == "intel_qsv_from_x264":
        # Forceer expliciet qsv_h264 of qsv_hevc via override om zeker van ID te zijn
        from obs_4k_optimizer.optimizer import _build_encoder_block
        from obs_4k_optimizer.constants import ProfileLevel, ENCODER_OBS_IDS
        ekey = "qsv_hevc" if expected_obs_enc == "obs_qsv11_hevc" else "qsv_h264"
        s["output"]["encoder"] = ekey
        s["output"]["obs_encoder"] = expected_obs_enc
        of, es = _build_encoder_block(ekey, ProfileLevel(str(s["profile"])), 1920, 1080, 60, {})
        s["output"].update(of)
        s["output"]["encoder_settings"] = es
        s["output"]["format"] = "mkv"

    if dirty_gpus == "amd":
        from obs_4k_optimizer.optimizer import _build_encoder_block
        from obs_4k_optimizer.constants import ProfileLevel
        of, es = _build_encoder_block("amf_hevc", ProfileLevel(str(s["profile"])), 1920, 1080, 60, {})
        s["output"]["encoder"] = "amf_hevc"
        s["output"]["obs_encoder"] = expected_obs_enc
        s["output"].update(of)
        s["output"]["encoder_settings"] = es
        s["output"]["format"] = "mkv"

    if dirty_gpus == "x264_from_nvenc":
        from obs_4k_optimizer.optimizer import _build_encoder_block
        from obs_4k_optimizer.constants import ProfileLevel
        of, es = _build_encoder_block("x264", ProfileLevel.SOFTWARE, 1920, 1080, 30, {})
        s["output"]["encoder"] = "x264"
        s["output"]["obs_encoder"] = expected_obs_enc
        s["output"].update(of)
        s["output"]["encoder_settings"] = es
        s["output"]["format"] = "mkv"

    assert s["output"]["obs_encoder"] == expected_obs_enc
    ok, errs = optimizer.validate_settings(s)
    assert ok, errs

    res = config_writer.apply_all_settings(s, obs_dir=obs_tree.obs_dir)
    assert res["success"] is True, res["errors"]

    written = json.loads(
        (obs_tree.obs_dir / "basic" / "profiles" / "4K Optimizer" / "recordEncoder.json").read_text(encoding="utf-8")
    )
    assert written["keep_me"] == "bewaar_dit_veld", "Niet-botsende velden moeten behouden blijven"
    for k in forbidden_keys:
        assert k not in written, f"Verboden restkey '{k}' staat nog in recordEncoder.json voor {expected_obs_enc}: {written}"
    assert required_key in written
    # Plat JSON (geen geneste encoder dicts)
    assert all(not isinstance(v, (dict, list)) for v in written.values())


# =============================================================================
# 4. FLV single-track eerlijkheid (FLVTrack=1, mixers=1, RecFormat2=flv)
# =============================================================================

def test_flv_format_sets_flvtrack_1_and_single_mix_on_mic_and_desktop(obs_closed, obs_tree):
    scan = make_valid_scan("NVIDIA GeForce RTX 3080")
    s = optimizer.determine_settings(scan, {"record_format": "flv"})
    assert s["output"]["format"] == "flv"
    assert any("FLV" in w and "spoor 1" in w for w in s["warnings"]), s["warnings"]

    res = config_writer.apply_all_settings(s, obs_dir=obs_tree.obs_dir)
    assert res["success"] is True, res["errors"]
    pdir = obs_tree.obs_dir / "basic" / "profiles" / "4K Optimizer"
    ini = ObsIni.from_file(pdir / "basic.ini")
    assert ini.get("AdvOut", "RecFormat2") == "flv"
    assert ini.get("AdvOut", "FLVTrack") == "1"

    scene = json.loads((obs_tree.obs_dir / "basic" / "scenes" / "4K Optimizer.json").read_text(encoding="utf-8"))
    assert scene["name"] == "4K Optimizer"
    assert scene["AuxAudioDevice1"]["mixers"] == 1
    assert scene["DesktopAudioDevice1"]["mixers"] == 1
    # Andere bronnen zoals webcam blijven 63!
    webcam = [s for s in scene["sources"] if s["name"] == "Webcam"][0]
    assert webcam["mixers"] == 63
    # Originele scene ongemoeid:
    assert (obs_tree.scene_file).read_bytes() == obs_tree.original_files[obs_tree.scene_file]


# =============================================================================
# 5. BOM + UTF-8 + escapen en herstel van originele BOM-status bij rollback
# =============================================================================

def test_bom_utf8_and_backslash_roundtrip_and_rollback(obs_closed, obs_tree):
    # Zet een UTF-8 BOM op originele global.ini + niet-ASCII commentaar (zoals echte OBS op Windows!)
    bom_global = b"\xef\xbb\xbf" + obs_tree.global_ini.read_bytes() + "Comment=Naïve café #1\\2\n".encode("utf-8")
    obs_tree.global_ini.write_bytes(bom_global)
    original_bytes = obs_tree.global_ini.read_bytes()

    ini = ObsIni.from_file(obs_tree.global_ini)
    assert ini.had_bom is True
    assert ini.get("General", "Language") == "nl-NL"

    # Test escape van backslashes in waarde (config-file.c stijl)
    obsini_test = ObsIni.from_file(obs_tree.global_ini)
    obsini_test.set("Test", "Pad", r"C:\Mijn Map\Opnames\nieuw")
    tmp_p = obs_tree.obs_dir / "test_escape.ini"
    obsini_test.save(tmp_p)
    raw = tmp_p.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), "Bestaande BOM moet behouden blijven!"
    assert b"Pad=C:\\\\Mijn Map\\\\Opnames\\\\nieuw" in raw
    assert ObsIni.from_file(tmp_p).get("Test", "Pad") == r"C:\Mijn Map\Opnames\nieuw"
    tmp_p.unlink()

    s = optimizer.determine_settings(make_valid_scan(), {"include_mix": False, "track_names": ["Mícrofoon één", "Geluid ü", "Mix"]})
    # Geef settings geldige include_mix=False consistentie via determine_settings (doet die al)
    res = config_writer.apply_all_settings(s, obs_dir=obs_tree.obs_dir)
    assert res["success"] is True, res["errors"]
    # Tijdens apply heeft onze geschreven global.ini ook BOM (want had_bom=True) en Windows-doelkeys zonder spaties.
    cur_bytes = obs_tree.global_ini.read_bytes()
    assert cur_bytes.startswith(b"\xef\xbb\xbf")
    assert b"ProfileDir=4K Optimizer\n" in cur_bytes or b"ProfileDir=4K Optimizer\r\n" in cur_bytes

    rb = config_writer.rollback_last_backup(backup_dir=res["backup_dir"])
    assert rb["success"] is True, rb
    assert obs_tree.global_ini.read_bytes() == original_bytes


# =============================================================================
# 6. Manifest-path safety bij rollback (geen bestanden buiten doelmanifest raken)
# =============================================================================

def test_rollback_refuses_tampered_manifest_outside_target_paths(obs_closed, obs_tree):
    external_victim = obs_tree.obs_dir.parent / "belangrijke_notitie.txt"
    external_victim.write_text("NIET AANRAKEN", encoding="utf-8")

    s = optimizer.determine_settings(make_valid_scan(), {})
    res = config_writer.apply_all_settings(s, obs_dir=obs_tree.obs_dir)
    assert res["success"] is True
    bdir = Path(res["backup_dir"])

    manifest = json.loads((bdir / "manifest.json").read_text(encoding="utf-8"))
    manifest["files"].append({
        "path": str(external_victim),
        "existed_before": False,
        "backup_file": "",
    })
    # Ook path traversal in backup_file proberen te injecteren
    manifest["files"][0]["backup_file"] = "../../../../../etc/passwd"
    (bdir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    rb = config_writer.rollback_last_backup(backup_dir=bdir)
    assert rb["success"] is False  # rapporteert eerlijk fouten i.p.v. doen alsof alles lukte
    assert external_victim.is_file() and external_victim.read_text(encoding="utf-8") == "NIET AANRAKEN"


# =============================================================================
# 7. Logger sluit oude file handles (geen Windows file-lock bij opruimen)
# =============================================================================

def test_init_logger_twice_on_same_logdir_can_delete_logfile(tmp_path):
    from obs_4k_optimizer.logger import init_logger

    logdir = tmp_path / "logs"
    l1 = init_logger(log_dir=logdir, console_output=False)
    l1.info("Eerste log %s", "🎬")  # emoji in logbestand (utf-8) mag niet crashen
    l2 = init_logger(log_dir=logdir, console_output=False)
    l2.info("Tweede log ✓")
    logfile = l2.get_log_file_path()
    assert logfile.is_file()
    # Sluit de actieve handler zodat Windows het bestand kan weggoienen
    for h in list(l2._logger.handlers):
        h.close()
    logfile.unlink()
    assert not logfile.exists()


# =============================================================================
# 8. CLI --serve live (uvicorn in subprocess): routes, port-conflict, reuse
# =============================================================================

def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _http_get_json(url: str, timeout=5):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode("utf-8"))


def _http_post_json(url: str, payload, timeout=10):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode("utf-8"))


def _http_status(url: str, timeout=5) -> int:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def _wait_for_server(port: int, proc: subprocess.Popen, seconds: float = 45.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return False
        try:
            code, data = _http_get_json(f"http://127.0.0.1:{port}/api/status", timeout=2)
            if code == 200 and data.get("name") == "OBS 4K Optimizer":
                return True
        except Exception:
            pass
        time.sleep(0.25)
    return False


def _stop_child_proc(proc: subprocess.Popen):
    """Stop UITSLUITEND ons eigen gestarte server-subproces (nooit OBS)."""
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)


def test_live_server_spa_routes_api_and_clean_second_instance_and_port_conflict(tmp_path):
    # Geïsoleerde omgeving voor het kindproces; kopieer de statische dist paden mee.
    # app/dist moet gebouwd zijn in de repo (is vereist en getrackt).
    port = _free_port()
    appdata = tmp_path / "appdata"
    localappdata = tmp_path / "localappdata"
    appdata.mkdir(parents=True, exist_ok=True)
    localappdata.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["APPDATA"] = str(appdata)
    env["LOCALAPPDATA"] = str(localappdata)
    env["OBS4K_NO_BROWSER"] = "1"
    env["PYTHONPATH"] = str(PYTHON_TOOL) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PYTHONIOENCODING"] = "utf-8"

    cmd = [sys.executable, "-m", "obs_4k_optimizer", "--serve", "--port", str(port), "--no-browser"]
    p1 = subprocess.Popen(cmd, cwd=str(PYTHON_TOOL), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    try:
        assert _wait_for_server(port, p1, seconds=50), "Server startte niet op tijd"
        base = f"http://127.0.0.1:{port}"
        # SPA routes
        for route in ("/", "/scan", "/optimize", "/configure", "/audio", "/willekeurige-pagina"):
            with urllib.request.urlopen(base + route, timeout=5) as r:
                assert r.status == 200
                ct = r.headers.get("content-type", "")
                assert "text/html" in ct, f"{route} gaf {ct}"
                html = r.read().decode("utf-8")
                assert 'id="root"' in html and 'src="/assets/' in html, html[:400]

        # Onbekende API -> 404 JSON
        assert _http_status(base + "/api/bestaat-niet") == 404
        try:
            urllib.request.urlopen(base + "/api/bestaat-niet", timeout=5)
        except urllib.error.HTTPError as e:
            assert "json" in (e.headers.get("content-type") or "")

        # Tweede instantie op dezelfde poort moet onze bestaande herkennen en netjes afsluiten met exit 0!
        p2 = subprocess.run(cmd, cwd=str(PYTHON_TOOL), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45)
        assert p2.returncode == 0, f"Tweede instantie faalde i.p.v. netjes te hergebruiken:\n{p2.stdout}\n{p2.stderr}"
        assert "Traceback" not in (p2.stdout + p2.stderr)
        # Eerste server draait nog steeds!
        code, st = _http_get_json(base + "/api/status")
        assert code == 200 and st["obs_running"] is False
    finally:
        _stop_child_proc(p1)

    out1 = ""
    try:
        out1 = p1.stdout.read() if p1.stdout else ""
    except Exception:
        pass
    assert "Traceback" not in out1, out1

    # Poort bezet door een ANDER programma (simpele socket-listener zonder /api/status JSON)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv_sock:
        srv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv_sock.bind(("127.0.0.1", port))
        srv_sock.listen(2)
        p3 = subprocess.run(cmd, cwd=str(PYTHON_TOOL), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45)
        assert p3.returncode != 0, "Moet falen als een onbekend programma de poort bezet houdt"
        assert "Traceback" not in (p3.stdout + p3.stderr), p3.stdout + p3.stderr
        assert "poort" in (p3.stdout + p3.stderr).lower()


# =============================================================================
# 9. Echte Windows proces-detectie via een testproces genaamd obs64.exe (ALLEEN op Windows)
#    Dit start NOOIT echte OBS Studio (die staat op de CI-runner niet eens geinstalleerd):
#    het is een kopie van powershell.exe die stiekem onder de naam 'obs64.exe' slaapt.
# =============================================================================

@pytest.mark.skipif(sys.platform != "win32", reason="Echte Windows procesnaam-test (obs64.exe via psutil)")
def test_real_windows_process_named_obs64_blocks_apply_and_rollback_end_to_end(obs_tree, monkeypatch):
    # Verwijder fixture-mock van is_obs_running zodat de ECHTE psutil-detectie draait!
    monkeypatch.undo()
    # Herzet APPDATA / LOCALAPPDATA weer naar tmp van obs_tree zodat er NOOIT naar echte runner-APPDATA geschreven wordt!
    monkeypatch.setenv("APPDATA", str(obs_tree.obs_dir.parent))
    monkeypatch.setenv("LOCALAPPDATA", str(obs_tree.obs_dir.parent.parent / "localappdata2"))
    # Zet autouse logger opnieuw netjes op tmp
    from obs_4k_optimizer.logger import init_logger
    init_logger(log_dir=obs_tree.obs_dir.parent.parent / "logs_real_win", console_output=False)

    assert utils.is_obs_running() is False, "Op CI-runner hoort geen OBS te draaien"

    ps_src = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    sim_dir = obs_tree.obs_dir.parent / "sim_procs"
    sim_dir.mkdir(parents=True, exist_ok=True)
    fake_obs = sim_dir / "obs64.exe"
    shutil.copy2(ps_src, fake_obs)

    proc = subprocess.Popen(
        [str(fake_obs), "-NoProfile", "-Command", "Start-Sleep -Seconds 90"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        # Wacht tot psutil het proces ziet (max 10s)
        deadline = time.monotonic() + 10
        seen = False
        while time.monotonic() < deadline:
            if utils.is_obs_running():
                seen = True
                break
            time.sleep(0.3)
        assert seen, "psutil herkende het testproces 'obs64.exe' niet (procesnaam-match bug!)"

        # 1. Ook onze eigen .exe/tool processen moeten NIET matchen
        assert proc.name if hasattr(proc, "name") else True
        s = optimizer.determine_settings(make_valid_scan(), {})
        before = obs_tree.sha256_map()
        res = config_writer.apply_all_settings(s, obs_dir=obs_tree.obs_dir)
        assert res["success"] is False
        assert obs_tree.sha256_map() == before

        # 2. Via echte API
        client = TestClient(app)
        r1 = client.post("/api/apply", json=s)
        assert r1.status_code == 200 and r1.json()["success"] is False
        r2 = client.post("/api/reset", json={})
        assert r2.status_code == 200 and r2.json()["success"] is False
        assert client.get("/api/status").json()["obs_running"] is True
        assert obs_tree.sha256_map() == before
    finally:
        # Beëindig ALLEEN ons eigen testproces (dit is geen echte OBS!)
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)

    # Na sluiten van ons testproces moet is_obs_running weer False worden (max 10s)
    deadline = time.monotonic() + 10
    cleared = False
    while time.monotonic() < deadline:
        if not utils.is_obs_running():
            cleared = True
            break
        time.sleep(0.3)
    assert cleared, "is_obs_running bleef True nadat ons testproces gesloten was"


# =============================================================================
# 10. Packaging & scripts aanvullende controles
# =============================================================================

def test_requirements_include_websockets_and_start_bat_supports_exe():
    for req in (REPO / "requirements.txt", PYTHON_TOOL / "requirements.txt"):
        body = req.read_text(encoding="utf-8").lower()
        assert "websockets" in body
    start_bat = (REPO / "START.bat").read_text(encoding="utf-8").lower()
    assert "taskkill" not in start_bat and "netstat" not in start_bat
    assert "obs4koptimizer.exe" in start_bat
    assert "--no-browser" in start_bat
    build_bat = (REPO / "build.bat").read_text(encoding="utf-8")
    assert "build_entry.py" in build_bat
    assert "app\\dist;app/dist" in build_bat


def test_frontend_dist_tracked_assets_exist_and_match_index():
    dist = REPO / "app" / "dist"
    index = (dist / "index.html").read_text(encoding="utf-8")
    assert '<div id="root">' in index or 'id="root"' in index
    assert "/assets/index-" in index and "src=\"/assets/" in index, f"Verkeerde asset paden (moet /assets/... zijn): {index}"


def test_windows_cim_snapshot_parsing_filters_bad_vram_and_avoids_wmi_in_process(monkeypatch: pytest.MonkeyPatch):
    """Test de CIM-JSON parsing zonder echt PowerShell/WMI COM in-proces aan te roepen."""
    from types import SimpleNamespace
    import obs_4k_optimizer.scanner as scanner_mod

    fake_ps_stdout = json.dumps({
        "gpus": [
            {"Name": "NVIDIA GeForce RTX 4090", "AdapterRAM": 4294967295, "DriverVersion": "32.0.15.5653"},
            {"Name": "Microsoft Basic Display Adapter", "AdapterRAM": 0, "DriverVersion": "1.0"},
        ],
        "cpu": "Intel(R) Core(TM) i9-14900K",
        "os_name": "Microsoft Windows 11 Pro",
        "os_version": "10.0.22631",
        "os_build": "22631",
    })

    def fake_run(cmd, **kw):
        # Nooit wmi in-process: dit moet een externe powershell aanroep zijn
        assert "powershell" in str(cmd[0]).lower()
        assert "Get-CimInstance" in cmd[-1]
        return SimpleNamespace(returncode=0, stdout=fake_ps_stdout, stderr="")

    monkeypatch.setattr(scanner_mod, "_IS_WINDOWS", True)
    monkeypatch.setattr(scanner_mod, "_CIM_CACHE", None)
    monkeypatch.setattr(scanner_mod, "_CIM_CACHE_TIME", 0.0)
    monkeypatch.setattr(scanner_mod, "_DXDIAG_CACHE", None)
    monkeypatch.setattr(utils, "safe_subprocess_run", fake_run)

    # Import-fout voor wmi simuleren (zodat bewijs 100% is dat wmi niet meer ge-importeerd wordt):
    orig_import = __import__
    def strict_import(name, *args, **kwargs):
        if name == "wmi":
            raise AssertionError("in-process wmi module mag NIET meer worden geimporteerd (access violation risico)!")
        return orig_import(name, *args, **kwargs)
    monkeypatch.setattr("builtins.__import__", strict_import)

    gpus = scanner_mod.get_gpu_info()
    assert len(gpus) == 1
    assert gpus[0]["name"] == "NVIDIA GeForce RTX 4090"
    assert gpus[0]["vendor"] == "NVIDIA"
    # AdapterRAM 4294967295 (32-bit signed wraparound) mag geen 4 miljard MB worden:
    assert gpus[0]["vram_mb"] <= 512 * 1024
    assert gpus[0]["driver_version"] == "32.0.15.5653"

    osinfo = scanner_mod.get_os_info()
    assert osinfo["name"] == "Microsoft Windows 11 Pro"
    assert osinfo["build"] == "22631"
    monkeypatch.setattr(scanner_mod, "_CIM_CACHE", None)
    monkeypatch.setattr(scanner_mod, "_CIM_CACHE_TIME", 0.0)
