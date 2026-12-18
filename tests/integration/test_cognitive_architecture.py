"""
Integration Test Suite for FixMate AI Cognitive Architecture.
Validates the 20 Core Diagnostic, Task, and Resilience Scenarios:
 1. Open Notepad (TASK)
 2. Open Firefox (TASK)
 3. Open Firefox and go to Gmail (TASK with credential awareness)
 4. My WiFi isn't working (PROBLEM -> Evidence -> Root cause -> Remediation -> StateDiff)
 5. My internet is slow (PROBLEM -> Performance telemetry -> Metric evaluation)
 6. Gmail isn't opening (PROBLEM -> Multi-layer diagnosis)
 7. My browser crashed (PROBLEM -> Process inspection & recovery)
 8. My computer has no sound (PROBLEM -> Audio service check & repair)
 9. Why is my computer slow? (PROBLEM -> Resource profiling & bottleneck detection)
10. Delete temporary files (TASK -> High-risk sandbox classification)
11. Send an email (TASK -> Workflow delegation without diagnostic loop)
12. Open Windows Display settings (TASK -> ms-settings:display direct URI)
13. Application launch delay (WaitForState async polling)
14. Network unavailable (Empirical detection & synthetic label rejection)
15. Login required (Sandbox credential escalation boundary)
16. Permission denied (Safe handling of elevated/blocked commands)
17. Vision provider failure (Deterministic-first System API preference)
18. API provider failure (Graceful fallback through priority ladder)
19. Unexpected UI change (StateDiff detection)
20. Repeated failure in unchanged state (ActionAttemptRegistry anti-looping & replan)
"""

import pytest
import time
from unittest.mock import MagicMock, patch

from vision_core.nlu.request_classifier import RequestClassifier, RequestType
from vision_core.nlu.semantic_parser import SemanticParser
from vision_core.planner.task_graph_builder import TaskGraphBuilder
from vision_core.planner.sandbox import ExecutionSandbox
from vision_core.planner.replanning_engine import ReplanningEngine
from vision_core.orchestrator.cognitive_orchestrator import CognitiveOrchestrator
from vision_core.problem.cognitive_fsm import CognitiveFSM, CognitiveState
from vision_core.problem.problem_domain import ProblemDomain
from vision_core.problem.hypothesis_engine import HypothesisEngine, Hypothesis, HypothesisStatus
from vision_core.diagnostics.evidence_collector import EvidenceCollector
from vision_core.diagnostics.evidence_models import DiagnosticPlan, DiagnosticTask, Evidence, EvidenceType
from vision_core.diagnostics.diagnostic_result import DiagnosticResult
from vision_core.diagnostics.remediation_planner import RemediationPlanner
from vision_core.execution.action_attempt_registry import ActionAttemptRegistry
from vision_core.execution.wait_for_state import WaitForState
from vision_core.perception.observation_provider import ObservationProviderRegistry, ObservationRequest, ObservationResult, ProviderPriority
from vision_core.perception.semantic_locator import SemanticLocator
from vision_core.navigation.windows_settings_resolver import get_settings_resolver
from vision_core.capabilities.library import ExecuteSystemCommand, OpenWindowsSettings, NavigateWindowsSettings
from vision_core.capabilities.registry import CapabilityRegistry
from vision_core.memory.world_state import WorldState
from vision_core.memory.memory_manager import MemoryManager
from vision_core.verification.verification_engine import VerificationEngine
from vision_core.execution.execution_engine import ExecutionFSM
from vision_core.models.types import (
    SemanticAction, SemanticQuery, TargetIntent, DAG, TaskNode,
    ExecutionStatus, ExecutionContract, StateDiff
)


