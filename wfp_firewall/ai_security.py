"""
FIXMATE AI Network Security Intelligence Analyzer.

SAFETY & EVIDENCE GUARANTEES:
- AI can recommend firewall rules, but NEVER independently installs or executes them.
- Every recommendation requires explicit user approval.
- Never classifies unfamiliar applications or IP addresses as malicious without sufficient evidence.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from wfp_firewall_migrations import get_wfp_conn, run_wfp_firewall_migrations

SUSPICIOUS_PORTS = {4444, 5555, 6667, 1337, 31337, 9001}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class AISecurityIntelligence:
    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        self.db_path = db_path
        run_wfp_firewall_migrations(self.db_path)

    def analyze_network_snapshot(
        self,
        *,
        connections: List[Dict[str, Any]],
        dns_activity: List[Dict[str, Any]],
        blocked_events: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """
        Evidence-based local + AI-assisted security analysis.
        Produces structured findings with explicit evidence and approval-gated rule recommendations.
        """
        findings: List[Dict[str, Any]] = []

        # 1. Repeated blocked attempts from the same application
        block_counts: Dict[str, int] = {}
        for ev in blocked_events:
            app = ev.get("application") or "unknown"
            block_counts[app] = block_counts.get(app, 0) + 1
        for app, cnt in block_counts.items():
            if cnt >= 3:
                findings.append(
                    self._create_finding(
                        threat_description=f"Repeated blocked outbound attempts by {app}",
                        evidence=f"Observed {cnt} confirmed blocked connection attempts from {app}.",
                        severity="HIGH",
                        confidence=0.82,
                        affected_application=app,
                        indicators=[f"app:{app}", f"blocked_attempts:{cnt}"],
                        explanation="Persistent retry behavior after blocking can indicate misconfigured software or automated beaconing.",
                        recommended_action="Inspect application binary and consider a persistent outbound block rule after explicit review.",
                        recommended_rule={
                            "rule_name": f"AI Recommended: Block {app} Outbound",
                            "application": app,
                            "direction": "OUTBOUND",
                            "protocol": "ANY",
                            "action": "BLOCK",
                        },
                    )
                )

        # 2. Connections to commonly abused high-risk ports (never labels unknown IPs malicious alone)
        for c in connections:
            rport = int(c.get("remote_port") or 0)
            if rport in SUSPICIOUS_PORTS:
                app = c.get("application") or "unknown"
                rip = c.get("remote_ip") or ""
                findings.append(
                    self._create_finding(
                        threat_description=f"Unusual outbound connection on high-risk port {rport}",
                        evidence=f"{app} (PID {c.get('pid')}) connected to {rip}:{rport} ({c.get('protocol')}).",
                        severity="MEDIUM",
                        confidence=0.68,
                        affected_application=app,
                        indicators=[f"{rip}:{rport}", f"pid:{c.get('pid')}"],
                        explanation=f"Port {rport} is frequently associated with remote shells or non-standard relays. Verify legitimacy before blocking.",
                        recommended_action="Review process executable path and approve a targeted port block rule if unexpected.",
                        recommended_rule={
                            "rule_name": f"AI Recommended: Block {app} to port {rport}",
                            "application": app,
                            "executable_path": c.get("executable_path", ""),
                            "direction": "OUTBOUND",
                            "protocol": c.get("protocol", "TCP"),
                            "remote_address": rip or "*",
                            "remote_port": rport,
                            "action": "BLOCK",
                        },
                    )
                )

        # 3. Malware-indicator domains in DNS activity
        for d in dns_activity:
            if str(d.get("category", "")).upper() == "MALWARE":
                dom = d.get("domain", "")
                app = d.get("application") or "unknown"
                findings.append(
                    self._create_finding(
                        threat_description=f"Malware-indicator domain observed: {dom}",
                        evidence=f"Domain '{dom}' matched blocklist '{d.get('matched_blocklist')}' (resolved IPs: {d.get('resolved_ips', [])}).",
                        severity="CRITICAL",
                        confidence=0.90,
                        affected_application=app,
                        indicators=[f"domain:{dom}"],
                        explanation="Domain matches local malware intelligence list. Requires administrator confirmation before policy changes.",
                        recommended_action="Investigate requesting application and quarantine/block after user approval.",
                        recommended_rule={
                            "rule_name": f"AI Recommended: Review & Block {app}",
                            "application": app,
                            "direction": "OUTBOUND",
                            "protocol": "ANY",
                            "action": "BLOCK",
                        },
                    )
                )

        return findings

    def _create_finding(
        self,
        *,
        threat_description: str,
        evidence: str,
        severity: str,
        confidence: float,
        affected_application: str,
        indicators: List[str],
        explanation: str,
        recommended_action: str,
        recommended_rule: Dict[str, Any],
    ) -> Dict[str, Any]:
        uid = f"AISEC-{uuid.uuid4().hex[:10].upper()}"
        now = _utc_now()
        conn = get_wfp_conn(self.db_path)
        try:
            cur = conn.execute(
                """
                INSERT INTO wfp_security_alerts
                (alert_uid, threat_description, evidence, severity, confidence,
                 affected_application, network_indicators_json, explanation,
                 recommended_action, recommended_rule_json, approval_status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'AWAITING_USER_APPROVAL', ?)
                """,
                (
                    uid, threat_description, evidence, severity.upper(), round(confidence, 2),
                    affected_application, json.dumps(indicators), explanation,
                    recommended_action, json.dumps(recommended_rule), now,
                ),
            )
            aid = int(cur.lastrowid or 0)
            conn.commit()
        finally:
            conn.close()
        return {
            "id": aid,
            "alert_uid": uid,
            "threat_description": threat_description,
            "evidence": evidence,
            "severity": severity.upper(),
            "confidence": round(confidence, 2),
            "affected_application": affected_application,
            "network_indicators": indicators,
            "explanation": explanation,
            "recommended_action": recommended_action,
            "recommended_rule": recommended_rule,
            "approval_status": "AWAITING_USER_APPROVAL",
            "auto_installed": False,
            "created_at": now,
        }

    def list_alerts(self, limit: int = 100) -> List[Dict[str, Any]]:
        conn = get_wfp_conn(self.db_path)
        try:
            rows = conn.execute(
                "SELECT * FROM wfp_security_alerts ORDER BY id DESC LIMIT ?",
                (max(1, min(int(limit), 500)),),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["network_indicators"] = json.loads(d.pop("network_indicators_json") or "[]")
                d["recommended_rule"] = json.loads(d.pop("recommended_rule_json") or "{}")
                d["auto_installed"] = False
                out.append(d)
            return out
        finally:
            conn.close()
