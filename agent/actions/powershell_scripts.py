import os
import re
import subprocess
from typing import Any, Dict, Tuple

# Pre-approved parameterized PowerShell scripts
# No arbitrary shell command injection is allowed.


def _sanitize_param(val: Any) -> str:
    s = str(val or "")
    if re.search(r"[;&|`$<>]", s):
        raise ValueError(f"Dangerous characters detected in parameter: {s}")
    return s.strip()


def run_script_flush_dns(args: Dict[str, Any]) -> Tuple[bool, str]:
    res = subprocess.run(["ipconfig", "/flushdns"], capture_output=True, text=True, timeout=10)
    return res.returncode == 0, res.stdout or res.stderr


def run_script_renew_ip(args: Dict[str, Any]) -> Tuple[bool, str]:
    res1 = subprocess.run(["ipconfig", "/release"], capture_output=True, text=True, timeout=10)
    res2 = subprocess.run(["ipconfig", "/renew"], capture_output=True, text=True, timeout=15)
    out = (res1.stdout or "") + "\n" + (res2.stdout or "")
    return res2.returncode == 0, out


def run_script_reset_winsock(args: Dict[str, Any]) -> Tuple[bool, str]:
    res = subprocess.run(["netsh", "winsock", "reset"], capture_output=True, text=True, timeout=10)
    return res.returncode == 0, res.stdout or res.stderr


def run_script_restart_service(args: Dict[str, Any]) -> Tuple[bool, str]:
    name = _sanitize_param(args.get("name") or "Audiosrv")
    # Allowed services only
    allowed_services = {"audiosrv", "audioendpointbuilder", "wuauserv", "spooler", "wlan_svc", "wlansvc", "dnscache"}
    if name.lower() not in allowed_services:
        return False, f"Service '{name}' is not in the pre-approved restart list."
    cmd = ["powershell", "-NoProfile", "-Command", f"Restart-Service -Name '{name}' -Force"]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
    return res.returncode == 0, res.stdout or res.stderr or f"Service {name} restarted successfully"


def run_script_kill_process(args: Dict[str, Any]) -> Tuple[bool, str]:
    pid = args.get("pid")
    name = args.get("name")
    if pid:
        try:
            pid_int = int(pid)
            if pid_int <= 4:
                return False, "Cannot terminate critical system process (PID <= 4)."
            cmd = ["taskkill", "/F", "/PID", str(pid_int)]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            return res.returncode == 0, res.stdout or res.stderr
        except Exception as e:
            return False, str(e)
    elif name:
        pname = _sanitize_param(name)
        if pname.lower() in ["explorer.exe", "svchost.exe", "csrss.exe", "winlogon.exe", "services.exe", "system"]:
            return False, f"Refusing to kill critical Windows system process: {pname}"
        cmd = ["taskkill", "/F", "/IM", pname]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return res.returncode == 0, res.stdout or res.stderr
    return False, "Missing 'pid' or 'name' argument for kill_process."


def run_script_clear_temp(args: Dict[str, Any]) -> Tuple[bool, str]:
    ps_cmd = (
        "$paths = @($env:TEMP, 'C:\\Windows\\Temp'); "
        "foreach ($p in $paths) { "
        "  if (Test-Path $p) { "
        "    Get-ChildItem -Path $p -Recurse -Force -ErrorAction SilentlyContinue | "
        "    Remove-Item -Force -Recurse -ErrorAction SilentlyContinue "
        "  } "
        "}; Write-Output 'Temp files cleared.'"
    )
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, timeout=15)
    return True, res.stdout or "Temp cleaning routine completed."


def run_script_set_power_plan(args: Dict[str, Any]) -> Tuple[bool, str]:
    plan = _sanitize_param(args.get("plan") or "SCHEME_BALANCED")
    # Guid or keyword mapping
    schemes = {
        "balanced": "381b4222-f694-41f0-9685-ff5bb260df2e",
        "high performance": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c",
        "power saver": "a1841308-3541-4fab-bc81-f71556f20b4a",
    }
    guid = schemes.get(plan.lower(), plan)
    res = subprocess.run(["powercfg", "/setactive", guid], capture_output=True, text=True, timeout=5)
    return res.returncode == 0, f"Power scheme set to {plan} ({guid})"


def run_script_disable_startup_item(args: Dict[str, Any]) -> Tuple[bool, str]:
    name = _sanitize_param(args.get("name", ""))
    if not name:
        return False, "Missing startup item name"
    ps_cmd = f"Get-ItemProperty 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run' -ErrorAction SilentlyContinue | Remove-ItemProperty -Name '{name}' -ErrorAction SilentlyContinue; Write-Output 'Removed startup item {name}'"
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, timeout=5)
    return res.returncode == 0, res.stdout or res.stderr


def run_script_restart_network_adapter(args: Dict[str, Any]) -> Tuple[bool, str]:
    name = _sanitize_param(args.get("name") or "Wi-Fi")
    ps_cmd = f"Restart-NetAdapter -Name '{name}' -Confirm:$false"
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, timeout=15)
    return res.returncode == 0, res.stdout or f"Adapter {name} restart triggered"


def run_script_run_sfc(args: Dict[str, Any]) -> Tuple[bool, str]:
    res = subprocess.run(["sfc", "/verifyonly"], capture_output=True, text=True, timeout=60)
    return res.returncode == 0, res.stdout[:500]


def run_script_run_dism(args: Dict[str, Any]) -> Tuple[bool, str]:
    res = subprocess.run(["dism", "/Online", "/Cleanup-Image", "/CheckHealth"], capture_output=True, text=True, timeout=60)
    return res.returncode == 0, res.stdout[:500]


POWERSHELL_SCRIPTS_REGISTRY = {
    "flush_dns": run_script_flush_dns,
    "renew_ip": run_script_renew_ip,
    "reset_winsock": run_script_reset_winsock,
    "restart_service": run_script_restart_service,
    "kill_process": run_script_kill_process,
    "clear_temp": run_script_clear_temp,
    "set_power_plan": run_script_set_power_plan,
    "disable_startup_item": run_script_disable_startup_item,
    "restart_network_adapter": run_script_restart_network_adapter,
    "run_sfc": run_script_run_sfc,
    "run_dism": run_script_run_dism,
}

