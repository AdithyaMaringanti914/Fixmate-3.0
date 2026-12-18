"""
External Firewall Adapters for FIXMATE Admin Dashboard.

Supported external firewalls:
- simplewall (https://github.com/henrypp/simplewall.git)
- portmaster (https://github.com/safing/portmaster.git)
- cyberwall  (https://github.com/CyberGems/CyberWall.git)

Safety Rules:
- Never forcefully terminate a firewall process (no taskkill /F, no proc.kill()).
- Always verify live process/service/API state after any ON or OFF request.
- Clearly report when an external firewall lacks a safe supported programmatic ON/OFF interface
  and provide a launch path / link to its native interface.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None

try:
    import requests  # type: ignore
except ImportError:
    requests = None


@dataclass
class FirewallAdapterSpec:
    id: str
    display_name: str
    repo_url: str
    process_names: List[str]
    service_names: List[str]
    default_paths: List[str]
    supports_programmatic_on: bool
    supports_programmatic_off: bool
    native_ui_url: str = ""
    limitation_note: str = ""
    api_health_url: str = ""


SUPPORTED_ADAPTERS: Dict[str, FirewallAdapterSpec] = {
    "simplewall": FirewallAdapterSpec(
        id="simplewall",
        display_name="simplewall",
        repo_url="https://github.com/henrypp/simplewall.git",
        process_names=["simplewall.exe"],
        service_names=[],
        default_paths=[
            r"C:\Program Files\simplewall\simplewall.exe",
            r"C:\Program Files (x86)\simplewall\simplewall.exe",
        ],
        supports_programmatic_on=True,
        supports_programmatic_off=True,
        limitation_note=(
            "simplewall supports controlled filter installation (-install -temp) and removal (-uninstall) "
            "via its official CLI when run with Administrator privileges; otherwise use its native interface."
        ),
    ),
    "portmaster": FirewallAdapterSpec(
        id="portmaster",
        display_name="Portmaster (Safing)",
        repo_url="https://github.com/safing/portmaster.git",
        process_names=["portmaster-core.exe", "portmaster-start.exe", "portmaster-app.exe"],
        service_names=["PortmasterCore"],
        default_paths=[
            r"C:\ProgramData\Safing\Portmaster\portmaster-start.exe",
            r"C:\Program Files\Safing\Portmaster\portmaster-start.exe",
        ],
        supports_programmatic_on=True,
        supports_programmatic_off=True,
        native_ui_url="http://127.0.0.1:817/",
        api_health_url="http://127.0.0.1:817/api/v1/ping",
        limitation_note=(
            "Portmaster is controlled via its Windows service (PortmasterCore) and local API on 127.0.0.1:817. "
            "Service start/stop requires Administrator privileges."
        ),
    ),
    "cyberwall": FirewallAdapterSpec(
        id="cyberwall",
        display_name="CyberWall",
        repo_url="https://github.com/CyberGems/CyberWall.git",
        process_names=["CyberWall.exe", "CyberWallService.exe"],
        service_names=["CyberWallService"],
        default_paths=[
            r"C:\Program Files\CyberWall\CyberWall.exe",
            r"C:\Program Files (x86)\CyberWall\CyberWall.exe",
        ],
        supports_programmatic_on=True,
        supports_programmatic_off=False,
        limitation_note=(
            "CyberWall does not expose a documented safe CLI/API shutdown command for disabling active filtering "
            "without terminating the process. FIXMATE will not forcefully kill CyberWall; use its native interface to disable protection."
        ),
    ),
}


def find_executable(spec: FirewallAdapterSpec, custom_path: str = "") -> Optional[str]:
    candidates: List[str] = []
    if custom_path and custom_path.strip():
        candidates.append(custom_path.strip())
    candidates.extend(spec.default_paths)

    for cand in candidates:
        p = Path(cand)
        if p.exists() and p.is_file():
            return str(p)

    for pname in spec.process_names:
        found = shutil.which(pname)
        if found:
            return found
    return None


def inspect_processes(process_names: List[str]) -> Dict[str, Any]:
    """Inspect running processes matching the adapter without modifying them."""
    targets = {p.lower() for p in process_names}
    matched: List[Dict[str, Any]] = []
    if psutil is not None:
        for proc in psutil.process_iter(["pid", "name", "exe", "status"]):
            try:
                name = (proc.info.get("name") or "").lower()
                if name in targets:
                    matched.append(
                        {
                            "pid": proc.info.get("pid"),
                            "name": proc.info.get("name"),
                            "exe": proc.info.get("exe") or "",
                            "status": proc.info.get("status") or "running",
                        }
                    )
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    return {
        "running": len(matched) > 0,
        "count": len(matched),
        "processes": matched,
    }


def inspect_windows_services(service_names: List[str]) -> Dict[str, Any]:
    """Query Windows Service Control Manager (read-only) for listed services."""
    if not service_names:
        return {"applicable": False, "running": False, "services": []}
    if os.name != "nt":
        return {"applicable": True, "running": False, "services": [], "note": "Non-Windows host"}

    services: List[Dict[str, Any]] = []
    any_running = False
    for svc in service_names:
        state = "NOT_INSTALLED"
        try:
            proc = subprocess.run(
                ["sc", "query", svc],
                shell=False,
                capture_output=True,
                text=True,
                timeout=5,
            )
            out = (proc.stdout or "").upper()
            if "RUNNING" in out:
                state = "RUNNING"
                any_running = True
            elif "STOPPED" in out:
                state = "STOPPED"
            elif "PAUSED" in out:
                state = "PAUSED"
            elif "START_PENDING" in out:
                state = "START_PENDING"
            elif "STOP_PENDING" in out:
                state = "STOP_PENDING"
            elif proc.returncode != 0:
                state = "NOT_INSTALLED"
        except Exception:
            state = "UNKNOWN"
        services.append({"name": svc, "state": state})

    return {
        "applicable": True,
        "running": any_running,
        "services": services,
    }


def check_local_api(url: str) -> Dict[str, Any]:
    if not url:
        return {"applicable": False, "reachable": False}
    if requests is None:
        return {"applicable": True, "reachable": False, "error": "requests library unavailable"}
    try:
        resp = requests.get(url, timeout=2)
        return {"applicable": True, "reachable": resp.status_code < 500, "status_code": resp.status_code}
    except Exception as exc:
        return {"applicable": True, "reachable": False, "error": str(exc)[:200]}


def request_controlled_start(spec: FirewallAdapterSpec, exe_path: Optional[str]) -> Dict[str, Any]:
    """
    Request firewall activation through supported interfaces only.
    Never fakes success; caller must independently verify state afterwards.
    """
    if os.name != "nt":
        return {
            "requested": False,
            "supported": False,
            "message": "External Windows firewall control requires Windows.",
        }

    # Service-backed firewall (e.g., Portmaster)
    if spec.id == "portmaster" and spec.service_names:
        svc = spec.service_names[0]
        try:
            proc = subprocess.run(
                ["sc", "start", svc],
                shell=False,
                capture_output=True,
                text=True,
                timeout=10,
            )
            if proc.returncode == 0 or "already running" in (proc.stdout + proc.stderr).lower():
                return {"requested": True, "supported": True, "method": f"sc start {svc}", "output": proc.stdout.strip()[:300]}
            # Fallback to portmaster-start.exe if installed
            if exe_path:
                subprocess.Popen([exe_path, "core"], shell=False)
                return {"requested": True, "supported": True, "method": "portmaster-start core"}
            return {
                "requested": False,
                "supported": True,
                "message": (proc.stderr or proc.stdout or "Failed to start PortmasterCore service").strip()[:300],
            }
        except Exception as exc:
            return {"requested": False, "supported": True, "message": str(exc)[:300]}

    # simplewall supported CLI
    if spec.id == "simplewall":
        if not exe_path:
            return {
                "requested": False,
                "supported": False,
                "message": "simplewall.exe not found. Configure executable path or install simplewall.",
            }
        try:
            proc = subprocess.run(
                [exe_path, "-install", "-temp"],
                shell=False,
                capture_output=True,
                text=True,
                timeout=10,
            )
            # Launch GUI tray if not already running
            subprocess.Popen([exe_path], shell=False)
            return {
                "requested": True,
                "supported": True,
                "method": "simplewall -install -temp",
                "return_code": proc.returncode,
            }
        except Exception as exc:
            return {"requested": False, "supported": True, "message": str(exc)[:300]}

    # CyberWall: launch native executable or service
    if spec.id == "cyberwall":
        if exe_path:
            try:
                subprocess.Popen([exe_path], shell=False)
                return {"requested": True, "supported": True, "method": "native_launch"}
            except Exception as exc:
                return {"requested": False, "supported": True, "message": str(exc)[:300]}
        return {
            "requested": False,
            "supported": False,
            "message": "CyberWall executable not found. Configure path or install CyberWall.",
        }

    return {"requested": False, "supported": False, "message": f"Unsupported firewall adapter: {spec.id}"}


def request_controlled_stop(spec: FirewallAdapterSpec, exe_path: Optional[str]) -> Dict[str, Any]:
    """
    Request controlled firewall shutdown through supported interfaces ONLY.
    NEVER forcefully terminates a process.
    """
    if not spec.supports_programmatic_off:
        return {
            "requested": False,
            "supported": False,
            "limitation": spec.limitation_note,
            "native_ui_url": spec.native_ui_url,
            "native_executable": exe_path or "",
            "message": (
                f"{spec.display_name} does not expose a safe programmatic OFF interface. "
                "FIXMATE refuses to forcefully terminate firewall processes. "
                "Please use the firewall's native interface."
            ),
        }

    if os.name != "nt":
        return {"requested": False, "supported": False, "message": "Requires Windows."}

    if spec.id == "portmaster" and spec.service_names:
        svc = spec.service_names[0]
        try:
            proc = subprocess.run(
                ["sc", "stop", svc],
                shell=False,
                capture_output=True,
                text=True,
                timeout=10,
            )
            out = (proc.stdout + " " + proc.stderr).strip()
            ok = proc.returncode == 0 or "not been started" in out.lower()
            return {
                "requested": ok,
                "supported": True,
                "method": f"sc stop {svc}",
                "message": out[:300] if not ok else "Controlled service stop requested.",
            }
        except Exception as exc:
            return {"requested": False, "supported": True, "message": str(exc)[:300]}

    if spec.id == "simplewall":
        if not exe_path:
            return {
                "requested": False,
                "supported": False,
                "message": "simplewall.exe not found; cannot request controlled filter removal.",
            }
        try:
            proc = subprocess.run(
                [exe_path, "-uninstall"],
                shell=False,
                capture_output=True,
                text=True,
                timeout=10,
            )
            return {
                "requested": proc.returncode == 0,
                "supported": True,
                "method": "simplewall -uninstall",
                "return_code": proc.returncode,
                "message": (proc.stderr or proc.stdout or "Controlled filter removal requested.").strip()[:300],
            }
        except Exception as exc:
            return {"requested": False, "supported": True, "message": str(exc)[:300]}

    return {"requested": False, "supported": False, "message": spec.limitation_note}
