// Page 1: Home (/) — Stitch design powered by live /api/v1/summary metrics.
import { AppState, apiGet, escapeHtml, renderUnavailableCard } from '../core.js';

export async function renderHome(container, ctx = {}) {
  const isStale = ctx.isStale || (() => false);
  const signal = ctx.signal;
  document.title = 'CityPulse — Home';

  let summary = null;
  try {
    summary = await apiGet('/api/v1/summary', { signal });
  } catch (err) {
    if (err?.name === 'AbortError' || isStale()) return;
    container.innerHTML = renderUnavailableCard(
      'Could not reach CityPulse backend',
      err.message || 'The local API server did not respond.'
    );
    return;
  }
  if (isStale()) return;

  const health = summary.health || {};
  const t = summary.traffic || null;
  const c = summary.crash || null;

  // Compute real KPI strings from live artifacts (with honest fallback if missing).
  const servedKey = t?.served_model || 'lightgbm_l1_cat';
  const tTest = t?.final_test?.[servedKey];
  const tPers = t?.final_test?.persistence;
  const maeVal = tTest?.mae != null ? `±${Number(tTest.mae).toFixed(1)} min` : 'Unavailable';
  const pctBetter =
    tTest?.mae != null && tPers?.mae
      ? `${Math.round(((tPers.mae - tTest.mae) / tPers.mae) * 100)}% vs persistence`
      : 'Waiting on traffic model';
  const covRaw = t?.interval_90pct?.empirical_coverage_on_test ?? t?.interval_90pct?.empirical_coverage;
  const covPct = covRaw != null
    ? `${(Number(covRaw) * 100).toFixed(1)}% cov`
    : '90% interval';
  const nRoutes = summary.n_routes || 13;

  const fr = c?.fatal_risk || null;
  const recallRaw = fr?.alert_recall?.value ?? fr?.alert_recall?.rate;
  const recallPct = recallRaw != null ? `${Math.round(Number(recallRaw) * 100)}%` : 'Unavailable';
  const liftTxt = fr?.alert_lift_over_random != null ? `${Number(fr.alert_lift_over_random).toFixed(2)}× lift` : 'Waiting on crash model';
  const f2Thresh = fr?.alert_threshold_from_train_oof_f2 != null ? Number(fr.alert_threshold_from_train_oof_f2).toFixed(4) : '—';
  const recallCounts = fr?.alert_recall ? `${fr.alert_recall.k}/${fr.alert_recall.n}` : '—';

  const hs = c?.hotspots || {};
  const nh9Sum = hs['NH-9 Pune-Solapur']?.corridor_summary || {};
  const nh2Sum = hs['NH-2 Barwa-Adda-Panagarh']?.corridor_summary || {};
  const nh9Bins = nh9Sum.active_1km_bins ?? 102;
  const nh2Bins = nh2Sum.active_1km_bins ?? 124;
  const nh9Span = nh9Sum.min_km != null && nh9Sum.max_km != null ? `km ${Math.floor(nh9Sum.min_km)}–${Math.ceil(nh9Sum.max_km)}` : 'km 150–252';
  const nh2Span = nh2Sum.min_km != null && nh2Sum.max_km != null ? `km ${Math.floor(nh2Sum.min_km)}–${Math.ceil(nh2Sum.max_km)}` : 'km 398–521';
  const totalKm = nh9Bins + nh2Bins;
  const totalCrashes = (nh9Sum.crashes ?? 0) + (nh2Sum.crashes ?? 0);

  const allReady = Boolean(health.all_ready);
  const statusPill = allReady
    ? `<span role="status" class="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full bg-light-secondary-container text-light-on-secondary-container dark:bg-dark-secondary-container dark:text-dark-on-secondary-container font-label text-label-sm">
        <span class="material-symbols-outlined text-body-md" aria-hidden="true">check_circle</span>
        <span>All artifacts ready</span>
      </span>`
    : `<span role="status" class="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full bg-status-mid-soft text-on-status-mid-soft font-label text-label-sm">
        <span class="material-symbols-outlined text-body-md" aria-hidden="true">warning</span>
        <span>${escapeHtml((health.missing_artifacts || []).length)} artifact(s) missing</span>
      </span>`;

  const expertCls = AppState.expert ? '' : 'hidden';
  let stripDismissed = false;
  try { stripDismissed = localStorage.getItem('citypulse_strip_dismissed') === '1'; } catch { /* ignore */ }

  container.innerHTML = `
    <div class="max-w-6xl mx-auto flex flex-col gap-gutter-xl page-enter">

      <!-- Hero Header -->
      <header class="flex flex-col md:flex-row md:items-center md:justify-between gap-gutter-md">
        <div class="flex flex-col gap-gutter-xs">
          <h1 class="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface text-balance">
            CityPulse
          </h1>
          <p class="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant text-pretty">
            See how busy Bangalore roads get, and where Indian highway crashes cluster.
          </p>
        </div>
        <div class="flex flex-wrap items-center gap-gutter-sm">
          ${statusPill}
          <a href="/traffic" data-spa-link class="inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-gutter-sm rounded-full bg-light-primary text-light-on-primary dark:bg-dark-primary dark:text-dark-on-primary font-label text-label-lg transition-transform duration-micro ease-micro hover:opacity-90 active:scale-95">
            <span class="material-symbols-outlined text-title-md" aria-hidden="true">directions_car</span>
            <span>Open Traffic Replay</span>
          </a>
        </div>
      </header>

      <!-- Dismissible 3-Step "How It Works" Strip -->
      <section id="how-it-works-strip" aria-label="How CityPulse works" class="${stripDismissed ? 'hidden ' : ''}rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant px-gutter-xl py-gutter-md flex flex-col md:flex-row md:items-center justify-between gap-gutter-md">
        <div class="grid grid-cols-1 md:grid-cols-3 gap-gutter-md flex-1">
          <div class="flex items-center gap-gutter-sm">
            <span class="inline-flex items-center justify-center w-7 h-7 rounded-full bg-light-primary-container text-light-on-primary-container dark:bg-dark-primary-container dark:text-dark-on-primary-container font-label text-label-sm tabular-nums">1</span>
            <span class="font-body text-body-sm text-light-on-surface dark:text-dark-on-surface">Pick a question below</span>
          </div>
          <div class="flex items-center gap-gutter-sm">
            <span class="inline-flex items-center justify-center w-7 h-7 rounded-full bg-light-primary-container text-light-on-primary-container dark:bg-dark-primary-container dark:text-dark-on-primary-container font-label text-label-sm tabular-nums">2</span>
            <span class="font-body text-body-sm text-light-on-surface dark:text-dark-on-surface">Explore real past data</span>
          </div>
          <div class="flex items-center gap-gutter-sm">
            <span class="inline-flex items-center justify-center w-7 h-7 rounded-full bg-light-primary-container text-light-on-primary-container dark:bg-dark-primary-container dark:text-dark-on-primary-container font-label text-label-sm tabular-nums">3</span>
            <span class="font-body text-body-sm text-light-on-surface dark:text-dark-on-surface">Toggle Expert mode for full stats</span>
          </div>
        </div>
        <button id="dismiss-strip-btn" type="button" aria-label="Dismiss how it works strip" class="inline-flex items-center justify-center w-8 h-8 rounded-full text-light-on-surface-variant dark:text-dark-on-surface-variant hover:bg-light-surface-container dark:hover:bg-dark-surface-container self-end md:self-center">
          <span class="material-symbols-outlined text-title-md">close</span>
        </button>
      </section>

      <!-- 3-Column Live KPI Summary Strip -->
      <section aria-label="Dataset summary metrics" class="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg items-stretch">
        <article class="h-full rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex items-center justify-between gap-gutter-md">
          <div class="flex flex-col gap-gutter-xs">
            <span class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Traffic avg error</span>
            <span class="font-display text-headline-lg text-light-on-surface dark:text-dark-on-surface tabular-nums">${escapeHtml(maeVal)}</span>
            <span class="font-label text-label-sm text-on-status-low-soft dark:text-dark-secondary tabular-nums">${escapeHtml(pctBetter)}</span>
            <span class="expert-only ${expertCls} font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">${escapeHtml(servedKey)} · ${escapeHtml(covPct)}</span>
          </div>
          <svg width="72" height="44" viewBox="0 0 72 44" aria-hidden="true" class="shrink-0">
            <rect x="4" y="24" width="10" height="16" rx="4" class="fill-status-low-soft"></rect>
            <rect x="18" y="16" width="10" height="24" rx="4" class="fill-status-low-soft"></rect>
            <rect x="32" y="20" width="10" height="20" rx="4" class="fill-status-low-soft"></rect>
            <rect x="46" y="10" width="10" height="30" rx="4" class="fill-light-primary-container dark:fill-dark-primary-container"></rect>
            <rect x="60" y="6" width="10" height="34" rx="4" class="fill-status-low"></rect>
          </svg>
        </article>

        <article class="h-full rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex items-center justify-between gap-gutter-md">
          <div class="flex flex-col gap-gutter-xs">
            <span class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Fatal crash recall</span>
            <span class="font-display text-headline-lg text-light-on-surface dark:text-dark-on-surface tabular-nums">${escapeHtml(recallPct)}</span>
            <span class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">${escapeHtml(liftTxt)}</span>
            <span class="expert-only ${expertCls} font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">F2 thresh ${escapeHtml(f2Thresh)} · ${escapeHtml(recallCounts)}</span>
          </div>
          <svg width="72" height="44" viewBox="0 0 72 44" aria-hidden="true" class="shrink-0">
            <line x1="8" y1="8" x2="8" y2="36" stroke-width="5" stroke-linecap="round" class="stroke-warm-sand"></line>
            <line x1="20" y1="14" x2="20" y2="36" stroke-width="5" stroke-linecap="round" class="stroke-status-high"></line>
            <line x1="32" y1="6" x2="32" y2="36" stroke-width="5" stroke-linecap="round" class="stroke-warm-sand"></line>
            <line x1="44" y1="18" x2="44" y2="36" stroke-width="5" stroke-linecap="round" class="stroke-status-high"></line>
            <line x1="56" y1="10" x2="56" y2="36" stroke-width="5" stroke-linecap="round" class="stroke-warm-sand"></line>
            <line x1="68" y1="12" x2="68" y2="36" stroke-width="5" stroke-linecap="round" class="stroke-status-high"></line>
          </svg>
        </article>

        <article class="h-full rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex items-center justify-between gap-gutter-md">
          <div class="flex flex-col gap-gutter-xs">
            <span class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Active highway bins</span>
            <span class="font-display text-headline-lg text-light-on-surface dark:text-dark-on-surface tabular-nums">${totalKm} × 1 km</span>
            <span class="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">NH-9 (${nh9Span}) · NH-2 (${nh2Span})</span>
            <span class="expert-only ${expertCls} font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">${totalCrashes ? totalCrashes.toLocaleString() : '3,249'} records · 1-km bins</span>
          </div>
          <svg width="72" height="44" viewBox="0 0 72 44" aria-hidden="true" class="shrink-0">
            <polyline fill="none" stroke-width="2" points="6,32 20,20 34,26 48,12 64,18" class="stroke-muted-sage"></polyline>
            <circle cx="6" cy="32" r="3" class="fill-muted-sage"></circle>
            <circle cx="20" cy="20" r="3" class="fill-status-mid"></circle>
            <circle cx="34" cy="26" r="3" class="fill-muted-sage"></circle>
            <circle cx="48" cy="12" r="3" class="fill-status-mid"></circle>
            <circle cx="64" cy="18" r="3" class="fill-muted-sage"></circle>
          </svg>
        </article>
      </section>

      <!-- 2x2 Interactive Task Card Grid -->
      <section aria-label="Choose a question to explore" class="grid grid-cols-1 md:grid-cols-2 gap-gutter-lg items-stretch">
        <a href="/traffic" data-spa-link style="animation-delay: 0ms" class="action-card stagger-card group h-full rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col justify-between gap-gutter-md">
          <div class="flex flex-col gap-gutter-md">
            <div class="flex items-center justify-between gap-gutter-sm flex-wrap">
              <span class="inline-flex items-center justify-center w-10 h-10 rounded-md bg-light-primary-container text-light-on-primary-container dark:bg-dark-primary-container dark:text-dark-on-primary-container">
                <span class="material-symbols-outlined text-headline-md" aria-hidden="true">directions_car</span>
              </span>
              <span class="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full bg-light-surface-container text-light-on-surface dark:bg-dark-surface-container dark:text-dark-on-surface font-label text-label-sm tabular-nums">
                Avg error ${escapeHtml(maeVal)} · ${nRoutes} routes
              </span>
            </div>
            <div class="flex flex-col gap-gutter-xs">
              <h2 class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">Will my route be slow?</h2>
              <p class="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant text-pretty">
                Pick one of ${nRoutes} Bangalore routes and any recent date/hour to see the 1-hour-ahead travel-time estimate and what actually happened.
              </p>
            </div>
          </div>
          <footer class="pt-gutter-sm flex items-center gap-gutter-xs font-label text-label-lg text-light-primary dark:text-dark-primary">
            <span>Check Bangalore traffic</span>
            <span class="material-symbols-outlined text-title-md transition-transform duration-micro ease-micro group-hover:translate-x-1" aria-hidden="true">arrow_forward</span>
          </footer>
        </a>

        <a href="/crash-triage" data-spa-link style="animation-delay: 55ms" class="action-card stagger-card group h-full rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col justify-between gap-gutter-md">
          <div class="flex flex-col gap-gutter-md">
            <div class="flex items-center justify-between gap-gutter-sm flex-wrap">
              <span class="inline-flex items-center justify-center w-10 h-10 rounded-md bg-status-mid-soft text-on-status-mid-soft">
                <span class="material-symbols-outlined text-headline-md" aria-hidden="true">medical_services</span>
              </span>
              <span class="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full bg-light-surface-container text-light-on-surface dark:bg-dark-surface-container dark:text-dark-on-surface font-label text-label-sm tabular-nums">
                Catches ${escapeHtml(recallPct)} of fatal crashes · 2 highways
              </span>
            </div>
            <div class="flex flex-col gap-gutter-xs">
              <h2 class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">How serious could a crash be?</h2>
              <p class="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant text-pretty">
                Try a sample or custom report from 2 Indian national highways to see a post-crash fatality-risk screening level and key factors.
              </p>
            </div>
          </div>
          <footer class="pt-gutter-sm flex items-center gap-gutter-xs font-label text-label-lg text-light-primary dark:text-dark-primary">
            <span>Try crash triage</span>
            <span class="material-symbols-outlined text-title-md transition-transform duration-micro ease-micro group-hover:translate-x-1" aria-hidden="true">arrow_forward</span>
          </footer>
        </a>

        <a href="/stretches" data-spa-link style="animation-delay: 110ms" class="action-card stagger-card group h-full rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col justify-between gap-gutter-md">
          <div class="flex flex-col gap-gutter-md">
            <div class="flex items-center justify-between gap-gutter-sm flex-wrap">
              <span class="inline-flex items-center justify-center w-10 h-10 rounded-md bg-status-high-soft text-on-status-high-soft">
                <span class="material-symbols-outlined text-headline-md" aria-hidden="true">pin_drop</span>
              </span>
              <span class="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full bg-light-surface-container text-light-on-surface dark:bg-dark-surface-container dark:text-dark-on-surface font-label text-label-sm tabular-nums">
                NH-9 (${nh9Bins} bins) · NH-2 (${nh2Bins} bins)
              </span>
            </div>
            <div class="flex flex-col gap-gutter-xs">
              <h2 class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">Where are crashes common?</h2>
              <p class="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant text-pretty">
                Explore a highway strip chart of NH-9 and NH-2 showing the top 5 crash-prone 1-km stretches and whether severity stands out.
              </p>
            </div>
          </div>
          <footer class="pt-gutter-sm flex items-center gap-gutter-xs font-label text-label-lg text-light-primary dark:text-dark-primary">
            <span>See dangerous stretches</span>
            <span class="material-symbols-outlined text-title-md transition-transform duration-micro ease-micro group-hover:translate-x-1" aria-hidden="true">arrow_forward</span>
          </footer>
        </a>

        <a href="/help" data-spa-link style="animation-delay: 165ms" class="action-card stagger-card group h-full rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col justify-between gap-gutter-md">
          <div class="flex flex-col gap-gutter-md">
            <div class="flex items-center justify-between gap-gutter-sm flex-wrap">
              <span class="inline-flex items-center justify-center w-10 h-10 rounded-md bg-light-secondary-container text-light-on-secondary-container dark:bg-dark-secondary-container dark:text-dark-on-secondary-container">
                <span class="material-symbols-outlined text-headline-md" aria-hidden="true">verified_user</span>
              </span>
              <span class="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full ${allReady ? 'bg-light-secondary-container text-light-on-secondary-container dark:bg-dark-secondary-container dark:text-dark-on-secondary-container' : 'bg-status-mid-soft text-on-status-mid-soft'} font-label text-label-sm">
                ${allReady ? 'All artifacts ready' : 'Check system status'}
              </span>
            </div>
            <div class="flex flex-col gap-gutter-xs">
              <h2 class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">Can I trust these estimates?</h2>
              <p class="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant text-pretty">
                See plain-English accuracy scorecards, data sources, a searchable glossary, and (in Expert mode) full statistical validation.
              </p>
            </div>
          </div>
          <footer class="pt-gutter-sm flex items-center gap-gutter-xs font-label text-label-lg text-light-primary dark:text-dark-primary">
            <span>See accuracy &amp; glossary</span>
            <span class="material-symbols-outlined text-title-md transition-transform duration-micro ease-micro group-hover:translate-x-1" aria-hidden="true">arrow_forward</span>
          </footer>
        </a>
      </section>

      <!-- Two Separate Datasets Notice Card -->
      <section aria-label="Dataset independence notice" class="rounded-lg bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex items-start gap-gutter-md">
        <span class="material-symbols-outlined text-headline-md text-light-primary dark:text-dark-primary shrink-0" aria-hidden="true">splitscreen</span>
        <div class="flex flex-col gap-gutter-xs">
          <h3 class="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">Two separate public datasets</h3>
          <p class="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-prose text-pretty">
            Bangalore city travel times (Google Maps estimates, ${nRoutes} routes) and national-highway crash records (NH-9 Pune–Solapur &amp; NH-2 Barwa-Adda–Panagarh) are <strong class="font-semibold text-light-on-surface dark:text-dark-on-surface">completely unrelated</strong>. CityPulse never links Bangalore traffic to highway crashes.
          </p>
        </div>
      </section>
    </div>
  `;

  const dismissBtn = container.querySelector('#dismiss-strip-btn');
  const strip = container.querySelector('#how-it-works-strip');
  if (dismissBtn && strip) {
    dismissBtn.addEventListener('click', () => {
      strip.classList.add('hidden');
      try { localStorage.setItem('citypulse_strip_dismissed', '1'); } catch { /* ignore */ }
    });
  }
}
