"""
Idempotent SQLite migrations for the FIXMATE Unified WFP Firewall & Network Security Subsystem.

Preserves all existing FIXMATE tables untouched.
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


def get_wfp_conn(db_path: Optional[Path | str] = None) -> sqlite3.Connection:
    target = Path(db_path) if db_path is not None else DB_PATH
    conn = sqlite3.connect(str(target))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


WFP_MIGRATION_SQL = """
CREATE TABLE IF NOT EXISTS wfp_applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    app_name TEXT NOT NULL,
    executable_path TEXT NOT NULL UNIQUE,
    app_id_type TEXT NOT NULL DEFAULT 'win32_exe',
    service_name TEXT DEFAULT '',
    is_store_app INTEGER NOT NULL DEFAULT 0,
    is_essential_windows INTEGER NOT NULL DEFAULT 0,
    last_pid INTEGER DEFAULT 0,
    is_running INTEGER NOT NULL DEFAULT 0,
    policy TEXT NOT NULL DEFAULT 'DEFAULT',
    temporary_until TEXT DEFAULT '',
    dns_policy TEXT NOT NULL DEFAULT 'DEFAULT',
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wfp_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_name TEXT NOT NULL,
    application TEXT DEFAULT '',
    executable_path TEXT DEFAULT '',
    direction TEXT NOT NULL DEFAULT 'OUTBOUND',
    protocol TEXT NOT NULL DEFAULT 'ANY',
    address_family TEXT NOT NULL DEFAULT 'IPV4',
    local_address TEXT DEFAULT '*',
    remote_address TEXT DEFAULT '*',
    local_port INTEGER DEFAULT 0,
    remote_port INTEGER DEFAULT 0,
    action TEXT NOT NULL DEFAULT 'ALLOW',
    priority INTEGER NOT NULL DEFAULT 8,
    enabled INTEGER NOT NULL DEFAULT 1,
    expires_at TEXT DEFAULT '',
    session_mode TEXT NOT NULL DEFAULT 'DYNAMIC',
    wfp_filter_id INTEGER DEFAULT 0,
    wfp_verified INTEGER NOT NULL DEFAULT 0,
    owner_tag TEXT NOT NULL DEFAULT 'FIXMATE_WFP',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wfp_policy_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_label TEXT NOT NULL,
    rules_json TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT 'admin',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wfp_connection_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    application TEXT NOT NULL DEFAULT 'unknown',
    pid INTEGER DEFAULT 0,
    executable_path TEXT DEFAULT '',
    local_ip TEXT DEFAULT '',
    remote_ip TEXT DEFAULT '',
    local_port INTEGER DEFAULT 0,
    remote_port INTEGER DEFAULT 0,
    protocol TEXT NOT NULL DEFAULT 'TCP',
    direction TEXT NOT NULL DEFAULT 'OUTBOUND',
    state TEXT DEFAULT 'ESTABLISHED',
    domain TEXT DEFAULT '',
    associated_rule_id INTEGER DEFAULT 0,
    event_source TEXT NOT NULL DEFAULT 'connection_inventory',
    observed_decision TEXT NOT NULL DEFAULT 'OBSERVED_ONLY',
    bytes_sent INTEGER DEFAULT 0,
    bytes_recv INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS wfp_network_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    event_type TEXT NOT NULL,
    decision TEXT NOT NULL,
    decision_confirmed INTEGER NOT NULL DEFAULT 0,
    application TEXT DEFAULT '',
    executable_path TEXT DEFAULT '',
    pid INTEGER DEFAULT 0,
    direction TEXT DEFAULT 'OUTBOUND',
    protocol TEXT DEFAULT 'TCP',
    local_ip TEXT DEFAULT '',
    local_port INTEGER DEFAULT 0,
    remote_ip TEXT DEFAULT '',
    remote_port INTEGER DEFAULT 0,
    domain TEXT DEFAULT '',
    rule_id INTEGER DEFAULT 0,
    wfp_filter_id INTEGER DEFAULT 0,
    details_json TEXT DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS wfp_dns_activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    domain TEXT NOT NULL,
    resolved_ips_json TEXT NOT NULL DEFAULT '[]',
    application TEXT DEFAULT '',
    query_type TEXT DEFAULT 'A',
    category TEXT DEFAULT 'NORMAL',
    matched_blocklist TEXT DEFAULT '',
    policy_action TEXT DEFAULT 'OBSERVED',
    correlation_note TEXT DEFAULT 'IP-to-domain correlation is observational; IP filters do not guarantee domain-level blocking.'
);

