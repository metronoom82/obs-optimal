"""
Constants en hardware-profiel database voor OBS 4K Optimizer.

Bevat alle vooraf gedefinieerde hardware-profielen, encoder-mappings,
en configuratie-constanten die door de hele applicatie gebruikt worden.
"""

from enum import Enum
from typing import Dict, List, Tuple

# === Versie en applicatie-info ===
APP_NAME = "OBS 4K Optimizer"
APP_VERSION = "1.0.0"
APP_AUTHOR = "OBS 4K Optimizer Team"

# === OBS Configuratie-paden ===
OBS_CONFIG_DIR = "obs-studio"
OBS_BASIC_DIR = "basic"
OBS_PROFILES_DIR = "profiles"
OBS_SCENES_DIR = "scenes"
OBS_BASIC_INI = "basic.ini"
OBS_RECORD_INI = "record.ini"
OBS_SERVICE_JSON = "service.json"

# === Encoder-constanten ===
class EncoderType(str, Enum):
    """Beschikbare encoder-typen."""
    NVENC_H264 = "nvenc_h264"
    NVENC_HEVC = "nvenc_hevc"
    NVENC_AV1 = "nvenc_av1"
    AMF_H264 = "amf_h264"
    AMF_HEVC = "amf_hevc"
    QSV_H264 = "qsv_h264"
    QSV_HEVC = "qsv_hevc"
    X264 = "x264"
    X265 = "x265"
    SVT_AV1 = "svt_av1"

# === Hardware-profiel niveaus ===
class ProfileLevel(str, Enum):
    """Hardware-profiel niveaus."""
    ULTRA = "ultra"       # RTX 4080+, 32GB+ RAM, 16+ cores
    HIGH = "high"         # RTX 3070-4070, 16GB+ RAM, 12+ cores
    MEDIUM = "medium"     # RTX 3060, RX 6700+, 16GB RAM, 8+ cores
    LOW = "low"           # GTX 1660, RTX 3050, RX 580, 8GB+ RAM
    IGPU = "igpu"         # Intel UHD/Xe, AMD Vega, 8GB+ RAM
    SOFTWARE = "software" # Geen hardware encoder, 8GB+ RAM

# === GPU-detectie mappings ===
# NVIDIA GPU's - mapping van naam-snippet naar profiel
NVIDIA_GPU_PROFILES: List[Tuple[str, ProfileLevel]] = [
    # Ultra profiel (RTX 4080+, 16GB+ VRAM)
    ("RTX 5090", ProfileLevel.ULTRA),
    ("RTX 5080", ProfileLevel.ULTRA),
    ("RTX 4090", ProfileLevel.ULTRA),
    ("RTX 4080", ProfileLevel.ULTRA),
    ("RTX 4080 SUPER", ProfileLevel.ULTRA),
    
    # High profiel (RTX 3070-4070, 5070, 8-16GB VRAM)
    ("RTX 5070 TI", ProfileLevel.HIGH),
    ("RTX 5070", ProfileLevel.HIGH),
    ("RTX 4070 TI", ProfileLevel.HIGH),
    ("RTX 4070", ProfileLevel.HIGH),
    ("RTX 4070 SUPER", ProfileLevel.HIGH),
    ("RTX 4060 TI", ProfileLevel.HIGH),
    ("RTX 3080", ProfileLevel.HIGH),
    ("RTX 3080 TI", ProfileLevel.HIGH),
    ("RTX 3070", ProfileLevel.MEDIUM),
    ("RTX 3070 TI", ProfileLevel.MEDIUM),
    
    # Medium profiel (RTX 3060, 8-12GB VRAM)
    ("RTX 4060", ProfileLevel.MEDIUM),
    ("RTX 3060 TI", ProfileLevel.MEDIUM),
    ("RTX 3060", ProfileLevel.MEDIUM),
    ("RTX 3050", ProfileLevel.LOW),
    
    # Low profiel (GTX 1660, 4-6GB VRAM)
    ("GTX 1660", ProfileLevel.LOW),
    ("GTX 1650", ProfileLevel.LOW),
    ("GTX 1080", ProfileLevel.LOW),
    ("GTX 1070", ProfileLevel.LOW),
    ("GTX 1060", ProfileLevel.LOW),
    ("RTX 2060", ProfileLevel.LOW),
    ("RTX 2070", ProfileLevel.LOW),
]

