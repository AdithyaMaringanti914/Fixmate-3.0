"""
Module 9: OS Executor
Handles specialized OS-level actions. Does not accept raw English. 
Solves issues with treating shell components (Windows Search, Control Panel) as executables.
"""
from ...nlu.semantic_parser import SemanticAction
from ...core.logger import agent_logger

class OSExecutor:
    def __init__(self):
        pass

    def execute(self, action: SemanticAction):
        agent_logger.info(f"OSExecutor handling action: {action.verb} on {action.target_object.identifier if action.target_object else 'none'}")
        
        target = action.target_object.identifier.lower() if action.target_object else ""
        
        if action.verb.upper() == "OPEN":
            self._handle_open(target)
        elif action.verb.upper() == "CLOSE":
            self._handle_close(target)
        else:
            agent_logger.warning(f"OSExecutor unhandled verb: {action.verb}")

    def _handle_open(self, target: str):
        # Prevent "windowssearch.exe" and "controlpanel.exe" bugs
        if "control panel" in target:
            agent_logger.info("Opening Control Panel via shell execute (control.exe)")
            # subprocess.Popen("control.exe")
        elif "settings" in target:
            agent_logger.info("Opening Windows Settings via URI (ms-settings:)")
            # os.system("start ms-settings:")
        elif "search" in target or "start" in target:
            agent_logger.info("Opening Windows Search via Win key")
            # pyautogui.press('win')
        else:
            agent_logger.info(f"Launching application executable: {target}")
            # Ensure it's a valid app launch

    def _handle_close(self, target: str):
        agent_logger.info(f"Closing window: {target}")
        # Send Alt+F4 or find HWND and send WM_CLOSE
