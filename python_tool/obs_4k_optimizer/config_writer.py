"""
Schrijft OBS-configuraties naar een apart profiel en een kopie van de scene-collectie.

Harde veiligheidsregels:
1. Als OBS draait (`utils.is_obs_running()` == True): `apply_all_settings` en elke
   rollback-functie WEIGEREN onmiddellijk (`success=False`) zonder enig bestand of map
   aan te maken of te wijzigen. Deze module sluit OBS NOOIT zelf af.
2. Originele profielen en originele scene-collecties worden NOOIT overschreven of
   verwijderd. We schrijven uitsluitend:
      - een apart profiel '4K Optimizer' (`basic.ini` en `recordEncoder.json` daarin)
      - een kopie-scene-collectie '4K Optimizer.json' (waarin `mixers` op audio-bronnen staan)
      - [Basic] Profile / ProfileDir / SceneCollection / SceneCollectionFile in
        OBS's gebruikersconfig (`user.ini` indien aanwezig, anders `global.ini`).
3. Er wordt NOOIT een `record.ini` aangemaakt. OBS kent dat bestand niet; opname-encoder
   instellingen staan in `recordEncoder.json` in de profielmap en [AdvOut] RecEncoder,
   RecFormat2, RecTracks in `basic.ini` (broncode: AdvancedOutput.cpp en OBSBasicSettings.cpp).
4. Voor elke schrijfrun wordt een echte manifest-gedreven back-up gemaakt in
   `%LOCALAPPDATA%\\OBS4KOptimizer\\backups\\<YYYYMMDD_HHMMSS>\\` (met `manifest.json`).
   Terugzetten herstelt de exacte bytes en verwijdert alleen bestanden die bij die run
   zijn aangemaakt, zonder `rmtree` of `utils.copy_tree` (die op originele mappen werkt).
"""

import functools
import json
import os
import shutil
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import utils
from .audio_setup import (
    apply_audio_routing_to_scene_data,
    build_audio_settings,
    clean_track_names,
    write_track_keys_into_advout,
)
from .constants import (
    APP_NAME,
    APP_VERSION,
    DESKTOP_GLOBAL_KEYS,
    DESKTOP_SOURCE_IDS,
    DISCORD_SOURCE_NAME,
    FILTER_NAME_SUFFIX,
    GAME_SOURCE_NAME,
    MIC_GLOBAL_KEYS,
    MIC_SOURCE_IDS,
    OBS_BASIC_INI,
    OBS_RECORD_ENCODER_JSON,
    TARGET_PROFILE_NAME,
    TARGET_SCENE_COLLECTION_NAME,
)
from .logger import get_logger
from .optimizer import validate_settings
from .utils import ObsIni

logger = get_logger()

# Serialiseer alle schrijf- en rollback-operaties binnen dit proces (bv. twee browsertabs
# die tegelijk op 'Toepassen' klikken via FastAPI's threadpool) zodat runs/back-ups nooit door elkaar lopen.
_WRITE_LOCK = threading.RLock()


