"""
Systeemscanner voor OBS 4K Optimizer.

Scant hardware (CPU, GPU, RAM), besturingssysteem, OBS-installatie en config-map,
en bepaalt welke echte OBS video-encoders logischerwijs beschikbaar zijn.

Belangrijke ontwerpprincipes:
- Geen fake data of harde hardware-aannames; resultaten zijn altijd JSON-serialiseerbaar.
- `dxdiag` draait alleen op Windows en maximaal 1 keer per proces (gecachet).
- GPU's worden 1x per full_system_scan() opgehaald en doorgegeven aan afhankelijke stappen.
- Encoder-detectie combineert GPU-model/vendor (AV1 NVENC uitsluitend RTX 40xx/50xx),
  OBS plugin-DLL's (indien `obs-plugins/64bit` bestaat) en encoders die al in echte
  OBS-profielen (`basic.ini` RecEncoder) zijn ingesteld, plus `x264` als CPU-fallback.
"""

import json
import os
import platform
import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import psutil

from .constants import (
    INTEL_GPU_PROFILES,
    NVIDIA_GPU_PROFILES,
    AMD_GPU_PROFILES,
    OBS_BASIC_DIR,
    OBS_BASIC_INI,
    OBS_ENCODER_TO_TYPE,
    EncoderType,
    ProfileLevel,
)
from .logger import get_logger
from . import utils
from .utils import ObsIni

logger = get_logger()

_IS_WINDOWS = (os.name == "nt")
_DXDIAG_CACHE: Optional[List[Dict[str, Any]]] = None
_DXDIAG_LOCK = __import__("threading").Lock()
_CIM_CACHE: Optional[Dict[str, Any]] = None
_CIM_CACHE_TIME: float = 0.0
_CIM_LOCK = __import__("threading").Lock()
_CIM_CACHE_TTL = 10.0


class _ComContext:
    """Initializeer COM voor het huidige thread (vereist voor wmi in FastAPI-threadpoolthreads)."""

    def __init__(self) -> None:
        self._pythoncom = None
        self._did_init = False

    def __enter__(self):
        if _IS_WINDOWS:
            try:
                import pythoncom

                self._pythoncom = pythoncom
                pythoncom.CoInitialize()
                self._did_init = True
            except Exception as e:
                logger.debug("CoInitialize niet voltooid (gaat door): %s", e)
        return self

    def __exit__(self, exc_type, exc, tb):
        if self._did_init and self._pythoncom is not None:
            try:
                self._pythoncom.CoUninitialize()
            except Exception:
                pass


def _cpu_name_winreg() -> Optional[str]:
    """Lees ProcessorNameString via winreg (snel, geen COM, werkt ook in frozen exe)."""
    if not _IS_WINDOWS:
        return None
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            val, _ = winreg.QueryValueEx(key, "ProcessorNameString")
            if isinstance(val, str) and val.strip():
                return " ".join(val.split())
    except Exception as e:
        logger.debug("winreg CPU-naam lezen mislukt: %s", e)
    return None


def get_cpu_info() -> Dict[str, Any]:
    try:
        cpu_freq = psutil.cpu_freq()
        default_name = (
            _cpu_name_winreg()
            or platform.processor()
            or os.environ.get("PROCESSOR_IDENTIFIER")
            or platform.machine()
            or "Onbekend"
        )
        info: Dict[str, Any] = {
            "name": default_name,
            "physical_cores": int(psutil.cpu_count(logical=False) or 0),
            "logical_cores": int(psutil.cpu_count(logical=True) or 0),
            "architecture": platform.machine(),
            "frequency_mhz": round(cpu_freq.current, 0) if cpu_freq else 0,
            "max_frequency_mhz": round(cpu_freq.max, 0) if cpu_freq else 0,
        }

        # Op Windows lezen we de exacte processor-naam via winreg (geen COM, geen crash).
        # Alleen als winreg niets bruikbaars gaf valt de aparte CIM-child-process snapshot terug:
        name_val = str(info.get("name") or "").strip()
        if _IS_WINDOWS and (not name_val or name_val == "Onbekend" or "family" in name_val.lower() and "processor" in name_val.lower()):
            cim_cpu = _get_windows_cim_snapshot().get("cpu")
            if cim_cpu and isinstance(cim_cpu, str):
                info["name"] = cim_cpu.strip()

        return info
    except Exception as e:
        logger.error("CPU-detectie mislukt: %s", e)
        return {
            "name": "Onbekend",
            "physical_cores": 0,
            "logical_cores": 0,
            "architecture": platform.machine(),
            "frequency_mhz": 0,
            "max_frequency_mhz": 0,
        }


