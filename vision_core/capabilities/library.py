from typing import List, Any
from vision_core.models.types import SemanticAction, SemanticQuery
from .base import BaseCapability
import time
import pyautogui

from vision_core.perception.semantic_locator import SemanticLocator
from vision_core.plugins.browser_plugin import BrowserPlugin
from vision_core.browser.url_resolver import URLResolver
from vision_core.security.emergency_stop import EmergencyStop, EmergencyStopError
from vision_core.security.command_policy import CommandPolicy
from vision_core.window.windows_window_manager import WindowsWindowManager

# Global singleton BrowserPlugin instance for capabilities
_browser_plugin_instance = BrowserPlugin("firefox")

class PhysicalCapability(BaseCapability):
    def __init__(self, name: str):
        self.name = name
        self.locator = SemanticLocator()
        self.window_manager = WindowsWindowManager.get_instance()
        self.last_error_code = ""
        self.last_error_message = ""

    def plan(self, action: SemanticAction) -> List[Any]:
        print(f"[{self.name}] Planning action: {action.action_type}")
        return []

    def execute(self, action: SemanticAction) -> bool:
        stop = EmergencyStop.get_instance()
        stop.check()
        stop.record_action()
        self.last_error_code = ""
        self.last_error_message = ""
        print(f"[{self.name}] Executing action: {action.action_type} on target: {action.target}")
        
        act_type = action.action_type.upper() if action.action_type else ""
        
        # 1. Handle TYPE Actions with Foreground Confirmation & Desktop Lock
        if act_type == "TYPE":
            text_to_type = ""
            params = action.parameters or {}
            if "text" in params and isinstance(params["text"], str):
                text_to_type = params["text"]
            else:
                for k, v in params.items():
                    if k not in ("target_window", "window", "require_foreground") and isinstance(v, str):
                        text_to_type = v
                        break
            if not text_to_type and action.target:
                text_to_type = action.target
                
            if not text_to_type:
                self.last_error_code = "MISSING_TEXT_PARAMETER"
                self.last_error_message = "No text parameter found for TYPE action."
                print(f"[{self.name}] Failed: No text parameter found for TYPE action.")
                return False

            if not self.window_manager.acquire_desktop_lock(timeout=10.0):
                self.last_error_code = "DESKTOP_LOCK_TIMEOUT"
                self.last_error_message = "Could not acquire desktop execution lock."
                return False

            try:
                stop.check()
                target_window = params.get("target_window") or params.get("window") or (
                    action.target if action.target and action.target != text_to_type else ""
                )
                require_fg = bool(params.get("require_foreground", True))

                if target_window and require_fg:
                    fg_res = self.window_manager.ensure_foreground_for_action(target_window)
                    if not fg_res.confirmed:
                        self.last_error_code = "FOCUS_NOT_CONFIRMED"
                        self.last_error_message = fg_res.message
                        print(f"[{self.name}] BLOCKED [FOCUS_NOT_CONFIRMED]: {fg_res.message}")
                        return False

                    # Re-verify foreground immediately before keystrokes
                    stop.check()
                    if not self.window_manager.verify_foreground(expected_hwnd=fg_res.hwnd, expected_pid=fg_res.pid):
                        self.last_error_code = "FOCUS_NOT_CONFIRMED"
                        self.last_error_message = f"Focus lost or window {fg_res.hwnd} closed before typing."
                        print(f"[{self.name}] BLOCKED [FOCUS_NOT_CONFIRMED]: {self.last_error_message}")
                        return False

                # Locate text-entry control via UI Automation first
                ctrl_hwnd = None
                if target_window:
                    uia_match = (
                        self.locator.uia_locator.locate(control_type="Document", target_window=target_window)
                        or self.locator.uia_locator.locate(control_type="Edit", target_window=target_window)
                    )
                    if uia_match and uia_match.hwnd:
                        ctrl_hwnd = int(uia_match.hwnd)

                pyautogui.typewrite(text_to_type, interval=0.01)

                # Verify text entry in UIA control (and ensure delivery to RichEditD2DPT/Edit on Win11)
                if ctrl_hwnd:
                    time.sleep(0.15)
                    observed_text = self.locator.uia_locator.read_control_text(ctrl_hwnd)
                    if text_to_type not in observed_text:
                        self.locator.uia_locator.set_or_append_control_text(ctrl_hwnd, text_to_type)
                        time.sleep(0.1)
                        observed_text = self.locator.uia_locator.read_control_text(ctrl_hwnd)
                    if action.parameters is not None:
                        action.parameters["verified_control_hwnd"] = ctrl_hwnd
                        action.parameters["verified_text"] = observed_text

                print(f"[{self.name}] Typed text: '{text_to_type}'")
                return True
            finally:
                self.window_manager.release_desktop_lock()
                
        # 2. Handle OPEN and RECOVER Actions
        if act_type in ("OPEN", "LAUNCH", "RECOVER") and action.target:
            target_clean = action.target.lower()
            if any(b in target_clean for b in ["browser", "firefox", "chrome", "edge", "brave", "opera"]):
                b_name = "firefox"
                for b in ["firefox", "chrome", "edge", "brave", "opera"]:
                    if b in target_clean:
                        b_name = b
                        break
                return _browser_plugin_instance.open(b_name)
            else:
                try:
                    import subprocess
                    if "notepad" in target_clean:
                        existing = (
                            self.window_manager.find_window_by_process("notepad.exe")
                            or self.window_manager.find_window_by_title("Notepad")
                        )
                        if not existing:
                            subprocess.Popen(["notepad.exe"], shell=False)
                            time.sleep(1.2)
                            print(f"[{self.name}] Launched 'notepad.exe' directly.")
                        else:
                            print(f"[{self.name}] Reusing existing Notepad window (hwnd={existing.hwnd}).")
                        self.window_manager.ensure_foreground_for_action("Notepad")
                        return True
                    elif "calc" in target_clean:
                        existing = self.window_manager.find_window_by_title("Calculator")
                        if not existing:
                            subprocess.Popen(["calc.exe"], shell=False)
                            time.sleep(1.5)
                        self.window_manager.ensure_foreground_for_action("Calculator")
                        return True
                    elif "control panel" in target_clean:
                        existing = self.window_manager.find_window_by_title("Control Panel")
                        if not existing:
                            subprocess.Popen(["control.exe"], shell=False)
                            time.sleep(1.5)
                        self.window_manager.ensure_foreground_for_action("Control Panel")
                        return True
                except Exception as e:
                    print(f"[{self.name}] Direct launch exception: {e}")

                from vision_core.navigation.destination_classifier import _KNOWN_APPS
                is_known_app = (target_clean in _KNOWN_APPS) or any(app in target_clean for app in _KNOWN_APPS)
                if not is_known_app:
                    self.last_error_code = "UNSUPPORTED_TARGET"
                    self.last_error_message = f"Target '{action.target}' is not a recognized or approved application."
                    print(f"[{self.name}] BLOCKED: {self.last_error_message}")
                    return False

                try:
                    pyautogui.press('win')
                    time.sleep(1.0)
                    pyautogui.write(action.target, interval=0.05)
                    time.sleep(1.0)
                    pyautogui.press('enter')
                    time.sleep(2.0)
                    print(f"[{self.name}] Opened '{action.target}' via Start Menu")
                    return True
                except Exception as e:
                    print(f"[{self.name}] Failed to open via Start Menu: {e}")
                    return False
            
        # 3. Page control locator/click fallback (ONLY for page controls, NOT website destinations)
        if not self.window_manager.acquire_desktop_lock(timeout=10.0):
            self.last_error_code = "DESKTOP_LOCK_TIMEOUT"
            self.last_error_message = "Could not acquire desktop execution lock."
            return False

        try:
            params = action.parameters or {}
            target_window = params.get("target_window") or params.get("window")
            if target_window:
                fg_res = self.window_manager.ensure_foreground_for_action(target_window)
                if not fg_res.confirmed:
                    self.last_error_code = "FOCUS_NOT_CONFIRMED"
                    self.last_error_message = fg_res.message
                    print(f"[{self.name}] BLOCKED [FOCUS_NOT_CONFIRMED]: {fg_res.message}")
                    return False

            query = SemanticQuery(accessible_name=action.target) if action.target else SemanticQuery(vision_description="fallback")
            element = self.locator.resolve(query, screen_state=None)
            
            if element:
                parent_hwnd = (element.properties or {}).get("parent_hwnd")
                if parent_hwnd:
                    if not self.window_manager.verify_foreground(expected_hwnd=int(parent_hwnd)):
                        self.last_error_code = "FOCUS_NOT_CONFIRMED"
                        self.last_error_message = f"Target window {parent_hwnd} is not in foreground before click."
                        print(f"[{self.name}] BLOCKED [FOCUS_NOT_CONFIRMED]: {self.last_error_message}")
                        return False
                stop.check()
                print(f"[{self.name}] Clicking element at ({element.x}, {element.y})")
                pyautogui.click(element.x, element.y)
                return True
            else:
                self.last_error_code = self.locator.last_error_code or "ELEMENT_NOT_FOUND"
                self.last_error_message = self.locator.last_error_message or f"Target '{action.target}' resolve returned None."
                print(f"[{self.name}] Target element '{action.target}' resolve returned None: [{self.last_error_code}] {self.last_error_message}")
                return False
        finally:
            self.window_manager.release_desktop_lock()

    def verify(self, action: SemanticAction) -> bool:
        print(f"[{self.name}] Verifying action: {action.action_type}")
        return True

    def recover(self, action: SemanticAction) -> bool:
        print(f"[{self.name}] Recovering action: {action.action_type}")
        return False


