import time
import queue
import threading
from enum import Enum
from typing import Dict, List, Callable, Any, Optional
from dataclasses import dataclass, field

class EventType(Enum):
    WORKFLOW_STARTED = "WORKFLOW_STARTED"
    WORKFLOW_PAUSED = "WORKFLOW_PAUSED"
    WORKFLOW_RESUMED = "WORKFLOW_RESUMED"
    WORKFLOW_STOPPED = "WORKFLOW_STOPPED"
    WORKFLOW_COMPLETED = "WORKFLOW_COMPLETED"
    WORKFLOW_FAILED = "WORKFLOW_FAILED"
    
    TASK_STARTED = "TASK_STARTED"
    TASK_COMPLETED = "TASK_COMPLETED"
    TASK_FAILED = "TASK_FAILED"
    TASK_SKIPPED = "TASK_SKIPPED"
    TASK_RETRIED = "TASK_RETRIED"
    
    INSTRUCTION_UPDATED = "INSTRUCTION_UPDATED"
    REPLAN_REQUESTED = "REPLAN_REQUESTED"
    WORKFLOW_EDITED = "WORKFLOW_EDITED"
    
    WORLD_STATE_UPDATED = "WORLD_STATE_UPDATED"
    LLM_THOUGHT_UPDATED = "LLM_THOUGHT_UPDATED"
    NOTIFICATION_EMITTED = "NOTIFICATION_EMITTED"
    VOICE_COMMAND_RECEIVED = "VOICE_COMMAND_RECEIVED"

@dataclass
class Event:
    event_type: EventType
    payload: Dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)
    event_id: str = field(default_factory=lambda: f"evt_{int(time.time()*1000)}")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type.value if isinstance(self.event_type, EventType) else str(self.event_type),
            "payload": self.payload,
            "timestamp": self.timestamp,
        }

class ExecutionBus:
    """
    Thread-safe publish-subscribe Event Bus for FixMate Vision Control System.
    Supports sync handlers, queue-backed subscriber queues, and SSE stream formatting.
    """
    _instance: Optional["ExecutionBus"] = None
    _lock = threading.Lock()

    def __init__(self):
        self._handlers: Dict[EventType, List[Callable[[Event], None]]] = {}
        self._global_handlers: List[Callable[[Event], None]] = []
        self._queues: List[queue.Queue] = []
        self._history: List[Event] = []
        self._history_lock = threading.Lock()
        self._bus_lock = threading.Lock()

    @classmethod
    def get_instance(cls) -> "ExecutionBus":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = ExecutionBus()
        return cls._instance

    def subscribe(self, event_type: EventType, handler: Callable[[Event], None]) -> None:
        with self._bus_lock:
            if event_type not in self._handlers:
                self._handlers[event_type] = []
            if handler not in self._handlers[event_type]:
                self._handlers[event_type].append(handler)

    def subscribe_all(self, handler: Callable[[Event], None]) -> None:
        with self._bus_lock:
            if handler not in self._global_handlers:
                self._global_handlers.append(handler)

    def unsubscribe(self, event_type: EventType, handler: Callable[[Event], None]) -> None:
        with self._bus_lock:
            if event_type in self._handlers and handler in self._handlers[event_type]:
                self._handlers[event_type].remove(handler)

    def create_listener_queue(self, maxsize: int = 100) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=maxsize)
        with self._bus_lock:
            self._queues.append(q)
        return q

    def remove_listener_queue(self, q: queue.Queue) -> None:
        with self._bus_lock:
            if q in self._queues:
                self._queues.remove(q)

    def publish(self, event_type: EventType, payload: Dict[str, Any]) -> Event:
        event = Event(event_type=event_type, payload=payload)
        
        with self._history_lock:
            self._history.append(event)
            if len(self._history) > 1000:
                self._history.pop(0)

        with self._bus_lock:
            handlers = list(self._handlers.get(event_type, []))
            global_handlers = list(self._global_handlers)
            queues = list(self._queues)

        # Notify sync handlers
        for handler in handlers:
            try:
                handler(event)
            except Exception as e:
                print(f"[ExecutionBus Error] Handler failed for {event_type}: {e}")

        for g_handler in global_handlers:
            try:
                g_handler(event)
            except Exception as e:
                print(f"[ExecutionBus Error] Global handler failed for {event_type}: {e}")

        # Push to queue subscribers (e.g., SSE generators)
        for q in queues:
            try:
                q.put_nowait(event)
            except queue.Full:
                # Discard oldest if full
                try:
                    q.get_nowait()
                    q.put_nowait(event)
                except Exception:
                    pass

        return event

    def get_history(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._history_lock:
            recent = self._history[-limit:]
            return [e.to_dict() for e in recent]

    def clear(self) -> None:
        with self._history_lock:
            self._history.clear()

bus = ExecutionBus.get_instance()
