import re
from enum import Enum
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any

from vision_core.navigation.destination_classifier import DestinationClassifier, DestinationType


class RequestType(Enum):
    TASK = "TASK"
    PROBLEM = "PROBLEM"
    QUESTION = "QUESTION"
    MIXED = "MIXED"
    AMBIGUOUS = "AMBIGUOUS"
    # Canonical Sprint 2 route category aliases
    PROBLEM_DIAGNOSIS = "PROBLEM_DIAGNOSIS"
    DIRECT_COMPUTER_TASK = "DIRECT_COMPUTER_TASK"
    WINDOWS_NAVIGATION = "WINDOWS_NAVIGATION"
    BROWSER_NAVIGATION = "BROWSER_NAVIGATION"
    INFORMATION_REQUEST = "INFORMATION_REQUEST"
    MIXED_REQUEST = "MIXED_REQUEST"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"


class RouteCategory(str, Enum):
    PROBLEM_DIAGNOSIS = "PROBLEM_DIAGNOSIS"
    DIRECT_COMPUTER_TASK = "DIRECT_COMPUTER_TASK"
    WINDOWS_NAVIGATION = "WINDOWS_NAVIGATION"
    BROWSER_NAVIGATION = "BROWSER_NAVIGATION"
    INFORMATION_REQUEST = "INFORMATION_REQUEST"
    MIXED_REQUEST = "MIXED_REQUEST"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"


@dataclass
class ClassificationResult:
    request_type: RequestType
    confidence: float = 1.0
    reasoning: str = ""
    is_problem: bool = False
    is_actionable: bool = True
    sub_requests: List[str] = field(default_factory=list)
    route_category: str = "CLARIFICATION_REQUIRED"
    resolved_target: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "request_type": self.request_type.value,
            "route_category": self.route_category,
            "resolved_target": self.resolved_target,
            "confidence": self.confidence,
            "reasoning": self.reasoning,
            "is_problem": self.is_problem,
            "is_actionable": self.is_actionable,
            "sub_requests": list(self.sub_requests),
        }


