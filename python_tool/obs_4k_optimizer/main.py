"""
Hoofdprogramma (CLI en interactieve modus) voor OBS 4K Optimizer.

Alle modi gebruiken dezelfde gedeelde functies als het webdashboard (`api_server.py`):
- `scanner.full_system_scan()` voor de systeemscan
- `optimizer.determine_settings()` voor het berekenen van de instellingen
- `config_writer.apply_all_settings()` voor het schrijven naar OBS (weigert hard als OBS draait)
- `config_writer.rollback_last_backup()` / `list_backups()` voor terugzetten
- `audio_setup` voor audio-spoorvoorkeuren en de handleiding

Deze tool sluit OBS NOOIT zelf af en herstart OBS NOOIT.
"""

import argparse
import json
import logging
import os
import sys
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from . import audio_setup, config_writer, optimizer, scanner, utils
from .constants import APP_NAME, APP_VERSION, TARGET_PROFILE_NAME, TARGET_SCENE_COLLECTION_NAME, Colors
from .logger import get_logger, init_logger
from .utils import (
    print_colored,
    print_error,
    print_header,
    print_info,
    print_success,
    print_warning,
    prompt_choice,
    prompt_yes_no,
)


def print_welcome() -> None:
    print()
    print_colored("=" * 66, Colors.HEADER, bold=True)
    print_colored(f"  {APP_NAME} v{APP_VERSION}".center(66), Colors.HEADER, bold=True)
    print_colored("  Automatische 4K-opname profielen voor OBS Studio".center(66), Colors.INFO)
    print_colored("=" * 66, Colors.HEADER, bold=True)
    print()


def print_obs_status_banner() -> None:
    if utils.is_obs_running():
        print_warning(
            "OBS Studio DRAAIT OP DIT MOMENT. Configuraties toepassen en back-ups terugzetten "
            "zijn dan geblokkeerd. Sluit OBS volledig af (OBS zelf sluiten kan je alleen via OBS zelf). "
            "Deze tool sluit OBS nooit automatisch af."
        )
    else:
        print_success("OBS Studio is niet actief (bestanden kunnen veilig aangepast worden).")


def step_scan_system(json_output: bool = False) -> Dict[str, Any]:
    """Deel met API/CLI: voert een volledige systeemscan uit."""
    if not json_output:
        print_header("STAP 1: Systeem scannen")
    result = scanner.full_system_scan()

    if json_output:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return result

    cpu = result.get("cpu", {})
    ram = result.get("ram", {})
    gpus = result.get("gpus", [])
    os_info = result.get("os", {})

    print(f"  Besturingssysteem : {os_info.get('name', '?')} ({os_info.get('version', '?')})")
    print(f"  Processor (CPU)   : {cpu.get('name', 'Onbekend')}")
    print(f"  Cores / threads   : {cpu.get('physical_cores', '?')} / {cpu.get('logical_cores', '?')}")
    print(f"  Werkgeheugen (RAM): {ram.get('total_gb', 0)} GB (beschikbaar: {ram.get('available_gb', 0)} GB)")
    if gpus:
        print("  Grafische kaart(en):")
        for g in gpus:
            vram = g.get("vram_mb", 0)
            vram_txt = f"{round(vram / 1024, 1)} GB VRAM" if vram else "VRAM onbekend"
            print(f"    - {g.get('name')} [{g.get('vendor')}, {vram_txt}]")
    else:
        print("  Grafische kaart(en): Geen gedetecteerd (valt terug op CPU x264 encoder)")
    print(f"  Beschikbare encoders: {', '.join(result.get('encoders', []))}")
    obs_inst = result.get("obs_installation")
    print(f"  OBS installatie   : {obs_inst if obs_inst else 'Niet gevonden in standaardlocaties'}")
    print(f"  OBS config-map    : {result.get('obs_config_dir')} ({'gevonden' if result.get('obs_config_found') else 'nog niet aangemaakt'})")
    profs = result.get("obs_profiles") or []
    scns = result.get("obs_scenes") or []
    if profs:
        print(f"  Bestaande profielen: {', '.join(profs)}")
    if scns:
        print(f"  Scene-collecties  : {', '.join(scns)}")
    print(f"  Aanbevolen niveau : {result.get('profile')}")
    print_obs_status_banner()
    for w in result.get("warnings", []):
        print_warning(w)
    print()
    return result


