"""
Module 9: Browser Executor
Handles browser-specific actions (Navigate, Click, Type in DOM)
"""
from ...nlu.semantic_parser import SemanticAction
from ...core.logger import agent_logger
from ...core.world_state.world_state_manager import world_state

class BrowserExecutor:
    def __init__(self):
        pass

    def execute(self, action: SemanticAction):
        agent_logger.info(f"BrowserExecutor handling action: {action.verb} on {action.target_object.identifier if action.target_object else 'none'}")
        
        # Check if browser is already open to avoid repeatedly opening Firefox/Gmail
        browser_open = False
        for window in world_state.windows.values():
            if "firefox" in window.process_name.lower() or "chrome" in window.process_name.lower():
                browser_open = True
                break

        if action.verb.upper() == "NAVIGATE":
            url = ""
            for param in action.parameters:
                if param.key.lower() == "url":
                    url = param.value
            
            if not browser_open:
                agent_logger.info("Browser not open. Launching browser first.")
                # Launch browser logic here
            
            agent_logger.info(f"Navigating to URL: {url}")
            # Ensure we reuse tabs if possible instead of opening infinitely many tabs
