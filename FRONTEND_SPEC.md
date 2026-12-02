# CityPulse — Complete Frontend Specification (`FRONTEND_SPEC.md`)

> **Purpose:** This document is the single source of truth for designing and building the CityPulse web frontend on top of the verified Python backend in [`backend/citypulse/`](backend/citypulse/).
> It defines the user experience, page architecture, every interactive button and control, internal/external links, animations and micro-interactions, visualizations, accessibility rules, error states, and the exact API contract to `backend/citypulse/service.py` and `backend/citypulse/codebook.py`.

---

## 1. Product Vision & Non-Negotiable UX Principles

CityPulse is an **academic historical-data demo** with two separate, **completely unrelated** public datasets:
1. **Bangalore city travel times** — 13 road corridors, hourly Google Maps travel-time estimates (`2025-09-25` to `2026-12-02`, CC BY 4.0).
2. **Indian national highway crash records** — 2 highway corridors (**NH-9 Pune–Solapur** and **NH-2 Barwa-Adda–Panagarh**, `2013–2018`, Zenodo `10.5281/zenodo.7773156`, CC BY 4.0).

### Six Hard Rules Every Frontend Screen Must Follow
1. **10-second first-time clarity:** A non-technical visitor must immediately understand what each screen answers, what the numbers mean, and how to try it with **zero typing**.
2. **Simple Mode (default) vs. Expert Mode (opt-in toggle):**
   - **Simple Mode** hides ML jargon (`MAE`, `RMSE`, `Brier`, `F2`, `SHAP`, `BH-FDR`, `DBSCAN`, `day-block bootstrap`, `rolling-origin CV`) and uses plain English ("Average error", "Likely range", "Key reasons", "Risk level").
   - **Expert Mode** unlocks collapsible technical drawers, multi-model overlays, raw probability tables, SHAP charts, calibration curves, permutation tests, and CLI commands.
3. **Single calm honesty banner (no banner fatigue):** Show one persistent info bar at the top of the app shell:
   > *"Demo built on past historical data — not live feeds, and not for real-world travel or emergency decisions."*
   Keep data-coverage dates in a quiet footer, not repeated alert boxes on every page.
4. **Never imply the two datasets are linked:** State explicitly on Home and Help & Trust that Bangalore traffic and NH-9/NH-2 highway crashes are unrelated datasets.
5. **Verified crash codebook only — never invent labels:** All crash dropdown labels and explanations must come from `backend/citypulse/codebook.py` (verified against Zenodo `10.5281/zenodo.7879331`). Any undocumented raw code in the CSV (e.g., `Road_Feature_E` codes `5`, `9`; `Intersection_Type_G` codes `7–10`; bare `Nature_of_Accident_B1` code `7`) must display verbatim as **`Code <x> (meaning not documented)`**.
6. **No geographic map for crashes:** The crash CSV contains **zero latitude/longitude columns** — only 1-D kilometer milestones (`chainage_km`). Hotspots must be rendered as **1-D highway strip charts**, never fake GPS pin maps.

---

## 2. Recommended Frontend Stack & Backend Architecture

### Recommended Web Stack
| Layer | Recommended Choice | Why |
|---|---|---|
| **Framework** | **Next.js (App Router) + React 19 + TypeScript** (or Vite + React + React Router) | Clean URL routing, query-param deep linking, fast client transitions, strong type safety against backend schemas. |
| **Styling** | **Tailwind CSS v4** + CSS custom properties (`tokens.css`) | Instant Light/Dark mode tokens, color-blind-safe semantic colors, responsive layout utilities. |
| **Animations** | **Framer Motion** (or CSS transitions + WAAPI) | Spring-driven layout transitions, sliding active-pill indicators, staggered card entrances, automatic `prefers-reduced-motion` support. |
| **Charts** | **Apache ECharts** or **Recharts** (with custom SVG for the Risk Gauge & 1-D Highway Strip) | Smooth animated ribbons, crisp interactive hover crosshairs, zoom/pan in Expert mode, responsive containers. |
| **Icons** | **Lucide React** | Crisp, uniform 1.75px-stroke icons paired with every status badge (never color alone). |
| **Data Fetching** | **TanStack Query (React Query)** | Caching, optimistic preset updates, instant stale-while-revalidate, clean skeleton/error states. |
| **API Bridge** | **Thin FastAPI server** (`api/main.py`) wrapping `backend/citypulse/service.py` | Zero duplicated ML logic; validates inputs via `predict.py`, reloads artifacts cleanly via `service.file_signature()`. |

### Backend Integration Contract (`backend/citypulse/service.py`)

Expose a thin REST layer (e.g., `http://localhost:8000/api/v1`) that delegates 100% of logic to `citypulse.service` and `citypulse.codebook`:

| Endpoint | Method | Backend Call | Request / Query Params | Response Payload (Key Fields) |
|---|---|---|---|---|
| `/api/v1/health` | `GET` | `service.health_status()` | — | `{ traffic_ready, crash_ready, all_ready, served_traffic_model, served_crash_model, missing_artifacts }` |
| `/api/v1/summary` | `GET` | `load_json("traffic_results.json")` + `load_json("severity_results.json")` | — | KPI previews for Home & Help scorecards (`final_test.lightgbm_l1_cat`, `interval_90pct`, `fatal_risk`, `hotspots`, date ranges) |
| `/api/v1/traffic/routes` | `GET` | `load_csv("routes.csv")` + `load_csv("traffic_test_predictions.csv")` | — | List of 13 routes (`route_code`, `label_short`, `label_full`, `median_distance_km`) + available replay dates/hours per route |
| `/api/v1/traffic/replay` | `GET` | `service.replay_traffic_moment(...)` | `?route_code=...&target_time=YYYY-MM-DDTHH:00:00` | `{ predicted_minutes, interval_90pct, actual_minutes, persistence_minutes, typical_minutes, free_flow_minutes, delay_index, status, history: [{time, minutes}], drivers, why_sentences }` |
| `/api/v1/traffic/profile` | `GET` | `load_csv("traffic_profile.csv")` | `?route_code=...` | 168 rows (`dow` 0–6, `hour` 0–23, `median_minutes`, `mean_minutes`, `n`) for the 7×24 Heat Strip |
| `/api/v1/traffic/forecast` | `POST` | `service.forecast_from_text(...)` | `{ route_code, durations_text, last_hour, distance_km, top_drivers? }` | `{ predicted_minutes, interval_90pct, congestion_class, delay_index, target_time, n_lags_supplied, has_full_lags, drivers, why_sentences }` |
| `/api/v1/crash/metadata` | `GET` | `service.get_corridor_specs()` + `codebook.CRASH_CODE_LABELS` + `codebook.CRASH_PRESETS` + `severity_model.joblib["categories"]` | — | Verified dropdown options per field, corridor km bounds (`NH-9`: 140–260, `NH-2`: 390–530), 3 one-click presets, `CODEBOOK_SOURCE` |
| `/api/v1/crash/score` | `POST` | `service.score_crash(...)` + `service.risk_band(...)` + `service.explain_crash_in_words(...)` | `{ Accident_Location_A, Road_Feature_E, Road_Condition_F, Intersection_Type_G, Weather_Conditions_H, Nature_of_Accident_B1, Vehicle_Type_Involved_J_V1, Vehicle_Type_Involved_J_V2, Number_of_Vehicles, chainage_km, hour, month, dow }` | `{ fatal_risk_probability, probabilities, severity_class_probabilities, alert, threshold, section, band: { level, tone, per_100, baseline_per_100, triage_action, high_cutoff }, drivers, factor_items }` |
| `/api/v1/hotspots/{tag}` | `GET` | `load_csv(hotspot_bins_filename)` + `load_csv(hotspot_segments_filename)` + `severity_results.json["hotspots"]` | `tag` ∈ `{"nh9", "nh2"}` | `{ corridor_summary, fixed_1km_bins, bins: [{start_km, end_km, crashes, severe, severe_rate, severe_rate_low95, above_corridor_severe_rate}], segments, stability }` |