def _serialized(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        with _WRITE_LOCK:
            return fn(*args, **kwargs)

    return wrapper


OBS_RUNNING_MESSAGE = (
    "OBS Studio is op dit moment actief. Sluit OBS Studio eerst volledig af en voer deze actie daarna opnieuw uit. "
    "Er is niets gewijzigd of verwijderd."
)


def _result(
    success: bool,
    backup_dir: Optional[str] = None,
    profile_dir: Optional[str] = None,
    scene_collection: Optional[str] = None,
    config_found: bool = False,
    errors: Optional[List[str]] = None,
    warnings: Optional[List[str]] = None,
    steps: Optional[List[Dict[str, Any]]] = None,
    scene_collection_path: Optional[str] = None,
    created_profile_dir: Optional[bool] = None,
) -> Dict[str, Any]:
    errors = list(errors or [])
    steps = list(steps or [])
    return {
        "success": bool(success),
        "backup_dir": backup_dir,
        "profile_dir": profile_dir,
        "scene_collection": scene_collection,
        "config_found": bool(config_found),
        "errors": errors,
        "warnings": list(warnings or []),
        "steps": steps,
        "error": errors[0] if errors else None,
        "scene_collection_path": scene_collection_path,
        "created_profile_dir": created_profile_dir,
    }


def _resolve_obs_dir(obs_dir: Optional[Path]) -> Path:
    return Path(obs_dir) if obs_dir is not None else utils.get_obs_config_dir()


def _is_config_initialized(obs_root: Path) -> Tuple[bool, Path]:
    user_cfg = utils.get_user_ini_path(obs_root)
    global_ini = obs_root / "global.ini"
    if user_cfg.is_file() or global_ini.is_file():
        return True, user_cfg
    return False, user_cfg


def _find_source_profile_dir(obs_root: Path, user_cfg: Path, profiles_root: Path) -> Optional[Path]:
    """Vind de map van het huidige originele profiel (nooit ons eigen kopie-profiel als er alternatieven zijn)."""
    chosen_dir_name: Optional[str] = None
    if user_cfg.is_file():
        ini = ObsIni.from_file(user_cfg)
        dir_setting = ini.get("Basic", "ProfileDir") or ini.get("Basic", "Profile")
        if dir_setting:
            # Alleen de mapnaam gebruiken (veiligheid)
            safe_name = Path(str(dir_setting)).name
            candidate = profiles_root / safe_name
            if (candidate / OBS_BASIC_INI).is_file():
                return candidate

    # Anders zoek een origineel profiel (niet onze doelmap '4K Optimizer')
    if profiles_root.is_dir():
        candidates = []
        for p in sorted(profiles_root.iterdir(), key=lambda p: p.name.lower()):
            if not p.is_dir() or p.name == TARGET_PROFILE_NAME:
                continue
            if (p / OBS_BASIC_INI).is_file():
                candidates.append(p)
        if candidates:
            # Als er een profiel 'Untitled' of het enige is, neem de eerste alfabetisch.
            return candidates[0]

    fallback = profiles_root / TARGET_PROFILE_NAME
    if (fallback / OBS_BASIC_INI).is_file():
        return fallback
    return None


def _find_source_scene_file(obs_root: Path, user_cfg: Path, scenes_root: Path) -> Optional[Path]:
    """Vind de scene-collectie JSON die hoort bij de huidige `SceneCollection` instelling."""
    scene_name: Optional[str] = None
    scene_file_setting: Optional[str] = None
    if user_cfg.is_file():
        ini = ObsIni.from_file(user_cfg)
        raw_name = ini.get("Basic", "SceneCollection")
        raw_file = ini.get("Basic", "SceneCollectionFile")
        scene_name = str(raw_name).strip() if raw_name else None
        scene_file_setting = str(raw_file).strip() if raw_file else None

    if not scenes_root.is_dir():
        return None

    if scene_file_setting:
        p = scenes_root / Path(scene_file_setting).name
        if p.is_file():
            return p

    if scene_name:
        p = scenes_root / f"{scene_name}.json"
        if p.is_file():
            return p
        # Zoek op JSON 'name' veld (OBS doet dit ook in RefreshSceneCollectionCache)
        for jf in sorted(scenes_root.glob("*.json")):
            try:
                data = json.loads(jf.read_text(encoding="utf-8-sig"))
                if isinstance(data, dict) and str(data.get("name", "")).strip() == scene_name:
                    return jf
            except Exception:
                continue

    # Als er maar één scene-JSON is (of als enige bekende), pak die (tenzij het onze eigen kopie is).
    all_scenes = sorted(
        [jf for jf in scenes_root.glob("*.json") if jf.name != f"{TARGET_SCENE_COLLECTION_NAME}.json"]
    )
    if len(all_scenes) == 1:
        return all_scenes[0]
    return None


def _apply_settings_to_basic_ini(
    ini: ObsIni,
    settings: Dict[str, Any],
    audio_cfg: Dict[str, Any],
) -> ObsIni:
    """Schrijf alle echte OBS basic.ini keys voor ons profiel (zonder 'record.ini' onzin)."""
    video = settings.get("video", {})
    output = settings.get("output", {})

    base_w, base_h = utils.parse_resolution(str(video.get("base_res", "3840x2160")))
    out_w, out_h = utils.parse_resolution(str(video.get("output_res", video.get("base_res", "3840x2160"))))
    fps = int(video.get("fps", 60))
    scale_filter = str(video.get("downscale_filter", "lanczos")).lower()
    if scale_filter not in ("lanczos", "bicubic", "area", "bilinear"):
        scale_filter = "lanczos"

    ini.set("General", "Name", TARGET_PROFILE_NAME)

    ini.set("Video", "BaseCX", base_w)
    ini.set("Video", "BaseCY", base_h)
    ini.set("Video", "OutputCX", out_w)
    ini.set("Video", "OutputCY", out_h)
    ini.set("Video", "FPSType", 0)
    ini.set("Video", "FPSCommon", fps)
    ini.set("Video", "ScaleType", scale_filter)

    # [Output] Mode=Advanced zodat OBS de [AdvOut] keys gebruikt.
    ini.set("Output", "Mode", "Advanced")

    # [AdvOut] — opname-instellingen (AdvancedOutput.cpp + OBSBasicSettings.cpp)
    ini.set("AdvOut", "RecType", "Standard")
    fmt = str(output.get("format", "mkv")).lower()
    ini.set("AdvOut", "RecFormat2", fmt)
    ini.set("AdvOut", "RecEncoder", str(output.get("obs_encoder", "obs_nvenc_h264_tex")))
    # Geen extra encoder-rescale (rescaleFilter 0 = OBS_SCALE_DISABLE); RecRescaleRes houden we niet-kaal
    # zodat de combobox in OBS's instellingen nooit leeg staat.
    rescale_res = ini.get("AdvOut", "RecRescaleRes") or f"{out_w}x{out_h}"
    ini.set("AdvOut", "RecRescaleRes", str(rescale_res).strip() or f"{out_w}x{out_h}")
    ini.set("AdvOut", "RecRescaleFilter", 0)

    # Bij FLV negeert OBS RecTracks en leest het FLVTrack (1-gebaseerd tracknummer 1..6)!
    raw_flv_track = ini.get("AdvOut", "FLVTrack", 1)
    try:
        flv_track = int(raw_flv_track)
    except (TypeError, ValueError):
        flv_track = 1
    if flv_track not in (1, 2, 3, 4, 5, 6):
        flv_track = 1
    if fmt == "flv":
        flv_track = 1
    ini.set("AdvOut", "FLVTrack", flv_track)

    # Audio-sporen: SampleRate, ChannelSetup ('Stereo'), RecTracks bitmask en TrackNName
    ini.set("Audio", "SampleRate", int(audio_cfg["sample_rate"]))
    ini.set("Audio", "ChannelSetup", "Stereo" if audio_cfg["channels"] == 2 else "Mono")
    write_track_keys_into_advout(ini, audio_cfg)

    # Belangrijk: verwijder in onze kopie eventuele verkeerde keys uit oude versies van dit profiel?
    # Als source al onze 4K Optimizer kopie was met oude 'RecFormat'/'RecRateControl' — die zijn ongevaarlijk
    # maar verwijderen van ons eigen profiel is netjes en maakt het leesbaar:
    _remove_key_in_section(ini, "AdvOut", "RecFormat")
    _remove_key_in_section(ini, "AdvOut", "RecRateControl")
    _remove_key_in_section(ini, "AdvOut", "RecBitrate")
    return ini


def _remove_key_in_section(ini: ObsIni, section: str, key: str) -> None:
    section_range = ini._find_section_range(section)
    if section_range is None:
        return
    start, end = section_range
    to_del: List[int] = []
    for idx in range(start + 1, end):
        line = ini.lines[idx]
        stripped = line.lstrip()
        if stripped.startswith("#") or "=" not in line:
            continue
        if line.split("=", 1)[0].strip() == key:
            to_del.append(idx)
    for idx in reversed(to_del):
        del ini.lines[idx]


def _create_backup(
    target_files: List[Path],
    backup_root: Optional[Path],
    obs_root: Path,
    profile_dir: Path,
) -> Path:
    """Maak exact één manifest-gedreven backupmap aan voor deze schrijfrun."""
    root = Path(backup_root) if backup_root is not None else utils.get_backups_root()
    root.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    candidate: Optional[Path] = None
    for counter in range(1, 100000):
        name = stamp if counter == 1 else f"{stamp}_{counter}"
        cand = root / name
        try:
            cand.mkdir(parents=True, exist_ok=False)
            candidate = cand
            break
        except FileExistsError:
            continue

    if candidate is None:
        raise RuntimeError(f"Kon geen unieke back-upmapnaam maken voor {stamp} in {root}")

    files_dir = candidate / "files"
    files_dir.mkdir(parents=True, exist_ok=True)

    seen = set()
    entries: List[Dict[str, Any]] = []
    for idx, target in enumerate(target_files, 1):
        target = Path(target)
        key = str(target)
        if key in seen:
            continue
        seen.add(key)
        existed = target.is_file()
        backup_file_path = ""
        if existed:
            dest_name = f"{idx:02d}_{target.name}"
            dest = files_dir / dest_name
            shutil.copyfile(target, dest)
            # Bewaar paden relatief aan de backupmap in manifest.json zodat backups
            # ook leesbaar blijven als %LOCALAPPDATA% verandert of de map verplaatst is.
            backup_file_path = dest.relative_to(candidate).as_posix()
        entries.append({
            "path": str(target),
            "existed_before": existed,
            "backup_file": backup_file_path,
        })

    profile_existed = profile_dir.is_dir()
    manifest = {
        "tool": APP_NAME,
        "version": APP_VERSION,
        "created_at": datetime.now().isoformat(timespec="microseconds"),
        "obs_dir": str(obs_root),
        "profile_dir": str(profile_dir),
        "profile_dir_existed_before": profile_existed,
        "allowed_paths": [str(p) for p in target_files],
        "files": entries,
    }
    utils.atomic_write_bytes(
        candidate / "manifest.json",
        (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
    )
    logger.info("Back-up aangemaakt in %s (%d bestandspaden)", candidate, len(entries))
    return candidate


@_serialized
def apply_all_settings(
    settings: Dict[str, Any],
    obs_dir: Optional[Path] = None,
    backup_root: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Pas OBS-instellingen toe in het aparte profiel '4K Optimizer' + kopie van de
    huidige scene-collectie '4K Optimizer.json'.

    Weigert direct (zonder bestanden aan te maken) zolang OBS Studio draait.
    """
    # 1. Harde blokkade voor OBS actief — vóór validatie en vóór elke map-aanmaak.
    if utils.is_obs_running():
        msg = OBS_RUNNING_MESSAGE
        logger.warning("Apply geweigerd: OBS draait.")
        return _result(
            success=False,
            config_found=False if obs_dir is None else _resolve_obs_dir(obs_dir).is_dir(),
            errors=[msg],
            steps=[{"name": "OBS-procescontrole", "success": False, "message": msg}],
        )

    obs_root = _resolve_obs_dir(obs_dir)
    if not obs_root.is_dir():
        msg = f"OBS configuratiemap is niet gevonden: {obs_root}. Start OBS eerst één keer en sluit het daarna af."
        return _result(
            success=False,
            config_found=False,
            errors=[msg],
            steps=[{"name": "Configuratiemap controleren", "success": False, "message": msg}],
        )

    initialized, user_cfg_path = _is_config_initialized(obs_root)
    if not initialized:
        msg = (
            f"OBS is nog niet geïnitialiseerd ({obs_root} bevat geen global.ini/user.ini). "
            "Start OBS Studio één keer handmatig op en sluit het volledig af."
        )
        return _result(
            success=False,
            config_found=False,
            errors=[msg],
            steps=[{"name": "Configuratiemap controleren", "success": False, "message": msg}],
        )

    # 2. Instellingen valideren
    ok, val_errors = validate_settings(settings)
    if not ok:
        return _result(
            success=False,
            config_found=True,
            errors=["Instellingen zijn ongeldig: " + e for e in val_errors],
            steps=[{"name": "Instellingen valideren", "success": False, "message": "Onvolledige of ongeldige instellingen"}],
        )

    steps: List[Dict[str, Any]] = []
    warnings: List[str] = list(settings.get("warnings") or [])
    audio_cfg = build_audio_settings(
        base=settings.get("audio") if isinstance(settings.get("audio"), dict) else {}
    )

    profiles_root = utils.get_profiles_root(obs_root)
    scenes_root = utils.get_scenes_root(obs_root)
    profile_dir = profiles_root / TARGET_PROFILE_NAME
    scene_file = scenes_root / f"{TARGET_SCENE_COLLECTION_NAME}.json"

    source_profile_dir = _find_source_profile_dir(obs_root, user_cfg_path, profiles_root)
    source_scene_file = _find_source_scene_file(obs_root, user_cfg_path, scenes_root)

    if source_profile_dir is None and not (profile_dir / OBS_BASIC_INI).is_file():
        warnings.append(
            "Geen bestaand origineel OBS-profiel gevonden om als sjabloon te kopiëren; "
            "er wordt een nieuw profiel '4K Optimizer' opgebouwd."
        )
    if source_scene_file is None:
        warnings.append(
            "Geen bestaande scene-collectie gevonden om te kopiëren; er wordt een lege kopie-scene-collectie "
            "'4K Optimizer' aangemaakt waarin je handmatig bronnen kunt toevoegen."
        )

    # 3. Lees alle benodigde brondata in VOOR we iets aanmaken of wijzigen.
    source_basic_path = (
        source_profile_dir / OBS_BASIC_INI
        if source_profile_dir is not None
        else profile_dir / OBS_BASIC_INI
    )
    base_ini = ObsIni.from_file(source_basic_path) if source_basic_path.is_file() else ObsIni()
    target_ini = _apply_settings_to_basic_ini(base_ini, settings, audio_cfg)

    # recordEncoder.json (plat dict dat OBS direct naar obs_encoder_update geeft!)
    source_rec_enc_path = (
        source_profile_dir / OBS_RECORD_ENCODER_JSON
        if source_profile_dir is not None
        else profile_dir / OBS_RECORD_ENCODER_JSON
    )
    rec_enc_data: Dict[str, Any] = {}
    if source_rec_enc_path.is_file():
        try:
            loaded = json.loads(source_rec_enc_path.read_text(encoding="utf-8-sig"))
            if isinstance(loaded, dict):
                rec_enc_data.update(loaded)
        except Exception as e:
            warnings.append(f"Bestaande recordEncoder.json kon niet gelezen worden ({e}); start met schone dict.")
    # Merge met onze encoder-specifieke keys (zonder onbekende preset/cqp-key van andere encoder)
    encoder_settings = settings["output"]["encoder_settings"]
    if not isinstance(encoder_settings, dict):
        return _result(
            success=False, config_found=True, errors=["output.encoder_settings moet een dictionary zijn."]
        )
    rec_enc_data.update(encoder_settings)
    rec_enc_data = _clean_record_encoder_dict(rec_enc_data, str(settings["output"]["obs_encoder"]))

    target_rec_enc_path = profile_dir / OBS_RECORD_ENCODER_JSON

    # Scene-collectie in geheugen kopiëren en mixers erop zetten
    scene_data: Dict[str, Any]
    if source_scene_file is not None and source_scene_file.is_file():
        try:
            loaded_scene = json.loads(source_scene_file.read_text(encoding="utf-8-sig"))
            if not isinstance(loaded_scene, dict):
                raise ValueError("Scene-collectie JSON is geen object")
            scene_data = json.loads(json.dumps(loaded_scene, ensure_ascii=False))  # diepe JSON-kopie
        except Exception as e:
            warnings.append(f"Bron scene-collectie kon niet worden gelezen ({e}); gebruik lege collectie.")
            scene_data = _empty_scene_dict()
    else:
        scene_data = _empty_scene_dict()

    scene_data["name"] = TARGET_SCENE_COLLECTION_NAME
    fmt_is_flv = str(settings["output"].get("format", "mkv")).lower() == "flv"
    routing_stats = apply_audio_routing_to_scene_data(scene_data, audio_cfg, single_track=fmt_is_flv)
    if fmt_is_flv:
        flv_msg = (
            "FLV-formaat geselecteerd: FLV kan maar 1 audiospoor opnemen, daarom zijn microfoon en "
            "systeemgeluid samen op spoor 1 (FLVTrack=1, mixers=1) gezet. Kies MKV voor aparte sporen."
        )
        if flv_msg not in warnings:
            warnings.append(flv_msg)
    logger.info("Audio routing in scene-kopie: %s", routing_stats)

    # user.ini / global.ini in geheugen
    global_ini = obs_root / "global.ini"
    user_config_to_write: Path
    ini_to_write: ObsIni
    if user_cfg_path == global_ini:
        user_config_to_write = global_ini
        ini_to_write = ObsIni.from_file(global_ini) if global_ini.is_file() else ObsIni()
    else:
        # Er bestaat een apart user.ini (moderne OBS): werk daarin [Basic], en maak het niet aan als het ontbreekt.
        user_config_to_write = user_cfg_path
        ini_to_write = ObsIni.from_file(user_cfg_path) if user_cfg_path.is_file() else ObsIni()

    ini_to_write.set_many(
        "Basic",
        {
            "Profile": TARGET_PROFILE_NAME,
            "ProfileDir": TARGET_PROFILE_NAME,
            "SceneCollection": TARGET_SCENE_COLLECTION_NAME,
            "SceneCollectionFile": f"{TARGET_SCENE_COLLECTION_NAME}.json",
        },
    )

    # Doelbestanden voor manifest
    target_files = [
        user_config_to_write,
        profile_dir / OBS_BASIC_INI,
        target_rec_enc_path,
        scene_file,
    ]

    # 4. Manifest-gedreven back-up maken (één backupmap per run)
    try:
        backup_dir = _create_backup(target_files, backup_root, obs_root, profile_dir)
    except Exception as e:
        msg = f"Back-up maken is mislukt, er is niets aan OBS gewijzigd: {e}"
        logger.error(msg)
        return _result(
            success=False,
            config_found=True,
            errors=[msg],
            steps=[{"name": "Back-up maken", "success": False, "message": msg}],
        )

    steps.append({
        "name": "Back-up maken",
        "success": True,
        "message": f"Eerste staat bewaard in {backup_dir}",
    })

    # 5. Nu pas daadwerkelijk schrijven (met fout-afhandeling die bij mislukking meteen terugrolt!)
    profile_existed_before = (profile_dir).is_dir()
    try:
        # Zorg dat de mappen bestaan
        profile_dir.mkdir(parents=True, exist_ok=True)
        scenes_root.mkdir(parents=True, exist_ok=True)
        target_ini.save(profile_dir / OBS_BASIC_INI)
        utils.atomic_write_bytes(
            target_rec_enc_path,
            (json.dumps(rec_enc_data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        )
        utils.atomic_write_bytes(
            scene_file,
            (json.dumps(scene_data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        )
        ini_to_write.save(user_config_to_write)
    except Exception as e:
        msg = f"Schrijven naar OBS-bestanden mislukt: {e}. Er wordt automatisch teruggerold naar de back-up."
        logger.error(msg)
        rb = restore_from_backup(backup_dir, skip_running_check=False)
        extra = "" if rb.get("success") else " Let op: automatische rollback gaf een fout: " + "; ".join(rb.get("errors", []))
        return _result(
            success=False,
            backup_dir=str(backup_dir),
            profile_dir=str(profile_dir),
            scene_collection=TARGET_SCENE_COLLECTION_NAME,
            config_found=True,
            errors=[msg + extra],
            steps=[{"name": "Configuratie schrijven", "success": False, "message": str(e)}],
            scene_collection_path=str(scene_file),
        )

    steps.append({
        "name": f"Profiel '{TARGET_PROFILE_NAME}' schrijven",
        "success": True,
        "message": f"basic.ini en recordEncoder.json geschreven in {profile_dir} (opgenomen opname-engine: {settings['output']['obs_encoder']}).",
    })
    scene_msg = (
        f"'{scene_file.name}' aangemaakt met {routing_stats['mic_sources']} microfoon-bron(nen) op mixers="
        f"{routing_stats['mic_mixers']} en {routing_stats['desktop_sources']} game/bureaublad-bron(nen) op mixers="
        f"{routing_stats['desktop_mixers']}. RecTracks={audio_cfg['rec_tracks']}."
    )
    if routing_stats.get("model") == "routing":
        scene_msg += (
            f" Discord-bronnen: {routing_stats.get('discord_sources', 0)} op mixers="
            f"{routing_stats.get('discord_mixers', 0)}; App-capture bron(nen) toegevoegd:"
            f" {routing_stats.get('app_capture_created', 0)};"
            f" filterketens geplaatst op {routing_stats.get('filters_attached', 0)} bron(nen)."
        )
    steps.append({
        "name": "Scene-collectie kopiëren en audio routeren",
        "success": True,
        "message": scene_msg,
    })
    steps.append({
        "name": "Profiel en scene-collectie activeren",
        "success": True,
        "message": f"[Basic] Profile='{TARGET_PROFILE_NAME}' en SceneCollection='{TARGET_SCENE_COLLECTION_NAME}' ingesteld in {user_config_to_write.name}.",
    })

    # 6. Verificatie op disk
    ok_ver, ver_errors = verify_config(settings, obs_dir=obs_root)
    steps.append({
        "name": "Verificatie van geschreven instellingen",
        "success": ok_ver,
        "message": "Alle instellingen zijn teruggelezen en kloppen." if ok_ver else "Verificatie afwijkingen: " + "; ".join(ver_errors),
    })

    if not ok_ver:
        # Rollback als we zelf onze geschreven instellingen niet kunnen verifiëren
        rb = restore_from_backup(backup_dir, skip_running_check=False)
        return _result(
            success=False,
            backup_dir=str(backup_dir),
            profile_dir=str(profile_dir),
            scene_collection=TARGET_SCENE_COLLECTION_NAME,
            config_found=True,
            errors=["Verificatie na schrijven is mislukt: " + "; ".join(ver_errors)] + (rb.get("errors") or []),
            warnings=warnings,
            steps=steps,
            scene_collection_path=str(scene_file),
        )

    logger.info("Apply succesvol afgerond voor profiel %s", profile_dir)
    return _result(
        success=True,
        backup_dir=str(backup_dir),
        profile_dir=str(profile_dir),
        scene_collection=TARGET_SCENE_COLLECTION_NAME,
        config_found=True,
        errors=[],
        warnings=warnings,
        steps=steps,
        scene_collection_path=str(scene_file),
        created_profile_dir=not profile_existed_before,
    )


def _empty_scene_dict() -> Dict[str, Any]:
    return {
        "name": TARGET_SCENE_COLLECTION_NAME,
        "sources": [],
        "groups": [],
        "current_scene": "",
    }


def _clean_record_encoder_dict(data: Dict[str, Any], obs_encoder_id: str) -> Dict[str, Any]:
    """
    Zorg dat er geen botsende kwaliteitskeys of ongeldige eigenschappen uit een vorige
    encoder in `recordEncoder.json` blijven hangen nadat deze is gemerged met het oude bestand.

    - Alleen echte rate-control/encoder-specifieke conflicten worden verwijderd; onbekende
      niet-botsende eigen velden (bv. 'keep_me') blijven bewaard.
    - QSV gebruikt target_usage/icq_quality en GEEN 'preset' (geverifieerd in obs-qsv11).
    - AMF HEVC (`h265_texture_amf`) heeft GEEN 'profile' eigenschap (in tegenstelling tot AMF H.264).
    """
    out = dict(data)
    qsv_ids = ("obs_qsv11_v2", "obs_qsv11_hevc")
    nvenc_or_amf_prefixes = ("obs_nvenc_",)

    if obs_encoder_id in qsv_ids:
        for k in ("cqp", "crf", "preset"):
            out.pop(k, None)
    elif obs_encoder_id == "obs_x264":
        for k in ("cqp", "icq_quality", "target_usage"):
            out.pop(k, None)
    else:
        # NVENC en AMF gebruiken CQP: verwijder CRF/ICQ/target_usage restanten.
        for k in ("crf", "icq_quality"):
            out.pop(k, None)
        if obs_encoder_id.startswith(nvenc_or_amf_prefixes) or obs_encoder_id.endswith("_amf"):
            out.pop("target_usage", None)

    if obs_encoder_id == "h265_texture_amf":
        out.pop("profile", None)

    return out


def _iter_scene_source_objects(scene_data: Dict[str, Any]):
    """Yield elk bron-object in een scene-collectie (top-level lijsten + geneste 'sources')."""
    for key in ("sources", "scenes"):
        arr = scene_data.get(key)
        if not isinstance(arr, list):
            continue
        stack: List[Any] = list(arr)
        while stack:
            item = stack.pop(0)
            if not isinstance(item, dict):
                continue
            yield item
            nested = item.get("sources")
            if isinstance(nested, list):
                stack.extend(nested)


def _verify_routing_in_scene(scene_data: Dict[str, Any], aud_cfg: Dict[str, Any]) -> List[str]:
    """Controleer of de geschreven scene-kopie de verwachte app-capture bronnen en filters bevat."""
    errors: List[str] = []
    app_capture = aud_cfg.get("app_capture") or {}
    filter_cfg = aud_cfg.get("filters")
    filters_on = bool(
        filter_cfg and filter_cfg.get("enabled") and filter_cfg.get("preset") != "uit"
    )

    def scan_filters(fl: Any) -> Tuple[bool, bool]:
        """Geef (onze_filter_aanwezig, gain_aanwezig) voor een filters-array."""
        ours = False
        gain = False
        if isinstance(fl, list):
            for f in fl:
                if not isinstance(f, dict):
                    continue
                fname = str(f.get("name", ""))
                if fname.endswith(FILTER_NAME_SUFFIX):
                    ours = True
                if fname == f"Gain{FILTER_NAME_SUFFIX}":
                    gain = True
        return ours, gain

    names: set = set()
    our_filter_found = False
    audio_source_seen = False
    app_missing_filters: List[str] = []

    for src in _iter_scene_source_objects(scene_data):
        sname = str(src.get("name", ""))
        sid = str(src.get("id", ""))
        names.add(sname)
        if sid in MIC_SOURCE_IDS or sid in DESKTOP_SOURCE_IDS:
            audio_source_seen = True
        src_ours, src_gain = scan_filters(src.get("filters"))
        our_filter_found = our_filter_found or src_ours
        if sname in (DISCORD_SOURCE_NAME, GAME_SOURCE_NAME) and filters_on and not src_gain:
            app_missing_filters.append(sname)

    for key in MIC_GLOBAL_KEYS + DESKTOP_GLOBAL_KEYS:
        obj = scene_data.get(key)
        if isinstance(obj, dict):
            audio_source_seen = True
            glob_ours, _ = scan_filters(obj.get("filters"))
            our_filter_found = our_filter_found or glob_ours

    if app_capture.get("discord_enabled") and app_capture.get("discord_process"):
        if DISCORD_SOURCE_NAME not in names:
            errors.append(f"Discord app-capture bron '{DISCORD_SOURCE_NAME}' ontbreekt in de scene-kopie")
    if app_capture.get("game_process") and GAME_SOURCE_NAME not in names:
        errors.append(f"Spel app-capture bron '{GAME_SOURCE_NAME}' ontbreekt in de scene-kopie")

    for missing in app_missing_filters:
        errors.append(f"Filterketen (OBS4KOptimizer) ontbreekt op app-capture bron '{missing}'")
    if filters_on and audio_source_seen and not our_filter_found and not app_missing_filters:
        errors.append("Filterketens (OBS4KOptimizer) ontbreken op alle audio-bronnen in de scene-kopie")

    return errors


def verify_config(
    settings: Optional[Dict[str, Any]] = None,
    obs_dir: Optional[Path] = None,
    profile_dir: Optional[Path] = None,
) -> Tuple[bool, List[str]]:
    """Verifieer het geschreven '4K Optimizer' profiel door de echte bestanden te lezen."""
    errors: List[str] = []
    obs_root = _resolve_obs_dir(obs_dir)
    p_dir = Path(profile_dir) if profile_dir is not None else (utils.get_profiles_root(obs_root) / TARGET_PROFILE_NAME)

    basic_path = p_dir / OBS_BASIC_INI
    rec_enc_path = p_dir / OBS_RECORD_ENCODER_JSON
    if not basic_path.is_file():
        return False, [f"Verwacht bestand ontbreekt: {basic_path}"]
    if not rec_enc_path.is_file():
        errors.append(f"recordEncoder.json ontbreekt in {p_dir}")

    # Geen record.ini mag door onze tool zijn geschreven
    if (p_dir / "record.ini").exists():
        errors.append(f"Verboden onbestaand bestand 'record.ini' aanwezig in {p_dir}")

    ini = ObsIni.from_file(basic_path)
    if ini.get("General", "Name") != TARGET_PROFILE_NAME:
        errors.append(f"[General] Name is '{ini.get('General', 'Name')}' in plaats van '{TARGET_PROFILE_NAME}'")
    if ini.get("Output", "Mode") != "Advanced":
        errors.append(f"[Output] Mode is niet Advanced (is: {ini.get('Output', 'Mode')})")

    rec_encoder = ini.get("AdvOut", "RecEncoder")
    rec_format2 = ini.get("AdvOut", "RecFormat2")
    if not rec_encoder:
        errors.append("[AdvOut] RecEncoder ontbreekt in basic.ini")
    if not rec_format2:
        errors.append("[AdvOut] RecFormat2 ontbreekt in basic.ini")

    scene_file = utils.get_scenes_root(obs_root) / f"{TARGET_SCENE_COLLECTION_NAME}.json"
    if not scene_file.is_file():
        errors.append(f"Scene-kopie ontbreekt: {scene_file}")

    if str(rec_format2 or "").lower() == "flv" and ini.get("AdvOut", "FLVTrack") != "1":
        errors.append(f"[AdvOut] FLVTrack moet 1 zijn bij FLV (is: {ini.get('AdvOut', 'FLVTrack')})")

    if settings is not None:
        out = settings.get("output", {})
        vid = settings.get("video", {})
        if rec_encoder and out.get("obs_encoder") and rec_encoder != out["obs_encoder"]:
            errors.append(f"basic.ini RecEncoder ({rec_encoder}) komt niet overeen met {out['obs_encoder']}")
        if rec_format2 and out.get("format") and rec_format2 != out["format"]:
            errors.append(f"basic.ini RecFormat2 ({rec_format2}) komt niet overeen met {out['format']}")

        try:
            bw, bh = utils.parse_resolution(str(vid.get("base_res")))
            ow, oh = utils.parse_resolution(str(vid.get("output_res")))
            for key, exp in (("BaseCX", bw), ("BaseCY", bh), ("OutputCX", ow), ("OutputCY", oh)):
                actual = ini.get("Video", key)
                if actual != str(exp):
                    errors.append(f"[Video] {key} is '{actual}' maar moet '{exp}' zijn")
        except Exception as e:
            errors.append(f"Kon resoluties niet controleren: {e}")

        expected_rc_path = rec_enc_path
        if expected_rc_path.is_file():
            try:
                es_disk = json.loads(expected_rc_path.read_text(encoding="utf-8-sig"))
                for k, v in out.get("encoder_settings", {}).items():
                    if es_disk.get(k) != v:
                        errors.append(f"recordEncoder.json '{k}' is {es_disk.get(k)} maar moet {v} zijn")
                obs_enc = str(out.get("obs_encoder", ""))
                if obs_enc in ("obs_qsv11_v2", "obs_qsv11_hevc") and "preset" in es_disk:
                    errors.append("recordEncoder.json mag geen 'preset' bevatten voor QSV")
                if obs_enc == "h265_texture_amf" and "profile" in es_disk:
                    errors.append("recordEncoder.json mag geen 'profile' bevatten voor h265_texture_amf")
            except Exception as e:
                errors.append(f"recordEncoder.json niet geldig JSON: {e}")

        user_cfg = utils.get_user_ini_path(obs_root)
        if user_cfg.is_file():
            uini = ObsIni.from_file(user_cfg)
            if uini.get("Basic", "ProfileDir") != TARGET_PROFILE_NAME:
                errors.append(f"ProfileDir is niet '{TARGET_PROFILE_NAME}' in {user_cfg.name}")
            if uini.get("Basic", "SceneCollection") != TARGET_SCENE_COLLECTION_NAME:
                errors.append(f"SceneCollection is niet '{TARGET_SCENE_COLLECTION_NAME}' in {user_cfg.name}")
            if uini.get("Basic", "Profile") != TARGET_PROFILE_NAME:
                errors.append(f"Profile is niet '{TARGET_PROFILE_NAME}' in {user_cfg.name}")
            if uini.get("Basic", "SceneCollectionFile") != f"{TARGET_SCENE_COLLECTION_NAME}.json":
                errors.append(f"SceneCollectionFile klopt niet in {user_cfg.name}")
        else:
            errors.append(f"Geen user.ini/global.ini gevonden op {user_cfg}")

        aud_cfg = build_audio_settings(base=settings.get("audio") if isinstance(settings.get("audio"), dict) else {})
        if str(ini.get("AdvOut", "RecTracks")) != str(int(aud_cfg["rec_tracks"])):
            errors.append(f"basic.ini RecTracks is {ini.get('AdvOut', 'RecTracks')} i.p.v. {int(aud_cfg['rec_tracks'])}")

        if aud_cfg.get("routing") is not None and scene_file.is_file():
            try:
                scene_data = json.loads(scene_file.read_text(encoding="utf-8-sig"))
                if isinstance(scene_data, dict):
                    errors.extend(_verify_routing_in_scene(scene_data, aud_cfg))
                else:
                    errors.append("Scene-kopie is geen JSON-object")
            except Exception as e:
                errors.append(f"Scene-kopie kon niet gecontroleerd worden: {e}")

    return len(errors) == 0, errors


# =============================================================================
# Back-ups en terugzetten (byte-identieke rollback)
# =============================================================================

def list_backups(backup_root: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Geef overzicht van geldige manifest-backups, nieuwste eerst."""
    root = Path(backup_root) if backup_root is not None else utils.get_backups_root()
    if not root.is_dir():
        return []
    import re as _re

    collected: List[Tuple[Tuple[str, int], Dict[str, Any]]] = []
    for sub in root.iterdir():
        manifest_path = sub / "manifest.json"
        if sub.is_dir() and manifest_path.is_file():
            try:
                meta = json.loads(manifest_path.read_text(encoding="utf-8"))
                created = str(meta.get("created_at", "")) or _pretty_stamp_from_id(sub.name)
                m = _re.match(r"^(\d{8}_\d{6})(?:_(\d+))?$", sub.name)
                if m:
                    skey, cnum = m.group(1), int(m.group(2)) if m.group(2) else 1
                else:
                    skey, cnum = sub.name, 0
                profile_dir = str(meta.get("profile_dir", ""))
                collected.append((
                    (skey, cnum),
                    {
                        "id": sub.name,
                        "name": sub.name,
                        "created_at": created,
                        "display_name": created.replace("T", " ") if "T" in created else created,
                        "path": str(sub),
                        "backup_dir": str(sub),
                        "profile_dir": profile_dir,
                        "profile_existed_before": meta.get("profile_dir_existed_before", False),
                        "file_count": len(meta.get("files", [])),
                    },
                ))
            except Exception:
                continue
    # Sorteer op (tijdstempel-mapdeel, oplopend tellernummer) -> nieuwste eerst.
    # Anders zou '20261220_235957_9' alfabetisch boven '20261220_235957_15' komen!
    collected.sort(key=lambda item: item[0], reverse=True)
    return [item[1] for item in collected]


def _pretty_stamp_from_id(name: str) -> str:
    return name


def _resolve_backup_dir(
    backup_id: Optional[str] = None,
    backup_dir: Optional[Any] = None,
    backup_root: Optional[Path] = None,
) -> Optional[Path]:
    root = Path(backup_root) if backup_root is not None else utils.get_backups_root()

    chosen: Optional[Path] = None
    raw = backup_dir if backup_dir is not None else backup_id
    if isinstance(raw, Path):
        chosen = raw
    elif isinstance(raw, str) and raw.strip():
        p = Path(raw)
        # Sta alleen mappen toe die binnen onze backups-root vallen OF een geldige eigen manifestmap zijn
        # wanneer via CLI een volledig pad is meegegeven.
        candidate = (root / p.name) if p.parent == Path(".") else p
        chosen = candidate.resolve() if candidate.exists() else candidate

    if chosen is None:
        items = list_backups(root)
        if not items:
            return None
        chosen = Path(items[0]["path"])

    if chosen.is_file() and chosen.name == "manifest.json":
        chosen = chosen.parent
    return chosen


def _resolved_norm(path: Path) -> str:
    return os.path.normcase(str(Path(path).resolve()))


def _path_is_allowed(target: Path, allowed_paths: List[str], obs_dir: Optional[str]) -> bool:
    """Voorkom dat een gemanipuleerd manifest bestanden buiten onze bekende doelpaden aanraakt."""
    try:
        tnorm = _resolved_norm(target)
    except (ValueError, OSError):
        return False
    for ap in allowed_paths:
        try:
            if _resolved_norm(Path(ap)) == tnorm:
                return True
        except (ValueError, OSError):
            continue
    # Voor back-ups van vóór deze versie (zonder allowed_paths in manifest): alleen bestanden
    # die binnen de manifest-obs_dir liggen (nooit de obs_dir zelf).
    if not allowed_paths and obs_dir:
        try:
            onorm = _resolved_norm(Path(obs_dir))
            common = os.path.commonpath([tnorm, onorm])
            return common == onorm and tnorm != onorm
        except (ValueError, OSError):
            return False
    return False


@_serialized
def restore_from_backup(
    backup_dir: Path,
    skip_running_check: bool = False,
) -> Dict[str, Any]:
    """Herstel exact de bestanden uit `manifest.json` (byte-identiek)."""
    if not skip_running_check and utils.is_obs_running():
        return {
            "success": False,
            "restored": 0,
            "deleted": 0,
            "errors": [OBS_RUNNING_MESSAGE],
            "message": OBS_RUNNING_MESSAGE,
        }

    backup_dir = Path(backup_dir)
    manifest_path = backup_dir / "manifest.json"
    if not manifest_path.is_file():
        msg = f"Ongeldige back-up: geen manifest.json gevonden in {backup_dir}"
        return {"success": False, "restored": 0, "deleted": 0, "errors": [msg], "message": msg}

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as e:
        msg = f"manifest.json kon niet gelezen worden: {e}"
        return {"success": False, "restored": 0, "deleted": 0, "errors": [msg], "message": msg}

    errors: List[str] = []
    restored = 0
    deleted = 0

    allowed_paths = [str(p) for p in (manifest.get("allowed_paths") or [])]
    obs_dir_str = str(manifest.get("obs_dir")) if manifest.get("obs_dir") else None

    # 1. Herstel bestanden die er eerst waren, en verwijder bestanden die door ons zijn toegevoegd.
    for entry in manifest.get("files", []):
        try:
            path = Path(entry["path"])
        except Exception:
            errors.append("Ongeldig pad-item in manifest overgeslagen.")
            continue
        if not _path_is_allowed(path, allowed_paths, obs_dir_str):
            errors.append(f"Bestandspad valt buiten bekende OBS-doelpaden en is ongemoeid gelaten: {path}")
            continue
        existed_before = bool(entry.get("existed_before", False))
        try:
            if existed_before:
                bf_rel = entry.get("backup_file") or ""
                # Voorkom path-traversal in 'backup_file' (moet binnen backup_dir/files blijven)
                bf_path = (backup_dir / bf_rel).resolve()
                expected_files_dir = (backup_dir / "files").resolve()
                try:
                    bf_path.relative_to(expected_files_dir)
                    inside_backup = True
                except ValueError:
                    inside_backup = False
                if not inside_backup or not bf_path.is_file():
                    errors.append(f"Back-upbestand ontbreekt of ongeldig pad voor {path}: {bf_path}")
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(bf_path, path)
                restored += 1
            else:
                if path.is_file() or path.is_symlink():
                    path.unlink()
                    deleted += 1
                elif path.is_dir():
                    # Nooit een map forceren via rmtree; laten staan met waarschuwing.
                    errors.append(f"Verwachtte een bestand maar vond map bij rollback: {path} (ongemoeid gelaten)")
        except Exception as e:
            errors.append(f"Kon {path} niet herstellen/verwijderen: {e}")

    # 2. Verwijder de profielmap '4K Optimizer' alleen als die door deze run gecreëerd was, en dan enkel via rmdir()
    #    op een lege map (dus NOOIT recursief verwijderen!).
    profile_dir_str = manifest.get("profile_dir")
    if profile_dir_str and not manifest.get("profile_dir_existed_before", True):
        pdir = Path(profile_dir_str)
        pnorm = _resolved_norm(pdir)
        has_child_in_manifest = any(
            os.path.dirname(_resolved_norm(Path(ap))) == pnorm for ap in allowed_paths
        )
        in_obs_dir = False
        if obs_dir_str:
            try:
                onorm = _resolved_norm(Path(obs_dir_str))
                in_obs_dir = os.path.commonpath([pnorm, onorm]) == onorm and pnorm != onorm
            except (ValueError, OSError):
                in_obs_dir = False
        allowed_profile = (
            pdir.name == TARGET_PROFILE_NAME
            and in_obs_dir
            and (has_child_in_manifest or not allowed_paths)
        )
        if allowed_profile:
            try:
                if pdir.is_dir() and not any(pdir.iterdir()):
                    pdir.rmdir()
            except OSError:
                # Map niet leeg: gebruiker heeft er eventueel zelf iets in gezet -> laten staan!
                pass

    success = len(errors) == 0
    message = (
        f"Back-up hersteld ({restored} bestanden teruggezet, {deleted} aangemaakte bestanden verwijderd)."
        if success
        else "Back-up deels hersteld met fouten: " + "; ".join(errors)
    )
    return {
        "success": success,
        "restored": restored,
        "deleted": deleted,
        "errors": errors,
        "message": message,
        "backup_dir": str(backup_dir),
    }


def _resolve_baseline_dir(backup_root: Optional[Path] = None, obs_dir: Optional[Path] = None) -> Optional[Path]:
    """
    Vind de OORSPRONKELIJKE baseline back-up voor deze OBS configuratiemap:
    de allereerste back-up die de tool voor deze OBS-map heeft gemaakt.
    Daardoor herstelt 'Terug naar originele staat' exact de staat van VOORDAT deze tool
    iets heeft aangemaakt — ook als de gebruiker tussendoor 10x opnieuw heeft toegepast.
    """
    items = list_backups(backup_root)  # nieuwste eerst
    if not items:
        return None
    target_norm = _resolved_norm(obs_dir) if obs_dir is not None else _resolved_norm(utils.get_obs_config_dir())
    matching: List[str] = []
    for it in items:
        try:
            meta = json.loads((Path(it["path"]) / "manifest.json").read_text(encoding="utf-8"))
        except Exception:
            meta = {}
        m_obs = meta.get("obs_dir")
        if m_obs:
            try:
                if _resolved_norm(Path(m_obs)) == target_norm:
                    matching.append(str(it["path"]))
            except (ValueError, OSError):
                pass
    # items staat nieuwste eerst -> de oudste van de passende back-ups staat achteraan (index -1).
    chosen = matching[-1] if matching else items[-1]["path"]
    return Path(chosen)


@_serialized
def rollback_last_backup(
    backup_id: Optional[str] = None,
    backup_dir: Optional[Any] = None,
    obs_dir: Optional[Path] = None,
    backup_root: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Rollback-functie voor CLI en API:
    - zonder `backup_id`/`backup_dir`: herstel de ORIGINELE staat van vóór de allereerste
      back-up van deze OBS-map (baseline), dus ook als er tussendoor 10x toegepast is.
    - met `backup_id`/`backup_dir`: herstel die specifieke opgeslagen snapshot.
    Weigert altijd zolang OBS Studio draait (`is_obs_running()`).
    """
    # Harde OBS-blokkade voorop
    if utils.is_obs_running():
        return {
            "success": False,
            "restored": 0,
            "deleted": 0,
            "errors": [OBS_RUNNING_MESSAGE],
            "error": OBS_RUNNING_MESSAGE,
            "message": OBS_RUNNING_MESSAGE,
        }

    used_baseline = backup_id is None and backup_dir is None
    if used_baseline:
        chosen = _resolve_baseline_dir(backup_root=backup_root, obs_dir=obs_dir)
    else:
        chosen = _resolve_backup_dir(backup_id=backup_id, backup_dir=backup_dir, backup_root=backup_root)
    if chosen is None or not chosen.is_dir():
        msg = (
            "Er zijn geen back-ups gevonden om terug te zetten. "
            "Maak eerst de configuratie via 'Configuratie toepassen' toe."
        )
        return {
            "success": False,
            "restored": 0,
            "deleted": 0,
            "errors": [msg],
            "error": msg,
            "message": msg,
        }

    out = restore_from_backup(chosen)
    out["error"] = out["errors"][0] if out.get("errors") else None
    if used_baseline and out.get("success"):
        out["rolled_back_to_baseline"] = True
        out["message"] = f"Originele staat hersteld vanuit de eerste back-up ({chosen.name}). " + out.get("message", "")
    return out


# Alias voor consistente naamgeving in tests/imports
restore_config = rollback_last_backup
rollback_config = rollback_last_backup
