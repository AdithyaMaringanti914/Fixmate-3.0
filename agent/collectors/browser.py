import os
from pathlib import Path
from typing import Any, Dict, List
import psutil


def collect_browser_evidence() -> Dict[str, Any]:
    """
    Collects real browser evidence:
    - Installed browsers detected on system (Chrome, Edge, Firefox, Brave)
    - Running browser processes, total memory consumption, process counts
    - Extension profiles & directories
    """
    data: Dict[str, Any] = {}

    # Detect installed browser executables
    known_browsers = {
        "chrome": [
            Path(os.environ.get("ProgramFiles", "C:\\Program Files")) / "Google\\Chrome\\Application\\chrome.exe",
            Path(os.environ.get("ProgramFiles(x86)", "C:\\Program Files (x86)")) / "Google\\Chrome\\Application\\chrome.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Google\\Chrome\\Application\\chrome.exe",
        ],
        "msedge": [
            Path(os.environ.get("ProgramFiles(x86)", "C:\\Program Files (x86)")) / "Microsoft\\Edge\\Application\\msedge.exe",
            Path(os.environ.get("ProgramFiles", "C:\\Program Files")) / "Microsoft\\Edge\\Application\\msedge.exe",
        ],
        "brave": [
            Path(os.environ.get("ProgramFiles", "C:\\Program Files")) / "BraveSoftware\\Brave-Browser\\Application\\brave.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "BraveSoftware\\Brave-Browser\\Application\\brave.exe",
        ],
        "firefox": [
            Path(os.environ.get("ProgramFiles", "C:\\Program Files")) / "Mozilla Firefox\\firefox.exe",
            Path(os.environ.get("ProgramFiles(x86)", "C:\\Program Files (x86)")) / "Mozilla Firefox\\firefox.exe",
        ],
    }

    installed = []
    for bname, paths in known_browsers.items():
        for p in paths:
            if p.exists():
                installed.append({"name": bname, "path": str(p)})
                break
    data["installed_browsers"] = installed

    # Check running browser processes & memory
    browser_procs: Dict[str, Dict[str, Any]] = {}
    for p in psutil.process_iter(attrs=["name", "memory_info", "cpu_percent"]):
        try:
            pname = (p.info.get("name") or "").lower()
            for bname in ["chrome.exe", "msedge.exe", "brave.exe", "firefox.exe"]:
                if pname == bname:
                    if bname not in browser_procs:
                        browser_procs[bname] = {"process_count": 0, "total_rss_mb": 0.0, "total_cpu": 0.0}
                    mem = p.info.get("memory_info")
                    if mem:
                        browser_procs[bname]["total_rss_mb"] += mem.rss / (1024**2)
                    browser_procs[bname]["total_cpu"] += float(p.info.get("cpu_percent") or 0.0)
                    browser_procs[bname]["process_count"] += 1
        except Exception:
            continue

    # Format numbers
    for bname, stats in browser_procs.items():
        stats["total_rss_mb"] = round(stats["total_rss_mb"], 1)
        stats["total_cpu"] = round(stats["total_cpu"], 1)
    data["running_browsers"] = browser_procs

    # Extension profiles count
    local_app_data = Path(os.environ.get("LOCALAPPDATA", ""))
    chrome_ext_dir = local_app_data / "Google\\Chrome\\User Data\\Default\\Extensions"
    edge_ext_dir = local_app_data / "Microsoft\\Edge\\User Data\\Default\\Extensions"

    extensions: Dict[str, int] = {}
    if chrome_ext_dir.exists():
        try:
            extensions["chrome"] = len([d for d in chrome_ext_dir.iterdir() if d.is_dir()])
        except Exception:
            pass
    if edge_ext_dir.exists():
        try:
            extensions["msedge"] = len([d for d in edge_ext_dir.iterdir() if d.is_dir()])
        except Exception:
            pass
    data["extension_counts"] = extensions

    return data

