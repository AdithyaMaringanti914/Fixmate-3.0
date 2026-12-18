import sys
from unittest.mock import MagicMock

# Guarantee headless test portability even in environments without pyautogui installed
if "pyautogui" not in sys.modules:
    try:
        import pyautogui  # type: ignore
    except ImportError:
        mock_pag = MagicMock()
        mock_pag.size.return_value = (1920, 1080)
        sys.modules["pyautogui"] = mock_pag

import pytest
import time
from unittest.mock import patch
from io import BytesIO
from PIL import Image

_original_sleep = time.sleep

def _fast_sleep(seconds):
    # Scale down sleeps in test runs to keep tests fast
    _original_sleep(min(seconds, 0.001))

@pytest.fixture(autouse=True)
def mock_test_environment(monkeypatch):
    """
    Global test fixture applied to all unit and integration tests.
    Mocks:
    - pyautogui (press, write, hotkey, click, screenshot, typewrite)
    - time.sleep (fast sleep)
    - LLM ProviderFactory (mock provider)
    - requests.post (safety against live network)
    - BrowserPlugin state reset
    """
    # 1. Mock time.sleep
    monkeypatch.setattr(time, "sleep", _fast_sleep)
    
    # 2. Reset global browser plugin state
    try:
        from vision_core.capabilities.library import _browser_plugin_instance
        from vision_core.browser.browser_state import BrowserState
        _browser_plugin_instance.state = BrowserState("firefox")
    except Exception:
        pass

    # 3. Mock Provider
    mock_provider = MagicMock()
    mock_provider.plan.return_value = '{"goal_id": "test_goal", "description": "Test Goal", "actions": [{"action_type": "LAUNCH", "target": "Browser"}]}'
    mock_provider.chat.return_value = "Mocked chat response"
    mock_provider.vision.return_value = '{"x": 200, "y": 200, "success": true}'
    mock_provider.verify.return_value = '[{"command": "echo test", "description": "Test"}]'
    
    import providers.factory
    providers.factory.ProviderFactory._instance = mock_provider
    monkeypatch.setattr(providers.factory.ProviderFactory, "create", classmethod(lambda cls: mock_provider))
    
    # 4. Mock requests.post
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"choices": [{"message": {"content": "Mocked post response"}}]}
    mock_resp.text = '{"choices": [{"message": {"content": "Mocked post response"}}]}'
    
    # 5. Mock PyAutoGUI
    dummy_img = Image.new("RGBA", (1920, 1080), "white")
    with patch("pyautogui.press") as m_press, \
         patch("pyautogui.write") as m_write, \
         patch("pyautogui.hotkey") as m_hotkey, \
         patch("pyautogui.click") as m_click, \
         patch("pyautogui.typewrite") as m_typewrite, \
         patch("pyautogui.screenshot", return_value=dummy_img) as m_screenshot, \
         patch("requests.post", return_value=mock_resp) as m_requests_post:
        
        yield {
            "mock_provider": mock_provider,
            "pyautogui": {
                "press": m_press,
                "write": m_write,
                "hotkey": m_hotkey,
                "click": m_click,
                "typewrite": m_typewrite,
                "screenshot": m_screenshot
            },
            "requests_post": m_requests_post
        }

@pytest.fixture
def mock_llm_provider():
    """Returns a configurable mock BaseProvider instance."""
    provider = MagicMock()
    provider.plan.return_value = '{"goal_id": "test_goal", "description": "Test Goal", "actions": [{"action_type": "LAUNCH", "target": "Browser"}]}'
    provider.chat.return_value = "Mocked chat response"
    provider.vision.return_value = '{"x": 200, "y": 200, "success": true}'
    provider.verify.return_value = '[{"command": "echo test", "description": "Test"}]'
    return provider
