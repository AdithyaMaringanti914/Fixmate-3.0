from typing import Any, Callable, Dict, Optional, Tuple

from agent.actions.powershell_scripts import (
    POWERSHELL_SCRIPTS_REGISTRY,
)
from agent.actions.ui_windows import (
    launch_app,
    open_settings_uri,
    ui_click,
    ui_read_window,
    ui_toggle,
    ui_type,
    wait_for,
)
from agent.actions.ui_browser import BrowserManager
from agent.actions.vision_fallback import vision_fallback_click
from agent.collectors.desktop import capture_desktop_screenshot
from agent.models import RiskTier

# Strict allowlist of available tool actions
ACTION_ALLOWLIST: Dict[str, Dict[str, Any]] = {
    # System Actions
    "open_settings_uri": {
        "description": "Opens Windows Settings page via deep-link (e.g., ms-settings:network, ms-settings:sound, ms-settings:display)",
        "parameters": {"uri": "string"},
        "risk": "low",
    },
    "run_powershell": {
        "description": "Executes a pre-approved parameterized PowerShell script (flush_dns, renew_ip, reset_winsock, restart_service, kill_process, clear_temp, set_power_plan, disable_startup_item, restart_network_adapter, run_sfc, run_dism)",
        "parameters": {"script_id": "string", "name": "optional string", "pid": "optional int", "plan": "optional string"},
        "risk": "depends_on_script",
    },
    "launch_app": {
        "description": "Launches a standard Windows application by name (notepad, calc, cmd, etc.)",
        "parameters": {"name": "string"},
        "risk": "low",
    },
    # UI Automation Actions
    "ui_find": {
        "description": "Verifies existence of a window or UI element using UIA",
        "parameters": {"window_title": "string", "selector": "dict"},
        "risk": "low",
    },
    "ui_click": {
        "description": "Clicks a UI control identified by window_title, name, automation_id, or control_type",
        "parameters": {"selector": "dict"},
        "risk": "low",
    },
    "ui_type": {
        "description": "Types text into a focused window or control",
        "parameters": {"selector": "dict", "text": "string"},
        "risk": "low",
    },
    "ui_select": {
        "description": "Selects a value in a dropdown or combo box",
        "parameters": {"selector": "dict", "value": "string"},
        "risk": "low",
    },
    "ui_toggle": {
        "description": "Toggles a checkbox or switch control",
        "parameters": {"selector": "dict"},
        "risk": "low",
    },
    "ui_read_window": {
        "description": "Reads text and hierarchy of controls inside a window",
        "parameters": {"window_title": "optional string"},
        "risk": "low",
    },
    "screenshot": {
        "description": "Captures desktop screenshot for visual analysis",
        "parameters": {},
        "risk": "low",
    },
    "wait_for": {
        "description": "Waits for an application to reach an idle state or a condition",
        "parameters": {"condition": "string", "timeout": "int"},
        "risk": "low",
    },
    "vision_fallback_click": {
        "description": "Visual fallback to locate control on screen via screenshot and click coordinates",
        "parameters": {"instruction": "string"},
        "risk": "low",
    },
    # Browser Actions
    "browser_open": {
        "description": "Opens a URL in Playwright browser",
        "parameters": {"url": "string"},
        "risk": "low",
    },
    "browser_click": {
        "description": "Clicks an element on web page by text or CSS selector",
        "parameters": {"selector": "string"},
        "risk": "low",
    },
    "browser_type": {
        "description": "Types text into input field in browser",
        "parameters": {"selector": "string", "text": "string"},
        "risk": "low",
    },
    "browser_read_page": {
        "description": "Reads title and text content of current browser web page",
        "parameters": {},
        "risk": "low",
    },
    "browser_screenshot": {
        "description": "Takes a screenshot of the active browser page",
        "parameters": {},
        "risk": "low",
    },
    "browser_clear_cache": {
        "description": "Clears cookies and session storage in the browser",
        "parameters": {},
        "risk": "low",
    },
    "browser_list_extensions": {
        "description": "Lists installed browser extensions and profiles",
        "parameters": {},
        "risk": "low",
    },
    # Freefall Visual Agent Actions (Windows Graphics Capture + UIA)
    "freefall_gui_preview": {
        "description": "Runs Freefall in dry-run mode to visually observe the screen and plan GUI steps without clicking or typing",
        "parameters": {"instruction": "string", "private_app": "optional string"},
        "risk": "low",
    },
    "freefall_gui_action": {
        "description": "Executes an approved visual GUI fix via Freefall in supervised background mode (scoped to private_app) or guide mode",
        "parameters": {"instruction": "string", "private_app": "optional string", "mode": "optional string (dry-run|guide|background)"},
        "risk": "medium",
    },
}


