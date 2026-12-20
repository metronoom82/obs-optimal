"""
Audio-setup module voor OBS 4K Optimizer.

Configureert meerdere audiosporen in OBS zodat gebruikers achteraf
de audio kunnen scheiden (microfoon, systeemgeluid, mix).
"""

import os
import configparser
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from constants import MAX_AUDIO_TRACKS, DEFAULT_TRACK_NAMES
from logger import get_logger
from utils import get_obs_config_dir

logger = get_logger()


def configure_audio_tracks(
    profile_dir: Path,
    track_config: Dict,
) -> bool:
    """
    Configureer audiosporen in OBS.
    
    Schrijft de track-namen en actieve tracks naar record.ini
    en basic.ini.
    
    Args:
        profile_dir: Pad naar het OBS-profiel
        track_config: Audio-track configuratie:
            - num_tracks: Aantal tracks (1-6)
            - track_names: Lijst van namen voor elke track
            - track_sources: Mapping van bron naar tracks
            
    Returns:
        True als succesvol
    """
    try:
        num_tracks = track_config.get("num_tracks", 3)
        track_names = track_config.get("track_names", DEFAULT_TRACK_NAMES)
        
        # Beperk tot maximum
        num_tracks = min(num_tracks, MAX_AUDIO_TRACKS)
        track_names = track_names[:num_tracks]
        
        logger.info(f"Configureer {num_tracks} audiosporen: {track_names}")
        
        # Schrijf naar record.ini (OBS 28+)
        record_ini = profile_dir / "record.ini"
        basic_ini = profile_dir / "basic.ini"
        
        # Bouw de INI-sectie
        track_numbers = [str(i + 1) for i in range(num_tracks)]
        
        settings = {
            "RecTracks": ",".join(track_numbers),
        }
        
        for i, name in enumerate(track_names, 1):
            settings[f"Track{i}Name"] = name
        
        # Schrijf naar record.ini
        written = False
        if _write_ini_section(record_ini, "AdvOut", settings):
            written = True
            logger.info("Audiosporen geschreven naar record.ini")
        
        # Fallback naar basic.ini
        if _write_ini_section(basic_ini, "AdvOut", settings):
            written = True
            logger.info("Audiosporen geschreven naar basic.ini")
        
        return written
        
    except Exception as e:
        logger.error(f"Audio-configuratie mislukt: {e}")
        return False


def _write_ini_section(ini_path: Path, section: str, settings: Dict) -> bool:
    """
    Schrijf een sectie naar een INI-bestand.
    
    Args:
        ini_path: Pad naar INI-bestand
        section: Sectie-naam
        settings: Key-value pairs
        
    Returns:
        True als succesvol
    """
    try:
        config = configparser.ConfigParser()
        
        if ini_path.exists():
            config.read(ini_path)
        
        if section not in config:
            config[section] = {}
        
        for key, value in settings.items():
            config[section][key] = str(value)
        
        ini_path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(ini_path, "w", encoding="utf-8") as f:
            config.write(f)
        
        return True
        
    except Exception as e:
        logger.debug(f"INI schrijven mislukt: {e}")
        return False


