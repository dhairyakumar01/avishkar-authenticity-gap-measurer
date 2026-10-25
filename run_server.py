"""
Production and development runner for Avishkar Web Application.
Usage:
    python run_server.py [--port 5000] [--host 0.0.0.0]
"""

import argparse
import sys
from pathlib import Path

# Ensure src is in Python path
ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR / "src") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "src"))

from authenticity_gap.web.app import create_app

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Avishkar Web Application Runner")
    parser.add_argument("--port", type=int, default=5000, help="Port to bind (default: 5000)")
    parser.add_argument("--host", type=str, default="0.0.0.0", help="Host to bind (default: 0.0.0.0)")
    parser.add_argument("--debug", action="store_true", help="Enable debug mode")
    args = parser.parse_args()

    app = create_app()
    print(f"Starting Avishkar Web Application on http://{args.host}:{args.port}")
    app.run(host=args.host, port=args.port, debug=args.debug)
