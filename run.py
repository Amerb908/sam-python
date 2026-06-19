#!/usr/bin/env python3
"""Entry point: launches the game picker."""

import os
import sys

_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_ROOT, "src"))

from dotenv import load_dotenv

load_dotenv(os.path.join(_ROOT, ".env"))

from sam_app.picker import main

if __name__ == "__main__":
    main()
