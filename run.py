"""Launch the CityPulse full-stack web app (Starlette API + Stitch frontend).

Usage:
    python run.py
    python run.py --port 8000 --host 127.0.0.1
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the CityPulse web application.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload for development")
    args = parser.parse_args()

    print(f"CityPulse running at http://{args.host}:{args.port}")
    uvicorn.run(
        "citypulse.api:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        app_dir=str(BACKEND),
    )


if __name__ == "__main__":
    main()
