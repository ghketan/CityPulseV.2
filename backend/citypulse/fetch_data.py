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
TRACKED_CHECKSUMS_FILE = Path(__file__).resolve().with_name("CHECKSUMS.sha256")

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


def resolve_checksums_path(raw_dir: Path = RAW, checksums_path: Path | None = None) -> Path:
    """Resolve the checksum manifest: explicit path, then `raw_dir/CHECKSUMS.sha256`, then tracked package manifest."""
    if checksums_path is not None:
        return Path(checksums_path)
    local_manifest = raw_dir / "CHECKSUMS.sha256"
    if local_manifest.exists():
        return local_manifest
    return TRACKED_CHECKSUMS_FILE


def verify_raw(raw_dir: Path = RAW, checksums_path: Path | None = None) -> dict[str, dict]:
    """Verify presence, expected SHA-256 (never passing when expected hash is absent), and Zenodo MD5."""
    manifest = resolve_checksums_path(raw_dir, checksums_path)
    expected_sha = parse_checksums(manifest)
    report: dict[str, dict] = {}
    for name in SOURCES:
        p = raw_dir / name
        if not p.exists():
            report[name] = {"exists": False, "ok": False, "reason": "missing"}
            continue
        sha = file_hash(p, "sha256")
        expected = expected_sha.get(name)
        sha_ok = bool(expected is not None and expected == sha)
        md5_ok = True
        md5_val = None
        if name == "Accdataset_hk_PS_BAEL_Combined.csv":
            md5_val = file_hash(p, "md5")
            md5_ok = md5_val == ZENODO_CRASH_MD5
        reason = None
        if expected is None:
            reason = "missing_expected_sha256"
        elif not sha_ok:
            reason = "sha256_mismatch"
        elif not md5_ok:
            reason = "md5_mismatch"
        report[name] = {
            "exists": True,
            "sha256": sha,
            "expected_sha256": expected,
            "sha256_ok": sha_ok,
            "md5": md5_val,
            "md5_ok": md5_ok,
            "ok": bool(sha_ok and md5_ok),
            "reason": reason,
            "manifest": str(manifest),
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
