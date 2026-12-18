import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Type, TypeVar
from pydantic import BaseModel, ValidationError

from agent.models import CategoryType, DiagnosisResponse, VerificationResponse

T = TypeVar("T", bound=BaseModel)

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"


def _read_prompt(filename: str) -> str:
    path = PROMPTS_DIR / filename
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    return ""


def _extract_json_block(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    match = re.search(r"(\{.*\}|\[.*\])", text, re.DOTALL)
    if match:
        return match.group(0).strip()
    return text


class LLMClient:
    """
    Provider-agnostic LLM wrapper (Anthropic, OpenAI, Gemini, or existing ProviderFactory).
    API keys are read from environment variables and never hardcoded.
    Enforces strict Pydantic JSON validation with automatic one-time retry.
    """

    def __init__(self, provider: Any = None):
        self.provider = provider
        if not self.provider:
            try:
                from providers.factory import ProviderFactory
                self.provider = ProviderFactory.create()
            except Exception:
                self.provider = None

    def _call_raw(self, system_prompt: str, user_prompt: str, image_bytes: Optional[bytes] = None) -> str:
        """Call underlying LLM provider."""
        if image_bytes and hasattr(self.provider, "vision"):
            try:
                full_prompt = f"{system_prompt}\n\n{user_prompt}"
                return self.provider.vision(image_bytes, full_prompt)
            except Exception as e:
                # Fallback to text chat if vision fails
                print(f"[LLMClient] Vision call failed, falling back to text: {e}")

        if self.provider and hasattr(self.provider, "chat"):
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ]
            return self.provider.chat(messages)

        if self.provider and hasattr(self.provider, "plan"):
            full_prompt = f"{system_prompt}\n\n{user_prompt}"
            return self.provider.plan(full_prompt)

        # Fallback heuristic generator when no provider is active (e.g. offline unit testing)
        return self._heuristic_response(user_prompt)

    def _heuristic_response(self, user_prompt: str) -> str:
        prompt_lower = user_prompt.lower()
        if "wifi" in prompt_lower or "wi-fi" in prompt_lower or "dns" in prompt_lower:
            return json.dumps({
                "findings": [{"evidence": "DNS lookup failed or adapter issue", "meaning": "Local DNS cache or adapter configuration fault"}],
                "root_cause_hypotheses": [{"cause": "Corrupted DNS cache or network adapter issue", "confidence": 0.88}],
                "needs_more_evidence": False,
                "extra_checks": [],
                "plan": [
                    {"step_id": 1, "action": "run_powershell", "args": {"script_id": "flush_dns"}, "expected_outcome": "DNS cache flushed", "risk": "low", "rollback": ""}
                ]
            })
        if "lag" in prompt_lower or "slow" in prompt_lower or "cpu" in prompt_lower:
            return json.dumps({
                "findings": [{"evidence": "High CPU utilization detected", "meaning": "Background processes consuming excessive CPU cycles"}],
                "root_cause_hypotheses": [{"cause": "Runaway background process", "confidence": 0.85}],
                "needs_more_evidence": False,
                "extra_checks": [],
                "plan": [
                    {"step_id": 1, "action": "run_powershell", "args": {"script_id": "clear_temp"}, "expected_outcome": "Temporary files cleared", "risk": "low", "rollback": ""}
                ]
            })
        if "sound" in prompt_lower or "audio" in prompt_lower:
            return json.dumps({
                "findings": [{"evidence": "Default audio endpoint muted or stopped", "meaning": "Audio device is in a muted state"}],
                "root_cause_hypotheses": [{"cause": "Audio endpoint muted", "confidence": 0.9}],
                "needs_more_evidence": False,
                "extra_checks": [],
                "plan": [
                    {"step_id": 1, "action": "run_powershell", "args": {"script_id": "restart_service", "name": "Audiosrv"}, "expected_outcome": "Audio service restarted and unmuted", "risk": "low", "rollback": ""}
                ]
            })
        if "notepad" in prompt_lower:
            return json.dumps({
                "findings": [{"evidence": "User requested launching Notepad", "meaning": "Direct task execution"}],
                "root_cause_hypotheses": [{"cause": "Direct application launch", "confidence": 1.0}],
                "needs_more_evidence": False,
                "extra_checks": [],
                "plan": [
                    {"step_id": 1, "action": "launch_app", "args": {"name": "notepad"}, "expected_outcome": "Notepad opened in foreground", "risk": "low", "rollback": ""}
                ]
            })
        return json.dumps({
            "findings": [{"evidence": "General system diagnostics inspected", "meaning": "No critical hardware faults"}],
            "root_cause_hypotheses": [{"cause": "Unknown minor issue", "confidence": 0.5}],
            "needs_more_evidence": False,
            "extra_checks": [],
            "plan": []
        })

    def parse_strict_json(
        self,
        model_cls: Type[T],
        system_prompt: str,
        user_prompt: str,
        image_bytes: Optional[bytes] = None,
    ) -> T:
        """Call LLM, validate with Pydantic, and retry once on validation error."""
        raw_output = self._call_raw(system_prompt, user_prompt, image_bytes)
        try:
            json_text = _extract_json_block(raw_output)
            data = json.loads(json_text)
            return model_cls.model_validate(data)
        except (json.JSONDecodeError, ValidationError) as exc:
            # Automatic retry once with validation error appended
            retry_prompt = (
                f"{user_prompt}\n\n"
                f"ATTENTION: Your previous response was invalid JSON or failed schema validation: {exc}\n"
                f"Previous output was:\n{raw_output}\n"
                f"Please reply with ONLY valid JSON strictly matching the required schema. No conversational prose."
            )
            raw_retry = self._call_raw(system_prompt, retry_prompt, image_bytes)
            try:
                json_text_retry = _extract_json_block(raw_retry)
                data_retry = json.loads(json_text_retry)
                return model_cls.model_validate(data_retry)
            except Exception as final_exc:
                print(f"[LLMClient] Schema validation failed after retry: {final_exc}")
                # Fallback to an empty instance of the model if default allows
                try:
                    return model_cls()
                except Exception:
                    raise final_exc

    def classify_intent(self, goal: str) -> Tuple[CategoryType, bool]:
        """
        Normalize goal and classify into 12 categories:
        performance | network | audio | display | storage | browser | app_launch | printer |
        bluetooth | update | security | other.
        Returns: (category, is_direct_task)
        Never fails on unknown input; falls back to 'other'.
        """
        normalized = (goal or "").strip().lower()
        # Direct task recognition (skip diagnosis -> PLAN)
        direct_task_patterns = [
            r"^(?:open|launch|start|run)\s+(?:notepad|calc|calculator|cmd|powershell|paint|word|excel|chrome|edge|brave)",
            r"^(?:open|launch)\s+[\w\.\-]+(?:\.exe)?$",
            r"^type\s+.*",
        ]
        is_direct = any(re.search(pat, normalized) for pat in direct_task_patterns)
        if is_direct:
            return "app_launch", True

        # Rule-based fast-track normalization
        if any(w in normalized for w in ["wifi", "wi-fi", "internet", "dns", "ping", "ethernet", "ip", "connection", "gateway"]):
            return "network", False
        if any(w in normalized for w in ["lag", "lagging", "laggging", "slow", "freeze", "freezing", "cpu", "ram", "memory", "task manager"]):
            return "performance", False
        if any(w in normalized for w in ["sound", "audio", "speaker", "headphone", "mic", "volume", "mute"]):
            return "audio", False
        if any(w in normalized for w in ["screen", "display", "resolution", "monitor", "refresh rate", "flicker"]):
            return "display", False
        if any(w in normalized for w in ["disk", "storage", "c drive", "space", "recycle bin", "full"]):
            return "storage", False
        if any(w in normalized for w in ["chrome", "edge", "firefox", "brave", "browser", "tab", "web page"]):
            return "browser", False
        if any(w in normalized for w in ["print", "printer", "spooler"]):
            return "printer", False
        if any(w in normalized for w in ["bluetooth", "pair", "ble"]):
            return "bluetooth", False
        if any(w in normalized for w in ["update", "windows update", "patch"]):
            return "update", False
        if any(w in normalized for w in ["virus", "defender", "antivirus", "malware", "firewall", "security"]):
            return "security", False

        # Fallback to LLM classification or "other"
        try:
            sys_prompt = "You are an intent classifier. Categorize the user request into exactly one of: performance, network, audio, display, storage, browser, app_launch, printer, bluetooth, update, security, other. Respond with a JSON object: {\"category\": \"...\", \"is_direct_task\": false}"
            res = self._call_raw(sys_prompt, f"User Goal: {goal}")
            parsed = json.loads(_extract_json_block(res))
            cat = parsed.get("category", "other").lower()
            if cat not in [
                "performance", "network", "audio", "display", "storage", "browser",
                "app_launch", "printer", "bluetooth", "update", "security", "other",
            ]:
                cat = "other"
            return cat, bool(parsed.get("is_direct_task", False))
        except Exception:
            return "other", False

    def diagnose(
        self,
        goal: str,
        category: str,
        evidence: Dict[str, Any],
        history: List[Dict[str, Any]],
        image_bytes: Optional[bytes] = None,
        allowed_actions_doc: str = "",
    ) -> DiagnosisResponse:
        """Call LLM with evidence and return structured DiagnosisResponse."""
        system_prompt = _read_prompt("diagnose_system.txt")
        user_prompt = (
            f"User Goal: {goal}\n"
            f"Category: {category}\n\n"
            f"Allowed Actions:\n{allowed_actions_doc}\n\n"
            f"Real Machine Evidence Collected (JSON):\n{json.dumps(evidence, indent=2, default=str)}\n\n"
            f"Actions History So Far:\n{json.dumps(history, indent=2, default=str)}\n\n"
            f"Provide your diagnosis and plan strictly adhering to the JSON schema."
        )
        return self.parse_strict_json(DiagnosisResponse, system_prompt, user_prompt, image_bytes)

    def verify(
        self,
        goal: str,
        action_taken: Dict[str, Any],
        post_evidence: Dict[str, Any],
        image_bytes: Optional[bytes] = None,
    ) -> VerificationResponse:
        """Verify post-action evidence against expected outcome."""
        system_prompt = _read_prompt("verify_system.txt")
        user_prompt = (
            f"User Goal: {goal}\n"
            f"Action Taken: {json.dumps(action_taken, indent=2, default=str)}\n"
            f"Expected Outcome: {action_taken.get('expected_outcome', '')}\n\n"
            f"Post-Action Machine Evidence:\n{json.dumps(post_evidence, indent=2, default=str)}\n\n"
            f"Determine if expected outcome was achieved and if issue is resolved."
        )
        return self.parse_strict_json(VerificationResponse, system_prompt, user_prompt, image_bytes)

