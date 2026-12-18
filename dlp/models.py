"""Typed data models for the FIXMATE Data Loss Prevention (DLP) subsystem."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


SENSITIVITY_LEVELS = ("PUBLIC", "INTERNAL", "CONFIDENTIAL", "RESTRICTED")
SENSITIVITY_RANK = {lvl: idx for idx, lvl in enumerate(SENSITIVITY_LEVELS)}

POLICY_OUTCOMES = ("ALLOW", "ALERT", "REQUIRE_ADMIN_APPROVAL", "BLOCK")

ALERT_SEVERITIES = ("INFORMATIONAL", "LOW", "MEDIUM", "HIGH", "CRITICAL")

SUPPORTED_CHANNELS = (
    "browser_upload",
    "http_transfer",
    "email_attachment",
    "cloud_sync",
    "file_share",
    "removable_media",
    "clipboard",
    "app_network",
)

OBSERVATION_BASIS = ("observed", "inferred", "confirmed")


@dataclass
class ClassificationFinding:
    category: str
    sensitivity: str
    confidence: float
    rule_name: str
    redacted_match: str
    count: int = 1


@dataclass
class ClassificationResult:
    source_identifier: str
    content_fingerprint: str
    sensitivity_label: str
    categories: List[str] = field(default_factory=list)
    confidence: float = 0.0
    findings: List[ClassificationFinding] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_identifier": self.source_identifier,
            "content_fingerprint": self.content_fingerprint,
            "sensitivity_label": self.sensitivity_label,
            "categories": self.categories,
            "confidence": round(self.confidence, 3),
            "findings": [
                {
                    "category": f.category,
                    "sensitivity": f.sensitivity,
                    "confidence": round(f.confidence, 3),
                    "rule_name": f.rule_name,
                    "redacted_match": f.redacted_match,
                    "count": f.count,
                }
                for f in self.findings
            ],
            "metadata": self.metadata,
        }


@dataclass
class OutboundTransferEvent:
    application: str
    destination: str
    channel: str
    user_account: str = "unknown"
    executable_path: str = ""
    source_identifier: str = ""
    estimated_bytes: int = 0
    observation_basis: str = "observed"
    content_sample: Optional[str] = None
    file_path: Optional[str] = None
    explicit_sensitivity: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class PolicyDecision:
    outcome: str  # ALLOW, ALERT, REQUIRE_ADMIN_APPROVAL, BLOCK
    policy_id: Optional[int]
    policy_name: str
    explanation: str
    severity: str
    recommended_action: str
    is_authorized_destination: bool
    matched_rules: List[str] = field(default_factory=list)
    exception_applied: bool = False
