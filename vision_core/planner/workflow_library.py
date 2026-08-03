from typing import Dict, Any, List
from vision_core.models.types import Goal, DAG, TaskNode, SemanticAction

class WorkflowLibrary:
    @staticmethod
    def get_workflow(goal: Goal) -> DAG:
        # Determine the primary action
        actions = [a.action_type for a in goal.actions]
        
        if "COMPOSE_EMAIL" in actions:
            return WorkflowLibrary._compose_email_workflow(goal)
        elif "CONNECT_WIFI" in actions or "OPEN_WIFI" in actions:
            return WorkflowLibrary._connect_wifi_workflow(goal)
            
        return WorkflowLibrary._dynamic_fallback_workflow(goal)

    @staticmethod
    def _compose_email_workflow(goal: Goal) -> DAG:
        dag = DAG()
        
        n1 = TaskNode(
            id="launch_browser",
            action=SemanticAction(action_type="LAUNCH", target="Browser"),
            executor="BrowserExecutor",
            verification={"type": "PROCESS_RUNNING", "target": "browser"}
        )
        
        n2 = TaskNode(
            id="verify_browser",
            action=SemanticAction(action_type="VERIFY", target="Browser"),
            dependencies=["launch_browser"],
            executor="VisionExecutor"
        )
        
        n3 = TaskNode(
            id="navigate_gmail",
            action=SemanticAction(action_type="NAVIGATE", target="https://mail.google.com"),
            dependencies=["verify_browser"],
            executor="BrowserExecutor",
            verification={"type": "URL_MATCH", "target": "mail.google.com"}
        )
        
        n4 = TaskNode(
            id="verify_gmail",
            action=SemanticAction(action_type="VERIFY", target="Gmail UI"),
            dependencies=["navigate_gmail"],
            executor="VisionExecutor"
        )
        
        # Get specific parameters if they exist
        compose_action = next((a for a in goal.actions if a.action_type == "COMPOSE_EMAIL"), None)
        params = compose_action.parameters if compose_action else {}
        
        n5 = TaskNode(
            id="compose",
            action=SemanticAction(action_type="COMPOSE", parameters=params),
            dependencies=["verify_gmail"],
            executor="BrowserExecutor"
        )
        
        dag.add_node(n1)
        dag.add_node(n2)
        dag.add_node(n3)
        dag.add_node(n4)
        dag.add_node(n5)
        return dag
        
    @staticmethod
    def _connect_wifi_workflow(goal: Goal) -> DAG:
        dag = DAG()
        
        n1 = TaskNode(
            id="open_wifi_panel",
            action=SemanticAction(action_type="OPEN_WIFI"),
            executor="OSExecutor",
            verification={"type": "WINDOW_OPEN", "target": "Settings"}
        )
        
        connect_action = next((a for a in goal.actions if a.action_type == "CONNECT_WIFI"), None)
        ssid = connect_action.parameters.get("ssid", "Unknown") if connect_action else "Unknown"
        
        n2 = TaskNode(
            id="connect",
            action=SemanticAction(action_type="CONNECT_WIFI", parameters={"ssid": ssid}),
            dependencies=["open_wifi_panel"],
            executor="OSExecutor",
            verification={"type": "NETWORK_CONNECTED", "target": ssid}
        )
        
        dag.add_node(n1)
        dag.add_node(n2)
        return dag

    @staticmethod
    def _dynamic_fallback_workflow(goal: Goal) -> DAG:
        dag = DAG()
        prev_id = None
        for i, action in enumerate(goal.actions):
            node_id = f"step_{i}"
            deps = [prev_id] if prev_id else []
            node = TaskNode(
                id=node_id,
                action=action,
                dependencies=deps,
                executor="OSExecutor"
            )
            dag.add_node(node)
            prev_id = node_id
        return dag
