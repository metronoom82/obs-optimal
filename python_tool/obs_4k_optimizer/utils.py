"""
Utility-functies voor OBS 4K Optimizer.

Bevat helper-functies voor subprocess-beheer, pad-operaties,
tijdformattering en OBS-procesbeheer.
"""

import os
import re
import subprocess
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple, List, Dict, Any

from constants import Colors
from logger import get_logger

logger = get_logger()


def safe_subprocess_run(
    cmd: List[str],
    timeout: int = 30,
    capture_output: bool = True,
    text: bool = True,
    check: bool = False,
    **kwargs
) -> subprocess.CompletedProcess:
    """
    Voer een subprocess veilig uit met timeout en foutafhandeling.
    
    Args:
        cmd: Commando als lijst van strings
        timeout: Maximale wachttijd in seconden
        capture_output: Of stdout/stderr gevangen moet worden
        text: Of output als text behandeld moet worden
        check: Of een CalledProcessError geraised moet worden bij fout
        **kwargs: Extra argumenten voor subprocess.run
        
    Returns:
        CompletedProcess object
        
    Raises:
        TimeoutExpired: Als het commando te lang duurt
        CalledProcessError: Als check=True en returncode != 0
        FileNotFoundError: Als het executable niet gevonden wordt
    """
    try:
        logger.debug(f"Subprocess: {' '.join(cmd)}")
        result = subprocess.run(
            cmd,
            timeout=timeout,
            capture_output=capture_output,
            text=text,
            check=check,
            **kwargs
        )
        logger.debug(f"Subprocess returncode: {result.returncode}")
        return result
    except subprocess.TimeoutExpired as e:
        logger.error(f"Subprocess timeout na {timeout}s: {' '.join(cmd)}")
        raise
    except FileNotFoundError:
        logger.error(f"Commando niet gevonden: {cmd[0]}")
        raise
    except Exception as e:
        logger.error(f"Subprocess fout: {e}")
        raise


def parse_resolution(res_str: str) -> Tuple[int, int]:
    """
    Parse een resolutie-string naar breedte en hoogte.
    
    Args:
        res_str: Resolutie als "3840x2160" of "1920x1080"
        
    Returns:
        Tuple van (breedte, hoogte)
        
    Raises:
        ValueError: Als het formaat ongeldig is
    """
    match = re.match(r"^(\d+)\s*x\s*(\d+)$", res_str.lower().strip())
    if not match:
        raise ValueError(f"Ongeldige resolutie-string: {res_str}")
    return int(match.group(1)), int(match.group(2))


def format_resolution(width: int, height: int) -> str:
    """
    Format breedte en hoogte naar resolutie-string.
    
    Args:
        width: Breedte in pixels
        height: Hoogte in pixels
        
    Returns:
        Resolutie-string als "3840x2160"
    """
    return f"{width}x{height}"


def get_timestamp() -> str:
    """
    Genereer een timestamp-string voor bestandsnamen.
    
    Returns:
        Timestamp als "20250607-143022"
    """
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def ensure_dir(path: Path) -> Path:
    """
    Zorg dat een directory bestaat, maak deze aan indien nodig.
    
    Args:
        path: Pad naar de directory
        
    Returns:
        Het pad naar de directory
    """
    path.mkdir(parents=True, exist_ok=True)
    return path


def is_obs_running() -> bool:
    """
    Controleer of OBS Studio actief is.
    
    Returns:
        True als OBS draait, anders False
    """
    try:
        import psutil
        for proc in psutil.process_iter(["name"]):
            if proc.info["name"] and "obs" in proc.info["name"].lower():
                if "obs32" in proc.info["name"].lower() or "obs64" in proc.info["name"].lower():
                    logger.debug(f"OBS proces gevonden: {proc.info['name']}")
                    return True
        return False
    except Exception as e:
        logger.warning(f"Kon OBS-processtatus niet controleren: {e}")
        return False


def kill_obs() -> bool:
    """
    Beëindig het OBS Studio proces.
    
    Returns:
        True als OBS succesvol beëindigd is, anders False
    """
    try:
        import psutil
        killed = False
        for proc in psutil.process_iter(["name", "pid"]):
            if proc.info["name"] and "obs" in proc.info["name"].lower():
                if "obs32" in proc.info["name"].lower() or "obs64" in proc.info["name"].lower():
                    logger.info(f"Beëindig OBS proces {proc.info['pid']}")
                    proc.kill()
                    killed = True
        return killed
    except Exception as e:
        logger.error(f"Kon OBS niet beëindigen: {e}")
        return False


