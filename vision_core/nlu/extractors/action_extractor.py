from typing import Dict, Any

class ActionExtractor:
    def extract(self, action_dict: Dict[str, Any]) -> str:
        # Standardizes actions to uppercase enum-like strings
        return str(action_dict.get("action_type", "UNKNOWN")).upper()
