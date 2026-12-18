from dataclasses import dataclass, field
from typing import Dict, Any, Optional

@dataclass
class BrowserState:
    """
    Task 5 & 12: Deterministic Browser State
    Consumed by Task Planner, FSM Execution, and Verification Engine.
    """
    browser_running: bool = False
    current_browser: str = "firefox"
    current_url: str = ""
    current_tab: str = "Tab 1"
    current_domain: str = ""
    loading_state: str = "idle"         # "idle", "loading", "complete"
    authentication_state: str = "unknown" # "logged_in", "login_required", "unknown"
    tab_count: int = 1
    focused_tab: str = "Tab 1"
    page_loaded: bool = False
    logged_in: bool = False
    current_workflow_step: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)
