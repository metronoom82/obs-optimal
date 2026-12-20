"""
Systeemscanner voor OBS 4K Optimizer.

Scant hardware (CPU, GPU, RAM), besturingssysteem, beschikbare encoders
en OBS-installatie om een volledig systeemprofiel op te bouwen.
"""

import os
import re
import platform
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import psutil

from constants import (
    EncoderType,
    ProfileLevel,
    NVIDIA_GPU_PROFILES,
    AMD_GPU_PROFILES,
    INTEL_GPU_PROFILES,
    MIN_RAM_GB,
    ErrorCode,
)
from logger import get_logger
from utils import (
    safe_subprocess_run,
    find_obs_executable,
    get_obs_config_dir,
    find_ffmpeg,
)

logger = get_logger()


def get_cpu_info() -> Dict:
    """
    Verkrijg CPU-informatie.
    
    Returns:
        Dictionary met:
            - name: CPU-modelnaam
            - physical_cores: Aantal fysieke cores
            - logical_cores: Aantal logische cores (threads)
            - architecture: Architectuur (x86_64, AMD64, etc.)
            - frequency_mhz: Huidige frequentie in MHz
            - max_frequency_mhz: Maximale frequentie in MHz
    """
    try:
        cpu_freq = psutil.cpu_freq()
        info = {
            "name": platform.processor() or "Onbekend",
            "physical_cores": psutil.cpu_count(logical=False) or 0,
            "logical_cores": psutil.cpu_count(logical=True) or 0,
            "architecture": platform.machine(),
            "frequency_mhz": round(cpu_freq.current, 0) if cpu_freq else 0,
            "max_frequency_mhz": round(cpu_freq.max, 0) if cpu_freq else 0,
        }
        
        # Probeer gedetailleerdere CPU-naam te krijgen via WMI op Windows
        if os.name == "nt":
            try:
                import wmi
                c = wmi.WMI()
                for processor in c.Win32_Processor():
                    info["name"] = processor.Name.strip()
                    break
            except ImportError:
                logger.debug("wmi module niet beschikbaar voor gedetailleerde CPU-info")
            except Exception as e:
                logger.debug(f"WMI CPU-detectie mislukt: {e}")
        
        logger.info(
            f"CPU gedetecteerd: {info['name']} "
            f"({info['physical_cores']} cores, {info['logical_cores']} threads)"
        )
        return info
        
    except Exception as e:
        logger.error(f"CPU-detectie mislukt: {e}")
        return {
            "name": "Onbekend",
            "physical_cores": 0,
            "logical_cores": 0,
            "architecture": platform.machine(),
            "frequency_mhz": 0,
            "max_frequency_mhz": 0,
        }


def get_ram_info() -> Dict:
    """
    Verkrijg RAM-informatie.
    
    Returns:
        Dictionary met:
            - total_gb: Totaal RAM in GB
            - available_gb: Beschikbaar RAM in GB
            - used_gb: Gebruikt RAM in GB
            - used_percent: Gebruikspercentage
    """
    try:
        mem = psutil.virtual_memory()
        info = {
            "total_gb": round(mem.total / (1024**3), 1),
            "available_gb": round(mem.available / (1024**3), 1),
            "used_gb": round(mem.used / (1024**3), 1),
            "used_percent": mem.percent,
        }
        logger.info(
            f"RAM gedetecteerd: {info['total_gb']} GB "
            f"({info['available_gb']} GB vrij)"
        )
        return info
    except Exception as e:
        logger.error(f"RAM-detectie mislukt: {e}")
        return {
            "total_gb": 0,
            "available_gb": 0,
            "used_gb": 0,
            "used_percent": 0,
        }


