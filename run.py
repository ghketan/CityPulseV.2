"""One-command launcher attaching `frontend/app.py` to `backend/citypulse/`.

Usage:
    python run.py           # verify backend attachment & start Streamlit dashboard
    python run.py --check   # verify backend-frontend attachment & artifact status without starting server
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
FRONTEND_APP = ROOT / "frontend" / "app.py"

for _p in (str(ROOT), str(BACKEND)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from citypulse import service


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Launch the CityPulse dashboard attached to backend/citypulse/.")
    parser.add_argument("--check", action="store_true", help="Print backend health status and exit without launching Streamlit.")
    parser.add_argument("--port", type=int, default=8501, help="Streamlit server port (default: 8501).")
    args = parser.parse_args(argv)

    status = service.health_status()
    print(f"CityPulse artifacts: {status['artifacts_dir']}")
    print(f"  Traffic engine ready: {status['traffic_ready']} (model={status['served_traffic_model']})")
    print(f"  Crash engine ready:   {status['crash_ready']} (model={status['served_crash_model']})")
    if status["missing_artifacts"]:
        print(f"  Missing artifacts:    {', '.join(status['missing_artifacts'])}")

    if args.check:
        return 0 if status["all_ready"] else 1

    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    prefix = os.pathsep.join([str(ROOT), str(BACKEND)])
    env["PYTHONPATH"] = f"{prefix}{os.pathsep}{existing}" if existing else prefix

    cmd = [sys.executable, "-m", "streamlit", "run", str(FRONTEND_APP), "--server.port", str(args.port)]
    return subprocess.call(cmd, cwd=str(ROOT), env=env)


if __name__ == "__main__":
    raise SystemExit(main())
