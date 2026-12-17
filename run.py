"""Launch the CityPulse full-stack web app (Starlette API + Stitch frontend).

Usage:
    python run.py
    python run.py --port 8000 --host 127.0.0.1
"""
from __future__ import annotations

import argparse
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def _is_port_free(host: str, port: int) -> bool:
    """Return True if `(host, port)` can be bound cleanly."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


def find_available_port(host: str, preferred_port: int, max_attempts: int = 20) -> int | None:
    """Return `preferred_port` if free, otherwise the next available port up to `max_attempts`."""
    for offset in range(max_attempts):
        candidate = preferred_port + offset
        if _is_port_free(host, candidate):
            return candidate
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the CityPulse web application.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Preferred bind port (default: 8000)")
    parser.add_argument(
        "--strict-port",
        action="store_true",
        help="Fail instead of choosing the next free port when --port is already in use",
    )
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload for development")
    args = parser.parse_args()

    try:
        import uvicorn
    except ModuleNotFoundError:
        venv_py = ROOT / ".venv" / "Scripts" / "python.exe"
        hint = f'"{venv_py}" run.py' if venv_py.exists() else "pip install -r requirements.txt"
        print(f"uvicorn is not installed in this Python interpreter. Run with: {hint}", file=sys.stderr)
        sys.exit(1)

    if _is_port_free(args.host, args.port):
        port = args.port
    elif args.strict_port:
        print(
            f"Port {args.port} on {args.host} is already in use. "
            f"Stop the existing server or pass --port {args.port + 1}.",
            file=sys.stderr,
        )
        sys.exit(1)
    else:
        fallback = find_available_port(args.host, args.port + 1)
        if fallback is None:
            print(f"No free port found on {args.host} in range {args.port}-{args.port + 20}.", file=sys.stderr)
            sys.exit(1)
        print(f"Port {args.port} is already in use; switching to http://{args.host}:{fallback}")
        port = fallback

    print(f"CityPulse running at http://{args.host}:{port}")
    uvicorn.run(
        "citypulse.api:app",
        host=args.host,
        port=port,
        reload=args.reload,
        app_dir=str(BACKEND),
    )


if __name__ == "__main__":
    main()
