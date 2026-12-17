// Main SPA bootstrapper for CityPulse (Stitch visual shell + live backend API).
import {
  AppState,
  getQueryParams,
  hideToast,
  navigate,
  registerRouter,
  renderSkeletonPage,
  setExpertMode,
  setTheme,
} from './core.js';
import { renderHome } from './pages/home.js';
import { renderTraffic } from './pages/traffic.js';
import { renderCrashTriage } from './pages/crash.js';
import { renderStretches } from './pages/stretches.js';
import { renderHelp } from './pages/help.js';

const ROUTES = {
  '/': renderHome,
  '/traffic': renderTraffic,
  '/crash-triage': renderCrashTriage,
  '/stretches': renderStretches,
  '/help': renderHelp,
};

function updateActiveNav(pathname) {
  document.querySelectorAll('.nav-link').forEach((link) => {
    const target = link.getAttribute('data-nav');
    const active = target === pathname;
    const icon = link.querySelector('.nav-icon');
    link.classList.toggle('bg-light-primary', active);
    link.classList.toggle('text-light-on-primary', active);
    link.classList.toggle('dark:bg-dark-primary', active);
    link.classList.toggle('dark:text-dark-on-primary', active);
    link.classList.toggle('text-light-on-surface-variant', !active);
    link.classList.toggle('dark:text-dark-on-surface-variant', !active);
    link.classList.toggle('hover:bg-light-surface-container', !active);
    link.classList.toggle('dark:hover:bg-dark-surface-container', !active);
    if (icon) icon.classList.toggle('icon-filled', active);
    if (active) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
}

function closeMobileDrawer() {
  const sidebar = document.getElementById('app-sidebar');
  const backdrop = document.getElementById('mobile-backdrop');
  const menuBtn = document.getElementById('mobile-menu-btn');
  if (!sidebar) return;
  if (sidebar.classList.contains('fixed')) {
    sidebar.classList.add('hidden');
    sidebar.classList.remove('flex', 'fixed', 'inset-y-0', 'left-0');
    backdrop?.classList.add('hidden');
    menuBtn?.setAttribute('aria-expanded', 'false');
  }
}

let renderSeq = 0;
let activeRenderController = null;

export async function dispatchRoute() {
  const seq = ++renderSeq;
  if (activeRenderController) {
    activeRenderController.abort();
  }
  const controller = new AbortController();
  activeRenderController = controller;
  const ctx = {
    signal: controller.signal,
    isStale: () => seq !== renderSeq || controller.signal.aborted,
  };

  const pathname = ROUTES[window.location.pathname] ? window.location.pathname : '/';
  const params = getQueryParams();
  if (params.get('mode') === 'expert' && !AppState.expert) {
    setExpertMode(true, false);
  } else if (params.get('mode') === 'simple' && AppState.expert) {
    setExpertMode(false, false);
  }

  closeMobileDrawer();
  updateActiveNav(pathname);

  const view = document.getElementById('app-view');
  if (!view) return;
  view.innerHTML = renderSkeletonPage();
  window.scrollTo({ top: 0, behavior: 'auto' });

  const renderFn = ROUTES[pathname] || renderHome;
  try {
    await renderFn(view, ctx);
  } catch (err) {
    if (err?.name === 'AbortError' || ctx.isStale()) return;
    throw err;
  }
  if (ctx.isStale()) return;
  view.querySelectorAll('.expert-only').forEach((el) => el.classList.toggle('hidden', !AppState.expert));
}

function initShell() {
  // Restore persisted theme & expert mode
  try {
    if (localStorage.getItem('citypulse_theme') === 'dark') setTheme('dark');
    else setTheme('light');
    if (localStorage.getItem('citypulse_expert') === '1') setExpertMode(true, false);
  } catch {
    setTheme('light');
  }

  document.getElementById('theme-light-btn')?.addEventListener('click', () => setTheme('light'));
  document.getElementById('theme-dark-btn')?.addEventListener('click', () => setTheme('dark'));
  document.getElementById('expert-mode-toggle')?.addEventListener('click', () => {
    setExpertMode(!AppState.expert, true);
  });
  document.getElementById('toast-close')?.addEventListener('click', hideToast);

  // Desktop sidebar collapse
  const sidebar = document.getElementById('app-sidebar');
  const collapseBtn = document.getElementById('sidebar-collapse-btn');
  const collapseIcon = document.getElementById('sidebar-collapse-icon');

  function applySidebarCollapsed(collapsed) {
    AppState.sidebarCollapsed = Boolean(collapsed);
    sidebar.setAttribute('data-collapsed', AppState.sidebarCollapsed ? 'true' : 'false');
    sidebar.classList.toggle('w-64', !AppState.sidebarCollapsed);
    sidebar.classList.toggle('w-20', AppState.sidebarCollapsed);
    if (collapseIcon) collapseIcon.textContent = AppState.sidebarCollapsed ? 'chevron_right' : 'chevron_left';
    const label = AppState.sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar';
    collapseBtn?.setAttribute('aria-label', label);
    collapseBtn?.setAttribute('title', label);
    try {
      localStorage.setItem('citypulse_sidebar_collapsed', AppState.sidebarCollapsed ? '1' : '0');
    } catch {
      // ignore
    }
  }

  try {
    if (localStorage.getItem('citypulse_sidebar_collapsed') === '1') {
      applySidebarCollapsed(true);
    }
  } catch {
    // ignore
  }

  collapseBtn?.addEventListener('click', () => {
    applySidebarCollapsed(!AppState.sidebarCollapsed);
  });

  // Mobile drawer toggle
  const mobileMenuBtn = document.getElementById('mobile-menu-btn');
  const backdrop = document.getElementById('mobile-backdrop');
  mobileMenuBtn?.addEventListener('click', () => {
    const isOpen = sidebar.classList.contains('fixed');
    if (isOpen) {
      closeMobileDrawer();
    } else {
      sidebar.setAttribute('data-collapsed', 'false');
      sidebar.classList.add('w-64');
      sidebar.classList.remove('w-20', 'hidden');
      sidebar.classList.add('flex', 'fixed', 'inset-y-0', 'left-0');
      backdrop?.classList.remove('hidden');
      mobileMenuBtn.setAttribute('aria-expanded', 'true');
    }
  });
  backdrop?.addEventListener('click', closeMobileDrawer);
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeMobileDrawer();
  });

  // Global SPA link & retry delegation
  document.addEventListener('click', (e) => {
    const retryBtn = e.target.closest('[data-retry-page]');
    if (retryBtn) {
      AppState.cache.clear();
      dispatchRoute();
      return;
    }
    const link = e.target.closest('a[data-spa-link]');
    if (!link) return;
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || link.target === '_blank') return;
    e.preventDefault();
    navigate(link.getAttribute('href'));
  });

  window.addEventListener('popstate', () => dispatchRoute());
  registerRouter(dispatchRoute);
  dispatchRoute();
}

initShell();