# AMD GPU's - mapping van naam-snippet naar profiel
AMD_GPU_PROFILES: List[Tuple[str, ProfileLevel]] = [
    # High profiel
    ("RX 7900 XTX", ProfileLevel.HIGH),
    ("RX 7900 XT", ProfileLevel.HIGH),
    ("RX 7800 XT", ProfileLevel.MEDIUM),
    ("RX 7700 XT", ProfileLevel.MEDIUM),
    ("RX 6800 XT", ProfileLevel.MEDIUM),
    ("RX 6700 XT", ProfileLevel.MEDIUM),
    ("RX 6650 XT", ProfileLevel.MEDIUM),
    ("RX 6600", ProfileLevel.MEDIUM),
    ("RX 580", ProfileLevel.LOW),
    ("RX 570", ProfileLevel.LOW),
    ("RX 560", ProfileLevel.LOW),
    ("VEGA", ProfileLevel.LOW),
]

# Intel GPU's - mapping van naam-snippet naar profiel
INTEL_GPU_PROFILES: List[Tuple[str, ProfileLevel]] = [
    ("ARC A770", ProfileLevel.MEDIUM),
    ("ARC A750", ProfileLevel.MEDIUM),
    ("ARC A380", ProfileLevel.LOW),
    ("UHD 770", ProfileLevel.IGPU),
    ("UHD 750", ProfileLevel.IGPU),
    ("UHD 730", ProfileLevel.IGPU),
    ("UHD 710", ProfileLevel.IGPU),
    ("IRIS XE", ProfileLevel.IGPU),
    ("HD 630", ProfileLevel.IGPU),
    ("HD 620", ProfileLevel.IGPU),
    ("HD 530", ProfileLevel.IGPU),
]

