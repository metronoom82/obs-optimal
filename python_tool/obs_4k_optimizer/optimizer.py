"""
Instellingen-optimizer voor OBS 4K Optimizer.

Berekent op basis van systeemscan-resultaten de optimale OBS-instellingen
voor 4K-video-opnamen, inclusief encoder-keuze, preset, CQP, FPS, etc.
"""

from typing import Dict, List, Optional, Any

from constants import (
    ProfileLevel,
    EncoderType,
    VENDOR_ENCODER_PRIORITY,
    PROFILE_SETTINGS,
    MAX_AUDIO_TRACKS,
    DEFAULT_TRACK_NAMES,
)
from logger import get_logger

logger = get_logger()


def determine_settings(
    system_info: Dict,
    user_preferences: Optional[Dict] = None,
) -> Dict:
    """
    Bereken optimale OBS-instellingen op basis van systeeminformatie.
    
    Args:
        system_info: Resultaat van full_system_scan()
        user_preferences: Optionele gebruikersvoorkeuren:
            - target_resolution: Gewenste resolutie (bijv. "3840x2160")
            - target_fps: Gewenste FPS (bijv. 60)
            - encoder: Voorkeursencoder
            - record_format: Opnameformaat (mkv, mp4, etc.)
            
    Returns:
        Dictionary met alle OBS-instellingen:
            - video: Video-instellingen (resolutie, FPS, filter)
            - output: Output-instellingen (encoder, rate control, preset)
            - audio: Audio-instellingen (sample rate, tracks)
            - profile: Gebruikt hardware-profiel
            - estimated_size_gb_per_hour: Geschatte bestandsgrootte
    """
    logger.info("Start berekening optimale instellingen...")
    
    # Bepaal hardware-profiel
    profile = system_info.get("profile", ProfileLevel.MEDIUM)
    if isinstance(profile, str):
        profile = ProfileLevel(profile)
    
    gpus = system_info.get("gpus", [])
    encoders = system_info.get("encoders", [])
    ram = system_info.get("ram", {})
    
    # Haal basis-instellingen op voor dit profiel
    settings = _get_base_settings(profile)
    
    # Pas encoder aan op basis van beschikbaarheid
    settings = _select_optimal_encoder(settings, gpus, encoders)
    
    # Pas aan op basis van RAM
    settings = _adjust_for_ram(settings, ram)
    
    # Pas gebruikersvoorkeuren toe
    if user_preferences:
        settings = _apply_user_preferences(settings, user_preferences)
    
    # Valideer instellingen
    is_valid, errors = validate_settings(settings)
    if not is_valid:
        logger.warning(f"Instellingen validatie waarschuwingen: {errors}")
    
    # Voeg metadata toe
    settings["profile"] = {
        "level": profile.value,
        "description": PROFILE_SETTINGS[profile]["description"],
    }
    
    # Schat bestandsgrootte
    estimated_size = _estimate_file_size(settings)
    settings["estimated_size_gb_per_hour"] = estimated_size
    
    logger.info(
        f"Instellingen berekend: {settings['video']['base_res']} @ "
        f"{settings['video']['fps']} FPS, "
        f"encoder={settings['output']['encoder']}, "
        f"CQP={settings['output'].get('cqp', 'N/A')}"
    )
    
    return settings


def _get_base_settings(profile: ProfileLevel) -> Dict:
    """
    Haal basis-instellingen op voor een hardware-profiel.
    
    Args:
        profile: Hardware-profiel niveau
        
    Returns:
        Dictionary met basis-instellingen
    """
    if profile not in PROFILE_SETTINGS:
        logger.warning(f"Onbekend profiel {profile}, fallback naar MEDIUM")
        profile = ProfileLevel.MEDIUM
    
    base = PROFILE_SETTINGS[profile].copy()
    
    # Bouw de settings-dictionary
    settings = {
        "video": base["video"].copy(),
        "output": base["output"].copy(),
        "audio": base["audio"].copy(),
    }
    
    return settings


