"""Application Channel Classification & Running Process Inspection for FIXMATE DLP."""

from __future__ import annotations

from typing import Any, Dict, List

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None


APP_CHANNEL_MAP = {
    "chrome.exe": "browser_upload",
    "msedge.exe": "browser_upload",
    "firefox.exe": "browser_upload",
    "brave.exe": "browser_upload",
    "opera.exe": "browser_upload",
    "onedrive.exe": "cloud_sync",
    "dropbox.exe": "cloud_sync",
    "googledrivefs.exe": "cloud_sync",
    "icloudservices.exe": "cloud_sync",
    "outlook.exe": "email_attachment",
    "thunderbird.exe": "email_attachment",
    "hxoutlook.exe": "email_attachment",
    "telegram.exe": "file_share",
    "discord.exe": "file_share",
    "slack.exe": "file_share",
    "teams.exe": "file_share",
    "ms-teams.exe": "file_share",
    "filezilla.exe": "file_share",
    "winscp.exe": "file_share",
    "rclone.exe": "cloud_sync",
}


def infer_channel_for_app(app_name: str) -> str:
    return APP_CHANNEL_MAP.get((app_name or "").strip().lower(), "app_network")


def list_monitored_applications(limit: int = 100) -> List[Dict[str, Any]]:
    """Inventory running applications relevant to outbound data transfer monitoring."""
    if psutil is None:
        return []
    seen: Dict[str, Dict[str, Any]] = {}
    for proc in psutil.process_iter(["pid", "name", "exe", "username"]):
        try:
            name = proc.info.get("name") or ""
            if not name:
                continue
            key = name.lower()
            channel = infer_channel_for_app(name)
            if key not in seen:
                seen[key] = {
                    "application": name,
                    "pid": proc.info.get("pid"),
                    "executable_path": proc.info.get("exe") or "",
                    "user_account": proc.info.get("username") or "unknown",
                    "channel": channel,
                    "is_high_risk_egress_app": key in APP_CHANNEL_MAP,
                }
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if len(seen) >= limit:
            break
    # Put known egress apps (browsers, cloud sync, email, file sharing) first
    return sorted(seen.values(), key=lambda x: (not x["is_high_risk_egress_app"], x["application"].lower()))
