import time
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional


@dataclass
class ActionAttempt:
    node_id: str
    action_name: str
    target: str
    state_hash_before: str
    state_hash_after: str = ""
    success: bool = False
    failure_reason: str = ""
    retry_count: int = 0
    state_diff_type: str = "NO_CHANGE"
    timestamp: float = field(default_factory=time.time)


class ActionAttemptRegistry:
    """
    Action Attempt Registry & Anti-Looping Engine.
    Prevents FixMate from endlessly repeating the same failed action in an unchanged state:
    click -> verify -> fail -> refresh -> click -> verify -> fail -> refresh.
    """

    def __init__(self):
        self.attempts: List[ActionAttempt] = []

    def record_attempt(
        self,
        node_id: str,
        action_name: str,
        target: str,
        state_hash_before: str,
        state_hash_after: str = "",
        success: bool = False,
        failure_reason: str = "",
        retry_count: int = 0,
        state_diff_type: str = "NO_CHANGE"
    ) -> ActionAttempt:
        attempt = ActionAttempt(
            node_id=node_id,
            action_name=action_name,
            target=target,
            state_hash_before=state_hash_before,
            state_hash_after=state_hash_after,
            success=success,
            failure_reason=failure_reason,
            retry_count=retry_count,
            state_diff_type=state_diff_type,
            timestamp=time.time()
        )
        self.attempts.append(attempt)
        return attempt

    def should_block_retry(self, action_name: str, target: str, current_state_hash: str) -> bool:
        """
        Returns True if the identical action and target failed previously on the EXACT same
        world state without producing any state change.
        """
        for a in reversed(self.attempts):
            if a.action_name == action_name and a.target == target and not a.success:
                if a.state_hash_before == current_state_hash and a.state_diff_type == "NO_CHANGE":
                    print(
                        f"[Anti-Loop Guard] BLOCKING duplicate attempt: '{action_name}' on '{target}' "
                        f"already failed in state {current_state_hash[:8]} with NO_CHANGE. Replan required."
                    )
                    return True
        return False

    def get_attempt_count(self, node_id: str) -> int:
        return sum(1 for a in self.attempts if a.node_id == node_id)

    def clear(self):
        self.attempts.clear()
