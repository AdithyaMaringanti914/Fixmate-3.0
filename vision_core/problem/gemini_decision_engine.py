"""
Gemini Problem Understanding & Decision-Based Movement Engine for FixMate / Netra.

Uses Gemini (via ProviderFactory) with live Windows OS telemetry and diagnostic probes to:
1. Understand natural-language PC problems (not just keyword rules).
2. Diagnose root cause, severity, confidence, and plain-English explanation.
3. Decide the optimal action mode: CLI_FIX, GUI_MOVEMENT, or HYBRID.
4. Synthesize a concrete, step-by-step desktop movement goal for the Netra Visual Agent
   when GUI navigation/troubleshooting is needed.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_PROBLEM_HINT_PATTERNS = re.compile(
    r"\b("
    r"not working|doesn'?t work|won'?t|can'?t|cannot|broken|issue|problem|error|fail(?:ed|ing|s)?|"
    r"crash(?:ed|ing|es)?|freez(?:e|ing|es)|slow|lag(?:ging|gy)?|bsod|blue screen|flicker(?:ing)?|"
    r"no sound|no audio|muted|disconnect(?:ed|ing)?|no internet|no wifi|no wi-fi|high cpu|"
    r"high memory|out of space|disk full|stuck|bug|glitch|fix my|troubleshoot|why is"
    r")\b",
    re.IGNORECASE,
)

_EXPLICIT_ACTION_START = re.compile(
    r"^\s*(open|click|type|press|go to|navigate to|launch|start|close|scroll|switch to)\b",
    re.IGNORECASE,
)

_SYSTEM_PROMPT = """You are FixMate AI's Senior Windows Diagnostic & Decision Engine.
You receive a user's computer problem description along with live Windows telemetry and OS probes.
Your job is to:
1. Understand the exact problem in plain English.
2. Identify the most likely root cause grounded in the telemetry/probes.
3. Decide the best remediation strategy:
   - "CLI_FIX": Best fixed via safe Windows CLI commands (e.g., ipconfig /flushdns, netsh, sfc, dism).
   - "GUI_MOVEMENT": Best fixed by visually navigating Windows Settings/Control Panel/apps via the Netra Visual Agent (e.g., Sound output device selection, Display refresh rate, Bluetooth pairing, Network Troubleshooter UI).
   - "HYBRID": Combine safe CLI diagnostics/fixes with a guided Netra desktop movement goal.
4. Always provide a concrete, actionable `movement_goal` and 2-5 concise `movement_steps` for the Netra Windows Visual Agent whenever GUI_MOVEMENT or HYBRID is chosen (and as a helpful visual alternative even for CLI_FIX).
5. Only suggest safe, standard Windows troubleshooting commands (NO shell chaining like &&, ||, ;, |, >, <, no destructive format/del/rm commands).

Return ONLY valid JSON (no markdown commentary outside the JSON object) matching this exact schema:
{
  "understood_problem": "Short clear summary of the user's issue",
  "root_cause": "Most likely technical root cause",
  "severity": "low | medium | high | critical",
  "confidence": 0.85,
  "explanation": "2-3 sentence plain-English explanation of what is happening and why",
  "decision_mode": "CLI_FIX | GUI_MOVEMENT | HYBRID",
  "decision_rationale": "1-2 sentence explanation of why this mode and movement/fix was chosen",
  "movement_goal": "Concrete Windows desktop instruction for Netra Visual Agent (e.g., 'Open Windows Sound Settings, verify the active output device is unmuted, and run the Audio Troubleshooter')",
  "movement_steps": ["Step 1", "Step 2", "Step 3"],
  "recommended_commands": [
    {
      "command": "ipconfig /flushdns",
      "description": "Flush DNS resolver cache",
      "plain_english": "Clears outdated DNS entries that can block websites"
    }
  ]
}"""


@dataclass
class ProblemDecision:
    user_input: str
    understood_problem: str
    root_cause: str
    severity: str = "medium"
    confidence: float = 0.75
    explanation: str = ""
    decision_mode: str = "HYBRID"  # CLI_FIX | GUI_MOVEMENT | HYBRID
    decision_rationale: str = ""
    movement_goal: str = ""
    movement_steps: List[str] = field(default_factory=list)
    recommended_commands: List[Dict[str, Any]] = field(default_factory=list)
    gemini_used: bool = False
    error: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def extract_json_payload(raw_text: str) -> Any:
    """Robustly extract JSON object or array from LLM text (handles markdown fences & prose)."""
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("Empty LLM response")

    # Strip ```json ... ``` fences if present
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Fallback: find first balanced {...} or [...] block
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start = text.find(open_ch)
        end = text.rfind(close_ch)
        if start != -1 and end != -1 and end > start:
            candidate = text[start : end + 1]
            try:
                return json.loads(candidate)
            except json.JSONDecodeError:
                continue

    raise ValueError(f"Could not parse JSON from LLM output: {text[:160]}")


def looks_like_problem(text: str) -> bool:
    """Return True if the text describes a symptom/problem rather than an explicit click/open goal."""
    cleaned = (text or "").strip()
    if not cleaned:
        return False
    if _PROBLEM_HINT_PATTERNS.search(cleaned):
        return True
    if _EXPLICIT_ACTION_START.match(cleaned):
        return False
    return False


def _summarize_system_info(system_info: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Build a compact, prompt-safe summary of live Windows telemetry."""
    if not isinstance(system_info, dict):
        return {}
    cpu = system_info.get("cpu") or {}
    ram = system_info.get("ram") or {}
    disk = system_info.get("disk") or {}
    wifi = system_info.get("wifi") or {}
    procs = system_info.get("processes") or []
    return {
        "cpu_percent": cpu.get("percent"),
        "ram_percent": ram.get("percent"),
        "ram_available_gb": ram.get("available_gb"),
        "disk_percent": disk.get("percent"),
        "disk_free_gb": disk.get("free_gb"),
        "wifi_ssid": wifi.get("ssid"),
        "active_network_interfaces": len(system_info.get("network") or []),
        "top_processes": [
            {"name": p.get("name"), "cpu": p.get("cpu_percent"), "mem": round(float(p.get("memory_percent") or 0), 1)}
            for p in procs[:5]
            if isinstance(p, dict)
        ],
    }


