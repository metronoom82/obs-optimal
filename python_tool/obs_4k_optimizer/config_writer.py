"""
OBS-configuratie schrijver voor OBS 4K Optimizer.

Leest, maakt backups van, en schrijft OBS-configuratiebestanden
om de optimale instellingen toe te passen.
"""

import os
import shutil
import configparser
import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from constants import (
    OBS_CONFIG_DIR,
    OBS_BASIC_DIR,
    OBS_PROFILES_DIR,
    OBS_SCENES_DIR,
    OBS_BASIC_INI,
    OBS_RECORD_INI,
    OBS_SERVICE_JSON,
    ErrorCode,
)
from logger import get_logger
from utils import (
    get_obs_config_dir,
    check_write_permission,
    get_timestamp,
    copy_tree,
)

logger = get_logger()


class ConfigWriterError(Exception):
    """Custom exception voor configuratie-schrijffouten."""
    pass


def get_obs_config_dir() -> Path:
    """
    Bepaal de OBS-configuratie directory.
    
    Returns:
        Path naar %APPDATA%/obs-studio
    """
    appdata = os.environ.get("APPDATA", ".")
    return Path(appdata) / OBS_CONFIG_DIR


def list_profiles(obs_dir: Optional[Path] = None) -> List[str]:
    """
    Lijst alle beschikbare OBS-profielen.
    
    Args:
        obs_dir: OBS-configuratiemap
        
    Returns:
        Lijst van profielnamen
    """
    if obs_dir is None:
        obs_dir = get_obs_config_dir()
    
    profiles_dir = obs_dir / OBS_BASIC_DIR / OBS_PROFILES_DIR
    if not profiles_dir.exists():
        logger.warning("Geen OBS-profielmap gevonden")
        return []
    
    profiles = []
    for item in profiles_dir.iterdir():
        if item.is_dir():
            profiles.append(item.name)
    
    logger.info(f"Gevonden OBS-profielen: {profiles}")
    return profiles


def list_scenes(obs_dir: Optional[Path] = None) -> List[str]:
    """
    Lijst alle beschikbare OBS-scenes.
    
    Args:
        obs_dir: OBS-configuratiemap
        
    Returns:
        Lijst van scenenamen
    """
    if obs_dir is None:
        obs_dir = get_obs_config_dir()
    
    scenes_dir = obs_dir / OBS_BASIC_DIR / OBS_SCENES_DIR
    if not scenes_dir.exists():
        logger.warning("Geen OBS-scenesmap gevonden")
        return []
    
    scenes = []
    for item in scenes_dir.iterdir():
        if item.is_file() and item.suffix == ".json":
            scenes.append(item.stem)
    
    return scenes


def backup_config(obs_dir: Optional[Path] = None) -> Path:
    """
    Maak een backup van de huidige OBS-configuratie.
    
    Args:
        obs_dir: OBS-configuratiemap
        
    Returns:
        Pad naar backup-map
        
    Raises:
        ConfigWriterError: Als backup mislukt
    """
    if obs_dir is None:
        obs_dir = get_obs_config_dir()
    
    if not obs_dir.exists():
        raise ConfigWriterError(
            f"OBS-configuratiemap niet gevonden: {obs_dir}. "
            "Start OBS eerst een keer om de configuratie aan te maken."
        )
    
    # Maak backup-naam met timestamp
    timestamp = get_timestamp()
    backup_name = f"{OBS_CONFIG_DIR}-backup-{timestamp}"
    backup_dir = obs_dir.parent / backup_name
    
    try:
        logger.info(f"Backup maken: {obs_dir} -> {backup_dir}")
        copy_tree(obs_dir, backup_dir)
        logger.info(f"Backup gemaakt: {backup_dir}")
        return backup_dir
    except Exception as e:
        error_msg = f"Backup mislukt: {e}"
        logger.error(error_msg)
        raise ConfigWriterError(error_msg)


