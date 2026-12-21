"""
Constanten en hardware-profielen voor OBS 4K Optimizer.

Alle OBS-configuratie sleutels en waarden in deze module zijn gebaseerd op de
OBS Studio broncode (AdvancedOutput.cpp, OBSBasicSettings.cpp, config-file.c,
obs-nvenc, obs-ffmpeg/texture-amf.cpp, obs-qsv11, obs-x264).
"""

from enum import Enum
from typing import Dict, List, Tuple

# === Versie en applicatie-info ===
APP_NAME = "OBS 4K Optimizer"
APP_VERSION = "1.0.0"
APP_AUTHOR = "OBS 4K Optimizer Team"
REPO_URL = "https://github.com/metronoom82/obs-optimal"

# === Naam van het eigen profiel / scene-collectie ===
TARGET_PROFILE_NAME = "4K Optimizer"
TARGET_SCENE_COLLECTION_NAME = "4K Optimizer"

# === OBS Configuratie-paden (relatief t.o.v. %APPDATA%/obs-studio) ===
OBS_CONFIG_DIR = "obs-studio"
OBS_BASIC_DIR = "basic"
OBS_PROFILES_DIR = "profiles"
OBS_SCENES_DIR = "scenes"
OBS_BASIC_INI = "basic.ini"
OBS_SERVICE_JSON = "service.json"
OBS_RECORD_ENCODER_JSON = "recordEncoder.json"
OBS_STREAM_ENCODER_JSON = "streamEncoder.json"

# === Encoder-constanten (alleen echte in OBS aanwezige encoders; geen x265) ===
class EncoderType(str, Enum):
    """Beschikbare encoder-typen (interne tool-sleutels)."""
    NVENC_H264 = "nvenc_h264"
    NVENC_HEVC = "nvenc_hevc"
    NVENC_AV1 = "nvenc_av1"
    AMF_H264 = "amf_h264"
    AMF_HEVC = "amf_hevc"
    QSV_H264 = "qsv_h264"
    QSV_HEVC = "qsv_hevc"
    X264 = "x264"


# Mapping interne EncoderType (.value string) -> exact OBS encoder ID
# Geverifieerd tegen obsproject/obs-studio:
# - plugins/obs-nvenc/nvenc.c: obs_nvenc_h264_tex, obs_nvenc_hevc_tex, obs_nvenc_av1_tex
# - plugins/obs-ffmpeg/texture-amf.cpp: h264_texture_amf, h265_texture_amf
# - plugins/obs-qsv11/obs-qsv11.c: obs_qsv11_v2, obs_qsv11_hevc (obs_qsv11 is deprecated v1)
# - plugins/obs-x264/obs-x264-plugin-main.c: obs_x264
ENCODER_OBS_IDS: Dict[str, str] = {
    EncoderType.NVENC_H264.value: "obs_nvenc_h264_tex",
    EncoderType.NVENC_HEVC.value: "obs_nvenc_hevc_tex",
    EncoderType.NVENC_AV1.value: "obs_nvenc_av1_tex",
    EncoderType.AMF_H264.value: "h264_texture_amf",
    EncoderType.AMF_HEVC.value: "h265_texture_amf",
    EncoderType.QSV_H264.value: "obs_qsv11_v2",
    EncoderType.QSV_HEVC.value: "obs_qsv11_hevc",
    EncoderType.X264.value: "obs_x264",
}

# Omgekeerde mapping OBS encoder ID -> interne EncoderType (.value)
# Inclusief een paar veelgebruikte legacy/variant IDs voor herkenning in bestaande profielen.
OBS_ENCODER_TO_TYPE: Dict[str, str] = {
    **{v: k for k, v in ENCODER_OBS_IDS.items()},
    "jim_nvenc": EncoderType.NVENC_H264.value,
    "obs_qsv11": EncoderType.QSV_H264.value,
    "ffmpeg_nvenc": EncoderType.NVENC_H264.value,
}

VALID_OBS_REC_FORMATS: List[str] = [
    "flv",
    "mkv",
    "mp4",
    "mov",
    "hybrid_mp4",
    "hybrid_mov",
    "fragmented_mp4",
    "fragmented_mov",
    "mpegts",
    "hls",
]

VALID_SCALE_FILTERS: List[str] = ["bilinear", "area", "bicubic", "lanczos"]

VALID_CHANNEL_SETUPS: List[str] = ["Mono", "Stereo", "2.1", "4.0", "4.1", "5.1", "7.1"]

