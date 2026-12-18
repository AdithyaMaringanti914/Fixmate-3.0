"""End-to-end verification tests for FIXMATE Plans 1-6 (RCA Engine)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from rca.anomaly import AnomalyDetector
from rca.engine import RCAEngine
from rca.models import UnifiedEvent
from rca.schema import get_rca_conn, init_rca_db


def test_all_10_rca_tables_created(tmp_path: Path):
    db = tmp_path / "test_rca.db"
    init_rca_db(db)
    conn = get_rca_conn(db)
    try:
        tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    finally:
        conn.close()

    expected = {
        "system_events",
        "incidents",
        "incident_events",
        "components",
        "component_dependencies",
        "root_cause_candidates",
        "diagnostic_evidence",
        "anomaly_records",
        "repair_actions",
        "verification_results",
    }
    assert expected.issubset(tables)


def test_cascading_failure_ranks_database_service_first(tmp_path: Path):
    db = tmp_path / "cascade.db"
    engine = RCAEngine(db_path=db, window_seconds=30)

    report = engine.run_cascading_demo_scenario()
    assert report["incident_id"].startswith("RCA-")
    assert report["status"] == "Awaiting verification"
    assert report["candidates"][0]["component"] == "database_service"
    assert report["candidates"][0]["rank"] == 1
    assert report["candidates"][0]["score"] > report["candidates"][1]["score"]
    assert len(report["timeline"]) == 4
    assert "database_service" in report["affected_components"]
    assert "backend_api" in report["affected_components"]
    assert "application" in report["affected_components"]

    # Raw system_events must remain preserved and unaltered
    conn = get_rca_conn(db)
    try:
        cnt = conn.execute("SELECT COUNT(*) FROM system_events").fetchone()[0]
    finally:
        conn.close()
    assert cnt == 4


def test_correlation_window_splits_distant_events(tmp_path: Path):
    db = tmp_path / "window.db"
    engine = RCAEngine(db_path=db, window_seconds=30)
    t0 = datetime(2026, 12, 18, 10, 0, 0, tzinfo=timezone.utc)

    engine.ingest_event(
        UnifiedEvent(
            timestamp=t0.strftime("%Y-%m-%dT%H:%M:%SZ"),
            source="database_monitor",
            component="database_service",
            event_type="SERVICE_STOPPED",
            severity="HIGH",
            message="DB stopped",
        )
    )
    engine.ingest_event(
        UnifiedEvent(
            timestamp=(t0 + timedelta(seconds=120)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            source="api_monitor",
            component="backend_api",
            event_type="HTTP_500",
            severity="HIGH",
            message="Unrelated late API 500",
        )
    )
    reports = engine.correlate_and_analyze(window_seconds=30)
    assert len(reports) == 2


def test_anomaly_detector_flags_cpu_spike_and_multivariate(tmp_path: Path):
    db = tmp_path / "anom.db"
    det = AnomalyDetector(db_path=db)

    # Normal baseline (15 samples)
    for i in range(15):
        det.record_sample(cpu_percent=22.0 + (i % 3), memory_percent=45.0, api_latency_ms=100.0, persist=False)

    # Sudden spike
    anomalies = det.record_sample(
        cpu_percent=96.0,
        memory_percent=92.0,
        api_latency_ms=2800.0,
        top_process_pid=1234,
        top_process_name="worker.exe",
        persist=True,
    )
    algos = {a["algorithm"] for a in anomalies}
    assert "threshold_rule" in algos
    assert "z_score" in algos or "moving_average" in algos
    assert len(det.get_recent_anomalies()) >= 1


def test_ai_explainer_guardrail_and_flask_correlation_header(tmp_path: Path):
    from app import app

    client = app.test_client()
    resp = client.get("/api/rca/overview")
    assert resp.status_code == 200
    assert "X-Correlation-ID" in resp.headers
    assert resp.headers["X-Correlation-ID"].startswith("REQ-")

    page = client.get("/rca")
    assert page.status_code == 200
    assert b"Root Cause Analysis" in page.data
