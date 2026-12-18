"""
DNS Visibility, Domain-to-IP Correlation, DoH/DoT Preferences & Blocklist Intelligence.

HONESTY & SAFETY GUARANTEES:
- Never automatically replaces Windows system DNS settings.
- Never claims a domain was blocked when only an IP-based WFP filter was applied.
- Explicitly documents the limitations of IP-to-domain correlation (CDNs, shared IPs, DoH bypass).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from wfp_firewall_migrations import get_wfp_conn, run_wfp_firewall_migrations

IP_CORRELATION_LIMITATION = (
    "IP-to-domain correlation is observational only: multiple domains frequently share CDN/cloud IP addresses, "
    "and an IP-level WFP filter cannot guarantee domain-specific blocking."
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class DNSPrivacyManager:
    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        self.db_path = db_path
        run_wfp_firewall_migrations(self.db_path)

    def list_blocklists(self) -> List[Dict[str, Any]]:
        conn = get_wfp_conn(self.db_path)
        try:
            rows = conn.execute("SELECT * FROM wfp_blocklists ORDER BY id ASC").fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["enabled"] = bool(d["enabled"])
                d["domains"] = json.loads(d.pop("domains_json") or "[]")
                out.append(d)
            return out
        finally:
            conn.close()

    def upsert_blocklist(
        self,
        *,
        name: str,
        category: str = "tracker",
        domains: List[str],
        description: str = "",
        enabled: bool = True,
    ) -> Dict[str, Any]:
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValueError("Blocklist name is required.")
        clean_domains = sorted({d.strip().lower() for d in domains if d and d.strip()})
        now = _utc_now()
        conn = get_wfp_conn(self.db_path)
        try:
            conn.execute(
                """
                INSERT INTO wfp_blocklists (name, category, description, domains_json, enabled, entry_count, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    category=excluded.category,
                    description=excluded.description,
                    domains_json=excluded.domains_json,
                    enabled=excluded.enabled,
                    entry_count=excluded.entry_count,
                    updated_at=excluded.updated_at
                """,
                (clean_name, category.lower(), description, json.dumps(clean_domains), 1 if enabled else 0, len(clean_domains), now),
            )
            conn.commit()
        finally:
            conn.close()
        return {"name": clean_name, "category": category.lower(), "entry_count": len(clean_domains), "enabled": enabled}

    def check_domain_intelligence(self, domain: str) -> Dict[str, Any]:
        dom = (domain or "").strip().lower().rstrip(".")
        for bl in self.list_blocklists():
            if not bl["enabled"]:
                continue
            for entry in bl["domains"]:
                if dom == entry or dom.endswith("." + entry):
                    return {
                        "domain": dom,
                        "matched": True,
                        "category": bl["category"].upper(),
                        "blocklist_name": bl["name"],
                        "correlation_limitation": IP_CORRELATION_LIMITATION,
                    }
        return {
            "domain": dom,
            "matched": False,
            "category": "NORMAL",
            "blocklist_name": "",
            "correlation_limitation": IP_CORRELATION_LIMITATION,
        }

    def record_dns_observation(
        self,
        *,
        domain: str,
        resolved_ips: Optional[List[str]] = None,
        application: str = "",
        query_type: str = "A",
    ) -> Dict[str, Any]:
        intel = self.check_domain_intelligence(domain)
        now = _utc_now()
        policy_action = f"FLAGGED_{intel['category']}" if intel["matched"] else "OBSERVED"
        conn = get_wfp_conn(self.db_path)
        try:
            cur = conn.execute(
                """
                INSERT INTO wfp_dns_activity
                (timestamp, domain, resolved_ips_json, application, query_type,
                 category, matched_blocklist, policy_action, correlation_note)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now,
                    intel["domain"],
                    json.dumps(resolved_ips or []),
                    application,
                    query_type,
                    intel["category"],
                    intel["blocklist_name"],
                    policy_action,
                    IP_CORRELATION_LIMITATION,
                ),
            )
            row_id = int(cur.lastrowid or 0)
            conn.commit()
        finally:
            conn.close()
        return {"id": row_id, "domain": intel["domain"], "category": intel["category"], "matched_blocklist": intel["blocklist_name"], "policy_action": policy_action}

    def inspect_windows_dns_cache(self, limit: int = 40) -> List[Dict[str, Any]]:
        """Read-only inspection of Windows DNS resolver cache via ipconfig /displaydns."""
        if os.name != "nt":
            return []
        try:
            proc = subprocess.run(
                ["ipconfig", "/displaydns"],
                shell=False,
                capture_output=True,
                text=True,
                timeout=6,
            )
            if proc.returncode != 0:
                return []
        except Exception:
            return []

        entries: List[Dict[str, Any]] = []
        current_domain = ""
        current_ips: List[str] = []

        for line in proc.stdout.splitlines():
            s = line.strip()
            if s.startswith("Record Name"):
                if current_domain:
                    intel = self.check_domain_intelligence(current_domain)
                    entries.append(
                        {
                            "domain": current_domain,
                            "resolved_ips": current_ips[:5],
                            "category": intel["category"],
                            "matched_blocklist": intel["blocklist_name"],
                            "correlation_note": IP_CORRELATION_LIMITATION,
                        }
                    )
                    if len(entries) >= limit:
                        break
                current_domain = s.split(":", 1)[-1].strip().lower()
                current_ips = []
            elif "A (Host) Record" in s or "AAAA Record" in s:
                ip = s.split(":", 1)[-1].strip()
                if ip:
                    current_ips.append(ip)
        return entries

    def list_dns_activity(self, limit: int = 100) -> Dict[str, Any]:
        conn = get_wfp_conn(self.db_path)
        try:
            rows = conn.execute(
                "SELECT * FROM wfp_dns_activity ORDER BY id DESC LIMIT ?",
                (max(1, min(int(limit), 500)),),
            ).fetchall()
            history = []
            for r in rows:
                d = dict(r)
                d["resolved_ips"] = json.loads(d.pop("resolved_ips_json") or "[]")
                history.append(d)
            settings = dict(conn.execute("SELECT * FROM wfp_firewall_settings WHERE id = 1").fetchone() or {})
        finally:
            conn.close()

        return {
            "dns_activity": history,
            "windows_cache_sample": self.inspect_windows_dns_cache(limit=25),
            "blocklists": self.list_blocklists(),
            "doh_dot_preferences": {
                "doh_enabled": bool(settings.get("doh_enabled", 0)),
                "dot_enabled": bool(settings.get("dot_enabled", 0)),
                "doh_provider": settings.get("doh_provider", "https://cloudflare-dns.com/dns-query"),
                "dot_provider": settings.get("dot_provider", "1.1.1.1:853"),
                "system_dns_modified": False,
                "note": "FIXMATE does NOT automatically replace Windows system DNS settings.",
            },
            "correlation_limitation": IP_CORRELATION_LIMITATION,
        }
