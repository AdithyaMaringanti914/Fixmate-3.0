"""Plan 2: Event Correlation Engine.

Groups related failures using three complementary strategies:
A. Time-based correlation (configurable sliding window, default 30 seconds)
B. Dependency-based correlation (connected components on the NetworkX graph)
C. Correlation identifiers (shared ``correlation_id`` for FIXMATE internal requests;
   never fabricates shared request identity for external events).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set

import networkx as nx


def parse_iso_ts(ts: str) -> float:
    try:
        norm = ts.replace("Z", "+00:00")
        dt = datetime.fromisoformat(norm)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return datetime.now(timezone.utc).timestamp()


@dataclass
class CorrelatedGroup:
    events: List[Dict[str, Any]]
    strategy: str
    window_start: str
    window_end: str
    reasons: Dict[str, str] = field(default_factory=dict)  # event_id -> correlation reason


class EventCorrelationEngine:
    """Correlates raw UnifiedEvent dicts into incident candidate groups."""

    def __init__(self, window_seconds: int = 30) -> None:
        self.window_seconds = max(5, int(window_seconds))

    def correlate(
        self,
        events: List[Dict[str, Any]],
        dependency_graph: Optional[nx.DiGraph] = None,
    ) -> List[CorrelatedGroup]:
        if not events:
            return []

        # Sort chronologically
        sorted_events = sorted(events, key=lambda e: parse_iso_ts(e.get("timestamp", "")))
        n = len(sorted_events)
        parent = list(range(n))

        def find(i: int) -> int:
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        def union(i: int, j: int) -> None:
            ri, rj = find(i), find(j)
            if ri != rj:
                parent[rj] = ri

        reasons: Dict[str, Set[str]] = {e["event_id"]: set() for e in sorted_events}
        undirected = dependency_graph.to_undirected() if dependency_graph is not None else None

        timestamps = [parse_iso_ts(e.get("timestamp", "")) for e in sorted_events]

        for i in range(n):
            ei = sorted_events[i]
            for j in range(i + 1, n):
                ej = sorted_events[j]
                dt = abs(timestamps[j] - timestamps[i])

                # Strategy C: Explicit correlation_id match (highest fidelity, internal requests)
                cid_i = ei.get("correlation_id")
                cid_j = ej.get("correlation_id")
                if cid_i and cid_j and cid_i == cid_j:
                    union(i, j)
                    reasons[ei["event_id"]].add(f"shared correlation_id ({cid_i})")
                    reasons[ej["event_id"]].add(f"shared correlation_id ({cid_j})")
                    continue

                # Beyond time window -> stop inner loop (events are sorted by timestamp)
                if dt > self.window_seconds:
                    break

                # Strategy B: Dependency-based correlation within time window
                comp_i = ei.get("component", "")
                comp_j = ej.get("component", "")
                dep_linked = False
                if comp_i == comp_j:
                    dep_linked = True
                elif undirected is not None and comp_i in undirected and comp_j in undirected:
                    try:
                        if nx.has_path(undirected, comp_i, comp_j):
                            dep_linked = True
                    except Exception:
                        pass

                # Also link by shared process_id within window for external apps
                pid_i = ei.get("process_id")
                pid_j = ej.get("process_id")
                pid_linked = bool(pid_i and pid_j and pid_i == pid_j)

                if dep_linked:
                    union(i, j)
                    reasons[ei["event_id"]].add(f"dependency+window ({int(dt)}s)")
                    reasons[ej["event_id"]].add(f"dependency+window ({int(dt)}s)")
                elif pid_linked:
                    union(i, j)
                    reasons[ei["event_id"]].add(f"shared process_id ({pid_i}) within {int(dt)}s")
                    reasons[ej["event_id"]].add(f"shared process_id ({pid_j}) within {int(dt)}s")
                elif dt <= self.window_seconds:
                    # Strategy A: Time-based correlation for high/critical co-occurring failures
                    if ei.get("severity") in ("HIGH", "CRITICAL") and ej.get("severity") in ("HIGH", "CRITICAL"):
                        union(i, j)
                        reasons[ei["event_id"]].add(f"time_window ({int(dt)}s)")
                        reasons[ej["event_id"]].add(f"time_window ({int(dt)}s)")

        clusters: Dict[int, List[Dict[str, Any]]] = {}
        for idx, ev in enumerate(sorted_events):
            root = find(idx)
            clusters.setdefault(root, []).append(ev)

        groups: List[CorrelatedGroup] = []
        for cluster_events in clusters.values():
            cluster_events.sort(key=lambda e: parse_iso_ts(e.get("timestamp", "")))
            ev_reasons = {
                e["event_id"]: "; ".join(sorted(reasons.get(e["event_id"], set()))) or "standalone_event"
                for e in cluster_events
            }
            all_reason_text = " ".join(ev_reasons.values())
            if "correlation_id" in all_reason_text:
                strat = "correlation_id+dependency+time_window"
            elif "dependency" in all_reason_text:
                strat = f"dependency+time_window({self.window_seconds}s)"
            else:
                strat = f"time_window({self.window_seconds}s)"

            groups.append(
                CorrelatedGroup(
                    events=cluster_events,
                    strategy=strat,
                    window_start=cluster_events[0].get("timestamp", ""),
                    window_end=cluster_events[-1].get("timestamp", ""),
                    reasons=ev_reasons,
                )
            )
        return groups