# === Hardware-profiel niveaus ===
class ProfileLevel(str, Enum):
    """Hardware-profiel niveaus."""
    ULTRA = "ultra"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    IGPU = "igpu"
    SOFTWARE = "software"


# === GPU-detectie mappings ===
NVIDIA_GPU_PROFILES: List[Tuple[str, ProfileLevel]] = [
    ("RTX 5090", ProfileLevel.ULTRA),
    ("RTX 5080", ProfileLevel.ULTRA),
    ("RTX 4090", ProfileLevel.ULTRA),
    ("RTX 4080", ProfileLevel.ULTRA),
    ("RTX 5070 TI", ProfileLevel.HIGH),
    ("RTX 5070", ProfileLevel.HIGH),
    ("RTX 4070 TI SUPER", ProfileLevel.HIGH),
    ("RTX 4070 TI", ProfileLevel.HIGH),
    ("RTX 4070 SUPER", ProfileLevel.HIGH),
    ("RTX 4070", ProfileLevel.HIGH),
    ("RTX 3080 TI", ProfileLevel.HIGH),
    ("RTX 3080", ProfileLevel.HIGH),
    ("RTX 4060 TI", ProfileLevel.HIGH),
    ("RTX 3070 TI", ProfileLevel.MEDIUM),
    ("RTX 3070", ProfileLevel.MEDIUM),
    ("RTX 5060 TI", ProfileLevel.MEDIUM),
    ("RTX 4060", ProfileLevel.MEDIUM),
    ("RTX 3060 TI", ProfileLevel.MEDIUM),
    ("RTX 3060", ProfileLevel.MEDIUM),
    ("RTX 5060", ProfileLevel.MEDIUM),
    ("RTX 3050", ProfileLevel.LOW),
    ("RTX 2070", ProfileLevel.LOW),
    ("RTX 2060", ProfileLevel.LOW),
    ("GTX 1660", ProfileLevel.LOW),
    ("GTX 1650", ProfileLevel.LOW),
    ("GTX 1080", ProfileLevel.LOW),
    ("GTX 1070", ProfileLevel.LOW),
    ("GTX 1060", ProfileLevel.LOW),
]

AMD_GPU_PROFILES: List[Tuple[str, ProfileLevel]] = [
    ("RX 7900 XTX", ProfileLevel.HIGH),
    ("RX 7900 XT", ProfileLevel.HIGH),
    ("RX 7800 XT", ProfileLevel.MEDIUM),
    ("RX 7700 XT", ProfileLevel.MEDIUM),
    ("RX 6800 XT", ProfileLevel.MEDIUM),
    ("RX 6800", ProfileLevel.MEDIUM),
    ("RX 6700 XT", ProfileLevel.MEDIUM),
    ("RX 6700", ProfileLevel.MEDIUM),
    ("RX 6650 XT", ProfileLevel.MEDIUM),
    ("RX 6600 XT", ProfileLevel.MEDIUM),
    ("RX 6600", ProfileLevel.MEDIUM),
    ("RX 7600", ProfileLevel.MEDIUM),
    ("RX 580", ProfileLevel.LOW),
    ("RX 570", ProfileLevel.LOW),
    ("RX 560", ProfileLevel.LOW),
    ("VEGA", ProfileLevel.LOW),
]

