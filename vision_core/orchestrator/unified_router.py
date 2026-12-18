from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

from vision_core.nlu.request_classifier import (
    RequestClassifier,
    RequestType,
    RouteCategory,
    ClassificationResult,
)
from vision_core.nlu.semantic_parser import SemanticParser
from vision_core.navigation.destination_classifier import DestinationClassifier, DestinationType
from vision_core.navigation.windows_settings_resolver import get_settings_resolver
from vision_core.browser.url_resolver import URLResolver
from vision_core.planner.task_graph_builder import TaskGraphBuilder
from vision_core.planner.sandbox import ExecutionSandbox
from vision_core.orchestrator.cognitive_orchestrator import CognitiveOrchestrator
from vision_core.memory.memory_manager import MemoryManager
from vision_core.verification.verification_engine import VerificationEngine
from vision_core.execution.execution_engine import ExecutionFSM
from vision_core.window.windows_window_manager import WindowsWindowManager
from vision_core.models.types import DAG, Goal, SemanticAction, TaskNode


_BUILTIN_KNOWLEDGE_ANSWERS: Dict[str, str] = {
    "ram": (
        "RAM (Random Access Memory) is your computer's high-speed volatile working memory. "
        "It temporarily stores data and machine code currently being used by the operating system "
        "and active applications so the CPU can access them rapidly without reading from slower disk storage."
    ),
    "dns": (
        "DNS (Domain Name System) translates human-readable domain names (like example.com) "
        "into numerical IP addresses (like 93.184.216.34) required for network routing."
    ),
    "cpu": (
        "The CPU (Central Processing Unit) is the primary processor of your computer that executes "
        "instructions from programs, performs arithmetic and logic operations, and coordinates system hardware."
    ),
    "dhcp": (
        "DHCP (Dynamic Host Configuration Protocol) automatically assigns an IP address, subnet mask, "
        "default gateway, and DNS server settings to your device when it connects to a network."
    ),
    "bsod": (
        "A BSOD (Blue Screen of Death) is a critical Windows stop error screen displayed when the operating "
        "system encounters an unrecoverable kernel-level fault, driver crash, or hardware failure."
    ),
}


@dataclass
class TransparencyReport:
    original_request: str
    classified_intent: str
    resolved_target: str
    current_pipeline: str
    current_window: str
    current_action: str
    execution_state: str
    verification_result: str
    error_or_recovery_reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "original_request": self.original_request,
            "classified_intent": self.classified_intent,
            "resolved_target": self.resolved_target,
            "current_pipeline": self.current_pipeline,
            "current_window": self.current_window,
            "current_action": self.current_action,
            "execution_state": self.execution_state,
            "verification_result": self.verification_result,
            "error_or_recovery_reason": self.error_or_recovery_reason,
        }


