from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
ARTIFACTS = ROOT / "artifacts"
TRAFFIC_CSV = RAW / "csv-traffic-bangalore.csv"
ROUTES_CSV = RAW / "csv-routes-bangalore.csv"
CRASH_CSV = RAW / "Accdataset_hk_PS_BAEL_Combined.csv"
SEED = 42
