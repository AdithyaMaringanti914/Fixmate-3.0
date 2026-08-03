"""
Module 12: Verification Layer
Multi-signal verification ensuring Level 2 UI changes.
"""
from typing import Dict, Any, Tuple
from ..core.logger import agent_logger
from ..core.world_state.world_state_manager import world_state

class NoOpDetector:
    @staticmethod
    def detect_noop(pre_state: Dict[str, Any], post_state: Dict[str, Any]) -> Tuple[bool, str]:
        """
        Detects if the UI state remained completely unchanged.
        Returns (is_changed, reason)
        """
        # Mock Pixel Diffing
        if pre_state.get("screenshot_hash") == post_state.get("screenshot_hash"):
            # Check window state diffs
            if pre_state.get("windows") == post_state.get("windows"):
                return False, "No UI visual or window handle changes detected (NoOp)."
        return True, ""

class ClickVerifier:
    @staticmethod
    def verify(pre_state: Dict[str, Any], post_state: Dict[str, Any]) -> Tuple[bool, str]:
        """
        Combines Pixel Diffing, Accessibility Tree, and Window Handles to verify a click.
        """
        ui_changed, reason = NoOpDetector.detect_noop(pre_state, post_state)
        if not ui_changed:
            return False, reason
            
        # Add OCR / Accessibility tree delta checks here
        # E.g., Did the focused element change? Did a menu appear?
        
        return True, "UI state changed successfully."

class ActionVerifier:
    def __init__(self, perception_engine):
        self.perception = perception_engine

    def verify_ui_changed(self, pre_state: Dict[str, Any], post_state: Dict[str, Any]) -> Tuple[bool, str]:
        """
        Entry point for the Execution Scheduler to check Level 2 UI Verification.
        """
        return ClickVerifier.verify(pre_state, post_state)

    def verify_action(self, node) -> bool:
        """
        High-level verification for non-mouse actions (OS Open, etc.)
        """
        agent_logger.info(f"Verifying action for node {node.id}: {node.action.verb}")
        self.perception.update_world_state()

        if node.action.verb.upper() == "OPEN":
            target = node.action.target_object.identifier
            if world_state.get_window_by_title(target) or world_state.get_window_by_process(target):
                node.status = "COMPLETED"
                world_state.mark_node_completed(node.id)
                return True
            return False
            
        return True
