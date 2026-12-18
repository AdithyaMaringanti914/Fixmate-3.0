import time
import copy
from typing import Any, Optional

from vision_core.models.types import DAG, ExecutionStatus, TaskNode, StateDiff
from vision_core.capabilities.registry import CapabilityRegistry
from vision_core.execution.fsm_types import ExecutionState
from vision_core.control.execution_manager import ExecutionManager
from vision_core.execution.action_attempt_registry import ActionAttemptRegistry
from vision_core.planner.replanning_engine import ReplanningEngine
from vision_core.control.idempotency_gate import IdempotencyGate


class ExecutionFSM:
    """
    State-Driven Execution Finite State Machine:
    - Cooperative pause / resume / cancel polling
    - Anti-looping guard via ActionAttemptRegistry (never repeat failed action on unchanged state)
    - StateDiff validation (verifies real environment delta, not just interaction)
    - Intelligent 5-tier progressive retry hierarchy
    - Dynamic replanning engine activation
    - Hard stop on UNKNOWN capability/category
    """
    def __init__(self, memory_manager: Any, verification_engine: Any):
        self.memory_manager = memory_manager
        self.verification_engine = verification_engine
        self.registry = CapabilityRegistry()
        self.attempt_registry = ActionAttemptRegistry()
        self.replanning_engine = ReplanningEngine()

        self.state = ExecutionState.IDLE
        self.dag: Optional[DAG] = None
        self.current_node: Optional[TaskNode] = None
        self.max_retries_per_node = 3

        self.manager = ExecutionManager.get_instance()
        self.manager.attach_fsm(self)
        self.idempotency_gate = IdempotencyGate.get_instance()
        self._current_lock_key = ""

        self._last_state_hash = ""
        self._last_ws_before: Optional[Any] = None

    def start(self, dag: DAG) -> bool:
        """Starts the FSM loop. Returns True if DAG fully succeeded."""
        self.dag = dag
        self.state = ExecutionState.NEXT_NODE
        self.attempt_registry.clear()
        self.manager.progress_tracker.start()
        print(f"[FSM] Starting DAG execution with {len(dag.nodes)} nodes")

        while self.state not in (ExecutionState.FINISHED, ExecutionState.ERROR, ExecutionState.CANCELLED):
            self._check_pause_and_cancel()
            if self.state in (ExecutionState.FINISHED, ExecutionState.ERROR, ExecutionState.CANCELLED):
                break
            self._step()
            time.sleep(0.05)

        self.manager.progress_tracker.stop()
        return self.state == ExecutionState.FINISHED

    def _check_pause_and_cancel(self):
        while self.state == ExecutionState.PAUSED:
            time.sleep(0.2)
        if self.state == ExecutionState.CANCELLED:
            print("[FSM] Execution cancelled by user.")

    def skip_current_node(self) -> bool:
        if self.current_node and self.current_node.status in (ExecutionStatus.RUNNING, ExecutionStatus.IN_PROGRESS, ExecutionStatus.PENDING):
            print(f"[FSM] Skipping current node {self.current_node.id}")
            self.manager.state_manager.on_node_skip(self.current_node)
            self.state = ExecutionState.NEXT_NODE
            return True
        return False

    def retry_current_node(self) -> bool:
        if self.current_node:
            print(f"[FSM] Retrying current node {self.current_node.id}")
            self.manager.state_manager.on_node_retry(self.current_node)
            self.state = ExecutionState.PLAN
            return True
        return False

    def _step(self):
        """Advances the state machine one step."""
        if self.state == ExecutionState.NEXT_NODE:
            self._handle_next_node()
        elif self.state == ExecutionState.PLAN:
            self._handle_plan()
        elif self.state == ExecutionState.EXECUTE:
            self._handle_execute()
        elif self.state == ExecutionState.WAIT:
            self._handle_wait()
        elif self.state == ExecutionState.VERIFY:
            self._handle_verify()
        elif self.state == ExecutionState.UPDATE_WORLD:
            self._handle_update_world()
        elif self.state in (ExecutionState.PAUSED, ExecutionState.REPLANNING, ExecutionState.CANCELLED):
            pass
        else:
            print(f"[FSM] Invalid state transition from {self.state}")
            self.state = ExecutionState.ERROR

    def _sync_planner_memory(self):
        if not self.dag: return
        completed = [n.id for n in self.dag.nodes.values() if n.status == ExecutionStatus.COMPLETED]
        pending = [n.id for n in self.dag.nodes.values() if n.status == ExecutionStatus.PENDING]
        curr_id = self.current_node.id if self.current_node else None
        self.memory_manager.update_planner_state(curr_id, completed, pending)

    def _handle_next_node(self):
        ready_nodes = self.dag.get_ready_nodes()
        self._sync_planner_memory()

        if ready_nodes:
            self.current_node = ready_nodes[0]
            self.manager.state_manager.on_node_start(self.current_node)
            self.state = ExecutionState.PLAN
        else:
            if all(n.status in (ExecutionStatus.COMPLETED, ExecutionStatus.SKIPPED) for n in self.dag.nodes.values()):
                self.state = ExecutionState.FINISHED
                print("[FSM] All tasks completed successfully.")
            elif any(n.status == ExecutionStatus.FAILED for n in self.dag.nodes.values()):
                self.state = ExecutionState.ERROR
                self.manager.state_manager.update_blocked_nodes(self.dag)
                print("[FSM] Execution halted due to failed node.")
            else:
                self.state = ExecutionState.FINISHED
                print("[FSM] Execution finished.")

    def _handle_plan(self):
        # HARD STOP: Unknown capability check
        if not self.registry.has_capability(self.current_node.capability):
            print(f"[FSM] HARD STOP: Capability '{self.current_node.capability}' is UNKNOWN. Execution blocked.")
            self.current_node.status = ExecutionStatus.FAILED
            self.current_node.failure_reason = f"UNKNOWN capability: {self.current_node.capability}"
            self.state = ExecutionState.ERROR
            return

        capability = self.registry.get_capability(self.current_node.capability)
        capability.plan(self.current_node.action)
        self.state = ExecutionState.EXECUTE

    def _handle_execute(self):
        # 1. Check Max Retries
        if self.current_node.retry_count >= self.max_retries_per_node:
            print(f"[FSM] Node {self.current_node.id} failed after {self.max_retries_per_node} retries. Halting.")
            self.manager.state_manager.on_node_failure(
                self.current_node,
                reason=f"Exceeded max retries ({self.max_retries_per_node})",
                suggested_recovery="Manual intervention required"
            )
            self.state = ExecutionState.ERROR
            return

        # 2. Capture pre-action WorldState fingerprint for anti-looping & state delta
        self.memory_manager.sync_os_state()
        current_ws = self.memory_manager.world_state
        state_hash_before = current_ws.fingerprint()
        target_str = str(self.current_node.action.target or "")

        # 3. Anti-Looping Invariant: Block duplicate execution in identical unchanged state
        if self.attempt_registry.should_block_retry(self.current_node.capability, target_str, state_hash_before):
            print(f"[FSM] Anti-Loop triggered: Action '{self.current_node.capability}' cannot repeat in unchanged state. Activating ReplanningEngine.")
            new_dag = self.replanning_engine.replan(
                current_goal=self.current_node.id,
                current_world_state=current_ws,
                failed_node=self.current_node,
                failure_reason="Unchanged state after previous failure",
                execution_history=self.memory_manager.action_history,
                remaining_dag=self.dag
            )
            if new_dag and len(new_dag.nodes) > 0 and not self.current_node.id.startswith("Recover_"):
                self.dag = new_dag
                self.state = ExecutionState.NEXT_NODE
                return
            else:
                self.current_node.status = ExecutionStatus.FAILED
                self.state = ExecutionState.ERROR
                return

        self._last_state_hash = state_hash_before
        self._last_ws_before = copy.copy(current_ws)

        # 4. Idempotency Gate Check: avoid duplicate execution if postcondition is already met
        idempotency_decision = self.idempotency_gate.evaluate(self.current_node, current_ws)
        if idempotency_decision.already_satisfied:
            print(f"[FSM Idempotency] Skipping execution: {idempotency_decision.reason}")
            self.current_node.status = ExecutionStatus.COMPLETED
            self.current_node.reasoning = f"Idempotency: {idempotency_decision.reason}"
            self.state = ExecutionState.UPDATE_WORLD
            return

        if not idempotency_decision.should_execute:
            print(f"[FSM Idempotency] Execution blocked: {idempotency_decision.reason}")
            self.current_node.status = ExecutionStatus.FAILED
            self.current_node.failure_reason = idempotency_decision.reason
            self.state = ExecutionState.ERROR
            return

        self._current_lock_key = idempotency_decision.target_lock_key

        print(f"[FSM] Executing {self.current_node.id} ({self.current_node.capability}) - Attempt {self.current_node.retry_count + 1}")
        capability = self.registry.get_capability(self.current_node.capability)

        success = capability.execute(self.current_node.action)

        if success:
            self.state = ExecutionState.WAIT
        else:
            cap_err = getattr(capability, "last_error_code", "") or ""
            cap_msg = getattr(capability, "last_error_message", "") or ""
            if cap_err in ("FOCUS_NOT_CONFIRMED", "PROVIDER_AUTH_ERROR_401", "PROVIDER_RATE_LIMIT_429", "UNSUPPORTED_TARGET") or getattr(self.current_node, "failure_policy", "") == "ABORT_ON_FAIL":
                if self._current_lock_key:
                    self.idempotency_gate.release_target_lock(self._current_lock_key)
                    self._current_lock_key = ""
                self.current_node.status = ExecutionStatus.FAILED
                self.current_node.failure_reason = f"[{cap_err or 'ABORT_ON_FAIL'}] {cap_msg or 'Execution aborted'}"
                self.manager.state_manager.on_node_failure(
                    self.current_node,
                    reason=self.current_node.failure_reason,
                    suggested_recovery="Confirm target window focus or check provider credentials"
                )
                self.manager.state_manager.update_blocked_nodes(self.dag)
                self.state = ExecutionState.ERROR
                return
            self._trigger_recovery(cap_err or "EXECUTION_FAILURE", capability)

    def _handle_wait(self):
        time.sleep(0.3)
        self.state = ExecutionState.VERIFY

    def _handle_verify(self):
        # Sync ground truth and calculate StateDiff
        self.memory_manager.sync_os_state()
        ws_after = self.memory_manager.world_state
        state_diff: Optional[StateDiff] = None
        if self._last_ws_before is not None:
            state_diff = self._last_ws_before.diff(ws_after)

        result = self.verification_engine.verify(self.current_node, state_diff=state_diff)

        # Release target lock after verification
        if self._current_lock_key:
            self.idempotency_gate.release_target_lock(self._current_lock_key)
            self._current_lock_key = ""

        # Record attempt with state delta in Anti-Loop Registry
        self.attempt_registry.record_attempt(
            node_id=self.current_node.id,
            action_name=self.current_node.capability,
            target=str(self.current_node.action.target or ""),
            state_hash_before=self._last_state_hash,
            state_hash_after=ws_after.fingerprint(),
            success=result.success,
            failure_reason=result.message,
            retry_count=self.current_node.retry_count,
            state_diff_type=state_diff.change_type if state_diff else "NO_CHANGE"
        )

        if result.success:
            self.state = ExecutionState.UPDATE_WORLD
        else:
            print(f"[FSM] Verification failed: [{result.error_code}] {result.message}")
            capability = self.registry.get_capability(self.current_node.capability)
            self._trigger_recovery(result.error_code, capability, state_diff=state_diff)

    def _trigger_recovery(self, error_code: str, capability: Any, state_diff: Optional[StateDiff] = None):
        if self._current_lock_key:
            self.idempotency_gate.release_target_lock(self._current_lock_key)
            self._current_lock_key = ""

        self.current_node.retry_count += 1
        current_attempt = self.current_node.retry_count
        print(f"[FSM] Progressive Recovery (Attempt {current_attempt}/{self.max_retries_per_node}, Error: {error_code})")

        # Level 5: Escalate to user if retries exhausted
        if current_attempt >= self.max_retries_per_node:
            print("[FSM Recovery Level 5] Retries exhausted. Escalating failure to user.")
            self.current_node.status = ExecutionStatus.FAILED
            self.manager.state_manager.update_blocked_nodes(self.dag)
            self.state = ExecutionState.ERROR
            return

        # Level 4: If NO_CHANGE occurred, attempt Replanning before blindly repeating
        if state_diff and state_diff.change_type == "NO_CHANGE" and current_attempt >= 2:
            print("[FSM Recovery Level 4] NO_CHANGE detected. Activating ReplanningEngine.")
            new_dag = self.replanning_engine.replan(
                current_goal=self.current_node.id,
                current_world_state=self.memory_manager.world_state,
                failed_node=self.current_node,
                failure_reason=error_code,
                execution_history=self.memory_manager.action_history,
                remaining_dag=self.dag
            )
            if new_dag and len(new_dag.nodes) > 0:
                self.dag = new_dag
                self.state = ExecutionState.NEXT_NODE
                return

        # Specific Recovery Logic
        if error_code == "ERR_PROCESS_NOT_FOUND":
            print("[FSM Recovery Level 2] Process missing. Relaunching target application...")
            reopen_cap = self.registry.get_capability("OpenBrowser")
            reopen_cap.execute(self.current_node.action)
        elif error_code == "ERR_URL_NOT_MATCHED":
            print("[FSM Recovery Level 2] URL mismatch. Re-navigating to address bar...")
            nav_cap = self.registry.get_capability("NavigateURL")
            nav_cap.execute(self.current_node.action)
        elif error_code == "ERR_LOGIN_REQUIRED":
            print("[FSM Recovery Level 5] Authentication barrier. Pausing workflow for user login...")
            ws = self.memory_manager.world_state
            if hasattr(ws, "browser_state"):
                ws.browser_state.authentication_state = "login_required"
            self.manager.state_manager.on_node_failure(
                self.current_node,
                reason="Login required",
                suggested_recovery="Complete login in browser"
            )
            self.state = ExecutionState.ERROR
            return
        elif error_code in ("ERR_VISUAL_VERIFICATION_FAILED", "ERR_PAGE_NOT_LOADED"):
            print("[FSM Recovery Level 3] Refreshing target page to re-establish controls...")
            refresh_cap = self.registry.get_capability("RefreshPage")
            refresh_cap.execute(self.current_node.action)
        else:
            capability.recover(self.current_node.action)

        time.sleep(0.3)
        self.state = ExecutionState.EXECUTE

    def _handle_update_world(self):
        self.memory_manager.sync_os_state()
        self.manager.state_manager.on_node_success(self.current_node)
        self.manager.world_publisher.publish_update(current_planner_node=self.current_node.id)
        self.state = ExecutionState.NEXT_NODE
