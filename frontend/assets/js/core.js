// Shared state, SPA router, API client, animations & utility helpers for CityPulse.

export const AppState = {
  expert: false,
  theme: 'light',
  sidebarCollapsed: false,
  stripDismissed: false,
  cache: new Map(),
};

const expertListeners = new Set();

export function onExpertChange(fn) {
  expertListeners.add(fn);
  return () => expertListeners.delete(fn);
}

export function setExpertMode(enabled, announce = false) {
  AppState.expert = Boolean(enabled);
  const toggle = document.getElementById('expert-mode-toggle');
  const thumb = document.getElementById('expert-toggle-thumb');
  if (toggle && thumb) {
    toggle.setAttribute('aria-checked', AppState.expert ? 'true' : 'false');
    toggle.classList.toggle('bg-light-primary', AppState.expert);
    toggle.classList.toggle('dark:bg-dark-primary', AppState.expert);
    toggle.classList.toggle('bg-light-outline-variant', !AppState.expert);
    toggle.classList.toggle('dark:bg-dark-outline-variant', !AppState.expert);
    thumb.classList.toggle('translate-x-5', AppState.expert);
    thumb.classList.toggle('translate-x-0', !AppState.expert);
  }
  document.querySelectorAll('.expert-only').forEach((el) => {
    el.classList.toggle('hidden', !AppState.expert);
  });
  try {
    localStorage.setItem('citypulse_expert', AppState.expert ? '1' : '0');
  } catch {
    // ignore storage errors
  }
  expertListeners.forEach((fn) => {
    try { fn(AppState.expert); } catch { /* ignore */ }
  });
  if (announce) {
    showToast(
      AppState.expert
        ? 'Expert mode enabled — technical drawers unlocked'
        : 'Simple mode enabled'
    );
  }
}

export function setTheme(mode) {
  AppState.theme = mode === 'dark' ? 'dark' : 'light';
  document.documentElement.classList.toggle('dark', AppState.theme === 'dark');
  try {
    localStorage.setItem('citypulse_theme', AppState.theme);
  } catch {
    // ignore
  }
}

let toastTimer = null;
export function showToast(msg) {
  const toast = document.getElementById('toast');
  const toastMsg = document.getElementById('toast-msg');
  if (!toast || !toastMsg) return;
  toastMsg.textContent = msg;
  toast.classList.remove('hidden');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.add('hidden'), 3200);
}

export function hideToast() {
  const toast = document.getElementById('toast');
  if (toast) toast.classList.add('hidden');
  clearTimeout(toastTimer);
}

export function escapeHtml(str) {
  return String(str ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

export function formatBoldMarkdown(text) {
  const safe = escapeHtml(text);
  return safe.replace(/\*\*(.+?)\*\*/g, '<strong class="font-semibold text-light-on-surface dark:text-dark-on-surface">$1</strong>');
}

export async function apiGet(url, { useCache = true, signal } = {}) {
  if (useCache && AppState.cache.has(url)) {
    return AppState.cache.get(url);
  }
  const resp = await fetch(url, { headers: { Accept: 'application/json' }, signal });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const err = new Error(data.error || `Request failed (${resp.status})`);
    err.status = resp.status;
    err.payload = data;
    throw err;
  }
  if (useCache) AppState.cache.set(url, data);
  return data;
}

export async function apiPost(url, body, { signal } = {}) {
  const resp = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(body),
    signal,
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const err = new Error(data.error || `Request failed (${resp.status})`);
    err.status = resp.status;
    err.payload = data;
    throw err;
  }
  return data;
}

export function getQueryParams() {
  return new URLSearchParams(window.location.search);
}

export function replaceQueryParams(updates) {
  const params = new URLSearchParams(window.location.search);
  Object.entries(updates).forEach(([k, v]) => {
    if (v === null || v === undefined || v === '') params.delete(k);
    else params.set(k, String(v));
  });
  const qs = params.toString();
  const next = window.location.pathname + (qs ? `?${qs}` : '');
  window.history.replaceState({}, '', next);
}

let routerHandler = null;
export function registerRouter(fn) {
  routerHandler = fn;
}

export function navigate(url) {
  const target = new URL(url, window.location.origin);
  const full = target.pathname + target.search;
  if (full !== window.location.pathname + window.location.search) {
    window.history.pushState({}, '', full);
  }
  if (routerHandler) routerHandler();
}

export function prefersReducedMotion() {
  return window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

/** Smooth numeric count-up interpolation using requestAnimationFrame. */
export function animateNumber(el, fromVal, toVal, formatter, duration = 400) {
  if (!el) return;
  if (prefersReducedMotion() || !Number.isFinite(fromVal) || !Number.isFinite(toVal) || fromVal === toVal) {
    el.textContent = formatter(toVal);
    return;
  }
  const start = performance.now();
  function frame(now) {
    const t = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - t, 3);
    el.textContent = formatter(fromVal + (toVal - fromVal) * eased);
    if (t < 1) requestAnimationFrame(frame);
    else el.textContent = formatter(toVal);
  }
  requestAnimationFrame(frame);
}

export async function copyToClipboard(text, iconEl = null, successMsg = 'Copied to clipboard') {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      document.body.removeChild(ta);
    }
    showToast(successMsg);
    if (iconEl) {
      const prev = iconEl.textContent;
      iconEl.textContent = 'check';
      setTimeout(() => { iconEl.textContent = prev; }, 1500);
    }
  } catch {
    showToast('Could not copy automatically — please copy from address bar.');
  }
}

export function downloadTextFile(filename, content, mimeType = 'text/csv;charset=utf-8') {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function renderSkeletonPage(title = 'Loading...') {
  return `
    <div class="max-w-6xl mx-auto flex flex-col gap-gutter-lg">
      <div class="flex flex-col gap-gutter-sm">
        <div class="h-9 w-72 rounded-md skeleton" aria-label="${escapeHtml(title)}"></div>
        <div class="h-5 w-96 max-w-full rounded-md skeleton"></div>
      </div>
      <div class="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg">
        <div class="h-32 rounded-lg skeleton"></div>
        <div class="h-32 rounded-lg skeleton"></div>
        <div class="h-32 rounded-lg skeleton"></div>
      </div>
      <div class="h-72 rounded-lg skeleton"></div>
    </div>
  `;
}

export function renderUnavailableCard(title, message, showRetry = true) {
  return `
    <div class="max-w-3xl mx-auto rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-md">
      <div class="flex items-center gap-gutter-sm text-on-status-mid-soft dark:text-dark-tertiary">
        <span class="material-symbols-outlined text-headline-md" aria-hidden="true">warning</span>
        <h2 class="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">${escapeHtml(title)}</h2>
      </div>
      <p class="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">${escapeHtml(message)}</p>
      <div class="flex flex-wrap items-center gap-gutter-sm">
        ${showRetry ? '<button type="button" data-retry-page class="inline-flex items-center gap-gutter-xs px-gutter-lg py-gutter-sm rounded-full bg-light-primary text-light-on-primary dark:bg-dark-primary dark:text-dark-on-primary font-label text-label-sm">Retry</button>' : ''}
        <a href="/help?tab=status" data-spa-link class="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-full bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-sm text-light-on-surface dark:text-dark-on-surface">View System Status →</a>
      </div>
    </div>
  `;
}
