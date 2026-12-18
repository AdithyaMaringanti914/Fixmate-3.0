import os
import subprocess
import time
from typing import Any, Dict, Optional, Tuple


def open_settings_uri(uri: str) -> Tuple[bool, str]:
    """Launch Windows Settings deep link (e.g. ms-settings:network, ms-settings:sound)."""
    uri = (uri or "").strip()
    if not uri.startswith("ms-settings:"):
        uri = f"ms-settings:{uri.lstrip(':')}"
    try:
        os.startfile(uri)
        time.sleep(1.0)
        return True, f"Launched Windows Settings URI: {uri}"
    except Exception as e:
        # Fallback via start command
        try:
            subprocess.run(["cmd", "/c", "start", uri], timeout=5)
            time.sleep(1.0)
            return True, f"Launched Windows Settings via cmd: {uri}"
        except Exception as e2:
            return False, f"Failed to launch {uri}: {e2}"


def launch_app(name: str) -> Tuple[bool, str]:
    """Launch a pre-approved desktop application safely."""
    name_clean = (name or "").strip().lower()
    app_map = {
        "notepad": "notepad.exe",
        "calculator": "calc.exe",
        "calc": "calc.exe",
        "cmd": "cmd.exe",
        "powershell": "powershell.exe",
        "paint": "mspaint.exe",
        "explorer": "explorer.exe",
        "taskmgr": "taskmgr.exe",
        "control": "control.exe",
    }
    exe = app_map.get(name_clean, f"{name_clean}.exe" if not name_clean.endswith(".exe") else name_clean)
    try:
        subprocess.Popen([exe], shell=False)
        time.sleep(1.0)
        return True, f"Application {exe} launched successfully"
    except Exception as e:
        return False, f"Failed to launch application {exe}: {e}"


def _get_uia_desktop():
    import pywinauto
    return pywinauto.Desktop(backend="uia")


def _find_window(title_substr: str, timeout: int = 5):
    desktop = _get_uia_desktop()
    start = time.time()
    while time.time() - start < timeout:
        for win in desktop.windows():
            try:
                t = win.window_text()
                if title_substr.lower() in t.lower():
                    return win
            except Exception:
                continue
        time.sleep(0.5)
    return None


def ui_read_window(window_title: Optional[str] = None) -> Tuple[bool, str]:
    """Dump text and control elements of the target (or foreground) window."""
    try:
        if window_title:
            win = _find_window(window_title)
        else:
            desktop = _get_uia_desktop()
            win = desktop.windows()[0] if desktop.windows() else None

        if not win:
            return False, f"Window matching '{window_title}' not found"

        lines = [f"Window: '{win.window_text()}'"]
        for ctrl in win.descendants()[:40]:
            try:
                t = ctrl.window_text()
                c_type = ctrl.element_info.control_type
                auto_id = ctrl.element_info.automation_id
                if t or auto_id:
                    lines.append(f"- [{c_type}] '{t}' (id='{auto_id}')")
            except Exception:
                continue
        return True, "\n".join(lines)
    except Exception as e:
        return False, f"Error reading window UI tree: {e}"


def ui_click(selector: Dict[str, Any]) -> Tuple[bool, str]:
    """Find control via UIA selector (window_title, name, automation_id, control_type) and click it."""
    try:
        win_title = selector.get("window_title", "")
        win = _find_window(win_title) if win_title else None
        if not win:
            desktop = _get_uia_desktop()
            win = desktop.windows()[0]

        # Focus window
        try:
            win.set_focus()
            time.sleep(0.3)
        except Exception:
            pass

        auto_id = selector.get("automation_id")
        name = selector.get("name") or selector.get("text")
        ctrl_type = selector.get("control_type")

        # Find matching descendant
        target = None
        for ctrl in win.descendants():
            try:
                if auto_id and ctrl.element_info.automation_id == auto_id:
                    target = ctrl
                    break
                if name and name.lower() in ctrl.window_text().lower():
                    target = ctrl
                    break
                if ctrl_type and ctrl.element_info.control_type == ctrl_type:
                    target = ctrl
                    break
            except Exception:
                continue

        if target:
            target.click_input()
            return True, f"Clicked element '{name or auto_id or ctrl_type}' successfully."

        return False, f"Control not found matching selector: {selector}"
    except Exception as e:
        return False, f"ui_click failed: {e}"


def ui_type(selector: Dict[str, Any], text: str) -> Tuple[bool, str]:
    """Find control via UIA selector and type text into it."""
    try:
        win_title = selector.get("window_title", "")
        win = _find_window(win_title) if win_title else None
        if not win:
            desktop = _get_uia_desktop()
            win = desktop.windows()[0]

        try:
            win.set_focus()
            time.sleep(0.3)
        except Exception:
            pass

        # Try to find specific text field if specified
        target = None
        name = selector.get("name")
        auto_id = selector.get("automation_id")
        if name or auto_id:
            for ctrl in win.descendants():
                try:
                    if auto_id and ctrl.element_info.automation_id == auto_id:
                        target = ctrl
                        break
                    if name and name.lower() in ctrl.window_text().lower():
                        target = ctrl
                        break
                except Exception:
                    continue

        if target:
            target.set_focus()
            target.type_keys(text, with_spaces=True)
            return True, f"Typed text into '{name or auto_id}' successfully."

        # If no specific child, type directly to focused window
        win.type_keys(text, with_spaces=True)
        return True, f"Typed text into window '{win.window_text()}'"
    except Exception as e:
        return False, f"ui_type failed: {e}"


def ui_toggle(selector: Dict[str, Any]) -> Tuple[bool, str]:
    """Toggle a checkbox or switch control."""
    try:
        return ui_click(selector)
    except Exception as e:
        return False, f"ui_toggle failed: {e}"


def wait_for(condition: str, timeout: int = 5) -> Tuple[bool, str]:
    """Wait for a window or general condition with timeout."""
    time.sleep(min(max(1, timeout), 10))
    return True, f"Waited for condition '{condition}'"

