"""
Phase 0: Security Containment Tests.
Verifies command allowlist, PyAutoGUI safety, coordinate validation,
autopilot safety gates, CSRF protection, and error reporting integrity.
Note: Mocked unit tests verify contract compliance and safety boundaries;
they are complements to deterministic system containment.
"""
import time
import pytest
from app import app as flask_app, _run_safe_command
from vision_core.security.command_policy import CommandPolicy, PolicyCategory
from vision_core.security.coordinate_validator import CoordinateValidator
from vision_core.security.emergency_stop import EmergencyStop, EmergencyStopError
import vision_core.browser.browser_adapters  # noqa
import autopilot


# Test 1: Arbitrary shell strings from the LLM are rejected
@pytest.mark.unit
def test_arbitrary_shell_string_rejected():
    policy = CommandPolicy()
    for malicious in [
        "rm -rf /",
        "del /f /s /q C:\\*",
        "format C: /q",
        "cmd /c echo hacked > C:\\pwned.txt",
        "powershell -enc <base64>",
        "; DROP TABLE users; --",
        "echo test | cmd",
    ]:
        decision = policy.evaluate(malicious)
        assert not decision.approved, f"Should have blocked: {malicious}"
        assert decision.category == PolicyCategory.BLOCKED


# Test 2: Unknown action IDs are rejected
@pytest.mark.unit
def test_unknown_action_id_rejected():
    policy = CommandPolicy()
    decision = policy.evaluate("xyzzy --unknown-flag dangerous")
    assert not decision.approved
    assert decision.category == PolicyCategory.BLOCKED
    assert len(decision.rejection_reason) > 0


# Test 3: Invalid PowerShell parameters are rejected
@pytest.mark.unit
def test_invalid_powershell_params_rejected():
    policy = CommandPolicy()
    for bad_cmd in [
        "net stop wuauserv; malware.exe",
        "net start ..\\..\\evil",
        "net stop ../../etc/passwd",
        "powershell -NoProfile -Command Write-Host 'injected'; Invoke-Expression 'whoami'",
    ]:
        decision = policy.evaluate(bad_cmd)
        assert not decision.approved, f"Should have blocked: {bad_cmd}"


# Test 4: Autopilot does not execute repairs in dry-run mode
@pytest.mark.unit
def test_autopilot_dry_run_no_execution(monkeypatch):
    import ai_engine
    monkeypatch.setenv("AUTOPILOT_DRY_RUN", "1")
    executed_cmds = []
    monkeypatch.setattr(autopilot, "_run_actual_command", lambda cmd: executed_cmds.append(cmd))
    autopilot.clear_autopilot_proposals()

    fake_issues = [
        {
            "problem": "DNS resolution failing",
            "solutions": [{"command": "ipconfig /flushdns", "description": "Flush DNS"}]
        }
    ]
    fake_errors = [{"Message": "DNS resolution failing on network interface"}]

    # Mock find_matches to simulate a high-confidence (95%) match
    monkeypatch.setattr(ai_engine, "find_matches", lambda *args, **kwargs: ([(fake_issues[0], 0.95)], True))

    autopilot.process_autopilot_iteration(issues=fake_issues, errors=fake_errors)
    assert len(executed_cmds) == 0, "Dry-run mode must never execute commands"
    proposals = autopilot.get_autopilot_proposals()
    assert len(proposals) > 0, "Dry-run should still record proposals"
    assert proposals[0]["status"] == "DRY_RUN_PROPOSED"
    assert proposals[0]["confidence"] == 0.95


# Test 5: Destructive operations require approval
@pytest.mark.unit
def test_destructive_operations_require_approval():
    policy = CommandPolicy()
    decision = policy.evaluate("chkdsk C: /f")
    assert decision.approved, "chkdsk C: /f should be recognized in allowlist"
    assert decision.requires_approval, "chkdsk with /f must require explicit user approval"
    assert decision.category == PolicyCategory.DESTRUCTIVE_OR_PRIVILEGED


# Test 6: PyAutoGUI failsafe remains enabled
@pytest.mark.unit
def test_pyautogui_failsafe_enabled():
    import pyautogui
    assert pyautogui.FAILSAFE is True


# Test 7: Emergency cancellation prevents further actions
@pytest.mark.unit
def test_emergency_cancellation_prevents_actions():
    stop = EmergencyStop.get_instance()
    stop.reset()
    try:
        stop.trigger()
        with pytest.raises(EmergencyStopError):
            stop.check()
    finally:
        stop.reset()


# Test 8: Out-of-bounds coordinates are rejected
@pytest.mark.unit
def test_out_of_bounds_coordinates_rejected(monkeypatch):
    import pyautogui
    monkeypatch.setattr(pyautogui, "size", lambda: (1920, 1080))
    validator = CoordinateValidator()
    now = time.monotonic()
    screen_dims = (1920, 1080)

    # Coordinates beyond right boundary
    r1 = validator.validate(9999, 200, now, screen_dims)
    assert not r1.valid

    # Coordinates beyond bottom boundary
    r2 = validator.validate(200, 9999, now, screen_dims)
    assert not r2.valid

    # Negative coordinates
    r3 = validator.validate(-1, 200, now, screen_dims)
    assert not r3.valid

    # Valid in-bounds coordinates
    r4 = validator.validate(500, 300, now, screen_dims)
    assert r4.valid


# Test 9: Stale screenshots cannot trigger clicks
@pytest.mark.unit
def test_stale_screenshot_rejected(monkeypatch):
    import pyautogui
    monkeypatch.setattr(pyautogui, "size", lambda: (1920, 1080))
    validator = CoordinateValidator()
    stale_time = time.monotonic() - 10.0  # 10 seconds old (> 3s limit)
    result = validator.validate(200, 200, screenshot_time=stale_time, screenshot_dims=(1920, 1080))
    assert not result.valid
    assert "stale" in result.rejection_reason.lower() or "age" in result.rejection_reason.lower()


# Test 10: CSRF validation rejects unauthorized state-changing requests
@pytest.mark.unit
def test_csrf_rejects_unauthorized_request():
    flask_app.config["TESTING"] = True
    flask_app.config["SECRET_KEY"] = "test-secret-key"

    with flask_app.test_client() as client:
        # State-changing POST without CSRF token must fail with 403
        response = client.post("/execute", json={"solution_id": 0})
        assert response.status_code == 403
        data = response.get_json()
        assert "csrf" in data.get("error", "").lower()

        # State-changing POST with valid CSRF token passes CSRF barrier
        with client.session_transaction() as sess:
            sess["_csrf_token"] = "valid_token_test_123"

        response_valid = client.post(
            "/execute",
            json={"solution_id": 999},
            headers={"X-CSRF-Token": "valid_token_test_123"}
        )
        assert response_valid.status_code != 403


# Test 11: Existing functionality is not silently bypassed
@pytest.mark.unit
def test_valid_command_still_approved():
    policy = CommandPolicy()
    for valid_cmd in [
        "sfc /scannow",
        "ipconfig /flushdns",
        "netsh winsock reset",
        "net stop wuauserv",
        "net start wuauserv",
    ]:
        decision = policy.evaluate(valid_cmd)
        assert decision.approved, f"Valid command wrongly blocked: {valid_cmd}"
        assert len(decision.safe_args) > 0


# Test 12: Failures never get reported as successful executions
@pytest.mark.unit
def test_policy_rejection_not_reported_as_success():
    result = _run_safe_command("rm -rf /important/system/files")
    assert result["success"] is False
    assert result["return_code"] == -1
    assert result.get("policy_blocked") is True
    assert "[POLICY BLOCKED]" in result["error"]