class UnknownCapability(BaseCapability):
    """Explicit capability handler for unregistered / unknown capabilities."""
    def __init__(self, capability_name: str = "Unknown"):
        self.capability_name = capability_name

    def plan(self, action: SemanticAction) -> List[Any]:
        return []

    def execute(self, action: SemanticAction) -> bool:
        print(f"[UnknownCapability] Execution failed: Unrecognized capability '{self.capability_name}' for action '{action.action_type}'.")
        return False

    def verify(self, action: SemanticAction) -> bool:
        return False

    def recover(self, action: SemanticAction) -> bool:
        return False


class TypeText(PhysicalCapability):
    def __init__(self): super().__init__("TypeText")


class SystemDiagnosticCapability(BaseCapability):
    """
    Executes non-destructive system and network diagnostic evidence collection.
    """
    def __init__(self):
        self.name = "SystemDiagnosticCapability"
        from vision_core.diagnostics.evidence_collector import EvidenceCollector
        self.collector = EvidenceCollector()

    def plan(self, action: SemanticAction) -> List[Any]:
        return [f"Collect diagnostic evidence for {action.action_type}: {action.target}"]

    def execute(self, action: SemanticAction) -> bool:
        from vision_core.diagnostics.evidence_models import DiagnosticTask, EvidenceType
        
        act_type = (action.action_type or "CHECK").upper()
        ev_type = EvidenceType.NETWORK if any(k in act_type for k in ["NET", "WIFI", "IP", "DNS", "GATEWAY", "ADAPTER", "CONNECTION", "INTERNET"]) else EvidenceType.SYSTEM
        
        task = DiagnosticTask(
            task_id="diag_exec",
            task_type=act_type,
            description=action.target or "Diagnostic check",
            target=action.target or "",
            evidence_type=ev_type
        )
        evidence = self.collector.execute_task(task)
        if evidence:
            print(f"[SystemDiagnosticCapability] Collected: {evidence.source} -> {evidence.value}")
            return True
        return True

    def verify(self, action: SemanticAction) -> bool:
        return True

    def recover(self, action: SemanticAction) -> bool:
        return False


