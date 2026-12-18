import threading
import time
from typing import Optional


class EmergencyStopError(RuntimeError):
    """Raised when an operation is cancelled or limits are exceeded."""
    pass


class EmergencyStop:
    """
    Emergency cancellation and limit enforcement singleton.
    Provides immediate stop mechanism and limits action count and execution duration.
    """
    _instance: Optional["EmergencyStop"] = None
    _lock = threading.Lock()

    def __init__(self):
        self._stop_event = threading.Event()
        self._action_count = 0
        self._start_time: Optional[float] = None
        self.MAX_ACTIONS = 200
        self.MAX_DURATION_SECONDS = 300.0

    @classmethod
    def get_instance(cls) -> "EmergencyStop":
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def trigger(self) -> None:
        """Trigger immediate emergency stop."""
        self._stop_event.set()

    def reset(self) -> None:
        """Reset emergency stop state and counters."""
        self._stop_event.clear()
        self._action_count = 0
        self._start_time = None

    def check(self) -> None:
        """
        Check if emergency stop is requested or limits exceeded.
        Raises EmergencyStopError immediately.
        """
        if self._stop_event.is_set():
            raise EmergencyStopError("Emergency stop triggered")
        if self._action_count >= self.MAX_ACTIONS:
            raise EmergencyStopError(f"Action limit ({self.MAX_ACTIONS}) exceeded")
        if self._start_time is not None:
            elapsed = time.monotonic() - self._start_time
            if elapsed > self.MAX_DURATION_SECONDS:
                raise EmergencyStopError(f"Execution time limit ({self.MAX_DURATION_SECONDS}s) exceeded")

    def record_action(self) -> None:
        """Record an executed action and initialize start time if needed."""
        self.check()
        self._action_count += 1
        if self._start_time is None:
            self._start_time = time.monotonic()

    @property
    def is_stopped(self) -> bool:
        return self._stop_event.is_set()

    @property
    def action_count(self) -> int:
        return self._action_count

