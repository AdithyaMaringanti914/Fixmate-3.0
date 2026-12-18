import pytest
from vision_core.workflows.gmail_workflow import GmailWorkflow
from vision_core.execution.execution_engine import ExecutionFSM
from vision_core.memory.memory_manager import MemoryManager
from vision_core.verification.verification_engine import VerificationEngine
from vision_core.models.types import ExecutionStatus

@pytest.mark.integration
def test_gmail_workflow_execution():
    """
    Validates end-to-end deterministic 11-node DAG execution for Gmail workflow.
    """
    workflow = GmailWorkflow()
    dag = workflow.build_dag(
        browser="Firefox",
        recipient="test@fixmate.ai",
        subject="Automated Test",
        body="Test Body"
    )
    
    assert len(dag.nodes) == 11
    
    memory = MemoryManager()
    verifier = VerificationEngine(memory)
    fsm = ExecutionFSM(memory, verifier)
    
    success = fsm.start(dag)
    assert success is True
    
    # Verify all 11 nodes completed
    for i in range(1, 12):
        node_id = f"Node{i}"
        assert dag.nodes[node_id].status == ExecutionStatus.COMPLETED
        assert node_id in memory.world_state.completed_nodes
