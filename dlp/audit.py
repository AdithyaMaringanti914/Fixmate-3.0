"""
Tamper-evident Hash-Chained Audit Log for DLP & Cryptographic Operations.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from security_migrations import get_security_conn, run_security_migrations


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _compute_entry_hash(prev_hash: str, event_type: str, actor: str, target_id: str, success: int, details_json: str, timestamp: str) -> str:
    payload = f"{prev_hash}|{event_type}|{actor}|{target_id}|{success}|{details_json}|{timestamp}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class SecurityAuditLogger:
    """Writes and verifies hash-chained audit records in cryptographic_audit_log."""

    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        self.db_path = db_path
        run_security_migrations(self.db_path)

    def log(
        self,
        event_type: str,
        actor: str = "admin",
        target_id: str = "",
        success: bool = True,
        details: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        ts = _utc_now()
        details_json = json.dumps(details or {}, sort_keys=True, ensure_ascii=True)
        succ_int = 1 if success else 0

        conn = get_security_conn(self.db_path)
        try:
            last = conn.execute(
                "SELECT entry_hash FROM cryptographic_audit_log ORDER BY id DESC LIMIT 1"
            ).fetchone()
            prev_hash = last["entry_hash"] if last else "GENESIS"
            entry_hash = _compute_entry_hash(prev_hash, event_type, actor, str(target_id), succ_int, details_json, ts)
            cur = conn.execute(
                """
                INSERT INTO cryptographic_audit_log
                (event_type, actor, target_id, success, details_json, prev_hash, entry_hash, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (event_type, actor, str(target_id), succ_int, details_json, prev_hash, entry_hash, ts),
            )
            conn.commit()
            return {
                "id": int(cur.lastrowid or 0),
                "event_type": event_type,
                "actor": actor,
                "target_id": str(target_id),
                "success": success,
                "entry_hash": entry_hash,
                "timestamp": ts,
            }
        finally:
            conn.close()

    def get_logs(self, limit: int = 100, event_prefix: Optional[str] = None) -> List[Dict[str, Any]]:
        conn = get_security_conn(self.db_path)
        try:
            if event_prefix:
                rows = conn.execute(
                    """
                    SELECT * FROM cryptographic_audit_log
                    WHERE event_type LIKE ?
                    ORDER BY id DESC LIMIT ?
                    """,
                    (f"{event_prefix}%", max(1, min(int(limit), 500))),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM cryptographic_audit_log ORDER BY id DESC LIMIT ?",
                    (max(1, min(int(limit), 500)),),
                ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["success"] = bool(d["success"])
                try:
                    d["details"] = json.loads(d.pop("details_json") or "{}")
                except Exception:
                    d["details"] = {}
                out.append(d)
            return out
        finally:
            conn.close()

    def verify_chain_integrity(self) -> Dict[str, Any]:
        """Verify that no audit log entry has been tampered with or deleted."""
        conn = get_security_conn(self.db_path)
        try:
            rows = conn.execute(
                "SELECT * FROM cryptographic_audit_log ORDER BY id ASC"
            ).fetchall()
        finally:
            conn.close()

        expected_prev = "GENESIS"
        for row in rows:
            if row["prev_hash"] != expected_prev:
                return {
                    "valid": False,
                    "checked_entries": len(rows),
                    "broken_at_id": row["id"],
                    "reason": "Previous hash mismatch in audit chain.",
                }
            recomputed = _compute_entry_hash(
                row["prev_hash"],
                row["event_type"],
                row["actor"],
                row["target_id"],
                row["success"],
                row["details_json"],
                row["timestamp"],
            )
            if recomputed != row["entry_hash"]:
                return {
                    "valid": False,
                    "checked_entries": len(rows),
                    "broken_at_id": row["id"],
                    "reason": "Entry hash mismatch (record modified).",
                }
            expected_prev = row["entry_hash"]

        return {
            "valid": True,
            "checked_entries": len(rows),
            "broken_at_id": None,
            "reason": "Audit hash chain verified intact.",
        }
