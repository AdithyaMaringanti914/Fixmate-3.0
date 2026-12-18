"""Plan 3: Dependency Graph (NetworkX + SQLite) & Deterministic Root Cause Ranking Engine.

Implements the transparent evidence-based candidate scoring model:

    S(c) = w1*T + w2*D + w3*E + w4*H - w5*C

Where:
- T: Temporal precedence (0..1)
- D: Dependency relationship / upstream centrality to affected nodes (0..1)
- E: Direct supporting evidence strength (0..1)
- H: Historical consistency from past incidents/outcomes (0..1)
- C: Contradictory evidence penalty (0..1)
- w: Configurable weights

Note: S(c) is a deterministic candidate-ranking score, NOT a proven probability.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import networkx as nx

from rca.correlator import parse_iso_ts
from rca.schema import get_rca_conn, init_rca_db, seed_default_components, utc_now_iso


DEFAULT_WEIGHTS = {
    "w1_temporal": 0.28,
    "w2_dependency": 0.30,
    "w3_evidence": 0.26,
    "w4_historical": 0.16,
    "w5_contradiction": 0.25,
}

# Deterministic known failure relationship rules
KNOWN_FAILURE_RULES: Dict[str, Dict[str, Any]] = {
    "database_service": {
        "title": "Database service unavailable",
        "resolution": "Verify database service health, inspect its startup/error logs, and restore service availability after administrator review.",
        "next_step": "Check database service status and inspect the last 50 lines of database engine logs.",
    },
    "database_connection": {
        "title": "Database connection pool or timeout failure",
        "resolution": "Check active DB connections, lock contention, credentials, and network reachability to the database host.",
        "next_step": "Test direct database connectivity and inspect connection pool saturation.",
    },
    "network_stack": {
        "title": "Network or DNS resolution failure",
        "resolution": "Verify DNS resolver service (Dnscache), network adapter status, gateway connectivity, and firewall rules.",
        "next_step": "Run DNS lookup and TCP reachability checks against local gateway and target hosts.",
    },
    "windows_services": {
        "title": "Critical Windows service failure",
        "resolution": "Inspect Windows Service Control Manager events and restart the stopped automatic service with administrator approval.",
        "next_step": "Query Windows Event Log (System) for Service Control Manager error codes.",
    },
    "host_resources": {
        "title": "Host resource exhaustion (CPU / Memory / Disk)",
        "resolution": "Identify the top resource-consuming process, verify whether it is a leak or runaway workload, and reclaim resources safely.",
        "next_step": "Capture per-process CPU, memory handle counts, and disk I/O over a 60-second window.",
    },
    "backend_api": {
        "title": "Backend API application error",
        "resolution": "Inspect Flask/API exception tracebacks, verify upstream dependencies, and restart the API worker if required.",
        "next_step": "Check API error logs matching the incident correlation ID and confirm database health.",
    },
    "application": {
        "title": "Host application crash or runtime exception",
        "resolution": "Review application crash logs and verify whether upstream API or OS resource failures triggered termination.",
        "next_step": "Inspect Windows Application Event Log and application exception traces.",
    },
    "user_interface": {
        "title": "Frontend UI rendering or request failure",
        "resolution": "Check browser/WebView console errors and confirm Backend API reachability.",
        "next_step": "Verify `/health` endpoint responsiveness and inspect client network traces.",
    },
}


@dataclass
class RankedCandidate:
    component: str
    hypothesis: str
    rank: int
    score: float
    temporal_score: float
    dependency_score: float
    evidence_score: float
    historical_score: float
    contradiction_score: float
    classification: str
    limitation: str
    supporting_evidence: List[str] = field(default_factory=list)
    contradictory_evidence: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "component": self.component,
            "hypothesis": self.hypothesis,
            "rank": self.rank,
            "score": round(self.score, 4),
            "breakdown": {
                "T_temporal": round(self.temporal_score, 3),
                "D_dependency": round(self.dependency_score, 3),
                "E_evidence": round(self.evidence_score, 3),
                "H_historical": round(self.historical_score, 3),
                "C_contradiction": round(self.contradiction_score, 3),
            },
            "classification": self.classification,
            "limitation": self.limitation,
            "supporting_evidence": self.supporting_evidence,
            "contradictory_evidence": self.contradictory_evidence,
        }


class DependencyGraphStore:
    """Loads and persists the component dependency graph in SQLite + NetworkX."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = db_path
        init_rca_db(db_path)
        seed_default_components(db_path)

    def load_graph(self) -> nx.DiGraph:
        """Build a NetworkX DiGraph where edge u -> v means 'u depends_on v'.

        Therefore, failure in ``v`` (upstream dependency) propagates to ``u`` (downstream).
        """
        G = nx.DiGraph()
        conn = get_rca_conn(self.db_path)
        try:
            for row in conn.execute("SELECT * FROM components").fetchall():
                G.add_node(
                    row["component_id"],
                    name=row["name"],
                    component_type=row["component_type"],
                    layer=row["layer"],
                    description=row["description"],
                )
            for row in conn.execute("SELECT * FROM component_dependencies").fetchall():
                G.add_edge(
                    row["source_component"],
                    row["target_component"],
                    relationship=row["relationship"],
                    weight=float(row["weight"] or 1.0),
                )
        finally:
            conn.close()
        return G

    def add_dependency(
        self,
        source_component: str,
        target_component: str,
        relationship: str = "depends_on",
        weight: float = 1.0,
    ) -> None:
        now = utc_now_iso()
        conn = get_rca_conn(self.db_path)
        try:
            for cid in (source_component, target_component):
                conn.execute(
                    """
                    INSERT OR IGNORE INTO components
                    (component_id, name, component_type, layer, description, updated_at)
                    VALUES (?, ?, 'custom', 3, ?, ?)
                    """,
                    (cid, cid.replace("_", " ").title(), f"Component {cid}", now),
                )
            conn.execute(
                """
                INSERT OR REPLACE INTO component_dependencies
                (source_component, target_component, relationship, weight)
                VALUES (?, ?, ?, ?)
                """,
                (source_component, target_component, relationship, float(weight)),
            )
            conn.commit()
        finally:
            conn.close()

    def serialize_graph(self, affected_components: Optional[List[str]] = None) -> Dict[str, Any]:
        G = self.load_graph()
        affected = set(affected_components or [])
        nodes = [
            {
                "id": nid,
                "name": data.get("name", nid),
                "type": data.get("component_type", "component"),
                "layer": data.get("layer", 3),
                "affected": nid in affected,
            }
            for nid, data in G.nodes(data=True)
        ]
        edges = [
            {
                "source": u,
                "target": v,
                "relationship": data.get("relationship", "depends_on"),
                "weight": data.get("weight", 1.0),
            }
            for u, v, data in G.edges(data=True)
        ]
        return {"nodes": nodes, "edges": edges}