def step_optimize(
    scan_result: Dict[str, Any],
    preferences: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Deel met API/CLI: berekent de geoptimaliseerde OBS-instellingen."""
    print_header("STAP 2: Optimalisatie berekenen")
    settings = optimizer.determine_settings(scan_result, preferences or {})
    print(optimizer.generate_settings_summary(settings))
    return settings


def step_apply_config(settings: Dict[str, Any], assume_yes: bool = False) -> bool:
    """
    Deel met API: schrijft het aparte profiel '4K Optimizer' en scene-collectiekopie.
    Harde blokkade zolang OBS draait — GEEN optie om toch door te gaan!
    """
    print_header("STAP 3: Configuratie toepassen")

    if utils.is_obs_running():
        print_error(config_writer.OBS_RUNNING_MESSAGE)
        return False

    print_info(
        f"Deze tool maakt/gebruikt het aparte profiel '{TARGET_PROFILE_NAME}' en de kopie-scene-collectie "
        f"'{TARGET_SCENE_COLLECTION_NAME}'. Je originele profielen en scene-collecties blijven ongemoeid."
    )
    print_info(
        "Omdat OBS nu gesloten is, worden de instellingen veilig in de OBS-bestanden gezet en een manifest-back-up "
        f"opgeslagen in {utils.get_backups_root()}."
    )

    if not assume_yes:
        try:
            proceed = prompt_yes_no("Wil je deze configuratie nu toepassen?")
        except Exception:
            proceed = False
        if not proceed:
            print_warning("Toepassen geannuleerd door gebruiker.")
            return False

    result = config_writer.apply_all_settings(settings)
    for step in result.get("steps", []):
        mark = "[+]" if step.get("success") else "[X]"
        print(f"  {mark} {step.get('name')}: {step.get('message')}")

    if result.get("warnings"):
        for w in result["warnings"]:
            print_warning(w)

    if not result.get("success"):
        print_error("Configuratie toepassen is NIET gelukt:")
        for err in result.get("errors", []):
            print_error(f"  - {err}")
        return False

    print_success("Configuratie succesvol toegepast!")
    print_info(
        "Start OBS Studio nu handmatig op. Het profiel '4K Optimizer' en de scene-collectie "
        "'4K Optimizer' staan al geselecteerd. Test altijd eerst met een korte opname."
    )
    return True


def step_rollback(backup_id: Optional[str] = None) -> bool:
    """Zet een back-up terug via de gedeelde rollback-functie."""
    print_header("Back-up terugzetten")

    backups = config_writer.list_backups()
    if not backups:
        print_warning(
            f"Er zijn nog geen back-ups gevonden in {utils.get_backups_root()}. "
            "Je hoeft niets terug te zetten; je originele profielen zijn ongewijzigd."
        )
        # Als er niets om terug te zetten valt en er draait geen OBS, geef dan duidelijke info.
        # Maar blijf harde OBS-blokkade honoreren:
        if utils.is_obs_running():
            print_error(config_writer.OBS_RUNNING_MESSAGE)
            return False
        return False

    print("Beschikbare back-ups (nieuwste eerst):")
    for b in backups:
        print(f"  - {b['id']}  (aangemaakt: {b['created_at']}, bestanden: {b['file_count']})")
    print()

    if backup_id is None:
        res = config_writer.rollback_last_backup()
    else:
        res = config_writer.rollback_last_backup(backup_id=backup_id)
    if res.get("success"):
        print_success(res.get("message", "Back-up hersteld."))
        print_info("OBS is niet aangepast aan andere bestanden dan het 4K Optimizer profiel en de configuratie-selectie.")
        return True
    else:
        for err in res.get("errors", []):
            print_error(err)
        return False


def step_websocket_test(password: str = "") -> Dict[str, Any]:
    """Optionele WebSocket-verbindings test (breekt nooit een workflow)."""
    print_header("Optioneel: OBS WebSocket-verbinding testen")
    from .websocket_client import test_websocket_connection

    result = test_websocket_connection(password=password)
    if result.get("success"):
        print_success(result.get("message", "Verbonden met WebSocket."))
    else:
        print_info(result.get("message", "WebSocket niet bereikbaar (dit is optioneel)."))
    return result


def step_audio_guide() -> None:
    print_header("AUDIO-Routering handleiding")
    prefs = audio_setup.load_audio_preferences()
    guide = audio_setup.generate_audio_routing_guide(
        track_names=prefs.get("track_names"),
        include_mix=bool(prefs.get("include_mix", True)),
        prefs=prefs,
    )
    print(guide)


def choose_interactive_preferences(settings: Dict[str, Any]) -> Dict[str, Any]:
    """Laat de gebruiker in de interactieve modus optioneel resolutie/FPS/encoder verfijnen."""
    prefs: Dict[str, Any] = {}
    choices = ["Zo laten (aanbevolen)", "1440p @ 30 FPS (lichter)", "1080p @ 60 FPS", "4K @ 30 FPS"]
    idx = prompt_choice(choices, "Kies opnameformaat-voorkeur")
    if idx == 1:
        prefs["target_resolution"] = "2560x1440"
        prefs["target_fps"] = 30
    elif idx == 2:
        prefs["target_resolution"] = "1920x1080"
        prefs["target_fps"] = 60
    elif idx == 3:
        prefs["target_resolution"] = "3840x2160"
        prefs["target_fps"] = 30
    elif idx < 0:
        print_warning("Ongeldige keuze; aanbevolen waarden behouden.")
    return prefs


def full_auto_mode(args: argparse.Namespace) -> int:
    print_welcome()
    scan_result = step_scan_system()
    prefs: Dict[str, Any] = {}
    if getattr(args, "profile", None):
        prefs["profile"] = args.profile
    settings = step_optimize(scan_result, prefs)
    ok = step_apply_config(settings, assume_yes=bool(getattr(args, "yes", False)))
    return 0 if ok else 1


def interactive_mode() -> int:
    print_welcome()
    scan_result: Optional[Dict[str, Any]] = None
    settings: Optional[Dict[str, Any]] = None

    while True:
        print_colored("  Menu:", Colors.HEADER, bold=True)
        options = [
            "Systeem scannen",
            "Geoptimaliseerde instellingen bekijken",
            "Instellingen aanpassen (resolutie / FPS)",
            "Configuratie toepassen (profiel '4K Optimizer' aanmaken)",
            "Back-up terugzetten (rollback)",
            "Audio-sporen & routing handleiding",
            "WebSocket-verbinding testen (optioneel)",
            "Afsluiten",
        ]
        for i, opt in enumerate(options, 1):
            print(f"  {i}. {opt}")
        try:
            raw = input(f"{Colors.ACCENT}Keuze [1-8]: {Colors.RESET}").strip()
        except (KeyboardInterrupt, EOFError):
            print()
            return 0
        try:
            choice = int(raw)
        except ValueError:
            choice = -1

        if choice == 1:
            scan_result = step_scan_system()
        elif choice == 2:
            if scan_result is None:
                scan_result = step_scan_system()
            settings = step_optimize(scan_result, {"profile": None})
        elif choice == 3:
            if scan_result is None:
                scan_result = step_scan_system()
            prefs = choose_interactive_preferences(settings or {})
            settings = step_optimize(scan_result, prefs)
        elif choice == 4:
            if settings is None:
                if scan_result is None:
                    scan_result = step_scan_system()
                settings = optimizer.determine_settings(scan_result)
            step_apply_config(settings, assume_yes=False)
        elif choice == 5:
            step_rollback()
        elif choice == 6:
            step_audio_guide()
        elif choice == 7:
            step_websocket_test()
        elif choice == 8:
            print_info("Tot ziens!")
            return 0
        else:
            print_warning("Ongeldige keuze. Kies een nummer tussen 1 en 8.")


def parse_arguments(argv: Optional[list] = None) -> argparse.Namespace:
    """Parse command-line argumenten."""
    parser = argparse.ArgumentParser(
        description=f"{APP_NAME} - Automatische 4K-opname configuratie voor OBS Studio",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Voorbeelden:
  python -m obs_4k_optimizer                    # Interactieve modus
  python -m obs_4k_optimizer --scan             # Alleen systeem scannen
  python -m obs_4k_optimizer --auto             # Scan + optimaliseren + toepassen (met vragen)
  python -m obs_4k_optimizer --auto --yes       # Volledig automatisch (weigert als OBS draait!)
  python -m obs_4k_optimizer --auto --profile high --yes
  python -m obs_4k_optimizer --reset            # Laatste back-up terugzetten (weigert als OBS draait)
  python -m obs_4k_optimizer --audio-guide      # Audio instructies tonen
  python -m obs_4k_optimizer --serve --port 8090 # Webdashboard starten op http://127.0.0.1:8090
""",
    )
    parser.add_argument("--version", "-v", action="version", version=f"%(prog)s {APP_VERSION}")
    parser.add_argument("--auto", "-a", action="store_true", help="Automatische modus (scan + optimalisatie + toepassen)")
    parser.add_argument("--scan", "-s", action="store_true", help="Alleen het systeem scannen")
    parser.add_argument("--yes", "-y", action="store_true", help="Vragen met 'ja' beantwoorden (weigert NOOIT de OBS-draait blokkade te omzeilen)")
    parser.add_argument(
        "--profile",
        "-p",
        choices=["ultra", "high", "medium", "low", "igpu", "software"],
        help="Forceer een specifiek hardware-profiel niveau",
    )
    parser.add_argument("--reset", "-r", action="store_true", help="Laatste back-up terugzetten")
    parser.add_argument("--audio-guide", action="store_true", help="Toon uitleg van het audio-sporenmodel en MKV-tips")
    parser.add_argument("--serve", action="store_true", help="Start het webdashboard / REST API server")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Bind adres voor --serve (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8090, help="Poort voor --serve (default: 8090)")
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Open het dashboard-venster of de browser niet automatisch bij --serve (ook via omgevingsvariabele OBS4K_NO_BROWSER=1)",
    )
    parser.add_argument(
        "--browser",
        action="store_true",
        help="Open het dashboard in de default browser in plaats van een los Edge-venster (bij --serve)",
    )
    parser.add_argument("--verbose", "-V", action="store_true", help="Uitgebreide debug-logging")
    parser.add_argument("--log-dir", type=Path, default=None, help="Map waar logbestanden worden weggeschreven")
    return parser.parse_args(argv)


