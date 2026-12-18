import pytest
from vision_core.models.types import DAG, TaskNode, SemanticAction, ExecutionStatus
from vision_core.execution.execution_engine import ExecutionFSM
from vision_core.execution.fsm_types import ExecutionState
from vision_core.memory.memory_manager import MemoryManager
from vision_core.verification.verification_engine import VerificationEngine
from vision_core.control.execution_manager import ExecutionManager

@pytest.mark.integration
def test_fsm_pause_and_resume():
    manager = ExecutionManager.get_instance()
    memory = MemoryManager()
    verifier = VerificationEngine(memory)
    fsm = ExecutionFSM(memory, verifier)
    
    dag = DAG()
    dag.add_node(TaskNode(id="Node1", action=SemanticAction("LAUNCH", "Firefox"), capability="OpenBrowser"))
    
    wf = manager.create_workflow("Test Pause", dag=dag)
    assert manager.get_active_workflow() is not None
    
    manager.pause()
    assert fsm.state == ExecutionState.PAUSED
    assert wf.status == "PAUSED"
    
    manager.resume()
    assert fsm.state == ExecutionState.NEXT_NODE
    assert wf.status == "RUNNING"
    
    manager.stop()
    assert fsm.state == ExecutionState.FINISHED

@pytest.mark.integration
def test_fsm_skip_node():
    manager = ExecutionManager.get_instance()
    memory = MemoryManager()
    verifier = VerificationEngine(memory)
    fsm = ExecutionFSM(memory, verifier)
    
    node = TaskNode(id="Node1", action=SemanticAction("LAUNCH", "Firefox"), capability="OpenBrowser", status=ExecutionStatus.RUNNING)
    fsm.current_node = node
    
    skipped = fsm.skip_current_node()
    assert skipped is True
    assert node.status == ExecutionStatus.SKIPPED
