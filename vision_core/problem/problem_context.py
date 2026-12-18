import time
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional

@dataclass
class UserClaim:
    """
    An assertion or reported symptom made by the user.
    Crucially unverified until confirmed by system observations.
    """
    claim_id: str
    statement: str
    subject: str = ""
    is_verified: bool = False
    source: str = "user"
    created_at: float = field(default_factory=time.time)

@dataclass
class ObservedFact:
    """
    A verified ground truth observation acquired directly from system APIs,
    diagnostic probes, process inspectors, or accessibility trees.
    """
    fact_id: str
    observation: str
    source: str  # e.g., "psutil", "os_probe", "network_adapter", "ping", "registry"
    verified_at: float = field(default_factory=time.time)
    raw_data: Optional[Any] = None

@dataclass
class Inference:
    """
    A logical conclusion or intermediate deduction derived from combination
    of UserClaims and ObservedFacts.
    """
    inference_id: str
    statement: str
    supporting_claims: List[str] = field(default_factory=list)
    supporting_facts: List[str] = field(default_factory=list)
    confidence: float = 1.0
    created_at: float = field(default_factory=time.time)

@dataclass
class Hypothesis:
    """
    A proposed potential root cause requiring diagnostic verification before execution.
    """
    hypothesis_id: str
    cause: str
    validation_steps: List[str] = field(default_factory=list)
    status: str = "UNTESTED"  # UNTESTED, CONFIRMED, REFUTED
    confidence: float = 0.5
    created_at: float = field(default_factory=time.time)

@dataclass
class ProblemContext:
    """
    Epistemic container maintaining the boundary between what the user asserted,
    what the machine observed, and what has been inferred or hypothesized.
    """
    claims: List[UserClaim] = field(default_factory=list)
    facts: List[ObservedFact] = field(default_factory=list)
    inferences: List[Inference] = field(default_factory=list)
    hypotheses: List[Hypothesis] = field(default_factory=list)

    def add_user_claim(self, statement: str, subject: str = "") -> UserClaim:
        claim_id = f"claim_{len(self.claims) + 1}"
        claim = UserClaim(claim_id=claim_id, statement=statement, subject=subject, is_verified=False)
        self.claims.append(claim)
        return claim

    def add_observed_fact(self, observation: str, source: str, raw_data: Optional[Any] = None) -> ObservedFact:
        fact_id = f"fact_{len(self.facts) + 1}"
        fact = ObservedFact(fact_id=fact_id, observation=observation, source=source, raw_data=raw_data)
        self.facts.append(fact)
        return fact

    def add_inference(self, statement: str, supporting_claims: Optional[List[str]] = None, supporting_facts: Optional[List[str]] = None, confidence: float = 1.0) -> Inference:
        inf_id = f"inf_{len(self.inferences) + 1}"
        inf = Inference(
            inference_id=inf_id,
            statement=statement,
            supporting_claims=supporting_claims or [],
            supporting_facts=supporting_facts or [],
            confidence=confidence
        )
        self.inferences.append(inf)
        return inf

    def add_hypothesis(self, cause: str, validation_steps: Optional[List[str]] = None, confidence: float = 0.5) -> Hypothesis:
        hypo_id = f"hypo_{len(self.hypotheses) + 1}"
        hypo = Hypothesis(
            hypothesis_id=hypo_id,
            cause=cause,
            validation_steps=validation_steps or [],
            confidence=confidence
        )
        self.hypotheses.append(hypo)
        return hypo

    def verify_claim(self, claim_id: str, fact: ObservedFact):
        for claim in self.claims:
            if claim.claim_id == claim_id:
                claim.is_verified = True
                break
