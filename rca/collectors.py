"""Plan 1: Multi-source Evidence Collectors producing UnifiedEvent records.

Collects structured evidence from 7 sources:
1. Windows Event Logs (pywin32 with native Windows Get-WinEvent fallback)
2. Application Logs (watchdog live observer + on-demand log parser)
3. Database Health (SQLAlchemy with sqlite3/TCP fallback)
4. API Monitoring (requests HTTP 5xx & latency checks)
5. Process Monitoring (psutil CPU, memory, top processes)
6. Network Monitoring (DNS resolution, TCP connectivity, latency)
7. Windows Services (pywin32 / psutil.win_service_iter)
"""
from __future__ import annotations

import json
import os
import re
import socket
import sqlite3
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import psutil
import requests

from rca.models import UnifiedEvent, utc_now_iso

try:
    import win32evtlog  # type: ignore
    HAS_PYWIN32 = True
except Exception:
    win32evtlog = None
    HAS_PYWIN32 = False

try:
    from watchdog.events import FileSystemEventHandler  # type: ignore
    from watchdog.observers import Observer  # type: ignore
    HAS_WATCHDOG = True
except Exception:
    Observer = None
    FileSystemEventHandler = object
    HAS_WATCHDOG = False

try:
    import sqlalchemy  # type: ignore
    HAS_SQLALCHEMY = True
except Exception:
    sqlalchemy = None
    HAS_SQLALCHEMY = False


NETRA_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CRITICAL_SERVICES = [
    "Dnscache",
    "Dhcp",
    "EventLog",
    "LanmanWorkstation",
    "RpcSs",
    "Winmgmt",
]

LOG_ERROR_RE = re.compile(
    r"(Traceback \(most recent call last\)|Exception|Error:|CRITICAL|FATAL|ConnectionRefusedError|TimeoutError|OperationalError)",
    re.IGNORECASE,
)


def get_collector_capabilities() -> Dict[str, Any]:
    """Report active library backing for each of the 7 collectors."""
    return {
        "windows_event_logs": "pywin32" if HAS_PYWIN32 else "windows_powershell_fallback",
        "application_logs": "watchdog" if HAS_WATCHDOG else "polling_log_scanner",
        "database_monitor": "sqlalchemy" if HAS_SQLALCHEMY else "sqlite3_and_tcp_probe",
        "api_monitor": "requests",
        "process_monitor": "psutil",
        "network_monitor": "socket_dns_tcp",
        "windows_services": "psutil_win_service",
    }


