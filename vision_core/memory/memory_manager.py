from typing import List, Dict, Any
from .world_state import WorldState

class MemoryManager:
    """
    Module 14: Memory
    Maintains Action History, World State, Planner State.
    """
    def __init__(self):
        self.world_state = WorldState()
        self.action_history: List[Dict[str, Any]] = []
        
    def log_action(self, node_id: str, status: str, error: str = ""):
        self.action_history.append({
            "node_id": node_id,
            "status": status,
            "error": error
        })
        
    def update_world_state(self):
        # In a real system, this queries OS APIs. For scaffolding, it's mocked.
        self.world_state.running_processes.add("browser")
        self.world_state.open_windows.add("Settings")
        self.world_state.browser_urls.add("mail.google.com")
