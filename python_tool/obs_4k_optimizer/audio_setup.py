"""
Audio-setup module voor OBS 4K Optimizer.

Echt audiospoor-model van OBS (geverifieerd in obs-scene.c, obs-source.c,
AdvancedOutput.cpp en OBSBasicSettings.cpp):
- Elke bron heeft een `mixers` bitmask (top-level veld op het bron-object in de
  scene-JSON, bit (1 << (spoor-1))). Spoor 1 = bit 1, spoor 2 = bit 2, spoor 3 = bit 4.
- Welke mixen worden opgenomen bepaalt `RecTracks` in basic.ini [AdvOut]
  (AdvancedOutput.cpp: for i in 0..MAX_AUDIO_MIXES: if (tracks & (1 << i)): ...).
- Track-namen staan in [AdvOut] Track1Name..Track6Name en audio-bitrates in
  Track1Bitrate..Track6Bitrate (kbps). [Audio] SampleRate en ChannelSetup ("Stereo").

Ons vaste, voorspelbare schema (in een apart profiel + kopie van scene-collectie):
- Spoor 1 = Microfoon, Spoor 2 = Systeemgeluid (desktop), optioneel Spoor 3 = Mix.
  * Met Mix-spoor (include_mix=True, standaard):
      RecTracks = 7 (bits 0,1,2 -> tracks 1, 2, 3 worden opgenomen).
      Microfoon-bronnen krijgen mixers = 5 (bits 0 en 2 -> mixen 0 en 2 = sporen 1 en 3).
      Desktop-bronnen krijgen mixers = 6 (bits 1 en 2 -> mixen 1 en 2 = sporen 2 en 3).
      Opgenomen bestand: spoor 1 = mic, spoor 2 = systeemgeluid, spoor 3 = mix van beide.
  * Zonder Mix-spoor (include_mix=False):
      RecTracks = 3 (bits 0,1 -> tracks 1 en 2 worden opgenomen).
      Microfoon-bronnen krijgen mixers = 1 (alleen spoor 1).
      Desktop-bronnen krijgen mixers = 2 (alleen spoor 2).
      Opgenomen bestand: spoor 1 = mic, spoor 2 = systeemgeluid.

Let op: Deze module schrijft NOOIT record.ini en raakt de originele scene-collectie
niet aan. Het aanpassen van bron-`mixers` gebeurt uitsluitend in het scene-copy
object dat door config_writer wordt weggeschreven naar `4K Optimizer.json`.
"""

import json
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .constants import (
    DEFAULT_TRACK_NAMES,
    DEFAULT_TRACK_BITRATE_KBPS,
    DESKTOP_GLOBAL_KEYS,
    DESKTOP_SOURCE_IDS,
    MIC_GLOBAL_KEYS,
    MIC_SOURCE_IDS,
    VALID_CHANNEL_SETUPS,
)
from .logger import get_logger
from . import utils
from .utils import ObsIni

import threading

logger = get_logger()
_PREFS_LOCK = threading.RLock()

# Controleer constante consistentie op importmoment
assert MIC_GLOBAL_KEYS[0] == "AuxAudioDevice1"
assert DESKTOP_GLOBAL_KEYS[0] == "DesktopAudioDevice1"
assert all(ch in VALID_CHANNEL_SETUPS for ch in ("Mono", "Stereo"))


def clean_track_names(names: Any) -> List[str]:
    """Geef een schone lijst van 3 spoorlabels (voor Track1Name..Track3Name)."""
    clean: List[str] = []
    if isinstance(names, list):
        for item in names[:3]:
            if isinstance(item, str) and item.strip():
                # Newlines verwijderen voor INI-veiligheid
                clean.append(" ".join(item.strip().split()))
    for fallback in DEFAULT_TRACK_NAMES:
        if len(clean) >= 3:
            break
        clean.append(fallback)
    return clean[:3]