def _fallback_decision(user_input: str, reason: str = "") -> ProblemDecision:
    """Safe deterministic fallback when Gemini is unavailable."""
    low = (user_input or "").lower()
    if any(k in low for k in ("wifi", "wi-fi", "internet", "network", "dns", "ethernet")):
        return ProblemDecision(
            user_input=user_input,
            understood_problem=user_input,
            root_cause="Network connectivity or adapter configuration issue",
            severity="high",
            confidence=0.72,
            explanation="Detected a network/Wi-Fi issue. We can flush DNS and open Windows Network Settings to inspect the adapter and run the troubleshooter.",
            decision_mode="HYBRID",
            decision_rationale="Combines safe DNS reset with visual inspection of Windows Network & Internet settings.",
            movement_goal="Open Windows Network & Internet Settings, check Wi-Fi adapter status, and run the Network Troubleshooter",
            movement_steps=[
                "Open Windows Settings → Network & Internet",
                "Verify Wi-Fi is enabled and Airplane mode is off",
                "Run the built-in Windows Network Troubleshooter",
            ],
            recommended_commands=[
                {"command": "ipconfig /flushdns", "description": "Flush Windows DNS resolver cache", "plain_english": "Clears stale DNS records", "source": "gemini_fallback"},
            ],
            gemini_used=False,
            error=reason,
        )
    if any(k in low for k in ("sound", "audio", "speaker", "headphone", "mic", "volume", "muted")):
        return ProblemDecision(
            user_input=user_input,
            understood_problem=user_input,
            root_cause="Audio output device selection, mute state, or Windows Audio service issue",
            severity="medium",
            confidence=0.72,
            explanation="Audio problems are usually caused by the wrong output device, mute settings, or the Windows Audio service.",
            decision_mode="GUI_MOVEMENT",
            decision_rationale="Visual inspection of Windows Sound Settings is the fastest way to verify the output device and unmute.",
            movement_goal="Open Windows Sound Settings, verify the active output device is selected and unmuted, and test audio",
            movement_steps=[
                "Open Windows Settings → System → Sound",
                "Check the selected Output device and ensure Volume is not muted",
                "Run the Windows Audio Troubleshooter if needed",
            ],
            recommended_commands=[],
            gemini_used=False,
            error=reason,
        )
    if any(k in low for k in ("display", "screen", "flicker", "brightness", "resolution", "monitor")):
        return ProblemDecision(
            user_input=user_input,
            understood_problem=user_input,
            root_cause="Display resolution, refresh rate, or graphics driver configuration issue",
            severity="medium",
            confidence=0.70,
            explanation="Screen flickering or display glitches often stem from refresh rate or display adapter settings.",
            decision_mode="GUI_MOVEMENT",
            decision_rationale="Opening Display Settings lets Netra inspect resolution and refresh rate safely.",
            movement_goal="Open Windows Display Settings and inspect scale, resolution, and advanced display refresh rate",
            movement_steps=[
                "Open Windows Settings → System → Display",
                "Verify recommended resolution and refresh rate",
            ],
            recommended_commands=[],
            gemini_used=False,
            error=reason,
        )
    return ProblemDecision(
        user_input=user_input,
        understood_problem=user_input,
        root_cause="General Windows system configuration or application issue",
        severity="medium",
        confidence=0.65,
        explanation="We will open Windows Settings to inspect and troubleshoot the reported issue.",
        decision_mode="GUI_MOVEMENT",
        decision_rationale="Guided visual inspection in Windows Settings allows safe verification of the affected component.",
        movement_goal=f"Open Windows Settings and troubleshoot: {user_input}",
        movement_steps=[
            "Open Windows Settings",
            f"Navigate to the relevant settings page for: {user_input}",
            "Run the appropriate Windows Troubleshooter",
        ],
        recommended_commands=[],
        gemini_used=False,
        error=reason,
    )


