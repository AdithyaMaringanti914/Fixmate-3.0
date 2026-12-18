import json
import pytest
from unittest.mock import MagicMock, patch

from agent.loop import AgenticDiagnoseAndFixLoop
from agent.llm import LLMClient
from agent.models import (
    DiagnosisResponse,
    Finding,
    PlanStep,
    RootCauseHypothesis,
    VerificationResponse,
)
from agent.safety import SafetyPolicyEnforcer


class MockLLMProvider:
    """Mock LLM provider for deterministic offline testing."""
    def __init__(self, diagnose_response: dict, verify_response: dict):
        self.diag_resp = diagnose_response
        self.ver_resp = verify_response
        self.call_count = 0

    def chat(self, messages):
        self.call_count += 1
        prompt = messages[-1]["content"].lower()
        if "action taken" in prompt or "determine if expected outcome" in prompt:
            return json.dumps(self.ver_resp)
        return json.dumps(self.diag_resp)

    def plan(self, prompt):
        return self.chat([{"role": "user", "content": prompt}])


def test_intake_and_classification():
    llm = LLMClient()
    cat_net, is_direct1 = llm.classify_intent("Wi-Fi not working")
    assert cat_net == "network"
    assert is_direct1 is False

    cat_perf, is_direct2 = llm.classify_intent("my PC is slow and freezing")
    assert cat_perf == "performance"
    assert is_direct2 is False

    cat_audio, is_direct3 = llm.classify_intent("no sound coming from speakers")
    assert cat_audio == "audio"
    assert is_direct3 is False

    cat_np, is_direct4 = llm.classify_intent("open Notepad")
    assert is_direct4 is True


def test_typo_input_laggging():
    """Verify that typo inputs like 'laggging' classify to performance and do not fail with 'please clarify'."""
    llm = LLMClient()
    cat, is_direct = llm.classify_intent("my pc is laggging so bad")
    assert cat == "performance"
    assert is_direct is False


def test_dry_run_mode():
    """Verify dry-run mode returns the plan without executing any actions."""
    mock_diag = {
        "findings": [{"evidence": "High RAM usage at 92%", "meaning": "Memory pressure"}],
        "root_cause_hypotheses": [{"cause": "Memory leak", "confidence": 0.85}],
        "needs_more_evidence": False,
        "extra_checks": [],
        "plan": [
            {"step_id": 1, "action": "run_powershell", "args": {"script_id": "clear_temp"}, "expected_outcome": "Temp cache cleared", "risk": "low", "rollback": ""}
        ]
    }
    mock_ver = {
        "outcome_verified": True,
        "issue_resolved": True,
        "confidence": 0.9,
        "observation": "Memory pressure alleviated",
        "recommended_next_phase": "FINISH"
    }

    mock_provider = MockLLMProvider(mock_diag, mock_ver)
    llm_client = LLMClient(provider=mock_provider)

    events = []
    loop = AgenticDiagnoseAndFixLoop(
        llm_client=llm_client,
        dry_run=True,
        event_listener=lambda ev: events.append(ev),
    )

    with patch("agent.loop.collect_evidence_for_category") as mock_collect:
        mock_collect.return_value = ({"ram": {"percent": 92}}, None)
        report = loop.run("Computer is running very slow")

    assert report.status == "PARTIALLY_RESOLVED"
    assert len(report.actions_taken) == 1
    assert any(ev["phase"] == "DRY_RUN" for ev in events)


def test_pc_is_lagging_flow():
    """Scenario 1: 'PC is lagging' -> finds high CPU -> terminates process -> verifies -> RESOLVED."""
    mock_diag = {
        "findings": [{"evidence": "Runaway process consumes 85% CPU", "meaning": "Process runaway"}],
        "root_cause_hypotheses": [{"cause": "Runaway process test_miner.exe", "confidence": 0.92}],
        "needs_more_evidence": False,
        "extra_checks": [],
        "plan": [
            {"step_id": 1, "action": "run_powershell", "args": {"script_id": "kill_process", "name": "test_miner.exe"}, "expected_outcome": "Terminated runaway process", "risk": "medium", "rollback": ""}
        ]
    }
    mock_ver = {
        "outcome_verified": True,
        "issue_resolved": True,
        "confidence": 0.95,
        "observation": "CPU utilization stabilized under 25%",
        "recommended_next_phase": "FINISH"
    }

    mock_provider = MockLLMProvider(mock_diag, mock_ver)
    llm_client = LLMClient(provider=mock_provider)

    loop = AgenticDiagnoseAndFixLoop(llm_client=llm_client, max_iterations=3)
    loop.safety.medium_cancel_window_sec = 0

    with patch("agent.loop.collect_evidence_for_category") as mock_collect, \
         patch("agent.actions.powershell_scripts.subprocess.run") as mock_sub:
        mock_collect.return_value = ({
            "performance": {"cpu_percent": 89, "top_processes": [{"name": "test_miner.exe", "cpu_percent": 85}]}
        }, None)
        mock_sub.return_value = MagicMock(returncode=0, stdout="SUCCESS: Sent termination signal to process 'test_miner.exe'.", stderr="")
        report = loop.run("PC is lagging")

    assert report.status == "RESOLVED"
    assert report.category == "performance"
    assert len(report.actions_taken) == 1
    assert report.actions_taken[0]["action"] == "run_powershell"


