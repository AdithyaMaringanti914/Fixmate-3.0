"""Cryptographic & Report Access Audit Logging."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from dlp.audit import SecurityAuditLogger
from security_migrations import get_security_conn, run_security_migrations


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ReportAuditManager:
    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        self.db_path = db_path
        run_security_migrations(self.db_path)
        self.crypto_audit = SecurityAuditLogger(db_path=self.db_path)

    def log_report_access(
        self,
        *,
        report_id: Optional[int],
        report_uid: str,
        action: str,
        actor: str = "admin",
        key_id: str = "",
        success: bool = True,
        reason: str = "",
        client_ip: str = "",
    ) -> None:
        ts = _utc_now()
        conn = get_security_conn(self.db_path)
        try:
            conn.execute(
                """
                INSERT INTO report_access_history
                (report_id, report_uid, key_id, actor, action, success, reason, client_ip, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report_id,
                    report_uid,
                    key_id,
                    actor,
                    action,
                    1 if success else 0,
                    reason[:500],
                    client_ip[:64],
                    ts,
                ),
            )
            conn.commit()
        finally:
            conn.close()

        self.crypto_audit.log(
            event_type=f"REPORT_{action.upper()}",
            actor=actor,
            target_id=report_uid,
            success=success,
            details={"key_id": key_id, "reason": reason[:300]},
        )

    def get_access_history(self, report_id: Optional[int] = None, limit: int = 100) -> List[Dict[str, Any]]:
        conn = get_security_conn(self.db_path)
        try:
            if report_id is not None:
                rows = conn.execute(
                    "SELECT * FROM report_access_history WHERE report_id = ? ORDER BY id DESC LIMIT ?",
                    (int(report_id), max(1, min(int(limit), 500))),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM report_access_history ORDER BY id DESC LIMIT ?",
                    (max(1, min(int(limit), 500)),),
                ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["success"] = bool(d["success"])
                out.append(d)
            return out
        finally:
            conn.close()

    def get_crypto_audit_logs(self, limit: int = 100) -> List[Dict[str, Any]]:
        return self.crypto_audit.get_logs(limit=limit)

    def verify_audit_integrity(self) -> Dict[str, Any]:
        return self.crypto_audit.verify_chain_integrity()
