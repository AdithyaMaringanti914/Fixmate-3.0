from typing import Any, Dict, List
import json

from vision_core.models.types import Goal, SemanticAction
from .extractors.goal_extractor import GoalExtractor
from .extractors.action_extractor import ActionExtractor
from .extractors.object_extractor import ObjectExtractor
from .extractors.parameter_extractor import ParameterExtractor
from .extractors.constraint_extractor import ConstraintExtractor

class SemanticParser:
    """
    Module 1: Semantic Parser
    Extracts Goals, Actions, Objects, Parameters, Constraints, Dependencies
    """
    def __init__(self, llm_client: Any):
        self.llm_client = llm_client
        self.goal_extractor = GoalExtractor()
        self.action_extractor = ActionExtractor()
        self.object_extractor = ObjectExtractor()
        self.parameter_extractor = ParameterExtractor()
        self.constraint_extractor = ConstraintExtractor()
        
    def parse(self, sentence: str) -> Goal:
        # Prompt the LLM for structured extraction
        prompt = f"""
You are a highly structured semantic parser.
Extract all semantic information from the following user sentence.
Output MUST be a strictly valid JSON object, with NO markdown formatting, NO backticks.
Sentence: "{sentence}"

Output format:
{{
  "goal_id": "a_snake_case_identifier",
  "description": "Short description of the goal",
  "actions": [
    {{
      "action_type": "The verb/action (e.g., OPEN, COMPOSE, CONNECT)",
      "target": "The primary object (e.g., Firefox, WiFi Panel)",
      "parameters": {{"key": "value"}}
    }}
  ],
  "parameters": {{"global_params": "value"}}
}}
"""
        
        try:
            if not self.llm_client:
                raise ValueError("LLM client required for semantic parsing.")
                
            response = self.llm_client.chat.completions.create(
                model="llama3-70b-8192", 
                messages=[{"role": "user", "content": prompt}],
                max_tokens=1000,
            )
            raw_content = response.choices[0].message.content
            raw_content = raw_content.replace('```json', '').replace('```', '').strip()
            parsed_json = json.loads(raw_content)
            
            # Module 5: Goal Extraction
            goal = self.goal_extractor.extract(parsed_json)
            
            # Process sub-extractors
            for action_dict in parsed_json.get("actions", []):
                # Module 2: Action Extraction
                action_type = self.action_extractor.extract(action_dict)
                # Module 3: Object Extraction
                target = self.object_extractor.extract(action_dict)
                # Module 4: Parameter Extraction
                params = self.parameter_extractor.extract(action_dict)
                # Constraints (placeholder)
                self.constraint_extractor.extract(action_dict)
                
                goal.actions.append(SemanticAction(
                    action_type=action_type,
                    target=target,
                    parameters=params
                ))
            
            return goal
            
        except Exception as e:
            print(f"Semantic parsing failed: {e}")
            # Fallback Empty Goal
            return Goal(goal_id="error", description="Parsing Error")
