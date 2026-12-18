"""
Centralized DLP Administrator Alert Center.

Data Minimization Guarantee:
- Never stores complete sensitive file contents in alerts.
- Only redacted structural evidence and content fingerprints are recorded.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from dlp.models import ALERT_SEVERITIES
from security_migrations import get_security_conn, run_security_migrations


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class DLPAlertManager:
    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        self.db_path = db_path
        run_security_migrations(self.db_path)

    def create_alert(
        self,
        *,
        transfer_id: Optional[int],
        severity: str,
        application: str,
        user_account: str,
        destination: str,
        data_category: str,
        sensitivity: str,
        policy_violated: str,
        redacted_evidence: str,
        recommended_action: str,
        enforcement_status: str,
    ) -> Dict[str, Any]:
        sev = severity.upper() if severity.upper() in ALERT_SEVERITIES else "MEDIUM"
        uid = f"DLP-{uuid.uuid4().hex[:10].upper()}"
        ts = _utc_now()
        # Enforce strict length cap & redaction safety on evidence
        safe_evidence = (redacted_evidence or "")[:500]

        conn = get_security_conn(self.db_path)
        try:
            cur = conn.execute(
                """
                INSERT INTO dlp_alerts
                (alert_uid, transfer_id, severity, timestamp, application, user_account,
                 destination, data_category, sensitivity, policy_violated, redacted_evidence,
                 recommended_action, enforcement_status, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN')
                """,
                (
                    uid,
                    transfer_id,
                    sev,
                    ts,
                    application,
                    user_account,
                    destination,
                    data_category,
                    sensitivity,
                    policy_violated,
                    safe_evidence,
                    recommended_action,
                    enforcement_status,
                ),
            )
            alert_id = int(cur.lastrowid or 0)
            conn.commit()
            return self.get_alert(alert_id) or {"id": alert_id, "alert_uid": uid}
        finally:
            conn.close()

    def get_alert(self, alert_id: int) -> Optional[Dict[str, Any]]:
        conn = get_security_conn(self.db_path)
        try:
            row = conn.execute("SELECT * FROM dlp_alerts WHERE id = ?", (int(alert_id),)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["is_false_positive"] = bool(d["is_false_positive"])
            return d
        finally:
            conn.close()

    def list_alerts(
        self,
        severity: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        conn = get_security_conn(self.db_path)
        try:
            clauses = []
            params: List[Any] = []
            if severity:
                clauses.append("severity = ?")
                params.append(severity.upper())
            if status:
                clauses.append("status = ?")
                params.append(status.upper())
            where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
            params.append(max(1, min(int(limit), 500)))
            rows = conn.execute(
                f"SELECT * FROM dlp_alerts {where} ORDER BY id DESC LIMIT ?",
                params,
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["is_false_positive"] = bool(d["is_false_positive"])
                out.append(d)
            return out
        finally:
            conn.close()

    def acknowledge_alert(
        self,
        alert_id: int,
        actor: str = "admin",
        notes: str = "",
        assigned_to: str = "",
        is_false_positive: bool = False,
    ) -> Optional[Dict[str, Any]]:
        ts = _utc_now()
        new_status = "FALSE_POSITIVE" if is_false_positive else "ACKNOWLEDGED"
        conn = get_security_conn(self.db_path)
        try:
            cur = conn.execute(
                """
                UPDATE dlp_alerts
                SET status = ?, acknowledged_by = ?, acknowledged_at = ?,
                    investigation_notes = CASE WHEN ? != '' THEN ? ELSE investigation_notes END,
                    assigned_to = CASE WHEN ? != '' THEN ? ELSE assigned_to END,
                    is_false_positive = ?
                WHERE id = ?
                """,
                (
                    new_status,
                    actor,
                    ts,
                    notes.strip(),
                    notes.strip()[:2000],
                    assigned_to.strip(),
                    assigned_to.strip()[:120],
                    1 if is_false_positive else 0,
                    int(alert_id),
                ),
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
        finally:
            conn.close()
        return self.get_alert(alert_id)

    def export_csv(self, limit: int = 500) -> str:
        alerts = self.list_alerts(limit=limit)
        buf = io.StringIO()
        fields = [
            "alert_uid", "severity", "timestamp", "application", "user_account",
            "destination", "data_category", "sensitivity", "policy_violated",
            "redacted_evidence", "recommended_action", "enforcement_status",
            "status", "acknowledged_by", "assigned_to", "is_false_positive",
        ]
        writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for a in alerts:
            writer.writerow(a)
        return buf.getvalue()
