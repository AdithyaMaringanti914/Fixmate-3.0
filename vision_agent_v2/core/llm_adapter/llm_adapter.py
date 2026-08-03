"""
Module 14: LLM Layer (Adapter)
Prevents malformed payloads and handles provider SDK logic.
"""
from typing import Any, Type, TypeVar
import pydantic
from google import genai
from pydantic import BaseModel

from ..exceptions import ConfigurationError, NetworkError
from ..logger import agent_logger

T = TypeVar('T', bound=BaseModel)

class LLMAdapter:
    def __init__(self, api_key: str, model_name: str = "gemini-2.5-flash"):
        try:
            self.client = genai.Client(api_key=api_key)
        except Exception as e:
            raise ConfigurationError(f"Failed to initialize GenAI client: {e}")
        self.model_name = model_name

    def generate_structured(self, prompt: str, schema: Type[T], images: list = None) -> T:
        """
        Calls the LLM and strictly parses the output into a Pydantic schema.
        Catches Pydantic ValidationErrors and throws a fatal ConfigurationError to prevent infinite loops.
        """
        contents = [prompt]
        if images:
            contents.extend(images)

        try:
            agent_logger.log_event("LLMAdapter", "Input", {"prompt_length": len(prompt), "images": len(images) if images else 0})
            
            # Using standard generate_content (assuming Google GenAI SDK with structured response config)
            # For this pseudo-implementation, we'll assume JSON output and manual parsing if schema enforcement isn't directly supported in this SDK version
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=contents,
                config={
                    "response_mime_type": "application/json",
                    # In a fully integrated setup, response_schema could be passed here
                }
            )
            text = (response.text or "").strip()
            if text.startswith("```"):
                lines = text.splitlines()
                if lines[0].startswith("```"): lines = lines[1:]
                if lines and lines[-1].startswith("```"): lines = lines[:-1]
                text = "\n".join(lines).strip()
            
            # Validate output strictly
            parsed_object = schema.model_validate_json(text)
            return parsed_object

        except pydantic.ValidationError as e:
            # Module 13 & 15: Never retry fatal validation errors infinitely
            agent_logger.error(f"LLM Validation Error: {e}")
            raise ConfigurationError(f"Fatal LLM schema validation error. Agent halted. Details: {e}")
        except Exception as e:
            # Network issues might be recoverable
            agent_logger.error(f"LLM Network/SDK Error: {e}")
            raise NetworkError(f"LLM request failed: {e}")
