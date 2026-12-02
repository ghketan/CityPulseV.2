# CityPulse Frontend (`frontend/`)

Modular Streamlit dashboard displaying saved artifacts from `artifacts/` and calling validated inference functions in `backend/citypulse/predict.py`.

## File Map
- `app.py` — Main Streamlit entry point & sidebar router (`streamlit run frontend/app.py`)
- `config.py` — Page registry, highway corridor km bounds, day-of-week labels, disclaimers
- `loaders.py` — Cached UTF-8 JSON/CSV/joblib loaders and duration input parser
- `components.py` — Reusable notices and Altair visualizations (local SHAP bar chart, calibration curve, 1-km corridor strip chart, confusion matrix)
- `views/` — One focused module per dashboard screen:
  - `overview.py` — Dataset summaries, served models, citations, leakage audit summary, limits
  - `congestion.py` — 13-route Bangalore historical replay, interactive 1h forecast + local SHAP
  - `severity.py` — Corridor-bounded post-crash triage form, binary & 3-class probabilities, local SHAP, calibration
  - `hotspots.py` — Highway section selector, 1-km strip chart, permutation/BH-FDR check, DBSCAN comparison
  - `evaluation.py` — Traffic hold-out + rolling CV, crash hold-out + confusion matrices + reliability curve

## Running the Dashboard (PowerShell)
```powershell
cd D:\Projects\CityPulseV.2\CityPulseV.2
.\.venv\Scripts\python.exe run.py --check   # verify backend attachment
.\.venv\Scripts\python.exe run.py           # start dashboard on http://localhost:8501
```
