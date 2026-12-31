(() => {
  const root = document.getElementById('view-root');
  const breadcrumb = document.getElementById('breadcrumb-current');
  const sidebar = document.getElementById('sidebar');
  const sidebarScrim = document.getElementById('sidebar-scrim');
  const toastRegion = document.getElementById('toast-region');
  const modalBackdrop = document.getElementById('modal-backdrop');
  let modalReturnFocus = null;
  const themeToggle = document.getElementById('theme-toggle');
  const progressBar = document.getElementById('scroll-progress-bar');
  const backToTop = document.getElementById('back-to-top');
  const mainShell = document.querySelector('.main-shell');
  const skipLink = document.querySelector('.skip-link');
  const mobileBreakpoint = window.matchMedia('(max-width: 900px)');
  const loginScreen = document.getElementById('login-screen');
  const appShell = document.getElementById('app-shell');
  const loginForm = document.getElementById('login-form');
  const loginError = document.getElementById('login-error');
  const loginSubmit = document.getElementById('login-submit');

  function safeStorageGet(key, storageName = 'localStorage') {
    try { return window[storageName].getItem(key); } catch (_) { return null; }
  }
  function safeStorageSet(key, value, storageName = 'localStorage') {
    try { window[storageName].setItem(key, value); return true; } catch (_) { return false; }
  }
  function safeStorageRemove(key, storageName = 'localStorage') {
    try { window[storageName].removeItem(key); } catch (_) { /* Storage may be disabled or full. */ }
  }
  function safeStorageJSON(key, fallback, storageName = 'localStorage') {
    const raw = safeStorageGet(key, storageName);
    if (!raw) return fallback;
    try { return JSON.parse(raw); } catch (_) { return fallback; }
  }

  const state = {
    page: 'dashboard',
    report: null,
    tab: 'overview',
    historyQuery: '',
    findingQuery: '',
    findingFilter: 'All',
    checkedTests: new Set(),
    explanations: null,
    themePreference: safeStorageGet('contractsentry-theme') || 'light',
    mfaEnabled: false,
  };

  function applyTheme(preference = state.themePreference) {
    state.themePreference = ['light', 'dark', 'system'].includes(preference) ? preference : 'light';
    const resolved = state.themePreference === 'system'
      ? (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')
      : state.themePreference;
    document.documentElement.dataset.theme = resolved;
    document.documentElement.style.colorScheme = resolved;
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', resolved === 'dark' ? '#0e1d23' : '#f4f7f5');
    safeStorageSet('contractsentry-theme', state.themePreference);
    if (themeToggle) {
      const next = resolved === 'dark' ? 'light' : 'dark';
      themeToggle.setAttribute('aria-label', `Switch to ${next} theme`);
      themeToggle.setAttribute('title', `Switch to ${next} theme`);
      themeToggle.querySelector('.theme-toggle-icon').textContent = resolved === 'dark' ? '☀' : '◐';
      themeToggle.querySelector('.theme-toggle-label').textContent = resolved === 'dark' ? 'Light mode' : 'Dark mode';
    }
    document.querySelectorAll('[data-theme-choice]').forEach((button) => {
      const selected = button.dataset.themeChoice === state.themePreference;
      button.classList.toggle('selected', selected);
      button.setAttribute('aria-pressed', String(selected));
    });
  }

  function updateScrollProgress() {
    if (!progressBar) return;
    const doc = document.documentElement;
    const max = doc.scrollHeight - window.innerHeight;
    const progress = max > 0 ? Math.min(100, Math.max(0, (window.scrollY / max) * 100)) : 0;
    progressBar.style.width = `${progress}%`;
    backToTop?.classList.toggle('visible', window.scrollY > 520);
  }

  let revealObserver;
  function observeRevealElements() {
    root.querySelectorAll('.page-heading, .kpi-card, .panel, .finding-card, .gate-card').forEach((el) => {
      if (!el.classList.contains('reveal-on-scroll')) el.classList.add('reveal-on-scroll');
    });
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      root.querySelectorAll('.reveal-on-scroll').forEach((el) => el.classList.add('is-visible'));
      return;
    }
    revealObserver?.disconnect();
    if (!('IntersectionObserver' in window)) {
      root.querySelectorAll('.reveal-on-scroll').forEach((el) => el.classList.add('is-visible'));
      return;
    }
    revealObserver = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-visible');
          revealObserver.unobserve(entry.target);
        }
      });
    }, { threshold: 0.08, rootMargin: '0px 0px -36px 0px' });
    root.querySelectorAll('.reveal-on-scroll:not(.is-visible)').forEach((el) => revealObserver.observe(el));
  }

  const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[ch]));
  const fmtDate = (value) => {
    if (!value) return '—';
    const d = new Date(value);
    return Number.isNaN(d.getTime()) ? value : d.toLocaleString(undefined, { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' });
  };
  const fmtValue = (value) => {
    if (value === null || value === undefined) return 'Not present';
    if (typeof value === 'string') return value;
    return JSON.stringify(value, null, 2);
  };
  const statusClass = (status) => status === 'Breaking' ? 'breaking' : status === 'Needs Review' ? 'review' : 'safe';
  const severityClass = (severity) => String(severity || 'Low').toLowerCase();
  const gateClass = (gate) => gate === 'BLOCK' ? 'block' : gate === 'REVIEW_REQUIRED' ? 'review' : 'safe';
  const gateLabel = (gate) => gate === 'BLOCK' ? 'BLOCK RELEASE' : gate === 'REVIEW_REQUIRED' ? 'REVIEW REQUIRED' : 'NO DETECTED BREAKING CHANGES';
  const gateSymbol = (gate) => gate === 'BLOCK' ? '!' : gate === 'REVIEW_REQUIRED' ? '⌕' : '✓';
  const showToast = (message, type = '') => {
    const item = document.createElement('div');
    item.className = `toast ${type}`;
    item.textContent = message;
    toastRegion.appendChild(item);
    setTimeout(() => item.remove(), 3800);
  };

  function displayLogin(message = '') {
    if (appShell) appShell.hidden = true;
    if (loginScreen) loginScreen.hidden = false;
    if (loginError) {
      loginError.textContent = message;
      loginError.hidden = !message;
    }
    if (loginSubmit) {
      loginSubmit.disabled = false;
      loginSubmit.innerHTML = '<span>Sign in to workspace</span><b aria-hidden="true">→</b>';
    }
    document.getElementById('login-password')?.focus();
    // Session expiry can return the user to sign-in without a full page reload.
    // Refresh only the public auth status so the OTP field is shown when MFA is enabled.
    fetch('/api/auth/status', { credentials: 'same-origin' }).then((response) => response.ok ? response.json() : null).then((status) => {
      if (!status) return;
      state.mfaEnabled = Boolean(status.mfa_required);
      const mfaWrapper = document.getElementById('login-mfa-wrapper');
      if (mfaWrapper) mfaWrapper.hidden = !status.mfa_required;
      const accessNote = document.getElementById('login-mode-note');
      const modeFoot = document.getElementById('login-mode-foot');
      if (accessNote) accessNote.textContent = status.mode === 'hosted' ? 'Hosted account access · protected session' : 'This workspace accepts connections from this computer only.';
      if (modeFoot) modeFoot.textContent = status.mode === 'hosted' ? 'HOSTED ACCOUNT · PRIVATE SESSION' : 'LOCAL WORKSPACE · PRIVATE SESSION';
    }).catch(() => {});
  }

  async function displayWorkspace(username = 'Harsh18') {
    if (loginScreen) loginScreen.hidden = true;
    if (appShell) appShell.hidden = false;
    document.querySelectorAll('[data-auth-username]').forEach((node) => { node.textContent = username; });
    applyTheme();
    const savedId = safeStorageGet('contractsentry-last-report', 'sessionStorage');
    if (savedId) {
      loadReport(savedId).catch(() => {
        safeStorageRemove('contractsentry-last-report', 'sessionStorage');
        state.page = 'dashboard';
        renderPage();
      });
    } else {
      state.page = 'dashboard';
      renderPage();
    }
  }

  async function checkAuthentication() {
    try {
      const response = await fetch('/api/auth/status', { credentials: 'same-origin' });
      if (!response.ok) throw new Error('Could not verify the local sign-in session.');
      const status = await response.json();
      state.mfaEnabled = Boolean(status.mfa_required);
      if (status.authenticated) await displayWorkspace(status.username || status.login_hint || '');
      else {
        const userInput = document.getElementById('login-username');
        if (userInput && status.login_hint) userInput.value = status.login_hint;
        const mfaWrapper = document.getElementById('login-mfa-wrapper');
        if (mfaWrapper) mfaWrapper.hidden = !status.mfa_required;
        const accessNote = document.getElementById('login-mode-note');
        const modeFoot = document.getElementById('login-mode-foot');
        if (accessNote) accessNote.textContent = status.mode === 'hosted' ? 'Hosted account access · protected session' : 'This workspace accepts connections from this computer only.';
        if (modeFoot) modeFoot.textContent = status.mode === 'hosted' ? 'HOSTED ACCOUNT · PRIVATE SESSION' : 'LOCAL WORKSPACE · PRIVATE SESSION';
        displayLogin();
      }
    } catch (error) {
      displayLogin('The local service is not responding. Start ContractSentry, then refresh this page.');
    }
  }

  loginForm?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const username = document.getElementById('login-username')?.value.trim() || '';
    const passwordInput = document.getElementById('login-password');
    const password = passwordInput?.value || '';
    if (!username || !password) {
      displayLogin('Enter both your username and password.');
      return;
    }
    loginError.hidden = true;
    loginSubmit.disabled = true;
    loginSubmit.innerHTML = '<span>Verifying credentials…</span><b aria-hidden="true">· · ·</b>';
    try {
      const response = await fetch('/api/auth/login', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password, totp_code: document.getElementById('login-totp-code')?.value || null }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || 'Sign in failed. Check your credentials and try again.');
      passwordInput.value = '';
      const totpInput = document.getElementById('login-totp-code');
      if (totpInput) totpInput.value = '';
      state.mfaEnabled = Boolean(payload.mfa_enabled);
      await displayWorkspace(payload.username || username);
    } catch (error) {
      displayLogin(error.message || 'Sign in failed. Try again.');
      passwordInput?.focus();
    }
  });


  document.getElementById('recovery-reset-form')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form).entries());
    try {
      const response = await fetch('/api/auth/recovery-reset', {
        method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(values),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || 'Password recovery failed.');
      form.reset();
      state.mfaEnabled = false;
      await displayWorkspace(payload.username);
      showToast('Password reset complete. All previous sessions were revoked.', 'success');
    } catch (error) {
      const recoveryError = document.getElementById('login-error');
      recoveryError.textContent = error.message;
      recoveryError.hidden = false;
    }
  });

  document.getElementById('toggle-password')?.addEventListener('click', (event) => {
    const input = document.getElementById('login-password');
    if (!input) return;
    const reveal = input.type === 'password';
    input.type = reveal ? 'text' : 'password';
    event.currentTarget.textContent = reveal ? 'Hide' : 'Show';
    event.currentTarget.setAttribute('aria-label', reveal ? 'Hide password' : 'Show password');
  });

  document.getElementById('logout-button')?.addEventListener('click', async () => {
    try {
      await fetch('/api/auth/logout', { method: 'POST', credentials: 'same-origin' });
      safeStorageRemove('contractsentry-last-report', 'sessionStorage');
      state.report = null;
      state.page = 'dashboard';
      displayLogin('You have signed out. Sign in again to continue.');
    } catch (_) {
      showToast('Could not complete sign out. Try again.', 'error');
    }
  });

  async function api(url, options = {}) {
    const response = await fetch(url, { credentials: 'same-origin', ...options });
    if (response.status === 401) {
      displayLogin('Your sign-in session expired. Sign in again to continue.');
      throw new Error('Authentication required.');
    }
    const type = response.headers.get('content-type') || '';
    const payload = type.includes('application/json') ? await response.json() : await response.text();
    if (!response.ok) {
      const message = typeof payload === 'object' ? payload.detail || payload.message || 'Request failed.' : payload;
      throw new Error(message || `Request failed (${response.status}).`);
    }
    return payload;
  }

  function setSidebarOpen(open, options = {}) {
    const mobile = mobileBreakpoint.matches;
    const menuButton = document.getElementById('mobile-menu');
    if (!mobile) {
      sidebar.classList.remove('open');
      sidebar.inert = false;
      sidebar.removeAttribute('aria-hidden');
      if (mainShell) mainShell.inert = false;
      if (toastRegion) toastRegion.inert = false;
      if (backToTop) backToTop.inert = false;
      if (skipLink) skipLink.inert = false;
      if (sidebarScrim) sidebarScrim.hidden = true;
      if (menuButton) {
        menuButton.setAttribute('aria-expanded', 'false');
        menuButton.setAttribute('aria-label', 'Open navigation');
      }
      return;
    }

    sidebar.classList.toggle('open', Boolean(open));
    sidebar.inert = !open;
    sidebar.setAttribute('aria-hidden', String(!open));
    if (mainShell) mainShell.inert = Boolean(open);
    if (toastRegion) toastRegion.inert = Boolean(open);
    if (backToTop) backToTop.inert = Boolean(open);
    if (skipLink) skipLink.inert = Boolean(open);
    if (sidebarScrim) sidebarScrim.hidden = !open;
    if (menuButton) {
      menuButton.setAttribute('aria-expanded', String(Boolean(open)));
      menuButton.setAttribute('aria-label', open ? 'Close navigation' : 'Open navigation');
    }
    if (open) {
      requestAnimationFrame(() => sidebar.querySelector('.nav-link:not([disabled])')?.focus());
    } else {
      if (options.focusContent) root.focus();
      else if (options.restoreFocus !== false) menuButton?.focus();
    }
  }

  function syncSidebarForViewport() {
    const open = mobileBreakpoint.matches && sidebar.classList.contains('open');
    if (!mobileBreakpoint.matches) {
      setSidebarOpen(false);
      return;
    }
    sidebar.inert = !open;
    sidebar.setAttribute('aria-hidden', String(!open));
    if (mainShell) mainShell.inert = open;
    if (toastRegion) toastRegion.inert = open;
    if (backToTop) backToTop.inert = open;
    if (skipLink) skipLink.inert = open;
    if (sidebarScrim) sidebarScrim.hidden = !open;
  }

  function setPage(page) {
    const navigatingFromDrawer = mobileBreakpoint.matches && sidebar.classList.contains('open');
    setSidebarOpen(false, { restoreFocus: !navigatingFromDrawer, focusContent: navigatingFromDrawer });
    state.page = page;
    state.report = null;
    state.explanations = null;
    window.scrollTo({ top: 0, behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    renderPage();
    if (navigatingFromDrawer) requestAnimationFrame(() => root.focus());
  }

  function setNavigation(page) {
    document.querySelectorAll('.nav-link').forEach((el) => {
      const active = el.dataset.page === page;
      el.classList.toggle('active', active);
      if (active) el.setAttribute('aria-current', 'page'); else el.removeAttribute('aria-current');
    });
    const labels = { dashboard: 'Overview', compare: 'New comparison', history: 'Comparison history', settings: 'Settings', report: 'Comparison report' };
    breadcrumb.textContent = labels[page] || 'Overview';
  }

  function emptyState(title, description, actionLabel, actionName) {
    return `<div class="empty-state"><div class="empty-icon">◇</div><h3>${escapeHtml(title)}</h3><p>${escapeHtml(description)}</p>${actionLabel ? `<button class="button button-primary" data-action="${actionName}">${escapeHtml(actionLabel)}</button>` : ''}</div>`;
  }

  function statusBadge(status) {
    return `<span class="status-badge ${statusClass(status)}">${escapeHtml(status)}</span>`;
  }

  function gateBanner(report) {
    const gate = report.release_gate || { status: 'REVIEW_REQUIRED', reason: 'Review result unavailable.' };
    const cls = gateClass(gate.status);
    return `<div class="gate-banner ${cls}">
      <div class="gate-symbol">${gateSymbol(gate.status)}</div>
      <div class="gate-copy"><strong>${gateLabel(gate.status)}</strong><p>${escapeHtml(gate.reason)}</p></div>
      <span class="gate-status">SENTRY DECISION</span>
    </div>`;
  }

  function renderKpis(summary) {
    const items = [
      ['Total changes', summary.total, 'teal', '◇'],
      ['Breaking', summary.breaking, 'red', '!'],
      ['Needs review', summary.needs_review, 'amber', '⌕'],
      ['Non-breaking', summary.non_breaking, 'green', '✓'],
    ];
    return `<div class="kpi-grid">${items.map(([label, value, tone, icon]) => `<div class="kpi-card"><div class="kpi-top"><span>${label}</span><span class="kpi-symbol ${tone}">${icon}</span></div><div class="kpi-value">${Number(value || 0)}</div><div class="kpi-note">${label === 'Total changes' ? 'Detected in this workspace' : 'Based on supported rules'}</div></div>`).join('')}</div>`;
  }

  async function renderDashboard() {
    root.innerHTML = `<div class="loading-state"><span class="loader"></span> Loading workspace…</div>`;
    try {
      const data = await api('/api/dashboard');
      const total = data.totals || {};
      const recent = data.recent || [];
      const aiInfo = data.system?.ai || {};
      root.innerHTML = `
        <section class="page-heading">
          <div><div class="eyebrow">WORKSPACE OVERVIEW</div><h1>API compatibility, <span class="text-accent">before release.</span></h1><p>Review contract changes before they reach the applications and services that depend on your API.</p></div>
          <div class="heading-actions"><button class="button button-secondary" data-action="sample">↗ Run prepared analysis</button><button class="button button-primary" data-page="compare">＋ New comparison</button></div>
        </section>
        <section class="kpi-grid">
          <div class="kpi-card"><div class="kpi-top"><span>Total comparisons</span><span class="kpi-symbol teal">⇄</span></div><div class="kpi-value">${Number(total.total || 0)}</div><div class="kpi-note">Saved in this local workspace</div></div>
          <div class="kpi-card"><div class="kpi-top"><span>Breaking findings</span><span class="kpi-symbol red">!</span></div><div class="kpi-value">${Number(total.breaking || 0)}</div><div class="kpi-note">Across saved comparisons</div></div>
          <div class="kpi-card"><div class="kpi-top"><span>Needs review</span><span class="kpi-symbol amber">⌕</span></div><div class="kpi-value">${Number(total.needs_review || 0)}</div><div class="kpi-note">Require manual assessment</div></div>
          <div class="kpi-card"><div class="kpi-top"><span>Non-breaking findings</span><span class="kpi-symbol green">✓</span></div><div class="kpi-value">${Number(total.non_breaking || 0)}</div><div class="kpi-note">Additive under supported rules</div></div>
        </section>
        <section class="dashboard-grid">
          <div class="panel">
            <div class="panel-header"><div><h2>Recent comparisons</h2><p>Your latest API contract reviews</p></div><button class="text-link" data-page="history">View history →</button></div>
            ${recent.length ? `<div class="panel-body table-scroll"><table class="comparison-table"><thead><tr><th>Comparison</th><th>Changes</th><th>Decision</th><th>Created</th><th></th></tr></thead><tbody>${recent.map((item) => `<tr><td><div class="table-name"><strong>${escapeHtml(item.name)}</strong><small>${escapeHtml(item.baseline_name)} → ${escapeHtml(item.candidate_name)}</small></div></td><td>${item.total}</td><td>${statusGateBadge(item.release_gate)}</td><td>${fmtDate(item.created_at)}</td><td><button class="table-action" data-open-report="${escapeHtml(item.id)}">Open →</button></td></tr>`).join('')}</tbody></table></div>` : emptyState('No comparisons yet', 'Start with the prepared Users API files to see how ContractSentry detects API contract changes.', 'Run prepared analysis', 'sample')}
          </div>
          <aside class="panel quick-panel">
            <div class="eyebrow">GET STARTED</div><h2>Make your first review</h2><p>Compare an older and newer OpenAPI specification. ContractSentry will produce evidence-backed findings and a review decision.</p>
            <div class="quick-action"><div class="quick-action-icon">⇄</div><div><strong>Compare two specifications</strong><small>Upload YAML or JSON files</small></div><button data-page="compare" aria-label="New comparison">→</button></div>
            <div class="quick-action"><div class="quick-action-icon">▤</div><div><strong>Prepared comparison</strong><small>Preloaded Users API v1 and v2</small></div><button data-action="sample" aria-label="Run prepared analysis">→</button></div>
            <div class="engine-note"><strong><span class="status-dot" style="display:inline-block;vertical-align:middle;margin:0 6px 1px 0"></span>Deterministic engine ready</strong><p>Core findings come from rules. ${aiInfo.configured ? 'Optional AI explanation is configured; it never changes the verdict.' : 'Optional AI explanation is currently disabled; deterministic guidance remains available.'}</p></div>
          </aside>
        </section>
        <div style="margin-top:15px" class="notice notice-info"><strong>How to read results</strong><p>“No detected breaking changes” means the supported rules found no definite breaking changes. It is not a guarantee of runtime compatibility.</p></div>`;
    } catch (error) {
      root.innerHTML = `<section class="page-heading"><div><div class="eyebrow">WORKSPACE OVERVIEW</div><h1>ContractSentry</h1><p>Could not load workspace data.</p></div></section><div class="notice notice-warning">${escapeHtml(error.message)}</div><button class="button button-primary" data-action="retry">Retry</button>`;
    }
  }

  function statusGateBadge(gate) {
    if (gate === 'BLOCK') return '<span class="status-badge breaking">BLOCK</span>';
    if (gate === 'REVIEW_REQUIRED') return '<span class="status-badge review">REVIEW REQUIRED</span>';
    return '<span class="status-badge safe">NO DETECTED BREAKING</span>';
  }

  function renderCompare() {
    root.innerHTML = `
      <section class="page-heading"><div><div class="eyebrow">NEW ANALYSIS</div><h1>Start a comparison</h1><p>Give ContractSentry the previous and proposed API contracts. The engine will validate both documents before analysis.</p></div><div class="heading-actions"><button class="button button-secondary" data-action="sample">↗ Use prepared files</button></div></section>
      <div class="compare-layout">
        <form class="panel upload-panel" id="compare-form">
          <div class="section-title"><span class="step-number">01</span><div><h2>Comparison details</h2><p>Name this review so it is easy to find later.</p></div></div>
          <div class="field-block"><label class="form-label" for="comparison-name">Comparison name <span style="color:#9ba8a8;font-weight:400">(optional)</span></label><input class="text-input" id="comparison-name" name="comparison_name" placeholder="e.g. Orders API · v1 to v2" maxlength="100" /></div>
          <div class="section-title" style="margin-top:25px"><span class="step-number">02</span><div><h2>Add your specifications</h2><p>Choose one baseline and one candidate file.</p></div></div>
          <div class="upload-grid">
            <div class="upload-box" data-file-zone="baseline">
              <div class="upload-top"><span class="upload-label">BASELINE · OLD CONTRACT</span><span class="status-badge safe">VERSION 1</span></div>
              <div class="file-symbol">⇧</div><strong id="baseline-file-name">Choose the older specification</strong><p>YAML or JSON · Maximum 2 MB</p>
              <input type="file" id="baseline-file" name="baseline" accept=".yaml,.yml,.json,application/json,text/yaml" />
              <button type="button" class="button button-secondary button-small" data-action="pick-baseline">Choose file</button>
            </div>
            <div class="upload-box" data-file-zone="candidate">
              <div class="upload-top"><span class="upload-label">CANDIDATE · NEW CONTRACT</span><span class="status-badge" style="background:#e9f3f0;color:#31766a">VERSION 2</span></div>
              <div class="file-symbol">⇧</div><strong id="candidate-file-name">Choose the proposed specification</strong><p>YAML or JSON · Maximum 2 MB</p>
              <input type="file" id="candidate-file" name="candidate" accept=".yaml,.yml,.json,application/json,text/yaml" />
              <button type="button" class="button button-secondary button-small" data-action="pick-candidate">Choose file</button>
            </div>
          </div>
          <div class="compare-form-footer"><span class="helper-text">Files are parsed in memory and are not retained. External <span class="code-inline">$ref</span> URLs are disabled.</span><button class="button button-primary" id="compare-submit" type="submit">Run compatibility analysis <span>→</span></button></div>
        </form>
        <aside class="compare-aside">
          <div class="panel aside-card"><h3>What happens next?</h3><p>Each file is validated, normalized and compared using a deterministic set of compatibility rules.</p><div class="requirement-list"><div class="requirement"><span>✓</span><span>Validate format and OpenAPI version.</span></div><div class="requirement"><span>✓</span><span>Compare operations, parameters, request and response schemas.</span></div><div class="requirement"><span>✓</span><span>Attach evidence, severity and suggested tests to findings.</span></div><div class="requirement"><span>✓</span><span>Generate a release review decision.</span></div></div></div>
          <div class="notice notice-warning"><strong>Supported analysis scope</strong><p>OpenAPI 3.0.x and 3.1.x practical subset. Unsupported semantics are not silently treated as safe.</p></div>
          <div class="panel aside-card"><h3>Need a quick walkthrough?</h3><p>Use the prepared API specification files. They contain a removed response field, a newly required request property, a changed type and an added endpoint.</p><button class="button button-secondary button-full" data-action="sample">Run prepared comparison</button></div>
        </aside>
      </div>`;

    ['baseline', 'candidate'].forEach((which) => {
      const input = document.getElementById(`${which}-file`);
      input.addEventListener('change', () => updateFileLabel(which));
      const zone = root.querySelector(`[data-file-zone="${which}"]`);
      zone.addEventListener('dragover', (event) => { event.preventDefault(); zone.classList.add('dragover'); });
      zone.addEventListener('dragleave', () => zone.classList.remove('dragover'));
      zone.addEventListener('drop', (event) => {
        event.preventDefault(); zone.classList.remove('dragover');
        const file = event.dataTransfer.files?.[0];
        if (file) { input.files = event.dataTransfer.files; updateFileLabel(which); }
      });
    });
    document.getElementById('compare-form').addEventListener('submit', submitComparison);
  }

  function updateFileLabel(which) {
    const input = document.getElementById(`${which}-file`);
    const label = document.getElementById(`${which}-file-name`);
    const file = input?.files?.[0];
    if (label) {
      label.textContent = file ? file.name : (which === 'baseline' ? 'Choose the older specification' : 'Choose the proposed specification');
      label.classList.toggle('file-name', Boolean(file));
    }
  }

  async function submitComparison(event) {
    event.preventDefault();
    const baseline = document.getElementById('baseline-file').files[0];
    const candidate = document.getElementById('candidate-file').files[0];
    if (!baseline || !candidate) { showToast('Select both the baseline and candidate files first.', 'error'); return; }
    const submit = document.getElementById('compare-submit');
    submit.disabled = true;
    submit.innerHTML = '<span class="loader" style="width:13px;height:13px;border-color:rgba(255,255,255,.3);border-top-color:#fff"></span> Analysing specifications…';
    const form = new FormData(event.currentTarget);
    try {
      const report = await api('/api/comparisons', { method: 'POST', body: form });
      showToast('Comparison completed. Findings are ready to review.', 'success');
      openReport(report);
    } catch (error) {
      showToast(error.message, 'error');
      submit.disabled = false;
      submit.innerHTML = 'Run compatibility analysis <span>→</span>';
    }
  }

  async function runSample() {
    showToast('Running the bundled API comparison…');
    try {
      const report = await api('/api/comparisons/prepared', { method: 'POST' });
      openReport(report);
      showToast('Prepared analysis completed.', 'success');
    } catch (error) { showToast(error.message, 'error'); }
  }

  function openReport(report) {
    state.report = report;
    state.page = 'report';
    state.tab = 'overview';
    state.findingFilter = 'All';
    state.findingQuery = '';
    const validCheckIds = new Set();
    (report.findings || []).forEach((finding) => (finding.test_scenarios || []).forEach((_, index) => {
      validCheckIds.add(`${finding.id}-${index}`);
    }));
    const storedChecks = safeStorageJSON(`contractsentry-checks-${report.comparison_id}`, []);
    state.checkedTests = new Set(Array.isArray(storedChecks)
      ? storedChecks.filter((id) => typeof id === 'string' && validCheckIds.has(id)).slice(0, 500)
      : []);
    state.explanations = null;
    window.scrollTo({ top: 0, behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    renderPage();
    safeStorageSet('contractsentry-last-report', report.comparison_id, 'sessionStorage');
  }

  async function loadReport(id) {
    try {
      const report = await api(`/api/comparisons/${encodeURIComponent(id)}`);
      openReport(report);
    } catch (error) { showToast(error.message, 'error'); }
  }

  function findingCard(item, compact = false) {
    return `<article class="finding-card">
      <div class="finding-top"><div class="finding-title-wrap"><div class="finding-badges">${statusBadge(item.compatibility)}<span class="severity-badge ${severityClass(item.severity)}">${escapeHtml(item.severity)} severity</span><span class="direction-badge">${escapeHtml(item.direction)} impact</span></div><h3>${escapeHtml(item.title)}</h3><div class="finding-endpoint">${escapeHtml(item.method)} ${escapeHtml(item.path)}</div></div></div>
      <p class="finding-summary">${escapeHtml(item.summary)}</p>
      <div class="finding-footer"><span class="rule-code">${escapeHtml(item.rule_id)}</span>${compact ? '<span>Evidence available in Impact & Evidence →</span>' : `<button class="table-action" data-jump-impact="${escapeHtml(item.id)}">View evidence →</button>`}</div>
    </article>`;
  }

  function reportTabs(report) {
    const tabs = [
      ['overview', 'Overview', ''],
      ['changes', 'API Changes', report.findings.length],
      ['impact', 'Impact & Evidence', ''],
      ['tests', 'Test Plan', ''],
    ];
    return `<div class="report-tabs" role="tablist" aria-label="Comparison report sections">${tabs.map(([id, label, count]) => `<button id="report-tab-${id}" class="report-tab ${state.tab === id ? 'active' : ''}" role="tab" aria-selected="${state.tab === id}" aria-controls="report-tab-content" tabindex="${state.tab === id ? '0' : '-1'}" data-tab="${id}">${label}${count !== '' ? `<span class="tab-count">${count}</span>` : ''}</button>`).join('')}</div>`;
  }

  function renderReport() {
    const r = state.report;
    if (!r) { state.page = 'dashboard'; renderPage(); return; }
    const s = r.summary;
    const title = r.name || `${r.baseline.title} comparison`;
    const tabContent = state.tab === 'overview' ? renderOverviewTab(r)
      : state.tab === 'changes' ? renderChangesTab(r)
      : state.tab === 'impact' ? renderImpactTab(r)
      : renderTestsTab(r);
    root.innerHTML = `
      <section class="report-header"><div class="report-title-row"><div><div class="eyebrow">COMPARISON REPORT</div><h1>${escapeHtml(title)}</h1><div class="report-meta"><span>${escapeHtml(r.baseline.file_name)} (${escapeHtml(r.baseline.version)})</span><span class="meta-dot">→</span><span>${escapeHtml(r.candidate.file_name)} (${escapeHtml(r.candidate.version)})</span><span class="meta-dot">·</span><span>${fmtDate(r.created_at)}</span></div></div><div class="heading-actions"><button class="button button-secondary" data-action="print">Print / Save PDF</button><button class="button button-secondary" data-action="export">↓ Export JSON</button><button class="button button-primary" data-page="compare">＋ New comparison</button></div></div></section>
      ${gateBanner(r)}
      <section class="report-kpis"><div class="report-kpi"><span>Total changes</span><strong>${s.total}</strong></div><div class="report-kpi"><span>Breaking</span><strong style="color:var(--coral)">${s.breaking}</strong></div><div class="report-kpi"><span>Needs review</span><strong style="color:var(--amber)">${s.needs_review}</strong></div><div class="report-kpi"><span>Non-breaking</span><strong style="color:var(--green)">${s.non_breaking}</strong></div></section>
      ${reportTabs(r)}
      <section id="report-tab-content" role="tabpanel" aria-labelledby="report-tab-${state.tab}" tabindex="0">${tabContent}</section>
      <div class="notice notice-info" style="margin-top:15px"><strong>Interpretation boundary</strong><p>A specification diff cannot prove actual runtime behavior or identify real consumers without dependency/traffic data. Review findings against your implementation and clients.</p></div>`;
  }

  function renderOverviewTab(r) {
    const findings = r.findings.slice(0, 4);
    const s = r.summary;
    const total = Math.max(1, s.total);
    const breakPct = (s.breaking / total) * 100;
    const reviewPct = (s.needs_review / total) * 100;
    const safePct = (s.non_breaking / total) * 100;
    return `<div class="report-grid"><div><div class="panel-header" style="padding:0 0 12px;border:0"><div><h2>Priority findings</h2><p>Start with the highest-risk changes</p></div><button class="text-link" data-tab="changes">View all →</button></div><div class="finding-list">${findings.length ? findings.map((item) => findingCard(item, true)).join('') : emptyState('No semantic changes detected', 'The supported comparison rules found no changes in the analysed operations.', '', '')}</div></div>
      <aside class="panel side-summary"><h3>Change distribution</h3><div class="progress-track"><span class="p-break" style="width:${breakPct}%"></span><span class="p-review" style="width:${reviewPct}%"></span><span class="p-safe" style="width:${safePct}%"></span></div><div class="summary-line"><span>Breaking</span><strong style="color:var(--coral)">${s.breaking}</strong></div><div class="summary-line"><span>Needs review</span><strong style="color:var(--amber)">${s.needs_review}</strong></div><div class="summary-line"><span>Non-breaking</span><strong style="color:var(--green)">${s.non_breaking}</strong></div><div class="summary-line"><span>High severity</span><strong>${s.high}</strong></div><div class="summary-line"><span>Ruleset</span><strong>${escapeHtml(r.engine.rule_set_version)}</strong></div><div class="engine-note"><strong>Evidence-first analysis</strong><p>Every finding includes a rule ID and source pointer where the rule can identify one.</p></div></aside></div>`;
  }

  function renderChangesTab(r) {
    const filters = ['All', 'Breaking', 'Needs Review', 'Non-breaking'];
    let items = r.findings;
    if (state.findingFilter !== 'All') items = items.filter((f) => f.compatibility === state.findingFilter);
    if (state.findingQuery.trim()) {
      const q = state.findingQuery.toLowerCase();
      items = items.filter((f) => [f.title, f.path, f.method, f.rule_id, f.summary].join(' ').toLowerCase().includes(q));
    }
    return `<div class="panel" style="padding:14px;margin-bottom:13px"><div class="history-toolbar" style="margin:0"><div class="search-field"><span>⌕</span><input class="text-input" id="finding-search" placeholder="Search endpoint, rule or change…" value="${escapeHtml(state.findingQuery)}" /></div><div class="history-actions">${filters.map((f) => `<button class="button ${state.findingFilter === f ? 'button-primary' : 'button-secondary'} button-small" data-filter="${escapeHtml(f)}">${f}</button>`).join('')}</div></div></div><div class="finding-list">${items.length ? items.map((f) => findingCard(f)).join('') : emptyState('No findings match this filter', 'Try another filter or search term.', '', '')}</div>`;
  }

  function renderImpactTab(r) {
    if (!r.findings.length) return emptyState('No impact findings', 'There are no detected changes to inspect.', '', '');
    return `<div class="evidence-layout">${r.findings.map((f) => `<article class="evidence-card" id="evidence-${escapeHtml(f.id)}"><div class="evidence-head"><div><div class="finding-badges">${statusBadge(f.compatibility)}<span class="severity-badge ${severityClass(f.severity)}">${escapeHtml(f.severity)} severity</span><span class="impact-arrow">${escapeHtml(f.direction)} impact</span></div><h3 style="margin-top:9px">${escapeHtml(f.title)}</h3><p>${escapeHtml(f.method)} ${escapeHtml(f.path)}</p></div></div><div class="value-compare"><div class="value-box"><span>Baseline value</span><code>${escapeHtml(fmtValue(f.old_value))}</code></div><div class="value-box candidate"><span>Candidate value</span><code>${escapeHtml(fmtValue(f.new_value))}</code></div></div><div class="evidence-pointer">${escapeHtml(f.source_pointer || 'No source pointer available for this rule.')}</div><p class="evidence-explain">${escapeHtml(f.possible_impact)}</p><div class="evidence-action"><div class="mini-panel"><strong>Why this was flagged</strong><p>${escapeHtml(f.summary)} Rule: ${escapeHtml(f.rule_id)}.</p></div><div class="mini-panel"><strong>Recommended action</strong><p>${escapeHtml(f.recommended_action)}</p></div></div></article>`).join('')}</div>`;
  }

  function renderTestsTab(r) {
    const tasks = [];
    r.findings.forEach((finding) => (finding.test_scenarios || []).forEach((scenario, index) => {
      const id = `${finding.id}-${index}`;
      tasks.push({ id, text: scenario, path: `${finding.method} ${finding.path}`, rule: finding.rule_id });
    }));
    const done = tasks.filter((task) => state.checkedTests.has(task.id)).length;
    const explanationItems = state.explanations?.explanations || [];
    return `<div class="report-grid"><div><div class="check-summary"><span>Suggested regression checks</span><strong>${done} of ${tasks.length} completed</strong></div><div class="progress-track"><span class="p-safe" style="width:${tasks.length ? (done/tasks.length)*100 : 0}%"></span></div><div class="checklist">${tasks.length ? tasks.map((task) => `<div class="check-item ${state.checkedTests.has(task.id) ? 'done' : ''}"><input type="checkbox" id="test-${escapeHtml(task.id)}" data-test-check="${escapeHtml(task.id)}" ${state.checkedTests.has(task.id) ? 'checked' : ''}/><label for="test-${escapeHtml(task.id)}">${escapeHtml(task.text)}<br><small style="color:#99a5a5">${escapeHtml(task.path)} · ${escapeHtml(task.rule)}</small></label></div>`).join('') : emptyState('No regression checks needed', 'No findings were produced by the supported rules.', '', '')}</div></div>
      <aside class="panel side-summary"><h3>Explanation assistant</h3><span class="status-badge review">OPTIONAL PROVIDER</span><p class="evidence-explain" style="margin:12px 0">A server-side OpenAI-compatible provider can be enabled with environment variables. Without it, deterministic fallback explanations remain available.</p><button class="button button-secondary button-full" data-action="load-explanations">Generate explanations</button>${explanationItems.length ? `<div style="margin-top:14px">${explanationItems.slice(0,3).map((e) => `<div class="summary-line" style="display:block"><strong>${escapeHtml(e.finding_id)}</strong><p class="evidence-explain">${escapeHtml(e.plain_language)}</p></div>`).join('')}</div>` : ''}<div class="engine-note"><strong>AI never changes the verdict</strong><p>Compatibility and severity come from deterministic rules, not generated text.</p></div></aside></div>`;
  }

  async function loadExplanations() {
    if (!state.report) return;
    try {
      state.explanations = await api(`/api/comparisons/${encodeURIComponent(state.report.comparison_id)}/explanations`, { method: 'POST' });
      renderReport();
      showToast(state.explanations?.provider_status === 'configured' ? 'AI explanations generated. Compatibility decisions remain unchanged.' : 'Deterministic fallback guidance loaded.', 'success');
    } catch (error) { showToast(error.message, 'error'); }
  }

  async function renderHistory() {
    root.innerHTML = `<div class="loading-state"><span class="loader"></span> Loading comparison history…</div>`;
    try {
      const data = await api(`/api/comparisons?q=${encodeURIComponent(state.historyQuery)}`);
      const items = data.items || [];
      root.innerHTML = `<section class="page-heading"><div><div class="eyebrow">SAVED WORK</div><h1>Comparison history</h1><p>Reopen a previous report or remove a comparison from this local workspace.</p></div><div class="heading-actions"><button class="button button-primary" data-page="compare">＋ New comparison</button></div></section>
        <div class="panel" style="padding:17px"><div class="history-toolbar"><div class="search-field"><span>⌕</span><input class="text-input" id="history-search" placeholder="Search comparisons or file names…" value="${escapeHtml(state.historyQuery)}" /></div><span style="color:var(--muted);font-size:9px">${items.length} record(s)</span></div>
        ${items.length ? `<div class="table-scroll"><table class="comparison-table"><thead><tr><th>Comparison</th><th>Files</th><th>Findings</th><th>Release gate</th><th>Created</th><th>Actions</th></tr></thead><tbody>${items.map((item) => `<tr><td><div class="table-name"><strong>${escapeHtml(item.name)}</strong><small>${escapeHtml(item.id)}</small></div></td><td><div class="table-name"><small>${escapeHtml(item.baseline_name)}</small><small>→ ${escapeHtml(item.candidate_name)}</small></div></td><td>${item.total} <small style="color:#9aa6a6">(${item.breaking} breaking)</small></td><td>${statusGateBadge(item.release_gate)}</td><td>${fmtDate(item.created_at)}</td><td><button class="table-action" data-open-report="${escapeHtml(item.id)}">Open</button><button class="table-action delete" data-delete-report="${escapeHtml(item.id)}">Delete</button></td></tr>`).join('')}</tbody></table></div>` : emptyState('No saved comparisons', 'Run a comparison and the result will appear here.', 'Start a comparison', 'goto-compare')}
        </div>`;
      const search = document.getElementById('history-search');
      search?.addEventListener('input', debounce((event) => {
        const value = event.target.value;
        const cursor = event.target.selectionStart;
        const y = window.scrollY;
        state.historyQuery = value;
        renderHistory().then(() => {
          const next = document.getElementById('history-search');
          if (next) { next.focus(); next.setSelectionRange(cursor, cursor); }
          window.scrollTo(0, y);
        });
      }, 250));
    } catch (error) { root.innerHTML = `<div class="notice notice-warning">${escapeHtml(error.message)}</div>`; }
  }

  async function renderSettings() {
    root.innerHTML = `<div class="loading-state"><span class="loader"></span> Loading settings…</div>`;
    try {
      const config = await api('/api/settings');
      const ai = config.ai || {};
      const account = config.account || {};
      state.mfaEnabled = Boolean(account.mfa_enabled);
      const events = config.security_events || [];
      const eventRows = events.length ? events.map((item) => `<div class="security-event"><span class="security-event-dot"></span><div><strong>${escapeHtml(item.event.replaceAll('_', ' '))}</strong><small>${escapeHtml(item.detail)}</small></div><time>${fmtDate(item.created_at)}</time></div>`).join('') : '<p class="muted-copy">No security activity recorded yet.</p>';
      root.innerHTML = `
        <section class="page-heading"><div><div class="eyebrow">ACCOUNT & WORKSPACE</div><h1>Settings</h1><p>Manage your sign-in, recovery, workspace data and analysis preferences.</p></div></section>
        <div class="settings-layout"><div>
          <section class="panel settings-section account-summary"><div class="account-summary-head"><span class="account-avatar">${escapeHtml((account.username || 'CS').slice(0,2).toUpperCase())}</span><div><h2>${escapeHtml(account.username || 'Account')}</h2><p>Single-owner account · Created ${fmtDate(account.created_at)}</p></div><span class="status-badge safe">Protected</span></div>
            <div class="account-meta-grid"><div><small>Last sign-in</small><strong>${fmtDate(account.last_login_at)}</strong></div><div><small>Password updated</small><strong>${fmtDate(account.password_changed_at)}</strong></div><div><small>Recovery code</small><strong>${account.recovery_code_configured ? 'Configured' : 'Not created'}</strong></div></div>
          </section>
          <section class="panel settings-section"><h2>Account identity</h2><p>Change the username used on the sign-in screen. Your current password is required.</p>
            <form id="username-form" class="settings-form"><label for="settings-current-username-password">Current password</label><input class="text-input" id="settings-current-username-password" name="current_password" type="password" autocomplete="current-password" required maxlength="128"/><label for="settings-new-username">New username</label><input class="text-input" id="settings-new-username" name="new_username" type="text" autocomplete="username" minlength="3" maxlength="32" pattern="[A-Za-z0-9_.-]+" value="${escapeHtml(account.username || '')}" required/><small>3–32 characters: letters, numbers, dot, underscore or hyphen.</small>${account.mfa_enabled ? '<label for="settings-username-totp">Authenticator code</label><input class="text-input" id="settings-username-totp" name="totp_code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6" required/>' : ''}<div class="form-actions"><button class="button button-primary" type="submit">Update username</button></div></form>
          </section>
          <section class="panel settings-section"><h2>Password & sign-in</h2><p>Use a unique password of at least 12 characters. Changing it revokes other signed-in sessions.</p>
            <form id="password-form" class="settings-form"><label for="settings-current-password">Current password</label><input class="text-input" id="settings-current-password" name="current_password" type="password" autocomplete="current-password" required maxlength="128"/><label for="settings-new-password">New password</label><input class="text-input" id="settings-new-password" name="new_password" type="password" autocomplete="new-password" minlength="12" maxlength="128" required/><label for="settings-confirm-password">Confirm new password</label><input class="text-input" id="settings-confirm-password" name="confirm_password" type="password" autocomplete="new-password" minlength="12" maxlength="128" required/>${account.mfa_enabled ? '<label for="settings-password-totp">Authenticator code</label><input class="text-input" id="settings-password-totp" name="totp_code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6" required/>' : ''}<div class="form-actions"><button class="button button-primary" type="submit">Change password</button></div></form>
          </section>
          <section class="panel settings-section"><h2>Account recovery</h2><p>No email service or paid provider is required. Create a one-time recovery code and store it somewhere private, separate from this computer.</p>
            <form id="recovery-code-form" class="settings-form compact-form"><label for="recovery-current-password">Confirm current password</label><input class="text-input" id="recovery-current-password" name="current_password" type="password" autocomplete="current-password" required maxlength="128"/>${account.mfa_enabled ? '<label for="recovery-totp">Authenticator code</label><input class="text-input" id="recovery-totp" name="totp_code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6" required/>' : ''}<div class="form-actions"><button class="button button-secondary" type="submit">Generate new recovery code</button></div></form>
            <div class="recovery-result" id="recovery-code-result" hidden><div><strong>Save this code now</strong><p>It is displayed only once. Generating another code invalidates the previous one.</p></div><code id="recovery-code-value"></code><button class="button button-secondary button-small" type="button" data-action="copy-recovery">Copy code</button></div>
          </section>
          <section class="panel settings-section"><h2>Two-factor authentication</h2><p>Add a second sign-in step using a free authenticator app. No SMS, email or paid service is used.</p>
            ${account.mfa_enabled ? `<div class="setting-row"><div><strong>Authenticator verification</strong><small>Enabled since ${fmtDate(account.mfa_enabled_at)}</small></div><span class="status-badge safe">Enabled</span></div><form id="mfa-disable-form" class="settings-form"><label for="mfa-disable-password">Current password</label><input class="text-input" id="mfa-disable-password" name="current_password" type="password" autocomplete="current-password" required maxlength="128"/><label for="mfa-disable-code">Authenticator code</label><input class="text-input" id="mfa-disable-code" name="totp_code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6" required/><div class="form-actions"><button class="button button-danger" type="submit">Disable two-factor authentication</button></div></form>` : `<div class="setting-row"><div><strong>Authenticator verification</strong><small>Recommended before public hosting</small></div><span class="status-badge review">Not enabled</span></div><form id="mfa-setup-form" class="settings-form"><label for="mfa-setup-password">Confirm current password</label><input class="text-input" id="mfa-setup-password" name="current_password" type="password" autocomplete="current-password" required maxlength="128"/><div class="form-actions"><button class="button button-secondary" type="submit">Set up authenticator</button></div></form><div id="mfa-setup-output" class="recovery-result mfa-setup-result" hidden></div>`}
          </section>
          <section class="panel settings-section"><h2>Active sessions</h2><p>Sign out every browser session. You will need to sign in again on this browser.</p><div class="setting-row"><div><strong>Session lifetime</strong><small>Sessions expire automatically</small></div><span class="setting-value">${Number(config.security.session_lifetime_hours)} hours</span></div><div class="setting-row"><div><strong>Session cookie</strong><small>HttpOnly and SameSite protection; Secure on hosted HTTPS</small></div><span class="status-badge safe">Enabled</span></div><div class="form-actions"><button class="button button-danger" type="button" data-action="revoke-sessions">Sign out all sessions</button></div></section>
          <section class="panel settings-section"><h2>Security activity</h2><p>Recent account events. Passwords, recovery codes and source specifications are never written to this activity list.</p><div class="security-event-list">${eventRows}</div></section>
        </div><div>
          <section class="panel settings-section appearance-section"><h2>Appearance</h2><p>Choose a comfortable theme for your workspace. Your preference is saved in this browser.</p><div class="theme-options" role="group" aria-label="Theme preference">
            <button class="theme-option" data-theme-choice="light" type="button" aria-pressed="false"><span class="theme-preview theme-preview-light"><i></i><i></i><i></i></span><strong>Light</strong><small>Clear, light workspace</small></button>
            <button class="theme-option" data-theme-choice="dark" type="button" aria-pressed="false"><span class="theme-preview theme-preview-dark"><i></i><i></i><i></i></span><strong>Dark</strong><small>Dim workspace surfaces</small></button>
            <button class="theme-option" data-theme-choice="system" type="button" aria-pressed="false"><span class="theme-preview theme-preview-system"><i></i><i></i><i></i></span><strong>System</strong><small>Follow device preference</small></button>
          </div></section>
          <section class="panel settings-section"><h2>Workspace data</h2><p>Uploaded files are parsed in memory. Only comparison findings and metadata are stored.</p>
            <div class="setting-row"><div><strong>Database</strong><small>Persistent storage adapter</small></div><span class="setting-value">${escapeHtml(config.storage.type)}</span></div>
            <div class="setting-row"><div><strong>Uploaded specifications</strong><small>Original files are not retained</small></div><span class="setting-value">Not stored</span></div>
            <div class="setting-row"><div><strong>Upload limit</strong><small>Per source file</small></div><span class="setting-value">${Number(config.limits.max_upload_mb)} MB</span></div>
            <div class="setting-row"><div><strong>Request limit</strong><small>Aggregate request size</small></div><span class="setting-value">${Number(config.limits.max_request_mb)} MB</span></div>
            <div class="form-actions"><button class="button button-secondary" type="button" data-action="backup-workspace">Download workspace backup</button><button class="button button-danger" type="button" data-action="clear-history">Delete all comparison history</button></div>
          </section>
          <section class="panel settings-section"><h2>Analysis engine</h2><p>Compatibility findings come from deterministic rules, not generated text.</p>
            <div class="setting-row"><div><strong>Engine status</strong><small>Ready to parse and compare</small></div><span class="setting-value">Operational</span></div>
            <div class="setting-row"><div><strong>Ruleset version</strong><small>Rule behavior can evolve between releases</small></div><span class="code-inline">ruleset-1.2</span></div>
            <div class="setting-row"><div><strong>Supported OpenAPI</strong><small>Practical supported subset</small></div><span class="setting-value">${escapeHtml(config.limits.supported_openapi.join(' · '))}</span></div>
            <div class="setting-row"><div><strong>External references</strong><small>Remote URLs are not fetched</small></div><span class="setting-value">Disabled</span></div>
          </section>
          <section class="panel settings-section"><h2>AI explanations</h2><p>AI is optional and advisory. It never decides compatibility or severity.</p>
            <div class="setting-row"><div><strong>AI provider</strong><small>${escapeHtml(ai.message || 'Provider status unavailable.')}</small></div><span class="status-badge ${ai.configured ? 'safe' : 'review'}">${ai.configured ? 'Configured' : 'Not configured'}</span></div>
            <div class="setting-row"><div><strong>Fallback guidance</strong><small>Rule-based explanation and test suggestions</small></div><span class="setting-value">Available</span></div>
          </section>
          <div class="notice notice-warning"><strong>Deployment boundary</strong><p>${config.mode === 'hosted-single-owner' ? 'Hosted single-owner mode is enabled. Protect secrets and use only personal, non-commercial free-tier deployments within provider limits.' : 'Local workspace access is restricted to this computer. Do not port-forward this build or expose it publicly.'}</p></div>
          <div class="notice notice-info"><strong>Compatibility boundary</strong><p>The engine analyses a practical OpenAPI 3.0.x and 3.1.x subset. Advanced schema semantics and runtime behavior still need manual review.</p></div>
        </div></div>`;
      applyTheme();
    } catch (error) {
      root.innerHTML = `<div class="notice notice-warning">Could not load settings: ${escapeHtml(error.message)}</div>`;
    }
  }

  function debounce(fn, delay) { let timer; return (...args) => { clearTimeout(timer); timer = setTimeout(() => fn(...args), delay); }; }

  async function renderPage() {
    setNavigation(state.page);
    if (state.page === 'dashboard') return renderDashboard();
    if (state.page === 'compare') return renderCompare();
    if (state.page === 'history') return renderHistory();
    if (state.page === 'settings') return renderSettings();
    if (state.page === 'report') return renderReport();
  }

  root.addEventListener('click', async (event) => {
    const pageBtn = event.target.closest('[data-page]');
    if (pageBtn) { setPage(pageBtn.dataset.page); return; }
    const tabBtn = event.target.closest('[data-tab]');
    if (tabBtn) { state.tab = tabBtn.dataset.tab; renderReport(); return; }
    const filterBtn = event.target.closest('[data-filter]');
    if (filterBtn) { state.findingFilter = filterBtn.dataset.filter; renderReport(); return; }
    const openBtn = event.target.closest('[data-open-report]');
    if (openBtn) { loadReport(openBtn.dataset.openReport); return; }
    const jumpBtn = event.target.closest('[data-jump-impact]');
    if (jumpBtn) { state.tab = 'impact'; renderReport(); setTimeout(() => document.getElementById(`evidence-${CSS.escape(jumpBtn.dataset.jumpImpact)}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 80); return; }
    const deleteBtn = event.target.closest('[data-delete-report]');
    if (deleteBtn) {
      if (!window.confirm('Delete this comparison from the workspace history?')) return;
      const currentPassword = window.prompt('Enter your current password to confirm deletion:');
      if (!currentPassword) return;
      const totpCode = state.mfaEnabled ? window.prompt('Enter your 6-digit authenticator code:') : null;
      if (state.mfaEnabled && !totpCode) return;
      try { await api(`/api/comparisons/${encodeURIComponent(deleteBtn.dataset.deleteReport)}`, { method: 'DELETE', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ current_password: currentPassword, totp_code: totpCode }) }); showToast('Comparison deleted.', 'success'); renderHistory(); }
      catch (error) { showToast(error.message, 'error'); }
      return;
    }
    const testToggle = event.target.closest('[data-test-check]');
    if (testToggle) return;
    const action = event.target.closest('[data-action]')?.dataset.action;
    if (!action) return;
    if (action === 'sample') return runSample();
    if (action === 'retry') return renderPage();
    if (action === 'pick-baseline') return document.getElementById('baseline-file')?.click();
    if (action === 'pick-candidate') return document.getElementById('candidate-file')?.click();
    if (action === 'export' && state.report) { window.location.href = `/api/comparisons/${encodeURIComponent(state.report.comparison_id)}/export.json`; return; }
    if (action === 'print') { window.print(); return; }
    if (action === 'load-explanations') return loadExplanations();
    if (action === 'backup-workspace') {
      const currentPassword = window.prompt('Enter your current password to export the workspace backup:');
      if (!currentPassword) return;
      const totpCode = state.mfaEnabled ? window.prompt('Enter your 6-digit authenticator code:') : null;
      if (state.mfaEnabled && !totpCode) return;
      try {
        const response = await fetch('/api/settings/backup.json', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ current_password: currentPassword, totp_code: totpCode }) });
        if (!response.ok) { const problem = await response.json().catch(() => ({})); throw new Error(problem.detail || 'Workspace backup could not be created.'); }
        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement('a'); anchor.href = url; anchor.download = 'contractsentry-workspace-backup.json'; document.body.appendChild(anchor); anchor.click(); anchor.remove(); URL.revokeObjectURL(url);
        showToast('Workspace backup downloaded. Keep it private.', 'success');
      } catch (error) { showToast(error.message, 'error'); }
      return;
    }
    if (action === 'copy-recovery') {
      const code = document.getElementById('recovery-code-value')?.textContent || '';
      try { await navigator.clipboard.writeText(code); showToast('Recovery code copied. Store it securely.', 'success'); }
      catch (_) { showToast('Clipboard access unavailable. Select and copy the code manually.', 'error'); }
      return;
    }
    if (action === 'copy-mfa-secret') {
      const secret = document.getElementById('mfa-secret-value')?.textContent || '';
      try { await navigator.clipboard.writeText(secret); showToast('Authenticator key copied. Store it privately.', 'success'); }
      catch (_) { showToast('Clipboard access unavailable. Select and copy the key manually.', 'error'); }
      return;
    }
    if (action === 'revoke-sessions') {
      if (!window.confirm('Sign out every session, including this browser? You will need to sign in again.')) return;
      const currentPassword = window.prompt('Enter your current password to confirm:');
      if (!currentPassword) return;
      const totpCode = state.mfaEnabled ? window.prompt('Enter your 6-digit authenticator code:') : null;
      if (state.mfaEnabled && !totpCode) return;
      try { await api('/api/settings/revoke-sessions', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ current_password: currentPassword, totp_code: totpCode }) }); safeStorageRemove('contractsentry-last-report', 'sessionStorage'); displayLogin('All sessions have been revoked. Sign in again.'); }
      catch (error) { showToast(error.message, 'error'); }
      return;
    }
    if (action === 'clear-history') {
      if (!window.confirm('Permanently delete every saved comparison? Download a workspace backup first if you need to keep these records.')) return;
      const currentPassword = window.prompt('Enter your current password to confirm deletion:');
      if (!currentPassword) return;
      const totpCode = state.mfaEnabled ? window.prompt('Enter your 6-digit authenticator code:') : null;
      if (state.mfaEnabled && !totpCode) return;
      try { const result = await api('/api/settings/clear-history', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ current_password: currentPassword, totp_code: totpCode }) }); showToast(`${result.deleted} comparison record(s) deleted.`, 'success'); renderPage(); }
      catch (error) { showToast(error.message, 'error'); }
      return;
    }
    if (action === 'help') {
      modalReturnFocus = document.activeElement;
      modalBackdrop.hidden = false;
      modalBackdrop.querySelector('[data-action="close-modal"]')?.focus();
      return;
    }
    if (action === 'close-modal') {
      modalBackdrop.hidden = true;
      modalReturnFocus?.focus?.();
      return;
    }
    if (action === 'goto-compare') { setPage('compare'); return; }
  });

  root.addEventListener('submit', async (event) => {
    const form = event.target;
    if (!['username-form', 'password-form', 'recovery-code-form', 'mfa-setup-form', 'mfa-confirm-form', 'mfa-disable-form'].includes(form.id)) return;
    event.preventDefault();
    const values = Object.fromEntries(new FormData(form).entries());
    const submit = form.querySelector('button[type="submit"]');
    if (submit) submit.disabled = true;
    try {
      if (form.id === 'username-form') {
        const result = await api('/api/settings/username', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(values) });
        document.querySelectorAll('[data-auth-username]').forEach((node) => { node.textContent = result.username; });
        showToast('Username updated. Other sessions were revoked.', 'success');
        await renderSettings();
      } else if (form.id === 'password-form') {
        if (values.new_password !== values.confirm_password) throw new Error('The new password and confirmation do not match.');
        await api('/api/settings/password', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ current_password: values.current_password, new_password: values.new_password, totp_code: values.totp_code || null }) });
        form.reset();
        showToast('Password changed. Other sessions were revoked.', 'success');
        await renderSettings();
      } else if (form.id === 'recovery-code-form') {
        const result = await api('/api/settings/recovery-code', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(values) });
        form.reset();
        const output = document.getElementById('recovery-code-result');
        const code = document.getElementById('recovery-code-value');
        if (code) code.textContent = result.recovery_code;
        if (output) output.hidden = false;
        showToast('New one-time recovery code generated. Save it now.', 'success');
      } else if (form.id === 'mfa-setup-form') {
        const result = await api('/api/settings/mfa/setup', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(values) });
        form.reset();
        const output = document.getElementById('mfa-setup-output');
        if (output) {
          output.innerHTML = `<div><strong>Save this authenticator key</strong><p>In your authenticator app, add an account manually and enter this key. It is shown here once for this setup attempt.</p></div><code id="mfa-secret-value">${escapeHtml(result.secret)}</code><button class="button button-secondary button-small" type="button" data-action="copy-mfa-secret">Copy key</button><form id="mfa-confirm-form" class="settings-form"><label for="mfa-confirm-code">Enter the 6-digit code from your app</label><input class="text-input" id="mfa-confirm-code" name="totp_code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6" required/><div class="form-actions"><button class="button button-primary" type="submit">Verify and enable</button></div></form>`;
          output.hidden = false;
        }
      } else if (form.id === 'mfa-confirm-form') {
        await api('/api/settings/mfa/confirm', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(values) });
        showToast('Two-factor authentication enabled. Save your recovery code separately.', 'success');
        await renderSettings();
      } else if (form.id === 'mfa-disable-form') {
        await api('/api/settings/mfa/disable', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(values) });
        showToast('Two-factor authentication disabled.', 'success');
        await renderSettings();
      }
    } catch (error) { showToast(error.message, 'error'); }
    finally { if (submit?.isConnected) submit.disabled = false; }
  });

  root.addEventListener('pointerdown', (event) => {
    const target = event.target.closest('.button, .icon-button, .table-action, .nav-link');
    if (!target || target.disabled || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const rect = target.getBoundingClientRect();
    const size = Math.max(rect.width, rect.height) * 0.7;
    const ripple = document.createElement('span');
    ripple.className = 'ripple-ink';
    ripple.style.width = `${size}px`;
    ripple.style.height = `${size}px`;
    ripple.style.left = `${event.clientX - rect.left - size / 2}px`;
    ripple.style.top = `${event.clientY - rect.top - size / 2}px`;
    target.appendChild(ripple);
    ripple.addEventListener('animationend', () => ripple.remove(), { once: true });
  });

  root.addEventListener('keydown', (event) => {
    const currentTab = event.target.closest('.report-tab');
    if (!currentTab || !['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    const tabs = [...root.querySelectorAll('.report-tab')];
    const index = tabs.indexOf(currentTab);
    const nextIndex = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1
      : (index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
    event.preventDefault();
    tabs[nextIndex]?.click();
    root.querySelectorAll('.report-tab')[nextIndex]?.focus();
  });

  root.addEventListener('input', (event) => {
    if (event.target.id === 'finding-search') {
      const cursor = event.target.selectionStart;
      state.findingQuery = event.target.value;
      const y = window.scrollY;
      renderReport();
      const input = document.getElementById('finding-search');
      if (input) { input.focus(); input.setSelectionRange(cursor, cursor); }
      window.scrollTo(0, y);
    }
  });

  root.addEventListener('change', (event) => {
    if (event.target.matches('[data-test-check]')) {
      const id = event.target.dataset.testCheck;
      if (event.target.checked) state.checkedTests.add(id); else state.checkedTests.delete(id);
      if (state.report?.comparison_id) {
        safeStorageSet(`contractsentry-checks-${state.report.comparison_id}`, JSON.stringify([...state.checkedTests]));
      }
      const item = event.target.closest('.check-item');
      item?.classList.toggle('done', event.target.checked);
      const summary = root.querySelector('.check-summary strong');
      const total = root.querySelectorAll('[data-test-check]').length;
      if (summary) summary.textContent = `${state.checkedTests.size} of ${total} completed`;
      const bar = root.querySelector('.progress-track span');
      if (bar) bar.style.width = `${total ? (state.checkedTests.size / total) * 100 : 0}%`;
    }
  });

  document.querySelectorAll('.nav-link').forEach((button) => button.addEventListener('click', () => setPage(button.dataset.page)));
  const mobileMenu = document.getElementById('mobile-menu');
  mobileMenu?.addEventListener('click', () => {
    setSidebarOpen(!sidebar.classList.contains('open'));
  });
  sidebarScrim?.addEventListener('click', () => setSidebarOpen(false));
  document.addEventListener('click', (event) => {
    if (mobileBreakpoint.matches && sidebar.classList.contains('open')
        && !sidebar.contains(event.target) && !mobileMenu?.contains(event.target)) {
      setSidebarOpen(false);
    }
  });
  mobileBreakpoint.addEventListener?.('change', syncSidebarForViewport);
  syncSidebarForViewport();
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      if (!modalBackdrop.hidden) {
        modalBackdrop.hidden = true;
        modalReturnFocus?.focus?.();
      }
      if (mobileBreakpoint.matches && sidebar.classList.contains('open')) {
        setSidebarOpen(false);
      }
    }
    if (event.key === 'Tab' && mobileBreakpoint.matches && sidebar.classList.contains('open')) {
      const focusable = [...sidebar.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])')]
        .filter((el) => !el.hasAttribute('hidden') && !el.inert);
      if (focusable.length) {
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && (document.activeElement === first || !sidebar.contains(document.activeElement))) {
          event.preventDefault(); last.focus();
        } else if (!event.shiftKey && (document.activeElement === last || !sidebar.contains(document.activeElement))) {
          event.preventDefault(); first.focus();
        }
      }
    }
    if (event.key === 'Tab' && !modalBackdrop.hidden) {
      const focusable = [...modalBackdrop.querySelectorAll('button:not([disabled]), a[href], input:not([disabled]), [tabindex]:not([tabindex="-1"])')];
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    }
  });
  themeToggle?.addEventListener('click', () => {
    const current = document.documentElement.dataset.theme || 'light';
    applyTheme(current === 'dark' ? 'light' : 'dark');
    showToast(`${current === 'dark' ? 'Light' : 'Dark'} theme enabled.`, 'success');
  });
  document.addEventListener('click', (event) => {
    const themeChoice = event.target.closest('[data-theme-choice]');
    if (themeChoice) applyTheme(themeChoice.dataset.themeChoice);
  });
  window.addEventListener('scroll', updateScrollProgress, { passive: true });
  window.addEventListener('resize', updateScrollProgress);
  backToTop?.addEventListener('click', () => window.scrollTo({
    top: 0,
    behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'
  }));
  window.matchMedia?.('(prefers-color-scheme: dark)').addEventListener?.('change', () => {
    if (state.themePreference === 'system') applyTheme('system');
  });
  const contentObserver = new MutationObserver(() => requestAnimationFrame(() => {
    updateScrollProgress();
    observeRevealElements();
  }));
  contentObserver.observe(root, { childList: true, subtree: false });
  modalBackdrop.addEventListener('click', (event) => {
    if (event.target === modalBackdrop || event.target.closest('[data-action="close-modal"]')) {
      modalBackdrop.hidden = true;
      modalReturnFocus?.focus?.();
    }
  });
  document.querySelectorAll('[data-action=help]').forEach((button) => button.addEventListener('click', () => {
    modalReturnFocus = button;
    modalBackdrop.hidden = false;
    modalBackdrop.querySelector('[data-action="close-modal"]')?.focus();
  }));

  applyTheme();
  updateScrollProgress();

  // The dashboard is only initialized after the server confirms an active session.
  checkAuthentication();
})();
