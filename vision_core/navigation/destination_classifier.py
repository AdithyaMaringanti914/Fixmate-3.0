"""
DestinationClassifier
=====================
Classifies any navigation target into a structured DestinationResult
BEFORE execution begins. This is the entry point of the target resolution pipeline.

Pipeline:
    User target string
        → DestinationClassifier.classify()
        → DestinationResult(type, canonical_target, uri, route)
        → Capability selection
        → Execution
"""
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from vision_core.navigation.windows_settings_resolver import (
    WindowsSettingsResolver, get_settings_resolver
)


class DestinationType(Enum):
    """
    All recognized destination categories.
    This enum is the contract between the classifier and the task planner.
    """
    APPLICATION          = "APPLICATION"
    WEBSITE              = "WEBSITE"
    WINDOWS_SETTINGS_PAGE = "WINDOWS_SETTINGS_PAGE"
    WINDOWS_CONTROL_PANEL = "WINDOWS_CONTROL_PANEL"
    WINDOWS_SHELL        = "WINDOWS_SHELL"
    FILE_SYSTEM          = "FILE_SYSTEM"
    BROWSER_TAB          = "BROWSER_TAB"
    GUI_ELEMENT          = "GUI_ELEMENT"
    SEARCH_QUERY         = "SEARCH_QUERY"
    UNKNOWN              = "UNKNOWN"
    UNSUPPORTED          = "UNKNOWN"


class RoutingOutcome(str, Enum):
    """Explicit typed outcomes for capability resolution and routing."""
    CAPABILITY_FOUND      = "CAPABILITY_FOUND"
    UNSUPPORTED_TARGET    = "UNSUPPORTED_TARGET"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    PERMISSION_DENIED     = "PERMISSION_DENIED"


class NavigationRoute(Enum):
    """Preferred execution method for reaching the destination."""
    WINDOWS_URI    = "WINDOWS_URI"       # ms-settings: or shell: URI
    WINDOWS_SHELL  = "WINDOWS_SHELL"     # explorer.exe shell path
    BROWSER        = "BROWSER"           # Browser-based navigation
    APP_LAUNCH     = "APP_LAUNCH"        # Win key / start menu launch
    NATIVE_UI      = "NATIVE_UI"         # PyAutoGUI / Accessibility click path
    VISION         = "VISION"            # Vision fallback (last resort)
    UNKNOWN        = "UNKNOWN"


@dataclass
class DestinationResult:
    """
    Structured result from DestinationClassifier.
    Carries everything the capability executor needs to act deterministically.
    """
    destination_type: DestinationType
    raw_target: str
    canonical_target: str                   # e.g. "display", "wifi"
    uri: Optional[str] = None               # e.g. "ms-settings:display"
    route: NavigationRoute = NavigationRoute.UNKNOWN
    confidence: float = 1.0
    reasoning: str = ""
    routing_outcome: RoutingOutcome = RoutingOutcome.CAPABILITY_FOUND


# ---------------------------------------------------------------------------
# Known application names (Open via Start Menu / pyautogui)
# ---------------------------------------------------------------------------
_KNOWN_APPS = {
    "notepad", "calculator", "calc", "paint", "wordpad",
    "cmd", "command prompt", "powershell", "task manager",
    "device manager", "registry editor", "regedit",
    "file explorer", "windows explorer", "explorer",
    "microsoft word", "word", "microsoft excel", "excel",
    "microsoft powerpoint", "powerpoint", "ppt",
    "microsoft outlook", "outlook",
    "microsoft teams", "teams",
    "visual studio", "vs code", "vscode",
    "chrome", "google chrome", "firefox", "mozilla firefox",
    "edge", "microsoft edge", "brave", "opera",
    "discord", "slack", "zoom",
    "spotify", "vlc", "media player", "control panel",
}

# Control Panel destinations
_CONTROL_PANEL_TERMS = {
    "control panel", "add remove programs", "programs and features",
    "administrative tools", "device manager", "disk management",
    "event viewer", "services", "group policy", "task scheduler",
    "credential manager", "network connections", "firewall",
    "windows defender firewall",
}

# Windows Shell / File System targets
_SHELL_TARGETS = {
    "desktop", "documents", "downloads", "pictures", "music", "videos",
    "this pc", "my computer", "recycle bin", "network", "libraries",
}


