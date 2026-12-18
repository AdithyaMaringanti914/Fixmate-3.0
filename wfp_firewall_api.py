"""
FIXMATE Unified WFP Firewall & Network Security REST API Blueprint (/api/firewall/*).

All privileged policy changes are routed through RestrictedFirewallServiceIPC
with CSRF protection, input validation, localhost/admin authorization, and audit logging.
"""

from __future__ import annotations

import os
from functools import wraps
from pathlib import Path
from typing import Optional

from flask import Blueprint, Response, jsonify, request

from vision_core.security.csrf_guard import csrf_protect
from wfp_firewall.manager import FixmateFirewallManager
from wfp_firewall.windows_service import RestrictedFirewallServiceIPC
from wfp_firewall_migrations import get_wfp_conn


def _actor() -> str:
    return (request.headers.get("X-Fixmate-Admin") or "admin").strip()[:64] or "admin"


def _local_admin_guard(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        remote = (request.remote_addr or "").strip()
        expected = (os.environ.get("FIXMATE_ADMIN_TOKEN") or "").strip()
        if expected:
            if (request.headers.get("X-Admin-Token") or "").strip() != expected and remote not in ("127.0.0.1", "::1"):
                return jsonify({"success": False, "error": "Administrator authorization required."}), 403
        elif remote and remote not in ("127.0.0.1", "::1", "localhost"):
            return jsonify({"success": False, "error": "Firewall API is restricted to localhost."}), 403
        return f(*args, **kwargs)
    return decorated


def create_wfp_firewall_blueprint(
    *,
    db_path: Optional[Path | str] = None,
    manager: Optional[FixmateFirewallManager] = None,
) -> Blueprint:
    bp = Blueprint("wfp_firewall_api", __name__)
    mgr = manager or FixmateFirewallManager(db_path=db_path)
    ipc = RestrictedFirewallServiceIPC(manager=mgr)

    def _ipc_call(command: str, payload: dict):
        env = ipc.sign_request(command, payload, actor=_actor())
        return ipc.dispatch(env)

    # 1. Overview & Status
    @bp.route("/api/firewall/status", methods=["GET"])
    @_local_admin_guard
    def fw_status():
        return jsonify({"success": True, **mgr.get_overview_status()})

    # 2. Applications
    @bp.route("/api/firewall/applications", methods=["GET"])
    @_local_admin_guard
    def fw_applications():
        refresh = request.args.get("refresh", "0").lower() in ("1", "true", "yes")
        search = request.args.get("search", "")
        policy = request.args.get("policy", "")
        running_only = request.args.get("running_only", "0").lower() in ("1", "true", "yes")
        if refresh:
            mgr.applications.refresh_running_applications(limit=120)
        apps = mgr.applications.list_applications(search=search, policy=policy, running_only=running_only)
        return jsonify({"success": True, "applications": apps})

    def _app_policy_handler(policy_name: str):
        data = request.get_json(silent=True) or {}
        try:
            res = _ipc_call(
                "set_app_policy",
                {
                    "app_name": data.get("app_name", ""),
                    "executable_path": data.get("executable_path", ""),
                    "policy": policy_name,
                    "duration_minutes": data.get("duration_minutes"),
                },
            )
            return jsonify({"success": True, **res})
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400

    @bp.route("/api/firewall/application/allow", methods=["POST"])
    @_local_admin_guard
    @csrf_protect
    def fw_app_allow():
        return _app_policy_handler("ALLOW")

    @bp.route("/api/firewall/application/block", methods=["POST"])
    @_local_admin_guard
    @csrf_protect
    def fw_app_block():
        return _app_policy_handler("BLOCK")

    @bp.route("/api/firewall/application/allow-once", methods=["POST"])
    @_local_admin_guard
    @csrf_protect
    def fw_app_allow_once():
        return _app_policy_handler("ALLOW_ONCE")

    @bp.route("/api/firewall/application/block-once", methods=["POST"])
    @_local_admin_guard
    @csrf_protect
    def fw_app_block_once():
        return _app_policy_handler("BLOCK_ONCE")

    # 3. Firewall Rules CRUD + Preview + Rollback + Export/Import
    @bp.route("/api/firewall/rules", methods=["GET"])
    @_local_admin_guard
    def fw_rules_list():
        search = request.args.get("search", "")
        direction = request.args.get("direction", "")
        action = request.args.get("action", "")
        grouped = request.args.get("group_by_app", "0").lower() in ("1", "true", "yes")
        return jsonify(
            {
                "success": True,
                "rules": mgr.rules.list_rules(search=search, direction=direction, action=action, group_by_app=grouped),
            }
        )

    @bp.route("/api/firewall/rules", methods=["POST"])
    @_local_admin_guard
    @csrf_protect
    def fw_rules_create():
        data = request.get_json(silent=True) or {}
        try:
            res = _ipc_call("create_rule", data)
            return jsonify({"success": True, **res}), 201
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400

    @bp.route("/api/firewall/rules/<int:rule_id>", methods=["PUT"])
    @_local_admin_guard
    @csrf_protect
    def fw_rules_update(rule_id: int):
        data = request.get_json(silent=True) or {}
        try:
            res = _ipc_call("update_rule", {"rule_id": rule_id, "updates": data})
            if not res.get("rule"):
                return jsonify({"success": False, "error": f"Rule {rule_id} not found."}), 404
            return jsonify({"success": True, **res})
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400

    @bp.route("/api/firewall/rules/<int:rule_id>", methods=["DELETE"])
    @_local_admin_guard
    @csrf_protect
    def fw_rules_delete(rule_id: int):
        res = _ipc_call("delete_rule", {"rule_id": rule_id})
        if not res.get("deleted"):
            return jsonify({"success": False, "error": f"FIXMATE rule {rule_id} not found."}), 404
        return jsonify({"success": True, "deleted": True})

    @bp.route("/api/firewall/rules/preview", methods=["POST"])
    @_local_admin_guard
    @csrf_protect
    def fw_rules_preview():
        data = request.get_json(silent=True) or {}
        try:
            return jsonify({"success": True, **mgr.rules.preview_rule(data)})
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400

    @bp.route("/api/firewall/rules/rollback", methods=["POST"])
    @_local_admin_guard
    @csrf_protect
    def fw_rules_rollback():
        data = request.get_json(silent=True) or {}
        res = _ipc_call("rollback_policy", {"snapshot_id": data.get("snapshot_id")})
        return jsonify(res), (200 if res.get("success") else 400)

    # 4. Connections, Events, Blocked, Allowed, History
    @bp.route("/api/firewall/connections", methods=["GET"])
    @_local_admin_guard
    def fw_connections():
        limit = int(request.args.get("limit", 100))
        persist = request.args.get("persist", "0").lower() in ("1", "true", "yes")
        return jsonify(
            {
                "success": True,
                "connections": mgr.connections.snapshot_live_connections(limit=limit, persist=persist),
                "bandwidth": mgr.connections.get_bandwidth_stats(),
            }
        )

    @bp.route("/api/firewall/events", methods=["GET"])
    @_local_admin_guard
    def fw_events():
        limit = int(request.args.get("limit", 100))
        return jsonify({"success": True, "events": mgr.connections.list_events(limit=limit)})

    @bp.route("/api/firewall/blocked", methods=["GET"])
    @_local_admin_guard
    def fw_blocked():
        limit = int(request.args.get("limit", 100))
        return jsonify({"success": True, "blocked": mgr.connections.list_events(decision="CONFIRMED_BLOCK", limit=limit)})

    @bp.route("/api/firewall/allowed", methods=["GET"])
    @_local_admin_guard
    def fw_allowed():
        limit = int(request.args.get("limit", 100))
        return jsonify({"success": True, "allowed": mgr.connections.list_events(decision="CONFIRMED_ALLOW", limit=limit)})

    @bp.route("/api/firewall/history", methods=["GET"])
    @_local_admin_guard
    def fw_history():
        limit = int(request.args.get("limit", 100))
        return jsonify({"success": True, "history": mgr.connections.get_history(limit=limit)})

    @bp.route("/api/firewall/history/export.csv", methods=["GET"])
    @_local_admin_guard
    def fw_history_csv():
        csv_text = mgr.connections.export_history_csv(limit=500)
        return Response(
            csv_text,
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=fixmate_network_history.csv"},
        )

    # 5. DNS Security & Blocklists
    @bp.route("/api/firewall/dns", methods=["GET"])
    @_local_admin_guard
    def fw_dns():
        return jsonify({"success": True, **mgr.dns.list_dns_activity(limit=100)})

    @bp.route("/api/firewall/blocklists", methods=["GET"])
    @_local_admin_guard
    def fw_blocklists_list():
        return jsonify({"success": True, "blocklists": mgr.dns.list_blocklists()})

    @bp.route("/api/firewall/blocklists", methods=["POST"])
    @_local_admin_guard
    @csrf_protect
    def fw_blocklists_upsert():
        data = request.get_json(silent=True) or {}
        try:
            res = mgr.dns.upsert_blocklist(
                name=str(data.get("name") or ""),
                category=str(data.get("category") or "tracker"),
                domains=list(data.get("domains") or []),
                description=str(data.get("description") or ""),
                enabled=bool(data.get("enabled", True)),
            )
            return jsonify({"success": True, "blocklist": res}), 201
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400

    # 6. Notifications
    @bp.route("/api/firewall/notifications", methods=["GET"])
    @_local_admin_guard
    def fw_notifications():
        status = request.args.get("status")
        return jsonify({"success": True, "notifications": mgr.notifications.list_notifications(status=status)})

    @bp.route("/api/firewall/notifications/<int:notif_id>/resolve", methods=["POST"])
    @_local_admin_guard
    @csrf_protect
    def fw_notification_resolve(notif_id: int):
        data = request.get_json(silent=True) or {}
        try:
            updated = mgr.notifications.resolve_notification(notif_id, str(data.get("action") or ""))
            if not updated:
                return jsonify({"success": False, "error": "Notification not found."}), 404
            return jsonify({"success": True, "notification": updated})
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400

    # 7. AI Security Alerts & Analysis (Recommend-only, NEVER auto-install)
    @bp.route("/api/firewall/alerts", methods=["GET"])
    @_local_admin_guard
    def fw_alerts():
        return jsonify({"success": True, "alerts": mgr.ai_security.list_alerts(limit=100)})

    @bp.route("/api/firewall/ai/analyze", methods=["POST"])
    @_local_admin_guard
    @csrf_protect
    def fw_ai_analyze():
        conns = mgr.connections.snapshot_live_connections(limit=80, persist=False)
        dns_info = mgr.dns.list_dns_activity(limit=50)
        blocked = mgr.connections.list_events(decision="CONFIRMED_BLOCK", limit=100)
        findings = mgr.ai_security.analyze_network_snapshot(
            connections=conns,
            dns_activity=dns_info.get("dns_activity", []),
            blocked_events=blocked,
        )
        return jsonify(
            {
                "success": True,
                "findings": findings,
                "auto_installed": False,
                "note": "AI recommendations require explicit user approval before any firewall rule is installed.",
            }
        )

    # 8. Emergency Disable & Settings
    @bp.route("/api/firewall/emergency-disable", methods=["POST"])
    @_local_admin_guard
    @csrf_protect
    def fw_emergency_disable():
        return jsonify(_ipc_call("emergency_disable", {}))

    @bp.route("/api/firewall/settings", methods=["GET"])
    @_local_admin_guard
    def fw_settings_get():
        conn = get_wfp_conn(mgr.db_path)
        try:
            row = conn.execute("SELECT * FROM wfp_firewall_settings WHERE id = 1").fetchone()
            return jsonify({"success": True, "settings": dict(row) if row else {}})
        finally:
            conn.close()

    return bp
