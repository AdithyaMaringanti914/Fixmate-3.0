import io
import json
import re
import time
from typing import Any, Optional, Tuple


def vision_fallback_click(instruction: str, provider: Optional[Any] = None) -> Tuple[bool, str]:
    """
    Fallback when UIA cannot locate an element:
    1. Capture screenshot
    2. Ask vision-capable LLM for normalized coordinates (0-1000 or x,y) of target element
    3. Click with pyautogui
    """
    try:
        from PIL import ImageGrab
        import pyautogui

        pyautogui.FAILSAFE = True

        img = ImageGrab.grab(all_screens=False)
        w, h = img.size

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
        image_bytes = buf.getvalue()

        if not provider:
            from providers.factory import ProviderFactory
            provider = ProviderFactory.create()

        prompt = (
            f"You are a computer vision assistant. Look at this desktop screenshot and find the element described as: '{instruction}'. "
            f"Return ONLY a JSON object with the center coordinates in pixels: {{\"x\": <int>, \"y\": <int>}}. "
            f"Image dimensions are {w}x{h}."
        )

        resp = provider.vision(image_bytes, prompt)
        match = re.search(r"\{.*?\}", resp, re.DOTALL)
        if match:
            coords = json.loads(match.group(0))
            target_x = int(coords.get("x", 0))
            target_y = int(coords.get("y", 0))
            if 0 < target_x < w and 0 < target_y < h:
                pyautogui.click(target_x, target_y)
                return True, f"Vision fallback clicked element at ({target_x}, {target_y})"

        return False, f"Vision fallback could not reliably find '{instruction}' in screenshot."
    except Exception as e:
        return False, f"Vision fallback error: {e}"
