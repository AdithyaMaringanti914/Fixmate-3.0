"""
Application Firewall Inventory & Policy Manager.

Identifies running applications, executable paths, PIDs, Windows services,
Windows Store (UWP/WindowsApps) applications, and protects essential Windows
networking services from accidental automatic blocking.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None

from wfp_firewall_migrations import get_wfp_conn, run_wfp_firewall_migrations

ESSENTIAL_WINDOWS_EXES = {
    "system",
    "svchost.exe",
    "lsass.exe",
    "services.exe",
    "csrss.exe",
    "wininit.exe",
    "smss.exe",
    "dns.exe",
    "msmpeng.exe",
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def is_essential_windows_app(app_name: str, executable_path: str) -> bool:
    name = (app_name or "").strip().lower()
    exe = (executable_path or "").strip().lower()
    if name in ESSENTIAL_WINDOWS_EXES:
        return True
    if exe.startswith(r"c:\windows\system32\svchost.exe") or exe.startswith(r"c:\windows\system32\lsass.exe"):
        return True
    return False


class ApplicationManager:
    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        self.db_path = db_path
        run_wfp_firewall_migrations(self.db_path)

    def refresh_running_applications(self, limit: int = 150) -> List[Dict[str, Any]]:
        """Discover running processes, full executable paths, Windows Store apps, and services."""
        if psutil is None:
            return self.list_applications(limit=limit)

        now = _utc_now().isoformat()
        discovered: Dict[str, Dict[str, Any]] = {}

        for proc in psutil.process_iter(["pid", "name", "exe"]):
            try:
                name = proc.info.get("name") or ""
                exe = proc.info.get("exe") or ""
                if not name or not exe:
                    continue
                key = exe.lower()
                if key in discovered:
                    continue
                is_store = "\\windowsapps\\" in key
                essential = is_essential_windows_app(name, exe)
                discovered[key] = {
                    "app_name": name,
                    "executable_path": exe,
                    "app_id_type": "uwp_store_app" if is_store else ("windows_service_host" if name.lower() == "svchost.exe" else "win32_exe"),
                    "is_store_app": 1 if is_store else 0,
                    "is_essential_windows": 1 if essential else 0,
                    "last_pid": int(proc.info.get("pid") or 0),
                }
                if len(discovered) >= limit:
                    break
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        conn = get_wfp_conn(self.db_path)
        try:
            conn.execute("UPDATE wfp_applications SET is_running = 0")
            for item in discovered.values():
                existing = conn.execute(
                    "SELECT id FROM wfp_applications WHERE executable_path = ?",
                    (item["executable_path"],),
                ).fetchone()
                if existing:
                    conn.execute(
                        """
                        UPDATE wfp_applications
                        SET app_name = ?, last_pid = ?, is_running = 1, last_seen_at = ?
                        WHERE id = ?
                        """,
                        (item["app_name"], item["last_pid"], now, existing["id"]),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO wfp_applications
                        (app_name, executable_path, app_id_type, is_store_app, is_essential_windows,
                         last_pid, is_running, policy, first_seen_at, last_seen_at)
                        VALUES (?, ?, ?, ?, ?, ?, 1, 'DEFAULT', ?, ?)
                        """,
                        (
                            item["app_name"],
                            item["executable_path"],
                            item["app_id_type"],
                            item["is_store_app"],
                            item["is_essential_windows"],
                            item["last_pid"],
                            now,
                            now,
                        ),
                    )
            conn.commit()
        finally:
            conn.close()

        return self.list_applications(limit=limit)

    def list_applications(
        self,
        search: str = "",
        policy: str = "",
        running_only: bool = False,
        limit: int = 150,
    ) -> List[Dict[str, Any]]:
        conn = get_wfp_conn(self.db_path)
        try:
            clauses = []
            params: List[Any] = []
            if search:
                clauses.append("(LOWER(app_name) LIKE ? OR LOWER(executable_path) LIKE ?)")
                like = f"%{search.strip().lower()}%"
                params.extend([like, like])
            if policy:
                clauses.append("policy = ?")
                params.append(policy.strip().upper())
            if running_only:
                clauses.append("is_running = 1")
            where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
            params.append(max(1, min(int(limit), 500)))
            rows = conn.execute(
                f"SELECT * FROM wfp_applications {where} ORDER BY is_running DESC, app_name ASC LIMIT ?",
                params,
            ).fetchall()
            out = []
            now = _utc_now()
            for r in rows:
                d = dict(r)
                d["is_store_app"] = bool(d["is_store_app"])
                d["is_essential_windows"] = bool(d["is_essential_windows"])
                d["is_running"] = bool(d["is_running"])
                # Auto-expire temporary policies
                if d.get("temporary_until"):
                    try:
                        exp = datetime.fromisoformat(d["temporary_until"])
                        if exp.tzinfo is None:
                            exp = exp.replace(tzinfo=timezone.utc)
                        if now >= exp:
                            d["policy"] = "DEFAULT"
                            d["temporary_expired"] = True
                    except Exception:
                        pass
                out.append(d)
            return out
        finally:
            conn.close()

    def set_application_policy(
        self,
        *,
        app_name: str,
        executable_path: str,
        policy: str,
        duration_minutes: Optional[int] = None,
        allow_essential_override: bool = False,
    ) -> Dict[str, Any]:
        """Set ALLOW, BLOCK, ALLOW_ONCE, BLOCK_ONCE, or DEFAULT for an application."""
        exe = (executable_path or "").strip()
        name = (app_name or Path(exe).name or "unknown").strip()
        if not exe:
            raise ValueError("executable_path is required to identify an application safely (do not rely on process name alone).")

        pol = policy.strip().upper()
        if pol not in ("ALLOW", "BLOCK", "ALLOW_ONCE", "BLOCK_ONCE", "DEFAULT"):
            raise ValueError(f"Unsupported policy '{policy}'.")

        essential = is_essential_windows_app(name, exe)
        if essential and pol in ("BLOCK", "BLOCK_ONCE") and not allow_essential_override:
            raise ValueError(
                f"SAFETY BLOCK: '{name}' is an essential Windows networking/system executable. "
                "FIXMATE will not automatically block essential Windows services."
            )

        now = _utc_now()
        temp_until = ""
        if pol in ("ALLOW_ONCE", "BLOCK_ONCE") or (duration_minutes and duration_minutes > 0):
            mins = int(duration_minutes) if (duration_minutes and duration_minutes > 0) else 15
            temp_until = (now + timedelta(minutes=mins)).isoformat()

        conn = get_wfp_conn(self.db_path)
        try:
            existing = conn.execute(
                "SELECT id FROM wfp_applications WHERE executable_path = ?", (exe,)
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE wfp_applications
                    SET app_name = ?, policy = ?, temporary_until = ?, last_seen_at = ?
                    WHERE id = ?
                    """,
                    (name, pol, temp_until, now.isoformat(), existing["id"]),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO wfp_applications
                    (app_name, executable_path, is_essential_windows, policy, temporary_until, first_seen_at, last_seen_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (name, exe, 1 if essential else 0, pol, temp_until, now.isoformat(), now.isoformat()),
                )
            conn.commit()
            row = conn.execute("SELECT * FROM wfp_applications WHERE executable_path = ?", (exe,)).fetchone()
            return dict(row) if row else {"app_name": name, "executable_path": exe, "policy": pol}
        finally:
            conn.close()
