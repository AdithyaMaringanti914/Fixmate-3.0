import time
from typing import Dict, Any, Optional
from vision_core.models.types import DAG, ExecutionStatus

class ProgressTracker:
    """
    Computes real-time progress metrics, elapsed time, estimated time to completion (ETA),
    and node status distributions for active DAG workflows.
    """
    def __init__(self):
        self.start_time: Optional[float] = None
        self.end_time: Optional[float] = None
        self._avg_node_duration = 3.5  # seconds default per node estimate

    def start(self) -> None:
        self.start_time = time.time()
        self.end_time = None

    def stop(self) -> None:
        if self.start_time and not self.end_time:
            self.end_time = time.time()

    def get_progress(self, dag: Optional[DAG], current_executor: str = "PyWinAuto/Playwright") -> Dict[str, Any]:
        if not dag or not dag.nodes:
            return {
                "progress_percent": 0.0,
                "elapsed_seconds": 0.0,
                "estimated_remaining_seconds": 0.0,
                "total_nodes": 0,
                "completed_nodes": 0,
                "running_nodes": 0,
                "pending_nodes": 0,
                "failed_nodes": 0,
                "skipped_nodes": 0,
                "blocked_nodes": 0,
                "current_executor": current_executor,
                "verification_status": "IDLE",
            }

        total = len(dag.nodes)
        completed = sum(1 for n in dag.nodes.values() if n.status == ExecutionStatus.COMPLETED)
        running = sum(1 for n in dag.nodes.values() if n.status in (ExecutionStatus.RUNNING, ExecutionStatus.IN_PROGRESS))
        failed = sum(1 for n in dag.nodes.values() if n.status == ExecutionStatus.FAILED)
        skipped = sum(1 for n in dag.nodes.values() if n.status == ExecutionStatus.SKIPPED)
        blocked = sum(1 for n in dag.nodes.values() if n.status == ExecutionStatus.BLOCKED)
        pending = sum(1 for n in dag.nodes.values() if n.status == ExecutionStatus.PENDING)

        done_effective = completed + skipped
        percent = round((done_effective / total) * 100.0, 1) if total > 0 else 0.0

        now = time.time()
        elapsed = round(now - self.start_time, 1) if self.start_time else 0.0

        # Calculate ETA
        completed_durations = [n.duration for n in dag.nodes.values() if n.duration > 0 and n.status == ExecutionStatus.COMPLETED]
        if completed_durations:
            avg_dur = sum(completed_durations) / len(completed_durations)
        else:
            avg_dur = self._avg_node_duration

        remaining_count = pending + running
        eta = round(remaining_count * avg_dur, 1)

        # Verification summary
        if failed > 0:
            ver_status = "FAILED"
        elif running > 0:
            ver_status = "VERIFYING"
        elif percent >= 100.0:
            ver_status = "VERIFIED"
        else:
            ver_status = "IN_PROGRESS"

        return {
            "progress_percent": percent,
            "elapsed_seconds": elapsed,
            "estimated_remaining_seconds": eta,
            "total_nodes": total,
            "completed_nodes": completed,
            "running_nodes": running,
            "pending_nodes": pending,
            "failed_nodes": failed,
            "skipped_nodes": skipped,
            "blocked_nodes": blocked,
            "current_executor": current_executor,
            "verification_status": ver_status,
        }
