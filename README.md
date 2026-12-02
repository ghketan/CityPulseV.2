---
title: CityPulse
emoji: 🚦
colorFrom: blue
colorTo: green
sdk: docker
app_port: 7860
pinned: false
---

# CityPulse

Explainable analytics for (1) **1-hour-ahead travel-time forecasting** on 13 Bangalore routes and
(2) **post-crash highway severity triage and hotspot analysis** on two Indian national-highway sections. Academic project; historical data only; not an operational system.

The two parts use unrelated datasets. Crash data is not from Bangalore and traffic data is not from the highways.

## Data and licences (cite both)
| Data | Source | Licence |
|---|---|---|
| Bangalore traffic (Google Maps travel-time estimates, 13 routes, 25 Sep 2025 to 2 Dec 2026) | Mahesh Shantaram (2026), https://github.com/thecont1/traffic-monitor-lizard, commit `fcdb9001d352b720491388d8c7b0cc2204f343f5`, downloaded 2 Dec 2026 | CC BY 4.0 (`data/raw/LICENSE_DATA.md`) |
| Highway crash records, NH-9 Pune-Solapur (2013-2018) and NH-2 Barwa-Adda-Panagarh (2015-2017 in file; record page notes 2015-2019) | Zenodo 10.5281/zenodo.7773156, file `Accdataset_hk_PS_BAEL_Combined.csv` (md5 `df9dba0e687504a4f00082e35c89f8a2`); data from NHAI and IL&FS Engineering | CC BY 4.0 |

Raw data is not redistributed by git (`data/` is git-ignored). The traffic file is copied from the pinned commit above; the crash file must be downloaded from Zenodo and placed at `data/raw/Accdataset_hk_PS_BAEL_Combined.csv`.

## Setup and run
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export PYTHONPATH=backend                              # PowerShell: $env:PYTHONPATH="backend"
python -m citypulse.fetch_data                         # downloads missing raw files & verifies SHA-256 / MD5
python -m citypulse.train_traffic                      # about 2 min; writes artifacts/
python -m citypulse.train_crash                         # writes crash models, calibration, SHAP stability & hotspots
python -m pytest tests -q                               # pytest.ini configures backend + tests paths
python run.py                                           # launches the Stitch web UI + Starlette API at http://127.0.0.1:8000
```
The full web app combines the Starlette REST API (`backend/citypulse/api.py`, wrapping `backend/citypulse/service.py`) with the Stitch-designed SPA in `frontend/` (following [`FRONTEND_SPEC.md`](FRONTEND_SPEC.md)). Both the traffic and crash pipelines have been run and verified on the real datasets (see `RESULTS.md`).

## Main limits (read before presenting)
- Traffic values are Google Maps estimates in whole minutes, not sensor measurements. Results are for these 13 Bangalore routes.
- The data is mostly hourly, so the forecast horizon is 1 hour, not 15-30 minutes.
- Class thresholds for "congestion" (delay index 1.3 and 1.7 against each route's 10th-percentile duration) are a design choice.
- Macro-F1 intervals use a row bootstrap and are too narrow. MAE intervals use whole-day blocks.
- Explanations (SHAP) describe the model, not causes. Nothing here is live or operational.
