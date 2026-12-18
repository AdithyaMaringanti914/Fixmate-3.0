import pytest
from unittest.mock import MagicMock

from vision_core.nlu.semantic_parser import SemanticParser
from vision_core.planner.task_graph_builder import TaskGraphBuilder
from vision_core.execution.execution_engine import ExecutionFSM
from vision_core.memory.memory_manager import MemoryManager
from vision_core.verification.verification_engine import VerificationEngine
from vision_core.models.types import ExecutionStatus

@pytest.mark.integration
def test_canonical_runtime_pipeline(mock_llm_provider):
    """
    Validates the canonical execution path:
    User Request → SemanticParser → TaskGraphBuilder → ExecutionFSM → CapabilityRegistry → Verification → WorldState
    """
    # 1. User Request & Mock NLU Response
    user_request = "Open Firefox and go to YouTube"
    mock_llm_provider.plan.return_value = '''
    {
        "goal_id": "open_yt",
        "description": "Open Firefox and go to YouTube",
        "actions": [
            {"action_type": "LAUNCH", "target": "Firefox"},
            {"action_type": "NAVIGATE", "target": "https://www.youtube.com"}
        ]
    }
    '''
    
    # 2. SemanticParser
    parser = SemanticParser(mock_llm_provider)
    goal = parser.parse(user_request)
    assert goal.goal_id == "open_yt"
    assert len(goal.actions) == 2
    
    # 3. TaskGraphBuilder
    builder = TaskGraphBuilder()
    dag = builder.build(goal)
    assert len(dag.nodes) == 2
    assert "Node1" in dag.nodes
    assert "Node2" in dag.nodes
    
    # 4. State & Verification
    memory = MemoryManager()
    verifier = VerificationEngine(memory)
    
    # 5. ExecutionFSM
    fsm = ExecutionFSM(memory, verifier)
    
    # Run canonical pipeline
    success = fsm.start(dag)
    assert success is True
    
    # 6. Verify final WorldState & Task Statuses
    assert dag.nodes["Node1"].status == ExecutionStatus.COMPLETED
    assert dag.nodes["Node2"].status == ExecutionStatus.COMPLETED
    assert "Node1" in memory.world_state.completed_nodes
    assert "Node2" in memory.world_state.completed_nodes