### Artifact Files & Exact Column Schemas (Read-Only)
- `artifacts/routes.csv`: `route_code`, `label_short`, `label_full`, `median_distance_km`
- `artifacts/traffic_profile.csv`: `route_code`, `dow`, `hour`, `median_minutes`, `mean_minutes`, `n`
- `artifacts/traffic_test_predictions.csv`: `route_code`, `origin`, `target_time`, `target`, `persistence`, `typical_by_hour`, `lightgbm`, `lightgbm_l1`, `lightgbm_l1_cat`, `hist_gbm_l1`, `ensemble_l1`, `served`
- `artifacts/hotspots_bins_{nh9,nh2}.csv`: `start_km`, `end_km`, `crashes`, `severe`, `severe_rate`, `severe_rate_low95`, `above_corridor_severe_rate`
- `artifacts/hotspots_{nh9,nh2}.csv`: `start_km`, `end_km`, `length_km`, `crashes`, `severe`, `severe_rate`, `severe_rate_low95`
- `artifacts/traffic_results.json`: `served_model`, `horizon_hours`, `split`, `rolling_origin_cv`, `final_test`, `final_test_vs_typical_by_hour`, `interval_90pct`, `shap_global_mean_abs`, `congestion_class_edges`, `test_class_share`
- `artifacts/severity_results.json`: `prepare`, `audit`, `time_split`, `target_mode`, `n_train`, `n_test`, `models`, `fatal_risk` (`selected_binary_model`, `brier_*`, `reliability_uncalibrated`, `reliability_calibrated`, `alert_threshold_from_train_oof_f2`, `alert_recall`, `alert_precision`, `alert_lift_over_random`, `shap_global_mean_abs_fatal_risk`, `shap_fold_stability`), `hotspots`

---

## 3. Design System & Visual Language

### Color-Blind-Safe Semantic Palette (Okabe-Ito Inspired)
**Rule:** Never use red/green alone. Always pair every semantic color with an **icon** and a **text label** (`Smooth`, `Slowing`, `Heavy`, `Low`, `Elevated`, `High`).

| Token | Light Mode | Dark Mode | Usage | Paired Icon |
|---|---|---|---|---|
| `--bg-canvas` | `#F8FAFC` | `#0B0F17` | Page background | — |
| `--bg-surface` | `#FFFFFF` | `#121826` | Cards, panels, drawers | — |
| `--bg-subtle` | `#F1F5F9` | `#1A2233` | Secondary containers, pills, table headers | — |
| `--border-default` | `#E2E8F0` | `#263147` | Card borders, dividers | — |
| `--text-primary` | `#0F172A` | `#F1F5F9` | Headings, KPI values | — |
| `--text-secondary` | `#475569` | `#94A3B8` | Body copy, subtitles, captions | — |
| `--brand-primary` | `#2563EB` | `#3B82F6` | Primary CTAs, active nav links, focus rings | — |
| `--status-low` | `#0072B2` | `#38BDF8` | Traffic **Smooth** / Crash **Low risk** / Pulled risk down | `CheckCircle2` / `ArrowDownRight` |
| `--status-mid` | `#B45309` (fill `#E69F00`) | `#F59E0B` | Traffic **Slowing** / Crash **Elevated risk** / Possible hotspot | `AlertTriangle` |
| `--status-high` | `#C2410C` (fill `#D55E00`) | `#FB7185` | Traffic **Heavy** / Crash **High risk** / Pushed risk up | `AlertOctagon` / `ArrowUpRight` |
| `--status-info` | `#1D4ED8` | `#60A5FA` | Honesty banner, informational callouts | `Info` |

### Typography & Spacing Scale
- **Display / UI Font:** `Inter` (or `Plus Jakarta Sans` for headings), `tabular-nums` (`font-variant-numeric: tabular-nums`) on **all** numbers, KPIs, times, and tables so animated counters never jitter horizontally.
- **Monospace Font:** `JetBrains Mono` — used *only* in Expert Mode (raw code IDs, CLI commands, artifact filenames).
- **Scale:**
  - Page Title (`H1`): `28px–32px`, `font-weight: 700`, `letter-spacing: -0.02em`
  - Section Heading (`H2`): `20px`, `font-weight: 600`
  - Card Title (`H3`): `16px`, `font-weight: 600`
  - Verdict Hero Metric: `40px–48px`, `font-weight: 700`, `tabular-nums`
  - Body Copy: `15px`, `line-height: 1.6`
  - Micro Caption / Footer: `12.5px`, `--text-secondary`
- **Layout Grid:** Max content width `1200px`, outer padding `24px` (desktop) / `16px` (mobile), card border-radius `14px`, button/input border-radius `10px`, card internal padding `20px–24px`, grid gap `20px`.

---

## 4. Navigation, Routes, Deep Links & External Links

### App Shell Layout
- **Left Sidebar (Desktop ≥ 1024px, width `256px`, collapsible to `72px` icon rail) / Slide-out Drawer (Mobile < 1024px):**
  1. Brand header: `CityPulse` logo mark + 1-line subtitle (*"Historical Bangalore traffic & Indian highway crash demos"*).
  2. Primary Navigation (5 items, active pill indicator with left accent bar):
     - `/` — **Home** (`Home` icon)
     - `/traffic` — **Traffic: Will my route be slow?** (`Car` icon)
     - `/crash-triage` — **Crash Triage: How serious?** (`Ambulance` icon)
     - `/stretches` — **Dangerous Stretches** (`MapPin` icon)
     - `/help` — **Help & Trust** (`ShieldCheck` icon)
  3. Bottom Sidebar Controls:
     - **Expert Mode Toggle** (`Switch` + tooltip: *"Show technical metrics, model comparisons, SHAP details, and system commands."*). Persisted in `localStorage` and optionally synced via `?mode=expert`.
     - **Theme Toggle** (`Sun` / `Moon` icon button: Light / Dark / System).
     - Quiet caption: *"Past-data academic demo. Not live or operational."*
