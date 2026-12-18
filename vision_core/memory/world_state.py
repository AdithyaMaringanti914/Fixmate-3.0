import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Set, List, Dict, Any, Optional, Tuple

from vision_core.browser.browser_state import BrowserState
from vision_core.models.types import StateDiff, ObservationStatus


@dataclass
class StateObservation:
    """
    Centralized observation contract for all environment entities.
    Tracks provenance, freshness, confidence, and observation status.
    """
    entity: str
    observed_value: Any
    evidence_source: str
    timestamp: float = field(default_factory=time.time)
    freshness_seconds: float = 0.0
    status: ObservationStatus = ObservationStatus.OBSERVED
    confidence: float = 1.0
    collection_error: Optional[str] = None

    def is_fresh(self, max_age_seconds: float = 10.0) -> bool:
        if self.status in (ObservationStatus.UNKNOWN, ObservationStatus.PREDICTED):
            return False
        age = time.time() - self.timestamp
        return 0 <= age <= max_age_seconds


@dataclass
class WorldState:
    """
    Canonical WorldState Representation.
    Represents the ground-truth environment state independently from the LLM.
    The machine/environment is the sole source of truth.
    """
    # ── Observation Ledger ────────────────────────────────────────────────
    observations: Dict[str, StateObservation] = field(default_factory=dict)

    # ── Active Desktop & Window State ─────────────────────────────────────
    active_window: str = ""
    foreground_application: str = ""
    focused_window: str = ""
    focused_control: str = ""
    keyboard_focus: str = ""
    mouse_position: Tuple[int, int] = (0, 0)
    window_titles: Set[str] = field(default_factory=set)
    windows: Set[str] = field(default_factory=set)
    monitors: List[Dict[str, Any]] = field(default_factory=list)
    application_handles: Dict[str, str] = field(default_factory=dict)
    applications: Dict[str, Any] = field(default_factory=dict)

    # ── Process & OS Execution State ──────────────────────────────────────
    running_processes: Set[str] = field(default_factory=set)
    processes: Set[str] = field(default_factory=set)
    services: Dict[str, str] = field(default_factory=dict)
    clipboard: str = ""
    downloads: List[str] = field(default_factory=list)
    filesystem: Dict[str, Any] = field(default_factory=dict)
    permissions: Dict[str, bool] = field(default_factory=dict)
    logged_in_state: str = "logged_in"

    # ── Network & Connectivity Ground Truth ───────────────────────────────
    wifi_status: str = "disconnected"
    network_adapters: Dict[str, Any] = field(default_factory=dict)
    ip_configuration: Dict[str, Any] = field(default_factory=dict)
    gateway: str = ""
    dns: List[str] = field(default_factory=list)
    internet_connectivity: bool = False

    # ── Browser State ─────────────────────────────────────────────────────
    browser: str = ""
    browser_state: BrowserState = field(default_factory=BrowserState)
    browser_tabs: List[str] = field(default_factory=list)
    browser_urls: Set[str] = field(default_factory=set)
    current_url: str = ""
    browser_session: Dict[str, Any] = field(default_factory=dict)

    # ── Health & Operational Telemetry ────────────────────────────────────
    system_health: Dict[str, Any] = field(default_factory=dict)
    provider_health: Dict[str, str] = field(default_factory=dict)
    pending_user_intervention: bool = False

    # ── Planner & FSM State ───────────────────────────────────────────────
    completed_nodes: List[str] = field(default_factory=list)
    pending_nodes: List[str] = field(default_factory=list)
    current_node: Optional[str] = None

    def __post_init__(self):
        # Keep aliases synchronized
        if self.running_processes and not self.processes:
            self.processes = set(self.running_processes)
        elif self.processes and not self.running_processes:
            self.running_processes = set(self.processes)

        if self.window_titles and not self.windows:
            self.windows = set(self.window_titles)
        elif self.windows and not self.window_titles:
            self.window_titles = set(self.windows)

        if not self.active_window and self.focused_window:
            self.active_window = self.focused_window
        elif not self.focused_window and self.active_window:
            self.focused_window = self.active_window

        if not self.current_url and hasattr(self.browser_state, "current_url") and self.browser_state.current_url:
            self.current_url = self.browser_state.current_url

    def record_observation(
        self,
        entity: str,
        value: Any,
        source: str,
        status: ObservationStatus = ObservationStatus.OBSERVED,
        confidence: float = 1.0,
        error: Optional[str] = None
    ) -> StateObservation:
        obs = StateObservation(
            entity=entity,
            observed_value=value,
            evidence_source=source,
            timestamp=time.time(),
            freshness_seconds=0.0,
            status=status,
            confidence=confidence,
            collection_error=error
        )
        self.observations[entity] = obs
        return obs

    def get_observation(self, entity: str) -> Optional[StateObservation]:
        obs = self.observations.get(entity)
        if obs:
            obs.freshness_seconds = max(0.0, time.time() - obs.timestamp)
        return obs

    def is_entity_fresh(self, entity: str, max_age_seconds: float = 10.0) -> bool:
        obs = self.get_observation(entity)
        if not obs:
            return False
        return obs.is_fresh(max_age_seconds=max_age_seconds)

    def fingerprint(self) -> str:
        """
        Computes a deterministic SHA-256 fingerprint of the core operational state.
        Used to detect zero-state-change loops and block repeating identical actions.
        """
        payload = {
            "active_window": self.active_window.lower().strip(),
            "foreground_app": self.foreground_application.lower().strip(),
            "focused_control": self.focused_control.lower().strip(),
            "processes": sorted(list(self.running_processes | self.processes))[:50],
            "window_titles": sorted(list(self.window_titles | self.windows))[:20],
            "current_url": (self.current_url or getattr(self.browser_state, "current_url", "")).lower().strip(),
            "wifi_status": self.wifi_status,
            "internet_connectivity": self.internet_connectivity,
            "gateway": self.gateway,
            "completed_nodes": sorted(list(self.completed_nodes)),
        }
        serialized = json.dumps(payload, sort_keys=True)
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    def diff(self, other: "WorldState") -> StateDiff:
        """
        Calculates the delta between this (previous) and other (subsequent) WorldState.
        Returns a StateDiff classifying change as NO_CHANGE, EXPECTED_CHANGE, etc.
        """
        changed_keys = []
        details = {}

        # 1. Active window diff
        if self.active_window != other.active_window:
            changed_keys.append("active_window")
            details["active_window"] = {"before": self.active_window, "after": other.active_window}

        # 2. Window titles diff
        added_windows = (other.window_titles | other.windows) - (self.window_titles | self.windows)
        removed_windows = (self.window_titles | self.windows) - (other.window_titles | other.windows)
        if added_windows or removed_windows:
            changed_keys.append("windows")
            details["windows"] = {"added": list(added_windows), "removed": list(removed_windows)}

        # 3. Running processes diff
        added_procs = (other.running_processes | other.processes) - (self.running_processes | self.processes)
        removed_procs = (self.running_processes | self.processes) - (other.running_processes | other.processes)
        if added_procs or removed_procs:
            changed_keys.append("processes")
            details["processes"] = {"added": list(added_procs), "removed": list(removed_procs)}

        # 4. URL diff
        url_before = (self.current_url or getattr(self.browser_state, "current_url", "")).lower().strip()
        url_after = (other.current_url or getattr(other.browser_state, "current_url", "")).lower().strip()
        if url_before != url_after:
            changed_keys.append("current_url")
            details["current_url"] = {"before": url_before, "after": url_after}

        # 5. Network / Internet diff
        if self.internet_connectivity != other.internet_connectivity:
            changed_keys.append("internet_connectivity")
            details["internet_connectivity"] = {"before": self.internet_connectivity, "after": other.internet_connectivity}

        if self.wifi_status != other.wifi_status:
            changed_keys.append("wifi_status")
            details["wifi_status"] = {"before": self.wifi_status, "after": other.wifi_status}

        # 6. Services diff
        if self.services != other.services:
            changed_keys.append("services")
            details["services"] = {"before": self.services, "after": other.services}

        if not changed_keys:
            return StateDiff(change_type="NO_CHANGE", changed_keys=[], details={})

        return StateDiff(
            change_type="EXPECTED_CHANGE" if len(changed_keys) > 0 else "NO_CHANGE",
            changed_keys=changed_keys,
            details=details
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "active_window": self.active_window,
            "foreground_application": self.foreground_application,
            "running_processes": list(self.running_processes | self.processes),
            "window_titles": list(self.window_titles | self.windows),
            "focused_control": self.focused_control,
            "current_url": self.current_url,
            "wifi_status": self.wifi_status,
            "internet_connectivity": self.internet_connectivity,
            "gateway": self.gateway,
            "dns": list(self.dns),
            "completed_nodes": list(self.completed_nodes),
            "fingerprint": self.fingerprint(),
        }
