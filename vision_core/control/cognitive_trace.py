import time
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional

from vision_core.control.execution_manager import ExecutionManager


@dataclass
class CognitiveTraceStep:
    phase: str
    message: str
    details: Dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)

    def to_line(self) -> str:
        return f"[{self.phase}] {self.message}"


class CognitiveTrace:
    """
    Cognitive Trace Engine.
    Emits clean, structured operational reasoning milestones:
    USER PROBLEM -> INTERPRETATION -> WORLD STATE -> HYPOTHESES ->
    EVIDENCE COLLECTED -> ROOT CAUSE -> SELECTED STRATEGY -> CURRENT ACTION ->
    EXPECTED STATE -> OBSERVED STATE -> VERIFICATION -> NEXT DECISION.
    """

    def __init__(self, manager: Optional[ExecutionManager] = None):
        self.manager = manager or ExecutionManager.get_instance()
        self.steps: List[CognitiveTraceStep] = []

    def log_step(self, phase: str, message: str, details: Optional[Dict[str, Any]] = None):
        step = CognitiveTraceStep(phase=phase, message=message, details=details or {})
        self.steps.append(step)
        line = step.to_line()
        print(f"[CognitiveTrace] {line}")
        if self.manager:
            self.manager.push_llm_thought(line)

    def user_problem(self, text: str):
        self.log_step("USER_PROBLEM", text)

    def interpretation(self, request_type: str, domain: str):
        self.log_step("INTERPRETATION", f"Type: {request_type} | Domain: {domain}")

    def world_state(self, summary: str):
        self.log_step("CURRENT_WORLD_STATE", summary)

    def hypotheses(self, causes: List[str]):
        self.log_step("HYPOTHESES", f"Generated {len(causes)} candidate cause(s): {', '.join(causes[:3])}")

    def evidence_collected(self, count: int, sources: List[str]):
        self.log_step("EVIDENCE_COLLECTED", f"Collected {count} observation(s) from {', '.join(sources[:3])}")

    def root_cause(self, root_causes: List[str]):
        self.log_step("ROOT_CAUSE", f"Isolated: {', '.join(root_causes)}")

    def selected_strategy(self, strategy: str):
        self.log_step("SELECTED_STRATEGY", strategy)

    def current_action(self, action_name: str, target: str):
        self.log_step("CURRENT_ACTION", f"{action_name} -> {target}")

    def expected_state(self, expected: str):
        self.log_step("EXPECTED_STATE", expected)

    def observed_state(self, observed: str):
        self.log_step("OBSERVED_STATE", observed)

    def verification(self, success: bool, reason: str):
        status = "PASSED" if success else "FAILED"
        self.log_step("VERIFICATION", f"Outcome: {status} ({reason})")

    def next_decision(self, decision: str):
        self.log_step("NEXT_DECISION", decision)
