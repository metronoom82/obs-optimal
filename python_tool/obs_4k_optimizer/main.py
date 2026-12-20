#!/usr/bin/env python3
"""
OBS 4K Optimizer - Hoofdprogramma.

Een Windows-tool die automatisch hardware scant, optimale OBS-instellingen
berekent voor 4K-video-opnamen, en OBS configureert met meerdere audiosporen.

Gebruik:
    python main.py
    python main.py --scan
    python main.py --apply
    python main.py --profile ultra
    python main.py --reset

Auteur: OBS 4K Optimizer Team
Versie: 1.0.0
"""

import os
import sys
import argparse
import time
from pathlib import Path
from typing import Optional, Dict, List

# Zorg dat het script werkt vanuit elke directory
script_dir = Path(__file__).parent
if str(script_dir) not in sys.path:
    sys.path.insert(0, str(script_dir))

from constants import (
    APP_NAME,
    APP_VERSION,
    ProfileLevel,
    EncoderType,
    Colors,
    ErrorCode,
    ERROR_MESSAGES,
    DEFAULT_TRACK_NAMES,
)
from logger import init_logger, get_logger
from scanner import (
    full_system_scan,
    get_gpu_info,
    get_ram_info,
    get_cpu_info,
    get_available_encoders,
    get_obs_config_dir,
)
from optimizer import determine_settings, generate_settings_summary
from config_writer import (
    apply_all_settings,
    rollback_config,
    get_active_profile,
    list_profiles,
    backup_config,
)
from audio_setup import (
    configure_audio_tracks,
    generate_audio_routing_guide,
    get_default_audio_devices,
)
from websocket_client import (
    test_websocket_connection,
    apply_settings_via_websocket,
)
from utils import (
    restart_obs,
    print_header,
    print_success,
    print_warning,
    print_error,
    print_info,
    prompt_yes_no,
    prompt_choice,
    Colors as UIColors,
    is_obs_running as utils_is_obs_running,
    find_obs_executable,
    get_timestamp,
)


def print_welcome():
    """Print het welkomstscherm."""
    print()
    print(UIColors.BOLD + UIColors.HEADER + "=" * 60 + UIColors.RESET)
    print(UIColors.BOLD + UIColors.HEADER + f"  {APP_NAME} v{APP_VERSION}".center(60) + UIColors.RESET)
    print(UIColors.HEADER + "  Automatische 4K-opname configuratie voor OBS Studio".center(60) + UIColors.RESET)
    print(UIColors.BOLD + UIColors.HEADER + "=" * 60 + UIColors.RESET)
    print()


def print_menu():
    """Print het hoofdmenu."""
    print()
    print(UIColors.BOLD + "Kies een optie:" + UIColors.RESET)
    print()
    print("  1. Volledige scan + optimalisatie + configuratie")
    print("  2. Alleen systeem scannen")
    print("  3. Optimalisatie uitvoeren op basis van vorige scan")
    print("  4. Configuratie toepassen (vereist scan + optimalisatie)")
    print("  5. Backup terugzetten")
    print("  6. Instellingen testen via WebSocket")
    print("  7. Audio-routing instructies tonen")
    print("  0. Afsluiten")
    print()


def step_scan_system() -> Optional[Dict]:
    """
    Voer stap 1 uit: Systeemscan.
    
    Returns:
        Scan-resultaten of None bij fout
    """
    print_header("STAP 1: SYSTEEMSCAN")
    print_info("Scanning hardware...")
    print()
    
    try:
        scan_result = full_system_scan()
        
        # Toon resultaten
        print(UIColors.BOLD + "Gedetecteerde hardware:" + UIColors.RESET)
        print()
        
        # CPU
        cpu = scan_result["cpu"]
        print_success(f"CPU: {cpu['name']}")
        print_info(f"     {cpu['physical_cores']} cores, {cpu['logical_cores']} threads, {cpu['max_frequency_mhz']} MHz")
        
        # RAM
        ram = scan_result["ram"]
        print_success(f"RAM: {ram['total_gb']} GB ({ram['available_gb']} GB vrij)")
        
        # GPU
        gpus = scan_result["gpus"]
        if gpus:
            for gpu in gpus:
                print_success(f"GPU: {gpu['name']}")
                print_info(f"     VRAM: {gpu['vram_mb']} MB, Driver: {gpu['driver_version']}")
        else:
            print_warning("Geen GPU gedetecteerd")
        
        # OS
        os_info = scan_result["os"]
        print_success(f"OS:  {os_info['name']} (Build {os_info['build']})")
        
        # Encoders
        encoders = scan_result["encoders"]
        print_success(f"Encoders: {', '.join(encoders)}")
        
        # OBS
        obs_path = scan_result["obs_installation"]
        if obs_path:
            print_success(f"OBS: {obs_path}")
            if scan_result["obs_version"]:
                print_info(f"     Versie: {scan_result['obs_version']}")
        else:
            print_error("OBS Studio niet gevonden!")
            print_info("Installeer OBS Studio vanaf https://obsproject.com/")
            return None
        
        # Profiel
        profile = scan_result["profile"]
        print()
        print(UIColors.SUCCESS + UIColors.BOLD + f"Hardware-profiel: {profile.value.upper()}" + UIColors.RESET)
        
        logger = get_logger()
        logger.info("Systeemscan succesvol")
        
        return scan_result
        
    except Exception as e:
        print_error(f"Systeemscan mislukt: {e}")
        return None


