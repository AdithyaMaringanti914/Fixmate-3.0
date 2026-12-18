import time
from typing import Optional, List, Dict, Any

from vision_core.models.types import DAG, TaskNode, SemanticAction, ExecutionStatus
from vision_core.memory.world_state import WorldState


class ReplanningEngine:
    """
    Dynamic Replanning Engine.
    Enables FixMate to abandon an unviable original plan when runtime realities
    diverge (e.g. browser fails because internet is dead; UI control missing because
    app crashed; same action produces NO_CHANGE).
    """

    def replan(
        self,
        current_goal: str,
        current_world_state: WorldState,
        failed_node: TaskNode,
        failure_reason: str,
        execution_history: List[Dict[str, Any]],
        remaining_dag: Optional[DAG] = None
    ) -> Optional[DAG]:
        print(f"[ReplanningEngine] Activating replan for goal '{current_goal}'. Failed node: {failed_node.id} ({failure_reason})")

        # 1. Environmental Divergence Check:
        # If network failed while attempting web navigation, abandon web DAG and switch to diagnostic triage
        if not current_world_state.internet_connectivity and failed_node.capability in ("NavigateURL", "OpenBrowser"):
            print("[ReplanningEngine] Detected total network outage during web action. Abandoning web plan -> Switching to Network Diagnosis.")
            from vision_core.orchestrator.cognitive_orchestrator import CognitiveOrchestrator
            orch = CognitiveOrchestrator()
            diag_result = orch.solve("My WiFi isn't working", current_world_state)
            if diag_result.remediation_plan and diag_result.remediation_plan.dag:
                return diag_result.remediation_plan.dag

        # 2. Alternative Interaction Mechanism Replan:
        # If UI click navigation failed on a Settings page, fall back to direct URI launch
        target = failed_node.action.target or ""
        if failed_node.capability == "NavigateWindowsSettings" and "route b" in failure_reason.lower():
            print(f"[ReplanningEngine] Route B click failed for '{target}'. Rebuilding DAG with direct Route A ms-settings: URI.")
            from vision_core.navigation.windows_settings_resolver import get_settings_resolver
            resolver = get_settings_resolver()
            uri = resolver.resolve(target)
            new_dag = DAG()
            new_action = SemanticAction(action_type="NAVIGATE", target=target, parameters={"uri": uri})
            new_node = TaskNode(
                id="Replanned_Settings_URI",
                action=new_action,
                capability="NavigateWindowsSettings",
                verification={"type": "WINDOWS_SETTINGS_PAGE_VERIFY", "target": target}
            )
            new_dag.add_node(new_node)
            return new_dag

        # 3. Clean fallback replan: Construct alternative fallback node
        if failed_node.id.startswith("Recover_"):
            print(f"[ReplanningEngine] Node '{failed_node.id}' is already a recovery attempt. Aborting replan to prevent cascading loop.")
            return None

        new_dag = DAG()
        alt_node = TaskNode(
            id=f"Recover_{failed_node.id}",
            action=SemanticAction(action_type="RECOVER", target=failed_node.action.target),
            capability=failed_node.capability or "OpenApplication",
            parameters={"fallback": True}
        )
        new_dag.add_node(alt_node)
        return new_dag
