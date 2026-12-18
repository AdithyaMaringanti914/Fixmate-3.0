import pytest
from vision_core.memory.world_state import WorldState
from vision_core.memory.memory_manager import MemoryManager

@pytest.mark.unit
def test_world_state_defaults_are_empty():
    """
    CRITICAL FIX 4: Hardcoded WorldState values must be removed.
    """
    ws = WorldState()
    assert isinstance(ws.running_processes, set)
    assert len(ws.running_processes) == 0
    assert isinstance(ws.window_titles, set)
    assert len(ws.window_titles) == 0
    assert ws.focused_window == ""
    assert ws.focused_control == ""
    assert ws.wifi_status == "disconnected"
    assert ws.current_node is None
    assert ws.completed_nodes == []
    assert ws.pending_nodes == []

@pytest.mark.unit
def test_memory_manager_sync_os_state_not_hardcoded():
    """
    CRITICAL FIX 4: MemoryManager.sync_os_state must not inject fake hardcoded strings.
    """
    memory = MemoryManager()
    memory.sync_os_state()
    
    # We should not see fake hardcoded strings like "browser.exe" or "https://mail.google.com" injected statically
    assert "Settings" not in memory.world_state.window_titles
    assert memory.world_state.wifi_status != "connected"

@pytest.mark.unit
def test_memory_manager_planner_state_and_history():
    memory = MemoryManager()
    
    memory.update_planner_state("Node2", ["Node1"], ["Node3", "Node4"])
    assert memory.world_state.current_node == "Node2"
    assert memory.world_state.completed_nodes == ["Node1"]
    assert memory.world_state.pending_nodes == ["Node3", "Node4"]
    
    memory.log_action("Node1", "COMPLETED")
    memory.log_action("Node2", "FAILED", error="ERR_TEST")
    assert len(memory.action_history) == 2
    assert memory.action_history[0]["node_id"] == "Node1"
    assert memory.action_history[1]["error"] == "ERR_TEST"

@pytest.mark.unit
def test_world_state_fingerprint_and_diff():
    ws1 = WorldState(active_window="Desktop", running_processes={"explorer.exe"})
    fp1 = ws1.fingerprint()
    assert isinstance(fp1, str)
    assert len(fp1) == 64  # SHA-256

    # Same state yields identical fingerprint
    ws2 = WorldState(active_window="Desktop", running_processes={"explorer.exe"})
    assert ws1.fingerprint() == ws2.fingerprint()

    # Diff with identical state -> NO_CHANGE
    diff_same = ws1.diff(ws2)
    assert diff_same.change_type == "NO_CHANGE"
    assert len(diff_same.changed_keys) == 0

    # Mutated state yields different fingerprint and EXPECTED_CHANGE
    ws3 = WorldState(active_window="Settings", running_processes={"explorer.exe", "systemsettings.exe"})
    assert ws1.fingerprint() != ws3.fingerprint()

    diff_changed = ws1.diff(ws3)
    assert diff_changed.change_type == "EXPECTED_CHANGE"
    assert "active_window" in diff_changed.changed_keys
    assert "processes" in diff_changed.changed_keys
