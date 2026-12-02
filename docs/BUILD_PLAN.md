# CityPulse: BUILD_PLAN.md (REV-003, PROPOSED, awaiting owner approval)

**Supersedes:** REV-002 wherever it conflicts, in particular ARCHITECTURE.md sections 3, 4, 9, 11 and the Claude Doc "CityPulse: Specification REV-002". Design sections of ARCHITECTURE.md (pipeline, dashboard, tests) stay valid.
**Status:** not yet approved. Approval of this exact revision is needed before Task 2 onward. Tasks 0 and 1 are already allowed.
**Profile:** EXPRESS (author self-review; not independent review).
**Maturity:** local, reproducible academic demo on historical data. Not operational.

Evidence labels used below: `verified` (I read it in a source this session), `inference`, `assumption`, `unverified`.

---

## 0. What changed since REV-002, and why

1. **Correction of my earlier error.** I told you the traffic dataset might cover "several" or "20" Indian cities. That was wrong. The "20 cities" remark came from a different researcher describing his own separate study in the same thread. The dataset I proposed (Bangalore Traffic Open Data by Mahesh Shantaram) is **Bangalore only, 13 routes**, described by its maintainer as a scrape of Google Maps travel times. (`verified`: DataMeet thread, 15 and 22 June 2026 posts.)
2. **Forecast horizon changes.** The maintainer says readings are collected "twice an hour" in one post and "3 times an hour" in another, so the step is 20 or 30 minutes (`verified` as stated, inconsistent). A "15 minute ahead" forecast cannot be made from that. REQ-001 becomes "next observation step (about 20 to 30 min)".
3. **Region selector changes.** "City selector" is not possible for traffic; it becomes a **route selector** (13 routes). For crashes it stays a highway-section selector.
4. **New data-rights risk.** Scraped Google Maps data may have terms-of-use limits. I could not read the repository's licence (`unverified`).
5. **Row-count inconsistency.** "72,000 rows" at 13 routes x 3 per hour x 24 hours is about 77 days of data, but the maintainer also says about 8 months (`verified` as stated; `inference` that the figures were written at different times). The real size is known only after download.
6. **The crash CSV columns are still unknown.** I could not open the file from here. The spike remains necessary, but I now give a **pre-agreed decision rule for every possible outcome** (section 3), so the spike does not cost another round-trip.

## 1. Resource check

