"""
Unified FIXMATE Firewall Manager.

Coordinates:
- Application Manager
- Rule Manager
- Connection Monitor & Event Manager
- DNS Privacy & Blocklist Manager
- Real-Time Notification Manager
- AI Security Intelligence
- Native WFP Service IPC / Bridge
- Audit History & Emergency Disable
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from firewall.defender import check_windows_defender_firewall
from wfp_firewall.ai_security import AISecurityIntelligence
from wfp_firewall.application_manager import ApplicationManager
from wfp_firewall.connection_monitor import ConnectionMonitor
from wfp_firewall.dns_privacy import DNSPrivacyManager
from wfp_firewall.native_bridge import NativeWFPBridge
from wfp_firewall.notifications import NotificationManager
from wfp_firewall.rule_manager import RuleManager
from wfp_firewall_migrations import get_wfp_conn, run_wfp_firewall_migrations


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class FixmateFirewallManager:
    def __init__(self, db_path: Optional[Path | str] = None, native_bridge: Optional[NativeWFPBridge] = None) -> None:
        self.db_path = db_path
        run_wfp_firewall_migrations(self.db_path)
        self.bridge = native_bridge or NativeWFPBridge()
        self.applications = ApplicationManager(db_path=self.db_path)
        self.rules = RuleManager(db_path=self.db_path, native_bridge=self.bridge)
        self.connections = ConnectionMonitor(db_path=self.db_path)
        self.dns = DNSPrivacyManager(db_path=self.db_path)
        self.notifications = NotificationManager(db_path=self.db_path)
        self.ai_security = AISecurityIntelligence(db_path=self.db_path)

    def log_audit(self, action: str, actor: str = "admin", target: str = "", success: bool = True, details: Optional[Dict[str, Any]] = None) -> None:
        conn = get_wfp_conn(self.db_path)
        try:
            conn.execute(
                "INSERT INTO wfp_audit_history (action, actor, target, success, details_json, timestamp) VALUES (?, ?, ?, ?, ?, ?)",
                (action, actor, target, 1 if success else 0, json.dumps(details or {}), _utc_now()),
            )
            conn.commit()
        finally:
            conn.close()

    def get_overview_status(self) -> Dict[str, Any]:
        wfp_status = self.bridge.inspect_engine()
        defender = check_windows_defender_firewall()
        conn = get_wfp_conn(self.db_path)
        try:
            active_rules = conn.execute("SELECT COUNT(*) FROM wfp_rules WHERE enabled = 1").fetchone()[0]
            monitored_apps = conn.execute("SELECT COUNT(*) FROM wfp_applications").fetchone()[0]
            blocked_events = conn.execute("SELECT COUNT(*) FROM wfp_network_events WHERE decision = 'CONFIRMED_BLOCK'").fetchone()[0]
            allowed_events = conn.execute("SELECT COUNT(*) FROM wfp_network_events WHERE decision = 'CONFIRMED_ALLOW'").fetchone()[0]
            alerts_count = conn.execute("SELECT COUNT(*) FROM wfp_security_alerts").fetchone()[0]
            pending_notifs = conn.execute("SELECT COUNT(*) FROM wfp_notifications WHERE status = 'PENDING'").fetchone()[0]
            settings = dict(conn.execute("SELECT * FROM wfp_firewall_settings WHERE id = 1").fetchone() or {})
        finally:
            conn.close()

        live_conns = self.connections.snapshot_live_connections(limit=50, persist=False)
        return {
            "service_status": "EMERGENCY_DISABLED" if settings.get("emergency_disabled") else "ACTIVE",
            "wfp_engine": wfp_status,
            "windows_defender_profiles": defender,
            "active_fixmate_rules": int(active_rules),
            "monitored_applications": int(monitored_apps),
            "current_connections": len(live_conns),
            "blocked_events": int(blocked_events),
            "allowed_events": int(allowed_events),
            "security_alerts": int(alerts_count),
            "pending_notifications": int(pending_notifs),
            "bandwidth": self.connections.get_bandwidth_stats(),
            "settings": settings,
        }

    def emergency_disable(self, actor: str = "admin") -> Dict[str, Any]:
        """Safely disable all FIXMATE-owned rules and remove FIXMATE WFP filters without touching Windows Defender."""
        cleanup = self.bridge.cleanup_all_fixmate_filters()
        conn = get_wfp_conn(self.db_path)
        try:
            conn.execute("UPDATE wfp_rules SET enabled = 0, wfp_verified = 0 WHERE owner_tag = 'FIXMATE_WFP'")
            conn.execute("UPDATE wfp_firewall_settings SET emergency_disabled = 1, updated_at = ? WHERE id = 1", (_utc_now(),))
            conn.commit()
        finally:
            conn.close()
        self.log_audit("EMERGENCY_DISABLE", actor=actor, target="FIXMATE_WFP", success=True, details=cleanup)
        return {
            "success": True,
            "emergency_disabled": True,
            "wfp_cleanup": cleanup,
            "windows_defender_untouched": True,
        }