def rollback_config(backup_dir: Path, obs_dir: Optional[Path] = None) -> bool:
    """
    Herstel OBS-configuratie vanuit een backup.
    
    Args:
        backup_dir: Pad naar backup-map
        obs_dir: OBS-configuratiemap
        
    Returns:
        True als rollback succesvol was
    """
    if obs_dir is None:
        obs_dir = get_obs_config_dir()
    
    if not backup_dir.exists():
        logger.error(f"Backup niet gevonden: {backup_dir}")
        return False
    
    try:
        # Verwijder huidige config
        if obs_dir.exists():
            shutil.rmtree(obs_dir)
        
        # Kopieer backup terug
        copy_tree(backup_dir, obs_dir)
        logger.info(f"Rollback uitgevoerd: {backup_dir} -> {obs_dir}")
        return True
    except Exception as e:
        logger.error(f"Rollback mislukt: {e}")
        return False


def get_active_profile(obs_dir: Optional[Path] = None) -> str:
    """
    Bepaal het actieve OBS-profiel.
    
    Args:
        obs_dir: OBS-configuratiemap
        
    Returns:
        Naam van het actieve profiel
    """
    if obs_dir is None:
        obs_dir = get_obs_config_dir()
    
    # Lees uit global.ini
    global_ini = obs_dir / "global.ini"
    if global_ini.exists():
        config = configparser.ConfigParser()
        try:
            config.read(global_ini)
            if "Basic" in config and "Profile" in config["Basic"]:
                profile = config["Basic"]["Profile"]
                logger.info(f"Actief profiel: {profile}")
                return profile
        except Exception as e:
            logger.debug(f"Kon actief profiel niet lezen uit global.ini: {e}")
    
    # Fallback: gebruik eerste profiel
    profiles = list_profiles(obs_dir)
    if profiles:
        return profiles[0]
    
    return "Untitled"


def get_profile_dir(obs_dir: Optional[Path] = None, profile_name: Optional[str] = None) -> Path:
    """
    Bepaal de directory van een specifiek profiel.
    
    Args:
        obs_dir: OBS-configuratiemap
        profile_name: Profielnaam, of None voor actief profiel
        
    Returns:
        Pad naar profiel-directory
    """
    if obs_dir is None:
        obs_dir = get_obs_config_dir()
    
    if profile_name is None:
        profile_name = get_active_profile(obs_dir)
    
    return obs_dir / OBS_BASIC_DIR / OBS_PROFILES_DIR / profile_name


def write_basic_ini(
    profile_dir: Path,
    video_settings: Dict,
) -> bool:
    """
    Schrijf video-instellingen naar basic.ini.
    
    Args:
        profile_dir: Profiel-directory
        video_settings: Video-instellingen dictionary
        
    Returns:
        True als succesvol
    """
    ini_path = profile_dir / OBS_BASIC_INI
    
    try:
        config = configparser.ConfigParser()
        
        # Lees bestaande config als die er is
        if ini_path.exists():
            config.read(ini_path)
        
        # Zorg dat secties bestaan
        if "Video" not in config:
            config["Video"] = {}
        if "General" not in config:
            config["General"] = {}
        
        # Parse resolutie
        base_res = video_settings.get("base_res", "3840x2160")
        output_res = video_settings.get("output_res", "3840x2160")
        
        base_w, base_h = base_res.split("x")
        output_w, output_h = output_res.split("x")
        fps = str(video_settings.get("fps", 60))
        
        # Schrijf video-sectie
        config["Video"]["BaseCX"] = base_w
        config["Video"]["BaseCY"] = base_h
        config["Video"]["OutputCX"] = output_w
        config["Video"]["OutputCY"] = output_h
        config["Video"]["FPSType"] = "Common"
        config["Video"]["FPSCommon"] = fps
        config["Video"]["ScaleType"] = video_settings.get("downscale_filter", "Lanczos")
        
        # Schrijf naar bestand
        with open(ini_path, "w", encoding="utf-8") as f:
            config.write(f)
        
        logger.info(f"basic.ini geschreven: {base_res}@{fps}FPS")
        return True
        
    except Exception as e:
        logger.error(f"basic.ini schrijven mislukt: {e}")
        return False