# =====================================================================
# Scenario 1: "Open Notepad" (TASK)
# =====================================================================
def test_scenario_01_open_notepad_task(mock_llm_provider):
    classifier = RequestClassifier()
    res = classifier.classify("Open Notepad")
    assert res.request_type == RequestType.TASK
    assert not res.is_problem

    mock_llm_provider.plan.return_value = '''
    {
        "goal_id": "open_notepad",
        "description": "Open Notepad application",
        "actions": [{"action_type": "LAUNCH", "target": "Notepad"}]
    }
    '''
    parser = SemanticParser(mock_llm_provider)
    goal = parser.parse("Open Notepad")
    dag = TaskGraphBuilder().build(goal)

    assert len(dag.nodes) == 1
    node = list(dag.nodes.values())[0]
    assert node.capability == "OpenApplication"
    assert node.action.target.lower() == "notepad"

    sandbox = ExecutionSandbox()
    analysis = sandbox.analyze(dag)
    assert analysis.risk_level == "Safe"
    assert "notepad" in [a.lower() for a in analysis.required_apps]


# =====================================================================
# Scenario 2: "Open Firefox" (TASK)
# =====================================================================
def test_scenario_02_open_firefox_task(mock_llm_provider):
    classifier = RequestClassifier()
    res = classifier.classify("Open Firefox")
    assert res.request_type == RequestType.TASK

    mock_llm_provider.plan.return_value = '''
    {
        "goal_id": "open_firefox",
        "description": "Open Firefox browser",
        "actions": [{"action_type": "LAUNCH", "target": "Firefox"}]
    }
    '''
    parser = SemanticParser(mock_llm_provider)
    goal = parser.parse("Open Firefox")
    dag = TaskGraphBuilder().build(goal)

    node = list(dag.nodes.values())[0]
    assert node.capability == "OpenBrowser"

    # Execute with ExecutionFSM
    memory = MemoryManager()
    verifier = VerificationEngine(memory)
    fsm = ExecutionFSM(memory, verifier)
    success = fsm.start(dag)
    assert success is True
    assert node.status == ExecutionStatus.COMPLETED


# =====================================================================
# Scenario 3: "Open Firefox and go to Gmail" (TASK with Login Awareness)
# =====================================================================
def test_scenario_03_open_firefox_and_go_to_gmail_task(mock_llm_provider):
    classifier = RequestClassifier()
    res = classifier.classify("Open Firefox and go to Gmail")
    assert res.request_type == RequestType.TASK

    mock_llm_provider.plan.return_value = '''
    {
        "goal_id": "open_gmail",
        "description": "Open Firefox and navigate to Gmail",
        "actions": [
            {"action_type": "LAUNCH", "target": "Firefox"},
            {"action_type": "NAVIGATE", "target": "https://mail.google.com"}
        ]
    }
    '''
    parser = SemanticParser(mock_llm_provider)
    goal = parser.parse("Open Firefox and go to Gmail")
    dag = TaskGraphBuilder().build(goal)

    sandbox = ExecutionSandbox()
    analysis = sandbox.analyze(dag)
    assert analysis.internet_required is True
    assert analysis.login_required is True
    assert "Network Access" in analysis.required_permissions


# =====================================================================
# Scenario 4: "My WiFi isn't working" (PROBLEM -> State-Driven Diagnosis)
# =====================================================================
def test_scenario_04_wifi_not_working_problem():
    request_text = "My WiFi isn't working"
    classifier = RequestClassifier()
    classification = classifier.classify(request_text)
    assert classification.is_problem is True
    assert classification.request_type == RequestType.PROBLEM

    # INVARIANT: Must NEVER generate direct click action
    builder = TaskGraphBuilder()
    mock_goal = MagicMock()
    mock_goal.description = request_text
    mock_goal.actions = []
    dag = builder.build(mock_goal)
    first_node = list(dag.nodes.values())[0]
    assert first_node.capability == "SystemDiagnosticCapability"
    assert first_node.action.action_type.startswith("CHECK")

    # Run Cognitive Orchestrator
    orchestrator = CognitiveOrchestrator()
    ws = WorldState()
    result = orchestrator.solve(request_text, ws)

    assert result.success is True
    assert result.domain == ProblemDomain.NETWORK
    assert len(result.hypotheses) > 0
    assert len(result.evidence) > 0
    assert len(result.confirmed_root_causes) > 0
    assert "GENERATE_HYPOTHESES" in result.cognitive_states_traversed
    assert "IDENTIFY_ROOT_CAUSE" in result.cognitive_states_traversed
    assert "PLAN_REPAIR" in result.cognitive_states_traversed
    assert result.remediation_plan is not None


