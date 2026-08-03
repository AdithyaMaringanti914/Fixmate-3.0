from typing import Dict, Any, List

class ConstraintExtractor:
    def extract(self, action_dict: Dict[str, Any]) -> List[str]:
        # Placeholder for constraint extraction logic (e.g. time limits, exact matches)
        return action_dict.get("constraints", [])
