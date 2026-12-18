import os
from vision_core.models.types import TaskNode, SemanticAction
from vision_core.verification.verification_engine import VerificationEngine
from vision_core.memory.memory_manager import MemoryManager

def run_tests():
    memory_manager = MemoryManager()
    engine = VerificationEngine(memory_manager)
    
    print("--- Test 1: Successful Visual Verification ---")
    node1 = TaskNode(
        id="n1",
        action=SemanticAction("CLICK", "Submit"),
        verification={"type": "VISUAL_AND_STATE"}
    )
    res1 = engine.verify(node1)
    # The simulated vision observer returns True for all DID_ACTION_SUCCEED checks
    assert res1.success is True
    print("Test 1 Passed")
    
    print("\n--- Test 2: Process Verification Failure ---")
    node2 = TaskNode(
        id="n2",
        action=SemanticAction("LAUNCH", "NonExistentApp"),
        verification={"type": "PROCESS_RUNNING", "target": "NonExistentApp.exe"}
    )
    res2 = engine.verify(node2)
    assert res2.success is False
    assert res2.error_code == "ERR_PROCESS_NOT_FOUND"
    print(f"Test 2 Passed: Structured failure returned - {res2.message}")

    print("\n--- Test 3: Process Verification Success ---")
    memory_manager.sync_os_state() # loads "browser.exe"
    node3 = TaskNode(
        id="n3",
        action=SemanticAction("LAUNCH", "Browser"),
        verification={"type": "PROCESS_RUNNING", "target": "browser.exe"}
    )
    res3 = engine.verify(node3)
    assert res3.success is True
    print("Test 3 Passed")

    print("\n--- Test 4: Window Title Verification Failure ---")
    node4 = TaskNode(
        id="n4",
        action=SemanticAction("SWITCH", "Dashboard"),
        verification={"type": "WINDOW_OPEN", "target": "Dashboard"}
    )
    res4 = engine.verify(node4)
    assert res4.success is False
    assert res4.error_code == "ERR_WINDOW_NOT_FOUND"
    print("Test 4 Passed")
    
    print("\n--- Test 5: Focused Control Verification Failure ---")
    node5 = TaskNode(
        id="n5",
        action=SemanticAction("TYPE", "InputBox"),
        verification={"type": "FOCUSED_CONTROL", "target": "InputBox"}
    )
    res5 = engine.verify(node5)
    assert res5.success is False
    assert res5.error_code == "ERR_FOCUS_MISMATCH"
    print("Test 5 Passed")
    
    print("\nALL TESTS PASSED: Verification Engine returns structured failures.")

if __name__ == "__main__":
    run_tests()
