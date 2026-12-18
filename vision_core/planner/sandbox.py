from dataclasses import dataclass, field
from typing import Dict, List, Any
from vision_core.models.types import DAG, TaskNode

@dataclass
class SandboxAnalysis:
    execution_time_sec: float = 0.0
    required_apps: List[str] = field(default_factory=list)
    required_permissions: List[str] = field(default_factory=list)
    internet_required: bool = False
    login_required: bool = False
    risk_level: str = "Safe"
    dag_dict: Dict[str, Any] = field(default_factory=dict)

class ExecutionSandbox:
    def __init__(self):
        self.high_risk_actions = {"DELETE", "FORMAT", "EXECUTE", "UPLOAD"}
        self.moderate_risk_actions = {"COMPOSE", "RENAME", "MOVE", "DOWNLOAD"}
        
    def analyze(self, dag: DAG) -> SandboxAnalysis:
        analysis = SandboxAnalysis()
        
        apps = set()
        perms = set()
        risk_score = 0 # 0 = Safe, 1 = Moderate, 2 = High
        
        # Serialize DAG for UI
        dag_dict = {"nodes": {}}
        
        for node_id, node in dag.nodes.items():
            # Basic serialization
            node_dict = {
                "id": node.id,
                "capability": node.capability,
                "action_type": node.action.action_type if node.action else "",
                "target": node.action.target if node.action else "",
                "dependencies": node.dependencies,
                "status": node.status.value if hasattr(node.status, "value") else str(node.status),
                "enabled": node.enabled
            }
            dag_dict["nodes"][node_id] = node_dict
            
            if not node.enabled:
                continue
                
            # Time Estimation
            if node.capability == "OpenApplication":
                analysis.execution_time_sec += 3.0
            elif node.capability == "OpenBrowser":
                analysis.execution_time_sec += 4.0
            elif node.capability == "NavigateURL":
                analysis.execution_time_sec += 3.0
            elif node.capability == "LocatePageControl":
                analysis.execution_time_sec += 2.0
            elif node.capability == "WaitForPageLoad":
                analysis.execution_time_sec += 5.0
            else:
                analysis.execution_time_sec += 1.5

            action_type_upper = node.action.action_type.upper() if node.action and node.action.action_type else ""
            target_lower = node.action.target.lower() if node.action and node.action.target else ""

            # Risk Assessment
            if action_type_upper in self.high_risk_actions:
                risk_score = max(risk_score, 2)
            elif action_type_upper in self.moderate_risk_actions:
                risk_score = max(risk_score, 1)

            # Internet & Login
            if action_type_upper == "NAVIGATE" or node.capability == "NavigateURL":
                analysis.internet_required = True
                
            if any(k in target_lower for k in ("gmail", "github", "login", "signin", "accounts.google", "mail.google")):
                analysis.internet_required = True
                analysis.login_required = True

            # Required Apps
            if node.capability == "OpenBrowser" or "browser" in target_lower or "firefox" in target_lower or "chrome" in target_lower:
                apps.add("Browser")
            elif node.capability == "OpenApplication":
                apps.add(target_lower if target_lower else "Application")
            elif "gmail" in target_lower:
                apps.add("Gmail")

            # Permissions
            if action_type_upper in ("DELETE", "RENAME", "MOVE", "COPY", "DOWNLOAD", "UPLOAD"):
                perms.add("File System Access")
            if analysis.internet_required:
                perms.add("Network Access")
            if node.capability == "LocatePageControl" or action_type_upper in ("CLICK", "TYPE"):
                perms.add("UI Automation")

        if analysis.internet_required:
            perms.add("Network Access")

        analysis.required_apps = list(apps)
        analysis.required_permissions = list(perms)
        
        if risk_score == 2:
            analysis.risk_level = "High"
        elif risk_score == 1:
            analysis.risk_level = "Moderate"
        else:
            analysis.risk_level = "Safe"
            
        analysis.dag_dict = dag_dict
        return analysis