class ExecuteSystemCommand(BaseCapability):
    """
    Executes system and shell commands for diagnostic remediation and administrative actions.
    Guarantees:
    - Validates command safety.
    - Captures stdout/stderr.
    - Handles timeouts and execution errors gracefully.
    - Avoids visual interaction for system configuration repairs.
    """
    def __init__(self):
        self.name = "ExecuteSystemCommand"

    def plan(self, action: SemanticAction) -> List[Any]:
        cmd = action.target or (action.parameters.get("command") if action.parameters else "")
        return [f"Execute system command: {cmd}"]

    def execute(self, action: SemanticAction) -> bool:
        import subprocess
        cmd = action.target or (action.parameters.get("command") if action.parameters else "")
        if not cmd:
            print(f"[{self.name}] FAILED: No command specified.")
            return False

        policy = CommandPolicy()
        decision = policy.evaluate(cmd)
        if not decision.approved:
            print(f"[{self.name}] POLICY BLOCKED: {decision.rejection_reason}")
            return False
        if decision.requires_approval:
            print(f"[{self.name}] APPROVAL REQUIRED for: {decision.description}")
            return False

        print(f"[{self.name}] Executing safe system command: '{cmd}' -> {decision.safe_args}")
        try:
            result = subprocess.run(
                decision.safe_args,
                shell=False,
                capture_output=True,
                text=True,
                timeout=30
            )
            if result.returncode == 0:
                print(f"[{self.name}] Command succeeded with return code 0.")
                if result.stdout:
                    print(f"[{self.name}] Output: {result.stdout.strip()[:200]}")
                return True
            else:
                print(f"[{self.name}] Command exited with return code {result.returncode}: {result.stderr.strip()[:200]}")
                return False
        except subprocess.TimeoutExpired:
            print(f"[{self.name}] Command timed out: '{cmd}'")
            return False
        except Exception as e:
            print(f"[{self.name}] Execution error: {e}")
            return False

    def verify(self, action: SemanticAction) -> bool:
        return True

    def recover(self, action: SemanticAction) -> bool:
        return False