def get_default_audio_devices() -> Dict:
    """
    Detecteer de standaard audio-apparaten.
    
    Returns:
        Dictionary met:
            - microphone: Standaard microfoon-naam
            - speaker: Standaard output-device-naam
    """
    devices = {
        "microphone": "Default",
        "speaker": "Default",
    }
    
    try:
        if os.name == "nt":
            # Gebruik PowerShell om audio-apparaten te detecteren
            import subprocess
            
            # Microfoons
            result = subprocess.run(
                [
                    "powershell",
                    "-Command",
                    "Get-AudioDevice -List | Where-Object { $_.Type -eq 'Recording' -and $_.Default -eq $true } | Select-Object -ExpandProperty Name",
                ],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0 and result.stdout.strip():
                devices["microphone"] = result.stdout.strip().split("\n")[0]
            
            # Speakers
            result = subprocess.run(
                [
                    "powershell",
                    "-Command",
                    "Get-AudioDevice -List | Where-Object { $_.Type -eq 'Playback' -and $_.Default -eq $true } | Select-Object -ExpandProperty Name",
                ],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0 and result.stdout.strip():
                devices["speaker"] = result.stdout.strip().split("\n")[0]
        
        logger.info(f"Audio-apparaten gedetecteerd: {devices}")
        
    except Exception as e:
        logger.debug(f"Audio-apparaat detectie mislukt: {e}")
    
    return devices


def generate_audio_routing_guide(track_names: Optional[List[str]] = None) -> str:
    """
    Genereer een instructie-gids voor handmatige audio-routing in OBS.
    
    Dit is nodig omdat OBS de audio-bron-toewijzing aan tracks opslaat
    in scene-bestanden, wat complex is om programmatisch te wijzigen.
    
    Args:
        track_names: Lijst van track-namen
        
    Returns:
        Geformatteerde instructie-text
    """
    if track_names is None:
        track_names = DEFAULT_TRACK_NAMES
    
    lines = []
    lines.append("=" * 60)
    lines.append("AUDIO-SPOOR CONFIGURATIE - HANDMATIGE STAP")
    lines.append("=" * 60)
    lines.append("")
    lines.append("De volgende audiosporen zijn geconfigureerd:")
    lines.append("")
    
    for i, name in enumerate(track_names, 1):
        lines.append(f"  Spoor {i}: {name}")
    
    lines.append("")
    lines.append("Handmatige stappen in OBS:")
    lines.append("")
    lines.append("1. Open OBS Studio")
    lines.append("2. Ga naar 'Bewerken' > 'Geavanceerde audio-eigenschappen'")
    lines.append("   (of druk op Ctrl + Shift + A)")
    lines.append("")
    lines.append("3. Configureer je Microfoon-bron:")
    lines.append("   - Vink 'Track 1' AAN (alleen microfoon)")
    lines.append("   - Vink 'Track 2' UIT")
    lines.append("   - Vink 'Track 3' AAN (mix)")
    lines.append("")
    lines.append("4. Configureer je Desktop Audio-bron:")
    lines.append("   - Vink 'Track 1' UIT")
    lines.append("   - Vink 'Track 2' AAN (alleen systeemgeluid)")
    lines.append("   - Vink 'Track 3' AAN (mix)")
    lines.append("")
    lines.append("Resultaat:")
    lines.append(f"  - Spoor 1 ('{track_names[0]}'): Alleen microfoon")
    lines.append(f"  - Spoor 2 ('{track_names[1]}'): Alleen systeemgeluid")
    lines.append(f"  - Spoor 3 ('{track_names[2]}'): Mix van beide")
    lines.append("")
    lines.append("Tip: Je kunt later in VLC of je video-editor kiezen")
    lines.append("     welk audiospoor je wilt horen!")
    lines.append("")
    lines.append("In VLC: Extra > Audio > Audiospoor")
    lines.append("In Premiere Pro: Timeline > Rechtermuisknop > Audio Channels")
    lines.append("In DaVinci Resolve: Inspector > Audio")
    lines.append("")
    lines.append("=" * 60)
    
    return "\n".join(lines)


def generate_audio_config_summary(track_config: Dict) -> str:
    """
    Genereer een samenvatting van de audio-configuratie.
    
    Args:
        track_config: Audio-track configuratie
        
    Returns:
        Geformatteerde samenvatting
    """
    num_tracks = track_config.get("num_tracks", 3)
    track_names = track_config.get("track_names", DEFAULT_TRACK_NAMES)
    
    lines = []
    lines.append("Audio-configuratie:")
    lines.append(f"  Sample rate: 48 kHz")
    lines.append(f"  Kanalen: Stereo")
    lines.append(f"  Aantal sporen: {num_tracks}")
    lines.append("")
    
    for i, name in enumerate(track_names, 1):
        lines.append(f"    Spoor {i}: {name}")
    
    return "\n".join(lines)


def validate_audio_tracks(settings: Dict) -> Tuple[bool, List[str]]:
    """
    Valideer audio-track instellingen.
    
    Args:
        settings: Audio-instellingen
        
    Returns:
        Tuple van (geldig, foutmeldingen)
    """
    errors = []
    
    num_tracks = settings.get("num_tracks", 0)
    track_names = settings.get("track_names", [])
    
    if num_tracks < 1 or num_tracks > MAX_AUDIO_TRACKS:
        errors.append(f"Ongeldig aantal tracks: {num_tracks} (moet 1-{MAX_AUDIO_TRACKS} zijn)")
    
    if len(track_names) != num_tracks:
        errors.append(f"Aantal track-namen ({len(track_names)}) komt niet overeen met num_tracks ({num_tracks})")
    
    if not all(isinstance(name, str) and name.strip() for name in track_names):
        errors.append("Alle track-namen moeten niet-lege strings zijn")
    
    is_valid = len(errors) == 0
    return is_valid, errors