def _probe_local_status(port: int, timeout: float = 1.5) -> Optional[Dict[str, Any]]:
    """
    Vraag http://127.0.0.1:<port>/api/status op via stdlib urllib.
    - Geeft het JSON-dict terug als een HTTP-server antwoordde (ook als het een ander programma is).
    - Geeft None als er niets luistert of de verbinding niet tot stand komt.
    """
    import urllib.error
    import urllib.request

    url = f"http://127.0.0.1:{port}/api/status"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return {"_http_error": int(e.code)}
    except Exception:
        return None

    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {"_non_json": True}
    except ValueError:
        return {"_non_json": True}


def _is_tcp_port_busy(port: int) -> bool:
    import socket

    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def _find_edge_executable() -> Optional[str]:
    """Zoek msedge.exe (alleen Windows) voor het openen van een los dashboard-venster."""
    if sys.platform != "win32":
        return None
    import shutil

    which = shutil.which("msedge") or shutil.which("msedge.exe")
    if which:
        return which
    for env_key in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(env_key)
        if not base:
            continue
        candidate = str(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
        if os.path.isfile(candidate):
            return candidate
    return None


def open_dashboard(url: str, prefer_window: bool = True) -> str:
    """Open het dashboard in een los Windows Edge-venster (`msedge --app=`), of in de default browser.

    Het Edge-venster krijgt een eigen tijdelijk profiel (`--user-data-dir`) zodat:
    - de venster-/opstart-argumenten zichtbaar blijven voor tests en processbeheer,
    - je eigen Edge-profiel en sessie niet aangeraakt worden.

    Geeft "venster" of "browser" terug zodat de aanroeper kan loggen wat er gebeurde.
    """
    if prefer_window:
        edge = _find_edge_executable()
        if edge:
            try:
                import subprocess
                import tempfile

                profile_dir = str(Path(tempfile.gettempdir()) / "obs4k_optimizer_venster")
                subprocess.Popen(
                    [
                        edge,
                        f"--app={url}",
                        f"--user-data-dir={profile_dir}",
                        "--window-size=1440,960",
                        "--no-first-run",
                        "--disable-session-crashed-bubble",
                    ],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    close_fds=True,
                    creationflags=getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200),
                )
                return "venster"
            except Exception as e:
                get_logger().debug("Edge-venster openen mislukt (%s); val terug op browser", e)

    import webbrowser

    try:
        webbrowser.open(url)
    except Exception:
        pass
    return "browser"


