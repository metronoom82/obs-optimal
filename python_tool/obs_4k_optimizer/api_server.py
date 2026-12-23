r"""
astAPI webserver voor het OBS 4K Optimizer dashboard.

Serveert op 127.0.0.1:8090 (configeerbaar via `main --serve --port ...` of `python -m obs_4k_optimizer.api_server`):
- /api/status, /api/scan, /api/optimize, /api/apply, /api/backups, /api/reset, /api/audio
- Het gebouwde React-dashboard (`app/dist`) inclusief SPA-fallback op niet-API routes
  (zodat F5 op `/scan`, `/optimize`, `/configure`, `/audio` keurig `index.html` geeft)
  terwijl onbekende `/api/...` endpoints een 404 JSON-respons geven.

Vindt `app/dist` op drie plekken:
1. PyInstaller bundle (`sys._MEIPASS/app/dist`, waar `--add-data "app\dist;app/dist"` naar wijst),
2. Naast het executable (`Path(sys.executable).parent / "app/dist"`),
3. In de repository (`Path(__file__).resolve().parents[2] / "app" / "dist"`).
"""

from pathlib import Path
from typing import Any, Dict, List, Optional

import sys

from fastapi import Body, FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import audio_setup, config_writer, optimizer, scanner, utils
from .constants import APP_NAME, APP_VERSION, TARGET_PROFILE_NAME

app = FastAPI(title=APP_NAME, version=APP_VERSION)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def find_frontend_dist() -> Optional[Path]:
    """Zoek de map met de gebouwde frontend (bevat index.html)."""
    candidates: List[Path] = []

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "app" / "dist")

    candidates.append(Path(sys.executable).resolve().parent / "app" / "dist")
    candidates.append(Path(__file__).resolve().parents[2] / "app" / "dist")

    for cand in candidates:
        try:
            if (cand / "index.html").is_file():
                return cand.resolve()
        except OSError:
            continue
    # Als index.html nog niet bestaat (bv. alleen tests), geef de repo-kandidaat terug zodat we netjes 404 melden
    return candidates[-1]


def _safe_path_inside(base: Path, relative: str) -> Optional[Path]:
    try:
        base_resolved = base.resolve()
        target = (base_resolved / relative).resolve()
        target.relative_to(base_resolved)
        if target.is_file():
            return target
    except (ValueError, OSError):
        return None
    return None


def _json_safe_scan(scan: Dict[str, Any]) -> Dict[str, Any]:
    import json

    return json.loads(json.dumps(scan, default=_default_json_serializable, ensure_ascii=False))


def _default_json_serializable(obj: Any) -> Any:
    from enum import Enum

    if isinstance(obj, Enum):
        return obj.value
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, set):
        return sorted(list(obj))
    return str(obj)


# =============================================================================
# API routes (stuk voor stuk geregistreerd VOOR de SPA catch-all!)
# =============================================================================

@app.get("/api/status")
def api_status() -> Dict[str, Any]:
    obs_running = bool(utils.is_obs_running())
    obs_dir = utils.get_obs_config_dir()
    backups = config_writer.list_backups()
    return {
        "name": APP_NAME,
        "version": APP_VERSION,
        "obs_running": obs_running,
        "obs_config_dir": str(obs_dir),
        "obs_config_found": obs_dir.is_dir(),
        "backups_count": len(backups),
        "target_profile": TARGET_PROFILE_NAME,
    }


@app.get("/api/scan")
def api_scan() -> Dict[str, Any]:
    try:
        scan = scanner.full_system_scan()
        scan = _json_safe_scan(scan)
        if isinstance(scan.get("profile"), str):
            p = scan["profile"]
            if p.startswith("ProfileLevel."):
                scan["profile"] = p.split(".")[-1].lower()
        obs_inst = scan.get("obs_installation")
        scan["obs_installation"] = str(obs_inst) if obs_inst is not None else None
        return scan
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Systeemscan is mislukt: {e}")


@app.post("/api/optimize")
def api_optimize(payload: Dict[str, Any] = Body(default_factory=dict)) -> Dict[str, Any]:
    try:
        if isinstance(payload.get("scan_result"), dict):
            scan_data = payload["scan_result"]
            prefs = payload.get("preferences") if isinstance(payload.get("preferences"), dict) else {}
        else:
            scan_data = payload if isinstance(payload, dict) else {}
            prefs = {}

        # Als er geen of een lege scan is meegegeven, doe dan netjes een verse scan zodat de
        # eindgebruiker nooit een stuk resultaat krijgt of een crash ziet.
        if not scan_data or ("cpu" not in scan_data and "gpus" not in scan_data):
            scan_data = scanner.full_system_scan()

        settings = optimizer.determine_settings(scan_data, prefs)
        return _json_safe_scan(settings)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Optimalisatie is mislukt: {e}")


