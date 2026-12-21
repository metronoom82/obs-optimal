"""
Utility-functies voor OBS 4K Optimizer.

Bevat:
- OBS pad-resolutie (APPDATA / global.ini [Locations] / user.ini voor OBS 33+)
- ObsIni: OBS-getrouwe INI-lezer/schrijver (gebaseerd op libobs/util/config-file.c:
  `Key=Value` zonder spaties, geen %-interpolatie, hoofdlettergevoelig, '#' comments,
  backslash-escaping \\ -> \\\\ en \\r \\n, UTF-8 met behoud van eventuele BOM).
- Procescontrole (`is_obs_running`) en veilige atomische bestandswrites.

Deze module doet NOOIT rmtree op OBS-mappen en beëindigt NOOIT het OBS-proces.
"""

import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .constants import Colors
from .logger import get_logger

logger = get_logger()

_IS_WINDOWS = (os.name == "nt")
OBS_PROCESS_NAMES = {"obs", "obs.exe", "obs64", "obs64.exe", "obs32", "obs32.exe"}


# =============================================================================
# Paden en omgeving
# =============================================================================

def get_obs_config_dir() -> Path:
    """%APPDATA%\\obs-studio op Windows (respecteert APPDATA op elk platform voor tests)."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "obs-studio"
    if _IS_WINDOWS:
        return Path.home() / "AppData" / "Roaming" / "obs-studio"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "obs-studio"


def get_app_data_dir() -> Path:
    """Map voor tool-eigen data (back-ups, voorkeuren, logs): %LOCALAPPDATA%\\OBS4KOptimizer."""
    local_appdata = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if local_appdata:
        return Path(local_appdata) / "OBS4KOptimizer"
    if _IS_WINDOWS:
        return Path.home() / "AppData" / "Local" / "OBS4KOptimizer"
    return Path.home() / ".local" / "share" / "OBS4KOptimizer"


def get_backups_root() -> Path:
    return get_app_data_dir() / "backups"


def get_preferences_path() -> Path:
    return get_app_data_dir() / "preferences.json"


def _get_global_ini_location(obs_dir: Path, key: str) -> Optional[Path]:
    """Lees optionele [Locations] <key> uit global.ini als die map ook echt bestaat (OBS-gedrag)."""
    try:
        global_ini = obs_dir / "global.ini"
        if not global_ini.is_file():
            return None
        ini = ObsIni.from_file(global_ini)
        raw = ini.get("Locations", key, None)
        if not raw:
            return None
        candidate = Path(str(raw))
        if candidate.exists():
            return candidate
    except Exception as e:
        logger.debug("Kon [Locations] %s niet lezen: %s", key, e)
    return None


def _resolve_location_subdir(obs_dir: Path, key: str, suffix: Path) -> Path:
    """
    Geef <loc>/obs-studio/<...>/ (of <loc>/<...> als loc zelf al 'obs-studio' of de doelmap heet).
    In OBS zijn [Locations] paden 'root' mappen waaronder 'obs-studio/...' hangt
    (OBSProfilePath = '/obs-studio/basic/profiles/' in OBSBasic_Profiles.cpp).
    """
    loc = _get_global_ini_location(obs_dir, key)
    if loc is None:
        return obs_dir / suffix

    sub_after_root = Path("obs-studio") / suffix
    # Als iemand expliciet de map die in suffix staat (bv. .../profiles of .../scenes) als loc koos:
    if loc.name.lower() == suffix.name.lower():
        return loc
    if loc.name.lower() == "obs-studio":
        return loc / suffix
    return loc / sub_after_root


def get_profiles_root(obs_dir: Optional[Path] = None) -> Path:
    """Pad naar basic/profiles, rekening houdend met global.ini [Locations] Profiles."""
    obs_dir = Path(obs_dir) if obs_dir is not None else get_obs_config_dir()
    return _resolve_location_subdir(obs_dir, "Profiles", Path("basic") / "profiles")


def get_scenes_root(obs_dir: Optional[Path] = None) -> Path:
    """Pad naar basic/scenes, rekening houdend met global.ini [Locations] SceneCollections."""
    obs_dir = Path(obs_dir) if obs_dir is not None else get_obs_config_dir()
    return _resolve_location_subdir(obs_dir, "SceneCollections", Path("basic") / "scenes")


def get_user_ini_path(obs_dir: Optional[Path] = None) -> Path:
    """
    Geef het bestand dat OBS's `GetUserConfig()` bewaart waar [Basic] Profile/SceneCollection staat.

    Moderne OBS (`InitUserConfig` in OBSApp.cpp) opent `<userConfigLocation>/obs-studio/user.ini`.
    Als dat bestand niet bestaat (oudere OBS of fixtures met alleen global.ini), vallen we terug
    op `obs_dir/global.ini` en maken we GEEN onnodige user.ini aan.
    """
    obs_dir = Path(obs_dir) if obs_dir is not None else get_obs_config_dir()
    candidates = [obs_dir / "user.ini"]

    loc = _get_global_ini_location(obs_dir, "Configuration")
    if loc is not None:
        if loc.name.lower() == "obs-studio":
            candidates.append(loc / "user.ini")
        else:
            candidates.append(loc / "obs-studio" / "user.ini")

    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return obs_dir / "global.ini"


# =============================================================================
# OBS INI (config-file.c compatibel)
# =============================================================================

class ObsIni:
    """Obs INI-bestand met behoud van ongewijzigde regels/comments."""

    def __init__(self, lines: Optional[List[str]] = None, had_bom: bool = False):
        self.lines: List[str] = list(lines) if lines is not None else []
        self.had_bom = had_bom

    @classmethod
    def from_file(cls, path: Path) -> "ObsIni":
        raw = Path(path).read_bytes()
        had_bom = raw.startswith(b"\xef\xbb\xbf")
        payload = raw[3:] if had_bom else raw
        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError:
            text = payload.decode("cp1252", errors="replace")
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        lines = text.split("\n")
        if lines and lines[-1] == "":
            lines.pop()
        return cls(lines, had_bom)

    @staticmethod
    def _unescape(value: str) -> str:
        out: List[str] = []
        i = 0
        while i < len(value):
            ch = value[i]
            if ch == "\\" and i + 1 < len(value):
                nxt = value[i + 1]
                if nxt == "\\":
                    out.append("\\")
                    i += 2
                    continue
                if nxt == "r":
                    out.append("\r")
                    i += 2
                    continue
                if nxt == "n":
                    out.append("\n")
                    i += 2
                    continue
            out.append(ch)
            i += 1
        return "".join(out)

    @staticmethod
    def _escape(value: str) -> str:
        return value.replace("\\", "\\\\").replace("\r", "\\r").replace("\n", "\\n")

    @staticmethod
    def _section_name(line: str) -> Optional[str]:
        s = line.strip()
        if s.startswith("[") and s.endswith("]") and len(s) >= 2:
            return s[1:-1]
        return None

    def get(self, section: str, key: str, default: Any = None) -> Any:
        current: Optional[str] = None
        for line in self.lines:
            sec = self._section_name(line)
            if sec is not None:
                current = sec
                continue
            if current != section:
                continue
            stripped = line.lstrip()
            if not stripped or stripped.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == key:
                return self._unescape(v)
        return default

    def has_section(self, section: str) -> bool:
        return self._find_section_range(section) is not None

    def _find_section_range(self, section: str) -> Optional[Tuple[int, int]]:
        start: Optional[int] = None
        for idx, line in enumerate(self.lines):
            sec = self._section_name(line)
            if sec is None:
                continue
            if start is not None:
                return (start, idx)
            if sec == section:
                start = idx
        return (start, len(self.lines)) if start is not None else None

    def set(self, section: str, key: str, value: Any) -> None:
        value_str = self._escape(str(value))
        section_range = self._find_section_range(section)
        new_line = f"{key}={value_str}"

        if section_range is None:
            if self.lines and self.lines[-1].strip() != "":
                self.lines.append("")
            self.lines.append(f"[{section}]")
            self.lines.append(new_line)
            return

        start, end = section_range
        first_match: Optional[int] = None
        duplicate_indices: List[int] = []
        for idx in range(start + 1, end):
            line = self.lines[idx]
            stripped = line.lstrip()
            if not stripped or stripped.startswith("#") or "=" not in line:
                continue
            k = line.split("=", 1)[0].strip()
            if k == key:
                if first_match is None:
                    first_match = idx
                else:
                    duplicate_indices.append(idx)

        if first_match is not None:
            self.lines[first_match] = new_line
            for idx in reversed(duplicate_indices):
                del self.lines[idx]
            return

        insert_at = end
        while insert_at > start + 1 and self.lines[insert_at - 1].strip() == "":
            insert_at -= 1
        self.lines.insert(insert_at, new_line)

    def set_many(self, section: str, mapping: Dict[str, Any]) -> None:
        for k, v in mapping.items():
            self.set(section, k, v)

    def to_text(self) -> str:
        if not self.lines:
            return ""
        return "\n".join(self.lines) + "\n"

    def to_bytes(self) -> bytes:
        body = self.to_text().encode("utf-8")
        return (b"\xef\xbb\xbf" + body) if self.had_bom else body

    def save(self, path: Path) -> None:
        atomic_write_bytes(Path(path), self.to_bytes())


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """
    Schrijf bestand atomair via een UNIEK tijdelijk bestand in dezelfde map + os.replace.

    - De tijdelijke naam bevat ook een UUID zodat twee gelijktijdige threads in hetzelfde
      proces (dezelfde PID) elkaars .tmp-bestand nooit kunnen wegrukken.
    - Op Windows kan een virusscanner/antivirus of Windows Search een net weggeschreven
      bestand heel kort vasthouden (WinError 5/32 -> PermissionError). We proberen
      `os.replace` daarom enkele keren kort opnieuw voordat we falen.
    """
    import uuid

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp4kopt")
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
        last_err: Optional[Exception] = None
        for attempt in range(8):
            try:
                os.replace(tmp, path)
                last_err = None
                break
            except OSError as e:
                last_err = e
                is_lock_error = isinstance(e, PermissionError) or getattr(e, "winerror", None) in (5, 32, 33)
                if not is_lock_error or attempt == 7:
                    raise
                time.sleep(0.025 * (attempt + 1))
        if last_err is not None:
            raise last_err
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


# =============================================================================
# Processen (geen kill van OBS!)
# =============================================================================

def is_obs_running() -> bool:
    """Controleer of OBS Studio draait (obs64.exe, obs32.exe of obs.exe)."""
    try:
        import psutil

        for proc in psutil.process_iter(["name"]):
            name = (proc.info.get("name") or "").strip().lower()
            if name in OBS_PROCESS_NAMES:
                logger.debug("OBS proces gevonden: %s", proc.info["name"])
                return True
        return False
    except Exception as e:
        logger.warning("Kon OBS-processtatus niet controleren via psutil: %s", e)

    if _IS_WINDOWS:
        try:
            result = subprocess.run(
                ["tasklist", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            out = (result.stdout or "").lower()
            for name in OBS_PROCESS_NAMES:
                if f'"{name}"' in out:
                    return True
        except Exception as e:
            logger.warning("tasklist fallback mislukt: %s", e)
    return False


# =============================================================================
# Subprocess en executables
# =============================================================================

def safe_subprocess_run(
    cmd: List[str],
    timeout: int = 30,
    capture_output: bool = True,
    text: bool = True,
    check: bool = False,
    **kwargs,
) -> subprocess.CompletedProcess:
    """Voer een subprocess veilig uit met timeout."""
    try:
        if text and "errors" not in kwargs:
            kwargs["errors"] = "replace"
        result = subprocess.run(
            cmd,
            timeout=timeout,
            capture_output=capture_output,
            text=text,
            check=check,
            **kwargs,
        )
        return result
    except subprocess.TimeoutExpired as e:
        logger.warning("Subprocess timeout na %ss: %s", timeout, cmd[0])
        raise e


def get_obs_install_root(obs_exe: Path) -> Path:
    """
    Bepaal de OBS hoofdmap vanuit obs64.exe.

    Standaard: <install>\\bin\\64bit\\obs64.exe  ->  <install>
    (obs_exe.parent = '64bit', .parent = 'bin', .parent = install root)
    """
    obs_exe = Path(obs_exe)
    parent = obs_exe.parent
    if parent.name.lower() in ("64bit", "32bit"):
        return parent.parent.parent
    if parent.name.lower() == "bin":
        return parent.parent
    return parent


def find_obs_executable() -> Optional[Path]:
    """Zoek obs64.exe (of obs32.exe) op standaardlocaties, OBS_STUDIO_PATH of PATH."""
    candidates: List[Path] = []

    custom = os.environ.get("OBS_STUDIO_PATH")
    if custom:
        base = Path(custom)
        if base.suffix.lower() == ".exe":
            candidates.append(base)
        else:
            candidates.extend([
                base / "bin" / "64bit" / "obs64.exe",
                base / "bin" / "64bit" / "obs32.exe",
                base / "bin" / "obs64.exe",
                base / "bin" / "obs32.exe",
            ])

    program_files = os.environ.get("PROGRAMFILES")
    if program_files:
        pf = Path(program_files) / "obs-studio"
        candidates.extend([
            pf / "bin" / "64bit" / "obs64.exe",
            pf / "bin" / "64bit" / "obs32.exe",
            pf / "bin" / "obs64.exe",
            pf / "bin" / "obs32.exe",
        ])

    program_files_x86 = os.environ.get("PROGRAMFILES(X86)")
    if program_files_x86:
        pfx = Path(program_files_x86) / "obs-studio"
        candidates.extend([
            pfx / "bin" / "64bit" / "obs64.exe",
            pfx / "bin" / "obs32.exe",
        ])

    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        loc = Path(local_appdata) / "Programs" / "obs-studio"
        candidates.extend([
            loc / "bin" / "64bit" / "obs64.exe",
            loc / "bin" / "64bit" / "obs32.exe",
            loc / "bin" / "obs64.exe",
        ])

    if _IS_WINDOWS:
        candidates.extend([
            Path("C:\\Program Files\\obs-studio\\bin\\64bit\\obs64.exe"),
            Path("C:\\Program Files\\obs-studio\\bin\\obs64.exe"),
            Path("C:\\Program Files (x86)\\obs-studio\\bin\\obs32.exe"),
        ])

    seen = set()
    for path in candidates:
        s = str(path)
        if s not in seen:
            seen.add(s)
            try:
                if path.is_file():
                    logger.debug("OBS gevonden: %s", path)
                    return path
            except OSError:
                continue

    for name in ("obs64.exe", "obs64", "obs"):
        found = shutil_which(name)
        if found:
            return Path(found)
    return None


def shutil_which(cmd: str) -> Optional[str]:
    import shutil

    return shutil.which(cmd)


def find_ffmpeg() -> Optional[Path]:
    """Zoek optionele ffmpeg.exe (alleen op Windows worden OBS-paden geraadpleegd)."""
    import shutil

    ffmpeg_path = shutil.which("ffmpeg.exe") or shutil.which("ffmpeg")
    if ffmpeg_path:
        return Path(ffmpeg_path)

    if _IS_WINDOWS:
        install_root = get_obs_install_root(find_obs_executable()) if find_obs_executable() else None
        search_dirs: List[Path] = []
        if install_root:
            search_dirs.extend([
                install_root / "bin" / "64bit",
                install_root / "bin",
            ])
        pf = os.environ.get("PROGRAMFILES")
        if pf:
            search_dirs.extend([
                Path(pf) / "obs-studio" / "bin" / "64bit",
                Path(pf) / "obs-studio" / "bin",
            ])
        for d in search_dirs:
            p = d / "ffmpeg.exe"
            if p.is_file():
                return p
    return None


# =============================================================================
# Diversen
# =============================================================================

def supports_nvenc_av1(gpus: Optional[List[Dict[str, Any]]]) -> bool:
    """NVENC AV1 (obs_nvenc_av1_tex) alleen op NVIDIA GeForce RTX 40xx en RTX 50xx."""
    if not gpus:
        return False
    pattern = re.compile(r"\brtx\s*(40\d{2}|50\d{2})\b", re.IGNORECASE)
    for gpu in gpus:
        if not isinstance(gpu, dict):
            continue
        name = str(gpu.get("name", ""))
        vendor = str(gpu.get("vendor", "")).upper()
        if (vendor == "NVIDIA" or "nvidia" in name.lower() or "geforce" in name.lower()) and pattern.search(name):
            return True
    return False


def parse_resolution(res_str: str) -> Tuple[int, int]:
    match = re.match(r"^(\d+)\s*x\s*(\d+)$", str(res_str).lower().strip())
    if not match:
        raise ValueError(f"Ongeldige resolutie-string: {res_str}")
    return int(match.group(1)), int(match.group(2))


def format_resolution(width: int, height: int) -> str:
    return f"{width}x{height}"


def get_timestamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def check_write_permission(path: Path) -> bool:
    """Controleer schrijfrechten via os.access (maakt geen bestand aan)."""
    try:
        return os.access(path, os.W_OK)
    except Exception:
        return False


def format_file_size(size_bytes: float) -> str:
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size_bytes < 1024.0:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.1f} PB"


_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_ANSI_SUPPORT_CHECKED = False
_ANSI_ENABLED = False


def _stream_supports_ansi() -> bool:
    global _ANSI_SUPPORT_CHECKED, _ANSI_ENABLED
    if _ANSI_SUPPORT_CHECKED:
        return _ANSI_ENABLED
    _ANSI_SUPPORT_CHECKED = True
    try:
        out = sys.stdout
        if not (out and hasattr(out, "isatty") and out.isatty()):
            return False
        if os.name == "nt":
            # Probeer Windows Virtual Terminal processing aan te zetten zodat ANSI-kleur werkt.
            import ctypes

            kernel32 = ctypes.windll.kernel32
            h_out = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
            mode = ctypes.c_ulong()
            if kernel32.GetConsoleMode(h_out, ctypes.byref(mode)):
                ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
                new_mode = mode.value | ENABLE_VIRTUAL_TERMINAL_PROCESSING
                if kernel32.SetConsoleMode(h_out, new_mode):
                    _ANSI_ENABLED = True
                    return True
            # Legacy console zonder VT-modus: liever geen kale escape-codes tonen.
            return False
        _ANSI_ENABLED = True
        return True
    except Exception:
        return False


def print_colored(text: str, color: str = Colors.INFO, bold: bool = False) -> None:
    prefix = Colors.BOLD if bold else ""
    if _stream_supports_ansi():
        line = f"{prefix}{color}{text}{Colors.RESET}"
    else:
        line = str(text)
    try:
        print(line)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "utf-8"
        safe = line.encode(enc, errors="replace").decode(enc, errors="replace")
        print(safe)


def print_header(text: str) -> None:
    width = 60
    print()
    print_colored("=" * width, Colors.HEADER, bold=True)
    print_colored(text.center(width), Colors.HEADER, bold=True)
    print_colored("=" * width, Colors.HEADER, bold=True)
    print()


def print_success(text: str) -> None:
    print_colored(f"[+] {text}", Colors.SUCCESS)


def print_warning(text: str) -> None:
    print_colored(f"[!] {text}", Colors.WARNING)


def print_error(text: str) -> None:
    print_colored(f"[X] {text}", Colors.ERROR)


def print_info(text: str) -> None:
    print_colored(f"[i] {text}", Colors.INFO)


def prompt_yes_no(question: str, default: bool = True) -> bool:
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
    if len(s) <= max_length:
        return s
    return s[: max_length - 3] + "..."


def validate_settings(settings: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Basale structuurvalidatie (gedetailleerde validatie staat in optimizer.py)."""
    errors: List[str] = []
    if not isinstance(settings, dict):
        return False, ["Settings moeten een dictionary zijn"]
    video = settings.get("video", {})
    for k in ("base_res", "output_res"):
        if k not in video:
            errors.append(f"Video {k} ontbreekt")
    fps = video.get("fps")
    if not isinstance(fps, int) or isinstance(fps, bool) or not (1 <= fps <= 240):
        errors.append(f"Ongeldige FPS: {fps}")
    if "encoder" not in settings.get("output", {}):
        errors.append("Output encoder ontbreekt")
    audio = settings.get("audio", {})
    if "sample_rate" not in audio:
        errors.append("Audio sample_rate ontbreekt")
    return len(errors) == 0, errors
