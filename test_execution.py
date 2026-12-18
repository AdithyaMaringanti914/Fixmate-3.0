import os
from vision_core.models.types import Goal, SemanticAction
from vision_core.planner.task_graph_builder import TaskGraphBuilder
from vision_core.verification.verification_engine import VerificationEngine
from vision_core.execution.execution_engine import ExecutionFSM
from vision_core.memory.memory_manager import MemoryManager

def run_test():
    goal = Goal(goal_id="g1", description="test")
    goal.actions = [
        SemanticAction("LAUNCH", "Browser"),
        SemanticAction("NAVIGATE", "Gmail"),
        SemanticAction("COMPOSE"),
    ]

    builder = TaskGraphBuilder()
    dag = builder.build(goal)

    memory_manager = MemoryManager()
    verifier = VerificationEngine(memory_manager)
    fsm = ExecutionFSM(memory_manager, verifier)

    print("--- Starting Execution ---")
    fsm.start(dag)
    print("--- Execution Completed ---")

if __name__ == "__main__":
    run_test()