- **Top Persistent Bar (Inside Main Content Area):**
  - Single compact honesty banner (`--status-info` soft tint) with a subtle `Learn why →` link pointing to `/help#data-limits`.
- **Global Footer:**
  - Data coverage line: *"Bangalore traffic data: 2025-09-25 to 2026-12-02 (CC BY 4.0) · NH-9 & NH-2 highway crash records: 2013–2018 (Zenodo CC BY 4.0)"* + quick links to `/help#sources` and `/help#glossary`.

### Internal Routes & Query-Parameter Deep Links
Every interactive view state must be bookmarkable and shareable via URL query params:

| Route | Supported Query Params | Example Deep Link |
|---|---|---|
| `/` | `?mode=simple\|expert` | `/?mode=simple` |
| `/traffic` | `?route=<route_code>&ts=<ISO_hour>&advanced=1&mode=expert` | `/traffic?route=silk_board_ecity&ts=2026-11-18T18:00:00` |
| `/crash-triage` | `?preset=<slug>` OR individual field params (`?corridor=nh2&km=465&hour=22...`) | `/crash-triage?preset=night-pedestrian` |
| `/stretches` | `?highway=nh9\|nh2&km=<int>&mode=expert` | `/stretches?highway=nh9&km=155` |
| `/help` | `?tab=scorecards\|sources\|glossary\|status\|validation&q=<search>` | `/help?tab=glossary&q=calibrated` |

### Cross-Page Contextual Links (Guided Flows)
| Source Location | Link Label | Destination |
|---|---|---|
| Top Honesty Banner | `Learn why →` | `/help?tab=sources#limits` |
| Home Card 1 | `Check Bangalore traffic →` | `/traffic` |
| Home Card 2 | `Try crash triage →` | `/crash-triage` |
| Home Card 3 | `See dangerous stretches →` | `/stretches` |
| Home Card 4 | `See accuracy & glossary →` | `/help` |
| Traffic Verdict ("Likely range") | `How accurate is this?` (inline info link) | `/help?tab=scorecards#traffic-accuracy` |
| Crash Triage Result (Corridor pill, e.g. `NH-2 km 465`) | `View km 465 on Dangerous Stretches →` | `/stretches?highway=nh2&km=465` |
| Crash Triage ("What does calibrated mean?") | `Read in Glossary` | `/help?tab=glossary&q=calibrated` |
| Dangerous Stretches ("Why aren't these confirmed?") | `See statistical test` | `/help?tab=validation#hotspots` (auto-enables Expert detail or opens modal) |

### Verified External Links (Open in New Tab: `target="_blank" rel="noopener noreferrer"` + ExternalLink Icon)
| Label | Exact Verified URL | Where Shown |
|---|---|---|
| Bangalore Traffic Dataset (GitHub `thecont1/traffic-monitor-lizard`, pinned commit) | `https://github.com/thecont1/traffic-monitor-lizard/tree/fcdb9001d352b720491388d8c7b0cc2204f343f5` | Help & Trust → Data Sources |
| Indian Highway Crash Dataset (Zenodo `10.5281/zenodo.7773156`) | `https://doi.org/10.5281/zenodo.7773156` | Help & Trust → Data Sources, Crash Triage caption |
| Verified Crash Codebook (Zenodo `10.5281/zenodo.7879331`) | `https://doi.org/10.5281/zenodo.7879331` | Help & Trust → Data Sources, Crash Triage codebook note |
| Creative Commons Attribution 4.0 Licence (CC BY 4.0) | `https://creativecommons.org/licenses/by/4.0/` | Global Footer, Help & Trust → Data Sources |

---

## 5. Page-by-Page Blueprint

### Page 1: Home (`/`)
**Goal:** Orient a first-time user in under 10 seconds and route them into a real interactive tool on the first click.

1. **Hero Header:**
   - Title: **CityPulse**
   - Subtitle: *"See how busy Bangalore roads get, and where Indian highway crashes cluster."*
2. **Dismissable 3-Step "How It Works" Strip** (remembers dismissal in `localStorage`; can be re-opened from Help):
   - `1. Pick a question below` → `2. Explore real past data` → `3. Toggle Expert mode for full stats`
3. **2×2 Interactive Task Card Grid** (each card is **fully clickable** as well as having an explicit CTA button, and renders live KPI pills fetched from `/api/v1/summary`):
   - **Card 1 — Will my route be slow?**
     - Copy: *"Pick one of 13 Bangalore routes and any recent date/hour to see the 1-hour-ahead travel-time estimate and what actually happened."*
     - Live KPI badge (from `traffic_results.json`): `Avg error ±1.5 min · 13 routes`
     - Button: `Check Bangalore traffic →` (`/traffic`)
   - **Card 2 — How serious could a crash be?**
     - Copy: *"Try a sample or custom report from 2 Indian national highways to see a post-crash fatality-risk screening level and key factors."*
     - Live KPI badge (from `severity_results.json`): `Catches 65% of fatal crashes · 2 highways`
     - Button: `Try crash triage →` (`/crash-triage`)
   - **Card 3 — Where are crashes common?**
     - Copy: *"Explore a highway strip chart of NH-9 and NH-2 showing the top 5 crash-prone 1-km stretches and whether severity stands out."*
     - Live KPI badge: `NH-9 (102 km) · NH-2 (124 km)`
     - Button: `See dangerous stretches →` (`/stretches`)
   - **Card 4 — Can I trust these estimates?**
     - Copy: *"See plain-English accuracy scorecards, data sources, a searchable glossary, and (in Expert mode) full statistical validation."*
     - Live KPI badge: `All artifacts ready` (or amber warning badge if any artifact is missing)
     - Button: `See accuracy & glossary →` (`/help`)
4. **Two Separate Datasets Notice Card** (calm bordered box):
   > **Two separate public datasets:** Bangalore city travel times (Google Maps estimates, 13 routes) and national-highway crash records (NH-9 Pune–Solapur & NH-2 Barwa-Adda–Panagarh) are **completely unrelated**. CityPulse never links Bangalore traffic to highway crashes.

---

### Page 2: Traffic — *"Will my route be slow?"* (`/traffic`)
**Goal:** Instant 1-hour-ahead travel-time replay with zero typing; optional custom-readings input tucked away cleanly.