| Resource | Status | What is known | What is not | Use |
|---|---|---|---|---|
| Zenodo 10.5281/zenodo.7773156 crash CSV | `verified` record page | CC BY 4.0; about 254 kB; md5 `df9dba0e687504a4f00082e35c89f8a2`; two NH sections with date ranges 2013 to 2018 (NH-9, km 144.4 to 249) and 2015 to 2019 (NH-2, km 398.24 to 521.12); data from NHAI and IL&FS Engineering | Columns, row counts, severity classes, coordinates | REQ-002, REQ-003 |
| Zenodo 10.5281/zenodo.7879331 (authors' RF code, 4.6 kB, CC BY 4.0) | `verified` record page | Code that models severity on this same data | Contents (GitHub link exists but I could not open it) | Read after download to learn column meanings. Do not copy it as your own work; cite it if you use ideas. |
| Bangalore Traffic Open Data (github.com/thecont1/traffic-monitor-lizard) | `verified` description, `unverified` repo | 13 Bangalore routes of about 10 km; scraped Google Maps travel times; 2 or 3 readings per hour; ongoing | Licence, file format, columns, exact span, missing rate | REQ-001 |
| ICPSR/Aalto "Mobility and congestion in urban India" | `verified` description | CC BY 4.0; speed indices for 180 Indian cities from simulated trips; year 2019 | File structure; it is aggregated, not a time series | Fallback only, for a cross-city comparison (not forecasting) |
| OGD India / MoRTH accident tables | `verified` (aggregated) | State/UT and city counts; no coordinates or incident detail | Machine-readable format | Context only (Overview page, report background) |
| Mendeley "Bangladesh Road Traffic Accident Dataset" (p2kgkb5cd2), BDRoadRisk | `verified` | Not Indian; BDRoadRisk is synthetic | n/a | **Rejected** for v1 |
| Mendeley "Road Safety Dataset" (kkkphkp2dr, Pune institution, Oct 2026) | `verified` page | CC BY 4.0; no description of region, size or columns | Everything useful | Do not use unless Task 1 shows it is Indian, incident-level and well described |
| Times of India media-reported fatal crashes (Mendeley bc5sv6wnd9) | `verified` | Fatal crashes only, 2022 to 2023 | Severity classes (all fatal) | Not usable for classification; optional context |

## 2. Final requirements (REV-003)

Each requirement has a **default** and a **pre-agreed fallback**. A fallback is used only when the Task 1 evidence in section 3 says so, and the change is recorded in `RESULTS.md`.

**REQ-001 Forecast (traffic).** For each of the 13 Bangalore routes (or whichever routes the data actually has), predict the next observation (about 20 to 30 min ahead; optionally two steps ahead) of travel speed, or a congestion class derived from it. Use only past data for features. Baselines: persistence, a dummy (mean), and a **same-time-last-week / typical-day-by-hour baseline** (persistence alone is too easy to argue about). Evaluate with rolling-origin (expanding window) folds plus one final untouched time block. *Fallback:* if the data has fewer than about 6 weeks of usable history, or the span is too short for several evaluation folds (my rule of thumb), change REQ-001 to a one-step-ahead model with a single chronological split and say the evidence is weak, or approve scope change (section 5, D5).

**REQ-002 Severity.** Default target: the data's own severity labels. Class rule, fixed now so no extra round trip is needed:
- If the final time-aware test set has at least about 20 cases in the rarest class I want to report, keep the 3-class target (Minor / Major-or-Grievous / Fatal, mapped from whatever labels the CSV has; the mapping table goes in `RESULTS.md`).
- Otherwise, collapse to **Fatal vs non-Fatal**, and report Fatal recall as k/n with a Wilson (or bootstrap) interval.
- If there is a single label with fewer than two meaningful classes, stop and tell the architect.
(The 20-case figure is my judgement, not a standard.) Include a leakage audit table, a majority baseline, repeated stratified CV for model selection, a per-section time-aware hold-out for the final report, macro-F1 and Fatal recall with intervals, and a confusion matrix.

**REQ-003 Hotspots.** Default: 1-D clustering or fixed-width binning of km chainage per section, ranked by count and severity rate, with a caution for small counts. Stability: fit on earlier years, measure what share of later-year crashes falls inside the chosen segments, compared with uniform bins covering the same total length. *Upgrade:* if latitude/longitude columns exist and are mostly valid, add a DBSCAN (haversine) map. *Fallback:* if neither km nor coordinates exist, drop REQ-003 to a descriptive table and tell the architect.

**REQ-004 Calibration and SHAP.** Calibrate only when the validation set is large enough to support it; with small data prefer sigmoid (Platt) over isotonic, or report uncalibrated Brier score and say why. Explain the final served model with SHAP; show a caution that explanations describe the model, not causes.

**REQ-005 Region selector.** Crash side: choose a highway section. Traffic side: choose a route. Both only if the data has those fields. Show sample size beside every result.

**REQ-006 Reproducibility.** Pinned environment, fixed seeds, pytest with recorded counts, no model binaries in git, dataset citations with licences, and a **frozen data snapshot** (download date plus the repository commit hash or file checksum) because the traffic dataset keeps growing. Raw data stays git-ignored and is fetched by a documented command, not redistributed in your repo.

## 3. Task 1 decision table (pre-agreed)

| Task 1 finding | Decision |
|---|---|
| Traffic: at least about 6 weeks of data, a clear speed or travel-time field, a usable licence | Proceed with REQ-001 as written |
| Traffic: shorter history but still several weeks | Proceed, with the weaker evaluation noted in REQ-001 and a clear limitation in the report |
| Traffic: licence forbids academic reuse, or file unusable | Stop traffic work; ask the architect to approve the fallback in D5 |
| Crash: fewer than two usable severity classes | Stop; report to the architect |
| Crash: coordinates exist | Add the DBSCAN map to REQ-003 |
| Crash: no coordinates but km chainage exists | Strip-chart hotspots |
| Crash: neither | Drop REQ-003 to a descriptive table |
| Any file has personal data (names, phone numbers, plates) | Stop; do not copy it into reports or screenshots; tell the architect |
| Crash labels use more than 3 classes (for example Indian police categories) | Map them in a table and apply the REQ-002 class rule |

## 4. Risk register with counter-measures

| ID | Risk | Counter-measure (do this) | Trigger to act | Fallback |
|---|---|---|---|---|
| RISK-001 | Crash data is small and imbalanced; Fatal recall unstable | Pre-agreed class rule; intervals; repeated CV; no headline from one split | Fewer than about 20 rare-class test cases | Fatal vs non-Fatal |
| RISK-002 | No coordinates | Decision table; km-based hotspots | Task 1 | Descriptive table |
| RISK-003 | Institution rules on data provenance or AI/tool assistance unknown | Ask your guide this week; keep a `PROCESS.md` that factually records how work was done | Before submission planning | Add a factual disclosure to the report |
| RISK-004 | Sections cover different years | Per-section time hold-out | Always | n/a |
| RISK-005 | Solo schedule overruns | Fixed gates; baselines first; app is last; cut order in section 6 | Any gate missed by more than 2 days | Cut optional items first |
| RISK-006 | Traffic data is Bangalore-only, route-level, and modelled (Google estimates, not sensors) | State this on the Overview page and in the report; call results "route travel-time forecasting", not "city congestion" | Always | n/a |
| RISK-007 | Scraped-data licence or terms unclear | Read the repo licence in Task 1; do not redistribute raw data; cite the maintainer; mention the limitation; do not start your own scraping | Task 1 | Fallback D5 |
| RISK-008 | Step is 20 to 30 min, not 15 | Horizon redefined in REQ-001 | Always | n/a |
| RISK-009 | Autocorrelation makes random CV look better than reality | Chronological splits only for traffic; rolling-origin folds; untouched final block | Always | n/a |
| RISK-010 | Data leakage in features (future values, post-incident columns) | Leakage audit table; shift tests in pytest; features built per fold | Any suspiciously high score | Re-audit before reporting |
| RISK-011 | Data keeps changing (traffic dataset grows) | Frozen snapshot with checksum or commit hash; record the date | Always | n/a |
| RISK-012 | Small-data SHAP and calibration look more certain than they are | Show intervals and caution text; compare importance across CV folds | Unstable top features | Report them as unstable |
| RISK-013 | A coding assistant or you claims tests pass without running them | Rule 1 in ARCHITECTURE.md; paste real command output into `RESULTS.md`; run a clean-clone check at the end | Always | n/a |
| RISK-014 | You cannot explain the code in the viva | Weekly self-explanation notes (5 lines per module); no code you cannot explain; rehearse in the last week | End of each phase | Simplify the model |
| RISK-015 | Dashboard implies an authority the models lack | Always show "historical replay", sample sizes, intervals and limits | Always | n/a |
| RISK-016 | Environment problems (installs, Python versions) | Pin versions on day 1; test `pip install` from a clean virtualenv; keep one `make`/script entry per stage | Task 0 | Use a fixed Python minor version |

## 5. Decisions needed from you (approve REV-003 by answering)

- **D1** Accept the corrections in section 0 (Bangalore-only traffic data, route selector, about 20 to 30 min step instead of 15 to 30).
- **D2** Accept the pre-agreed class rule and decision table, so the spike result applies automatically.
- **D3** Accept "no raw data redistribution; fetched by command; frozen snapshot".
- **D4** Check with your guide whether (a) scraped Google Maps data is acceptable as a source, and (b) disclosure of tool assistance is required. Tell me the answer; it can change the plan.
- **D5** If the traffic data turns out unusable, which fallback do you prefer: (i) drop forecasting and make v1 a two-engine project (severity plus hotspots) with a city-comparison page from the ICPSR speed indices (no forecasting, region selector across cities); or (ii) ask me to research other traffic sources. My recommendation: (i), because it protects the deadline.

## 6. Day-by-day plan with waypoints

Each waypoint has a proof you can show. If you miss a gate by more than 2 days, use the cut order at the end.

| Days | Work | Proof (put in `RESULTS.md`) | Gate |
|---|---|---|---|
| 1 | Create repo, virtualenv, pinned requirements, folder layout, git-ignore, empty pytest run (zero tests collected is expected and must be reported as such) | Install log, folder tree | Environment reproducible |
| 2 to 3 | **Task 1 spike**: both datasets (section 3 table) | Facts table, first 5 rows of each file, licence notes | Architect applies section 3 and confirms plan |
| 4 to 5 | Ask guide D4; write `PROCESS.md`; finalise dataset citations | Notes | RISK-003 closed or logged |
| 6 to 9 | Crash data audit: quality table, leakage audit table, label mapping | Tables | No post-incident column in features |
| 10 to 13 | Crash baselines (majority), logistic regression, random forest, one boosting model; repeated CV; time-aware hold-out | REQ-002 table with intervals | **Gate A:** severity pipeline runs end to end |
| 14 to 17 | Traffic audit: missing data, route lengths, speed derivation, time gaps; build features and baselines (persistence, dummy, typical-day-by-hour) | Audit table, baseline results | Baselines reproducible |
| 18 to 24 | Traffic models: ridge, random forest, one boosting model; rolling-origin evaluation plus final block | REQ-001 table, with uncertainty | **Gate B:** forecast verdict (beats baselines or honest "does not") |
| 25 to 28 | Hotspot analysis and stability check | REQ-003 table | Gate C |
| 29 to 32 | Calibration (if supported) and SHAP; compare importance across folds | Brier before/after, SHAP plots | REQ-004 evidence |
| 33 to 38 | Streamlit app on saved artifacts only; input validation; unavailable states; region selector | Manual test steps with observed results; screenshots | **Gate D:** app runs from a clean clone |
| 39 to 41 | Tests: shift test, leakage test, validation test, split test; record counts | pytest output with collected/passed/failed/skipped | REQ-006 evidence |
| 42 to 43 | Report and slides; limitations page; clean-clone run on a second machine or a fresh directory | Run log | Submission pack ready |
| 44 to 45 | Viva rehearsal, buffer. **No new features.** | Q&A notes | Done |

**Cut order if time slips:** (1) calibration refinements; (2) the second boosting library or tuning depth; (3) DBSCAN upgrade; (4) multi-step forecast; (5) pretty dashboard styling. Never cut: leakage audit, baselines, time-aware evaluation, honest results table, tests, README.

## 7. Evaluation rules for small data (apply to every result)

- Show n next to every metric. Use intervals: bootstrap (about 1,000 resamples) for F1 and forecast errors; Wilson interval for recall as k/n.
- Tune on validation only. The final time block or hold-out is used once, at the end.
- Report negative results plainly. "No model beat the typical-day baseline" is a valid finding.
- Name metrics precisely (macro-F1, not accuracy; MAE in km/h or minutes, with units).
- Never describe synthetic or illustrative inputs in the app as predictions for a real event.

## 8. Practical habits

- Commit small and often; message says what changed; never commit `data/`, large models or secrets.
- One command per stage (for example `python -m citypulse.train_severity`) and one file `RESULTS.md` that records command, date, output excerpt, and limits for each check.
- Keep a 5-line explanation note per module as you write it, so the viva is easy.
- When any result looks too good, assume leakage and re-audit before celebrating.

## 9. What I need next to start building

Reply **"Approve REV-003"** (with answers or "defaults" for D1 to D5). Then I issue the first builder task: Task 0 plus Task 1, as a self-contained work card. I cannot run the data spike myself because this chat cannot reach those sites' files; you or a coding assistant on your machine will.