def build_audio_settings(
    base: Optional[Dict[str, Any]] = None,
    overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Bouw een consistente audio-dictionary met spoor-tellers, bitmasken en mixers.

    Beide invoerdicts zijn optioneel; velden die ontbreken vallen terug op standaard
    (48 kHz, Stereo, mix aan, namen Microfoon / Systeemgeluid / Mix).
    """
    merged: Dict[str, Any] = {}
    if isinstance(base, dict):
        merged.update(base)
    if isinstance(overrides, dict):
        for k, v in overrides.items():
            if v is not None:
                merged[k] = v

    include_mix = merged.get("include_mix", True)
    include_mix = bool(include_mix)

    try:
        sample_rate = int(merged.get("sample_rate", 48000))
    except (TypeError, ValueError):
        sample_rate = 48000
    if sample_rate not in (44100, 48000):
        sample_rate = 48000

    try:
        channels = int(merged.get("channels", 2))
    except (TypeError, ValueError):
        channels = 2
    if channels not in (1, 2):
        channels = 2

    track_names = clean_track_names(merged.get("track_names", DEFAULT_TRACK_NAMES))

    if include_mix:
        rec_tracks = 7      # 1 | 2 | 4  -> sporen 1, 2 en 3 opnemen
        mic_mixers = 5      # 1 | 4      -> sporen 1 en 3
        desktop_mixers = 6  # 2 | 4      -> sporen 2 en 3
        num_tracks = 3
    else:
        rec_tracks = 3      # 1 | 2      -> sporen 1 en 2 opnemen
        mic_mixers = 1      # alleen spoor 1
        desktop_mixers = 2  # alleen spoor 2
        num_tracks = 2

    return {
        "sample_rate": sample_rate,
        "channels": channels,
        "include_mix": include_mix,
        "num_tracks": num_tracks,
        "rec_tracks": rec_tracks,
        "mic_mixers": mic_mixers,
        "desktop_mixers": desktop_mixers,
        "track_names": track_names,
        "track_bitrate_kbps": DEFAULT_TRACK_BITRATE_KBPS,
    }


def get_default_saved_audio_preferences() -> Dict[str, Any]:
    """Voorkeuren zoals opgeslagen in preferences.json (alleen keuzevelden)."""
    return {
        "include_mix": True,
        "track_names": list(DEFAULT_TRACK_NAMES),
        "sample_rate": 48000,
    }


def load_audio_preferences() -> Dict[str, Any]:
    """Lees opgeslagen audio-voorkeuren uit %LOCALAPPDATA%/OBS4KOptimizer/preferences.json."""
    prefs = get_default_saved_audio_preferences()
    path = utils.get_preferences_path()
    try:
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                block = data.get("audio") if isinstance(data.get("audio"), dict) else data
                if isinstance(block, dict):
                    for k in ("include_mix", "track_names", "sample_rate"):
                        if k in block:
                            prefs[k] = block[k]
    except Exception as e:
        logger.debug("Kon audio preferences.json niet lezen (%s), gebruik standaard", e)
    # Normaliseer naar schone keuzevelden
    try:
        sr = int(prefs.get("sample_rate") or 48000)
    except (TypeError, ValueError):
        sr = 48000
    if sr not in (44100, 48000):
        sr = 48000
    return {
        "include_mix": bool(prefs.get("include_mix", True)),
        "track_names": clean_track_names(prefs.get("track_names")),
        "sample_rate": sr,
    }


def save_audio_preferences(prefs: Dict[str, Any]) -> Dict[str, Any]:
    """
    Sla audio-voorkeuren persistent op en geef de volledige effectieve audio-config terug.

    Geeft een dict terug met `include_mix`, `track_names`, `sample_rate`, `num_tracks`,
    `rec_tracks`, `mic_mixers`, `desktop_mixers`, `channels` en `saved: True`.
    """
    with _PREFS_LOCK:
        return _save_audio_preferences_locked(prefs)


def _save_audio_preferences_locked(prefs: Dict[str, Any]) -> Dict[str, Any]:
    current = load_audio_preferences()
    updates: Dict[str, Any] = {}
    if isinstance(prefs, dict):
        if "include_mix" in prefs:
            updates["include_mix"] = bool(prefs["include_mix"])
        if "track_names" in prefs:
            names = clean_track_names(prefs["track_names"])
            # Als minder dan 3 namen expliciet zijn meegegeven, vul dan niet stiekem over:
            # clean_track_names vult met standaardnamen op (gedocumenteerd gedrag).
            updates["track_names"] = names
        if "sample_rate" in prefs:
            try:
                sr = int(prefs["sample_rate"])
                if sr in (44100, 48000):
                    updates["sample_rate"] = sr
            except (TypeError, ValueError):
                pass

    clean = {
        "include_mix": updates.get("include_mix", current["include_mix"]),
        "track_names": updates.get("track_names", current["track_names"]),
        "sample_rate": updates.get("sample_rate", current["sample_rate"]),
    }

    path = utils.get_preferences_path()
    payload = {"audio": clean}
    utils.atomic_write_bytes(
        path, (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    )

    result = build_audio_settings(overrides=clean)
    result["saved"] = True
    result["preferences_file"] = str(path)
    return result


def apply_audio_preferences_to_settings(
    settings: Dict[str, Any],
    audio_preferences: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Kopie van settings met vernieuwde, consistente `audio` sectie."""
    out = dict(settings)
    base_audio = settings.get("audio") if isinstance(settings.get("audio"), dict) else None
    out["audio"] = build_audio_settings(base=base_audio, overrides=audio_preferences)
    return out


def configure_audio_tracks(profile_dir: Path, track_config: Dict[str, Any]) -> bool:
    """
    Schrijf audiosporen naar basic.ini van het opgegeven profiel:
    [Audio] SampleRate + ChannelSetup en [AdvOut] RecTracks (bitmask), Track1..6Name, Track1..6Bitrate.

    Schrijft NOOIT naar record.ini!
    """
    try:
        cfg = build_audio_settings(base=track_config)
        ini_path = Path(profile_dir) / "basic.ini"
        ini = ObsIni.from_file(ini_path) if ini_path.exists() else ObsIni()

        ini.set("Audio", "SampleRate", cfg["sample_rate"])
        ini.set("Audio", "ChannelSetup", "Mono" if cfg["channels"] == 1 else "Stereo")

        write_track_keys_into_advout(ini, cfg)
        ini.save(ini_path)
        logger.info("Audio-instellingen in basic.ini geschreven: %s", cfg)
        return True
    except Exception as e:
        logger.error("Audio-configuratie schrijven mislukt: %s", e)
        return False


def write_track_keys_into_advout(ini: ObsIni, cfg: Dict[str, Any]) -> None:
    """Zet RecTracks (integer bitmask), Track1..6Name en Track1..6Bitrate in [AdvOut]."""
    ini.set("AdvOut", "RecTracks", int(cfg["rec_tracks"]))
    names = clean_track_names(cfg["track_names"])
    for idx in range(1, 7):
        label = names[idx - 1] if idx <= 3 else f"Spoor {idx}"
        ini.set("AdvOut", f"Track{idx}Name", label)
    for idx in range(1, 7):
        ini.set("AdvOut", f"Track{idx}Bitrate", cfg["track_bitrate_kbps"])


def apply_audio_routing_to_scene_data(
    data: Dict[str, Any],
    audio_cfg: Dict[str, Any],
    single_track: bool = False,
) -> Dict[str, int]:
    """
    Pas `mixers` aan op een IN-MEMORY kopie van een scene-collectie dictionary.

    - Microfoon: top-level AuxAudioDevice1..4 en bronnen in `sources` met id in MIC_SOURCE_IDS.
    - Systeemgeluid (desktop): top-level DesktopAudioDevice1 en 2 en bronnen met id in DESKTOP_SOURCE_IDS.
    - Scene/group containers en andere bronnen (game capture, browser, media, beeld) laten we
      ongemoeid zodat hun originele structuur en trackmixen behouden blijven.
    - `single_track=True` (bijv. voor FLV dat maar 1 audiospoor kan opnemen): routeer zowel
      microfoon als systeemgeluid naar mix 1 (spoor 1).
    """
    cfg = build_audio_settings(base=audio_cfg)
    if single_track:
        mic_mixers = 1
        desktop_mixers = 1
    else:
        mic_mixers = cfg["mic_mixers"]
        desktop_mixers = cfg["desktop_mixers"]

    stats = {
        "mic_sources": 0,
        "desktop_sources": 0,
        "mic_mixers": mic_mixers,
        "desktop_mixers": desktop_mixers,
    }

    for key in MIC_GLOBAL_KEYS:
        obj = data.get(key)
        if isinstance(obj, dict):
            obj["mixers"] = mic_mixers
            stats["mic_sources"] += 1

    for key in DESKTOP_GLOBAL_KEYS:
        obj = data.get(key)
        if isinstance(obj, dict):
            obj["mixers"] = desktop_mixers
            stats["desktop_sources"] += 1

    def visit_sources(items: Any) -> None:
        if not isinstance(items, list):
            return
        for src in items:
            if not isinstance(src, dict):
                continue
            sid = str(src.get("id", ""))
            if sid in MIC_SOURCE_IDS:
                src["mixers"] = mic_mixers
                stats["mic_sources"] += 1
            elif sid in DESKTOP_SOURCE_IDS:
                src["mixers"] = desktop_mixers
                stats["desktop_sources"] += 1
            # Eventuele geneste lijst met bronnen (indien aanwezig in JSON)
            if "sources" in src:
                visit_sources(src.get("sources"))

    visit_sources(data.get("sources"))
    return stats


def get_default_audio_devices() -> Dict[str, str]:
    """Detecteer standaard microfoon/speaker op Windows (best effort, valt terug op 'Default')."""
    devices = {"microphone": "Default", "speaker": "Default"}
    if not utils._IS_WINDOWS:
        return devices

    try:
        result = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-CimInstance Win32_SoundDevice | Select-Object -First 1 -ExpandProperty Name",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            name = result.stdout.strip().splitlines()[0].strip()
            devices["speaker"] = name
    except Exception as e:
        logger.debug("Audio-apparaat detectie mislukt: %s", e)
    return devices


def generate_audio_routing_guide(
    track_names: Optional[List[str]] = None,
    include_mix: bool = True,
) -> str:
    """Instructie-tekst die exact beschrijft wat de tool zet en hoe je het in OBS controleert."""
    names = clean_track_names(track_names)
    cfg = build_audio_settings(
        base={"track_names": names, "include_mix": include_mix}
    )

    lines = [
        "=" * 64,
        "AUDIO-SPOREN IN HET PROFIEL '4K OPTIMIZER'",
        "=" * 64,
        "",
        "Deze routing wordt automatisch gezet in:",
        "  - basic.ini van het aparte profiel '4K Optimizer' ([Audio] en [AdvOut] RecTracks,",
        "    Track1Name..Track6Name). Er wordt NOOIT een record.ini aangemaakt.",
        "  - bron-mixers in de kopie van je scene-collectie ('4K Optimizer.json').",
        "Je originele profiel en originele scene-collectie blijven ongemoeid!",
        "",
        f"Opgenomen sporen (RecTracks = {cfg['rec_tracks']}, bitmask):",
        f"  Spoor 1 ('{names[0]}'): microfoon          (mic-bronnen mixers={cfg['mic_mixers']})",
        f"  Spoor 2 ('{names[1]}'): systeemgeluid      (desktop-bronnen mixers={cfg['desktop_mixers']})",
    ]
    if include_mix:
        lines.append(
            f"  Spoor 3 ('{names[2]}'): mix van beide    (beide bronnen hebben bit 4 aan: "
            "mic 5 = 1+4, desktop 6 = 2+4)"
        )
    else:
        lines.append("  Spoor 3 (Mix): UITGESCHAKELD voor opname (RecTracks=3, alleen spoor 1 en 2).")

    lines.extend([
        "",
        "Controle in OBS na het opnieuw opstarten (OBS was gesloten bij het schrijven):",
        "  1. Open OBS en kies rechtsonder bij Profiel: '4K Optimizer' en bij Scene Collectie: '4K Optimizer'",
        "     (staan al actief gezet in de OBS-configuratie; je originele keuzes zijn herstelbaar via Back-up terugzetten).",
        "  2. Open Bewerken > Geavanceerde audio-eigenschappen en controleer per bron welke sporen (1-6) aan staan.",
        "  3. Let op extra audio-bronnen die je zelf per bron hebt toegevoegd (zoals Game Capture audio of een",
        "     Media bron): die laat de tool met rust. Pas hun sporen zo nodig zelf aan in datzelfde scherm.",
        "  4. Begin met een korte testopname van 15 seconden. In een editor of VLC kun je per audiospoor schakelen.",
        "  5. Open je video-editor liever MKV niet direct? Gebruik in OBS: Bestand > Opnames herverpakken (Remux)",
        "     om verliesloos naar .mp4 te converteren (belangrijk voor editors zonder MKV-import zoals DaVinci Resolve).",
        "=" * 64,
    ])
    return "\n".join(lines)


def generate_audio_config_summary(track_config: Dict[str, Any]) -> str:
    cfg = build_audio_settings(base=track_config)
    lines = [
        "Audio-configuratie:",
        f"  Sample rate:   {cfg['sample_rate']} Hz",
        f"  Kanalen:       {'Stereo' if cfg['channels'] == 2 else 'Mono'}",
        f"  Opgenomen sporen: {cfg['num_tracks']} (RecTracks={cfg['rec_tracks']})",
    ]
    for i, name in enumerate(cfg["track_names"][:cfg["num_tracks"]], 1):
        lines.append(f"    Spoor {i}: {name}")
    return "\n".join(lines)


def validate_audio_tracks(settings: Dict[str, Any]) -> Tuple[bool, List[str]]:
    errors: List[str] = []
    sample_rate = settings.get("sample_rate", 48000)
    if sample_rate not in (44100, 48000):
        errors.append(f"Ongeldige sample rate: {sample_rate} (verwacht 44100 of 48000)")

    track_names = settings.get("track_names", DEFAULT_TRACK_NAMES)
    if not isinstance(track_names, list) or len(track_names) < 3:
        errors.append("track_names moet minimaal 3 spoor-namen bevatten")
    elif not all(isinstance(n, str) and n.strip() for n in track_names[:3]):
        errors.append("De eerste 3 track-namen moeten niet-lege tekststrings zijn")

    include_mix = settings.get("include_mix", True)
    expected_num = 3 if include_mix else 2
    num_tracks = settings.get("num_tracks", expected_num)
    if num_tracks != expected_num:
        errors.append(
            f"num_tracks ({num_tracks}) komt niet overeen met include_mix={include_mix} (verwacht {expected_num})"
        )
    rec_tracks = settings.get("rec_tracks", 7 if include_mix else 3)
    if rec_tracks != (7 if include_mix else 3):
        errors.append(f"Ongeldige RecTracks bitmask: {rec_tracks}")

    return len(errors) == 0, errors