def step_optimize(scan_result: Dict) -> Optional[Dict]:
    """
    Voer stap 2 uit: Optimalisatie.
    
    Args:
        scan_result: Resultaten van systeemscan
        
    Returns:
        Berekende instellingen of None bij fout
    """
    print_header("STAP 2: OPTIMALISATIE")
    print_info("Bereken optimale instellingen...")
    print()
    
    try:
        settings = determine_settings(scan_result)
        
        # Toon samenvatting
        summary = generate_settings_summary(settings)
        print(summary)
        
        print()
        if prompt_yes_no("Wil je deze instellingen toepassen?"):
            logger = get_logger()
            logger.info("Gebruiker heeft instellingen goedgekeurd")
            return settings
        else:
            print_info("Instellingen niet toegepast.")
            return None
            
    except Exception as e:
        print_error(f"Optimalisatie mislukt: {e}")
        return None


def step_apply_config(settings: Dict, scan_result: Dict) -> bool:
    """
    Voer stap 3 uit: Configuratie toepassen.
    
    Args:
        settings: Berekende instellingen
        scan_result: Systeemscan resultaten
        
    Returns:
        True als succesvol
    """
    print_header("STAP 3: CONFIGURATIE TOEPASSEN")
    
    # Check of OBS draait
    if utils_is_obs_running():
        print_warning("OBS Studio is momenteel actief!")
        print_info("De configuratie wordt naar bestanden geschreven.")
        print_info("Herstart OBS na afloop om de wijzigingen te laden.")
        print()
        
        if not prompt_yes_no("Doorgaan?", default=True):
            print_info("Configuratie geannuleerd.")
            return False
    
    try:
        # Toepassen
        print_info("Configuratie wordt toegepast...")
        print()
        
        result = apply_all_settings(settings)
        
        # Toon voortgang
        for step_name, step_success in result["steps"].items():
            status = UIColors.SUCCESS + "[+]" if step_success else UIColors.ERROR + "[X]"
            print(f"  {status} {step_name.capitalize()}{UIColors.RESET}")
        
        print()
        
        if result["success"]:
            print_success("Alle instellingen succesvol toegepast!")
            
            if result["backup_dir"]:
                print_info(f"Backup: {result['backup_dir'].name}")
            
            # Audio-routing instructies
            print()
            audio_guide = generate_audio_routing_guide(
                settings.get("audio", {}).get("track_names", DEFAULT_TRACK_NAMES)
            )
            print(audio_guide)
            
            logger = get_logger()
            logger.info("Configuratie succesvol toegepast")
            
            return True
        else:
            print_error("Sommige stappen zijn mislukt:")
            for error in result["errors"]:
                print_error(f"  - {error}")
            
            # Bied rollback aan
            if result["backup_dir"]:
                print()
                if prompt_yes_no("Wil je de originele configuratie herstellen?", default=True):
                    rollback_config(result["backup_dir"])
                    print_success("Originele configuratie hersteld.")
            
            return False
            
    except Exception as e:
        print_error(f"Configuratie toepassen mislukt: {e}")
        return False


def step_rollback():
    """Voer rollback uit vanuit een backup."""
    print_header("CONFIGURATIE TERUGZETTEN")
    
    # Zoek beschikbare backups
    obs_dir = get_obs_config_dir()
    backup_dirs = []
    
    for item in obs_dir.parent.iterdir():
        if item.is_dir() and "obs-studio-backup" in item.name:
            backup_dirs.append(item)
    
    if not backup_dirs:
        print_error("Geen backups gevonden!")
        return
    
    # Sorteer op datum (nieuwste eerst)
    backup_dirs.sort(key=lambda x: x.name, reverse=True)
    
    # Toon keuzemenu
    print_info("Beschikbare backups:")
    options = [d.name for d in backup_dirs]
    choice = prompt_choice(options, "Kies een backup om te herstellen")
    
    if choice < 0:
        print_info("Rollback geannuleerd.")
        return
    
    selected_backup = backup_dirs[choice]
    
    print()
    print_warning(f"Dit overschrijft je huidige OBS-configuratie!")
    
    if prompt_yes_no(f"Backup '{selected_backup.name}' terugzetten?"):
        if rollback_config(selected_backup):
            print_success("Backup succesvol teruggezet!")
        else:
            print_error("Rollback mislukt!")
    else:
        print_info("Rollback geannuleerd.")


