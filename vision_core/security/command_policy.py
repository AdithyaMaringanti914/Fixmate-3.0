import enum
import re
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Set, Dict, Any


class PolicyCategory(str, enum.Enum):
    READ_ONLY = "READ_ONLY"
    REVERSIBLE_MODIFICATION = "REVERSIBLE_MODIFICATION"
    DESTRUCTIVE_OR_PRIVILEGED = "DESTRUCTIVE_OR_PRIVILEGED"
    BLOCKED = "BLOCKED"


@dataclass
class PolicyDecision:
    approved: bool
    category: PolicyCategory
    safe_args: List[str] = field(default_factory=list)
    action_id: str = ""
    description: str = ""
    requires_approval: bool = False
    rejection_reason: str = ""
    requires_admin: bool = False


_ALLOWED_SERVICES: Set[str] = {
    "wuauserv", "bits", "cryptsvc", "msiserver", "spooler", "w32tm",
    "dnscache", "dhcp", "winmgmt", "wscsvc", "eventlog", "nsi",
    "mpssvc", "audiosrv", "audioendpointbuilder", "lanmanworkstation",
    "rasman", "sysmain", "termservice", "trustedinstaller", "wsearch",
    "bthserv", "dot3svc", "netlogon", "wlidsvc", "windefend", "sppsvc",
    "profsvc", "ikeext", "remoteaccess", "diagtrack", "policyagent",
    "gpsvc", "fdrespub", "plugplay", "stisvc", "usb3mon"
}

_SAFE_PROCESS_NAME_PATTERN = re.compile(r"^[a-zA-Z0-9_\-]{1,60}\.exe$", re.IGNORECASE)
_SAFE_DRIVE_PATTERN = re.compile(r"^[a-zA-Z]:$")


