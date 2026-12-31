from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "frontend" / "static"


def test_theme_and_scroll_controls_are_present():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    design = (STATIC / "design-system.css").read_text(encoding="utf-8")

    assert 'id="theme-toggle"' in html
    assert 'id="scroll-progress-bar"' in html
    assert 'id="back-to-top"' in html
    assert "contractsentry-theme" in js
    assert "data-theme-choice" in js
    assert "state.explanations?.provider_status" in js
    assert "data.provider_status" not in js
    assert ':root[data-theme="dark"]' in design
    assert ".scroll-progress" in design
    assert ".back-to-top" in design


def test_accessibility_and_responsive_motion_controls_are_present():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    design = (STATIC / "design-system.css").read_text(encoding="utf-8")

    assert 'class="skip-link"' in html
    assert "aria-expanded" in html
    assert "ArrowRight" in js and "ArrowLeft" in js
    assert "event.key === 'Escape'" in js
    assert "prefers-reduced-motion: reduce" in design
    assert "@media (max-width: 600px)" in design


def test_visual_system_uses_navy_teal_and_neutral_tokens_without_purple_palette():
    css = (STATIC / "styles.css").read_text(encoding="utf-8").lower()
    design = (STATIC / "design-system.css").read_text(encoding="utf-8").lower()

    assert "--navy:" in design
    assert "--teal:" in design
    assert "--surface:" in design
    assert "--canvas:" in design
    for forbidden in ("#800080", "#8a2be2", "#a020f0", "purple"):
        assert forbidden not in css + design



def test_local_storage_restore_and_private_mobile_drawer_behavior_are_present():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'id="sidebar"' in html
    assert "safeStorageJSON(`contractsentry-checks-${report.comparison_id}`" in js
    assert "safeStorageSet(`contractsentry-checks-${state.report.comparison_id}`" in js
    assert "sidebar.inert = !open" in js
    assert "sidebar.setAttribute('aria-hidden', String(!open))" in js
    assert "mainShell.inert = Boolean(open)" in js
    assert "IntersectionObserver' in window" in js
    assert "method: 'POST'" in js[js.index("async function loadExplanations"):js.index("async function renderHistory")]


def test_report_tabs_expose_selected_and_controlled_panel_semantics():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'role="tablist"' in js
    assert 'role="tab"' in js
    assert 'aria-controls="report-tab-content"' in js
    assert 'role="tabpanel"' in js
    assert 'aria-labelledby="report-tab-${state.tab}"' in js
    assert "tabindex=\"${state.tab === id ? '0' : '-1'}\"" in js



def test_login_screen_and_authenticated_workspace_controls_exist():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "design-system.css").read_text(encoding="utf-8")
    assert 'id="login-screen"' in html
    assert 'id="login-form"' in html
    assert 'id="login-username"' in html
    assert 'id="login-password"' in html
    assert 'id="logout-button"' in html
    assert "checkAuthentication();" in js
    assert "api/auth/login" in js and "api/auth/logout" in js
    assert ".login-layout" in css and ".login-submit" in css
    visible = html.lower() + js.lower()
    assert "local demo" not in visible
    assert "demonstration" not in visible


def test_mfa_state_is_initialized_for_all_sensitive_frontend_actions():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "mfaEnabled: false" in js
    assert "state.mfaEnabled = Boolean(status.mfa_required)" in js
    assert "state.mfaEnabled = Boolean(payload.mfa_enabled)" in js
    assert "state.mfaEnabled = false" in js
    assert "const totpCode = state.mfaEnabled ? window.prompt" in js


def test_prepared_analysis_route_uses_neutral_product_language():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    engine = (ROOT / "backend" / "app" / "engine.py").read_text(encoding="utf-8").lower()
    assert "/api/comparisons/prepared" in js
    assert "/api/demo/run" not in js
    assert "demo" not in engine
