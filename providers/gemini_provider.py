import base64
from typing import List, Dict, Optional, Any
import requests
from providers.base_provider import BaseProvider

class GeminiProvider(BaseProvider):
    """
    Gemini integration supporting google-genai, google-generativeai, and REST fallback.
    """
    def __init__(self, api_key: str, base_url: Optional[str] = None, model: str = ""):
        if not model or "claude" in model.lower() or "gpt" in model.lower():
            model = "gemini-2.5-flash"
        super().__init__(api_key, base_url, model)
        self.client = None
        self._sdk = "rest"

        try:
            from google import genai
            self.client = genai.Client(api_key=self.api_key)
            self._sdk = "google-genai"
        except ImportError:
            try:
                import google.generativeai as legacy_genai
                legacy_genai.configure(api_key=self.api_key)
                self.client = legacy_genai
                self._sdk = "google-generativeai"
            except ImportError:
                self.client = None
                self._sdk = "rest"

    def _split_messages(self, messages: List[Dict[str, str]]):
        system_instruction = None
        turns = []
        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            if role == "system":
                system_instruction = content if system_instruction is None else f"{system_instruction}\n\n{content}"
            else:
                gemini_role = "user" if role == "user" else "model"
                turns.append((gemini_role, content))
        if not turns:
            turns = [("user", "Hello")]
        return system_instruction, turns

    def _rest_generate(self, contents: List[Dict[str, Any]], system_instruction: Optional[str] = None) -> str:
        base = (self.base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
        url = f"{base}/models/{self.model}:generateContent"
        payload: Dict[str, Any] = {"contents": contents}
        if system_instruction:
            payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}
        resp = requests.post(
            url,
            params={"key": self.api_key},
            json=payload,
            timeout=30,
        )
        if resp.status_code != 200:
            raise Exception(f"Gemini API Error {resp.status_code}: {resp.text}")
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            return ""
        parts = candidates[0].get("content", {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts if isinstance(p, dict))

    def _chat_impl(self, messages: List[Dict[str, str]], **kwargs) -> str:
        system_instruction, turns = self._split_messages(messages)

        if self._sdk == "google-genai" and self.client is not None:
            from google.genai import types
            gemini_contents = [
                types.Content(role=r, parts=[types.Part.from_text(text=t)])
                for r, t in turns
            ]
            config = types.GenerateContentConfig(
                system_instruction=system_instruction
            ) if system_instruction else None
            response = self.client.models.generate_content(
                model=self.model,
                contents=gemini_contents,
                config=config,
            )
            return response.text or ""

        if self._sdk == "google-generativeai" and self.client is not None:
            model_obj = self.client.GenerativeModel(
                model_name=self.model,
                system_instruction=system_instruction,
            )
            gemini_contents = [{"role": r, "parts": [t]} for r, t in turns]
            response = model_obj.generate_content(gemini_contents)
            return getattr(response, "text", "") or ""

        rest_contents = [{"role": r, "parts": [{"text": t}]} for r, t in turns]
        return self._rest_generate(rest_contents, system_instruction=system_instruction)

    def _vision_impl(self, image_bytes: bytes, prompt: str, mime_type: str = "image/png", **kwargs) -> str:
        if self._sdk == "google-genai" and self.client is not None:
            from google.genai import types
            image_part = types.Part.from_bytes(data=image_bytes, mime_type=mime_type)
            response = self.client.models.generate_content(
                model=self.model,
                contents=[prompt, image_part],
            )
            return response.text or ""

        if self._sdk == "google-generativeai" and self.client is not None:
            model_obj = self.client.GenerativeModel(model_name=self.model)
            response = model_obj.generate_content([
                prompt,
                {"mime_type": mime_type, "data": image_bytes},
            ])
            return getattr(response, "text", "") or ""

        b64_img = base64.b64encode(image_bytes).decode("utf-8")
        rest_contents = [{
            "role": "user",
            "parts": [
                {"text": prompt},
                {"inlineData": {"mimeType": mime_type, "data": b64_img}},
            ],
        }]
        return self._rest_generate(rest_contents)

    def _reason_impl(self, prompt: str, **kwargs) -> str:
        return self._chat_impl([{"role": "user", "content": prompt}], **kwargs)

    def _plan_impl(self, prompt: str, **kwargs) -> str:
        return self._chat_impl([{"role": "user", "content": prompt}], **kwargs)

    def _verify_impl(self, prompt: str, **kwargs) -> str:
        return self._chat_impl([{"role": "user", "content": prompt}], **kwargs)
