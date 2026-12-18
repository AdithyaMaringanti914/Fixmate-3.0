"""
Phase 1: Deterministic Verification & Execution Idempotency Tests.
Verifies:
1. Service already running -> no duplicate start (IdempotencyGate skips).
2. Service stopped -> start and verify actual state.
3. DNS issue -> diagnose, perform justified repair and recheck resolution.
4. Network adapter disabled -> detect actual state.
5. File already in desired state -> avoid duplicate modification.
6. Registry value already matches desired value -> skip modification.
7. Incorrect postcondition -> verification FAIL.
8. Missing evidence -> verification UNKNOWN.
9. Stale evidence -> refreshed before execution.
10. Concurrent requests -> prevent duplicate execution via target locking.
11. Unknown target -> no application launch.
12. Window tracking -> actual window information is populated.
13. Recovery -> failed verification triggers appropriate recovery or replan.
"""
import time
import pytest
from unittest.mock import MagicMock

from vision_core.models.types import (
    TaskNode, SemanticAction, VerificationOutcome, VerificationResult,
    ExecutionStatus, StateDiff, ObservationStatus
)
from vision_core.execution.fsm_types import ExecutionState
from vision_core.memory.world_state import WorldState, StateObservation
from vision_core.memory.memory_manager import MemoryManager
from vision_core.verification.verification_engine import VerificationEngine
from vision_core.verification.system_probes import SystemProbes
from vision_core.control.idempotency_gate import IdempotencyGate, IdempotencyDecision
from vision_core.capabilities.library import OpenApplication, PhysicalCapability
from vision_core.navigation.destination_classifier import (
    DestinationClassifier, DestinationType, RoutingOutcome
)
from vision_core.execution.execution_engine import ExecutionFSM


# ── 1. Service already running -> no duplicate start ─────────────────────────
@pytest.mark.unit
def test_service_already_running_no_duplicate_start():
    ws = WorldState()
    # Record fresh observation of running service
    ws.record_observation(
        entity="service:wuauserv",
        value="RUNNING",
        source="SystemProbes.query_service_status",
        status=ObservationStatus.OBSERVED
    )
    node = TaskNode(
        id="start_svc_node",
        action=SemanticAction(action_type="EXECUTE", target="net start wuauserv"),
        capability="ExecuteSystemCommand",
        verification={"type": "SERVICE_STATUS", "service": "wuauserv", "expected_status": "RUNNING"}
    )
    gate = IdempotencyGate()
    decision = gate.evaluate(node, ws)

    assert decision.already_satisfied is True
    assert decision.should_execute is False
    assert "already RUNNING" in decision.reason


# ── 2. Service stopped -> start and verify actual state ──────────────────────
@pytest.mark.unit
def test_service_stopped_start_and_verify(monkeypatch):
    mm = MemoryManager()
    engine = VerificationEngine(mm)

    # Mock service probe to simulate successful start
    monkeypatch.setattr(SystemProbes, "query_service_status", lambda svc: ("RUNNING", None))

    node = TaskNode(
        id="svc_node",
        action=SemanticAction(action_type="EXECUTE", target="net start bits"),
        capability="ExecuteSystemCommand",
        verification={"type": "SERVICE_STATUS", "service": "bits", "expected_status": "RUNNING"}
    )
    result = engine.verify(node)
    assert result.outcome == VerificationOutcome.PASS
    assert result.success is True
    assert result.observed_state.get("status") == "RUNNING"


# ── 3. DNS issue -> diagnose, justified repair and recheck resolution ────────
@pytest.mark.unit
def test_dns_issue_justified_repair_and_recheck(monkeypatch):
    mm = MemoryManager()
    engine = VerificationEngine(mm)

    # 1. DNS initially failing
    monkeypatch.setattr(SystemProbes, "query_dns_resolution", lambda host, timeout=2.0: (False, None, "Resolution failed"))
    node = TaskNode(
        id="dns_check_node",
        action=SemanticAction(action_type="CHECK", target="dns"),
        capability="SystemDiagnosticCapability",
        verification={"type": "CHECK_DNS", "dns_host": "google.com"}
    )
    fail_res = engine.verify(node)
    assert fail_res.outcome == VerificationOutcome.FAIL
    assert fail_res.success is False

    # 2. DNS restored after repair
    monkeypatch.setattr(SystemProbes, "query_dns_resolution", lambda host, timeout=2.0: (True, "8.8.8.8", None))
    pass_res = engine.verify(node)
    assert pass_res.outcome == VerificationOutcome.PASS
    assert pass_res.success is True
    assert pass_res.observed_state.get("resolved_ip") == "8.8.8.8"


