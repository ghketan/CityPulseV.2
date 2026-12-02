// Page 5: Help & Trust (/help) — Live accuracy scorecards, verified sources, 15-term glossary, system status & Expert validation.
import {
  AppState,
  apiGet,
  copyToClipboard,
  escapeHtml,
  getQueryParams,
  onExpertChange,
  renderUnavailableCard,
  replaceQueryParams,
} from '../core.js';

const GLOSSARY = [
  { term: '1-hour-ahead forecast', def: 'Predicting travel time 60 minutes after the latest observed reading.' },
  { term: 'Persistence baseline', def: 'Simple rule assuming next hour takes the exact same time as this hour.' },
  { term: 'Delay index', def: 'Ratio of predicted travel time to a route’s free-flow baseline travel time.' },
  { term: 'Likely range (90% interval)', def: 'Band calibrated on validation errors expected to contain 9 out of 10 real travel-time outcomes.' },
  { term: 'Calibrated probability', def: 'Adjusted risk percentage that matches how often crashes were actually fatal in unseen test data.' },
  { term: 'Screening threshold', def: 'Priority alert cut-off (7.7%) tuned on training out-of-fold predictions to catch most fatal crashes.' },
  { term: 'Fatal recall', def: 'Share of actual fatal crashes flagged above the screening threshold (59 of 91 = 64.8%).' },
  { term: 'Precision', def: 'Share of flagged crashes that actually turn out fatal (about 1 in 6, or 16.8%).' },
  { term: 'Lift', def: 'How much better the screener catches fatal crashes compared with random flagging (1.85×).' },
  { term: 'Post-crash triage', def: 'Screening severity using facts known only after a crash is reported (crash type and vehicles involved).' },
  { term: 'Chainage (km milestone)', def: '1-D distance marker along a national highway, used because the public dataset has no GPS coordinates.' },
  { term: 'Severe crash', def: 'Crash resulting in either a fatal or grievous injury.' },
  { term: 'Multiple-testing / False discovery', def: 'Statistical correction (Benjamini–Hochberg FDR) preventing random spikes across many 1-km stretches from looking confirmed.' },
  { term: 'SHAP factor', def: 'Contribution of one input feature pushing a specific estimate up or down relative to the average (not causation).' },
  { term: 'Rolling-origin validation', def: 'Testing forecasts strictly forward in time across multiple past windows so no future readings leak.' },
];