def step_websocket_test(settings: Dict):
    """Test WebSocket-verbinding en pas instellingen toe."""
    print_header("WEBSOCKET TEST")
    
    print_info("Testen van OBS WebSocket-verbinding...")
    print()
    
    if test_websocket_connection():
        print_success("WebSocket-verbinding succesvol!")
        print()
        
        if prompt_yes_no("Instellingen direct toepassen via WebSocket?"):
            result = apply_settings_via_websocket(settings)
            
            if result["success"]:
                print_success("Instellingen toegepast via WebSocket!")
            else:
                print_error("WebSocket-toepassing mislukt:")
                for error in result["errors"]:
                    print_error(f"  - {error}")
    else:
        print_error("Kon geen verbinding maken met OBS WebSocket.")
        print_info("Zorg dat:")
        print_info("  1. OBS Studio actief is")
        print_info("  2. WebSocket-server is ingeschakeld in OBS")
        print_info("     (Extra > WebSocket-server instellingen)")


def step_audio_guide():
    """Toon audio-routing instructies."""
    print_header("AUDIO-ROUTING INSTRUCTIES")
    
    audio_guide = generate_audio_routing_guide(DEFAULT_TRACK_NAMES)
    print(audio_guide)


def full_auto_mode(args):
    """
    Volledig automatische modus.
    
    Voert scan, optimalisatie en configuratie uit zonder
    tussenkomst van de gebruiker (behalve bij kritieke keuzes).
    
    Args:
        args: Command-line argumenten
        
    Returns:
        Exit-code (0 = succes, 1 = fout)
    """
    print_welcome()
    
    # Stap 1: Scan
    print_header("AUTOMATISCHE MODUS")
    print_info("Start volledige automatische configuratie...")
    print()
    
    scan_result = step_scan_system()
    if not scan_result:
        return 1
    
    # Stap 2: Optimalisatie
    if args.profile:
        # Gebruiker heeft een specifiek profiel opgegeven
        try:
            scan_result["profile"] = ProfileLevel(args.profile.lower())
            print_info(f"Profiel opgegeven: {args.profile}")
        except ValueError:
            print_error(f"Ongeldig profiel: {args.profile}")
            print_info("Geldige opties: ultra, high, medium, low, igpu, software")
            return 1
    
    settings = determine_settings(scan_result)
    print()
    print(generate_settings_summary(settings))
    
    # Stap 3: Configuratie
    print()
    if args.yes or prompt_yes_no("Instellingen toepassen?"):
        success = step_apply_config(settings, scan_result)
        
        if success:
            print()
            print_success("Configuratie voltooid!")
            
            # Vraag om OBS te herstarten
            if utils_is_obs_running():
                print()
                if prompt_yes_no("OBS herstarten om wijzigingen te laden?"):
                    restart_obs()
            else:
                print()
                if prompt_yes_no("OBS Studio starten?"):
                    restart_obs()
            
            return 0
    
    return 1


def interactive_mode():
    """
    Interactieve modus met menu.
    
    Returns:
        Exit-code
    """
    print_welcome()
    
    # Sla scan-resultaten en instellingen op voor hergebruik
    scan_result: Optional[Dict] = None
    settings: Optional[Dict] = None
    
    while True:
        print_menu()
        
        try:
            choice = input(f"{UIColors.ACCENT}Keuze (0-7): {UIColors.RESET}").strip()
        except (KeyboardInterrupt, EOFError):
            print()
            print_info("Afsluiten...")
            break
        
        if choice == "0":
            print_info("Afsluiten...")
            break
        
        elif choice == "1":
            # Volledige flow
            scan_result = step_scan_system()
            if scan_result:
                settings = step_optimize(scan_result)
                if settings:
                    step_apply_config(settings, scan_result)
        
        elif choice == "2":
            # Alleen scannen
            scan_result = step_scan_system()
        
        elif choice == "3":
            # Optimaliseren (vereist scan)
            if scan_result is None:
                print_error("Voer eerst een systeemscan uit (optie 2)")
                continue
            settings = step_optimize(scan_result)
        
        elif choice == "4":
            # Configuratie toepassen (vereist settings)
            if settings is None:
                print_error("Voer eerst een optimalisatie uit (optie 3)")
                continue
            if scan_result is None:
                print_error("Voer eerst een systeemscan uit (optie 2)")
                continue
            step_apply_config(settings, scan_result)
        
        elif choice == "5":
            # Rollback
            step_rollback()
        
        elif choice == "6":
            # WebSocket test
            if settings is None:
                print_error("Voer eerst een optimalisatie uit (optie 3)")
                continue
            step_websocket_test(settings)
        
        elif choice == "7":
            # Audio guide
            step_audio_guide()
        
        else:
            print_error("Ongeldige keuze. Kies een getal tussen 0 en 7.")
    
    return 0


