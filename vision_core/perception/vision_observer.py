import json
import pyautogui
import io
from typing import List, Any
from vision_core.models.types import SemanticAction
from providers.factory import ProviderFactory
from vision_core.perception.hud_masker import HUDMasker
from vision_core.models.types import HUDLayout

class VisionObserver:
    """
    Module: Vision Observer
    Vision strictly observes the screen. It never decides actions.
    Answers concrete questions based on screen pixels/context.
    """
    def __init__(self, provider: Any = None):
        self.hud_masker = HUDMasker()
        self.hud_layout = None
        self._provider = provider

    @property
    def provider(self):
        if self._provider is not None:
            return self._provider
        try:
            from providers.factory import ProviderFactory
            return ProviderFactory.create()
        except Exception:
            return None

    @provider.setter
    def provider(self, val):
        self._provider = val
        
    def set_hud_layout(self, layout: HUDLayout):
        """Updates the dynamic HUD layout coordinates."""
        self.hud_layout = layout
        
    def _preprocess_screenshot(self, image):
        """Applies HUD masking before any visual processing."""
        if self.hud_layout:
            return self.hud_masker.process_screenshot(image, self.hud_layout, strategy="rectangle")
        return image

    def get_visible_applications(self) -> List[str]:
        """Returns a list of applications currently visible on screen."""
        return []

    def get_focused_window(self) -> str:
        """Returns the name of the currently focused window."""
        return ""

    def did_action_succeed(self, action: SemanticAction) -> bool:
        """
        Visually checks if the last action succeeded.
        E.g., if action was "Click Compose", it checks if the Compose window is visible.
        """
        print(f"[VisionObserver] Observing outcome of action: {action.action_type} on {action.target}")
        
        try:
            screenshot = pyautogui.screenshot()
            processed_img = self._preprocess_screenshot(screenshot)
            img_byte_arr = io.BytesIO()
            processed_img.save(img_byte_arr, format='PNG')
            img_bytes = img_byte_arr.getvalue()
        except Exception as e:
            print(f"[VisionObserver] Screenshot capture failed: {e}. Visual verification returned False.")
            return False
        
        prompt = (
            f"I just executed the action '{action.action_type}' on the target '{action.target}'. "
            f"With parameters: {action.parameters}. "
            "Look at this screenshot. Did the action succeed? For example, if I opened an app, is it visible? "
            "If I typed text, is the text visible? "
            "Respond ONLY with a JSON object like this: {\"success\": true} or {\"success\": false}."
        )
        
        try:
            if not self.provider:
                print("[VisionObserver] No vision provider configured. Visual verification returned False.")
                return False
            response_text = self.provider.vision(img_bytes, prompt)
            start_idx = response_text.find('{')
            end_idx = response_text.rfind('}')
            if start_idx != -1 and end_idx != -1:
                json_str = response_text[start_idx:end_idx+1]
                data = json.loads(json_str)
                if "success" in data:
                    success = bool(data["success"])
                    print(f"[VisionObserver] Verification result: {success}")
                    return success
                    
            print("[VisionObserver] Could not parse Boolean success from LLM response. Visual verification returned False.")
            return False
        except Exception as e:
            print(f"[VisionObserver] Error during vision verification: {e}")
            return False