def _select_optimal_encoder(
    settings: Dict,
    gpus: List[Dict],
    encoders: List[str],
) -> Dict:
    """
    Selecteer de optimale encoder op basis van beschikbaarheid.
    
    Args:
        settings: Huidige instellingen
        gpus: Gedetecteerde GPU's
        encoders: Beschikbare encoders
        
    Returns:
        Bijgewerkte instellingen
    """
    if not gpus:
        # Geen GPU, gebruik software-encoding
        settings["output"]["encoder"] = EncoderType.X264
        settings["output"]["rate_control"] = "CRF"
        settings["output"]["cqp"] = 18
        settings["output"]["preset"] = "slow"
        logger.info("Geen GPU, selecteer x264 software encoder")
        return settings
    
    primary_gpu = gpus[0]
    vendor = primary_gpu.get("vendor", "UNKNOWN")
    vram_mb = primary_gpu.get("vram_mb", 0)
    
    # Bepaal encoder-prioriteit voor deze vendor
    vendor_priority = VENDOR_ENCODER_PRIORITY.get(vendor, VENDOR_ENCODER_PRIORITY["SOFTWARE"])
    
    # Zoek de beste beschikbare encoder
    selected_encoder = None
    for preferred in vendor_priority:
        if preferred.value in encoders:
            selected_encoder = preferred
            break
    
    # Fallback naar x264 als geen hardware-encoder beschikbaar
    if selected_encoder is None:
        if EncoderType.X264.value in encoders:
            selected_encoder = EncoderType.X264
        else:
            # Laatste fallback
            selected_encoder = EncoderType.X264
            settings["output"]["encoder"] = selected_encoder
            settings["output"]["rate_control"] = "CRF"
            settings["output"]["preset"] = "medium"
            logger.info("Fallback naar x264 met medium preset")
            return settings
    
    # Pas encoder-specifieke instellingen toe
    settings["output"]["encoder"] = selected_encoder
    
    if selected_encoder in (EncoderType.NVENC_H264, EncoderType.NVENC_HEVC, EncoderType.NVENC_AV1):
        _configure_nvenc(settings, vram_mb)
    elif selected_encoder in (EncoderType.AMF_H264, EncoderType.AMF_HEVC):
        _configure_amf(settings)
    elif selected_encoder in (EncoderType.QSV_H264, EncoderType.QSV_HEVC):
        _configure_qsv(settings)
    elif selected_encoder in (EncoderType.X264, EncoderType.X265):
        _configure_software_encoder(settings)
    
    logger.info(f"Geselecteerde encoder: {selected_encoder.value}")
    return settings


def _configure_nvenc(settings: Dict, vram_mb: int) -> None:
    """
    Configureer NVENC-specifieke instellingen.
    
    Args:
        settings: Huidige instellingen
        vram_mb: VRAM in MB
    """
    settings["output"]["rate_control"] = "CQP"
    settings["output"]["profile"] = "high"
    settings["output"]["keyint"] = 2
    
    # Pas CQP en preset aan op basis van VRAM
    if vram_mb >= 16000:  # RTX 4080+
        settings["output"]["cqp"] = 16
        settings["output"]["preset"] = "p7"
    elif vram_mb >= 8000:  # RTX 3070+
        settings["output"]["cqp"] = 18
        settings["output"]["preset"] = "p6"
    elif vram_mb >= 4000:  # RTX 3060, etc.
        settings["output"]["cqp"] = 20
        settings["output"]["preset"] = "p5"
    else:
        settings["output"]["cqp"] = 22
        settings["output"]["preset"] = "p4"
    
    logger.debug(f"NVENC configured: CQP={settings['output']['cqp']}, preset={settings['output']['preset']}")


def _configure_amf(settings: Dict) -> None:
    """Configureer AMF-specifieke instellingen voor AMD GPU's."""
    settings["output"]["rate_control"] = "CQP"
    settings["output"]["cqp"] = 20
    settings["output"]["preset"] = "balanced"
    settings["output"]["profile"] = "high"
    settings["output"]["keyint"] = 2
    logger.debug(f"AMF configured: CQP=20, preset=balanced")


def _configure_qsv(settings: Dict) -> None:
    """Configureer Quick Sync-specifieke instellingen voor Intel."""
    settings["output"]["rate_control"] = "CBR"
    settings["output"]["cqp"] = None
    settings["output"]["bitrate"] = 25000
    settings["output"]["preset"] = "balanced"
    settings["output"]["profile"] = "high"
    settings["output"]["keyint"] = 2
    logger.debug(f"QSV configured: CBR=25Mbps, preset=balanced")


def _configure_software_encoder(settings: Dict) -> None:
    """Configureer software encoder (x264/x265) instellingen."""
    settings["output"]["rate_control"] = "CRF"
    settings["output"]["cqp"] = 18
    settings["output"]["preset"] = "slow"
    settings["output"]["profile"] = "high"
    settings["output"]["keyint"] = 2
    logger.debug(f"Software encoder configured: CRF=18, preset=slow")


