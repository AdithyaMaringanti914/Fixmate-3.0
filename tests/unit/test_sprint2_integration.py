"""
Hackathon Sprint 2: Unified Runtime Integration, Reliable UI Automation & Remediation Tests.
Covers:
- All 7 User Input Scenarios:
  1. "My Wi-Fi is not working." -> PROBLEM_DIAGNOSIS -> CognitiveOrchestrator -> Atomic Remediation DAG
  2. "Open Notepad." -> DIRECT_COMPUTER_TASK -> OpenApplication(Notepad)
  3. "Open Display Settings." -> WINDOWS_NAVIGATION -> NavigateWindowsSettings(ms-settings:display)
  4. "What is RAM?" -> INFORMATION_REQUEST -> Read-only answer, zero computer actions
  5. "Open Notepad and type FixMate Test." -> Multi-step DAG (OpenApplication -> TypeText)
  6. "Open example.com." -> BROWSER_NAVIGATION -> NavigateURL(https://example.com)
  7. "Fix my computer." -> CLARIFICATION_REQUIRED -> No execution, no silent SLOW_PC fallback
- All 9 Edge Cases:
  1. Focus changes before typing -> FOCUS_NOT_CONFIRMED, no keystrokes sent
  2. Target window closes during execution -> FOCUS_NOT_CONFIRMED, no keystrokes sent
  3. Wrong foreground application -> FOCUS_NOT_CONFIRMED, blocks action
  4. UI Automation unavailable -> Graceful fallback / safe stop without placeholder coordinates
  5. Vision provider returns 401 -> Safe stop with PROVIDER_AUTH_ERROR_401, no fake success
  6. Vision provider returns 429 -> Safe stop with PROVIDER_RATE_LIMIT_429, no infinite retries
  7. Compound remediation plan -> Atomic DAG nodes (no && chaining, approved by CommandPolicy)
  8. First remediation node failure -> Node 2 is BLOCKED and does not execute
  9. Cancellation while waiting for focus -> EmergencyStop halts wait immediately
"""
import time
from pathlib import Path
import pytest

from app import app as flask_app
from vision_core.orchestrator.unified_router import UnifiedRequestRouter
from vision_core.nlu.request_classifier import RequestClassifier, RouteCategory
from vision_core.diagnostics.remediation_planner import RemediationPlanner
from vision_core.diagnostics.diagnostic_result import DiagnosticResult
from vision_core.problem.problem_domain import ProblemDomain
from vision_core.security.command_policy import CommandPolicy
from vision_core.security.emergency_stop import EmergencyStop, EmergencyStopError
from vision_core.window.windows_window_manager import (
    WindowsWindowManager,
    WindowInfo,
    ForegroundActivationResult,
)
from vision_core.perception.uia_locator import UIALocator, UIAControlMatch
from vision_core.perception.semantic_locator import SemanticLocator
from vision_core.capabilities.library import TypeText, PhysicalCapability, ExecuteSystemCommand
from vision_core.models.types import SemanticAction, SemanticQuery, ExecutionStatus
from vision_core.memory.memory_manager import MemoryManager
from vision_core.verification.verification_engine import VerificationEngine
from vision_core.execution.execution_engine import ExecutionFSM


# ══════════════════════════════════════════════════════════════════════════════
# PART 1: SEVEN MANDATORY USER INPUT SCENARIOS
# ══════════════════════════════════════════════════════════════════════════════

@pytest.mark.unit
def test_scenario_1_wifi_not_working_problem_diagnosis():
    router = UnifiedRequestRouter()
    res = router.route("My Wi-Fi is not working.", execute_immediately=False)

    assert res["success"] is True
    assert res["route_category"] == RouteCategory.PROBLEM_DIAGNOSIS.value
    assert res["is_problem"] is True
    assert "diagnostic_summary" in res
    tp = res["transparency"]
    assert tp["original_request"] == "My Wi-Fi is not working."
    assert tp["classified_intent"] == "PROBLEM_DIAGNOSIS"
    assert "CognitiveOrchestrator" in tp["current_pipeline"]


@pytest.mark.unit
def test_scenario_2_open_notepad_direct_computer_task():
    router = UnifiedRequestRouter()
    res = router.route("Open Notepad.", execute_immediately=False)

    assert res["success"] is True
    assert res["route_category"] == RouteCategory.DIRECT_COMPUTER_TASK.value
    nodes = res["analysis"]["dag_dict"]["nodes"]
    assert len(nodes) == 1
    node1 = nodes["Node1"]
    assert node1["capability"] == "OpenApplication"
    assert node1["target"].lower() == "notepad"


