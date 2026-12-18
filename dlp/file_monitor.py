"""Local File & Removable Media Inspection for FIXMATE DLP."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None


def list_removable_drives() -> List[Dict[str, Any]]:
    """Detect mounted removable media drives (USB/external) without modifying them."""
    drives: List[Dict[str, Any]] = []
    if psutil is None:
        return drives
    for part in psutil.disk_partitions(all=False):
        opts = (part.opts or "").lower()
        if "removable" in opts:
            drives.append(
                {
                    "device": part.device,
                    "mountpoint": part.mountpoint,
                    "fstype": part.fstype,
                    "opts": part.opts,
                }
            )
    return drives


def scan_directory_metadata(directory: str | Path, max_files: int = 50) -> List[Dict[str, Any]]:
    """Enumerate candidate files in a directory for local DLP classification."""
    root = Path(directory)
    if not root.exists() or not root.is_dir():
        return []
    items: List[Dict[str, Any]] = []
    for entry in root.iterdir():
        if len(items) >= max_files:
            break
        try:
            if entry.is_file():
                st = entry.stat()
                items.append(
                    {
                        "name": entry.name,
                        "path": str(entry),
                        "size_bytes": st.st_size,
                        "mtime": st.st_mtime,
                    }
                )
        except OSError:
            continue
    return items
