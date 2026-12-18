"""
FIXMATE Admin Security Platform — Flask REST API Blueprint.

Exposes:
- Firewall Control: /api/admin/firewall/*
- Data Loss Prevention: /api/admin/dlp/*
- Encrypted Security Reports: /api/admin/reports/*
- Official Public Key Management: /api/admin/keys/*

Security Controls:
- CSRF protection (@csrf_protect) on all state-changing endpoints
- Localhost-bound admin guard (or optional ADMIN_API_TOKEN header)
- Strict input validation
- No unrestricted filesystem or shell operations
- Hash-chained administrator audit logging
"""

from __future__ import annotations

import json
import os
from functools import wraps
from pathlib import Path
from typing import Any, Dict, Optional

from flask import Blueprint, Response, jsonify, request

from dlp.engine import DLPEngine
from dlp.models import OutboundTransferEvent
from firewall.controller import FirewallController
from reports.audit import ReportAuditManager
from reports.generator import SecurityReportGenerator
from reports.key_manager import OfficialKeyManager
from reports.verification import ReportVerifier
from vision_core.security.csrf_guard import csrf_protect


def _get_actor() -> str:
    return (request.headers.get("X-Fixmate-Admin") or "admin").strip()[:64] or "admin"


def admin_access_required(f):
    """
    Restrict admin security endpoints to local loopback callers (or valid FIXMATE_ADMIN_TOKEN
    when remote admin access is explicitly configured).
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        remote = (request.remote_addr or "").strip()
        expected_token = (os.environ.get("FIXMATE_ADMIN_TOKEN") or "").strip()
        if expected_token:
            provided = (request.headers.get("X-Admin-Token") or "").strip()
            if provided != expected_token and remote not in ("127.0.0.1", "::1"):
                return jsonify({"success": False, "error": "Administrator authorization required."}), 403
        else:
            if remote and remote not in ("127.0.0.1", "::1", "localhost"):
                return jsonify({"success": False, "error": "Admin security API is restricted to localhost."}), 403
        return f(*args, **kwargs)
    return decorated


def create_admin_security_blueprint(
    *,
    db_path: Optional[Path | str] = None,
    firewall_controller: Optional[FirewallController] = None,
    dlp_engine: Optional[DLPEngine] = None,
    report_generator: Optional[SecurityReportGenerator] = None,
    key_manager: Optional[OfficialKeyManager] = None,
    report_verifier: Optional[ReportVerifier] = None,
) -> Blueprint:
    bp = Blueprint("admin_security", __name__)

    fw = firewall_controller or FirewallController(db_path=db_path)
    dlp = dlp_engine or DLPEngine(db_path=db_path)
    keys = key_manager or OfficialKeyManager(db_path=db_path)
    reports = report_generator or SecurityReportGenerator(db_path=db_path)
    verifier = report_verifier or ReportVerifier(db_path=db_path)
    audit_mgr = ReportAuditManager(db_path=db_path)

    # ==========================================================
    # 1. FIREWALL ENDPOINTS
    # ==========================================================

    @bp.route("/api/admin/firewall/status", methods=["GET"])
    @admin_access_required
    def firewall_status():
        return jsonify({"success": True, **fw.get_status()})

    @bp.route("/api/admin/firewall/health", methods=["GET"])
    @admin_access_required
    def firewall_health():
        return jsonify({"success": True, **fw.get_health()})

    @bp.route("/api/admin/firewall/toggle", methods=["POST"])
    @admin_access_required
    @csrf_protect
    def firewall_toggle():
        data = request.get_json(silent=True) or {}
        if "enabled" not in data:
            return jsonify({"success": False, "error": "Boolean field 'enabled' is required."}), 400
        enabled = bool(data.get("enabled"))
        selected = data.get("selected_firewall")
        exe_path = data.get("executable_path")
        try:
            res = fw.toggle(
                enabled=enabled,
                actor=_get_actor(),
                selected_firewall=selected,
                executable_path=exe_path,
            )
            dlp.audit.log(
                event_type="FIREWALL_TOGGLE",
                actor=_get_actor(),
                target_id=res["status"]["selected_firewall"],
                success=res["state_verified"],
                details={
                    "requested": res["requested_state"],
                    "verified": res["verified_state"],
                    "warnings": res["warnings"],
                },
            )
            return jsonify(res), 200
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400

    @bp.route("/api/admin/firewall/launch-native", methods=["POST"])
    @admin_access_required
    @csrf_protect
    def firewall_launch_native():
        res = fw.launch_native_interface()
        return jsonify(res), (200 if res.get("success") else 400)

    # ==========================================================
    # 2. DLP ENDPOINTS
    # ==========================================================

    @bp.route("/api/admin/dlp/status", methods=["GET"])
    @admin_access_required
    def dlp_status():
        return jsonify({"success": True, **dlp.get_status()})

    @bp.route("/api/admin/dlp/alerts", methods=["GET"])
    @admin_access_required
    def dlp_alerts():
        severity = request.args.get("severity")
        status = request.args.get("status")
        limit = int(request.args.get("limit", 100))
        return jsonify({"success": True, "alerts": dlp.alerts.list_alerts(severity=severity, status=status, limit=limit)})

    @bp.route("/api/admin/dlp/alerts/export.csv", methods=["GET"])
    @admin_access_required
    def dlp_alerts_export_csv():
        csv_text = dlp.alerts.export_csv(limit=500)
        dlp.audit.log(event_type="DLP_ALERTS_EXPORTED_CSV", actor=_get_actor(), target_id="alerts", success=True)
        return Response(
            csv_text,
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=fixmate_dlp_alerts.csv"},
        )

    @bp.route("/api/admin/dlp/alerts/<int:alert_id>/acknowledge", methods=["POST"])
    @admin_access_required
    @csrf_protect
    def dlp_alert_acknowledge(alert_id: int):
        data = request.get_json(silent=True) or {}
        notes = str(data.get("notes", ""))
        assigned_to = str(data.get("assigned_to", ""))
        is_fp = bool(data.get("is_false_positive", False))
        updated = dlp.alerts.acknowledge_alert(
            alert_id,
            actor=_get_actor(),
            notes=notes,
            assigned_to=assigned_to,
            is_false_positive=is_fp,
        )
        if not updated:
            return jsonify({"success": False, "error": f"Alert {alert_id} not found."}), 404
        dlp.audit.log(
            event_type="DLP_ALERT_ACKNOWLEDGED",
            actor=_get_actor(),
            target_id=str(alert_id),
            success=True,
            details={"is_false_positive": is_fp, "assigned_to": assigned_to},
        )
        return jsonify({"success": True, "alert": updated})

    @bp.route("/api/admin/dlp/transfers", methods=["GET"])
    @admin_access_required
    def dlp_transfers():
        policy_result = request.args.get("policy_result")
        limit = int(request.args.get("limit", 100))
        return jsonify({"success": True, "transfers": dlp.list_transfers(limit=limit, policy_result=policy_result)})

    @bp.route("/api/admin/dlp/transfers/<int:transfer_id>/approve", methods=["POST"])
    @admin_access_required
    @csrf_protect
    def dlp_transfer_approve(transfer_id: int):
        data = request.get_json(silent=True) or {}
        reason = str(data.get("reason", ""))[:500]
        updated = dlp.approve_transfer(transfer_id, actor=_get_actor(), reason=reason)
        if not updated:
            return jsonify({"success": False, "error": f"Transfer {transfer_id} not found."}), 404
        return jsonify({"success": True, "transfer": updated})

    @bp.route("/api/admin/dlp/transfers/<int:transfer_id>/block", methods=["POST"])
    @admin_access_required
    @csrf_protect
    def dlp_transfer_block(transfer_id: int):
        data = request.get_json(silent=True) or {}
        reason = str(data.get("reason", ""))[:500]
        updated = dlp.block_transfer(transfer_id, actor=_get_actor(), reason=reason)
        if not updated:
            return jsonify({"success": False, "error": f"Transfer {transfer_id} not found."}), 404
        return jsonify({"success": True, "transfer": updated})

    @bp.route("/api/admin/dlp/policies", methods=["GET"])
    @admin_access_required
    def dlp_policies_list():
        return jsonify(
            {
                "success": True,
                "policies": dlp.policies.list_policies(include_disabled=True),
                "authorized_destinations": dlp.policies.list_authorized_destinations(),
            }
        )

    @bp.route("/api/admin/dlp/policies", methods=["POST"])
    @admin_access_required
    @csrf_protect
    def dlp_policies_create():
        data = request.get_json(silent=True) or {}
        try:
            policy = dlp.policies.create_or_update_policy(data)
            dlp.audit.log(
                event_type="DLP_POLICY_SAVED",
                actor=_get_actor(),
                target_id=str(policy.get("id", "")),
                success=True,
                details={"name": policy.get("name"), "action": policy.get("action")},
            )
            return jsonify({"success": True, "policy": policy}), 201
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400

    @bp.route("/api/admin/dlp/inspect", methods=["POST"])
    @admin_access_required
    @csrf_protect
    def dlp_inspect_transfer():
        """Locally inspect a synthetic/endpoint transfer payload (never reads arbitrary server files)."""
        data = request.get_json(silent=True) or {}
        application = str(data.get("application", "")).strip()
        destination = str(data.get("destination", "")).strip()
        channel = str(data.get("channel", "browser_upload")).strip()
        if not application or not destination:
            return jsonify({"success": False, "error": "'application' and 'destination' are required."}), 400

        event = OutboundTransferEvent(
            application=application[:120],
            destination=destination[:255],
            channel=channel[:64],
            user_account=str(data.get("user_account") or _get_actor())[:120],
            source_identifier=str(data.get("source_identifier") or "submitted_payload")[:200],
            estimated_bytes=max(0, int(data.get("estimated_bytes") or 0)),
            observation_basis=str(data.get("observation_basis") or "observed"),
            content_sample=str(data.get("content_sample") or "")[:50000],
            explicit_sensitivity=data.get("explicit_sensitivity"),
            metadata={"inline_enforcement_supported": bool(data.get("inline_enforcement_supported", False))},
        )
        result = dlp.inspect_and_evaluate(event, enforce_block=True)
        return jsonify({"success": True, **result})

    # ==========================================================
    # 3. ENCRYPTED REPORTS ENDPOINTS
    # ==========================================================

    @bp.route("/api/admin/reports", methods=["GET"])
    @admin_access_required
    def reports_list():
        limit = int(request.args.get("limit", 50))
        return jsonify(
            {
                "success": True,
                "reports": reports.list_reports(limit=limit),
                "access_history": audit_mgr.get_access_history(limit=50),
            }
        )

    @bp.route("/api/admin/reports/generate", methods=["POST"])
    @bp.route("/api/admin/reports/encrypt", methods=["POST"])
    @admin_access_required
    @csrf_protect
    def reports_generate_and_encrypt():
        """
        Generate AND immediately envelope-encrypt an official security report.
        Plaintext reports are NEVER stored in the permanent archive.
        """
        data = request.get_json(silent=True) or {}
        title = str(data.get("title") or "FIXMATE Official Security Report").strip()[:200]
        report_format = str(data.get("report_format") or "JSON").strip().upper()
        recipient_key_ids = data.get("recipient_key_ids") or []
        period_days = int(data.get("period_days") or 7)

        if not isinstance(recipient_key_ids, list) or not recipient_key_ids:
            return jsonify(
                {
                    "success": False,
                    "error": "recipient_key_ids (non-empty list of active official public key IDs) is required.",
                }
            ), 400

        try:
            rep = reports.generate_and_encrypt_report(
                title=title,
                report_format=report_format,
                recipient_key_ids=[str(k) for k in recipient_key_ids],
                period_days=period_days,
                actor=_get_actor(),
            )
            return jsonify({"success": True, "report": rep}), 201
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400

    @bp.route("/api/admin/reports/<int:report_id>/verify", methods=["GET"])
    @admin_access_required
    def reports_verify(report_id: int):
        res = verifier.verify_report(report_id, actor=_get_actor())
        status_code = 200 if "error" not in res else 404
        return jsonify({"success": res.get("verified", False), **res}), status_code

    @bp.route("/api/admin/reports/<int:report_id>/authorize-recipient", methods=["POST"])
    @admin_access_required
    @csrf_protect
    def reports_authorize_recipient(report_id: int):
        data = request.get_json(silent=True) or {}
        key_id = str(data.get("key_id") or "").strip()
        wrapped_dek_b64 = str(data.get("wrapped_dek_b64") or "").strip()
        if not key_id:
            return jsonify({"success": False, "error": "'key_id' is required."}), 400
        try:
            rep = reports.authorize_additional_recipient(
                report_id=report_id,
                new_key_id=key_id,
                wrapped_dek_b64=wrapped_dek_b64,
                actor=_get_actor(),
            )
            return jsonify({"success": True, "report": rep})
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400

    @bp.route("/api/admin/reports/<int:report_id>/download", methods=["GET"])
    @admin_access_required
    def reports_download_encrypted(report_id: int):
        rep = reports.get_report(report_id)
        if not rep:
            return jsonify({"success": False, "error": "Report not found."}), 404
        enc_path = Path(rep.get("encrypted_file_path") or "")
        if not enc_path.exists():
            return jsonify({"success": False, "error": "Encrypted archive missing on disk."}), 404
        audit_mgr.log_report_access(
            report_id=rep["id"],
            report_uid=rep["report_uid"],
            action="DOWNLOAD_ENCRYPTED_ARCHIVE",
            actor=_get_actor(),
            success=True,
            client_ip=request.remote_addr or "",
        )
        return Response(
            enc_path.read_text(encoding="utf-8"),
            mimetype="application/json",
            headers={"Content-Disposition": f"attachment; filename={rep['report_uid']}.fxrep.json"},
        )

    # ==========================================================
    # 4. OFFICIAL KEY MANAGEMENT ENDPOINTS
    # ==========================================================

    @bp.route("/api/admin/keys", methods=["GET"])
    @admin_access_required
    def keys_list():
        return jsonify({"success": True, "keys": keys.list_keys(include_revoked=True)})

    @bp.route("/api/admin/keys/register-public", methods=["POST"])
    @admin_access_required
    @csrf_protect
    def keys_register_public():
        data = request.get_json(silent=True) or {}
        try:
            rec = keys.register_public_key(
                official_name=str(data.get("official_name") or ""),
                official_email=str(data.get("official_email") or ""),
                public_key_pem=str(data.get("public_key_pem") or ""),
                official_role=str(data.get("official_role") or "Security Official"),
                permissions=data.get("permissions"),
                expires_in_days=int(data.get("expires_in_days") or 365),
                actor=_get_actor(),
            )
            return jsonify({"success": True, "key": rec}), 201
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400
        except Exception as exc:
            return jsonify({"success": False, "error": f"Failed to register key: {exc}"}), 400

    @bp.route("/api/admin/keys/revoke", methods=["POST"])
    @admin_access_required
    @csrf_protect
    def keys_revoke():
        data = request.get_json(silent=True) or {}
        key_id = str(data.get("key_id") or "").strip()
        reason = str(data.get("reason") or "Revoked by administrator").strip()
        if not key_id:
            return jsonify({"success": False, "error": "'key_id' is required."}), 400
        rec = keys.revoke_key(key_id, reason=reason, actor=_get_actor())
        if not rec:
            return jsonify({"success": False, "error": f"Key '{key_id}' not found."}), 404
        return jsonify({"success": True, "key": rec})

    @bp.route("/api/admin/keys/rotate", methods=["POST"])
    @admin_access_required
    @csrf_protect
    def keys_rotate():
        data = request.get_json(silent=True) or {}
        old_key_id = str(data.get("key_id") or "").strip()
        new_pem = str(data.get("new_public_key_pem") or "").strip()
        expires_in_days = int(data.get("expires_in_days") or 365)
        if not old_key_id or not new_pem:
            return jsonify({"success": False, "error": "'key_id' and 'new_public_key_pem' are required."}), 400
        try:
            new_rec = keys.rotate_key(old_key_id, new_pem, expires_in_days=expires_in_days, actor=_get_actor())
            return jsonify({"success": True, "key": new_rec}), 201
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400

    @bp.route("/api/admin/keys/audit", methods=["GET"])
    @admin_access_required
    def keys_audit():
        limit = int(request.args.get("limit", 100))
        return jsonify(
            {
                "success": True,
                "audit_log": audit_mgr.get_crypto_audit_logs(limit=limit),
                "access_history": audit_mgr.get_access_history(limit=limit),
                "chain_integrity": audit_mgr.verify_audit_integrity(),
            }
        )

    return bp