# === Profiel-instellingen ===
# Definieert voor elk profiel de optimale OBS-instellingen
PROFILE_SETTINGS: Dict[ProfileLevel, Dict] = {
    ProfileLevel.ULTRA: {
        "video": {
            "base_res": "3840x2160",
            "output_res": "3840x2160",
            "fps": 60,
            "downscale_filter": "Lanczos",
        },
        "output": {
            "encoder": EncoderType.NVENC_HEVC,
            "rate_control": "CQP",
            "cqp": 16,
            "preset": "p7",
            "profile": "high",
            "keyint": 2,
            "format": "mkv",
        },
        "audio": {
            "sample_rate": 48000,
            "channels": 2,
            "num_tracks": 3,
            "track_names": ["Microfoon", "Systeemgeluid", "Mix"],
        },
        "description": "Ultra - RTX 4080/4090, 32GB+ RAM",
        "estimated_size_gb_per_hour": 4.5,
    },
    ProfileLevel.HIGH: {
        "video": {
            "base_res": "3840x2160",
            "output_res": "3840x2160",
            "fps": 60,
            "downscale_filter": "Lanczos",
        },
        "output": {
            "encoder": EncoderType.NVENC_H264,
            "rate_control": "CQP",
            "cqp": 18,
            "preset": "p6",
            "profile": "high",
            "keyint": 2,
            "format": "mkv",
        },
        "audio": {
            "sample_rate": 48000,
            "channels": 2,
            "num_tracks": 3,
            "track_names": ["Microfoon", "Systeemgeluid", "Mix"],
        },
        "description": "High - RTX 3070-4070, 16GB+ RAM",
        "estimated_size_gb_per_hour": 3.5,
    },
    ProfileLevel.MEDIUM: {
        "video": {
            "base_res": "3840x2160",
            "output_res": "3840x2160",
            "fps": 60,
            "downscale_filter": "Lanczos",
        },
        "output": {
            "encoder": EncoderType.NVENC_H264,
            "rate_control": "CQP",
            "cqp": 20,
            "preset": "p5",
            "profile": "high",
            "keyint": 2,
            "format": "mkv",
        },
        "audio": {
            "sample_rate": 48000,
            "channels": 2,
            "num_tracks": 3,
            "track_names": ["Microfoon", "Systeemgeluid", "Mix"],
        },
        "description": "Medium - RTX 3060, RX 6700+, 16GB RAM",
        "estimated_size_gb_per_hour": 2.8,
    },
    ProfileLevel.LOW: {
        "video": {
            "base_res": "3840x2160",
            "output_res": "3840x2160",
            "fps": 30,
            "downscale_filter": "Lanczos",
        },
        "output": {
            "encoder": EncoderType.NVENC_H264,
            "rate_control": "CQP",
            "cqp": 22,
            "preset": "p4",
            "profile": "high",
            "keyint": 2,
            "format": "mkv",
        },
        "audio": {
            "sample_rate": 48000,
            "channels": 2,
            "num_tracks": 3,
            "track_names": ["Microfoon", "Systeemgeluid", "Mix"],
        },
        "description": "Low - GTX 1660, RTX 3050, RX 580, 8GB+ RAM",
        "estimated_size_gb_per_hour": 2.2,
    },
    ProfileLevel.IGPU: {
        "video": {
            "base_res": "3840x2160",
            "output_res": "2560x1440",  # Downscale naar 1440p voor iGPU
            "fps": 30,
            "downscale_filter": "Lanczos",
        },
        "output": {
            "encoder": EncoderType.QSV_H264,
            "rate_control": "CBR",
            "cqp": None,
            "bitrate": 25000,  # 25 Mbps voor CBR
            "preset": "balanced",
            "profile": "high",
            "keyint": 2,
            "format": "mkv",
        },
        "audio": {
            "sample_rate": 48000,
            "channels": 2,
            "num_tracks": 3,
            "track_names": ["Microfoon", "Systeemgeluid", "Mix"],
        },
        "description": "iGPU - Intel UHD/Xe, AMD Vega, 8GB+ RAM",
        "estimated_size_gb_per_hour": 11.25,  # CBR 25Mbps = ~11.25GB/uur
    },
    ProfileLevel.SOFTWARE: {
        "video": {
            "base_res": "1920x1080",  # 1080p voor software encoding
            "output_res": "1920x1080",
            "fps": 30,
            "downscale_filter": "Lanczos",
        },
        "output": {
            "encoder": EncoderType.X264,
            "rate_control": "CRF",
            "cqp": 18,
            "preset": "slow",
            "profile": "high",
            "keyint": 2,
            "format": "mkv",
        },
        "audio": {
            "sample_rate": 48000,
            "channels": 2,
            "num_tracks": 3,
            "track_names": ["Microfoon", "Systeemgeluid", "Mix"],
        },
        "description": "Software - Geen HW-encoder, 8GB+ RAM",
        "estimated_size_gb_per_hour": 1.8,
    },
}

# === Encoder-prioriteit voor vendor ===
# Definieert welke encoder geprefereerd wordt per GPU-vendor
VENDOR_ENCODER_PRIORITY: Dict[str, List[EncoderType]] = {
    "NVIDIA": [
        EncoderType.NVENC_AV1,
        EncoderType.NVENC_HEVC,
        EncoderType.NVENC_H264,
    ],
    "AMD": [
        EncoderType.AMF_H264,
        EncoderType.AMF_HEVC,
    ],
    "INTEL": [
        EncoderType.QSV_H264,
        EncoderType.QSV_HEVC,
    ],
    "SOFTWARE": [
        EncoderType.X264,
        EncoderType.X265,
    ],
}

# === Minimum systeemvereisten ===
MIN_RAM_GB = 8
MIN_CPU_CORES = 4
RECOMMENDED_RAM_4K_GB = 16

# === Audio-configuratie ===
MAX_AUDIO_TRACKS = 6
DEFAULT_TRACK_NAMES = ["Microfoon", "Systeemgeluid", "Mix"]

