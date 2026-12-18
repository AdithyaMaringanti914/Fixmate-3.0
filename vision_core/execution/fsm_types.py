from enum import Enum, auto

class ExecutionState(Enum):
    IDLE = auto()
    PLAN = auto()
    EXECUTE = auto()
    WAIT = auto()
    VERIFY = auto()
    UPDATE_WORLD = auto()
    NEXT_NODE = auto()
    FINISHED = auto()
    ERROR = auto()
    PAUSED = auto()
    REPLANNING = auto()
    CANCELLED = auto()
    STEPPING = auto()

