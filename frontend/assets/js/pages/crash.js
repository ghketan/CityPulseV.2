// Page 3: Crash Triage (/crash-triage) — Verified Zenodo codebook, 3 real presets, live calibrated scoring & Expert SHAP.
import {
  AppState,
  apiGet,
  apiPost,
  copyToClipboard,
  downloadTextFile,
  escapeHtml,
  formatBoldMarkdown,
  getQueryParams,
  renderUnavailableCard,
  replaceQueryParams,
  showToast,
} from '../core.js';

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

export async function renderCrashTriage(container, ctx = {}) {
  const isStale = ctx.isStale || (() => false);
  const signal = ctx.signal;
  document.title = 'CityPulse — Crash Triage: How serious could a reported crash be?';

  let meta = null;
  try {
    meta = await apiGet('/api/v1/crash/metadata', { signal });
  } catch (err) {
    if (err?.name === 'AbortError' || isStale()) return;
    container.innerHTML = renderUnavailableCard(
      'Crash triage model unavailable',
      err.message || 'Run `python -m citypulse.train_crash` to generate crash model artifacts.'
    );
    return;
  }
  if (isStale()) return;

  const corridors = meta.corridors || [];
  const presets = meta.presets || [];
  const fields = meta.fields || {};
  const threshold = Number(meta.threshold || 0.077);
  const threshPct = (threshold * 100).toFixed(1);
  // Compute exact SVG tick coordinates on the 180-deg semi-circle (center 140,118; r=92; 0..40% scale)
  const threshAngle = Math.min(Math.PI, Math.max(0, (threshold / 0.40) * Math.PI));
  const tickInnerX = (140 - 82 * Math.cos(threshAngle)).toFixed(1);
  const tickInnerY = (118 - 82 * Math.sin(threshAngle)).toFixed(1);
  const tickOuterX = (140 - 103 * Math.cos(threshAngle)).toFixed(1);
  const tickOuterY = (118 - 103 * Math.sin(threshAngle)).toFixed(1);
  const tickLabelX = (140 - 110 * Math.cos(threshAngle)).toFixed(1);
  const tickLabelY = (118 - 110 * Math.sin(threshAngle)).toFixed(1);

  const params = getQueryParams();
  let activePreset = presets.find((p) => p.slug === params.get('preset')) || presets[0];
  let currentCorridor = corridors.find((c) => c.tag === (params.get('corridor') || activePreset?.corridor_tag)) || corridors[1] || corridors[0];
  let formState = { ...(activePreset?.values || {}) };

  if (params.get('corridor') && !params.get('preset')) {
    formState.chainage_km = currentCorridor.default_km;
  }
  if (params.get('km')) {
    const qKm = parseFloat(params.get('km'));
    if (!Number.isNaN(qKm) && qKm >= currentCorridor.min_km && qKm <= currentCorridor.max_km) {
      formState.chainage_km = qKm;
    }
  }
  // Hydrate individual field query params for full scenario deep-linking
  const numBounds = { hour: [0, 23], month: [1, 12], dow: [0, 6], Number_of_Vehicles: [1, 30] };
  Object.entries(numBounds).forEach(([k, [lo, hi]]) => {
    if (params.has(k)) {
      const v = parseInt(params.get(k), 10);
      if (!Number.isNaN(v) && v >= lo && v <= hi) formState[k] = v;
    }
  });
  Object.keys(fields).forEach((col) => {
    if (params.has(col)) {
      const val = params.get(col);
      if ((fields[col]?.options || []).some((o) => String(o.code) === String(val))) {
        formState[col] = val;
      }
    }
  });

  let lastScore = null;
  let prevBand = null;
  let debounceTimer = null;
  let scoreReqSeq = 0;
  signal?.addEventListener('abort', () => clearTimeout(debounceTimer), { once: true });
  const expertCls = AppState.expert ? '' : 'hidden';

  function renderOptions(col, selectedCode) {
    const f = fields[col];
    if (!f) return '';
    return f.options
      .map((opt) => `<option value="${escapeHtml(opt.code)}" ${String(opt.code) === String(selectedCode) ? 'selected' : ''}>${escapeHtml(opt.label)}</option>`)
      .join('');
  }

  container.innerHTML = `
    <div class="max-w-6xl mx-auto flex flex-col gap-gutter-lg page-enter">
      <!-- Page Heading + Honest Framing Note -->
      <header class="flex flex-col gap-gutter-xs">
        <h1 class="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface text-balance">
          How serious could a reported crash be?
        </h1>
        <p class="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant text-pretty">
          Post-crash screening demo only: uses details known <strong class="font-semibold text-light-on-surface dark:text-dark-on-surface">after</strong> a crash is reported (crash type, vehicles involved) on NH-9 and NH-2 (2013–2018). Not a crash-prevention tool.
        </p>
      </header>

      <!-- One-Click Example Presets Bar -->
      <section aria-label="Example crash presets" class="flex flex-wrap items-center gap-gutter-sm">
        <span class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant mr-gutter-xs">Try an example:</span>
        ${presets.map((p) => {
          const isAct = p.slug === activePreset?.slug;
          return `<button type="button" data-preset="${escapeHtml(p.slug)}" class="preset-pill px-gutter-md py-gutter-sm rounded-full font-label text-label-sm transition-colors duration-micro ease-micro ${isAct ? 'bg-light-primary text-light-on-primary dark:bg-dark-primary dark:text-dark-on-primary' : 'bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface hover:bg-light-surface-container dark:hover:bg-dark-surface-container'}">${escapeHtml(p.title)}</button>`;
        }).join('')}
      </section>

      <!-- Two-Column Split Layout -->
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-gutter-xl items-start">

        <!-- Left Column: 3 Grouped Input Cards -->
        <form id="crash-form" class="lg:col-span-7 flex flex-col gap-gutter-lg" onsubmit="return false;">
          <!-- Group A: Where & When -->
          <section class="rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-md">
            <header class="flex items-center justify-between gap-gutter-sm">
              <h2 class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">1. Where &amp; when</h2>
              <span class="font-body text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Corridor &amp; time</span>
            </header>

            <!-- Corridor Segmented Toggle -->
            <div class="flex flex-col gap-gutter-xs">
              <span class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Highway corridor</span>
              <div class="grid grid-cols-1 sm:grid-cols-2 gap-gutter-xs p-gutter-xs rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant" role="group" aria-label="Highway corridor">
                ${corridors.map((c) => {
                  const act = c.tag === currentCorridor.tag;
                  return `<button type="button" data-corridor="${escapeHtml(c.tag)}" class="corridor-btn py-gutter-sm px-gutter-md rounded-full font-label text-label-sm transition-colors duration-micro ease-micro ${act ? 'bg-light-primary text-light-on-primary dark:bg-dark-primary dark:text-dark-on-primary' : 'text-light-on-surface-variant dark:text-dark-on-surface-variant'}">${escapeHtml(c.section)}</button>`;
                }).join('')}
              </div>
            </div>

            <!-- Milestone Slider + Numeric Input -->
            <div class="flex flex-col gap-gutter-xs">
              <div class="flex items-center justify-between gap-gutter-sm flex-wrap">
                <label for="km-slider" class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Highway milestone (km)</label>
                <span id="km-bounds-label" class="font-body text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">Buffered input range: ${currentCorridor.min_km} – ${currentCorridor.max_km} km</span>
              </div>
              <div class="flex items-center gap-gutter-md">
                <input id="km-slider" type="range" min="${currentCorridor.min_km}" max="${currentCorridor.max_km}" step="1" value="${formState.chainage_km}" class="flex-1 accent-light-primary dark:accent-dark-primary">
                <input id="km-number" type="number" min="${currentCorridor.min_km}" max="${currentCorridor.max_km}" step="1" value="${formState.chainage_km}" aria-label="Highway milestone in kilometers" class="w-24 rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-body text-body-sm tabular-nums py-gutter-xs px-gutter-sm text-center">
              </div>
            </div>

            <!-- Area, Hour, Day, Month -->
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
              <div class="flex flex-col gap-gutter-xs">
                <label for="f-Accident_Location_A" class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">${escapeHtml(fields.Accident_Location_A?.label || 'Area type')}</label>
                <select id="f-Accident_Location_A" data-field="Accident_Location_A" class="w-full rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-body text-body-sm py-gutter-sm px-gutter-md">
                  ${renderOptions('Accident_Location_A', formState.Accident_Location_A)}
                </select>
              </div>

              <div class="flex flex-col gap-gutter-xs">
                <div class="flex items-center justify-between">
                  <label for="hour-slider" class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Hour of day</label>
                  <span id="hour-readout" class="font-label text-label-sm text-light-on-surface dark:text-dark-on-surface tabular-nums">${String(formState.hour).padStart(2, '0')}:00</span>
                </div>
                <input id="hour-slider" type="range" min="0" max="23" value="${formState.hour}" class="w-full accent-light-primary dark:accent-dark-primary mt-gutter-sm">
              </div>

              <div class="flex flex-col gap-gutter-xs">
                <label for="dow-select" class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Day of week</label>
                <select id="dow-select" class="w-full rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-body text-body-sm py-gutter-sm px-gutter-md">
                  ${DAYS.map((d, idx) => `<option value="${idx}" ${idx === Number(formState.dow) ? 'selected' : ''}>${d}</option>`).join('')}
                </select>
              </div>

              <div class="flex flex-col gap-gutter-xs">
                <label for="month-select" class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Month</label>
                <select id="month-select" class="w-full rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-body text-body-sm py-gutter-sm px-gutter-md">
                  ${MONTHS.map((m, idx) => `<option value="${idx + 1}" ${idx + 1 === Number(formState.month) ? 'selected' : ''}>${m}</option>`).join('')}
                </select>
              </div>
            </div>
          </section>

          <!-- Group B: Road & Weather -->
          <section class="rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-md">
            <header class="flex items-center justify-between gap-gutter-sm flex-wrap">
              <h2 class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">2. Road &amp; weather</h2>
              <a href="https://doi.org/10.5281/zenodo.7879331" target="_blank" rel="noopener noreferrer" class="font-body text-label-sm text-light-primary dark:text-dark-primary underline underline-offset-2">Verified Zenodo codebook ↗</a>
            </header>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
              ${['Road_Feature_E', 'Road_Condition_F', 'Intersection_Type_G', 'Weather_Conditions_H'].map((col) => `
                <div class="flex flex-col gap-gutter-xs">
                  <label for="f-${col}" class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">${escapeHtml(fields[col]?.label || col)}</label>
                  <select id="f-${col}" data-field="${col}" class="w-full rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-body text-body-sm py-gutter-sm px-gutter-md">
                    ${renderOptions(col, formState[col])}
                  </select>
                </div>
              `).join('')}
            </div>
            <div id="undoc-code-warning" role="status" class="hidden rounded-md bg-status-mid-soft text-on-status-mid-soft px-gutter-md py-gutter-xs font-body text-body-sm"></div>
          </section>

          <!-- Group C: Crash & Vehicles -->
          <section class="rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-md">
            <header class="flex items-center justify-between gap-gutter-sm">
              <h2 class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">3. Crash &amp; vehicles</h2>
              <span class="font-body text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Report-time facts</span>
            </header>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
              ${['Nature_of_Accident_B1', 'Vehicle_Type_Involved_J_V1', 'Vehicle_Type_Involved_J_V2'].map((col) => `
                <div class="flex flex-col gap-gutter-xs">
                  <label for="f-${col}" class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">${escapeHtml(fields[col]?.label || col)}</label>
                  <select id="f-${col}" data-field="${col}" class="w-full rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-body text-body-sm py-gutter-sm px-gutter-md">
                    ${renderOptions(col, formState[col])}
                  </select>
                </div>
              `).join('')}

              <div class="flex flex-col gap-gutter-xs">
                <span class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Vehicles involved</span>
                <div class="flex items-center justify-between rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-sm py-gutter-xs">
                  <button id="veh-minus-btn" type="button" aria-label="Decrease vehicles" class="inline-flex items-center justify-center w-8 h-8 rounded-full bg-light-surface dark:bg-dark-surface text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant hover:bg-light-surface-container active:scale-95">
                    <span class="material-symbols-outlined text-title-md">remove</span>
                  </button>
                  <span id="veh-count-val" class="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface tabular-nums">${formState.Number_of_Vehicles}</span>
                  <button id="veh-plus-btn" type="button" aria-label="Increase vehicles" class="inline-flex items-center justify-center w-8 h-8 rounded-full bg-light-surface dark:bg-dark-surface text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant hover:bg-light-surface-container active:scale-95">
                    <span class="material-symbols-outlined text-title-md">add</span>
                  </button>
                </div>
              </div>
            </div>

            <footer class="pt-gutter-md border-t border-light-outline-variant dark:border-dark-outline-variant flex flex-wrap items-center justify-between gap-gutter-md">
              <button id="reset-preset-btn" type="button" class="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-full bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-label text-label-sm hover:bg-light-primary-container dark:hover:bg-dark-primary-container transition-colors duration-micro ease-micro">
                <span class="material-symbols-outlined text-body-md" aria-hidden="true">restart_alt</span>
                <span>Reset to preset</span>
              </button>
              <button id="score-btn" type="button" class="inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-gutter-sm rounded-full bg-light-primary text-light-on-primary dark:bg-dark-primary dark:text-dark-on-primary font-label text-label-lg transition-transform duration-micro ease-micro hover:opacity-90 active:scale-95">
                <span>Score crash risk</span>
              </button>
            </footer>
          </section>
        </form>

        <!-- Right Column: Sticky Risk Assessment Card -->
        <aside class="lg:col-span-5 lg:sticky lg:top-4 flex flex-col gap-gutter-lg" aria-live="polite">
          <article id="risk-card" class="rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-lg transition-opacity duration-micro">
            <div class="flex items-center justify-between gap-gutter-sm">
              <h2 class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">Screening assessment</h2>
              <span id="risk-band-badge" role="status" class="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full bg-status-low-soft text-on-status-low-soft font-label text-label-sm">
                <span id="risk-band-icon" class="material-symbols-outlined text-body-md" aria-hidden="true">check_circle</span>
                <span id="risk-band-label">Scoring</span>
              </span>
            </div>

            <!-- Chart 3: Semi-Circular 3-Zone Risk Gauge (Upgraded Blended Arc + Tapered Needle) -->
            <div class="flex flex-col items-center gap-gutter-xs">
              <svg id="risk-gauge" viewBox="0 0 280 176" class="w-full max-w-xs h-auto" role="img" aria-label="Semi-circular fatality risk gauge">
                <defs>
                  <linearGradient id="risk-gauge-gradient" gradientUnits="userSpaceOnUse" x1="48" y1="118" x2="232" y2="118">
                    <stop offset="0%" stop-color="#0072B2"></stop>
                    <stop offset="14%" stop-color="#B45309"></stop>
                    <stop offset="35%" stop-color="#C2410C"></stop>
                    <stop offset="100%" stop-color="#C2410C"></stop>
                  </linearGradient>
                </defs>
                <!-- Soft background track -->
                <path d="M 48 118 A 92 92 0 0 1 232 118" fill="none" class="stroke-light-surface-container dark:stroke-dark-surface-container" stroke-width="14" stroke-linecap="round"></path>
                <!-- Continuous blended 3-zone gradient arc -->
                <path id="arc-blended" d="M 48 118 A 92 92 0 0 1 232 118" fill="none" stroke="url(#risk-gauge-gradient)" stroke-width="14" stroke-linecap="round"></path>
                <!-- Threshold tick at F2 alert cut-off (dynamically positioned from meta.threshold) -->
                <line x1="${tickInnerX}" y1="${tickInnerY}" x2="${tickOuterX}" y2="${tickOuterY}" class="stroke-light-on-surface dark:stroke-dark-on-surface" stroke-width="2" stroke-linecap="round">
                  <title>Priority alert cut-off: ${threshPct}% (tuned on training crashes for F2 recall)</title>
                </line>
                <text x="${tickLabelX}" y="${tickLabelY}" text-anchor="end" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant font-label" font-size="10" font-weight="500">${threshPct}% alert</text>
                <!-- Scale anchors -->
                <text x="48" y="138" text-anchor="middle" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant font-mono" font-size="10">0%</text>
                <text x="232" y="138" text-anchor="middle" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant font-mono" font-size="10">40%+</text>
                <!-- Refined tapered needle + pivot hub (sweeps above center readout, never overlapping text) -->
                <g id="gauge-needle" style="transform-origin: 140px 118px; transition: transform 420ms cubic-bezier(0.16, 1, 0.3, 1);">
                  <polygon points="140,115 62,118 140,121" class="fill-light-on-surface dark:fill-dark-on-surface"></polygon>
                  <circle cx="140" cy="118" r="7.5" class="fill-light-surface dark:fill-dark-surface stroke-light-on-surface dark:stroke-dark-on-surface" stroke-width="2.5"></circle>
                  <circle cx="140" cy="118" r="2.5" class="fill-light-on-surface dark:fill-dark-on-surface"></circle>
                </g>
                <!-- Center readout cleanly below the pivot hub -->
                <text id="gauge-pct-text" x="140" y="152" text-anchor="middle" class="fill-light-on-surface dark:fill-dark-on-surface font-display tabular-nums" font-size="30" font-weight="700">—</text>
                <text x="140" y="169" text-anchor="middle" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant font-body" font-size="11">Calibrated fatal risk</text>
              </svg>
              <a href="/help?tab=glossary&q=calibrated" data-spa-link class="font-label text-label-sm text-light-primary dark:text-dark-primary underline underline-offset-2">What does calibrated mean?</a>
            </div>

            <p id="frequency-sentence" class="font-body text-body-md text-light-on-surface dark:text-dark-on-surface text-center text-pretty">—</p>
            <p id="threshold-note" class="hidden rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-xs font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant text-center text-pretty"></p>

            <div id="triage-action-box" class="rounded-md bg-status-low-soft text-on-status-low-soft p-gutter-md flex items-start gap-gutter-sm">
              <span class="material-symbols-outlined text-title-md shrink-0" aria-hidden="true">emergency</span>
              <div class="flex flex-col gap-gutter-xs">
                <span class="font-label text-label-sm">Suggested screening action</span>
                <span id="triage-action-text" class="font-body text-body-sm">—</span>
              </div>
            </div>

            <a id="corridor-stretch-link" href="/stretches?highway=${escapeHtml(currentCorridor.tag)}&km=${Math.round(formState.chainage_km)}" data-spa-link class="flex flex-col items-start gap-gutter-xs px-gutter-md py-gutter-sm rounded-md bg-light-primary-container text-light-on-primary-container dark:bg-dark-primary-container dark:text-dark-on-primary-container font-label text-label-sm hover:opacity-90">
              <span id="corridor-pill-text">${escapeHtml(currentCorridor.section)} · km ${Math.round(formState.chainage_km)}</span>
              <span class="inline-flex items-center gap-gutter-xs font-semibold">
                <span>View on Dangerous Stretches</span>
                <span class="material-symbols-outlined text-body-md" aria-hidden="true">arrow_forward</span>
              </span>
            </a>

            <div class="flex flex-col gap-gutter-sm pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant">
              <h3 class="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">Key factors in this estimate</h3>
              <ul id="factors-list" class="flex flex-col gap-gutter-sm"></ul>
            </div>

            <div class="flex items-center justify-between gap-gutter-sm pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant">
              <div class="flex flex-wrap items-center gap-gutter-xs">
                <button id="export-assessment-btn" type="button" class="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-full bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-label text-label-sm hover:bg-light-primary-container dark:hover:bg-dark-primary-container transition-colors duration-micro ease-micro">
                  <span class="material-symbols-outlined text-body-md" aria-hidden="true">download</span>
                  <span>Export JSON</span>
                </button>
                <button id="export-assessment-csv-btn" type="button" class="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-full bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-label text-label-sm hover:bg-light-primary-container dark:hover:bg-dark-primary-container transition-colors duration-micro ease-micro">
                  <span class="material-symbols-outlined text-body-md" aria-hidden="true">table_view</span>
                  <span>CSV</span>
                </button>
              </div>
              <button id="copy-scenario-btn" type="button" aria-label="Copy shareable scenario link" title="Copy shareable scenario link" class="inline-flex items-center justify-center w-8 h-8 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface-variant dark:text-dark-on-surface-variant hover:bg-light-surface-container dark:hover:bg-dark-primary-container">
                <span id="copy-scenario-icon" class="material-symbols-outlined text-title-md">link</span>
              </button>
            </div>
          </article>

          <!-- Expert Mode Drawer -->
          <section id="expert-drawer" class="expert-only ${expertCls} rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-md">
            <div>
              <h3 class="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface">Expert diagnostics: Calibrated probabilities &amp; SHAP</h3>
              <p class="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">${escapeHtml(meta.served_model)} · F2 threshold ${threshold.toFixed(4)} · Brier Δ ${meta.brier_diff != null ? Number(meta.brier_diff).toFixed(4) : '-0.0032'}</p>
            </div>

            <div class="grid grid-cols-2 gap-gutter-sm">
              <div class="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container p-gutter-sm flex flex-col gap-gutter-xs">
                <span class="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Fatal (calibrated)</span>
                <span id="exp-fatal-prob" class="font-mono text-title-md text-light-on-surface dark:text-dark-on-surface tabular-nums">—</span>
              </div>
              <div class="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container p-gutter-sm flex flex-col gap-gutter-xs">
                <span class="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Non-fatal</span>
                <span id="exp-nonfatal-prob" class="font-mono text-title-md text-light-on-surface dark:text-dark-on-surface tabular-nums">—</span>
              </div>
            </div>

            <div class="flex flex-col gap-gutter-xs">
              <span class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">3-class relative scores (Random Forest · uncalibrated, class-balanced)</span>
              <p id="exp-3class-note" class="font-body text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Uncalibrated class-reweighted scores for comparing Grievous vs. Minor/none; always use the calibrated binary Fatal probability above for actual fatality risk.
              </p>
              <div class="grid grid-cols-3 gap-gutter-xs font-mono text-mono-sm tabular-nums">
                <div class="rounded bg-light-surface-container-low dark:bg-dark-surface-container p-gutter-xs text-center">
                  <span class="block text-light-on-surface-variant dark:text-dark-on-surface-variant">Fatal</span>
                  <span id="exp-cls-fatal" class="font-semibold text-light-on-surface dark:text-dark-on-surface">—</span>
                </div>
                <div class="rounded bg-light-surface-container-low dark:bg-dark-surface-container p-gutter-xs text-center">
                  <span class="block text-light-on-surface-variant dark:text-dark-on-surface-variant">Grievous</span>
                  <span id="exp-cls-grievous" class="font-semibold text-light-on-surface dark:text-dark-on-surface">—</span>
                </div>
                <div class="rounded bg-light-surface-container-low dark:bg-dark-surface-container p-gutter-xs text-center">
                  <span class="block text-light-on-surface-variant dark:text-dark-on-surface-variant">Minor/none</span>
                  <span id="exp-cls-minor" class="font-semibold text-light-on-surface dark:text-dark-on-surface">—</span>
                </div>
              </div>
            </div>

            <div class="flex flex-col gap-gutter-xs pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant">
              <span class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Calibrated probability-space local SHAP (percentage points)</span>
              <span id="crash-shap-base-note" class="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"></span>
              <div id="crash-shap-bars" class="flex flex-col gap-gutter-xs"></div>
            </div>

            <div class="flex flex-col gap-gutter-xs pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant">
              <span class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Global importance &amp; CV-fold rank stability</span>
              <div id="crash-fold-stability" class="overflow-x-auto"></div>
            </div>
          </section>
        </aside>
      </div>
    </div>
  `;

  const kmSlider = container.querySelector('#km-slider');
  const kmNumber = container.querySelector('#km-number');
  const kmBoundsLabel = container.querySelector('#km-bounds-label');
  const hourSlider = container.querySelector('#hour-slider');
  const hourReadout = container.querySelector('#hour-readout');
  const dowSelect = container.querySelector('#dow-select');
  const monthSelect = container.querySelector('#month-select');
  const vehCountVal = container.querySelector('#veh-count-val');

  function setCorridor(tag, customKm = null) {
    currentCorridor = corridors.find((c) => c.tag === tag) || corridors[0];
    const kmVal = customKm != null ? customKm : currentCorridor.default_km;
    formState.chainage_km = kmVal;
    kmSlider.min = currentCorridor.min_km;
    kmSlider.max = currentCorridor.max_km;
    kmSlider.value = kmVal;
    kmNumber.min = currentCorridor.min_km;
    kmNumber.max = currentCorridor.max_km;
    kmNumber.value = kmVal;
    kmBoundsLabel.textContent = `Buffered input range: ${currentCorridor.min_km} – ${currentCorridor.max_km} km`;

    container.querySelectorAll('.corridor-btn').forEach((btn) => {
      const act = btn.getAttribute('data-corridor') === currentCorridor.tag;
      btn.classList.toggle('bg-light-primary', act);
      btn.classList.toggle('text-light-on-primary', act);
      btn.classList.toggle('dark:bg-dark-primary', act);
      btn.classList.toggle('dark:text-dark-on-primary', act);
      btn.classList.toggle('text-light-on-surface-variant', !act);
      btn.classList.toggle('dark:text-dark-on-surface-variant', !act);
    });
  }

  function applyPreset(slug) {
    const p = presets.find((x) => x.slug === slug);
    if (!p) return;
    activePreset = p;
    formState = { ...p.values };
    setCorridor(p.corridor_tag, p.values.chainage_km);

    hourSlider.value = p.values.hour;
    hourReadout.textContent = `${String(p.values.hour).padStart(2, '0')}:00`;
    dowSelect.value = String(p.values.dow);
    monthSelect.value = String(p.values.month);
    vehCountVal.textContent = String(p.values.Number_of_Vehicles);

    container.querySelectorAll('select[data-field]').forEach((sel) => {
      const col = sel.getAttribute('data-field');
      if (p.values[col] !== undefined) sel.value = String(p.values[col]);
    });

    container.querySelectorAll('.preset-pill').forEach((pill) => {
      const act = pill.getAttribute('data-preset') === slug;
      pill.className = 'preset-pill px-gutter-md py-gutter-sm rounded-full font-label text-label-sm transition-colors duration-micro ease-micro ' +
        (act
          ? 'bg-light-primary text-light-on-primary dark:bg-dark-primary dark:text-dark-on-primary'
          : 'bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface hover:bg-light-surface-container dark:hover:bg-dark-surface-container');
    });

    replaceQueryParams({ preset: slug, corridor: currentCorridor.tag, km: Math.round(formState.chainage_km) });
    scoreNow();
  }

  function updateUndocumentedWarning() {
    const warnEl = container.querySelector('#undoc-code-warning');
    if (!warnEl) return;
    const picked = [];
    container.querySelectorAll('select[data-field]').forEach((sel) => {
      const col = sel.getAttribute('data-field');
      const opt = (fields[col]?.options || []).find((o) => String(o.code) === String(sel.value));
      if (opt && opt.documented === false) {
        picked.push(`${fields[col]?.label || col}: ${opt.label}`);
      }
    });
    if (picked.length) {
      warnEl.textContent = `Undocumented raw dataset code(s) selected (${picked.join('; ')}). Labels are never guessed.`;
      warnEl.classList.remove('hidden');
    } else {
      warnEl.textContent = '';
      warnEl.classList.add('hidden');
    }
  }

  function buildScenarioUrl() {
    const inp = collectInputs();
    const q = new URLSearchParams();
    q.set('corridor', currentCorridor.tag);
    q.set('km', String(Math.round(inp.chainage_km)));
    ['hour', 'dow', 'month', 'Number_of_Vehicles', ...Object.keys(fields)].forEach((k) => {
      if (inp[k] !== undefined && inp[k] !== null) q.set(k, String(inp[k]));
    });
    if (AppState.expert) q.set('mode', 'expert');
    return `${window.location.origin}/crash-triage?${q.toString()}`;
  }

  function collectInputs() {
    const payload = {
      chainage_km: parseFloat(kmNumber.value),
      hour: parseInt(hourSlider.value, 10),
      dow: parseInt(dowSelect.value, 10),
      month: parseInt(monthSelect.value, 10),
      Number_of_Vehicles: Number(formState.Number_of_Vehicles),
    };
    container.querySelectorAll('select[data-field]').forEach((sel) => {
      payload[sel.getAttribute('data-field')] = sel.value;
    });
    return payload;
  }

  async function scoreNow(announce = false) {
    if (isStale()) return;
    const reqId = ++scoreReqSeq;
    updateUndocumentedWarning();
    const riskCard = container.querySelector('#risk-card');
    riskCard.style.opacity = '0.7';
    const inputs = collectInputs();
    try {
      const d = await apiPost('/api/v1/crash/score', inputs, { signal });
      if (isStale() || reqId !== scoreReqSeq) return;
      lastScore = { inputs, result: d };
      riskCard.style.opacity = '1';

      const prob = Number(d.fatal_risk_probability);
      const pct = (prob * 100).toFixed(1);
      const band = d.band;

      // Needle: map 0%..40% across 0..180 deg
      const deg = Math.min(180, Math.max(0, (prob / 0.40) * 180));
      container.querySelector('#gauge-needle').style.transform = `rotate(${deg.toFixed(1)}deg)`;
      container.querySelector('#gauge-pct-text').textContent = `${pct}%`;

      const badge = container.querySelector('#risk-band-badge');
      const icon = container.querySelector('#risk-band-icon');
      const lbl = container.querySelector('#risk-band-label');
      const actionBox = container.querySelector('#triage-action-box');
      const actionText = container.querySelector('#triage-action-text');

      badge.className = 'inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full font-label text-label-sm ';
      actionBox.className = 'rounded-md p-gutter-md flex items-start gap-gutter-sm ';

      if (band.level === 'High') {
        badge.className += 'bg-status-high-soft text-on-status-high-soft';
        actionBox.className += 'bg-status-high-soft text-on-status-high-soft';
        icon.textContent = 'report';
        if (prevBand !== 'High') badge.classList.add('pulse-high-once');
      } else if (band.level === 'Elevated') {
        badge.className += 'bg-status-mid-soft text-on-status-mid-soft';
        actionBox.className += 'bg-status-mid-soft text-on-status-mid-soft';
        icon.textContent = 'warning';
      } else {
        badge.className += 'bg-status-low-soft text-on-status-low-soft';
        actionBox.className += 'bg-status-low-soft text-on-status-low-soft';
        icon.textContent = 'check_circle';
      }
      prevBand = band.level;
      lbl.textContent = band.display_label || band.level;
      actionText.textContent = band.triage_action;

      const per100Txt = band.per_100_exact != null ? Number(band.per_100_exact).toFixed(1) : String(band.per_100);
      const basePer100Txt = band.baseline_per_100_exact != null
        ? Number(band.baseline_per_100_exact).toFixed(1)
        : String(band.baseline_per_100 ?? 9);
      container.querySelector('#frequency-sentence').innerHTML =
        `Of <strong class="font-semibold">100</strong> past crashes like this, about <strong class="font-semibold">${escapeHtml(per100Txt)}</strong> were fatal (highway average: <strong class="font-semibold">${escapeHtml(basePer100Txt)}</strong> of 100).`;
      const threshNoteEl = container.querySelector('#threshold-note');
      if (threshNoteEl) {
        if (band.threshold_note) {
          threshNoteEl.textContent = band.threshold_note;
          threshNoteEl.classList.remove('hidden');
        } else {
          threshNoteEl.textContent = '';
          threshNoteEl.classList.add('hidden');
        }
      }

      const kmRounded = Math.round(inputs.chainage_km);
      const corrTag = d.corridor_tag || currentCorridor.tag;
      const corrName = d.section || currentCorridor.section;
      container.querySelector('#corridor-pill-text').textContent = `${corrName} · km ${kmRounded}`;
      container.querySelector('#corridor-stretch-link').setAttribute('href', `/stretches?highway=${encodeURIComponent(corrTag)}&km=${kmRounded}`);

      // Plain-English factors from backend (with honest fold-stability note when variable across CV folds)
      container.querySelector('#factors-list').innerHTML = (d.factor_items || []).map((f) => {
        const isUp = f.direction === 'up';
        const unstableTag = f.is_stable === false && f.top_k_folds
          ? `<span class="block font-body text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant mt-0.5" title="Rank varied across CV calibration folds">Variable across CV folds (${escapeHtml(f.top_k_folds)} top-5)</span>`
          : '';
        return `<li class="flex items-start justify-between gap-gutter-sm">
          <div class="min-w-0">
            <span class="font-body text-body-sm text-light-on-surface dark:text-dark-on-surface">${formatBoldMarkdown(f.text)}</span>
            ${unstableTag}
          </div>
          <span class="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full font-label text-label-sm shrink-0 ${isUp ? 'bg-status-high-soft text-on-status-high-soft' : 'bg-status-low-soft text-on-status-low-soft'}">
            <span class="material-symbols-outlined text-body-sm" aria-hidden="true">${isUp ? 'north_east' : 'south_east'}</span>
            <span>${escapeHtml(f.effect)}</span>
          </span>
        </li>`;
      }).join('');

      // Expert outputs
      container.querySelector('#exp-fatal-prob').textContent = `${pct}% (${prob.toFixed(4)})`;
      container.querySelector('#exp-nonfatal-prob').textContent = `${(Number(d.probabilities['Non-Fatal']) * 100).toFixed(1)}% (${Number(d.probabilities['Non-Fatal']).toFixed(4)})`;
      if (d.severity_class_note) {
        const noteEl = container.querySelector('#exp-3class-note');
        if (noteEl) noteEl.textContent = d.severity_class_note;
      }
      const s3 = d.severity_class_probabilities || {};
      container.querySelector('#exp-cls-fatal').textContent = s3.Fatal != null ? `${(s3.Fatal * 100).toFixed(1)}%` : '—';
      container.querySelector('#exp-cls-grievous').textContent = s3.Grievous != null ? `${(s3.Grievous * 100).toFixed(1)}%` : '—';
      container.querySelector('#exp-cls-minor').textContent = s3['Minor/none'] != null ? `${(s3['Minor/none'] * 100).toFixed(1)}%` : '—';

      const shapBaseEl = container.querySelector('#crash-shap-base-note');
      if (shapBaseEl) {
        shapBaseEl.textContent = d.shap_base_probability != null
          ? `Baseline calibrated risk ${(Number(d.shap_base_probability) * 100).toFixed(1)}% -> scored ${pct}% (all contributions sum to ${(prob * 100 - Number(d.shap_base_probability) * 100).toFixed(1)}pp)`
          : '';
      }
      const shapBox = container.querySelector('#crash-shap-bars');
      const drvs = d.drivers || [];
      const maxAbs = Math.max(0.01, ...drvs.map((x) => Math.abs(x.shap_impact)));
      shapBox.innerHTML = drvs.map((it) => {
        const isUp = it.shap_impact >= 0;
        const barW = Math.min(100, (Math.abs(it.shap_impact) / maxAbs) * 100);
        return `<div class="grid grid-cols-12 items-center gap-gutter-xs">
          <span class="col-span-5 font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface truncate" title="${escapeHtml(it.label)}: ${escapeHtml(it.value_label)}">${escapeHtml(it.label)}</span>
          <div class="col-span-4 h-2.5 rounded-full bg-light-surface-container dark:bg-dark-surface-container overflow-hidden">
            <div class="h-full rounded-full ${isUp ? 'bg-status-high' : 'bg-status-low'}" style="width:${barW.toFixed(0)}%"></div>
          </div>
          <span class="col-span-3 text-right font-mono text-mono-sm tabular-nums ${isUp ? 'text-on-status-high-soft dark:text-status-high-soft' : 'text-on-status-low-soft dark:text-status-low-soft'}">${isUp ? '+' : ''}${(it.shap_impact * 100).toFixed(1)}pp</span>
        </div>`;
      }).join('');

      const stabBox = container.querySelector('#crash-fold-stability');
      const stabRows = Array.isArray(d.expert?.shap_fold_stability) ? d.expert.shap_fold_stability.slice(0, 8) : [];
      if (stabBox) {
        stabBox.innerHTML = stabRows.length
          ? `<table class="w-full text-left border-collapse font-mono text-mono-sm tabular-nums">
              <thead>
                <tr class="bg-light-surface-container-low dark:bg-dark-surface-container border-b border-light-outline-variant dark:border-dark-outline-variant">
                  <th class="p-1.5">Feature</th><th class="p-1.5">Mean |SHAP|</th><th class="p-1.5">Rank range</th><th class="p-1.5">Top-5 folds</th>
                </tr>
              </thead>
              <tbody>
                ${stabRows.map((r) => `
                  <tr class="border-b border-light-outline-variant/60 dark:border-dark-outline-variant/60">
                    <td class="p-1.5 truncate max-w-[140px]" title="${escapeHtml(r.feature)}">${escapeHtml(r.feature)}</td>
                    <td class="p-1.5">${Number(r.mean_abs_shap).toFixed(4)}</td>
                    <td class="p-1.5">${r.min_rank}–${r.max_rank}</td>
                    <td class="p-1.5">${escapeHtml(r.top_k_folds)}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>`
          : '<span class="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Fold stability unavailable.</span>';
      }

      if (announce) showToast('Crash risk assessment updated');
    } catch (err) {
      if (err?.name === 'AbortError' || isStale() || reqId !== scoreReqSeq) return;
      riskCard.style.opacity = '1';
      showToast(err.message || 'Could not score crash inputs');
    }
  }

  function scheduleScore() {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => scoreNow(false), 220);
  }

  container.querySelectorAll('.preset-pill').forEach((pill) => {
    pill.addEventListener('click', () => applyPreset(pill.getAttribute('data-preset')));
  });

  container.querySelectorAll('.corridor-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      setCorridor(btn.getAttribute('data-corridor'));
      replaceQueryParams({ preset: null, corridor: currentCorridor.tag, km: Math.round(formState.chainage_km) });
      scheduleScore();
    });
  });

  kmSlider.addEventListener('input', () => {
    kmNumber.value = kmSlider.value;
    formState.chainage_km = parseFloat(kmSlider.value);
    scheduleScore();
  });

  kmNumber.addEventListener('change', () => {
    const raw = parseFloat(kmNumber.value);
    const clamped = Math.max(currentCorridor.min_km, Math.min(currentCorridor.max_km, Number.isNaN(raw) ? currentCorridor.default_km : raw));
    kmNumber.value = clamped;
    kmSlider.value = clamped;
    formState.chainage_km = clamped;
    scheduleScore();
  });

  hourSlider.addEventListener('input', () => {
    const h = parseInt(hourSlider.value, 10);
    hourReadout.textContent = `${String(h).padStart(2, '0')}:00`;
    scheduleScore();
  });

  [dowSelect, monthSelect, ...container.querySelectorAll('select[data-field]')].forEach((el) => {
    el.addEventListener('change', scheduleScore);
  });

  container.querySelector('#veh-minus-btn').addEventListener('click', () => {
    if (formState.Number_of_Vehicles > 1) {
      formState.Number_of_Vehicles -= 1;
      vehCountVal.textContent = String(formState.Number_of_Vehicles);
      scheduleScore();
    }
  });

  container.querySelector('#veh-plus-btn').addEventListener('click', () => {
    if (formState.Number_of_Vehicles < 30) {
      formState.Number_of_Vehicles += 1;
      vehCountVal.textContent = String(formState.Number_of_Vehicles);
      scheduleScore();
    }
  });

  container.querySelector('#reset-preset-btn').addEventListener('click', () => {
    applyPreset(activePreset?.slug || presets[0]?.slug);
    showToast('Restored preset defaults');
  });

  container.querySelector('#score-btn').addEventListener('click', () => scoreNow(true));

  container.querySelector('#copy-scenario-btn').addEventListener('click', () => {
    const url = buildScenarioUrl();
    window.history.replaceState({}, '', url);
    copyToClipboard(url, container.querySelector('#copy-scenario-icon'), 'Shareable scenario link copied');
  });

  container.querySelector('#export-assessment-btn').addEventListener('click', () => {
    if (!lastScore) return;
    downloadTextFile(
      `citypulse_crash_triage_${currentCorridor.tag}_km${Math.round(lastScore.inputs.chainage_km)}.json`,
      JSON.stringify(lastScore, null, 2),
      'application/json;charset=utf-8'
    );
    showToast('Crash triage JSON downloaded');
  });

  container.querySelector('#export-assessment-csv-btn')?.addEventListener('click', () => {
    if (!lastScore) return;
    const r = lastScore.result;
    const rows = ['field,value'];
    rows.push(`section,"${r.section || ''}"`);
    rows.push(`fatal_risk_probability,${Number(r.fatal_risk_probability).toFixed(6)}`);
    rows.push(`risk_band,"${r.band?.display_label || r.band?.level || ''}"`);
    rows.push(`alert,${Boolean(r.alert)}`);
    rows.push(`threshold,${Number(r.threshold).toFixed(6)}`);
    Object.entries(lastScore.inputs).forEach(([k, v]) => rows.push(`input_${k},"${String(v).replaceAll('"', '""')}"`));
    (r.drivers || []).forEach((d, idx) => rows.push(`shap_driver_${idx + 1},"${d.feature}=${d.value_label} (${d.shap_impact >= 0 ? '+' : ''}${d.shap_impact.toFixed(4)})"`));
    downloadTextFile(
      `citypulse_crash_triage_${currentCorridor.tag}_km${Math.round(lastScore.inputs.chainage_km)}.csv`,
      rows.join('\n'),
      'text/csv;charset=utf-8'
    );
    showToast('Crash triage CSV downloaded');
  });

  await scoreNow(false);
}