def run_web_server(args: argparse.Namespace) -> int:
    """Start het webdashboard met nette meldingen bij poortbezetting en optionele auto-venster."""
    if args.port < 1 or args.port > 65535:
        print_error(f"Ongeldige poortnummer: {args.port}. Kies een poort tussen 1 en 65535.")
        return 2

    env_no_browser = os.environ.get("OBS4K_NO_BROWSER", "").strip().lower() in ("1", "true", "yes")
    no_browser = bool(getattr(args, "no_browser", False)) or env_no_browser
    prefer_window = not bool(getattr(args, "browser", False))
    open_host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    url = f"http://{open_host}:{args.port}"

    # Controleer of poort al in gebruik is door een lokale server.
    if args.host in ("127.0.0.1", "localhost", "0.0.0.0", "::"):
        existing = _probe_local_status(args.port, timeout=1.5)
        if isinstance(existing, dict) and existing.get("name") == APP_NAME:
            print_info(f"Het dashboard van {APP_NAME} draait al op {url}. Venster wordt geopend indien gewenst.")
            if not no_browser:
                opened = open_dashboard(url, prefer_window=prefer_window)
                print_info(f"Dashboard geopend als {opened}: {url}")
            return 0
        if existing is not None or _is_tcp_port_busy(args.port):
            print_error(
                f"Poort {args.port} wordt al gebruikt door een ander programma. "
                f"Sluit dat programma eerst of geef een andere poort mee (bijv. --port 8091)."
            )
            return 3

    import uvicorn
    from .api_server import app

    print_welcome()
    print_info(f"Webdashboard starten op {url}")
    print_info(f"Dashboard openen (Edge-venster of browser): {url}")
    print_info("Laat dit venster open zolang je het dashboard gebruikt. Stoppen kan met Ctrl+C of dit venster sluiten.")
    print_info("Deze tool sluit OBS Studio nooit zelf af en herstart OBS nooit.")

    def _open_browser_once_ready() -> None:
        import time

        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline:
            st = _probe_local_status(args.port, timeout=0.8)
            if isinstance(st, dict) and st.get("name") == APP_NAME:
                try:
                    opened = open_dashboard(url, prefer_window=prefer_window)
                    get_logger().info("Dashboard geopend als %s: %s", opened, url)
                except Exception as e:
                    get_logger().debug("Automatisch openen van dashboard mislukt: %s", e)
                return
            time.sleep(0.4)

    if not no_browser:
        t = threading.Thread(target=_open_browser_once_ready, name="open-dashboard-window", daemon=True)
        t.start()

    try:
        uvicorn.run(app, host=args.host, port=args.port, log_level="info", use_colors=False)
        return 0
    except SystemExit as se:
        code = int(se.code) if isinstance(se.code, int) else 1
        if code != 0:
            print_error(
                f"De webserver kon niet starten op poort {args.port} (exitcode {code}). "
                "Controleer of die poort niet al door een ander programma bezet is."
            )
            return code or 1
        return 0
    except OSError as e:
        print_error(
            f"De webserver kon niet binden aan {args.host}:{args.port} ({e}). "
            "Mogelijk is poort 8090 bezet; probeer --port 8091."
        )
        return 3


