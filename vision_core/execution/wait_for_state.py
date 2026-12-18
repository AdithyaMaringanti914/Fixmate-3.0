import time
from typing import Callable, Any, Optional
from dataclasses import dataclass


@dataclass
class WaitConditionResult:
    satisfied: bool
    elapsed: float
    message: str = ""


class WaitForState:
    """
    Wait-For-State Engine.
    Guarantees asynchronous operations stabilize before proceeding to the next step.
    Prevents race conditions where actions fire before target apps/windows are ready.
    """

    @staticmethod
    def wait(
        condition_fn: Callable[[], bool],
        timeout: float = 10.0,
        poll_interval: float = 0.05,
        stability_duration: float = 0.0,
        description: str = "state condition"
    ) -> WaitConditionResult:
        start_time = time.time()
        stable_start: Optional[float] = None

        print(f"[WaitForState] Waiting for {description} (timeout={timeout}s)...")

        while (time.time() - start_time) < timeout:
            try:
                is_met = condition_fn()
            except Exception as e:
                is_met = False

            if is_met:
                if stability_duration <= 0.0:
                    elapsed = time.time() - start_time
                    print(f"[WaitForState] Condition '{description}' satisfied in {elapsed:.2f}s.")
                    return WaitConditionResult(satisfied=True, elapsed=elapsed, message="Satisfied")

                if stable_start is None:
                    stable_start = time.time()
                elif (time.time() - stable_start) >= stability_duration:
                    elapsed = time.time() - start_time
                    print(f"[WaitForState] Condition '{description}' stabilized in {elapsed:.2f}s.")
                    return WaitConditionResult(satisfied=True, elapsed=elapsed, message="Stabilized")
            else:
                stable_start = None

            time.sleep(poll_interval)

        elapsed = time.time() - start_time
        print(f"[WaitForState] TIMEOUT: Condition '{description}' was not satisfied after {elapsed:.2f}s.")
        return WaitConditionResult(satisfied=False, elapsed=elapsed, message=f"Timeout waiting for {description}")
