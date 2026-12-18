"""Unified Outbound Channel Monitor for FIXMATE DLP."""

from __future__ import annotations

from typing import Any, Dict

from dlp.application_monitor import list_monitored_applications
from dlp.file_monitor import list_removable_drives
from dlp.network_monitor import snapshot_outbound_connections


class OutboundChannelMonitor:
    """Aggregates channel telemetry while strictly respecting privacy boundaries."""

    def __init__(self, clipboard_monitoring_enabled: bool = False) -> None:
        # Clipboard monitoring is opt-in and OFF by default
        self.clipboard_monitoring_enabled = bool(clipboard_monitoring_enabled)

    def get_channel_status(self) -> Dict[str, Any]:
        apps = list_monitored_applications(limit=40)
        drives = list_removable_drives()
        conns = snapshot_outbound_connections(limit=25, resolve_dns=False)
        return {
            "monitoring_active": True,
            "clipboard_monitoring_enabled": self.clipboard_monitoring_enabled,
            "tls_interception_installed": False,
            "tls_visibility_note": (
                "FIXMATE observes endpoint metadata and authorized channel events. "
                "It does NOT silently install TLS MITM certificates and does NOT claim full HTTPS payload visibility."
            ),
            "monitored_channels": {
                "browser_upload": "authorized_endpoint_integration",
                "http_transfer": "metadata_and_authorized_inspection",
                "email_attachment": "authorized_integration",
                "cloud_sync": "process_and_folder_monitoring",
                "file_share": "process_and_transfer_monitoring",
                "removable_media": f"active ({len(drives)} removable drive(s) detected)",
                "clipboard": "enabled_by_admin" if self.clipboard_monitoring_enabled else "disabled_by_default",
                "app_network": f"active ({len(conns)} outbound connection(s) observed)",
            },
            "removable_drives": drives,
            "egress_applications_count": sum(1 for a in apps if a.get("is_high_risk_egress_app")),
            "active_outbound_connections_count": len(conns),
        }
