import json
import io
import re
import time
from typing import Any, Optional, Union

import pyautogui

from vision_core.models.types import SemanticQuery, UIElement, TargetIntent
from providers.factory import ProviderFactory
from vision_core.security.coordinate_validator import CoordinateValidator
from vision_core.perception.uia_locator import UIALocator


class SemanticLocator:
    """
    Semantic Locator Engine.
    Preferred element location order (Sprint 2 Priority 4):
    1. Windows UI Automation / accessibility tree (UIALocator)
    2. Existing deterministic native capability (if specified in TargetIntent)
    3. Screenshot + validated vision provider
    4. Clarification or safe failure (never generate placeholder coordinates)

    Strict Invariants:
    1. Vision MUST ONLY search for physical page controls (e.g. 'Compose', 'Send', 'Search', 'Save', 'Submit').
    2. Vision is STRICTLY PROHIBITED from searching for website destinations ('Gmail', 'YouTube', etc.).
    3. Vision is STRICTLY PROHIBITED from searching for synthetic diagnostic state labels
       ('WiFi Adapter Status', 'Post-Repair Evidence', 'Diagnostic Result').
    4. Screen coordinates must be validated for boundaries, freshness, and display dimensions.
    """

    DESTINATION_KEYWORDS = {
        "gmail", "google", "youtube", "github", "chatgpt", "wikipedia",
        "openai", "mail", "http", "https", "www", "com", "org", "net"
    }

    SYNTHETIC_DIAGNOSTIC_KEYWORDS = {
        "wifi adapter status", "adapter status", "network status",
        "post-repair evidence", "pre-repair evidence", "diagnostic evidence",
        "diagnostic result", "system health status", "ip status",
        "gateway status", "dns status", "evidence", "hypothesis",
        "cpu status", "ram status", "process status",
        "network state check", "state check"
    }

    def __init__(self, provider: Any = None, uia_locator: Optional[UIALocator] = None):
        self._provider = provider
        self._coordinate_validator = CoordinateValidator()
        self.uia_locator = uia_locator or UIALocator()
        self.last_error_code: str = ""
        self.last_error_message: str = ""

    @property
    def provider(self):
        if self._provider is not None:
            return self._provider
        try:
            return ProviderFactory.create()
        except Exception:
            return None

    @provider.setter
    def provider(self, val):
        self._provider = val

    def _is_destination(self, text: str) -> bool:
        if not text:
            return False
        clean = text.lower().strip()
        words = set(re.findall(r'\b\w+\b', clean))
        if words.intersection(self.DESTINATION_KEYWORDS):
            return True
        if clean.startswith("http://") or clean.startswith("https://") or "." in clean:
            return True
        return False

    def _is_synthetic_diagnostic(self, text: str) -> bool:
        if not text:
            return False
        clean = text.lower().strip()
        for kw in self.SYNTHETIC_DIAGNOSTIC_KEYWORDS:
            if kw in clean:
                return True
        return False

    def resolve(self, query: Union[SemanticQuery, TargetIntent], screen_state: Any = None) -> Optional[UIElement]:
        """
        Resolves a semantic query or target intent against the desktop.
        Returns UIElement with validated coordinates if found, or None if blocked/not found.
        Never generates placeholder coordinates.
        """
        self.last_error_code = ""
        self.last_error_message = ""
        target_description = ""
        role_hint = None

        if isinstance(query, TargetIntent):
            target_description = query.semantic_description or query.expected_state
            if query.possible_ui_labels:
                target_description = query.possible_ui_labels[0]
            if query.api_capability:
                print(f"[SemanticLocator] Notice: Target '{target_description}' supports API capability '{query.api_capability}'. Preferring API.")
        elif isinstance(query, SemanticQuery):
            role_hint = query.role
            if query.accessible_name:
                target_description = query.accessible_name
            elif query.vision_description:
                target_description = query.vision_description
            elif query.ocr_text:
                target_description = query.ocr_text
            elif query.role:
                target_description = query.role

        if not target_description:
            self.last_error_code = "EMPTY_QUERY"
            self.last_error_message = "No valid query description provided."
            print("[SemanticLocator] Failure: Could not resolve element. No valid query description provided.")
            return None

        # GUARD 1: Block synthetic diagnostic status labels from vision search
        if self._is_synthetic_diagnostic(target_description):
            self.last_error_code = "SYNTHETIC_DIAGNOSTIC_BLOCKED"
            self.last_error_message = f"Diagnostic status label '{target_description}' cannot be located visually."
            print(
                f"[SemanticLocator] BLOCKED: Vision must NEVER search for diagnostic status labels ('{target_description}'). "
                "System state must be queried through deterministic OS/Windows APIs."
            )
            return None

        # GUARD 2: Block navigation destinations from vision search
        if self._is_destination(target_description):
            self.last_error_code = "DESTINATION_BLOCKED"
            self.last_error_message = f"Website destination '{target_description}' cannot be located visually."
            print(
                f"[SemanticLocator] BLOCKED: Vision must NEVER search for website destinations ('{target_description}'). "
                "Websites are destinations, not clickable UI elements. Browser navigation must use deterministic URLs."
            )
            return None

        # STEP 1: Offline Windows UI Automation / Accessibility Tree (Preferred)
        if self.uia_locator and self.uia_locator.available:
            try:
                uia_elem = self.uia_locator.locate(
                    name=target_description,
                    control_type=role_hint,
                )
                if uia_elem is not None:
                    print(f"[SemanticLocator] Resolved '{target_description}' via Offline Windows UIA -> ({uia_elem.x}, {uia_elem.y})")
                    return uia_elem
            except Exception as uia_exc:
                print(f"[SemanticLocator] UIA lookup warning: {uia_exc}. Proceeding to vision fallback.")
        else:
            print("[SemanticLocator] Offline Windows UIA unavailable; checking vision fallback.")

        # STEP 2: Screenshot + Validated Vision Provider
        if not self.provider:
            self.last_error_code = "VISION_PROVIDER_UNAVAILABLE"
            self.last_error_message = "UIA did not match control and no online vision provider is configured."
            print("[SemanticLocator] No vision provider configured.")
            return None

        print(f"[SemanticLocator] Capturing screen to locate page control: '{target_description}'...")

        try:
            screenshot_time = time.monotonic()
            screenshot = pyautogui.screenshot()
            screenshot_dims = (screenshot.width, screenshot.height)
            img_byte_arr = io.BytesIO()
            screenshot.save(img_byte_arr, format='PNG')
            img_bytes = img_byte_arr.getvalue()
        except Exception as e:
            self.last_error_code = "SCREENSHOT_FAILED"
            self.last_error_message = f"Screenshot capture failed: {e}"
            print(f"[SemanticLocator] Screenshot capture failed: {e}.")
            return None

        prompt = (
            f"I need to find the page control corresponding to '{target_description}' on this screen. "
            "Please respond ONLY with a JSON object containing the x and y coordinates (center of the element) "
            "like this: {\"x\": 500, \"y\": 300}. If you cannot find it, return {\"error\": \"not found\"}."
        )

        try:
            response_text = self.provider.vision(img_bytes, prompt)
            if not response_text:
                self.last_error_code = "EMPTY_VISION_RESPONSE"
                self.last_error_message = "Vision provider returned empty response."
                return None

            resp_lower = str(response_text).lower()
            if "401" in resp_lower or "unauthorized" in resp_lower or "invalid api key" in resp_lower or "authentication" in resp_lower:
                self.last_error_code = "PROVIDER_AUTH_ERROR_401"
                self.last_error_message = f"Vision provider authentication failure (401): {response_text}"
                print(f"[SemanticLocator] SAFE STOP: {self.last_error_message}")
                return None

            if "429" in resp_lower or "rate limit" in resp_lower or "quota" in resp_lower or "too many requests" in resp_lower:
                self.last_error_code = "PROVIDER_RATE_LIMIT_429"
                self.last_error_message = f"Vision provider rate limit exceeded (429): {response_text}"
                print(f"[SemanticLocator] SAFE STOP: {self.last_error_message}")
                return None

            start_idx = response_text.find('{')
            end_idx = response_text.rfind('}')
            if start_idx != -1 and end_idx != -1:
                json_str = response_text[start_idx:end_idx+1]
                data = json.loads(json_str)

                if "error" in data or "x" not in data or "y" not in data:
                    self.last_error_code = "ELEMENT_NOT_FOUND"
                    self.last_error_message = str(data.get("error", "missing x/y"))
                    print(f"[SemanticLocator] Vision model reported: {self.last_error_message}")
                    return None

                validation = self._coordinate_validator.validate(
                    data.get("x"),
                    data.get("y"),
                    screenshot_time=screenshot_time,
                    screenshot_dims=screenshot_dims,
                    confidence=data.get("confidence"),
                )
                if not validation.valid:
                    self.last_error_code = "INVALID_COORDINATES"
                    self.last_error_message = validation.rejection_reason
                    print(f"[SemanticLocator] BLOCKED invalid coordinates: {validation.rejection_reason}")
                    return None

                x = int(data["x"])
                y = int(data["y"])
                print(f"[SemanticLocator] Resolved '{target_description}' -> ({x}, {y})")
                return UIElement(x=x, y=y, width=0, height=0, properties={"match": "vision"})
            else:
                self.last_error_code = "MALFORMED_VISION_RESPONSE"
                self.last_error_message = f"Vision model returned unparseable response: {response_text}"
                print(f"[SemanticLocator] {self.last_error_message}")
                return None
        except Exception as e:
            err_str = str(e)
            err_lower = err_str.lower()
            if "401" in err_lower or "unauthorized" in err_lower or "invalid api key" in err_lower or "authentication" in err_lower:
                self.last_error_code = "PROVIDER_AUTH_ERROR_401"
                self.last_error_message = f"Vision provider authentication failure (401): {err_str}"
            elif "429" in err_lower or "rate limit" in err_lower or "quota" in err_lower or "too many requests" in err_lower:
                self.last_error_code = "PROVIDER_RATE_LIMIT_429"
                self.last_error_message = f"Vision provider rate limit exceeded (429): {err_str}"
            else:
                self.last_error_code = "VISION_PROVIDER_ERROR"
                self.last_error_message = f"Vision resolution failed: {err_str}"
            print(f"[SemanticLocator] {self.last_error_message}")
            return None
