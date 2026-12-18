import pytest
from unittest.mock import MagicMock
from vision_core.models.types import TaskNode, SemanticAction, VerificationResult
from vision_core.verification.verification_engine import VerificationEngine
from vision_core.memory.memory_manager import MemoryManager

@pytest.mark.unit
def test_process_running_verification():
    memory = MemoryManager()
    memory.world_state.running_processes.add("notepad.exe")
    engine = VerificationEngine(memory)
    
    # Positive case
    node_ok = TaskNode(
        id="n1",
        action=SemanticAction(action_type="LAUNCH", target="Notepad"),
        verification={"type": "PROCESS_RUNNING", "target": "notepad.exe"}
    )
    res_ok = engine.verify(node_ok)
    assert res_ok.success is True
    
    # Negative case
    node_fail = TaskNode(
        id="n2",
        action=SemanticAction(action_type="LAUNCH", target="GhostApp"),
        verification={"type": "PROCESS_RUNNING", "target": "GhostApp.exe"}
    )
    res_fail = engine.verify(node_fail)
    assert res_fail.success is False
    assert res_fail.error_code == "ERR_PROCESS_NOT_FOUND"

@pytest.mark.unit
def test_window_open_verification():
    memory = MemoryManager()
    memory.world_state.window_titles.add("Settings")
    engine = VerificationEngine(memory)
    
    node_ok = TaskNode(
        id="n1",
        action=SemanticAction(action_type="OPEN", target="Settings"),
        verification={"type": "WINDOW_OPEN", "target": "Settings"}
    )
    assert engine.verify(node_ok).success is True
    
    node_fail = TaskNode(
        id="n2",
        action=SemanticAction(action_type="OPEN", target="NonExistentWindow"),
        verification={"type": "WINDOW_OPEN", "target": "NonExistentWindow"}
    )
    res_fail = engine.verify(node_fail)
    assert res_fail.success is False
    assert res_fail.error_code == "ERR_WINDOW_NOT_FOUND"

@pytest.mark.unit
def test_url_verification_never_false_positive():
    """
    CRITICAL FIX 3: Verification failure must NEVER become success.
    URL mismatch must return failure even if browser is running.
    """
    memory = MemoryManager()
    memory.world_state.browser_state.browser_running = True
    memory.world_state.browser_state.current_url = "https://example.com"
    engine = VerificationEngine(memory)
    
    # Mismatched URL
    node_mismatch = TaskNode(
        id="n1",
        action=SemanticAction(action_type="NAVIGATE", target="https://mail.google.com"),
        capability="NavigateURL",
        verification={"type": "URL_MATCH", "target": "https://mail.google.com"}
    )
    res = engine.verify(node_mismatch)
    assert res.success is False
    assert res.error_code == "ERR_URL_NOT_MATCHED"

@pytest.mark.unit
def test_focused_control_verification():
    memory = MemoryManager()
    memory.world_state.focused_control = "SearchBar"
    engine = VerificationEngine(memory)
    
    node_ok = TaskNode(
        id="n1",
        action=SemanticAction(action_type="FOCUS", target="SearchBar"),
        verification={"type": "FOCUSED_CONTROL", "target": "SearchBar"}
    )
    assert engine.verify(node_ok).success is True
    
    node_fail = TaskNode(
        id="n2",
        action=SemanticAction(action_type="FOCUS", target="SubmitButton"),
        verification={"type": "FOCUSED_CONTROL", "target": "SubmitButton"}
    )
    res_fail = engine.verify(node_fail)
    assert res_fail.success is False
    assert res_fail.error_code == "ERR_FOCUS_MISMATCH"

@pytest.mark.unit
def test_vision_verification_failure_returns_false():
    """
    CRITICAL FIX 3: If vision observer fails or returns False, result must be False.
    """
    memory = MemoryManager()
    engine = VerificationEngine(memory)
    engine.vision_observer.did_action_succeed = MagicMock(return_value=False)
    
    node = TaskNode(
        id="n1",
        action=SemanticAction(action_type="CLICK", target="CustomButton"),
        capability="LocatePageControl",
        verification={"type": "MULTI_SIGNAL"}
    )
    res = engine.verify(node)
    assert res.success is False
    assert res.error_code == "ERR_VISUAL_VERIFICATION_FAILED"


@pytest.mark.unit
def test_multi_signal_open_application_verification():
    memory = MemoryManager()
    memory.world_state.running_processes.add("notepad.exe")
    engine = VerificationEngine(memory)

    node = TaskNode(
        id="n_open",
        action=SemanticAction(action_type="OPEN", target="Notepad"),
        capability="OpenApplication",
        verification={"type": "MULTI_SIGNAL"}
    )
    res = engine.verify(node)
    assert res.success is True
    assert res.provider == "ProcessVerifier"


@pytest.mark.unit
def test_multi_signal_complete_task_verification():
    memory = MemoryManager()
    engine = VerificationEngine(memory)

    node = TaskNode(
        id="n_complete",
        action=SemanticAction(action_type="COMPLETE", target="task"),
        capability="CompleteTask",
        verification={"type": "MULTI_SIGNAL"}
    )
    res = engine.verify(node)
    assert res.success is True
    assert res.provider == "TaskCompletionVerifier"


@pytest.mark.unit
def test_multi_signal_wait_and_verify_state():
    memory = MemoryManager()
    memory.world_state.window_titles.add("Notepad")
    engine = VerificationEngine(memory)

    node_wait = TaskNode(
        id="n_wait",
        action=SemanticAction(action_type="WAIT", target="Notepad"),
        capability="WaitForState",
        verification={"type": "MULTI_SIGNAL"}
    )
    assert engine.verify(node_wait).success is True

    node_verify = TaskNode(
        id="n_verify",
        action=SemanticAction(action_type="VERIFY", target="Notepad"),
        capability="VerifyState",
        verification={"type": "MULTI_SIGNAL"}
    )
    assert engine.verify(node_verify).success is True

