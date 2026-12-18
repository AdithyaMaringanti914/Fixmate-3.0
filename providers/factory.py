import os
from typing import Optional
from providers.base_provider import BaseProvider

class ProviderFactory:
    """
    Instantiates the configured LLM provider singleton based on environment variables.
    """
    _instance: Optional[BaseProvider] = None

    @classmethod
    def create(cls) -> BaseProvider:
        if cls._instance:
            return cls._instance

        try:
            from pathlib import Path
            from dotenv import load_dotenv
            local_env = Path(__file__).resolve().parent.parent / ".env"
            if local_env.exists():
                load_dotenv(dotenv_path=local_env)
            else:
                load_dotenv()
        except Exception:
            pass

        provider_name = os.environ.get("LLM_PROVIDER", "gemini").lower().strip()
        if provider_name == "gemini":
            api_key = (
                os.environ.get("GEMINI_API_KEY")
                or os.environ.get("GOOGLE_API_KEY")
                or os.environ.get("LLM_API_KEY")
                or ""
            ).strip()
        else:
            api_key = (os.environ.get("LLM_API_KEY") or os.environ.get("GEMINI_API_KEY") or "").strip()
        base_url = os.environ.get("LLM_BASE_URL", "").strip()

        model = (os.environ.get("GEMINI_MODEL") or os.environ.get("LLM_MODEL") or "").strip() if provider_name == "gemini" else os.environ.get("LLM_MODEL", "").strip()

        if provider_name == "gemini":
            if not model or "claude" in model.lower() or "gpt" in model.lower():
                model = "gemini-2.5-flash"
            from providers.gemini_provider import GeminiProvider
            cls._instance = GeminiProvider(api_key=api_key, base_url=base_url, model=model)
        elif provider_name == "apimaster":
            if not base_url:
                base_url = "https://apimaster.ai/v1"
            if not model or model == "gpt-5.4-mini":
                model = "claude-haiku-4-5"
            from providers.apimaster_provider import APIMasterProvider
            cls._instance = APIMasterProvider(api_key=api_key, base_url=base_url, model=model)
        else:
            raise ValueError(f"Unknown LLM provider: {provider_name}")

        return cls._instance
