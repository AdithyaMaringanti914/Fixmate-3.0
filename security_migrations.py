"""
Idempotent SQLite schema migrations for the FIXMATE Admin Security Platform.

Adds tables for:
- External Firewall Protection & Status History
- Data Loss Prevention (DLP) Policies, Classifications, Outbound Transfers, Alerts, Incidents, Authorized Destinations
- Encrypted Official Security Reports, Recipients, Public Key Registry, Access History, Cryptographic Audit Log

Preserves all existing FIXMATE tables untouched and NEVER stores private keys in SQLite.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from db import DB_PATH


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_security_conn(db_path: Optional[Path | str] = None) -> sqlite3.Connection:
    target = Path(db_path) if db_path is not None else DB_PATH
    conn = sqlite3.connect(str(target))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


MIGRATION_001_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

-- 1. Firewall Configuration
CREATE TABLE IF NOT EXISTS firewall_configuration (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    selected_firewall TEXT NOT NULL DEFAULT 'simplewall',
    desired_state TEXT NOT NULL DEFAULT 'OFF',
    verified_state TEXT NOT NULL DEFAULT 'UNKNOWN',
    executable_path TEXT DEFAULT '',
    service_name TEXT DEFAULT '',
    api_endpoint TEXT DEFAULT '',
    last_verified_at TEXT,
    last_error TEXT DEFAULT '',
    defender_status_json TEXT DEFAULT '{}',
    updated_at TEXT NOT NULL
);

-- 2. Firewall Status History
CREATE TABLE IF NOT EXISTS firewall_status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    firewall_name TEXT NOT NULL,
    requested_action TEXT NOT NULL,
    previous_state TEXT NOT NULL,
    verified_state TEXT NOT NULL,
    process_healthy INTEGER NOT NULL DEFAULT 0,
    service_healthy INTEGER NOT NULL DEFAULT 0,
    defender_active INTEGER NOT NULL DEFAULT 1,
    warning_message TEXT DEFAULT '',
    actor TEXT NOT NULL DEFAULT 'admin',
    details_json TEXT DEFAULT '{}',
    timestamp TEXT NOT NULL
);

-- 3. DLP Policies
CREATE TABLE IF NOT EXISTS dlp_policies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    priority INTEGER NOT NULL DEFAULT 100,
    data_categories_json TEXT NOT NULL DEFAULT '[]',
    min_sensitivity TEXT NOT NULL DEFAULT 'CONFIDENTIAL',
    channels_json TEXT NOT NULL DEFAULT '[]',
    applications_json TEXT NOT NULL DEFAULT '[]',
    destination_scope TEXT NOT NULL DEFAULT 'unauthorized_only',
    max_transfer_bytes INTEGER DEFAULT 0,
    action TEXT NOT NULL DEFAULT 'ALERT',
    enforcement_mode TEXT NOT NULL DEFAULT 'observe_and_enforce_supported',
    exceptions_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- 4. DLP Classifications
CREATE TABLE IF NOT EXISTS dlp_classifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_identifier TEXT NOT NULL,
    content_fingerprint TEXT NOT NULL,
    sensitivity_label TEXT NOT NULL,
    categories_json TEXT NOT NULL DEFAULT '[]',
    confidence REAL NOT NULL DEFAULT 0.0,
    redacted_evidence_json TEXT NOT NULL DEFAULT '[]',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    classified_at TEXT NOT NULL
);

-- 5. Outbound Transfers
CREATE TABLE IF NOT EXISTS outbound_transfers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    user_account TEXT NOT NULL DEFAULT 'unknown',
    application TEXT NOT NULL DEFAULT 'unknown',
    executable_path TEXT DEFAULT '',
    source_identifier TEXT DEFAULT '',
    data_category TEXT NOT NULL DEFAULT 'UNCLASSIFIED',
    destination TEXT NOT NULL DEFAULT '',
    channel TEXT NOT NULL DEFAULT 'app_network',
    estimated_bytes INTEGER NOT NULL DEFAULT 0,
    sensitivity TEXT NOT NULL DEFAULT 'PUBLIC',
    observation_basis TEXT NOT NULL DEFAULT 'observed',
    policy_id INTEGER,
    policy_name TEXT DEFAULT '',
    policy_result TEXT NOT NULL DEFAULT 'ALLOW',
    detection_confidence REAL NOT NULL DEFAULT 0.0,
    action_taken TEXT NOT NULL DEFAULT 'ALLOWED',
    enforcement_confirmed INTEGER NOT NULL DEFAULT 0,
    approval_status TEXT NOT NULL DEFAULT 'NOT_REQUIRED',
    approved_by TEXT DEFAULT '',
    content_fingerprint TEXT DEFAULT '',
    redacted_evidence TEXT DEFAULT '',
    details_json TEXT DEFAULT '{}'
);

-- 6. DLP Alerts
CREATE TABLE IF NOT EXISTS dlp_alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_uid TEXT NOT NULL UNIQUE,
    transfer_id INTEGER,
    severity TEXT NOT NULL DEFAULT 'MEDIUM',
    timestamp TEXT NOT NULL,
    application TEXT NOT NULL DEFAULT 'unknown',
    user_account TEXT NOT NULL DEFAULT 'unknown',
    destination TEXT NOT NULL DEFAULT '',
    data_category TEXT NOT NULL DEFAULT 'UNCLASSIFIED',
    sensitivity TEXT NOT NULL DEFAULT 'CONFIDENTIAL',
    policy_violated TEXT NOT NULL DEFAULT '',
    redacted_evidence TEXT NOT NULL DEFAULT '',
    recommended_action TEXT NOT NULL DEFAULT '',
    enforcement_status TEXT NOT NULL DEFAULT 'ALERTED',
    status TEXT NOT NULL DEFAULT 'OPEN',
    acknowledged_by TEXT DEFAULT '',
    acknowledged_at TEXT DEFAULT '',
    assigned_to TEXT DEFAULT '',
    investigation_notes TEXT DEFAULT '',
    is_false_positive INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (transfer_id) REFERENCES outbound_transfers(id) ON DELETE SET NULL
);

-- 7. DLP Incidents
CREATE TABLE IF NOT EXISTS dlp_incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_uid TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'HIGH',
    status TEXT NOT NULL DEFAULT 'OPEN',
    related_alert_ids_json TEXT NOT NULL DEFAULT '[]',
    summary TEXT NOT NULL DEFAULT '',
    assigned_to TEXT DEFAULT '',
    resolution_notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- 8. Authorized Destinations
CREATE TABLE IF NOT EXISTS authorized_destinations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pattern TEXT NOT NULL UNIQUE,
    destination_type TEXT NOT NULL DEFAULT 'domain',
    description TEXT DEFAULT '',
    allowed_sensitivities_json TEXT NOT NULL DEFAULT '["PUBLIC","INTERNAL","CONFIDENTIAL"]',
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

-- 9. Official Public Keys (NEVER stores private keys)
CREATE TABLE IF NOT EXISTS official_public_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key_id TEXT NOT NULL UNIQUE,
    official_name TEXT NOT NULL,
    official_email TEXT NOT NULL,
    official_role TEXT NOT NULL DEFAULT 'Security Official',
    algorithm TEXT NOT NULL DEFAULT 'RSA-OAEP-SHA256',
    public_key_pem TEXT NOT NULL,
    fingerprint_sha256 TEXT NOT NULL UNIQUE,
    permissions_json TEXT NOT NULL DEFAULT '["decrypt_report","verify_report"]',
    status TEXT NOT NULL DEFAULT 'ACTIVE',
    expires_at TEXT NOT NULL,
    revoked_at TEXT DEFAULT '',
    revocation_reason TEXT DEFAULT '',
    rotated_from_key_id TEXT DEFAULT '',
    registered_by TEXT NOT NULL DEFAULT 'admin',
    created_at TEXT NOT NULL
);

-- 10. Security Reports (encrypted archives only; never stores plaintext reports)
CREATE TABLE IF NOT EXISTS security_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_uid TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    report_format TEXT NOT NULL DEFAULT 'JSON',
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    encrypted_file_path TEXT NOT NULL DEFAULT '',
    encryption_algorithm TEXT NOT NULL DEFAULT 'AES-256-GCM+RSA-OAEP-SHA256',
    signature_algorithm TEXT NOT NULL DEFAULT 'Ed25519',
    manifest_json TEXT NOT NULL DEFAULT '{}',
    manifest_signature_b64 TEXT NOT NULL DEFAULT '',
    signer_key_id TEXT NOT NULL DEFAULT '',
    signer_public_key_pem TEXT NOT NULL DEFAULT '',
    plaintext_sha256 TEXT NOT NULL DEFAULT '',
    ciphertext_sha256 TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'GENERATED',
    created_by TEXT NOT NULL DEFAULT 'admin',
    created_at TEXT NOT NULL
);

-- 11. Report Recipients (wrapped DEKs per authorized official)
CREATE TABLE IF NOT EXISTS report_recipients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_id INTEGER NOT NULL,
    key_id TEXT NOT NULL,
    official_name TEXT NOT NULL,
    wrapped_dek_b64 TEXT NOT NULL,
    authorized_by TEXT NOT NULL DEFAULT 'admin',
    authorized_at TEXT NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0,
    UNIQUE(report_id, key_id),
    FOREIGN KEY (report_id) REFERENCES security_reports(id) ON DELETE CASCADE,
    FOREIGN KEY (key_id) REFERENCES official_public_keys(key_id) ON DELETE RESTRICT
);

-- 12. Report Access History
CREATE TABLE IF NOT EXISTS report_access_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_id INTEGER,
    report_uid TEXT NOT NULL DEFAULT '',
    key_id TEXT DEFAULT '',
    actor TEXT NOT NULL DEFAULT 'admin',
    action TEXT NOT NULL,
    success INTEGER NOT NULL DEFAULT 1,
    reason TEXT DEFAULT '',
    client_ip TEXT DEFAULT '',
    timestamp TEXT NOT NULL,
    FOREIGN KEY (report_id) REFERENCES security_reports(id) ON DELETE SET NULL
);

-- 13. Cryptographic Audit Log (hash-chained)
CREATE TABLE IF NOT EXISTS cryptographic_audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'admin',
    target_id TEXT DEFAULT '',
    success INTEGER NOT NULL DEFAULT 1,
    details_json TEXT NOT NULL DEFAULT '{}',
    prev_hash TEXT NOT NULL DEFAULT '',
    entry_hash TEXT NOT NULL,
    timestamp TEXT NOT NULL
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_fw_history_ts ON firewall_status_history (timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_dlp_transfers_ts ON outbound_transfers (timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_dlp_transfers_policy ON outbound_transfers (policy_result, approval_status);
CREATE INDEX IF NOT EXISTS idx_dlp_alerts_ts ON dlp_alerts (timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_dlp_alerts_status ON dlp_alerts (status, severity);
CREATE INDEX IF NOT EXISTS idx_reports_ts ON security_reports (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_report_access_ts ON report_access_history (timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_crypto_audit_ts ON cryptographic_audit_log (timestamp DESC);
"""


