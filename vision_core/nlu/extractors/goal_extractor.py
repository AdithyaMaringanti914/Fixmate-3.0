from typing import Dict, Any
from vision_core.models.types import Goal

class GoalExtractor:
    def extract(self, parsed_json: Dict[str, Any]) -> Goal:
        return Goal(
            goal_id=parsed_json.get("goal_id", "unknown_goal"),
            description=parsed_json.get("description", ""),
            parameters=parsed_json.get("parameters", {})
        )
