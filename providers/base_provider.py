from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional
import time
import re

class BaseProvider(ABC):
    """
    Abstract Base Class for LLM Providers.
    All modules in the system must communicate through this interface.
    """
    
    def __init__(self, api_key: str, base_url: Optional[str] = None, model: str = ""):
        self.api_key = api_key
        self.base_url = base_url
        self.model = model
        self.max_retries = 2
        self.base_backoff = 1.0

    def _log_attempt(self, method: str, attempt: int, error: Optional[Exception] = None):
        """Structured logging as required by architecture."""
        log_data = {
            "Provider": self.__class__.__name__,
            "Model": self.model,
            "Method": method,
            "Attempt": attempt
        }
        if error:
            log_data["Error"] = str(error)
            print(f"[ProviderLog] WARNING: {log_data}")
        else:
            print(f"[ProviderLog] INFO: {log_data}")

    def _extract_retry_after(self, exception: Exception) -> Optional[float]:
        err_str = str(exception).lower()
        match = re.search(r"try again in (?:in )?([0-9.]+)s", err_str)
        if match:
            return float(match.group(1))
        return None

    def _is_transient_error(self, exception: Exception) -> bool:
        err_str = str(exception).lower()
        if any(x in err_str for x in ["model_not_found", "model not found", "invalid_api_key", "invalid api key"]):
            return False
        return any(x in err_str for x in ["429", "too many requests", "503", "service unavailable", "500", "502", "504", "timeout"])

    def _execute_with_retries(self, func, *args, **kwargs) -> str:
        """Wrapper to enforce retry policies across all capabilities."""
        attempt = 0
        while attempt <= self.max_retries:
            start_time = time.time()
            try:
                self._log_attempt(func.__name__, attempt + 1)
                result = func(*args, **kwargs)
                
                latency = time.time() - start_time
                print(f"[ProviderLog] SUCCESS: Latency={latency:.2f}s")
                return result
                
            except Exception as e:
                latency = time.time() - start_time
                self._log_attempt(func.__name__, attempt + 1, e)
                print(f"[ProviderLog] FAILED: Latency={latency:.2f}s")
                
                if self._is_transient_error(e) and attempt < self.max_retries:
                    retry_after = self._extract_retry_after(e)
                    sleep_time = retry_after if retry_after is not None else self.base_backoff * (2 ** attempt)
                    print(f"[ProviderLog] Backing off for {sleep_time}s")
                    time.sleep(sleep_time)
                    attempt += 1
                else:
                    raise

    # ---------------------------------------------------------
    # Public Interface
    # ---------------------------------------------------------
    
    def chat(self, messages: List[Dict[str, str]], **kwargs) -> str:
        return self._execute_with_retries(self._chat_impl, messages, **kwargs)
        
    def vision(self, image_bytes: bytes, prompt: str, mime_type: str = "image/png", **kwargs) -> str:
        return self._execute_with_retries(self._vision_impl, image_bytes, prompt, mime_type, **kwargs)
        
    def reason(self, prompt: str, **kwargs) -> str:
        return self._execute_with_retries(self._reason_impl, prompt, **kwargs)
        
    def plan(self, prompt: str, **kwargs) -> str:
        return self._execute_with_retries(self._plan_impl, prompt, **kwargs)
        
    def verify(self, prompt: str, **kwargs) -> str:
        return self._execute_with_retries(self._verify_impl, prompt, **kwargs)

    # ---------------------------------------------------------
    # Provider-specific implementations
    # ---------------------------------------------------------

    @abstractmethod
    def _chat_impl(self, messages: List[Dict[str, str]], **kwargs) -> str:
        pass
        
    @abstractmethod
    def _vision_impl(self, image_bytes: bytes, prompt: str, mime_type: str, **kwargs) -> str:
        pass
        
    @abstractmethod
    def _reason_impl(self, prompt: str, **kwargs) -> str:
        pass
        
    @abstractmethod
    def _plan_impl(self, prompt: str, **kwargs) -> str:
        pass
        
    @abstractmethod
    def _verify_impl(self, prompt: str, **kwargs) -> str:
        pass
