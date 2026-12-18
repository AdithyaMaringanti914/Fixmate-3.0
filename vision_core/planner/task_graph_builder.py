from vision_core.models.types import Goal, DAG, TaskNode
from .validation_engine import ValidationEngine
from vision_core.browser.url_resolver import URLResolver
from vision_core.workflows.gmail_workflow import GmailWorkflow
from vision_core.navigation.destination_classifier import DestinationClassifier, DestinationType

class TaskGraphBuilder:
    """
    Task Planner / DAG Builder
    Constructs deterministic task graphs. Uses URLResolver to resolve target labels to URLs,
    and delegates to dedicated workflows (e.g. GmailWorkflow) when full email workflows are requested.
    """
    def __init__(self):
        self.validation_engine = ValidationEngine()
        self.url_resolver = URLResolver()
        self.gmail_workflow = GmailWorkflow()
        self.destination_classifier = DestinationClassifier()

    def build(self, goal: Goal) -> DAG:
        # Check if goal represents a full Gmail workflow
        goal_text = (goal.description or "").lower()
        targets = [a.target.lower() for a in goal.actions if a.target]
        action_types = [a.action_type.upper() for a in goal.actions if a.action_type]
        
        if ("gmail" in goal_text or "gmail" in targets) and ("COMPOSE" in action_types or "send" in goal_text):
            dag = self.gmail_workflow.build_dag()
            if self.validation_engine.validate(goal, dag):
                return dag

        from vision_core.nlu.request_classifier import RequestClassifier, RequestType
        classification = RequestClassifier().classify(goal.description or goal_text)

        # Check if goal represents a diagnostic troubleshooting problem
        if classification.is_problem or any(a.action_type.upper() in ("DIAGNOSE", "TROUBLESHOOT") for a in goal.actions):
            from vision_core.problem.problem_analysis import ProblemAnalyzer
            from vision_core.diagnostics.diagnostic_planner import DiagnosticPlanner
            from vision_core.models.types import SemanticAction
            
            problem = ProblemAnalyzer().analyze(goal.description or goal_text)
            diag_plan = DiagnosticPlanner().plan(problem)
            
            dag = DAG()
            prev_node_id = None
            for i, task in enumerate(diag_plan.tasks):
                node_id = f"Node{i+1}"
                deps = [prev_node_id] if prev_node_id else []
                node = TaskNode(
                    id=node_id,
                    action=SemanticAction(action_type=task.task_type, target=task.target or task.description),
                    dependencies=deps,
                    capability="SystemDiagnosticCapability"
                )
                dag.add_node(node)
                prev_node_id = node_id
            if self.validation_engine.validate(goal, dag):
                return dag
            return dag

        dag = DAG()
        prev_node_id = None
        
        for i, action in enumerate(goal.actions):
            node_id = f"Node{i+1}"
            deps = [prev_node_id] if prev_node_id else []
            
            action_type_upper = action.action_type.upper() if action.action_type else ""
            target_lower = action.target.lower() if action.target else ""

            # ── Destination-aware routing ──────────────────────────────────────
            # For NAVIGATE and OPEN actions, classify the destination FIRST
            # before falling through to the generic capability mapping table.
            if action_type_upper in ("NAVIGATE", "OPEN", "LAUNCH") and action.target:
                dest = self.destination_classifier.classify(action.target, action_type_upper)

                if dest.destination_type == DestinationType.WINDOWS_SETTINGS_PAGE:
                    print(f"[TaskGraphBuilder] Classified '{action.target}' as WINDOWS_SETTINGS_PAGE → NavigateWindowsSettings")
                    # Store the resolved URI in parameters so the capability can use it directly
                    if dest.uri:
                        action.parameters = dict(action.parameters or {})
                        action.parameters["uri"] = dest.uri
                        action.parameters["canonical_target"] = dest.canonical_target
                    node = TaskNode(
                        id=node_id,
                        action=action,
                        dependencies=deps,
                        capability="NavigateWindowsSettings"
                    )
                    dag.add_node(node)
                    prev_node_id = node_id
                    continue

                if dest.destination_type == DestinationType.WEBSITE and action_type_upper in ("NAVIGATE", "OPEN", "LAUNCH"):
                    # Resolve URL and let NavigateURL handle it
                    try:
                        action.target = self.url_resolver.resolve(action.target)
                    except ValueError as ve:
                        print(f"[TaskGraphBuilder] URLResolver safety block caught: {ve}")
                    print(f"[TaskGraphBuilder] Classified '{action.target}' as WEBSITE → NavigateURL")
                    node = TaskNode(
                        id=node_id,
                        action=action,
                        dependencies=deps,
                        capability="NavigateURL"
                    )
                    dag.add_node(node)
                    prev_node_id = node_id
                    continue

                if dest.destination_type == DestinationType.UNSUPPORTED:
                    print(f"[TaskGraphBuilder] Blocked unsupported target '{action.target}' → UnknownCapability")
                    node = TaskNode(
                        id=node_id,
                        action=action,
                        dependencies=deps,
                        capability="UnknownCapability"
                    )
                    dag.add_node(node)
                    prev_node_id = node_id
                    continue
            # ── End destination-aware routing ──────────────────────────────────

            mapping = {
                "OPEN": "OpenApplication",
                "LAUNCH": "OpenApplication",
                "CLOSE": "CloseApplication",
                "NAVIGATE": "NavigateURL",
                "COMPOSE": "ComposeEmail",
                "CONNECT_WIFI": "ConnectWiFi",
                "SEARCH": "SearchWindows",
                "COPY": "Copy",
                "PASTE": "Paste",
                "RENAME": "Rename",
                "DELETE": "Delete",
                "MOVE": "Move",
                "DOWNLOAD": "Download",
                "UPLOAD": "Upload",
                "PRINT": "Print",
                "WAIT": "WaitForState",
                "WAIT_FOR": "WaitForState",
                "VERIFY": "VerifyState",
                "VERIFY_ACTIVE": "VerifyState",
                "VERIFY_EXISTS": "VerifyState",
                "VERIFY_RUNNING": "VerifyState",
                "COMPLETE": "CompleteTask",
                "FINISH": "CompleteTask",
                "TYPE": "TypeText",
                "CLICK": "LocatePageControl",
                "LOCATE": "LocatePageControl",
                "FOCUS": "FocusAddressBar",
                "DIAGNOSE": "SystemDiagnosticCapability",
                "CHECK": "SystemDiagnosticCapability",
                "CHECK_ADAPTER": "SystemDiagnosticCapability",
                "CHECK_CONNECTION": "SystemDiagnosticCapability",
                "CHECK_IP": "SystemDiagnosticCapability",
                "CHECK_GATEWAY": "SystemDiagnosticCapability",
                "CHECK_DNS": "SystemDiagnosticCapability",
                "CHECK_INTERNET": "SystemDiagnosticCapability",
                "CHECK_CPU": "SystemDiagnosticCapability",
                "CHECK_RAM": "SystemDiagnosticCapability",
                "CHECK_DISK": "SystemDiagnosticCapability",
                "CHECK_SERVICE": "SystemDiagnosticCapability",
                "CHECK_PROCESS": "SystemDiagnosticCapability",
                "ANALYZE": "SystemDiagnosticCapability",
            }
            
            if target_lower and any(b in target_lower for b in ["browser", "firefox", "chrome", "edge", "brave", "opera"]) and action_type_upper in ("OPEN", "LAUNCH"):
                capability = "OpenBrowser"
            elif action_type_upper in mapping:
                capability = mapping[action_type_upper]
                # Automatically resolve URL for NAVIGATE action target
                if action_type_upper == "NAVIGATE" and action.target:
                    action.target = self.url_resolver.resolve(action.target)
            elif action_type_upper in ("CLICK", "LOCATE") and target_lower in ("compose", "send", "search", "settings", "download", "upload", "attach", "next", "continue"):
                capability = "LocatePageControl"
            elif action_type_upper.startswith("CHECK_"):
                capability = "SystemDiagnosticCapability"
            else:
                capability = "UnknownCapability"
                
            node = TaskNode(
                id=node_id,
                action=action,
                dependencies=deps,
                capability=capability
            )
            dag.add_node(node)
            prev_node_id = node_id
            
        if not self.validation_engine.validate(goal, dag):
            raise ValueError(f"Task Graph Validation Failed for Goal: {goal.goal_id}")
            
        return dag