DEFAULT_DLP_POLICIES = [
    {
        "name": "Block Unauthorized Credentials & API Keys",
        "description": "Block or require enforcement when passwords, private keys, or API tokens move to unauthorized destinations.",
        "priority": 10,
        "data_categories": ["CREDENTIALS", "API_KEYS", "PASSWORDS"],
        "min_sensitivity": "RESTRICTED",
        "channels": ["browser_upload", "http_transfer", "email_attachment", "cloud_sync", "file_share", "removable_media", "clipboard", "app_network"],
        "destination_scope": "unauthorized_only",
        "max_transfer_bytes": 0,
        "action": "BLOCK",
    },
    {
        "name": "Require Admin Approval for Sensitive Files to Unfamiliar Destinations",
        "description": "Require explicit administrator approval when confidential contracts, medical records, financial data, or proprietary source code leave the authorized boundary.",
        "priority": 20,
        "data_categories": ["GOVERNMENT_ID", "FINANCIAL_RECORDS", "BANK_ACCOUNT", "MEDICAL_RECORDS", "CONTRACTS", "PROPRIETARY_SOURCE_CODE"],
        "min_sensitivity": "CONFIDENTIAL",
        "channels": ["browser_upload", "http_transfer", "email_attachment", "cloud_sync", "file_share", "removable_media", "app_network"],
        "destination_scope": "unauthorized_only",
        "max_transfer_bytes": 0,
        "action": "REQUIRE_ADMIN_APPROVAL",
    },
    {
        "name": "Alert on Personal Information & Business-Confidential Exfiltration",
        "description": "Alert administrators when PII or business-confidential documents are sent outside approved company storage.",
        "priority": 30,
        "data_categories": ["PII", "BUSINESS_CONFIDENTIAL"],
        "min_sensitivity": "CONFIDENTIAL",
        "channels": ["browser_upload", "http_transfer", "email_attachment", "cloud_sync", "file_share", "removable_media", "clipboard", "app_network"],
        "destination_scope": "unauthorized_only",
        "max_transfer_bytes": 0,
        "action": "ALERT",
    },
    {
        "name": "Alert on Large Unexpected Outbound Transfers",
        "description": "Alert on outbound transfers exceeding 25 MB to non-authorized destinations.",
        "priority": 40,
        "data_categories": [],
        "min_sensitivity": "PUBLIC",
        "channels": ["browser_upload", "http_transfer", "cloud_sync", "file_share", "removable_media", "app_network"],
        "destination_scope": "unauthorized_only",
        "max_transfer_bytes": 25 * 1024 * 1024,
        "action": "ALERT",
    },
    {
        "name": "Allow Approved Company Storage Transfers",
        "description": "Allow approved business documents sent to explicitly authorized company storage endpoints.",
        "priority": 90,
        "data_categories": ["BUSINESS_CONFIDENTIAL", "CONTRACTS", "FINANCIAL_RECORDS"],
        "min_sensitivity": "PUBLIC",
        "channels": ["browser_upload", "http_transfer", "cloud_sync", "email_attachment", "app_network"],
        "destination_scope": "authorized_only",
        "max_transfer_bytes": 0,
        "action": "ALLOW",
    },
]