1. **Sticky Filter Bar (Zero-Typing Controls):**
   - **Route Selector** (searchable dropdown of 13 Bangalore routes using `label_short` + `median_distance_km` badge).
   - **Date Picker** (bounded to available dates in `traffic_test_predictions.csv` for that route, e.g. last 56-day hold-out window).
   - **Hour Selector** (24-hour pill/dropdown showing only hours with a stored reading, plus `← Prev hour` / `Next hour →` quick step buttons and a `Pick a busy peak hour` shortcut button).
2. **Hero Verdict Card** (live from `/api/v1/traffic/replay`):
   - **Top Row:** Route name + target timestamp + **Status Badge** (`Smooth` / `Slowing` / `Heavy` with color-blind-safe pill + icon) + `Copy share link` & `Download CSV` icon buttons.
   - **Main Numbers (3-column KPI strip):**
     1. **Estimated travel time:** e.g. **`28 min`** (animated count-up) + subtext `Likely range (90%): 25 – 32 min`
     2. **What actually happened:** e.g. **`27 min`** + delta pill (`Off by 1.0 min`)
     3. **Compared to usual for this hour:** e.g. **`+14% slower than usual`** (comparing `predicted_minutes` vs `typical_minutes`, plus `Free-flow baseline: 18 min`)
   - **Plain-English "Why?" Bullets** (from `why_sentences`, max 3 bullets, bolded feature labels):
     - *"The **most recent travel time** (29 min) pushed the estimate up by about **3.4 min**."*
     - *"The **same clock hour last week** pushed the estimate up by about **1.2 min**."*
3. **Chart 1 — Forecast Ribbon Chart:**
   - Last 12 hours of real observed travel times (solid line) → vertical dashed `"Forecast made here"` divider (`origin_time`) → 1-hour-ahead point estimate (bold dot) + shaded 90% likely-range band (`interval_90pct`) + diamond marker for `actual_minutes` + subtle reference ticks for `typical_minutes` and `persistence_minutes`.
4. **Collapsible Section — *"When is this route usually busy?"*** (collapsed by default or compact 1-click toggle):
   - **Chart 2 — 7×24 Usual-Pattern Heat Strip** (from `traffic_profile.csv`, `dev` split only): Days of week (Mon–Sun) × Hours (00:00–23:00), hover tooltip showing median minutes & sample count `n`, plus a highlighted cell border marking the currently selected replay day/hour.
5. **Collapsed Accordion — *"Advanced: enter my own recent readings"***:
   - Textarea pre-filled with realistic comma-separated hourly durations (with a `Fill from current replay` button), last-observed timestamp input, route distance km input, and `Run custom forecast` primary button → calls `POST /api/v1/traffic/forecast` and displays an inline Verdict Card + lag-completeness note (`n_lags_supplied < 168` gentle tip).
6. **Expert Mode Drawer** (visible only when **Expert Mode = ON**):
   - Multi-week replay window slider (`3 days` / `1 week` / `2 weeks` / `Full 8 weeks`) + model overlay multiselect (`served (lightgbm_l1_cat)`, `persistence`, `typical_by_hour`, `ensemble_l1`, `hist_gbm_l1`, `lightgbm_l1`, `lightgbm`, `random_forest`, `ridge`).
   - Local SHAP signed horizontal bar chart (exact `shap_impact` in minutes for this prediction) + Global SHAP top-10 bar chart (`shap_global_mean_abs`).

---

### Page 3: Crash Triage — *"How serious could a reported crash be?"* (`/crash-triage`)
**Goal:** Honest post-crash severity screening with plain-English labels, one-click examples, and zero invented codes.

1. **Honest Framing Note (1 line under heading):**
   > *"Post-crash screening demo only: uses details known **after** a crash is reported (crash type, vehicles involved) on NH-9 and NH-2 (2013–2018). Not a crash-prevention tool."*
2. **One-Click Example Presets Bar** (3 interactive pills loaded from `codebook.CRASH_PRESETS`):
   - `Night highway crash: pedestrian / two-wheeler`
   - `Daytime rear-end: car and truck on divided highway`
   - `Foggy morning overturning: single vehicle`
   - Clicking a preset populates all form fields smoothly, updates the active pill highlight, and immediately scores via `POST /api/v1/crash/score`.
3. **Two-Column Split Layout (Desktop: Left 58% Form / Right 42% Sticky Result Panel):**
   - **Left — 3 Cleanly Grouped Input Cards** (every dropdown option formatted via `codebook.format_crash_value()` — never bare numeric codes without verified labels; undocumented codes clearly flagged as `Code X (meaning not documented)`):
     - **Group A — Where & When:** Highway corridor segmented toggle (`NH-9 Pune–Solapur` vs `NH-2 Barwa-Adda–Panagarh`, auto-updating milestone slider bounds `140–260 km` or `390–530 km`), Highway milestone slider + numeric input (`chainage_km`), Area type (`Accident_Location_A`), Hour of day (`00:00–23:00` slider), Day of week (`Mon–Sun`), Month (`Jan–Dec`).
     - **Group B — Road & Weather:** Lane layout (`Road_Feature_E`), Road shape (`Road_Condition_F`), Junction type (`Intersection_Type_G`), Weather (`Weather_Conditions_H`).
     - **Group C — Crash & Vehicles:** Type of crash (`Nature_of_Accident_B1`), Primary vehicle (`Vehicle_Type_Involved_J_V1`), Second vehicle or party (`Vehicle_Type_Involved_J_V2`), Vehicles involved (`Number_of_Vehicles`, 1–30 stepper).
     - Footer actions: `Reset to preset` (secondary) + `Score crash risk` (primary, though live auto-scoring with `250ms` debounce is preferred so users see immediate feedback!).
   - **Right — Sticky Risk Assessment Card:**
     - **Chart 3 — Semi-Circular 3-Zone Risk Gauge** (`Low` / `Elevated` / `High`, mapped directly from `service.risk_band()`):
       - Animated needle/fill arc transitioning smoothly between scores.
       - Center display: Risk Band badge (`Low` / `Elevated` / `High`) + calibrated percentage (e.g., `16.4%`).
       - Vertical tick on the arc marking the F2 screening alert threshold (`7.7%`).
     - **Plain-English Frequency Sentence:**
       > *"Of **100** past crashes like this, about **16** were fatal (highway average: **9** of 100)."*
     - **Suggested Triage Action Box** (from `band.triage_action`):
       - Elevated/High: *"Flag for priority emergency response screening."*
       - Low: *"Below the priority screening cut-off; follow standard response checks."*
     - **Contextual Corridor Link Pill:** `NH-2 Barwa-Adda-Panagarh · km 465 → View on Dangerous Stretches`
     - **Key Factors List** (from `explain_crash_in_words`, up to 4 items):
       - Up-risk items with orange/vermilion `ArrowUpRight` badge (`Raised risk`)
       - Down-risk items with blue `ArrowDownRight` badge (`Lowered risk`)
     - **Utility Actions:** `Download report (CSV/JSON)` + `Copy shareable scenario link`.
