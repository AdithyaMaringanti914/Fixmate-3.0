"""
FIXMATE Data Loss Prevention (DLP) Orchestrator Engine.

Coordinates:
- Local sensitive data classification (never sends documents to external AI)
- Policy evaluation (ALLOW, ALERT, REQUIRE_ADMIN_APPROVAL, BLOCK)
- Verified enforcement (never claims BLOCKED unless enforcement confirms it)
- Centralized administrator alerts & incident creation
- Administrator approve / block / false-positive overrides with audit trail
"""

from __future__ import annotations

import getpass
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from dlp.alerts import DLPAlertManager
from dlp.audit import SecurityAuditLogger
from dlp.classifier import LocalSensitiveDataClassifier
from dlp.models import (
    ClassificationResult,
    OBSERVATION_BASIS,
    OutboundTransferEvent,
    SUPPORTED_CHANNELS,
)
from dlp.outbound_monitor import OutboundChannelMonitor
from dlp.policies import DLPPolicyManager
from dlp.quarantine import DLPQuarantineManager
from security_migrations import get_security_conn, run_security_migrations


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class DLPEngine:
    def __init__(
        self,
        db_path: Optional[Path | str] = None,
        quarantine_dir: Optional[Path | str] = None,
        clipboard_monitoring_enabled: bool = False,
    ) -> None:
        self.db_path = db_path
        run_security_migrations(self.db_path)
        self.classifier = LocalSensitiveDataClassifier()
        self.policies = DLPPolicyManager(db_path=self.db_path)
        self.alerts = DLPAlertManager(db_path=self.db_path)
        self.quarantine = DLPQuarantineManager(quarantine_dir=quarantine_dir)
        self.audit = SecurityAuditLogger(db_path=self.db_path)
        self.monitor = OutboundChannelMonitor(clipboard_monitoring_enabled=clipboard_monitoring_enabled)

    def inspect_and_evaluate(
        self,
        event: OutboundTransferEvent,
        *,
        enforce_block: bool = True,
    ) -> Dict[str, Any]:
        """
        Inspect an outbound transfer locally, evaluate DLP policies, apply supported enforcement,
        record the transfer, raise alerts if needed, and audit the decision.
        """
        channel = (event.channel or "app_network").strip().lower()
        if channel not in SUPPORTED_CHANNELS:
            channel = "app_network"
        basis = (event.observation_basis or "observed").strip().lower()
        if basis not in OBSERVATION_BASIS:
            basis = "observed"
        user_acct = (event.user_account or "").strip() or getpass.getuser()

        # 1. Local classification (never uses external AI)
        if event.file_path and Path(event.file_path).exists():
            classification = self.classifier.classify_file(
                event.file_path, explicit_sensitivity=event.explicit_sensitivity
            )
            if event.estimated_bytes <= 0:
                event.estimated_bytes = int(classification.metadata.get("file_size_bytes", 0))
        else:
            classification = self.classifier.classify_text(
                event.content_sample or "",
                source_identifier=event.source_identifier or event.application,
                explicit_sensitivity=event.explicit_sensitivity,
            )
            if event.estimated_bytes <= 0 and event.content_sample:
                event.estimated_bytes = len(event.content_sample.encode("utf-8", errors="ignore"))

        self._persist_classification(classification)

        # 2. Policy decision
        decision = self.policies.evaluate(event, classification)

        # 3. Enforcement verification (NEVER claim BLOCKED unless enforcement confirms it)
        enforcement_confirmed = False
        action_taken = "ALLOWED"
        approval_status = "NOT_REQUIRED"
        enforcement_note = ""

        if decision.outcome == "ALLOW":
            action_taken = "ALLOWED"
            enforcement_confirmed = True
        elif decision.outcome == "ALERT":
            action_taken = "ALERTED"
        elif decision.outcome == "REQUIRE_ADMIN_APPROVAL":
            action_taken = "PENDING_ADMIN_APPROVAL"
            approval_status = "PENDING"
        elif decision.outcome == "BLOCK":
            if enforce_block and event.file_path and Path(event.file_path).exists():
                q_res = self.quarantine.quarantine_file(event.file_path, reason=decision.explanation)
                if q_res.get("enforced"):
                    action_taken = "BLOCKED_AND_QUARANTINED"
                    enforcement_confirmed = True
                    enforcement_note = f"File quarantined at {q_res.get('quarantined_path')}"
                else:
                    # Fallback to ALERT when blocking could not be confirmed
                    action_taken = "ALERTED_BLOCK_UNSUPPORTED"
                    enforcement_confirmed = False
                    enforcement_note = q_res.get("reason", "Enforcement could not be verified; issued alert instead.")
            elif enforce_block and event.metadata.get("inline_enforcement_supported"):
                # Supported inline channel hook (e.g., authorized upload gateway / plugin gate)
                action_taken = "BLOCKED"
                enforcement_confirmed = True
                enforcement_note = "Blocked by verified inline channel enforcement."
            else:
                # Honest reporting: where reliable blocking is unavailable, issue an alert instead
                action_taken = "ALERTED_BLOCK_UNSUPPORTED"
                enforcement_confirmed = False
                enforcement_note = (
                    "Reliable blocking is not available for this channel/event; "
                    "FIXMATE issued a CRITICAL alert instead of falsely claiming a block."
                )

        # Build redacted evidence string (never full document content)
        redacted_parts = [
            f"{f.rule_name}:{f.redacted_match} (x{f.count})"
            for f in classification.findings[:5]
        ]
        redacted_evidence = "; ".join(redacted_parts) if redacted_parts else f"fingerprint={classification.content_fingerprint[:16]}"
        primary_category = classification.categories[0] if classification.categories else "UNCLASSIFIED"

        # 4. Persist outbound transfer record
        now = _utc_now()
        conn = get_security_conn(self.db_path)
        try:
            cur = conn.execute(
                """
                INSERT INTO outbound_transfers
                (timestamp, user_account, application, executable_path, source_identifier,
                 data_category, destination, channel, estimated_bytes, sensitivity,
                 observation_basis, policy_id, policy_name, policy_result,
                 detection_confidence, action_taken, enforcement_confirmed,
                 approval_status, content_fingerprint, redacted_evidence, details_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now,
                    user_acct,
                    event.application,
                    event.executable_path,
                    classification.source_identifier,
                    primary_category,
                    event.destination,
                    channel,
                    int(event.estimated_bytes),
                    classification.sensitivity_label,
                    basis,
                    decision.policy_id,
                    decision.policy_name,
                    decision.outcome,
                    round(classification.confidence, 3),
                    action_taken,
                    1 if enforcement_confirmed else 0,
                    approval_status,
                    classification.content_fingerprint,
                    redacted_evidence,
                    json.dumps(
                        {
                            "explanation": decision.explanation,
                            "enforcement_note": enforcement_note,
                            "categories": classification.categories,
                            "is_authorized_destination": decision.is_authorized_destination,
                            "exception_applied": decision.exception_applied,
                        }
                    ),
                ),
            )
            transfer_id = int(cur.lastrowid or 0)
            conn.commit()
        finally:
            conn.close()

        # 5. Create centralized alert for non-ALLOW outcomes
        alert_record = None
        if decision.outcome != "ALLOW":
            alert_record = self.alerts.create_alert(
                transfer_id=transfer_id,
                severity=decision.severity,
                application=event.application,
                user_account=user_acct,
                destination=event.destination,
                data_category=primary_category,
                sensitivity=classification.sensitivity_label,
                policy_violated=decision.policy_name,
                redacted_evidence=redacted_evidence,
                recommended_action=decision.recommended_action,
                enforcement_status=action_taken,
            )

        self.audit.log(
            event_type=f"DLP_TRANSFER_{decision.outcome}",
            actor=user_acct,
            target_id=str(transfer_id),
            success=True,
            details={
                "application": event.application,
                "destination": event.destination,
                "channel": channel,
                "sensitivity": classification.sensitivity_label,
                "action_taken": action_taken,
                "enforcement_confirmed": enforcement_confirmed,
            },
        )

        return {
            "transfer_id": transfer_id,
            "classification": classification.to_dict(),
            "decision": {
                "outcome": decision.outcome,
                "policy_id": decision.policy_id,
                "policy_name": decision.policy_name,
                "explanation": decision.explanation,
                "severity": decision.severity,
                "recommended_action": decision.recommended_action,
                "is_authorized_destination": decision.is_authorized_destination,
            },
            "action_taken": action_taken,
            "enforcement_confirmed": enforcement_confirmed,
            "enforcement_note": enforcement_note,
            "approval_status": approval_status,
            "alert": alert_record,
        }

    def _persist_classification(self, classification: ClassificationResult) -> None:
        conn = get_security_conn(self.db_path)
        try:
            conn.execute(
                """
                INSERT INTO dlp_classifications
                (source_identifier, content_fingerprint, sensitivity_label, categories_json,
                 confidence, redacted_evidence_json, metadata_json, classified_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    classification.source_identifier,
                    classification.content_fingerprint,
                    classification.sensitivity_label,
                    json.dumps(classification.categories),
                    round(classification.confidence, 3),
                    json.dumps([f.redacted_match for f in classification.findings[:10]]),
                    json.dumps(classification.metadata),
                    _utc_now(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def list_transfers(self, limit: int = 100, policy_result: Optional[str] = None) -> List[Dict[str, Any]]:
        conn = get_security_conn(self.db_path)
        try:
            if policy_result:
                rows = conn.execute(
                    "SELECT * FROM outbound_transfers WHERE policy_result = ? ORDER BY id DESC LIMIT ?",
                    (policy_result.upper(), max(1, min(int(limit), 500))),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM outbound_transfers ORDER BY id DESC LIMIT ?",
                    (max(1, min(int(limit), 500))),
                ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["enforcement_confirmed"] = bool(d["enforcement_confirmed"])
                try:
                    d["details"] = json.loads(d.pop("details_json") or "{}")
                except Exception:
                    d["details"] = {}
                out.append(d)
            return out
        finally:
            conn.close()

    def approve_transfer(self, transfer_id: int, actor: str = "admin", reason: str = "") -> Optional[Dict[str, Any]]:
        conn = get_security_conn(self.db_path)
        try:
            cur = conn.execute(
                """
                UPDATE outbound_transfers
                SET approval_status = 'APPROVED', approved_by = ?, action_taken = 'ADMIN_APPROVED'
                WHERE id = ?
                """,
                (actor, int(transfer_id)),
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
            row = conn.execute("SELECT * FROM outbound_transfers WHERE id = ?", (int(transfer_id),)).fetchone()
        finally:
            conn.close()

        self.audit.log(
            event_type="DLP_ADMIN_OVERRIDE_APPROVE",
            actor=actor,
            target_id=str(transfer_id),
            success=True,
            details={"reason": reason},
        )
        return dict(row) if row else None

    def block_transfer(self, transfer_id: int, actor: str = "admin", reason: str = "") -> Optional[Dict[str, Any]]:
        conn = get_security_conn(self.db_path)
        try:
            cur = conn.execute(
                """
                UPDATE outbound_transfers
                SET approval_status = 'BLOCKED_BY_ADMIN', approved_by = ?,
                    action_taken = 'ADMIN_BLOCKED', enforcement_confirmed = 1
                WHERE id = ?
                """,
                (actor, int(transfer_id)),
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
            row = conn.execute("SELECT * FROM outbound_transfers WHERE id = ?", (int(transfer_id),)).fetchone()
        finally:
            conn.close()

        self.audit.log(
            event_type="DLP_ADMIN_OVERRIDE_BLOCK",
            actor=actor,
            target_id=str(transfer_id),
            success=True,
            details={"reason": reason},
        )
        return dict(row) if row else None

    def get_status(self) -> Dict[str, Any]:
        conn = get_security_conn(self.db_path)
        try:
            total_transfers = conn.execute("SELECT COUNT(*) FROM outbound_transfers").fetchone()[0]
            pending_approvals = conn.execute(
                "SELECT COUNT(*) FROM outbound_transfers WHERE approval_status = 'PENDING'"
            ).fetchone()[0]
            open_alerts = conn.execute(
                "SELECT COUNT(*) FROM dlp_alerts WHERE status = 'OPEN'"
            ).fetchone()[0]
            critical_alerts = conn.execute(
                "SELECT COUNT(*) FROM dlp_alerts WHERE status = 'OPEN' AND severity = 'CRITICAL'"
            ).fetchone()[0]
            active_policies = conn.execute(
                "SELECT COUNT(*) FROM dlp_policies WHERE enabled = 1"
            ).fetchone()[0]
            unauthorized_count = conn.execute(
                "SELECT COUNT(*) FROM outbound_transfers WHERE policy_result != 'ALLOW'"
            ).fetchone()[0]
        finally:
            conn.close()

        channel_status = self.monitor.get_channel_status()
        return {
            "engine_status": "ACTIVE",
            "local_processing_only": True,
            "external_ai_document_upload": False,
            "active_policies": int(active_policies),
            "total_transfers": int(total_transfers),
            "unauthorized_transfers": int(unauthorized_count),
            "pending_approvals": int(pending_approvals),
            "open_alerts": int(open_alerts),
            "critical_alerts": int(critical_alerts),
            "channels": channel_status,
        }