def parse_arguments():
    """Parse command-line argumenten."""
    parser = argparse.ArgumentParser(
        description=f"{APP_NAME} - Automatische 4K-opname configuratie voor OBS Studio",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Voorbeelden:
  python main.py                    # Interactieve modus
  python main.py --auto             # Volledig automatisch
  python main.py --auto --yes       # Automatisch zonder vragen
  python main.py --profile high     # Gebruik high-profiel
  python main.py --scan             # Alleen scannen
  python main.py --reset            # Backup terugzetten
  python main.py --audio-guide      # Audio instructies tonen
        """,
    )
    
    parser.add_argument(
        "--version", "-v",
        action="version",
        version=f"%(prog)s {APP_VERSION}",
    )
    
    # Modi
    parser.add_argument(
        "--auto", "-a",
        action="store_true",
        help="Volledig automatische modus (scan + optimalisatie + configuratie)",
    )
    
    parser.add_argument(
        "--scan", "-s",
        action="store_true",
        help="Alleen systeem scannen",
    )
    
    parser.add_argument(
        "--yes", "-y",
        action="store_true",
        help="Automatisch 'ja' bevestigen (gebruik met --auto)",
    )
    
    # Profiel-keuze
    parser.add_argument(
        "--profile", "-p",
        choices=["ultra", "high", "medium", "low", "igpu", "software"],
        help="Forceer een specifiek hardware-profiel",
    )
    
    # Reset/rollback
    parser.add_argument(
        "--reset", "-r",
        action="store_true",
        help="Backup terugzetten",
    )
    
    # Audio guide
    parser.add_argument(
        "--audio-guide",
        action="store_true",
        help="Toon audio-routing instructies",
    )
    
    # API server
    parser.add_argument(
        "--serve",
        action="store_true",
        help="Start REST API server voor React frontend",
    )
    
    parser.add_argument(
        "--port",
        type=int,
        default=8090,
        help="Poort voor API server (default: 8090)",
    )
    
    # Logging
    parser.add_argument(
        "--verbose", "-V",
        action="store_true",
        help="Uitgebreide logging",
    )
    
    parser.add_argument(
        "--log-dir",
        type=Path,
        help="Directory voor logbestanden",
    )
    
    return parser.parse_args()


def main():
    """Hoofdfunctie - entrypoint van de applicatie."""
    args = parse_arguments()
    
    # Initialiseer logging
    log_level = "DEBUG" if args.verbose else "INFO"
    import logging
    init_logger(
        log_dir=args.log_dir,
        log_level=getattr(logging, log_level),
        console_output=True,
    )
    
    logger = get_logger()
    logger.info(f"{APP_NAME} v{APP_VERSION} gestart")
    
    try:
        # Afhandeling van specifieke modi
        if args.audio_guide:
            print_welcome()
            step_audio_guide()
            return 0
        
        if args.reset:
            print_welcome()
            step_rollback()
            return 0
        
        if args.scan:
            print_welcome()
            step_scan_system()
            return 0
        
        if args.serve:
            from api_server import app
            import uvicorn
            print_welcome()
            print_info(f"API server starten op http://localhost:{args.port}")
            uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="info")
            return 0
        
        if args.auto:
            return full_auto_mode(args)
        
        # Standaard: interactieve modus
        return interactive_mode()
        
    except KeyboardInterrupt:
        print()
        print_info("Onderbroken door gebruiker.")
        logger.info("Onderbroken door gebruiker (Ctrl+C)")
        return 130  # 128 + SIGINT(2)
    
    except Exception as e:
        print_error(f"Onverwachte fout: {e}")
        logger.exception("Onverwachte fout in main()")
        return 1
    
    finally:
        logger.info(f"{APP_NAME} afgesloten")


if __name__ == "__main__":
    sys.exit(main())
