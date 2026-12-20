#!/usr/bin/env python3
"""
OBS 4K Optimizer - Package entrypoint voor `python -m obs_4k_optimizer`.
"""

import sys

from .main import main


if __name__ == "__main__":
    sys.exit(main())