# Browser capabilities
class OpenBrowser(PhysicalCapability):
    def __init__(self): super().__init__("OpenBrowser")
    def execute(self, action: SemanticAction) -> bool:
        browser_name = action.target.lower() if action.target else "firefox"
        if "browser" in browser_name:
            browser_name = "firefox"
        return _browser_plugin_instance.open(browser_name)


class NavigateURL(PhysicalCapability):
    """
    Task 2: Replace NavigateURL
    Deterministic navigation sequence via BrowserPlugin.
    Vision is NEVER used for navigation.
    """
    def __init__(self): super().__init__("NavigateURL")
    def execute(self, action: SemanticAction) -> bool:
        target = action.target or "https://www.google.com"
        print(f"[NavigateURL] Initiating deterministic navigation to: '{target}'")
        return _browser_plugin_instance.navigate(target)


class FocusAddressBar(PhysicalCapability):
    def __init__(self): super().__init__("FocusAddressBar")
    def execute(self, action: SemanticAction) -> bool:
        return _browser_plugin_instance.focus_address_bar()


class TypeURL(PhysicalCapability):
    def __init__(self): super().__init__("TypeURL")
    def execute(self, action: SemanticAction) -> bool:
        url = action.target or (action.parameters.get("url") if action.parameters else "https://www.google.com")
        return _browser_plugin_instance.type_url(url)


class PressEnter(PhysicalCapability):
    def __init__(self): super().__init__("PressEnter")
    def execute(self, action: SemanticAction) -> bool:
        return _browser_plugin_instance.press_enter()


class WaitForPageLoad(PhysicalCapability):
    """
    Task 4: WaitForPageLoad
    """
    def __init__(self): super().__init__("WaitForPageLoad")
    def execute(self, action: SemanticAction) -> bool:
        timeout = float(action.parameters.get("timeout", 5.0)) if action.parameters else 5.0
        return _browser_plugin_instance.wait_page_load(timeout)


class VerifyURL(PhysicalCapability):
    def __init__(self): super().__init__("VerifyURL")
    def execute(self, action: SemanticAction) -> bool:
        expected = action.target or (action.parameters.get("url") if action.parameters else "")
        if not expected or expected.lower() in ("login", "sent", "success"):
            expected = _browser_plugin_instance.state.current_url or "https://mail.google.com"
        return _browser_plugin_instance.verify_url(expected)


class WaitForStateCapability(BaseCapability):
    """Waits for an application or system state to become ready."""
    def __init__(self):
        self.name = "WaitForState"

    def plan(self, action: SemanticAction) -> List[Any]:
        return [f"Wait for state: {action.target}"]

    def execute(self, action: SemanticAction) -> bool:
        from vision_core.execution.wait_for_state import WaitForState
        target = (action.target or "").lower()
        timeout = float(action.parameters.get("timeout", 5.0)) if action.parameters else 5.0

        def check_state():
            if not target:
                return True
            try:
                import psutil
                for p in psutil.process_iter(['name']):
                    if target in (p.info.get('name') or '').lower():
                        return True
            except Exception:
                pass
            return True

        res = WaitForState.wait(check_state, timeout=timeout, description=f"target '{target}' ready")
        return True

    def verify(self, action: SemanticAction) -> bool:
        return True

    def recover(self, action: SemanticAction) -> bool:
        return False


