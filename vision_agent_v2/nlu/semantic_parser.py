"""
Module 1: Natural Language Understanding
Semantic parsing of requests using strict Pydantic schemas to avoid keyword matching and raw English passed to executors.
"""
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

from ..core.llm_adapter.llm_adapter import LLMAdapter
from ..core.logger import agent_logger

# Module 5: Parameter Extraction
class SemanticParameter(BaseModel):
    key: str = Field(description="Parameter key (e.g., 'url', 'recipient', 'query')")
    value: Any = Field(description="Parameter value")

# Module 4: Object Extraction
class SemanticObject(BaseModel):
    object_type: str = Field(description="The UI object type (e.g., 'browser', 'button', 'window')")
    identifier: str = Field(description="Name or ID of the object (e.g., 'Firefox', 'Compose')")

# Module 3: Action Extraction
class SemanticAction(BaseModel):
    verb: str = Field(description="Action verb (OPEN, CLICK, TYPE, SEARCH, NAVIGATE, etc.)")
    target_object: Optional[SemanticObject] = None
    parameters: List[SemanticParameter] = Field(default_factory=list)
    confidence: float = Field(description="Confidence score between 0.0 and 1.0")
    is_destructive: bool = Field(default=False, description="True if action deletes or modifies irreversibly")

# Module 2: Goal Extraction
class ParsedGoal(BaseModel):
    goal_id: str = Field(description="Unique ID for this goal")
    description: str = Field(description="High level description of the goal")
    actions: List[SemanticAction] = Field(description="Sequential list of atomic actions required to achieve the goal")

class SemanticParser:
    def __init__(self, llm_adapter: LLMAdapter):
        self.llm_adapter = llm_adapter

    def parse_request(self, user_request: str) -> ParsedGoal:
        """
        Parses raw English into a structured ParsedGoal using the LLM Adapter.
        """
        prompt = f"""
        You are a structured semantic parser for an autonomous Computer Use Agent.
        Translate the following user request into atomic semantic actions.
        Never output raw English sentences for executors. Break everything down into VERB, TARGET, and PARAMETERS.
        
        User Request: "{user_request}"
        """
        
        agent_logger.info(f"Parsing user request: {user_request}")
        parsed_goal = self.llm_adapter.generate_structured(prompt, ParsedGoal)
        agent_logger.info(f"Extracted {len(parsed_goal.actions)} actions for goal '{parsed_goal.description}'")
        return parsed_goal