def get_gpu_info() -> List[Dict]:
    """
    Verkrijg GPU-informatie.
    
    Probeert meerdere detectiemethoden:
    1. GPUtil voor NVIDIA GPU's
    2. WMI Win32_VideoController voor alle GPU's
    3. DirectX diagnose tool als fallback
    
    Returns:
        Lijst van GPU-dictionaries met:
            - name: GPU-modelnaam
            - vendor: Fabrikant (NVIDIA, AMD, INTEL)
            - vram_mb: VRAM in MB
            - driver_version: Driver-versie
            - load_percent: Huidige belasting
    """
    gpus = []
    
    # Methode 1: GPUtil voor NVIDIA GPU's
    try:
        import GPUtil
        gputil_gpus = GPUtil.getGPUs()
        for gpu in gputil_gpus:
            gpus.append({
                "name": gpu.name,
                "vendor": _detect_vendor(gpu.name),
                "vram_mb": int(gpu.memoryTotal),
                "driver_version": str(gpu.driver),
                "load_percent": round(gpu.load * 100, 1),
                "source": "GPUtil",
            })
            logger.info(
                f"GPU (GPUtil): {gpu.name}, "
                f"VRAM: {gpu.memoryTotal}MB, "
                f"Load: {gpu.load*100:.1f}%"
            )
    except ImportError:
        logger.debug("GPUtil niet geïnstalleerd, sla methode 1 over")
    except Exception as e:
        logger.debug(f"GPUtil GPU-detectie mislukt: {e}")
    
    # Methode 2: WMI voor alle GPU's
    if not gpus and os.name == "nt":
        try:
            import wmi
            c = wmi.WMI()
            for controller in c.Win32_VideoController():
                # Sla Microsoft Basic Display Adapter over
                if "basic" in controller.Name.lower():
                    continue
                    
                vram_mb = 0
                if controller.AdapterRAM:
                    vram_mb = int(controller.AdapterRAM) // (1024 * 1024)
                
                gpus.append({
                    "name": controller.Name,
                    "vendor": _detect_vendor(controller.Name),
                    "vram_mb": vram_mb,
                    "driver_version": controller.DriverVersion or "Onbekend",
                    "load_percent": 0.0,
                    "source": "WMI",
                })
                logger.info(
                    f"GPU (WMI): {controller.Name}, "
                    f"VRAM: {vram_mb}MB"
                )
        except ImportError:
            logger.debug("wmi niet geïnstalleerd, sla methode 2 over")
        except Exception as e:
            logger.debug(f"WMI GPU-detectie mislukt: {e}")
    
    # Methode 3: dxdiag als fallback
    if not gpus:
        try:
            dxdiag_gpus = _get_gpu_from_dxdiag()
            gpus.extend(dxdiag_gpus)
        except Exception as e:
            logger.debug(f"dxdiag GPU-detectie mislukt: {e}")
    
    # Filter uit geïntegreerde GPU's als er ook een discrete GPU is
    gpus = _filter_integrated_gpus(gpus)
    
    if not gpus:
        logger.warning(ErrorCode.NO_GPU_DETECTED)
    
    return gpus


def _detect_vendor(gpu_name: str) -> str:
    """
    Detecteer GPU-vendor op basis van naam.
    
    Args:
        gpu_name: GPU-modelnaam
        
    Returns:
        Vendor-naam: NVIDIA, AMD, INTEL, of UNKNOWN
    """
    name_lower = gpu_name.lower()
    
    if any(kw in name_lower for kw in ["nvidia", "geforce", "rtx", "gtx", "quadro"]):
        return "NVIDIA"
    elif any(kw in name_lower for kw in ["amd", "radeon", "rx ", "vega", "firepro"]):
        return "AMD"
    elif any(kw in name_lower for kw in ["intel", "uhd", "iris", "hd ", "arc", "xe"]):
        return "INTEL"
    else:
        return "UNKNOWN"


