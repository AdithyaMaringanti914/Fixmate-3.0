import os
from vision_core.models.types import Goal, SemanticAction
from vision_core.planner.task_graph_builder import TaskGraphBuilder
from vision_core.verification.verification_engine import VerificationEngine
from vision_core.execution.execution_engine import ExecutionFSM
from vision_core.memory.memory_manager import MemoryManager

def run_test():
    goal = Goal(goal_id="w1", description="test world state")
    goal.actions = [
        SemanticAction("LAUNCH", "Browser"),
        SemanticAction("NAVIGATE", "Gmail"),
    ]

    builder = TaskGraphBuilder()
    dag = builder.build(goal)

    memory_manager = MemoryManager()
    verifier = VerificationEngine(memory_manager)
    fsm = ExecutionFSM(memory_manager, verifier)
    
    # 1. Sync Mocked OS state
    memory_manager.sync_os_state()
    print("--- Initial OS State ---")
    print(f"Running Processes: {memory_manager.world_state.running_processes}")
    print(f"Window Titles: {memory_manager.world_state.window_titles}")
    
    # 2. Execute and monitor state updates
    print("\n--- Starting Execution ---")
    fsm.start(dag)
    
    # 3. Check final planner state
    print("\n--- Final Planner State ---")
    print(f"Completed Nodes: {memory_manager.world_state.completed_nodes}")
    print(f"Pending Nodes: {memory_manager.world_state.pending_nodes}")
    print(f"Current Node: {memory_manager.world_state.current_node}")
    
    assert "Node1" in memory_manager.world_state.completed_nodes
    assert "Node2" in memory_manager.world_state.completed_nodes
    print("ALL TESTS PASSED: WorldState is persistent and tracked.")

if __name__ == "__main__":
    run_test()
