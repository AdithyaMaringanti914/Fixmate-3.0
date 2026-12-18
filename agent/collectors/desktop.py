import io
import os
import sys
import ctypes
from typing import Any, Dict, Optional, Tuple


def capture_desktop_screenshot() -> Optional[bytes]:
    """Capture full screen screenshot and return JPEG bytes."""
    try:
        from PIL import ImageGrab
        img = ImageGrab.grab(all_screens=True)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=80)
        return buf.getvalue()
    except Exception as e:
        print(f"[DesktopCollector] Screenshot grab failed: {e}")
        return None


def get_foreground_window_info() -> Dict[str, Any]:
    """Retrieve foreground window title, class, process ID, and basic UIA text dump."""
    info: Dict[str, Any] = {
        "title": "",
        "class_name": "",
        "pid": 0,
        "ui_tree_summary": "",
    }
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if hwnd:
            length = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            info["title"] = buf.value

            cls_buf = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cls_buf, 256)
            info["class_name"] = cls_buf.value

            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            info["pid"] = pid.value
    except Exception:
        pass

    # UIA Control tree dump using pywinauto if possible
    try:
        import pywinauto
        app = pywinauto.Desktop(backend="uia")
        fg = app.window(handle=hwnd)
        controls = []
        for ctrl in fg.descendants()[:25]:
            try:
                name = ctrl.window_text()
                ctrl_type = ctrl.element_info.control_type
                auto_id = ctrl.element_info.automation_id
                if name or auto_id:
                    controls.append(f"{ctrl_type}: '{name}' (id={auto_id})")
            except Exception:
                continue
        info["ui_tree_summary"] = " | ".join(controls)
    except Exception:
        pass

    return info