class GeminiProblemDecisionEngine:
    """Uses Gemini API to understand problems and synthesize decision-based movement plans."""

    def __init__(self, provider: Any = None):
        self._provider = provider

    def _get_provider(self):
        if self._provider is not None:
            return self._provider
        from providers.factory import ProviderFactory
        return ProviderFactory.create()

    def analyze_and_decide(
        self,
        user_input: str,
        system_info: Optional[Dict[str, Any]] = None,
        evidence: Optional[List[Dict[str, Any]]] = None,
    ) -> ProblemDecision:
        cleaned = (user_input or "").strip()
        if not cleaned:
            return _fallback_decision("", reason="Empty user input")

        sys_summary = _summarize_system_info(system_info)
        ev_summary = (evidence or [])[:6]

        user_prompt = (
            f"USER PROBLEM:\n{cleaned}\n\n"
            f"LIVE WINDOWS TELEMETRY:\n{json.dumps(sys_summary, ensure_ascii=True)}\n\n"
            f"COLLECTED OS PROBES:\n{json.dumps(ev_summary, default=str, ensure_ascii=True)[:1500]}\n\n"
            "Analyze the problem, identify the root cause, decide between CLI_FIX, GUI_MOVEMENT, or HYBRID, "
            "and provide a concrete Netra desktop movement_goal and safe recommended_commands as JSON."
        )

        try:
            provider = self._get_provider()
            raw = provider.chat([
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ])
            parsed = extract_json_payload(raw)
            if not isinstance(parsed, dict):
                raise ValueError("Expected JSON object from Gemini decision engine")

            # Validate recommended commands against CommandPolicy (keep safe ones)
            from vision_core.security.command_policy import CommandPolicy
            policy = CommandPolicy()
            valid_cmds: List[Dict[str, Any]] = []
            for item in (parsed.get("recommended_commands") or []):
                if not isinstance(item, dict):
                    continue
                cmd = str(item.get("command") or "").strip()
                desc = str(item.get("description") or "").strip()
                if not cmd and not desc:
                    continue
                decision = policy.evaluate(cmd) if cmd else None
                if cmd and decision and not decision.approved:
                    # Skip commands blocked by CommandPolicy (e.g., shell injection)
                    logger.info("GeminiDecisionEngine filtered non-allowlisted command: %s", cmd)
                    continue
                valid_cmds.append({
                    "command": cmd,
                    "description": desc or (decision.description if decision else ""),
                    "plain_english": str(item.get("plain_english") or desc).strip(),
                    "source": "gemini",
                    "confidence": "high",
                })

            mode = str(parsed.get("decision_mode") or "HYBRID").strip().upper()
            if mode not in {"CLI_FIX", "GUI_MOVEMENT", "HYBRID"}:
                mode = "HYBRID"

            # If Gemini chose CLI_FIX but none of its commands passed CommandPolicy, pivot to GUI_MOVEMENT
            if mode == "CLI_FIX" and not valid_cmds:
                mode = "GUI_MOVEMENT"

            try:
                conf = float(parsed.get("confidence", 0.85))
                conf = max(0.0, min(1.0, conf))
            except (TypeError, ValueError):
                conf = 0.85

            sev = str(parsed.get("severity") or "medium").strip().lower()
            if sev not in {"low", "medium", "high", "critical"}:
                sev = "medium"

            movement_goal = str(parsed.get("movement_goal") or "").strip()
            if not movement_goal:
                movement_goal = f"Open Windows Settings and troubleshoot: {cleaned}"

            steps = [str(s).strip() for s in (parsed.get("movement_steps") or []) if str(s).strip()]

            return ProblemDecision(
                user_input=cleaned,
                understood_problem=str(parsed.get("understood_problem") or cleaned).strip(),
                root_cause=str(parsed.get("root_cause") or "Diagnosed via Gemini").strip(),
                severity=sev,
                confidence=conf,
                explanation=str(parsed.get("explanation") or "").strip(),
                decision_mode=mode,
                decision_rationale=str(parsed.get("decision_rationale") or "").strip(),
                movement_goal=movement_goal,
                movement_steps=steps,
                recommended_commands=valid_cmds,
                gemini_used=True,
            )
        except Exception as exc:
            logger.warning("GeminiProblemDecisionEngine fallback triggered: %s", exc)
            return _fallback_decision(cleaned, reason=str(exc))

    def resolve_visual_goal(
        self,
        raw_input: str,
        system_info: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        If `raw_input` is already a concrete desktop goal (e.g. 'Open Notepad'), return it directly.
        If it is a problem description (e.g. 'My audio is not working'), use Gemini to understand
        the problem and convert it into a concrete decision-based movement goal for Netra.
        """
        cleaned = (raw_input or "").strip()
        if not looks_like_problem(cleaned):
            return {
                "was_problem": False,
                "original_input": cleaned,
                "effective_goal": cleaned,
                "decision": None,
            }

        decision = self.analyze_and_decide(cleaned, system_info=system_info)
        return {
            "was_problem": True,
            "original_input": cleaned,
            "effective_goal": decision.movement_goal or cleaned,
            "decision": decision.to_dict(),
        }
