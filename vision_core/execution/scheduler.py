from typing import Dict, Any, Type
import time

from vision_core.models.types import DAG, ExecutionStatus, TaskNode
from .executors.base_executor import BaseExecutor
from .executors.os_executor import OSExecutor
from .executors.browser_executor import BrowserExecutor
from .executors.vision_executor import VisionExecutor

class Scheduler:
    """
    Module 8: Execution Scheduler
    Executes one planner node at a time. Never overlaps.
    """
    def __init__(self, recovery_engine: Any, verifier: Any):
        self.recovery_engine = recovery_engine
        self.verifier = verifier
        
        # Registry of executors
        self.executors: Dict[str, BaseExecutor] = {
            "OSExecutor": OSExecutor(),
            "BrowserExecutor": BrowserExecutor(),
            "VisionExecutor": VisionExecutor(),
        }
        
    def execute_dag(self, dag: DAG) -> bool:
        print(f"Executing DAG with {len(dag.nodes)} nodes")
        
        while True:
            ready_nodes = dag.get_ready_nodes()
            
            if not ready_nodes:
                # Check if all completed
                if all(node.status == ExecutionStatus.COMPLETED for node in dag.nodes.values()):
                    print("All tasks completed successfully.")
                    return True
                
                # Check for failed nodes
                if any(node.status == ExecutionStatus.FAILED for node in dag.nodes.values()):
                    print("Execution halted due to failed node.")
                    return False
                    
                print("Execution halted: No ready nodes but not all completed (Deadlock).")
                return False
                
            for node in ready_nodes:
                node.status = ExecutionStatus.IN_PROGRESS
                
                executor = self.executors.get(node.executor, self.executors["OSExecutor"])
                
                # Execution with retries via Recovery Engine
                success = self.recovery_engine.attempt(node, executor, self.verifier)
                
                if success:
                    node.status = ExecutionStatus.COMPLETED
                else:
                    node.status = ExecutionStatus.FAILED
                    # Fail fast architecture
                    return False
                    
                # Artificial delay to ensure UI stability (Scheduler duty)
                time.sleep(0.5)
