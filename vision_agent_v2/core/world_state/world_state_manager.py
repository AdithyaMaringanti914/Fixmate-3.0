"""
Module 10 & 17: World State and Memory
Maintains the global state of the system to avoid infinite loops and duplicate actions.
"""
from typing import List, Dict, Any, Optional
import dataclasses
from datetime import datetime

@dataclasses.dataclass
class WindowState:
    hwnd: int
    title: str
    process_name: str
    is_focused: bool
    is_visible: bool

@dataclasses.dataclass
class BrowserState:
    active_url: str
    tabs: List[str]

@dataclasses.dataclass
class SystemState:
    clipboard_content: str
    mouse_position: tuple
    wifi_status: str
    battery_level: int
    volume_level: int

@dataclasses.dataclass
class PlannerState:
    completed_nodes: List[str] = dataclasses.field(default_factory=list)
    failed_nodes: List[str] = dataclasses.field(default_factory=list)
    running_node: Optional[str] = None
    status: str = "IDLE"

class WorldStateManager:
    """
    Singleton responsible for storing and updating the true state of the desktop world.
    """
    def __init__(self):
        self.windows: Dict[int, WindowState] = {}
        self.browser_state = BrowserState(active_url="", tabs=[])
        self.system_state = SystemState(
            clipboard_content="",
            mouse_position=(0, 0),
            wifi_status="UNKNOWN",
            battery_level=100,
            volume_level=100
        )
        self.planner_state = PlannerState()
        self.memory: Dict[str, Any] = {} # Module 17: Known layouts, recent actions
        self.last_updated = datetime.now()

    def update_windows(self, windows_list: List[WindowState]):
        self.windows = {w.hwnd: w for w in windows_list}
        self.last_updated = datetime.now()

    def get_window_by_title(self, title_substring: str) -> Optional[WindowState]:
        title_lower = title_substring.lower()
        for w in self.windows.values():
            if title_lower in w.title.lower():
                return w
        return None

    def get_window_by_process(self, process_name: str) -> Optional[WindowState]:
        proc_lower = process_name.lower()
        for w in self.windows.values():
            if proc_lower in w.process_name.lower():
                return w
        return None

    def update_planner_state(self, status: str, running_node: str = None):
        self.planner_state.status = status
        self.planner_state.running_node = running_node
        self.last_updated = datetime.now()

    def mark_node_completed(self, node_id: str):
        if node_id not in self.planner_state.completed_nodes:
            self.planner_state.completed_nodes.append(node_id)
        if node_id in self.planner_state.failed_nodes:
            self.planner_state.failed_nodes.remove(node_id)
            
    def mark_node_failed(self, node_id: str):
        if node_id not in self.planner_state.failed_nodes:
            self.planner_state.failed_nodes.append(node_id)

    def is_action_duplicate(self, action_id: str) -> bool:
        """
        Prevents repeating the same exact action endlessly.
        """
        return action_id in self.planner_state.completed_nodes

# Global singleton
world_state = WorldStateManager()
