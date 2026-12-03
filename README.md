# CityPulse

**Explainable analytics for (1) 1-hour-ahead urban travel-time forecasting on 13 Bangalore routes and (2) post-crash highway severity triage & hotspot analysis on two Indian national-highway sections.**

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Render-2563EB?style=for-the-badge&logo=render&logoColor=white)](https://citypulse-c2x9.onrender.com/)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Starlette](https://img.shields.io/badge/API-Starlette%20%2B%20Uvicorn-0F172A?style=for-the-badge)](https://www.starlette.io/)
[![LightGBM](https://img.shields.io/badge/ML-LightGBM%20%2B%20scikit--learn%20%2B%20SHAP-16A34A?style=for-the-badge)](https://lightgbm.readthedocs.io/)

> **Live Site:** **[https://citypulse-c2x9.onrender.com/](https://citypulse-c2x9.onrender.com/)**  
> *Hosted on Render's free tier — if the container has spun down after inactivity, the first load may take ~30–60 seconds while the server wakes up. Health check: [`/api/v1/health`](https://citypulse-c2x9.onrender.com/api/v1/health).*

> **Academic & Scope Notice:** Built on **historical data only** for academic demonstration — not connected to live feeds and not intended for operational travel or emergency decisions. The two analytical engines use **completely unrelated public datasets**: Bangalore city traffic data is not from the national highways, and NH-9/NH-2 crash records are not from Bangalore.

---

## Features & Web Application

CityPulse serves a single-origin web application combining a **Starlette REST API** (`backend/citypulse/api.py`, delegating 100% of ML logic to `backend/citypulse/service.py`) with a **Stitch-designed SPA** (`frontend/`), featuring **Simple Mode** (plain-English defaults) vs. **Expert Mode** (full metrics, SHAP charts, multi-model overlays, calibration & statistical audits), Light/Dark themes, and an Okabe-Ito color-blind-safe palette.

| Route | Screen | What You Can Do |
|---|---|---|
| `/` | **Home Overview** | Live KPI summary cards, dataset separation notice, and quick navigation to every demo |
| `/traffic` | **Bangalore Traffic Forecast** | Historical replay across 13 Bangalore corridors, 1-hour forecast with 90% prediction interval, 7×24 usual-pattern heat strip, custom lag-sequence forecasting, and per-prediction SHAP explanations |
| `/crash-triage` | **Post-Crash Severity Triage** | Calibrated Fatal-risk screening gauge, 3 one-click presets, verified Zenodo codebook dropdowns (undocumented codes explicitly labeled), and probability-space TreeSHAP factor breakdown |
| `/stretches` | **Highway Crash Stretches** | 1-D kilometer-chainage strip charts for NH-9 & NH-2 (no fake GPS maps), fixed 1-km bin density vs. severity audits, and 1-D DBSCAN chaining comparison |
| `/help` | **Help, Methodology & Trust** | Model scorecards, baselines vs. served models, data citations, leakage audits, and documented limitations |

---

## Verified Model Results

All results are reproduced from real public data with strict chronological / year-forward splits and fixed seed (`42`). Full evidence, confidence intervals, and test logs are recorded in [`RESULTS.md`](RESULTS.md).

### 1. Bangalore 1-Hour Travel-Time Forecasting (13 Routes)
Evaluated on an untouched final 56-day hold-out (`target_time > 2026-10-07 10:00`, `n = 17,327` hourly forecasts) using strictly past-looking lag, rolling, and cyclical calendar features:

| Model | MAE, min (95% day-block CI) | RMSE (min) | 3-Class Macro-F1 |
|---|---:|---:|---:|
| Dummy (training mean) | 9.211 (8.933 – 9.493) | 11.523 | 0.305 |
| Same hour last week | 3.014 (2.627 – 3.436) | 5.128 | 0.797 |
| Persistence (next hour = now) | 2.981 (2.791 – 3.160) | 4.206 | 0.766 |
| Typical by route / weekday / hour | 2.251 (1.997 – 2.534) | 3.601 | 0.846 |
| Ridge | 1.911 (1.817 – 2.011) | 2.836 | 0.862 |
| Random Forest | 1.586 (1.510 – 1.663) | 2.443 | 0.889 |
| Ensemble L1 (`VotingRegressor`) | 1.551 (1.469 – 1.639) | 2.413 | 0.892 |
| **`lightgbm_l1_cat` (served, L1 + native-cat `route_id`)** | **1.526 (1.448 – 1.609)** | **2.378** | **0.895** |

- Beats persistence by **`-1.455 min`** (95% CI `-1.598` to `-1.307`) and typical-by-hour by **`-0.725 min`** (95% CI `-1.016` to `-0.488`).
- Validation-derived 90% prediction interval (`-3.26` to `+4.37 min`) achieves **`90.5%`** empirical coverage on the untouched test block.
- Partial-lag custom forecasts (`<168` hourly readings) automatically widen to validation-calibrated 90% intervals (`2h` val MAE `2.12 min` vs `168h` `1.58 min`) and display a clear partial-lag warning.
- Weather ablation (4-fold dev CV): origin-hour `temp`, `humidity`, `aqi`, and `is_rain` are missing for `78.1%` of `dev` rows (`70.9%` overall) and slightly worsen CV MAE (`1.479` vs `1.473 min`), confirming their exclusion.

### 2. Highway Post-Crash Severity Triage (NH-9 & NH-2)
Per-section latest-year time hold-out (NH-9 test `2018`, NH-2 test `2017`; `n_train = 2,244`, `n_test = 1,004` with `91` Fatal crashes = 9.1% prevalence; leakage-audited with 0 unreviewed columns):

- **Served Binary Fatal-Risk Model:** Sigmoid-calibrated soft-voting ensemble (`voting_ensemble`: Random Forest + native-categorical HistGBM + LightGBM, shuffled 3-fold stratified calibration so both corridors appear in every fold), selected via repeated stratified CV on `train`.
- **Calibration:** Brier score improves from `0.1218` (uncalibrated) to **`0.0776`** (95% CI `0.0644–0.0908`) vs. constant-prevalence baseline `0.0825` (paired diff **`-0.0049`**, 95% CI `-0.0081` to `-0.0021`).
- **F2-Tuned Triage Screening Rule (`threshold = 0.0748`):** Catches **`61/91 = 67.0%`** of Fatal crashes (Wilson 95% CI `56.9%–75.8%`) at **`15.4%` precision** (`61/397`, flagging `39.5%` of crashes — **`1.70×` lift** over random). Useful only as a **post-crash triage screening aid**, not a standalone predictor.
- **Pre-Crash Ablation (Negative Result):** Excluding post-report fields (`context_only`) drops 3-class Fatal recall to **`7.7%`** (`7/91`), showing pre-crash road/weather context alone does not reliably predict fatality.

### 3. Highway Crash Hotspots (1-D Chainage Analysis)
- **Observed corridor spans vs. buffered input bounds:** NH-9 covers **`102` active 1-km bins** across observed milestones `km 150.0–251.8` (buffered Crash Triage input range `140–260 km`); NH-2 covers **`124` active 1-km bins** across observed milestones `km 398.24–521.13` (buffered input range `390–530 km`). The public CSV contains `0` GPS coordinate columns.
- **Crash-density persistence (fixed 1-km bins):** Ranking 1-km bins by prior-year crash count captures **`1.25×–1.71×`** random share across 3 test years on NH-9 and **`2.81×`** on NH-2's single `2017` test year, avoiding the multi-kilometer corridor chaining exhibited by 1-D DBSCAN (`eps = 0.5 km`).
- **Severity multiple-testing audit:** After 1,000-shuffle permutation testing (`p = 0.286` NH-9, `p = 0.097` NH-2) and Benjamini–Hochberg FDR correction (`q < 0.05`), **0 bins** are statistically confirmed as elevated-severity hotspots; flagged stretches are presented honestly as **candidates only**.

---

## Architecture & Repository Layout

```text
CityPulseV.2/
├── backend/
│   ├── README.md                 # Backend module map & CLI guide
│   └── citypulse/
│       ├── api.py                # Starlette ASGI REST API + SPA static server
│       ├── service.py            # Typed inference & artifact facade
│       ├── predict.py            # Input validation & model prediction helpers
│       ├── codebook.py           # Verified Zenodo 7879331 crash code labels & presets
│       ├── fetch_data.py         # Automated raw-data download & SHA-256 / MD5 check
│       ├── traffic_data.py       # Bangalore traffic cleaning & hourly grid
│       ├── traffic_features.py   # Past-only lags, rolling stats & cyclical features
│       ├── train_traffic.py      # Rolling-origin CV & traffic model training
│       ├── crash_data.py         # Zenodo crash parsing, km+m chainage & leakage audit
│       ├── severity.py           # Report-time vs context-only severity pipelines
│       ├── hotspots.py           # 1-km bins, 1-D DBSCAN, stability & permutation/FDR
│       ├── train_crash.py        # End-to-end crash training + Linux --refit-only mode
│       ├── explain.py            # TreeSHAP / calibrated SHAP & reliability binning
│       ├── evaluation.py         # Day-block bootstrap, row bootstrap & Wilson CIs
│       └── splits.py             # Chronological & rolling-origin splits
├── frontend/
│   ├── index.html                # Stitch SPA shell (Tailwind CSS + custom theme)
│   └── assets/
│       ├── styles.css
│       └── js/                   # Modular vanilla ES modules (home, traffic, crash, stretches, help)
├── artifacts/                    # Prebuilt models (.joblib), metrics (.json) & CSVs
├── docs/                         # Architecture notes & report figures
├── tests/                        # 78 pytest unit, leakage, API & integration tests
├── run.py                        # Local Uvicorn launcher (http://127.0.0.1:8000)
├── Dockerfile                    # Production container (Python 3.12-slim + Linux model verify)
├── render.yaml                   # Render Docker web-service Blueprint
├── requirements.txt              # Full dev & test dependencies (pinned)
├── requirements-prod.txt         # Minimal production runtime dependencies (pinned)
├── RESULTS.md                    # Acceptance ledger & verified run metrics
├── REPORT.md                     # Technical project report
└── FRONTEND_SPEC.md              # Full UI/UX & REST API specification
```

### REST API Endpoints
- `GET /api/v1/health` — Artifact readiness & active model names
- `GET /api/v1/summary` — Combined KPI summary for Home and Help & Trust views
- `GET /api/v1/traffic/routes` — All 13 Bangalore corridors with available replay dates/hours
- `GET /api/v1/traffic/replay?route_code=...&target_time=...&window=3d` — Historical moment replay, SHAP drivers & multi-model comparison
- `GET /api/v1/traffic/profile?route_code=...` — 7×24 usual travel-time heat strip
- `POST /api/v1/traffic/forecast` — Custom 1-hour forecast from user-supplied recent durations
- `GET /api/v1/crash/metadata` — Corridor bounds, verified codebook dropdowns & presets
- `POST /api/v1/crash/score` — Calibrated Fatal-risk score, risk band & SHAP factors
- `GET /api/v1/hotspots/{tag}` — Fixed 1-km bins, DBSCAN segments & permutation audit (`nh9` or `nh2`)

---

## Data Sources and Licences (Cite Both)

| Data | Source | Licence |
|---|---|---|
| Bangalore traffic (Google Maps travel-time estimates, 13 routes, 25 Sep 2025 to 2 Dec 2026) | Mahesh Shantaram (2026), https://github.com/thecont1/traffic-monitor-lizard, commit `fcdb9001d352b720491388d8c7b0cc2204f343f5`, downloaded 2 Dec 2026 | CC BY 4.0 (`data/raw/LICENSE_DATA.md`) |
| Highway crash records, NH-9 Pune–Solapur (2013–2018) and NH-2 Barwa-Adda–Panagarh (2015–2017 in file; record page notes 2015–2019) | Zenodo [10.5281/zenodo.7773156](https://doi.org/10.5281/zenodo.7773156), file `Accdataset_hk_PS_BAEL_Combined.csv` (md5 `df9dba0e687504a4f00082e35c89f8a2`); data from NHAI and IL&FS Engineering. Codebook verified against Zenodo [10.5281/zenodo.7879331](https://doi.org/10.5281/zenodo.7879331). | CC BY 4.0 |

Raw datasets are not committed to git (`data/` is git-ignored). Run `python -m citypulse.fetch_data` to download missing raw files automatically and verify SHA-256 / MD5 checksums.

---

## Local Setup & Quick Start

### 1. Run the Web App Immediately (Using Committed `artifacts/`)
Prebuilt model artifacts are included in `artifacts/`, so you can launch the full dashboard right after installing dependencies:

**Bash (Linux / macOS):**
```bash
git clone https://github.com/ghketan/CityPulseV.2.git
cd CityPulseV.2
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

**PowerShell (Windows):**
```powershell
git clone https://github.com/ghketan/CityPulseV.2.git
cd CityPulseV.2
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python run.py
```

Then open **`http://127.0.0.1:8000`** in your browser. (`python run.py --reload` enables auto-reload for development.)

### 2. Full End-to-End Reproduction (Data Fetch, Retraining & Tests)
```bash
export PYTHONPATH=backend                              # PowerShell: $env:PYTHONPATH="backend"
python -m citypulse.fetch_data                         # downloads raw files & verifies SHA-256 / MD5
python -m citypulse.train_traffic                      # ~2 min; writes artifacts/traffic_* & routes.csv
python -m citypulse.train_crash                        # writes crash models, calibration, SHAP & hotspots
python -m pytest -q                                    # 78 tests (leakage, splits, codebook, API & SPA)
ruff check backend tests run.py                        # static lint check
```

---

## Docker & Render Deployment

The repository includes a production [`Dockerfile`](Dockerfile) and [`render.yaml`](render.yaml) Blueprint targeting Render's free Docker web service:

```bash
docker build -t citypulse .
docker run --rm -p 10000:10000 citypulse
# Open http://127.0.0.1:10000
```

During the Linux Docker build, `python -m citypulse.train_crash --refit-only --download-if-missing` refits the scikit-learn crash severity bundle natively on Linux (preventing cross-OS tree-pickle ABI mismatches) and verifies that both `artifacts/traffic_model.joblib` and `artifacts/severity_model.joblib` load cleanly before the image is finalized.

---

## Main Limits (Read Before Presenting)

- **Travel-time source:** Traffic values are Google Maps estimates in whole minutes, not road-sensor measurements. Results apply only to these 13 Bangalore corridors.
- **Forecast horizon:** Because the dataset is predominantly hourly, the forecast horizon is **1 hour**, not 15–30 minutes.
- **Congestion thresholds:** Delay-index cutoffs (`1.3` and `1.7` against each route's 10th-percentile free-flow duration) are a design choice.
- **Uncertainty intervals:** Macro-F1 confidence intervals use a row bootstrap and are narrower than true time-correlated uncertainty; MAE intervals use whole-day blocks.
- **Explanations & operational boundary:** SHAP explains model behavior, not real-world causation. Nothing in this repository is live or operational.

---

## Further Documentation

- [`RESULTS.md`](RESULTS.md) — Complete acceptance ledger, confidence intervals, and test outputs
- [`REPORT.md`](REPORT.md) — Detailed technical report and figures (`docs/figures/`)
- [`FRONTEND_SPEC.md`](FRONTEND_SPEC.md) — Full UI specification and REST API contract
- [`backend/README.md`](backend/README.md) — Backend package module map
- [`PROCESS.md`](PROCESS.md) — Development process & AI-assistance disclosure