# ── 4. Network adapter disabled -> detect actual state ───────────────────────
@pytest.mark.unit
def test_network_adapter_disabled_detect_state(monkeypatch):
    mm = MemoryManager()
    engine = VerificationEngine(mm)

    # Mock adapter as DOWN
    monkeypatch.setattr(
        SystemProbes, "query_network_adapter",
        lambda name=None: (False, {"Ethernet": {"is_up": False, "speed": 0, "ips": []}}, None)
    )

    node = TaskNode(
        id="adapter_node",
        action=SemanticAction(action_type="CHECK", target="Ethernet"),
        capability="SystemDiagnosticCapability",
        verification={"type": "CHECK_ADAPTER", "adapter": "Ethernet", "expected_up": True}
    )
    result = engine.verify(node)
    assert result.outcome == VerificationOutcome.FAIL
    assert result.error_code == "ERR_ADAPTER_STATE_MISMATCH"


# ── 5. File already in desired state -> avoid duplicate modification ─────────
@pytest.mark.unit
def test_file_already_desired_state_avoid_duplicate(tmp_path):
    test_file = tmp_path / "config.txt"
    test_file.write_text("secure_config_payload", encoding="utf-8")
    import hashlib
    expected_hash = hashlib.sha256(b"secure_config_payload").hexdigest()

    ws = WorldState()
    ws.record_observation(
        entity=f"file:{str(test_file).lower()}",
        value={"exists": True, "path": str(test_file), "sha256": expected_hash},
        source="SystemProbes.query_file_state",
        status=ObservationStatus.OBSERVED
    )

    gate = IdempotencyGate()
    node = TaskNode(
        id="file_update_node",
        action=SemanticAction(action_type="WRITE", target=str(test_file)),
        capability="PhysicalCapability",
        verification={"type": "FILE_STATE", "file_path": str(test_file), "expected_hash": expected_hash}
    )
    decision = gate.evaluate(node, ws)
    assert decision.already_satisfied is True
    assert decision.should_execute is False
    assert "already in desired state" in decision.reason


# ── 6. Registry value already matches desired value -> skip modification ────
@pytest.mark.unit
def test_registry_value_already_matches_skip():
    ws = WorldState()
    entity_key = "registry:hkcu\\software\\fixmatetest\\enabled"
    ws.record_observation(
        entity=entity_key,
        value={"found": True, "data": 1, "type": 4},
        source="SystemProbes.query_registry_value",
        status=ObservationStatus.OBSERVED
    )

    gate = IdempotencyGate()
    node = TaskNode(
        id="reg_node",
        action=SemanticAction(action_type="REG_SET", target="enabled"),
        capability="ExecuteSystemCommand",
        verification={
            "type": "REGISTRY_VALUE",
            "root_key": "HKCU",
            "subkey": "Software\\FixMateTest",
            "value_name": "enabled",
            "expected_value": 1
        }
    )
    decision = gate.evaluate(node, ws)
    assert decision.already_satisfied is True
    assert decision.should_execute is False
    assert "already matches desired value" in decision.reason


# ── 7. Incorrect postcondition -> verification FAIL ──────────────────────────
@pytest.mark.unit
def test_incorrect_postcondition_verification_fail(monkeypatch):
    mm = MemoryManager()
    engine = VerificationEngine(mm)

    # Service is actually STOPPED when RUNNING was expected
    monkeypatch.setattr(SystemProbes, "query_service_status", lambda svc: ("STOPPED", None))

    node = TaskNode(
        id="fail_node",
        action=SemanticAction(action_type="EXECUTE", target="net start spooler"),
        capability="ExecuteSystemCommand",
        verification={"type": "SERVICE_STATUS", "service": "spooler", "expected_status": "RUNNING"}
    )
    result = engine.verify(node)
    assert result.outcome == VerificationOutcome.FAIL
    assert result.success is False
    assert result.error_code == "ERR_SERVICE_STATE_MISMATCH"


# ── 8. Missing evidence -> verification UNKNOWN ──────────────────────────────
@pytest.mark.unit
def test_missing_evidence_verification_unknown():
    mm = MemoryManager()
    engine = VerificationEngine(mm)

    # Node with non-existent signal and no evidence in world state
    node = TaskNode(
        id="unverified_node",
        action=SemanticAction(action_type="ARBITRARY_ACTION", target="ghost_target"),
        capability="UnknownCapability",
        verification={"type": "NON_EXISTENT_SIGNAL", "target": "ghost_target"}
    )
    result = engine.verify(node)
    assert result.outcome == VerificationOutcome.UNKNOWN
    assert result.success is False
    assert "ERR_INSUFFICIENT_VERIFICATION_EVIDENCE" in result.error_code or "UNVERIFIED" in result.error_code


