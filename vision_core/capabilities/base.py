from abc import ABC, abstractmethod
from typing import List, Any
from vision_core.models.types import SemanticAction

class BaseCapability(ABC):
    """
    Base capability interface.
    Each capability encapsulates the logic required to plan, execute, verify, and recover
    from a specific semantic action.
    """
    
    @abstractmethod
    def plan(self, action: SemanticAction) -> List[Any]:
        """Plan the capability execution into smaller steps if necessary."""
        pass
        
    @abstractmethod
    def execute(self, action: SemanticAction) -> bool:
        """Execute the capability logic."""
        pass
        
    @abstractmethod
    def verify(self, action: SemanticAction) -> bool:
        """Verify the action was successful."""
        pass
        
    @abstractmethod
    def recover(self, action: SemanticAction) -> bool:
        """Attempt to recover if verification failed."""
        pass