class DestinationClassifier:
    """
    Classifies a navigation target into a DestinationResult.

    Classification order (first match wins):
    1. Explicit URL (http/https/ftp)
    2. Known website alias (gmail, youtube, github, ...)
    3. Windows Settings page (ms-settings resolver)
    4. Windows Control Panel entry
    5. Windows Shell / File System
    6. Known application name
    7. Domain-like string → WEBSITE
    8. Unknown
    """

    # Known website aliases – kept in sync with URLResolver.DEFAULT_MAPPINGS
    _WEBSITE_ALIASES = {
        "gmail", "mail", "google mail", "youtube", "github",
        "chatgpt", "openai", "google", "wikipedia",
        "twitter", "x", "facebook", "instagram", "linkedin",
        "reddit", "stackoverflow", "amazon", "netflix",
        "microsoft", "apple", "bing", "yahoo",
    }

    def __init__(self):
        self._settings_resolver: WindowsSettingsResolver = get_settings_resolver()

    def classify(self, target: str, action_type: str = "NAVIGATE") -> DestinationResult:
        """
        Classify a target into a typed DestinationResult.

        Args:
            target: raw target string from the semantic action
            action_type: the action verb (NAVIGATE, OPEN, LAUNCH, etc.)

        Returns:
            DestinationResult with type, route, URI, and reasoning.
        """
        print(f"[DestinationClassifier] Classifying target='{target}' action='{action_type}'")

        if not target:
            return DestinationResult(
                destination_type=DestinationType.UNKNOWN,
                raw_target="",
                canonical_target="",
                route=NavigationRoute.UNKNOWN,
                reasoning="Empty target."
            )

        raw = target
        norm = target.lower().strip()

        # ── 1. Explicit URL ──────────────────────────────────────────────────
        if re.match(r'^(https?|ftp)://', norm):
            result = DestinationResult(
                destination_type=DestinationType.WEBSITE,
                raw_target=raw,
                canonical_target=raw,
                uri=raw,
                route=NavigationRoute.BROWSER,
                reasoning="Explicit URL detected."
            )
            self._log(result)
            return result

        # ── 2. Known website alias ───────────────────────────────────────────
        if norm in self._WEBSITE_ALIASES:
            from vision_core.browser.url_resolver import URLResolver
            uri = URLResolver().resolve(norm)
            result = DestinationResult(
                destination_type=DestinationType.WEBSITE,
                raw_target=raw,
                canonical_target=norm,
                uri=uri,
                route=NavigationRoute.BROWSER,
                reasoning=f"Known website alias '{norm}'."
            )
            self._log(result)
            return result

        # ── 3. Domain pattern (e.g. "example.com", "sub.domain.io") ─────────
        if re.match(r'^[a-zA-Z0-9-]+(\.[a-zA-Z]{2,})+(/.*)?$', norm):
            uri = f"https://{norm}" if not norm.startswith("http") else norm
            result = DestinationResult(
                destination_type=DestinationType.WEBSITE,
                raw_target=raw,
                canonical_target=norm,
                uri=uri,
                route=NavigationRoute.BROWSER,
                reasoning=f"Domain-like pattern detected: '{norm}'."
            )
            self._log(result)
            return result

        # ── 4. Windows Settings page ─────────────────────────────────────────
        if self._settings_resolver.is_settings_target(norm):
            uri = self._settings_resolver.resolve(norm)
            # Determine canonical key from alias map
            from vision_core.navigation.windows_settings_resolver import ALIAS_MAP, _normalize
            canonical = ALIAS_MAP.get(_normalize(norm), norm)
            route = NavigationRoute.WINDOWS_URI if uri else NavigationRoute.NATIVE_UI
            result = DestinationResult(
                destination_type=DestinationType.WINDOWS_SETTINGS_PAGE,
                raw_target=raw,
                canonical_target=canonical,
                uri=uri,
                route=route,
                reasoning=f"Windows Settings target resolved to '{canonical}' → '{uri}'."
            )
            self._log(result)
            return result

        # ── 5. Windows Control Panel ─────────────────────────────────────────
        if any(term in norm for term in _CONTROL_PANEL_TERMS):
            result = DestinationResult(
                destination_type=DestinationType.WINDOWS_CONTROL_PANEL,
                raw_target=raw,
                canonical_target=norm,
                route=NavigationRoute.APP_LAUNCH,
                reasoning=f"Control Panel destination detected: '{norm}'."
            )
            self._log(result)
            return result

        # ── 6. Windows Shell / File System ───────────────────────────────────
        if any(s in norm for s in _SHELL_TARGETS):
            result = DestinationResult(
                destination_type=DestinationType.WINDOWS_SHELL,
                raw_target=raw,
                canonical_target=norm,
                route=NavigationRoute.WINDOWS_SHELL,
                reasoning=f"Windows shell target: '{norm}'."
            )
            self._log(result)
            return result

        # ── 7. Known application ─────────────────────────────────────────────
        if norm in _KNOWN_APPS or any(app in norm for app in _KNOWN_APPS):
            result = DestinationResult(
                destination_type=DestinationType.APPLICATION,
                raw_target=raw,
                canonical_target=norm,
                route=NavigationRoute.APP_LAUNCH,
                reasoning=f"Known application: '{norm}'."
            )
            self._log(result)
            return result

        # ── 8. Unknown ───────────────────────────────────────────────────────
        outcome = RoutingOutcome.CLARIFICATION_REQUIRED if not norm else RoutingOutcome.UNSUPPORTED_TARGET
        result = DestinationResult(
            destination_type=DestinationType.UNKNOWN,
            raw_target=raw,
            canonical_target=norm,
            route=NavigationRoute.UNKNOWN,
            confidence=0.0,
            reasoning=f"No classification matched for '{raw}'. Target is unsupported or requires clarification.",
            routing_outcome=outcome
        )
        self._log(result)
        return result

    def _log(self, result: DestinationResult):
        print(
            f"[DestinationClassifier] Result: type={result.destination_type.value} "
            f"route={result.route.value} canonical='{result.canonical_target}' "
            f"uri='{result.uri}' | {result.reasoning}"
        )