def _get_gpu_from_dxdiag() -> List[Dict]:
    """
    Haal GPU-informatie op via dxdiag.
    
    Returns:
        Lijst van GPU-dictionaries
    """
    gpus = []
    
    try:
        # Export dxdiag naar XML
        temp_file = Path(os.environ.get("TEMP", ".")) / "dxdiag_obs_optimizer.xml"
        result = safe_subprocess_run(
            ["dxdiag", "/t", str(temp_file)],
            timeout=30,
        )
        
        # Wacht tot bestand geschreven is
        import time
        for _ in range(10):
            if temp_file.exists():
                break
            time.sleep(1)
        
        if temp_file.exists():
            content = temp_file.read_text(encoding="utf-8", errors="ignore")
            
            # Parse display devices
            gpu_pattern = re.compile(
                r"Card name:\s*(.+?)(?:\r?\n|\r)"
                r".*?"
                r"Dedicated Memory:\s*(\d+)\s*MB",
                re.IGNORECASE | re.DOTALL,
            )
            
            for match in gpu_pattern.finditer(content):
                name = match.group(1).strip()
                vram = int(match.group(2)) if match.group(2) else 0
                
                if "basic" not in name.lower():
                    gpus.append({
                        "name": name,
                        "vendor": _detect_vendor(name),
                        "vram_mb": vram,
                        "driver_version": "Onbekend",
                        "load_percent": 0.0,
                        "source": "dxdiag",
                    })
            
            # Opruimen
            temp_file.unlink(missing_ok=True)
    
    except Exception as e:
        logger.debug(f"dxdiag parsing mislukt: {e}")
    
    return gpus


def _filter_integrated_gpus(gpus: List[Dict]) -> List[Dict]:
    """
    Filter geïntegreerde GPU's als er een discrete GPU beschikbaar is.
    
    Args:
        gpus: Lijst van gedetecteerde GPU's
        
    Returns:
        Gefilterde lijst van GPU's
    """
    discrete = [g for g in gpus if g["vram_mb"] >= 2048]
    
    if discrete:
        # Houd alleen discrete GPU's
        return discrete
    
    # Anders, geef alles terug (iGPU of onbekend)
    return gpus


def get_os_info() -> Dict:
    """
    Verkrijg besturingssysteem-informatie.
    
    Returns:
        Dictionary met:
            - name: OS-naam
            - version: OS-versie
            - build: Build-nummer
            - platform: Platform (Windows/Linux/macOS)
            - is_64bit: Of het 64-bit OS is
    """
    try:
        info = {
            "name": platform.system(),
            "version": platform.version(),
            "build": platform.win32_ver()[1] if os.name == "nt" else "",
            "platform": platform.platform(),
            "is_64bit": platform.machine().endswith("64"),
        }
        
        # Gedetailleerde Windows-info
        if os.name == "nt":
            try:
                import wmi
                c = wmi.WMI()
                os_info = c.Win32_OperatingSystem()[0]
                info["name"] = os_info.Caption.strip()
                info["version"] = os_info.Version
                info["build"] = os_info.BuildNumber
            except Exception:
                pass
        
        logger.info(
            f"OS gedetecteerd: {info['name']} "
            f"(Build {info['build']})"
        )
        return info
        
    except Exception as e:
        logger.error(f"OS-detectie mislukt: {e}")
        return {
            "name": "Onbekend",
            "version": "",
            "build": "",
            "platform": platform.platform(),
            "is_64bit": False,
        }


