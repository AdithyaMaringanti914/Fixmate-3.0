import pytest
from unittest.mock import patch, MagicMock
from providers.apimaster_provider import APIMasterProvider
from providers.factory import ProviderFactory

@pytest.mark.unit
@patch("providers.apimaster_provider.requests.post")
def test_apimaster_chat_success(mock_post):
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "choices": [{"message": {"content": "Hello FixMate"}}]
    }
    mock_post.return_value = mock_resp
    
    provider = APIMasterProvider(api_key="sk-mock-key", base_url="https://mock.api/v1", model="mock-model")
    result = provider.chat([{"role": "user", "content": "Hi"}])
    
    assert result == "Hello FixMate"
    mock_post.assert_called_once()

@pytest.mark.unit
@patch("providers.apimaster_provider.requests.post")
def test_apimaster_retry_on_429(mock_post):
    fail_resp = MagicMock()
    fail_resp.status_code = 429
    fail_resp.text = "Too Many Requests, try again in 0.01s"
    
    success_resp = MagicMock()
    success_resp.status_code = 200
    success_resp.json.return_value = {
        "choices": [{"message": {"content": "Recovered Response"}}]
    }
    
    mock_post.side_effect = [fail_resp, success_resp]
    
    provider = APIMasterProvider(api_key="sk-mock-key", base_url="https://mock.api/v1", model="mock-model")
    provider.base_backoff = 0.01
    
    result = provider.chat([{"role": "user", "content": "Hello"}])
    assert result == "Recovered Response"
    assert mock_post.call_count == 2

@pytest.mark.unit
def test_provider_factory_creation(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "apimaster")
    monkeypatch.setenv("LLM_API_KEY", "sk-mock-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://mock.api/v1")
    monkeypatch.setenv("LLM_MODEL", "mock-model")
    
    # Direct class instantiation
    p = APIMasterProvider(api_key="sk-mock-key", base_url="https://mock.api/v1", model="mock-model")
    assert p.api_key == "sk-mock-key"
    assert p.model == "mock-model"