4. **Expert Mode Drawer** (only when **Expert Mode = ON**):
   - Binary calibrated probabilities table (`Non-Fatal`, `Fatal`, exact F2 threshold `0.0770`).
   - 3-Class severity probabilities table (`Fatal`, `Grievous`, `Minor/none` from `severity_class_probabilities`).
   - Probability-space local TreeSHAP horizontal bar chart (`drivers`).
   - Global SHAP importance + CV-fold rank stability table (`shap_fold_stability`).
   - Before vs. after sigmoid calibration reliability curve (`reliability_uncalibrated` vs `reliability_calibrated`).

---

### Page 4: Dangerous Stretches — *"Where are highway crashes most common?"* (`/stretches`)
**Goal:** Show clearly *where* crashes cluster along each 1-D highway corridor and honestly separate **crash density** (persistent) from **above-average severity** (not confirmed above chance).

1. **Corridor Selector Segmented Control:**
   - `NH-9 Pune–Solapur (102 active km)` | `NH-2 Barwa-Adda–Panagarh (124 active km)`
2. **Corridor Baseline Summary Strip (3 compact cards):**
   - Total recorded crashes (`1,397` on NH-9 / `1,852` on NH-2)
   - Corridor average severe share (`39.4%` on NH-9 / `50.6%` on NH-2 — *Severe = Fatal or Grievous injury*)
   - Honest statistical verdict pill: *"Crash counts repeat across years; higher local severity is **not** confirmed above chance."*
3. **Chart 4 — 1-D Highway Strip Chart (No GPS Map):**
   - Horizontal axis: Highway milestone (`chainage_km`, e.g. `150 km → 252 km` on NH-9, `398 km → 522 km` on NH-2).
   - Bar height: Crash count per 1-km stretch (`crashes`).
   - Bar fill / outline: Color-blind-safe intensity by severe share (`severe_rate`), with a distinct amber dashed marker for candidate bins where `above_corridor_severe_rate == True`.
   - Callout pins labeling the **Top 5 busiest 1-km stretches**.
   - Clicking any 1-km bar highlights its detail card below and syncs `?km=<int>` in the URL.
   - Caption explaining explicitly: *"Shown as a highway kilometer strip because the public dataset records milestone distance only (no GPS coordinates)."*
4. **Top 5 Plain-Language Stretch Cards** (grid/list sorted by crash count, with a toggle `Sort by: Most crashes | Highest severe share (n ≥ 10)`):
   - Each card shows:
     - Milestone range (`km 155 – 156`)
     - Crash count & severe count (`42 crashes · 21 severe (50%)`)
     - Plain-English confidence badge:
       - **`Possible`** (amber outline): unadjusted lower bound exceeds corridor average, **0 bins pass BH-FDR `q < 0.05`**.
       - **`Consistent with corridor average`** (neutral blue/slate).
     - Action link: `Test a crash at km 155 →` (deep-links to `/crash-triage?corridor=nh9&km=155`).
5. **Expert Mode Tabs** (only when **Expert Mode = ON**):
   - **Tab A — Full 1-km Bins Table:** Searchable, sortable table of `hotspots_bins_{nh9,nh2}.csv` with CSV export.
   - **Tab B — Year-Forward Density Stability:** Multi-year capture bar chart comparing top-10 prior-year bins vs random baseline (`NH-9`: 2015 `1.25×`, 2017 `1.41×`, 2018 `1.71×`; `NH-2`: 2017 single-year `2.81×` with thin-evidence caveat).
   - **Tab C — Multiple-Testing & Permutation Audit:** Displays exact 1,000-shuffle permutation `p`-values (`NH-9: p = 0.286`, `NH-2: p = 0.097`) and BH-FDR minimum `q`-values (`NH-9: min q = 0.449`, `NH-2: min q = 0.072`), proving why no bin is marked "Confirmed".
   - **Tab D — 1-D DBSCAN Comparison:** Shows `hotspots_{nh9,nh2}.csv` side-by-side and explains why fixed-radius DBSCAN (`eps = 0.5 km`) chains dense highways into multi-km corridors (e.g., 44.55 km on NH-2).

---

### Page 5: Help & Trust — *"Can I trust these estimates?"* (`/help`)
**Goal:** Make model accuracy, dataset provenance, limitations, and terminology effortless to understand, with full academic audit tables available in Expert Mode.

Organized into clean horizontal tabs (URL-synced via `?tab=...`):
1. **Tab 1 — Accuracy Scorecards (Simple Default):**
   - **Traffic Forecast Scorecard** (all values read live from `traffic_results.json`):
     - *"Typical error: **1.5 minutes** on 17,327 unseen test hours across 13 Bangalore routes."*
     - *"Beats simply assuming traffic stays the same as last hour (2.98 min error) by **49%**."*
     - *"9 out of 10 actual travel times fall inside the shown 'Likely range' (**90.5%** observed)."*
   - **Crash Triage Scorecard** (all values read live from `severity_results.json`):
     - *"Flags **35%** of reported crashes for priority screening, catching **65%** of fatal crashes (**59 of 91**, **1.85×** better than random)."*
     - *"About **1 in 6** flagged crashes turns out fatal — useful as a triage aid, never a standalone diagnosis."*
     - **Chart 5 — "Model estimated vs. Actually fatal" Bar Chart:** Simple 5-bin comparison from `reliability_calibrated` showing predicted % next to observed fatal %.
     - **Negative Result Callout:** Explains clearly that pre-crash road/weather context alone achieves only **8.8%** fatal recall, which is why the tool is strictly post-crash triage.
2. **Tab 2 — Data Sources & Limits:**
   - Clean comparison table of the 2 datasets (source, exact coverage dates, row count, licence CC BY 4.0, verified external DOI/GitHub links, and known limitations such as whole-minute Google estimates, missing GPS coordinates, 2013–2018 historical crash dates, and undocumented codes).
3. **Tab 3 — Searchable Glossary:**
   - Live filter input (`Search terms...`, debounced `100ms`, highlights matching substring) covering **15 plain-English terms**: *1-hour-ahead forecast, Persistence baseline, Delay index, Likely range (90% interval), Calibrated probability, Screening threshold, Fatal recall, Precision, Lift, Post-crash triage, Chainage (km milestone), Severe crash, Multiple-testing / False discovery, SHAP factor, Rolling-origin validation*.
4. **Tab 4 — System Status:**
   - Clean readiness indicators from `GET /api/v1/health` (`Traffic model: Ready`, `Crash model: Ready`, served model names, artifact timestamps).
   - **Expert Mode only:** Copyable CLI commands to re-verify raw data checksums, retrain models, and run the backend test suite (`python -m citypulse.fetch_data --verify-only`, `python -m citypulse.train_traffic`, `python -m citypulse.train_crash`, `pytest -q`).
