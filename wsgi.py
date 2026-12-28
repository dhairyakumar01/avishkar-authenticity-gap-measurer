"""Production WSGI entrypoint for gunicorn / Render / Railway / Docker."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from authenticity_gap.web.app import create_app

app = create_app()