@app.post("/api/apply")
def api_apply(settings: Dict[str, Any] = Body(default_factory=dict)) -> JSONResponse:
    """
    Past de instellingen toe via `config_writer.apply_all_settings`.
    Geeft altijd HTTP 200 terug met het resultaat-dict (inclusief `success=False`
    wanneer OBS draait of validatie faalt). Dubbele wrapping (`{success, data}`) doen we niet.
    """
    try:
        body = settings if isinstance(settings, dict) else {}
        inner = body.get("settings")
        effective = inner if isinstance(inner, dict) else body
        result = config_writer.apply_all_settings(effective)
        return JSONResponse(status_code=200, content=_json_safe_scan(result))
    except Exception as e:
        return JSONResponse(
            status_code=200,
            content={
                "success": False,
                "backup_dir": None,
                "profile_dir": None,
                "scene_collection": None,
                "config_found": False,
                "errors": [f"Onverwachte fout bij toepassen: {e}"],
                "warnings": [],
                "steps": [],
            },
        )


@app.get("/api/backups")
def api_backups() -> List[Dict[str, Any]]:
    try:
        return _json_safe_scan(config_writer.list_backups())
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Kon back-ups niet ophalen: {e}")


@app.post("/api/reset")
def api_reset(payload: Optional[Dict[str, Any]] = Body(default=None)) -> JSONResponse:
    """Zet de originele staat terug (baseline), of de opgegeven back-up als backup_id/id is gegeven. HTTP 200."""
    body = payload or {}
    backup_id = body.get("backup_id") or body.get("id") or None
    try:
        if backup_id:
            result = config_writer.rollback_last_backup(backup_id=str(backup_id))
        else:
            result = config_writer.rollback_last_backup()
        return JSONResponse(status_code=200, content=_json_safe_scan(result))
    except Exception as e:
        return JSONResponse(
            status_code=200,
            content={
                "success": False,
                "restored": 0,
                "errors": [f"Back-up terugzetten mislukt: {e}"],
                "message": f"Back-up terugzetten mislukt: {e}",
            },
        )


@app.get("/api/audio")
def api_get_audio() -> Dict[str, Any]:
    prefs = audio_setup.load_audio_preferences()
    return {
        "include_mix": bool(prefs["include_mix"]),
        "track_names": list(prefs["track_names"]),
        "routing": prefs.get("routing"),
        "filters": prefs.get("filters"),
        "app_capture": prefs.get("app_capture"),
        # Voor de UI: presets en slider-bereiken rechtstreeks uit de backend-constanten.
        "filter_presets": audio_setup.FILTER_PRESET_VALUES,
        "filter_ranges": {
            field: {
                "min": lo,
                "max": hi,
                "step": 1.0 if field in ("attack_ms", "release_ms") else 0.5,
            }
            for field, (lo, hi) in audio_setup.FILTER_FIELD_RANGES.items()
        },
    }


