// Page 2: Traffic (/traffic) — Real Bangalore 1-hour-ahead replay, profile heat strip, custom forecast & Expert diagnostics.
import {
  AppState,
  animateNumber,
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

const MODEL_COLORS = {
  actual: '#0D1B2A',
  served: '#0072B2',
  persistence: '#B45309',
  typical_by_hour: '#778D7A',
  ensemble_l1: '#C2410C',
  hist_gbm_l1: '#6D28D9',
  lightgbm_l1: '#0891B2',
  lightgbm: '#695D46',
};

export async function renderTraffic(container, ctx = {}) {
  const isStale = ctx.isStale || (() => false);
  const signal = ctx.signal;
  document.title = 'CityPulse — Traffic: Will my route be slow?';

  let routesData = null;
  try {
    routesData = await apiGet('/api/v1/traffic/routes', { signal });
  } catch (err) {
    if (err?.name === 'AbortError' || isStale()) return;
    container.innerHTML = renderUnavailableCard(
      'Traffic forecast unavailable',
      err.message || 'Traffic artifacts are not ready yet.'
    );
    return;
  }
  if (isStale()) return;

  const routes = routesData.routes || [];
  if (!routes.length) {
    container.innerHTML = renderUnavailableCard('No routes found', 'Run `python -m citypulse.train_traffic` to generate route artifacts.');
    return;
  }

  const params = getQueryParams();
  let selectedRoute = routes.find((r) => r.route_code === params.get('route')) || routes[0];
  let selectedDate = selectedRoute.default_date;
  let selectedHour = selectedRoute.default_hour;

  if (params.get('ts')) {
    const rawTs = params.get('ts');
    const [dPart, tPart] = rawTs.split(/[T ]/);
    if (dPart && selectedRoute.available_hours_by_date[dPart]) {
      selectedDate = dPart;
      const parsedHr = tPart ? parseInt(tPart.split(':')[0], 10) : NaN;
      const hrs = selectedRoute.available_hours_by_date[dPart];
      if (!Number.isNaN(parsedHr) && hrs.includes(parsedHr)) {
        selectedHour = parsedHr;
      } else {
        selectedHour = hrs[hrs.length - 1];
      }
    }
  }

  let currentWindow = '3d';
  let activeModels = new Set(['served', 'persistence', 'typical_by_hour']);
  let currentReplay = null;
  let lastPredVal = null;
  let lastActualVal = null;
  let replayReqSeq = 0;
  let heatReqSeq = 0;

  const expertCls = AppState.expert ? '' : 'hidden';

  container.innerHTML = `
    <div class="max-w-6xl mx-auto flex flex-col gap-gutter-lg page-enter">
      <!-- Page Title -->
      <header class="flex flex-col gap-gutter-xs">
        <h1 class="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface text-balance">
          Will my route be slow?
        </h1>
        <p class="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant text-pretty">
          Replay 1-hour-ahead travel-time estimates across ${routes.length} Bangalore corridors with zero typing.
        </p>
      </header>

      <!-- Sticky Filter Bar -->
      <section aria-label="Route and time replay controls" class="lg:sticky lg:top-2 z-20 rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-wrap items-end justify-between gap-gutter-md shadow-sm">
        <div class="flex flex-wrap items-end gap-gutter-md flex-1">
          <!-- Route Selector -->
          <div class="flex flex-col gap-gutter-xs min-w-56 flex-1">
            <label for="route-select" class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Bangalore route</label>
            <select id="route-select" class="w-full rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-body text-body-sm py-gutter-sm px-gutter-md focus:ring-2 focus:ring-light-primary">
              ${routes.map((r) => `<option value="${escapeHtml(r.route_code)}" ${r.route_code === selectedRoute.route_code ? 'selected' : ''}>${escapeHtml(r.label_short)} (${Number(r.median_distance_km).toFixed(1)} km)</option>`).join('')}
            </select>
          </div>

          <!-- Date Picker -->
          <div class="flex flex-col gap-gutter-xs">
            <label for="date-input" class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Date (test window)</label>
            <input id="date-input" type="date" value="${escapeHtml(selectedDate || '')}" min="${escapeHtml(selectedRoute.min_date || '')}" max="${escapeHtml(selectedRoute.max_date || '')}" class="rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-body text-body-sm tabular-nums py-gutter-sm px-gutter-md focus:ring-2 focus:ring-light-primary">
          </div>

          <!-- Hour Selector + Steppers -->
          <div class="flex flex-col gap-gutter-xs">
            <label for="hour-select" class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Target hour</label>
            <div class="flex items-center gap-gutter-xs">
              <button id="prev-hour-btn" type="button" aria-label="Previous hour" class="inline-flex items-center justify-center w-9 h-9 rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface hover:bg-light-surface-container dark:hover:bg-dark-primary-container disabled:opacity-45">
                <span class="material-symbols-outlined text-title-md">chevron_left</span>
              </button>
              <select id="hour-select" class="rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-body text-body-sm tabular-nums py-gutter-sm px-gutter-md focus:ring-2 focus:ring-light-primary"></select>
              <button id="next-hour-btn" type="button" aria-label="Next hour" class="inline-flex items-center justify-center w-9 h-9 rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface hover:bg-light-surface-container dark:hover:bg-dark-primary-container disabled:opacity-45">
                <span class="material-symbols-outlined text-title-md">chevron_right</span>
              </button>
            </div>
          </div>
        </div>

        <button id="peak-hour-btn" type="button" class="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-full bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-label text-label-sm hover:bg-light-primary-container dark:hover:bg-dark-primary-container transition-colors duration-micro ease-micro">
          <span class="material-symbols-outlined text-body-md" aria-hidden="true">schedule</span>
          <span>Jump to peak hour</span>
        </button>
      </section>

      <!-- Hero Verdict Card -->
      <article id="verdict-card" class="rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-lg transition-opacity duration-micro" aria-live="polite">
        <div class="flex flex-wrap items-center justify-between gap-gutter-md">
          <div class="flex flex-col gap-gutter-xs">
            <div class="flex flex-wrap items-center gap-gutter-md">
              <h2 id="verdict-route-title" class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">—</h2>
              <span id="verdict-timestamp" class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">—</span>
              <span id="verdict-status-badge" role="status" class="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full bg-status-low-soft text-on-status-low-soft font-label text-label-sm">
                <span id="verdict-status-icon" class="material-symbols-outlined text-body-md" aria-hidden="true">check_circle</span>
                <span id="verdict-status-label">Loading</span>
              </span>
            </div>
            <p id="verdict-route-full" class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">—</p>
          </div>
          <div class="flex items-center gap-gutter-sm">
            <button id="copy-link-btn" type="button" aria-label="Copy share link" title="Copy shareable link" class="inline-flex items-center justify-center w-9 h-9 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface-variant dark:text-dark-on-surface-variant hover:bg-light-surface-container dark:hover:bg-dark-primary-container">
              <span id="copy-link-icon" class="material-symbols-outlined text-title-md">link</span>
            </button>
            <button id="export-csv-btn" type="button" class="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-full bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-label text-label-sm hover:bg-light-primary-container dark:hover:bg-dark-primary-container transition-colors duration-micro ease-micro">
              <span class="material-symbols-outlined text-body-md" aria-hidden="true">download</span>
              <span>Download CSV</span>
            </button>
          </div>
        </div>

        <div class="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg">
          <div class="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container p-gutter-md flex flex-col gap-gutter-xs">
            <span class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Estimated travel time</span>
            <span id="kpi-predicted" class="font-display text-display-lg text-light-on-surface dark:text-dark-on-surface tabular-nums">—</span>
            <div class="flex flex-wrap items-center gap-gutter-sm">
              <span id="kpi-interval" class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">Likely range (90%): —</span>
              <a href="/help?tab=scorecards" data-spa-link class="font-label text-label-sm text-light-primary dark:text-dark-primary underline underline-offset-2">How accurate is this?</a>
            </div>
          </div>

          <div class="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container p-gutter-md flex flex-col gap-gutter-xs">
            <span class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">What actually happened</span>
            <span id="kpi-actual" class="font-display text-display-lg text-light-on-surface dark:text-dark-on-surface tabular-nums">—</span>
            <span id="kpi-error" class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">—</span>
          </div>

          <div class="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container p-gutter-md flex flex-col gap-gutter-xs">
            <span class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Compared to usual for this hour</span>
            <span id="kpi-delta-usual" class="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface tabular-nums">—</span>
            <span id="kpi-freeflow" class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">—</span>
          </div>
        </div>

        <div class="pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-gutter-xs">
          <h3 class="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">Why the estimate looks like this</h3>
          <ul id="why-list" class="flex flex-col gap-gutter-xs font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"></ul>
        </div>
      </article>

      <!-- Chart 1: Forecast Ribbon Chart -->
      <section aria-label="Forecast ribbon chart" class="rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-md">
        <div class="flex flex-wrap items-center justify-between gap-gutter-sm">
          <div>
            <h2 class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">Last 12 hours &amp; 1-hour-ahead forecast</h2>
            <p class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Hover any point to inspect observed minutes, 90% likely range, and actual outcome.</p>
          </div>
          <div class="flex flex-wrap items-center gap-gutter-md font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
            <span class="inline-flex items-center gap-gutter-xs"><span class="w-3 h-0.5 bg-status-low inline-block"></span><span>Observed</span></span>
            <span class="inline-flex items-center gap-gutter-xs"><span class="w-2.5 h-2.5 rounded-full bg-status-mid inline-block"></span><span>Forecast (+1h)</span></span>
            <span class="inline-flex items-center gap-gutter-xs"><span class="w-2.5 h-2.5 rotate-45 border-2 border-status-high inline-block"></span><span>Actual outcome</span></span>
          </div>
        </div>
        <div class="relative w-full overflow-x-auto">
          <svg id="ribbon-chart" viewBox="0 0 820 260" class="w-full min-w-[540px] h-auto" role="img" aria-label="12-hour history and 1-hour-ahead forecast ribbon chart"></svg>
          <div id="ribbon-tooltip" class="hidden pointer-events-none absolute top-2 right-2 rounded-md bg-light-on-surface text-light-surface dark:bg-dark-surface-container-low dark:text-dark-on-surface px-gutter-md py-gutter-xs font-body text-label-sm tabular-nums shadow-md"></div>
        </div>
      </section>

      <!-- Collapsible Section: 7x24 Usual-Pattern Heat Strip -->
      <section class="rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant overflow-hidden">
        <button id="heatstrip-toggle" type="button" aria-expanded="false" class="w-full px-gutter-xl py-gutter-md flex items-center justify-between gap-gutter-md text-left hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container transition-colors duration-micro ease-micro">
          <div class="flex flex-col gap-gutter-xs">
            <span class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">When is this route usually busy?</span>
            <span class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Real 7×24 median travel-time pattern by day of week and hour (training split only)</span>
          </div>
          <span id="heatstrip-chevron" class="material-symbols-outlined text-headline-md text-light-on-surface-variant dark:text-dark-on-surface-variant transition-transform duration-ui-transition ease-ui-transition">expand_more</span>
        </button>
        <div id="heatstrip-panel" class="hidden px-gutter-xl pb-gutter-xl pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-gutter-md">
          <div class="flex items-center justify-between gap-gutter-sm">
            <span id="heatstrip-hover-readout" class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">Hover any hour cell to see median travel time and observation count.</span>
          </div>
          <div id="heatstrip-grid" class="overflow-x-auto"></div>
        </div>
      </section>

      <!-- Collapsed Accordion: Advanced Custom Readings -->
      <section class="rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant overflow-hidden">
        <button id="custom-toggle" type="button" aria-expanded="false" class="w-full px-gutter-xl py-gutter-md flex items-center justify-between gap-gutter-md text-left hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container transition-colors duration-micro ease-micro">
          <div class="flex flex-col gap-gutter-xs">
            <span class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">Advanced: enter my own readings</span>
            <span class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Paste recent hourly travel times (minutes) to run the live backend forecasting model</span>
          </div>
          <span id="custom-chevron" class="material-symbols-outlined text-headline-md text-light-on-surface-variant dark:text-dark-on-surface-variant transition-transform duration-ui-transition ease-ui-transition">expand_more</span>
        </button>
        <div id="custom-panel" class="hidden px-gutter-xl pb-gutter-xl pt-gutter-md border-t border-light-outline-variant dark:border-dark-outline-variant flex flex-col gap-gutter-md">
          <div class="flex flex-col gap-gutter-xs">
            <div class="flex items-center justify-between gap-gutter-sm flex-wrap">
              <label for="custom-durations" class="font-label text-label-sm text-light-on-surface dark:text-dark-on-surface">Recent hourly durations (oldest first, comma-separated minutes)</label>
              <div class="flex items-center gap-gutter-md">
                <button id="fill-replay-btn" type="button" class="font-label text-label-sm text-light-primary dark:text-dark-primary underline underline-offset-2">Fill 12h from replay</button>
                <button id="fill-full-lags-btn" type="button" class="font-label text-label-sm text-light-primary dark:text-dark-primary underline underline-offset-2">Fill 168h (full lags)</button>
              </div>
            </div>
            <textarea id="custom-durations" rows="2" class="w-full rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-body text-body-sm tabular-nums p-gutter-md focus:ring-2 focus:ring-light-primary"></textarea>
            <p id="custom-error" role="alert" class="hidden font-body text-body-sm text-status-high"></p>
          </div>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
            <div class="flex flex-col gap-gutter-xs">
              <label for="custom-last-hour" class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Last observed hour (YYYY-MM-DD HH:00)</label>
              <input id="custom-last-hour" type="text" value="2026-11-18 17:00" class="rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-body text-body-sm tabular-nums py-gutter-sm px-gutter-md">
            </div>
            <div class="flex flex-col gap-gutter-xs">
              <label for="custom-distance" class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Route distance (km · fixed to selected route)</label>
              <input id="custom-distance" type="number" step="0.1" readonly aria-readonly="true" value="${Number(selectedRoute.median_distance_km).toFixed(1)}" class="rounded bg-light-surface-container dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant font-body text-body-sm tabular-nums py-gutter-sm px-gutter-md cursor-not-allowed">
            </div>
          </div>
          <div class="flex flex-wrap items-center justify-between gap-gutter-md">
            <span class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Full benchmark accuracy uses 168 hourly readings (7 days); shorter sequences automatically use widened validation intervals.</span>
            <button id="run-custom-btn" type="button" class="inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-gutter-sm rounded-full bg-light-primary text-light-on-primary dark:bg-dark-primary dark:text-dark-on-primary font-label text-label-lg transition-transform duration-micro ease-micro hover:opacity-90 active:scale-95">
              <span>Run custom forecast</span>
            </button>
          </div>
          <div id="custom-result" class="hidden rounded-md bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container p-gutter-md flex flex-col gap-gutter-sm">
            <div class="flex flex-wrap items-center justify-between gap-gutter-md">
              <div>
                <span class="font-label text-label-sm block">Custom 1-hour-ahead estimate</span>
                <span id="custom-result-val" class="font-headline text-headline-md tabular-nums">—</span>
              </div>
              <span id="custom-result-note" class="font-body text-body-sm tabular-nums"></span>
            </div>
            <p id="custom-partial-warning" class="hidden rounded-md bg-status-mid-soft text-on-status-mid-soft px-gutter-md py-gutter-xs font-body text-body-sm"></p>
            <ul id="custom-why" class="text-body-sm flex flex-col gap-gutter-xs"></ul>
          </div>
        </div>
      </section>

      <!-- Expert Mode Drawer -->
      <section id="expert-drawer" class="expert-only ${expertCls} rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-lg">
        <div class="flex flex-wrap items-center justify-between gap-gutter-md">
          <div>
            <h2 class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">Expert diagnostics: Multi-model overlay &amp; TreeSHAP</h2>
            <p id="expert-model-meta" class="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Served model: lightgbm_l1_cat · horizon: +1h · 90% empirical interval</p>
          </div>
          <div class="flex items-center gap-gutter-xs p-gutter-xs rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant" role="group" aria-label="Replay window">
            ${['3d', '1w', '2w', '8w'].map((w) => `<button type="button" class="window-pill px-gutter-sm py-gutter-xs rounded-full font-mono text-mono-sm ${w === '3d' ? 'bg-light-primary text-light-on-primary dark:bg-dark-primary dark:text-dark-on-primary' : 'text-light-on-surface-variant dark:text-dark-on-surface-variant'}" data-window="${w}">${w}</button>`).join('')}
          </div>
        </div>

        <!-- Model overlay chips -->
        <div id="model-chips" class="flex flex-wrap items-center gap-gutter-xs"></div>

        <!-- Multi-week comparison SVG -->
        <div class="w-full overflow-x-auto">
          <svg id="expert-series-chart" viewBox="0 0 820 220" class="w-full min-w-[540px] h-auto" role="img" aria-label="Multi-model forecast comparison chart"></svg>
        </div>

        <!-- Local & Global SHAP -->
        <div class="grid grid-cols-1 lg:grid-cols-2 gap-gutter-xl pt-gutter-md border-t border-light-outline-variant dark:border-dark-outline-variant">
          <div class="flex flex-col gap-gutter-sm">
            <span class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Local TreeSHAP contributions (minutes)</span>
            <div id="shap-local-bars" class="flex flex-col gap-gutter-sm"></div>
          </div>
          <div class="flex flex-col gap-gutter-sm">
            <span class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Global mean |SHAP| top features (minutes)</span>
            <div id="shap-global-bars" class="flex flex-col gap-gutter-sm"></div>
          </div>
        </div>
      </section>
    </div>
  `;

  const routeSelect = container.querySelector('#route-select');
  const dateInput = container.querySelector('#date-input');
  const hourSelect = container.querySelector('#hour-select');
  const prevHourBtn = container.querySelector('#prev-hour-btn');
  const nextHourBtn = container.querySelector('#next-hour-btn');
  const peakHourBtn = container.querySelector('#peak-hour-btn');

  function populateHours() {
    const allDates = Object.keys(selectedRoute.available_hours_by_date).sort();
    const hrs = selectedRoute.available_hours_by_date[selectedDate] || [];
    if (!hrs.length && allDates.length) {
      selectedDate = allDates[allDates.length - 1];
      dateInput.value = selectedDate;
    }
    const validHrs = selectedRoute.available_hours_by_date[selectedDate] || [];
    if (!validHrs.includes(selectedHour)) {
      selectedHour = validHrs.includes(18) ? 18 : validHrs[validHrs.length - 1];
    }
    hourSelect.innerHTML = validHrs
      .map((h) => `<option value="${h}" ${h === selectedHour ? 'selected' : ''}>${String(h).padStart(2, '0')}:00</option>`)
      .join('');
    const dIdx = allDates.indexOf(selectedDate);
    const hIdx = validHrs.indexOf(selectedHour);
    const atStart = dIdx <= 0 && hIdx <= 0;
    const atEnd = dIdx >= allDates.length - 1 && (hIdx < 0 || hIdx >= validHrs.length - 1);
    prevHourBtn.disabled = atStart;
    prevHourBtn.title = atStart ? 'Earliest stored reading' : 'Previous hour';
    nextHourBtn.disabled = atEnd;
    nextHourBtn.title = atEnd ? 'Latest stored reading' : 'Next hour';
  }

  function formatGapPreservingDurations(values) {
    return values.map((v) => (v == null || Number.isNaN(Number(v)) ? 'na' : String(Math.round(Number(v))))).join(', ');
  }

  function renderRibbon(d) {
    const svg = container.querySelector('#ribbon-chart');
    const tooltip = container.querySelector('#ribbon-tooltip');
    const hist = d.history || [];
    const observedPts = hist.filter((p) => p.minutes != null && Number.isFinite(Number(p.minutes)));
    if (!hist.length || !observedPts.length) {
      svg.innerHTML = '<text x="410" y="130" text-anchor="middle" class="fill-light-on-surface-variant">No history readings for this moment.</text>';
      return;
    }

    const lo = d.interval_90pct[0];
    const hi = d.interval_90pct[1];
    const allY = observedPts.map((p) => Number(p.minutes)).concat([d.predicted_minutes, d.actual_minutes, lo, hi, d.free_flow_minutes]);
    if (d.typical_minutes != null) allY.push(d.typical_minutes);
    const minY = Math.max(0, Math.floor(Math.min(...allY) - 3));
    const maxY = Math.ceil(Math.max(...allY) + 3);
    const spanY = Math.max(1, maxY - minY);

    const W = 820, H = 260, padL = 48, padR = 36, padT = 22, padB = 34;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const totalSlots = hist.length; // hist[0..n-1] plus forecast at index n
    const xPos = (i) => padL + (i / totalSlots) * plotW;
    const yPos = (v) => padT + plotH - ((v - minY) / spanY) * plotH;

    let out = '';
    for (let g = 0; g <= 4; g++) {
      const val = Math.round(minY + (g / 4) * spanY);
      const yy = yPos(val);
      out += `<line x1="${padL}" y1="${yy}" x2="${W - padR}" y2="${yy}" class="stroke-light-outline-variant dark:stroke-dark-outline-variant" stroke-dasharray="3 3" stroke-width="1"/>`;
      out += `<text x="${padL - 8}" y="${yy + 4}" text-anchor="end" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant" font-size="11">${val}m</text>`;
    }

    // Locate the last observed slot (origin) to anchor the 90% forecast ribbon.
    let lastObsIdx = hist.length - 1;
    while (lastObsIdx > 0 && (hist[lastObsIdx].minutes == null || !Number.isFinite(Number(hist[lastObsIdx].minutes)))) {
      lastObsIdx -= 1;
    }
    const origX = xPos(lastObsIdx);
    const targetX = xPos(totalSlots);
    const lastVal = Number(hist[lastObsIdx].minutes);

    // Usual & persistence reference ticks at target
    if (d.typical_minutes != null) {
      const typY = yPos(d.typical_minutes);
      out += `<line x1="${targetX - 18}" y1="${typY}" x2="${targetX + 18}" y2="${typY}" class="stroke-muted-sage cursor-pointer chart-pt" stroke-width="2" stroke-dasharray="2 2" data-info="Typical for this hour: ${d.typical_minutes.toFixed(1)} min"/>`;
    }
    if (d.persistence_minutes != null) {
      const perY = yPos(d.persistence_minutes);
      out += `<line x1="${targetX - 12}" y1="${perY}" x2="${targetX + 12}" y2="${perY}" class="stroke-light-outline dark:stroke-dark-outline cursor-pointer chart-pt" stroke-width="1.5" stroke-dasharray="1 2" data-info="Persistence baseline (same as prior hour): ${d.persistence_minutes.toFixed(1)} min"/>`;
    }

    // Origin vertical divider
    out += `<line x1="${origX}" y1="${padT}" x2="${origX}" y2="${H - padB}" class="stroke-light-outline dark:stroke-dark-outline" stroke-dasharray="5 4" stroke-width="1.5"/>`;
    out += `<text x="${origX - 6}" y="${padT + 12}" text-anchor="end" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant" font-size="11">Forecast made here</text>`;

    // 90% interval ribbon
    out += `<polygon points="${origX},${yPos(lastVal)} ${targetX},${yPos(hi)} ${targetX},${yPos(lo)}" class="fill-light-secondary-container dark:fill-dark-secondary-container" opacity="0.78"/>`;

    // Observed polyline segments (broken cleanly across missing-hour gaps)
    let seg = [];
    const flushSeg = () => {
      if (seg.length >= 2) {
        out += `<polyline fill="none" class="stroke-status-low svg-line-draw" stroke-width="2.5" points="${seg.join(' ')}"/>`;
      }
      seg = [];
    };
    hist.forEach((p, i) => {
      if (p.minutes != null && Number.isFinite(Number(p.minutes))) {
        seg.push(`${xPos(i)},${yPos(Number(p.minutes))}`);
      } else {
        flushSeg();
      }
    });
    flushSeg();

    // Dashed forecast connector
    out += `<line x1="${origX}" y1="${yPos(lastVal)}" x2="${targetX}" y2="${yPos(d.predicted_minutes)}" class="stroke-status-mid" stroke-width="2" stroke-dasharray="4 3"/>`;

    // Forecast dot & actual diamond (exact target HH:MM)
    const targetHrLabel = d.target_time && d.target_time.length >= 16
      ? d.target_time.slice(11, 16)
      : `${String(d.hour).padStart(2, '0')}:00`;
    out += `<circle cx="${targetX}" cy="${yPos(d.predicted_minutes)}" r="6" class="fill-status-mid cursor-pointer chart-pt" data-info="${targetHrLabel} · Forecast ${d.predicted_minutes.toFixed(1)} min (90% range ${lo.toFixed(0)}–${hi.toFixed(0)} min)"/>`;
    const ay = yPos(d.actual_minutes);
    out += `<polygon points="${targetX},${ay - 6} ${targetX + 6},${ay} ${targetX},${ay + 6} ${targetX - 6},${ay}" fill="none" class="stroke-status-high cursor-pointer chart-pt" stroke-width="2.5" data-info="${targetHrLabel} · Actual ${d.actual_minutes.toFixed(1)} min"/>`;

    hist.forEach((p, i) => {
      if (i % 2 === 0 || i === hist.length - 1) {
        out += `<text x="${xPos(i)}" y="${H - 10}" text-anchor="middle" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant" font-size="11">${escapeHtml(p.hour_label)}</text>`;
      }
      if (p.minutes != null && Number.isFinite(Number(p.minutes))) {
        out += `<circle cx="${xPos(i)}" cy="${yPos(Number(p.minutes))}" r="4.5" class="fill-status-low cursor-pointer chart-pt" data-info="${escapeHtml(p.hour_label)} · Observed ${Number(p.minutes).toFixed(1)} min"/>`;
      } else {
        out += `<line x1="${xPos(i)}" y1="${padT}" x2="${xPos(i)}" y2="${H - padB}" class="stroke-light-outline-variant dark:stroke-dark-outline-variant cursor-pointer chart-pt" stroke-dasharray="2 3" stroke-width="1" data-info="${escapeHtml(p.hour_label)} · No reading recorded (gap)"/>`;
      }
    });
    out += `<text x="${targetX}" y="${H - 10}" text-anchor="middle" font-weight="600" class="fill-light-on-surface dark:fill-dark-on-surface" font-size="11">${escapeHtml(targetHrLabel)}</text>`;

    svg.innerHTML = out;
    svg.querySelectorAll('.chart-pt').forEach((pt) => {
      pt.addEventListener('mouseenter', () => {
        tooltip.textContent = pt.getAttribute('data-info');
        tooltip.classList.remove('hidden');
      });
      pt.addEventListener('mouseleave', () => tooltip.classList.add('hidden'));
    });
  }

  async function renderHeatStrip(routeCode, activeDow, activeHour) {
    const reqId = ++heatReqSeq;
    const grid = container.querySelector('#heatstrip-grid');
    const readout = container.querySelector('#heatstrip-hover-readout');
    try {
      const prof = await apiGet(`/api/v1/traffic/profile?route_code=${encodeURIComponent(routeCode)}`, { signal });
      if (isStale() || reqId !== heatReqSeq) return;
      const cells = prof.cells || [];
      const map = new Map(cells.map((c) => [`${c.dow}-${c.hour}`, c]));
      const vals = cells.map((c) => c.median_minutes);
      const minV = Math.min(...vals);
      const maxV = Math.max(...vals);
      const span = Math.max(1, maxV - minV);
      const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

      let html = '<div class="min-w-max flex flex-col gap-1">';
      html += '<div class="flex items-center gap-1 mb-1"><span class="w-9"></span>';
      for (let h = 0; h < 24; h++) {
        html += `<span class="w-7 text-center font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">${h % 3 === 0 ? String(h).padStart(2, '0') : ''}</span>`;
      }
      html += '</div>';

      days.forEach((day, dIdx) => {
        html += `<div class="flex items-center gap-1"><span class="w-9 font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">${day}</span>`;
        for (let h = 0; h < 24; h++) {
          const cell = map.get(`${dIdx}-${h}`);
          if (!cell) {
            html += '<span class="w-7 h-6 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container-low"></span>';
            continue;
          }
          const frac = (cell.median_minutes - minV) / span;
          const tone =
            frac > 0.72
              ? 'bg-status-high text-on-status-high'
              : frac > 0.48
                ? 'bg-status-low text-on-status-low'
                : frac > 0.25
                  ? 'bg-warm-sand text-light-on-surface'
                  : 'bg-light-tertiary-container text-light-on-surface';
          const ring = dIdx === activeDow && h === activeHour ? ' ring-2 ring-status-mid font-semibold' : '';
          const info = `${day} ${String(h).padStart(2, '0')}:00 · Typical ${cell.median_minutes.toFixed(1)} min (n = ${cell.n} observations)`;
          html += `<button type="button" class="heat-cell w-7 h-6 rounded-sm text-label-sm tabular-nums ${tone}${ring} transition-transform duration-micro hover:scale-110" data-info="${escapeHtml(info)}">${Math.round(cell.median_minutes)}</button>`;
        }
        html += '</div>';
      });
      html += '</div>';
      grid.innerHTML = html;
      grid.querySelectorAll('.heat-cell').forEach((btn) => {
        btn.addEventListener('mouseenter', () => { readout.textContent = btn.getAttribute('data-info'); });
        btn.addEventListener('focus', () => { readout.textContent = btn.getAttribute('data-info'); });
      });
    } catch (err) {
      if (err?.name === 'AbortError' || isStale() || reqId !== heatReqSeq) return;
      grid.innerHTML = `<p class="font-body text-body-sm text-light-on-surface-variant">${escapeHtml(err.message)}</p>`;
    }
  }

  function renderExpertCharts(d) {
    const meta = container.querySelector('#expert-model-meta');
    if (meta) {
      meta.textContent = `Served model: ${d.served_model || 'lightgbm_l1_cat'} · horizon: +1h · window: ${d.expert_window}`;
    }

    // Model chips
    const chipsBox = container.querySelector('#model-chips');
    const availableModels = d.expert_models || [];
    chipsBox.innerHTML = `<span class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant mr-1">Overlay models:</span>` +
      availableModels.map((m) => {
        const on = activeModels.has(m);
        return `<button type="button" data-model-chip="${escapeHtml(m)}" class="px-gutter-sm py-gutter-xs rounded-full font-mono text-mono-sm border transition-colors ${on ? 'bg-light-primary text-light-on-primary border-light-primary dark:bg-dark-primary dark:text-dark-on-primary dark:border-dark-primary' : 'border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant'}">${escapeHtml(m)}</button>`;
      }).join('');
    chipsBox.querySelectorAll('[data-model-chip]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const m = btn.getAttribute('data-model-chip');
        if (activeModels.has(m)) activeModels.delete(m);
        else activeModels.add(m);
        renderExpertCharts(d);
      });
    });

    // Multi-week SVG
    const svg = container.querySelector('#expert-series-chart');
    const rows = d.expert_series || [];
    if (rows.length > 1) {
      const vals = [];
      rows.forEach((r) => {
        if (r.actual != null) vals.push(r.actual);
        activeModels.forEach((m) => { if (r[m] != null) vals.push(r[m]); });
      });
      const minY = Math.max(0, Math.floor(Math.min(...vals) - 2));
      const maxY = Math.ceil(Math.max(...vals) + 2);
      const spanY = Math.max(1, maxY - minY);
      const W = 820, H = 220, padL = 44, padR = 20, padT = 16, padB = 28;
      const plotW = W - padL - padR, plotH = H - padT - padB;
      const xPos = (i) => padL + (i / (rows.length - 1)) * plotW;
      const yPos = (v) => padT + plotH - ((v - minY) / spanY) * plotH;

      let out = '';
      for (let g = 0; g <= 3; g++) {
        const v = Math.round(minY + (g / 3) * spanY);
        const yy = yPos(v);
        out += `<line x1="${padL}" y1="${yy}" x2="${W - padR}" y2="${yy}" class="stroke-light-outline-variant dark:stroke-dark-outline-variant" stroke-dasharray="3 3"/>`;
        out += `<text x="${padL - 8}" y="${yy + 4}" text-anchor="end" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant" font-size="11">${v}m</text>`;
      }
      // Actual line
      const actPts = rows.map((r, i) => (r.actual != null ? `${xPos(i)},${yPos(r.actual)}` : null)).filter(Boolean).join(' ');
      out += `<polyline fill="none" stroke="${AppState.theme === 'dark' ? '#F4F1DE' : '#0D1B2A'}" stroke-width="2" opacity="0.65" points="${actPts}"/>`;

      activeModels.forEach((m) => {
        const pts = rows.map((r, i) => (r[m] != null ? `${xPos(i)},${yPos(r[m])}` : null)).filter(Boolean).join(' ');
        if (pts) {
          out += `<polyline fill="none" stroke="${MODEL_COLORS[m] || '#415A77'}" stroke-width="2" points="${pts}"/>`;
        }
      });

      const firstLbl = rows[0].time.slice(5, 16).replace('T', ' ');
      const lastLbl = rows[rows.length - 1].time.slice(5, 16).replace('T', ' ');
      out += `<text x="${padL}" y="${H - 8}" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant" font-size="10">${firstLbl}</text>`;
      out += `<text x="${W - padR}" y="${H - 8}" text-anchor="end" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant" font-size="10">${lastLbl}</text>`;
      svg.innerHTML = out;
    }

    // Local SHAP bars
    const localBox = container.querySelector('#shap-local-bars');
    const drivers = d.drivers || [];
    const maxAbs = Math.max(0.5, ...drivers.map((x) => Math.abs(x.shap_impact)));
    localBox.innerHTML = drivers.map((it) => {
      const isUp = it.shap_impact >= 0;
      const pct = Math.min(100, (Math.abs(it.shap_impact) / maxAbs) * 100);
      return `<div class="grid grid-cols-12 items-center gap-gutter-sm">
        <span class="col-span-5 font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface truncate" title="${escapeHtml(it.feature)}">${escapeHtml(it.feature)}</span>
        <div class="col-span-5 h-3 rounded-full bg-light-surface-container dark:bg-dark-surface-container overflow-hidden">
          <div class="h-full rounded-full ${isUp ? 'bg-status-high' : 'bg-status-low'}" style="width:${pct.toFixed(0)}%"></div>
        </div>
        <span class="col-span-2 text-right font-mono text-mono-sm tabular-nums ${isUp ? 'text-on-status-high-soft dark:text-status-high-soft' : 'text-on-status-low-soft dark:text-status-low-soft'}">${isUp ? '+' : ''}${it.shap_impact.toFixed(2)}m</span>
      </div>`;
    }).join('');

    // Global SHAP top 6
    const globalBox = container.querySelector('#shap-global-bars');
    const gEntries = Object.entries(d.shap_global || {}).sort((a, b) => b[1] - a[1]).slice(0, 6);
    const gMax = Math.max(0.1, ...gEntries.map((e) => Number(e[1])));
    globalBox.innerHTML = gEntries.map(([feat, val]) => {
      const pct = (Number(val) / gMax) * 100;
      return `<div class="grid grid-cols-12 items-center gap-gutter-sm">
        <span class="col-span-5 font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface truncate">${escapeHtml(feat)}</span>
        <div class="col-span-5 h-3 rounded-full bg-light-surface-container dark:bg-dark-surface-container overflow-hidden">
          <div class="h-full rounded-full bg-light-primary dark:bg-dark-primary" style="width:${pct.toFixed(0)}%"></div>
        </div>
        <span class="col-span-2 text-right font-mono text-mono-sm tabular-nums text-light-on-surface-variant dark:text-dark-on-surface-variant">${Number(val).toFixed(2)}m</span>
      </div>`;
    }).join('');
  }

  async function loadReplay() {
    const reqId = ++replayReqSeq;
    const verdictCard = container.querySelector('#verdict-card');
    verdictCard.style.opacity = '0.65';
    const tsIso = `${selectedDate}T${String(selectedHour).padStart(2, '0')}:00:00`;
    replaceQueryParams({ route: selectedRoute.route_code, ts: tsIso });

    try {
      const d = await apiGet(
        `/api/v1/traffic/replay?route_code=${encodeURIComponent(selectedRoute.route_code)}&target_time=${encodeURIComponent(tsIso)}&window=${encodeURIComponent(currentWindow)}`,
        { useCache: false, signal }
      );
      if (isStale() || reqId !== replayReqSeq) return;
      currentReplay = d;
      verdictCard.style.opacity = '1';

      container.querySelector('#verdict-route-title').textContent = d.label_short;
      const fullEl = container.querySelector('#verdict-route-full');
      if (fullEl) fullEl.textContent = `${d.label_full} · ${Number(d.distance_km).toFixed(1)} km`;
      const exactHm = d.target_time && d.target_time.length >= 16 ? d.target_time.slice(11, 16) : `${String(d.hour).padStart(2, '0')}:00`;
      container.querySelector('#verdict-timestamp').textContent = `${d.date} · ${exactHm} IST`;

      const predEl = container.querySelector('#kpi-predicted');
      const actEl = container.querySelector('#kpi-actual');
      animateNumber(predEl, lastPredVal ?? d.predicted_minutes, d.predicted_minutes, (v) => `${Math.round(v)} min`);
      animateNumber(actEl, lastActualVal ?? d.actual_minutes, d.actual_minutes, (v) => `${Math.round(v)} min`);
      lastPredVal = d.predicted_minutes;
      lastActualVal = d.actual_minutes;

      container.querySelector('#kpi-interval').textContent =
        `Likely range (90%): ${Math.round(d.interval_90pct[0])} – ${Math.round(d.interval_90pct[1])} min`;
      container.querySelector('#kpi-error').textContent =
        `Off by ${Math.abs(d.predicted_minutes - d.actual_minutes).toFixed(1)} min`;

      if (d.typical_minutes && d.typical_minutes > 0) {
        const deltaPct = Math.round(((d.predicted_minutes - d.typical_minutes) / d.typical_minutes) * 100);
        container.querySelector('#kpi-delta-usual').textContent =
          deltaPct >= 0 ? `+${deltaPct}% slower` : `${Math.abs(deltaPct)}% faster`;
      } else {
        container.querySelector('#kpi-delta-usual').textContent = `${d.delay_index.toFixed(2)}× free-flow`;
      }
      container.querySelector('#kpi-freeflow').textContent = `Free-flow baseline: ${d.free_flow_minutes.toFixed(0)} min`;

      const badge = container.querySelector('#verdict-status-badge');
      const icon = container.querySelector('#verdict-status-icon');
      const lbl = container.querySelector('#verdict-status-label');
      badge.className = 'inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full font-label text-label-sm ';
      if (d.status === 'Smooth') {
        badge.className += 'bg-status-low-soft text-on-status-low-soft';
        icon.textContent = 'check_circle';
      } else if (d.status === 'Slowing') {
        badge.className += 'bg-status-mid-soft text-on-status-mid-soft';
        icon.textContent = 'warning';
      } else {
        badge.className += 'bg-status-high-soft text-on-status-high-soft';
        icon.textContent = 'report';
      }
      lbl.textContent = d.status;

      container.querySelector('#why-list').innerHTML = (d.why_sentences || [])
        .map((s) => `<li>• ${formatBoldMarkdown(s)}</li>`)
        .join('');

      // Sync custom distance & default last_hour (preserving any missing-hour gaps as 'na')
      const customDist = container.querySelector('#custom-distance');
      const customLast = container.querySelector('#custom-last-hour');
      const customDur = container.querySelector('#custom-durations');
      if (customDist) customDist.value = Number(d.distance_km).toFixed(1);
      if (customLast && d.origin_time) customLast.value = d.origin_time.slice(0, 16).replace('T', ' ');
      if (customDur && !customDur.value.trim() && d.history?.length) {
        const obsVals = d.history.map((p) => p.minutes);
        const firstObs = obsVals.findIndex((v) => v != null && Number.isFinite(Number(v)));
        if (firstObs >= 0) {
          customDur.value = formatGapPreservingDurations(obsVals.slice(firstObs));
        }
      }

      renderRibbon(d);
      renderHeatStrip(d.route_code, d.day_of_week, d.hour);
      renderExpertCharts(d);
    } catch (err) {
      if (err?.name === 'AbortError' || isStale() || reqId !== replayReqSeq) return;
      verdictCard.style.opacity = '1';
      showToast(err.message || 'Could not load replay reading');
    }
  }

  // Wire filters
  routeSelect.addEventListener('change', () => {
    selectedRoute = routes.find((r) => r.route_code === routeSelect.value) || routes[0];
    dateInput.min = selectedRoute.min_date || '';
    dateInput.max = selectedRoute.max_date || '';
    const customDist = container.querySelector('#custom-distance');
    if (customDist) customDist.value = Number(selectedRoute.median_distance_km).toFixed(1);
    if (!selectedRoute.available_hours_by_date[selectedDate]) {
      selectedDate = selectedRoute.default_date;
      dateInput.value = selectedDate || '';
    }
    populateHours();
    loadReplay();
  });

  dateInput.addEventListener('change', () => {
    if (selectedRoute.available_hours_by_date[dateInput.value]) {
      selectedDate = dateInput.value;
    } else {
      showToast('No reading on that exact date; snapped to nearest available date.');
      const dates = Object.keys(selectedRoute.available_hours_by_date).sort();
      selectedDate = dates.reduce((prev, curr) =>
        Math.abs(new Date(curr) - new Date(dateInput.value)) < Math.abs(new Date(prev) - new Date(dateInput.value)) ? curr : prev
      );
      dateInput.value = selectedDate;
    }
    populateHours();
    loadReplay();
  });

  hourSelect.addEventListener('change', () => {
    selectedHour = parseInt(hourSelect.value, 10);
    populateHours();
    loadReplay();
  });

  prevHourBtn.addEventListener('click', () => {
    const allDates = Object.keys(selectedRoute.available_hours_by_date).sort();
    const hrs = selectedRoute.available_hours_by_date[selectedDate] || [];
    const idx = hrs.indexOf(selectedHour);
    if (idx > 0) {
      selectedHour = hrs[idx - 1];
      populateHours();
      loadReplay();
    } else {
      const dIdx = allDates.indexOf(selectedDate);
      if (dIdx > 0) {
        selectedDate = allDates[dIdx - 1];
        dateInput.value = selectedDate;
        const prevHrs = selectedRoute.available_hours_by_date[selectedDate] || [];
        selectedHour = prevHrs[prevHrs.length - 1];
        populateHours();
        loadReplay();
      }
    }
  });

  nextHourBtn.addEventListener('click', () => {
    const allDates = Object.keys(selectedRoute.available_hours_by_date).sort();
    const hrs = selectedRoute.available_hours_by_date[selectedDate] || [];
    const idx = hrs.indexOf(selectedHour);
    if (idx >= 0 && idx < hrs.length - 1) {
      selectedHour = hrs[idx + 1];
      populateHours();
      loadReplay();
    } else {
      const dIdx = allDates.indexOf(selectedDate);
      if (dIdx >= 0 && dIdx < allDates.length - 1) {
        selectedDate = allDates[dIdx + 1];
        dateInput.value = selectedDate;
        const nextHrs = selectedRoute.available_hours_by_date[selectedDate] || [];
        selectedHour = nextHrs[0];
        populateHours();
        loadReplay();
      }
    }
  });

  peakHourBtn.addEventListener('click', () => {
    if (currentReplay && currentReplay.day_peak_hour != null) {
      selectedHour = currentReplay.day_peak_hour;
      populateHours();
      loadReplay();
      showToast(`Jumped to busiest hour (${String(selectedHour).padStart(2, '0')}:00)`);
    }
  });

  container.querySelector('#copy-link-btn').addEventListener('click', () => {
    copyToClipboard(window.location.href, container.querySelector('#copy-link-icon'), 'Shareable replay link copied');
  });

  container.querySelector('#export-csv-btn').addEventListener('click', () => {
    if (!currentReplay) return;
    const rows = ['timestamp,type,minutes,low_90pct,high_90pct'];
    (currentReplay.history || []).forEach((p) => {
      const mStr = p.minutes != null && Number.isFinite(Number(p.minutes)) ? Number(p.minutes).toFixed(2) : '';
      rows.push(`${p.time},observed,${mStr},,`);
    });
    rows.push(`${currentReplay.target_time},forecast,${currentReplay.predicted_minutes.toFixed(2)},${currentReplay.interval_90pct[0].toFixed(2)},${currentReplay.interval_90pct[1].toFixed(2)}`);
    rows.push(`${currentReplay.target_time},actual,${currentReplay.actual_minutes.toFixed(2)},,`);
    downloadTextFile(`citypulse_traffic_${currentReplay.route_code}_${currentReplay.date}.csv`, rows.join('\n'));
    showToast('Traffic replay CSV downloaded');
  });

  // Accordions
  function wireAccordion(btnId, panelId, chevId) {
    const btn = container.querySelector(`#${btnId}`);
    const panel = container.querySelector(`#${panelId}`);
    const chev = container.querySelector(`#${chevId}`);
    btn.addEventListener('click', () => {
      const open = btn.getAttribute('aria-expanded') === 'true';
      btn.setAttribute('aria-expanded', open ? 'false' : 'true');
      panel.classList.toggle('hidden', open);
      chev.style.transform = open ? 'rotate(0deg)' : 'rotate(180deg)';
    });
  }
  wireAccordion('heatstrip-toggle', 'heatstrip-panel', 'heatstrip-chevron');
  wireAccordion('custom-toggle', 'custom-panel', 'custom-chevron');
  if (params.get('advanced') === '1') {
    const cBtn = container.querySelector('#custom-toggle');
    const cPanel = container.querySelector('#custom-panel');
    const cChev = container.querySelector('#custom-chevron');
    if (cBtn && cPanel && cChev) {
      cBtn.setAttribute('aria-expanded', 'true');
      cPanel.classList.remove('hidden');
      cChev.style.transform = 'rotate(180deg)';
    }
  }

  container.querySelector('#fill-replay-btn').addEventListener('click', () => {
    const rawHist = (currentReplay?.history || []).map((p) => p.minutes);
    const firstObs = rawHist.findIndex((v) => v != null && Number.isFinite(Number(v)));
    const trimmed = firstObs >= 0 ? rawHist.slice(firstObs) : [];
    const obsCount = trimmed.filter((v) => v != null && Number.isFinite(Number(v))).length;
    if (obsCount < 2) {
      showToast('Fewer than 2 recorded prior hourly readings available for this moment.');
      return;
    }
    const ta = container.querySelector('#custom-durations');
    ta.value = formatGapPreservingDurations(trimmed);
    const gaps = trimmed.length - obsCount;
    showToast(`Filled ${trimmed.length} hourly slots (${obsCount} observed${gaps ? `, ${gaps} missing as na` : ''})`);
  });

  container.querySelector('#fill-full-lags-btn')?.addEventListener('click', () => {
    const arr = currentReplay?.recent_durations_168h || [];
    const obsCount = arr.filter((v) => v != null && Number.isFinite(Number(v))).length;
    if (obsCount < 2) {
      showToast('Fewer than 2 recorded prior hourly readings available for this moment.');
      return;
    }
    const ta = container.querySelector('#custom-durations');
    ta.value = formatGapPreservingDurations(arr);
    const gaps = arr.length - obsCount;
    showToast(`Filled ${arr.length} hourly slots (${obsCount} observed${gaps ? `, ${gaps} missing as na` : ''})`);
  });

  container.querySelector('#run-custom-btn').addEventListener('click', async () => {
    const ta = container.querySelector('#custom-durations');
    const errEl = container.querySelector('#custom-error');
    const resBox = container.querySelector('#custom-result');
    const warnEl = container.querySelector('#custom-partial-warning');
    errEl.classList.add('hidden');
    ta.classList.remove('shake-error', 'border-status-high');
    try {
      const resp = await apiPost('/api/v1/traffic/forecast', {
        route_code: selectedRoute.route_code,
        durations_text: ta.value,
        last_hour: container.querySelector('#custom-last-hour').value,
        distance_km: Number(selectedRoute.median_distance_km),
      });
      container.querySelector('#custom-result-val').textContent =
        `${resp.predicted_minutes.toFixed(1)} min (${resp.status})`;
      container.querySelector('#custom-result-note').textContent =
        `Likely range (90%): ${resp.interval_90pct[0].toFixed(0)}–${resp.interval_90pct[1].toFixed(0)} min · ${resp.n_lags_supplied} reading(s) used`;
      if (warnEl) {
        if (resp.partial_lag_warning) {
          warnEl.textContent = resp.partial_lag_warning;
          warnEl.classList.remove('hidden');
        } else {
          warnEl.textContent = '';
          warnEl.classList.add('hidden');
        }
      }
      container.querySelector('#custom-why').innerHTML = (resp.why_sentences || [])
        .map((s) => `<li>• ${formatBoldMarkdown(s)}</li>`)
        .join('');
      resBox.classList.remove('hidden');
      showToast('Custom 1-hour-ahead estimate ready');
    } catch (err) {
      errEl.textContent = err.message || 'Invalid readings.';
      errEl.classList.remove('hidden');
      ta.classList.add('shake-error', 'border-status-high');
    }
  });

  container.querySelectorAll('.window-pill').forEach((pill) => {
    pill.addEventListener('click', () => {
      currentWindow = pill.getAttribute('data-window');
      container.querySelectorAll('.window-pill').forEach((p) => {
        const active = p.getAttribute('data-window') === currentWindow;
        p.classList.toggle('bg-light-primary', active);
        p.classList.toggle('text-light-on-primary', active);
        p.classList.toggle('dark:bg-dark-primary', active);
        p.classList.toggle('dark:text-dark-on-primary', active);
        p.classList.toggle('text-light-on-surface-variant', !active);
        p.classList.toggle('dark:text-dark-on-surface-variant', !active);
      });
      loadReplay();
    });
  });

  populateHours();
  await loadReplay();
}
