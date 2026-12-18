"""
DLP Policy Management & Explainable Decision Engine.

Supports four policy outcomes:
1. ALLOW
2. ALERT
3. REQUIRE_ADMIN_APPROVAL
4. BLOCK
"""

from __future__ import annotations

import fnmatch
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from dlp.models import (
    ClassificationResult,
    OutboundTransferEvent,
    POLICY_OUTCOMES,
    PolicyDecision,
    SENSITIVITY_RANK,
)
from security_migrations import get_security_conn, run_security_migrations


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _severity_for(outcome: str, sensitivity: str) -> str:
    if outcome == "BLOCK":
        return "CRITICAL"
    if outcome == "REQUIRE_ADMIN_APPROVAL":
        return "HIGH" if sensitivity in ("RESTRICTED", "CONFIDENTIAL") else "MEDIUM"
    if outcome == "ALERT":
        if sensitivity == "RESTRICTED":
            return "HIGH"
        if sensitivity == "CONFIDENTIAL":
            return "MEDIUM"
        return "LOW"
    return "INFORMATIONAL"


def _recommended_action(outcome: str) -> str:
    return {
        "BLOCK": "Prevent outbound transfer immediately and investigate credential/sensitive exposure.",
        "REQUIRE_ADMIN_APPROVAL": "Hold or review transfer; administrator must explicitly approve or block.",
        "ALERT": "Review outbound transfer destination and confirm business justification.",
        "ALLOW": "No action required; transfer complies with authorized destination policy.",
    }.get(outcome, "Review event.")