def get_ram_info() -> Dict[str, Any]:
    try:
        mem = psutil.virtual_memory()
        return {
            "total_gb": round(mem.total / (1024**3), 1),
            "available_gb": round(mem.available / (1024**3), 1),
            "used_gb": round(mem.used / (1024**3), 1),
            "used_percent": float(mem.percent),
        }
    except Exception as e:
        logger.error("RAM-detectie mislukt: %s", e)
        return {"total_gb": 0.0, "available_gb": 0.0, "used_gb": 0.0, "used_percent": 0.0}


def _detect_vendor(gpu_name: str) -> str:
    """Bepaal vendor van een GPU-naam met woordgrenzen (geen 'xe' substring valse matches)."""
    lower = (gpu_name or "").lower()

    if (
        "nvidia" in lower
        or "geforce" in lower
        or "quadro" in lower
        or re.search(r"\b(?:rtx|gtx)\s*\d", lower)
    ):
        return "NVIDIA"

    if (
        "amd" in lower
        or "radeon" in lower
        or "vega" in lower
        or "firepro" in lower
        or "instinct" in lower
        or re.search(r"\brx\s*\d", lower)
    ):
        return "AMD"

    if (
        "intel" in lower
        or "uhd" in lower
        or "iris" in lower
        or "arc(tm)" in lower
        or ("arc" in lower and re.search(r"\barc\s+[ab]\d{3}\b", lower))
        or re.search(r"\bhd\s*[2-7]\d{3}\b", lower)
    ):
        return "INTEL"

    return "UNKNOWN"