def get_action_risk_tier(action: str, args: Dict[str, Any]) -> RiskTier:
    """Returns the risk tier (low | medium | high) for any planned action."""
    if action not in ACTION_ALLOWLIST:
        return "high"

    if action == "run_powershell":
        script_id = args.get("script_id", "").lower()
        if script_id in ["reset_winsock", "run_sfc", "run_dism", "restart_network_adapter"]:
            return "high"
        if script_id in ["kill_process", "disable_startup_item"]:
            return "medium"
        return "low"

    return ACTION_ALLOWLIST[action].get("risk", "low")


def execute_action(action: str, args: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Executes a single allowlisted tool action.
    Rejects any unlisted action or arbitrary shell command.
    """
    if action not in ACTION_ALLOWLIST:
        return False, f"Action '{action}' is not in the allowed tools registry."

    try:
        if action == "open_settings_uri":
            return open_settings_uri(args.get("uri", ""))

        if action == "launch_app":
            return launch_app(args.get("name", ""))

        if action == "run_powershell":
            script_id = args.get("script_id", "").lower()
            if script_id not in POWERSHELL_SCRIPTS_REGISTRY:
                return False, f"PowerShell script '{script_id}' is not in the pre-approved registry."
            func = POWERSHELL_SCRIPTS_REGISTRY[script_id]
            return func(args)

        if action == "ui_find":
            win_title = args.get("window_title", "")
            ok, text = ui_read_window(win_title)
            return ok, text[:300] if ok else text

        if action == "ui_click":
            selector = args.get("selector") or args
            return ui_click(selector)

        if action == "ui_type":
            selector = args.get("selector") or args
            text = args.get("text", "")
            return ui_type(selector, text)

        if action == "ui_toggle" or action == "ui_select":
            selector = args.get("selector") or args
            return ui_toggle(selector)

        if action == "ui_read_window":
            return ui_read_window(args.get("window_title"))

        if action == "screenshot":
            raw = capture_desktop_screenshot()
            return raw is not None, f"Captured screenshot ({len(raw or b'')} bytes)"

        if action == "wait_for":
            return wait_for(args.get("condition", "idle"), int(args.get("timeout", 3)))

        if action == "vision_fallback_click":
            return vision_fallback_click(args.get("instruction", ""))

        if action == "browser_open":
            bm = BrowserManager.get_instance()
            return bm.open(args.get("url", ""))

        if action == "browser_click":
            bm = BrowserManager.get_instance()
            return bm.click(args.get("selector", ""))

        if action == "browser_type":
            bm = BrowserManager.get_instance()
            return bm.type_text(args.get("selector", ""), args.get("text", ""))

        if action == "browser_read_page":
            bm = BrowserManager.get_instance()
            return bm.read_page()

        if action == "browser_screenshot":
            bm = BrowserManager.get_instance()
            ok, raw = bm.screenshot()
            return ok, f"Browser screenshot captured ({len(raw)} bytes)"

        if action == "browser_clear_cache":
            bm = BrowserManager.get_instance()
            return bm.clear_cache()

        if action == "browser_list_extensions":
            from agent.collectors.browser import collect_browser_evidence
            ev = collect_browser_evidence()
            return True, f"Installed browsers & extensions: {ev.get('extension_counts')}"

        if action == "freefall_gui_preview":
            from agent.actions.freefall_bridge import FreefallBridge
            bridge = FreefallBridge.get_instance()
            ok, msg, _ = bridge.preview_plan(
                instruction=args.get("instruction", ""),
                private_app=args.get("private_app"),
            )
            return ok, msg

        if action == "freefall_gui_action":
            from agent.actions.freefall_bridge import FreefallBridge
            bridge = FreefallBridge.get_instance()
            ok, msg, _ = bridge.execute_supervised(
                instruction=args.get("instruction", ""),
                private_app=args.get("private_app"),
                mode=args.get("mode"),
            )
            return ok, msg

        return False, f"Unhandled action implementation: {action}"
    except Exception as e:
        return False, f"Action '{action}' execution error: {e}"


def get_allowed_actions_documentation() -> str:
    """Format documentation of all allowlisted actions for LLM prompt."""
    lines = []
    for name, spec in ACTION_ALLOWLIST.items():
        params = ", ".join(f"{k}: {v}" for k, v in spec.get("parameters", {}).items())
        lines.append(f"- {name}({params}): {spec.get('description')} [Default Risk: {spec.get('risk')}]")
    lines.append("Pre-approved PowerShell script IDs: flush_dns, renew_ip, reset_winsock (high), restart_service, kill_process (medium), clear_temp, set_power_plan, disable_startup_item, restart_network_adapter (high), run_sfc (high), run_dism (high).")
    return "\n".join(lines)

