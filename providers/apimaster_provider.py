import requests
import json
import base64
from typing import List, Dict, Optional, Any
from providers.base_provider import BaseProvider

class APIMasterProvider(BaseProvider):
    """
    APIMaster integration.
    Assumes an OpenAI-compatible /v1/chat/completions endpoint.
    """
    def _make_request(self, messages: List[Dict[str, Any]], **kwargs) -> str:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        # Ensure base URL has no trailing slash, and appends the standard endpoint
        url = self.base_url.rstrip('/') + "/chat/completions"
        
        payload = {
            "model": self.model,
            "messages": messages,
        }
        # Safely extract known openai-like kwargs
        if "max_tokens" in kwargs: payload["max_tokens"] = kwargs["max_tokens"]
        if "temperature" in kwargs: payload["temperature"] = kwargs["temperature"]

        response = requests.post(url, headers=headers, json=payload, timeout=30)
        
        if response.status_code != 200:
            # Raise exception to trigger the BaseProvider retry logic
            raise Exception(f"API Error {response.status_code}: {response.text}")
            
        data = response.json()
        return data["choices"][0]["message"]["content"]

    def _chat_impl(self, messages: List[Dict[str, str]], **kwargs) -> str:
        return self._make_request(messages, **kwargs)
        
    def _vision_impl(self, image_bytes: bytes, prompt: str, mime_type: str, **kwargs) -> str:
        b64_image = base64.b64encode(image_bytes).decode("utf-8")
        messages = [{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64_image}"}}
            ]
        }]
        return self._make_request(messages, **kwargs)
        
    def _reason_impl(self, prompt: str, **kwargs) -> str:
        messages = [{"role": "user", "content": prompt}]
        return self._make_request(messages, **kwargs)
        
    def _plan_impl(self, prompt: str, **kwargs) -> str:
        messages = [{"role": "user", "content": prompt}]
        return self._make_request(messages, **kwargs)
        
    def _verify_impl(self, prompt: str, **kwargs) -> str:
        messages = [{"role": "user", "content": prompt}]
        return self._make_request(messages, **kwargs)
