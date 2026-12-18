import time
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional

from .problem_domain import ProblemDomain
from .problem_context import ProblemContext, UserClaim, ObservedFact

@dataclass
class Problem:
    """
    First-Class Problem Representation.
    
    A Problem is a declarative diagnostic state model encapsulating user claims,
    observed symptoms, and unknown information. A Problem is explicitly NOT
    a Goal and contains no executable action sequences.
    """
    problem_id: str
    raw_statement: str
    domain: ProblemDomain = ProblemDomain.UNKNOWN
    symptoms: List[str] = field(default_factory=list)
    observed_facts: List[ObservedFact] = field(default_factory=list)
    user_claims: List[UserClaim] = field(default_factory=list)
    desired_outcome: str = ""
    constraints: List[str] = field(default_factory=list)
    urgency: str = "MEDIUM"                 # LOW, MEDIUM, HIGH, CRITICAL
    risk_level: str = "LOW"                 # LOW, MODERATE, HIGH, DANGEROUS
    requires_diagnosis: bool = True
    requires_execution: bool = False
    requires_confirmation: bool = False
    unknown_information: List[str] = field(default_factory=list)
    confidence: float = 1.0
    created_at: float = field(default_factory=time.time)
    context: Optional[ProblemContext] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "problem_id": self.problem_id,
            "raw_statement": self.raw_statement,
            "domain": self.domain.value if isinstance(self.domain, ProblemDomain) else str(self.domain),
            "symptoms": list(self.symptoms),
            "observed_facts": [f.observation for f in self.observed_facts],
            "user_claims": [c.statement for c in self.user_claims],
            "desired_outcome": self.desired_outcome,
            "constraints": list(self.constraints),
            "urgency": self.urgency,
            "risk_level": self.risk_level,
            "requires_diagnosis": self.requires_diagnosis,
            "requires_execution": self.requires_execution,
            "requires_confirmation": self.requires_confirmation,
            "unknown_information": list(self.unknown_information),
            "confidence": self.confidence,
            "created_at": self.created_at,
        }
