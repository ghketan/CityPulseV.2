# SESSION-001: project setup and data feasibility spike

**Spec revision:** REV-003 (approved by the project owner on 2 Dec 2026, with defaults D1 to D3 and D5 option (i); D4 stays open).
**Read first:** `BUILD_PLAN.md` (what and why) and `ARCHITECTURE.md` (design).
**Who runs this:** the project owner, or a coding assistant working on the owner's machine under the rules below.
**Outcome:** a clean, reproducible project folder, and a complete facts report about the two datasets, so the architect can apply the decision table in BUILD_PLAN.md section 3.

## Rules (read these every time)

1. Do not claim a check passed unless you ran it. Paste the real command and its output into `RESULTS.md`. A check you did not run is "not run".
2. Do not invent facts about the data. Unknown stays "unknown".
3. Do not edit anything in `data/raw/`. Compare checksums before and after.
4. Do not train models, build the dashboard, or write analysis code beyond what the inspection needs.
5. Do not scrape any website or collect new data. Use only the two named datasets.
6. Do not push the repo anywhere, install global configuration, or touch files outside the project folder.
7. If a stop condition (last section) happens, stop and report it. Do not work around it.

## Part 0: set up the project

1. Create the folder layout from ARCHITECTURE.md section 5, and `git init`.
2. Create a virtual environment with a fixed Python version. Record `python --version` in `RESULTS.md`.
3. Create `requirements.txt` with pinned versions for what the project will need: pandas, numpy, scikit-learn, scipy, matplotlib, pytest, and one gradient-boosting library (xgboost or lightgbm, not both). Add shap, streamlit, folium later, when needed. Install into a **fresh** virtual environment from the file and record the output.
4. Add `.gitignore` with at least `data/`, `artifacts/`, `.venv/`, `__pycache__/`.
5. Run `pytest`. Zero tests collected is expected at this stage; report exactly what it prints and say "0 collected".
6. Start `PROCESS.md`: a dated, factual log of what you did and which tools (including any assistant) helped. Keep it honest and plain.

## Part A: traffic data (Bangalore Traffic Open Data)

Source: github.com/thecont1/traffic-monitor-lizard (described in a DataMeet post, June 2026). Record, with evidence (file names, quoted licence text, counts):

- the licence, and any usage notes or terms the repository mentions
- the file format(s) and how the data is organised
- column names and types
- the routes (names or IDs; the maintainer says 13) and route lengths if given
- what is measured: travel time, speed, or both; how speed is derived if it is
- the first and last timestamp, the number of rows, and the time gap between readings (compute the real gaps; the maintainer says both 2 and 3 readings per hour)
- the share of missing values and the longest time gap per route
- a **snapshot identifier**: the repository commit hash you downloaded and the date you downloaded it

Then give a plain judgement: is there enough clean history to try several chronological evaluation windows, and is reuse for an academic project permitted by what you found? Say "unclear" if it is unclear.

## Part B: crash data (Zenodo)

Download: https://zenodo.org/records/7773156/files/Accdataset_hk_PS_BAEL_Combined.csv?download=1 into `data/raw/`.

1. Check the md5 equals `df9dba0e687504a4f00082e35c89f8a2`. Record the command and output. If it differs, stop and report.
2. Record: all column names and types; row count in total and per highway section; the date range per section; **the severity column(s) and the count of each class per section**; whether latitude and longitude columns exist, and what share of them are valid; the chainage or km column if there is one; missing values per column; any column that looks like it describes the outcome of the crash (casualty counts, injury details, hospital, death) rather than the situation before it.
3. Note any duplicate rows.
4. Optionally skim the authors' code (Zenodo 10.5281/zenodo.7879331) only to learn what the columns mean. Do not copy it.

## Part C: personal data and integrity check

- Look through both files for personal data (names, phone numbers, vehicle plates, exact addresses of people). Record "none found" or what you found, without copying the sensitive values anywhere.
- Re-compute checksums of the files in `data/raw/` and confirm they are unchanged.

## Report back to the architect (paste this filled in)

```
Python version:
requirements install: command + result:
pytest: collected / passed / failed / skipped:
.gitignore check (data/ ignored? command + result):

TRAFFIC
 licence:
 format + columns:
 routes (count, names):
 measured quantity:
 first / last timestamp, rows:
 real gap between readings (min, median, max):
 missing share, longest gap:
 snapshot (commit hash + download date):
 judgement (history enough? reuse OK? unclear?):

CRASH
 md5 matches (yes/no, output):
 columns + types:
 rows total, per section:
 date range per section:
 severity classes + counts per section:
 lat/lon present (yes/no, valid share):
 chainage/km column (name):
 columns that look post-incident:
 missing values (per column, short):
 duplicates:

PERSONAL DATA: none found / found (describe, no values)
RAW FILES UNCHANGED (checksums before/after):
SURPRISES / THINGS I COULD NOT DO:
First 5 rows of each file (remove anything personal):
```

