"""
Encrypted Official Security Report Generator for FIXMATE.

Generates comprehensive PDF or JSON security reports covering:
- Firewall status & history
- DLP detections, outbound transfers, unauthorized destinations, alerts, policy violations
- Administrator actions & cryptographic audit summary
- System security health

SECURITY INVARIANTS:
- Plaintext report is generated only inside a secure temporary file and immediately
  overwritten & unlinked after envelope encryption.
- Permanent archive stores ONLY the AES-256-GCM encrypted bundle + signed manifest.
"""

from __future__ import annotations

import json
import os
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from reports.access_control import ReportAccessController
from reports.audit import ReportAuditManager
from reports.encryption import envelope_encrypt_payload, sha256_hex
from reports.signatures import ReportSigner
from security_migrations import get_security_conn, run_security_migrations


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _secure_delete_file(path: Path) -> None:
    """Overwrite temporary plaintext file with zeros before unlinking."""
    try:
        if path.exists() and path.is_file():
            size = path.stat().st_size
            if size > 0:
                with open(path, "r+b") as fh:
                    fh.write(b"\x00" * size)
                    fh.flush()
                    os.fsync(fh.fileno())
            path.unlink(missing_ok=True)
    except Exception:
        try:
            path.unlink(missing_ok=True)
        except Exception:
            pass


def _render_pdf_bytes(report_data: Dict[str, Any]) -> bytes:
    """Render report data to PDF using ReportLab when installed, or a valid minimal PDF fallback."""
    try:
        from io import BytesIO
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

        buf = BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=letter)
        styles = getSampleStyleSheet()
        story = [
            Paragraph(f"<b>FIXMATE OFFICIAL SECURITY REPORT</b>", styles["Title"]),
            Paragraph(f"Report UID: {report_data.get('report_uid', '')}", styles["Normal"]),
            Paragraph(f"Title: {report_data.get('title', '')}", styles["Normal"]),
            Paragraph(f"Generated: {report_data.get('generated_at', '')}", styles["Normal"]),
            Spacer(1, 12),
        ]
        summary = report_data.get("summary") or {}
        story.append(Paragraph("<b>Executive Summary</b>", styles["Heading2"]))
        for k, v in summary.items():
            story.append(Paragraph(f"{k}: {v}", styles["Normal"]))
        story.append(Spacer(1, 12))

        fw = report_data.get("firewall") or {}
        story.append(Paragraph("<b>Firewall Protection Status</b>", styles["Heading2"]))
        story.append(Paragraph(f"Selected: {fw.get('selected_firewall')} | Verified State: {fw.get('verified_state')}", styles["Normal"]))
        story.append(Spacer(1, 12))

        alerts = report_data.get("dlp_alerts") or []
        story.append(Paragraph(f"<b>DLP Security Alerts ({len(alerts)})</b>", styles["Heading2"]))
        for a in alerts[:25]:
            story.append(
                Paragraph(
                    f"[{a.get('severity')}] {a.get('alert_uid')} - {a.get('application')} -> {a.get('destination')} ({a.get('data_category')}, {a.get('enforcement_status')})",
                    styles["Normal"],
                )
            )
        doc.build(story)
        return buf.getvalue()
    except Exception:
        # Pure-Python valid minimal PDF fallback (zero external dependencies)
        title = str(report_data.get("title", "FIXMATE Official Security Report")).replace("(", "[").replace(")", "]")
        uid = str(report_data.get("report_uid", ""))
        summary_str = json.dumps(report_data.get("summary", {}), ensure_ascii=True).replace("(", "[").replace(")", "]")[:180]
        stream = f"BT /F1 12 Tf 50 750 Td (FIXMATE OFFICIAL SECURITY REPORT) Tj 0 -20 Td ({title}) Tj 0 -20 Td (UID: {uid}) Tj 0 -20 Td ({summary_str}) Tj ET"
        stream_bytes = stream.encode("latin-1", errors="replace")
        pdf = (
            b"%PDF-1.4\n"
            b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
            b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n"
            b"4 0 obj << /Length " + str(len(stream_bytes)).encode("ascii") + b" >> stream\n" + stream_bytes + b"\nendstream endobj\n"
            b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n"
            b"xref\n0 6\n0000000000 65535 f \n"
            b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n0\n%%EOF\n"
        )
        return pdf


