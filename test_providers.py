import unittest
from unittest.mock import patch, MagicMock
import json
import os

os.environ["LLM_PROVIDER"] = "apimaster"
os.environ["LLM_API_KEY"] = "sk-test"
os.environ["LLM_BASE_URL"] = "https://mock.api/v1"
os.environ["LLM_MODEL"] = "apimaster-test"

from providers.factory import ProviderFactory

class TestProviders(unittest.TestCase):
    
    @patch("providers.apimaster_provider.requests.post")
    def test_apimaster_chat_success(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "choices": [{"message": {"content": "Hello World"}}]
        }
        mock_post.return_value = mock_resp
        
        provider = ProviderFactory.create()
        result = provider.chat([{"role": "user", "content": "Hi"}])
        
        self.assertEqual(result, "Hello World")
        mock_post.assert_called_once()
        
    @patch("providers.apimaster_provider.requests.post")
    def test_apimaster_retry_handling(self, mock_post):
        # Fail first time with 429, then succeed
        fail_resp = MagicMock()
        fail_resp.status_code = 429
        fail_resp.text = "Too Many Requests, try again in 0.1s"
        
        success_resp = MagicMock()
        success_resp.status_code = 200
        success_resp.json.return_value = {
            "choices": [{"message": {"content": "Recovered"}}]
        }
        
        mock_post.side_effect = [fail_resp, success_resp]
        
        provider = ProviderFactory.create()
        # Override to avoid huge sleep in tests
        provider.base_backoff = 0.1 
        
        # Test will throw Exception from _make_request, which is caught by _execute_with_retries
        # Wait, the _make_request raises Exception if status_code != 200.
        # So we just need side_effect to raise Exception or return the mock_resp.
        # Actually in _make_request it raises:
        # raise Exception(f"API Error {response.status_code}: {response.text}")
        
        # We need mock_post.side_effect to return the mock_resp, and _make_request will raise Exception internally on the first call.
        mock_post.side_effect = [fail_resp, success_resp]
        
        result = provider.chat([{"role": "user", "content": "Hi"}])
        self.assertEqual(result, "Recovered")
        self.assertEqual(mock_post.call_count, 2)

if __name__ == "__main__":
    unittest.main()
