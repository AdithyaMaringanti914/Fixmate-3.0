"""
Module 8: Execution Scheduler
Ensures single-threaded execution of tasks. Prevents duplicate typing, launching, clicking.
Now handles dynamic target re-resolution to prevent clicking stale screen maps.
"""
import threading
from typing import Optional

from ..planner.dag_builder import TaskDAG, ExecutionNode
from ..core.logger import agent_logger
from ..core.exceptions import ExecutorError
from .executors.os_executor import OSExecutor
from .executors.browser_executor import BrowserExecutor
from .executors.mouse_executor import MouseExecutor
from .results import ExecutionResult, ClickResult
from ..perception.verification import ActionVerifier

class ExecutionScheduler:
    def __init__(self, perception_engine):
        self._execution_lock = threading.Lock()
        self.current_dag: Optional[TaskDAG] = None
        self.perception = perception_engine
        self.verifier = ActionVerifier(perception_engine)
        
        self.executors = {
            "OS": OSExecutor(),
            "BROWSER": BrowserExecutor(),
            "MOUSE": MouseExecutor(),
        }

    def load_dag(self, dag: TaskDAG):
        self.current_dag = dag

    def has_more_nodes(self) -> bool:
        if not self.current_dag:
            return False
        return len(self.current_dag.get_ready_nodes()) > 0

    def execute_next_node(self) -> ExecutionResult:
        """
        Pops the next ready node, re-resolves the target, and executes it.
        Returns a rich ExecutionResult.
        """
        if not self.current_dag:
            return ExecutionResult(issued=False, verification_passed=False, failure_reason="No active DAG")

        ready_nodes = self.current_dag.get_ready_nodes()
        if not ready_nodes:
            return ExecutionResult(issued=False, verification_passed=False, failure_reason="No ready nodes")

        node = ready_nodes[0]
        
        with self._execution_lock:
            agent_logger.info(f"Executing node {node.id}: {node.action.verb}")
            node.status = "IN_PROGRESS"
            
            try:
                executor = self.executors.get(node.executor_type)
                if not executor:
                    raise ExecutorError(f"No executor found for type {node.executor_type}")
                
                # Dynamic Re-resolution (Prevent Stale Clicks)
                if node.executor_type == "MOUSE":
                    target = node.action.target_object
                    if not target:
                        return ExecutionResult(issued=False, verification_passed=False, failure_reason="Missing target for MOUSE")
                    
                    # Re-resolve against current perception state
                    current_coords = self.perception.resolve_element_coordinates(target.identifier)
                    if not current_coords:
                        # Target vanished or moved
                        failure_reason = f"Target {target.identifier} no longer found in current UI. Map is stale."
                        agent_logger.warning(failure_reason)
                        node.status = "FAILED"
                        return ExecutionResult(issued=False, verification_passed=False, failure_reason=failure_reason)
                    
                    # Store pre-click state for NoOp detection
                    pre_click_state = self.perception.observe()
                    
                    # Issue the click command
                    click_result = executor.execute_click(node.action, current_coords)
                    
                    # If input verification failed
                    if not (click_result.cursor_reached and click_result.mouse_down and click_result.mouse_up):
                        node.status = "FAILED"
                        return ExecutionResult(issued=True, verification_passed=False, failure_reason=click_result.failure_reason, click_result=click_result)
                    
                    # Level 2 UI Verification
                    post_click_state = self.perception.observe()
                    ui_changed, reason = self.verifier.verify_ui_changed(pre_click_state, post_click_state)
                    
                    click_result.ui_changed = ui_changed
                    click_result.verification_passed = ui_changed
                    click_result.failure_reason = reason if not ui_changed else None
                    
                    if click_result.verification_passed:
                        node.status = "COMPLETED"
                        agent_logger.info(f"Node {node.id} executed and verified successfully.")
                    else:
                        node.status = "FAILED"
                        agent_logger.warning(f"Node {node.id} execution failed verification: {reason}")
                        
                    return ExecutionResult(issued=True, verification_passed=click_result.verification_passed, failure_reason=click_result.failure_reason, click_result=click_result)
                
                else:
                    # Non-mouse execution
                    executor.execute(node.action)
                    node.status = "COMPLETED" # Wait for StateMachine to do high-level verify
                    return ExecutionResult(issued=True, verification_passed=True)
                    
            except Exception as e:
                agent_logger.error(f"Execution failed for node {node.id}: {e}")
                node.status = "FAILED"
                return ExecutionResult(issued=False, verification_passed=False, failure_reason=str(e))