def restart_obs(obs_path: Optional[Path] = None) -> bool:
    """
    Start OBS Studio opnieuw op.
    
    Args:
        obs_path: Pad naar obs64.exe. Als None, wordt gezocht in standaardlocaties.
        
    Returns:
        True als OBS succesvol gestart is, anders False
    """
    # Eerst OBS sluiten als het draait
    if is_obs_running():
        kill_obs()
        time.sleep(2)  # Wacht tot het proces afgesloten is
    
    # Bepaal OBS pad
    if obs_path is None:
        obs_path = find_obs_executable()
    
    if obs_path is None or not obs_path.exists():
        logger.error("OBS executable niet gevonden")
        return False
    
    try:
        logger.info(f"Start OBS: {obs_path}")
        subprocess.Popen([str(obs_path)], cwd=str(obs_path.parent))
        return True
    except Exception as e:
        logger.error(f"Kon OBS niet starten: {e}")
        return False


def find_obs_executable() -> Optional[Path]:
    """
    Zoek het OBS Studio executable op het systeem.
    
    Returns:
        Pad naar obs64.exe of None als niet gevonden
    """
    # Mogelijke installatielocaties
    possible_paths = [
        Path(os.environ.get("PROGRAMFILES", "C:\\Program Files")) / "obs-studio" / "bin" / "obs64.exe",
        Path(os.environ.get("PROGRAMFILES", "C:\\Program Files")) / "obs-studio" / "bin" / "obs32.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "obs-studio" / "bin" / "obs64.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "obs-studio" / "bin" / "obs32.exe",
        Path("C:\\Program Files\\obs-studio\\bin\\obs64.exe"),
        Path("C:\\Program Files (x86)\\obs-studio\\bin\\obs32.exe"),
    ]
    
    # Check ook in PATH
    obs_in_path = shutil.which("obs64.exe")
    if obs_in_path:
        possible_paths.insert(0, Path(obs_in_path))
    
    for path in possible_paths:
        if path.exists():
            logger.debug(f"OBS gevonden: {path}")
            return path
    
    logger.warning("OBS executable niet gevonden")
    return None


def find_ffmpeg() -> Optional[Path]:
    """
    Zoek ffmpeg op het systeem.
    
    Returns:
        Pad naar ffmpeg.exe of None als niet gevonden
    """
    # Check PATH
    ffmpeg_path = shutil.which("ffmpeg.exe")
    if ffmpeg_path:
        return Path(ffmpeg_path)
    
    # Check OBS meegeleverde ffmpeg
    obs_dir = Path(os.environ.get("PROGRAMFILES", "C:\\Program Files")) / "obs-studio"
    if obs_dir.exists():
        ffmpeg_obs = obs_dir / "bin" / "64bit" / "ffmpeg.exe"
        if ffmpeg_obs.exists():
            return ffmpeg_obs
        ffmpeg_obs2 = obs_dir / "bin" / "ffmpeg.exe"
        if ffmpeg_obs2.exists():
            return ffmpeg_obs2
    
    # Check standaardlocaties
    for base in ["C:\\ffmpeg", "C:\\Program Files\\ffmpeg", os.environ.get("LOCALAPPDATA", "")]:
        if base:
            p = Path(base) / "ffmpeg.exe"
            if p.exists():
                return p
            p = Path(base) / "bin" / "ffmpeg.exe"
            if p.exists():
                return p
    
    return None


def get_app_data_dir() -> Path:
    """
    Bepaal de applicatie-data directory.
    
    Returns:
        Path naar %LOCALAPPDATA%/OBS4KOptimizer
    """
    local_appdata = os.environ.get("LOCALAPPDATA", os.environ.get("APPDATA", "."))
    return Path(local_appdata) / "OBS4KOptimizer"


def get_obs_config_dir() -> Path:
    """
    Bepaal de OBS-configuratie directory.
    
    Returns:
        Path naar %APPDATA%/obs-studio
    """
    appdata = os.environ.get("APPDATA", ".")
    return Path(appdata) / "obs-studio"


def check_write_permission(path: Path) -> bool:
    """
    Controleer of we schrijfrechten hebben in een directory.
    
    Args:
        path: Directory om te controleren
        
    Returns:
        True als schrijfrechten beschikbaar zijn
    """
    try:
        test_file = path / ".write_test"
        test_file.write_text("test")
        test_file.unlink()
        return True
    except Exception as e:
        logger.warning(f"Geen schrijfrechten in {path}: {e}")
        return False


def copy_tree(src: Path, dst: Path) -> None:
    """
    Kopieer een directory recursief.
    
    Args:
        src: Bron-directory
        dst: Doel-directory
    """
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    logger.info(f"Directory gekopieerd: {src} -> {dst}")