DEFAULT_AUTHORIZED_DESTINATIONS = [
    ("corp-storage.internal", "domain", "Authorized corporate storage boundary", ["PUBLIC", "INTERNAL", "CONFIDENTIAL"]),
    ("sharepoint.company.local", "domain", "Internal SharePoint document repository", ["PUBLIC", "INTERNAL", "CONFIDENTIAL"]),
    ("127.0.0.1", "ip", "Local loopback interface", ["PUBLIC", "INTERNAL", "CONFIDENTIAL", "RESTRICTED"]),
]


def run_security_migrations(db_path: Optional[Path | str] = None) -> None:
    """Apply all security platform migrations idempotently."""
    conn = get_security_conn(db_path)
    try:
        conn.executescript(MIGRATION_001_SQL)
        now = _utc_now()

        applied = conn.execute(
            "SELECT version FROM schema_migrations WHERE version = 1"
        ).fetchone()
        if not applied:
            conn.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (1, ?, ?)",
                ("security_platform_initial", now),
            )

        # Ensure singleton firewall_configuration row exists
        fw_row = conn.execute("SELECT id FROM firewall_configuration WHERE id = 1").fetchone()
        if not fw_row:
            conn.execute(
                """
                INSERT INTO firewall_configuration
                (id, selected_firewall, desired_state, verified_state, updated_at)
                VALUES (1, 'simplewall', 'OFF', 'UNKNOWN', ?)
                """,
                (now,),
            )

        # Seed default DLP policies only if table is empty
        pol_count = conn.execute("SELECT COUNT(*) FROM dlp_policies").fetchone()[0]
        if pol_count == 0:
            for p in DEFAULT_DLP_POLICIES:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO dlp_policies
                    (name, description, enabled, priority, data_categories_json, min_sensitivity,
                     channels_json, destination_scope, max_transfer_bytes, action, created_at, updated_at)
                    VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        p["name"],
                        p["description"],
                        p["priority"],
                        json.dumps(p["data_categories"]),
                        p["min_sensitivity"],
                        json.dumps(p["channels"]),
                        p["destination_scope"],
                        p["max_transfer_bytes"],
                        p["action"],
                        now,
                        now,
                    ),
                )

        # Seed default authorized destinations only if table is empty
        dest_count = conn.execute("SELECT COUNT(*) FROM authorized_destinations").fetchone()[0]
        if dest_count == 0:
            for pattern, dtype, desc, sens in DEFAULT_AUTHORIZED_DESTINATIONS:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO authorized_destinations
                    (pattern, destination_type, description, allowed_sensitivities_json, enabled, created_at)
                    VALUES (?, ?, ?, ?, 1, ?)
                    """,
                    (pattern, dtype, desc, json.dumps(sens), now),
                )

        conn.commit()
    finally:
        conn.close()
