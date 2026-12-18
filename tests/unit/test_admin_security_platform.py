"""
Comprehensive automated tests for the FIXMATE Admin Security Platform:
1. External Firewall Protection Toggle (launch, shutdown, crash, restart, Defender coexistence, limitations)
2. Data Loss Prevention (local classification, authorized/unauthorized transfers, enforcement verification, alerts, false positives)
3. Encrypted Official Security Reports (JSON/PDF, AES-256-GCM + RSA-OAEP envelope encryption, Ed25519 signatures, tamper detection)
4. Official Key Management (public-key only, private-key rejection, revocation, rotation, audit chain integrity)
5. Flask Admin Security API + CSRF protection + Dashboard integration

All tests use synthetic test data and isolated temporary SQLite databases.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from flask import Flask

from admin_security_api import create_admin_security_blueprint
from dlp.engine import DLPEngine
from dlp.models import OutboundTransferEvent
from firewall.controller import FirewallController
from reports.encryption import envelope_decrypt_payload
from reports.generator import SecurityReportGenerator
from reports.key_manager import OfficialKeyManager
from reports.verification import ReportVerifier
from security_migrations import get_security_conn
from vision_core.security.csrf_guard import generate_csrf_token


def _generate_rsa_keypair():
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv_pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    pub_pem = priv.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    return priv_pem, pub_pem


# ==============================================================================
# 1. FIREWALL PROTECTION TOGGLE TESTS
# ==============================================================================

def test_firewall_launch_shutdown_crash_restart_and_defender_coexistence(tmp_path):
    db_path = tmp_path / "fw_test.db"
    state = {"running": False, "defender_on": True}

    def inspect_proc(names):
        return {"running": state["running"], "count": 1 if state["running"] else 0, "processes": [{"name": names[0]}] if state["running"] else []}

    def inspect_svc(names):
        return {"applicable": bool(names), "running": state["running"], "services": []}

    def check_def():
        return {
            "available": True,
            "any_profile_on": state["defender_on"],
            "all_profiles_on": state["defender_on"],
            "profiles": {"domain": "ON" if state["defender_on"] else "OFF", "private": "ON" if state["defender_on"] else "OFF", "public": "ON" if state["defender_on"] else "OFF"},
        }

    def start_fn(spec, exe):
        state["running"] = True
        return {"requested": True, "supported": True, "method": "mock_start"}

    def stop_fn(spec, exe):
        if not spec.supports_programmatic_off:
            return {"requested": False, "supported": False, "message": spec.limitation_note}
        state["running"] = False
        return {"requested": True, "supported": True, "method": "mock_stop"}

    fw = FirewallController(
        db_path=db_path,
        process_inspector=inspect_proc,
        service_inspector=inspect_svc,
        defender_checker=check_def,
        start_handler=start_fn,
        stop_handler=stop_fn,
        executable_finder=lambda spec, custom: r"C:\Program Files\simplewall\simplewall.exe",
    )

    # 1. Toggle ON -> verified ON
    res_on = fw.toggle(enabled=True, actor="admin", selected_firewall="simplewall")
    assert res_on["state_verified"] is True
    assert res_on["verified_state"] == "ON"
    assert res_on["preserved_controls"]["windows_defender_untouched"] is True

    # 2. Simulate external firewall crash while desired state is ON
    state["running"] = False
    crash_health = fw.get_health()
    assert crash_health["verified_state"] == "OFF"
    assert crash_health["desired_state"] == "ON"
    assert any("possible crash" in w.lower() for w in crash_health["warnings"])

    # 3. Restart (toggle ON again) -> verified ON
    res_restart = fw.toggle(enabled=True, actor="admin")
    assert res_restart["verified_state"] == "ON"
    assert res_restart["state_verified"] is True

    # 4. Controlled shutdown with Defender OFF -> warns host is unprotected, preserves DLP & audit
    state["defender_on"] = False
    res_off = fw.toggle(enabled=False, actor="admin")
    assert res_off["verified_state"] == "OFF"
    assert res_off["preserved_controls"]["dlp_monitoring"] is True
    assert res_off["preserved_controls"]["audit_logging"] is True
    assert any("without active firewall protection" in w.lower() for w in res_off["warnings"])

    # 5. CyberWall unsupported programmatic OFF -> refuses force-kill, reports verified ON honestly
    state["running"] = True
    res_cw_off = fw.toggle(enabled=False, actor="admin", selected_firewall="cyberwall")
    assert res_cw_off["state_verified"] is False
    assert res_cw_off["verified_state"] == "ON"
    assert res_cw_off["control_result"]["supported"] is False


# ==============================================================================
# 2. DLP CLASSIFICATION, POLICY ENGINE, ENFORCEMENT & ALERTS TESTS
# ==============================================================================

def test_dlp_classification_authorized_unauthorized_quarantine_and_false_positives(tmp_path):
    db_path = tmp_path / "dlp_test.db"
    q_dir = tmp_path / "quarantine"
    dlp = DLPEngine(db_path=db_path, quarantine_dir=q_dir)

    # 1. Approved business document sent to approved company storage -> ALLOW
    res_allow = dlp.inspect_and_evaluate(
        OutboundTransferEvent(
            application="msedge.exe",
            destination="corp-storage.internal",
            channel="browser_upload",
            source_identifier="q4_summary_confidential.txt",
            content_sample="Company Confidential: Quarterly earnings summary for internal leadership.",
        )
    )
    assert res_allow["decision"]["outcome"] == "ALLOW"
    assert res_allow["action_taken"] == "ALLOWED"
    assert res_allow["alert"] is None
    assert res_allow["classification"]["metadata"]["external_ai_used"] is False

    # 2. Sensitive contract sent to unfamiliar destination -> REQUIRE_ADMIN_APPROVAL + Alert
    res_approval = dlp.inspect_and_evaluate(
        OutboundTransferEvent(
            application="chrome.exe",
            destination="untrusted-upload.example",
            channel="browser_upload",
            source_identifier="vendor_nda_contract.docx",
            content_sample="Non-Disclosure Agreement and Master Services Agreement between Acme Corp and Partner.",
        )
    )
    assert res_approval["decision"]["outcome"] == "REQUIRE_ADMIN_APPROVAL"
    assert res_approval["approval_status"] == "PENDING"
    assert res_approval["alert"] is not None

    # Admin approves transfer
    approved = dlp.approve_transfer(res_approval["transfer_id"], actor="sec_admin", reason="Verified legal share")
    assert approved["approval_status"] == "APPROVED"

    # 3. Synthetic credentials in unauthorized transfer WITHOUT inline enforcement -> honest ALERTED_BLOCK_UNSUPPORTED
    synthetic_secret = "AKIA" + "IOSFODNN7EXAMPLE"
    res_cred_no_enforce = dlp.inspect_and_evaluate(
        OutboundTransferEvent(
            application="chrome.exe",
            destination="public-paste.example",
            channel="browser_upload",
            source_identifier="keys.txt",
            content_sample=f"aws_access_key = {synthetic_secret}",
        )
    )
    assert res_cred_no_enforce["decision"]["outcome"] == "BLOCK"
    assert res_cred_no_enforce["enforcement_confirmed"] is False
    assert res_cred_no_enforce["action_taken"] == "ALERTED_BLOCK_UNSUPPORTED"
    # Verify secret is REDACTED in alert evidence
    assert synthetic_secret not in res_cred_no_enforce["alert"]["redacted_evidence"]

    # 4. Synthetic credentials in a local file -> BLOCKED_AND_QUARANTINED (verified enforcement!)
    leak_file = tmp_path / "synthetic_creds.env"
    leak_file.write_text(f"API_KEY={synthetic_secret}\nPASSWORD=SyntheticTestPass123!\n", encoding="utf-8")
    res_quarantine = dlp.inspect_and_evaluate(
        OutboundTransferEvent(
            application="explorer.exe",
            destination="USB_DRIVE_E",
            channel="removable_media",
            file_path=str(leak_file),
            source_identifier=leak_file.name,
        )
    )
    assert res_quarantine["decision"]["outcome"] == "BLOCK"
    assert res_quarantine["enforcement_confirmed"] is True
    assert res_quarantine["action_taken"] == "BLOCKED_AND_QUARANTINED"
    assert not leak_file.exists()

    # 5. Large unexpected outbound transfer -> ALERT
    res_large = dlp.inspect_and_evaluate(
        OutboundTransferEvent(
            application="rclone.exe",
            destination="unknown-bucket.example",
            channel="cloud_sync",
            source_identifier="archive.bin",
            estimated_bytes=50 * 1024 * 1024,
            content_sample="ordinary binary metadata",
        )
    )
    assert res_large["decision"]["outcome"] == "ALERT"

    # 6. False positive acknowledgement & CSV export
    alert_id = res_large["alert"]["id"]
    acked = dlp.alerts.acknowledge_alert(alert_id, actor="sec_admin", notes="Authorized backup", is_false_positive=True)
    assert acked["status"] == "FALSE_POSITIVE"
    assert acked["is_false_positive"] is True
    csv_data = dlp.alerts.export_csv()
    assert "alert_uid" in csv_data and acked["alert_uid"] in csv_data


# ==============================================================================
# 3. ENCRYPTED REPORTS, SIGNATURES, KEY REVOCATION/ROTATION & AUDIT INTEGRITY
# ==============================================================================

def test_encrypted_reports_official_decryption_unauthorized_rejection_and_key_lifecycle(tmp_path):
    db_path = tmp_path / "reports_test.db"
    archive_dir = tmp_path / "encrypted_reports"
    keystore_dir = tmp_path / "keystore"

    km = OfficialKeyManager(db_path=db_path)
    gen = SecurityReportGenerator(db_path=db_path, archive_dir=archive_dir, keystore_dir=keystore_dir)
    verifier = ReportVerifier(db_path=db_path)

    priv_a, pub_a = _generate_rsa_keypair()
    priv_b, pub_b = _generate_rsa_keypair()
    priv_unauth, _ = _generate_rsa_keypair()

    # Private key upload MUST be rejected
    with pytest.raises(ValueError, match="Private keys must NEVER"):
        km.register_public_key(official_name="Bad", official_email="bad@org.local", public_key_pem=priv_a)

    # Register two authorized officials' public keys
    key_a = km.register_public_key(official_name="Director Alice", official_email="alice@org.local", public_key_pem=pub_a)
    key_b = km.register_public_key(official_name="Officer Bob", official_email="bob@org.local", public_key_pem=pub_b)

    # Generate & encrypt JSON and PDF reports
    rep_json = gen.generate_and_encrypt_report(
        title="Weekly Security Posture",
        report_format="JSON",
        recipient_key_ids=[key_a["key_id"], key_b["key_id"]],
    )
    rep_pdf = gen.generate_and_encrypt_report(
        title="Executive PDF Audit",
        report_format="PDF",
        recipient_key_ids=[key_a["key_id"]],
    )

    # Verify signatures and integrity
    ver_json = verifier.verify_report(rep_json["id"])
    assert ver_json["verified"] is True
    assert ver_json["checks"]["signature_valid"] is True
    assert ver_json["checks"]["ciphertext_sha256_valid"] is True
    assert ver_json["checks"]["no_plaintext_in_archive"] is True

    ver_pdf = verifier.verify_report(rep_pdf["id"])
    assert ver_pdf["verified"] is True

    # Authorized official A decrypts JSON report in their own environment
    bundle_json = json.loads(Path(rep_json["encrypted_file_path"]).read_text(encoding="utf-8"))
    assert "Weekly Security Posture" not in bundle_json["ciphertext_b64"]
    decrypted_json_bytes = envelope_decrypt_payload(
        encrypted_bundle=bundle_json,
        recipient_key_id=key_a["key_id"],
        official_private_key_pem=priv_a,
    )
    parsed = json.loads(decrypted_json_bytes.decode("utf-8"))
    assert parsed["title"] == "Weekly Security Posture"
    assert "firewall" in parsed and "dlp_alerts" in parsed

    # Authorized official A decrypts PDF report -> valid PDF header
    bundle_pdf = json.loads(Path(rep_pdf["encrypted_file_path"]).read_text(encoding="utf-8"))
    decrypted_pdf_bytes = envelope_decrypt_payload(
        encrypted_bundle=bundle_pdf,
        recipient_key_id=key_a["key_id"],
        official_private_key_pem=priv_a,
    )
    assert decrypted_pdf_bytes.startswith(b"%PDF-")

    # Unauthorized private key attempt MUST fail
    with pytest.raises(PermissionError):
        envelope_decrypt_payload(
            encrypted_bundle=bundle_json,
            recipient_key_id=key_a["key_id"],
            official_private_key_pem=priv_unauth,
        )

    # Unlisted recipient key_id MUST fail
    with pytest.raises(PermissionError):
        envelope_decrypt_payload(
            encrypted_bundle=bundle_pdf,
            recipient_key_id=key_b["key_id"],
            official_private_key_pem=priv_b,
        )

    # Tampering with encrypted archive MUST fail verification
    tampered_path = Path(rep_pdf["encrypted_file_path"])
    tampered_doc = json.loads(tampered_path.read_text(encoding="utf-8"))
    tampered_doc["ciphertext_b64"] = "AAAA" + tampered_doc["ciphertext_b64"][4:]
    tampered_path.write_text(json.dumps(tampered_doc), encoding="utf-8")
    ver_tampered = verifier.verify_report(rep_pdf["id"])
    assert ver_tampered["verified"] is False
    assert ver_tampered["checks"]["ciphertext_sha256_valid"] is False

    # Key rotation: rotate key_a -> new_key_a
    _, pub_a2 = _generate_rsa_keypair()
    rotated = km.rotate_key(key_a["key_id"], pub_a2, actor="admin")
    assert rotated["rotated_from_key_id"] == key_a["key_id"]
    assert km.get_key(key_a["key_id"])["status"] == "ROTATED"

    # Key revocation: revoke key_b -> cannot encrypt new reports for revoked key
    revoked = km.revoke_key(key_b["key_id"], reason="Official departed")
    assert revoked["status"] == "REVOKED"
    with pytest.raises(ValueError, match="not active"):
        gen.generate_and_encrypt_report(
            title="Should Fail",
            report_format="JSON",
            recipient_key_ids=[key_b["key_id"]],
        )

    # Audit log hash-chain integrity check
    integrity = gen.audit.verify_audit_integrity()
    assert integrity["valid"] is True
    assert integrity["checked_entries"] >= 5

    # Tamper with audit log directly in SQLite -> chain integrity MUST detect tampering
    conn = get_security_conn(db_path)
    try:
        conn.execute("UPDATE cryptographic_audit_log SET actor = 'tampered' WHERE id = 1")
        conn.commit()
    finally:
        conn.close()
    tampered_audit = gen.audit.verify_audit_integrity()
    assert tampered_audit["valid"] is False
    assert tampered_audit["broken_at_id"] == 1


# ==============================================================================
# 4. FLASK ADMIN SECURITY API + CSRF PROTECTION TESTS
# ==============================================================================

def test_admin_security_flask_api_and_csrf(tmp_path):
    db_path = tmp_path / "api_test.db"
    test_app = Flask(__name__)
    test_app.secret_key = "test-secret-key"

    @test_app.route("/csrf")
    def get_csrf():
        return {"token": generate_csrf_token()}

    fw = FirewallController(
        db_path=db_path,
        process_inspector=lambda names: {"running": False, "count": 0, "processes": []},
        service_inspector=lambda names: {"applicable": False, "running": False, "services": []},
        defender_checker=lambda: {"available": True, "any_profile_on": True, "all_profiles_on": True, "profiles": {"domain": "ON", "private": "ON", "public": "ON"}},
        start_handler=lambda spec, exe: {"requested": True, "supported": True},
        stop_handler=lambda spec, exe: {"requested": True, "supported": True},
    )
    bp = create_admin_security_blueprint(
        db_path=db_path,
        firewall_controller=fw,
        report_generator=SecurityReportGenerator(db_path=db_path, archive_dir=tmp_path / "arch", keystore_dir=tmp_path / "ks"),
    )
    test_app.register_blueprint(bp)
    client = test_app.test_client()

    # POST without CSRF must fail 403
    r_no_csrf = client.post("/api/admin/firewall/toggle", json={"enabled": True})
    assert r_no_csrf.status_code == 403

    csrf = client.get("/csrf").get_json()["token"]
    headers = {"X-CSRF-Token": csrf}

    # Firewall status & health
    assert client.get("/api/admin/firewall/status").status_code == 200
    assert client.get("/api/admin/firewall/health").status_code == 200

    # DLP status, policies, inspect
    assert client.get("/api/admin/dlp/status").status_code == 200
    assert client.get("/api/admin/dlp/policies").status_code == 200
    r_insp = client.post(
        "/api/admin/dlp/inspect",
        headers=headers,
        json={
            "application": "chrome.exe",
            "destination": "external-drop.example",
            "channel": "browser_upload",
            "content_sample": "Strictly Confidential board minutes",
        },
    )
    assert r_insp.status_code == 200
    assert r_insp.get_json()["decision"]["outcome"] == "ALERT"

    # Keys register + Reports generate + Verify
    _, pub_pem = _generate_rsa_keypair()
    r_key = client.post(
        "/api/admin/keys/register-public",
        headers=headers,
        json={"official_name": "Chief Auditor", "official_email": "auditor@org.local", "public_key_pem": pub_pem},
    )
    assert r_key.status_code == 201
    key_id = r_key.get_json()["key"]["key_id"]

    r_rep = client.post(
        "/api/admin/reports/generate",
        headers=headers,
        json={"title": "API Encrypted Report", "report_format": "JSON", "recipient_key_ids": [key_id]},
    )
    assert r_rep.status_code == 201
    rep_id = r_rep.get_json()["report"]["id"]

    r_ver = client.get(f"/api/admin/reports/{rep_id}/verify")
    assert r_ver.status_code == 200
    assert r_ver.get_json()["verified"] is True

    r_audit = client.get("/api/admin/keys/audit")
    assert r_audit.status_code == 200
    assert r_audit.get_json()["chain_integrity"]["valid"] is True
