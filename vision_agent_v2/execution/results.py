from typing import Optional
from dataclasses import dataclass

@dataclass
class ClickResult:
    issued: bool
    cursor_reached: bool
    mouse_down: bool
    mouse_up: bool
    ui_changed: bool
    verification_passed: bool
    failure_reason: Optional[str] = None
    
@dataclass
class ExecutionResult:
    issued: bool
    verification_passed: bool
    failure_reason: Optional[str] = None
    click_result: Optional[ClickResult] = None