def format_file_size(size_bytes: int) -> str:
    """
    Format bestandsgrootte naar leesbare string.
    
    Args:
        size_bytes: Grootte in bytes
        
    Returns:
        Geformatteerde string (bv. "3.5 GB")
    """
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size_bytes < 1024.0:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.1f} PB"


def print_colored(text: str, color: str = Colors.INFO, bold: bool = False) -> None:
    """
    Print gekleurde text naar de console.
    
    Args:
        text: Te printen text
        color: ANSI-kleurcode
        bold: Of de text vetgedrukt moet zijn
    """
    prefix = Colors.BOLD if bold else ""
    print(f"{prefix}{color}{text}{Colors.RESET}")


def print_header(text: str) -> None:
    """Print een header met accentkleur."""
    width = 60
    print()
    print_colored("=" * width, Colors.HEADER, bold=True)
    print_colored(text.center(width), Colors.HEADER, bold=True)
    print_colored("=" * width, Colors.HEADER, bold=True)
    print()


def print_success(text: str) -> None:
    """Print een succesbericht."""
    print_colored(f"[+] {text}", Colors.SUCCESS)


def print_warning(text: str) -> None:
    """Print een waarschuwing."""
    print_colored(f"[!] {text}", Colors.WARNING)


def print_error(text: str) -> None:
    """Print een foutbericht."""
    print_colored(f"[X] {text}", Colors.ERROR)


def print_info(text: str) -> None:
    """Print een informatiebericht."""
    print_colored(f"[i] {text}", Colors.INFO)


def prompt_yes_no(question: str, default: bool = True) -> bool:
    """
    Vraag gebruiker om ja/nee input.
    
    Args:
        question: Te stellen vraag
        default: Standaardwaarde bij leeg antwoord
        
    Returns:
        True voor ja, False voor nee
    """
    suffix = " [J/n]: " if default else " [j/N]: "
    while True:
        try:
            answer = input(f"{Colors.ACCENT}{question}{suffix}{Colors.RESET}").strip().lower()
            if not answer:
                return default
            if answer in ("j", "ja", "y", "yes"):
                return True
            if answer in ("n", "nee", "no"):
                return False
            print_warning("Geef 'j' of 'n' op")
        except (KeyboardInterrupt, EOFError):
            print()
            return False


def prompt_choice(options: List[str], question: str = "Maak een keuze") -> int:
    """
    Laat gebruiker kiezen uit een lijst van opties.
    
    Args:
        options: Lijst met opties
        question: Te stellen vraag
        
    Returns:
        Index van gekozen optie (0-based)
    """
    print_colored(f"\n{question}:", Colors.HEADER, bold=True)
    for i, option in enumerate(options, 1):
        print_colored(f"  {i}. {option}", Colors.INFO)
    
    while True:
        try:
            answer = input(f"{Colors.ACCENT}Keuze (1-{len(options)}): {Colors.RESET}").strip()
            choice = int(answer) - 1
            if 0 <= choice < len(options):
                return choice
            print_warning(f"Kies een getal tussen 1 en {len(options)}")
        except ValueError:
            print_warning("Geef een geldig getal op")
        except (KeyboardInterrupt, EOFError):
            print()
            return -1


def truncate_string(s: str, max_length: int = 50) -> str:
    """
    Kort een string in als deze te lang is.
    
    Args:
        s: Input string
        max_length: Maximale lengte
        
    Returns:
        Ingekorte string met ellipsis
    """
    if len(s) <= max_length:
        return s
    return s[:max_length - 3] + "..."


def validate_settings(settings: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """
    Valideer de berekende instellingen.
    
    Args:
        settings: Instellingen-dictionary
        
    Returns:
        Tuple van (geldig, lijst van foutmeldingen)
    """
    errors = []
    
    # Check video-sectie
    video = settings.get("video", {})
    if "base_res" not in video:
        errors.append("Video base_res ontbreekt")
    if "output_res" not in video:
        errors.append("Video output_res ontbreekt")
    if "fps" not in video:
        errors.append("Video fps ontbreekt")
    elif not isinstance(video["fps"], int) or not (1 <= video["fps"] <= 240):
        errors.append(f"Ongeldige FPS: {video.get('fps')}")
    
    # Check output-sectie
    output = settings.get("output", {})
    if "encoder" not in output:
        errors.append("Output encoder ontbreekt")
    if "rate_control" not in output:
        errors.append("Output rate_control ontbreekt")
    
    # Check audio-sectie
    audio = settings.get("audio", {})
    if "sample_rate" not in audio:
        errors.append("Audio sample_rate ontbreekt")
    if "num_tracks" not in audio:
        errors.append("Audio num_tracks ontbreekt")
    
    is_valid = len(errors) == 0
    if not is_valid:
        logger.warning(f"Instellingen validatie fouten: {errors}")
    
    return is_valid, errors
