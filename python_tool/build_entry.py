"""
Entrypoint-script voor PyInstaller.

Dit bestand staat los van het package zodat PyInstaller het als normaal script kan
uitvoeren terwijl `obs_4k_optimizer` als normale Python-package (met package-context)
wordt geimporteerd via `--paths python_tool`.
"""

import multiprocessing
import sys
from pathlib import Path

# Als iemand dit script rechtstreeks start, zet dan python_tool ook op sys.path.
_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from obs_4k_optimizer.main import main

if __name__ == "__main__":
    # Essentieel voor PyInstaller op Windows (spawn van multiprocessing subprocessen).
    multiprocessing.freeze_support()
    argv = sys.argv[1:]
    # Handige UX: dubbelklikken op OBS4KOptimizer.exe (zonder argumenten) opent het webdashboard.
    if not argv and getattr(sys, "frozen", False):
        argv = ["--serve"]
    raise SystemExit(main(argv))