class DLPPolicyManager:
    """Stores, validates, and evaluates configurable DLP policies and authorized destinations."""

    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        self.db_path = db_path
        run_security_migrations(self.db_path)

    def list_policies(self, include_disabled: bool = True) -> List[Dict[str, Any]]:
        conn = get_security_conn(self.db_path)
        try:
            q = "SELECT * FROM dlp_policies"
            if not include_disabled:
                q += " WHERE enabled = 1"
            q += " ORDER BY priority ASC, id ASC"
            rows = conn.execute(q).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["data_categories"] = json.loads(d.pop("data_categories_json") or "[]")
                d["channels"] = json.loads(d.pop("channels_json") or "[]")
                d["applications"] = json.loads(d.pop("applications_json") or "[]")
                d["exceptions"] = json.loads(d.pop("exceptions_json") or "[]")
                d["enabled"] = bool(d["enabled"])
                out.append(d)
            return out
        finally:
            conn.close()

    def create_or_update_policy(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        name = (payload.get("name") or "").strip()
        if not name:
            raise ValueError("Policy name is required.")
        action = (payload.get("action") or "ALERT").strip().upper()
        if action not in POLICY_OUTCOMES:
            raise ValueError(f"Invalid policy action '{action}'. Must be one of {POLICY_OUTCOMES}.")
        min_sens = (payload.get("min_sensitivity") or "CONFIDENTIAL").strip().upper()
        if min_sens not in SENSITIVITY_RANK:
            raise ValueError(f"Invalid sensitivity '{min_sens}'.")

        now = _utc_now()
        priority = int(payload.get("priority", 50))
        enabled = 1 if payload.get("enabled", True) else 0
        categories = [str(c).upper() for c in (payload.get("data_categories") or [])]
        channels = [str(c).lower() for c in (payload.get("channels") or [])]
        applications = [str(a).lower() for a in (payload.get("applications") or [])]
        exceptions = list(payload.get("exceptions") or [])
        destination_scope = (payload.get("destination_scope") or "unauthorized_only").strip().lower()
        max_bytes = max(0, int(payload.get("max_transfer_bytes") or 0))
        desc = (payload.get("description") or "").strip()

        conn = get_security_conn(self.db_path)
        try:
            existing = conn.execute("SELECT id FROM dlp_policies WHERE name = ?", (name,)).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE dlp_policies
                    SET description = ?, enabled = ?, priority = ?, data_categories_json = ?,
                        min_sensitivity = ?, channels_json = ?, applications_json = ?,
                        destination_scope = ?, max_transfer_bytes = ?, action = ?,
                        exceptions_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        desc, enabled, priority, json.dumps(categories),
                        min_sens, json.dumps(channels), json.dumps(applications),
                        destination_scope, max_bytes, action,
                        json.dumps(exceptions), now, existing["id"],
                    ),
                )
                pol_id = existing["id"]
            else:
                cur = conn.execute(
                    """
                    INSERT INTO dlp_policies
                    (name, description, enabled, priority, data_categories_json, min_sensitivity,
                     channels_json, applications_json, destination_scope, max_transfer_bytes,
                     action, exceptions_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        name, desc, enabled, priority, json.dumps(categories), min_sens,
                        json.dumps(channels), json.dumps(applications), destination_scope,
                        max_bytes, action, json.dumps(exceptions), now, now,
                    ),
                )
                pol_id = int(cur.lastrowid or 0)
            conn.commit()
        finally:
            conn.close()

        for p in self.list_policies(include_disabled=True):
            if p["id"] == pol_id:
                return p
        return {"id": pol_id, "name": name}

    def list_authorized_destinations(self) -> List[Dict[str, Any]]:
        conn = get_security_conn(self.db_path)
        try:
            rows = conn.execute(
                "SELECT * FROM authorized_destinations WHERE enabled = 1 ORDER BY id ASC"
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["allowed_sensitivities"] = json.loads(d.pop("allowed_sensitivities_json") or "[]")
                out.append(d)
            return out
        finally:
            conn.close()

    def add_authorized_destination(
        self,
        pattern: str,
        destination_type: str = "domain",
        description: str = "",
        allowed_sensitivities: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        pat = (pattern or "").strip().lower()
        if not pat:
            raise ValueError("Destination pattern is required.")
        sens = [s.upper() for s in (allowed_sensitivities or ["PUBLIC", "INTERNAL", "CONFIDENTIAL"])]
        now = _utc_now()
        conn = get_security_conn(self.db_path)
        try:
            conn.execute(
                """
                INSERT OR REPLACE INTO authorized_destinations
                (pattern, destination_type, description, allowed_sensitivities_json, enabled, created_at)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                (pat, destination_type, description, json.dumps(sens), now),
            )
            conn.commit()
        finally:
            conn.close()
        return {"pattern": pat, "destination_type": destination_type, "allowed_sensitivities": sens}

    def is_destination_authorized(self, destination: str, sensitivity: str) -> bool:
        dest = (destination or "").strip().lower()
        if not dest:
            return False
        # Strip scheme/path if URL was passed
        if "://" in dest:
            dest = dest.split("://", 1)[1]
        host = dest.split("/", 1)[0].split(":", 1)[0]

        for entry in self.list_authorized_destinations():
            pat = entry["pattern"].lower()
            allowed = entry["allowed_sensitivities"]
            if (host == pat or host.endswith("." + pat) or fnmatch.fnmatch(host, pat)) and (
                sensitivity.upper() in allowed
            ):
                return True
        return False

    def evaluate(
        self,
        event: OutboundTransferEvent,
        classification: ClassificationResult,
    ) -> PolicyDecision:
        """Evaluate an outbound transfer against active policies in priority order."""
        is_auth = self.is_destination_authorized(event.destination, classification.sensitivity_label)
        policies = self.list_policies(include_disabled=False)
        matched_rules: List[str] = []

        for pol in policies:
            # Exception check (e.g., fingerprint or app+dest exception)
            if self._matches_exception(pol, event, classification):
                return PolicyDecision(
                    outcome="ALLOW",
                    policy_id=pol["id"],
                    policy_name=pol["name"],
                    explanation=f"Allowed by explicit exception on policy '{pol['name']}'.",
                    severity="INFORMATIONAL",
                    recommended_action=_recommended_action("ALLOW"),
                    is_authorized_destination=is_auth,
                    matched_rules=[pol["name"]],
                    exception_applied=True,
                )

            scope = pol.get("destination_scope", "unauthorized_only")
            if scope == "unauthorized_only" and is_auth:
                continue
            if scope == "authorized_only" and not is_auth:
                continue

            channels = pol.get("channels") or []
            if channels and event.channel.lower() not in channels:
                continue

            apps = pol.get("applications") or []
            if apps and event.application.lower() not in apps:
                continue

            min_rank = SENSITIVITY_RANK.get(pol.get("min_sensitivity", "PUBLIC"), 0)
            curr_rank = SENSITIVITY_RANK.get(classification.sensitivity_label, 0)
            if curr_rank < min_rank:
                continue

            # Transfer size threshold check (if policy specifies max_transfer_bytes > 0)
            max_bytes = int(pol.get("max_transfer_bytes") or 0)
            if max_bytes > 0 and event.estimated_bytes < max_bytes:
                continue

            # Data category overlap check (if policy specifies categories)
            pol_cats = set(pol.get("data_categories") or [])
            if pol_cats and not (pol_cats & set(classification.categories)):
                continue

            outcome = pol["action"]
            matched_rules.append(pol["name"])
            reason_parts = [
                f"Matched policy '{pol['name']}' (priority {pol['priority']})",
                f"sensitivity={classification.sensitivity_label}",
                f"categories={','.join(classification.categories)}",
                f"destination={'authorized' if is_auth else 'unauthorized'} ({event.destination})",
                f"channel={event.channel}",
            ]
            if max_bytes > 0:
                reason_parts.append(f"size={event.estimated_bytes}B >= threshold {max_bytes}B")

            return PolicyDecision(
                outcome=outcome,
                policy_id=pol["id"],
                policy_name=pol["name"],
                explanation="; ".join(reason_parts),
                severity=_severity_for(outcome, classification.sensitivity_label),
                recommended_action=_recommended_action(outcome),
                is_authorized_destination=is_auth,
                matched_rules=matched_rules,
            )

        # Default fallback when no policy triggers
        return PolicyDecision(
            outcome="ALLOW",
            policy_id=None,
            policy_name="Default Allow (No Violation)",
            explanation=(
                f"No DLP policy violated for {classification.sensitivity_label} transfer "
                f"to {event.destination} via {event.channel}."
            ),
            severity="INFORMATIONAL",
            recommended_action=_recommended_action("ALLOW"),
            is_authorized_destination=is_auth,
            matched_rules=[],
        )

    def _matches_exception(
        self,
        pol: Dict[str, Any],
        event: OutboundTransferEvent,
        classification: ClassificationResult,
    ) -> bool:
        for exc in pol.get("exceptions") or []:
            if not isinstance(exc, dict):
                continue
            if exc.get("content_fingerprint") and exc["content_fingerprint"] == classification.content_fingerprint:
                return True
            if (
                exc.get("application")
                and exc.get("destination")
                and exc["application"].lower() == event.application.lower()
                and exc["destination"].lower() == event.destination.lower()
            ):
                return True
        return False