def get_available_encoders() -> List[str]:
    """
    Detecteer beschikbare video-encoders.
    
    Probeert meerdere detectiemethoden:
    1. ffmpeg -encoders
    2. OBS logs
    3. Registry scan
    
    Returns:
        Lijst van beschikbare encoder-namen
    """
    encoders = []
    
    # Methode 1: Via ffmpeg
    ffmpeg_path = find_ffmpeg()
    if ffmpeg_path:
        try:
            result = safe_subprocess_run(
                [str(ffmpeg_path), "-encoders"],
                timeout=15,
                capture_output=True,
                text=True,
            )
            
            encoder_map = {
                "h264_nvenc": "nvenc_h264",
                "hevc_nvenc": "nvenc_hevc",
                "av1_nvenc": "nvenc_av1",
                "h264_amf": "amf_h264",
                "hevc_amf": "amf_hevc",
                "h264_qsv": "qsv_h264",
                "hevc_qsv": "qsv_hevc",
                "av1_qsv": "qsv_av1",
                "libx264": "x264",
                "libx265": "x265",
                "libsvtav1": "svt_av1",
            }
            
            for ffmpeg_name, our_name in encoder_map.items():
                if ffmpeg_name.lower() in result.stdout.lower():
                    encoders.append(our_name)
                    logger.info(f"Encoder gedetecteerd via ffmpeg: {our_name}")
            
        except Exception as e:
            logger.debug(f"ffmpeg encoder-detectie mislukt: {e}")
    else:
        logger.debug("ffmpeg niet gevonden, sla methode 1 over")
    
    # Methode 2: Via encoder-DLL's op het systeem
    if not encoders:
        try:
            dll_encoders = _detect_encoders_from_dlls()
            for enc in dll_encoders:
                if enc not in encoders:
                    encoders.append(enc)
        except Exception as e:
            logger.debug(f"DLL encoder-detectie mislukt: {e}")
    
    # Methode 3: Op basis van gedetecteerde GPU
    if not encoders:
        gpus = get_gpu_info()
        if gpus:
            for gpu in gpus:
                vendor = gpu["vendor"]
                if vendor == "NVIDIA":
                    encoders.append("nvenc_h264")
                    if gpu["vram_mb"] >= 8000:
                        encoders.append("nvenc_hevc")
                elif vendor == "AMD":
                    encoders.append("amf_h264")
                elif vendor == "INTEL":
                    encoders.append("qsv_h264")
        
        # x264 is altijd beschikbaar als fallback
        encoders.append("x264")
    
    if not encoders:
        logger.warning("Geen encoders gedetecteerd, fallback naar x264")
        encoders.append("x264")
    
    logger.info(f"Beschikbare encoders: {', '.join(encoders)}")
    return encoders


def _detect_encoders_from_dlls() -> List[str]:
    """
    Detecteer encoders door te zoeken naar encoder-DLL's.
    
    Returns:
        Lijst van gevonden encoders
    """
    encoders = []
    
    if os.name != "nt":
        return encoders
    
    # Mogelijke locaties voor encoder-DLL's
    search_paths = [
        Path(os.environ.get("SYSTEMROOT", "C:\\Windows")) / "System32",
        Path(os.environ.get("PROGRAMFILES", "C:\\Program Files")) / "obs-studio" / "bin" / "64bit",
        Path(os.environ.get("PROGRAMFILES", "C:\\Program Files")) / "NVIDIA Corporation" / "NVENC",
    ]
    
    dll_patterns = {
        "nvenc*.dll": ["nvenc_h264", "nvenc_hevc"],
        "amf*.dll": ["amf_h264"],
        "mfx*.dll": ["qsv_h264"],
    }
    
    for search_path in search_paths:
        if not search_path.exists():
            continue
        
        try:
            for dll_pattern, encoder_list in dll_patterns.items():
                # Gebruik glob-patroon
                import fnmatch
                for file in search_path.iterdir():
                    if fnmatch.fnmatch(file.name.lower(), dll_pattern.lower()):
                        for enc in encoder_list:
                            if enc not in encoders:
                                encoders.append(enc)
                                logger.debug(f"Encoder DLL gevonden: {file.name} -> {enc}")
        except PermissionError:
            continue
    
    return encoders