5. **Tab 5 — Statistical Validation (Visible in Expert Mode only):**
   - Full traffic test leaderboard (`11` models with day-block bootstrap 95% CIs, RMSE, 3-class macro-F1), paired MAE difference CIs vs persistence & typical-by-hour, and 4-fold rolling-origin CV table.
   - Full crash severity report-time vs context-only comparison table, binary CV model selection (`voting_ensemble` vs `hist_gbm` vs `random_forest`), calibrated vs uncalibrated Brier score paired CI (`-0.0032`, 95% CI `-0.0050` to `-0.0017`), and **Chart 6 — Before/After Calibration Reliability Curve**.

---

## 6. Complete Interactive Buttons, Controls & Micro-Controls Catalog

Every interactive element in the frontend must implement clear **default**, **hover**, **focus-visible**, **active/pressed**, **loading**, and **disabled** states.

| Page | Control / Button | Type | Action / Backend Hook | Loading / Feedback State |
|---|---|---|---|---|
| **Global Shell** | Sidebar collapse button | Icon button | Toggles `256px` ↔ `72px` sidebar rail | Smooth width spring (`220ms`); tooltips appear on collapsed icons |
| **Global Shell** | Nav links (`Home`, `Traffic`, `Crash Triage`, `Dangerous Stretches`, `Help & Trust`) | Route link | Navigates without full reload; preserves `mode` | Sliding active pill indicator (`layoutId="nav-pill"`) |
| **Global Shell** | `Expert mode` switch | Toggle switch | Flips Simple ↔ Expert across all screens; writes `localStorage` | Subtle toast: *"Expert mode enabled — technical drawers unlocked"* |
| **Global Shell** | Theme toggle (`Light / Dark`) | Icon toggle | Switches `data-theme` on `<html>` | Rotating Sun/Moon SVG morph (`200ms`) |
| **Global Shell** | Honesty banner `Learn why →` | Inline link | Navigates to `/help?tab=sources#limits` | Underline reveal on hover |
| **Home** | `Dismiss` (`×`) on 3-step strip | Icon button | Collapses "How it works" strip; stores flag | Height collapse + opacity fade (`200ms`) |
| **Home** | 4 Task Cards + CTA buttons | Clickable card + button | Navigates to `/traffic`, `/crash-triage`, `/stretches`, `/help` | Card lifts `3px`, border accents, right-arrow nudges `+4px` |
| **Traffic** | Route dropdown (13 routes) | Combobox / Select | Updates `?route=`, reloads profile & replay dates | Verdict card shows subtle shimmer overlay while fetching |
| **Traffic** | Date picker | Date input | Updates replay date within valid test dates | Disables out-of-range dates cleanly |
| **Traffic** | Hour selector + `← Prev` / `Next →` | Select + Icon buttons | Steps 1 hour backward/forward in stored replay | Disabled at boundary hours with tooltip (`Earliest/Latest reading`) |
| **Traffic** | `Jump to peak hour` | Ghost pill button | Selects highest-congestion hour on current date | Smooth KPI count-up + ribbon redraw |
| **Traffic** | `Copy share link` | Icon button | Copies full deep-link URL to clipboard | Icon morphs `Link2` → `Check` (`1.5s`) + toast *"Link copied"* |
| **Traffic** | `Download CSV` | Secondary button | Exports current replay window (`time`, `actual`, `predicted`, `lo`, `hi`) | Instant blob download + toast |
| **Traffic** | `When is this route usually busy?` | Accordion button | Expands/collapses 7×24 Heat Strip | Chevron rotates `180°`; height animates smoothly |
| **Traffic** | `Advanced: enter my own readings` | Accordion button | Expands custom forecast form | Chevron rotates `180°` |
| **Traffic** | `Fill from current replay` | Ghost button | Copies last 12h replay readings into custom textarea | Textarea flash highlight (`300ms`) |
| **Traffic** | `Run custom forecast` | Primary button | Calls `POST /api/v1/traffic/forecast` | Inline spinner + disables double-submit; shakes field on validation error |
| **Traffic (Expert)** | Replay window pills (`3d` / `1w` / `2w` / `8w`) | Segmented pills | Zooms multi-week chart range | Sliding pill background + animated chart axis rescale |
| **Traffic (Expert)** | Model overlay chips | Multi-select chips | Toggles comparison lines on multi-week chart | Chip fill toggles + line fades in/out (`200ms`) |
| **Crash Triage** | 3 Example Preset pills | Segmented pills | Fills all 13 form inputs from `codebook.CRASH_PRESETS` & calls `/api/v1/crash/score` | Sliding pill highlight + animated Risk Gauge sweep |
| **Crash Triage** | Highway corridor toggle (`NH-9` / `NH-2`) | Segmented toggle | Switches corridor & resets `chainage_km` to corridor default (`195` or `455`) | Smooth slider range transition |
| **Crash Triage** | Milestone slider + number input | Range + Numeric | Adjusts `chainage_km` within valid corridor bounds | Live debounced re-score (`250ms`) |
| **Crash Triage** | 8 Codebook dropdowns | Searchable Select | Picks verified Zenodo labels (`codebook.CRASH_CODE_LABELS`) | Live debounced re-score; shows subtle warning badge on undocumented codes |
| **Crash Triage** | Vehicles stepper (`-` / `+`) | Number stepper | Increments/decrements `Number_of_Vehicles` (`1–30`) | Tactile scale-down on press (`0.95`) |
| **Crash Triage** | `Reset to preset` | Secondary button | Restores last selected preset defaults | Brief fade pulse on form |
| **Crash Triage** | `Score crash risk` | Primary button | Forces immediate `POST /api/v1/crash/score` | Button spinner if request > `150ms` |
| **Crash Triage** | Corridor badge (`View on Dangerous Stretches →`) | Action pill link | Navigates to `/stretches?highway=<tag>&km=<km>` | Arrow nudges `+4px` on hover |
| **Crash Triage** | `Download assessment` | Secondary button | Downloads JSON/CSV summary of inputs + risk band + factors | Instant download + toast |
| **Stretches** | Highway selector (`NH-9` / `NH-2`) | Segmented toggle | Calls `GET /api/v1/hotspots/{tag}`, updates strip & cards | Sliding toggle + animated bar chart morph |
| **Stretches** | Sort toggle (`Most crashes` / `Highest severe share`) | Pill toggle | Reorders top-5 stretch cards | Framer Motion `layout` smooth card reorder (`260ms`) |
| **Stretches** | Clicking a 1-km bar on Strip Chart | Interactive bar | Highlights matching stretch card & sets `?km=` | Selected bar glows with focus ring; card scrolls into view |
| **Stretches** | `Test a crash at km X →` | Inline card link | Navigates to `/crash-triage?corridor=<tag>&km=<X>` | Opens Crash Triage pre-positioned at that milestone |
| **Stretches (Expert)** | Expert sub-tabs (`1-km table`, `Stability`, `Multiple testing`, `DBSCAN`) | Tab bar | Switches Expert evidence view | Sliding underline indicator (`layoutId="stretch-tab"`) |
| **Help & Trust** | Section tabs (`Scorecards`, `Sources`, `Glossary`, `Status`, `Validation`) | Tab bar | Updates `?tab=` and swaps panel | Sliding underline + crossfade (`180ms`) |
| **Help & Trust** | Glossary search box + `Clear` (`×`) | Search input | Filters 15 glossary cards live + highlights query | Smooth filtered list layout animation; shows empty-state hint if 0 matches |
| **Help & Trust (Expert)** | `Copy command` buttons on CLI snippets | Icon button | Copies Python/pytest command to clipboard | Morphs `Copy` → `Check` (`1.5s`) + toast |

