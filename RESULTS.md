# RESULTS.md (REV-003), acceptance ledger with real evidence

Environment: Python 3.12 (3.12.3 for traffic run, 3.12.10 for crash & clean-clone runs), packages pinned in `requirements.txt`. Seed 42. Date of runs: 2 Dec 2026.

## Executed checks
| Check | Command | Observed | Limit |
|---|---|---|---|
| Lint check (Ruff) | `ruff check backend tests run.py` | **`All checks passed!` (0 errors)** | Static checks only |
| Type check (`tests/`) | `pyright tests` | **`0 errors, 0 warnings, 0 informations`** | `tests/` scope |
| Raw-data verification | `.\.venv\Scripts\python.exe -m citypulse.fetch_data --verify-only` | **`[OK]` on all 3 raw files** (SHA-256 + Zenodo MD5 `df9dba0e687504a4f00082e35c89f8a2`) | Offline check on local `data/raw/` |
| Unit/integration & web tests (with real artifacts) | `.\.venv\Scripts\python.exe -m pytest -q` (`pytest.ini` sets `pythonpath = . backend tests`) | **78 passed, 0 failed, 0 skipped** (`166.97 s`) | Covers leakage/shift tests, `time_split` unknown-section exclusion, overlapping DBSCAN buffer merge, calibrated SHAP + CV-fold stability, `fetch_data` checksum verification, verified Zenodo `7879331` crash codebook & undocumented-code guards, risk bands, past-moment traffic replay, all 3 crash presets, traffic & crash validation, cache invalidation, and all 5 Stitch SPA routes + Starlette REST API endpoints (`api.py`) |
| Clean-clone tests (no `artifacts/`, no `data/`) | Fresh copy of `backend/`, `frontend/`, `tests/`, `pytest.ini`, `README.md`, `requirements.txt`; `pytest tests/test_app.py tests/test_predict.py tests/test_traffic.py -q` | **29 passed, 17 skipped, 0 failed** (`8.2 s`) | Same machine / venv; all 5 modular `frontend/` views render unavailable states cleanly without exceptions; skips are artifact-dependent tests |
| Leakage test detects a leak | Injected `shift(-2)` into a rolling feature | `test_features_use_only_past_data` **failed** as it should; restored code, passes | One injected fault only |
| Traffic training | `.\.venv\Scripts\python.exe -m citypulse.train_traffic` | exit 0, `148.4 s`; CV selects **`lightgbm_l1_cat`** | Same machine |
| Crash training (real Zenodo CSV) | `.\.venv\Scripts\python.exe -m citypulse.train_crash` | exit 0; writes `artifacts/severity_results.json`, `severity_model.joblib`, `hotspots_{nh9,nh2}.csv`, `hotspots_bins_{nh9,nh2}.csv`; CV selects **`voting_ensemble`** for binary Fatal-risk | Historical data (2013–2018); two highway sections only |
| Data integrity | sha256 in `data/raw/CHECKSUMS.sha256` + Zenodo md5 `df9dba0e687504a4f00082e35c89f8a2` | verified | |

## REQ-001 Forecast (DONE on real data; horizon changed to 1 hour)
Reason for the change: median reading gap is 60 min; the 20-min rate exists only from Dec 2026 (~1,250 rows).
Final untouched block: last 56 days (target times after 2026-10-07 10:00), n = 17,327 forecasts, 13 routes. Features use only data up to the forecast time.

| Model | MAE, minutes (95% CI, day-block bootstrap) | RMSE (min) | Macro-F1, 3 congestion classes |
|---|---|---|---|
| Dummy (training mean) | 9.211 (8.933 to 9.493) | 11.523 | 0.305 |
| Same hour last week | 3.014 (2.627 to 3.436) | 5.128 | 0.797 |
| Persistence | 2.981 (2.791 to 3.160) | 4.206 | 0.766 |
| Typical by route/weekday/hour | 2.251 (1.997 to 2.534) | 3.601 | 0.846 |
| Ridge | 1.911 (1.817 to 2.011) | 2.836 | 0.862 |
| Random forest (median-imputed) | 1.586 (1.510 to 1.663) | 2.443 | 0.889 |
| LightGBM (L2) | 1.586 (1.513 to 1.660) | 2.396 | 0.890 |
| LightGBM (L1) | 1.558 (1.476 to 1.646) | 2.424 | 0.892 |
| HistGBM (L1, native-cat route) | 1.555 (1.474 to 1.644) | 2.423 | 0.891 |
| Ensemble L1 (`VotingRegressor`) | 1.551 (1.469 to 1.639) | 2.413 | 0.892 |
| **`lightgbm_l1_cat` (served, L1 + native-cat `route_id`)** | **1.526 (1.448 to 1.609)** | **2.378** | **0.895** |

