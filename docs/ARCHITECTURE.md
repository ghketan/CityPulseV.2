# CityPulse: ARCHITECTURE.md (REV-002)

**Superseded in part:** BUILD_PLAN.md (REV-003, proposed) replaces sections 3, 4, 9 and 11 of this file once approved. Where the two files differ, BUILD_PLAN.md wins. Section 6 (pipeline), 7 (dashboard) and 8 (tests) stay valid.
**Status:** REV-002 approved by the project owner. Lifecycle state: BLOCKED (BLOCK-001), so the project is **not yet cleared to build the full product**. Task 0 and Task 1 below are allowed now. Tasks 2 onward are conditional on Task 1's results, which will produce REV-003.
**Profile:** EXPRESS (author self-review only, not independent review).
**Scope:** 45-day academic data science project, one person, local demo on historical data.
**Baseline:** no repository yet.

Rules for whoever builds this (person or coding assistant):
1. Do not claim any check passed unless you ran it. Record the exact command, the output, and the date in `RESULTS.md`. A check you did not run is "not run".
2. Do not invent data, metrics, or dataset facts. Unknown means unknown; write it down.
3. Do not change requirements to get a green result. If a requirement cannot be met, record that and tell the architect.
4. Never modify files in `data/raw/`.

---

## 1. Product

An explainable decision-support demo that:
- (a) forecasts short-term congestion on Indian city roads (15 to 30 min ahead),
- (b) classifies crash severity on two Indian highway sections,
- (c) finds high-risk highway segments,
- and shows the main drivers behind every prediction.

The congestion data and the crash data are unrelated. The dashboard must say so on screen.

## 2. Non-goals

Live feeds; deployment or authentication; deep learning; claims that results generalise beyond the studied roads and cities; any operational or safety-critical use.

## 3. Requirements and acceptance

| ID | Requirement | Acceptance evidence |
|---|---|---|
| REQ-001 | Forecast speed or congestion 15 to 30 min ahead on an Indian city dataset, with strictly past-looking features and chronological splits. | Table: each model vs persistence baseline vs dummy baseline on the final held-out time block, with metric, sample size and uncertainty. If nothing beats persistence, report that. |
| REQ-002 | Classify crash severity on the Zenodo highway data. | Leakage audit table; majority-class baseline; time-aware hold-out plus stratified CV; macro-F1 and Fatal recall with confidence intervals; confusion matrix. |
| REQ-003 | Hotspots as km-chainage segment clusters per highway section. Use lat/lon DBSCAN with haversine only if the data has coordinates. | Ranked segments with counts and severity rate; stability check: clusters fitted on earlier years vs later-year crashes, compared with uniform km bins. |
| REQ-004 | Probability calibration where sample size supports it; SHAP global and per-prediction explanations. | Brier score and reliability curve before and after calibration; SHAP drivers in the app come from the model actually served. |
| REQ-005 | Region selector only where the data really has regions: highway section (crash side), city (congestion side, if the traffic data covers several). | Selecting a region changes the displayed data and predictions. Regions not in the data are not offered. |
| REQ-006 | Reproducibility. | Fresh clone plus documented commands reproduces the results table; pinned environment; fixed seeds; pytest run with counts; dataset citation and licence in README. |

## 4. Data sources

| Source | What is known (verified from the record page) | What is NOT known yet |
|---|---|---|
| Zenodo 10.5281/zenodo.7773156, file `Accdataset_hk_PS_BAEL_Combined.csv`, about 254 kB, licence CC BY 4.0, md5 `df9dba0e687504a4f00082e35c89f8a2` | Two highway sections: Pune-Solapur NH-9 (km 144.4 to 249; accidents 2013 to 2018) and Barwa-Adda-Panagarh NH-2 (km 398.24 to 521.12; accidents 2015 to 2019). Data credited to NHAI and IL&FS Engineering. | Column names, row counts, severity classes and counts, presence of latitude/longitude, missing values. |
| Bangalore Traffic Open Data (github.com/thecont1/traffic-monitor-lizard, from a DataMeet post). **Bangalore only, 13 routes of about 10 km** (an earlier version of this file wrongly implied several cities). | Maintainer describes it as continuously growing, scraped from Google Maps travel times, 2 or 3 readings per hour (he states both). | Licence, file format, columns, exact span, missing rate; Google Maps terms may limit reuse. See BUILD_PLAN.md. |

Cite both in the README with licence and access date.

## 5. Repository layout (recommended)

```
citypulse/
  README.md            how to run, dataset citations, limits
  ARCHITECTURE.md      this file
  RESULTS.md           results table and acceptance ledger (filled by you)
  requirements.txt     pinned versions
  data/raw/            downloaded files, git-ignored, never edited
  data/processed/      cleaned data, git-ignored
  artifacts/           models, metrics json, figures (git-ignored if large)
  notebooks/           EDA only
  src/citypulse/
    data_audit.py      loading, quality checks, leakage audit
    features.py        feature engineering (traffic and crash)
    splits.py          chronological and time-aware splits
    train_traffic.py   baselines and forecasting models
    train_severity.py  baselines and severity models
    hotspots.py        segment clustering and stability check
    explain.py         SHAP and calibration helpers
    predict.py         input validation and prediction function
  app/streamlit_app.py
  tests/
```

## 6. Pipeline design

**Stage 1: audit.** For each dataset write a data-quality table: shape, types, missing values, duplicates, date ranges, class balance. For crash data, mark every column as `known_at_dispatch` or `post_incident` and exclude the latter. The decision is recorded in a table in `RESULTS.md`, not in code comments only.

