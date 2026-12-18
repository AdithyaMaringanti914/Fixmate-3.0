"""
Portmaster-Inspired Network Connection & Event Monitor for FIXMATE.

Strictly distinguishes:
1. OBSERVED_CONNECTION (from OS connection inventory — NEVER invents allow/block!)
2. WFP_FILTERING_EVENT (from WFP event source)
3. CONFIRMED_ALLOW
4. CONFIRMED_BLOCK
"""

from __future__ import annotations

import csv
import io
import json
import socket
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None

from wfp_firewall_migrations import get_wfp_conn, run_wfp_firewall_migrations


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ConnectionMonitor:
    def __init__(self, db_path: Optional[Path | str] = None, max_queue_size: int = 500) -> None:
        self.db_path = db_path
        run_wfp_firewall_migrations(self.db_path)
        self._event_queue: deque = deque(maxlen=max_queue_size)

    def snapshot_live_connections(self, limit: int = 100, persist: bool = False) -> List[Dict[str, Any]]:
        """Enumerate live TCP/UDP connections via Windows OS APIs (psutil). Marks decision as OBSERVED_ONLY."""
        if psutil is None:
            return []
        conns = []
        proc_cache: Dict[int, Dict[str, str]] = {}
        try:
            raw = psutil.net_connections(kind="inet")
        except Exception:
            return []

        now = _utc_now()
        for c in raw:
            pid = c.pid or 0
            if pid not in proc_cache:
                name, exe = "System" if pid in (0, 4) else "unknown", ""
                if pid > 4:
                    try:
                        p = psutil.Process(pid)
                        name = p.name()
                        exe = p.exe() or ""
                    except Exception:
                        pass
                proc_cache[pid] = {"name": name, "exe": exe}

            proto = "TCP" if c.type == socket.SOCK_STREAM else "UDP"
            local_ip = getattr(c.laddr, "ip", "") if c.laddr else ""
            local_port = int(getattr(c.laddr, "port", 0) or 0) if c.laddr else 0
            remote_ip = getattr(c.raddr, "ip", "") if c.raddr else ""
            remote_port = int(getattr(c.raddr, "port", 0) or 0) if c.raddr else 0
            direction = "INBOUND" if (c.status == "LISTEN" or not remote_ip) else "OUTBOUND"

            entry = {
                "timestamp": now,
                "application": proc_cache[pid]["name"],
                "pid": pid,
                "executable_path": proc_cache[pid]["exe"],
                "local_ip": local_ip,
                "local_port": local_port,
                "remote_ip": remote_ip,
                "remote_port": remote_port,
                "protocol": proto,
                "direction": direction,
                "state": c.status or "NONE",
                "domain": "",
                "associated_rule_id": 0,
                "event_source": "connection_inventory",
                "observed_decision": "OBSERVED_ONLY",
            }
            conns.append(entry)
            if len(conns) >= limit:
                break

        if persist and conns:
            self._persist_connections(conns[:50])
        return conns

    def _persist_connections(self, entries: List[Dict[str, Any]]) -> None:
        conn = get_wfp_conn(self.db_path)
        try:
            for e in entries:
                conn.execute(
                    """
                    INSERT INTO wfp_connection_history
                    (timestamp, application, pid, executable_path, local_ip, remote_ip,
                     local_port, remote_port, protocol, direction, state, domain,
                     associated_rule_id, event_source, observed_decision)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        e["timestamp"], e["application"], e["pid"], e["executable_path"],
                        e["local_ip"], e["remote_ip"], e["local_port"], e["remote_port"],
                        e["protocol"], e["direction"], e["state"], e["domain"],
                        e["associated_rule_id"], e["event_source"], e["observed_decision"],
                    ),
                )
            conn.commit()
        finally:
            conn.close()

    def record_filtering_event(
        self,
        *,
        event_type: str,
        decision: str,
        decision_confirmed: bool,
        application: str,
        executable_path: str = "",
        pid: int = 0,
        direction: str = "OUTBOUND",
        protocol: str = "TCP",
        local_ip: str = "",
        local_port: int = 0,
        remote_ip: str = "",
        remote_port: int = 0,
        domain: str = "",
        rule_id: int = 0,
        wfp_filter_id: int = 0,
        details: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Record an explicit WFP filtering event (CONFIRMED_ALLOW, CONFIRMED_BLOCK, or WFP_FILTERING_EVENT)."""
        now = _utc_now()
        ev = {
            "timestamp": now,
            "event_type": event_type,
            "decision": decision.upper(),
            "decision_confirmed": bool(decision_confirmed),
            "application": application,
            "executable_path": executable_path,
            "pid": int(pid),
            "direction": direction.upper(),
            "protocol": protocol.upper(),
            "local_ip": local_ip,
            "local_port": int(local_port),
            "remote_ip": remote_ip,
            "remote_port": int(remote_port),
            "domain": domain,
            "rule_id": int(rule_id),
            "wfp_filter_id": int(wfp_filter_id),
            "details": details or {},
        }
        self._event_queue.appendleft(ev)

        conn = get_wfp_conn(self.db_path)
        try:
            cur = conn.execute(
                """
                INSERT INTO wfp_network_events
                (timestamp, event_type, decision, decision_confirmed, application, executable_path,
                 pid, direction, protocol, local_ip, local_port, remote_ip, remote_port,
                 domain, rule_id, wfp_filter_id, details_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now, ev["event_type"], ev["decision"], 1 if ev["decision_confirmed"] else 0,
                    ev["application"], ev["executable_path"], ev["pid"], ev["direction"],
                    ev["protocol"], ev["local_ip"], ev["local_port"], ev["remote_ip"],
                    ev["remote_port"], ev["domain"], ev["rule_id"], ev["wfp_filter_id"],
                    json.dumps(ev["details"]),
                ),
            )
            ev["id"] = int(cur.lastrowid or 0)
            conn.commit()
        finally:
            conn.close()
        return ev

    def list_events(self, decision: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
        conn = get_wfp_conn(self.db_path)
        try:
            if decision:
                rows = conn.execute(
                    "SELECT * FROM wfp_network_events WHERE decision = ? ORDER BY id DESC LIMIT ?",
                    (decision.upper(), max(1, min(int(limit), 500))),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM wfp_network_events ORDER BY id DESC LIMIT ?",
                    (max(1, min(int(limit), 500)),),
                ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["decision_confirmed"] = bool(d["decision_confirmed"])
                d["details"] = json.loads(d.pop("details_json") or "{}")
                out.append(d)
            return out
        finally:
            conn.close()

    def get_history(self, limit: int = 100) -> List[Dict[str, Any]]:
        conn = get_wfp_conn(self.db_path)
        try:
            rows = conn.execute(
                "SELECT * FROM wfp_connection_history ORDER BY id DESC LIMIT ?",
                (max(1, min(int(limit), 500)),),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_bandwidth_stats(self) -> Dict[str, Any]:
        if psutil is None:
            return {"supported": False}
        io_c = psutil.net_io_counters()
        return {
            "supported": True,
            "bytes_sent": int(io_c.bytes_sent),
            "bytes_recv": int(io_c.bytes_recv),
            "packets_sent": int(io_c.packets_sent),
            "packets_recv": int(io_c.packets_recv),
        }

    def export_history_csv(self, limit: int = 500) -> str:
        rows = self.get_history(limit=limit)
        buf = io.StringIO()
        fields = [
            "timestamp", "application", "pid", "executable_path", "local_ip", "local_port",
            "remote_ip", "remote_port", "protocol", "direction", "state", "domain",
            "event_source", "observed_decision",
        ]
        writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow(r)
        return buf.getvalue()