export async function renderHelp(container) {
  document.title = 'CityPulse — Help & Trust';

  let summary = null;
  try {
    summary = await apiGet('/api/v1/summary');
  } catch (err) {
    container.innerHTML = renderUnavailableCard('Could not load system summary', err.message);
    return;
  }

  const health = summary.health || {};
  const t = summary.traffic || null;
  const c = summary.crash || null;
  const fr = c?.fatal_risk || null;

  const servedKey = t?.served_model || 'lightgbm_l1_cat';
  const tTest = t?.final_test?.[servedKey];
  const tPers = t?.final_test?.persistence;
  const nTestTraffic = t?.split?.n_test ? Number(t.split.n_test).toLocaleString() : '17,327';
  const pctBeatsPers = tTest?.mae != null && tPers?.mae ? Math.round(((tPers.mae - tTest.mae) / tPers.mae) * 100) : 49;
  const covRaw = t?.interval_90pct?.empirical_coverage_on_test ?? t?.interval_90pct?.empirical_coverage;
  const covPct = covRaw != null ? (Number(covRaw) * 100).toFixed(1) : '90.5';

  const recallRaw = fr?.alert_recall?.value ?? fr?.alert_recall?.rate;
  const recallPct = recallRaw != null ? Math.round(Number(recallRaw) * 100) : 65;
  const recallCounts = fr?.alert_recall ? `${fr.alert_recall.k} of ${fr.alert_recall.n}` : '59 of 91';
  const flagShare = fr?.alert_rate_share_of_test != null ? Math.round(Number(fr.alert_rate_share_of_test) * 100) : 35;
  const liftVal = fr?.alert_lift_over_random != null ? Number(fr.alert_lift_over_random).toFixed(2) : '1.85';
  const ctxRecallRaw = c?.models?.context_only?.time_holdout?.fatal_recall?.value;
  const ctxRecall = ctxRecallRaw != null ? (Number(ctxRecallRaw) * 100).toFixed(1) : '7.7';

  const params = getQueryParams();
  let activeTab = params.get('tab') || 'scorecards';
  if (activeTab === 'validation' && !AppState.expert) activeTab = 'scorecards';
  const initialQuery = params.get('q') || '';
  const expertCls = AppState.expert ? '' : 'hidden';

  container.innerHTML = `
    <div class="max-w-6xl mx-auto flex flex-col gap-gutter-lg page-enter">
      <header class="flex flex-col gap-gutter-xs">
        <h1 class="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface text-balance">
          Can I trust these estimates?
        </h1>
        <p class="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant text-pretty">
          Plain-English accuracy scorecards, verified public dataset provenance, a searchable glossary, and system readiness.
        </p>
      </header>

      <!-- Horizontal Section Tabs -->
      <div class="flex flex-wrap items-center gap-gutter-xs p-gutter-xs rounded-full bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant self-start" role="tablist" aria-label="Help and trust sections">
        <button type="button" role="tab" data-tab="scorecards" class="help-tab px-gutter-md py-gutter-sm rounded-full font-label text-label-sm">Scorecards</button>
        <button type="button" role="tab" data-tab="sources" class="help-tab px-gutter-md py-gutter-sm rounded-full font-label text-label-sm">Sources &amp; Limits</button>
        <button type="button" role="tab" data-tab="glossary" class="help-tab px-gutter-md py-gutter-sm rounded-full font-label text-label-sm">Glossary</button>
        <button type="button" role="tab" data-tab="status" class="help-tab px-gutter-md py-gutter-sm rounded-full font-label text-label-sm">System Status</button>
        <button type="button" role="tab" data-tab="validation" class="help-tab expert-only ${expertCls} px-gutter-md py-gutter-sm rounded-full font-label text-label-sm">Validation</button>
      </div>

      <!-- Tab 1: Accuracy Scorecards -->
      <section id="tab-scorecards" class="tab-panel flex flex-col gap-gutter-lg">
        <div class="grid grid-cols-1 md:grid-cols-2 gap-gutter-lg items-stretch">
          <article class="h-full rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-md">
            <div class="flex items-center gap-gutter-sm">
              <span class="inline-flex items-center justify-center w-9 h-9 rounded-md bg-light-primary-container text-light-on-primary-container dark:bg-dark-primary-container dark:text-dark-on-primary-container">
                <span class="material-symbols-outlined text-title-md" aria-hidden="true">directions_car</span>
              </span>
              <h2 class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">Traffic forecast scorecard</h2>
            </div>
            <ul class="flex flex-col gap-gutter-sm font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
              <li>• Typical error: <strong class="font-semibold text-light-on-surface dark:text-dark-on-surface">${tTest?.mae != null ? Number(tTest.mae).toFixed(2) : '1.53'} minutes</strong> on ${nTestTraffic} unseen test hours across ${summary.n_routes || 13} Bangalore routes.</li>
              <li>• Beats assuming traffic stays the same as last hour (${tPers?.mae != null ? Number(tPers.mae).toFixed(2) : '2.98'} min error) by <strong class="font-semibold text-light-on-surface dark:text-dark-on-surface">${pctBeatsPers}%</strong>.</li>
              <li>• 9 out of 10 actual travel times fall inside the shown "Likely range" (<strong class="font-semibold text-light-on-surface dark:text-dark-on-surface">${covPct}%</strong> observed).</li>
            </ul>
          </article>

          <article class="h-full rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-md">
            <div class="flex items-center gap-gutter-sm">
              <span class="inline-flex items-center justify-center w-9 h-9 rounded-md bg-status-mid-soft text-on-status-mid-soft">
                <span class="material-symbols-outlined text-title-md" aria-hidden="true">medical_services</span>
              </span>
              <h2 class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">Crash triage scorecard</h2>
            </div>
            <ul class="flex flex-col gap-gutter-sm font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
              <li>• Flags <strong class="font-semibold text-light-on-surface dark:text-dark-on-surface">${flagShare}%</strong> of reported crashes for priority screening, catching <strong class="font-semibold text-light-on-surface dark:text-dark-on-surface">${recallPct}%</strong> of fatal crashes (${escapeHtml(recallCounts)}, <strong class="font-semibold text-light-on-surface dark:text-dark-on-surface">${liftVal}×</strong> better than random).</li>
              <li>• About <strong class="font-semibold text-light-on-surface dark:text-dark-on-surface">1 in 6</strong> flagged crashes turns out fatal — useful as a triage aid, never a standalone diagnosis.</li>
            </ul>
            <div class="rounded-md bg-status-mid-soft text-on-status-mid-soft p-gutter-md font-body text-body-sm">
              <strong class="font-semibold">Why post-crash only:</strong> Pre-crash road &amp; weather context alone achieves only <strong>${ctxRecall}%</strong> fatal recall.
            </div>
          </article>
        </div>

        <!-- Chart 5: Model estimated vs. Actually fatal -->
        <section class="rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-md">
          <div class="flex flex-wrap items-center justify-between gap-gutter-sm">
            <div>
              <h2 class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">Model estimated vs. actually fatal</h2>
              <p class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Live calibrated probability buckets from the untouched test set compared against observed fatal rates.</p>
            </div>
            <div class="flex items-center gap-gutter-md font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              <span class="inline-flex items-center gap-gutter-xs"><span class="w-3 h-3 rounded-sm bg-status-low inline-block"></span><span>Model estimated %</span></span>
              <span class="inline-flex items-center gap-gutter-xs"><span class="w-3 h-3 rounded-sm bg-muted-sage inline-block"></span><span>Actually fatal %</span></span>
            </div>
          </div>
          <svg id="calibration-bars" viewBox="0 0 760 220" class="w-full h-auto" role="img" aria-label="Calibration comparison bar chart"></svg>
        </section>
      </section>

      <!-- Tab 2: Data Sources & Limits -->
      <section id="tab-sources" class="tab-panel hidden flex flex-col gap-gutter-lg">
        <div class="rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant overflow-x-auto">
          <table class="w-full text-left border-collapse">
            <thead>
              <tr class="border-b border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-low dark:bg-dark-surface-container font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                <th class="py-gutter-md px-gutter-lg">Dataset</th>
                <th class="py-gutter-md px-gutter-lg">Coverage</th>
                <th class="py-gutter-md px-gutter-lg">Licence</th>
                <th class="py-gutter-md px-gutter-lg">Known limits</th>
                <th class="py-gutter-md px-gutter-lg">Verified source</th>
              </tr>
            </thead>
            <tbody class="font-body text-body-sm text-light-on-surface dark:text-dark-on-surface">
              <tr class="border-b border-light-outline-variant dark:border-dark-outline-variant">
                <td class="py-gutter-md px-gutter-lg font-semibold">Bangalore City Travel Times</td>
                <td class="py-gutter-md px-gutter-lg tabular-nums">2025-09-25 to 2026-12-02 · 13 routes</td>
                <td class="py-gutter-md px-gutter-lg"><a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer" class="underline text-light-primary dark:text-dark-primary">CC BY 4.0 ↗</a></td>
                <td class="py-gutter-md px-gutter-lg">Whole-minute Google Maps estimates; one city; not live traffic feeds</td>
                <td class="py-gutter-md px-gutter-lg"><a href="https://github.com/thecont1/traffic-monitor-lizard/tree/fcdb9001d352b720491388d8c7b0cc2204f343f5" target="_blank" rel="noopener noreferrer" class="underline text-light-primary dark:text-dark-primary">GitHub (pinned) ↗</a></td>
              </tr>
              <tr>
                <td class="py-gutter-md px-gutter-lg font-semibold">Indian Highway Crash Records (NH-9 &amp; NH-2)</td>
                <td class="py-gutter-md px-gutter-lg tabular-nums">2013–2018 · 3,249 cleaned rows</td>
                <td class="py-gutter-md px-gutter-lg"><a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer" class="underline text-light-primary dark:text-dark-primary">CC BY 4.0 ↗</a></td>
                <td class="py-gutter-md px-gutter-lg">No GPS coordinates (chainage km only); two highway sections; some codes undocumented</td>
                <td class="py-gutter-md px-gutter-lg whitespace-nowrap">
                  <a href="https://doi.org/10.5281/zenodo.7773156" target="_blank" rel="noopener noreferrer" class="underline text-light-primary dark:text-dark-primary mr-gutter-sm">Zenodo Data ↗</a>
                  <a href="https://doi.org/10.5281/zenodo.7879331" target="_blank" rel="noopener noreferrer" class="underline text-light-primary dark:text-dark-primary">Codebook ↗</a>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="rounded-lg bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
          <strong class="font-semibold text-light-on-surface dark:text-dark-on-surface">Important separation:</strong> The two datasets come from completely different years, cities/highways, and publishers. CityPulse never correlates Bangalore traffic with NH-9/NH-2 highway crashes, and never guesses meanings for undocumented raw crash codes.
        </div>
      </section>

      <!-- Tab 3: Searchable Glossary -->
      <section id="tab-glossary" class="tab-panel hidden flex flex-col gap-gutter-md">
        <div class="flex items-center gap-gutter-sm max-w-md">
          <input id="glossary-search" type="search" value="${escapeHtml(initialQuery)}" placeholder="Search 15 glossary terms..." class="flex-1 rounded-full bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-body text-body-sm py-gutter-sm px-gutter-md">
          <button id="glossary-clear" type="button" class="px-gutter-md py-gutter-sm rounded-full bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-sm text-light-on-surface dark:text-dark-on-surface">Clear</button>
        </div>
        <div id="glossary-grid" class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-gutter-md items-stretch"></div>
      </section>

      <!-- Tab 4: System Status -->
      <section id="tab-status" class="tab-panel hidden flex flex-col gap-gutter-lg">
        <div class="grid grid-cols-1 md:grid-cols-2 gap-gutter-lg">
          <article class="rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex items-center justify-between gap-gutter-sm">
            <div>
              <h3 class="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface">Traffic model</h3>
              <p class="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">${escapeHtml(health.served_traffic_model || 'Not trained')} · horizon +1h</p>
            </div>
            <span class="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full ${health.traffic_ready ? 'bg-status-low-soft text-on-status-low-soft' : 'bg-status-mid-soft text-on-status-mid-soft'} font-label text-label-sm">
              <span class="material-symbols-outlined text-body-md" aria-hidden="true">${health.traffic_ready ? 'check_circle' : 'warning'}</span>
              <span>${health.traffic_ready ? 'Ready' : 'Missing'}</span>
            </span>
          </article>

          <article class="rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex items-center justify-between gap-gutter-sm">
            <div>
              <h3 class="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface">Crash triage model</h3>
              <p class="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">${escapeHtml(health.served_crash_model || 'Not trained')} · sigmoid calibrated</p>
            </div>
            <span class="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full ${health.crash_ready ? 'bg-status-low-soft text-on-status-low-soft' : 'bg-status-mid-soft text-on-status-mid-soft'} font-label text-label-sm">
              <span class="material-symbols-outlined text-body-md" aria-hidden="true">${health.crash_ready ? 'check_circle' : 'warning'}</span>
              <span>${health.crash_ready ? 'Ready' : 'Missing'}</span>
            </span>
          </article>
        </div>

        ${(health.missing_artifacts || []).length ? `<div class="rounded-md bg-status-mid-soft text-on-status-mid-soft p-gutter-md font-body text-body-sm">Missing artifact files: ${(health.missing_artifacts || []).map(escapeHtml).join(', ')}</div>` : ''}

        <div class="expert-only ${expertCls} rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-sm">
          <h3 class="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface">Verification &amp; training CLI commands</h3>
          <div class="flex flex-col gap-gutter-xs font-mono text-mono-sm">
            ${[
              'python -m citypulse.fetch_data --verify-only',
              'python -m citypulse.train_traffic',
              'python -m citypulse.train_crash',
              'pytest -q',
            ].map((cmd) => `
              <div class="flex items-center justify-between gap-gutter-sm rounded bg-light-surface-container-low dark:bg-dark-surface-container px-gutter-md py-gutter-xs">
                <span class="truncate">${escapeHtml(cmd)}</span>
                <button type="button" class="copy-cmd underline text-light-primary dark:text-dark-primary shrink-0" data-cmd="${escapeHtml(cmd)}">Copy</button>
              </div>
            `).join('')}
          </div>
        </div>
      </section>

      <!-- Tab 5: Statistical Validation (Expert Mode Only) -->
      <section id="tab-validation" class="tab-panel hidden flex flex-col gap-gutter-lg">
        <article class="rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-md">
          <div>
            <h2 class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">Traffic test-block leaderboard (day-block bootstrap 95% CI)</h2>
            <p class="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Untouched 8-week test block · n = ${nTestTraffic} forecasts · served winner selected on 4-fold dev rolling-origin CV</p>
          </div>
          <div id="val-traffic-table" class="overflow-x-auto"></div>
        </article>

        <article class="rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-md">
          <div>
            <h2 class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">Crash calibration curve (before vs. after sigmoid calibration)</h2>
            <p class="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Brier score: ${fr?.brier_uncalibrated != null ? Number(fr.brier_uncalibrated).toFixed(4) : '0.1218'} → ${fr?.brier_sigmoid_calibrated != null ? Number(fr.brier_sigmoid_calibrated).toFixed(4) : '0.0793'} (paired Δ vs baseline: ${fr?.brier_diff_calibrated_minus_baseline != null ? Number(fr.brier_diff_calibrated_minus_baseline).toFixed(4) : '-0.0032'})</p>
          </div>
          <svg id="reliability-curve" viewBox="0 0 640 240" class="w-full max-w-2xl h-auto" role="img" aria-label="Before and after sigmoid calibration reliability curve"></svg>
        </article>
      </section>
    </div>
  `;

  function switchTab(target, syncUrl = true) {
    activeTab = target;
    if (syncUrl) replaceQueryParams({ tab: target });
    container.querySelectorAll('.help-tab').forEach((tab) => {
      const act = tab.getAttribute('data-tab') === target;
      tab.setAttribute('aria-selected', act ? 'true' : 'false');
      tab.classList.toggle('bg-light-primary', act);
      tab.classList.toggle('text-light-on-primary', act);
      tab.classList.toggle('dark:bg-dark-primary', act);
      tab.classList.toggle('dark:text-dark-on-primary', act);
      tab.classList.toggle('text-light-on-surface-variant', !act);
      tab.classList.toggle('dark:text-dark-on-surface-variant', !act);
    });
    container.querySelectorAll('.tab-panel').forEach((p) => p.classList.add('hidden'));
    container.querySelector(`#tab-${target}`)?.classList.remove('hidden');
  }

  // Render Chart 5: Model estimated vs actually fatal (from real reliability_calibrated)
  function renderCalibrationBars() {
    const svg = container.querySelector('#calibration-bars');
    const rel = fr?.reliability_calibrated || [];
    if (!rel.length) {
      svg.innerHTML = '<text x="380" y="110" text-anchor="middle" class="fill-light-on-surface-variant">Calibration bins unavailable.</text>';
      return;
    }
    const maxPct = Math.max(25, ...rel.map((b) => Math.max(b.mean_predicted * 100, b.observed_rate * 100))) * 1.15;
    const W = 760, H = 220, padL = 44, padR = 20, padT = 22, padB = 42;
    const plotH = H - padT - padB;
    const step = (W - padL - padR) / rel.length;

    let out = '';
    for (let g = 0; g <= 3; g++) {
      const p = Math.round((g / 3) * maxPct);
      const yy = padT + plotH - (p / maxPct) * plotH;
      out += `<line x1="${padL}" y1="${yy}" x2="${W - padR}" y2="${yy}" class="stroke-light-outline-variant dark:stroke-dark-outline-variant" stroke-dasharray="3 3"/>`;
      out += `<text x="${padL - 8}" y="${yy + 4}" text-anchor="end" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant" font-size="11">${p}%</text>`;
    }

    rel.forEach((b, i) => {
      const predPct = b.mean_predicted * 100;
      const obsPct = b.observed_rate * 100;
      const xCenter = padL + i * step + step / 2;
      const h1 = Math.max(2, (predPct / maxPct) * plotH);
      const h2 = Math.max(2, (obsPct / maxPct) * plotH);
      out += `<rect x="${xCenter - 28}" y="${padT + plotH - h1}" width="24" height="${h1}" rx="4" class="fill-status-low"><title>Estimated ${predPct.toFixed(1)}% (n=${b.n})</title></rect>`;
      out += `<rect x="${xCenter + 4}" y="${padT + plotH - h2}" width="24" height="${h2}" rx="4" class="fill-muted-sage"><title>Actually fatal ${obsPct.toFixed(1)}% (n=${b.n})</title></rect>`;
      out += `<text x="${xCenter - 16}" y="${padT + plotH - h1 - 5}" text-anchor="middle" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant" font-size="10">${predPct.toFixed(0)}%</text>`;
      out += `<text x="${xCenter + 16}" y="${padT + plotH - h2 - 5}" text-anchor="middle" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant" font-size="10">${obsPct.toFixed(0)}%</text>`;
      out += `<text x="${xCenter}" y="${H - 22}" text-anchor="middle" class="fill-light-on-surface dark:fill-dark-on-surface" font-size="11">Bucket ${i + 1}</text>`;
      out += `<text x="${xCenter}" y="${H - 8}" text-anchor="middle" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant" font-size="10">n = ${b.n}</text>`;
    });
    svg.innerHTML = out;
  }

  // Render Expert Validation tables & Chart 6 reliability curve
  function renderValidation() {
    const tblBox = container.querySelector('#val-traffic-table');
    if (t?.final_test) {
      const rows = Object.entries(t.final_test).sort((a, b) => (a[1].mae ?? 99) - (b[1].mae ?? 99));
      tblBox.innerHTML = `
        <table class="w-full text-left border-collapse font-mono text-mono-sm tabular-nums">
          <thead>
            <tr class="bg-light-surface-container-low dark:bg-dark-surface-container border-b border-light-outline-variant dark:border-dark-outline-variant">
              <th class="p-2">Model</th><th class="p-2">MAE (min)</th><th class="p-2">95% CI</th><th class="p-2">RMSE</th><th class="p-2">3-class F1</th>
            </tr>
          </thead>
          <tbody>
            ${rows.map(([name, m]) => {
              const isServed = name === servedKey;
              return `<tr class="border-b border-light-outline-variant/60 dark:border-dark-outline-variant/60 ${isServed ? 'bg-light-primary-container/50 dark:bg-dark-primary-container/50 font-semibold' : ''}">
                <td class="p-2">${escapeHtml(name)}${isServed ? ' (served)' : ''}</td>
                <td class="p-2">${m.mae != null ? Number(m.mae).toFixed(3) : '—'}</td>
                <td class="p-2">${m.mae_ci95 ? `${Number(m.mae_ci95[0]).toFixed(3)} – ${Number(m.mae_ci95[1]).toFixed(3)}` : '—'}</td>
                <td class="p-2">${m.rmse != null ? Number(m.rmse).toFixed(3) : '—'}</td>
                <td class="p-2">${m.congestion_class?.macro_f1 != null ? Number(m.congestion_class.macro_f1).toFixed(3) : '—'}</td>
              </tr>`;
            }).join('')}
          </tbody>
        </table>
      `;
    }

    const svg = container.querySelector('#reliability-curve');
    const uncal = fr?.reliability_uncalibrated || [];
    const cal = fr?.reliability_calibrated || [];
    if (uncal.length || cal.length) {
      const maxP = Math.max(0.45, ...uncal.map((b) => Math.max(b.mean_predicted, b.observed_rate)), ...cal.map((b) => Math.max(b.mean_predicted, b.observed_rate)));
      const W = 640, H = 240, padL = 48, padR = 24, padT = 20, padB = 34;
      const plotW = W - padL - padR, plotH = H - padT - padB;
      const xPos = (p) => padL + (p / maxP) * plotW;
      const yPos = (p) => padT + plotH - (p / maxP) * plotH;

      let out = `<line x1="${xPos(0)}" y1="${yPos(0)}" x2="${xPos(maxP)}" y2="${yPos(maxP)}" class="stroke-light-outline dark:stroke-dark-outline" stroke-dasharray="4 4"/>`;
      if (uncal.length) {
        const pts = uncal.map((b) => `${xPos(b.mean_predicted)},${yPos(b.observed_rate)}`).join(' ');
        out += `<polyline fill="none" class="stroke-status-high" stroke-width="2" stroke-dasharray="5 3" points="${pts}"/>`;
        uncal.forEach((b) => { out += `<circle cx="${xPos(b.mean_predicted)}" cy="${yPos(b.observed_rate)}" r="4" class="fill-status-high"/>`; });
      }
      if (cal.length) {
        const pts = cal.map((b) => `${xPos(b.mean_predicted)},${yPos(b.observed_rate)}`).join(' ');
        out += `<polyline fill="none" class="stroke-status-low" stroke-width="2.5" points="${pts}"/>`;
        cal.forEach((b) => { out += `<circle cx="${xPos(b.mean_predicted)}" cy="${yPos(b.observed_rate)}" r="4.5" class="fill-status-low"/>`; });
      }
      out += `<text x="${padL}" y="${H - 8}" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant" font-size="10">0% predicted</text>`;
      out += `<text x="${W - padR}" y="${H - 8}" text-anchor="end" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant" font-size="10">${Math.round(maxP * 100)}% predicted (blue = calibrated, orange dashed = uncalibrated)</text>`;
      svg.innerHTML = out;
    }
  }

  function renderGlossary(q) {
    const grid = container.querySelector('#glossary-grid');
    const query = (q || '').trim().toLowerCase();
    const filtered = GLOSSARY.filter(
      (g) => !query || g.term.toLowerCase().includes(query) || g.def.toLowerCase().includes(query)
    );
    if (!filtered.length) {
      grid.innerHTML = `<p class="col-span-full font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">No glossary terms match "${escapeHtml(q)}".</p>`;
      return;
    }
    const highlight = (txt) => {
      const safe = escapeHtml(txt);
      if (!query) return safe;
      const re = new RegExp(`(${query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'gi');
      return safe.replace(re, '<mark class="rounded px-0.5 bg-status-mid-soft text-on-status-mid-soft">$1</mark>');
    };
    grid.innerHTML = filtered.map((g) => `
      <article class="h-full rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-xs">
        <h3 class="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface">${highlight(g.term)}</h3>
        <p class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">${highlight(g.def)}</p>
      </article>
    `).join('');
  }

  container.querySelectorAll('.help-tab').forEach((tab) => {
    tab.addEventListener('click', () => switchTab(tab.getAttribute('data-tab')));
  });

  const searchInput = container.querySelector('#glossary-search');
  searchInput.addEventListener('input', () => {
    replaceQueryParams({ tab: 'glossary', q: searchInput.value || null });
    renderGlossary(searchInput.value);
  });

  container.querySelector('#glossary-clear').addEventListener('click', () => {
    searchInput.value = '';
    replaceQueryParams({ tab: 'glossary', q: null });
    renderGlossary('');
  });

  container.querySelectorAll('.copy-cmd').forEach((btn) => {
    btn.addEventListener('click', () => {
      const cmd = btn.getAttribute('data-cmd');
      copyToClipboard(cmd, null, `Copied: ${cmd}`);
    });
  });

  // If user turns off Expert mode while on Validation tab, bounce cleanly back to Scorecards.
  onExpertChange((isExp) => {
    if (!isExp && activeTab === 'validation' && document.body.contains(container)) {
      switchTab('scorecards');
    }
  });

  renderCalibrationBars();
  renderValidation();
  renderGlossary(initialQuery);
  switchTab(activeTab, false);
}
