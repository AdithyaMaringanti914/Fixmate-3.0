import json
import re
from enum import Enum
from typing import List, Dict, Any

class ActionLibrary(str, Enum):
    OPEN_APPLICATION = "OPEN_APPLICATION"
    OPEN_URL = "OPEN_URL"
    OPEN_WINDOWS_PANEL = "OPEN_WINDOWS_PANEL"
    OPEN_SETTINGS = "OPEN_SETTINGS"
    OPEN_WIFI = "OPEN_WIFI"
    CONNECT_WIFI = "CONNECT_WIFI"
    DISCONNECT_WIFI = "DISCONNECT_WIFI"
    SEARCH = "SEARCH"
    TYPE = "TYPE"
    CLICK = "CLICK"
    DOUBLE_CLICK = "DOUBLE_CLICK"
    SCROLL = "SCROLL"
    COPY = "COPY"
    PASTE = "PASTE"
    SELECT = "SELECT"
    DOWNLOAD = "DOWNLOAD"
    UPLOAD = "UPLOAD"
    MOVE_FILE = "MOVE_FILE"
    DELETE_FILE = "DELETE_FILE"
    RENAME_FILE = "RENAME_FILE"
    OPEN_FOLDER = "OPEN_FOLDER"
    OPEN_EMAIL = "OPEN_EMAIL"
    COMPOSE_EMAIL = "COMPOSE_EMAIL"
    SEND_EMAIL = "SEND_EMAIL"
    ATTACH_FILE = "ATTACH_FILE"
    LOGIN = "LOGIN"
    LOGOUT = "LOGOUT"
    SWITCH_WINDOW = "SWITCH_WINDOW"
    MINIMIZE = "MINIMIZE"
    MAXIMIZE = "MAXIMIZE"
    CLOSE_WINDOW = "CLOSE_WINDOW"
    WAIT = "WAIT"
    VERIFY = "VERIFY"

class ExtractedEntity:
    def __init__(self, raw_verb: str, action: str = None, objects: List[str] = None, parameters: Dict[str, Any] = None):
        self.raw_verb = raw_verb
        self.action = action
        self.objects = objects or []
        self.parameters = parameters or {}

    def to_dict(self):
        return {
            "raw_verb": self.raw_verb,
            "action": self.action,
            "objects": self.objects,
            "parameters": self.parameters
        }

class SemanticParser:
    def __init__(self, gemini_client):
        self.gemini_client = gemini_client
        self.action_extractor = ActionExtractor()
        self.object_extractor = ObjectExtractor()
        self.parameter_extractor = ParameterExtractor()

    def parse(self, sentence: str) -> List[ExtractedEntity]:
        # Use LLM to perform the base extraction of verbs, objects, and parameters based on the sentence
        prompt = f"""
You are a highly structured semantic parser.
Extract ALL verbs, objects, and parameters from the following user sentence.
Output MUST be a strictly valid JSON array of objects, with NO markdown formatting, NO backticks.
Sentence: "{sentence}"

Output format:
[
  {{
    "verb": "the original verb in the sentence (e.g., 'open', 'connect', 'send')",
    "objects": ["the target objects (e.g., 'WiFi Panel', 'KL University', 'Firefox')"],
    "parameters": {{"key": "value" (e.g., {{"ssid": "KL University"}})}}
  }}
]
"""
        
        try:
            if not self.gemini_client:
                raise Exception("LLM Client is required for Semantic Parsing.")
            
            model = self.gemini_client.GenerativeModel("gemini-2.5-flash")
            response = model.generate_content(prompt)
            raw_content = response.text
            
            # Clean possible markdown
            raw_content = raw_content.replace('```json', '').replace('```', '').strip()
            parsed_json = json.loads(raw_content)
            
            entities = []
            for item in parsed_json:
                entity = ExtractedEntity(
                    raw_verb=item.get("verb", ""),
                    objects=item.get("objects", []),
                    parameters=item.get("parameters", {})
                )
                entities.append(entity)
                
            # Run through the pipeline
            entities = self.action_extractor.extract(entities)
            entities = self.object_extractor.extract(entities)
            entities = self.parameter_extractor.extract(entities)
            
            return entities
            
        except Exception as e:
            print(f"Semantic parsing failed: {e}")
            return []

class ActionExtractor:
    def __init__(self):
        # A mapping for common verbs/phrases to ActionLibrary
        # In a real system, this could be more complex or also use an LLM
        self.verb_map = {
            "open": ActionLibrary.OPEN_APPLICATION,
            "launch": ActionLibrary.OPEN_APPLICATION,
            "start": ActionLibrary.OPEN_APPLICATION,
            "connect": ActionLibrary.CONNECT_WIFI, # Context dependent, but simplifies for this example
            "disconnect": ActionLibrary.DISCONNECT_WIFI,
            "search": ActionLibrary.SEARCH,
            "click": ActionLibrary.CLICK,
            "navigate": ActionLibrary.OPEN_URL,
            "go": ActionLibrary.OPEN_URL,
            "compose": ActionLibrary.COMPOSE_EMAIL,
            "write": ActionLibrary.COMPOSE_EMAIL,
            "attach": ActionLibrary.ATTACH_FILE,
            "send": ActionLibrary.SEND_EMAIL,
            "delete": ActionLibrary.DELETE_FILE,
            "remove": ActionLibrary.DELETE_FILE,
            "rename": ActionLibrary.RENAME_FILE,
            "move": ActionLibrary.MOVE_FILE,
            "copy": ActionLibrary.COPY,
            "paste": ActionLibrary.PASTE,
            "download": ActionLibrary.DOWNLOAD,
            "upload": ActionLibrary.UPLOAD,
            "wait": ActionLibrary.WAIT,
            "verify": ActionLibrary.VERIFY,
            "check": ActionLibrary.VERIFY
        }

    def extract(self, entities: List[ExtractedEntity]) -> List[ExtractedEntity]:
        for entity in entities:
            verb_lower = entity.raw_verb.lower().strip()
            
            # Basic context logic
            if verb_lower == "open" and any("wifi" in obj.lower() for obj in entity.objects):
                entity.action = ActionLibrary.OPEN_WIFI.value
            elif verb_lower == "open" and any("settings" in obj.lower() for obj in entity.objects):
                entity.action = ActionLibrary.OPEN_SETTINGS.value
            elif verb_lower == "open" and any(obj.lower() in ["control panel", "panel"] for obj in entity.objects):
                entity.action = ActionLibrary.OPEN_WINDOWS_PANEL.value
            elif verb_lower == "open" and any("http" in obj.lower() or "www." in obj.lower() or ".com" in obj.lower() for obj in entity.objects):
                entity.action = ActionLibrary.OPEN_URL.value
            else:
                # Default map
                action_enum = self.verb_map.get(verb_lower)
                if action_enum:
                    entity.action = action_enum.value
        return entities

class ObjectExtractor:
    def extract(self, entities: List[ExtractedEntity]) -> List[ExtractedEntity]:
        # Refines objects into specific categories if needed.
        # The LLM already did a good job grouping them, so we just clean them up.
        for entity in entities:
            cleaned_objects = [obj.strip() for obj in entity.objects if obj.strip()]
            entity.objects = cleaned_objects
        return entities

class ParameterExtractor:
    def extract(self, entities: List[ExtractedEntity]) -> List[ExtractedEntity]:
        # Refines parameters, normalizes keys
        # E.g., ensuring "SSID" becomes "ssid" for executors
        for entity in entities:
            normalized_params = {}
            for k, v in entity.parameters.items():
                normalized_params[k.lower().strip()] = v
            entity.parameters = normalized_params
        return entities