@pytest.mark.unit
def test_scenario_3_open_display_settings_windows_navigation():
    router = UnifiedRequestRouter()
    res = router.route("Open Display Settings.", execute_immediately=False)

    assert res["success"] is True
    assert res["route_category"] == RouteCategory.WINDOWS_NAVIGATION.value
    assert res["resolved_uri"] == "ms-settings:display"
    nodes = res["analysis"]["dag_dict"]["nodes"]
    assert nodes["Node1"]["capability"] == "NavigateWindowsSettings"
    assert res["transparency"]["resolved_target"] == "ms-settings:display"


@pytest.mark.unit
def test_scenario_4_what_is_ram_information_request():
    router = UnifiedRequestRouter()
    res = router.route("What is RAM?", execute_immediately=False)

    assert res["success"] is True
    assert res["route_category"] == RouteCategory.INFORMATION_REQUEST.value
    assert res["is_information"] is True
    assert "Random Access Memory" in res["answer"]
    assert res["executed_actions"] == []
    assert res["solutions"] == []
    assert res["transparency"]["execution_state"] == "ANSWERED_READ_ONLY"


@pytest.mark.unit
def test_scenario_5_open_notepad_and_type_fixmate_test():
    router = UnifiedRequestRouter()
    res = router.route("Open Notepad and type FixMate Test.", execute_immediately=False)

    assert res["success"] is True
    assert res["route_category"] == RouteCategory.DIRECT_COMPUTER_TASK.value
    nodes = res["analysis"]["dag_dict"]["nodes"]
    assert len(nodes) == 2
    assert nodes["Node1"]["capability"] == "OpenApplication"
    assert nodes["Node1"]["target"].lower() == "notepad"
    assert nodes["Node2"]["capability"] == "TypeText"
    assert nodes["Node2"]["dependencies"] == ["Node1"]


@pytest.mark.unit
def test_scenario_6_open_example_com_browser_navigation():
    router = UnifiedRequestRouter()
    res = router.route("Open example.com.", execute_immediately=False)

    assert res["success"] is True
    assert res["route_category"] == RouteCategory.BROWSER_NAVIGATION.value
    assert res["resolved_url"] == "https://example.com"
    nodes = res["analysis"]["dag_dict"]["nodes"]
    assert nodes["Node1"]["capability"] == "NavigateURL"
    assert nodes["Node1"]["target"] == "https://example.com"


@pytest.mark.unit
def test_scenario_7_fix_my_computer_clarification_required():
    flask_app.config["TESTING"] = True
    with flask_app.test_client() as client:
        resp = client.post("/analyze", json={"error": "Fix my computer."})
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["clarification_required"] is True
        assert data["route_category"] == RouteCategory.CLARIFICATION_REQUIRED.value
        assert data["solutions"] == []
        assert data["transparency"]["execution_state"] == "CLARIFICATION_REQUIRED"


# ══════════════════════════════════════════════════════════════════════════════
# PART 2: NINE MANDATORY EDGE CASES & SAFETY INVARIANTS
# ══════════════════════════════════════════════════════════════════════════════

@pytest.mark.unit
def test_edge_1_focus_changes_before_typing(monkeypatch):
    """If focus changes right before typing, capability aborts with FOCUS_NOT_CONFIRMED and never types."""
    import pyautogui
    typed_strings = []
    monkeypatch.setattr(pyautogui, "typewrite", lambda text, **kw: typed_strings.append(text))

    cap = TypeText()
    # ensure_foreground_for_action initially confirms HWND 101, PID 500
    monkeypatch.setattr(
        cap.window_manager,
        "ensure_foreground_for_action",
        lambda target, timeout=2.5: ForegroundActivationResult(
            confirmed=True, hwnd=101, pid=500, process_name="notepad.exe", title="Untitled - Notepad"
        ),
    )
    # Right before typing, focus changes to another window -> verify_foreground returns False
    monkeypatch.setattr(
        cap.window_manager,
        "verify_foreground",
        lambda **kwargs: False,
    )

    action = SemanticAction(
        action_type="TYPE",
        target="Notepad",
        parameters={"text": "FixMate Test", "target_window": "Notepad"},
    )
    ok = cap.execute(action)
    assert ok is False
    assert cap.last_error_code == "FOCUS_NOT_CONFIRMED"
    assert len(typed_strings) == 0