class SecurityReportGenerator:
    def __init__(
        self,
        db_path: Optional[Path | str] = None,
        archive_dir: Optional[Path | str] = None,
        keystore_dir: Optional[Path | str] = None,
    ) -> None:
        self.db_path = db_path
        run_security_migrations(self.db_path)
        base_dir = Path(__file__).resolve().parent.parent / "security_data"
        self.archive_dir = Path(archive_dir) if archive_dir else (base_dir / "encrypted_reports")
        self.archive_dir.mkdir(parents=True, exist_ok=True)
        self.signer = ReportSigner(keystore_dir=keystore_dir)
        self.access = ReportAccessController(db_path=self.db_path)
        self.audit = ReportAuditManager(db_path=self.db_path)

    def collect_report_payload(
        self,
        *,
        report_uid: str,
        title: str,
        period_start: str,
        period_end: str,
    ) -> Dict[str, Any]:
        conn = get_security_conn(self.db_path)
        try:
            fw_cfg = conn.execute("SELECT * FROM firewall_configuration WHERE id = 1").fetchone()
            fw_hist = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM firewall_status_history ORDER BY id DESC LIMIT 100"
                ).fetchall()
            ]
            transfers = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM outbound_transfers ORDER BY id DESC LIMIT 200"
                ).fetchall()
            ]
            alerts = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM dlp_alerts ORDER BY id DESC LIMIT 200"
                ).fetchall()
            ]
            policies = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, name, enabled, priority, action, min_sensitivity FROM dlp_policies ORDER BY priority ASC"
                ).fetchall()
            ]
            audit_rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, event_type, actor, target_id, success, timestamp FROM cryptographic_audit_log ORDER BY id DESC LIMIT 100"
                ).fetchall()
            ]
        finally:
            conn.close()

        unauthorized_transfers = [t for t in transfers if t.get("policy_result") != "ALLOW"]
        blocked_transfers = [t for t in transfers if t.get("action_taken") in ("BLOCKED", "BLOCKED_AND_QUARANTINED", "ADMIN_BLOCKED")]

        return {
            "report_uid": report_uid,
            "title": title,
            "generated_at": _utc_now().isoformat(),
            "period_start": period_start,
            "period_end": period_end,
            "summary": {
                "firewall_verified_state": dict(fw_cfg).get("verified_state", "UNKNOWN") if fw_cfg else "UNKNOWN",
                "firewall_events_count": len(fw_hist),
                "total_outbound_transfers": len(transfers),
                "unauthorized_transfers": len(unauthorized_transfers),
                "blocked_transfers": len(blocked_transfers),
                "total_dlp_alerts": len(alerts),
                "critical_alerts": sum(1 for a in alerts if a.get("severity") == "CRITICAL"),
                "active_dlp_policies": sum(1 for p in policies if p.get("enabled")),
                "audit_entries_included": len(audit_rows),
            },
            "firewall": dict(fw_cfg) if fw_cfg else {},
            "firewall_history": fw_hist,
            "outbound_transfers": transfers,
            "unauthorized_destinations": sorted({t.get("destination", "") for t in unauthorized_transfers if t.get("destination")}),
            "dlp_alerts": alerts,
            "dlp_policies": policies,
            "admin_audit_actions": audit_rows,
        }

    def generate_and_encrypt_report(
        self,
        *,
        title: str = "FIXMATE Official Security Report",
        report_format: str = "JSON",
        recipient_key_ids: List[str],
        period_days: int = 7,
        actor: str = "admin",
    ) -> Dict[str, Any]:
        """
        Generate a security report (JSON or PDF), envelope-encrypt it for authorized officials,
        digitally sign its manifest, securely delete temporary plaintext, and persist metadata.
        """
        fmt = (report_format or "JSON").strip().upper()
        if fmt not in ("JSON", "PDF"):
            raise ValueError("report_format must be 'JSON' or 'PDF'.")

        valid_recipients, errors = self.access.validate_recipients(recipient_key_ids)
        if errors:
            raise ValueError("Recipient validation failed: " + "; ".join(errors))
        if not valid_recipients:
            raise ValueError("At least one active authorized official key_id is required.")

        now = _utc_now()
        period_start = (now - timedelta(days=max(1, int(period_days)))).isoformat()
        period_end = now.isoformat()
        report_uid = f"FXREP-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"

        payload = self.collect_report_payload(
            report_uid=report_uid,
            title=title.strip() or "FIXMATE Official Security Report",
            period_start=period_start,
            period_end=period_end,
        )

        # Write plaintext ONLY to a secure temporary file and immediately securely delete after encryption
        tmp_path: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile(prefix="fixmate_rpt_", suffix=f".{fmt.lower()}", delete=False) as tf:
                tmp_path = Path(tf.name)
                if fmt == "PDF":
                    plaintext_bytes = _render_pdf_bytes(payload)
                else:
                    plaintext_bytes = json.dumps(payload, indent=2, ensure_ascii=True).encode("utf-8")
                tf.write(plaintext_bytes)
                tf.flush()

            encrypted_bundle = envelope_encrypt_payload(
                report_uid=report_uid,
                report_format=fmt,
                plaintext_bytes=plaintext_bytes,
                recipients=valid_recipients,
            )
        finally:
            if tmp_path is not None:
                _secure_delete_file(tmp_path)

        # Build canonical manifest and sign with Ed25519
        manifest = {
            "report_uid": report_uid,
            "title": payload["title"],
            "report_format": fmt,
            "period_start": period_start,
            "period_end": period_end,
            "encryption_algorithm": encrypted_bundle["encryption_algorithm"],
            "plaintext_sha256": encrypted_bundle["plaintext_sha256"],
            "ciphertext_sha256": encrypted_bundle["ciphertext_sha256"],
            "authorized_recipient_key_ids": sorted(encrypted_bundle["wrapped_keys"].keys()),
            "created_by": actor,
            "created_at": period_end,
        }
        sig_b64, signer_key_id, signer_pub_pem = self.signer.sign_manifest(manifest)

        # Attach signed manifest to encrypted archive file (ZERO plaintext stored)
        archive_doc = {
            **encrypted_bundle,
            "manifest": manifest,
            "signature_algorithm": "Ed25519",
            "manifest_signature_b64": sig_b64,
            "signer_key_id": signer_key_id,
            "signer_public_key_pem": signer_pub_pem,
        }
        archive_path = self.archive_dir / f"{report_uid}.fxrep.json"
        archive_path.write_text(json.dumps(archive_doc, indent=2), encoding="utf-8")

        conn = get_security_conn(self.db_path)
        try:
            cur = conn.execute(
                """
                INSERT INTO security_reports
                (report_uid, title, report_format, period_start, period_end,
                 encrypted_file_path, encryption_algorithm, signature_algorithm,
                 manifest_json, manifest_signature_b64, signer_key_id, signer_public_key_pem,
                 plaintext_sha256, ciphertext_sha256, status, created_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'Ed25519', ?, ?, ?, ?, ?, ?, 'ENCRYPTED', ?, ?)
                """,
                (
                    report_uid,
                    payload["title"],
                    fmt,
                    period_start,
                    period_end,
                    str(archive_path),
                    encrypted_bundle["encryption_algorithm"],
                    json.dumps(manifest, sort_keys=True),
                    sig_b64,
                    signer_key_id,
                    signer_pub_pem,
                    encrypted_bundle["plaintext_sha256"],
                    encrypted_bundle["ciphertext_sha256"],
                    actor,
                    period_end,
                ),
            )
            report_id = int(cur.lastrowid or 0)
            for rec in valid_recipients:
                conn.execute(
                    """
                    INSERT INTO report_recipients
                    (report_id, key_id, official_name, wrapped_dek_b64, authorized_by, authorized_at, revoked)
                    VALUES (?, ?, ?, ?, ?, ?, 0)
                    """,
                    (
                        report_id,
                        rec["key_id"],
                        rec["official_name"],
                        encrypted_bundle["wrapped_keys"][rec["key_id"]],
                        actor,
                        period_end,
                    ),
                )
            conn.commit()
        finally:
            conn.close()

        self.audit.log_report_access(
            report_id=report_id,
            report_uid=report_uid,
            action="GENERATE_AND_ENCRYPT",
            actor=actor,
            success=True,
            reason=f"Encrypted {fmt} report for {len(valid_recipients)} official(s)",
        )

        return self.get_report(report_id) or {"id": report_id, "report_uid": report_uid}

    def get_report(self, report_id: int) -> Optional[Dict[str, Any]]:
        conn = get_security_conn(self.db_path)
        try:
            row = conn.execute("SELECT * FROM security_reports WHERE id = ?", (int(report_id),)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["manifest"] = json.loads(d.pop("manifest_json") or "{}")
            recs = conn.execute(
                "SELECT key_id, official_name, authorized_by, authorized_at, revoked FROM report_recipients WHERE report_id = ?",
                (int(report_id),),
            ).fetchall()
            d["recipients"] = [{**dict(r), "revoked": bool(r["revoked"])} for r in recs]
            return d
        finally:
            conn.close()

    def list_reports(self, limit: int = 50) -> List[Dict[str, Any]]:
        conn = get_security_conn(self.db_path)
        try:
            rows = conn.execute(
                "SELECT id FROM security_reports ORDER BY id DESC LIMIT ?",
                (max(1, min(int(limit), 200)),),
            ).fetchall()
        finally:
            conn.close()
        out = []
        for r in rows:
            rep = self.get_report(r["id"])
            if rep:
                out.append(rep)
        return out

    def authorize_additional_recipient(
        self,
        *,
        report_id: int,
        new_key_id: str,
        wrapped_dek_b64: str,
        actor: str = "admin",
    ) -> Dict[str, Any]:
        """
        Add an authorized recipient to an existing encrypted report using a DEK wrapped
        in an already-authorized official's environment (FIXMATE never holds the plaintext DEK).
        """
        rep = self.get_report(report_id)
        if not rep:
            raise ValueError(f"Report ID {report_id} not found.")
        valid, errors = self.access.validate_recipients([new_key_id])
        if errors or not valid:
            raise ValueError("; ".join(errors) or "Invalid recipient key.")
        if not (wrapped_dek_b64 or "").strip():
            raise ValueError(
                "wrapped_dek_b64 is required. Because FIXMATE does not retain plaintext DEKs or official private keys, "
                "an existing authorized official must wrap the DEK for the new recipient's public key."
            )

        rec = valid[0]
        now = _utc_now().isoformat()
        conn = get_security_conn(self.db_path)
        try:
            conn.execute(
                """
                INSERT OR REPLACE INTO report_recipients
                (report_id, key_id, official_name, wrapped_dek_b64, authorized_by, authorized_at, revoked)
                VALUES (?, ?, ?, ?, ?, ?, 0)
                """,
                (report_id, rec["key_id"], rec["official_name"], wrapped_dek_b64.strip(), actor, now),
            )
            conn.commit()
        finally:
            conn.close()

        # Update encrypted bundle's wrapped_keys map and re-sign manifest
        archive_path = Path(rep["encrypted_file_path"])
        if archive_path.exists():
            bundle = json.loads(archive_path.read_text(encoding="utf-8"))
            bundle.setdefault("wrapped_keys", {})[rec["key_id"]] = wrapped_dek_b64.strip()
            manifest = bundle.get("manifest") or rep["manifest"]
            manifest["authorized_recipient_key_ids"] = sorted(bundle["wrapped_keys"].keys())
            sig_b64, signer_key_id, signer_pub_pem = self.signer.sign_manifest(manifest)
            bundle["manifest"] = manifest
            bundle["manifest_signature_b64"] = sig_b64
            bundle["signer_key_id"] = signer_key_id
            bundle["signer_public_key_pem"] = signer_pub_pem
            archive_path.write_text(json.dumps(bundle, indent=2), encoding="utf-8")

            conn = get_security_conn(self.db_path)
            try:
                conn.execute(
                    """
                    UPDATE security_reports
                    SET manifest_json = ?, manifest_signature_b64 = ?, signer_key_id = ?, signer_public_key_pem = ?
                    WHERE id = ?
                    """,
                    (json.dumps(manifest, sort_keys=True), sig_b64, signer_key_id, signer_pub_pem, report_id),
                )
                conn.commit()
            finally:
                conn.close()

        self.audit.log_report_access(
            report_id=report_id,
            report_uid=rep["report_uid"],
            action="AUTHORIZE_RECIPIENT",
            actor=actor,
            key_id=rec["key_id"],
            success=True,
            reason=f"Authorized official {rec['official_name']}",
        )
        return self.get_report(report_id) or rep