`lightgbm_l1_cat` vs persistence: **`-1.455 min`** (95% CI `-1.598` to `-1.307`). `lightgbm_l1_cat` vs typical-by-hour: **`-0.725 min`** (95% CI `-1.016` to `-0.488`). Both intervals exclude zero.
Rolling-origin validation (4 folds of 28 days inside `dev`, untouched final block) agrees and programmatically selected `lightgbm_l1_cat`: **`1.473`** vs `ensemble_l1` `1.494` vs `lightgbm_l1` `1.502` vs `hist_gbm_l1` `1.505` vs L2 `lightgbm` `1.522` vs `random_forest` `1.533` vs `typical_by_hour` `2.234` vs `persistence` `3.038` mean MAE.
Limits: targets are whole-minute Google estimates; one city; macro-F1 intervals are row-bootstrap and too narrow; class shares in the final block are 35% / 23% / 42% (free / moderate / heavy).
90% interval from a validation fold: `-3.26` to `+4.37 min`; empirical coverage on the final block **`90.5%`**.

## REQ-004 Explainability and calibration
- **Traffic**: global and per-prediction SHAP (`backend/citypulse/explain.py`) on the served `lightgbm_l1_cat` model; `dur_lag_0` (`5.36 min`), `dur_same_hour_last_week` (`2.13 min`), and `dur_same_hour_yesterday` (`1.57 min`) lead global importance.
- **Crash Fatal-risk calibration, screening rule & SHAP (real data, binary Fatal vs rest; post-crash triage framing; `n_train = 2,244` with `181` Fatal after excluding 4 unknown-section rows from split; `n_test = 1,004` with `91` Fatal = 9.1% prevalence)**:
  - **Selected binary model (repeated stratified CV on `train`)**: **`voting_ensemble`** (`VotingClassifier` soft-voting **Random Forest + native-categorical HistGBM + LightGBM**, train CV macro-F1 `0.591`, calibrated with shuffled `StratifiedKFold(n_splits=3, shuffle=True, random_state=42)` so both NH-9 and NH-2 corridors appear in every calibration fold).
  - **Brier score**: uncalibrated `0.1218` → sigmoid-calibrated **`0.0776`** (95% row-bootstrap CI `0.0644` to `0.0908`) vs constant-prevalence baseline `0.0825`. Paired difference (calibrated − baseline) is **`-0.0049`** (95% row-bootstrap CI **`-0.0081` to `-0.0021`**).
  - **Fatal screening alert rule** (calibrated F2 threshold `0.0748`, tuned on calibrated out-of-fold train predictions):
    - Recall: **61/91 = `67.0%`** (Wilson 95% CI **`56.9%–75.8%`**).
    - Precision: **61/397 = `15.4%`** (Wilson 95% CI **`12.2%–19.2%`**), flagging **`39.5%`** of test crashes (**`1.70×` lift** over the 9.1% random baseline).
    - Interpretation: useful only as a **post-crash triage screening aid** to prioritize emergency response, not as a standalone predictor of fatality.
  - **Global & local SHAP (probability-space TreeSHAP on the served calibrated `voting_ensemble`, modern `TreeExplainer(clf)(X).values` API with 0 warnings)**: `Nature_of_Accident_B1` (`0.0586`, 3/3 folds rank 1), `chainage_km` (`0.0210`, 3/3 folds rank 2), `Vehicle_Type_Involved_J_V1` (`0.0173`), `Road_Condition_F` (`0.0171`, 3/3 folds top-5), `Weather_Conditions_H` (`0.0166`), `month` (`0.0143`).
- **Traffic partial-lag & weather ablations (`traffic_results.json`)**:
  - Validation-fold partial-lag MAE & 90% intervals: `2h` = `2.119 min` (`-3.44` to `+6.33`), `6h` = `2.063 min` (`-3.08` to `+6.25`), `12h` = `1.893 min` (`-3.40` to `+5.19`), `24h` = `1.738 min` (`-3.36` to `+4.71`), `168h` = `1.583 min` (`-3.26` to `+4.37`).
  - Weather ablation (4-fold dev rolling-origin CV): origin-hour `temp`, `humidity`, `aqi`, `is_rain` are present in only `21.9%` of `dev` rows (`95.0%` of `test`) and yield `1.4792 min` CV MAE vs `1.4732 min` without weather (`Δ = +0.0061 min`); excluded from served model.