@pytest.mark.unit
def test_edge_2_target_window_closes_during_execution(monkeypatch):
    """If the target window closes during execution, capability reports FOCUS_NOT_CONFIRMED and releases lock."""
    import pyautogui
    typed_strings = []
    monkeypatch.setattr(pyautogui, "typewrite", lambda text, **kw: typed_strings.append(text))

    wm = WindowsWindowManager()
    monkeypatch.setattr(
        wm,
        "wait_for_window_ready",
        lambda target, timeout=1.5, poll_interval=0.1: WindowInfo(
            hwnd=202, pid=600, process_name="notepad.exe", title="Notepad"
        ),
    )
    # Window closes immediately -> is_window_valid returns False
    monkeypatch.setattr(wm, "is_window_valid", lambda hwnd: False)

    res = wm.ensure_foreground_for_action("Notepad", timeout=0.5)
    assert res.confirmed is False
    assert res.error_code == "FOCUS_NOT_CONFIRMED"
    assert "closed" in res.message.lower() or "no longer exists" in res.message.lower()


@pytest.mark.unit
def test_edge_3_wrong_foreground_application(monkeypatch):
    """If another application holds foreground and SetForegroundWindow fails to switch, block typing."""
    import pyautogui
    typed_strings = []
    monkeypatch.setattr(pyautogui, "typewrite", lambda text, **kw: typed_strings.append(text))

    wm = WindowsWindowManager()
    target_win = WindowInfo(hwnd=303, pid=700, process_name="notepad.exe", title="Untitled - Notepad")
    wrong_fg_win = WindowInfo(hwnd=999, pid=888, process_name="explorer.exe", title="File Explorer", is_foreground=True)

    monkeypatch.setattr(wm, "wait_for_window_ready", lambda target, **kw: target_win)
    monkeypatch.setattr(wm, "is_window_valid", lambda hwnd: True)
    monkeypatch.setattr(wm, "get_window_pid", lambda hwnd: 700 if hwnd == 303 else 888)
    monkeypatch.setattr(wm, "request_foreground", lambda hwnd: True)
    monkeypatch.setattr(wm, "get_active_window_state", lambda: wrong_fg_win)

    res = wm.ensure_foreground_for_action("Notepad", timeout=0.25)
    assert res.confirmed is False
    assert res.error_code == "FOCUS_NOT_CONFIRMED"
    assert "File Explorer" in res.message


@pytest.mark.unit
def test_edge_4_uia_locator_and_unavailable_fallback(monkeypatch):
    """Verify UIALocator control validation and graceful handling when UIA is unavailable."""
    import pyautogui
    monkeypatch.setattr(pyautogui, "size", lambda: (1920, 1080))

    uia = UIALocator()
    monkeypatch.setattr(uia.window_manager, "is_window_valid", lambda hwnd: True)

    valid_ctrl = UIAControlMatch(
        name="Send",
        automation_id="btnSend",
        control_type="Button",
        enabled=True,
        visible=True,
        bounding_rectangle=(100, 100, 200, 140),
        hwnd=501,
        parent_hwnd=500,
    )
    ok, reason = uia.validate_control(valid_ctrl, expected_parent_hwnd=500)
    assert ok is True
    assert reason == "VALID"

    # Disabled control must be rejected
    disabled_ctrl = UIAControlMatch(
        name="Send",
        automation_id="btnSend",
        control_type="Button",
        enabled=False,
        visible=True,
        bounding_rectangle=(100, 100, 200, 140),
        hwnd=501,
        parent_hwnd=500,
    )
    ok_dis, reason_dis = uia.validate_control(disabled_ctrl, expected_parent_hwnd=500)
    assert ok_dis is False
    assert "CONTROL_DISABLED" in reason_dis

    # When UIA is unavailable and no vision provider is set, SemanticLocator returns None without placeholder coords
    uia.available = False
    locator = SemanticLocator(provider=None, uia_locator=uia)
    locator._provider = None
    monkeypatch.setattr(SemanticLocator, "provider", property(lambda self: None))
    elem = locator.resolve(SemanticQuery(accessible_name="Send"))
    assert elem is None
    assert locator.last_error_code == "VISION_PROVIDER_UNAVAILABLE"


@pytest.mark.unit
def test_edge_5_vision_provider_returns_401(monkeypatch):
    """When Vision provider raises or returns 401, SemanticLocator stops safely with PROVIDER_AUTH_ERROR_401."""
    import pyautogui
    from PIL import Image

    monkeypatch.setattr(pyautogui, "screenshot", lambda: Image.new("RGB", (1920, 1080)))
    monkeypatch.setattr(pyautogui, "size", lambda: (1920, 1080))

    class UnauthorizedProvider:
        def vision(self, img_bytes, prompt, mime_type="image/png"):
            raise RuntimeError("HTTP 401 Unauthorized: Invalid API key provided")

    uia = UIALocator()
    uia.available = False
    locator = SemanticLocator(provider=UnauthorizedProvider(), uia_locator=uia)
    elem = locator.resolve(SemanticQuery(accessible_name="Compose"))

    assert elem is None
    assert locator.last_error_code == "PROVIDER_AUTH_ERROR_401"


