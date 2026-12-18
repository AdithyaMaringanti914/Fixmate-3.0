import time
from dataclasses import dataclass
from typing import Tuple, Optional, Any
import pyautogui


@dataclass
class CoordinateValidationResult:
    valid: bool
    rejection_reason: str = ""


class CoordinateValidator:
    """
    Validates screen coordinates before click execution.
    Protects against out-of-bounds clicks, stale screenshots,
    type errors, and resolution mismatches.
    """
    MAX_SCREENSHOT_AGE_SECONDS: float = 3.0

    def validate(
        self,
        x: Any,
        y: Any,
        screenshot_time: Optional[float] = None,
        screenshot_dims: Optional[Tuple[int, int]] = None,
        confidence: Optional[float] = None,
        **kwargs
    ) -> CoordinateValidationResult:
        # 1. Type validation
        try:
            int_x = int(x)
            int_y = int(y)
        except (ValueError, TypeError):
            return CoordinateValidationResult(
                valid=False,
                rejection_reason=f"Coordinates must be integers, got ({x!r}, {y!r})"
            )

        # 2. Query screen dimensions
        try:
            screen_w, screen_h = pyautogui.size()
        except Exception as e:
            return CoordinateValidationResult(
                valid=False,
                rejection_reason=f"Could not determine screen dimensions: {e}"
            )

        # 3. Check screen bounds
        if int_x < 0 or int_x >= screen_w or int_y < 0 or int_y >= screen_h:
            return CoordinateValidationResult(
                valid=False,
                rejection_reason=f"Coordinates ({int_x}, {int_y}) out of screen bounds ({screen_w}x{screen_h})"
            )

        # 4. Check screenshot age (freshness)
        if screenshot_time is not None:
            age = time.monotonic() - screenshot_time
            if age > self.MAX_SCREENSHOT_AGE_SECONDS or age < 0:
                return CoordinateValidationResult(
                    valid=False,
                    rejection_reason=f"Screenshot is stale (age: {age:.2f}s > {self.MAX_SCREENSHOT_AGE_SECONDS}s)"
                )

        # 5. Check screenshot dimensions match screen
        if screenshot_dims is not None:
            ss_w, ss_h = screenshot_dims
            # Allow tolerance of up to 1px for rounding / DPI scaling
            if abs(ss_w - screen_w) > 1 or abs(ss_h - screen_h) > 1:
                return CoordinateValidationResult(
                    valid=False,
                    rejection_reason=f"Screenshot dimensions ({ss_w}x{ss_h}) do not match screen ({screen_w}x{screen_h})"
                )

        return CoordinateValidationResult(valid=True)

