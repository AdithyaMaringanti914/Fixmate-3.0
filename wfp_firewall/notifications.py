"""
Real-Time Firewall Connection Notifications with Safe Timeout & Fallback Policy.

SAFETY GUARANTEES:
- Never leaves a connection indefinitely pending.
- Auto-resolves expired notifications using a safe fallback (default: ALLOW_ONCE).
- Never automatically blocks essential Windows networking services.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from wfp_firewall.application_manager import is_essential_windows_app
from wfp_firewall_migrations import get_wfp_conn, run_wfp_firewall_migrations

VALID_ACTIONS = ("ALLOW_ONCE", "ALWAYS_ALLOW", "BLOCK_ONCE", "ALWAYS_BLOCK")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class NotificationManager:
    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        self.db_path = db_path
        run_wfp_firewall_migrations(self.db_path)

    def create_notification(
        self,
        *,
        application: str,
        executable_path: str = "",
        direction: str = "OUTBOUND",
        protocol: str = "TCP",
        destination_ip: str = "",
        destination_port: int = 0,
        domain: str = "",
        timeout_seconds: int = 30,
        fallback_action: str = "ALLOW_ONCE",
    ) -> Dict[str, Any]:
        # Essential Windows networking services must never default-block
        safe_fallback = fallback_action.upper() if fallback_action.upper() in VALID_ACTIONS else "ALLOW_ONCE"
        if is_essential_windows_app(application, executable_path) and safe_fallback.startswith("BLOCK"):
            safe_fallback = "ALLOW_ONCE"

        uid = f"FWNOTIF-{uuid.uuid4().hex[:10].upper()}"
        now = _utc_now()
        timeout = max(5, min(int(timeout_seconds), 300))
        expires_at = (now + timedelta(seconds=timeout)).isoformat()

        conn = get_wfp_conn(self.db_path)
        try:
            cur = conn.execute(
                """
                INSERT INTO wfp_notifications
                (notification_uid, application, executable_path, direction, protocol,
                 destination_ip, destination_port, domain, status, fallback_action,
                 timeout_seconds, expires_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, ?, ?, ?)
                """,
                (
                    uid, application, executable_path, direction.upper(), protocol.upper(),
                    destination_ip, int(destination_port), domain, safe_fallback,
                    timeout, expires_at, now.isoformat(),
                ),
            )
            nid = int(cur.lastrowid or 0)
            conn.commit()
            row = conn.execute("SELECT * FROM wfp_notifications WHERE id = ?", (nid,)).fetchone()
            return dict(row) if row else {"id": nid, "notification_uid": uid}
        finally:
            conn.close()

    def apply_timeouts(self) -> int:
        """Apply safe fallback action to any pending notification whose timeout has elapsed."""
        now = _utc_now()
        resolved = 0
        conn = get_wfp_conn(self.db_path)
        try:
            pending = conn.execute("SELECT * FROM wfp_notifications WHERE status = 'PENDING'").fetchall()
            for r in pending:
                try:
                    exp = datetime.fromisoformat(r["expires_at"])
                    if exp.tzinfo is None:
                        exp = exp.replace(tzinfo=timezone.utc)
                    if now >= exp:
                        conn.execute(
                            """
                            UPDATE wfp_notifications
                            SET status = 'TIMED_OUT_FALLBACK', user_action = ?, resolved_at = ?
                            WHERE id = ?
                            """,
                            (r["fallback_action"], now.isoformat(), r["id"]),
                        )
                        resolved += 1
                except Exception:
                    continue
            conn.commit()
        finally:
            conn.close()
        return resolved

    def resolve_notification(self, notification_id: int, action: str) -> Optional[Dict[str, Any]]:
        act = action.strip().upper()
        if act not in VALID_ACTIONS:
            raise ValueError(f"Action must be one of {VALID_ACTIONS}.")
        now = _utc_now().isoformat()
        conn = get_wfp_conn(self.db_path)
        try:
            cur = conn.execute(
                """
                UPDATE wfp_notifications
                SET status = 'RESOLVED', user_action = ?, resolved_at = ?
                WHERE id = ?
                """,
                (act, now, int(notification_id)),
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
            row = conn.execute("SELECT * FROM wfp_notifications WHERE id = ?", (int(notification_id),)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def list_notifications(self, status: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        self.apply_timeouts()
        conn = get_wfp_conn(self.db_path)
        try:
            if status:
                rows = conn.execute(
                    "SELECT * FROM wfp_notifications WHERE status = ? ORDER BY id DESC LIMIT ?",
                    (status.upper(), max(1, min(int(limit), 200))),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM wfp_notifications ORDER BY id DESC LIMIT ?",
                    (max(1, min(int(limit), 200)),),
                ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()