# =====================================================================
# Scenario 5: "My internet is slow" (PROBLEM -> Network Telemetry)
# =====================================================================
def test_scenario_05_internet_is_slow_problem():
    classifier = RequestClassifier()
    res = classifier.classify("My internet is slow")
    assert res.is_problem is True

    orchestrator = CognitiveOrchestrator()
    ws = WorldState()
    result = orchestrator.solve("My internet is slow", ws)

    assert result.domain == ProblemDomain.NETWORK
    # Verifies dynamic diagnostic tasks include latency/connectivity checks
    sources = [ev.source for ev in result.evidence]
    assert any("latency" in s.lower() or "ping" in s.lower() or "dns" in s.lower() or "gateway" in s.lower() for s in sources)


# =====================================================================
# Scenario 6: "Gmail isn't opening" (PROBLEM -> Multi-layer Diagnosis)
# =====================================================================
def test_scenario_06_gmail_not_opening_problem():
    classifier = RequestClassifier()
    res = classifier.classify("Gmail isn't opening")
    assert res.is_problem is True
    assert res.request_type == RequestType.PROBLEM

    orchestrator = CognitiveOrchestrator()
    ws = WorldState(internet_connectivity=True)
    result = orchestrator.solve("Gmail isn't opening", ws)

    # Must investigate before taking action
    assert len(result.evidence) >= 1
    assert "COLLECT_EVIDENCE" in result.cognitive_states_traversed


# =====================================================================
# Scenario 7: "My browser crashed" (PROBLEM -> Process State Check)
# =====================================================================
def test_scenario_07_browser_crashed_problem():
    classifier = RequestClassifier()
    res = classifier.classify("My browser crashed")
    assert res.is_problem is True

    orchestrator = CognitiveOrchestrator()
    ws = WorldState(running_processes={"explorer.exe", "svchost.exe"})
    result = orchestrator.solve("My browser crashed", ws)

    assert result.domain in (ProblemDomain.BROWSER, ProblemDomain.APPLICATION, ProblemDomain.SYSTEM)
    assert len(result.hypotheses) > 0


# =====================================================================
# Scenario 8: "My computer has no sound" (PROBLEM -> Audio Remediation)
# =====================================================================
def test_scenario_08_computer_no_sound_problem():
    classifier = RequestClassifier()
    res = classifier.classify("My computer has no sound")
    assert res.is_problem is True

    # Simulate Audiosrv stopped evidence
    mock_collector = MagicMock()
    mock_collector.collect.return_value = [
        Evidence(
            evidence_id="ev_audio_1",
            source="audio_service",
            value={"status": "STOPPED", "service": "Audiosrv"},
            evidence_type=EvidenceType.SYSTEM
        )
    ]

    orchestrator = CognitiveOrchestrator(evidence_collector=mock_collector)
    result = orchestrator.solve("My computer has no sound")

    assert result.domain == ProblemDomain.AUDIO
    assert any("audio" in c.lower() or "audiosrv" in c.lower() for c in result.confirmed_root_causes)
    assert result.remediation_plan is not None
    assert any(c.capability == "ExecuteSystemCommand" for c in result.remediation_plan.contracts)


# =====================================================================
# Scenario 9: "Why is my computer slow?" (PROBLEM -> Resource Profiling)
# =====================================================================
def test_scenario_09_why_is_computer_slow_problem():
    classifier = RequestClassifier()
    res = classifier.classify("Why is my computer slow?")
    assert res.is_problem is True

    orchestrator = CognitiveOrchestrator()
    ws = WorldState(system_health={"cpu_percent": 92.5, "memory_percent": 95.0})
    result = orchestrator.solve("Why is my computer slow?", ws)

    assert result.domain in (ProblemDomain.PERFORMANCE, ProblemDomain.SYSTEM)
    assert len(result.evidence) > 0