CREATE TABLE IF NOT EXISTS wfp_blocklists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL DEFAULT 'tracker',
    description TEXT DEFAULT '',
    source_url TEXT DEFAULT '',
    domains_json TEXT NOT NULL DEFAULT '[]',
    enabled INTEGER NOT NULL DEFAULT 1,
    entry_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wfp_notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    notification_uid TEXT NOT NULL UNIQUE,
    application TEXT NOT NULL,
    executable_path TEXT DEFAULT '',
    direction TEXT NOT NULL DEFAULT 'OUTBOUND',
    protocol TEXT NOT NULL DEFAULT 'TCP',
    destination_ip TEXT NOT NULL DEFAULT '',
    destination_port INTEGER DEFAULT 0,
    domain TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'PENDING',
    fallback_action TEXT NOT NULL DEFAULT 'ALLOW_ONCE',
    user_action TEXT DEFAULT '',
    timeout_seconds INTEGER NOT NULL DEFAULT 30,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    resolved_at TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS wfp_security_alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_uid TEXT NOT NULL UNIQUE,
    threat_description TEXT NOT NULL,
    evidence TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'MEDIUM',
    confidence REAL NOT NULL DEFAULT 0.5,
    affected_application TEXT DEFAULT '',
    network_indicators_json TEXT NOT NULL DEFAULT '[]',
    explanation TEXT NOT NULL DEFAULT '',
    recommended_action TEXT NOT NULL DEFAULT '',
    recommended_rule_json TEXT NOT NULL DEFAULT '{}',
    approval_status TEXT NOT NULL DEFAULT 'AWAITING_USER_APPROVAL',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wfp_firewall_settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    session_mode TEXT NOT NULL DEFAULT 'DYNAMIC',
    persistent_filters_approved INTEGER NOT NULL DEFAULT 0,
    notification_timeout_sec INTEGER NOT NULL DEFAULT 30,
    notification_fallback_action TEXT NOT NULL DEFAULT 'ALLOW_ONCE',
    doh_enabled INTEGER NOT NULL DEFAULT 0,
    dot_enabled INTEGER NOT NULL DEFAULT 0,
    doh_provider TEXT NOT NULL DEFAULT 'https://cloudflare-dns.com/dns-query',
    dot_provider TEXT NOT NULL DEFAULT '1.1.1.1:853',
    retention_days INTEGER NOT NULL DEFAULT 30,
    emergency_disabled INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wfp_audit_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'admin',
    target TEXT DEFAULT '',
    success INTEGER NOT NULL DEFAULT 1,
    details_json TEXT DEFAULT '{}',
    timestamp TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_wfp_rules_app ON wfp_rules (executable_path, enabled);
CREATE INDEX IF NOT EXISTS idx_wfp_conn_ts ON wfp_connection_history (timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_wfp_events_ts ON wfp_network_events (timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_wfp_events_dec ON wfp_network_events (decision, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_wfp_dns_ts ON wfp_dns_activity (timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_wfp_notif_status ON wfp_notifications (status, created_at DESC);
"""

DEFAULT_BLOCKLISTS = [
    (
        "FIXMATE Built-in Tracker Intelligence",
        "tracker",
        "Common telemetry and ad-tracking domains for Portmaster-inspired privacy visibility.",
        "local://fixmate/trackers",
        [
            "doubleclick.net",
            "google-analytics.com",
            "telemetry.microsoft.com",
            "vortex.data.microsoft.com",
            "ads.twitter.com",
            "pixel.facebook.com",
            "mixpanel.com",
            "scorecardresearch.com",
        ],
    ),
    (
        "FIXMATE Built-in Malware Indicator List",
        "malware",
        "Synthetic and known test malware/C2 indicator domains for local intelligence checks.",
        "local://fixmate/malware-indicators",
        [
            "malware-test.example.invalid",
            "c2-beacon.example.invalid",
            "phishing-drop.example.invalid",
            "eicar-network-test.invalid",
        ],
    ),
]


def run_wfp_firewall_migrations(db_path: Optional[Path | str] = None) -> None:
    conn = get_wfp_conn(db_path)
    try:
        conn.executescript(WFP_MIGRATION_SQL)
        now = _utc_now()

        if not conn.execute("SELECT id FROM wfp_firewall_settings WHERE id = 1").fetchone():
            conn.execute(
                "INSERT INTO wfp_firewall_settings (id, updated_at) VALUES (1, ?)",
                (now,),
            )

        if conn.execute("SELECT COUNT(*) FROM wfp_blocklists").fetchone()[0] == 0:
            for name, cat, desc, src, domains in DEFAULT_BLOCKLISTS:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO wfp_blocklists
                    (name, category, description, source_url, domains_json, enabled, entry_count, updated_at)
                    VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                    """,
                    (name, cat, desc, src, json.dumps(domains), len(domains), now),
                )

        conn.commit()
    finally:
        conn.close()
