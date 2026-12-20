#!/usr/bin/env python3
"""
OBS 4K Optimizer - Package entrypoint.

Maakt het mogelijk om de tool te starten met:
    python -m obs_4k_optimizer
"""

from obs_4k_optimizer.main import main
import sys

if __name__ == "__main__":
    sys.exit(main())