def _get_windows_cim_snapshot() -> Dict[str, Any]:
    """
    Haal CPU/GPU/OS info op via PowerShell `Get-CimInstance` in een APART child-proces.

    Waarom NIET in-process `wmi`/`win32com`?
    - `wmi` leest eigenschappen lazy via COM-pointers. Als die pointers buiten het CoInitialize-blok
      (of op een andere FastAPI-thread) worden gelezen geeft Windows een hard FATAL signaal
      ('access violation' / STATUS_ACCESS_VIOLATION) waar je in Python NIET van kan herstellen!
    - Een apart PowerShell-proces heeft zijn eigen COM-apartment, kan NOOIT onze webserver of `.exe`
      mee laten crashen en heeft geen thread-conflikten.
    - Resultaat is een gewone Python dict/string/int lijst (100% JSON-veilig) en kort gecacht (10s)
      zodat get_cpu_info/get_gpu_info/get_os_info samen max 1 keer PowerShell starten.
    """
    global _CIM_CACHE, _CIM_CACHE_TIME
    if not _IS_WINDOWS:
        return {"gpus": [], "cpu": "", "os_name": "", "os_version": "", "os_build": ""}

    now = time.monotonic()
    with _CIM_LOCK:
        now = time.monotonic()
        if _CIM_CACHE is not None and (now - _CIM_CACHE_TIME) < _CIM_CACHE_TTL:
            return _CIM_CACHE

        empty = {"gpus": [], "cpu": "", "os_name": "", "os_version": "", "os_build": ""}
        snap: Dict[str, Any] = dict(empty)
        ps_script = (
            "$ErrorActionPreference = 'Continue'; "
            "$gpus = @(); "
            "try { $gpus = @(Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | "
            "ForEach-Object { @{ Name = [string]$_.Name; AdapterRAM = $_.AdapterRAM; DriverVersion = [string]$_.DriverVersion } }) } catch {}; "
            "$cpu = ''; "
            "try { $p = Get-CimInstance Win32_Processor -ErrorAction SilentlyContinue | Select-Object -First 1; "
            "if ($p) { $cpu = [string]$p.Name } } catch {}; "
            "$osn = ''; $osv = ''; $osb = ''; "
            "try { $o = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue | Select-Object -First 1; "
            "if ($o) { $osn = [string]$o.Caption; $osv = [string]$o.Version; $osb = [string]$o.BuildNumber } } catch {}; "
            "@{ gpus = @($gpus); cpu = $cpu; os_name = $osn; os_version = $osv; os_build = $osb } | ConvertTo-Json -Compress -Depth 4"
        )
        sys_root = os.environ.get("SystemRoot", r"C:\Windows")
        ps_path = Path(sys_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        exe_cmd = str(ps_path) if ps_path.is_file() else "powershell"
        kwargs: Dict[str, Any] = {"timeout": 25}
        if _IS_WINDOWS:
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        try:
            res = utils.safe_subprocess_run(
                [exe_cmd, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
                **kwargs,
            )
            out_txt = (res.stdout or "") if isinstance(getattr(res, "stdout", ""), str) else ""
            s_idx = out_txt.find("{")
            e_idx = out_txt.rfind("}")
            if s_idx != -1 and e_idx > s_idx:
                data = json.loads(out_txt[s_idx:e_idx + 1])
                if isinstance(data, dict):
                    raw_gpus = data.get("gpus") or []
                    if isinstance(raw_gpus, dict):
                        raw_gpus = [raw_gpus]
                    clean_gpus: List[Dict[str, Any]] = []
                    for g in raw_gpus:
                        if isinstance(g, dict):
                            clean_gpus.append({
                                "Name": str(g.get("Name") or ""),
                                "AdapterRAM": g.get("AdapterRAM"),
                                "DriverVersion": str(g.get("DriverVersion") or ""),
                            })
                    snap["gpus"] = clean_gpus
                    snap["cpu"] = str(data.get("cpu") or "").strip()
                    snap["os_name"] = str(data.get("os_name") or "").strip()
                    snap["os_version"] = str(data.get("os_version") or "").strip()
                    snap["os_build"] = str(data.get("os_build") or "").strip()
        except Exception as e:
            logger.debug("PowerShell CIM snapshot mislukt (fallback naar dxdiag waar nodig): %s", e)

        _CIM_CACHE = snap
        _CIM_CACHE_TIME = time.monotonic()
        return snap


def _get_gpu_from_dxdiag() -> List[Dict[str, Any]]:
    """Haal GPU-informatie uit dxdiag (/t tekst-export). Alleen Windows, max 1x per proces (thread-safe)."""
    global _DXDIAG_CACHE
    if _DXDIAG_CACHE is not None:
        return list(_DXDIAG_CACHE)
    if not _IS_WINDOWS:
        _DXDIAG_CACHE = []
        return []

    with _DXDIAG_LOCK:
        # Een andere thread kan ons zijn voorgegaan terwijl we op de lock wachtten.
        if _DXDIAG_CACHE is not None:
            return list(_DXDIAG_CACHE)
        gpus: List[Dict[str, Any]] = []
        temp_dir = Path(tempfile.gettempdir())
        temp_file = temp_dir / f"dxdiag_obs4k_{os.getpid()}.txt"
        try:
            temp_file.unlink(missing_ok=True)
            try:
                dxdiag_kwargs: Dict[str, Any] = {"timeout": 25, "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0) if _IS_WINDOWS else 0}
                utils.safe_subprocess_run(["dxdiag", "/t", str(temp_file)], **dxdiag_kwargs)
            except Exception as sub_err:
                # timeout of non-zero exit: dxdiag kan het bestand toch al geschreven hebben
                logger.debug("dxdiag proces gaf fout/timeout, check outputbestand: %s", sub_err)

            deadline = time.monotonic() + 5.0
            while not temp_file.exists() and time.monotonic() < deadline:
                time.sleep(0.25)

            if temp_file.exists():
                raw = temp_file.read_bytes()
                if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
                    content = raw.decode("utf-16", errors="ignore")
                else:
                    content = raw.decode("utf-8-sig", errors="ignore")

                # Splits per 'Card name:' blok
                blocks = re.split(r"Card name:\s*", content)[1:]
                for block in blocks:
                    lines = block.splitlines()
                    name = lines[0].strip() if lines else ""
                    if not name or "microsoft basic display adapter" in name.lower():
                        continue
                    m = re.search(r"Dedicated Memory:\s*(\d+)\s*MB", block, re.IGNORECASE)
                    vram = int(m.group(1)) if m else 0
                    gpus.append({
                        "name": name,
                        "vendor": _detect_vendor(name),
                        "vram_mb": vram,
                        "driver_version": "Onbekend",
                        "load_percent": 0.0,
                        "source": "dxdiag",
                    })
        except Exception as e:
            logger.debug("dxdiag GPU-detectie mislukt (max 1 poging): %s", e)
        finally:
            try:
                temp_file.unlink(missing_ok=True)
            except OSError:
                pass

        _DXDIAG_CACHE = list(gpus)
        return list(gpus)


def _is_integrated_gpu(gpu: Dict[str, Any]) -> bool:
    name_l = str(gpu.get("name", "")).lower()
    vendor = str(gpu.get("vendor", "")).upper()

    if vendor == "INTEL":
        # Discrete Intel Arc kaarten hebben een modelnummer zoals Arc A750/A770/B580;
        # 'Intel(R) Arc(TM) Graphics' zonder model is de geintegreerde GPU.
        if re.search(r"arc\s+[ab]\d{3}\b", name_l):
            return False
        return True
    if vendor == "AMD":
        return "radeon(tm) graphics" in name_l or name_l.endswith("radeon graphics")
    if vendor == "UNKNOWN":
        return "uhd" in name_l or "igpu" in name_l
    return False


def _filter_integrated_gpus(gpus: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Filter geintegreerde GPU's uit als er ook een discrete GPU is (op type, niet op VRAM)."""
    if not gpus:
        return []
    discrete = [g for g in gpus if not _is_integrated_gpu(g)]
    return discrete if discrete else list(gpus)


def get_gpu_info() -> List[Dict[str, Any]]:
    """Verzamel GPU's via (optioneel) GPUtil, WMI en als laatste fallback dxdiag (Windows)."""
    collected: List[Dict[str, Any]] = []

    # 1. GPUtil is optioneel (alleen gebruikt als de gebruiker het al geinstalleerd heeft).
    try:
        import GPUtil  # type: ignore

        for gpu in GPUtil.getGPUs():
            name = str(gpu.name)
            collected.append({
                "name": name,
                "vendor": _detect_vendor(name),
                "vram_mb": int(getattr(gpu, "memoryTotal", 0) or 0),
                "driver_version": str(getattr(gpu, "driver", "Onbekend") or "Onbekend"),
                "load_percent": round(float(getattr(gpu, "load", 0.0) or 0.0) * 100, 1),
                "source": "GPUtil",
            })
    except ImportError:
        pass
    except Exception as e:
        logger.debug("GPUtil GPU-detectie mislukt: %s", e)

    # 2. PowerShell CIM in apart proces (alleen op Windows, nul in-process COM-pointers!)
    if _IS_WINDOWS:
        cim_gpus = _get_windows_cim_snapshot().get("gpus") or []
        for item in cim_gpus:
            name = str(item.get("Name") or "").strip()
            if not name or "microsoft basic display" in name.lower():
                continue
            vram_mb = 0
            adapter_ram = item.get("AdapterRAM")
            try:
                if adapter_ram is not None and int(adapter_ram) > 0:
                    raw_ram = int(adapter_ram)
                    if 0 < raw_ram <= 512 * (1024 ** 3):
                        vram_mb = raw_ram // (1024 * 1024)
            except (TypeError, ValueError, OverflowError):
                vram_mb = 0

            vendor = _detect_vendor(name)
            matched = False
            for entry in collected:
                if entry["name"].lower() == name.lower() or (
                    vendor != "UNKNOWN"
                    and entry["vendor"] == vendor
                    and _model_token(entry["name"]) == _model_token(name)
                    and _model_token(name) is not None
                ):
                    if not entry.get("vram_mb") and vram_mb:
                        entry["vram_mb"] = vram_mb
                    drv = str(item.get("DriverVersion") or "").strip()
                    if drv and entry.get("driver_version") in ("", "Onbekend", None):
                        entry["driver_version"] = drv
                    matched = True
                    break
            if not matched:
                collected.append({
                    "name": name,
                    "vendor": vendor,
                    "vram_mb": vram_mb,
                    "driver_version": str(item.get("DriverVersion") or "Onbekend"),
                    "load_percent": 0.0,
                    "source": "CIM (PowerShell)",
                })

    # 3. dxdiag alleen als fallback als er nog niets is gevonden (en max 1x gecachet)
    if not collected and _IS_WINDOWS:
        collected = _get_gpu_from_dxdiag()

    # Dedupliceer exacte namen
    unique: List[Dict[str, Any]] = []
    seen_names = set()
    for g in collected:
        key = str(g["name"]).strip().lower()
        if key and key not in seen_names:
            seen_names.add(key)
            unique.append(g)

    result = _filter_integrated_gpus(unique)
    if not result:
        logger.debug("Geen GPU gedetecteerd via beschikbare methoden")
    return result


def _model_token(name: str) -> Optional[str]:
    m = re.search(r"\b((?:rtx|gtx|rx)\s*\d{3,4})\b", (name or "").lower())
    return m.group(1).replace(" ", "") if m else None


def get_os_info() -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "name": platform.system(),
        "version": platform.version(),
        "build": platform.win32_ver()[1] if _IS_WINDOWS else "",
        "platform": platform.platform(),
        "is_64bit": platform.machine().endswith("64"),
    }
    if _IS_WINDOWS:
        try:
            cim = _get_windows_cim_snapshot()
            if cim.get("os_name"):
                info["name"] = str(cim["os_name"])
            if cim.get("os_version"):
                info["version"] = str(cim["os_version"])
            if cim.get("os_build"):
                info["build"] = str(cim["os_build"])
        except Exception as e:
            logger.debug("CIM OS-info overgeslagen: %s", e)
    return info


def _nvidia_supports_hevc(gpu_name: str) -> bool:
    """Heuristics voor HEVC NVENC (Maxwell GM206+ / GTX 10xx+, vrijwel alles vanaf 2015)."""
    low = gpu_name.lower()
    # Oude Fermi/Kepler instap GT 600/700 series en GTX 650 zonder GM107 HEVC zijn twijfelachtig.
    if re.search(r"\bgt\s*[67]\d{2}\b", low):
        return False
    return True


def _amd_supports_hevc(gpu_name: str) -> bool:
    """Heuristics voor HEVC VCE encode op Polaris+/Vega/RDNA (RX 500, Vega, RX 5000+)."""
    low = gpu_name.lower()
    if any(tok in low for tok in ("rx 5", "rx 6", "rx 7", "rx 9", "vega", "navi", "radeon pro")):
        return True
    # RX 5700/6700/7700 etc. zitten in de serie-patronen hierboven; generieke moderne AMD Radeon:
    if "radeon rx" in low and not ("rx 4" in low or "r5" in low or "r7" in low or "r9" in low):
        return True
    return False


def _intel_supports_qsv(gpu_name: str) -> bool:
    low = gpu_name.lower()
    # Heel oude Intel HD 2000/3000 series missen moderne QSV of worden niet door obs-qsv11 ondersteund.
    if re.search(r"\bhd\s+[23]\d{3}\b", low) and "iris" not in low:
        return False
    return True


def _intel_supports_hevc(gpu_name: str) -> bool:
    low = gpu_name.lower()
    if "arc" in low or "iris" in low:
        return True
    m = re.search(r"uhd\s*(?:graphics\s*)?(\d{3,4})", low)
    if m:
        return int(m.group(1)) >= 600
    m_hd = re.search(r"hd\s*(?:graphics\s*)?(\d{3,4})", low)
    if m_hd:
        try:
            return int(m_hd.group(1)) >= 530
        except ValueError:
            return False
    # Generieke moderne Intel graphics zonder exact modelnummer
    return "intel" in low and "hd" not in low


def _encoders_from_obs_profiles(obs_dir: Path) -> List[str]:
    """Lees RecEncoder / StreamEncoder IDs uit bestaande basic.ini's (alleen-lezen bewijs)."""
    found: List[str] = []
    try:
        from .utils import get_profiles_root

        p_root = get_profiles_root(obs_dir)
        if not p_root.is_dir():
            return found
        for prof_dir in sorted(p_root.iterdir()):
            ini_path = prof_dir / OBS_BASIC_INI
            if not ini_path.is_file():
                continue
            try:
                ini = ObsIni.from_file(ini_path)
                for section, key in (
                    ("AdvOut", "RecEncoder"),
                    ("AdvOut", "Encoder"),
                    ("SimpleOutput", "RecEncoder"),
                    ("SimpleOutput", "StreamEncoder"),
                ):
                    val = ini.get(section, key, None)
                    if val and val != "none" and str(val) in OBS_ENCODER_TO_TYPE:
                        mapped = OBS_ENCODER_TO_TYPE[str(val)]
                        if mapped not in found:
                            found.append(mapped)
            except Exception:
                continue
    except Exception as e:
        logger.debug("Lezen encoders uit OBS-profielen mislukt: %s", e)
    return found


def get_available_encoders(
    gpus: Optional[List[Dict[str, Any]]] = None,
    obs_install_dir: Optional[Path] = None,
    obs_config_dir: Optional[Path] = None,
) -> List[str]:
    """Bepaal beschikbare OBS-encoders als interne EncoderType-waarden (geen x265)."""
    if gpus is None:
        gpus = get_gpu_info()
    obs_config = Path(obs_config_dir) if obs_config_dir else utils.get_obs_config_dir()

    candidates = set()
    for gpu in gpus:
        vendor = str(gpu.get("vendor", "UNKNOWN")).upper()
        name = str(gpu.get("name", ""))
        if vendor == "NVIDIA":
            candidates.add(EncoderType.NVENC_H264.value)
            if _nvidia_supports_hevc(name):
                candidates.add(EncoderType.NVENC_HEVC.value)
        elif vendor == "AMD":
            candidates.add(EncoderType.AMF_H264.value)
            if _amd_supports_hevc(name):
                candidates.add(EncoderType.AMF_HEVC.value)
        elif vendor == "INTEL":
            if _intel_supports_qsv(name):
                candidates.add(EncoderType.QSV_H264.value)
            if _intel_supports_hevc(name):
                candidates.add(EncoderType.QSV_HEVC.value)

    # Bewijs uit bestaande OBS-profielen op deze machine (encoders die OBS daar echt gebruikt)
    for mapped in _encoders_from_obs_profiles(obs_config):
        if mapped.startswith("nvenc_"):
            # Alleen overnemen als er ook een NVIDIA GPU is (of anderszins gedetecteerd)
            if any(g.get("vendor") == "NVIDIA" for g in gpus):
                candidates.add(mapped)
        elif mapped.startswith("amf_"):
            if any(g.get("vendor") == "AMD" for g in gpus):
                candidates.add(mapped)
        elif mapped.startswith("qsv_"):
            if any(g.get("vendor") == "INTEL" for g in gpus):
                candidates.add(mapped)
        else:
            candidates.add(mapped)

    # AV1 NVENC uitsluitend op RTX 40xx / 50xx!
    if utils.supports_nvenc_av1(gpus):
        candidates.add(EncoderType.NVENC_AV1.value)
    else:
        candidates.discard(EncoderType.NVENC_AV1.value)

    # Indien een echte OBS `obs-plugins/64bit` map bestaat, filter dan op aanwezige OBS plugins
    if obs_install_dir is not None:
        plugins_64 = Path(obs_install_dir) / "obs-plugins" / "64bit"
        if plugins_64.is_dir():
            if not (plugins_64 / "obs-nvenc.dll").is_file():
                candidates = {c for c in candidates if not c.startswith("nvenc_")}
            if not (plugins_64 / "obs-qsv11.dll").is_file():
                candidates = {c for c in candidates if not c.startswith("qsv_")}
            if not (plugins_64 / "obs-ffmpeg.dll").is_file():
                candidates = {c for c in candidates if not c.startswith("amf_")}

    candidates.add(EncoderType.X264.value)

    # Gegroepeerde vaste volgorde voor voorspelbare UI-weergave
    ordered = [et.value for et in EncoderType if et.value in candidates]
    return ordered


def get_codec_support(encoders: Optional[List[str]] = None) -> Dict[str, Dict[str, bool]]:
    if encoders is None:
        encoders = get_available_encoders()
    enc_set = set(encoders)
    has_hw = bool(enc_set & {"nvenc_h264", "nvenc_hevc", "amf_h264", "qsv_h264"})
    hevc_hw = bool(enc_set & {"nvenc_hevc", "amf_hevc", "qsv_hevc"})
    av1_hw = "nvenc_av1" in enc_set
    return {
        "h264": {
            "decode": True,
            "encode": bool(enc_set & {"nvenc_h264", "amf_h264", "qsv_h264", "x264"}),
        },
        "hevc": {"decode": has_hw or hevc_hw, "encode": hevc_hw},
        "av1": {"decode": av1_hw, "encode": av1_hw},
    }


def detect_obs_installation(obs_exe: Optional[Path] = None) -> Optional[Path]:
    """Geef de installatiemap (root boven bin/) van OBS Studio, of None."""
    exe = Path(obs_exe) if obs_exe is not None else utils.find_obs_executable()
    if exe is not None:
        return utils.get_obs_install_root(exe)
    return None


def get_obs_version(obs_install_root: Optional[Path] = None, obs_exe: Optional[Path] = None) -> Optional[str]:
    exe = Path(obs_exe) if obs_exe else None
    if exe is None and obs_install_root is not None:
        root = Path(obs_install_root)
        candidates = [
            root / "bin" / "64bit" / "obs64.exe",
            root / "bin" / "obs64.exe",
            root / "bin" / "64bit" / "obs32.exe",
        ]
        for c in candidates:
            if c.is_file():
                exe = c
                break

    if exe is not None and _IS_WINDOWS:
        try:
            import win32api  # type: ignore

            info = win32api.GetFileVersionInfo(str(exe), "\\")
            ms = info["FileVersionMS"]
            ls = info["FileVersionLS"]
            return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}"
        except Exception as e:
            logger.debug("win32api versie-detectie mislukt: %s", e)

    # Best-effort fallback uit OBS logs-map (mappen als obs-studio/logs/2026-... zijn zonder version niet exact)
    return None


def list_obs_profiles_and_scenes() -> Tuple[List[str], List[str]]:
    """Lees (alleen-lezen) bestaande profielnamen en scene-collectie-namen voor de UI."""
    profiles: List[str] = []
    scenes: List[str] = []
    obs_dir = utils.get_obs_config_dir()
    p_root = utils.get_profiles_root(obs_dir)
    s_root = utils.get_scenes_root(obs_dir)

    if p_root.is_dir():
        for sub in sorted(p_root.iterdir(), key=lambda p: p.name.lower()):
            ini_p = sub / OBS_BASIC_INI
            if sub.is_dir() and ini_p.is_file():
                name = sub.name
                try:
                    n = ObsIni.from_file(ini_p).get("General", "Name", None)
                    if isinstance(n, str) and n.strip():
                        name = n.strip()
                except Exception:
                    pass
                profiles.append(name)

    if s_root.is_dir():
        import json

        for jf in sorted(s_root.glob("*.json"), key=lambda p: p.name.lower()):
            if jf.is_file():
                name = jf.stem
                try:
                    data = json.loads(jf.read_text(encoding="utf-8-sig"))
                    if isinstance(data, dict) and isinstance(data.get("name"), str) and data["name"].strip():
                        name = data["name"]
                except Exception:
                    pass
                scenes.append(name)

    return profiles, scenes


def detect_profile_from_gpu(gpu_info: Dict[str, Any]) -> ProfileLevel:
    gpu_name = str(gpu_info.get("name", "")).upper()
    vendor = str(gpu_info.get("vendor", "UNKNOWN")).upper()
    vram_mb = int(gpu_info.get("vram_mb", 0) or 0)

    table: List[Tuple[str, ProfileLevel]] = []
    if vendor == "NVIDIA":
        table = NVIDIA_GPU_PROFILES
    elif vendor == "AMD":
        table = AMD_GPU_PROFILES
    elif vendor == "INTEL":
        table = INTEL_GPU_PROFILES

    # Langste patronen eerst zodat 'RTX 4060 TI' voor 'RTX 4060' gaat
    for pattern, profile in sorted(table, key=lambda item: len(item[0]), reverse=True):
        if pattern.upper() in gpu_name:
            return profile

    if vendor == "INTEL":
        return ProfileLevel.IGPU

    if vendor == "AMD" and ("radeon(tm) graphics" in gpu_name.lower() or gpu_name == ""):
        return ProfileLevel.LOW

    if vendor in ("NVIDIA", "AMD"):
        if vram_mb >= 16000:
            return ProfileLevel.HIGH
        if vram_mb >= 6000:
            return ProfileLevel.MEDIUM
        return ProfileLevel.LOW

    return ProfileLevel.SOFTWARE


def get_system_profile(
    gpus: Optional[List[Dict[str, Any]]] = None,
    ram: Optional[Dict[str, Any]] = None,
    cpu: Optional[Dict[str, Any]] = None,
) -> ProfileLevel:
    if gpus is None:
        gpus = get_gpu_info()
    if ram is None:
        ram = get_ram_info()
    if cpu is None:
        cpu = get_cpu_info()

    gpu_profile = detect_profile_from_gpu(gpus[0]) if gpus else ProfileLevel.SOFTWARE

    ram_gb = float(ram.get("total_gb", 0) or 0)
    if 0 < ram_gb < 8:
        logger.warning("Slechts %.1fGB RAM - downgrade naar software-profiel", ram_gb)
        return ProfileLevel.SOFTWARE
    if 8 <= ram_gb < 16 and gpu_profile in (ProfileLevel.HIGH, ProfileLevel.ULTRA):
        return ProfileLevel.HIGH if gpu_profile == ProfileLevel.ULTRA else ProfileLevel.MEDIUM

    cores = int(cpu.get("physical_cores", 0) or 0)
    if 0 < cores < 4 and gpu_profile in (ProfileLevel.ULTRA, ProfileLevel.HIGH):
        return ProfileLevel.MEDIUM

    return gpu_profile


def full_system_scan() -> Dict[str, Any]:
    """Voer een volledige systeemscan uit. Resultaat is direct JSON-serialiseerbaar."""
    warnings: List[str] = []
    cpu = get_cpu_info()
    ram = get_ram_info()
    gpus = get_gpu_info()
    os_info = get_os_info()

    obs_exe = utils.find_obs_executable()
    obs_install = detect_obs_installation(obs_exe=obs_exe) if obs_exe else None

    obs_config = utils.get_obs_config_dir()
    obs_config_found = obs_config.is_dir() and (
        (obs_config / "global.ini").exists() or (obs_config / OBS_BASIC_DIR).is_dir()
    )

    encoders = get_available_encoders(
        gpus=gpus,
        obs_install_dir=obs_install,
        obs_config_dir=obs_config,
    )
    codecs = get_codec_support(encoders=encoders)
    obs_version = get_obs_version(obs_install_root=obs_install, obs_exe=obs_exe) if obs_exe else None
    profiles, scenes = list_obs_profiles_and_scenes()
    obs_running = utils.is_obs_running()

    if not obs_install and not obs_config_found:
        warnings.append(
            "OBS Studio is niet gevonden in standaardlocaties en de configuratiemap ontbreekt. "
            "Je kunt wel een optimalisatie bekijken, maar 'Configuratie Toepassen' weigert "
            "totdat OBS geinstalleerd is, een keer gestart is en gesloten is."
        )
    elif not obs_config_found:
        warnings.append(
            "OBS configuratiemap ontbreekt. Start OBS minimaal één keer en sluit het volledig af voordat je toepast."
        )
    if obs_running:
        warnings.append(
            "OBS Studio draait nu. Sluit OBS volledig af voordat je configuraties toepast of back-ups terugzet."
        )

    profile_level = get_system_profile(gpus=gpus, ram=ram, cpu=cpu)
    if not gpus and profile_level == ProfileLevel.SOFTWARE:
        warnings.append("Geen GPU gedetecteerd (of niet zichtbaar in deze omgeving). Profiel valt terug op x264.")

    return {
        "cpu": cpu,
        "ram": ram,
        "gpus": gpus,
        "os": os_info,
        "encoders": encoders,
        "codecs": codecs,
        "obs_installation": str(obs_install) if obs_install is not None else None,
        "obs_executable": str(obs_exe) if obs_exe is not None else None,
        "obs_version": obs_version,
        "obs_config_dir": str(obs_config),
        "obs_config_found": bool(obs_config_found),
        "obs_running": bool(obs_running),
        "obs_profiles": profiles,
        "obs_scenes": scenes,
        "profile": profile_level.value,
        "warnings": warnings,
    }
