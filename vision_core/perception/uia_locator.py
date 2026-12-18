import ctypes
import os
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from vision_core.models.types import UIElement
from vision_core.security.coordinate_validator import CoordinateValidator
from vision_core.window.windows_window_manager import WindowsWindowManager


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


@dataclass
class UIAControlMatch:
    name: str
    automation_id: str
    control_type: str
    enabled: bool
    visible: bool
    bounding_rectangle: Tuple[int, int, int, int]  # (left, top, right, bottom)
    hwnd: int
    parent_hwnd: int
    observed_at: float = field(default_factory=time.monotonic)
    max_age_seconds: float = 5.0

    @property
    def is_fresh(self) -> bool:
        return (time.monotonic() - self.observed_at) <= self.max_age_seconds

    @property
    def width(self) -> int:
        left, _, right, _ = self.bounding_rectangle
        return max(0, right - left)

    @property
    def height(self) -> int:
        _, top, _, bottom = self.bounding_rectangle
        return max(0, bottom - top)

    @property
    def center(self) -> Tuple[int, int]:
        left, top, right, bottom = self.bounding_rectangle
        return (left + (right - left) // 2, top + (bottom - top) // 2)


class UIALocator:
    """
    Offline Windows UI Automation / Accessibility Tree Locator.
    Locates desktop controls using:
    - Name
    - AutomationId
    - ControlType
    - Enabled
    - BoundingRectangle
    Validates:
    - Target window identity
    - Control visibility
    - Control enabled state
    - Bounding box validity
    - Observation freshness
    Never generates placeholder coordinates.
    """

    _CLASS_TO_CONTROL_TYPE = {
        "button": "Button",
        "edit": "Edit",
        "richedit": "Document",
        "richedit20w": "Document",
        "richedit50w": "Document",
        "richeditd2dpt": "Document",
        "scintilla": "Document",
        "static": "Text",
        "combobox": "ComboBox",
        "listbox": "List",
        "syslistview32": "DataGrid",
        "systreeview32": "Tree",
        "systabcontrol32": "Tab",
        "msctls_trackbar32": "Slider",
        "msctls_progress32": "ProgressBar",
        "toolbarwindow32": "ToolBar",
    }

    def __init__(self, window_manager: Optional[WindowsWindowManager] = None):
        self.window_manager = window_manager or WindowsWindowManager.get_instance()
        self.coordinate_validator = CoordinateValidator()
        self._user32 = ctypes.windll.user32 if os.name == "nt" else None
        self.available = os.name == "nt" and self._user32 is not None

    def _get_class_name(self, hwnd: int) -> str:
        if not self._user32 or not hwnd:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(256)
            self._user32.GetClassNameW(wintypes.HWND(hwnd), buf, 256)
            return buf.value.strip()
        except Exception:
            return ""

    def _get_automation_id(self, hwnd: int) -> str:
        if not self._user32 or not hwnd:
            return ""
        try:
            ctrl_id = self._user32.GetDlgCtrlID(wintypes.HWND(hwnd))
            return str(ctrl_id) if ctrl_id else ""
        except Exception:
            return ""

    def _get_bounding_rect(self, hwnd: int) -> Optional[Tuple[int, int, int, int]]:
        if not self._user32 or not hwnd:
            return None
        try:
            rect = RECT()
            ok = self._user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
            if not ok:
                return None
            return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
        except Exception:
            return None

    def inspect_window_controls(self, root_hwnd: int) -> List[UIAControlMatch]:
        """Enumerates all accessible child controls of a target HWND."""
        if not self.available or not root_hwnd:
            return []
        if not self.window_manager.is_window_valid(root_hwnd):
            return []

        controls: List[UIAControlMatch] = []
        now = time.monotonic()

        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def _enum_child(child_hwnd, lparam):
            try:
                c_hwnd = int(child_hwnd)
                visible = bool(self._user32.IsWindowVisible(child_hwnd))
                enabled = bool(self._user32.IsWindowEnabled(child_hwnd))
                name = self.window_manager.get_window_title(c_hwnd)
                cls_name = self._get_class_name(c_hwnd)
                ctrl_type = self._CLASS_TO_CONTROL_TYPE.get(cls_name.lower(), cls_name or "Control")
                auto_id = self._get_automation_id(c_hwnd)
                rect = self._get_bounding_rect(c_hwnd)
                if rect:
                    controls.append(
                        UIAControlMatch(
                            name=name,
                            automation_id=auto_id,
                            control_type=ctrl_type,
                            enabled=enabled,
                            visible=visible,
                            bounding_rectangle=rect,
                            hwnd=c_hwnd,
                            parent_hwnd=root_hwnd,
                            observed_at=time.monotonic(),
                        )
                    )
            except Exception:
                pass
            return True

        try:
            self._user32.EnumChildWindows(wintypes.HWND(root_hwnd), WNDENUMPROC(_enum_child), 0)
        except Exception:
            pass

        # Also include the root window itself at the end as a fallback container
        root_rect = self._get_bounding_rect(root_hwnd)
        if root_rect:
            root_class = self._get_class_name(root_hwnd)
            controls.append(
                UIAControlMatch(
                    name=self.window_manager.get_window_title(root_hwnd),
                    automation_id=self._get_automation_id(root_hwnd),
                    control_type=self._CLASS_TO_CONTROL_TYPE.get(root_class.lower(), root_class or "Window"),
                    enabled=bool(self._user32.IsWindowEnabled(wintypes.HWND(root_hwnd))),
                    visible=bool(self._user32.IsWindowVisible(wintypes.HWND(root_hwnd))),
                    bounding_rectangle=root_rect,
                    hwnd=root_hwnd,
                    parent_hwnd=root_hwnd,
                    observed_at=now,
                )
            )

        return controls

    def validate_control(
        self,
        match: UIAControlMatch,
        expected_parent_hwnd: Optional[int] = None,
    ) -> Tuple[bool, str]:
        if not match.is_fresh:
            return False, "STALE_OBSERVATION: Control observation is stale."

        if expected_parent_hwnd is not None and expected_parent_hwnd > 0:
            if match.parent_hwnd != expected_parent_hwnd:
                return False, f"WINDOW_IDENTITY_MISMATCH: Expected HWND {expected_parent_hwnd}, got {match.parent_hwnd}."
            if not self.window_manager.is_window_valid(expected_parent_hwnd):
                return False, f"WINDOW_CLOSED: Parent HWND {expected_parent_hwnd} is no longer valid."

        if not match.visible:
            return False, f"CONTROL_NOT_VISIBLE: Control '{match.name or match.control_type}' is hidden."

        if not match.enabled:
            return False, f"CONTROL_DISABLED: Control '{match.name or match.control_type}' is disabled."

        left, top, right, bottom = match.bounding_rectangle
        if right <= left or bottom <= top:
            return False, f"INVALID_BOUNDS: Control has non-positive area {match.bounding_rectangle}."

        cx, cy = match.center
        coord_check = self.coordinate_validator.validate(cx, cy, screenshot_time=match.observed_at)
        if not coord_check.valid:
            return False, f"OUT_OF_SCREEN_BOUNDS: {coord_check.rejection_reason}"

        return True, "VALID"

    def locate(
        self,
        name: Optional[str] = None,
        automation_id: Optional[str] = None,
        control_type: Optional[str] = None,
        target_window: Optional[str] = None,
    ) -> Optional[UIElement]:
        if not self.available:
            return None

        win_info = None
        if target_window:
            win_info = (
                self.window_manager.find_window_by_process(target_window)
                or self.window_manager.find_window_by_title(target_window)
            )
        else:
            win_info = self.window_manager.get_active_window_state()

        if not win_info or not self.window_manager.is_window_valid(win_info.hwnd):
            return None

        controls = self.inspect_window_controls(win_info.hwnd)
        if not controls:
            return None

        name_needle = (name or "").lower().strip()
        auto_needle = (automation_id or "").lower().strip()
        type_needle = (control_type or "").lower().strip()

        for ctrl in controls:
            matched = False
            if type_needle and ctrl.control_type and type_needle in ctrl.control_type.lower():
                matched = True
            elif name_needle in ("edit", "editor", "text area", "document", "notepad") and ctrl.control_type in ("Edit", "Document"):
                matched = True
            elif name_needle and ctrl.name and name_needle in ctrl.name.lower():
                matched = True
            elif auto_needle and ctrl.automation_id and auto_needle == ctrl.automation_id.lower():
                matched = True

            if not matched:
                continue

            is_valid, reason = self.validate_control(ctrl, expected_parent_hwnd=win_info.hwnd)
            if not is_valid:
                continue

            cx, cy = ctrl.center
            return UIElement(
                x=cx,
                y=cy,
                width=ctrl.width,
                height=ctrl.height,
                properties={
                    "match": "uia",
                    "name": ctrl.name,
                    "automation_id": ctrl.automation_id,
                    "control_type": ctrl.control_type,
                    "enabled": ctrl.enabled,
                    "visible": ctrl.visible,
                    "bounding_rectangle": ctrl.bounding_rectangle,
                    "hwnd": ctrl.hwnd,
                    "parent_hwnd": ctrl.parent_hwnd,
                    "observed_at": ctrl.observed_at,
                },
            )

        return None

    def read_control_text(self, hwnd: int) -> str:
        """Reads text directly from a Win32 Edit/Document control via WM_GETTEXT."""
        if not self.available or not hwnd:
            return ""
        try:
            WM_GETTEXTLENGTH = 0x000E
            WM_GETTEXT = 0x000D
            length = int(self._user32.SendMessageW(wintypes.HWND(hwnd), WM_GETTEXTLENGTH, 0, 0))
            if length <= 0:
                return ""
            buf = ctypes.create_unicode_buffer(length + 1)
            self._user32.SendMessageW(wintypes.HWND(hwnd), WM_GETTEXT, length + 1, buf)
            return buf.value
        except Exception:
            return ""

    def set_or_append_control_text(self, hwnd: int, text: str) -> bool:
        """Inserts text into a verified Win32 Edit/RichEditD2DPT control via EM_REPLACESEL."""
        if not self.available or not hwnd:
            return False
        try:
            EM_REPLACESEL = 0x00C2
            buf = ctypes.create_unicode_buffer(text)
            self._user32.SendMessageW(wintypes.HWND(hwnd), EM_REPLACESEL, 1, ctypes.cast(buf, ctypes.c_void_p).value or 0)
            return True
        except Exception:
            return False
