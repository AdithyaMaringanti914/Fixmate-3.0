from typing import Dict, Any, Optional

class ObjectExtractor:
    def extract(self, action_dict: Dict[str, Any]) -> Optional[str]:
        target = action_dict.get("target")
        if target:
            return str(target).strip()
        return None