def _adjust_for_ram(settings: Dict, ram: Dict) -> Dict:
    """
    Pas instellingen aan op basis van beschikbaar RAM.
    
    Args:
        settings: Huidige instellingen
        ram: RAM-informatie
        
    Returns:
        Bijgewerkte instellingen
    """
    total_gb = ram.get("total_gb", 0)
    
    if total_gb < 8:
        # Te weinig RAM voor 4K
        logger.warning(f"Slechts {total_gb}GB RAM - verlaag naar 1080p30")
        settings["video"]["base_res"] = "1920x1080"
        settings["video"]["output_res"] = "1920x1080"
        settings["video"]["fps"] = 30
        if settings["output"]["encoder"] == EncoderType.X264:
            settings["output"]["preset"] = "ultrafast"
    elif total_gb < 16:
        # Beperkte RAM, verlaag FPS
        if settings["video"].get("fps", 60) > 30:
            logger.info(f"{total_gb}GB RAM - verlaag FPS naar 30")
            settings["video"]["fps"] = 30
    
    return settings


def _apply_user_preferences(settings: Dict, preferences: Dict) -> Dict:
    """
    Pas gebruikersvoorkeuren toe op de instellingen.
    
    Args:
        settings: Huidige instellingen
        preferences: Gebruikersvoorkeuren
        
    Returns:
        Bijgewerkte instellingen
    """
    # Resolutie voorkeur
    if "target_resolution" in preferences:
        res = preferences["target_resolution"]
        settings["video"]["base_res"] = res
        settings["video"]["output_res"] = res
        logger.info(f"Gebruikersvoorkeur resolutie: {res}")
    
    # FPS voorkeur
    if "target_fps" in preferences:
        fps = preferences["target_fps"]
        settings["video"]["fps"] = fps
        logger.info(f"Gebruikersvoorkeur FPS: {fps}")
    
    # Encoder voorkeur
    if "encoder" in preferences:
        enc = preferences["encoder"]
        try:
            settings["output"]["encoder"] = EncoderType(enc)
            logger.info(f"Gebruikersvoorkeur encoder: {enc}")
        except ValueError:
            logger.warning(f"Ongeldige encoder voorkeur: {enc}")
    
    # Formaat voorkeur
    if "record_format" in preferences:
        fmt = preferences["record_format"]
        settings["output"]["format"] = fmt
        logger.info(f"Gebruikersvoorkeur formaat: {fmt}")
    
    return settings


def validate_settings(settings: Dict) -> tuple:
    """
    Valideer de berekende instellingen.
    
    Args:
        settings: Te valideren instellingen
        
    Returns:
        Tuple (is_geldig, foutmeldingen)
    """
    errors = []
    
    # Video-sectie
    video = settings.get("video", {})
    if "base_res" not in video:
        errors.append("Video base_res ontbreekt")
    if "output_res" not in video:
        errors.append("Video output_res ontbreekt")
    if "fps" not in video:
        errors.append("Video fps ontbreekt")
    elif not isinstance(video["fps"], int) or not (1 <= video["fps"] <= 240):
        errors.append(f"Ongeldige FPS: {video.get('fps')}")
    
    # Output-sectie
    output = settings.get("output", {})
    if "encoder" not in output:
        errors.append("Output encoder ontbreekt")
    if "rate_control" not in output:
        errors.append("Output rate_control ontbreekt")
    
    # Check CQP/bitrate afhankelijk van rate control
    rc = output.get("rate_control", "").upper()
    if rc in ("CQP", "CRF") and "cqp" not in output:
        errors.append(f"Output cqp ontbreekt bij rate_control={rc}")
    if rc == "CBR" and "bitrate" not in output:
        errors.append(f"Output bitrate ontbreekt bij rate_control=CBR")
    
    # Audio-sectie
    audio = settings.get("audio", {})
    if "sample_rate" not in audio:
        errors.append("Audio sample_rate ontbreekt")
    if "num_tracks" not in audio:
        errors.append("Audio num_tracks ontbreekt")
    elif not (1 <= audio["num_tracks"] <= MAX_AUDIO_TRACKS):
        errors.append(f"Ongeldig aantal audiosporen: {audio['num_tracks']}")
    
    is_valid = len(errors) == 0
    if not is_valid:
        logger.warning(f"Validatie fouten: {errors}")
    
    return is_valid, errors