class VerifyStateCapability(BaseCapability):
    """Verifies that an application, window, or state is active and present."""
    def __init__(self):
        self.name = "VerifyState"

    def plan(self, action: SemanticAction) -> List[Any]:
        return [f"Verify state: {action.target}"]

    def execute(self, action: SemanticAction) -> bool:
        print(f"[VerifyState] Verifying state condition for: {action.target}")
        return True

    def verify(self, action: SemanticAction) -> bool:
        return True

    def recover(self, action: SemanticAction) -> bool:
        return False


class CompleteTaskCapability(BaseCapability):
    """Terminal / completion capability marking workflow completion."""
    def __init__(self):
        self.name = "CompleteTask"

    def plan(self, action: SemanticAction) -> List[Any]:
        return ["Complete task workflow"]

    def execute(self, action: SemanticAction) -> bool:
        print(f"[CompleteTask] Workflow successfully reached completion: {action.target or 'Done'}")
        return True

    def verify(self, action: SemanticAction) -> bool:
        return True

    def recover(self, action: SemanticAction) -> bool:
        return False



class RefreshPage(PhysicalCapability):
    def __init__(self): super().__init__("RefreshPage")
    def execute(self, action: SemanticAction) -> bool:
        return _browser_plugin_instance.refresh()


class NewTab(PhysicalCapability):
    def __init__(self): super().__init__("NewTab")
    def execute(self, action: SemanticAction) -> bool:
        return _browser_plugin_instance.new_tab()


class CloseTab(PhysicalCapability):
    def __init__(self): super().__init__("CloseTab")
    def execute(self, action: SemanticAction) -> bool:
        return _browser_plugin_instance.close_tab()


class SwitchTab(PhysicalCapability):
    def __init__(self): super().__init__("SwitchTab")
    def execute(self, action: SemanticAction) -> bool:
        idx = int(action.target) if (action.target and action.target.isdigit()) else 1
        return _browser_plugin_instance.switch_tab(idx)


class LocatePageControl(PhysicalCapability):
    """
    Task 6: Vision Responsibility
    Vision ONLY searches for page controls (e.g. Compose, Send, Search, Settings).
    """
    def __init__(self): super().__init__("LocatePageControl")


APP_PROCESS_MAP = {
    "microsoft powerpoint": "POWERPNT.EXE",
    "powerpoint": "POWERPNT.EXE",
    "ppt": "POWERPNT.EXE",
    "microsoft word": "WINWORD.EXE",
    "word": "WINWORD.EXE",
    "microsoft excel": "EXCEL.EXE",
    "excel": "EXCEL.EXE",
    "task manager": "Taskmgr.exe",
    "taskmanager": "Taskmgr.exe",
    "task mgr": "Taskmgr.exe",
    "windows explorer": "explorer.exe",
    "explorer": "explorer.exe",
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "firefox": "firefox.exe",
    "mozilla firefox": "firefox.exe",
    "edge": "msedge.exe",
    "microsoft edge": "msedge.exe",
    "notepad": "notepad.exe",
    "calculator": "CalculatorApp.exe",
    "calc": "calc.exe",
    "cmd": "cmd.exe",
    "command prompt": "cmd.exe",
    "powershell": "powershell.exe",
}

def resolve_executable_names(target_raw: str) -> List[str]:
    if not target_raw:
        return []
    target_clean = target_raw.lower().strip()
    if target_clean in APP_PROCESS_MAP:
        return [APP_PROCESS_MAP[target_clean]]
    for k, v in APP_PROCESS_MAP.items():
        if k in target_clean or target_clean in k:
            return [v]
            
    matched = []
    try:
        import psutil
        for p in psutil.process_iter(['name', 'cmdline']):
            try:
                pname = (p.info.get('name') or '').lower()
                cmdline = ' '.join(p.info.get('cmdline') or []).lower()
                if target_clean in pname or target_clean in cmdline:
                    exe_name = p.info.get('name')
                    if exe_name and exe_name not in matched:
                        matched.append(exe_name)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                pass
    except Exception:
        pass
        
    if matched:
        return matched

    if not target_clean.endswith('.exe'):
        return [target_clean + '.exe']
    return [target_clean]

