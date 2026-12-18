"""Central RCA Orchestrator tying Plans 1 through 6 together."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from rca.ai_explainer import explain_rca_package
from rca.anomaly import AnomalyDetector
from rca.collectors import (
    collect_all_evidence,
    collect_api_health,
    collect_database_health,
    collect_network_health,
    collect_process_metrics,
    get_collector_capabilities,
)
from rca.correlator import EventCorrelationEngine
from rca.dependency_graph import (
    DEFAULT_WEIGHTS,
    KNOWN_FAILURE_RULES,
    DependencyGraphStore,
    RootCauseRanker,
)
from rca.models import UnifiedEvent, new_correlation_id, new_incident_id, utc_now_iso
from rca.schema import (
    DEFAULT_DB_PATH,
    get_rca_conn,
    init_rca_db,
    insert_system_event,
    list_system_events,
    seed_default_components,
)


class RCAEngine:
    """End-to-end deterministic Root Cause Analysis engine for FIXMATE."""

    def __init__(self, db_path: Optional[Path] = None, window_seconds: int = 30) -> None:
        self.db_path = db_path or DEFAULT_DB_PATH
        init_rca_db(self.db_path)
        seed_default_components(self.db_path)
        self.graph_store = DependencyGraphStore(db_path=self.db_path)
        self.correlator = EventCorrelationEngine(window_seconds=window_seconds)
        self.ranker = RootCauseRanker(self.graph_store, weights=DEFAULT_WEIGHTS, db_path=self.db_path)
        self.anomaly_detector = AnomalyDetector(db_path=self.db_path)

    # ------------------------------------------------------------------
    # Plan 1: Evidence Collection & Ingestion
    # ------------------------------------------------------------------
    def ingest_event(self, event: UnifiedEvent) -> Dict[str, Any]:
        insert_system_event(event, db_path=self.db_path)
        return event.to_dict()

    def collect_live_evidence(self, correlation_id: Optional[str] = None) -> Dict[str, Any]:
        result = collect_all_evidence(db_path=self.db_path, correlation_id=correlation_id)
        stored = []
        for ev in result["events"]:
            insert_system_event(ev, db_path=self.db_path)
            stored.append(ev.to_dict())

        # Feed live telemetry sample into Anomaly Detector (Plan 4)
        tel = result["telemetry"]
        top_cpu = (tel.get("top_by_cpu") or [{}])[0]
        anomalies = self.anomaly_detector.record_sample(
            cpu_percent=tel["cpu_percent"],
            memory_percent=tel["memory_percent"],
            disk_percent=tel["disk_percent"],
            api_latency_ms=0.0,
            top_process_pid=top_cpu.get("pid"),
            top_process_name=top_cpu.get("name"),
            timestamp=tel["timestamp"],
            persist=True,
        )
        for anom in anomalies:
            ev = self.anomaly_detector.anomaly_to_event(anom)
            insert_system_event(ev, db_path=self.db_path)
            stored.append(ev.to_dict())

        return {
            "collected_count": len(stored),
            "events": stored,
            "telemetry": tel,
            "anomalies_detected": anomalies,
            "capabilities": result["capabilities"],
        }

    # ------------------------------------------------------------------
    # Plan 2 & 3: Correlation, Graph Analysis & Deterministic Ranking
    # ------------------------------------------------------------------
    def correlate_and_analyze(
        self,
        window_seconds: Optional[int] = None,
        limit: int = 80,
        use_ai_explanation: bool = False,
    ) -> List[Dict[str, Any]]:
        if window_seconds is not None:
            self.correlator.window_seconds = max(5, int(window_seconds))

        raw_events = list_system_events(limit=limit, db_path=self.db_path)
        if not raw_events:
            return []

        G = self.graph_store.load_graph()
        groups = self.correlator.correlate(raw_events, dependency_graph=G)
        recent_anomalies = self.anomaly_detector.get_recent_anomalies(limit=30)

        created_reports: List[Dict[str, Any]] = []
        for grp in groups:
            # Skip single low-severity noise events if there are multi-event incidents
            if len(grp.events) == 1 and grp.events[0].get("severity") == "LOW" and len(groups) > 1:
                continue
            report = self._build_and_save_incident(
                events=grp.events,
                strategy=grp.strategy,
                window_start=grp.window_start,
                window_end=grp.window_end,
                event_reasons=grp.reasons,
                anomalies=recent_anomalies,
                use_ai_explanation=use_ai_explanation,
            )
            created_reports.append(report)

        return created_reports

    def _build_and_save_incident(
        self,
        events: List[Dict[str, Any]],
        strategy: str,
        window_start: str,
        window_end: str,
        event_reasons: Dict[str, str],
        anomalies: List[Dict[str, Any]],
        use_ai_explanation: bool = False,
    ) -> Dict[str, Any]:
        candidates, missing_evidence = self.ranker.rank_candidates(events, anomalies=anomalies)
        affected_components = list(dict.fromkeys(e.get("component", "unknown") for e in events))

        sev_order = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}
        inc_severity = max((e.get("severity", "MEDIUM") for e in events), key=lambda s: sev_order.get(s, 2))

        top = candidates[0] if candidates else None
        top_comp = top.component if top else "unknown"
        rule = KNOWN_FAILURE_RULES.get(top_comp, {})

        primary_root_cause = top.hypothesis if top else "Undetermined failure"
        top_score = top.score if top else 0.0
        second_score = candidates[1].score if len(candidates) > 1 else 0.0
        margin = top_score - second_score

        if top_score >= 0.65 and margin >= 0.15:
            conf_level = "HIGH"
        elif top_score >= 0.42:
            conf_level = "MEDIUM"
        else:
            conf_level = "LOW"

        conf_explanation = (
            f"Candidate score S(c)={top_score:.3f} (margin +{margin:.3f} over runner-up). "
            "Score reflects temporal precedence, upstream dependency structure, direct evidence, "
            "and contradiction penalties — NOT a mathematically proven probability. Awaiting administrator verification."
        )

        why_selected = (
            f"'{primary_root_cause}' ({top_comp}) achieved the highest deterministic ranking score "
            f"(T={top.temporal_score:.2f}, D={top.dependency_score:.2f}, E={top.evidence_score:.2f}, "
            f"H={top.historical_score:.2f}, C={top.contradiction_score:.2f})."
            if top
            else "Insufficient correlated evidence."
        )

        resolution = rule.get(
            "resolution",
            "Inspect component logs, verify upstream service health, and apply remediation after administrator review.",
        )
        next_step = rule.get(
            "next_step",
            "Inspect recent service/application logs for the highest-ranked component.",
        )

        incident_id = new_incident_id()
        now = utc_now_iso()

        # Persist across incidents, incident_events, root_cause_candidates, diagnostic_evidence
        conn = get_rca_conn(self.db_path)
        try:
            conn.execute(
                """
                INSERT INTO incidents (
                    incident_id, title, severity, status, window_start, window_end,
                    correlation_strategy, primary_root_cause, confidence_level, confidence_score,
                    confidence_explanation, why_selected, recommended_resolution,
                    next_diagnostic_step, missing_evidence_json, affected_components_json,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, 'Awaiting verification', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    incident_id,
                    f"{primary_root_cause} ({len(events)} correlated events)",
                    inc_severity,
                    window_start,
                    window_end,
                    strategy,
                    primary_root_cause,
                    conf_level,
                    round(top_score, 4),
                    conf_explanation,
                    why_selected,
                    resolution,
                    next_step,
                    json.dumps(missing_evidence),
                    json.dumps(affected_components),
                    now,
                    now,
                ),
            )

            for ev in events:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO incident_events (incident_id, event_id, correlation_reason)
                    VALUES (?, ?, ?)
                    """,
                    (incident_id, ev["event_id"], event_reasons.get(ev["event_id"], "correlated")),
                )

            for cand in candidates:
                conn.execute(
                    """
                    INSERT INTO root_cause_candidates (
                        incident_id, component, hypothesis, rank, score,
                        temporal_score, dependency_score, evidence_score,
                        historical_score, contradiction_score, classification,
                        limitation, supporting_evidence_json, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        incident_id,
                        cand.component,
                        cand.hypothesis,
                        cand.rank,
                        round(cand.score, 4),
                        round(cand.temporal_score, 3),
                        round(cand.dependency_score, 3),
                        round(cand.evidence_score, 3),
                        round(cand.historical_score, 3),
                        round(cand.contradiction_score, 3),
                        cand.classification,
                        cand.limitation,
                        json.dumps(cand.supporting_evidence),
                        now,
                    ),
                )
                for s_ev in cand.supporting_evidence:
                    conn.execute(
                        """
                        INSERT INTO diagnostic_evidence (
                            incident_id, candidate_component, evidence_kind, summary, weight, created_at
                        )
                        VALUES (?, ?, 'supporting', ?, 1.0, ?)
                        """,
                        (incident_id, cand.component, s_ev, now),
                    )
                for c_ev in cand.contradictory_evidence:
                    conn.execute(
                        """
                        INSERT INTO diagnostic_evidence (
                            incident_id, candidate_component, evidence_kind, summary, weight, created_at
                        )
                        VALUES (?, ?, 'contradictory', ?, -1.0, ?)
                        """,
                        (incident_id, cand.component, c_ev, now),
                    )

            for m_ev in missing_evidence:
                conn.execute(
                    """
                    INSERT INTO diagnostic_evidence (
                        incident_id, candidate_component, evidence_kind, summary, weight, created_at
                    )
                    VALUES (?, NULL, 'missing', ?, 0.0, ?)
                    """,
                    (incident_id, m_ev, now),
                )

            conn.commit()
        finally:
            conn.close()

        report = self.get_incident_report(incident_id)
        if report and use_ai_explanation:
            self.generate_ai_explanation(incident_id, use_llm=True)
            report = self.get_incident_report(incident_id)
        return report or {"incident_id": incident_id}

    # ------------------------------------------------------------------
    # Plan 5: Judge-Facing Evidence-Based RCA Report
    # ------------------------------------------------------------------
    def list_incidents(self, limit: int = 30) -> List[Dict[str, Any]]:
        conn = get_rca_conn(self.db_path)
        try:
            rows = conn.execute(
                """
                SELECT incident_id, title, severity, status, window_start, window_end,
                       primary_root_cause, confidence_level, confidence_score,
                       affected_components_json, created_at, updated_at
                FROM incidents
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (max(1, min(int(limit), 100)),),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                try:
                    d["affected_components"] = json.loads(d.pop("affected_components_json") or "[]")
                except Exception:
                    d["affected_components"] = []
                out.append(d)
            return out
        finally:
            conn.close()

    def get_incident_report(self, incident_id: str) -> Optional[Dict[str, Any]]:
        conn = get_rca_conn(self.db_path)
        try:
            inc = conn.execute("SELECT * FROM incidents WHERE incident_id = ?", (incident_id,)).fetchone()
            if not inc:
                return None
            inc_d = dict(inc)

            timeline_rows = conn.execute(
                """
                SELECT se.event_id, se.timestamp, se.source, se.component, se.event_type,
                       se.severity, se.message, se.process_id, se.correlation_id,
                       se.evidence_json, ie.correlation_reason
                FROM incident_events ie
                JOIN system_events se ON se.event_id = ie.event_id
                WHERE ie.incident_id = ?
                ORDER BY se.timestamp ASC
                """,
                (incident_id,),
            ).fetchall()
            timeline = []
            for r in timeline_rows:
                item = dict(r)
                try:
                    item["evidence"] = json.loads(item.pop("evidence_json") or "{}")
                except Exception:
                    item["evidence"] = {}
                timeline.append(item)

            cand_rows = conn.execute(
                """
                SELECT * FROM root_cause_candidates
                WHERE incident_id = ?
                ORDER BY rank ASC
                """,
                (incident_id,),
            ).fetchall()
            candidates = []
            for r in cand_rows:
                c = dict(r)
                try:
                    c["supporting_evidence"] = json.loads(c.pop("supporting_evidence_json") or "[]")
                except Exception:
                    c["supporting_evidence"] = []
                c["breakdown"] = {
                    "T_temporal": c.pop("temporal_score"),
                    "D_dependency": c.pop("dependency_score"),
                    "E_evidence": c.pop("evidence_score"),
                    "H_historical": c.pop("historical_score"),
                    "C_contradiction": c.pop("contradiction_score"),
                }
                candidates.append(c)

            ev_rows = conn.execute(
                "SELECT * FROM diagnostic_evidence WHERE incident_id = ? ORDER BY id ASC",
                (incident_id,),
            ).fetchall()
            supporting_evidence = [r["summary"] for r in ev_rows if r["evidence_kind"] == "supporting"]
            contradictory_evidence = [r["summary"] for r in ev_rows if r["evidence_kind"] == "contradictory"]
            missing_evidence = [r["summary"] for r in ev_rows if r["evidence_kind"] == "missing"]

            repairs = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM repair_actions WHERE incident_id = ? ORDER BY id DESC",
                    (incident_id,),
                ).fetchall()
            ]
            verifications = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM verification_results WHERE incident_id = ? ORDER BY id DESC",
                    (incident_id,),
                ).fetchall()
            ]

            affected_components = json.loads(inc_d.get("affected_components_json") or "[]")
            ai_exp = None
            if inc_d.get("ai_explanation_json"):
                try:
                    ai_exp = json.loads(inc_d["ai_explanation_json"])
                except Exception:
                    ai_exp = None

            return {
                "incident_id": inc_d["incident_id"],
                "title": inc_d["title"],
                "severity": inc_d["severity"],
                "status": inc_d["status"],
                "window_start": inc_d["window_start"],
                "window_end": inc_d["window_end"],
                "correlation_strategy": inc_d["correlation_strategy"],
                "most_likely_root_cause": inc_d["primary_root_cause"],
                "why_selected": inc_d["why_selected"],
                "confidence_level": inc_d["confidence_level"],
                "confidence_score": inc_d["confidence_score"],
                "confidence_explanation": inc_d["confidence_explanation"],
                "supporting_evidence": list(dict.fromkeys(supporting_evidence)),
                "contradictory_evidence": list(dict.fromkeys(contradictory_evidence)),
                "missing_evidence": list(dict.fromkeys(missing_evidence)),
                "timeline": timeline,
                "affected_components": affected_components,
                "dependency_graph": self.graph_store.serialize_graph(affected_components),
                "candidates": candidates,
                "alternative_causes": candidates[1:],
                "recommended_resolution": inc_d["recommended_resolution"],
                "next_diagnostic_step": inc_d["next_diagnostic_step"],
                "repair_history": repairs,
                "post_repair_verification": verifications,
                "ai_explanation": ai_exp,
                "scoring_formula": "S(c) = w1*T + w2*D + w3*E + w4*H - w5*C",
                "scoring_weights": DEFAULT_WEIGHTS,
                "created_at": inc_d["created_at"],
                "updated_at": inc_d["updated_at"],
            }
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Plan 6: AI Explanation (strictly additive, never confirms diagnosis)
    # ------------------------------------------------------------------
    def generate_ai_explanation(self, incident_id: str, use_llm: bool = True) -> Optional[Dict[str, Any]]:
        report = self.get_incident_report(incident_id)
        if not report:
            return None
        explanation = explain_rca_package(report, use_llm=use_llm)
        conn = get_rca_conn(self.db_path)
        try:
            conn.execute(
                "UPDATE incidents SET ai_explanation_json = ?, updated_at = ? WHERE incident_id = ?",
                (json.dumps(explanation), utc_now_iso(), incident_id),
            )
            conn.commit()
        finally:
            conn.close()
        return explanation

    # ------------------------------------------------------------------
    # Admin-gated Repair History & Post-Repair Verification
    # ------------------------------------------------------------------
    def record_repair_action(
        self,
        incident_id: str,
        action_title: str,
        command: Optional[str] = None,
        approved_by: Optional[str] = None,
        execution_status: str = "PROPOSED",
        output: str = "",
        error: str = "",
    ) -> Dict[str, Any]:
        now = utc_now_iso()
        approval_status = "APPROVED_BY_ADMIN" if approved_by else "PENDING_ADMIN_APPROVAL"
        conn = get_rca_conn(self.db_path)
        try:
            cur = conn.execute(
                """
                INSERT INTO repair_actions (
                    incident_id, action_title, command, approval_status,
                    execution_status, approved_by, output, error, created_at, executed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    incident_id,
                    action_title,
                    command or "",
                    approval_status,
                    execution_status,
                    approved_by,
                    output[:4000],
                    error[:4000],
                    now,
                    now if execution_status in ("EXECUTED", "FAILED") else None,
                ),
            )
            conn.commit()
            return {"id": int(cur.lastrowid or 0), "approval_status": approval_status, "execution_status": execution_status}
        finally:
            conn.close()

    def run_post_repair_verification(
        self,
        incident_id: str,
        repair_action_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Run real deterministic post-repair probes (DB + API + Network + Resources)."""
        now = utc_now_iso()
        db_issues = collect_database_health(db_path=self.db_path)
        api_issues = collect_api_health()
        net_issues = collect_network_health()
        proc = collect_process_metrics()

        checks = [
            ("Database Health Probe", len(db_issues) == 0, "Database responsive and intact" if not db_issues else db_issues[0].message),
            ("Backend API /health Probe", len(api_issues) == 0, "API /health returned 200 OK" if not api_issues else api_issues[0].message),
            ("Network & DNS Probe", len(net_issues) == 0, "DNS & TCP connectivity healthy" if not net_issues else net_issues[0].message),
            (
                "Host Resource Pressure Check",
                proc["telemetry"]["cpu_percent"] < 90 and proc["telemetry"]["memory_percent"] < 92,
                f"CPU={proc['telemetry']['cpu_percent']:.1f}%, RAM={proc['telemetry']['memory_percent']:.1f}%",
            ),
        ]

        all_passed = all(c[1] for c in checks)
        conn = get_rca_conn(self.db_path)
        try:
            saved = []
            for name, passed, details in checks:
                conn.execute(
                    """
                    INSERT INTO verification_results (
                        incident_id, repair_action_id, check_name, passed, details, metrics_json, verified_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        incident_id,
                        repair_action_id,
                        name,
                        1 if passed else 0,
                        details,
                        json.dumps(proc["telemetry"], default=str),
                        now,
                    ),
                )
                saved.append({"check_name": name, "passed": passed, "details": details, "verified_at": now})

            new_status = "Verified resolved" if all_passed else "Verification incomplete — issues persist"
            conn.execute(
                "UPDATE incidents SET status = ?, updated_at = ? WHERE incident_id = ?",
                (new_status, now, incident_id),
            )
            conn.commit()
            return {"incident_id": incident_id, "all_passed": all_passed, "status": new_status, "checks": saved}
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Judge Demo Scenario (Realistic Cascading Failure)
    # ------------------------------------------------------------------
    def run_cascading_demo_scenario(self) -> Dict[str, Any]:
        """Inject a realistic 4-event cascading failure within a 10-second window and run full RCA."""
        base = datetime.now(timezone.utc) - timedelta(seconds=12)
        cid = new_correlation_id()

        scenario_events = [
            UnifiedEvent(
                timestamp=(base + timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                source="windows_service_monitor",
                component="database_service",
                event_type="SERVICE_STOPPED",
                severity="CRITICAL",
                message="Database service (postgresql-x64) stopped unexpectedly with exit code 1067",
                process_id=4120,
                correlation_id=None,
                evidence={"service_name": "postgresql", "exit_code": 1067, "scenario": "demo_cascade"},
            ),
            UnifiedEvent(
                timestamp=(base + timedelta(seconds=3)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                source="database_monitor",
                component="database_connection",
                event_type="CONNECTION_TIMEOUT",
                severity="HIGH",
                message="Database connection timed out after 30s connecting to localhost:5432",
                process_id=None,
                correlation_id=cid,
                evidence={"timeout_seconds": 30, "database_host": "localhost", "port": 5432},
            ),
            UnifiedEvent(
                timestamp=(base + timedelta(seconds=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                source="api_monitor",
                component="backend_api",
                event_type="HTTP_500",
                severity="HIGH",
                message="Backend API returned HTTP 500 Internal Server Error on /api/diagnose",
                process_id=8824,
                correlation_id=cid,
                evidence={"status_code": 500, "endpoint": "/api/diagnose", "latency_ms": 3012},
            ),
            UnifiedEvent(
                timestamp=(base + timedelta(seconds=8)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                source="windows_event_log",
                component="application",
                event_type="APPLICATION_CRASH",
                severity="HIGH",
                message="Host application terminated due to unhandled upstream API 500 exception",
                process_id=8824,
                correlation_id=cid,
                evidence={"log_name": "Application", "event_id_code": 1000},
            ),
        ]

        stored_dicts = []
        for ev in scenario_events:
            insert_system_event(ev, db_path=self.db_path)
            stored_dicts.append(ev.to_dict())

        # Also seed a realistic CPU spike series in AnomalyDetector so judges see the anomaly chart
        for i, val in enumerate([24.0, 26.5, 25.0, 27.2, 26.1, 28.0, 94.5]):
            self.anomaly_detector.record_sample(
                cpu_percent=val,
                memory_percent=52.0 + i * 2.5,
                api_latency_ms=110.0 if i < 6 else 3012.0,
                disk_percent=78.0,
                top_process_pid=4120 if i == 6 else 1024,
                top_process_name="postgres.exe" if i == 6 else "python.exe",
                timestamp=(base + timedelta(seconds=i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                persist=(i == 6),
            )

        G = self.graph_store.load_graph()
        groups = self.correlator.correlate(stored_dicts, dependency_graph=G)
        grp = groups[0]
        report = self._build_and_save_incident(
            events=grp.events,
            strategy=grp.strategy,
            window_start=grp.window_start,
            window_end=grp.window_end,
            event_reasons=grp.reasons,
            anomalies=self.anomaly_detector.get_recent_anomalies(limit=10),
            use_ai_explanation=False,
        )
        # Generate explanation (uses deterministic fallback instantly or Gemini if requested)
        self.generate_ai_explanation(report["incident_id"], use_llm=False)
        return self.get_incident_report(report["incident_id"]) or report

    def get_overview(self) -> Dict[str, Any]:
        conn = get_rca_conn(self.db_path)
        try:
            events_cnt = int(conn.execute("SELECT COUNT(*) FROM system_events").fetchone()[0] or 0)
            inc_cnt = int(conn.execute("SELECT COUNT(*) FROM incidents").fetchone()[0] or 0)
            anom_cnt = int(conn.execute("SELECT COUNT(*) FROM anomaly_records").fetchone()[0] or 0)
            comp_cnt = int(conn.execute("SELECT COUNT(*) FROM components").fetchone()[0] or 0)
            dep_cnt = int(conn.execute("SELECT COUNT(*) FROM component_dependencies").fetchone()[0] or 0)
        finally:
            conn.close()
        return {
            "counts": {
                "system_events": events_cnt,
                "incidents": inc_cnt,
                "anomalies": anom_cnt,
                "components": comp_cnt,
                "dependencies": dep_cnt,
            },
            "window_seconds": self.correlator.window_seconds,
            "collectors": get_collector_capabilities(),
            "scoring_weights": DEFAULT_WEIGHTS,
        }


_RCA_ENGINE_SINGLETON: Optional[RCAEngine] = None


def get_rca_engine() -> RCAEngine:
    global _RCA_ENGINE_SINGLETON
    if _RCA_ENGINE_SINGLETON is None:
        _RCA_ENGINE_SINGLETON = RCAEngine()
    return _RCA_ENGINE_SINGLETON
