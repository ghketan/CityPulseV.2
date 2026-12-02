# RESULTS.md (REV-003), acceptance ledger with real evidence

Environment: Python 3.12 (3.12.3 for traffic run, 3.12.10 for crash & clean-clone runs), packages pinned in `requirements.txt`. Seed 42. Date of runs: 2 Dec 2026.

## Executed checks
| Check | Command | Observed | Limit |
|---|---|---|---|
| Unit/integration tests (with real artifacts) | `PYTHONPATH=src;tests python -m pytest tests -q` | **28 passed, 0 failed, 0 skipped** (92.0 s) | Synthetic crash fixture tests plus real-data parsing, 1-km bin, and permutation tests; app tests render all 5 pages with real traffic + crash artifacts without exceptions (do not verify visual layout) |
| Clean-clone tests (no `artifacts/`, no `data/`) | Fresh copy of `src/`, `tests/`, `app/`, `README.md`, `requirements.txt`; `pytest tests -q` | **22 passed, 6 skipped, 0 failed** (95.5 s) | Same machine / venv; the 6 skips are the traffic-forecast prediction tests waiting on `artifacts/traffic_model.joblib`; app pages render unavailable states cleanly |
| Leakage test detects a leak | Injected `shift(-2)` into a rolling feature | `test_features_use_only_past_data` **failed** as it should; restored code, passes | One injected fault only |
| Traffic training | `python -m citypulse.train_traffic` | exit 0, ~199 s; run twice, **identical results** | Same machine |
| Crash training (real Zenodo CSV) | `python -m citypulse.train_crash` | exit 0; writes `artifacts/severity_results.json`, `severity_model.joblib`, `hotspots_{nh9,nh2}.csv`, `hotspots_bins_{nh9,nh2}.csv` | Historical data (2013–2018); two highway sections only |
| Data integrity | sha256 in `data/raw/CHECKSUMS.sha256` + Zenodo md5 `df9dba0e687504a4f00082e35c89f8a2` | verified | |

## REQ-001 Forecast (DONE on real data; horizon changed to 1 hour)
Reason for the change: median reading gap is 60 min; the 20-min rate exists only from Dec 2026 (~1,250 rows).
Final untouched block: last 56 days (target times after 2026-10-07 10:00), n = 17,327 forecasts, 13 routes. Features use only data up to the forecast time.

| Model | MAE, minutes (95% CI, day-block bootstrap) | Macro-F1, 3 congestion classes |
|---|---|---|
| Dummy (training mean) | 9.21 (8.93 to 9.49) | 0.305 |
| Persistence | 2.98 (2.79 to 3.16) | 0.766 |
| Same hour last week | 3.01 (2.63 to 3.44) | 0.797 |
| Typical by route/weekday/hour | 2.25 (2.00 to 2.53) | 0.846 |
| Ridge | 1.91 (1.82 to 2.01) | 0.862 |
| Random forest | 1.59 (1.51 to 1.67) | 0.890 |
| **LightGBM (served)** | **1.59 (1.51 to 1.66)** | **0.890** |

LightGBM vs persistence: -1.39 min (95% CI -1.54 to -1.24). LightGBM vs typical-by-hour: -0.67 min (95% CI -0.95 to -0.43). Both intervals exclude zero. Random Forest ties LightGBM on MAE (1.59 min) and macro-F1 (0.890), differing only slightly in RMSE (2.44 vs 2.40 min); LightGBM is served for practical reasons (smaller serialized model, faster inference, native TreeSHAP), not because it is clearly better.
Rolling-origin validation (4 folds of 28 days before the final block) agrees: LightGBM 1.52 vs persistence 3.04 vs typical 2.23 mean MAE.
Limits: targets are whole-minute Google estimates; one city; macro-F1 intervals are row-bootstrap and too narrow; class shares in the final block are 35% / 23% / 42% (free / moderate / heavy).
90% interval from a validation fold: -3.5 to +4.2 min; empirical coverage on the final block 90.0%.

## REQ-004 Explainability and calibration
- **Traffic**: global SHAP (mean |impact| on the served LightGBM) is in `artifacts/traffic_results.json`; current duration dominates, followed by the same hour yesterday and last week.
- **Crash Fatal-risk calibration, screening rule & SHAP (real data, binary Fatal vs rest; post-crash triage framing; n_train = 2,248 with 183 Fatal; n_test = 1,004 with 91 Fatal = 9.1% prevalence)**:
  - **Brier score (slightly better than baseline)**: uncalibrated `0.1185` → sigmoid-calibrated **`0.0794`** (95% row-bootstrap CI `0.0656` to `0.0930`) vs constant-prevalence baseline `0.0825`. Paired difference (calibrated − baseline) is **`-0.0031`** (95% row-bootstrap CI **`-0.0047` to `-0.0016`**). The margin over constant prevalence is small (and row-bootstrap CIs are too narrow because crashes cluster by place and time); the stronger calibration evidence is the **monotonically rising reliability quintiles** (200–201 test crashes per bin): predicted `4.8% / 5.9% / 7.0% / 8.7% / 13.0%` vs observed `3.5% / 5.5% / 7.5% / 10.4% / 18.4%`.
  - **Fatal screening alert rule** (calibrated F2 threshold `0.0757`, tuned on calibrated out-of-fold train predictions):
    - Recall: **58/91 = 63.7%** (Wilson 95% CI **53.5%–72.9%**).
    - Precision: **58/407 = 14.3%** (Wilson 95% CI **11.2%–18.0%**), flagging **40.5%** of all test crashes (**1.57× lift** over the 9.1% random baseline).
    - Interpretation: useful only as a **post-crash triage screening aid** to prioritize emergency response, not as a standalone predictor of fatality.
  - **Global SHAP (post-crash report features)** (`shap_global_mean_abs_fatal_risk` in `artifacts/severity_results.json`): `Nature_of_Accident_B1` (`0.0934`), `chainage_km` (`0.0488`), `Vehicle_Type_Involved_J_V1` (`0.0441`), `hour` (`0.0317`), `month` (`0.0238`). Because `Nature_of_Accident_B1` and vehicle types are only known after a crash is reported, this aligns with post-crash triage rather than crash prevention.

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
