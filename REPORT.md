# CityPulse — Technical Project Report

**Explainable Analytics for 1-Hour Urban Travel-Time Forecasting and Post-Crash Highway Severity Triage & Hotspot Analysis**

- **Date:** 2 December 2026
- **Scope:** Academic demonstration on historical data only — **not** an operational or live system.
- **Dataset boundary:** The two analytical pipelines use **unrelated datasets** (Bangalore city routes vs. two Indian national-highway sections). No claim links Bangalore traffic conditions to NH-9/NH-2 crash outcomes.
- **Process & Disclosure:** See [PROCESS.md](PROCESS.md) for the factual AI-assistance log and Section 8 for open items requiring guide confirmation.

---

## 1. Executive Summary

CityPulse implements two reproducible, leakage-audited analytical pipelines served through a 5-page Streamlit dashboard ([app/streamlit_app.py](app/streamlit_app.py)):

1. **1-Hour-Ahead Travel-Time Forecasting (REQ-001, Bangalore, 13 routes):** On an untouched final 56-day test block (`n = 17,327` hourly forecasts), LightGBM achieves **1.59 min MAE** (95% day-block bootstrap CI `1.51–1.66`), **2.40 min RMSE**, and **0.890 macro-F1** across 3 congestion classes — beating persistence (`2.98 min`) by **1.39 min** (95% CI `-1.54` to `-1.24`) and typical-by-hour (`2.25 min`) by **0.67 min** (95% CI `-0.95` to `-0.43`). Random Forest ties LightGBM on MAE (`1.59 min`) and macro-F1 (`0.890`, RMSE `2.44 min`); LightGBM is served for practical reasons (smaller model file, faster inference, fast native TreeSHAP), not because it is clearly more accurate than Random Forest. A validation-derived 90% prediction interval (`-3.52` to `+4.17 min`) achieves **90.0%** empirical test coverage.
2. **Post-Crash Highway Severity Triage, Calibration & Screening (REQ-002 & REQ-004, NH-9 & NH-2):** On a single-year time hold-out per highway (`n_train = 2,248`; `n_test = 1,004` containing **91 Fatal** crashes — a modest rare-class sample with wide intervals), a Random Forest using **report-time features** (known only after a crash is reported) reaches **0.474 macro-F1** (95% row-bootstrap CI `0.439–0.511`) vs. majority baseline `0.218`, with 3-class Fatal recall **26/91 = 28.6%** (Wilson 95% CI **20.3%–38.6%**). A **context-only** (pre-crash) ablation yields Fatal recall **8/91 = 8.8%** (Wilson 95% CI **4.5%–16.4%**) — a **negative result**. Sigmoid calibration produces Brier **`0.0794`**, **slightly better than** the constant-prevalence baseline `0.0825` (paired diff `-0.0031`, 95% row-bootstrap CI `-0.0047` to `-0.0016`), supported mainly by monotonically rising reliability quintiles (`4.8% → 13.0%` predicted vs. `3.5% → 18.4%` observed). At the calibrated F2 threshold (`0.0757`), the alert rule catches **58/91 = 63.7%** Fatal crashes (Wilson 95% CI **53.5%–72.9%**) at **14.3% precision** (`58/407`, Wilson 95% CI **11.2%–18.0%**), flagging `40.5%` of test crashes (**1.57× lift** over random) — useful only as a **post-crash screening aid**, not a standalone predictor.
3. **Highway Crash Hotspots (REQ-003, NH-9 & NH-2):** Fixed-radius **1-D DBSCAN** (`eps = 0.5 km`) chains crashes into corridor-wide blocks (up to `44.55 km` on NH-2) whose severe share (`Fatal + Grievous`) matches full-corridor averages (`50.6%` NH-2, `39.4%` NH-9), and after nulling a stray `574.1` km outlier, NH-2 DBSCAN covers `84.2%` of the corridor (`89.3%` captured vs. `84.2%` random). Comparing against **fixed 1-km bins** shows two separate findings: (a) **crash density** persists across years when bins are ranked by prior-year crash count (top-10 bins capture **1.25×–1.71×** random share across 3 test years on NH-9 and **2.81×** on NH-2's single test year `2017`); (b) **crash severity** does **not** clearly exceed corridor averages in localized bins after multiple-testing correction — 3 NH-9 bins and 4 NH-2 bins pass unadjusted Wilson lower bounds (`n >= 10`), but **0 bins pass Benjamini–Hochberg FDR (`q < 0.05`)** and permutation tests (`1,000` label shuffles) give `p = 0.286` (NH-9) and `p = 0.097` (NH-2), making them **candidate bins**, not confirmed severe hotspots.
4. **Verification (REQ-006):** **28/28 tests pass** with real artifacts (`92.0 s`), and **22 passed, 6 skipped, 0 failed** (`95.5 s`) in a fresh clean-clone run without `artifacts/` or `data/`.

---

## 2. System Architecture

```mermaid
flowchart LR
    subgraph Traffic["Engine 1: Bangalore Travel-Time Forecast"]
        T1["data/raw/csv-traffic-bangalore.csv<br/>124,468 rows, 13 routes"] --> T2["traffic_data.py<br/>Clean & hourly grid"]
        T2 --> T3["traffic_features.py<br/>Past-only lags & rolling stats"]
        T3 --> T4["train_traffic.py<br/>Rolling-origin CV + 56d hold-out<br/>LightGBM + SHAP + 90% PI"]
        T4 --> TA["artifacts/traffic_model.joblib<br/>traffic_results.json<br/>traffic_test_predictions.csv"]
    end

    subgraph Crash["Engine 2: Highway Post-Crash Triage & Hotspots"]
        C1["data/raw/Accdataset_hk_PS_BAEL_Combined.csv<br/>3,253 rows, NH-9 & NH-2"] --> C2["crash_data.py<br/>Excel dates, km+m, corridor bounds,<br/>leakage audit (0 unreviewed)"]
        C2 --> C3["severity.py + train_crash.py<br/>Per-section year hold-out<br/>RF + Sigmoid Cal + F2 + SHAP"]
        C2 --> C4["hotspots.py<br/>Corridor baseline + Fixed 1-km bins<br/>+ Permutation/FDR + 1-D DBSCAN"]
        C3 --> CA["artifacts/severity_model.joblib<br/>severity_results.json"]
        C4 --> CB["artifacts/hotspots_*.csv<br/>hotspots_bins_*.csv"]
    end

    TA --> APP["app/streamlit_app.py<br/>5 Pages (Saved Artifacts Only)"]
    CA --> APP
    CB --> APP
```

---

## 3. Data Citations, Licences & Quality Audits

### 3.1 Required CC BY 4.0 Data Citations
1. **Bangalore Traffic Dataset:** Mahesh Shantaram (2026), *Bangalore Traffic dataset*, GitHub repository `https://github.com/thecont1/traffic-monitor-lizard`, pinned commit `fcdb9001d352b720491388d8c7b0cc2204f343f5`, downloaded 2 December 2026. Licensed under **CC BY 4.0** (full licence text in `data/raw/LICENSE_DATA.md`; SHA-256 recorded in `data/raw/CHECKSUMS.sha256`).
2. **Indian National Highway Crash Dataset:** Zenodo record `10.5281/zenodo.7773156`, file `Accdataset_hk_PS_BAEL_Combined.csv` (MD5 verified `df9dba0e687504a4f00082e35c89f8a2`; SHA-256 recorded in `data/raw/CHECKSUMS.sha256`). Underlying crash records credited to **National Highways Authority of India (NHAI)** and **IL&FS Engineering** (NH-9 Pune–Solapur 2013–2018; NH-2 Barwa–Adda–Panagarh 2015–2017 in file). Licensed under **CC BY 4.0**.

### 3.2 Traffic Data Audit (`src/citypulse/traffic_data.py`)
- **Horizon adjustment (REQ-001):** Median reading gap is **60 minutes** (20-minute polling began only in Dec 2026, ~1,250 rows), so forecasts target **1 hour ahead** rather than 15–30 minutes.
- **Cleaning & missingness:** 1 implausible-speed row removed (`124,468 → 124,467` rows); resampled hourly grid has `134,659` route-hours with `13.5%` missing slots (`40` gaps > 6h; longest gap `437.4 h`). Weather fields are `70.9%` missing and excluded.

### 3.3 Crash Data Audit & Row Accounting (`src/citypulse/crash_data.py`)
Inspecting the 3,253-row, 35-column Zenodo file revealed five data-quality issues now handled explicitly in code and verified by regression tests:
1. **Excel serial dates:** All 3,253 `Date` entries are Excel serial day numbers (`1899-12-30` epoch, verified against `Day_of_Week` and `Accident_Index`). Hybrid parsing supports both Excel serials and `DD/MM/YYYY` strings.
2. **Year `2103` typo:** Row 99 (`Sl No = 99`, `Date = 74503` → `2103-12-24`) is nulled (`dates_out_of_range_nulled = 1`), leaving `3,252` dated rows.
3. **`km+m` chainage notation & out-of-corridor outliers:** 13 NH-2 rows using `km+m` strings (e.g., `423+760` → `423.760` km) are parsed accurately. Three out-of-corridor outliers are nulled (`chainage_out_of_range_nulled = 3`): two meter-scale typos (`421160`, `438500`) and one stray record (`Sl No = 2463`, `574.1` km, 53 km past the documented 398–521 km NH-2 section, recorded between `497.7` and `481.85` km on the same day).
4. **Exact row accounting (all 3,253 rows accounted for):** By section, `3,253 = 1,397 (NH-9) + 1,852 (NH-2) + 4 (null/out-of-corridor chainage: 1 blank entry, 2 meter-scale typos 421160 & 438500, and 1 stray 574.1 km)`. By date, `3,253 = 3,252 dated rows (2,248 train + 1,004 test) + 1 invalid 2103 date`.
5. **Leakage & sparse-column audit (0 unreviewed columns):** Post-incident/outcome columns (`Classification_of_Accident_C1..C3`, `Causes_D1..D5`, all 5 `Number_of_Casualties_*` fields, `Remarks`, `Accident_Index`, `Sl No`, target) are excluded; 4 ultra-sparse columns (>99.7% missing: `Nature_of_Accident_B2/B3`, `Vehicle_Type_Involved_J_V3/V4`) are logged under `excluded_too_sparse`. **Unreviewed columns remaining: 0.**

---

## 4. Engine 1: 1-Hour Traffic Forecasting (REQ-001 & REQ-004)

- **Splits:** Development (`n = 86,232`, tuned via 4 rolling-origin 28-day folds) vs. untouched final 56-day test block (`target_time > 2026-10-07 10:00`, `n = 17,327`, 13 routes).
- **Intervals:** MAE 95% CIs use a **whole-day block bootstrap** (`1,000` resamples) to account for within-day autocorrelation; macro-F1 intervals use row resampling and are too narrow (lower bounds on uncertainty).

| Model | MAE, min (95% day-block CI) | RMSE (min) | Paired MAE Diff vs Persistence (95% CI) | Macro-F1 (3 classes) |
|---|---:|---:|---:|---:|
| Dummy (training mean) | 9.21 (8.93 – 9.49) | 11.52 | +6.23 (+6.10 to +6.37) | 0.305 |
| Same hour last week | 3.01 (2.63 – 3.44) | 5.13 | +0.03 (-0.39 to +0.50) | 0.797 |
| Persistence (next hour = now) | 2.98 (2.79 – 3.16) | 4.21 | 0.00 (ref) | 0.766 |
| Typical by route / weekday / hour | 2.25 (2.00 – 2.53) | 3.60 | -0.73 (-1.06 to -0.32) | 0.846 |
| Ridge (`alpha = 10.0`) | 1.91 (1.82 – 2.01) | 2.84 | -1.07 (-1.22 to -0.92) | 0.862 |
| Random Forest | 1.59 (1.51 – 1.67) | 2.44 | -1.39 (-1.54 to -1.24) | 0.890 |
| **LightGBM (served, 400 trees, 31 leaves)** | **1.59 (1.51 – 1.66)** | **2.40** | **-1.39 (-1.54 to -1.24)** | **0.890** |

- **LightGBM vs. Random Forest:** Both tie on MAE (`1.59 min`) and macro-F1 (`0.890`), differing slightly in RMSE (`2.40` vs. `2.44 min`). LightGBM is served for practical deployment reasons (smaller model artifact, faster inference, native TreeSHAP), not because it is clearly superior in accuracy.
- **LightGBM vs. typical-by-hour:** `-0.67 min` (95% day-block CI `-0.95` to `-0.43`, excludes zero). Rolling-origin CV agrees (`1.52` vs. `2.23` typical vs. `3.04` persistence).
- **90% empirical interval:** `-3.52` to `+4.17 min` from validation residuals; **90.0%** (`0.8998`) test coverage.
- **Global SHAP:** `dur_lag_0` (`6.15 min`) dominates, followed by `dur_same_hour_yesterday` (`1.67`), `dur_same_hour_last_week` (`1.46`), and `target_hour_cos` (`1.14`).

![Traffic MAE comparison and LightGBM Global SHAP](docs/figures/fig1_traffic_mae_and_shap.png)

---

## 5. Engine 2A: Post-Crash Severity Triage, Calibration & Screening (REQ-002 & REQ-004)

- **Framing:** `Nature_of_Accident_B1`, vehicle types, and vehicle count are known only **after a crash is reported**, so the `report_time` model is framed as **post-crash emergency triage / severity screening**, not crash prevention.
- **Split:** Latest calendar year per section (NH-9 test `2018`; NH-2 test `2017`): `n_train = 2,248` (`183` Fatal), `n_test = 1,004` (`91` Fatal, `426` Grievous, `487` Minor/none → **3-class** mode).

| Feature Set | Selected Model (5×2 Stratified CV) | Train CV Macro-F1 | Hold-Out Macro-F1 (95% Row-Bootstrap CI) | Majority Baseline | Hold-Out Fatal Recall (Wilson 95% CI) | Fatal Precision | Verdict |
|---|---|---:|---:|---:|---:|---:|---|
| **Report-time** (post-crash triage) | Random Forest (`n=300, min_leaf=8`) | 0.465 | **0.474** (0.439 – 0.511) | 0.218 | 26/91 = **28.6%** (20.3% – 38.6%) | 26/125 = 20.8% | Moderate post-crash triage signal |
| **Context-only** (pre-crash) | Random Forest (`n=300, min_leaf=8`) | 0.405 | 0.391 (0.359 – 0.424) | 0.218 | **8/91 = 8.8%** (4.5% – 16.4%) | 8/66 = 12.1% | **Negative result**: pre-crash context adds almost nothing for Fatal crashes |

### Calibration, Screening Alert Rule & SHAP (Binary Fatal vs. Rest)
- **Sigmoid (Platt) calibration:** Brier score moves from `0.1185` (uncalibrated balanced RF) to **`0.0794`** (95% row-bootstrap CI `0.0656–0.0930`), **slightly better than** the constant-prevalence baseline `0.0825` (paired diff **`-0.0031`**, 95% row-bootstrap CI **`-0.0047` to `-0.0016`**). The margin is small and row-bootstrap CIs are too narrow; the stronger evidence is the **monotonically rising reliability quintiles** (`200–201` crashes/bin): predicted `4.8% / 5.9% / 7.0% / 8.7% / 13.0%` vs. observed `3.5% / 5.5% / 7.5% / 10.4% / 18.4%`.
- **Screening alert rule (calibrated F2 threshold `0.0757`):**
  - Recall: **58/91 = 63.7%** (Wilson 95% CI **53.5%–72.9%**)
  - Precision: **58/407 = 14.3%** (Wilson 95% CI **11.2%–18.0%**), flagging **40.5%** of test crashes (**1.57× lift** over random `9.1%` Fatal prevalence).
  - Role: Useful as a **post-crash screening aid** to prioritize dispatch review, not as a standalone fatality predictor.
- **Global SHAP (Fatal-risk RF):** `Nature_of_Accident_B1` (`0.0934`), `chainage_km` (`0.0488`), `Vehicle_Type_Involved_J_V1` (`0.0441`), `hour` (`0.0317`), `month` (`0.0238`).

![Crash Fatal-risk reliability quintiles and Global SHAP](docs/figures/fig2_crash_calibration_and_shap.png)

---

## 6. Engine 2B: Highway Crash Hotspots (REQ-003)

No lat/lon columns exist in the CSV, so analysis uses 1-D chainage (`km`). **Severe** = **Fatal (1) + Grievous injury (2)**.

### 6.1 Corridor Base Severe Rates (Cleaned Full Dataset)
- **NH-9 Pune–Solapur:** `550 / 1,397` = **39.4%** severe (Wilson 95% CI **36.8%–42.0%**; `102` active 1-km bins, km `150.0–251.8`).
- **NH-2 Barwa–Adda–Panagarh:** `937 / 1,852` = **50.6%** severe (Wilson 95% CI **48.3%–52.9%**; `124` active 1-km bins, km `398.24–521.13` after nulling the stray `574.1` km row).

### 6.2 Method 1: 1-D DBSCAN (`eps = 0.5 km, min_samples = 5`) — Corridor Chaining
- **NH-2:** Top segment spans **44.55 km** (`km 470.85–515.40`, `1,048` crashes, `53.6%` severe, lower 95% bound `50.6%` = corridor average). After nulling the stray `574.1` km row, DBSCAN stability on 2017 (`n = 736`) is **`89.3%` captured vs. `84.2%` random** (`103.5 km / 122.9 km`). An earlier run that retained `574.1` km artificially depressed the random baseline to `58.9%` (`103.5 / 175.9 km`), inflating the apparent gain.
- **NH-9:** Top segment `km 154.95–160.40` (`5.45 km`, `57` crashes, `52.6%` severe, low95 `39.9%` — overlaps corridor CI). Stability beats random in 2015 (`63.1%` vs. `56.3%`) but fails in 2017–2018 (`92.3%` vs. `93.0%`, `98.9%` vs. `100%`) as chaining covers nearly the entire 101.8 km highway.

### 6.3 Method 2: Fixed 1-km Bins — Separating Crash-Density Persistence from Unconfirmed Severity Candidates
- **Crash-density persistence (what stability lift measures):** Bins are ranked by **prior-year crash count** (top-10 busiest 1-km bins), and stability measures the **share of next-year crashes (all severities)** landing in those 10 bins vs. random selection (`10 / active_1km_bins`). This tests whether **crash density persists**, *not* whether severity persists:
  - **NH-9** (3 test years, random baseline `10 / 102 = 9.8%`): 2015 **12.3%** (`1.25×`, `n=236`), 2017 **13.9%** (`1.41×`, `n=505`), 2018 **16.8%** (`1.71×`, `n=268`).
  - **NH-2** (**1 test year only — 2017**, `n=736`, random baseline `10 / 124 = 8.1%`): **22.7%** captured (**2.81× lift**). Because NH-2 has only a single test year, this single `2.81×` figure is thinner evidence than NH-9's 3-year pattern.
- **Severe-share multiple-testing check (permutation test + BH-FDR, `n >= 10` crashes/bin):**
  - **NH-9** (`74` bins tested): `3` bins pass unadjusted Wilson `low95 > 39.4%` vs. **`1.81` expected by chance** under `1,000` shuffled-label permutations (`95th pct = 4.0`, **`perm p = 0.286`**); **0 bins pass BH-FDR (`q < 0.05`)** (`min q = 0.449`).
  - **NH-2** (`78` bins tested): `4` bins pass unadjusted Wilson `low95 > 50.6%` vs. **`1.77` expected by chance** under `1,000` shuffled-label permutations (`95th pct = 4.0`, **`perm p = 0.097`**); **0 bins pass BH-FDR (`q < 0.05`)** (`min q = 0.072`).
  - **Conclusion:** None of these 1-km bins are statistically confirmed above-average severity hotspots; they are **candidates for engineering inspection only** (and NH-2's busiest bin, `km 496–497` with `63` crashes, is `39.7%` severe — *below* corridor average).

![Fixed 1-km bins along NH-9 and NH-2 with permutation/FDR summary](docs/figures/fig3_hotspots_1km_bins.png)

![Crash-density stability of top-10 fixed 1-km bins](docs/figures/fig4_hotspot_stability.png)

---

## 7. Dashboard, Testing & Reproducibility (REQ-005 & REQ-006)

- **Dashboard ([app/streamlit_app.py](app/streamlit_app.py)):** 5 pages (`Overview`, `Congestion forecast`, `Crash severity`, `Hotspots`, `Model evaluation`), reading saved artifacts only, with route and highway selectors, explicit unavailable states, and validated inputs ([src/citypulse/predict.py](src/citypulse/predict.py)).
- **Automated tests (`tests/`):**
  - Full run (with real artifacts): `PYTHONPATH=src;tests python -m pytest tests -q` → **28 passed, 0 failed, 0 skipped** (`92.0 s`), including all 5 dashboard pages, real-data Excel-date & chainage-outlier regression tests, and fixed 1-km bin permutation tests.
  - Fresh clean-clone run (copy without `artifacts/` or `data/`): **22 passed, 6 skipped, 0 failed** (`95.5 s`; the 6 skips require `artifacts/traffic_model.joblib`).
  - Verified leakage detection: injecting `shift(-2)` caused `test_features_use_only_past_data` to fail; restoring code passed.

---

## 8. Limitations, AI-Assistance Disclosure & Open Guide Decisions

### 8.1 Limitations (Read Before Presenting)
1. **Google Maps proxy estimates & narrow geographic scope:** Bangalore travel times are Google Maps estimates in whole minutes (not physical loop/camera sensors) covering **13 routes in one city** only.
2. **Design-choice congestion thresholds:** The `1.3` and `1.7` delay-index thresholds (relative to each route's 10th-percentile travel time) are an analytic design choice, not an industry standard.
3. **Narrow row-bootstrap intervals on crash & classification metrics:** While traffic MAE uses a whole-day block bootstrap, macro-F1 and Brier intervals use row bootstrapping and are **too narrow** because crashes cluster by place and time (and adjacent hours in traffic macro-F1 are autocorrelated).
4. **Single-year, misaligned crash hold-outs:** The crash hold-out is a **single calendar year per section**, and the two sections use **different test years** (`2018` for NH-9, `2017` for NH-2), with only 91 Fatal test cases combined and only one stability test year for NH-2.
5. **Non-causal explanations:** SHAP values describe what features the trained models rely on, **not** causal mechanisms of congestion or crash fatality.
6. **Unrelated datasets & non-operational status:** Traffic and crash datasets come from different regions and years; nothing in CityPulse is live or operational.

### 8.2 AI-Assistance Disclosure & Reviewer Cross-References
Full factual provenance is logged in [PROCESS.md](PROCESS.md) and [RESULTS.md](RESULTS.md):
- **Claude (Anthropic), 2 Dec 2026:** Produced requirements, build plan ([docs/BUILD_PLAN.md](docs/BUILD_PLAN.md)), architecture ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)), initial code/tests, and ran the real Bangalore traffic training pipeline.
- **Antigravity (Google Deepmind), 2 Dec 2026:** Downloaded and MD5-verified the Zenodo crash CSV, fixed real-data parsing/outlier/threshold bugs, implemented fixed 1-km bins, corridor baselines, permutation/BH-FDR multiple-testing checks, paired Brier CIs, and alert precision/lift, ran real crash training plus full (28/28) and clean-clone (22+6/28) test suites, and updated [RESULTS.md](RESULTS.md), [README.md](README.md), [PROCESS.md](PROCESS.md), and this report.

### 8.3 Open Questions for Your Project Guide
1. **AI-assistance disclosure:** Confirm institutional rules for disclosing Claude and Antigravity assistance (referencing [PROCESS.md](PROCESS.md)) in the final report and viva.
2. **Scraped Google Maps estimates as a data source (Decision D4):** Although Mahesh Shantaram's Bangalore Traffic repository is licensed CC BY 4.0, confirm whether your institution accepts Google Maps travel-time estimates as an academic data source.

---

## 9. Viva Quick-Reference (Module Map)

| Module | 1-Sentence Responsibility |
|---|---|
| `src/citypulse/paths.py` | Centralizes project paths (`DATA_RAW`, `ARTIFACTS`, CSV files) and `SEED = 42`. |
| `src/citypulse/traffic_data.py` | Cleans Bangalore traffic CSV, drops implausible speeds, builds per-route hourly grids. |
| `src/citypulse/traffic_features.py` | Creates strictly past-only lag, rolling, and cyclical calendar features (leakage-tested). |
| `src/citypulse/splits.py` | Enforces chronological 56-day final hold-out and 4 rolling-origin 28-day validation folds. |
| `src/citypulse/evaluation.py` | Computes MAE, RMSE, macro-F1, whole-day block bootstrap CIs, paired diffs, and Wilson CIs. |
| `src/citypulse/train_traffic.py` | Tunes Ridge/RF/LightGBM on rolling folds, evaluates 7 models on final block, computes 90% PI & SHAP. |
| `src/citypulse/crash_data.py` | Parses Excel serial dates & `km+m` chainages, nulls out-of-range dates/corridor outliers, runs 0-unreviewed leakage audit. |
| `src/citypulse/severity.py` | Encodes `report_time` vs `context_only` features, splits latest year per highway, runs 5×2 CV, reliability & SHAP. |
| `src/citypulse/hotspots.py` | Computes corridor severe baselines, fixed 1-km bins + crash-density stability + permutation/BH-FDR tests, and 1-D DBSCAN. |
| `src/citypulse/train_crash.py` | Trains crash severity, sigmoid calibration + paired Brier CI, calibrated F2 screening rule, SHAP, and hotspot CSVs. |
| `src/citypulse/predict.py` | Validated inference entry points (`forecast_traffic`, `predict_fatal_risk`) shared by dashboard and tests. |
| `app/streamlit_app.py` | 5-page Streamlit dashboard reading saved artifacts only, with route/highway selectors and unavailable states. |