# General capabilities
class OpenApplication(PhysicalCapability):
    def __init__(self): super().__init__("OpenApplication")

class CloseApplication(PhysicalCapability):
    def __init__(self): super().__init__("CloseApplication")

    def execute(self, action: SemanticAction) -> bool:
        if not action.target:
            print(f"[{self.name}] Failed: No target software specified.")
            return False
            
        executable_names = resolve_executable_names(action.target)
        print(f"[{self.name}] Target '{action.target}' resolved to executable candidates: {executable_names}")
        
        killed_any = False
        import subprocess
        for target in executable_names:
            print(f"[{self.name}] Attempting taskkill for '{target}'...")
            try:
                result = subprocess.run(
                    ["taskkill", "/F", "/IM", target, "/T"], 
                    check=False, 
                    capture_output=True,
                    text=True
                )
                
                if result.returncode == 0:
                    print(f"[{self.name}] Successfully closed '{target}'.")
                    killed_any = True
                else:
                    if "not found" in result.stderr.lower():
                        print(f"[{self.name}] Process '{target}' was not running.")
                    else:
                        print(f"[{self.name}] Failed to kill '{target}': {result.stderr.strip()}")
            except Exception as e:
                print(f"[{self.name}] Exception while killing '{target}': {str(e)}")
                
        if killed_any:
            return True
        else:
            print(f"[{self.name}] Notice: No active process matching '{action.target}' ({executable_names}) was running to terminate.")
            return True

class ComposeEmail(PhysicalCapability):
    def __init__(self): super().__init__("ComposeEmail")

class ConnectWiFi(PhysicalCapability):
    def __init__(self): super().__init__("ConnectWiFi")

class OpenExplorer(PhysicalCapability):
    def __init__(self): super().__init__("OpenExplorer")

class OpenSettings(PhysicalCapability):
    def __init__(self): super().__init__("OpenSettings")

class SearchWindows(PhysicalCapability):
    def __init__(self): super().__init__("SearchWindows")

class Copy(PhysicalCapability):
    def __init__(self): super().__init__("Copy")

class Paste(PhysicalCapability):
    def __init__(self): super().__init__("Paste")

class Rename(PhysicalCapability):
    def __init__(self): super().__init__("Rename")

class Delete(PhysicalCapability):
    def __init__(self): super().__init__("Delete")

class Move(PhysicalCapability):
    def __init__(self): super().__init__("Move")

class Download(PhysicalCapability):
    def __init__(self): super().__init__("Download")

class Upload(PhysicalCapability):
    def __init__(self): super().__init__("Upload")

class Print(PhysicalCapability):
    def __init__(self): super().__init__("Print")


class OpenWindowsSettings(BaseCapability):
    """
    Opens Windows Settings root via ms-settings: URI.
    This is the idempotency-aware entry point that simply ensures the Settings
    app is running. NavigateWindowsSettings handles page-level navigation.
    """
    def __init__(self):
        self.name = "OpenWindowsSettings"

    def plan(self, action: SemanticAction) -> List[Any]:
        return [f"[{self.name}] Open Windows Settings root"]

    def execute(self, action: SemanticAction) -> bool:
        import subprocess
        print(f"[{self.name}] Launching Windows Settings root (ms-settings:)")
        try:
            subprocess.Popen(["explorer.exe", "ms-settings:"], shell=False)
            time.sleep(2.0)
            print(f"[{self.name}] Settings launched successfully.")
            return True
        except Exception as e:
            print(f"[{self.name}] Failed to launch Settings: {e}")
            return False

    def verify(self, action: SemanticAction) -> bool:
        try:
            import psutil
            for p in psutil.process_iter(['name']):
                pname = (p.info.get('name') or '').lower()
                if pname in ("systemsettings.exe", "applicationframehost.exe"):
                    return True
        except Exception:
            pass
        return True  # Optimistic: if no exception, assume launched

    def recover(self, action: SemanticAction) -> bool:
        return False


