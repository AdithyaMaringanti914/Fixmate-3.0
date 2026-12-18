"""
Official Public-Key Registry & Lifecycle Management for FIXMATE.

SECURITY INVARIANTS:
- NEVER stores official private keys in SQLite or FIXMATE application storage.
- Explicitly rejects any PEM payload containing a PRIVATE KEY block.
- Supports key registration, identity/permission assignment, expiry, revocation, and rotation.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from dlp.audit import SecurityAuditLogger
from security_migrations import get_security_conn, run_security_migrations


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def compute_public_key_fingerprint(public_key_pem: str) -> str:
    pub = serialization.load_pem_public_key(public_key_pem.encode("utf-8"))
    der = pub.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return hashlib.sha256(der).hexdigest()


class OfficialKeyManager:
    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        self.db_path = db_path
        run_security_migrations(self.db_path)
        self.audit = SecurityAuditLogger(db_path=self.db_path)

    def _validate_public_key_pem(self, pem: str) -> str:
        cleaned = (pem or "").strip()
        if not cleaned:
            raise ValueError("Public key PEM is required.")
        if "PRIVATE KEY" in cleaned.upper():
            raise ValueError(
                "SECURITY VIOLATION REJECTED: Private keys must NEVER be uploaded or stored in FIXMATE. "
                "Provide only the official's PUBLIC key in PEM format."
            )
        try:
            pub = serialization.load_pem_public_key(cleaned.encode("utf-8"))
        except Exception as exc:
            raise ValueError(f"Invalid PEM public key: {exc}") from exc

        if not isinstance(pub, rsa.RSAPublicKey):
            raise ValueError("Official encryption keys must be RSA public keys (>= 2048 bits) for RSA-OAEP-SHA256 DEK wrapping.")
        if pub.key_size < 2048:
            raise ValueError(f"RSA key size {pub.key_size} bits is below minimum required 2048 bits.")

        # Canonicalize PEM
        return pub.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("utf-8")

    def register_public_key(
        self,
        *,
        official_name: str,
        official_email: str,
        public_key_pem: str,
        official_role: str = "Security Official",
        permissions: Optional[List[str]] = None,
        expires_in_days: int = 365,
        actor: str = "admin",
        rotated_from_key_id: str = "",
    ) -> Dict[str, Any]:
        name = (official_name or "").strip()
        email = (official_email or "").strip()
        if not name or not email:
            raise ValueError("official_name and official_email are required.")

        canonical_pem = self._validate_public_key_pem(public_key_pem)
        fingerprint = compute_public_key_fingerprint(canonical_pem)
        key_id = f"KEY-{uuid.uuid4().hex[:12].upper()}"
        now = _utc_now()
        expires_at = (now + timedelta(days=max(1, int(expires_in_days)))).isoformat()
        perms = permissions or ["decrypt_report", "verify_report"]

        conn = get_security_conn(self.db_path)
        try:
            conn.execute(
                """
                INSERT INTO official_public_keys
                (key_id, official_name, official_email, official_role, algorithm,
                 public_key_pem, fingerprint_sha256, permissions_json, status,
                 expires_at, rotated_from_key_id, registered_by, created_at)
                VALUES (?, ?, ?, ?, 'RSA-OAEP-SHA256', ?, ?, ?, 'ACTIVE', ?, ?, ?, ?)
                """,
                (
                    key_id,
                    name,
                    email,
                    official_role.strip() or "Security Official",
                    canonical_pem,
                    fingerprint,
                    json.dumps(perms),
                    expires_at,
                    rotated_from_key_id,
                    actor,
                    now.isoformat(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

        self.audit.log(
            event_type="KEY_REGISTERED",
            actor=actor,
            target_id=key_id,
            success=True,
            details={
                "official_name": name,
                "official_email": email,
                "fingerprint_sha256": fingerprint,
                "expires_at": expires_at,
                "rotated_from": rotated_from_key_id,
            },
        )
        return self.get_key(key_id) or {"key_id": key_id}

    def get_key(self, key_id: str) -> Optional[Dict[str, Any]]:
        conn = get_security_conn(self.db_path)
        try:
            row = conn.execute(
                "SELECT * FROM official_public_keys WHERE key_id = ?", (key_id,)
            ).fetchone()
            if not row:
                return None
            return self._row_to_dict(row)
        finally:
            conn.close()

    def list_keys(self, include_revoked: bool = True) -> List[Dict[str, Any]]:
        conn = get_security_conn(self.db_path)
        try:
            q = "SELECT * FROM official_public_keys"
            if not include_revoked:
                q += " WHERE status = 'ACTIVE'"
            q += " ORDER BY id DESC"
            rows = conn.execute(q).fetchall()
            return [self._row_to_dict(r) for r in rows]
        finally:
            conn.close()

    def _row_to_dict(self, row: Any) -> Dict[str, Any]:
        d = dict(row)
        d["permissions"] = json.loads(d.pop("permissions_json") or "[]")
        try:
            exp = datetime.fromisoformat(d["expires_at"])
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            d["is_expired"] = _utc_now() >= exp
        except Exception:
            d["is_expired"] = False
        d["is_usable"] = d["status"] == "ACTIVE" and not d["is_expired"]
        return d

    def revoke_key(self, key_id: str, reason: str = "Revoked by administrator", actor: str = "admin") -> Optional[Dict[str, Any]]:
        now = _utc_now().isoformat()
        conn = get_security_conn(self.db_path)
        try:
            cur = conn.execute(
                """
                UPDATE official_public_keys
                SET status = 'REVOKED', revoked_at = ?, revocation_reason = ?
                WHERE key_id = ?
                """,
                (now, reason[:500], key_id),
            )
            # Also revoke recipient entries for this key
            conn.execute(
                "UPDATE report_recipients SET revoked = 1 WHERE key_id = ?",
                (key_id,),
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
        finally:
            conn.close()

        self.audit.log(
            event_type="KEY_REVOKED",
            actor=actor,
            target_id=key_id,
            success=True,
            details={"reason": reason},
        )
        return self.get_key(key_id)

    def rotate_key(
        self,
        old_key_id: str,
        new_public_key_pem: str,
        *,
        expires_in_days: int = 365,
        actor: str = "admin",
    ) -> Dict[str, Any]:
        old = self.get_key(old_key_id)
        if not old:
            raise ValueError(f"Key '{old_key_id}' not found.")

        new_key = self.register_public_key(
            official_name=old["official_name"],
            official_email=old["official_email"],
            public_key_pem=new_public_key_pem,
            official_role=old["official_role"],
            permissions=old["permissions"],
            expires_in_days=expires_in_days,
            actor=actor,
            rotated_from_key_id=old_key_id,
        )

        conn = get_security_conn(self.db_path)
        try:
            conn.execute(
                """
                UPDATE official_public_keys
                SET status = 'ROTATED', revoked_at = ?, revocation_reason = ?
                WHERE key_id = ?
                """,
                (_utc_now().isoformat(), f"Rotated to {new_key['key_id']}", old_key_id),
            )
            conn.commit()
        finally:
            conn.close()

        self.audit.log(
            event_type="KEY_ROTATED",
            actor=actor,
            target_id=old_key_id,
            success=True,
            details={"new_key_id": new_key["key_id"]},
        )
        return new_key