# === WebSocket-instellingen ===
OBS_WEBSOCKET_DEFAULT_HOST = "localhost"
OBS_WEBSOCKET_DEFAULT_PORT = 4455
OBS_WEBSOCKET_TIMEOUT = 10

# === Logging-instellingen ===
LOG_FILE_NAME = "obs_optimizer.log"
LOG_MAX_BYTES = 1024 * 1024  # 1MB
LOG_BACKUP_COUNT = 5
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

# === CLI-kleuren (ANSI escape codes) ===
class Colors:
    """ANSI-kleuren voor CLI-output."""
    HEADER = "\033[96m"      # Cyaan
    SUCCESS = "\033[92m"     # Groen
    WARNING = "\033[93m"     # Geel
    ERROR = "\033[91m"       # Rood
    INFO = "\033[97m"        # Wit
    ACCENT = "\033[95m"      # Magenta
    BOLD = "\033[1m"
    UNDERLINE = "\033[4m"
    RESET = "\033[0m"

# === Foutcodes ===
class ErrorCode:
    """Foutcodes voor de applicatie."""
    OBS_NOT_FOUND = "E001"
    OBS_NOT_INITIALIZED = "E002"
    NO_WRITE_PERMISSION = "E003"
    FFMPEG_NOT_FOUND = "E004"
    NO_GPU_DETECTED = "E005"
    INSUFFICIENT_RAM = "E006"
    WEBSOCKET_FAILED = "E007"
    CONFIG_CORRUPT = "E008"
    OBS_RUNNING = "E009"
    BACKUP_FAILED = "E010"

# === Foutcode-berichten ===
ERROR_MESSAGES: Dict[str, str] = {
    ErrorCode.OBS_NOT_FOUND: "OBS Studio is niet gevonden. Installeer OBS Studio eerst.",
    ErrorCode.OBS_NOT_INITIALIZED: "OBS Studio is nog niet gestart. Start OBS minimaal een keer.",
    ErrorCode.NO_WRITE_PERMISSION: "Geen schrijfrechten op OBS-configuratiemap. Start als administrator.",
    ErrorCode.FFMPEG_NOT_FOUND: "ffmpeg is niet gevonden. Encoder-detectie via fallback.",
    ErrorCode.NO_GPU_DETECTED: "Geen GPU gedetecteerd. Gebruik software-encoder (x264).",
    ErrorCode.INSUFFICIENT_RAM: "Onvoldoende RAM (<8GB). 4K-opnames worden niet aanbevolen.",
    ErrorCode.WEBSOCKET_FAILED: "WebSocket-verbinding mislukt. Gebruik handmatige configuratie.",
    ErrorCode.CONFIG_CORRUPT: "Configuratie is corrupt. Rollback wordt uitgevoerd.",
    ErrorCode.OBS_RUNNING: "OBS is actief. Sluit OBS voordat je doorgaat.",
    ErrorCode.BACKUP_FAILED: "Backup maken is mislukt. Configuratie wordt overgeslagen.",
}

# === OBS-configuratie sleutels ===
# Mapping van onze instellingen naar OBS INI-sleutels
OBS_INI_MAPPING = {
    "video": {
        "base_res": ("Video", "BaseCX", "BaseCY"),
        "output_res": ("Video", "OutputCX", "OutputCY"),
        "fps": ("Video", "FPSCommon"),
        "downscale_filter": ("Video", "ScaleType"),
    },
    "output": {
        "encoder": ("AdvOut", "RecEncoder"),
        "rate_control": ("AdvOut", "RecRateControl"),
        "cqp": ("AdvOut", "RecCQLevel"),
        "preset": ("AdvOut", "RecPreset"),
        "profile": ("AdvOut", "RecProfile"),
        "keyint": ("AdvOut", "RecKeyintSec"),
        "format": ("AdvOut", "RecFormat"),
        "bitrate": ("AdvOut", "RecBitrate"),
    },
    "audio": {
        "sample_rate": ("Audio", "SampleRate"),
        "channels": ("Audio", "ChannelSetup"),
    },
}