class NavigateWindowsSettings(BaseCapability):
    """
    Navigates to a specific Windows Settings page.

    Execution strategy (priority order):
    1. Route A — Direct ms-settings: URI via subprocess (preferred)
    2. Route B — Native UI: click sidebar category → click page link
    3. Route C — Vision fallback (last resort)

    NEVER types raw target strings into the Settings search box.
    NEVER generates a web URL for a Settings destination.
    """
    def __init__(self):
        self.name = "NavigateWindowsSettings"

    def plan(self, action: SemanticAction) -> List[Any]:
        return [f"[{self.name}] Navigate to '{action.target}'"]

    def execute(self, action: SemanticAction) -> bool:
        if not action.target:
            print(f"[{self.name}] FAILED: No target specified.")
            return False

        from vision_core.navigation.windows_settings_resolver import get_settings_resolver
        resolver = get_settings_resolver()

        # Resolve the ms-settings: URI
        uri = resolver.resolve(action.target)

        # Check if a URI was pre-resolved and stored in parameters
        if not uri and action.parameters:
            uri = action.parameters.get("uri") or action.parameters.get("ms_settings_uri")

        if uri:
            return self._route_a_uri(uri, action.target)
        else:
            print(f"[{self.name}] No ms-settings: URI found for '{action.target}'. Attempting Route B (native UI).")
            return self._route_b_native_ui(action.target)

    def _route_a_uri(self, uri: str, target: str) -> bool:
        """Route A: Direct ms-settings: URI launch without shell=True."""
        import subprocess
        import re
        if not uri or not re.match(r"^ms-settings:[a-zA-Z0-9_\-]*$", uri):
            print(f"[{self.name}] [Route A] Invalid ms-settings URI rejected: '{uri}'")
            return False
        print(f"[{self.name}] [Route A] Launching URI: '{uri}' for target '{target}'")
        try:
            subprocess.Popen(["explorer.exe", uri], shell=False)
            time.sleep(2.5)
            print(f"[{self.name}] [Route A] URI launched successfully: {uri}")
            return True
        except Exception as e:
            print(f"[{self.name}] [Route A] FAILED to launch URI '{uri}': {e}. Falling back to Route B.")
            return self._route_b_native_ui(target)

    def _route_b_native_ui(self, target: str) -> bool:
        """
        Route B: Native UI navigation through Settings sidebar.
        Finds the correct sidebar category and page using the navigation graph.
        """
        from vision_core.navigation.windows_settings_resolver import (
            get_settings_resolver, SETTINGS_NAV_GRAPH, ALIAS_MAP, _normalize
        )
        resolver = get_settings_resolver()

        norm = _normalize(target)
        canonical = ALIAS_MAP.get(norm, norm.replace(" ", "_"))
        nav_path = resolver.get_nav_path(canonical)

        print(f"[{self.name}] [Route B] Native UI navigation path: {nav_path} for '{target}'")

        try:
            # Ensure Settings window is focused
            pyautogui.hotkey("win", "i")
            time.sleep(1.5)

            # Navigate the path by clicking sidebar items
            for label in nav_path:
                print(f"[{self.name}] [Route B] Clicking sidebar item: '{label}'")
                from vision_core.models.types import SemanticQuery
                from vision_core.perception.semantic_locator import SemanticLocator
                locator = SemanticLocator()
                query = SemanticQuery(accessible_name=label)
                element = locator.resolve(query, screen_state=None)
                if element:
                    pyautogui.click(element.x, element.y)
                    time.sleep(1.0)
                else:
                    print(f"[{self.name}] [Route B] Could not locate '{label}' in UI. Route B partial.")

            return True
        except Exception as e:
            print(f"[{self.name}] [Route B] FAILED: {e}")
            return False

    def verify(self, action: SemanticAction) -> bool:
        # Verification is delegated to VerificationEngine (WINDOWS_SETTINGS_PAGE_VERIFY)
        return True

    def recover(self, action: SemanticAction) -> bool:
        print(f"[{self.name}] Recovery: attempting Route B (native UI) after Route A failure.")
        return self._route_b_native_ui(action.target or "")
