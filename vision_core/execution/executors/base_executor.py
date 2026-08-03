from abc import ABC, abstractmethod
from typing import Dict, Any, Tuple
from vision_core.models.types import SemanticAction

class BaseExecutor(ABC):
    @abstractmethod
    def execute(self, action: SemanticAction) -> Tuple[bool, str]:
        pass
