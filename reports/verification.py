"""
Independent Integrity & Digital Signature Verification for Encrypted Security Reports.

A report MUST pass integrity (SHA-256) and signature (Ed25519) verification before being trusted.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any, Dict, Optional

from reports.audit import ReportAuditManager
from reports.encryption import sha256_hex
from reports.signatures import verify_manifest_signature
from security_migrations import get_security_conn


class ReportVerifier:
    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        self.db_path = db_path
        self.audit = ReportAuditManager(db_path=self.db_path)

    def verify_report(self, report_id: int, actor: str = "admin") -> Dict[str, Any]:
        conn = get_security_conn(self.db_path)
        try:
            row = conn.execute(
                "SELECT * FROM security_reports WHERE id = ?", (int(report_id),)
            ).fetchone()
            if not row:
                return {"verified": False, "error": f"Report ID {report_id} not found."}
            rec = dict(row)
            recipients = [
                dict(r)
                for r in conn.execute(
                    "SELECT key_id, official_name, authorized_at, revoked FROM report_recipients WHERE report_id = ?",
                    (int(report_id),),
                ).fetchall()
            ]
        finally:
            conn.close()

        manifest = json.loads(rec.get("manifest_json") or "{}")
        sig_valid = verify_manifest_signature(
            manifest,
            rec.get("manifest_signature_b64", ""),
            rec.get("signer_public_key_pem", ""),
        )

        # Verify encrypted archive on disk
        enc_path = Path(rec.get("encrypted_file_path") or "")
        file_exists = enc_path.exists() and enc_path.is_file()
        ciphertext_hash_valid = False
        bundle_matches_manifest = False
        plaintext_stored = False

        if file_exists:
            try:
                bundle = json.loads(enc_path.read_text(encoding="utf-8"))
                ct_bytes = base64.b64decode(bundle["ciphertext_b64"].encode("ascii"))
                actual_ct_hash = sha256_hex(ct_bytes)
                ciphertext_hash_valid = (
                    actual_ct_hash == rec.get("ciphertext_sha256")
                    and actual_ct_hash == manifest.get("ciphertext_sha256")
                )
                bundle_matches_manifest = (
                    bundle.get("report_uid") == rec.get("report_uid")
                    and bundle.get("plaintext_sha256") == manifest.get("plaintext_sha256")
                )
                plaintext_stored = "plaintext" in bundle
            except Exception:
                ciphertext_hash_valid = False

        verified = bool(sig_valid and file_exists and ciphertext_hash_valid and bundle_matches_manifest and not plaintext_stored)

        self.audit.log_report_access(
            report_id=rec["id"],
            report_uid=rec["report_uid"],
            action="VERIFY",
            actor=actor,
            success=verified,
            reason="Signature and SHA-256 integrity verified" if verified else "Verification failed",
        )

        return {
            "report_id": rec["id"],
            "report_uid": rec["report_uid"],
            "verified": verified,
            "checks": {
                "signature_valid": sig_valid,
                "encrypted_archive_exists": file_exists,
                "ciphertext_sha256_valid": ciphertext_hash_valid,
                "manifest_binding_valid": bundle_matches_manifest,
                "no_plaintext_in_archive": not plaintext_stored,
            },
            "signer_key_id": rec.get("signer_key_id"),
            "encryption_algorithm": rec.get("encryption_algorithm"),
            "signature_algorithm": rec.get("signature_algorithm"),
            "ciphertext_sha256": rec.get("ciphertext_sha256"),
            "plaintext_sha256": rec.get("plaintext_sha256"),
            "recipients": recipients,
        }
