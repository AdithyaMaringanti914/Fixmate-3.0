"""
Regression tests for FINAL UI POLISH AND FUNCTIONALITY REPAIR:
1. Activity Log wrapping rules (.slog-ts, .slog-level-*, .slog-level-WARN, .slog-msg)
2. Removal of dark and neon remnants (renderSandboxDag, .btn-execute, .btn-primary-diag, purple RGBA, pink error text, backdrop, invisible borders)
3. Vision Agent button ID (#startVisionBtn) and backend/agent status distinction
4. Feedback CSRF token inclusion and /feedback endpoint validation
5. Quick Demo Scenarios placement immediately below Analyze Issue and Clear buttons
6. System Status navigation (.active only on #tm-nav-cpu initially, highlightTmCard toggles .active & .highlighted, HiDPI devicePixelRatio canvas scaling)
7. Session metrics (/stats, db.py zero-data handling, no hardcoded 85% success rate)
8. Accessibility (:focus-visible outline, minimum 0.69rem labels, #475569 muted text contrast)
"""
from pathlib import Path
from app import app as flask_app
import db


TEMPLATE_PATH = Path(__file__).resolve().parents[2] / "templates" / "enhanced_index.html"


def test_ui_template_loads_and_has_no_dark_neon_remnants():
    html = TEMPLATE_PATH.read_text(encoding="utf-8")

    # 1. Activity Log wrapping rules
    assert ".slog-level-WARN" in html
    assert "flex-shrink: 0;" in html
    assert "white-space: nowrap;" in html

    # 2. Dark and neon remnants removed
    assert "#00F0C0" not in html, "Neon cyan hover must be removed"
    assert "#FFB830" not in html, "Legacy amber hover must be removed"
    assert "rgba(167,139,250" not in html, "Hardcoded purple RGBA must be removed"
    assert "#FF8099" not in html, "Low-contrast pink error text must be removed"
    assert "rgba(255,255,255,0.03)" not in html, "Invisible white-on-white borders must be removed"
    assert "bg-dark text-white" not in html, "renderSandboxDag must not use bg-dark text-white"

    # 3. Vision Agent button ID fixed
    assert "btnStartVisionAgent" not in html, "Mismatched btnStartVisionAgent ID must be removed"
    assert "document.getElementById('startVisionBtn')" in html
    assert "updateVisionStatusDisplay" in html

    # 4. Feedback CSRF header included
    assert "'X-CSRF-Token': getCsrfToken()" in html

    # 5. Quick Demo Scenarios placed immediately below Analyze Issue & Clear (before #timelineContainer and #resultsSection)
    analyze_btn_idx = html.index('id="analyzeBtn"')
    quick_demo_idx = html.index("Quick Demo Scenarios")
    results_sec_idx = html.index('id="resultsSection"')
    assert analyze_btn_idx < quick_demo_idx < results_sec_idx

    # 6. System Status navigation & HiDPI canvas rendering
    assert 'class="tm-nav-card active cpu-nav"' in html
    assert 'class="tm-nav-card ram-nav"' in html
    assert 'class="tm-nav-card disk-nav"' in html
    assert 'class="tm-nav-card net-nav"' in html
    assert "window.devicePixelRatio" in html
    assert "ctx.setTransform(dpr, 0, 0, dpr, 0, 0)" in html

    # 8. Accessibility & contrast
    assert "--text-dim:    #475569;" in html
    assert ":focus-visible" in html


def test_feedback_csrf_protection_and_real_rate():
    flask_app.config["TESTING"] = False
    client = flask_app.test_client()

    # Fetch CSRF token via home page session
    resp_home = client.get("/")
    assert resp_home.status_code == 200

    tok_resp = client.get("/csrf-token")
    csrf_token = tok_resp.get_json()["csrf_token"]
    assert csrf_token

    # Missing CSRF token -> 403
    bad_resp = client.post(
        "/feedback",
        json={
            "solution_command": "ipconfig /flushdns",
            "solution_description": "Flush DNS",
            "result": "fixed",
        },
    )
    assert bad_resp.status_code == 403

    # Valid CSRF token -> 200
    ok_resp = client.post(
        "/feedback",
        headers={"X-CSRF-Token": csrf_token},
        json={
            "solution_command": "ipconfig /flushdns",
            "solution_description": "Flush DNS",
            "result": "fixed",
        },
    )
    assert ok_resp.status_code == 200
    data = ok_resp.get_json()
    assert data["success"] is True
    assert isinstance(data["new_success_rate"], int)


def test_stats_and_zero_history_solution_rate():
    # Unrecorded command must not return fabricated 0.85
    unrecorded_cmd = "netsh interface ipv4 show config __never_executed_test__"
    assert db.has_solution_history(unrecorded_cmd) is False
    assert db.get_solution_success_rate(unrecorded_cmd) == 0.0

    client = flask_app.test_client()
    stats_resp = client.get("/stats")
    assert stats_resp.status_code == 200
    s_data = stats_resp.get_json()
    assert s_data["success"] is True
    stats = s_data["stats"]
    assert "total_analyses" in stats
    assert "total_executions" in stats
    assert "success_rate" in stats
    assert "ai_mode" in stats

