import pytest
import os

@pytest.mark.gui
def test_live_agent_hud_overlay():
    """
    Live GUI test verifying AgentHUD overlay initialization.
    Requires a connected display / window manager.
    """
    from agent_hud import AgentHUD
    hud = AgentHUD()
    assert hud._running is False
    hud.push("Test live line")
    assert len(hud._pending_lines) == 1

@pytest.mark.gui
def test_live_screenshot_capture():
    """
    Live GUI test verifying PIL / pyautogui desktop screen capture.
    """
    import pyautogui
    # Call real pyautogui without mock
    screenshot = pyautogui.screenshot()
    assert screenshot.width > 0
    assert screenshot.height > 0
