import pytest
from vision_core.problem.problem_domain import ProblemDomain
from vision_core.problem.problem_model import Problem
from vision_core.problem.problem_context import ProblemContext, UserClaim, ObservedFact, Inference, Hypothesis
from vision_core.problem.problem_analysis import ProblemAnalyzer

@pytest.mark.unit
def test_wifi_problem_representation():
    """
    Test: "My WiFi isn't working."
    Expected:
    - Problem instance
    - domain == ProblemDomain.NETWORK
    - requires_diagnosis == True
    - No executable actions / actions list is empty or absent
    """
    analyzer = ProblemAnalyzer()
    statement = "My WiFi isn't working."
    
    problem = analyzer.analyze(statement)
    
    assert isinstance(problem, Problem)
    assert problem.domain == ProblemDomain.NETWORK
    assert problem.requires_diagnosis is True
    assert problem.requires_execution is False
    assert problem.raw_statement == statement
    
    # Assert problem does NOT contain executable actions (actions attribute must not exist or be empty)
    actions = getattr(problem, "actions", [])
    assert actions == []
    
    # Verify epistemic separation: claim is recorded and unverified
    assert len(problem.user_claims) == 1
    assert problem.user_claims[0].statement == statement
    assert problem.user_claims[0].is_verified is False
    assert len(problem.observed_facts) == 0

@pytest.mark.unit
def test_laptop_slow_performance_problem():
    """
    Test: "My laptop is slow."
    Expected:
    - Problem instance
    - domain == ProblemDomain.PERFORMANCE
    - No executable actions
    - No execution occurred
    """
    analyzer = ProblemAnalyzer()
    statement = "My laptop is slow."
    
    problem = analyzer.analyze(statement)
    
    assert isinstance(problem, Problem)
    assert problem.domain == ProblemDomain.PERFORMANCE
    assert problem.requires_diagnosis is True
    assert problem.requires_execution is False
    
    actions = getattr(problem, "actions", [])
    assert actions == []

@pytest.mark.unit
def test_all_domains_classification():
    analyzer = ProblemAnalyzer()
    
    cases = [
        ("No sound from speakers", ProblemDomain.AUDIO),
        ("My screen is flickering", ProblemDomain.DISPLAY),
        ("Disk C: is out of space", ProblemDomain.STORAGE),
        ("Application crashes on startup", ProblemDomain.APPLICATION),
        ("Chrome webpage will not load", ProblemDomain.BROWSER),
        ("Access denied on folder", ProblemDomain.FILE_SYSTEM),
        ("Malware alert detected by Windows Defender", ProblemDomain.SECURITY),
        ("Cannot login with password", ProblemDomain.ACCOUNT),
        ("Printer paper jam in spooler", ProblemDomain.PRINTER),
        ("Bluetooth mouse not detected", ProblemDomain.PERIPHERAL),
        ("Blue screen of death crash dump", ProblemDomain.SYSTEM),
        ("Uncategorized random text query", ProblemDomain.UNKNOWN),
    ]
    
    for stmt, expected_domain in cases:
        prob = analyzer.analyze(stmt)
        assert prob.domain == expected_domain, f"Failed for '{stmt}', expected {expected_domain}, got {prob.domain}"

@pytest.mark.unit
def test_epistemic_separation_claims_vs_facts():
    """
    Validates that user claims are never confused with observed facts.
    """
    ctx = ProblemContext()
    claim = ctx.add_user_claim("My WiFi isn't working.", subject="WiFi")
    
    # Claim exists but is NOT verified
    assert claim.is_verified is False
    assert len(ctx.facts) == 0
    
    # Simulate diagnostic probe observing reality
    fact = ctx.add_observed_fact(
        observation="WiFi adapter 'Wi-Fi' status is operational, SSID 'Campus_5G' connected with IP 192.168.1.50",
        source="network_adapter_probe",
        raw_data={"adapter": "Wi-Fi", "connected": True, "ip": "192.168.1.50"}
    )
    
    assert len(ctx.facts) == 1
    assert fact.source == "network_adapter_probe"
    
    # Inference can now be formed combining claim and observation
    inf = ctx.add_inference(
        statement="User cannot reach internet despite local WiFi link being active (possible DNS or Gateway issue).",
        supporting_claims=[claim.claim_id],
        supporting_facts=[fact.fact_id],
        confidence=0.9
    )
    assert inf.supporting_claims == [claim.claim_id]
    assert inf.supporting_facts == [fact.fact_id]
    
    # Hypothesize root cause
    hypo = ctx.add_hypothesis(
        cause="DNS Server 8.8.8.8 unreachable or gateway route missing",
        validation_steps=["ping 192.168.1.1", "nslookup google.com 8.8.8.8"]
    )
    assert hypo.status == "UNTESTED"
    assert len(hypo.validation_steps) == 2

@pytest.mark.unit
def test_domain_enum_from_string():
    assert ProblemDomain.from_string("network") == ProblemDomain.NETWORK
    assert ProblemDomain.from_string("FILE-SYSTEM") == ProblemDomain.FILE_SYSTEM
    assert ProblemDomain.from_string("performance") == ProblemDomain.PERFORMANCE
    assert ProblemDomain.from_string("nonexistent") == ProblemDomain.UNKNOWN