class RootCauseRanker:
    """Deterministic graph + rule-based root cause candidate ranker."""

    def __init__(
        self,
        graph_store: DependencyGraphStore,
        weights: Optional[Dict[str, float]] = None,
        db_path: Optional[Path] = None,
    ) -> None:
        self.graph_store = graph_store
        self.weights = dict(DEFAULT_WEIGHTS)
        if weights:
            self.weights.update(weights)
        self.db_path = db_path

    def rank_candidates(
        self,
        events: List[Dict[str, Any]],
        anomalies: Optional[List[Dict[str, Any]]] = None,
    ) -> Tuple[List[RankedCandidate], List[str]]:
        """Score every affected component using S(c) = w1*T + w2*D + w3*E + w4*H - w5*C."""
        if not events:
            return [], []

        G = self.graph_store.load_graph()
        sorted_events = sorted(events, key=lambda e: parse_iso_ts(e.get("timestamp", "")))
        t_min = parse_iso_ts(sorted_events[0].get("timestamp", ""))
        t_max = parse_iso_ts(sorted_events[-1].get("timestamp", ""))
        t_span = max(1.0, t_max - t_min)

        by_component: Dict[str, List[Dict[str, Any]]] = {}
        for ev in sorted_events:
            comp = ev.get("component") or "unknown"
            by_component.setdefault(comp, []).append(ev)

        affected_components = list(by_component.keys())
        historical_counts = self._get_historical_root_cause_counts()
        total_hist = sum(historical_counts.values()) or 1

        candidates: List[RankedCandidate] = []
        missing_evidence: List[str] = []

        for comp, comp_events in by_component.items():
            # 1. T: Temporal precedence (1.0 if earliest event, decays linearly across window)
            first_ts = parse_iso_ts(comp_events[0].get("timestamp", ""))
            T = max(0.0, min(1.0, 1.0 - ((first_ts - t_min) / t_span))) if len(sorted_events) > 1 else 0.7

            # 2. D: Dependency relationship
            # In G, edge u -> v means u depends_on v.
            # So ancestors of `comp` in G are downstream consumers that DEPEND on `comp`!
            downstream_affected = []
            upstream_affected = []
            if comp in G:
                all_dependents = nx.ancestors(G, comp)  # nodes that directly/transitively depend on comp
                all_dependencies = nx.descendants(G, comp)  # nodes that comp depends on
                downstream_affected = [c for c in affected_components if c != comp and c in all_dependents]
                upstream_affected = [c for c in affected_components if c != comp and c in all_dependencies]

            other_count = max(1, len(affected_components) - 1)
            if len(affected_components) == 1:
                D = 0.5
            else:
                D = len(downstream_affected) / other_count
                # Bonus if comp has no failing upstream dependencies (it's the origin of the chain)
                if not upstream_affected and downstream_affected:
                    D = min(1.0, D + 0.2)

            # 3. E: Direct supporting evidence strength
            sev_map = {"LOW": 0.25, "MEDIUM": 0.5, "HIGH": 0.8, "CRITICAL": 1.0}
            max_sev = max(sev_map.get(e.get("severity", "MEDIUM"), 0.5) for e in comp_events)
            direct_failure_types = {
                "SERVICE_STOPPED", "CONNECTION_FAILURE", "CONNECTION_TIMEOUT",
                "DATABASE_INTEGRITY_ERROR", "DNS_FAILURE", "CONNECTIVITY_FAILURE",
                "LOW_DISK_SPACE", "APPLICATION_CRASH",
            }
            has_direct = any(e.get("event_type") in direct_failure_types for e in comp_events)
            E = min(1.0, max_sev * (0.85 if has_direct else 0.65) + min(0.15, 0.05 * len(comp_events)))

            # Boost E slightly if an anomaly was also recorded on this component
            comp_anomalies = [a for a in (anomalies or []) if a.get("component") == comp]
            if comp_anomalies:
                E = min(1.0, E + 0.1)

            # 4. H: Historical consistency
            H = min(1.0, historical_counts.get(comp, 0) / total_hist) if historical_counts else 0.0

            # 5. C: Contradictory evidence penalty
            contradictions: List[str] = []
            C = 0.0
            if upstream_affected:
                C += 0.45
                contradictions.append(
                    f"Upstream dependency failed ({', '.join(upstream_affected)}), suggesting {comp} errors may be downstream symptoms."
                )
            if T < 0.35 and len(affected_components) > 1:
                C += 0.25
                contradictions.append(
                    f"Occurred later in the incident timeline than upstream failures."
                )
            C = min(1.0, C)

            score = (
                self.weights["w1_temporal"] * T
                + self.weights["w2_dependency"] * D
                + self.weights["w3_evidence"] * E
                + self.weights["w4_historical"] * H
                - self.weights["w5_contradiction"] * C
            )

            supporting = [f"[{e.get('event_type')}] {e.get('message')}" for e in comp_events[:5]]
            if downstream_affected:
                supporting.append(
                    f"Downstream affected dependents: {', '.join(downstream_affected)}"
                )
            for a in comp_anomalies[:2]:
                supporting.append(f"[ANOMALY/{a.get('algorithm')}] {a.get('message')}")

            rule = KNOWN_FAILURE_RULES.get(comp, {})
            hypothesis = rule.get("title") or f"{comp.replace('_', ' ').title()} failure"
            limitation = (
                contradictions[0]
                if contradictions
                else "Temporal precedence and dependency structure support this candidate, but administrator verification is still required."
            )

            candidates.append(
                RankedCandidate(
                    component=comp,
                    hypothesis=hypothesis,
                    rank=0,
                    score=score,
                    temporal_score=T,
                    dependency_score=D,
                    evidence_score=E,
                    historical_score=H,
                    contradiction_score=C,
                    classification="Alternative candidate",
                    limitation=limitation,
                    supporting_evidence=supporting,
                    contradictory_evidence=contradictions,
                )
            )

        candidates.sort(key=lambda c: c.score, reverse=True)
        for idx, cand in enumerate(candidates, start=1):
            cand.rank = idx
            if idx == 1 and cand.score >= 0.45:
                cand.classification = "Strong candidate"
            elif idx == 1:
                cand.classification = "Leading candidate (needs more evidence)"
            elif cand.contradiction_score >= 0.4:
                cand.classification = "Likely downstream symptom"
            else:
                cand.classification = "Alternative candidate"

        # Identify missing evidence transparently
        sources_seen = {e.get("source") for e in sorted_events}
        if "windows_event_log" not in sources_seen:
            missing_evidence.append("No corroborating Windows Event Log entries captured for this window.")
        if "application_log_monitor" not in sources_seen:
            missing_evidence.append("No application stack trace or log file entries linked to this window.")
        if not any(e.get("correlation_id") for e in sorted_events):
            missing_evidence.append("External events lacked a shared request correlation_id; grouping relied on timestamps and dependencies.")

        return candidates, missing_evidence

    def _get_historical_root_cause_counts(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        try:
            conn = get_rca_conn(self.db_path)
            try:
                rows = conn.execute(
                    """
                    SELECT component, COUNT(*) AS cnt
                    FROM root_cause_candidates
                    WHERE rank = 1
                    GROUP BY component
                    """
                ).fetchall()
                for r in rows:
                    counts[str(r["component"])] = int(r["cnt"] or 0)
            finally:
                conn.close()
        except Exception:
            pass
        return counts
