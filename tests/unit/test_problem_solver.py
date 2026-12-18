import pytest
from unittest.mock import MagicMock

from vision_core.problem.problem_domain import ProblemDomain
from vision_core.problem.problem_model import Problem
from vision_core.problem.problem_analysis import ProblemAnalysis, ProblemAnalyzer
from vision_core.problem.problem_solver import ProblemSolver
from vision_core.problem.problem_context import ProblemContext

@pytest.mark.unit
def test_wifi_problem_solver():
    """
    Test: WiFi problem analysis
    Input: "My WiFi isn't working."
    Expected Output:
    - domain: NETWORK
    - symptoms: contains "My WiFi isn't working."
    - candidate_causes: includes adapter, DHCP, gateway, DNS hypotheses
    - required_evidence: includes adapter state, IP config, gateway, DNS
    - No repair or action execution
    """
    analyzer = ProblemAnalyzer()
    solver = ProblemSolver()
    
    problem = analyzer.analyze("My WiFi isn't working.")
    analysis = solver.solve(problem)
    
    assert isinstance(analysis, ProblemAnalysis)
    assert analysis.domain == ProblemDomain.NETWORK
    assert len(analysis.symptoms) > 0
    assert any("wifi" in s.lower() for s in analysis.symptoms)
    
    # Verify candidate causes (hypotheses, not facts)
    causes_str = " ".join(analysis.candidate_causes).lower()
    assert "adapter" in causes_str
    assert "dhcp" in causes_str or "ip" in causes_str
    assert "gateway" in causes_str or "dns" in causes_str
    
    # Verify required evidence
    evidence_str = " ".join(analysis.required_evidence).lower()
    assert "adapter" in evidence_str
    assert "ip" in evidence_str or "connection" in evidence_str
    
    assert len(analysis.recommended_diagnostic_strategy) > 0
    assert analysis.risk == "LOW"

@pytest.mark.unit
def test_audio_problem_solver():
    analyzer = ProblemAnalyzer()
    solver = ProblemSolver()
    
    problem = analyzer.analyze("No sound from speakers")
    analysis = solver.solve(problem)
    
    assert analysis.domain == ProblemDomain.AUDIO
    causes_str = " ".join(analysis.candidate_causes).lower()
    assert "audio" in causes_str or "volume" in causes_str or "muted" in causes_str
    evidence_str = " ".join(analysis.required_evidence).lower()
    assert "volume" in evidence_str or "service" in evidence_str or "endpoint" in evidence_str

@pytest.mark.unit
def test_slow_computer_performance_solver():
    analyzer = ProblemAnalyzer()
    solver = ProblemSolver()
    
    problem = analyzer.analyze("My laptop is slow and freezing.")
    analysis = solver.solve(problem)
    
    assert analysis.domain == ProblemDomain.PERFORMANCE
    causes_str = " ".join(analysis.candidate_causes).lower()
    assert "cpu" in causes_str or "memory" in causes_str or "disk" in causes_str
    evidence_str = " ".join(analysis.required_evidence).lower()
    assert "cpu" in evidence_str or "ram" in evidence_str or "process" in evidence_str

@pytest.mark.unit
def test_browser_crash_solver():
    analyzer = ProblemAnalyzer()
    solver = ProblemSolver()
    
    problem = analyzer.analyze("Chrome browser crashes when opening web page")
    analysis = solver.solve(problem)
    
    assert analysis.domain == ProblemDomain.BROWSER
    causes_str = " ".join(analysis.candidate_causes).lower()
    assert "extension" in causes_str or "profile" in causes_str or "gpu" in causes_str or "cache" in causes_str

@pytest.mark.unit
def test_disk_full_storage_solver():
    analyzer = ProblemAnalyzer()
    solver = ProblemSolver()
    
    problem = analyzer.analyze("Drive C: is completely out of space")
    analysis = solver.solve(problem)
    
    assert analysis.domain == ProblemDomain.STORAGE
    assert analysis.risk == "MODERATE"
    causes_str = " ".join(analysis.candidate_causes).lower()
    assert "temp" in causes_str or "download" in causes_str or "cache" in causes_str

@pytest.mark.unit
def test_unknown_problem_solver():
    analyzer = ProblemAnalyzer()
    solver = ProblemSolver()
    
    problem = analyzer.analyze("XYZ random string unsupported token 12345")
    analysis = solver.solve(problem)
    
    assert analysis.domain == ProblemDomain.UNKNOWN
    assert len(analysis.candidate_causes) > 0
    assert len(analysis.required_evidence) > 0

@pytest.mark.unit
def test_solver_no_action_execution_and_no_vision():
    """
    CRITICAL: Verify solver produces structured analysis without executing actions
    and without calling Vision.
    """
    mock_provider = MagicMock()
    mock_provider.plan.return_value = '{"candidate_causes": ["Test Cause"], "required_evidence": ["Test Evidence"], "recommended_diagnostic_strategy": "Test Strategy"}'
    
    solver = ProblemSolver(provider=mock_provider)
    problem = Problem(
        problem_id="prob_test",
        raw_statement="My WiFi is down",
        domain=ProblemDomain.NETWORK,
        symptoms=["My WiFi is down"]
    )
    
    analysis = solver.solve(problem)
    
    # Assert Vision was NEVER called
    assert not mock_provider.vision.called
    
    # Assert analysis has no executable actions
    assert getattr(analysis, "actions", None) is None
    assert "Test Cause" in analysis.candidate_causes
    assert "Test Evidence" in analysis.required_evidence
    assert analysis.recommended_diagnostic_strategy == "Test Strategy"

@pytest.mark.unit
def test_solver_preserves_epistemic_known_information():
    """
    CRITICAL: Solver must NOT invent evidence. Known information comes strictly
    from verified observed facts.
    """
    ctx = ProblemContext()
    ctx.add_user_claim("WiFi is dead", subject="WiFi") # unverified
    ctx.add_observed_fact("WiFi adapter is enabled, IP is 0.0.0.0 (APIPA)", source="ipconfig")
    
    problem = Problem(
        problem_id="prob_test2",
        raw_statement="WiFi is dead",
        domain=ProblemDomain.NETWORK,
        symptoms=["WiFi is dead"],
        observed_facts=list(ctx.facts),
        user_claims=list(ctx.claims),
        context=ctx
    )
    
    solver = ProblemSolver()
    analysis = solver.solve(problem)
    
    # Known info contains verified facts, NOT unverified claims
    assert len(analysis.known_information) == 1
    assert "IP is 0.0.0.0 (APIPA)" in analysis.known_information[0]
    assert not any("WiFi is dead" in k for k in analysis.known_information)
