import time
from enum import Enum
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional

from vision_core.problem.problem_domain import ProblemDomain

class EvidenceType(Enum):
    """
    Taxonomy of observable system diagnostic evidence.
    """
    SYSTEM = "SYSTEM"
    NETWORK = "NETWORK"
    PROCESS = "PROCESS"
    SERVICE = "SERVICE"
    FILE = "FILE"
    REGISTRY = "REGISTRY"
    APPLICATION = "APPLICATION"
    BROWSER = "BROWSER"
    DEVICE = "DEVICE"

@dataclass
class Evidence:
    """
    An empirical observation collected by a deterministic diagnostic provider.
    """
    evidence_id: str
    source: str
    evidence_type: EvidenceType
    value: Any
    timestamp: float = field(default_factory=time.time)
    confidence: float = 1.0
    observed_or_inferred: str = "OBSERVED"  # "OBSERVED" vs "INFERRED"
    provider: str = "deterministic"         # "psutil", "socket", "netsh", "powershell", etc.
    raw_data: Optional[Any] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "source": self.source,
            "evidence_type": self.evidence_type.value if isinstance(self.evidence_type, EvidenceType) else str(self.evidence_type),
            "value": self.value,
            "timestamp": self.timestamp,
            "confidence": self.confidence,
            "observed_or_inferred": self.observed_or_inferred,
            "provider": self.provider,
            "raw_data": self.raw_data
        }

@dataclass
class DiagnosticTask:
    """
    A single non-destructive diagnostic inspection node in an evidence collection plan.
    Must never be a repair action.
    """
    task_id: str
    task_type: str
    description: str
    target: str = ""
    evidence_type: EvidenceType = EvidenceType.SYSTEM
    dependencies: List[str] = field(default_factory=list)
    is_repair: bool = False  # Diagnostic tasks MUST NEVER be repairs

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "task_type": self.task_type,
            "description": self.description,
            "target": self.target,
            "evidence_type": self.evidence_type.value if isinstance(self.evidence_type, EvidenceType) else str(self.evidence_type),
            "dependencies": list(self.dependencies),
            "is_repair": self.is_repair
        }

@dataclass
class DiagnosticPlan:
    """
    Structured DAG / sequence of non-destructive diagnostic inspection tasks.
    """
    plan_id: str
    problem_id: str
    domain: ProblemDomain
    tasks: List[DiagnosticTask] = field(default_factory=list)
    strategy: str = ""
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "problem_id": self.problem_id,
            "domain": self.domain.value if isinstance(self.domain, ProblemDomain) else str(self.domain),
            "tasks": [t.to_dict() for t in self.tasks],
            "strategy": self.strategy,
            "created_at": self.created_at
        }