@pytest.mark.unit
def test_edge_6_vision_provider_returns_429(monkeypatch):
    """When Vision provider returns 429 rate limit, SemanticLocator stops safely with PROVIDER_RATE_LIMIT_429."""
    import pyautogui
    from PIL import Image

    monkeypatch.setattr(pyautogui, "screenshot", lambda: Image.new("RGB", (1920, 1080)))
    monkeypatch.setattr(pyautogui, "size", lambda: (1920, 1080))

    class RateLimitedProvider:
        def vision(self, img_bytes, prompt, mime_type="image/png"):
            raise RuntimeError("HTTP 429 Too Many Requests: Rate limit exceeded")

    uia = UIALocator()
    uia.available = False
    locator = SemanticLocator(provider=RateLimitedProvider(), uia_locator=uia)
    elem = locator.resolve(SemanticQuery(accessible_name="Compose"))

    assert elem is None
    assert locator.last_error_code == "PROVIDER_RATE_LIMIT_429"


@pytest.mark.unit
def test_edge_7_compound_remediation_plan_atomic_nodes():
    """RemediationPlanner emits atomic DAG nodes without && chaining, all approved by CommandPolicy."""
    planner = RemediationPlanner()
    diag = DiagnosticResult(
        problem_id="prob_dns_1",
        domain=ProblemDomain.NETWORK,
        evidence=[],
        identified_root_causes=["DNS name resolution failure"],
        confirmed_hypotheses=["DNS name resolution failure"],
        refuted_hypotheses=[],
        can_proceed_to_repair=True,
        summary="DNS failure isolated",
    )
    plan = planner.plan_remediation(diag)
    assert plan is not None
    assert plan.dag is not None
    assert len(plan.dag.nodes) == 2

    node1 = plan.dag.nodes["RepairNode_1"]
    node2 = plan.dag.nodes["RepairNode_2"]

    assert "&&" not in (node1.action.target or "")
    assert "&&" not in (node2.action.target or "")
    assert node1.action.target == "ipconfig /flushdns"
    assert node2.action.target == "netsh int ip reset"
    assert node2.dependencies == ["RepairNode_1"]
    assert node2.requires_approval is True
    assert node1.failure_policy == "ABORT_ON_FAIL"
    assert node2.failure_policy == "ABORT_ON_FAIL"

    policy = CommandPolicy()
    for node in (node1, node2):
        dec = policy.evaluate(node.action.target)
        assert dec.approved is True, f"Node command {node.action.target} must pass CommandPolicy"


@pytest.mark.unit
def test_edge_8_first_remediation_node_failure_blocks_second_node(monkeypatch):
    """If RepairNode_1 fails, RepairNode_2 is marked BLOCKED and never executes."""
    planner = RemediationPlanner()
    diag = DiagnosticResult(
        problem_id="prob_dns_2",
        domain=ProblemDomain.NETWORK,
        evidence=[],
        identified_root_causes=["DNS name resolution failure"],
        confirmed_hypotheses=["DNS name resolution failure"],
        refuted_hypotheses=[],
        can_proceed_to_repair=True,
        summary="DNS failure isolated",
    )
    plan = planner.plan_remediation(diag)
    dag = plan.dag

    executed_commands = []

    def mock_execute(self, action):
        executed_commands.append(action.target)
        return False  # Simulate Node 1 failing

    monkeypatch.setattr(ExecuteSystemCommand, "execute", mock_execute)

    mm = MemoryManager()
    verifier = VerificationEngine(mm)
    fsm = ExecutionFSM(mm, verifier)

    success = fsm.start(dag)
    assert success is False
    assert dag.nodes["RepairNode_1"].status == ExecutionStatus.FAILED
    assert dag.nodes["RepairNode_2"].status == ExecutionStatus.BLOCKED
    assert "netsh int ip reset" not in executed_commands


@pytest.mark.unit
def test_edge_9_cancellation_while_waiting_for_focus():
    """Triggering EmergencyStop while waiting for focus immediately raises EmergencyStopError."""
    stop = EmergencyStop.get_instance()
    stop.reset()
    wm = WindowsWindowManager()
    try:
        stop.trigger()
        with pytest.raises(EmergencyStopError):
            wm.wait_for_window_ready("Notepad", timeout=2.0)
    finally:
        stop.reset()


@pytest.mark.unit
def test_priority_5_browser_automation_failsafe_true():
    """Verify test_browser_automation.py preserves pyautogui.FAILSAFE = True."""
    test_file = Path(__file__).resolve().parents[2] / "test_browser_automation.py"
    content = test_file.read_text(encoding="utf-8")
    assert "pyautogui.FAILSAFE = False" not in content
    assert "pyautogui.FAILSAFE = True" in content

