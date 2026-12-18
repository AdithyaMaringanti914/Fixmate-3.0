import time
import threading
from typing import Dict, List, Any, Optional
from vision_core.models.types import DAG, TaskNode, ExecutionStatus
from vision_core.control.event_bus import ExecutionBus, EventType

class TaskStateManager:
    """
    Tracks and updates task node states, timings, verification results,
    retry counts, and node-level logs.
    """
    def __init__(self, event_bus: Optional[ExecutionBus] = None):
        self.bus = event_bus or ExecutionBus.get_instance()
        self._node_start_times: Dict[str, float] = {}
        self._lock = threading.Lock()

    def on_node_start(self, node: TaskNode) -> None:
        with self._lock:
            now = time.time()
            self._node_start_times[node.id] = now
            node.status = ExecutionStatus.RUNNING
            node.execution_time = now
            node.verification_status = "IN_PROGRESS"
            
        self.bus.publish(EventType.TASK_STARTED, {
            "node_id": node.id,
            "capability": node.capability,
            "status": node.status.value,
            "retry_count": node.retry_count,
            "verification_status": node.verification_status,
            "executor": node.executor,
            "timestamp": now,
        })

    def on_node_success(self, node: TaskNode, verification_details: Optional[Dict[str, Any]] = None) -> None:
        with self._lock:
            now = time.time()
            start_time = self._node_start_times.get(node.id, now)
            node.duration = round(now - start_time, 2)
            node.status = ExecutionStatus.COMPLETED
            node.verification_status = "VERIFIED"
            if verification_details:
                node.verification.update(verification_details)

        self.bus.publish(EventType.TASK_COMPLETED, {
            "node_id": node.id,
            "capability": node.capability,
            "status": node.status.value,
            "duration": node.duration,
            "verification_status": node.verification_status,
            "timestamp": now,
        })

    def on_node_failure(self, node: TaskNode, reason: str, suggested_recovery: str = "") -> None:
        with self._lock:
            now = time.time()
            start_time = self._node_start_times.get(node.id, now)
            node.duration = round(now - start_time, 2)
            node.status = ExecutionStatus.FAILED
            node.verification_status = "FAILED"
            node.failure_reason = reason
            node.suggested_recovery = suggested_recovery

        self.bus.publish(EventType.TASK_FAILED, {
            "node_id": node.id,
            "capability": node.capability,
            "status": node.status.value,
            "duration": node.duration,
            "failure_reason": reason,
            "suggested_recovery": suggested_recovery,
            "retry_count": node.retry_count,
            "timestamp": now,
        })

    def on_node_skip(self, node: TaskNode) -> None:
        with self._lock:
            node.status = ExecutionStatus.SKIPPED
            node.verification_status = "SKIPPED"

        self.bus.publish(EventType.TASK_SKIPPED, {
            "node_id": node.id,
            "capability": node.capability,
            "status": node.status.value,
            "timestamp": time.time(),
        })

    def on_node_retry(self, node: TaskNode) -> None:
        with self._lock:
            node.retry_count += 1
            node.status = ExecutionStatus.PENDING
            node.verification_status = "RETRYING"

        self.bus.publish(EventType.TASK_RETRIED, {
            "node_id": node.id,
            "capability": node.capability,
            "retry_count": node.retry_count,
            "timestamp": time.time(),
        })

    def update_blocked_nodes(self, dag: DAG) -> None:
        """Mark nodes as BLOCKED if their dependencies failed and cannot proceed."""
        with self._lock:
            for node_id, node in dag.nodes.items():
                if node.status == ExecutionStatus.PENDING:
                    for dep_id in node.dependencies:
                        dep_node = dag.get_node(dep_id)
                        if dep_node and dep_node.status in (ExecutionStatus.FAILED, ExecutionStatus.BLOCKED):
                            node.status = ExecutionStatus.BLOCKED
                            node.verification_status = "BLOCKED"
                            break

    def get_node_details(self, node: TaskNode) -> Dict[str, Any]:
        return {
            "id": node.id,
            "capability": node.capability,
            "status": node.status.value if isinstance(node.status, ExecutionStatus) else str(node.status),
            "retry_count": node.retry_count,
            "execution_time": node.execution_time,
            "duration": node.duration,
            "verification_status": node.verification_status,
            "executor": node.executor,
            "confidence": node.confidence,
            "reasoning": node.reasoning,
            "parameters": node.parameters or (node.action.parameters if node.action else {}),
            "dependencies": node.dependencies,
            "verification": node.verification,
            "failure_reason": node.failure_reason,
            "suggested_recovery": node.suggested_recovery,
            "enabled": node.enabled,
            "logs": node.logs,
        }