**Stage 2: features.**
- Traffic: cyclical hour and weekday (sin/cos), weekend flag, lags and rolling statistics that use only data before the forecast time, and a target shifted 15 or 30 min ahead. Features at time t may use data up to t only.
- Crash: time-of-day and calendar features, road/section context, and any other pre-incident columns left after the audit. Chainage may be a feature or a grouping key; decide after the spike.

**Stage 3: baselines first, then models.**
- Traffic baselines: persistence (next = current) and a dummy. Models: ridge or logistic regression, random forest, one gradient-boosting library. Report all against the baselines on the final time block.
- Severity baselines: majority class. Models: logistic regression, random forest, one gradient-boosting library, with class weighting. Tune the decision threshold on validation data only.

**Splits.**
- Traffic: train, then validation, then test, all in time order, with no shuffling.
- Severity: keep a time-aware hold-out (train on earlier years, test on the latest year of each section) in addition to stratified CV. Report both separately. Never tune on the hold-out.

**Metrics.** Forecasting: MAE and RMSE for speed, or macro-F1 for congestion classes, with a bootstrap or similar interval. Severity: macro-F1, Fatal recall and Fatal precision, each with a confidence interval, plus the confusion matrix. Always show sample size beside each metric. Do not call macro-F1 "accuracy".

**Stage 4: calibration and explainability.** Calibrate only if the validation sample is large enough to support it; otherwise report the uncalibrated Brier score and state why. Compute SHAP for the final served model; save global importance and a function that returns the top drivers for one input.

**Stage 5: hotspots.** Per section, bin or cluster crash chainage (1-D). Rank segments by crash count and by severity rate with small-sample caution. Stability test: fit on earlier years, measure the share of later-year crashes falling in the chosen segments, and compare with uniform km bins of the same total length.

## 7. Dashboard (Streamlit, local)

Screens: Overview (dataset facts and limits) | Congestion (city select if the data has several, forecast vs actual on the held-out window) | Severity (input form, probabilities, top drivers) | Hotspots (section select, ranked segments, strip chart; a map only if coordinates exist) | Model evaluation (baselines vs models, intervals, confusion matrix, calibration).

Rules:
- Label "historical replay" wherever data is not live.
- Load only saved models and real data files. No hard-coded numbers.
- Invalid input: show a clear error, no prediction. Missing model or data: show an explicit unavailable state, never a silent fallback.

## 8. Tests (pytest)

- Features at time t contain no information after t (shift test).
- No `post_incident` column appears in the severity feature set.
- Prediction function rejects malformed input (wrong type, out of range, unknown category).
- Prediction output shape: probabilities sum to 1; drivers are returned.
- Splits are chronological; no overlap between train and test periods.

Record collected, passed, failed and skipped counts from the pytest output. A run with zero collected tests is not a pass.

## 9. Build order and gates

| Task | What | Allowed now? | Done when |
|---|---|---|---|
| 0 | Create repo, environment, folder layout, README skeleton, pinned requirements | Yes | Environment installs; empty pytest run succeeds (record that zero tests were collected) |
| 1 (SESSION-001) | Data feasibility spike (below) | Yes | Facts table and first 5 rows of each file sent to the architect |
| 2 | Data audit and leakage audit for crash data | After Task 1 and REV-003 | Audit tables in `RESULTS.md` |
| 3 | Crash baselines and severity models, with both evaluations | After Task 2 | REQ-002 table filled |
| 4 | Hotspots and stability check | After Task 2 | REQ-003 table filled |
| 5 | Traffic features, baselines, models | Only if Task 1 finds a usable traffic dataset | REQ-001 table filled |
| 6 | Calibration and SHAP | After Tasks 3 and 5 | REQ-004 evidence |
| 7 | Streamlit app on saved artifacts | After Task 6 | REQ-005 observed by hand, steps recorded |
| 8 | Tests, README, report, slides, clean-clone run | Last | REQ-006 evidence; no new features in the last days |

Timeline guide: days 1 to 5 Tasks 0 to 1; days 6 to 15 Tasks 2 to 3; days 16 to 30 Tasks 3 to 6; days 31 to 38 Task 7; days 39 to 45 Task 8.

## 10. Task 1 (SESSION-001): data feasibility spike

Read-only inspection of public data on your own machine. No product code. Stop and tell the architect if a licence forbids academic reuse, if the traffic data has no usable history, or if any file contains personal data.

**Part A: traffic data.** Find the download location of the open traffic dataset. Record licence, cities and routes covered, time span, sampling interval, missing-data rate, and what is measured. Judge whether the span allows a chronological train/validation/test split with enough test data.

**Part B: Zenodo crash data.** Download the CSV and verify md5 `df9dba0e687504a4f00082e35c89f8a2`. Record column names and types; rows per section; date range per section; the severity column and its class counts per section; whether latitude/longitude columns exist; missing values.

**Report back:** one table of those facts plus the first 5 rows of each file.

## 11. Open risks

- RISK-001: the Zenodo data is small and may be imbalanced, so Fatal recall will have wide intervals. Report them; the class definition may change to Fatal vs non-Fatal, subject to owner confirmation.
- RISK-002: locations are km chainage; coordinates are unverified, so hotspots may be a strip chart, not a map.
- RISK-003: institutional rules on data provenance or assistance disclosure are unknown. The owner must check.
- RISK-004: the two sections cover different year ranges; use a per-section time hold-out.
- RISK-005: a solo 45-day schedule; if a phase gate's core proof fails, repair it or agree a scope change rather than adding features around it.

## 12. Definition of done (v1)

Every REQ has a filled row in `RESULTS.md` with the command, the output and its limits. Required checks that did not run are shown as not run. The README states the dataset sources, licences, the limits above, and that nothing is live or operational.
