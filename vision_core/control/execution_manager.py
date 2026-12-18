import time
import threading
from typing import Dict, List, Any, Optional
from vision_core.models.types import DAG, TaskNode, WorkflowItem, ExecutionStatus
from vision_core.execution.fsm_types import ExecutionState
from vision_core.control.event_bus import ExecutionBus, EventType
from vision_core.control.task_state_manager import TaskStateManager
from vision_core.control.progress_tracker import ProgressTracker
from vision_core.control.world_state_publisher import WorldStatePublisher
from vision_core.control.workflow_editor import WorkflowEditor
from vision_core.control.planner_synchronizer import PlannerSynchronizer

class ExecutionManager:
    """
    Central Command Center Manager for FixMate Autonomous Vision Agent.
    Manages multi-task workflow queues, FSM state controls, interactive task actions,
    voice commands, and real-time state telemetry.
    """
    _instance: Optional["ExecutionManager"] = None
    _lock = threading.Lock()

    def __init__(self):
        self.bus = ExecutionBus.get_instance()
        self.state_manager = TaskStateManager(self.bus)
        self.progress_tracker = ProgressTracker()
        self.world_publisher = WorldStatePublisher(event_bus=self.bus)
        self.editor = WorkflowEditor()
        self.synchronizer = PlannerSynchronizer(event_bus=self.bus)

        self.workflows: Dict[str, WorkflowItem] = {}
        self.active_workflow_id: Optional[str] = None
        self.fsm: Optional[Any] = None
        self.llm_thoughts: List[str] = []
        self._execution_lock = threading.Lock()

    @classmethod
    def get_instance(cls) -> "ExecutionManager":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = ExecutionManager()
        return cls._instance

    def attach_fsm(self, fsm: Any) -> None:
        self.fsm = fsm

    def create_workflow(self, goal: str, dag: Optional[DAG] = None) -> WorkflowItem:
        wf_id = f"wf_{int(time.time()*1000)}"
        wf = WorkflowItem(
            workflow_id=wf_id,
            goal=goal,
            status="QUEUED" if self.active_workflow_id else "RUNNING",
            dag=dag,
        )
        with self._execution_lock:
            self.workflows[wf_id] = wf
            if not self.active_workflow_id:
                self.active_workflow_id = wf_id

        self.bus.publish(EventType.WORKFLOW_STARTED, {
            "workflow_id": wf_id,
            "goal": goal,
            "status": wf.status
        })
        return wf

    def get_active_workflow(self) -> Optional[WorkflowItem]:
        with self._execution_lock:
            if self.active_workflow_id and self.active_workflow_id in self.workflows:
                return self.workflows[self.active_workflow_id]
            return None

    def pause(self) -> bool:
        wf = self.get_active_workflow()
        if wf:
            wf.status = "PAUSED"
        if self.fsm:
            self.fsm.state = ExecutionState.PAUSED
        self.bus.publish(EventType.WORKFLOW_PAUSED, {"workflow_id": wf.workflow_id if wf else None})
        self.emit_notification("Workflow Paused", "Agent execution has been paused by user.")
        return True

    def resume(self) -> bool:
        wf = self.get_active_workflow()
        if wf:
            wf.status = "RUNNING"
        if self.fsm:
            self.fsm.state = ExecutionState.NEXT_NODE
        self.bus.publish(EventType.WORKFLOW_RESUMED, {"workflow_id": wf.workflow_id if wf else None})
        self.emit_notification("Workflow Resumed", "Agent execution resumed.")
        return True

    def stop(self) -> bool:
        wf = self.get_active_workflow()
        if wf:
            wf.status = "STOPPED"
        if self.fsm:
            self.fsm.state = ExecutionState.FINISHED
        self.progress_tracker.stop()
        self.bus.publish(EventType.WORKFLOW_STOPPED, {"workflow_id": wf.workflow_id if wf else None})
        self.emit_notification("Workflow Stopped", "Agent execution stopped.")
        return True

    def cancel(self) -> bool:
        wf = self.get_active_workflow()
        if wf:
            wf.status = "CANCELLED"
        if self.fsm:
            self.fsm.state = ExecutionState.CANCELLED
        self.progress_tracker.stop()
        self.bus.publish(EventType.WORKFLOW_STOPPED, {"workflow_id": wf.workflow_id if wf else None, "reason": "cancelled"})
        return True

    def emergency_stop(self) -> bool:
        self.stop()
        self.emit_notification("Emergency Stop", "Emergency stop triggered! Halting all desktop capabilities.")
        return True

    def skip_current_step(self) -> bool:
        if self.fsm and hasattr(self.fsm, "skip_current_node"):
            return self.fsm.skip_current_node()
        wf = self.get_active_workflow()
        if wf and wf.dag:
            ready = wf.dag.get_ready_nodes()
            if ready:
                self.state_manager.on_node_skip(ready[0])
                return True
        return False

    def retry_current_step(self) -> bool:
        if self.fsm and hasattr(self.fsm, "retry_current_node"):
            return self.fsm.retry_current_node()
        wf = self.get_active_workflow()
        if wf and wf.dag:
            ready = wf.dag.get_ready_nodes()
            if ready:
                self.state_manager.on_node_retry(ready[0])
                return True
        return False

    def retry_failed_step(self) -> bool:
        wf = self.get_active_workflow()
        if wf and wf.dag:
            failed_nodes = [n for n in wf.dag.nodes.values() if n.status == ExecutionStatus.FAILED]
            if failed_nodes:
                self.state_manager.on_node_retry(failed_nodes[0])
                if self.fsm and self.fsm.state == ExecutionState.ERROR:
                    self.fsm.state = ExecutionState.NEXT_NODE
                return True
        return False

    def restart_workflow(self) -> bool:
        wf = self.get_active_workflow()
        if wf and wf.dag:
            for node in wf.dag.nodes.values():
                node.status = ExecutionStatus.PENDING
                node.retry_count = 0
                node.duration = 0.0
                node.verification_status = "UNVERIFIED"
            if self.fsm:
                self.fsm.state = ExecutionState.NEXT_NODE
            self.progress_tracker.start()
            self.bus.publish(EventType.WORKFLOW_STARTED, {"workflow_id": wf.workflow_id, "status": "RESTARTED"})
            return True
        return False

    def edit_prompt(self, new_prompt: str) -> bool:
        wf = self.get_active_workflow()
        if wf and wf.dag:
            wf.goal = new_prompt
            self.synchronizer.sync_edit_prompt(wf.dag, new_prompt, self.pause, self.resume)
            return True
        return False

    def inject_instruction(self, instruction: str) -> bool:
        wf = self.get_active_workflow()
        if wf and wf.dag:
            self.synchronizer.sync_inject_instruction(wf.dag, instruction, self.pause, self.resume)
            return True
        return False

    def push_llm_thought(self, thought: str) -> None:
        concise = thought.strip()
        if concise:
            self.llm_thoughts.append(concise)
            if len(self.llm_thoughts) > 50:
                self.llm_thoughts.pop(0)
            self.bus.publish(EventType.LLM_THOUGHT_UPDATED, {"thought": concise})

    def emit_notification(self, title: str, message: str, level: str = "info") -> None:
        self.bus.publish(EventType.NOTIFICATION_EMITTED, {
            "title": title,
            "message": message,
            "level": level,
            "timestamp": time.time()
        })

    def process_voice_command(self, raw_command: str) -> Dict[str, Any]:
        cmd = (raw_command or "").strip().lower()
        self.bus.publish(EventType.VOICE_COMMAND_RECEIVED, {"command": raw_command})
        
        if "pause" in cmd:
            self.pause()
            return {"action": "pause", "success": True, "feedback": "Paused workflow"}
        elif "resume" in cmd or "continue" in cmd:
            self.resume()
            return {"action": "resume", "success": True, "feedback": "Resumed workflow"}
        elif "skip" in cmd:
            self.skip_current_step()
            return {"action": "skip", "success": True, "feedback": "Skipped current step"}
        elif "retry" in cmd:
            self.retry_current_step()
            return {"action": "retry", "success": True, "feedback": "Retrying current step"}
        elif "stop" in cmd or "cancel" in cmd:
            self.stop()
            return {"action": "stop", "success": True, "feedback": "Stopped workflow"}
        elif "change instruction" in cmd or "new instruction" in cmd:
            parts = raw_command.split("instruction", 1)
            new_text = parts[1].strip() if len(parts) > 1 else raw_command
            self.inject_instruction(new_text)
            return {"action": "inject_instruction", "success": True, "feedback": f"Injected: {new_text}"}
        
        return {"action": "unknown", "success": False, "feedback": f"Unrecognized voice command: {raw_command}"}

    def get_full_control_state(self) -> Dict[str, Any]:
        wf = self.get_active_workflow()
        dag = wf.dag if wf else None
        
        # Build timeline nodes array
        timeline = []
        if dag:
            for nid, node in dag.nodes.items():
                timeline.append(self.state_manager.get_node_details(node))

        prog = self.progress_tracker.get_progress(dag)
        world = self.world_publisher.collect_world_state(
            current_planner_node=wf.current_node_id if wf else None
        )

        wf_list = [
            {
                "workflow_id": w.workflow_id,
                "goal": w.goal,
                "status": w.status,
                "created_at": w.created_at,
                "progress": w.progress,
                "is_active": w.workflow_id == self.active_workflow_id,
            }
            for w in self.workflows.values()
        ]

        return {
            "active_workflow_id": self.active_workflow_id,
            "goal": wf.goal if wf else "",
            "fsm_state": self.fsm.state.name if self.fsm else "IDLE",
            "timeline": timeline,
            "progress": prog,
            "world_state": world,
            "llm_thoughts": list(self.llm_thoughts[-10:]),
            "recent_events": self.bus.get_history(limit=20),
            "workflows": wf_list,
        }

execution_manager = ExecutionManager.get_instance()
