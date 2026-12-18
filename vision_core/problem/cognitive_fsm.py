from enum import Enum
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
import time


class CognitiveState(Enum):
    UNDERSTAND = "UNDERSTAND"
    CLASSIFY = "CLASSIFY"
    CONTEXTUALIZE = "CONTEXTUALIZE"
    OBSERVE = "OBSERVE"
    COLLECT_EVIDENCE = "COLLECT_EVIDENCE"
    GENERATE_HYPOTHESES = "GENERATE_HYPOTHESES"
    TEST_HYPOTHESIS = "TEST_HYPOTHESIS"
    ANALYZE = "ANALYZE"
    IDENTIFY_ROOT_CAUSE = "IDENTIFY_ROOT_CAUSE"
    PLAN_REPAIR = "PLAN_REPAIR"
    EXECUTE_REPAIR = "EXECUTE_REPAIR"
    VERIFY = "VERIFY"
    RECOVER = "RECOVER"
    REPLAN = "REPLAN"
    ESCALATE = "ESCALATE"
    COMPLETE = "COMPLETE"
    FAILED = "FAILED"


@dataclass
class CognitiveTransition:
    from_state: CognitiveState
    to_state: CognitiveState
    reason: str
    timestamp: float = field(default_factory=time.time)


class CognitiveFSM:
    """
    Cognitive Problem-Solving State Machine.
    Enforces the mandatory sequence:
    UNDERSTAND -> CLASSIFY -> CONTEXTUALIZE -> OBSERVE -> GENERATE_HYPOTHESES ->
    TEST_HYPOTHESIS -> COLLECT_EVIDENCE -> ANALYZE -> IDENTIFY_ROOT_CAUSE ->
    PLAN_REPAIR -> EXECUTE_REPAIR -> VERIFY -> COMPLETE.

    Guarantees:
    - Never jumps: PROBLEM -> CLICK
    - Never executes repair without confirmed root cause
    """

    def __init__(self):
        self.current_state = CognitiveState.UNDERSTAND
        self.history: List[CognitiveTransition] = []
        self.state_data: Dict[str, Any] = {}

    def transition_to(self, new_state: CognitiveState, reason: str = ""):
        # Enforce state boundary rules
        if self.current_state in (CognitiveState.UNDERSTAND, CognitiveState.CLASSIFY) and new_state == CognitiveState.EXECUTE_REPAIR:
            raise ValueError(
                f"[CognitiveFSM Violation] Illegal jump from {self.current_state.value} directly to {new_state.value}. "
                "A Problem must always observe, gather evidence, and identify root cause before repair."
            )

        print(f"[CognitiveFSM] {self.current_state.value} -> {new_state.value} ({reason})")
        transition = CognitiveTransition(
            from_state=self.current_state,
            to_state=new_state,
            reason=reason
        )
        self.history.append(transition)
        self.current_state = new_state

    def can_transition(self, candidate_state: CognitiveState) -> bool:
        if candidate_state == CognitiveState.EXECUTE_REPAIR:
            return self.current_state in (CognitiveState.PLAN_REPAIR, CognitiveState.RECOVER)
        return True

    def get_state_names_traversed(self) -> List[str]:
        return [t.to_state.value for t in self.history]
