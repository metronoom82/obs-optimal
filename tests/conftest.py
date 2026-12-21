"""
Pytest fixtures voor OBS 4K Optimizer.

Belangrijk:
- Alle tests werken in een geïsoleerde `tmp_path` voor APPDATA en LOCALAPPDATA.
  Er wordt nooit naar een echte OBS-installatie of gebruikersmap geschreven.
- Per test staat `utils.is_obs_running` standaard op False (via de fixture `obs_closed`),
  zodat toetsen nooit per ongeluk door een lopende host-OBS worden gestopt — behalve
  in de expliciete tests die `obs_running` simuleren.
"""

import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PYTHON_TOOL_DIR = REPO_ROOT / "python_tool"
if str(PYTHON_TOOL_DIR) not in sys.path:
    sys.path.insert(0, str(PYTHON_TOOL_DIR))

from obs_4k_optimizer import scanner, utils
from obs_4k_optimizer.logger import init_logger


@pytest.fixture(autouse=True)
def isolated_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Dict[str, Path]:
    """Isoleer APPDATA, LOCALAPPDATA, logs, voorkeuren en dxdiag-cache per test."""
    appdata = tmp_path / "appdata"
    localappdata = tmp_path / "localappdata"
    appdata.mkdir(parents=True, exist_ok=True)
    localappdata.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("APPDATA", str(appdata))
    monkeypatch.setenv("LOCALAPPDATA", str(localappdata))
    monkeypatch.delenv("OBS_STUDIO_PATH", raising=False)
    monkeypatch.delenv("PROGRAMFILES", raising=False)
    monkeypatch.delenv("PROGRAMFILES(X86)", raising=False)
    monkeypatch.setattr(scanner, "_DXDIAG_CACHE", None, raising=False)
    monkeypatch.setattr(scanner, "_CIM_CACHE", None, raising=False)
    monkeypatch.setattr(scanner, "_CIM_CACHE_TIME", 0.0, raising=False)

    init_logger(log_dir=tmp_path / "logs", console_output=False)
    return {"appdata": appdata, "localappdata": localappdata, "tmp": tmp_path}


@pytest.fixture
def obs_closed(monkeypatch: pytest.MonkeyPatch):
    """Stel standaard in dat OBS NIET draait (gemoduleerd via utils namespace)."""
    monkeypatch.setattr(utils, "is_obs_running", lambda: False)
    return True


@pytest.fixture
def obs_running(monkeypatch: pytest.MonkeyPatch):
    """Stel in dat OBS WEL draait; apply en rollback moeten dan hard weigeren."""
    monkeypatch.setattr(utils, "is_obs_running", lambda: True)
    return True


@dataclass
class ObsTree:
    obs_dir: Path
    profile_dir: Path
    scene_file: Path
    global_ini: Path
    original_files: Dict[Path, bytes]
    original_global_bytes: bytes

    def sha256_map(self) -> Dict[str, str]:
        """Geef {relatief_pad: sha256} voor ALLE bestanden onder obs_dir."""
        out: Dict[str, str] = {}
        for p in sorted(self.obs_dir.rglob("*")):
            if p.is_file():
                out[p.relative_to(self.obs_dir).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
        return out


def _write_no_space_ini(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


@pytest.fixture
def obs_tree(isolated_environment: Dict[str, Path]) -> ObsTree:
    """Bouwt een realistische OBS-configboom in tmp_path met 1 origineel profiel & 1 scene-collectie."""
    obs_dir = isolated_environment["appdata"] / "obs-studio"
    profile_dir = obs_dir / "basic" / "profiles" / "Original"
    scenes_dir = obs_dir / "basic" / "scenes"
    profile_dir.mkdir(parents=True, exist_ok=True)
    scenes_dir.mkdir(parents=True, exist_ok=True)

    global_ini = obs_dir / "global.ini"
    _write_no_space_ini(
        global_ini,
        "[Basic]\n"
        "Profile=Original\n"
        "ProfileDir=Original\n"
        "SceneCollection=Original\n"
        "SceneCollectionFile=Original.json\n"
        "[General]\n"
        "Language=nl-NL\n"
        "Pre26Defaults=true\n",
    )

    basic_ini = profile_dir / "basic.ini"
    _write_no_space_ini(
        basic_ini,
        "# Originele profielconfig (door gebruiker bewaard)\n"
        "[General]\n"
        "Name=Original\n"
        "[Output]\n"
        "Mode=Simple\n"
        "[SimpleOutput]\n"
        "FilePath=C:/Users/test/Videos\n"
        "[AdvOut]\n"
        "FilenameFormatting=%CCYY-%MM-%DD %hh-%mm-%ss\n"
        "RecFormat2=mp4\n"
        "[Video]\n"
        "BaseCX=1920\n"
        "BaseCY=1080\n"
        "OutputCX=1920\n"
        "OutputCY=1080\n"
        "FPSCommon=30\n"
        "[Audio]\n"
        "SampleRate=44100\n"
        "ChannelSetup=Stereo\n",
    )

    rec_enc = profile_dir / "recordEncoder.json"
    rec_enc.write_bytes(
        (json.dumps({"keep_me": "bewaar_dit_veld", "extra": 123}, indent=2) + "\n").encode("utf-8")
    )

    (profile_dir / "service.json").write_bytes(b'{"type": "rtmp_common", "settings": {}}\n')

    scene_file = scenes_dir / "Original.json"
    scene_payload = {
        "name": "Original",
        "current_scene": "Hoofd",
        "sources": [
            {"name": "Microfoon", "id": "wasapi_input_capture", "mixers": 63, "settings": {}},
            {"name": "Microfoon USB", "id": "wasapi_input_capture", "mixers": 31, "settings": {}},
            {"name": "Game-geluid", "id": "wasapi_output_capture", "mixers": 63, "settings": {}},
            {"name": "Bureaublad audio extra", "id": "wasapi_output_capture", "mixers": 2, "settings": {}},
            {
                "name": "Een geneste scene",
                "id": "scene",
                "mixers": 63,
                "settings": {"items": [{"name": "Microfoon"}, {"name": "Webcam"}]},
            },
            {"name": "Webcam", "id": "dshow_input", "mixers": 63, "settings": {"res": "1280x720"}},
            {"name": "Schermopname", "id": "monitor_capture", "mixers": 63},
        ],
        "DesktopAudioDevice1": {
            "name": "Bureaubladgeluid",
            "id": "wasapi_output_capture",
            "mixers": 63,
            "settings": {"device_id": "default"},
        },
        "AuxAudioDevice1": {
            "name": "Microfoon/Aux",
            "id": "wasapi_input_capture",
            "mixers": 63,
            "settings": {"device_id": "default"},
        },
    }
    scene_file.write_bytes((json.dumps(scene_payload, indent=2) + "\n").encode("utf-8"))

    orig_files = {
        basic_ini: basic_ini.read_bytes(),
        rec_enc: rec_enc.read_bytes(),
        profile_dir / "service.json": (profile_dir / "service.json").read_bytes(),
        scene_file: scene_file.read_bytes(),
    }
    return ObsTree(
        obs_dir=obs_dir,
        profile_dir=profile_dir,
        scene_file=scene_file,
        global_ini=global_ini,
        original_files=orig_files,
        original_global_bytes=global_ini.read_bytes(),
    )