def get_codec_support() -> Dict:
    """
    Controleer codec-ondersteuning (H.264, HEVC, AV1).
    
    Returns:
        Dictionary met decode/encode ondersteuning per codec
    """
    codecs = {
        "h264": {"decode": False, "encode": False},
        "hevc": {"decode": False, "encode": False},
        "av1": {"decode": False, "encode": False},
    }
    
    # Check via beschikbare encoders
    encoders = get_available_encoders()
    
    for enc in encoders:
        if "h264" in enc or "nvenc" in enc:
            codecs["h264"]["encode"] = True
        if "hevc" in enc:
            codecs["hevc"]["encode"] = True
        if "av1" in enc:
            codecs["av1"]["encode"] = True
    
    # Decode-ondersteuning is meestal breder dan encode
    # Als er hardware encoding is, is decoding ook beschikbaar
    if any("nvenc" in e for e in encoders):
        codecs["h264"]["decode"] = True
        codecs["hevc"]["decode"] = True
    if any("amf" in e for e in encoders):
        codecs["h264"]["decode"] = True
    if any("qsv" in e for e in encoders):
        codecs["h264"]["decode"] = True
        codecs["hevc"]["decode"] = True
    
    # Software decoders zijn altijd beschikbaar
    codecs["h264"]["decode"] = True
    
    logger.info(
        f"Codec ondersteuning: H.264(encode={'ja' if codecs['h264']['encode'] else 'nee'}), "
        f"HEVC(encode={'ja' if codecs['hevc']['encode'] else 'nee'}), "
        f"AV1(encode={'ja' if codecs['av1']['encode'] else 'nee'})"
    )
    
    return codecs


def detect_obs_installation() -> Optional[Path]:
    """
    Detecteer OBS Studio installatie.
    
    Returns:
        Pad naar OBS-installatiemap of None
    """
    obs_exe = find_obs_executable()
    if obs_exe:
        # Ga naar de installatiemap (boven bin/)
        install_dir = obs_exe.parent.parent
        logger.info(f"OBS installatie gevonden: {install_dir}")
        return install_dir
    
    logger.warning(ErrorCode.OBS_NOT_FOUND)
    return None


def get_obs_version(obs_path: Optional[Path] = None) -> Optional[str]:
    """
    Verkrijg OBS Studio versie.
    
    Args:
        obs_path: Pad naar OBS-installatiemap
        
    Returns:
        OBS versie-string of None
    """
    if obs_path is None:
        obs_path = detect_obs_installation()
    
    if obs_path is None:
        return None
    
    # Probeer versie uit executable te halen op Windows
    if os.name == "nt":
        try:
            import win32api
            exe_path = obs_path / "bin" / "obs64.exe"
            if not exe_path.exists():
                exe_path = obs_path / "bin" / "obs32.exe"
            
            if exe_path.exists():
                info = win32api.GetFileVersionInfo(str(exe_path), "\\")
                ms = info["FileVersionMS"]
                ls = info["FileVersionLS"]
                version = f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}"
                logger.info(f"OBS versie: {version}")
                return version
        except ImportError:
            logger.debug("win32api niet beschikbaar voor versie-detectie")
        except Exception as e:
            logger.debug(f"Versie-detectie uit executable mislukt: {e}")
    
    # Check OBS-configuratie voor versie-info
    try:
        config_dir = get_obs_config_dir()
        global_ini = config_dir / "global.ini"
        if global_ini.exists():
            import configparser
            config = configparser.ConfigParser()
            config.read(global_ini)
            if "General" in config and "Version" in config["General"]:
                version = config["General"]["Version"]
                logger.info(f"OBS versie (uit config): {version}")
                return version
    except Exception as e:
        logger.debug(f"Versie uit config mislukt: {e}")
    
    return None


