import pytest
from vision_core.capabilities.library import resolve_executable_names, CloseApplication
from vision_core.models.types import SemanticAction

@pytest.mark.unit
def test_resolve_executable_names():
    assert resolve_executable_names("Microsoft PowerPoint") == ["POWERPNT.EXE"]
    assert resolve_executable_names("PowerPoint") == ["POWERPNT.EXE"]
    assert resolve_executable_names("Task Manager") == ["Taskmgr.exe"]
    assert resolve_executable_names("Microsoft Word") == ["WINWORD.EXE"]
    assert resolve_executable_names("Excel") == ["EXCEL.EXE"]
    assert resolve_executable_names("custom_app.exe") == ["custom_app.exe"]

@pytest.mark.unit
def test_close_application_capability():
    cap = CloseApplication()
    action = SemanticAction(action_type="CLOSE", target="Microsoft PowerPoint")
    # Execute should return True cleanly without error when process is not running or killed
    res = cap.execute(action)
    assert res is True