---

## 7. Animations & Micro-Interactions Specification

Animations in CityPulse exist to **clarify state changes and guide attention**, never to distract or slow the user down.

### Global Motion Tokens
```css
:root {
  --ease-standard: cubic-bezier(0.22, 1, 0.36, 1); /* snappy deceleration */
  --ease-emphasis: cubic-bezier(0.16, 1, 0.3, 1);  /* hero entrances & gauge sweeps */
  --ease-exit:     cubic-bezier(0.4, 0, 1, 1);     /* quick clean exits */

  --dur-micro:  140ms; /* hovers, button presses, icon morphs */
  --dur-ui:     220ms; /* tabs, accordions, pill slides, toasts */
  --dur-data:   420ms; /* KPI count-ups, chart redraws, gauge needle */
  --dur-enter:  320ms; /* page transitions, staggered card entrances */
}
```

### Mandatory Reduced-Motion Rule
Every animation must respect OS accessibility preferences:
```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}
```
In Framer Motion, wrap the app root in `<MotionConfig reducedMotion="user">` so spring/layout transitions automatically degrade to instant opacity swaps.

### Specific Animation Behaviors

| Interaction | Animation Spec | Timing & Easing |
|---|---|---|
| **Page Navigation Transition** | Outgoing content fades out (`opacity: 1 → 0`), incoming content enters with subtle upward glide (`opacity: 0 → 1`, `translateY: 8px → 0`). | `220ms`, `--ease-standard` |
| **Home 4-Card Staggered Entrance** | Cards enter sequentially (`delay = index * 55ms`) from `translateY(12px), opacity: 0` to rest. Runs once per session/mount. | `320ms` each, `--ease-emphasis` |
| **Task Card Hover & Press** | Hover: `translateY(-3px)`, soft elevation shadow, CTA arrow shifts `translateX(+4px)`. Active/Press: `scale(0.99)`. | `160ms`, `--ease-standard` |
| **Sliding Active Pill (Sidebar, Presets, Tabs)** | Shared-element background pill glides smoothly from the previous active item to the newly clicked item (`layoutId`). | Spring (`stiffness: 420, damping: 34`) |
| **KPI Number Count-Up** | Travel-time minutes (`28 min`), delta, and crash `per 100` count smoothly interpolate from previous value to new value using `tabular-nums`. | `420ms`, `--ease-emphasis` |
| **Crash Risk Gauge Sweep** | Semi-circular SVG arc stroke-dashoffset and needle rotation animate smoothly to the new calibrated probability; semantic arc color crossfades (`Low` → `Elevated` → `High`). | `480ms`, `--ease-emphasis` |
| **High-Risk Alert Pulse** | When `band.level === "High"`, the status pill emits **one** gentle outer ring ripple (`scale: 1 → 1.25`, `opacity: 0.45 → 0`) on state arrival (never an infinite flashing loop). | `650ms`, runs `1` time on transition |
| **Forecast Ribbon Chart Draw** | Historical line draws left-to-right on first load (`stroke-dashoffset`); shaded 90% confidence ribbon fades in (`opacity: 0 → 0.22`) right after the origin divider; hover shows a vertical magnetic crosshair snapping cleanly to hourly readings. | `450ms` draw + `200ms` ribbon fade |
| **7×24 Heat Strip Cell Hover** | Hovered cell scales `1.08` with a crisp `2px` high-contrast border and instant floating tooltip anchored without viewport overflow. | `120ms`, `--ease-standard` |
| **Accordions & Expert Drawers** | Smooth height transition (`0 → auto`) with inner content fading in (`opacity: 0 → 1`) and header chevron rotating `0° → 180°`. | `240ms`, `--ease-standard` |
| **Skeleton Loading Shimmers** | Subtle diagonal light sweep over placeholder cards matching exact final layout dimensions (prevents Cumulative Layout Shift / CLS). | `1400ms` linear shimmer while fetching |
| **Toast Notifications** | Slide in from bottom-right (`translateY: 16px → 0`, `opacity: 0 → 1`), auto-dismiss after `3.0s` (pauses on hover), dismissible via `×`. | `220ms` enter / `160ms` exit |
| **Form Validation Error Shake** | If custom traffic durations fail validation (e.g., negative or < 2 values), the offending input gets a crisp border highlight and a subtle 3-cycle horizontal micro-shake (`±4px`). | `280ms`, `--ease-standard` |

---

## 8. Data Visualizations Specification

| # | Chart | Page | Visual Encoding | Interactive Tooltip & Annotations | Empty / Fallback State |
|---|---|---|---|---|---|
| **1** | **Forecast Ribbon Chart** | `/traffic` | X: Timestamp (last 12h + forecast +1h); Y: Travel time (min). Solid line = past actuals; vertical dashed line = forecast origin; shaded band = 90% interval; bold circle = forecast; hollow diamond = actual outcome; faint horizontal tick = usual for hour. | Hover any hour to inspect exact timestamp, observed min, and delay vs free-flow. | *"No replay readings available for this date."* + button to jump to latest valid date. |
| **2** | **7×24 Usual-Pattern Heat Strip** | `/traffic` (collapsible) | X: Hour (`00–23`); Y: Day (`Mon–Sun`); Fill: sequential perceptually uniform palette (light cream → deep blue/indigo) mapped to `median_minutes`. | Shows `Tue 18:00 · Typical 34 min (n = 14 observations)`. Active replay slot outlined in high-contrast border. | *"Profile unavailable — run `train_traffic` to generate `traffic_profile.csv`."* |
| **3** | **3-Zone Semi-Circular Risk Gauge** | `/crash-triage` | 180° arc segmented at `0% → threshold (7.7%)` (`Low`, blue), `7.7% → high_cutoff (14%)` (`Elevated`, amber), `14% → 100%` (capped visually at `40%` scale with `+` overflow tick so realistic `1–35%` crash probabilities are legible!). | Hover threshold tick: *"Priority alert cut-off: 7.7% (tuned on training crashes for F2 recall)"*. | Static neutral gray arc with prompt *"Choose a preset or enter crash details to score."* |
| **4** | **1-D Highway Strip Chart** | `/stretches` | X: Highway milestone `chainage_km` (1-km bins); Y: Crash count (`crashes`). Bar fill encodes `severe_rate`; amber dashed top cap marks `above_corridor_severe_rate`. Top 5 bins annotated with milestone callouts. | Shows `km 155–156 · 42 crashes · 21 severe (50.0%) · Corridor avg 39.4% · Status: Possible (not confirmed after multiple-testing adjustment)`. | *"Hotspot bins CSV missing for this corridor."* |
| **5** | **Model Estimated vs. Actually Fatal Bars** | `/help` (Simple) | Grouped horizontal or vertical bars across calibration buckets from `reliability_calibrated`: Paired bars for *"Model estimated %"* vs *"Actually fatal %"* with sample size `n`. | Shows exact predicted %, observed %, and bin count `n` in plain English. | Hidden with note if `severity_results.json` missing. |
| **6** | **Before/After Calibration & SHAP Charts** | `/help` & Expert drawers | (a) Reliability curve: diagonal perfect-calibration dashed line + uncalibrated curve vs sigmoid-calibrated curve. (b) Local/Global SHAP: diverging horizontal bar chart centered at `0` (`--status-high` right = pushed up, `--status-low` left = pulled down). | Exact raw SHAP value (minutes for traffic, probability points for crash) + feature value. | Shows *"Run model training to populate Expert diagnostics."* |