class UnifiedRequestRouter:
    """
    Single shared request-routing entry point for FixMate AI (Sprint 2 Priority 1 & 6).
    All user requests first pass through RequestClassifier and route deterministically:
    - PROBLEM_DIAGNOSIS -> CognitiveOrchestrator -> Evidence Collection -> Root Cause -> Remediation Planning
    - DIRECT_COMPUTER_TASK -> SemanticParser -> DestinationClassifier -> TaskGraphBuilder -> Execution FSM
    - WINDOWS_NAVIGATION -> Windows Settings / Control Panel resolver -> NavigateWindowsSettings
    - BROWSER_NAVIGATION -> Browser task pipeline (URLResolver -> NavigateURL)
    - INFORMATION_REQUEST -> Answer without executing computer actions
    - MIXED_REQUEST -> Preserve all goals and dependencies
    - CLARIFICATION_REQUIRED -> Ask the user; do not execute anything
    """

    def __init__(
        self,
        provider: Any = None,
        memory_manager: Optional[MemoryManager] = None,
        fsm: Optional[ExecutionFSM] = None,
    ):
        self._provider = provider
        self.classifier = RequestClassifier(provider=provider)
        self.memory_manager = memory_manager or MemoryManager()
        self.verifier = VerificationEngine(self.memory_manager)
        self.fsm = fsm or ExecutionFSM(self.memory_manager, self.verifier)
        self.semantic_parser = SemanticParser(self.provider)
        self.destination_classifier = DestinationClassifier()
        self.task_graph_builder = TaskGraphBuilder()
        self.cognitive_orchestrator = CognitiveOrchestrator(classifier=self.classifier)
        self.window_manager = WindowsWindowManager.get_instance()

    @property
    def provider(self):
        if self._provider is not None:
            return self._provider
        try:
            from providers.factory import ProviderFactory
            return ProviderFactory.create()
        except Exception:
            return None

    def _get_current_window_label(self) -> str:
        win = self.window_manager.get_active_window_state()
        if win and win.title:
            return f"{win.title} ({win.process_name or 'PID ' + str(win.pid)})"
        return "Desktop / None Observed"

    def _answer_information_request(self, request_text: str) -> str:
        lower = request_text.lower()
        for key, explanation in _BUILTIN_KNOWLEDGE_ANSWERS.items():
            if key in lower:
                return explanation
        return (
            f"Informational response for '{request_text.strip()}': "
            "FixMate AI processed this as a read-only information request without executing any system or desktop modifications."
        )

    def route(self, request_text: str, execute_immediately: bool = False) -> Dict[str, Any]:
        raw = (request_text or "").strip()
        classification: ClassificationResult = self.classifier.classify(raw)
        route_cat = classification.route_category
        current_win = self._get_current_window_label()

        # ── 1. CLARIFICATION_REQUIRED ─────────────────────────────────────────
        if route_cat == RouteCategory.CLARIFICATION_REQUIRED.value:
            clarification_msg = (
                "Could you please clarify your request? Specify the exact symptom or error "
                "(e.g., 'My Wi-Fi is not working', 'Audio is muted') or the specific task you want to perform "
                "(e.g., 'Open Notepad', 'Open Display Settings')."
            )
            transparency = TransparencyReport(
                original_request=raw,
                classified_intent=RouteCategory.CLARIFICATION_REQUIRED.value,
                resolved_target=classification.resolved_target or "Unspecified / Ambiguous",
                current_pipeline="RequestClassifier → Clarification Gate (Halted)",
                current_window=current_win,
                current_action="None (Awaiting User Clarification)",
                execution_state="CLARIFICATION_REQUIRED",
                verification_result="NOT_EXECUTED",
                error_or_recovery_reason=classification.reasoning,
            )
            return {
                "success": False,
                "clarification_required": True,
                "route_category": RouteCategory.CLARIFICATION_REQUIRED.value,
                "classification": classification.to_dict(),
                "message": clarification_msg,
                "error": clarification_msg,
                "solutions": [],
                "executed_actions": [],
                "transparency": transparency.to_dict(),
            }

        # ── 2. INFORMATION_REQUEST ────────────────────────────────────────────
        if route_cat == RouteCategory.INFORMATION_REQUEST.value:
            answer = self._answer_information_request(raw)
            transparency = TransparencyReport(
                original_request=raw,
                classified_intent=RouteCategory.INFORMATION_REQUEST.value,
                resolved_target="Knowledge Base (Read-Only)",
                current_pipeline="RequestClassifier → Information Responder (No System Actions)",
                current_window=current_win,
                current_action="None (Information Request Only)",
                execution_state="ANSWERED_READ_ONLY",
                verification_result="NOT_EXECUTED",
                error_or_recovery_reason="",
            )
            return {
                "success": True,
                "route_category": RouteCategory.INFORMATION_REQUEST.value,
                "classification": classification.to_dict(),
                "is_information": True,
                "answer": answer,
                "message": answer,
                "problem": f"Information Request: {raw}",
                "solutions": [],
                "executed_actions": [],
                "transparency": transparency.to_dict(),
            }

        # ── 3. PROBLEM_DIAGNOSIS ──────────────────────────────────────────────
        if route_cat == RouteCategory.PROBLEM_DIAGNOSIS.value:
            self.memory_manager.sync_os_state()
            diag_res = self.cognitive_orchestrator.solve(raw, self.memory_manager.world_state)
            dag = diag_res.remediation_plan.dag if diag_res.remediation_plan else None
            analysis_dict = asdict(ExecutionSandbox().analyze(dag)) if dag else None

            solutions = []
            if diag_res.remediation_plan and diag_res.remediation_plan.contracts:
                for idx, contract in enumerate(diag_res.remediation_plan.contracts):
                    cmd = contract.action.target if contract.action else ""
                    solutions.append({
                        "id": idx,
                        "command": cmd,
                        "description": contract.goal,
                        "source": "cognitive_diagnostics",
                        "confidence": "high",
                        "success_rate": 90,
                        "requires_approval": bool(
                            contract.action.parameters.get("requires_approval", False)
                            if contract.action and contract.action.parameters
                            else False
                        ),
                    })

            exec_state = "PLANNED"
            ver_outcome = "NOT_EXECUTED"
            err_reason = ""
            if execute_immediately and dag:
                ok = self.fsm.start(dag)
                exec_state = "COMPLETED" if ok else "FAILED"
                ver_outcome = "PASS" if ok else "FAIL"
                if not ok:
                    failed_nodes = [n for n in dag.nodes.values() if n.failure_reason]
                    err_reason = failed_nodes[0].failure_reason if failed_nodes else "Remediation verification failed"

            resolved_tgt = (
                f"{diag_res.domain.value}: {', '.join(diag_res.confirmed_root_causes)}"
                if diag_res.confirmed_root_causes
                else diag_res.domain.value
            )
            first_action = solutions[0]["command"] if solutions else "Diagnostic Evidence Collected"
            transparency = TransparencyReport(
                original_request=raw,
                classified_intent=RouteCategory.PROBLEM_DIAGNOSIS.value,
                resolved_target=resolved_tgt,
                current_pipeline="CognitiveOrchestrator → EvidenceCollector → RootCause → RemediationPlanner",
                current_window=current_win,
                current_action=first_action,
                execution_state=exec_state,
                verification_result=ver_outcome,
                error_or_recovery_reason=err_reason,
            )
            return {
                "success": True,
                "is_problem": True,
                "route_category": RouteCategory.PROBLEM_DIAGNOSIS.value,
                "classification": classification.to_dict(),
                "diagnostic_summary": diag_res.to_dict(),
                "analysis": analysis_dict,
                "problem": f"[{diag_res.domain.value}] {', '.join(diag_res.confirmed_root_causes) or raw}",
                "solutions": solutions,
                "transparency": transparency.to_dict(),
            }

        # ── 4. WINDOWS_NAVIGATION ─────────────────────────────────────────────
        if route_cat == RouteCategory.WINDOWS_NAVIGATION.value:
            primary_target = classification.resolved_target or raw
            # Parse via deterministic fallback first to avoid unnecessary LLM latency for settings
            parsed_goal = self.semantic_parser._deterministic_fallback(raw)
            if parsed_goal.goal_id == "error":
                parsed_goal = self.semantic_parser.parse(raw)
            if parsed_goal.goal_id == "error":
                parsed_goal = Goal(
                    goal_id="windows_navigation",
                    description=raw,
                    actions=[SemanticAction(action_type="OPEN", target=primary_target)],
                )

            dag = self.task_graph_builder.build(parsed_goal)
            analysis_dict = asdict(ExecutionSandbox().analyze(dag))
            first_node = next(iter(dag.nodes.values()), None)
            uri = (
                (first_node.action.parameters or {}).get("uri")
                if first_node and first_node.action
                else get_settings_resolver().resolve(primary_target)
            ) or primary_target

            exec_state = "PLANNED"
            ver_outcome = "NOT_EXECUTED"
            err_reason = ""
            if execute_immediately:
                self.memory_manager.sync_os_state()
                ok = self.fsm.start(dag)
                exec_state = "COMPLETED" if ok else "FAILED"
                ver_outcome = "PASS" if ok else "FAIL"
                if not ok and first_node:
                    err_reason = first_node.failure_reason or "Settings navigation verification failed"

            transparency = TransparencyReport(
                original_request=raw,
                classified_intent=RouteCategory.WINDOWS_NAVIGATION.value,
                resolved_target=uri,
                current_pipeline="RequestClassifier → WindowsSettingsResolver → NavigateWindowsSettings",
                current_window=current_win,
                current_action=f"NavigateWindowsSettings ({uri})",
                execution_state=exec_state,
                verification_result=ver_outcome,
                error_or_recovery_reason=err_reason,
            )
            return {
                "success": exec_state != "FAILED",
                "is_problem": False,
                "route_category": RouteCategory.WINDOWS_NAVIGATION.value,
                "classification": classification.to_dict(),
                "analysis": analysis_dict,
                "original_goal": asdict(parsed_goal),
                "resolved_uri": uri,
                "solutions": [],
                "transparency": transparency.to_dict(),
            }

        # ── 5. BROWSER_NAVIGATION ─────────────────────────────────────────────
        if route_cat == RouteCategory.BROWSER_NAVIGATION.value:
            parsed_goal = self.semantic_parser._deterministic_fallback(raw)
            if parsed_goal.goal_id == "error":
                parsed_goal = self.semantic_parser.parse(raw)
            if parsed_goal.goal_id == "error":
                parsed_goal = Goal(
                    goal_id="browser_navigation",
                    description=raw,
                    actions=[SemanticAction(action_type="NAVIGATE", target=classification.resolved_target or raw)],
                )

            dag = self.task_graph_builder.build(parsed_goal)
            analysis_dict = asdict(ExecutionSandbox().analyze(dag))
            first_node = next(iter(dag.nodes.values()), None)
            resolved_url = first_node.action.target if first_node and first_node.action else classification.resolved_target

            exec_state = "PLANNED"
            ver_outcome = "NOT_EXECUTED"
            err_reason = ""
            if execute_immediately:
                self.memory_manager.sync_os_state()
                ok = self.fsm.start(dag)
                exec_state = "COMPLETED" if ok else "FAILED"
                ver_outcome = "PASS" if ok else "FAIL"
                if not ok and first_node:
                    err_reason = first_node.failure_reason or "Browser navigation verification failed"

            transparency = TransparencyReport(
                original_request=raw,
                classified_intent=RouteCategory.BROWSER_NAVIGATION.value,
                resolved_target=resolved_url,
                current_pipeline="RequestClassifier → DestinationClassifier → URLResolver → NavigateURL",
                current_window=current_win,
                current_action=f"NavigateURL ({resolved_url})",
                execution_state=exec_state,
                verification_result=ver_outcome,
                error_or_recovery_reason=err_reason,
            )
            return {
                "success": exec_state != "FAILED",
                "is_problem": False,
                "route_category": RouteCategory.BROWSER_NAVIGATION.value,
                "classification": classification.to_dict(),
                "analysis": analysis_dict,
                "original_goal": asdict(parsed_goal),
                "resolved_url": resolved_url,
                "solutions": [],
                "transparency": transparency.to_dict(),
            }

        # ── 6. MIXED_REQUEST ──────────────────────────────────────────────────
        if route_cat == RouteCategory.MIXED_REQUEST.value:
            self.memory_manager.sync_os_state()
            diag_res = self.cognitive_orchestrator.solve(raw, self.memory_manager.world_state)
            combined_dag = diag_res.remediation_plan.dag if (diag_res.remediation_plan and diag_res.remediation_plan.dag) else DAG()

            last_rem_node_id = None
            if combined_dag.nodes:
                last_rem_node_id = list(combined_dag.nodes.keys())[-1]

            # Parse follow-up task sub-request if present
            if len(classification.sub_requests) > 1:
                task_part = classification.sub_requests[1]
                task_goal = self.semantic_parser._deterministic_fallback(task_part)
                if task_goal.goal_id == "error":
                    task_goal = self.semantic_parser.parse(task_part)
                if task_goal.goal_id != "error" and task_goal.actions:
                    try:
                        task_dag = self.task_graph_builder.build(task_goal)
                        for idx, tnode in enumerate(task_dag.nodes.values()):
                            new_id = f"FollowUpNode_{idx+1}"
                            deps = list(tnode.dependencies)
                            if not deps and last_rem_node_id:
                                deps = [last_rem_node_id]
                            tnode.id = new_id
                            tnode.dependencies = deps
                            combined_dag.add_node(tnode)
                            last_rem_node_id = new_id
                    except Exception:
                        pass

            analysis_dict = asdict(ExecutionSandbox().analyze(combined_dag))
            transparency = TransparencyReport(
                original_request=raw,
                classified_intent=RouteCategory.MIXED_REQUEST.value,
                resolved_target=f"{diag_res.domain.value} + Follow-up Task",
                current_pipeline="CognitiveOrchestrator + TaskGraphBuilder → Combined Dependent DAG",
                current_window=current_win,
                current_action=f"{len(combined_dag.nodes)} combined DAG node(s)",
                execution_state="PLANNED",
                verification_result="NOT_EXECUTED",
                error_or_recovery_reason="",
            )
            return {
                "success": True,
                "is_problem": True,
                "route_category": RouteCategory.MIXED_REQUEST.value,
                "classification": classification.to_dict(),
                "diagnostic_summary": diag_res.to_dict(),
                "analysis": analysis_dict,
                "solutions": [],
                "transparency": transparency.to_dict(),
            }

        # ── 7. DIRECT_COMPUTER_TASK ───────────────────────────────────────────
        # Prefer deterministic fallback first when it cleanly extracts all actions
        parsed_goal = self.semantic_parser._deterministic_fallback(raw)
        if parsed_goal.goal_id == "error":
            parsed_goal = self.semantic_parser.parse(raw)

        if parsed_goal.goal_id == "error":
            transparency = TransparencyReport(
                original_request=raw,
                classified_intent=RouteCategory.CLARIFICATION_REQUIRED.value,
                resolved_target=classification.resolved_target or "Unrecognized",
                current_pipeline="SemanticParser → Clarification Gate (Halted)",
                current_window=current_win,
                current_action="None",
                execution_state="CLARIFICATION_REQUIRED",
                verification_result="NOT_EXECUTED",
                error_or_recovery_reason=parsed_goal.description,
            )
            return {
                "success": False,
                "clarification_required": True,
                "route_category": RouteCategory.CLARIFICATION_REQUIRED.value,
                "error": parsed_goal.description,
                "solutions": [],
                "transparency": transparency.to_dict(),
            }

        dag = self.task_graph_builder.build(parsed_goal)
        # Check if any node resolved to UnknownCapability -> block and require clarification
        unknown_nodes = [n for n in dag.nodes.values() if n.capability == "UnknownCapability"]
        if unknown_nodes:
            bad_target = unknown_nodes[0].action.target or raw
            err_msg = f"Unsupported or unknown target '{bad_target}'. Clarification required."
            transparency = TransparencyReport(
                original_request=raw,
                classified_intent=RouteCategory.CLARIFICATION_REQUIRED.value,
                resolved_target=bad_target,
                current_pipeline="TaskGraphBuilder → Unsupported Target Guard (Halted)",
                current_window=current_win,
                current_action="None (Blocked Unknown Capability)",
                execution_state="CLARIFICATION_REQUIRED",
                verification_result="NOT_EXECUTED",
                error_or_recovery_reason=err_msg,
            )
            return {
                "success": False,
                "clarification_required": True,
                "route_category": RouteCategory.CLARIFICATION_REQUIRED.value,
                "error": err_msg,
                "solutions": [],
                "transparency": transparency.to_dict(),
            }

        analysis_dict = asdict(ExecutionSandbox().analyze(dag))
        action_summary = " → ".join(f"{n.capability}({n.action.target})" for n in dag.nodes.values())

        exec_state = "PLANNED"
        ver_outcome = "NOT_EXECUTED"
        err_reason = ""
        if execute_immediately:
            self.memory_manager.sync_os_state()
            ok = self.fsm.start(dag)
            exec_state = "COMPLETED" if ok else "FAILED"
            ver_outcome = "PASS" if ok else "FAIL"
            if not ok:
                failed_nodes = [n for n in dag.nodes.values() if n.failure_reason]
                err_reason = failed_nodes[0].failure_reason if failed_nodes else "Task execution or verification failed"

        transparency = TransparencyReport(
            original_request=raw,
            classified_intent=RouteCategory.DIRECT_COMPUTER_TASK.value,
            resolved_target=classification.resolved_target or (parsed_goal.actions[0].target if parsed_goal.actions else raw),
            current_pipeline="SemanticParser → DestinationClassifier → TaskGraphBuilder → ExecutionFSM",
            current_window=current_win,
            current_action=action_summary,
            execution_state=exec_state,
            verification_result=ver_outcome,
            error_or_recovery_reason=err_reason,
        )
        return {
            "success": exec_state != "FAILED",
            "is_problem": False,
            "route_category": RouteCategory.DIRECT_COMPUTER_TASK.value,
            "classification": classification.to_dict(),
            "analysis": analysis_dict,
            "original_goal": asdict(parsed_goal),
            "solutions": [],
            "transparency": transparency.to_dict(),
        }