@app.post("/api/audio")
def api_post_audio(payload: Dict[str, Any] = Body(default_factory=dict)) -> Dict[str, Any]:
    current = audio_setup.load_audio_preferences()

    include_mix = current["include_mix"]
    if "include_mix" in payload:
        val = payload["include_mix"]
        if isinstance(val, bool):
            include_mix = val
        elif isinstance(val, (int, str)) and str(val).lower() in ("0", "1", "true", "false"):
            include_mix = val in (1, "1", True, "true", "True")
        else:
            raise HTTPException(status_code=400, detail="include_mix moet een boolean zijn.")

    track_names = list(current["track_names"])
    if "track_names" in payload and payload["track_names"] is not None:
        raw_names = payload["track_names"]
        if not isinstance(raw_names, list) or len(raw_names) not in (3, 4):
            raise HTTPException(
                status_code=400,
                detail="track_names moet 3 of 4 namen bevatten (bijv. Game, Microfoon, Mic + Discord, Alles).",
            )
        cleaned: List[str] = []
        for item in raw_names:
            if not isinstance(item, str) or not item.strip():
                raise HTTPException(
                    status_code=400,
                    detail="Elke spoor-naam moet een niet-lege tekststring zijn.",
                )
            cleaned.append(" ".join(item.strip().split()))
        track_names = cleaned

    # --- Audio-extra: instelbare spoor-routing, filterketens en Application Audio Capture ---
    routing = current["routing"]
    if "routing" in payload:
        raw_routing = payload["routing"]
        if raw_routing is None:
            routing = None
        elif isinstance(raw_routing, dict):
            unknown = set(raw_routing.keys()) - set(audio_setup.AUDIO_SOURCE_KINDS)
            if unknown:
                raise HTTPException(
                    status_code=400,
                    detail=f"Onbekende routing-sleutel(s): {', '.join(sorted(unknown))} (toegestaan: mic, game, discord).",
                )
            for kind, value in raw_routing.items():
                if not isinstance(value, list) or any(
                    not isinstance(t, int) or isinstance(t, bool) or not (1 <= t <= 4)
                    for t in value
                ):
                    raise HTTPException(
                        status_code=400,
                        detail=f"routing.{kind} moet een lijst zijn met spoor-integers 1..4.",
                    )
            # Gedeeltelijke update: ontbrekende soorten behouden hun huidige waarde (anders standaard).
            merged_routing: Dict[str, Any] = dict(audio_setup.DEFAULT_ROUTING)
            if isinstance(routing, dict):
                merged_routing.update(routing)
            merged_routing.update(raw_routing)
            routing = merged_routing
        else:
            raise HTTPException(status_code=400, detail="routing moet een object zijn of null.")

    filter_cfg = current["filters"]
    if "filters" in payload:
        raw_filters = payload["filters"]
        if raw_filters is None:
            filter_cfg = None
        elif isinstance(raw_filters, dict):
            if "enabled" in raw_filters and not isinstance(raw_filters["enabled"], bool):
                raise HTTPException(status_code=400, detail="filters.enabled moet een boolean zijn.")
            if "preset" in raw_filters and str(raw_filters["preset"]) not in audio_setup.FILTER_PRESETS:
                raise HTTPException(
                    status_code=400,
                    detail=f"filters.preset moet een van zijn: {', '.join(audio_setup.FILTER_PRESETS)}.",
                )
            if "sources" in raw_filters and not isinstance(raw_filters["sources"], dict):
                raise HTTPException(status_code=400, detail="filters.sources moet een object zijn.")
            filter_cfg = raw_filters
        else:
            raise HTTPException(status_code=400, detail="filters moet een object zijn of null.")

    app_capture = current["app_capture"]
    if "app_capture" in payload:
        raw_app = payload["app_capture"]
        if raw_app is None:
            app_capture = None
        elif isinstance(raw_app, dict):
            for key in ("discord_enabled", "discord_process", "game_process"):
                if key in raw_app and not isinstance(raw_app[key], (bool, str)):
                    raise HTTPException(
                        status_code=400,
                        detail=f"app_capture.{key} moet een boolean of tekst zijn.",
                    )
            app_capture = raw_app
        else:
            raise HTTPException(status_code=400, detail="app_capture moet een object zijn of null.")

    try:
        updates: Dict[str, Any] = {
            "include_mix": include_mix,
            "track_names": track_names,
        }
        if "routing" in payload:
            updates["routing"] = routing
        if "filters" in payload:
            updates["filters"] = filter_cfg
        if "app_capture" in payload:
            updates["app_capture"] = app_capture
        saved = audio_setup.save_audio_preferences(updates)
        return {
            "success": bool(saved.get("saved", True)),
            "include_mix": saved["include_mix"],
            "track_names": saved["track_names"],
            "routing": saved.get("routing"),
            "filters": saved.get("filters"),
            "app_capture": saved.get("app_capture"),
            "rec_tracks": saved.get("rec_tracks"),
            "num_tracks": saved.get("num_tracks"),
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Audio-voorkeuren opslaan mislukt: {e}")


# Vriendelijke JSON voor 422-validatiefouten (standaard al JSON bij FastAPI, houd uniform)
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Any, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": exc.errors()})


# =============================================================================
# Statische frontend + SPA fallback (NA alle /api routes!)
# =============================================================================

_DIST = find_frontend_dist()
_ASSETS_DIR = _DIST / "assets"
if _ASSETS_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=str(_ASSETS_DIR)), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
def serve_frontend(full_path: str):
    """
    SPA-fallback:
    - bestaande bestanden in dist (zoals favicon.ico) direct serveren;
    - onbekende /api/... of /api geven netjes 404 JSON;
    - alle overige frontend-routes (/, /scan, /optimize, /configure, /audio enz.) geven index.html.
    """
    # Nooit API-paden met HTML overschrijven (onbekende API routes die hier belanden)
    if full_path == "api" or full_path.startswith("api/") or full_path.startswith("api."):
        return JSONResponse(status_code=404, content={"detail": f"API endpoint niet gevonden: /{full_path}"})

    dist = find_frontend_dist()
    if full_path:
        found = _safe_path_inside(dist, full_path)
        if found is not None:
            return FileResponse(path=str(found))

    index_file = dist / "index.html"
    if index_file.is_file():
        return FileResponse(path=str(index_file), media_type="text/html")

    # Als de catch-all hier een echt bestand met extensie mist, geef dan 404 JSON in plaats van HTML
    if Path(full_path).suffix.lower() in (".js", ".css", ".png", ".jpg", ".svg", ".ico", ".woff2", ".map"):
        return JSONResponse(status_code=404, content={"detail": "Bestand niet gevonden"})

    return JSONResponse(
        status_code=503,
        content={
            "detail": "Frontend build (app/dist) niet gevonden. Voer 'cd app && npm run build' uit of gebruik build.bat."
        },
    )


def main() -> int:
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8090)
    return 0


if __name__ == "__main__":
    sys.exit(main())
