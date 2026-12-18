import datetime
import time
from typing import Any, Callable, Dict, List, Optional

from agent.actions.registry import (
    execute_action,
    get_action_risk_tier,
    get_allowed_actions_documentation,
)
from agent.collectors import collect_evidence_for_category
from agent.llm import LLMClient
from agent.models import (
    ActionExecutionResult,
    AgentPhase,
    AgentReport,
    DiagnosisResponse,
    PlanStep,
    VerificationResponse,
)
from agent.safety import SafetyPolicyEnforcer


class AgenticDiagnoseAndFixLoop:
    """
    True Agentic Diagnose-and-Fix Loop State Machine:
    INTAKE -> OBSERVE -> DIAGNOSE -> PLAN -> (APPROVE if risky) -> ACT -> VERIFY ->
    (loop back to OBSERVE/DIAGNOSE or FINISH).
    Maximum 15 iterations. Timeout per step.
    Supports dry-run mode and real-time streaming event listeners.
    """

    def __init__(
        self,
        llm_client: Optional[LLMClient] = None,
        safety_enforcer: Optional[SafetyPolicyEnforcer] = None,
        event_listener: Optional[Callable[[Dict[str, Any]], None]] = None,
        max_iterations: int = 15,
        step_timeout_sec: int = 45,
        dry_run: bool = False,
    ):
        self.llm = llm_client or LLMClient()
        self.safety = safety_enforcer or SafetyPolicyEnforcer()
        self.event_listener = event_listener
        self.max_iterations = max_iterations
        self.step_timeout_sec = step_timeout_sec
        self.dry_run = dry_run

        self.current_phase: AgentPhase = "INTAKE"
        self.history: List[Dict[str, Any]] = []
        self.failed_action_counts: Dict[str, int] = {}
        self.current_screenshot: Optional[bytes] = None

    def emit_event(self, phase: str, message: str, payload: Optional[Dict[str, Any]] = None):
        """Emit real-time progress event for UI thought-process streaming."""
        event = {
            "timestamp": time.strftime("%H:%M:%S"),
            "phase": phase,
            "message": message,
            "payload": payload or {},
        }
        if self.event_listener:
            try:
                self.event_listener(event)
            except Exception as e:
                print(f"[AgentLoop] Event listener error: {e}")

    def run(self, raw_goal: str) -> AgentReport:
        """
        Executes the full agentic loop.
        Never throws a 'please clarify' failure.
        """
        self.safety.reset_abort()
        self.history = []
        self.failed_action_counts = {}

        # -------------------------------------------------------------
        # 1. INTAKE
        # -------------------------------------------------------------
        self.current_phase = "INTAKE"
        self.emit_event("INTAKE", f"Processing user goal: '{raw_goal}'")
        category, is_direct_task = self.llm.classify_intent(raw_goal)
        self.emit_event("INTAKE", f"Classified as category: [{category.upper()}] (Direct Task: {is_direct_task})")

        # -------------------------------------------------------------
        # Direct Task Fast-Track
        # -------------------------------------------------------------
        if is_direct_task:
            return self._handle_direct_task(raw_goal, category)

        # -------------------------------------------------------------
        # 2. Initial OBSERVE
        # -------------------------------------------------------------
        self.current_phase = "OBSERVE"
        self.emit_event("OBSERVE", f"Collecting real machine evidence for {category}...")
        initial_evidence, self.current_screenshot = collect_evidence_for_category(category, include_screenshot=True)
        before_metrics = dict(initial_evidence)
        self.emit_event("OBSERVE", f"Evidence gathered: {list(initial_evidence.keys())}")

        iteration = 0
        current_evidence = initial_evidence
        root_cause_summary = ""
        issue_resolved = False

        while iteration < self.max_iterations and not self.safety.is_aborted():
            iteration += 1
            self.emit_event("LOOP", f"Starting iteration {iteration}/{self.max_iterations}")

            # ---------------------------------------------------------
            # 3. DIAGNOSE
            # ---------------------------------------------------------
            self.current_phase = "DIAGNOSE"
            self.emit_event("DIAGNOSE", "Analyzing machine telemetry and hypotheses with LLM...")
            allowed_actions_doc = get_allowed_actions_documentation()

            diag_resp: DiagnosisResponse = self.llm.diagnose(
                goal=raw_goal,
                category=category,
                evidence=current_evidence,
                history=self.history,
                image_bytes=self.current_screenshot,
                allowed_actions_doc=allowed_actions_doc,
            )

            # Record top hypothesis
            if diag_resp.root_cause_hypotheses:
                top_hyp = diag_resp.root_cause_hypotheses[0]
                root_cause_summary = f"{top_hyp.cause} (Confidence: {int(top_hyp.confidence * 100)}%)"
                self.emit_event(
                    "DIAGNOSE",
                    f"Top Hypothesis: {root_cause_summary}",
                    payload={"hypotheses": [h.model_dump() for h in diag_resp.root_cause_hypotheses]},
                )

            # If LLM requests extra evidence checks
            if diag_resp.needs_more_evidence and diag_resp.extra_checks:
                self.emit_event("OBSERVE", f"Gathering additional checks requested by diagnosis: {diag_resp.extra_checks}")
                extra_ev, extra_ss = collect_evidence_for_category(category, include_screenshot=True)
                current_evidence.update(extra_ev)
                if extra_ss:
                    self.current_screenshot = extra_ss
                continue

            # ---------------------------------------------------------
            # 4. PLAN
            # ---------------------------------------------------------
            self.current_phase = "PLAN"
            plan_steps = diag_resp.plan
            if not plan_steps:
                self.emit_event("PLAN", "Diagnosis found no further remediation steps required.")
                break

            self.emit_event(
                "PLAN",
                f"Generated plan with {len(plan_steps)} step(s)",
                payload={"steps": [s.model_dump() for s in plan_steps]},
            )

            if self.dry_run:
                self.emit_event("DRY_RUN", "Dry-run mode enabled: skipping execution and finishing.")
                return AgentReport(
                    goal=raw_goal,
                    category=category,
                    status="PARTIALLY_RESOLVED",
                    root_cause=root_cause_summary,
                    actions_taken=[s.model_dump() for s in plan_steps],
                    before_metrics=before_metrics,
                    after_metrics=current_evidence,
                    user_recommendation="Dry-run completed successfully.",
                    iterations_run=iteration,
                )

            # ---------------------------------------------------------
            # 5 & 6. APPROVE & ACT & VERIFY for each step
            # ---------------------------------------------------------
            for step in plan_steps:
                if self.safety.is_aborted():
                    break

                # Overwrite step risk with server allowlist authority
                computed_risk = get_action_risk_tier(step.action, step.args)
                step.risk = computed_risk

                # Circuit breaker: Never repeat the exact same failed action more than twice
                action_key = f"{step.action}:{sorted(step.args.items())}"
                if self.failed_action_counts.get(action_key, 0) >= 2:
                    self.emit_event(
                        "PLAN",
                        f"Skipping action '{step.action}' because it already failed twice.",
                    )
                    continue

                # 5. APPROVE
                self.current_phase = "APPROVE"
                approved, approval_reason = self.safety.check_and_approve(
                    step,
                    ui_notifier=lambda ph, msg: self.emit_event(ph, msg),
                )
                if not approved:
                    self.emit_event("APPROVE", f"Action {step.step_id} ({step.action}) not approved: {approval_reason}")
                    continue

                # Log rollback / restore checkpoint
                rollback_info = self.safety.create_restore_point_or_rollback_log(step)

                # 6. ACT
                self.current_phase = "ACT"
                self.emit_event("ACT", f"Executing step {step.step_id}: {step.action} (args: {step.args})")
                t0 = time.time()
                act_ok, act_out = execute_action(step.action, step.args)
                t_dur = round(time.time() - t0, 2)

                exec_result = ActionExecutionResult(
                    step_id=step.step_id,
                    action=step.action,
                    success=act_ok,
                    return_code=0 if act_ok else 1,
                    output=act_out if act_ok else "",
                    error="" if act_ok else act_out,
                    timestamp=time.strftime("%H:%M:%S"),
                    duration_sec=t_dur,
                )
                self.safety.log_audit(step.action, step.args, step.risk, exec_result.model_dump())
                self.history.append({
                    "step_id": step.step_id,
                    "action": step.action,
                    "args": step.args,
                    "success": act_ok,
                    "output": act_out[:400],
                    "expected_outcome": step.expected_outcome,
                })
                self.emit_event("ACT", f"Result: {'SUCCESS' if act_ok else 'FAILED'} in {t_dur}s. {act_out[:180]}")

                if not act_ok:
                    self.failed_action_counts[action_key] = self.failed_action_counts.get(action_key, 0) + 1

                # -----------------------------------------------------
                # 7. VERIFY
                # -----------------------------------------------------
                self.current_phase = "VERIFY"
                self.emit_event("VERIFY", f"Observing system state to verify step {step.step_id} outcome...")
                post_ev, post_ss = collect_evidence_for_category(category, include_screenshot=True)
                current_evidence = post_ev
                if post_ss:
                    self.current_screenshot = post_ss

                ver_resp: VerificationResponse = self.llm.verify(
                    goal=raw_goal,
                    action_taken=step.model_dump(),
                    post_evidence=post_ev,
                    image_bytes=self.current_screenshot,
                )

                self.emit_event(
                    "VERIFY",
                    f"Verified: {ver_resp.outcome_verified} | Issue Resolved: {ver_resp.issue_resolved} | Next: {ver_resp.recommended_next_phase}",
                    payload=ver_resp.model_dump(),
                )

                if ver_resp.issue_resolved:
                    issue_resolved = True
                    break
                elif ver_resp.recommended_next_phase == "HUMAN_HELP":
                    self.emit_event("HUMAN_HELP", f"System requires user interaction: {ver_resp.observation}")
                    break

            if issue_resolved or (ver_resp and ver_resp.recommended_next_phase == "FINISH"):
                break

        # -------------------------------------------------------------
        # 8. FINISH
        # -------------------------------------------------------------
        self.current_phase = "FINISH"
        final_status = "RESOLVED" if issue_resolved else ("CANCELLED" if self.safety.is_aborted() else "PARTIALLY_RESOLVED")
        user_recommendation = (
            "All issues diagnosed and verified resolved."
            if issue_resolved
            else "Some remediation steps applied. If issues persist, verify cable connections or reboot the system."
        )

        report = AgentReport(
            goal=raw_goal,
            category=category,
            status=final_status,
            root_cause=root_cause_summary or "Diagnostics completed",
            actions_taken=self.history,
            before_metrics=before_metrics,
            after_metrics=current_evidence,
            user_recommendation=user_recommendation,
            iterations_run=iteration,
        )
        self.emit_event(
            "FINISH",
            f"Agent finished with status: {final_status}. {user_recommendation}",
            payload=report.model_dump(),
        )
        return report

    def _handle_direct_task(self, raw_goal: str, category: str) -> AgentReport:
        """Fast-track execution for direct tasks like 'open Notepad'."""
        self.current_phase = "PLAN"
        self.emit_event("PLAN", f"Direct task execution bypass: planning direct tool for '{raw_goal}'")

        goal_clean = raw_goal.lower()
        if "notepad" in goal_clean:
            step = PlanStep(
                step_id=1,
                action="launch_app",
                args={"name": "notepad"},
                expected_outcome="Notepad launched in foreground",
                risk="low",
            )
        elif "calc" in goal_clean:
            step = PlanStep(
                step_id=1,
                action="launch_app",
                args={"name": "calc"},
                expected_outcome="Calculator launched in foreground",
                risk="low",
            )
        elif "settings" in goal_clean:
            step = PlanStep(
                step_id=1,
                action="open_settings_uri",
                args={"uri": "ms-settings:"},
                expected_outcome="Windows Settings opened",
                risk="low",
            )
        else:
            step = PlanStep(
                step_id=1,
                action="launch_app",
                args={"name": raw_goal.split()[-1]},
                expected_outcome=f"Launched {raw_goal}",
                risk="low",
            )

        if self.dry_run:
            self.emit_event("DRY_RUN", f"Dry run direct task: {step.action}")
            return AgentReport(
                goal=raw_goal,
                category=category,
                status="RESOLVED",
                root_cause="Direct task execution",
                actions_taken=[step.model_dump()],
                before_metrics={},
                after_metrics={},
                user_recommendation=f"Dry run planned {step.action}.",
                iterations_run=1,
            )

        self.current_phase = "ACT"
        self.emit_event("ACT", f"Executing direct task: {step.action} (args: {step.args})")
        ok, out = execute_action(step.action, step.args)

        self.current_phase = "VERIFY"
        self.emit_event("VERIFY", f"Verified direct launch: {'OK' if ok else 'FAILED'}")

        self.current_phase = "FINISH"
        status = "RESOLVED" if ok else "FAILED"
        report = AgentReport(
            goal=raw_goal,
            category=category,
            status=status,
            root_cause="Direct task",
            actions_taken=[{"step_id": 1, "action": step.action, "args": step.args, "success": ok, "output": out}],
            before_metrics={},
            after_metrics={},
            user_recommendation="Application launched." if ok else f"Launch error: {out}",
            iterations_run=1,
        )
        self.emit_event("FINISH", f"Direct task finished: {status}", payload=report.model_dump())
        return report

