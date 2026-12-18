from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

CategoryType = Literal[
    "performance",
    "network",
    "audio",
    "display",
    "storage",
    "browser",
    "app_launch",
    "printer",
    "bluetooth",
    "update",
    "security",
    "other",
]

RiskTier = Literal["low", "medium", "high"]

AgentPhase = Literal[
    "INTAKE",
    "OBSERVE",
    "DIAGNOSE",
    "PLAN",
    "APPROVE",
    "ACT",
    "VERIFY",
    "FINISH",
    "HUMAN_HELP",
    "ERROR",
    "STOPPED",
]


class Finding(BaseModel):
    evidence: str
    meaning: str


class RootCauseHypothesis(BaseModel):
    cause: str
    confidence: float = Field(ge=0.0, le=1.0)


class PlanStep(BaseModel):
    step_id: int
    action: str
    args: Dict[str, Any] = Field(default_factory=dict)
    expected_outcome: str
    risk: RiskTier = "low"
    rollback: Optional[str] = ""


class DiagnosisResponse(BaseModel):
    findings: List[Finding] = Field(default_factory=list)
    root_cause_hypotheses: List[RootCauseHypothesis] = Field(default_factory=list)
    needs_more_evidence: bool = False
    extra_checks: List[str] = Field(default_factory=list)
    plan: List[PlanStep] = Field(default_factory=list)


class VerificationResponse(BaseModel):
    outcome_verified: bool
    issue_resolved: bool
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    observation: str = ""
    recommended_next_phase: Literal["FINISH", "DIAGNOSE", "HUMAN_HELP"] = "DIAGNOSE"


class ActionExecutionResult(BaseModel):
    step_id: int
    action: str
    success: bool
    return_code: Optional[int] = 0
    output: str = ""
    error: str = ""
    timestamp: str = ""
    duration_sec: float = 0.0


class AgentReport(BaseModel):
    goal: str
    category: str
    status: Literal["RESOLVED", "PARTIALLY_RESOLVED", "NEEDS_HELP", "FAILED", "CANCELLED"]
    root_cause: str = ""
    actions_taken: List[Dict[str, Any]] = Field(default_factory=list)
    before_metrics: Dict[str, Any] = Field(default_factory=dict)
    after_metrics: Dict[str, Any] = Field(default_factory=dict)
    user_recommendation: str = ""
    iterations_run: int = 0

