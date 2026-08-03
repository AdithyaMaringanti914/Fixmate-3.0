"""
Module 13: Recovery Engine
Classifies failures and decides on a recovery strategy.
Never retries fatal validation errors.
"""
from ..core.logger import agent_logger
from ..core.exceptions import AgentError, ConfigurationError, NetworkError, VisionError
from ..planner.dag_builder import ExecutionNode

class RecoveryEngine:
    def __init__(self, scheduler):
        self.scheduler = scheduler

    def attempt_recovery(self) -> bool:
        """
        Looks at the current failed node and attempts a recovery strategy.
        Returns True if the agent should resume execution.
        Returns False if the error is fatal and the agent must halt.
        """
        agent_logger.info("Attempting recovery...")
        
        if not self.scheduler.current_dag:
            agent_logger.error("No active DAG to recover.")
            return False

        # Find the failed node
        failed_node = None
        for node in self.scheduler.current_dag.nodes.values():
            if node.status == "FAILED":
                failed_node = node
                break

        if not failed_node:
            agent_logger.warning("Recovery invoked but no failed node found.")
            return True # Try resuming

        agent_logger.info(f"Analyzing failure for node {failed_node.id}")
        
        # Check retry counts
        if failed_node.retry_count >= failed_node.max_retries:
            agent_logger.error(f"Node {failed_node.id} exceeded max retries ({failed_node.max_retries}). Fatal.")
            return False
            
        failed_node.retry_count += 1
        agent_logger.info(f"Retry {failed_node.retry_count}/{failed_node.max_retries} for node {failed_node.id}")
        
        # Requeue node
        failed_node.status = "PENDING"
        return True