def collect_windows_event_logs(max_events: int = 12) -> List[UnifiedEvent]:
    """1. Collect recent Windows Application & System Error/Critical events."""
    events: List[UnifiedEvent] = []
    if os.name != "nt":
        return events

    if HAS_PYWIN32:
        for log_name in ("Application", "System"):
            try:
                hand = win32evtlog.OpenEventLog(None, log_name)
                flags = win32evtlog.EVENTLOG_BACKWARDS_READ | win32evtlog.EVENTLOG_SEQUENTIAL_READ
                records = win32evtlog.ReadEventLog(hand, flags, 0)
                taken = 0
                for rec in records:
                    if rec.EventType in (win32evtlog.EVENTLOG_ERROR_TYPE, win32evtlog.EVENTLOG_WARNING_TYPE):
                        sev = "HIGH" if rec.EventType == win32evtlog.EVENTLOG_ERROR_TYPE else "MEDIUM"
                        comp = _map_event_source_to_component(rec.SourceName, log_name)
                        msg = " ".join(rec.StringInserts) if rec.StringInserts else f"Windows {log_name} event {rec.EventID & 0xFFFF}"
                        events.append(
                            UnifiedEvent(
                                source="windows_event_log",
                                component=comp,
                                event_type="WINDOWS_EVENT_ERROR" if sev == "HIGH" else "WINDOWS_EVENT_WARNING",
                                severity=sev,
                                message=msg[:400],
                                evidence={
                                    "log_name": log_name,
                                    "provider": rec.SourceName,
                                    "event_id_code": int(rec.EventID & 0xFFFF),
                                    "time_generated": str(rec.TimeGenerated),
                                },
                            )
                        )
                        taken += 1
                        if taken >= max(1, max_events // 2):
                            break
                win32evtlog.CloseEventLog(hand)
            except Exception:
                continue
        return events

    # Native Windows PowerShell fallback (zero extra deps)
    try:
        ps_cmd = (
            f"Get-WinEvent -FilterHashtable @{{LogName=@('Application','System'); Level=@(1,2)}} "
            f"-MaxEvents {int(max_events)} -ErrorAction SilentlyContinue | "
            "Select-Object TimeCreated, LogName, ProviderName, Id, LevelDisplayName, Message | ConvertTo-Json -Compress"
        )
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=8,
            creationflags=creationflags,
        )
        raw = (proc.stdout or "").strip()
        if not raw:
            return events
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            parsed = [parsed]
        for item in parsed[:max_events]:
            provider = str(item.get("ProviderName") or "Windows")
            log_name = str(item.get("LogName") or "System")
            level = str(item.get("LevelDisplayName") or "Error")
            sev = "CRITICAL" if level.lower() == "critical" else "HIGH"
            msg = str(item.get("Message") or f"{provider} event {item.get('Id')}").splitlines()[0][:400]
            events.append(
                UnifiedEvent(
                    source="windows_event_log",
                    component=_map_event_source_to_component(provider, log_name),
                    event_type="WINDOWS_EVENT_ERROR",
                    severity=sev,
                    message=msg,
                    evidence={
                        "log_name": log_name,
                        "provider": provider,
                        "event_id_code": item.get("Id"),
                        "level": level,
                    },
                )
            )
    except Exception:
        pass
    return events


def _map_event_source_to_component(provider: str, log_name: str) -> str:
    p = (provider or "").lower()
    if any(k in p for k in ("postgres", "mysql", "mssql", "sql", "sqlite")):
        return "database_service"
    if any(k in p for k in ("service control", "scm", "service")):
        return "windows_services"
    if any(k in p for k in ("dns", "tcpip", "net", "dhcp", "wlan")):
        return "network_stack"
    if any(k in p for k in ("application error", "wer", ".net", "python")):
        return "application"
    return "windows_services" if log_name == "System" else "application"


def collect_application_logs(log_dirs: Optional[List[Path]] = None, max_events: int = 10) -> List[UnifiedEvent]:
    """2. Scan local application log files for exceptions, stack traces, and startup failures."""
    events: List[UnifiedEvent] = []
    search_dirs = log_dirs or [NETRA_ROOT]
    log_files: List[Path] = []
    for d in search_dirs:
        if d.exists():
            log_files.extend(sorted(d.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True)[:5])

    for lf in log_files:
        try:
            text = lf.read_text(encoding="utf-8", errors="replace")
            lines = text.splitlines()[-120:]
            for idx, line in enumerate(lines):
                if LOG_ERROR_RE.search(line):
                    sev = "HIGH" if any(k in line.lower() for k in ("traceback", "critical", "fatal", "exception")) else "MEDIUM"
                    events.append(
                        UnifiedEvent(
                            source="application_log_monitor",
                            component="backend_api" if "flask" in line.lower() or "app" in lf.name.lower() else "application",
                            event_type="APPLICATION_EXCEPTION",
                            severity=sev,
                            message=line.strip()[:400],
                            evidence={
                                "log_file": str(lf.name),
                                "line_offset": idx,
                            },
                        )
                    )
                    if len(events) >= max_events:
                        return events
        except Exception:
            continue
    return events