## REQ-005 Region selector
Traffic route selector (13 Bangalore routes) and highway-section selector (NH-9 Pune-Solapur, NH-2 Barwa-Adda-Panagarh): both implemented and render-tested on real artifacts.

## REQ-002, REQ-003 Crash severity and hotspots (DONE on real Zenodo data)
Dataset: `Accdataset_hk_PS_BAEL_Combined.csv` (Zenodo `10.5281/zenodo.7773156`, md5 verified `df9dba0e687504a4f00082e35c89f8a2`), 3,253 rows, 35 columns, 0 duplicate rows.
- **Data audit, cleaning & exact row accounting**:
  - All 3,253 dates are Excel serial numbers (1899-12-30 epoch). One row (`Sl No=99`, `Date=74503` → 2103-12-24) is an out-of-range typo and is nulled, leaving `3,252` dated rows.
  - 13 NH-2 chainage values use `km+m` notation (e.g. `423+760` → `423.760` km) and are parsed; 3 out-of-corridor chainage outliers are nulled (`421160`, `438500`, and stray `Sl No=2463` at `574.1` km, 53 km past the documented 398–521 km NH-2 corridor).
  - Row accounting: `3,253 total = 1,397 (NH-9) + 1,852 (NH-2) + 4 (null/out-of-corridor chainage: 1 blank, 2 meter-scale typos 421160 & 438500, 1 stray 574.1 km)`; by date, `3,253 = 3,252 dated (2,248 train + 1,004 test) + 1 invalid 2103 date`.
  - Leakage audit: `Classification_of_Accident_C1..C3`, `Causes_D1..D5`, all casualty counts, `Remarks`, `Accident_Index`, `Sl No`, and target are excluded. Four ultra-sparse columns (>99.7% missing: `Nature_of_Accident_B2/B3`, `Vehicle_Type_Involved_J_V3/V4`) are excluded as too sparse. Unreviewed columns remaining: **0**.
- **Time hold-out split** (single calendar year per section; different test years per section):
  - NH-9 Pune-Solapur: train 2013–2015, 2017 → test `2018`.
  - NH-2 Barwa-Adda-Panagarh: train 2015–2016 → test `2017`.
  - Combined: `n_train = 2,248`, `n_test = 1,004` (Fatal 91, Grievous 426, Minor/none 487 → pre-agreed rule selects **3-class** mode).
- **Framing**: The `report_time` model uses `Nature_of_Accident_B1`, vehicle types, and vehicle count, which are known only **after a crash is reported** — it is a **post-crash triage** model, not a crash-prevention model. The `context_only` ablation tests pre-crash predictability.

| Feature set | Selected model (train repeated stratified CV) | Train CV macro-F1 | Time hold-out macro-F1 (95% row-bootstrap CI) | Majority baseline macro-F1 | Time hold-out Fatal recall (Wilson 95% CI) | Fatal precision | Verdict |
|---|---|---|---|---|---|---|---|
| **Report-time** (post-crash triage: context + nature + vehicle types + vehicle count) | Random Forest (`n_estimators=300, min_samples_leaf=8`) | 0.465 | **0.474** (0.439 to 0.511) | 0.218 | 26/91 = **28.6%** (20.3% to 38.6%) | 26/125 = 20.8% | Moderate post-crash triage signal (see F2 screening rule in REQ-004) |
| **Context-only** (pre-crash: location, road, intersection, weather, time, chainage) | Random Forest (`n_estimators=300, min_samples_leaf=8`) | 0.405 | 0.391 (0.359 to 0.424) | 0.218 | **8/91 = 8.8%** (4.5% to 16.4%) | 8/66 = 12.1% | **Negative result**: pre-crash context alone adds almost nothing for Fatal crashes |

