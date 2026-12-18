import time
from typing import Dict, Any, Optional
from vision_core.control.execution_manager import ExecutionManager
from vision_core.control.event_bus import ExecutionBus, EventType, Event

class HUDController:
    """
    Controller connecting the underlying execution manager & event bus
    with the Tkinter HUD floating window and Web UI event subscribers.
    """
    def __init__(self, manager: Optional[ExecutionManager] = None, hud_instance: Optional[Any] = None):
        self.manager = manager or ExecutionManager.get_instance()
        self.hud_instance = hud_instance
        self.bus = ExecutionBus.get_instance()

        # Subscribe HUD to event bus
        self.bus.subscribe_all(self._on_event)

    def attach_hud(self, hud_instance: Any) -> None:
        self.hud_instance = hud_instance

    def _on_event(self, event: Event) -> None:
        if not self.hud_instance:
            return

        payload = event.payload
        e_type = event.event_type

        line = ""
        if e_type == EventType.TASK_STARTED:
            line = f"▶ [{payload.get('capability')}] Node {payload.get('node_id')} started"
        elif e_type == EventType.TASK_COMPLETED:
            line = f"✅ [{payload.get('capability')}] Node {payload.get('node_id')} completed ({payload.get('duration')}s)"
        elif e_type == EventType.TASK_FAILED:
            line = f"❌ Node {payload.get('node_id')} failed: {payload.get('failure_reason')}"
        elif e_type == EventType.TASK_SKIPPED:
            line = f"⏭️ Node {payload.get('node_id')} skipped by user"
        elif e_type == EventType.WORKFLOW_PAUSED:
            line = "⏸️ Workflow PAUSED by user"
        elif e_type == EventType.WORKFLOW_RESUMED:
            line = "▶ Workflow RESUMED"
        elif e_type == EventType.INSTRUCTION_UPDATED:
            line = f"⚡ Live instruction injected: {payload.get('instruction') or payload.get('prompt')}"
        elif e_type == EventType.LLM_THOUGHT_UPDATED:
            line = f"⚡ Thinking: {payload.get('thought')}"
        elif e_type == EventType.NOTIFICATION_EMITTED:
            line = f"🔔 [{payload.get('title')}] {payload.get('message')}"

        if line and hasattr(self.hud_instance, "push"):
            try:
                self.hud_instance.push(line)
            except Exception:
                pass

    def get_ui_summary(self) -> Dict[str, Any]:
        return self.manager.get_full_control_state()
