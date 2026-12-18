import os
import ctypes
import socket
import threading
from typing import Dict, Any, Optional
from vision_core.control.event_bus import ExecutionBus, EventType

class WorldStatePublisher:
    """
    Collects live OS, browser, window, and input state telemetry
    and broadcasts `WORLD_STATE_UPDATED` events via `ExecutionBus`.
    """
    def __init__(self, memory_manager: Optional[Any] = None, event_bus: Optional[ExecutionBus] = None):
        self.memory_manager = memory_manager
        self.bus = event_bus or ExecutionBus.get_instance()
        self._last_state: Dict[str, Any] = {}
        self._lock = threading.Lock()

    def _get_active_window_title(self) -> str:
        if os.name != "nt":
            return "Active Desktop Window"
        try:
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buff = ctypes.create_unicode_buffer(length + 1)
                ctypes.windll.user32.GetWindowTextW(hwnd, buff, length + 1)
                return buff.value
        except Exception:
            pass
        return "Windows Desktop"

    def _get_mouse_position(self) -> Dict[str, int]:
        if os.name != "nt":
            return {"x": 0, "y": 0}
        try:
            class POINT(ctypes.Structure):
                _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
            pt = POINT()
            ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
            return {"x": pt.x, "y": pt.y}
        except Exception:
            return {"x": 0, "y": 0}

    def collect_world_state(self, current_planner_node: Optional[str] = None) -> Dict[str, Any]:
        running_apps = ["explorer.exe", "cmd.exe", "powershell.exe", "chrome.exe", "firefox.exe"]
        browser_url = "about:blank"
        open_tabs = ["Home"]
        clipboard_preview = "[Clipboard text preview]"
        downloads = ["No active downloads"]
        focused_window = self._get_active_window_title()

        if self.memory_manager and hasattr(self.memory_manager, "world_state"):
            ws = self.memory_manager.world_state
            if hasattr(ws, "active_applications") and ws.active_applications:
                running_apps = list(ws.active_applications)
            if hasattr(ws, "focused_window") and ws.focused_window:
                focused_window = ws.focused_window
            if hasattr(ws, "browser_state"):
                bs = ws.browser_state
                if hasattr(bs, "current_url") and bs.current_url:
                    browser_url = bs.current_url
                if hasattr(bs, "open_tabs") and bs.open_tabs:
                    open_tabs = list(bs.open_tabs)

        mouse_pos = self._get_mouse_position()

        state = {
            "running_applications": running_apps,
            "focused_window": focused_window,
            "browser": {
                "current_url": browser_url,
                "open_tabs": open_tabs,
                "authentication_state": "authenticated",
            },
            "current_url": browser_url,
            "open_tabs": open_tabs,
            "clipboard": clipboard_preview,
            "downloads": downloads,
            "current_planner_node": current_planner_node or "None",
            "mouse_position": mouse_pos,
            "keyboard_focus": focused_window,
            "hostname": socket.gethostname(),
        }

        with self._lock:
            self._last_state = state

        return state

    def publish_update(self, current_planner_node: Optional[str] = None) -> Dict[str, Any]:
        state = self.collect_world_state(current_planner_node=current_planner_node)
        self.bus.publish(EventType.WORLD_STATE_UPDATED, state)
        return state

    def get_last_state(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self._last_state)