## Stop conditions

Stop and report if: a licence forbids academic reuse; the md5 does not match; either file contains personal data; the traffic data has no usable time column; the crash data has fewer than two meaningful severity classes; you cannot install the pinned packages; or you are asked to do anything outside the rules.

---

## Session Contract v1 (machine-readable copy)

```json
{
  "record_type": "session-contract",
  "schema_version": "1.1",
  "session_id": "SESSION-001",
  "workflow_id": "feature-slice-builder",
  "specification_revision": "REV-003",
  "outcome": "A reproducible project folder exists and a complete facts report on the Bangalore traffic dataset and the Zenodo crash dataset has been produced, with every claim backed by recorded command output.",
  "repository_baseline": "NOT INSPECTED (no repository exists; Part 0 creates a new local one)",
  "authorization": "Granted by the project owner on 2 Dec 2026 as approval of REV-003 with defaults: create a new local project folder and git repository; create a virtual environment and install pinned packages from the standard Python package index; download the two named public datasets into a git-ignored data/raw folder; read-only inspection of those files; write RESULTS.md and PROCESS.md. Excluded: scraping or any new data collection, pushing to a remote, modifying files outside the project folder, global configuration changes, model training, dashboard work, sharing data with third parties.",
  "decisions": [
    "DEC-001 India-only data for v1 (owner-approved).",
    "DEC-002 Streamlit dashboard, local only (owner-approved).",
    "D2 pre-agreed decision table and class rule in BUILD_PLAN.md sections 2 and 3 (owner-approved by default).",
    "D3 raw data is not redistributed; fetched by command; a frozen snapshot is recorded (owner-approved by default).",
    "D5 if traffic data is unusable, v1 becomes two-engine (severity plus hotspots) with a city-comparison page (owner default); not exercised in this session."
  ],
  "scope": [
    "Project folder layout, git init, .gitignore, virtual environment, pinned requirements.txt, empty pytest run.",
    "RESULTS.md with the facts report and command outputs; PROCESS.md with a factual dated log.",
    "Read-only inspection of the two datasets.",
    "Non-goals: model training, feature engineering, hotspot analysis, calibration, SHAP, dashboard, tests of behaviour, any scraping."
  ],
  "required_interfaces": [
    "RESULTS.md contains the report-back template fields from SESSION-001.md, each filled with an observed value or the word unknown.",
    "data/raw files are never modified; checksums before and after are recorded.",
    "Traffic snapshot identifier = repository commit hash plus download date.",
    "Zenodo crash CSV md5 must equal df9dba0e687504a4f00082e35c89f8a2."
  ],
  "requirements": [
    "TASK-0 project setup",
    "TASK-1 data feasibility spike",
    "REQ-006 (partial: pinned environment, frozen snapshot, gitignored data)"
  ],
  "acceptance_checks": [
    {"id": "C1", "description": "In a fresh virtual environment, installing from requirements.txt succeeds; the command, Python version and output are recorded in RESULTS.md.", "required": true},
    {"id": "C2", "description": "pytest runs without errors; the exact output is recorded and the collected count (expected 0) is reported as 0 collected, not as a pass of any behaviour.", "required": true},
    {"id": "C3", "description": "git check-ignore (or equivalent) shows data/ is ignored; the command and output are recorded.", "required": true},
    {"id": "C4", "description": "The Zenodo CSV md5 equals df9dba0e687504a4f00082e35c89f8a2; command and output recorded.", "required": true},
    {"id": "C5", "description": "Crash facts complete: columns and types, rows total and per section, date range per section, severity classes with counts per section, lat/lon presence and valid share, chainage column, missing values, duplicates, columns that look post-incident, first 5 rows.", "required": true},
    {"id": "C6", "description": "Traffic facts complete: licence text or usage notes, format, columns, routes, measured quantity, first and last timestamp, row count, real gap statistics, missing share and longest gap, snapshot identifier, judgement on history and reuse, first 5 rows.", "required": true},
    {"id": "C7", "description": "Personal-data check recorded for both files (none found, or described without copying values).", "required": true},
    {"id": "C8", "description": "Checksums of data/raw files before and after inspection are identical; both recorded.", "required": true},
    {"id": "C9", "description": "PROCESS.md exists with a dated factual log of the work and any assistance used.", "required": false}
  ],
  "stop_conditions": [
    "A dataset licence forbids academic reuse.",
    "The Zenodo md5 does not match.",
    "Either file contains personal data.",
    "The traffic data has no usable time column.",
    "The crash data has fewer than two meaningful severity classes.",
    "The pinned packages cannot be installed.",
    "Any request to scrape, collect new data, push to a remote, modify raw data, or act outside the project folder."
  ]
}
```
