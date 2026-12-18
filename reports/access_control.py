"""Access Control Policy for Encrypted Security Reports."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from reports.key_manager import OfficialKeyManager
from security_migrations import get_security_conn


class ReportAccessController:
    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        self.db_path = db_path
        self.key_manager = OfficialKeyManager(db_path=self.db_path)

    def validate_recipients(self, key_ids: List[str]) -> Tuple[List[Dict[str, Any]], List[str]]:
        """Return (valid_key_records, rejection_reasons)."""
        valid: List[Dict[str, Any]] = []
        errors: List[str] = []
        seen = set()
        for kid in key_ids:
            kid = (kid or "").strip()
            if not kid or kid in seen:
                continue
            seen.add(kid)
            rec = self.key_manager.get_key(kid)
            if not rec:
                errors.append(f"Key '{kid}' is not registered.")
                continue
            if rec["status"] != "ACTIVE":
                errors.append(f"Key '{kid}' is not active (status={rec['status']}).")
                continue
            if rec["is_expired"]:
                errors.append(f"Key '{kid}' has expired (expires_at={rec['expires_at']}).")
                continue
            if "decrypt_report" not in rec.get("permissions", []):
                errors.append(f"Key '{kid}' does not have 'decrypt_report' permission.")
                continue
            valid.append(rec)
        return valid, errors

    def is_recipient_authorized(self, report_id: int, key_id: str) -> Tuple[bool, str]:
        rec = self.key_manager.get_key(key_id)
        if not rec:
            return False, "Official key not registered."
        if rec["status"] != "ACTIVE":
            return False, f"Official key status is {rec['status']}."
        if rec["is_expired"]:
            return False, "Official key is expired."

        conn = get_security_conn(self.db_path)
        try:
            row = conn.execute(
                "SELECT revoked FROM report_recipients WHERE report_id = ? AND key_id = ?",
                (int(report_id), key_id),
            ).fetchone()
            if not row:
                return False, "Official is not an authorized recipient of this report."
            if row["revoked"]:
                return False, "Recipient authorization for this report has been revoked."
            return True, "Authorized."
        finally:
            conn.close()
