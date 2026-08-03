import json
from typing import List, Dict, Any
from workflows.nlu_pipeline import ExtractedEntity, ActionLibrary

class WorkflowLibrary:
    @staticmethod
    def connect_wifi(entities: List[ExtractedEntity]) -> List[Dict[str, Any]]:
        # Looking for SSID
        ssid = "Unknown"
        for e in entities:
            if "ssid" in e.parameters:
                ssid = e.parameters["ssid"]
            elif e.objects and any(obj != "WiFi Panel" for obj in e.objects):
                # Fallback, grab the first non-panel object as SSID
                ssid = [obj for obj in e.objects if obj != "WiFi Panel"][0]

        return [
            {
                "step_id": "step_1",
                "description": "Open WiFi Panel",
                "action": {"type": ActionLibrary.OPEN_WIFI.value},
                "verification": {"type": "WINDOW_OPEN", "target": "wifi"}
            },
            {
                "step_id": "step_2",
                "description": f"Connect to {ssid}",
                "action": {"type": ActionLibrary.CONNECT_WIFI.value, "ssid": ssid},
                "verification": {"type": "STATE_CHECK", "key": "wifi_connected"}
            },
            {
                "step_id": "step_3",
                "description": "Verify Connection",
                "action": {"type": ActionLibrary.VERIFY.value, "target": "wifi"},
                "verification": {"type": "ALWAYS_TRUE"}
            }
        ]

    @staticmethod
    def compose_email(entities: List[ExtractedEntity]) -> List[Dict[str, Any]]:
        recipient = ""
        subject = ""
        body = ""
        for e in entities:
            if "recipient" in e.parameters:
                recipient = e.parameters["recipient"]
            elif "to" in e.parameters:
                recipient = e.parameters["to"]
                
            if "subject" in e.parameters:
                subject = e.parameters["subject"]
            if "body" in e.parameters:
                body = e.parameters["body"]
                
        return [
            {
                "step_id": "step_1",
                "description": "Open Email Application/Website",
                "action": {"type": ActionLibrary.OPEN_EMAIL.value},
                "verification": {"type": "WINDOW_OPEN", "target": "email"}
            },
            {
                "step_id": "step_2",
                "description": "Compose New Email",
                "action": {
                    "type": ActionLibrary.COMPOSE_EMAIL.value, 
                    "recipient": recipient,
                    "subject": subject,
                    "body": body
                },
                "verification": {"type": "ALWAYS_TRUE"}
            }
        ]

    @staticmethod
    def general_fallback(entities: List[ExtractedEntity]) -> List[Dict[str, Any]]:
        # A generic mapper for single actions that don't need a complex predefined workflow
        steps = []
        for i, entity in enumerate(entities):
            if not entity.action:
                continue
            
            step = {
                "step_id": f"step_{i+1}",
                "description": f"Execute {entity.action}",
                "action": {"type": entity.action},
                "verification": {"type": "ALWAYS_TRUE"}
            }
            # Add parameters to action
            step["action"].update(entity.parameters)
            if entity.objects:
                step["action"]["target"] = entity.objects[0]
            steps.append(step)
        return steps

class TaskGraphValidator:
    @staticmethod
    def validate(entities: List[ExtractedEntity], task_graph: List[Dict[str, Any]]) -> bool:
        """
        Validate that every verb in the original sentence has been converted into at least one executable task.
        """
        # Gather all actions in the task graph
        task_actions = set()
        for step in task_graph:
            action_type = step.get("action", {}).get("type")
            if action_type:
                task_actions.add(action_type)

        # Check that every entity with a mapped action is represented in the task graph
        for entity in entities:
            # We only strictly validate if the verb mapped to an action
            if entity.action and entity.action not in task_actions:
                # Some workflows consolidate actions (like 'open' and 'connect' -> CONNECT_WIFI workflow)
                # If they are part of a known complex workflow, we might excuse them.
                # But for strict validation:
                
                # Exceptions for known consolidated workflows
                if entity.action == ActionLibrary.OPEN_WIFI.value and ActionLibrary.CONNECT_WIFI.value in task_actions:
                    continue
                if entity.action == ActionLibrary.OPEN_EMAIL.value and ActionLibrary.COMPOSE_EMAIL.value in task_actions:
                    continue
                if entity.action == ActionLibrary.OPEN_APPLICATION.value and ActionLibrary.SEARCH.value in task_actions:
                    continue
                
                print(f"Validation failed: Action '{entity.action}' (from verb '{entity.raw_verb}') is missing from the task graph.")
                return False
                
        return True

class WorkflowBuilder:
    def __init__(self):
        self.validator = TaskGraphValidator()

    def build(self, goal: str, entities: List[ExtractedEntity]) -> Dict[str, Any]:
        workflow_name = "GeneralWorkflow"
        task_graph = []

        # Simple heuristic to determine workflow
        actions = [e.action for e in entities if e.action]
        
        if ActionLibrary.CONNECT_WIFI.value in actions or ActionLibrary.OPEN_WIFI.value in actions:
            workflow_name = "ConnectWiFiWorkflow"
            task_graph = WorkflowLibrary.connect_wifi(entities)
            
        elif ActionLibrary.COMPOSE_EMAIL.value in actions or ActionLibrary.SEND_EMAIL.value in actions:
            workflow_name = "ComposeEmailWorkflow"
            task_graph = WorkflowLibrary.compose_email(entities)
            
        else:
            task_graph = WorkflowLibrary.general_fallback(entities)

        if not self.validator.validate(entities, task_graph):
            raise ValueError("Validation Failed: Incomplete task graph. Not all actions are accounted for.")

        if not task_graph:
            raise ValueError("No actionable tasks could be generated. This might be due to missing LLM configuration or an unclear goal.")

        return {
            "goal": goal.lower().replace(" ", "_"),
            "workflow": workflow_name,
            "steps": task_graph
        }
