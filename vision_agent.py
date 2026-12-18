import os
import sys
import time
import json
import threading

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
from typing import Dict, Any
from dataclasses import asdict

from vision_core.nlu.semantic_parser import SemanticParser
from vision_core.planner.task_graph_builder import TaskGraphBuilder
from vision_core.memory.memory_manager import MemoryManager
from vision_core.control.execution_manager import ExecutionManager
from vision_core.control.hud_controller import HUDController

class VisionAgentFacade:
    """
    Unified Production Runtime Facade for the Vision Agent.
    Routes execution to canonical vision_core modules and exposes
    interactive Control Center actions.
    """
    def __init__(self):
        self.running = False
        self.goal = ""
        self.log = []
        self.current_frame_b64 = None
        
        from providers.factory import ProviderFactory
        self.provider = ProviderFactory.create()
            
        # Initialize Core Components
        self.memory_manager = MemoryManager()
        self.semantic_parser = SemanticParser(self.provider)
        self.task_graph_builder = TaskGraphBuilder()
        from vision_core.verification.verification_engine import VerificationEngine
        self.verifier = VerificationEngine(self.memory_manager)
        
        from vision_core.execution.execution_engine import ExecutionFSM
        self.fsm = ExecutionFSM(self.memory_manager, self.verifier)
        
        self.manager = ExecutionManager.get_instance()
        self.manager.attach_fsm(self.fsm)
        self.hud_controller = HUDController(self.manager)
        from vision_core.orchestrator.unified_router import UnifiedRequestRouter
        self.router = UnifiedRequestRouter(
            provider=self.provider,
            memory_manager=self.memory_manager,
            fsm=self.fsm,
        )
        self.last_transparency: Dict[str, Any] = {}

        # Agentic Diagnose-and-Fix Loop Integration
        from agent.loop import AgenticDiagnoseAndFixLoop
        from agent.llm import LLMClient
        from agent.actions.freefall_bridge import FreefallBridge
        self.agent_llm = LLMClient(provider=self.provider)
        self.agent_loop = AgenticDiagnoseAndFixLoop(
            llm_client=self.agent_llm,
            event_listener=self._on_agent_event,
        )
        self.freefall = FreefallBridge.get_instance()
        from vision_core.problem.gemini_decision_engine import GeminiDecisionEngine
        self.decision_engine = GeminiDecisionEngine(provider=self.provider)
        self._decision_stop_event = threading.Event()

    def _on_agent_event(self, event: Dict[str, Any]):
        phase = event.get("phase", "INFO")
        msg = event.get("message", "")
        formatted = f"[{phase}] {msg}"
        self._append_log(formatted)
        try:
            from vision_core.control.event_bus import ExecutionBus, Event, EventType
            ExecutionBus.get_instance().publish(Event(
                event_type=EventType.LLM_THOUGHT_UPDATED,
                payload={"thought": formatted, "phase": phase, "message": msg, "timestamp": event.get("timestamp")},
            ))
        except Exception:
            pass

    def _append_log(self, msg: str):
        try:
            print(msg)
        except UnicodeEncodeError:
            try:
                print(msg.encode("ascii", errors="backslashreplace").decode("ascii"))
            except Exception:
                pass
        self.log.append(f"[{time.strftime('%H:%M:%S')}] {msg}")
        self.manager.push_llm_thought(msg)

    def start(self, goal: str, block: bool = False):
        if self.running:
            return False
            
        self.running = True
        self.goal = goal
        self.log = []
        self._append_log(f"Starting Agentic Vision Loop with goal: {goal}")
        
        if block:
            self._run_agentic_loop()
        else:
            self._thread = threading.Thread(target=self._run_agentic_loop, daemon=True)
            self._thread.start()
            
        return True

    def plan(self, goal: str) -> Dict[str, Any]:
        """
        Agentic Plan Generation:
        Collects real evidence and queries LLM for diagnosis & remediation steps,
        returning a DAG for the Execution Sandbox.
        Never throws a 'please clarify' failure.
        """
        self.goal = goal
        self.log = []
        self._append_log(f"Planning Agentic Vision Loop for goal: {goal}")

        category, is_direct = self.agent_llm.classify_intent(goal)
        self._append_log(f"[Intake] Intent classified: [{category.upper()}] (Direct Task: {is_direct})")

        from agent.collectors import collect_evidence_for_category
        from agent.actions.registry import get_allowed_actions_documentation
        from agent.models import PlanStep

        evidence, ss = collect_evidence_for_category(category, include_screenshot=True)
        self._append_log(f"[Observe] Collected machine evidence ({len(evidence)} subsystems)")

        if is_direct:
            goal_lower = goal.lower()
            if "notepad" in goal_lower:
                plan_steps = [PlanStep(step_id=1, action="launch_app", args={"name": "notepad"}, expected_outcome="Notepad launched in foreground", risk="low")]
            elif "calc" in goal_lower:
                plan_steps = [PlanStep(step_id=1, action="launch_app", args={"name": "calc"}, expected_outcome="Calculator launched in foreground", risk="low")]
            elif "settings" in goal_lower:
                plan_steps = [PlanStep(step_id=1, action="open_settings_uri", args={"uri": "ms-settings:"}, expected_outcome="Windows Settings opened", risk="low")]
            else:
                plan_steps = [PlanStep(step_id=1, action="launch_app", args={"name": goal.split()[-1]}, expected_outcome=f"Launched {goal}", risk="low")]
            root_cause = "Direct User Task"
            confidence = 1.0
        else:
            allowed_doc = get_allowed_actions_documentation()
            diag_resp = self.agent_llm.diagnose(
                goal=goal,
                category=category,
                evidence=evidence,
                history=[],
                image_bytes=ss,
                allowed_actions_doc=allowed_doc,
            )
            plan_steps = diag_resp.plan
            root_cause = diag_resp.root_cause_hypotheses[0].cause if diag_resp.root_cause_hypotheses else "System Diagnosis Complete"
            confidence = diag_resp.root_cause_hypotheses[0].confidence if diag_resp.root_cause_hypotheses else 0.85

        # Format into ExecutionSandbox DAG nodes
        nodes = {}
        for s in plan_steps:
            nodes[f"Step_{s.step_id}"] = {
                "capability": s.action,
                "action_type": s.action,
                "target": json.dumps(s.args) if isinstance(s.args, dict) else str(s.args),
                "enabled": True,
                "dependencies": [f"Step_{s.step_id - 1}"] if s.step_id > 1 else [],
                "risk": s.risk,
                "expected_outcome": s.expected_outcome,
            }

        risk_level = "High" if any(s.risk == "high" for s in plan_steps) else ("Moderate" if any(s.risk == "medium" for s in plan_steps) else "Low")

        self.last_transparency = {
            "original_request": goal,
            "classified_intent": category,
            "resolved_target": root_cause,
            "current_pipeline": "Agentic Loop (Intake → Observe → Diagnose → Plan)",
            "current_window": "Desktop",
            "current_action": plan_steps[0].action if plan_steps else "None",
            "execution_state": "PLANNED",
            "verification_result": "READY",
            "error_or_recovery_reason": "None",
        }

        return {
            "success": True,
            "analysis": {
                "dag_dict": {"nodes": nodes},
                "execution_time_sec": max(5, len(plan_steps) * 6),
                "risk_level": risk_level,
                "internet_required": any("network" in s.action or "browser" in s.action for s in plan_steps),
                "login_required": False,
                "required_apps": [s.action for s in plan_steps],
                "required_permissions": [s.risk for s in plan_steps],
            },
            "diagnostic_summary": {
                "root_cause": root_cause,
                "confidence": confidence,
                "is_healthy": len(plan_steps) == 0,
                "explanation": f"Categorized as {category}. Machine telemetry analyzed by FixMate Agentic Loop.",
                "evidence": [
                    {"source": k, "status": "observed", "value": v}
                    for k, v in list(evidence.items())[:6]
                ],
            },
            "transparency": self.last_transparency,
        }

    def _run_agentic_loop(self):
        """Execute the full agentic diagnose-and-fix loop."""
        try:
            report = self.agent_loop.run(self.goal)
            self._append_log(f"Agent Loop Finished with status: {report.status}")
            if report.status == "RESOLVED":
                self._append_log("Result: Workflow completed and verified successfully!")
            elif report.status == "PARTIALLY_RESOLVED":
                self._append_log(f"Result: Partially resolved. {report.user_recommendation}")
            else:
                self._append_log(f"Result: Needs your help. {report.user_recommendation}")
        except Exception as e:
            import traceback
            self._append_log(f"Fatal error during agentic loop: {str(e)}")
            traceback.print_exc()
        finally:
            self.running = False

    def execute_dag(self, dag_dict: dict) -> bool:
        if self.running:
            return False
            
        self.running = True
        self._append_log("Starting Execution from Sandbox approved DAG.")
        self._thread = threading.Thread(target=self._run_from_sandbox_dag, args=(dag_dict,), daemon=True)
        self._thread.start()
        return True

    def _run_from_sandbox_dag(self, dag_dict: dict):
        try:
            from agent.actions.registry import execute_action
            nodes = dag_dict.get("nodes", {})
            self._append_log(f"Executing {len(nodes)} approved task nodes...")
            all_ok = True
            for nid, node_data in nodes.items():
                if not node_data.get("enabled", True):
                    self._append_log(f"Skipping disabled node: {nid}")
                    continue
                action = node_data.get("capability") or node_data.get("action_type")
                target = node_data.get("target", "{}")
                try:
                    args = json.loads(target) if target.startswith("{") else {"target": target}
                except Exception:
                    args = {"target": target}
                
                self._append_log(f"[ACT] Executing {nid}: {action} (args: {args})")
                ok, out = execute_action(action, args)
                if not ok:
                    self._append_log(f"[ACT FAILED] {nid}: {out}")
                    all_ok = False
                else:
                    self._append_log(f"[ACT SUCCESS] {nid}: {out[:120]}")

            if all_ok:
                self._append_log("Result: Workflow completed successfully!")
            else:
                self._append_log("Result: Workflow completed with errors.")
        except Exception as e:
            self._append_log(f"Fatal error during execution: {e}")
        finally:
            self.running = False

    def pause(self) -> bool:
        self._append_log("Pausing agent...")
        return self.manager.pause()

    def resume(self) -> bool:
        self._append_log("Resuming agent...")
        return self.manager.resume()

    def stop(self):
        self._append_log("Stopping Vision Agent...")
        self.running = False
        self._decision_stop_event.set()
        self.freefall.stop_active_task()
        return self.manager.stop()

    def cancel(self):
        self._append_log("Cancelling workflow...")
        self.running = False
        self._decision_stop_event.set()
        self.freefall.stop_active_task()
        return self.manager.cancel()

    def freefall_preview(self, goal: str, private_app: str = None, fake: bool = None) -> Dict[str, Any]:
        """Understand problem/goal via real Gemini API, then run Freefall dry-run preview."""
        self.goal = goal
        self._append_log(f"[Freefall] Starting Gemini problem-understanding + dry-run preview: {goal}")
        gemini_plan: Dict[str, Any] = {}
        compiled_goal = goal
        try:
            gemini_plan = self.decision_engine.understand_and_plan(
                goal,
                include_screenshot=False,
                log_callback=self._append_log,
            )
            compiled_goal = gemini_plan.get("freefall_compiled_goal") or goal
        except Exception as exc:
            self._append_log(f"[Gemini Planner] Fallback to raw instruction ({exc})")

        # If H1 is a deterministic SAFE_FIX_COMMAND, we don't need Freefall dry-run to preview it
        hyps = (gemini_plan or {}).get("hypotheses") or []
        first_exec_type = str(hyps[0].get("execution_type", "")).upper() if hyps else ""
        if first_exec_type == "SAFE_FIX_COMMAND":
            steps_summary = " → ".join(
                f"{h.get('id')}: {h.get('title')}" + (f" (`{h.get('fix_command')}`)" if h.get("fix_command") else "")
                for h in hyps[:4]
            )
            summary = f"[{gemini_plan.get('input_type', 'PLAN')}] {gemini_plan.get('understood_problem', '')} | Plan: {steps_summary}"
            return {"success": True, "summary": summary, "details": {"gemini_plan": gemini_plan, "mode": "hybrid-safe-fix"}}

        ok, summary, details = self.freefall.preview_plan(
            instruction=compiled_goal,
            private_app=private_app,
            fake=fake,
            log_callback=self._append_log,
        )
        details = dict(details or {})
        if gemini_plan:
            details["gemini_plan"] = gemini_plan
            entry_target = (gemini_plan.get("initial_entry_action") or {}).get("target") or ""
            prefix = f"[{gemini_plan.get('input_type', 'PLAN')}] {gemini_plan.get('understood_problem', '')}"
            if entry_target:
                prefix += f" | Entry: {entry_target}"
            if not ok and hyps:
                # Gemini produced a valid multi-hypothesis plan even though Freefall's dry-run
                # couldn't see the target window yet (e.g. covered by FixMate UI).
                steps_summary = " → ".join(f"{h.get('id')}: {h.get('title')}" for h in hyps[:4])
                return {
                    "success": True,
                    "summary": f"{prefix} | Ready Plan: {steps_summary}",
                    "details": details,
                }
            summary = f"{prefix} → {summary}"
        return {"success": ok, "summary": summary, "details": details}

    def freefall_execute(
        self,
        goal: str,
        mode: str = "dry-run",
        private_app: str = None,
        fake: bool = None,
    ) -> Dict[str, Any]:
        """Execute a user-approved visual fix via Gemini Decision-Based Movement Loop + Freefall."""
        self.goal = goal
        self.running = True
        self._decision_stop_event.clear()
        try:
            ok, summary, details = self.decision_engine.execute_decision_loop(
                user_input=goal,
                freefall_bridge=self.freefall,
                mode=mode,
                private_app=private_app,
                fake=fake,
                max_steps=10,
                stop_event=self._decision_stop_event,
                log_callback=self._append_log,
            )
            return {"success": ok, "summary": summary, "details": details}
        finally:
            self.running = False

    def skip_step(self):
        self._append_log("Skipping current step...")
        return self.manager.skip_current_step()

    def retry_step(self):
        self._append_log("Retrying current step...")
        return self.manager.retry_current_step()

    def edit_prompt(self, new_prompt: str):
        self.goal = new_prompt
        self._append_log(f"Modifying goal prompt to: {new_prompt}")
        return self.manager.edit_prompt(new_prompt)

    def inject_instruction(self, instruction: str):
        self._append_log(f"Injecting live instruction: {instruction}")
        return self.manager.inject_instruction(instruction)

    def process_voice_command(self, command: str):
        return self.manager.process_voice_command(command)

    def get_status(self) -> Dict[str, Any]:
        control_state = self.manager.get_full_control_state()
        ws_dict = asdict(self.memory_manager.world_state)
        for k, v in ws_dict.items():
            if isinstance(v, set):
                ws_dict[k] = list(v)

        control_state.update({
            "running": self.running,
            "goal": self.goal,
            "log": list(self.log),
            "world_state_summary": ws_dict,
            "frame": self.current_frame_b64,
            "transparency": dict(self.last_transparency),
            "freefall": self.freefall.is_available(),
        })
        return control_state

# Global singleton instance
vision_agent = VisionAgentFacade()