---

## 9. Responsive Layout, Accessibility (WCAG 2.1 AA) & Error States

### Responsive Breakpoints
- **Desktop (`≥ 1280px`):** Fixed collapsible sidebar (`256px`), 2×2 Home grid, 2-column Crash Triage split (sticky right Result Panel), full-width Strip & Ribbon charts.
- **Tablet (`768px – 1279px`):** Collapsed icon-rail sidebar (`72px`) by default, 2×2 Home grid, Crash Triage stacks Result Panel above or sticky-bottom summary drawer, charts scale cleanly.
- **Mobile (`< 768px`):** Top bar with hamburger menu → slide-over navigation drawer; single-column stacked cards; sticky bottom Verdict / Risk mini-bar on Crash Triage that expands on tap; touch targets minimum `44×44 px`.

### Accessibility Checklist (WCAG 2.1 AA)
- **Contrast:** ≥ `4.5:1` for normal text, ≥ `3:1` for large text, icons, and chart graphical objects in both Light and Dark modes.
- **Keyboard Navigation:** Full `Tab` / `Shift+Tab` traversal, `Enter` / `Space` activation, `Escape` closes drawers/dropdowns/modals, arrow keys navigate segmented pills and tabs (`role="tablist"`, `aria-selected`).
- **Screen Readers:**
  - `aria-live="polite"` regions on the Traffic Verdict Card and Crash Risk Card so score updates are announced cleanly without interrupting.
  - Every chart includes a visually hidden (`sr-only`) plain-English summary table or description (`aria-describedby`).
  - Form inputs bound to explicit `<label htmlFor>` and `aria-describedby` error messages (`role="alert"`).
- **Color Independence:** Every status badge and chart legend uses shape/icon/pattern + text label in addition to color.

### Friendly Error & Unavailable States
Never expose raw Python tracebacks or cryptic HTTP 500 JSON to end users.

| Failure Condition | Friendly User Message | Recovery Action |
|---|---|---|
| **Missing artifacts** (`health.all_ready === false`) | *"Some pre-computed model files aren't ready yet. Available tools still work; missing ones are paused."* | Lists which section is unavailable (`Traffic` or `Crash`); links to `/help?tab=status` (and shows training command in Expert Mode). |
| **Invalid custom traffic durations** (e.g., `< 2` numbers, `< 1` or `> 300` min, empty commas) | Displays the exact clean message from `predict.parse_durations_input()` / `forecast_traffic()` inline below the textarea with gentle error shake. | `Fill from current replay` quick-fix button. |
| **Invalid crash milestone** (outside `140–260 km` or `390–530 km`) | *"Milestone must be between 140–260 km (NH-9) or 390–530 km (NH-2)."* | Auto-clamps slider; offers `Reset to corridor midpoint`. |
| **Backend API unreachable / timeout** | *"Couldn't reach the CityPulse backend service right now."* | `Retry` primary button + quiet status link. |
| **Glossary search has 0 matches** | *"No glossary terms match '<query>'."* | `Clear search` button. |

---

## 10. Frontend QA & Usability Acceptance Checklist

Before calling any CityPulse frontend implementation complete, verify all items below:

### Automated Checks
- [ ] **All 5 routes render cleanly** (`/`, `/traffic`, `/crash-triage`, `/stretches`, `/help`) in both **Simple** and **Expert** modes, Light and Dark themes, desktop (`1440px`) and mobile (`375px`).
- [ ] **Zero invented crash labels:** Assert every rendered dropdown option and factor bullet matches `backend/citypulse/codebook.py`; undocumented codes render `"Code <x> (meaning not documented)"`.
- [ ] **Zero jargon leak in Simple Mode:** Automated copy check verifies `MAE`, `RMSE`, `Brier`, `F2`, `SHAP`, `BH-FDR`, `DBSCAN`, and `chainage` do not appear in default Simple Mode visible text (outside Help Glossary definitions).
- [ ] **Graceful unavailable state:** Starting the frontend against an empty `artifacts/` directory renders friendly unavailable cards on affected pages with **zero unhandled console errors**.
- [ ] **Deep links & presets:** All 3 crash presets score without error; sharing a `/traffic?route=...&ts=...` or `/stretches?highway=nh9&km=155` URL restores the exact state.
- [ ] **Accessibility audit:** Axe / Lighthouse Accessibility score ≥ `95`, keyboard-only flow works end-to-end, `prefers-reduced-motion: reduce` disables motion cleanly.

### 5-Person First-Time Usability Test (Pass ≥ 4/5 Without Hints)
1. **10-Second Clarity:** Ask a new user on Home: *"What does this app do, and is it live data?"* — must correctly recognize it is a past-data demo with two separate datasets.
2. **Traffic Replay:** *"Check how busy Silk Board → Electronic City was on a recent evening and tell me whether the estimate was close."* — completed in < 30 seconds with zero typing.
3. **Crash Triage:** *"Try a night pedestrian crash and explain what the risk result means in plain words."* — must state the risk level and "X out of 100" meaning without confusing it with crash prevention.
4. **Dangerous Stretches:** *"Which 1-km stretch on NH-9 had the most crashes, and is higher severity statistically confirmed?"* — must correctly answer "Possible / not confirmed above chance."
5. **Trust & Jargon:** *"Find out what 'calibrated probability' means and where the highway crash data came from."* — located in Help & Trust in < 20 seconds.