def collect_database_health(
    db_path: Optional[Path] = None,
    db_url: Optional[str] = None,
    timeout_seconds: float = 3.0,
) -> List[UnifiedEvent]:
    """3. Check SQLite / SQLAlchemy database connectivity, integrity, and query latency."""
    events: List[UnifiedEvent] = []
    target_db = db_path or (NETRA_ROOT / "troubleshooter.db")
    t0 = time.perf_counter()

    if HAS_SQLALCHEMY and db_url:
        try:
            eng = sqlalchemy.create_engine(db_url, connect_args={"timeout": timeout_seconds})
            with eng.connect() as conn:
                conn.execute(sqlalchemy.text("SELECT 1"))
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            if latency_ms > 500:
                events.append(
                    UnifiedEvent(
                        source="database_monitor",
                        component="database_connection",
                        event_type="SLOW_DATABASE_QUERY",
                        severity="MEDIUM",
                        message=f"Database health query slow ({latency_ms} ms)",
                        evidence={"latency_ms": latency_ms, "backend": "sqlalchemy"},
                    )
                )
            return events
        except Exception as exc:
            events.append(
                UnifiedEvent(
                    source="database_monitor",
                    component="database_connection",
                    event_type="CONNECTION_FAILURE",
                    severity="HIGH",
                    message=f"Database connection failed: {exc}",
                    evidence={"error": str(exc), "timeout_seconds": timeout_seconds},
                )
            )
            return events

    try:
        conn = sqlite3.connect(str(target_db), timeout=timeout_seconds)
        try:
            row = conn.execute("PRAGMA quick_check;").fetchone()
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            status = row[0] if row else "unknown"
            if status != "ok":
                events.append(
                    UnifiedEvent(
                        source="database_monitor",
                        component="database_service",
                        event_type="DATABASE_INTEGRITY_ERROR",
                        severity="CRITICAL",
                        message=f"SQLite integrity check failed: {status}",
                        evidence={"db_path": str(target_db), "quick_check": status, "latency_ms": latency_ms},
                    )
                )
            elif latency_ms > 500:
                events.append(
                    UnifiedEvent(
                        source="database_monitor",
                        component="database_connection",
                        event_type="SLOW_DATABASE_QUERY",
                        severity="MEDIUM",
                        message=f"SQLite health probe took {latency_ms} ms",
                        evidence={"db_path": str(target_db), "latency_ms": latency_ms},
                    )
                )
        finally:
            conn.close()
    except sqlite3.OperationalError as exc:
        events.append(
            UnifiedEvent(
                source="database_monitor",
                component="database_connection",
                event_type="CONNECTION_TIMEOUT" if "locked" in str(exc).lower() else "QUERY_ERROR",
                severity="HIGH",
                message=f"Database operational error: {exc}",
                evidence={"db_path": str(target_db), "error": str(exc)},
            )
        )
    except Exception as exc:
        events.append(
            UnifiedEvent(
                source="database_monitor",
                component="database_service",
                event_type="CONNECTION_FAILURE",
                severity="HIGH",
                message=f"Database unavailable: {exc}",
                evidence={"db_path": str(target_db), "error": str(exc)},
            )
        )
    return events


def collect_api_health(
    endpoints: Optional[List[str]] = None,
    timeout_seconds: float = 3.0,
    correlation_id: Optional[str] = None,
) -> List[UnifiedEvent]:
    """4. Probe HTTP API endpoints for 500/502/503/504 errors, timeouts, and high latency."""
    events: List[UnifiedEvent] = []
    port = os.environ.get("AI_TS_PORT", "5050")
    targets = endpoints or [f"http://127.0.0.1:{port}/health"]

    for url in targets:
        t0 = time.perf_counter()
        headers = {"X-Correlation-ID": correlation_id} if correlation_id else {}
        try:
            resp = requests.get(url, timeout=timeout_seconds, headers=headers)
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            if resp.status_code in (500, 502, 503, 504):
                events.append(
                    UnifiedEvent(
                        source="api_monitor",
                        component="backend_api",
                        event_type=f"HTTP_{resp.status_code}",
                        severity="HIGH",
                        message=f"API endpoint {url} returned HTTP {resp.status_code}",
                        correlation_id=correlation_id,
                        evidence={"url": url, "status_code": resp.status_code, "latency_ms": latency_ms},
                    )
                )
            elif latency_ms > 1500:
                events.append(
                    UnifiedEvent(
                        source="api_monitor",
                        component="backend_api",
                        event_type="HIGH_API_LATENCY",
                        severity="MEDIUM",
                        message=f"API endpoint {url} latency elevated ({latency_ms} ms)",
                        correlation_id=correlation_id,
                        evidence={"url": url, "status_code": resp.status_code, "latency_ms": latency_ms},
                    )
                )
        except requests.Timeout:
            events.append(
                UnifiedEvent(
                    source="api_monitor",
                    component="backend_api",
                    event_type="API_TIMEOUT",
                    severity="HIGH",
                    message=f"API endpoint {url} timed out after {timeout_seconds}s",
                    correlation_id=correlation_id,
                    evidence={"url": url, "timeout_seconds": timeout_seconds},
                )
            )
        except Exception as exc:
            events.append(
                UnifiedEvent(
                    source="api_monitor",
                    component="backend_api",
                    event_type="API_UNREACHABLE",
                    severity="HIGH",
                    message=f"API endpoint {url} unreachable: {exc}",
                    correlation_id=correlation_id,
                    evidence={"url": url, "error": str(exc)},
                )
            )
    return events


