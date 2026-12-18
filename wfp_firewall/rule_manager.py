"""
Advanced Firewall Rule Engine for FIXMATE.

Supports:
- Full rule CRUD (IPv4/IPv6, TCP/UDP/ANY, INBOUND/OUTBOUND, local/remote IP & port, app exe path, priority, expiry)
- Conflict detection (overlapping rules with opposite actions)
- Policy change preview (dry-run before applying)
- Snapshot backup & rollback
- JSON policy import/export
- Safe dynamic sessions by default (persistent filters require explicit approval)
"""

from __future__ import annotations

import ipaddress
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from wfp_firewall.native_bridge import NativeWFPBridge
from wfp_firewall_migrations import get_wfp_conn, run_wfp_firewall_migrations


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_ip_or_wildcard(addr: str, af: str) -> str:
    val = (addr or "*").strip()
    if val in ("", "*", "0.0.0.0/0", "::/0"):
        return "*"
    net = ipaddress.ip_network(val, strict=False)
    if af == "IPV4" and net.version != 4:
        raise ValueError(f"Address '{val}' is not IPv4.")
    if af == "IPV6" and net.version != 6:
        raise ValueError(f"Address '{val}' is not IPv6.")
    return val


class RuleManager:
    def __init__(
        self,
        db_path: Optional[Path | str] = None,
        native_bridge: Optional[NativeWFPBridge] = None,
    ) -> None:
        self.db_path = db_path
        run_wfp_firewall_migrations(self.db_path)
        self.bridge = native_bridge or NativeWFPBridge()

    def _normalize_rule(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        rule_name = str(payload.get("rule_name") or "").strip()
        if not rule_name:
            raise ValueError("rule_name is required.")

        direction = str(payload.get("direction") or "OUTBOUND").strip().upper()
        if direction not in ("INBOUND", "OUTBOUND"):
            raise ValueError("direction must be INBOUND or OUTBOUND.")

        protocol = str(payload.get("protocol") or "ANY").strip().upper()
        if protocol not in ("ANY", "TCP", "UDP"):
            raise ValueError("protocol must be ANY, TCP, or UDP.")

        af = str(payload.get("address_family") or "IPV4").strip().upper()
        if af not in ("IPV4", "IPV6"):
            raise ValueError("address_family must be IPV4 or IPV6.")

        action = str(payload.get("action") or "ALLOW").strip().upper()
        if action not in ("ALLOW", "BLOCK"):
            raise ValueError("action must be ALLOW or BLOCK.")

        local_addr = _validate_ip_or_wildcard(str(payload.get("local_address") or "*"), af)
        remote_addr = _validate_ip_or_wildcard(str(payload.get("remote_address") or "*"), af)

        local_port = int(payload.get("local_port") or 0)
        remote_port = int(payload.get("remote_port") or 0)
        if not (0 <= local_port <= 65535) or not (0 <= remote_port <= 65535):
            raise ValueError("Ports must be between 0 and 65535.")

        priority = max(1, min(int(payload.get("priority") or 8), 15))
        session_mode = str(payload.get("session_mode") or "DYNAMIC").strip().upper()
        if session_mode not in ("DYNAMIC", "PERSISTENT"):
            session_mode = "DYNAMIC"

        return {
            "rule_name": rule_name[:160],
            "application": str(payload.get("application") or "").strip()[:120],
            "executable_path": str(payload.get("executable_path") or "").strip()[:400],
            "direction": direction,
            "protocol": protocol,
            "address_family": af,
            "local_address": local_addr,
            "remote_address": remote_addr,
            "local_port": local_port,
            "remote_port": remote_port,
            "action": action,
            "priority": priority,
            "enabled": 1 if payload.get("enabled", True) else 0,
            "expires_at": str(payload.get("expires_at") or "").strip(),
            "session_mode": session_mode,
        }

    def list_rules(
        self,
        *,
        search: str = "",
        direction: str = "",
        action: str = "",
        group_by_app: bool = False,
    ) -> Any:
        conn = get_wfp_conn(self.db_path)
        try:
            clauses = []
            params: List[Any] = []
            if search:
                like = f"%{search.strip().lower()}%"
                clauses.append("(LOWER(rule_name) LIKE ? OR LOWER(application) LIKE ? OR LOWER(executable_path) LIKE ? OR LOWER(remote_address) LIKE ?)")
                params.extend([like, like, like, like])
            if direction:
                clauses.append("direction = ?")
                params.append(direction.strip().upper())
            if action:
                clauses.append("action = ?")
                params.append(action.strip().upper())
            where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
            rows = conn.execute(
                f"SELECT * FROM wfp_rules {where} ORDER BY priority DESC, id DESC",
                params,
            ).fetchall()
            rules = [{**dict(r), "enabled": bool(r["enabled"]), "wfp_verified": bool(r["wfp_verified"])} for r in rows]
        finally:
            conn.close()

        if group_by_app:
            grouped: Dict[str, List[Dict[str, Any]]] = {}
            for r in rules:
                key = r.get("application") or r.get("executable_path") or "Global / Network"
                grouped.setdefault(key, []).append(r)
            return grouped
        return rules

    def detect_conflicts(self, candidate: Dict[str, Any], exclude_rule_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Detect existing enabled rules that overlap in scope but have the opposite action."""
        existing = self.list_rules()
        conflicts: List[Dict[str, Any]] = []
        for r in existing:
            if not r["enabled"]:
                continue
            if exclude_rule_id and r["id"] == exclude_rule_id:
                continue
            if r["action"] == candidate["action"]:
                continue
            if r["direction"] != candidate["direction"] or r["address_family"] != candidate["address_family"]:
                continue
            same_app = (r["executable_path"].lower() == candidate["executable_path"].lower()) or (
                not r["executable_path"] or not candidate["executable_path"]
            )
            same_proto = (r["protocol"] == candidate["protocol"]) or (r["protocol"] == "ANY" or candidate["protocol"] == "ANY")
            same_remote = (r["remote_address"] == candidate["remote_address"]) or (
                r["remote_address"] == "*" or candidate["remote_address"] == "*"
            )
            same_port = (r["remote_port"] == candidate["remote_port"]) or (
                r["remote_port"] == 0 or candidate["remote_port"] == 0
            )
            if same_app and same_proto and same_remote and same_port:
                conflicts.append(
                    {
                        "conflicting_rule_id": r["id"],
                        "conflicting_rule_name": r["rule_name"],
                        "conflicting_action": r["action"],
                        "conflicting_priority": r["priority"],
                        "reason": f"Overlaps with enabled {r['action']} rule '{r['rule_name']}' (priority {r['priority']}).",
                    }
                )
        return conflicts

    def preview_rule(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Dry-run validation and conflict analysis without installing or persisting the rule."""
        norm = self._normalize_rule(payload)
        conflicts = self.detect_conflicts(norm)
        return {
            "valid": True,
            "normalized_rule": norm,
            "conflicts": conflicts,
            "has_conflicts": len(conflicts) > 0,
            "wfp_session_mode": norm["session_mode"],
            "safety_note": (
                "Dynamic session filters automatically clean up on service exit/crash."
                if norm["session_mode"] == "DYNAMIC"
                else "Persistent filters survive reboot; ensure recovery testing is complete."
            ),
        }

    def create_snapshot(self, label: str = "auto_backup", actor: str = "admin") -> Dict[str, Any]:
        rules = self.list_rules()
        now = _utc_now()
        conn = get_wfp_conn(self.db_path)
        try:
            cur = conn.execute(
                "INSERT INTO wfp_policy_snapshots (snapshot_label, rules_json, created_by, created_at) VALUES (?, ?, ?, ?)",
                (label[:120], json.dumps(rules), actor, now),
            )
            snap_id = int(cur.lastrowid or 0)
            conn.commit()
            return {"snapshot_id": snap_id, "label": label, "rule_count": len(rules), "created_at": now}
        finally:
            conn.close()

    def create_rule(self, payload: Dict[str, Any], actor: str = "admin") -> Dict[str, Any]:
        norm = self._normalize_rule(payload)
        conflicts = self.detect_conflicts(norm)
        self.create_snapshot(label=f"before_create:{norm['rule_name'][:40]}", actor=actor)

        wfp_res = self.bridge.install_rule_dynamic(norm) if norm["enabled"] else {"installed_in_wfp": False, "wfp_filter_id": 0}
        now = _utc_now()
        conn = get_wfp_conn(self.db_path)
        try:
            cur = conn.execute(
                """
                INSERT INTO wfp_rules
                (rule_name, application, executable_path, direction, protocol, address_family,
                 local_address, remote_address, local_port, remote_port, action, priority,
                 enabled, expires_at, session_mode, wfp_filter_id, wfp_verified, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    norm["rule_name"], norm["application"], norm["executable_path"], norm["direction"],
                    norm["protocol"], norm["address_family"], norm["local_address"], norm["remote_address"],
                    norm["local_port"], norm["remote_port"], norm["action"], norm["priority"],
                    norm["enabled"], norm["expires_at"], norm["session_mode"],
                    int(wfp_res.get("wfp_filter_id") or 0),
                    1 if wfp_res.get("installed_in_wfp") else 0,
                    now, now,
                ),
            )
            rule_id = int(cur.lastrowid or 0)
            conn.commit()
            row = conn.execute("SELECT * FROM wfp_rules WHERE id = ?", (rule_id,)).fetchone()
        finally:
            conn.close()

        return {
            "rule": {**dict(row), "enabled": bool(row["enabled"]), "wfp_verified": bool(row["wfp_verified"])},
            "conflicts": conflicts,
            "wfp_installation": wfp_res,
        }

    def update_rule(self, rule_id: int, payload: Dict[str, Any], actor: str = "admin") -> Optional[Dict[str, Any]]:
        conn = get_wfp_conn(self.db_path)
        try:
            existing = conn.execute("SELECT * FROM wfp_rules WHERE id = ?", (int(rule_id),)).fetchone()
            if not existing:
                return None
            merged = {**dict(existing), **payload}
        finally:
            conn.close()

        norm = self._normalize_rule(merged)
        self.create_snapshot(label=f"before_update:{rule_id}", actor=actor)
        now = _utc_now()
        conn = get_wfp_conn(self.db_path)
        try:
            conn.execute(
                """
                UPDATE wfp_rules
                SET rule_name=?, application=?, executable_path=?, direction=?, protocol=?,
                    address_family=?, local_address=?, remote_address=?, local_port=?,
                    remote_port=?, action=?, priority=?, enabled=?, expires_at=?,
                    session_mode=?, updated_at=?
                WHERE id = ?
                """,
                (
                    norm["rule_name"], norm["application"], norm["executable_path"], norm["direction"],
                    norm["protocol"], norm["address_family"], norm["local_address"], norm["remote_address"],
                    norm["local_port"], norm["remote_port"], norm["action"], norm["priority"],
                    norm["enabled"], norm["expires_at"], norm["session_mode"], now, int(rule_id),
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM wfp_rules WHERE id = ?", (int(rule_id),)).fetchone()
            return {**dict(row), "enabled": bool(row["enabled"]), "wfp_verified": bool(row["wfp_verified"])}
        finally:
            conn.close()

    def delete_rule(self, rule_id: int, actor: str = "admin") -> bool:
        self.create_snapshot(label=f"before_delete:{rule_id}", actor=actor)
        conn = get_wfp_conn(self.db_path)
        try:
            cur = conn.execute(
                "DELETE FROM wfp_rules WHERE id = ? AND owner_tag = 'FIXMATE_WFP'",
                (int(rule_id),),
            )
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()

    def rollback_to_snapshot(self, snapshot_id: Optional[int] = None, actor: str = "admin") -> Dict[str, Any]:
        conn = get_wfp_conn(self.db_path)
        try:
            if snapshot_id:
                snap = conn.execute("SELECT * FROM wfp_policy_snapshots WHERE id = ?", (int(snapshot_id),)).fetchone()
            else:
                snap = conn.execute("SELECT * FROM wfp_policy_snapshots ORDER BY id DESC LIMIT 1").fetchone()
            if not snap:
                return {"success": False, "error": "No policy snapshot available for rollback."}

            restored_rules = json.loads(snap["rules_json"] or "[]")
            now = _utc_now()
            conn.execute("DELETE FROM wfp_rules WHERE owner_tag = 'FIXMATE_WFP'")
            for r in restored_rules:
                conn.execute(
                    """
                    INSERT INTO wfp_rules
                    (rule_name, application, executable_path, direction, protocol, address_family,
                     local_address, remote_address, local_port, remote_port, action, priority,
                     enabled, expires_at, session_mode, wfp_filter_id, wfp_verified, owner_tag, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'FIXMATE_WFP', ?, ?)
                    """,
                    (
                        r.get("rule_name", "Restored Rule"), r.get("application", ""), r.get("executable_path", ""),
                        r.get("direction", "OUTBOUND"), r.get("protocol", "ANY"), r.get("address_family", "IPV4"),
                        r.get("local_address", "*"), r.get("remote_address", "*"),
                        int(r.get("local_port") or 0), int(r.get("remote_port") or 0),
                        r.get("action", "ALLOW"), int(r.get("priority") or 8),
                        1 if r.get("enabled", True) else 0, r.get("expires_at", ""),
                        r.get("session_mode", "DYNAMIC"), 0, 0,
                        r.get("created_at", now), now,
                    ),
                )
            conn.commit()
            return {
                "success": True,
                "snapshot_id": snap["id"],
                "snapshot_label": snap["snapshot_label"],
                "restored_rule_count": len(restored_rules),
            }
        finally:
            conn.close()

    def export_policy_json(self) -> Dict[str, Any]:
        return {
            "schema": "fixmate.wfp_policy.v1",
            "exported_at": _utc_now(),
            "rules": self.list_rules(),
        }

    def import_policy_json(self, policy_doc: Dict[str, Any], actor: str = "admin") -> Dict[str, Any]:
        rules = policy_doc.get("rules") or []
        if not isinstance(rules, list):
            raise ValueError("Policy document must contain a 'rules' list.")
        self.create_snapshot(label="before_import", actor=actor)
        imported = 0
        for r in rules:
            self.create_rule(r, actor=actor)
            imported += 1
        return {"imported_count": imported}
