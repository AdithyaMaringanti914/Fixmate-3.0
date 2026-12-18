import threading
from typing import Dict, Any, Optional, Callable
from vision_core.models.types import DAG
from vision_core.control.event_bus import ExecutionBus, EventType
from vision_core.control.instruction_merger import InstructionMerger
from vision_core.control.workflow_editor import WorkflowEditor

class PlannerSynchronizer:
    """
    Synchronizes atomic re-planning and instruction merging operations
    with active FSM thread execution.
    Sequence: Pause FSM -> Snapshot -> Modify remaining DAG -> Validate -> Resume FSM.
    """
    def __init__(self, fsm: Optional[Any] = None, event_bus: Optional[ExecutionBus] = None):
        self.fsm = fsm
        self.bus = event_bus or ExecutionBus.get_instance()
        self.merger = InstructionMerger()
        self.editor = WorkflowEditor()
        self._sync_lock = threading.Lock()

    def sync_edit_prompt(self, current_dag: DAG, new_prompt: str, pause_fn: Callable, resume_fn: Callable) -> DAG:
        with self._sync_lock:
            self.bus.publish(EventType.REPLAN_REQUESTED, {"new_prompt": new_prompt})
            pause_fn()
            try:
                self.merger.merge_instruction(current_dag, current_goal=new_prompt, new_instruction=new_prompt)
                self.bus.publish(EventType.INSTRUCTION_UPDATED, {"prompt": new_prompt, "status": "merged"})
            finally:
                resume_fn()
            return current_dag

    def sync_inject_instruction(self, current_dag: DAG, instruction: str, pause_fn: Callable, resume_fn: Callable) -> DAG:
        with self._sync_lock:
            self.bus.publish(EventType.REPLAN_REQUESTED, {"instruction": instruction})
            pause_fn()
            try:
                injected = self.merger.merge_instruction(current_dag, current_goal="", new_instruction=instruction)
                self.bus.publish(EventType.INSTRUCTION_UPDATED, {
                    "instruction": instruction,
                    "injected_count": len(injected),
                    "status": "merged"
                })
            finally:
                resume_fn()
            return current_dag