INTEL_GPU_PROFILES: List[Tuple[str, ProfileLevel]] = [
    ("ARC A770", ProfileLevel.MEDIUM),
    ("ARC A750", ProfileLevel.MEDIUM),
    ("ARC A580", ProfileLevel.LOW),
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

# === Profiel-instellingen (basis per niveau) ===
# Encoder-specifieke preset/kwaliteit komt uit ENCODER_TIER_SETTINGS (hieronder)
# zodat CQP / CRF / ICQ / icq_quality / target_usage ALTIJD bij de encoder passen.
PROFILE_SETTINGS: Dict[ProfileLevel, Dict] = {
    ProfileLevel.ULTRA: {
        "video": {
            "base_res": "3840x2160",
            "output_res": "3840x2160",
            "fps": 60,
            "downscale_filter": "lanczos",
        },
        "output": {"encoder": EncoderType.NVENC_HEVC.value, "format": "mkv"},
        "audio": {
            "sample_rate": 48000,
            "channels": 2,
            "track_names": ["Microfoon", "Systeemgeluid", "Mix"],
            "include_mix": True,
        },
        "description": "Ultra — high-end GPU (4K60, hoge kwaliteit, ruime presets)",
        "estimated_size_gb_per_hour": 25.0,
    },
    ProfileLevel.HIGH: {
        "video": {
            "base_res": "3840x2160",
            "output_res": "3840x2160",
            "fps": 60,
            "downscale_filter": "lanczos",
        },
        "output": {"encoder": EncoderType.NVENC_H264.value, "format": "mkv"},
        "audio": {
            "sample_rate": 48000,
            "channels": 2,
            "track_names": ["Microfoon", "Systeemgeluid", "Mix"],
            "include_mix": True,
        },
        "description": "High — sterke dedicated GPU (4K60)",
        "estimated_size_gb_per_hour": 22.0,
    },
    ProfileLevel.MEDIUM: {
        "video": {
            "base_res": "3840x2160",
            "output_res": "3840x2160",
            "fps": 60,
            "downscale_filter": "lanczos",
        },
        "output": {"encoder": EncoderType.NVENC_H264.value, "format": "mkv"},
        "audio": {
            "sample_rate": 48000,
            "channels": 2,
            "track_names": ["Microfoon", "Systeemgeluid", "Mix"],
            "include_mix": True,
        },
        "description": "Medium — mainstream dedicated GPU (4K60 met gebalanceerde kwaliteit)",
        "estimated_size_gb_per_hour": 17.5,
    },
    ProfileLevel.LOW: {
        "video": {
            "base_res": "3840x2160",
            "output_res": "3840x2160",
            "fps": 30,
            "downscale_filter": "lanczos",
        },
        "output": {"encoder": EncoderType.NVENC_H264.value, "format": "mkv"},
        "audio": {
            "sample_rate": 48000,
            "channels": 2,
            "track_names": ["Microfoon", "Systeemgeluid", "Mix"],
            "include_mix": True,
        },
        "description": "Low — instap dedicated GPU (4K30 om belasting beheersbaar te houden)",
        "estimated_size_gb_per_hour": 5.0,
    },
    ProfileLevel.IGPU: {
        "video": {
            "base_res": "3840x2160",
            "output_res": "2560x1440",
            "fps": 30,
            "downscale_filter": "bicubic",
        },
        "output": {"encoder": EncoderType.QSV_H264.value, "format": "mkv"},
        "audio": {
            "sample_rate": 48000,
            "channels": 2,
            "track_names": ["Microfoon", "Systeemgeluid", "Mix"],
            "include_mix": True,
        },
        "description": "iGPU — geïntegreerde grafische kaart (1440p30 output, 4K canvas)",
        "estimated_size_gb_per_hour": 5.5,
    },
    ProfileLevel.SOFTWARE: {
        "video": {
            "base_res": "1920x1080",
            "output_res": "1920x1080",
            "fps": 30,
            "downscale_filter": "bilinear",
        },
        "output": {"encoder": EncoderType.X264.value, "format": "mkv"},
        "audio": {
            "sample_rate": 48000,
            "channels": 2,
            "track_names": ["Microfoon", "Systeemgeluid", "Mix"],
            "include_mix": True,
        },
        "description": "Software — x264 op de CPU (1080p30 om frame-drops te voorkomen)",
        "estimated_size_gb_per_hour": 3.5,
    },
}

# Preset / kwaliteit per profielniveau EN encoder-familie.
# OBS IDs en keys (broncode):
# - NVENC (obs_nvenc_h264_tex / _hevc_tex / _av1_tex): rate_control="CQP", cqp, preset "p1".."p7",
#   profile "high" (h264) of "main" (hevc/av1), keyint_sec.
# - AMF (h264_texture_amf / h265_texture_amf): rate_control="CQP", cqp, preset "quality"/"balanced"/"speed",
#   keyint_sec. profile ALLEEN bij h264 ("high"), NIET bij h265_texture_amf.
# - QSV (obs_qsv11_v2 / obs_qsv11_hevc): rate_control="ICQ", icq_quality (1..51), target_usage "TU1".."TU7",
#   keyint_sec, profile "high" (h264) / "main" (hevc).
# - x264 (obs_x264): rate_control="CRF", crf (0..51), preset x264-namen, profile="high", keyint_sec.
ENCODER_TIER_SETTINGS: Dict[str, Dict[str, Dict]] = {
    "nvenc": {
        "ultra": {"rate_control": "CQP", "cqp": 16, "preset": "p5", "keyint_sec": 2},
        "high": {"rate_control": "CQP", "cqp": 18, "preset": "p5", "keyint_sec": 2},
        "medium": {"rate_control": "CQP", "cqp": 20, "preset": "p4", "keyint_sec": 2},
        "low": {"rate_control": "CQP", "cqp": 22, "preset": "p4", "keyint_sec": 2},
        "igpu": {"rate_control": "CQP", "cqp": 23, "preset": "p4", "keyint_sec": 2},
        "software": {"rate_control": "CQP", "cqp": 23, "preset": "p3", "keyint_sec": 2},
    },
    "amf": {
        "ultra": {"rate_control": "CQP", "cqp": 17, "preset": "quality", "keyint_sec": 2},
        "high": {"rate_control": "CQP", "cqp": 19, "preset": "quality", "keyint_sec": 2},
        "medium": {"rate_control": "CQP", "cqp": 21, "preset": "balanced", "keyint_sec": 2},
        "low": {"rate_control": "CQP", "cqp": 22, "preset": "balanced", "keyint_sec": 2},
        "igpu": {"rate_control": "CQP", "cqp": 23, "preset": "speed", "keyint_sec": 2},
        "software": {"rate_control": "CQP", "cqp": 23, "preset": "speed", "keyint_sec": 2},
    },
    "qsv": {
        "ultra": {"rate_control": "ICQ", "icq_quality": 20, "target_usage": "TU4", "keyint_sec": 2},
        "high": {"rate_control": "ICQ", "icq_quality": 21, "target_usage": "TU4", "keyint_sec": 2},
        "medium": {"rate_control": "ICQ", "icq_quality": 23, "target_usage": "TU4", "keyint_sec": 2},
        "low": {"rate_control": "ICQ", "icq_quality": 24, "target_usage": "TU5", "keyint_sec": 2},
        "igpu": {"rate_control": "ICQ", "icq_quality": 25, "target_usage": "TU5", "keyint_sec": 2},
        "software": {"rate_control": "ICQ", "icq_quality": 24, "target_usage": "TU5", "keyint_sec": 2},
    },
    "x264": {
        "ultra": {"rate_control": "CRF", "crf": 18, "preset": "veryfast", "keyint_sec": 2},
        "high": {"rate_control": "CRF", "crf": 19, "preset": "veryfast", "keyint_sec": 2},
        "medium": {"rate_control": "CRF", "crf": 20, "preset": "veryfast", "keyint_sec": 2},
        "low": {"rate_control": "CRF", "crf": 22, "preset": "superfast", "keyint_sec": 2},
        "igpu": {"rate_control": "CRF", "crf": 22, "preset": "superfast", "keyint_sec": 2},
        "software": {"rate_control": "CRF", "crf": 20, "preset": "veryfast", "keyint_sec": 2},
    },
}

# === Encoder-prioriteit per vendor ===
# H.264 staat voorop omdat vrijwel elke editor (Premiere, Resolve, Shotcut, VLC) het direct
# afspeelt/importeert. HEVC/AV1 kunnen in het dashboard expliciet worden gekozen.
VENDOR_ENCODER_PRIORITY: Dict[str, List[EncoderType]] = {
    "NVIDIA": [
        EncoderType.NVENC_H264,
        EncoderType.NVENC_HEVC,
        EncoderType.NVENC_AV1,
    ],
    "AMD": [
        EncoderType.AMF_H264,
        EncoderType.AMF_HEVC,
    ],
    "INTEL": [
        EncoderType.QSV_H264,
        EncoderType.QSV_HEVC,
    ],
    "SOFTWARE": [EncoderType.X264],
}

# === Minimum systeemvereisten ===
MIN_RAM_GB = 8
MIN_CPU_CORES = 4
RECOMMENDED_RAM_4K_GB = 16

# === Audio-configuratie ===
MAX_AUDIO_TRACKS = 6
DEFAULT_TRACK_NAMES = ["Microfoon", "Systeemgeluid", "Mix"]
DEFAULT_TRACK_BITRATE_KBPS = 192

# Bron-ID's (OBS source `id` in scene-JSON) voor routing in de scene-collectie-KOPIE:
MIC_SOURCE_IDS = {
    "wasapi_input_capture",
    "coreaudio_input_capture",
    "pulse_input_capture",
    "alsa_input_capture",
}

DESKTOP_SOURCE_IDS = {
    "wasapi_output_capture",
    "wasapi_process_output_capture",
    "coreaudio_output_capture",
    "pulse_output_capture",
    "pulse_output",
}

# Top-level globale audioobjecten in OBS scene-collectie JSON
# (OBSBasic_SceneCollections.cpp: LoadAudioDevice: Desktop1/2 -> channels 1/2, Aux1..4 -> channels 3..6,
# AuxAudioDevice1..4 zijn in OBS de Microfoon/Aux-apparaten!).
DESKTOP_GLOBAL_KEYS = ("DesktopAudioDevice1", "DesktopAudioDevice2")
MIC_GLOBAL_KEYS = ("AuxAudioDevice1", "AuxAudioDevice2", "AuxAudioDevice3", "AuxAudioDevice4")

# === WebSocket-instellingen ===
OBS_WEBSOCKET_DEFAULT_HOST = "localhost"
OBS_WEBSOCKET_DEFAULT_PORT = 4455
OBS_WEBSOCKET_TIMEOUT = 10

# === Logging-instellingen ===
LOG_FILE_NAME = "obs_optimizer.log"
LOG_MAX_BYTES = 1024 * 1024
LOG_BACKUP_COUNT = 5
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

# === CLI-kleuren (ANSI escape codes) ===
class Colors:
    """ANSI-kleuren voor CLI-output."""
    HEADER = "\033[96m"
    SUCCESS = "\033[92m"
    WARNING = "\033[93m"
    ERROR = "\033[91m"
    INFO = "\033[97m"
    ACCENT = "\033[95m"
    BOLD = "\033[1m"
    UNDERLINE = "\033[4m"
    RESET = "\033[0m"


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


ERROR_MESSAGES: Dict[str, str] = {
    ErrorCode.OBS_NOT_FOUND: "OBS Studio is niet gevonden. Installeer OBS Studio eerst.",
    ErrorCode.OBS_NOT_INITIALIZED: (
        "OBS Studio is nog niet gestart (of configuratiemap ontbreekt). "
        "Start OBS minimaal één keer en sluit het daarna volledig af."
    ),
    ErrorCode.NO_WRITE_PERMISSION: (
        "Geen schrijfrechten op OBS-configuratiemap. Controleer je gebruikersrechten."
    ),
    ErrorCode.FFMPEG_NOT_FOUND: "ffmpeg is niet gevonden (optionele detectiemethode overgeslagen).",
    ErrorCode.NO_GPU_DETECTED: "Geen GPU gedetecteerd. Gebruik software-encoder (x264).",
    ErrorCode.INSUFFICIENT_RAM: "Onvoldoende RAM (<8GB). 4K-opnames worden niet aanbevolen.",
    ErrorCode.WEBSOCKET_FAILED: "WebSocket-verbinding mislukt (optioneel). Bestanden kunnen offline.",
    ErrorCode.CONFIG_CORRUPT: "Configuratie is corrupt. Eerdere configuratie wordt hersteld.",
    ErrorCode.OBS_RUNNING: (
        "OBS Studio is actief (obs64.exe / obs32.exe). Sluit OBS volledig af voordat je "
        "configuraties toepast of terugzet. Er wordt niets weggeschreven zolang OBS draait."
    ),
    ErrorCode.BACKUP_FAILED: "Back-up maken is mislukt. Er is niets aan OBS gewijzigd.",
}

# Echte OBS INI-sleutels in basic.ini (encoder rate_control/cqp/preset etc. staan in
# recordEncoder.json, NIET in basic.ini!). Wordt alleen ter informatie geëxporteerd.
OBS_INI_MAPPING = {
    "video": {
        "base_res": ("Video", "BaseCX", "BaseCY"),
        "output_res": ("Video", "OutputCX", "OutputCY"),
        "fps": ("Video", "FPSCommon"),  # samen met FPSType=0
        "downscale_filter": ("Video", "ScaleType"),
    },
    "output": {
        "mode": ("Output", "Mode"),
        "rec_type": ("AdvOut", "RecType"),
        "encoder": ("AdvOut", "RecEncoder"),
        "format": ("AdvOut", "RecFormat2"),
        "tracks": ("AdvOut", "RecTracks"),
    },
    "audio": {
        "sample_rate": ("Audio", "SampleRate"),
        "channels": ("Audio", "ChannelSetup"),
    },
}