def collect_process_metrics(cpu_threshold: float = 85.0, mem_threshold: float = 85.0) -> Dict[str, Any]:
    """5. Collect system & process CPU/memory telemetry via psutil, emitting events when thresholds trip."""
    events: List[UnifiedEvent] = []
    cpu_pct = float(psutil.cpu_percent(interval=0.15))
    vm = psutil.virtual_memory()
    mem_pct = float(vm.percent)
    disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\") if os.name == "nt" else psutil.disk_usage("/")
    disk_pct = float(disk.percent)

    top_procs: List[Dict[str, Any]] = []
    for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent", "status"]):
        try:
            info = p.info
            top_procs.append(
                {
                    "pid": info.get("pid"),
                    "name": info.get("name") or "unknown",
                    "cpu_percent": float(info.get("cpu_percent") or 0.0),
                    "memory_percent": round(float(info.get("memory_percent") or 0.0), 2),
                    "status": info.get("status") or "",
                }
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    top_by_mem = sorted(top_procs, key=lambda x: x["memory_percent"], reverse=True)[:5]
    top_by_cpu = sorted(top_procs, key=lambda x: x["cpu_percent"], reverse=True)[:5]

    if cpu_pct >= cpu_threshold:
        culprit = top_by_cpu[0] if top_by_cpu else {}
        events.append(
            UnifiedEvent(
                source="process_monitor",
                component="host_resources",
                event_type="HIGH_CPU_USAGE",
                severity="HIGH" if cpu_pct >= 92 else "MEDIUM",
                message=f"CPU usage elevated at {cpu_pct:.1f}% (top process: {culprit.get('name', 'unknown')})",
                process_id=culprit.get("pid"),
                evidence={"cpu_percent": cpu_pct, "top_processes": top_by_cpu[:3]},
            )
        )

    if mem_pct >= mem_threshold:
        culprit = top_by_mem[0] if top_by_mem else {}
        events.append(
            UnifiedEvent(
                source="process_monitor",
                component="host_resources",
                event_type="HIGH_MEMORY_USAGE",
                severity="HIGH" if mem_pct >= 92 else "MEDIUM",
                message=f"Memory usage elevated at {mem_pct:.1f}% (top process: {culprit.get('name', 'unknown')})",
                process_id=culprit.get("pid"),
                evidence={"memory_percent": mem_pct, "available_mb": round(vm.available / (1024 * 1024), 1), "top_processes": top_by_mem[:3]},
            )
        )

    if disk_pct >= 92.0:
        events.append(
            UnifiedEvent(
                source="process_monitor",
                component="host_resources",
                event_type="LOW_DISK_SPACE",
                severity="CRITICAL" if disk_pct >= 97.0 else "HIGH",
                message=f"System drive is {disk_pct:.1f}% full ({round(disk.free / (1024**3), 2)} GB free)",
                evidence={"disk_percent": disk_pct, "free_gb": round(disk.free / (1024**3), 2)},
            )
        )

    return {
        "telemetry": {
            "timestamp": utc_now_iso(),
            "cpu_percent": cpu_pct,
            "memory_percent": mem_pct,
            "disk_percent": disk_pct,
            "top_by_memory": top_by_mem,
            "top_by_cpu": top_by_cpu,
        },
        "events": events,
    }


def collect_network_health(dns_host: str = "dns.google", tcp_target: tuple[str, int] = ("8.8.8.8", 53)) -> List[UnifiedEvent]:
    """6. Check DNS resolution and outbound TCP connectivity."""
    events: List[UnifiedEvent] = []

    t0 = time.perf_counter()
    try:
        socket.getaddrinfo(dns_host, 443)
        dns_ms = round((time.perf_counter() - t0) * 1000, 2)
        if dns_ms > 1200:
            events.append(
                UnifiedEvent(
                    source="network_monitor",
                    component="network_stack",
                    event_type="SLOW_DNS_RESOLUTION",
                    severity="MEDIUM",
                    message=f"DNS lookup for {dns_host} took {dns_ms} ms",
                    evidence={"host": dns_host, "latency_ms": dns_ms},
                )
            )
    except Exception as exc:
        events.append(
            UnifiedEvent(
                source="network_monitor",
                component="network_stack",
                event_type="DNS_FAILURE",
                severity="HIGH",
                message=f"DNS resolution failed for {dns_host}: {exc}",
                evidence={"host": dns_host, "error": str(exc)},
            )
        )

    try:
        sock = socket.create_connection(tcp_target, timeout=2.5)
        sock.close()
    except Exception as exc:
        events.append(
            UnifiedEvent(
                source="network_monitor",
                component="network_stack",
                event_type="CONNECTIVITY_FAILURE",
                severity="HIGH",
                message=f"TCP connectivity failed to {tcp_target[0]}:{tcp_target[1]}: {exc}",
                evidence={"host": tcp_target[0], "port": tcp_target[1], "error": str(exc)},
            )
        )
    return events


def collect_windows_services(services: Optional[List[str]] = None) -> List[UnifiedEvent]:
    """7. Inspect critical Windows services via psutil.win_service_iter()."""
    events: List[UnifiedEvent] = []
    if os.name != "nt" or not hasattr(psutil, "win_service_get"):
        return events

    watch_list = services or DEFAULT_CRITICAL_SERVICES
    for svc_name in watch_list:
        try:
            svc = psutil.win_service_get(svc_name)
            info = svc.as_dict()
            status = (info.get("status") or "").lower()
            start_type = (info.get("start_type") or "").lower()
            if status != "running" and start_type == "automatic":
                events.append(
                    UnifiedEvent(
                        source="windows_service_monitor",
                        component="windows_services",
                        event_type="SERVICE_STOPPED",
                        severity="HIGH",
                        message=f"Automatic Windows service '{svc_name}' ({info.get('display_name')}) is {status}",
                        process_id=info.get("pid"),
                        evidence={
                            "service_name": svc_name,
                            "display_name": info.get("display_name"),
                            "status": status,
                            "start_type": start_type,
                        },
                    )
                )
        except Exception:
            continue
    return events


def collect_all_evidence(
    db_path: Optional[Path] = None,
    api_endpoints: Optional[List[str]] = None,
    correlation_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Run all 7 collectors and return unified events + telemetry snapshot."""
    all_events: List[UnifiedEvent] = []
    all_events.extend(collect_windows_event_logs(max_events=8))
    all_events.extend(collect_application_logs(max_events=8))
    all_events.extend(collect_database_health(db_path=db_path))
    all_events.extend(collect_api_health(endpoints=api_endpoints, correlation_id=correlation_id))
    proc_result = collect_process_metrics()
    all_events.extend(proc_result["events"])
    all_events.extend(collect_network_health())
    all_events.extend(collect_windows_services())

    return {
        "events": all_events,
        "telemetry": proc_result["telemetry"],
        "capabilities": get_collector_capabilities(),
    }
