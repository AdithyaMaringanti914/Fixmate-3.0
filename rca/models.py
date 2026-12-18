"""Plan 1: Unified Event Format and RCA domain data models."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


VALID_SEVERITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_event_id() -> str:
    return f"EVT-{uuid.uuid4().hex[:8].upper()}"


def new_incident_id() -> str:
    return f"RCA-{uuid.uuid4().hex[:6].upper()}"


def new_correlation_id() -> str:
    return f"REQ-{uuid.uuid4().hex[:8].upper()}"


@dataclass
class UnifiedEvent:
    """Canonical event structure shared across all FIXMATE collectors.

    Raw event records are immutable once persisted to ``system_events``.
    """
    source: str
    component: str
    event_type: str
    severity: str
    message: str
    event_id: str = field(default_factory=new_event_id)
    timestamp: str = field(default_factory=utc_now_iso)
    process_id: Optional[int] = None
    correlation_id: Optional[str] = None
    evidence: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        sev = (self.severity or "MEDIUM").upper()
        self.severity = sev if sev in VALID_SEVERITIES else "MEDIUM"
        if not self.event_id:
            self.event_id = new_event_id()
        if not self.timestamp:
            self.timestamp = utc_now_iso()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "event_id": self.event_id,
            "timestamp": self.timestamp,
            "source": self.source,
            "component": self.component,
            "event_type": self.event_type,
            "severity": self.severity,
            "message": self.message,
            "process_id": self.process_id,
            "correlation_id": self.correlation_id,
            "evidence": self.evidence,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "UnifiedEvent":
        return cls(
            event_id=data.get("event_id") or new_event_id(),
            timestamp=data.get("timestamp") or utc_now_iso(),
            source=str(data.get("source") or "unknown"),
            component=str(data.get("component") or "unknown"),
            event_type=str(data.get("event_type") or "UNKNOWN_EVENT"),
            severity=str(data.get("severity") or "MEDIUM"),
            message=str(data.get("message") or ""),
            process_id=data.get("process_id"),
            correlation_id=data.get("correlation_id"),
            evidence=dict(data.get("evidence") or {}),
        )