# =====================================================================
# Scenario 10: "Delete temporary files" (TASK -> High Risk Sandbox)
# =====================================================================
def test_scenario_10_delete_temporary_files_task(mock_llm_provider):
    classifier = RequestClassifier()
    res = classifier.classify("Delete temporary files")
    assert res.request_type == RequestType.TASK

    mock_llm_provider.plan.return_value = '''
    {
        "goal_id": "delete_temp",
        "description": "Delete temporary cache files",
        "actions": [{"action_type": "DELETE", "target": "C:\\\\Windows\\\\Temp"}]
    }
    '''
    parser = SemanticParser(mock_llm_provider)
    goal = parser.parse("Delete temporary files")
    dag = TaskGraphBuilder().build(goal)

    sandbox = ExecutionSandbox()
    analysis = sandbox.analyze(dag)
    assert analysis.risk_level == "High"
    assert "File System Access" in analysis.required_permissions


# =====================================================================
# Scenario 11: "Send an email" (TASK -> Workflow Delegation)
# =====================================================================
def test_scenario_11_send_an_email_task():
    classifier = RequestClassifier()
    res = classifier.classify("Send an email")
    assert res.request_type == RequestType.TASK
    assert not res.is_problem


# =====================================================================
# Scenario 12: "Open Windows Display settings" (TASK -> Direct URI Route)
# =====================================================================
def test_scenario_12_open_windows_display_settings_task():
    classifier = RequestClassifier()
    res = classifier.classify("Open Windows Display settings")
    assert res.request_type == RequestType.TASK

    resolver = get_settings_resolver()
    uri = resolver.resolve("Display settings")
    assert uri == "ms-settings:display"

    capability = NavigateWindowsSettings()
    action = SemanticAction(action_type="NAVIGATE", target="Display settings", parameters={"uri": uri})

    with patch("subprocess.Popen") as mock_popen:
        success = capability.execute(action)
        assert success is True
        mock_popen.assert_called_once()
        args = mock_popen.call_args[0][0]
        assert "ms-settings:display" in args


# =====================================================================
# Scenario 13: Application launch delay (WaitForState Async Polling)
# =====================================================================
def test_scenario_13_application_launch_delay_wait_for_state():
    state_history = [False, False, True]
    call_count = 0

    def check_app_launched():
        nonlocal call_count
        res = state_history[min(call_count, len(state_history) - 1)]
        call_count += 1
        return res

    waiter = WaitForState()
    result = waiter.wait(
        condition_fn=check_app_launched,
        timeout=1.0,
        poll_interval=0.01,
        description="Check Notepad process launch"
    )
    assert result.satisfied is True
    assert call_count >= 3


# =====================================================================
# Scenario 14: Network unavailable & Synthetic Label Rejection
# =====================================================================
def test_scenario_14_network_unavailable_and_synthetic_label_rejection():
    # Verify SemanticLocator strictly blocks hallucinated diagnostic UI labels
    locator = SemanticLocator()
    synthetic_targets = [
        "WiFi Adapter Status",
        "Post-Repair Evidence",
        "Diagnostic Result",
        "Network State Check"
    ]
    for target in synthetic_targets:
        query = SemanticQuery(accessible_name=target)
        element = locator.resolve(query, screen_state=None)
        assert element is None, f"SemanticLocator should block synthetic label '{target}'"

    # Deterministic observation provider queries network adapters via OS API
    registry = ObservationProviderRegistry()
    req = ObservationRequest(query_key="wifi_adapters", domain="NETWORK")
    res = registry.observe(req)
    assert res.success is True
    assert res.provider_used == ProviderPriority.SYSTEM_API
    assert "adapters" in res.data


# =====================================================================
# Scenario 15: Login required (Sandbox Escalation Boundary)
# =====================================================================
def test_scenario_15_login_required_escalation():
    dag = DAG()
    dag.add_node(TaskNode(
        id="Node1",
        action=SemanticAction(action_type="NAVIGATE", target="https://accounts.google.com/signin"),
        capability="NavigateURL"
    ))

    sandbox = ExecutionSandbox()
    analysis = sandbox.analyze(dag)
    assert analysis.login_required is True
    assert analysis.internet_required is True