def _estimate_file_size(settings: Dict) -> float:
    """
    Schat de bestandsgrootte per uur op basis van instellingen.
    
    Args:
        settings: OBS-instellingen
        
    Returns:
        Geschatte grootte in GB per uur
    """
    output = settings.get("output", {})
    rc = output.get("rate_control", "CQP").upper()
    
    if rc == "CBR":
        # Bij CBR is het eenvoudig: bitrate * tijd
        bitrate_kbps = output.get("bitrate", 25000)  # kbps
        # 25 Mbps = 25,000 kbps
        # Per uur: 25,000 kbps * 3600s / 8 / 1024 / 1024 = ~10.7 GB
        size_gb = (bitrate_kbps * 3600) / 8 / 1024 / 1024
    else:
        # Bij CQP/CRF is het afhankelijk van content-complexiteit
        # Gebruik een vuistregel op basis van resolutie en CQP-waarde
        cqp = output.get("cqp", 20)
        res = settings.get("video", {}).get("output_res", "3840x2160")
        fps = settings.get("video", {}).get("fps", 60)
        
        # Parse resolutie
        try:
            width, height = map(int, res.split("x"))
            pixels = width * height
        except (ValueError, AttributeError):
            pixels = 3840 * 2160
        
        # Basis grootte voor 4K60 bij CQP 20 = ~3 GB/uur
        # Hoger CQP = kleiner bestand, lager CQP = groter bestand
        base_size_4k60 = 3.0  # GB/uur
        cqp_factor = (20 / max(cqp, 1))  # CQP 16 = 1.25x groter, CQP 24 = 0.83x kleiner
        
        # Resolutie factor
        res_factor = pixels / (3840 * 2160)
        
        # FPS factor
        fps_factor = fps / 60.0
        
        size_gb = base_size_4k60 * cqp_factor * res_factor * fps_factor
    
    # Voeg audio-toeslag toe (~100 MB/uur per spoor)
    num_tracks = settings.get("audio", {}).get("num_tracks", 3)
    audio_size = num_tracks * 0.1  # 100 MB per spoor
    
    total_gb = size_gb + audio_size
    logger.debug(f"Geschatte bestandsgrootte: {total_gb:.2f} GB/uur")
    
    return round(total_gb, 2)


def generate_settings_summary(settings: Dict) -> str:
    """
    Genereer een leesbare samenvatting van de instellingen.
    
    Args:
        settings: OBS-instellingen
        
    Returns:
        Geformatteerde samenvatting
    """
    video = settings.get("video", {})
    output = settings.get("output", {})
    audio = settings.get("audio", {})
    profile = settings.get("profile", {})
    
    summary = []
    summary.append(f"Hardware-profiel: {profile.get('description', 'Onbekend')}")
    summary.append("")
    summary.append("Video:")
    summary.append(f"  Basisresolutie:    {video.get('base_res', 'N/A')}")
    summary.append(f"  Outputresolutie:   {video.get('output_res', 'N/A')}")
    summary.append(f"  FPS:               {video.get('fps', 'N/A')}")
    summary.append(f"  Schaalfilter:      {video.get('downscale_filter', 'N/A')}")
    summary.append("")
    summary.append("Encoder:")
    summary.append(f"  Encoder:           {output.get('encoder', 'N/A')}")
    summary.append(f"  Rate Control:      {output.get('rate_control', 'N/A')}")
    
    if output.get("cqp") is not None:
        summary.append(f"  CQP-waarde:        {output['cqp']}")
    if output.get("bitrate") is not None:
        summary.append(f"  Bitrate:           {output['bitrate']} kbps")
    
    summary.append(f"  Preset:            {output.get('preset', 'N/A')}")
    summary.append(f"  Profiel:           {output.get('profile', 'N/A')}")
    summary.append(f"  Keyframe:          {output.get('keyint', 'N/A')} seconden")
    summary.append(f"  Formaat:           {output.get('format', 'N/A').upper()}")
    summary.append("")
    summary.append("Audio:")
    summary.append(f"  Sample rate:       {audio.get('sample_rate', 'N/A')} Hz")
    summary.append(f"  Kanalen:           {audio.get('channels', 'N/A')}")
    summary.append(f"  Audiosporen:       {audio.get('num_tracks', 'N/A')}")
    summary.append(f"    - {', '.join(audio.get('track_names', []))}")
    summary.append("")
    summary.append(f"Geschatte bestandsgrootte: ~{settings.get('estimated_size_gb_per_hour', '?')} GB per uur")
    
    return "\n".join(summary)