def write_output_settings(
    profile_dir: Path,
    output_settings: Dict,
) -> bool:
    """
    Schrijf output/encoder-instellingen naar record.ini.
    
    OBS slaat opname-instellingen op in record.ini (vanaf OBS 28+)
    of in basic.ini onder [AdvOut] sectie.
    
    Args:
        profile_dir: Profiel-directory
        output_settings: Output-instellingen dictionary
        
    Returns:
        True als succesvol
    """
    # OBS 28+ gebruikt record.ini
    record_ini = profile_dir / OBS_RECORD_INI
    # Oudere versies gebruiken basic.ini
    basic_ini = profile_dir / OBS_BASIC_INI
    
    # Bepaal encoder-string voor OBS
    encoder = output_settings.get("encoder", "nvenc_h264")
    encoder_map = {
        "nvenc_h264": "jim_nvenc",
        "nvenc_hevc": "jim_hevc_nvenc",
        "nvenc_av1": "jim_av1_nvenc",
        "amf_h264": "amd_amf_h264",
        "amf_hevc": "amd_amf_hevc",
        "qsv_h264": "obs_qsv11",
        "qsv_hevc": "obs_qsv11_hevc",
        "x264": "obs_x264",
    }
    obs_encoder = encoder_map.get(str(encoder), "jim_nvenc")
    
    # Bouw de settings
    settings = {
        "RecEncoder": obs_encoder,
        "RecRateControl": output_settings.get("rate_control", "CQP"),
        "RecProfile": output_settings.get("profile", "high"),
        "RecPreset": str(output_settings.get("preset", "p5")),
        "RecKeyintSec": str(output_settings.get("keyint", 2)),
        "RecFormat": output_settings.get("format", "mkv"),
    }
    
    # Voeg CQP of bitrate toe afhankelijk van rate control
    rate_control = output_settings.get("rate_control", "CQP").upper()
    if rate_control in ("CQP", "CRF"):
        cqp = output_settings.get("cqp", 20)
        if cqp is not None:
            settings["RecCQLevel"] = str(cqp)
    elif rate_control == "CBR":
        bitrate = output_settings.get("bitrate", 25000)
        if bitrate is not None:
            settings["RecBitrate"] = str(bitrate)
    
    # Schrijf naar record.ini (OBS 28+)
    if _write_ini_section(record_ini, "AdvOut", settings):
        logger.info(f"record.ini geschreven: {encoder}, {rate_control}")
        return True
    
    # Fallback: schrijf naar basic.ini
    if _write_ini_section(basic_ini, "AdvOut", settings):
        logger.info(f"basic.ini [AdvOut] geschreven: {encoder}, {rate_control}")
        return True
    
    logger.error("Output-instellingen schrijven mislukt")
    return False


def write_audio_settings(
    profile_dir: Path,
    audio_settings: Dict,
) -> bool:
    """
    Schrijf audio-instellingen naar basic.ini.
    
    Args:
        profile_dir: Profiel-directory
        audio_settings: Audio-instellingen dictionary
        
    Returns:
        True als succesvol
    """
    ini_path = profile_dir / OBS_BASIC_INI
    
    try:
        config = configparser.ConfigParser()
        
        if ini_path.exists():
            config.read(ini_path)
        
        if "Audio" not in config:
            config["Audio"] = {}
        
        # Schrijf audio-sectie
        sample_rate = str(audio_settings.get("sample_rate", 48000))
        channels = audio_settings.get("channels", 2)
        
        config["Audio"]["SampleRate"] = sample_rate
        config["Audio"]["ChannelSetup"] = f"{channels}.0" if channels <= 2 else "2.1"
        
        # Schrijf naar bestand
        with open(ini_path, "w", encoding="utf-8") as f:
            config.write(f)
        
        logger.info(f"Audio-instellingen geschreven: {sample_rate}Hz, {channels} kanalen")
        return True
        
    except Exception as e:
        logger.error(f"Audio-instellingen schrijven mislukt: {e}")
        return False


