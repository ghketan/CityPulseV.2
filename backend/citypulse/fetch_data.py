"""Fetch and verify raw public datasets into `data/raw/` (never overwrites verified files unless --force).

Run:
    python -m citypulse.fetch_data                 # download missing files and verify checksums
    python -m citypulse.fetch_data --verify-only   # verify existing files in data/raw/ offline
"""
from __future__ import annotations

import argparse
import hashlib
import urllib.request
from pathlib import Path

from .paths import RAW

TRAFFIC_COMMIT = "fcdb9001d352b720491388d8c7b0cc2204f343f5"
ZENODO_CRASH_MD5 = "df9dba0e687504a4f00082e35c89f8a2"

SOURCES = {
    "csv-traffic-bangalore.csv": (
        f"https://raw.githubusercontent.com/thecont1/traffic-monitor-lizard/{TRAFFIC_COMMIT}/csv-traffic-bangalore.csv"
    ),
    "csv-routes-bangalore.csv": (
        f"https://raw.githubusercontent.com/thecont1/traffic-monitor-lizard/{TRAFFIC_COMMIT}/csv-routes-bangalore.csv"
    ),
    "Accdataset_hk_PS_BAEL_Combined.csv": (
        "https://zenodo.org/records/7773156/files/Accdataset_hk_PS_BAEL_Combined.csv?download=1"
    ),
}


def file_hash(path: Path, algo: str = "sha256") -> str:
    h = hashlib.new(algo)
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_checksums(path: Path) -> dict[str, str]:
    """Parse standard `<sha256>  <filename>` lines from CHECKSUMS.sha256."""
    if not path.exists():
        return {}
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split()
        if len(parts) >= 2:
            out[Path(parts[-1]).name] = parts[0].lower()
    return out


def verify_raw(raw_dir: Path = RAW) -> dict[str, dict]:
    """Verify presence, SHA-256 (from CHECKSUMS.sha256), and Zenodo MD5 for raw dataset files."""
    expected_sha = parse_checksums(raw_dir / "CHECKSUMS.sha256")
    report: dict[str, dict] = {}
    for name in SOURCES:
        p = raw_dir / name
        if not p.exists():
            report[name] = {"exists": False, "ok": False, "reason": "missing"}
            continue
        sha = file_hash(p, "sha256")
        sha_ok = (expected_sha[name] == sha) if name in expected_sha else True
        md5_ok = True
        md5_val = None
        if name == "Accdataset_hk_PS_BAEL_Combined.csv":
            md5_val = file_hash(p, "md5")
            md5_ok = md5_val == ZENODO_CRASH_MD5
        report[name] = {
            "exists": True,
            "sha256": sha,
            "sha256_ok": sha_ok,
            "md5": md5_val,
            "md5_ok": md5_ok,
            "ok": bool(sha_ok and md5_ok),
        }
    return report


def fetch_raw(raw_dir: Path = RAW, force: bool = False) -> dict[str, dict]:
    """Download any missing raw datasets into `raw_dir` and verify checksums."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    for name, url in SOURCES.items():
        dest = raw_dir / name
        if dest.exists() and not force:
            continue
        urllib.request.urlretrieve(url, dest)
    return verify_raw(raw_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch and verify CityPulse raw datasets.")
    parser.add_argument("--verify-only", action="store_true", help="Verify existing files without downloading.")
    parser.add_argument("--force", action="store_true", help="Re-download files even if present.")
    args = parser.parse_args(argv)

    rep = verify_raw() if args.verify_only else fetch_raw(force=args.force)
    all_ok = all(v["ok"] for v in rep.values())
    for name, info in rep.items():
        status = "OK" if info["ok"] else "FAIL"
        print(f"[{status}] {name}: exists={info['exists']} sha256_ok={info.get('sha256_ok')} md5_ok={info.get('md5_ok')}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