def detect_profile_from_gpu(gpu_info: Dict) -> ProfileLevel:
    """
    Bepaal het hardware-profiel op basis van GPU-informatie.
    
    Args:
        gpu_info: GPU-informatie dictionary
        
    Returns:
        ProfileLevel enum waarde
    """
    gpu_name = gpu_info.get("name", "").upper()
    vendor = gpu_info.get("vendor", "UNKNOWN")
    vram_mb = gpu_info.get("vram_mb", 0)
    
    # NVIDIA GPU's
    if vendor == "NVIDIA":
        for pattern, profile in NVIDIA_GPU_PROFILES:
            if pattern.upper() in gpu_name:
                logger.info(f"NVIDIA GPU '{gpu_name}' matched '{pattern}' -> {profile.value}")
                return profile
    
    # AMD GPU's
    elif vendor == "AMD":
        for pattern, profile in AMD_GPU_PROFILES:
            if pattern.upper() in gpu_name:
                logger.info(f"AMD GPU '{gpu_name}' matched '{pattern}' -> {profile.value}")
                return profile
    
    # Intel GPU's
    elif vendor == "INTEL":
        for pattern, profile in INTEL_GPU_PROFILES:
            if pattern.upper() in gpu_name:
                logger.info(f"Intel GPU '{gpu_name}' matched '{pattern}' -> {profile.value}")
                return profile
    
    # Fallback op basis van VRAM
    if vram_mb >= 12000:
        logger.info(f"GPU onbekend maar {vram_mb}MB VRAM -> high")
        return ProfileLevel.HIGH
    elif vram_mb >= 4000:
        logger.info(f"GPU onbekend maar {vram_mb}MB VRAM -> medium")
        return ProfileLevel.MEDIUM
    elif vram_mb > 0:
        logger.info(f"GPU onbekend maar {vram_mb}MB VRAM -> low")
        return ProfileLevel.LOW
    
    logger.info("Geen GPU gedetecteerd -> software")
    return ProfileLevel.SOFTWARE


def get_system_profile() -> ProfileLevel:
    """
    Bepaal het totale systeem-profiel op basis van alle hardware.
    
    Returns:
        ProfileLevel enum waarde
    """
    gpus = get_gpu_info()
    ram = get_ram_info()
    cpu = get_cpu_info()
    
    # Bepaal GPU-profiel
    if gpus:
        gpu_profile = detect_profile_from_gpu(gpus[0])
    else:
        gpu_profile = ProfileLevel.SOFTWARE
    
    # Downgrade als er te weinig RAM is
    ram_gb = ram.get("total_gb", 0)
    if ram_gb < 8:
        logger.warning(f"Slechts {ram_gb}GB RAM - downgrade naar software")
        return ProfileLevel.SOFTWARE
    elif ram_gb < 16 and gpu_profile in (ProfileLevel.HIGH, ProfileLevel.ULTRA):
        logger.warning(f"Slechts {ram_gb}GB RAM - downgrade van {gpu_profile.value}")
        if gpu_profile == ProfileLevel.ULTRA:
            return ProfileLevel.HIGH
        elif gpu_profile == ProfileLevel.HIGH:
            return ProfileLevel.MEDIUM
    
    # Downgrade als er te weinig CPU-cores zijn
    cores = cpu.get("physical_cores", 0)
    if cores < 4 and gpu_profile != ProfileLevel.SOFTWARE:
        logger.warning(f"Slechts {cores} CPU cores - mogelijke downgrade")
        if gpu_profile in (ProfileLevel.ULTRA, ProfileLevel.HIGH):
            return ProfileLevel.MEDIUM
    
    logger.info(f"Systeem-profiel bepaald: {gpu_profile.value}")
    return gpu_profile


def full_system_scan() -> Dict:
    """
    Voer een volledige systeemscan uit.
    
    Returns:
        Dictionary met alle systeeminformatie:
            - cpu: CPU-informatie
            - ram: RAM-informatie
            - gpus: Lijst van GPU's
            - os: OS-informatie
            - encoders: Beschikbare encoders
            - codecs: Codec-ondersteuning
            - obs_installation: OBS-installatiepad
            - obs_version: OBS-versie
            - profile: Berekend hardware-profiel
    """
    logger.info("Start volledige systeemscan...")
    
    scan_result = {
        "cpu": get_cpu_info(),
        "ram": get_ram_info(),
        "gpus": get_gpu_info(),
        "os": get_os_info(),
        "encoders": get_available_encoders(),
        "codecs": get_codec_support(),
        "obs_installation": detect_obs_installation(),
        "obs_version": None,
        "profile": None,
    }
    
    # OBS versie
    if scan_result["obs_installation"]:
        scan_result["obs_version"] = get_obs_version(scan_result["obs_installation"])
    
    # Bepaal profiel
    scan_result["profile"] = get_system_profile()
    
    logger.info("Systeemscan voltooid")
    return scan_result