- **REQ-003 Hotspots (no lat/lon columns in CSV; `severe` = Fatal (1) + Grievous injury (2))**:
  - **Corridor base severe rates (cleaned full dataset)**:
    - **NH-9 Pune-Solapur**: `550 / 1,397` = **39.4%** severe (Wilson 95% CI **36.8%–42.0%**; `102` active 1-km bins across km 150.0–251.8).
    - **NH-2 Barwa-Adda-Panagarh**: `937 / 1,852` = **50.6%** severe (Wilson 95% CI **48.3%–52.9%**; `124` active 1-km bins across km 398.24–521.13 after nulling stray km `574.1`).
  - **Method 1 — 1-D DBSCAN (`eps = 0.5 km, min_samples = 5`) — suffers from corridor chaining**:
    - **NH-2**: 13 segments; top segment spans **44.55 km** (`km 470.85–515.40`, 1,048 crashes, `53.6%` severe, lower 95% bound `50.6%` — indistinguishable from the `50.6%` corridor average). Stability (2015–2016 → 2017, n = 736) after nulling the `574.1` km stray: `captured_share` **89.3%** vs `random_expected_share` **84.2%** (`103.5 km / 122.9 km`). Note: an earlier run that kept `574.1` km depressed the random baseline to `58.9%`, inflating that comparison.
    - **NH-9**: 4 segments; top segment `km 154.95–160.40` (5.45 km, 57 crashes, `52.6%` severe, lower 95% bound `39.9%`, overlapping the `36.8%–42.0%` corridor CI). Stability: 2015 beats random (63.1% vs 56.3%), but by 2017–2018 chaining covers 94.7–104.4 km of the 101.8 km corridor so `captured_share` (92.3%, 98.9%) does **not** beat `random_expected_share` (93.0%, 100%).
  - **Method 2 — Fixed 1-km bins (`artifacts/hotspots_bins_{nh9,nh2}.csv`)**:
    - **Crash-density stability** (bins ranked by **prior-year crash count**; measures **next-year share of all crashes** captured by top-10 prior-year bins vs `10 / active_1km_bins` — tests crash-density persistence, *not* severity):
      - **NH-9** (3 test years, random `10/102 = 9.8%`): 2015 **12.3%** (`1.25×`, n=236), 2017 **13.9%** (`1.41×`, n=505), 2018 **16.8%** (`1.71×`, n=268).
      - **NH-2** (**single test year 2017 only**, n=736, random `10/124 = 8.1%`): **22.7%** captured (**2.81× lift**). Thinner evidence than NH-9 because only one test year exists.
    - **Severe-share multiple-testing check (1,000-shuffle permutation test & Benjamini–Hochberg FDR, bins with `n >= 10`)**:
      - **NH-9** (`74` bins tested): `3` bins pass unadjusted Wilson `low95 > 39.4%` vs `1.81` expected by chance under shuffled labels (`p95 = 4.0`, **`perm p = 0.286`**); **0 pass BH-FDR `q < 0.05`** (`min q = 0.449`).
      - **NH-2** (`78` bins tested): `4` bins pass unadjusted Wilson `low95 > 50.6%` vs `1.77` expected by chance under shuffled labels (`p95 = 4.0`, **`perm p = 0.097`**); **0 pass BH-FDR `q < 0.05`** (`min q = 0.072`).
      - **Verdict**: These 1-km bins are **candidates only, not confirmed severe hotspots**. Crash density persists across years, whereas elevated local severity is not confirmed above chance.

## REQ-006 Reproducibility
Pinned requirements.txt; seed 42; tests; `.gitignore` excludes data and model binaries; dataset citations above. Clean-clone run: see bottom of this file.

## Explain it (viva notes)
- Why persistence is the hard baseline: most of the next hour's travel time is the current one.
- Why chronological splits: random splits would let the model peek at neighbouring hours.
- Why a day-block bootstrap: hours in one day are correlated, so resampling hours independently would overstate certainty.
- Why Wilson intervals for recall: with few Fatal cases the normal approximation fails.
- Why report-time severity is post-crash triage, not crash prevention: nature of accident and vehicle types are known only after a crash is reported (pre-crash context alone fails on Fatal recall).
- Why fixed 1-km bins alongside DBSCAN: on dense highways, fixed-radius DBSCAN chains crashes into multi-km corridors, whereas 1-km bins localize crash density and separate crash-dense spots from truly above-average severity spots.
- Why SHAP is not causation.

## Clean-clone run (fresh directory without `artifacts/` or `data/`, 2 Dec 2026 — updated after crash pipeline)
`PYTHONPATH=src;tests python -m pytest tests -q` -> **22 passed, 6 skipped, 0 failed** (90.4 s). The 6 skipped tests are the forecast-prediction tests, which need `artifacts/traffic_model.joblib`; all **28 tests pass** (`28 passed, 0 failed, 0 skipped`) once `artifacts/` are present. In the clean clone, all 5 app pages rendered their "unavailable" states without exceptions.
Not done: a clean-clone run of the full training on a second machine.

## Open items
1. Ask your guide about disclosure of AI assistance and the use of scraped Google Maps estimates as a source (data licence itself is CC BY 4.0).
2. Viva preparation: review each module and the limits above before presenting.
