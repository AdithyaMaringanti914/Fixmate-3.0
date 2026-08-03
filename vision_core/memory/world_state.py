from dataclasses import dataclass, field
from typing import Set

@dataclass
class WorldState:
    running_processes: Set[str] = field(default_factory=set)
    open_windows: Set[str] = field(default_factory=set)
    browser_urls: Set[str] = field(default_factory=set)
    focused_window: str = ""
    wifi_status: str = "disconnected"
