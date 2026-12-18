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
    def __init__(self, provider: Any):
        self.provider = provider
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
            raw_content = self.provider.plan(prompt, max_tokens=1000)
            
            # Clean markdown block if present
            cleaned = raw_content.strip()
            if cleaned.startswith("```"):
                lines = cleaned.splitlines()
                if lines[0].startswith("```"):
                    lines = lines[1:]
                if lines and lines[-1].strip() == "```":
                    lines = lines[:-1]
                if lines and lines[0].strip().lower() == "json":
                    lines = lines[1:]
                cleaned = "\n".join(lines).strip()
                
            parsed_json = json.loads(cleaned)
            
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
            print(f"[SemanticParser] LLM parsing failed ({e}). Attempting deterministic fallback...")
            fallback_goal = self._deterministic_fallback(sentence)
            if fallback_goal.goal_id != "error":
                return fallback_goal
            return Goal(goal_id="error", description=f"Parsing Error: {str(e)}")

    def _deterministic_fallback(self, sentence: str) -> Goal:
        """
        Deterministic rule-based parser fallback.
        Provides zero-downtime execution even when the remote LLM provider
        is offline, rate-limited, or times out.
        """
        import re
        clean_sentence = sentence.strip()
        actions: List[SemanticAction] = []

        # Case 1: Arrow-separated pipeline: "TASK → Open Notepad → Wait for Notepad → Verify Notepad active → Type → Verify text exists → COMPLETE"
        tokens = re.split(r'\s*(?:→|->)\s*', clean_sentence)
        if len(tokens) > 1:
            for token in tokens:
                t = token.strip()
                t_lower = t.lower()
                if not t or t_lower in ("task", "goal", "start", "complete", "finish", "done", "pipeline"):
                    continue

                if t_lower.startswith("open ") or t_lower.startswith("launch "):
                    target = re.sub(r'^(open|launch)\s+', '', t, flags=re.IGNORECASE).strip()
                    actions.append(SemanticAction(action_type="OPEN", target=target))
                elif t_lower.startswith("wait for ") or t_lower.startswith("wait "):
                    target = re.sub(r'^wait(\s+for)?\s+', '', t, flags=re.IGNORECASE).strip()
                    actions.append(SemanticAction(action_type="WAIT_FOR", target=target))
                elif t_lower.startswith("verify active") or t_lower.startswith("verify running") or t_lower.startswith("verify "):
                    target = re.sub(r'^verify(\s+(active|running|exists))?\s+', '', t, flags=re.IGNORECASE).strip()
                    actions.append(SemanticAction(action_type="VERIFY_ACTIVE", target=target or "Application"))
                elif t_lower.startswith("type"):
                    param_text = re.sub(r'^type\s*', '', t, flags=re.IGNORECASE).strip()
                    actions.append(SemanticAction(action_type="TYPE", target="Notepad", parameters={"text": param_text or "Hello from FixMate AI"}))
                elif t_lower.startswith("navigate ") or t_lower.startswith("go to "):
                    target = re.sub(r'^(navigate(\s+to)?|go\s+to)\s+', '', t, flags=re.IGNORECASE).strip()
                    actions.append(SemanticAction(action_type="NAVIGATE", target=target))
                elif t_lower.startswith("click ") or t_lower.startswith("locate "):
                    target = re.sub(r'^(click|locate)\s+', '', t, flags=re.IGNORECASE).strip()
                    actions.append(SemanticAction(action_type="CLICK", target=target))
                else:
                    actions.append(SemanticAction(action_type="EXECUTE", target=t))

        # Case 2: Natural single/compound sentences:
        # e.g., "Open Notepad.", "Open Display Settings.", "Open Notepad and type FixMate Test.",
        #       "Open example.com.", "Open Firefox and go to YouTube"
        if not actions:
            stripped_sentence = clean_sentence.rstrip(".!?").strip()

            m_open = re.search(
                r'\b(open|launch)\s+([a-zA-Z0-9_\-\.\s:/]+?)(?:\s+and\s+(?:type|go\s+to|navigate\s+to|click|press)\b|\s*$)',
                stripped_sentence,
                re.IGNORECASE,
            )
            opened_target = None
            if m_open:
                opened_target = m_open.group(2).strip().rstrip(".!?")
                actions.append(SemanticAction(action_type="OPEN", target=opened_target))

            m_nav = re.search(
                r'\b(go\s+to|navigate\s+to)\s+(https?://[^\s]+|www\.[^\s]+|[a-zA-Z0-9_\-\.]+)',
                stripped_sentence,
                re.IGNORECASE,
            )
            if m_nav:
                dest = m_nav.group(2).strip().rstrip(".!?")
                actions.append(SemanticAction(action_type="NAVIGATE", target=dest))

            m_type = re.search(
                r'\btype(?:\s*:\s*|\s+)["\']?(.+?)["\']?\s*$',
                stripped_sentence,
                re.IGNORECASE,
            )
            if m_type:
                typed_text = m_type.group(1).strip().rstrip(".!?")
                target_win = opened_target or "Notepad"
                actions.append(
                    SemanticAction(
                        action_type="TYPE",
                        target=target_win,
                        parameters={"text": typed_text, "target_window": target_win},
                    )
                )

        if actions:
            print(f"[SemanticParser] Recovered {len(actions)} action(s) via deterministic fallback parser.")
            return Goal(
                goal_id=re.sub(r'[^a-zA-Z0-9_]+', '_', clean_sentence[:30]).lower().strip('_') or "fallback_goal",
                description=clean_sentence,
                actions=actions
            )

        return Goal(goal_id="error", description=f"Could not parse action from: '{sentence}'")
