import json
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, List
import psutil


def collect_storage_evidence() -> Dict[str, Any]:
    """
    Collects real Windows storage evidence:
    - Free space and capacity per connected drive
    - Recycle Bin total size
    - Size of common large cache / downloads directories
    """
    data: Dict[str, Any] = {}

    # Drive partitions
    drives: List[Dict[str, Any]] = []
    try:
        for part in psutil.disk_partitions(all=False):
            if "cdrom" in part.opts or part.fstype == "":
                continue
            try:
                usage = psutil.disk_usage(part.mountpoint)
                drives.append({
                    "device": part.device,
                    "mountpoint": part.mountpoint,
                    "fstype": part.fstype,
                    "total_gb": round(usage.total / (1024**3), 2),
                    "used_gb": round(usage.used / (1024**3), 2),
                    "free_gb": round(usage.free / (1024**3), 2),
                    "percent_used": usage.percent,
                })
            except Exception:
                continue
        data["drives"] = drives
    except Exception as e:
        data["drives_error"] = str(e)

    # Recycle Bin size via PowerShell Shell.Application
    try:
        ps_rb = (
            "$sh = New-Object -ComObject Shell.Application; "
            "$rb = $sh.Namespace(10); "
            "$size = ($rb.Items() | Measure-Object -Property Size -Sum).Sum; "
            "Write-Output ($size / 1MB)"
        )
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_rb], capture_output=True, text=True, timeout=5)
        if res.returncode == 0 and res.stdout.strip():
            try:
                data["recycle_bin_mb"] = round(float(res.stdout.strip()), 2)
            except Exception:
                data["recycle_bin_mb"] = 0.0
        else:
            data["recycle_bin_mb"] = 0.0
    except Exception:
        data["recycle_bin_mb"] = 0.0

    # Key User Folders (Downloads, Temp, AppData Local Temp)
    user_home = Path.home()
    folder_sizes: Dict[str, float] = {}
    for name, fpath in [
        ("downloads", user_home / "Downloads"),
        ("temp", Path(os.environ.get("TEMP", "C:\\Windows\\Temp"))),
    ]:
        try:
            if fpath.exists():
                # Quick approximate check (top-level files)
                b = sum(f.stat().st_size for f in fpath.glob("*") if f.is_file())
                folder_sizes[name] = round(b / (1024**2), 2)
        except Exception:
            pass
    data["common_folders_mb"] = folder_sizes

    return data

