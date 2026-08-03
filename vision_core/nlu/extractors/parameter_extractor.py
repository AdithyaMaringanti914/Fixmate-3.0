from typing import Dict, Any

class ParameterExtractor:
    def extract(self, action_dict: Dict[str, Any]) -> Dict[str, Any]:
        params = action_dict.get("parameters", {})
        if not isinstance(params, dict):
            return {}
        # Normalize keys to lowercase for safety
        return {str(k).lower(): v for k, v in params.items()}