class CommandPolicy:
    """
    Deterministic safety policy layer.
    Categorizes and validates all execution requests against an allowlist.
    Prevents shell injection and requires explicit authorization for destructive actions.
    """

    def __init__(self):
        pass

    def evaluate(self, cmd: Optional[str]) -> PolicyDecision:
        if not cmd or not isinstance(cmd, str):
            return PolicyDecision(
                approved=False,
                category=PolicyCategory.BLOCKED,
                rejection_reason="Command is empty or invalid"
            )

        trimmed = cmd.strip()
        if not trimmed:
            return PolicyDecision(
                approved=False,
                category=PolicyCategory.BLOCKED,
                rejection_reason="Empty command"
            )

        # Reject common shell injection metacharacters and command chaining outside approved strict structure
        if "&&" in trimmed or "||" in trimmed or any(char in trimmed for char in [";", "|", ">", "<", "`"]):
            return PolicyDecision(
                approved=False,
                category=PolicyCategory.BLOCKED,
                rejection_reason=f"Command contains forbidden shell metacharacters or chaining: {trimmed[:60]}"
            )

        # Normalize whitespace
        tokens = trimmed.split()
        normalized_lower = " ".join(tokens).lower()

        # 1. SFC Scannow
        if normalized_lower == "sfc /scannow":
            return PolicyDecision(
                approved=True,
                category=PolicyCategory.REVERSIBLE_MODIFICATION,
                safe_args=["sfc", "/scannow"],
                action_id="sfc_scannow",
                description="System File Checker scan and repair",
                requires_admin=True
            )

        # 2. DISM
        if normalized_lower in {
            "dism /online /cleanup-image /checkhealth",
            "dism /online /cleanup-image /scanhealth"
        }:
            flag = "/checkhealth" if "checkhealth" in normalized_lower else "/scanhealth"
            return PolicyDecision(
                approved=True,
                category=PolicyCategory.READ_ONLY,
                safe_args=["dism", "/online", "/cleanup-image", flag],
                action_id=f"dism_{flag.strip('/')}",
                description=f"DISM health scan ({flag})",
                requires_admin=True
            )

        if normalized_lower == "dism /online /cleanup-image /restorehealth":
            return PolicyDecision(
                approved=True,
                category=PolicyCategory.REVERSIBLE_MODIFICATION,
                safe_args=["dism", "/online", "/cleanup-image", "/restorehealth"],
                action_id="dism_restorehealth",
                description="DISM image repair",
                requires_admin=True
            )

        # 3. IPCONFIG
        if normalized_lower == "ipconfig /flushdns":
            return PolicyDecision(
                approved=True,
                category=PolicyCategory.READ_ONLY,
                safe_args=["ipconfig", "/flushdns"],
                action_id="ipconfig_flushdns",
                description="Flush DNS Resolver Cache",
                requires_admin=False
            )

        if normalized_lower == "ipconfig /all":
            return PolicyDecision(
                approved=True,
                category=PolicyCategory.READ_ONLY,
                safe_args=["ipconfig", "/all"],
                action_id="ipconfig_all",
                description="View IP configuration details",
                requires_admin=False
            )

        if normalized_lower == "ipconfig /displaydns":
            return PolicyDecision(
                approved=True,
                category=PolicyCategory.READ_ONLY,
                safe_args=["ipconfig", "/displaydns"],
                action_id="ipconfig_displaydns",
                description="Display DNS Cache",
                requires_admin=False
            )

        if normalized_lower == "ipconfig /release":
            return PolicyDecision(
                approved=True,
                category=PolicyCategory.REVERSIBLE_MODIFICATION,
                safe_args=["ipconfig", "/release"],
                action_id="ipconfig_release",
                description="Release current DHCP leases",
                requires_admin=False
            )

        if normalized_lower == "ipconfig /renew":
            return PolicyDecision(
                approved=True,
                category=PolicyCategory.REVERSIBLE_MODIFICATION,
                safe_args=["ipconfig", "/renew"],
                action_id="ipconfig_renew",
                description="Renew DHCP leases",
                requires_admin=False
            )

        # 4. NETSH
        if normalized_lower == "netsh winsock reset":
            return PolicyDecision(
                approved=True,
                category=PolicyCategory.REVERSIBLE_MODIFICATION,
                safe_args=["netsh", "winsock", "reset"],
                action_id="netsh_winsock_reset",
                description="Reset Winsock catalog",
                requires_admin=True
            )

        if normalized_lower in {"netsh int ip reset", "netsh int tcp reset"}:
            sub = "ip" if "int ip" in normalized_lower else "tcp"
            return PolicyDecision(
                approved=True,
                category=PolicyCategory.REVERSIBLE_MODIFICATION,
                safe_args=["netsh", "int", sub, "reset"],
                action_id=f"netsh_int_{sub}_reset",
                description=f"Reset TCP/IP {sub.upper()} stack",
                requires_admin=True
            )

        if normalized_lower == "netsh advfirewall reset":
            return PolicyDecision(
                approved=True,
                category=PolicyCategory.REVERSIBLE_MODIFICATION,
                safe_args=["netsh", "advfirewall", "reset"],
                action_id="netsh_advfirewall_reset",
                description="Reset Windows Firewall to default state",
                requires_admin=True
            )

        if normalized_lower in {"netsh wlan show interfaces", "netsh interface show interface"}:
            return PolicyDecision(
                approved=True,
                category=PolicyCategory.READ_ONLY,
                safe_args=["netsh"] + tokens[1:],
                action_id="netsh_show_interfaces",
                description="Show network interfaces",
                requires_admin=False
            )

        if normalized_lower in {
            'netsh interface set interface name="wi-fi" admin=enabled',
            'netsh interface set interface name=wi-fi admin=enabled',
            'netsh interface set interface name="ethernet" admin=enabled',
            'netsh interface set interface name=ethernet admin=enabled',
        }:
            iface = "Wi-Fi" if "wi-fi" in normalized_lower else "Ethernet"
            return PolicyDecision(
                approved=True,
                category=PolicyCategory.REVERSIBLE_MODIFICATION,
                safe_args=["netsh", "interface", "set", "interface", f"name={iface}", "admin=enabled"],
                action_id=f"netsh_enable_{iface.lower().replace('-', '_')}",
                description=f"Enable network adapter '{iface}'",
                requires_admin=True
            )

        if normalized_lower == "cleanmgr /sagerun:1":
            return PolicyDecision(
                approved=True,
                category=PolicyCategory.REVERSIBLE_MODIFICATION,
                safe_args=["cleanmgr", "/sagerun:1"],
                action_id="cleanmgr_sagerun_1",
                description="Clean temporary cache files via Disk Cleanup",
                requires_admin=False
            )

        # 5. NET STOP / NET START
        if len(tokens) == 3 and tokens[0].lower() == "net" and tokens[1].lower() in {"start", "stop"}:
            action = tokens[1].lower()
            service = tokens[2].strip().lower()
            # Validate service against allowlist and format
            if service in _ALLOWED_SERVICES and re.match(r"^[a-zA-Z0-9_\-]+$", service):
                return PolicyDecision(
                    approved=True,
                    category=PolicyCategory.REVERSIBLE_MODIFICATION,
                    safe_args=["net", action, service],
                    action_id=f"net_{action}_{service}",
                    description=f"{action.capitalize()} Windows service '{service}'",
                    requires_admin=True
                )
            return PolicyDecision(
                approved=False,
                category=PolicyCategory.BLOCKED,
                rejection_reason=f"Service '{tokens[2]}' is not in allowed services list or contains invalid characters"
            )

        # 6. TASKKILL
        # Pattern: taskkill /f /im <process.exe>
        if len(tokens) >= 3 and tokens[0].lower() == "taskkill":
            sub_args = [t.lower() for t in tokens[1:]]
            if "/f" in sub_args and "/im" in sub_args:
                try:
                    im_idx = sub_args.index("/im")
                    target_proc = tokens[im_idx + 2] if im_idx + 2 < len(tokens) else ""
                except Exception:
                    target_proc = ""
                if target_proc and _SAFE_PROCESS_NAME_PATTERN.match(target_proc):
                    return PolicyDecision(
                        approved=True,
                        category=PolicyCategory.REVERSIBLE_MODIFICATION,
                        safe_args=["taskkill", "/F", "/IM", target_proc],
                        action_id=f"taskkill_{target_proc.lower()}",
                        description=f"Terminate process '{target_proc}'",
                        requires_admin=False
                    )
                return PolicyDecision(
                    approved=False,
                    category=PolicyCategory.BLOCKED,
                    rejection_reason=f"Invalid or unsafe target process for taskkill: '{target_proc}'"
                )

        # 7. CHKDSK
        # Scan-only (read-only): chkdsk, chkdsk C:
        # Destructive/Privileged: chkdsk C: /f, chkdsk /f, chkdsk /f /r C:
        if tokens[0].lower() == "chkdsk":
            args_lower = [t.lower() for t in tokens[1:]]
            has_fix = "/f" in args_lower or "/r" in args_lower
            # Find drive if any
            drive = None
            for a in tokens[1:]:
                if _SAFE_DRIVE_PATTERN.match(a):
                    drive = a.upper()
                    break

            if has_fix:
                safe_args = ["chkdsk"]
                if drive:
                    safe_args.append(drive)
                if "/f" in args_lower:
                    safe_args.append("/f")
                if "/r" in args_lower:
                    safe_args.append("/r")
                return PolicyDecision(
                    approved=True,
                    category=PolicyCategory.DESTRUCTIVE_OR_PRIVILEGED,
                    safe_args=safe_args,
                    action_id="chkdsk_repair",
                    description=f"Check and repair disk {drive or 'system drive'}",
                    requires_approval=True,
                    requires_admin=True
                )
            else:
                safe_args = ["chkdsk"]
                if drive:
                    safe_args.append(drive)
                return PolicyDecision(
                    approved=True,
                    category=PolicyCategory.READ_ONLY,
                    safe_args=safe_args,
                    action_id="chkdsk_scan",
                    description=f"Scan disk {drive or 'system drive'} (read-only)",
                    requires_admin=True
                )

        # 8. WUAUCLT
        if normalized_lower == "wuauclt /detectnow":
            return PolicyDecision(
                approved=True,
                category=PolicyCategory.READ_ONLY,
                safe_args=["wuauclt", "/detectnow"],
                action_id="wuauclt_detectnow",
                description="Detect Windows Updates",
                requires_admin=False
            )

        # 9. W32TM
        if normalized_lower == "w32tm /resync /force":
            return PolicyDecision(
                approved=True,
                category=PolicyCategory.REVERSIBLE_MODIFICATION,
                safe_args=["w32tm", "/resync", "/force"],
                action_id="w32tm_resync",
                description="Force Windows time synchronization",
                requires_admin=True
            )

        # 10. SC QUERY
        if len(tokens) == 3 and tokens[0].lower() == "sc" and tokens[1].lower() == "query":
            service = tokens[2].lower()
            if service in _ALLOWED_SERVICES:
                return PolicyDecision(
                    approved=True,
                    category=PolicyCategory.READ_ONLY,
                    safe_args=["sc", "query", service],
                    action_id=f"sc_query_{service}",
                    description=f"Query service status for '{service}'",
                    requires_admin=False
                )

        # 11. POWERShell Predefined Templates
        # Never allow arbitrary PowerShell scripts from LLM! Only strictly reviewed templates.
        if normalized_lower.startswith("powershell") or normalized_lower.startswith("pwsh"):
            # Check for approved templates
            if "clear-recyclebin" in normalized_lower:
                return PolicyDecision(
                    approved=True,
                    category=PolicyCategory.DESTRUCTIVE_OR_PRIVILEGED,
                    safe_args=["powershell", "-NoProfile", "-Command", "Clear-RecycleBin -Force -ErrorAction SilentlyContinue"],
                    action_id="ps_clear_recycle_bin",
                    description="Empty Recycle Bin",
                    requires_approval=True,
                    requires_admin=False
                )
            if "remove-item" in normalized_lower and "$env:temp" in normalized_lower:
                return PolicyDecision(
                    approved=True,
                    category=PolicyCategory.DESTRUCTIVE_OR_PRIVILEGED,
                    safe_args=["powershell", "-NoProfile", "-Command", "Remove-Item -Path \"$env:TEMP\\*\" -Recurse -Force -ErrorAction SilentlyContinue"],
                    action_id="ps_clear_temp",
                    description="Clear temporary files in user profile",
                    requires_approval=True,
                    requires_admin=False
                )
            if "restart-service" in normalized_lower:
                # Check for approved service parameter
                matched_service = None
                for svc in _ALLOWED_SERVICES:
                    if svc in normalized_lower:
                        matched_service = svc
                        break
                if matched_service:
                    return PolicyDecision(
                        approved=True,
                        category=PolicyCategory.REVERSIBLE_MODIFICATION,
                        safe_args=["powershell", "-NoProfile", "-Command", f"Restart-Service -Name '{matched_service}' -Force"],
                        action_id=f"ps_restart_service_{matched_service}",
                        description=f"Restart Windows service '{matched_service}'",
                        requires_admin=True
                    )

            return PolicyDecision(
                approved=False,
                category=PolicyCategory.BLOCKED,
                rejection_reason="Arbitrary PowerShell scripts are prohibited. Use predefined templates only."
            )

        # Everything else is BLOCKED by default
        return PolicyDecision(
            approved=False,
            category=PolicyCategory.BLOCKED,
            rejection_reason=f"Command not in allowlist: {trimmed[:80]}"
        )

