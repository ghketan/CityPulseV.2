# CityPulse Backend (`backend/citypulse/`)

All data processing, feature engineering, model training, explainability, verified codebook labels, and validated inference code lives in `backend/citypulse/`. Frontend design & integration requirements are documented in `../FRONTEND_SPEC.md`.

## Module Map

### Shared Core & Inference
- `paths.py` — Project paths (`ROOT`, `RAW`, `ARTIFACTS`) and global `SEED = 42`
- `fetch_data.py` — Automated raw-dataset fetch & SHA-256 / Zenodo MD5 verification CLI (`--verify-only`, `--force`)
- `splits.py` — Chronological `final_split` and expanding-window `rolling_origin_folds`
- `evaluation.py` — MAE, RMSE, macro-F1, congestion classes, day-block & row bootstraps, Wilson intervals
- `explain.py` — Global and per-prediction SHAP (`TreeExplainer` / `LinearExplainer` / `CalibratedClassifierCV`) + reliability binning
- `predict.py` — Validated inference API (`forecast_traffic`, `predict_fatal_risk`, `parse_durations_input`)
- `service.py` — Typed backend facade attaching `frontend/` to `backend/citypulse/` (artifact paths, health checks, predictions)

### Traffic Forecasting Pipeline (Bangalore, 13 routes)
- `traffic_data.py` — Load, clean (`<= 120 km/h`), hourly snapping, quality report
- `traffic_features.py` — Strictly past-looking lag, rolling, and cyclical calendar features (`HORIZON = 1`)
- `train_traffic.py` — Rolling-origin CV across Ridge, Random Forest, LightGBM (L2 & L1), and HistGBM (L1); writes `artifacts/traffic_*` and `artifacts/routes.csv`

### Crash Severity & Hotspots Pipeline (NH-9 & NH-2)
- `crash_data.py` — Load Zenodo CSV, Excel date & `km+m` chainage parsing, leakage/column audit
- `severity.py` — `report_time` vs `context_only` feature sets, per-section latest-year split, model factories (`logreg`, `random_forest`, `hist_gbm`, `lightgbm`)
- `hotspots.py` — Corridor baselines, fixed 1-km bins, 1-D DBSCAN, year-forward stability, permutation & BH-FDR tests
- `train_crash.py` — End-to-end crash severity, calibrated Fatal-risk triage, and hotspot analysis; writes `artifacts/severity_*` and `artifacts/hotspots_*`

## Running Backend Commands (PowerShell)
```powershell
$env:PYTHONPATH = "backend"
.\.venv\Scripts\python.exe -m citypulse.train_traffic
.\.venv\Scripts\python.exe -m citypulse.train_crash
.\.venv\Scripts\python.exe -m pytest -q
```
