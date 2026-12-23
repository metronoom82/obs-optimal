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

import copy
import json
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .constants import (
    AUDIO_SOURCE_KINDS,
    APP_CAPTURE_PRIORITY_EXE,
    APP_CAPTURE_SOURCE_ID,
    DEFAULT_FILTER_PRESET,
    DEFAULT_ROUTING,
    DEFAULT_TRACK_NAMES,
    DEFAULT_TRACK_NAMES_4,
    DEFAULT_TRACK_BITRATE_KBPS,
    DESKTOP_GLOBAL_KEYS,
    DESKTOP_SOURCE_IDS,
    DISCORD_SOURCE_NAME,
    DISCORD_SOURCE_UUID,
    FILTER_FIELD_RANGES,
    FILTER_FIELDS,
    FILTER_NAME_SUFFIX,
    FILTER_PRESETS,
    FILTER_PRESET_VALUES,
    GAME_SOURCE_NAME,
    GAME_SOURCE_UUID,
    MIC_GLOBAL_KEYS,
    MIC_SOURCE_IDS,
    ROUTING_TRACK_MAX,
    ROUTING_TRACK_MIN,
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
    """Geef een schone lijst van spoorlabels (3 namen, of 4 als er 4 zijn aangeleverd).

    - 3 ingevoerde namen -> legacy model (Track1Name..Track3Name), precies zoals altijd.
    - 4 ingevoerde namen -> uitgebreid model met spoor 4 (Track1Name..Track4Name).
    - Een lege positie krijgt de standaardnaam vóór die positie (dus een lege 4e naam
      wordt "Alles", geen "Game").
    """
    raw = names if isinstance(names, list) else []
    want4 = len(raw) >= 4
    target = 4 if want4 else 3
    defaults = DEFAULT_TRACK_NAMES_4 if want4 else DEFAULT_TRACK_NAMES
    clean: List[str] = []
    for i, item in enumerate(raw[:target]):
        if isinstance(item, str) and item.strip():
            # Newlines/spaties samenpersen voor INI-veiligheid
            clean.append(" ".join(item.strip().split()))
        else:
            # Lege of niet-tekstuele plek: standaardnaam voor precies die positie.
            clean.append(defaults[i])
    for i in range(len(clean), target):
        clean.append(defaults[i])
    return clean[:target]


def tracks_to_mask(tracks: Any) -> int:
    """Zet een lijst spoor-nummers (1..4) om naar een OBS mixers/RecTracks bitmask."""
    mask = 0
    if isinstance(tracks, (list, tuple)):
        for t in tracks:
            try:
                ti = int(t)
            except (TypeError, ValueError):
                continue
            if ROUTING_TRACK_MIN <= ti <= ROUTING_TRACK_MAX:
                mask |= 1 << (ti - 1)
    return mask


def normalize_routing(routing: Any) -> Dict[str, List[int]]:
    """Schoon een routing-dict op naar {mic/game/discord: [unieke sporen 1..4]} (gesorteerd)."""
    raw = routing if isinstance(routing, dict) else {}
    out: Dict[str, List[int]] = {}
    for kind in AUDIO_SOURCE_KINDS:
        value = raw.get(kind, DEFAULT_ROUTING[kind])
        tracks: List[int] = []
        if isinstance(value, (list, tuple)):
            for v in value:
                try:
                    t = int(v)
                except (TypeError, ValueError):
                    continue
                if ROUTING_TRACK_MIN <= t <= ROUTING_TRACK_MAX and t not in tracks:
                    tracks.append(t)
        else:
            tracks = list(DEFAULT_ROUTING[kind])
        out[kind] = sorted(tracks)
    return out


def normalize_filter_cfg(cfg: Any) -> Optional[Dict[str, Any]]:
    """Schoon filter-instellingen op: enabled + preset + per-bron waarden binnen OBS-grenzen."""
    if not isinstance(cfg, dict):
        return None
    enabled = bool(cfg.get("enabled", True))
    preset = str(cfg.get("preset", DEFAULT_FILTER_PRESET))
    if preset not in FILTER_PRESETS:
        preset = DEFAULT_FILTER_PRESET
    base = FILTER_PRESET_VALUES.get(preset) or FILTER_PRESET_VALUES[DEFAULT_FILTER_PRESET]
    raw_sources = cfg.get("sources") if isinstance(cfg.get("sources"), dict) else {}
    sources: Dict[str, Dict[str, float]] = {}
    for kind in AUDIO_SOURCE_KINDS:
        vals: Dict[str, float] = dict(base[kind])
        kv = raw_sources.get(kind)
        if isinstance(kv, dict):
            for field in FILTER_FIELDS:
                if field in kv:
                    try:
                        num = float(kv[field])
                    except (TypeError, ValueError):
                        continue
                    lo, hi = FILTER_FIELD_RANGES[field]
                    vals[field] = min(max(num, lo), hi)
        sources[kind] = vals
    return {"enabled": enabled, "preset": preset, "sources": sources}


def _clean_process_name(value: Any) -> str:
    """Procesnaam veilig maken voor het OBS `window`-veld (geen ':', '/', '\\', max 120 tekens)."""
    if not isinstance(value, str):
        return ""
    cleaned = "".join(ch for ch in value.strip() if ch.isprintable() and ch not in ":/\\")
    return cleaned[:120]


def normalize_app_capture(cfg: Any) -> Dict[str, Any]:
    """Application Audio Capture-voorkeuren: Discord aan/uit + procesnamen voor Discord en spel."""
    raw = cfg if isinstance(cfg, dict) else {}
    discord_process = _clean_process_name(raw.get("discord_process", "Discord.exe")) or "Discord.exe"
    game_process = _clean_process_name(raw.get("game_process", ""))
    return {
        "discord_enabled": bool(raw.get("discord_enabled", True)),
        "discord_process": discord_process,
        "game_process": game_process,
    }


def build_filter_chain(kind: str, filter_cfg: Any) -> Optional[List[Dict[str, Any]]]:
    """Bouw de OBS-filterketen gain -> compressor -> limiter voor een bron-soort.

    Geverifieerd tegen obs-studio broncode: de JSON `filters`-array op een bron-object staat in
    VERWERKINGSVOLGORDE (obs.c: obs_save_source spelled de interne array om bij opslaan, en
    obs_load_source_type voegt toe met da_insert(0) -> filters[0] wordt als eerste verwerkt in
    filter_async_audio). Instellingen: gain "db", compressor "ratio"/"threshold"/"attack_time"/
    "release_time"/"output_gain"/"sidechain_source", limiter "threshold"/"release_time".
    """
    if not isinstance(filter_cfg, dict) or not filter_cfg.get("enabled"):
        return None
    if str(filter_cfg.get("preset", DEFAULT_FILTER_PRESET)) == "uit":
        return None
    values = (filter_cfg.get("sources") or {}).get(kind) or FILTER_PRESET_VALUES[DEFAULT_FILTER_PRESET][kind]
    return [
        {
            "id": "gain_filter",
            "name": f"Gain{FILTER_NAME_SUFFIX}",
            "enabled": True,
            "settings": {"db": round(float(values["gain_db"]), 1)},
        },
        {
            "id": "compressor_filter",
            "name": f"Compressor{FILTER_NAME_SUFFIX}",
            "enabled": True,
            "settings": {
                "ratio": round(float(values["ratio"]), 1),
                "threshold": round(float(values["threshold_db"]), 1),
                "attack_time": int(values["attack_ms"]),
                "release_time": int(values["release_ms"]),
                "output_gain": round(float(values["makeup_db"]), 1),
                "sidechain_source": "none",
            },
        },
        {
            "id": "limiter_filter",
            "name": f"Limiter{FILTER_NAME_SUFFIX}",
            "enabled": True,
            "settings": {"threshold": round(float(values["limiter_db"]), 1), "release_time": 60},
        },
    ]


def _attach_filters(source_obj: Dict[str, Any], chain: Optional[List[Dict[str, Any]]]) -> bool:
    """Zet onze eigen filterketen op een bron-object; bestaande (gebruikers-)filters blijven ervoor staan."""
    existing = [f for f in source_obj.get("filters", []) if isinstance(f, dict)]
    kept = [f for f in existing if not str(f.get("name", "")).endswith(FILTER_NAME_SUFFIX)]
    if chain is None:
        if len(kept) != len(existing):
            if kept:
                source_obj["filters"] = kept
            else:
                source_obj.pop("filters", None)
            return True
        return False
    source_obj["filters"] = kept + copy.deepcopy(chain)
    return True


def build_audio_settings(
    base: Optional[Dict[str, Any]] = None,
    overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Bouw een consistente audio-dictionary met spoor-tellers, bitmasken en mixers.

    Beide invoerdicts zijn optioneel; velden die ontbreken vallen terug op standaard
    (48 kHz, Stereo, mix aan, namen Microfoon / Systeemgeluid / Mix).

    Nieuw (audio-extra): als `routing` een dict is, geldt het uitgebreide model met
    instelbare sporen 1..4 (game/mic/discord), optionele filterketens (`filters`) en
    Application Audio Capture (`app_capture`). Zonder `routing` blijft het legacy
    3-sporen model (include_mix) exact zoals altijd werken.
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

    routing_raw = merged.get("routing")
    routing = normalize_routing(routing_raw) if isinstance(routing_raw, dict) else None
    filter_cfg = normalize_filter_cfg(merged.get("filters"))
    app_capture = normalize_app_capture(merged.get("app_capture")) if routing is not None else None

    if routing is not None:
        mic_mixers = tracks_to_mask(routing["mic"])
        desktop_mixers = tracks_to_mask(routing["game"])
        discord_mixers = tracks_to_mask(routing["discord"])
        rec_tracks = mic_mixers | desktop_mixers | discord_mixers
        used_tracks = routing["mic"] + routing["game"] + routing["discord"]
        num_tracks = max(used_tracks) if used_tracks else 1
    elif include_mix:
        rec_tracks = 7      # 1 | 2 | 4  -> sporen 1, 2 en 3 opnemen
        mic_mixers = 5      # 1 | 4      -> sporen 1 en 3
        desktop_mixers = 6  # 2 | 4      -> sporen 2 en 3
        discord_mixers = 0  # geen Discord-bron in het legacy model
        num_tracks = 3
    else:
        rec_tracks = 3      # 1 | 2      -> sporen 1 en 2 opnemen
        mic_mixers = 1      # alleen spoor 1
        desktop_mixers = 2  # alleen spoor 2
        discord_mixers = 0
        num_tracks = 2

    return {
        "sample_rate": sample_rate,
        "channels": channels,
        "include_mix": include_mix,
        "num_tracks": num_tracks,
        "rec_tracks": rec_tracks,
        "mic_mixers": mic_mixers,
        "desktop_mixers": desktop_mixers,
        "discord_mixers": discord_mixers,
        "track_names": track_names,
        "track_bitrate_kbps": DEFAULT_TRACK_BITRATE_KBPS,
        "routing": routing,
        "filters": filter_cfg,
        "app_capture": app_capture,
    }


def get_default_saved_audio_preferences() -> Dict[str, Any]:
    """Voorkeuren zoals opgeslagen in preferences.json (alleen keuzevelden)."""
    return {
        "include_mix": True,
        "track_names": list(DEFAULT_TRACK_NAMES),
        "sample_rate": 48000,
        "routing": None,
        "filters": None,
        "app_capture": None,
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
                    for k in ("include_mix", "track_names", "sample_rate", "routing", "filters", "app_capture"):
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
    routing_raw = prefs.get("routing")
    filters_raw = prefs.get("filters")
    app_raw = prefs.get("app_capture")
    return {
        "include_mix": bool(prefs.get("include_mix", True)),
        "track_names": clean_track_names(prefs.get("track_names")),
        "sample_rate": sr,
        "routing": normalize_routing(routing_raw) if isinstance(routing_raw, dict) else None,
        "filters": normalize_filter_cfg(filters_raw),
        "app_capture": normalize_app_capture(app_raw) if isinstance(app_raw, dict) else None,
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
        if "routing" in prefs:
            updates["routing"] = (
                normalize_routing(prefs["routing"]) if isinstance(prefs["routing"], dict) else None
            )
        if "filters" in prefs:
            updates["filters"] = normalize_filter_cfg(prefs["filters"])
        if "app_capture" in prefs:
            updates["app_capture"] = (
                normalize_app_capture(prefs["app_capture"]) if isinstance(prefs["app_capture"], dict) else None
            )

    clean = {
        "include_mix": updates.get("include_mix", current["include_mix"]),
        "track_names": updates.get("track_names", current["track_names"]),
        "sample_rate": updates.get("sample_rate", current["sample_rate"]),
        "routing": updates.get("routing", current["routing"]),
        "filters": updates.get("filters", current["filters"]),
        "app_capture": updates.get("app_capture", current["app_capture"]),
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
        label = names[idx - 1] if idx <= len(names) else f"Spoor {idx}"
        ini.set("AdvOut", f"Track{idx}Name", label)
    for idx in range(1, 7):
        ini.set("AdvOut", f"Track{idx}Bitrate", cfg["track_bitrate_kbps"])


def _find_target_scene(data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Vind de doel-scène in een scene-collectie (huidige/programma-scene, anders de eerste 'scene')."""
    current = data.get("current_program_scene") or data.get("current_scene")
    candidates: List[Dict[str, Any]] = []
    for key in ("sources", "scenes"):
        arr = data.get(key)
        if isinstance(arr, list):
            candidates.extend(e for e in arr if isinstance(e, dict) and e.get("id") == "scene")
    if isinstance(current, str) and current:
        for cand in candidates:
            if cand.get("name") == current:
                return cand
    return candidates[0] if candidates else None


def _find_source_by_name(data: Dict[str, Any], name: str) -> Optional[Dict[str, Any]]:
    """Zoek een bron-object (top-level lijsten + geneste 'sources') op naam."""
    for key in ("sources", "scenes"):
        arr = data.get(key)
        if not isinstance(arr, list):
            continue
        stack: List[Any] = list(arr)
        while stack:
            item = stack.pop(0)
            if not isinstance(item, dict):
                continue
            if item.get("name") == name:
                return item
            nested = item.get("sources")
            if isinstance(nested, list):
                stack.extend(nested)
    return None


def _ensure_app_capture_source(
    data: Dict[str, Any],
    *,
    name: str,
    kind: str,
    process: str,
    mask: int,
    filter_cfg: Optional[Dict[str, Any]],
    uuid: str,
) -> int:
    """
    Maak (of werk bij) een Application Audio Capture bron + scene-item in de scene-collectie-KOPIE.

    Geverifieerd tegen obs-studio broncode:
    - settings `window` = "titel:klasse:exe" (lege delen toegestaan; strlist_split met include_empty),
    - `priority` = 2 (WINDOW_PRIORITY_EXE) matcht uitsluitend op de executable-naam,
    - bron-object hoort in de top-level `sources`-lijst (OBSBasic_SceneCollections.cpp Save),
    - scene-item verwijst met `source_uuid` (36 tekens) + naam naar de bron (obs-scene.c scene_load_item
      valt terug op naam als uuid niet gevonden wordt), met `visible: true` (standaard is false!).
    Geeft 1 terug als de bron nieuw was, anders 0.
    """
    window_value = f"::{process}"
    src = _find_source_by_name(data, name)
    created = 0
    if src is None:
        src = {
            "id": APP_CAPTURE_SOURCE_ID,
            "name": name,
            "uuid": uuid,
            "settings": {"window": window_value, "priority": APP_CAPTURE_PRIORITY_EXE},
            "mixers": mask,
            "volume": 1.0,
            "balance": 0.5,
            "sync": 0,
            "enabled": True,
            "muted": False,
        }
        top = data.get("sources")
        if not isinstance(top, list):
            top = []
            data["sources"] = top
        top.append(src)
        created = 1
    else:
        settings = dict(src.get("settings")) if isinstance(src.get("settings"), dict) else {}
        settings.update({"window": window_value, "priority": APP_CAPTURE_PRIORITY_EXE})
        src["settings"] = settings
        src["mixers"] = mask

    _attach_filters(src, build_filter_chain(kind, filter_cfg))

    scene = _find_target_scene(data)
    if scene is not None:
        if not isinstance(scene.get("settings"), dict):
            scene["settings"] = {}
        items = scene["settings"].get("items")
        if not isinstance(items, list):
            items = []
            scene["settings"]["items"] = items
        if not any(isinstance(i, dict) and i.get("name") == name for i in items):
            max_id = 0
            for i in items:
                if isinstance(i, dict):
                    try:
                        max_id = max(max_id, int(i.get("id") or 0))
                    except (TypeError, ValueError):
                        pass
            items.append(
                {
                    "name": name,
                    "source_uuid": uuid,
                    "visible": True,
                    "locked": False,
                    "rot": 0,
                    "pos": {"x": 0.0, "y": 0.0},
                    "scale": {"x": 1.0, "y": 1.0},
                    "bounds": {"x": 0.0, "y": 0.0},
                    "id": max_id + 1,
                }
            )
    return created


def _apply_routing_with_extras(
    data: Dict[str, Any],
    cfg: Dict[str, Any],
    single_track: bool = False,
) -> Dict[str, Any]:
    """Routing-model: mixers per gekozen spoor + filterketens + Application Audio Capture bronnen."""
    filter_cfg = cfg.get("filters")
    app_capture = cfg.get("app_capture") or normalize_app_capture({})

    mic_mask = 1 if single_track else int(cfg["mic_mixers"])
    game_mask = 1 if single_track else int(cfg["desktop_mixers"])
    discord_mask = 1 if single_track else int(cfg["discord_mixers"])
    masks = {"mic": mic_mask, "game": game_mask, "discord": discord_mask}

    stats: Dict[str, Any] = {
        "mic_sources": 0,
        "desktop_sources": 0,
        "discord_sources": 0,
        "mic_mixers": mic_mask,
        "desktop_mixers": game_mask,
        "discord_mixers": discord_mask,
        "filters_attached": 0,
        "app_capture_created": 0,
        "model": "routing",
    }

    def route(obj: Dict[str, Any], kind: str) -> None:
        obj["mixers"] = masks[kind]
        if kind == "mic":
            stats["mic_sources"] += 1
        elif kind == "game":
            stats["desktop_sources"] += 1
        else:
            stats["discord_sources"] += 1
        if _attach_filters(obj, build_filter_chain(kind, filter_cfg)):
            stats["filters_attached"] += 1

    for key in MIC_GLOBAL_KEYS:
        obj = data.get(key)
        if isinstance(obj, dict):
            route(obj, "mic")
    for key in DESKTOP_GLOBAL_KEYS:
        obj = data.get(key)
        if isinstance(obj, dict):
            route(obj, "game")

    def visit_sources(items: Any) -> None:
        if not isinstance(items, list):
            return
        for src in items:
            if not isinstance(src, dict):
                continue
            sid = str(src.get("id", ""))
            name = str(src.get("name", ""))
            if name == DISCORD_SOURCE_NAME:
                kind: Optional[str] = "discord"
            elif name == GAME_SOURCE_NAME:
                kind = "game"
            elif sid in MIC_SOURCE_IDS:
                kind = "mic"
            elif sid in DESKTOP_SOURCE_IDS:
                # Let op: wasapi_process_output_capture (Application Audio Capture) valt hieronder;
                # alleen onze eigen gemarkeerde bronnen krijgen de Discord/Spel-routing.
                kind = "game"
            else:
                kind = None
            if kind is not None:
                route(src, kind)
            nested = src.get("sources")
            if isinstance(nested, list):
                visit_sources(nested)

    visit_sources(data.get("sources"))
    visit_sources(data.get("scenes"))

    if app_capture.get("discord_enabled") and app_capture.get("discord_process") and discord_mask > 0:
        stats["app_capture_created"] += _ensure_app_capture_source(
            data,
            name=DISCORD_SOURCE_NAME,
            kind="discord",
            process=str(app_capture["discord_process"]),
            mask=discord_mask,
            filter_cfg=filter_cfg,
            uuid=DISCORD_SOURCE_UUID,
        )
    if app_capture.get("game_process") and game_mask > 0:
        stats["app_capture_created"] += _ensure_app_capture_source(
            data,
            name=GAME_SOURCE_NAME,
            kind="game",
            process=str(app_capture["game_process"]),
            mask=game_mask,
            filter_cfg=filter_cfg,
            uuid=GAME_SOURCE_UUID,
        )
    return stats


def apply_audio_routing_to_scene_data(
    data: Dict[str, Any],
    audio_cfg: Dict[str, Any],
    single_track: bool = False,
) -> Dict[str, Any]:
    """
    Pas `mixers` aan op een IN-MEMORY kopie van een scene-collectie dictionary.

    Legacy model (zonder `routing` in audio_cfg) — exact zoals altijd:
    - Microfoon: top-level AuxAudioDevice1..4 en bronnen in `sources` met id in MIC_SOURCE_IDS.
    - Systeemgeluid (desktop): top-level DesktopAudioDevice1 en 2 en bronnen met id in DESKTOP_SOURCE_IDS.
    - Scene/group containers en andere bronnen (game capture, browser, media, beeld) laten we
      ongemoeid zodat hun originele structuur en trackmixen behouden blijven.
    - `single_track=True` (bijv. voor FLV dat maar 1 audiospoor kan opnemen): routeer zowel
      microfoon als systeemgeluid naar mix 1 (spoor 1).

    Routing-model (met `routing` in audio_cfg) — de audio-extra:
    - Instelbare spoor-maskers per bron-soort (game/mic/discord), incl. spoor 4 "Alles".
    - Optionele filterketens (gain/compressor/limiter) op elke audio-bron in de kopie.
    - Application Audio Capture bronnen voor Discord (en optioneel je spel) worden toegevoegd
      aan de kopie + doel-scène, met zichtbaar scene-item.
    """
    cfg = build_audio_settings(base=audio_cfg)
    if cfg.get("routing") is not None:
        return _apply_routing_with_extras(data, cfg, single_track=single_track)

    if single_track:
        mic_mixers = 1
        desktop_mixers = 1
    else:
        mic_mixers = cfg["mic_mixers"]
        desktop_mixers = cfg["desktop_mixers"]

    stats: Dict[str, Any] = {
        "mic_sources": 0,
        "desktop_sources": 0,
        "mic_mixers": mic_mixers,
        "desktop_mixers": desktop_mixers,
        "model": "legacy",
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
    prefs: Optional[Dict[str, Any]] = None,
) -> str:
    """Instructie-tekst die exact beschrijft wat de tool zet en hoe je het in OBS controleert.

    Als `prefs` (volledige geladen audio-voorkeuren) een `routing`-dict bevat, toont de guide
    het uitgebreide 4-sporen model met filters en Application Audio Capture.
    """
    if isinstance(prefs, dict):
        cfg = build_audio_settings(base=prefs)
    else:
        cfg = build_audio_settings(
            base={"track_names": clean_track_names(track_names), "include_mix": include_mix}
        )
    names = cfg["track_names"]
    routing = cfg.get("routing")

    if routing is not None:
        app_capture = cfg.get("app_capture") or normalize_app_capture({})
        lines = [
            "=" * 64,
            "AUDIO-ROUTING (UITGEBREID MODEL) IN HET PROFIEL '4K OPTIMIZER'",
            "=" * 64,
            "",
            "Deze routing wordt automatisch gezet in:",
            "  - basic.ini van het aparte profiel '4K Optimizer' ([Audio] en [AdvOut] RecTracks,",
            "    Track1Name..Track6Name). Er wordt NOOIT een record.ini aangemaakt.",
            "  - bron-mixers, filterketens en App-capture bronnen in de kopie van je",
            "    scene-collectie ('4K Optimizer.json').",
            "Je originele profiel en originele scene-collectie blijven ongemoeid!",
            "",
            f"Opgenomen sporen (RecTracks = {cfg['rec_tracks']}, bitmask):",
        ]
        kind_labels = {"game": "Gamegeluid", "mic": "Microfoon", "discord": "Discord"}
        for track_no in range(1, cfg["num_tracks"] + 1):
            label = names[track_no - 1] if track_no - 1 < len(names) else f"Spoor {track_no}"
            kinds_on = [k for k in AUDIO_SOURCE_KINDS if track_no in routing[k]]
            src_txt = ", ".join(kind_labels[k] for k in kinds_on) or "(geen bron)"
            lines.append(f"  Spoor {track_no} ('{label}'): {src_txt}")
        lines.extend([
            "",
            "Masks: "
            + ", ".join(
                f"{kind_labels[k]}={tracks_to_mask(routing[k])}" for k in AUDIO_SOURCE_KINDS
            ),
        ])
        if cfg.get("filters") and cfg["filters"].get("enabled") and cfg["filters"].get("preset") != "uit":
            lines.append(
                f"Filterketens (preset '{cfg['filters']['preset']}'): gain -> compressor -> limiter "
                f"op game, microfoon en Discord-bronnen in de scene-kopie."
            )
        else:
            lines.append("Filterketens: UIT (geen gain/compressor/limiter toegepast).")
        if app_capture.get("discord_enabled"):
            lines.append(
                f"Application Audio Capture: Discord -> '{DISCORD_SOURCE_NAME}' "
                f"(proces '{app_capture['discord_process']}', match op exe)."
            )
        if app_capture.get("game_process"):
            lines.append(
                f"Application Audio Capture: spel -> '{GAME_SOURCE_NAME}' "
                f"(proces '{app_capture['game_process']}', match op exe)."
            )
        else:
            lines.append(
                "Geen spelproces opgegeven: bureaubladgeluid fungeert als game-bron "
                "(let op: Discord klinkt dan ook mee via je speakers in spoor 1)."
            )
        lines.extend([
            "",
            "Discord-tip: zet in Discord -> Instellingen -> Spraak & video de automatische",
            "gain, ruisonderdrukking en echo-onderdrukking UIT, anders vecht Discord tegen",
            "deze filterketen.",
            "",
            "Controle in OBS na het opnieuw opstarten (OBS was gesloten bij het schrijven):",
            "  1. Open OBS: profiel '4K Optimizer' en scene-collectie '4K Optimizer' staan actief.",
            "  2. Bewerken > Geavanceerde audio-eigenschappen: controleer per bron de sporen 1-4.",
            "  3. Klik met de rechtermuisknop op een bron > Filters: je ziet Gain/Compressor/",
            "     Limiter 'OBS4KOptimizer' (als filters aan stonden).",
            "  4. Testopname van 15 seconden en schakel in VLC via Audio -> Audiotrack tussen",
            "     de sporen. Remux naar MP4 via Bestand > Opnames herverpakken voor editors.",
            "=" * 64,
        ])
        return "\n".join(lines)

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
    if cfg["include_mix"]:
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
    elif len(track_names) > 4:
        errors.append("track_names mag maximaal 4 namen bevatten (sporen 1..4)")

    routing_raw = settings.get("routing")
    if isinstance(routing_raw, dict) and routing_raw:
        # Uitgebreid model: rec_tracks en num_tracks moeten kloppen met de routing-maskers.
        routing = normalize_routing(routing_raw)
        expected_rec = 0
        used: List[int] = []
        for kind in AUDIO_SOURCE_KINDS:
            expected_rec |= tracks_to_mask(routing[kind])
            used.extend(routing[kind])
        expected_num = max(used) if used else 1
        rec_tracks = settings.get("rec_tracks", expected_rec)
        if rec_tracks != expected_rec:
            errors.append(f"Ongeldige RecTracks bitmask: {rec_tracks} (verwacht {expected_rec} uit routing)")
        num_tracks = settings.get("num_tracks", expected_num)
        if num_tracks != expected_num:
            errors.append(f"num_tracks ({num_tracks}) komt niet overeen met de routing (verwacht {expected_num})")
        return len(errors) == 0, errors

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