def write_audio_tracks(
    profile_dir: Path,
    track_names: List[str],
) -> bool:
    """
    Schrijf audiospoor-configuratie naar record.ini.
    
    Args:
        profile_dir: Profiel-directory
        track_names: Lijst van track-namen
        
    Returns:
        True als succesvol
    """
    record_ini = profile_dir / OBS_RECORD_INI
    basic_ini = profile_dir / OBS_BASIC_INI
    
    settings = {}
    
    # RecTracks: komma-gescheiden lijst van track-nummers
    track_numbers = [str(i + 1) for i in range(len(track_names))]
    settings["RecTracks"] = ",".join(track_numbers)
    
    # Track-namen
    for i, name in enumerate(track_names, 1):
        settings[f"Track{i}Name"] = name
    
    # Schrijf naar record.ini
    if _write_ini_section(record_ini, "AdvOut", settings):
        logger.info(f"Audiosporen geschreven: {track_names}")
        return True
    
    # Fallback naar basic.ini
    if _write_ini_section(basic_ini, "AdvOut", settings):
        logger.info(f"Audiosporen geschreven naar basic.ini: {track_names}")
        return True
    
    return False


def _write_ini_section(ini_path: Path, section: str, settings: Dict) -> bool:
    """
    Schrijf een sectie naar een INI-bestand.
    
    Args:
        ini_path: Pad naar INI-bestand
        section: Sectie-naam
        settings: Key-value pairs om te schrijven
        
    Returns:
        True als succesvol
    """
    try:
        config = configparser.ConfigParser()
        
        # Lees bestaande config
        if ini_path.exists():
            config.read(ini_path)
        
        # Zorg dat sectie bestaat
        if section not in config:
            config[section] = {}
        
        # Schrijf settings
        for key, value in settings.items():
            config[section][key] = str(value)
        
        # Maak directory aan als die niet bestaat
        ini_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Schrijf naar bestand
        with open(ini_path, "w", encoding="utf-8") as f:
            config.write(f)
        
        return True
        
    except Exception as e:
        logger.debug(f"INI schrijven mislukt voor {ini_path}: {e}")
        return False


def verify_config(profile_dir: Path) -> Tuple[bool, List[str]]:
    """
    Verifieer dat de configuratie correct geschreven is.
    
    Args:
        profile_dir: Profiel-directory
        
    Returns:
        Tuple van (is_geldig, foutmeldingen)
    """
    errors = []
    
    # Check of bestanden bestaan
    basic_ini = profile_dir / OBS_BASIC_INI
    record_ini = profile_dir / OBS_RECORD_INI
    
    if not basic_ini.exists():
        errors.append(f"basic.ini niet gevonden: {basic_ini}")
    
    # Check of er daadwerkelijk waarden geschreven zijn
    if basic_ini.exists():
        config = configparser.ConfigParser()
        config.read(basic_ini)
        
        if "Video" not in config:
            errors.append("Video-sectie ontbreekt in basic.ini")
        else:
            required_keys = ["BaseCX", "BaseCY", "OutputCX", "OutputCY", "FPSCommon"]
            for key in required_keys:
                if key not in config["Video"]:
                    errors.append(f"Video/{key} ontbreekt in basic.ini")
    
    # Check record.ini
    if record_ini.exists():
        config = configparser.ConfigParser()
        config.read(record_ini)
        
        if "AdvOut" not in config:
            errors.append("AdvOut-sectie ontbreekt in record.ini")
        else:
            if "RecEncoder" not in config["AdvOut"]:
                errors.append("AdvOut/RecEncoder ontbreekt in record.ini")
    
    is_valid = len(errors) == 0
    if is_valid:
        logger.info("Configuratie verificatie geslaagd")
    else:
        logger.warning(f"Configuratie verificatie fouten: {errors}")
    
    return is_valid, errors


