"""Database schema and persistence layer for the 10 FIXMATE RCA tables.

Adapts the existing ``troubleshooter.db`` without duplicating existing tables.
Raw event records in ``system_events`` are never overwritten by AI output.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from rca.models import UnifiedEvent, utc_now_iso

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "troubleshooter.db"


def get_rca_conn(db_path: Optional[Path] = None) -> sqlite3.Connection:
    path = db_path or DEFAULT_DB_PATH
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_rca_db(db_path: Optional[Path] = None) -> None:
    """Create the 10 RCA tables and indexes idempotently."""
    conn = get_rca_conn(db_path)
    try:
        conn.executescript(
            """
            -- 1. system_events: Immutable raw evidence from all collectors
            CREATE TABLE IF NOT EXISTS system_events (
                event_id TEXT PRIMARY KEY,
                timestamp TEXT NOT NULL,
                source TEXT NOT NULL,
                component TEXT NOT NULL,
                event_type TEXT NOT NULL,
                severity TEXT NOT NULL,
                message TEXT NOT NULL,
                process_id INTEGER,
                correlation_id TEXT,
                evidence_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );

            -- 2. incidents: Correlated groups of related failures
            CREATE TABLE IF NOT EXISTS incidents (
                incident_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                severity TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Awaiting verification',
                window_start TEXT,
                window_end TEXT,
                correlation_strategy TEXT,
                primary_root_cause TEXT,
                confidence_level TEXT DEFAULT 'LOW',
                confidence_score REAL DEFAULT 0.0,
                confidence_explanation TEXT,
                why_selected TEXT,
                recommended_resolution TEXT,
                next_diagnostic_step TEXT,
                missing_evidence_json TEXT DEFAULT '[]',
                affected_components_json TEXT DEFAULT '[]',
                ai_explanation_json TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            -- 3. incident_events: Many-to-many link preserving raw system_events
            CREATE TABLE IF NOT EXISTS incident_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                incident_id TEXT NOT NULL,
                event_id TEXT NOT NULL,
                correlation_reason TEXT,
                UNIQUE(incident_id, event_id),
                FOREIGN KEY (incident_id) REFERENCES incidents(incident_id) ON DELETE CASCADE,
                FOREIGN KEY (event_id) REFERENCES system_events(event_id) ON DELETE CASCADE
            );

            -- 4. components: Applications, services, APIs, databases, network nodes
            CREATE TABLE IF NOT EXISTS components (
                component_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                component_type TEXT NOT NULL,
                layer INTEGER DEFAULT 2,
                description TEXT,
                health_endpoint TEXT,
                service_name TEXT,
                metadata_json TEXT DEFAULT '{}',
                updated_at TEXT NOT NULL
            );

            -- 5. component_dependencies: Directed graph (source depends_on target)
            CREATE TABLE IF NOT EXISTS component_dependencies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_component TEXT NOT NULL,
                target_component TEXT NOT NULL,
                relationship TEXT NOT NULL DEFAULT 'depends_on',
                weight REAL NOT NULL DEFAULT 1.0,
                UNIQUE(source_component, target_component, relationship),
                FOREIGN KEY (source_component) REFERENCES components(component_id) ON DELETE CASCADE,
                FOREIGN KEY (target_component) REFERENCES components(component_id) ON DELETE CASCADE
            );

            -- 6. root_cause_candidates: Ranked candidate causes with transparent S(c) breakdown
            CREATE TABLE IF NOT EXISTS root_cause_candidates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                incident_id TEXT NOT NULL,
                component TEXT NOT NULL,
                hypothesis TEXT NOT NULL,
                rank INTEGER NOT NULL,
                score REAL NOT NULL,
                temporal_score REAL NOT NULL DEFAULT 0.0,
                dependency_score REAL NOT NULL DEFAULT 0.0,
                evidence_score REAL NOT NULL DEFAULT 0.0,
                historical_score REAL NOT NULL DEFAULT 0.0,
                contradiction_score REAL NOT NULL DEFAULT 0.0,
                classification TEXT NOT NULL DEFAULT 'Alternative candidate',
                limitation TEXT,
                supporting_evidence_json TEXT DEFAULT '[]',
                created_at TEXT NOT NULL,
                FOREIGN KEY (incident_id) REFERENCES incidents(incident_id) ON DELETE CASCADE
            );

            -- 7. diagnostic_evidence: Supporting and contradictory evidence linked to incidents
            CREATE TABLE IF NOT EXISTS diagnostic_evidence (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                incident_id TEXT NOT NULL,
                candidate_component TEXT,
                evidence_kind TEXT NOT NULL, -- 'supporting' | 'contradictory' | 'missing'
                summary TEXT NOT NULL,
                source_event_id TEXT,
                weight REAL DEFAULT 1.0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (incident_id) REFERENCES incidents(incident_id) ON DELETE CASCADE
            );

            -- 8. anomaly_records: Detected statistical & ML anomalies
            CREATE TABLE IF NOT EXISTS anomaly_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                metric_name TEXT NOT NULL,
                component TEXT NOT NULL,
                observed_value REAL NOT NULL,
                baseline_value REAL,
                score REAL NOT NULL,
                algorithm TEXT NOT NULL,
                severity TEXT NOT NULL,
                message TEXT NOT NULL,
                process_id INTEGER,
                details_json TEXT DEFAULT '{}',
                incident_id TEXT
            );

            -- 9. repair_actions: Proposed, approved, and executed repairs (admin-gated)
            CREATE TABLE IF NOT EXISTS repair_actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                incident_id TEXT NOT NULL,
                action_title TEXT NOT NULL,
                command TEXT,
                approval_status TEXT NOT NULL DEFAULT 'PENDING_ADMIN_APPROVAL',
                execution_status TEXT NOT NULL DEFAULT 'NOT_EXECUTED',
                approved_by TEXT,
                output TEXT,
                error TEXT,
                created_at TEXT NOT NULL,
                executed_at TEXT,
                FOREIGN KEY (incident_id) REFERENCES incidents(incident_id) ON DELETE CASCADE
            );

            -- 10. verification_results: Post-repair verification checks
            CREATE TABLE IF NOT EXISTS verification_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                incident_id TEXT NOT NULL,
                repair_action_id INTEGER,
                check_name TEXT NOT NULL,
                passed INTEGER NOT NULL,
                details TEXT,
                metrics_json TEXT DEFAULT '{}',
                verified_at TEXT NOT NULL,
                FOREIGN KEY (incident_id) REFERENCES incidents(incident_id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_sys_events_ts ON system_events(timestamp DESC);
            CREATE INDEX IF NOT EXISTS idx_sys_events_comp ON system_events(component);
            CREATE INDEX IF NOT EXISTS idx_sys_events_corr ON system_events(correlation_id);
            CREATE INDEX IF NOT EXISTS idx_incidents_created ON incidents(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_anomalies_ts ON anomaly_records(timestamp DESC);
            """
        )
        conn.commit()
    finally:
        conn.close()


def insert_system_event(event: UnifiedEvent, db_path: Optional[Path] = None) -> str:
    """Persist an immutable UnifiedEvent into system_events."""
    init_rca_db(db_path)
    conn = get_rca_conn(db_path)
    try:
        conn.execute(
            """
            INSERT OR IGNORE INTO system_events (
                event_id, timestamp, source, component, event_type,
                severity, message, process_id, correlation_id, evidence_json, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event.event_id,
                event.timestamp,
                event.source,
                event.component,
                event.event_type,
                event.severity,
                event.message,
                event.process_id,
                event.correlation_id,
                json.dumps(event.evidence, default=str),
                utc_now_iso(),
            ),
        )
        conn.commit()
        return event.event_id
    finally:
        conn.close()


def list_system_events(
    limit: int = 100,
    component: Optional[str] = None,
    severity: Optional[str] = None,
    correlation_id: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    init_rca_db(db_path)
    conn = get_rca_conn(db_path)
    try:
        clauses = []
        params: List[Any] = []
        if component:
            clauses.append("component = ?")
            params.append(component)
        if severity:
            clauses.append("severity = ?")
            params.append(severity.upper())
        if correlation_id:
            clauses.append("correlation_id = ?")
            params.append(correlation_id)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(int(limit), 500)))
        rows = conn.execute(
            f"""
            SELECT event_id, timestamp, source, component, event_type,
                   severity, message, process_id, correlation_id, evidence_json
            FROM system_events
            {where_sql}
            ORDER BY timestamp DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
        results = []
        for r in rows:
            d = dict(r)
            try:
                d["evidence"] = json.loads(d.pop("evidence_json") or "{}")
            except Exception:
                d["evidence"] = {}
            results.append(d)
        return results
    finally:
        conn.close()


def seed_default_components(db_path: Optional[Path] = None) -> None:
    """Seed baseline Windows + FIXMATE application topology if empty."""
    init_rca_db(db_path)
    conn = get_rca_conn(db_path)
    try:
        count = conn.execute("SELECT COUNT(*) FROM components").fetchone()[0]
        if count > 0:
            return
        now = utc_now_iso()
        default_components = [
            ("user_interface", "User Interface", "frontend", 1, "War Room Web & Tauri Desktop UI", None, None),
            ("application", "Application Process", "application", 2, "Desktop / Host Application Runtime", None, None),
            ("backend_api", "Backend API", "api", 3, "FIXMATE Flask REST & SSE API", "http://127.0.0.1:5050/health", None),
            ("database_connection", "Database Connection", "connector", 4, "SQLite / SQLAlchemy Connection Pool", None, None),
            ("database_service", "Database Service", "database", 5, "PostgreSQL / SQLite Storage Service", None, "postgresql"),
            ("network_stack", "Network & DNS", "network", 5, "DNS Resolver and Local/External Connectivity", None, "Dnscache"),
            ("windows_services", "Windows Services", "os_service", 5, "Critical Windows Background Services", None, None),
            ("host_resources", "Host CPU & Memory", "system", 6, "System CPU, RAM, Disk & Process Health", None, None),
        ]
        conn.executemany(
            """
            INSERT OR IGNORE INTO components
            (component_id, name, component_type, layer, description, health_endpoint, service_name, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [(*c, now) for c in default_components],
        )
        default_deps = [
            # source depends_on target (failure in target propagates to source)
            ("user_interface", "backend_api", "depends_on", 1.0),
            ("application", "backend_api", "depends_on", 1.0),
            ("application", "host_resources", "depends_on", 0.8),
            ("backend_api", "database_connection", "depends_on", 1.0),
            ("backend_api", "network_stack", "depends_on", 0.9),
            ("backend_api", "host_resources", "depends_on", 0.7),
            ("database_connection", "database_service", "depends_on", 1.0),
            ("database_connection", "network_stack", "depends_on", 0.8),
            ("database_service", "windows_services", "depends_on", 0.9),
            ("database_service", "host_resources", "depends_on", 0.7),
            ("network_stack", "windows_services", "depends_on", 0.85),
        ]
        conn.executemany(
            """
            INSERT OR IGNORE INTO component_dependencies
            (source_component, target_component, relationship, weight)
            VALUES (?, ?, ?, ?)
            """,
            default_deps,
        )
        conn.commit()
    finally:
        conn.close()
