from vision_core.models.types import TaskNode
from vision_core.execution.executors.base_executor import BaseExecutor
from .verifier import Verifier
import time

class RecoveryEngine:
    """
    Module 12: Recovery Engine
    Attempts local retry (max 3) if verification fails.
    """
    def __init__(self):
        self.max_retries = 3

    def attempt(self, node: TaskNode, executor: BaseExecutor, verifier: Verifier) -> bool:
        while node.retry_count < self.max_retries:
            try:
                print(f"[RecoveryEngine] Attempt {node.retry_count + 1} for node {node.id}")
                success, msg = executor.execute(node.action)
                
                if success:
                    # Wait for transition
                    time.sleep(1.0)
                    if verifier.verify(node.verification):
                        return True
                    else:
                        print(f"[RecoveryEngine] Verification failed for {node.id}")
                else:
                    print(f"[RecoveryEngine] Execution failed for {node.id}: {msg}")
                    
            except Exception as e:
                print(f"[RecoveryEngine] Exception during execution: {e}")
                
            node.retry_count += 1
            time.sleep(1.0) # Backoff
            
        print(f"[RecoveryEngine] Max retries reached for node {node.id}. Halting.")
        return False