def _ensure_safe_stdio() -> None:
    """Voorkom UnicodeEncodeError op Windows consoles/pipes (CP850/CP1252) bij tekens zoals → of emoji."""
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is None or not hasattr(stream, "reconfigure"):
                continue
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
            else:
                stream.reconfigure(errors="replace")
        except Exception:
            pass


def main(argv: Optional[list] = None) -> int:
    """Hoofd-entrypoint (wordt aangeroepen door `__main__.py`, `python -m ...` en `build.bat`)."""
    _ensure_safe_stdio()
    args = parse_arguments(argv)

    init_logger(
        log_dir=args.log_dir,
        log_level=logging.DEBUG if args.verbose else logging.INFO,
        console_output=bool(args.verbose),
    )
    log = get_logger()
    log.info("%s v%s gestart", APP_NAME, APP_VERSION)

    try:
        if args.serve:
            return run_web_server(args)

        if args.audio_guide:
            print_welcome()
            step_audio_guide()
            return 0

        if args.reset:
            print_welcome()
            ok = step_rollback()
            return 0 if ok else 1

        if args.scan:
            print_welcome()
            step_scan_system()
            return 0

        if args.auto:
            return full_auto_mode(args)

        return interactive_mode()

    except KeyboardInterrupt:
        print()
        print_info("Onderbroken door gebruiker.")
        return 130
    except Exception as e:
        log.exception("Onverwachte fout in main()")
        print_error(f"Er is een onverwachte fout opgetreden: {e}")
        return 1
    finally:
        log.info("%s afgesloten", APP_NAME)


if __name__ == "__main__":
    sys.exit(main())
