// Page 4: Dangerous Stretches (/stretches) — Real 1-km highway strip chart, Top-5 cards & Expert statistical audit.
import {
  AppState,
  apiGet,
  downloadTextFile,
  escapeHtml,
  getQueryParams,
  renderUnavailableCard,
  replaceQueryParams,
  showToast,
} from '../core.js';

export async function renderStretches(container, ctx = {}) {
  const isStale = ctx.isStale || (() => false);
  const signal = ctx.signal;
  document.title = 'CityPulse — Dangerous Stretches';

  const params = getQueryParams();
  let currentHw = params.get('highway') === 'nh2' ? 'nh2' : 'nh9';
  let currentSort = 'crashes';
  let selectedKm = params.get('km') ? parseInt(params.get('km'), 10) : null;
  let currentExpTab = 'testing';
  let hsData = null;
  let hwReqSeq = 0;

  const expertCls = AppState.expert ? '' : 'hidden';

  container.innerHTML = `
    <div class="max-w-6xl mx-auto flex flex-col gap-gutter-lg page-enter">
      <!-- Header + Corridor Selector -->
      <header class="flex flex-col gap-gutter-md">
        <div class="flex flex-col gap-gutter-xs">
          <h1 class="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface text-balance">
            Where are highway crashes most common?
          </h1>
          <p class="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant text-pretty">
            Compare 1-km highway crash density against whether local severity actually stands out above chance.
          </p>
        </div>

        <div class="inline-flex flex-wrap p-gutter-xs rounded-full bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant gap-gutter-xs self-start" role="group" aria-label="Select highway corridor">
          <button type="button" data-hw="nh9" class="hw-toggle px-gutter-md py-gutter-sm rounded-full font-label text-label-sm transition-colors duration-micro ease-micro ${currentHw === 'nh9' ? 'bg-light-primary text-light-on-primary dark:bg-dark-primary dark:text-dark-on-primary' : 'text-light-on-surface-variant dark:text-dark-on-surface-variant'}">
            NH-9 Pune–Solapur (km 150–252 · 102 active 1-km bins)
          </button>
          <button type="button" data-hw="nh2" class="hw-toggle px-gutter-md py-gutter-sm rounded-full font-label text-label-sm transition-colors duration-micro ease-micro ${currentHw === 'nh2' ? 'bg-light-primary text-light-on-primary dark:bg-dark-primary dark:text-dark-on-primary' : 'text-light-on-surface-variant dark:text-dark-on-surface-variant'}">
            NH-2 Barwa-Adda–Panagarh (km 398–521 · 124 active 1-km bins)
          </button>
        </div>
      </header>

      <div id="stretches-body" class="flex flex-col gap-gutter-lg">
        <!-- Corridor Baseline Summary Strip -->
        <section aria-label="Corridor baseline summary" class="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg items-stretch">
          <article class="h-full rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-xs">
            <span class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Total recorded crashes</span>
            <span id="sum-crashes" class="font-display text-headline-lg text-light-on-surface dark:text-dark-on-surface tabular-nums">—</span>
            <span id="sum-years" class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">—</span>
          </article>

          <article class="h-full rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-xs">
            <span class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Corridor average severe share</span>
            <span id="sum-severe" class="font-display text-headline-lg text-light-on-surface dark:text-dark-on-surface tabular-nums">—</span>
            <span class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Severe = Fatal or Grievous injury</span>
          </article>

          <article class="h-full rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col justify-between gap-gutter-xs">
            <div class="flex items-center gap-gutter-xs text-on-status-mid-soft dark:text-dark-tertiary">
              <span class="material-symbols-outlined text-title-md" aria-hidden="true">balance</span>
              <span class="font-label text-label-sm">Honest statistical verdict</span>
            </div>
            <p class="font-body text-body-sm text-light-on-surface dark:text-dark-on-surface text-pretty">
              Crash counts repeat across years; higher local severity is <strong class="font-semibold">not</strong> confirmed above chance.
            </p>
            <a href="/help?tab=validation&mode=expert" data-spa-link class="inline-flex items-center gap-gutter-xs font-label text-label-sm text-light-primary dark:text-dark-primary underline underline-offset-2 mt-gutter-xs">
              <span>See statistical test</span>
              <span class="material-symbols-outlined text-body-sm" aria-hidden="true">arrow_forward</span>
            </a>
          </article>
        </section>

        <!-- Chart 4: 1-D Highway Strip Chart -->
        <section aria-label="1-D highway kilometer strip chart" class="rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-md">
          <div class="flex flex-wrap items-center justify-between gap-gutter-sm">
            <div>
              <h2 class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">1-D highway kilometer strip</h2>
              <p class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Shown as a highway kilometer strip because the public dataset records milestone distance only (no GPS coordinates).
              </p>
            </div>
            <div class="flex flex-wrap items-center gap-gutter-md font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              <span class="inline-flex items-center gap-gutter-xs"><span class="w-3 h-3 rounded-sm bg-muted-sage inline-block"></span><span>Lower severe share</span></span>
              <span class="inline-flex items-center gap-gutter-xs"><span class="w-3 h-3 rounded-sm bg-status-low inline-block"></span><span>Above avg severe share</span></span>
              <span class="inline-flex items-center gap-gutter-xs"><span class="w-3 h-3 rounded-sm bg-status-high inline-block"></span><span>Possible (unadjusted)</span></span>
            </div>
          </div>

          <div class="relative w-full overflow-x-auto">
            <svg id="strip-chart" viewBox="0 0 920 250" class="w-full min-w-[600px] h-auto" role="img" aria-label="1-D highway kilometer crash strip chart"></svg>
          </div>
          <div id="strip-readout" class="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-surface dark:text-dark-on-surface tabular-nums">
            Click or hover any 1-km bar to inspect crash count, severe share, and statistical status.
          </div>
        </section>

        <!-- Top 5 Plain-Language Stretch Cards -->
        <section aria-label="Top 5 stretches on this highway" class="flex flex-col gap-gutter-md">
          <div class="flex flex-wrap items-center justify-between gap-gutter-md">
            <h2 class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">Top 5 stretches on this highway</h2>
            <div class="inline-flex p-gutter-xs rounded-full bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant gap-gutter-xs" role="group" aria-label="Sort stretches">
              <button type="button" data-sort="crashes" class="sort-btn px-gutter-md py-gutter-xs rounded-full bg-light-primary text-light-on-primary dark:bg-dark-primary dark:text-dark-on-primary font-label text-label-sm">
                Most crashes
              </button>
              <button type="button" data-sort="severe" class="sort-btn px-gutter-md py-gutter-xs rounded-full text-light-on-surface-variant dark:text-dark-on-surface-variant font-label text-label-sm">
                Highest severe share (n ≥ 10)
              </button>
            </div>
          </div>
          <div id="stretch-cards" class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-gutter-lg items-stretch"></div>
        </section>

        <!-- Expert Mode Audit Tabs -->
        <section id="expert-drawer" class="expert-only ${expertCls} rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-lg">
          <div class="flex flex-wrap items-center justify-between gap-gutter-md">
            <div>
              <h2 class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">Expert audit: Multiple testing, stability &amp; DBSCAN</h2>
              <p id="exp-audit-sub" class="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">1,000-shuffle permutation test · Benjamini-Hochberg FDR · 1-D DBSCAN (eps = 0.5 km) · 0 GPS columns in CSV</p>
            </div>
            <div class="inline-flex flex-wrap p-gutter-xs rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant gap-gutter-xs" role="tablist">
              <button type="button" role="tab" aria-selected="true" data-exptab="testing" class="exp-tab px-gutter-md py-gutter-xs rounded-full bg-light-primary text-light-on-primary font-mono text-mono-sm">Multiple testing</button>
              <button type="button" role="tab" aria-selected="false" data-exptab="stability" class="exp-tab px-gutter-md py-gutter-xs rounded-full text-light-on-surface-variant dark:text-dark-on-surface-variant font-mono text-mono-sm">Year stability</button>
              <button type="button" role="tab" aria-selected="false" data-exptab="bins" class="exp-tab px-gutter-md py-gutter-xs rounded-full text-light-on-surface-variant dark:text-dark-on-surface-variant font-mono text-mono-sm">All 1-km bins</button>
              <button type="button" role="tab" aria-selected="false" data-exptab="dbscan" class="exp-tab px-gutter-md py-gutter-xs rounded-full text-light-on-surface-variant dark:text-dark-on-surface-variant font-mono text-mono-sm">DBSCAN</button>
            </div>
          </div>

          <div id="exp-tab-testing" class="exp-panel grid grid-cols-1 md:grid-cols-2 gap-gutter-md font-mono text-mono-sm"></div>
          <div id="exp-tab-stability" class="exp-panel hidden flex flex-col gap-gutter-md font-mono text-mono-sm"></div>
          <div id="exp-tab-bins" class="exp-panel hidden flex flex-col gap-gutter-sm"></div>
          <div id="exp-tab-dbscan" class="exp-panel hidden flex flex-col gap-gutter-md font-mono text-mono-sm"></div>
        </section>
      </div>
    </div>
  `;

  function renderStripChart(d) {
    const svg = container.querySelector('#strip-chart');
    const readout = container.querySelector('#strip-readout');
    const bins = d.bins || [];
    if (!bins.length) return;

    const avgRate = Number(d.corridor_summary?.severe_rate ?? 0.45);
    const maxC = Math.max(1, ...bins.map((b) => b.crashes));
    const top5Set = new Set(bins.slice().sort((a, b) => b.crashes - a.crashes).slice(0, 5).map((b) => b.km));

    const W = 920, H = 250, padL = 42, padR = 18, padT = 32, padB = 34;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const step = plotW / bins.length;
    const barW = Math.max(3, step * 0.78);

    let out = '';
    for (let g = 0; g <= 3; g++) {
      const v = Math.round((g / 3) * maxC);
      const yy = padT + plotH - (v / maxC) * plotH;
      out += `<line x1="${padL}" y1="${yy}" x2="${W - padR}" y2="${yy}" class="stroke-light-outline-variant dark:stroke-dark-outline-variant" stroke-dasharray="3 3"/>`;
      out += `<text x="${padL - 8}" y="${yy + 4}" text-anchor="end" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant" font-size="11">${v}</text>`;
    }

    const labelStep = Math.max(1, Math.ceil(bins.length / 12));
    bins.forEach((b, i) => {
      const bh = Math.max(2, (b.crashes / maxC) * plotH);
      const bx = padL + i * step + (step - barW) / 2;
      const by = padT + plotH - bh;
      const pct = Math.round(b.severe_rate * 100);
      const fillCls = b.above_corridor_severe_rate
        ? 'fill-status-high'
        : b.severe_rate >= avgRate
          ? 'fill-status-low'
          : 'fill-muted-sage';
      const isSel = selectedKm === b.km;
      const info = `km ${b.km}–${b.km + 1} · ${b.crashes} crashes · ${b.severe} severe (${pct}%) · Corridor avg ${(avgRate * 100).toFixed(1)}% · Status: ${b.above_corridor_severe_rate ? 'Possible (unadjusted; 0 bins pass BH-FDR q < 0.05)' : 'Consistent with corridor average'}`;

      out += `<rect class="strip-bar cursor-pointer ${fillCls}" data-km="${b.km}" data-info="${escapeHtml(info)}" x="${bx.toFixed(1)}" y="${by.toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" rx="2" ${isSel ? 'stroke="#0D1B2A" stroke-width="2.2"' : ''}/>`;
      if (b.above_corridor_severe_rate) {
        out += `<line x1="${bx.toFixed(1)}" y1="${(by - 3).toFixed(1)}" x2="${(bx + barW).toFixed(1)}" y2="${(by - 3).toFixed(1)}" class="stroke-status-mid" stroke-width="2" stroke-dasharray="3 2"/>`;
      }
      if (top5Set.has(b.km)) {
        out += `<text x="${(bx + barW / 2).toFixed(1)}" y="${Math.max(12, by - 7).toFixed(1)}" text-anchor="middle" font-weight="600" class="fill-light-on-surface dark:fill-dark-on-surface" font-size="9.5">${b.km}</text>`;
      }
      if (i % labelStep === 0 || i === bins.length - 1) {
        out += `<text x="${(bx + barW / 2).toFixed(1)}" y="${H - 10}" text-anchor="middle" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant" font-size="10">${b.km}</text>`;
      }
    });

    svg.innerHTML = out;
    svg.querySelectorAll('.strip-bar').forEach((bar) => {
      bar.addEventListener('mouseenter', () => { readout.textContent = bar.getAttribute('data-info'); });
      bar.addEventListener('click', () => {
        selectedKm = parseInt(bar.getAttribute('data-km'), 10);
        replaceQueryParams({ highway: currentHw, km: selectedKm });
        readout.textContent = bar.getAttribute('data-info');
        renderStripChart(d);
        renderStretchCards(d);
      });
    });

    if (selectedKm != null) {
      const selBar = svg.querySelector(`.strip-bar[data-km="${selectedKm}"]`);
      if (selBar) readout.textContent = selBar.getAttribute('data-info');
    }
  }

  function renderStretchCards(d) {
    const box = container.querySelector('#stretch-cards');
    const bins = d.bins || [];
    let pool = bins.slice();
    if (currentSort === 'severe') {
      pool = pool.filter((b) => b.crashes >= 10).sort((a, b) => b.severe_rate - a.severe_rate || b.crashes - a.crashes);
    } else {
      pool.sort((a, b) => b.crashes - a.crashes || b.severe_rate - a.severe_rate);
    }
    const top5 = pool.slice(0, 5);
    if (selectedKm != null && !top5.some((b) => b.km === selectedKm)) {
      const picked = bins.find((b) => b.km === selectedKm);
      if (picked) top5.unshift(picked);
    }

    box.innerHTML = top5.map((b) => {
      const pct = Math.round(b.severe_rate * 100);
      const isSel = selectedKm === b.km;
      const badge = b.above_corridor_severe_rate
        ? `<span class="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-status-mid-soft text-on-status-mid-soft font-label text-label-sm"><span class="material-symbols-outlined text-body-sm" aria-hidden="true">warning</span><span>Possible</span></span>`
        : `<span class="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-light-surface-container text-light-on-surface dark:bg-dark-surface-container dark:text-dark-on-surface font-label text-label-sm"><span class="material-symbols-outlined text-body-sm" aria-hidden="true">check_circle</span><span>Consistent</span></span>`;

      return `<article class="h-full rounded-lg bg-light-surface dark:bg-dark-surface border ${isSel ? 'border-light-primary dark:border-dark-primary ring-2 ring-light-primary' : 'border-light-outline-variant dark:border-dark-outline-variant'} p-gutter-xl flex flex-col justify-between gap-gutter-md">
        <div class="flex flex-col gap-gutter-xs">
          <div class="flex items-center justify-between gap-gutter-sm">
            <h3 class="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface tabular-nums">km ${b.km} – ${b.km + 1}</h3>
            ${badge}
          </div>
          <p class="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">${b.crashes} crashes · ${b.severe} severe (${pct}%)</p>
          <p class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">${b.above_corridor_severe_rate ? 'Unadjusted lower 95% bound exceeds average; 0 bins pass multiple-testing correction.' : 'Severe share is consistent with the overall corridor average.'}</p>
        </div>
        <a href="/crash-triage?corridor=${encodeURIComponent(currentHw)}&km=${b.km}" data-spa-link class="inline-flex items-center gap-gutter-xs font-label text-label-sm text-light-primary dark:text-dark-primary hover:underline">
          <span>Test a crash at km ${b.km}</span>
          <span class="material-symbols-outlined text-body-md" aria-hidden="true">arrow_forward</span>
        </a>
      </article>`;
    }).join('');
  }

  function renderExpertAudit(d) {
    // Tab 1: Multiple testing
    const audit = d.all_corridors_audit || {};
    container.querySelector('#exp-tab-testing').innerHTML = Object.entries(audit).map(([sec, info]) => {
      const mt = info.severity_permutation_test || {};
      return `<div class="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container p-gutter-md flex flex-col gap-gutter-xs">
        <span class="font-semibold text-light-on-surface dark:text-dark-on-surface">${escapeHtml(sec)}</span>
        <span class="text-light-on-surface-variant dark:text-dark-on-surface-variant">Bins tested (n ≥ 10): ${mt.bins_tested ?? '—'} · Unadjusted flagged: ${mt.observed_passing_wilson95 ?? '—'} (expected by chance: ${mt.shuffled_mean_passing != null ? Number(mt.shuffled_mean_passing).toFixed(2) : '—'})</span>
        <span class="text-light-on-surface-variant dark:text-dark-on-surface-variant">1,000-shuffle permutation p = ${mt.permutation_p_value != null ? Number(mt.permutation_p_value).toFixed(3) : '—'}</span>
        <span class="text-light-on-surface-variant dark:text-dark-on-surface-variant">BH-FDR min q = ${mt.bh_fdr_min_q != null ? Number(mt.bh_fdr_min_q).toFixed(3) : '—'} · Confirmed bins (q &lt; 0.05): ${mt.bh_fdr_passing_q05 ?? 0}</span>
      </div>`;
    }).join('');

    const coordCols = d.coordinates_present_columns || [];
    const subEl = container.querySelector('#exp-audit-sub');
    if (subEl) {
      subEl.textContent = `1,000-shuffle permutation test · Benjamini-Hochberg FDR · 1-D DBSCAN (eps = 0.5 km) · GPS columns in CSV: ${coordCols.length ? coordCols.join(', ') : '0 (1-D chainage only)'}`;
    }

    // Tab 2: Year stability (with SVG comparison chart + cards)
    const stab = d.fixed_1km_bins?.stability_top10 || [];
    const stabEl = container.querySelector('#exp-tab-stability');
    if (stab.length) {
      const maxShare = Math.max(0.25, ...stab.map((r) => Math.max(Number(r.captured_share), Number(r.random_expected_share)))) * 1.15;
      const W = 640, H = 160, padL = 44, padR = 20, padT = 18, padB = 30;
      const plotH = H - padT - padB;
      const step = (W - padL - padR) / stab.length;
      let barsSvg = '';
      for (let g = 0; g <= 2; g++) {
        const v = (g / 2) * maxShare;
        const yy = padT + plotH - (v / maxShare) * plotH;
        barsSvg += `<line x1="${padL}" y1="${yy}" x2="${W - padR}" y2="${yy}" class="stroke-light-outline-variant dark:stroke-dark-outline-variant" stroke-dasharray="3 3"/>`;
        barsSvg += `<text x="${padL - 8}" y="${yy + 4}" text-anchor="end" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant" font-size="10">${Math.round(v * 100)}%</text>`;
      }
      stab.forEach((row, idx) => {
        const cx = padL + idx * step + step / 2;
        const capH = Math.max(2, (Number(row.captured_share) / maxShare) * plotH);
        const rndH = Math.max(2, (Number(row.random_expected_share) / maxShare) * plotH);
        barsSvg += `<rect x="${cx - 26}" y="${padT + plotH - capH}" width="22" height="${capH}" rx="3" class="fill-status-low"><title>Captured ${(Number(row.captured_share) * 100).toFixed(1)}%</title></rect>`;
        barsSvg += `<rect x="${cx + 4}" y="${padT + plotH - rndH}" width="22" height="${rndH}" rx="3" class="fill-muted-sage"><title>Random baseline ${(Number(row.random_expected_share) * 100).toFixed(1)}%</title></rect>`;
        barsSvg += `<text x="${cx - 15}" y="${padT + plotH - capH - 4}" text-anchor="middle" class="fill-light-on-surface dark:fill-dark-on-surface" font-size="10">${(Number(row.captured_share) * 100).toFixed(1)}%</text>`;
        barsSvg += `<text x="${cx + 15}" y="${padT + plotH - rndH - 4}" text-anchor="middle" class="fill-light-on-surface-variant dark:fill-dark-on-surface-variant" font-size="10">${(Number(row.random_expected_share) * 100).toFixed(1)}%</text>`;
        barsSvg += `<text x="${cx}" y="${H - 10}" text-anchor="middle" class="fill-light-on-surface dark:fill-dark-on-surface" font-size="11">${row.test_year} (${Number(row.lift_over_random).toFixed(2)}×)</text>`;
      });
      stabEl.innerHTML = `
        <p class="text-light-on-surface-variant dark:text-dark-on-surface-variant">Top-10 prior-year 1-km bins capturing next-year crashes (blue) vs random baseline (sage) on ${escapeHtml(d.section)}:</p>
        <svg viewBox="0 0 ${W} ${H}" class="w-full max-w-2xl h-auto" role="img" aria-label="Year-forward top-10 bin capture vs random baseline">${barsSvg}</svg>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-gutter-sm">
          ${stab.map((row) => `
            <div class="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container p-gutter-md flex flex-col gap-gutter-xs">
              <span class="font-semibold text-light-on-surface dark:text-dark-on-surface">Test year ${row.test_year} (n = ${row.later_crashes})</span>
              <span class="text-light-on-surface-variant dark:text-dark-on-surface-variant">Captured: ${(Number(row.captured_share) * 100).toFixed(1)}% vs random ${(Number(row.random_expected_share) * 100).toFixed(1)}%</span>
              <span class="text-on-status-low-soft dark:text-dark-secondary font-semibold">Lift: ${Number(row.lift_over_random).toFixed(2)}×</span>
            </div>
          `).join('')}
        </div>`;
    } else {
      stabEl.innerHTML = '<p class="text-light-on-surface-variant">No multi-year stability rows available.</p>';
    }

    // Tab 3: All 1-km bins searchable & sortable table + CSV export
    const allBins = (d.bins || []).slice();
    let tableSort = 'crashes';
    let tableQuery = '';
    container.querySelector('#exp-tab-bins').innerHTML = `
      <div class="flex flex-wrap items-center justify-between gap-gutter-sm">
        <div class="flex flex-wrap items-center gap-gutter-sm">
          <input id="bins-search" type="search" placeholder="Filter by km (e.g. 179)..." class="rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-mono text-mono-sm py-1 px-gutter-md">
          <select id="bins-sort" aria-label="Sort 1-km bins" class="rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-mono text-mono-sm py-1 px-gutter-md">
            <option value="crashes">Sort: Crashes (desc)</option>
            <option value="severe_rate">Sort: Severe % (desc)</option>
            <option value="low95">Sort: Wilson low95 (desc)</option>
            <option value="km">Sort: Milestone km (asc)</option>
          </select>
          <span id="bins-count-label" class="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"></span>
        </div>
        <button id="export-bins-csv" type="button" class="px-gutter-md py-gutter-xs rounded-full bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-sm">Download all ${allBins.length} bins (CSV)</button>
      </div>
      <div class="overflow-x-auto max-h-96 overflow-y-auto rounded-md border border-light-outline-variant dark:border-dark-outline-variant">
        <table class="w-full text-left border-collapse font-mono text-mono-sm tabular-nums">
          <thead class="sticky top-0">
            <tr class="bg-light-surface-container-low dark:bg-dark-surface-container border-b border-light-outline-variant dark:border-dark-outline-variant">
              <th class="p-2">Stretch</th><th class="p-2">Crashes</th><th class="p-2">Severe</th><th class="p-2">Severe %</th><th class="p-2">Wilson low95</th><th class="p-2">Unadj. flag</th>
            </tr>
          </thead>
          <tbody id="bins-tbody"></tbody>
        </table>
      </div>
    `;
    function renderBinsTable() {
      const q = tableQuery.trim().toLowerCase();
      let rows = allBins.filter((b) => !q || String(b.km).includes(q) || `km ${b.km}–${b.km + 1}`.includes(q));
      if (tableSort === 'severe_rate') rows.sort((a, b) => b.severe_rate - a.severe_rate || b.crashes - a.crashes);
      else if (tableSort === 'low95') rows.sort((a, b) => b.severe_rate_low95 - a.severe_rate_low95 || b.crashes - a.crashes);
      else if (tableSort === 'km') rows.sort((a, b) => a.km - b.km);
      else rows.sort((a, b) => b.crashes - a.crashes || b.severe_rate - a.severe_rate);
      const lbl = container.querySelector('#bins-count-label');
      if (lbl) lbl.textContent = `Showing ${rows.length} of ${allBins.length} bins (n ≥ 5)`;
      const tb = container.querySelector('#bins-tbody');
      if (tb) {
        tb.innerHTML = rows.map((b) => `
          <tr class="border-b border-light-outline-variant/60 dark:border-dark-outline-variant/60">
            <td class="p-2">km ${b.km}–${b.km + 1}</td>
            <td class="p-2">${b.crashes}</td>
            <td class="p-2">${b.severe}</td>
            <td class="p-2">${(b.severe_rate * 100).toFixed(1)}%</td>
            <td class="p-2">${(b.severe_rate_low95 * 100).toFixed(1)}%</td>
            <td class="p-2">${b.above_corridor_severe_rate ? 'Possible' : 'No'}</td>
          </tr>
        `).join('');
      }
    }
    container.querySelector('#bins-search')?.addEventListener('input', (e) => { tableQuery = e.target.value; renderBinsTable(); });
    container.querySelector('#bins-sort')?.addEventListener('change', (e) => { tableSort = e.target.value; renderBinsTable(); });
    renderBinsTable();
    const expBtn = container.querySelector('#export-bins-csv');
    if (expBtn) {
      expBtn.addEventListener('click', () => {
        const sortedForCsv = allBins.slice().sort((a, b) => b.crashes - a.crashes);
        const csv = ['start_km,end_km,crashes,severe,severe_rate,severe_rate_low95,above_corridor_severe_rate']
          .concat(sortedForCsv.map((b) => `${b.start_km},${b.end_km},${b.crashes},${b.severe},${b.severe_rate.toFixed(4)},${b.severe_rate_low95.toFixed(4)},${b.above_corridor_severe_rate}`))
          .join('\n');
        downloadTextFile(`citypulse_hotspots_bins_${currentHw}.csv`, csv);
        showToast('1-km hotspot bins CSV downloaded');
      });
    }

    // Tab 4: 1-D DBSCAN segments comparison
    const segs = d.segments || [];
    container.querySelector('#exp-tab-dbscan').innerHTML = `
      <p class="text-light-on-surface-variant dark:text-dark-on-surface-variant">Fixed-radius 1-D DBSCAN (eps = 0.5 km, min_samples = 5) chains dense highway corridors into multi-km segments (${segs.length} segments on ${escapeHtml(d.section)}), which is why fixed 1-km bins are preferred.</p>
      <div class="overflow-x-auto rounded-md border border-light-outline-variant dark:border-dark-outline-variant">
        <table class="w-full text-left border-collapse tabular-nums">
          <thead>
            <tr class="bg-light-surface-container-low dark:bg-dark-surface-container border-b border-light-outline-variant dark:border-dark-outline-variant">
              <th class="p-2">Segment (km)</th><th class="p-2">Length (km)</th><th class="p-2">Crashes</th><th class="p-2">Severe %</th><th class="p-2">Wilson low95</th>
            </tr>
          </thead>
          <tbody>
            ${segs.slice(0, 8).map((s) => `
              <tr class="border-b border-light-outline-variant/60 dark:border-dark-outline-variant/60">
                <td class="p-2">${s.start_km.toFixed(2)} – ${s.end_km.toFixed(2)}</td>
                <td class="p-2">${s.length_km.toFixed(2)} km</td>
                <td class="p-2">${s.crashes}</td>
                <td class="p-2">${(s.severe_rate * 100).toFixed(1)}%</td>
                <td class="p-2">${(s.severe_rate_low95 * 100).toFixed(1)}%</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  async function loadHighway() {
    if (isStale()) return;
    const reqId = ++hwReqSeq;
    replaceQueryParams({ highway: currentHw, km: selectedKm });
    try {
      const data = await apiGet(`/api/v1/hotspots/${encodeURIComponent(currentHw)}`, { signal });
      if (isStale() || reqId !== hwReqSeq) return;
      hsData = data;
    } catch (err) {
      if (err?.name === 'AbortError' || isStale() || reqId !== hwReqSeq) return;
      container.querySelector('#stretches-body').innerHTML = renderUnavailableCard(
        'Highway stretches unavailable',
        err.message || 'Run `python -m citypulse.train_crash` to generate hotspot artifacts.'
      );
      return;
    }
    const cs = hsData.corridor_summary || {};
    container.querySelector('#sum-crashes').textContent = cs.crashes != null ? Number(cs.crashes).toLocaleString() : '—';
    container.querySelector('#sum-severe').textContent = cs.severe_rate != null ? `${(Number(cs.severe_rate) * 100).toFixed(1)}%` : '—';
    const spanTxt = cs.min_km != null && cs.max_km != null ? `km ${Math.floor(cs.min_km)}–${Math.ceil(cs.max_km)} · ` : '';
    container.querySelector('#sum-years').textContent = `${hsData.section} (${spanTxt}${cs.active_1km_bins ?? hsData.bins.length} active 1-km bins · 2013–2018)`;

    renderStripChart(hsData);
    renderStretchCards(hsData);
    renderExpertAudit(hsData);
  }

  container.querySelectorAll('.hw-toggle').forEach((btn) => {
    btn.addEventListener('click', () => {
      currentHw = btn.getAttribute('data-hw');
      selectedKm = null;
      container.querySelectorAll('.hw-toggle').forEach((b) => {
        const act = b.getAttribute('data-hw') === currentHw;
        b.className = 'hw-toggle px-gutter-md py-gutter-sm rounded-full font-label text-label-sm transition-colors duration-micro ease-micro ' +
          (act ? 'bg-light-primary text-light-on-primary dark:bg-dark-primary dark:text-dark-on-primary' : 'text-light-on-surface-variant dark:text-dark-on-surface-variant');
      });
      loadHighway();
    });
  });

  container.querySelectorAll('.sort-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      currentSort = btn.getAttribute('data-sort');
      container.querySelectorAll('.sort-btn').forEach((b) => {
        const act = b.getAttribute('data-sort') === currentSort;
        b.className = 'sort-btn px-gutter-md py-gutter-xs rounded-full font-label text-label-sm ' +
          (act ? 'bg-light-primary text-light-on-primary dark:bg-dark-primary dark:text-dark-on-primary' : 'text-light-on-surface-variant dark:text-dark-on-surface-variant');
      });
      if (hsData) renderStretchCards(hsData);
    });
  });

  container.querySelectorAll('.exp-tab').forEach((tab) => {
    tab.addEventListener('click', () => {
      currentExpTab = tab.getAttribute('data-exptab');
      container.querySelectorAll('.exp-tab').forEach((t) => {
        const act = t.getAttribute('data-exptab') === currentExpTab;
        t.setAttribute('aria-selected', act ? 'true' : 'false');
        t.className = 'exp-tab px-gutter-md py-gutter-xs rounded-full font-mono text-mono-sm ' +
          (act ? 'bg-light-primary text-light-on-primary dark:bg-dark-primary dark:text-dark-on-primary' : 'text-light-on-surface-variant dark:text-dark-on-surface-variant');
      });
      container.querySelectorAll('.exp-panel').forEach((p) => p.classList.add('hidden'));
      container.querySelector(`#exp-tab-${currentExpTab}`)?.classList.remove('hidden');
    });
  });

  await loadHighway();
}