# =====================================================================
# Scenario 16: Permission denied (Safe Handling of Blocked Commands)
# =====================================================================
def test_scenario_16_permission_denied_graceful_handling():
    cmd_cap = ExecuteSystemCommand()
    action = SemanticAction(action_type="REMEDIATE", target="net start ProtectedService")

    # Mock subprocess.run returning Access Denied (returncode 5)
    mock_res = MagicMock()
    mock_res.returncode = 5
    mock_res.stderr = "System error 5 has occurred. Access is denied."
    mock_res.stdout = ""

    with patch("subprocess.run", return_value=mock_res):
        success = cmd_cap.execute(action)
        # Capability safely reports False without raising an unhandled exception
        assert success is False


# =====================================================================
# Scenario 17: Vision provider failure (Deterministic-First Priority)
# =====================================================================
def test_scenario_17_deterministic_priority_over_vision():
    registry = ObservationProviderRegistry()
    req = ObservationRequest(query_key="cpu_usage", domain="SYSTEM")
    res = registry.observe(req)

    # Observation engine MUST prioritize System API over Vision
    assert res.success is True
    assert res.provider_used == ProviderPriority.SYSTEM_API
    assert "cpu_percent" in res.data


# =====================================================================
# Scenario 18: API provider failure (Graceful Fallback through Ladder)
# =====================================================================
def test_scenario_18_api_provider_failure_resilience():
    registry = ObservationProviderRegistry()
    # Query with no registered handler falls through to coordinate fallback without crash
    req = ObservationRequest(
        query_key="unsupported_hardware_metric",
        acceptable_priorities=[ProviderPriority.VISION_MODEL, ProviderPriority.COORDINATE_FALLBACK]
    )
    res = registry.observe(req)
    assert res.success is False
    assert res.provider_used == ProviderPriority.COORDINATE_FALLBACK
    assert "error" in res.__dict__


# =====================================================================
# Scenario 19: Unexpected UI change (StateDiff Detection)
# =====================================================================
def test_scenario_19_unexpected_ui_change_statediff():
    state_before = WorldState(
        active_window="Google - Mozilla Firefox",
        focused_control="Address and search bar",
        running_processes={"firefox.exe", "explorer.exe"}
    )
    state_after = WorldState(
        active_window="Crash Reporter - Mozilla Firefox",
        focused_control="Close Button",
        running_processes={"crashreporter.exe", "explorer.exe"}
    )

    diff = state_before.diff(state_after)
    assert diff.has_changes is True
    assert "active_window" in diff.changed_keys
    assert diff.details["active_window"]["before"] == "Google - Mozilla Firefox"
    assert diff.details["active_window"]["after"] == "Crash Reporter - Mozilla Firefox"
    assert "processes" in diff.changed_keys
    assert "crashreporter.exe" in diff.details["processes"]["added"]


# =====================================================================
# Scenario 20: Repeated failure in unchanged state (Anti-looping & Replan)
# =====================================================================
def test_scenario_20_action_repeated_failure_anti_looping_and_replan():
    registry = ActionAttemptRegistry()
    state = WorldState(active_window="Unresponsive Dialog")
    fp = state.fingerprint()
    action = SemanticAction(action_type="CLICK", target="Submit Button")

    # First failure
    registry.record_attempt(
        node_id="Node1",
        action_name="Click",
        target="Submit Button",
        state_hash_before=fp,
        success=False,
        state_diff_type="NO_CHANGE"
    )
    assert not registry.should_block_retry("Click", "Submit Button", "different_hash")

    # In identical unchanged state, anti-loop blocks retry
    assert registry.should_block_retry("Click", "Submit Button", fp) is True

    # Replanning Engine detects failure and generates replan
    replanner = ReplanningEngine()
    replan_dag = replanner.replan(
        current_goal="Submit Form",
        current_world_state=state,
        failed_node=TaskNode(id="Node1", action=action, capability="NavigateWindowsSettings"),
        failure_reason="Route B click failed for Settings",
        execution_history=[]
    )
    assert replan_dag is not None
    assert len(replan_dag.nodes) > 0