class RequestClassifier:
    """
    Hard Boundary Request Classification Layer.
    Guarantees that a USER PROBLEM is never directly treated as an imperative UI action.
    Every request is strictly classified into both legacy RequestType and canonical
    Sprint 2 RouteCategory:
    - PROBLEM_DIAGNOSIS
    - DIRECT_COMPUTER_TASK
    - WINDOWS_NAVIGATION
    - BROWSER_NAVIGATION
    - INFORMATION_REQUEST
    - MIXED_REQUEST
    - CLARIFICATION_REQUIRED
    Never silently routes unknown or vague requests to SLOW_PC or OpenApplication.
    """

    _QUESTION_STARTERS = (
        "what", "why", "how", "where", "when", "who", "which",
        "is it", "can you tell me", "do i have", "explain", "define"
    )

    _PROBLEM_MARKERS = [
        r"\b(?:isn't|is not|not|cannot|can't|won't|doesn't|does not)\s+(?:working|connecting|loading|responding|starting|opening|booting|playing|printing|charging)\b",
        r"\b(?:no|lost|missing)\s+(?:internet|wifi|wi-fi|audio|sound|connection|network|display|signal)\b",
        r"\b(?:crashed|crashing|freezing|frozen|lagging|flickering|hanging|stuck|slow|overheating)\b",
        r"\b(?:blue screen|bsod|black screen|error code|malware|virus|high cpu|memory leak)\b",
        r"\bwhy is\s+.*(?:slow|lagging|failing|broken|crashing|freezing|not working)\b",
        r"\bfind out why\b",
        r"\bfigure out why\b",
        r"\bout of space\b",
        r"\bdisk full\b",
    ]

    # Specific subsystem/symptom keywords required when user says "fix my ..."
    _SPECIFIC_PROBLEM_SUBJECTS = {
        "wifi", "wi-fi", "internet", "network", "ethernet", "dns", "connection",
        "audio", "sound", "speaker", "speakers", "microphone", "mic", "headphones",
        "screen", "display", "monitor", "resolution", "brightness", "flickering",
        "slow", "lag", "freezing", "cpu", "ram", "memory", "disk", "storage",
        "printer", "bluetooth", "usb", "keyboard", "mouse", "webcam", "camera",
        "browser", "chrome", "firefox", "edge", "update", "bsod", "boot"
    }

    # Vague generic nouns that require clarification when paired only with "fix/repair/troubleshoot"
    _VAGUE_REPAIR_TARGETS = {
        "fix my computer", "fix my pc", "fix my laptop", "fix my system",
        "fix my machine", "fix computer", "fix pc", "fix it", "repair my computer",
        "repair my pc", "troubleshoot my computer", "troubleshoot my pc",
        "something is wrong", "my computer has a problem", "help with my computer"
    }

    _TASK_VERBS = [
        "open", "launch", "start", "close", "kill", "navigate", "go to",
        "compose", "send", "click", "type", "press", "search", "delete",
        "remove", "clean", "clear", "copy", "paste", "rename", "move",
        "download", "upload", "check whether", "check if", "verify"
    ]

    _MIXED_CONJUNCTIONS = [
        r"\band email\b", r"\band send\b", r"\bif you cannot\b", r"\bif not\b",
        r"\band then notify\b", r"\band message\b"
    ]

    def __init__(self, provider: Optional[Any] = None):
        self.provider = provider
        self._dest_classifier = DestinationClassifier()

    def _extract_primary_target(self, raw: str) -> str:
        clean = raw.strip().rstrip(".!?")
        # If compound "Open X and ...", extract X first
        m = re.match(
            r"^(?:open|launch|start|navigate\s+to|go\s+to)\s+(.+?)(?:\s+and\s+(?:type|click|go\s+to|navigate|press|search|send)\b.*)?$",
            clean,
            re.IGNORECASE,
        )
        if m:
            return m.group(1).strip()
        return clean

    def classify(self, text: str) -> ClassificationResult:
        raw = (text or "").strip()
        if not raw:
            return ClassificationResult(
                request_type=RequestType.AMBIGUOUS,
                route_category=RouteCategory.CLARIFICATION_REQUIRED.value,
                confidence=1.0,
                reasoning="Empty input string — clarification required.",
                is_problem=False,
                is_actionable=False,
            )

        lower = raw.lower().strip()
        lower_no_punct = re.sub(r"[.!?]+$", "", lower).strip()

        # 0. Explicit check for vague repair requests like "Fix my computer."
        if lower_no_punct in self._VAGUE_REPAIR_TARGETS:
            return ClassificationResult(
                request_type=RequestType.AMBIGUOUS,
                route_category=RouteCategory.CLARIFICATION_REQUIRED.value,
                confidence=0.95,
                reasoning="Request is too broad ('Fix my computer') without specifying a symptom, error, or subsystem.",
                is_problem=False,
                is_actionable=False,
            )

        # 1. Check for MIXED requests (Problem resolution + conditional Task)
        has_problem_symptom = any(re.search(pat, lower) for pat in self._PROBLEM_MARKERS) or (
            ("fix my" in lower or "repair my" in lower)
            and any(subj in lower for subj in self._SPECIFIC_PROBLEM_SUBJECTS)
        )
        has_mixed_conjunction = any(re.search(pat, lower) for pat in self._MIXED_CONJUNCTIONS)

        if has_problem_symptom and has_mixed_conjunction:
            parts = re.split(r"\s+(?:and|then)\s+", raw, maxsplit=1, flags=re.IGNORECASE)
            return ClassificationResult(
                request_type=RequestType.MIXED,
                route_category=RouteCategory.MIXED_REQUEST.value,
                confidence=0.95,
                reasoning="Request combines problem diagnosis/remediation with a follow-up workflow task.",
                is_problem=True,
                is_actionable=True,
                sub_requests=parts if len(parts) > 1 else [raw],
            )

        # 2. Check for QUESTION / INFORMATION_REQUEST
        # E.g. "What is RAM?", "What is my IP address?", "How much RAM do I have?"
        # Distinguish "Why is my computer slow?" -> diagnostic PROBLEM.
        if not any(re.search(pat, lower) for pat in self._PROBLEM_MARKERS):
            if lower.endswith("?") and any(lower.startswith(q) for q in ("what", "how much", "how many", "where", "which", "who", "when", "explain", "define")):
                return ClassificationResult(
                    request_type=RequestType.QUESTION,
                    route_category=RouteCategory.INFORMATION_REQUEST.value,
                    confidence=0.95,
                    reasoning="Informational query seeking knowledge or read-only explanation without computer actions.",
                    is_problem=False,
                    is_actionable=False,
                )
            if any(lower.startswith(q) for q in ("what is ", "what are ", "how much ", "tell me about ", "explain ", "define ")):
                return ClassificationResult(
                    request_type=RequestType.QUESTION,
                    route_category=RouteCategory.INFORMATION_REQUEST.value,
                    confidence=0.92,
                    reasoning="Informational inquiry without executing computer actions.",
                    is_problem=False,
                    is_actionable=False,
                )

        # 3. Check for PROBLEM_DIAGNOSIS
        if any(re.search(pat, lower) for pat in self._PROBLEM_MARKERS):
            return ClassificationResult(
                request_type=RequestType.PROBLEM,
                route_category=RouteCategory.PROBLEM_DIAGNOSIS.value,
                confidence=0.98,
                reasoning="Request reports a system malfunction, performance degradation, or failure symptom requiring diagnosis.",
                is_problem=True,
                is_actionable=True,
            )

        if lower.startswith("fix my ") or lower.startswith("repair my ") or "troubleshoot" in lower or "diagnose" in lower:
            if any(subj in lower for subj in self._SPECIFIC_PROBLEM_SUBJECTS):
                return ClassificationResult(
                    request_type=RequestType.PROBLEM,
                    route_category=RouteCategory.PROBLEM_DIAGNOSIS.value,
                    confidence=0.95,
                    reasoning="Explicit troubleshooting/repair intent on a specific subsystem requires diagnostic investigation.",
                    is_problem=True,
                    is_actionable=True,
                )
            else:
                return ClassificationResult(
                    request_type=RequestType.AMBIGUOUS,
                    route_category=RouteCategory.CLARIFICATION_REQUIRED.value,
                    confidence=0.90,
                    reasoning="Troubleshooting request lacks a specific symptom or target subsystem. Clarification required.",
                    is_problem=False,
                    is_actionable=False,
                )

        # 4. Check for TASK (DIRECT_COMPUTER_TASK, WINDOWS_NAVIGATION, BROWSER_NAVIGATION)
        if any(lower.startswith(v) for v in self._TASK_VERBS) or any(f" {v} " in f" {lower} " for v in ("open", "launch", "navigate to", "go to", "delete", "send", "type")):
            primary_target = self._extract_primary_target(raw)
            dest = self._dest_classifier.classify(primary_target, "OPEN")

            # Determine specific sub-pipeline
            if dest.destination_type == DestinationType.WINDOWS_SETTINGS_PAGE or "control panel" in primary_target.lower():
                return ClassificationResult(
                    request_type=RequestType.TASK,
                    route_category=RouteCategory.WINDOWS_NAVIGATION.value,
                    resolved_target=dest.uri or dest.canonical_target or primary_target,
                    confidence=0.96,
                    reasoning=f"Windows Settings / Control Panel navigation task for '{primary_target}'.",
                    is_problem=False,
                    is_actionable=True,
                )

            if dest.destination_type == DestinationType.WEBSITE:
                return ClassificationResult(
                    request_type=RequestType.TASK,
                    route_category=RouteCategory.BROWSER_NAVIGATION.value,
                    resolved_target=dest.uri or primary_target,
                    confidence=0.96,
                    reasoning=f"Browser navigation task to website '{primary_target}'.",
                    is_problem=False,
                    is_actionable=True,
                )

            # Check if multi-step task with "and"
            sub_reqs = [raw]
            if re.search(r"\band\s+(?:type|click|navigate|go\s+to|press)\b", lower):
                sub_reqs = [s.strip() for s in re.split(r"\band\b", raw, flags=re.IGNORECASE) if s.strip()]

            # If it's a simple "open <unknown_target>" and destination classifier says UNSUPPORTED
            if lower_no_punct.startswith(("open ", "launch ", "start ")) and len(sub_reqs) == 1:
                if dest.destination_type == DestinationType.UNSUPPORTED and not any(
                    k in primary_target.lower() for k in ("wifi", "folder", "file", "tab", "email", "compose")
                ):
                    return ClassificationResult(
                        request_type=RequestType.AMBIGUOUS,
                        route_category=RouteCategory.CLARIFICATION_REQUIRED.value,
                        resolved_target=primary_target,
                        confidence=0.85,
                        reasoning=f"Target '{primary_target}' is not a recognized application, setting, or website.",
                        is_problem=False,
                        is_actionable=False,
                    )

            return ClassificationResult(
                request_type=RequestType.TASK,
                route_category=RouteCategory.DIRECT_COMPUTER_TASK.value,
                resolved_target=primary_target,
                confidence=0.95,
                reasoning="Imperative task instruction specifying concrete operational actions.",
                is_problem=False,
                is_actionable=True,
                sub_requests=sub_reqs,
            )

        # 5. Single-word known app shortcuts
        tokens = lower_no_punct.split()
        if len(tokens) == 1 and tokens[0] in ("notepad", "calc", "calculator", "firefox", "chrome", "edge", "settings"):
            route_cat = (
                RouteCategory.WINDOWS_NAVIGATION.value
                if tokens[0] == "settings"
                else RouteCategory.DIRECT_COMPUTER_TASK.value
            )
            return ClassificationResult(
                request_type=RequestType.TASK,
                route_category=route_cat,
                resolved_target=tokens[0],
                confidence=0.85,
                reasoning=f"Recognized application/setting shortcut '{tokens[0]}'.",
                is_problem=False,
                is_actionable=True,
            )

        # 6. Do NOT silently route unknown requests to SLOW_PC or OpenApplication!
        # Require clarification for any unrecognized or ambiguous input.
        return ClassificationResult(
            request_type=RequestType.AMBIGUOUS,
            route_category=RouteCategory.CLARIFICATION_REQUIRED.value,
            confidence=0.80,
            reasoning="Request is ambiguous or lacks a clear symptom, question, or supported action target. Clarification required.",
            is_problem=False,
            is_actionable=False,
        )
