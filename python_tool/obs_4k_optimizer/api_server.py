#!/usr/bin/env python3
"""REST API server voor OBS 4K Optimizer. Verbindt React frontend met scanner/optimizer."""
import json, sys, os
from pathlib import Path

script_dir = Path(__file__).parent
sys.path.insert(0, str(script_dir))

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional, Dict, List
import uvicorn

from scanner import full_system_scan
from optimizer import determine_settings
from config_writer import apply_all_settings, backup_config, rollback_config
from constants import APP_NAME, APP_VERSION, ProfileLevel

app = FastAPI(title=APP_NAME, version=APP_VERSION)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# ---- API Routes ----

@app.get("/api/status")
def status():
    return {"name": APP_NAME, "version": APP_VERSION}

@app.get("/api/scan")
def scan():
    """Full hardware scan."""
    try:
        result = full_system_scan()
        # Convert enum values to strings for JSON
        if "profile" in result and hasattr(result["profile"], "value"):
            result["profile"] = result["profile"].value
        return result
    except Exception as e:
        raise HTTPException(500, str(e))

class OptimizeRequest(BaseModel):
    scan_result: Dict
    preferences: Optional[Dict] = None

@app.post("/api/optimize")
def optimize(req: OptimizeRequest):
    """Calculate optimal settings from scan data."""
    try:
        settings = determine_settings(req.scan_result, req.preferences)
        return settings
    except Exception as e:
        raise HTTPException(500, str(e))

@app.post("/api/apply")
def apply_settings(settings: Dict):
    """Write settings to OBS config."""
    try:
        backup_config()
        success = apply_all_settings(settings)
        return {"success": success, "backup_created": True}
    except Exception as e:
        raise HTTPException(500, str(e))

@app.post("/api/reset")
def reset_config():
    """Restore OBS config from backup."""
    try:
        # Find latest backup
        from pathlib import Path
        backup_dir = Path.home() / "AppData" / "Local" / "OBS4KOptimizer" / "backups"
        backups = sorted(backup_dir.glob("*"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not backups:
            raise HTTPException(404, "Geen backup gevonden")
        success = rollback_config(backups[0])
        return {"success": success}
    except Exception as e:
        raise HTTPException(500, str(e))

# Serve React frontend if built
# In de repo-structuur staat de frontend-build in <root>/app/dist en dit bestand in <root>/python_tool/obs_4k_optimizer/
frontend = Path(__file__).resolve().parents[2] / "app" / "dist"
if frontend.exists():
    app.mount("/", StaticFiles(directory=str(frontend), html=True))

def main():
    print(f"{APP_NAME} API v{APP_VERSION}")
    print("http://localhost:8090/api/scan")
    uvicorn.run(app, host="127.0.0.1", port=8090, log_level="info")

if __name__ == "__main__":
    main()