def apply_all_settings(
    settings: Dict,
    obs_dir: Optional[Path] = None,
    profile_name: Optional[str] = None,
) -> Dict:
    """
    Pas alle instellingen toe op OBS-configuratie.
    
    Voert de volledige configuratie-flow uit:
    1. Bepaal profiel-directory
    2. Schrijf basic.ini (video)
    3. Schrijf record.ini (output/encoder)
    4. Schrijf audio-instellingen
    5. Schrijf audiosporen
    6. Verifieer
    
    Args:
        settings: Volledige instellingen-dictionary
        obs_dir: OBS-configuratiemap
        profile_name: Te gebruiken profiel, of None voor actief
        
    Returns:
        Resultaat dictionary:
            - success: Of alles succesvol was
            - backup_dir: Pad naar backup
            - profile_dir: Pad naar profiel
            - errors: Lijst van foutmeldingen
            - steps: Dict met status per stap
    """
    result = {
        "success": False,
        "backup_dir": None,
        "profile_dir": None,
        "errors": [],
        "steps": {},
    }
    
    try:
        # Bepaal directories
        if obs_dir is None:
            obs_dir = get_obs_config_dir()
        
        profile_dir = get_profile_dir(obs_dir, profile_name)
        result["profile_dir"] = profile_dir
        
        logger.info(f"Start toepassen instellingen op profiel: {profile_dir.name}")
        
        # Stap 1: Backup
        try:
            backup_dir = backup_config(obs_dir)
            result["backup_dir"] = backup_dir
            result["steps"]["backup"] = True
            logger.info("Stap 1/5: Backup gemaakt")
        except ConfigWriterError as e:
            result["steps"]["backup"] = False
            result["errors"].append(f"Backup mislukt: {e}")
            logger.error(f"Backup mislukt: {e}")
            return result
        
        # Stap 2: Video-instellingen
        video = settings.get("video", {})
        if write_basic_ini(profile_dir, video):
            result["steps"]["video"] = True
            logger.info("Stap 2/5: Video-instellingen geschreven")
        else:
            result["steps"]["video"] = False
            result["errors"].append("Video-instellingen schrijven mislukt")
        
        # Stap 3: Output/encoder-instellingen
        output = settings.get("output", {})
        if write_output_settings(profile_dir, output):
            result["steps"]["output"] = True
            logger.info("Stap 3/5: Output-instellingen geschreven")
        else:
            result["steps"]["output"] = False
            result["errors"].append("Output-instellingen schrijven mislukt")
        
        # Stap 4: Audio-instellingen
        audio = settings.get("audio", {})
        if write_audio_settings(profile_dir, audio):
            result["steps"]["audio"] = True
            logger.info("Stap 4/5: Audio-instellingen geschreven")
        else:
            result["steps"]["audio"] = False
            result["errors"].append("Audio-instellingen schrijven mislukt")
        
        # Stap 5: Audiosporen
        track_names = audio.get("track_names", ["Microfoon", "Systeemgeluid", "Mix"])
        if write_audio_tracks(profile_dir, track_names):
            result["steps"]["tracks"] = True
            logger.info("Stap 5/5: Audiosporen geschreven")
        else:
            result["steps"]["tracks"] = False
            result["errors"].append("Audiosporen schrijven mislukt")
        
        # Verificatie
        is_valid, verify_errors = verify_config(profile_dir)
        if not is_valid:
            result["errors"].extend(verify_errors)
            logger.warning(f"Configuratie verificatie fouten: {verify_errors}")
        
        # Bepaal totaalresultaat
        critical_steps = ["backup", "video", "output", "audio"]
        result["success"] = all(result["steps"].get(step, False) for step in critical_steps)
        
        if result["success"]:
            logger.info("Alle instellingen succesvol toegepast")
        else:
            logger.warning("Sommige stappen zijn mislukt")
        
    except Exception as e:
        logger.error(f"Onverwachte fout bij toepassen instellingen: {e}")
        result["errors"].append(str(e))
    
    return result
