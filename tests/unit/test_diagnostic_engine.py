import pytest
from unittest.mock import MagicMock, patch

from vision_core.problem.problem_domain import ProblemDomain
from vision_core.problem.problem_model import Problem
from vision_core.problem.problem_context import ProblemContext
from vision_core.problem.problem_analysis import ProblemAnalyzer
from vision_core.problem.problem_solver import ProblemSolver
from vision_core.diagnostics.evidence_models import EvidenceType, Evidence, DiagnosticTask, DiagnosticPlan
from vision_core.diagnostics.diagnostic_planner import DiagnosticPlanner
from vision_core.diagnostics.evidence_collector import EvidenceCollector
from vision_core.diagnostics.diagnostic_result import DiagnosticResult, DiagnosticEngine

@pytest.mark.unit
def test_wifi_problem_produces_evidence_workflow():
    """
    Test: WiFi problem produces an evidence collection plan with check steps:
    CHECK_ADAPTER -> CHECK_CONNECTION -> CHECK_IP -> CHECK_GATEWAY -> CHECK_DNS -> CHECK_INTERNET -> ANALYZE
    """
    analyzer = ProblemAnalyzer()
    solver = ProblemSolver()
    planner = DiagnosticPlanner()
    
    problem = analyzer.analyze("My WiFi isn't working.")
    analysis = solver.solve(problem)
    plan = planner.plan(problem, analysis)
    
    assert isinstance(plan, DiagnosticPlan)
    assert plan.domain == ProblemDomain.NETWORK
    assert len(plan.tasks) == 7
    
    task_types = [t.task_type for t in plan.tasks]
    assert task_types == [
        "CHECK_ADAPTER",
        "CHECK_CONNECTION",
        "CHECK_IP",
        "CHECK_GATEWAY",
        "CHECK_DNS",
        "CHECK_INTERNET",
        "ANALYZE"
    ]

@pytest.mark.unit
def test_no_repair_nodes_appear_in_diagnostic_plan():
    """
    RULE: A Problem must NEVER directly become a repair action.
    No repair node appears anywhere in the diagnostic plan.
    """
    analyzer = ProblemAnalyzer()
    solver = ProblemSolver()
    planner = DiagnosticPlanner()
    
    domains_to_test = [
        "My WiFi isn't working.",
        "No sound from speakers",
        "My laptop is slow and lagging",
        "Chrome browser crashes on start",
        "Drive C: is completely out of space",
        "Screen is flickering",
        "Application crashed",
        "Malware threat detected"
    ]
    
    for stmt in domains_to_test:
        prob = analyzer.analyze(stmt)
        analysis = solver.solve(prob)
        plan = planner.plan(prob, analysis)
        
        for task in plan.tasks:
            # 1. is_repair flag must be strictly False
            assert task.is_repair is False, f"Task {task.task_type} in {stmt} was flagged as repair!"
            # 2. task_type must not be a repair verb (CONNECT, FIX, RESTART, RESET, DELETE, KILL)
            assert not any(task.task_type.startswith(p) for p in ["REPAIR_", "FIX_", "CONNECT_", "RESTART_", "KILL_", "DELETE_"])
            # 3. Last task should be an analysis/synthesis node
            assert plan.tasks[-1].task_type == "ANALYZE"

@pytest.mark.unit
def test_evidence_is_marked_observed_with_deterministic_providers():
    """
    CRITICAL: Evidence must be marked OBSERVED with deterministic provider provenance.
    Vision is NOT used for network/system diagnostics.
    """
    collector = EvidenceCollector()
    
    tasks = [
        DiagnosticTask("t1", "CHECK_ADAPTER", "Check adapter", evidence_type=EvidenceType.NETWORK),
        DiagnosticTask("t2", "CHECK_IP", "Check IP", evidence_type=EvidenceType.NETWORK),
        DiagnosticTask("t3", "CHECK_CPU_USAGE", "Check CPU", evidence_type=EvidenceType.SYSTEM),
        DiagnosticTask("t4", "CHECK_RAM_USAGE", "Check RAM", evidence_type=EvidenceType.SYSTEM),
    ]
    plan = DiagnosticPlan(plan_id="p1", problem_id="prob1", domain=ProblemDomain.NETWORK, tasks=tasks)
    
    evidence_list = collector.collect(plan)
    assert len(evidence_list) == 4
    
    for ev in evidence_list:
        assert isinstance(ev, Evidence)
        assert ev.observed_or_inferred == "OBSERVED"
        assert ev.provider in ("psutil", "socket", "deterministic_engine")
        assert ev.timestamp > 0
        assert ev.confidence >= 0.5

@pytest.mark.unit
def test_user_claims_not_converted_into_facts():
    """
    CRITICAL: User claims remain unverified and are NOT converted into facts.
    """
    ctx = ProblemContext()
    ctx.add_user_claim("WiFi is totally broken", subject="WiFi")
    
    problem = Problem(
        problem_id="p_claim",
        raw_statement="WiFi is totally broken",
        domain=ProblemDomain.NETWORK,
        symptoms=["WiFi is totally broken"],
        user_claims=list(ctx.claims),
        context=ctx
    )
    
    engine = DiagnosticEngine()
    result = engine.diagnose(problem)
    
    # Check that user claim string is not magically injected as an observed fact
    for ev in result.evidence:
        assert ev.observed_or_inferred == "OBSERVED"
        val_str = str(ev.value).lower()
        assert "wifi is totally broken" not in val_str

@pytest.mark.unit
def test_diagnostic_engine_end_to_end_network_diagnosis():
    """
    End-to-end test of the complete diagnostic pipeline:
    Problem -> ProblemSolver -> DiagnosticPlanner -> EvidenceCollector -> DiagnosticResult
    """
    engine = DiagnosticEngine()
    
    # Mock specific network evidence to simulate disconnected WiFi adapter
    mock_collector = MagicMock()
    mock_collector.collect.return_value = [
        Evidence("ev1", "net_stats", EvidenceType.NETWORK, {"adapters": {"Wi-Fi": {"is_up": False}}, "has_active_adapter": False}, provider="psutil"),
        Evidence("ev2", "net_link", EvidenceType.NETWORK, {"is_connected": False}, provider="psutil"),
        Evidence("ev3", "net_ip", EvidenceType.NETWORK, {"has_valid_ipv4": False}, provider="psutil"),
        Evidence("ev4", "gateway", EvidenceType.NETWORK, {"gateway_reachable": False}, provider="socket"),
        Evidence("ev5", "dns", EvidenceType.NETWORK, {"dns_working": False}, provider="socket"),
        Evidence("ev6", "wan", EvidenceType.NETWORK, {"internet_reachable": False}, provider="socket"),
    ]
    engine.collector = mock_collector
    
    analyzer = ProblemAnalyzer()
    problem = analyzer.analyze("My WiFi isn't working.")
    
    result = engine.diagnose(problem)
    
    assert isinstance(result, DiagnosticResult)
    assert result.domain == ProblemDomain.NETWORK
    assert len(result.evidence) == 6
    assert "Adapter disabled or disconnected" in result.confirmed_hypotheses
    assert "Network adapter hardware interface is down" in result.identified_root_causes
    assert result.can_proceed_to_repair is True