def test_wifi_not_working_flow():
    """Scenario 2: 'Wi-Fi not working' -> DNS failure -> flushes DNS -> verifies ping -> RESOLVED."""
    mock_diag = {
        "findings": [{"evidence": "Ping to 8.8.8.8 succeeded, ping to google.com failed", "meaning": "DNS resolution failure"}],
        "root_cause_hypotheses": [{"cause": "Corrupted local DNS resolver cache", "confidence": 0.95}],
        "needs_more_evidence": False,
        "extra_checks": [],
        "plan": [
            {"step_id": 1, "action": "run_powershell", "args": {"script_id": "flush_dns"}, "expected_outcome": "DNS cache flushed", "risk": "low", "rollback": ""}
        ]
    }
    mock_ver = {
        "outcome_verified": True,
        "issue_resolved": True,
        "confidence": 0.98,
        "observation": "Ping to google.com now succeeds with 18ms latency",
        "recommended_next_phase": "FINISH"
    }

    mock_provider = MockLLMProvider(mock_diag, mock_ver)
    llm_client = LLMClient(provider=mock_provider)

    loop = AgenticDiagnoseAndFixLoop(llm_client=llm_client, max_iterations=3)
    with patch("agent.loop.collect_evidence_for_category") as mock_collect, \
         patch("agent.actions.powershell_scripts.subprocess.run") as mock_sub:
        mock_collect.return_value = ({
            "connectivity": {"ip_gateway_reachable": True, "dns_resolution_working": False}
        }, None)
        mock_sub.return_value = MagicMock(returncode=0, stdout="Successfully flushed the DNS Resolver Cache.", stderr="")
        report = loop.run("Wi-Fi not working")

    assert report.status == "RESOLVED"
    assert report.category == "network"
    assert "DNS" in report.root_cause


def test_no_sound_flow():
    """Scenario 3: 'no sound' -> muted device -> unmute / restart service -> verifies -> RESOLVED."""
    mock_diag = {
        "findings": [{"evidence": "Master audio endpoint muted", "meaning": "Audio output muted"}],
        "root_cause_hypotheses": [{"cause": "Windows Audio service stopped or muted", "confidence": 0.9}],
        "needs_more_evidence": False,
        "extra_checks": [],
        "plan": [
            {"step_id": 1, "action": "run_powershell", "args": {"script_id": "restart_service", "name": "Audiosrv"}, "expected_outcome": "Audio service active", "risk": "low", "rollback": ""}
        ]
    }
    mock_ver = {
        "outcome_verified": True,
        "issue_resolved": True,
        "confidence": 0.94,
        "observation": "Audio service running and endpoint unmuted",
        "recommended_next_phase": "FINISH"
    }

    mock_provider = MockLLMProvider(mock_diag, mock_ver)
    llm_client = LLMClient(provider=mock_provider)

    loop = AgenticDiagnoseAndFixLoop(llm_client=llm_client, max_iterations=3)
    with patch("agent.loop.collect_evidence_for_category") as mock_collect, \
         patch("agent.actions.powershell_scripts.subprocess.run") as mock_sub:
        mock_collect.return_value = ({
            "audio": {"is_muted": True, "master_volume_scalar": 0}
        }, None)
        mock_sub.return_value = MagicMock(returncode=0, stdout="Service Audiosrv restarted.", stderr="")
        report = loop.run("no sound")

    assert report.status == "RESOLVED"
    assert report.category == "audio"


def test_open_notepad_direct_task():
    """Scenario 4: 'open Notepad' -> direct task bypass -> launch_app('notepad') -> RESOLVED."""
    loop = AgenticDiagnoseAndFixLoop(max_iterations=3)
    with patch("agent.actions.ui_windows.subprocess.Popen") as mock_popen:
        report = loop.run("open Notepad")

    assert report.status == "RESOLVED"
    assert report.category == "app_launch"
    assert len(report.actions_taken) == 1
    assert report.actions_taken[0]["action"] == "launch_app"
    assert report.actions_taken[0]["args"]["name"] == "notepad"


def test_circuit_breaker_prevents_repeating_failed_actions():
    """Circuit breaker prevents repeating the exact same failed action more than twice."""
    mock_diag = {
        "findings": [{"evidence": "Stubborn connection issue", "meaning": "Network driver glitch"}],
        "root_cause_hypotheses": [{"cause": "Driver glitch", "confidence": 0.8}],
        "needs_more_evidence": False,
        "extra_checks": [],
        "plan": [
            {"step_id": 1, "action": "run_powershell", "args": {"script_id": "flush_dns"}, "expected_outcome": "Flush DNS", "risk": "low"}
        ]
    }
    mock_ver = {
        "outcome_verified": False,
        "issue_resolved": False,
        "confidence": 0.3,
        "observation": "DNS issue still unresolved",
        "recommended_next_phase": "DIAGNOSE"
    }

    mock_provider = MockLLMProvider(mock_diag, mock_ver)
    llm_client = LLMClient(provider=mock_provider)

    loop = AgenticDiagnoseAndFixLoop(llm_client=llm_client, max_iterations=4)
    with patch("agent.loop.collect_evidence_for_category") as mock_collect, \
         patch("agent.actions.powershell_scripts.subprocess.run") as mock_sub:
        mock_collect.return_value = ({"network": {"ping_google": False}}, None)
        # Simulate action returning failure
        mock_sub.return_value = MagicMock(returncode=1, stdout="", stderr="Access denied")
        report = loop.run("dns not resolving")

    # Should have stopped repeating flush_dns after 2 failures
    flush_attempts = [a for a in report.actions_taken if a.get("action") == "run_powershell"]
    assert len(flush_attempts) == 2


def test_safety_emergency_stop():
    """Verify that requesting an abort halts the loop immediately."""
    safety = SafetyPolicyEnforcer()
    safety.request_abort()
    assert safety.is_aborted() is True

    step = PlanStep(step_id=1, action="launch_app", args={"name": "calc"}, expected_outcome="Open calc")
    approved, reason = safety.check_and_approve(step)
    assert approved is False
    assert "aborted" in reason.lower()
