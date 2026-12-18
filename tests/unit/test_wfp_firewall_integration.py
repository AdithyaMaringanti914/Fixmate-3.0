"""
Comprehensive automated tests for FIXMATE Unified WFP Firewall & Network Security Integration.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from flask import Flask

from vision_core.security.csrf_guard import generate_csrf_token
from wfp_firewall.manager import FixmateFirewallManager
from wfp_firewall.native_bridge import NativeWFPBridge
from wfp_firewall.windows_service import RestrictedFirewallServiceIPC
from wfp_firewall_api import create_wfp_firewall_blueprint
from wfp_firewall_migrations import get_wfp_conn


def test_native_wfp_bridge_readonly_and_app_id():
    bridge = NativeWFPBridge()
    info = bridge.inspect_engine()
    assert info["provider_guid"] == "{F1A7E001-4B8C-4D2E-9A11-7C3E8B5F0101}"
    assert info["sublayer_guid"] == "{F1A7E002-4B8C-4D2E-9A11-7C3E8B5F0102}"
    assert info["backend"] in ("native_fixmate_wfp_dll", "direct_windows_fwpuclnt")

    # Verify real Windows FwpmGetAppIdFromFileName0 resolution on a standard system binary
    notepad = Path(r"C:\Windows\System32\notepad.exe")
    if notepad.exists():
        res = bridge.resolve_app_id(str(notepad))
        assert res["resolved"] is True
        assert res["method"] == "FwpmGetAppIdFromFileName0"


def test_application_manager_identity_and_essential_protection(tmp_path):
    mgr = FixmateFirewallManager(db_path=tmp_path / "app_test.db")

    # Rejects empty executable path (cannot rely on process name alone)
    with pytest.raises(ValueError, match="executable_path is required"):
        mgr.applications.set_application_policy(app_name="demo.exe", executable_path="", policy="BLOCK")

    # Protects essential Windows networking services from accidental blocking
    with pytest.raises(ValueError, match="essential Windows"):
        mgr.applications.set_application_policy(
            app_name="svchost.exe",
            executable_path=r"C:\Windows\System32\svchost.exe",
            policy="BLOCK",
        )

    # Normal application allow-once / block policies succeed
    res = mgr.applications.set_application_policy(
        app_name="example.exe",
        executable_path=r"C:\Apps\example.exe",
        policy="ALLOW_ONCE",
        duration_minutes=10,
    )
    assert res["policy"] == "ALLOW_ONCE"
    assert res["temporary_until"] != ""


def test_rule_engine_ipv4_ipv6_conflicts_preview_rollback_and_export(tmp_path):
    mgr = FixmateFirewallManager(db_path=tmp_path / "rules_test.db")

    # Create IPv4 TCP Outbound ALLOW rule
    r1 = mgr.rules.create_rule(
        {
            "rule_name": "Allow Example HTTPS IPv4",
            "application": "example.exe",
            "executable_path": r"C:\Apps\example.exe",
            "direction": "OUTBOUND",
            "protocol": "TCP",
            "address_family": "IPV4",
            "remote_address": "203.0.113.10",
            "remote_port": 443,
            "action": "ALLOW",
        }
    )
    assert r1["rule"]["session_mode"] == "DYNAMIC"
    assert r1["conflicts"] == []

    # Preview conflicting BLOCK rule on same target
    prev = mgr.rules.preview_rule(
        {
            "rule_name": "Block Example HTTPS IPv4",
            "application": "example.exe",
            "executable_path": r"C:\Apps\example.exe",
            "direction": "OUTBOUND",
            "protocol": "TCP",
            "address_family": "IPV4",
            "remote_address": "203.0.113.10",
            "remote_port": 443,
            "action": "BLOCK",
        }
    )
    assert prev["has_conflicts"] is True
    assert len(prev["conflicts"]) == 1

    # Create IPv6 UDP Inbound rule
    r2 = mgr.rules.create_rule(
        {
            "rule_name": "Block Inbound IPv6 UDP",
            "direction": "INBOUND",
            "protocol": "UDP",
            "address_family": "IPV6",
            "remote_address": "2001:db8::1",
            "local_port": 5353,
            "action": "BLOCK",
        }
    )
    assert r2["rule"]["address_family"] == "IPV6"
    assert len(mgr.rules.list_rules()) == 2

    # Rollback restores state before r2 (1 rule)
    rb = mgr.rules.rollback_to_snapshot()
    assert rb["success"] is True
    assert rb["restored_rule_count"] == 1

    # Export JSON
    exported = mgr.rules.export_policy_json()
    assert exported["schema"] == "fixmate.wfp_policy.v1"
    assert len(exported["rules"]) == 1


def test_monitoring_dns_notifications_ai_and_ipc_security(tmp_path):
    db_path = tmp_path / "full_test.db"
    mgr = FixmateFirewallManager(db_path=db_path)

    # 1. Connections are OBSERVED_ONLY (never invent allow/block)
    conns = mgr.connections.snapshot_live_connections(limit=10, persist=True)
    for c in conns:
        assert c["observed_decision"] == "OBSERVED_ONLY"
        assert c["event_source"] == "connection_inventory"

    # Explicit WFP confirmed block events
    for _ in range(3):
        mgr.connections.record_filtering_event(
            event_type="WFP_ALE_AUTH_CONNECT",
            decision="CONFIRMED_BLOCK",
            decision_confirmed=True,
            application="suspicious_app.exe",
            remote_ip="198.51.100.7",
            remote_port=4444,
        )
    assert len(mgr.connections.list_events(decision="CONFIRMED_BLOCK")) == 3

    # 2. DNS privacy & tracker/malware intelligence
    dns_res = mgr.dns.record_dns_observation(
        domain="c2-beacon.example.invalid",
        resolved_ips=["198.51.100.7"],
        application="suspicious_app.exe",
    )
    assert dns_res["category"] == "MALWARE"
    dns_view = mgr.dns.list_dns_activity()
    assert dns_view["doh_dot_preferences"]["system_dns_modified"] is False
    assert "observational only" in dns_view["correlation_limitation"].lower()

    # 3. Notifications with safe timeout fallback
    notif = mgr.notifications.create_notification(
        application="svchost.exe",
        executable_path=r"C:\Windows\System32\svchost.exe",
        destination_ip="203.0.113.10",
        destination_port=443,
        fallback_action="BLOCK_ONCE",  # Must be overridden to ALLOW_ONCE for essential Windows app!
        timeout_seconds=5,
    )
    assert notif["fallback_action"] == "ALLOW_ONCE"

    # Force expiry and verify automatic safe fallback
    conn = get_wfp_conn(db_path)
    try:
        past = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
        conn.execute("UPDATE wfp_notifications SET expires_at = ? WHERE id = ?", (past, notif["id"]))
        conn.commit()
    finally:
        conn.close()
    assert mgr.notifications.apply_timeouts() == 1

    # 4. AI Security Intelligence (recommend-only, never auto-install)
    findings = mgr.ai_security.analyze_network_snapshot(
        connections=[{"application": "suspicious_app.exe", "pid": 9999, "remote_ip": "198.51.100.7", "remote_port": 4444, "protocol": "TCP"}],
        dns_activity=dns_view["dns_activity"],
        blocked_events=mgr.connections.list_events(decision="CONFIRMED_BLOCK"),
    )
    assert len(findings) >= 2
    assert all(f["auto_installed"] is False for f in findings)
    assert all(f["approval_status"] == "AWAITING_USER_APPROVAL" for f in findings)

    # 5. Restricted IPC rejects forged signature & non-allowlisted command
    ipc = RestrictedFirewallServiceIPC(manager=mgr, shared_secret="unit-test-secret")
    with pytest.raises(PermissionError):
        ipc.dispatch({"command": "emergency_disable", "payload": {}, "actor": "attacker", "hmac_sha256": "deadbeef"})
    bad_env = ipc.sign_request("raw_shell_exec", {"cmd": "whoami"})
    with pytest.raises(ValueError, match="not in the restricted service allowlist"):
        ipc.dispatch(bad_env)


def test_wfp_firewall_flask_api_endpoints(tmp_path):
    db_path = tmp_path / "flask_wfp_test.db"
    test_app = Flask(__name__)
    test_app.secret_key = "test-wfp-secret"

    @test_app.route("/csrf")
    def get_csrf():
        return {"token": generate_csrf_token()}

    test_app.register_blueprint(create_wfp_firewall_blueprint(db_path=db_path))
    client = test_app.test_client()

    # CSRF check
    assert client.post("/api/firewall/rules", json={"rule_name": "NoCSRF"}).status_code == 403

    csrf = client.get("/csrf").get_json()["token"]
    headers = {"X-CSRF-Token": csrf}

    # Verify all core GET endpoints
    for ep in [
        "/api/firewall/status",
        "/api/firewall/applications",
        "/api/firewall/rules",
        "/api/firewall/connections",
        "/api/firewall/events",
        "/api/firewall/blocked",
        "/api/firewall/allowed",
        "/api/firewall/dns",
        "/api/firewall/alerts",
        "/api/firewall/notifications",
        "/api/firewall/blocklists",
        "/api/firewall/history",
        "/api/firewall/settings",
    ]:
        r = client.get(ep)
        assert r.status_code == 200, f"{ep} returned {r.status_code}"

    # Create, update, delete rule via REST API
    r_create = client.post(
        "/api/firewall/rules",
        headers=headers,
        json={"rule_name": "API Test Rule", "direction": "OUTBOUND", "protocol": "TCP", "remote_port": 443, "action": "ALLOW"},
    )
    assert r_create.status_code == 201
    rid = r_create.get_json()["rule"]["id"]

    assert client.put(f"/api/firewall/rules/{rid}", headers=headers, json={"enabled": False}).status_code == 200
    assert client.delete(f"/api/firewall/rules/{rid}", headers=headers).status_code == 200

    # Emergency disable
    r_em = client.post("/api/firewall/emergency-disable", headers=headers, json={})
    assert r_em.status_code == 200
    assert r_em.get_json()["emergency_disabled"] is True
    assert r_em.get_json()["windows_defender_untouched"] is True
