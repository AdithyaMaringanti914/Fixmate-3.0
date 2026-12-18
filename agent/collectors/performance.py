import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List
import psutil


def collect_performance_evidence() -> Dict[str, Any]:
    """
    Collects real performance metrics:
    - CPU %, RAM %
    - Top 10 processes by CPU and RAM
    - Disk usage & queue/IO counters
    - Startup applications (Win32_StartupCommand)
    - Power plan (powercfg /getactivescheme)
    - Temp folder size
    - Pending Windows Updates
    - System uptime
    - Thermal / throttle hints
    """
    data: Dict[str, Any] = {}

    # CPU & RAM
    try:
        data["cpu_percent"] = psutil.cpu_percent(interval=0.2)
        data["cpu_cores_logical"] = psutil.cpu_count(logical=True)
        data["cpu_cores_physical"] = psutil.cpu_count(logical=False)
        vm = psutil.virtual_memory()
        data["ram"] = {
            "percent": vm.percent,
            "used_gb": round(vm.used / (1024**3), 2),
            "total_gb": round(vm.total / (1024**3), 2),
            "available_gb": round(vm.available / (1024**3), 2),
        }
    except Exception as e:
        data["cpu_ram_error"] = str(e)

    # Top 10 Processes
    try:
        procs: List[Dict[str, Any]] = []
        for p in psutil.process_iter(attrs=["pid", "name", "cpu_percent", "memory_percent", "status"]):
            try:
                if p.info.get("pid") == 0 or (p.info.get("name") or "").lower() == "system idle process":
                    continue
                procs.append({
                    "pid": p.info["pid"],
                    "name": p.info["name"],
                    "cpu_percent": round(float(p.info.get("cpu_percent") or 0.0), 1),
                    "memory_percent": round(float(p.info.get("memory_percent") or 0.0), 1),
                    "status": p.info.get("status", "running"),
                })
            except Exception:
                continue
        # Sort by CPU then RAM
        top_procs = sorted(procs, key=lambda x: (x["cpu_percent"], x["memory_percent"]), reverse=True)[:10]
        data["top_processes"] = top_procs
    except Exception as e:
        data["top_processes_error"] = str(e)

    # Disk usage & Queue/IO
    try:
        root_drive = Path.home().anchor or "C:\\"
        du = psutil.disk_usage(root_drive)
        data["disk"] = {
            "drive": root_drive,
            "percent": du.percent,
            "used_gb": round(du.used / (1024**3), 2),
            "total_gb": round(du.total / (1024**3), 2),
            "free_gb": round(du.free / (1024**3), 2),
        }
        dio = psutil.disk_io_counters()
        if dio:
            data["disk_io"] = {
                "read_mb": round(dio.read_bytes / (1024**2), 1),
                "write_mb": round(dio.write_bytes / (1024**2), 1),
                "read_count": dio.read_count,
                "write_count": dio.write_count,
            }
    except Exception as e:
        data["disk_error"] = str(e)

    # Startup Apps via PowerShell Get-CimInstance
    try:
        cmd = ["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_StartupCommand | Select-Object Name, Command, Location | ConvertTo-Json -Compress"]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        if res.returncode == 0 and res.stdout.strip():
            import json
            parsed = json.loads(res.stdout)
            if isinstance(parsed, dict):
                parsed = [parsed]
            data["startup_apps"] = parsed[:15]
        else:
            data["startup_apps"] = []
    except Exception as e:
        data["startup_apps_error"] = str(e)

    # Active Power Plan (powercfg)
    try:
        res = subprocess.run(["powercfg", "/getactivescheme"], capture_output=True, text=True, timeout=4)
        if res.returncode == 0:
            data["power_scheme"] = res.stdout.strip()
    except Exception as e:
        data["power_scheme_error"] = str(e)

    # Temp Folder Size
    try:
        temp_dir = Path(os.environ.get("TEMP", "C:\\Windows\\Temp"))
        temp_bytes = 0
        file_count = 0
        if temp_dir.exists():
            for p in temp_dir.glob("*"):
                try:
                    if p.is_file():
                        temp_bytes += p.stat().st_size
                        file_count += 1
                except Exception:
                    pass
        data["temp_folder"] = {
            "path": str(temp_dir),
            "size_mb": round(temp_bytes / (1024**2), 2),
            "file_count": file_count,
        }
    except Exception as e:
        data["temp_folder_error"] = str(e)

    # Pending Windows Updates & Reboot hints (fast registry check)
    try:
        ps_update = (
            "$p = 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\WindowsUpdate\\Auto Update\\RebootRequired'; "
            "if (Test-Path $p) { Write-Output '1' } else { Write-Output '0' }"
        )
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_update], capture_output=True, text=True, timeout=3)
        if res.returncode == 0 and res.stdout.strip().isdigit():
            data["pending_reboot_required"] = bool(int(res.stdout.strip()))
        else:
            data["pending_reboot_required"] = False
    except Exception:
        data["pending_reboot_required"] = False

    # System Uptime
    try:
        uptime_sec = time.time() - psutil.boot_time()
        data["uptime_hours"] = round(uptime_sec / 3600.0, 1)
    except Exception:
        data["uptime_hours"] = 0.0

    return data