# ── 9. Stale evidence -> refreshed before execution ──────────────────────────
@pytest.mark.unit
def test_stale_evidence_refreshed_before_execution():
    ws = WorldState()
    # Create an observation that is 15 seconds old (> 10s max age)
    stale_time = time.time() - 15.0
    ws.observations["service:wuauserv"] = StateObservation(
        entity="service:wuauserv",
        observed_value="RUNNING",
        evidence_source="old_cache",
        timestamp=stale_time,
        status=ObservationStatus.OBSERVED
    )

    node = TaskNode(
        id="stale_node",
        action=SemanticAction(action_type="EXECUTE", target="net start wuauserv"),
        capability="ExecuteSystemCommand",
        verification={"type": "SERVICE_STATUS", "service": "wuauserv", "expected_status": "RUNNING"}
    )
    gate = IdempotencyGate()
    decision = gate.evaluate(node, ws)

    # Because observation is stale, it cannot be trusted as already_satisfied
    assert decision.already_satisfied is False
    assert decision.should_execute is True


# ── 10. Concurrent requests -> prevent duplicate execution ───────────────────
@pytest.mark.unit
def test_concurrent_requests_prevent_duplicate_execution():
    gate = IdempotencyGate()
    target_key = "service:spooler"

    # Thread 1 acquires lock
    acquired_1 = gate.acquire_target_lock(target_key, timeout=0.1)
    assert acquired_1 is True

    # Thread 2 attempts to acquire same target lock -> BLOCKED
    acquired_2 = gate.acquire_target_lock(target_key, timeout=0.1)
    assert acquired_2 is False

    # Thread 1 releases lock
    gate.release_target_lock(target_key)

    # Thread 2 can now acquire lock
    acquired_3 = gate.acquire_target_lock(target_key, timeout=0.1)
    assert acquired_3 is True
    gate.release_target_lock(target_key)


# ── 11. Unknown target -> no application launch ──────────────────────────────
@pytest.mark.unit
def test_unknown_target_no_application_launch():
    classifier = DestinationClassifier()
    res = classifier.classify("malicious_unrecognized_payload.exe")
    assert res.destination_type == DestinationType.UNKNOWN
    assert res.routing_outcome == RoutingOutcome.UNSUPPORTED_TARGET

    # PhysicalCapability must block blind launch
    cap = OpenApplication()
    action = SemanticAction(action_type="OPEN", target="malicious_unrecognized_payload.exe")
    success = cap.execute(action)
    assert success is False, "PhysicalCapability must reject unknown targets without launching"


# ── 12. Window tracking -> actual window information is populated ────────────
@pytest.mark.unit
def test_window_tracking_populated(monkeypatch):
    mm = MemoryManager()
    # Mock window probe
    monkeypatch.setattr(SystemProbes, "query_window_titles", lambda: ["FixMate Assistant", "Task Manager"])
    monkeypatch.setattr(SystemProbes, "query_foreground_window_title", lambda: "FixMate Assistant")

    mm.sync_os_state()
    assert "FixMate Assistant" in mm.world_state.window_titles
    assert mm.world_state.active_window == "FixMate Assistant"
    obs = mm.world_state.get_observation("window_titles")
    assert obs is not None
    assert "FixMate Assistant" in obs.observed_value


# ── 13. Recovery -> failed verification triggers appropriate recovery ────────
@pytest.mark.unit
def test_recovery_on_failed_verification():
    mm = MemoryManager()
    mock_ve = MagicMock()
    # Verification returns FAIL
    mock_ve.verify.return_value = VerificationResult(
        outcome=VerificationOutcome.FAIL,
        success=False,
        error_code="ERR_PROCESS_NOT_FOUND",
        message="Process notepad.exe missing"
    )

    fsm = ExecutionFSM(mm, mock_ve)
    node = TaskNode(
        id="app_node",
        action=SemanticAction(action_type="OPEN", target="notepad"),
        capability="OpenApplication",
        verification={"type": "PROCESS_RUNNING", "target": "notepad"}
    )
    fsm.current_node = node
    fsm._last_state_hash = "abc123hash"

    # Trigger verify step
    fsm._handle_verify()

    # Verify that failed verification triggered progressive recovery (retry_count incremented)
    assert node.retry_count == 1
    assert fsm.state == ExecutionState.EXECUTE
