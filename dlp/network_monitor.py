"""
Outbound Network Transfer Observation for FIXMATE DLP.

TRANSPARENCY & PRIVACY RULES:
- Uses OS-supported connection inventory (psutil) to observe active outbound sockets.
- Clearly marks TLS/HTTPS (port 443) payload content as NOT inspected; NEVER installs
  silent TLS MITM certificates and NEVER claims payload visibility over encrypted streams.
"""

from __future__ import annotations

import socket
from datetime import datetime, timezone
from typing import Any, Dict, List

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None

from dlp.application_monitor import infer_channel_for_app


def _safe_reverse_dns(ip: str) -> str:
    try:
        host, _, _ = socket.gethostbyaddr(ip)
        return host
    except Exception:
        return ""


def snapshot_outbound_connections(limit: int = 50, resolve_dns: bool = False) -> List[Dict[str, Any]]:
    """Capture current active outbound TCP/UDP connections with process attribution."""
    if psutil is None:
        return []
    results: List[Dict[str, Any]] = []
    proc_cache: Dict[int, Dict[str, str]] = {}

    try:
        conns = psutil.net_connections(kind="inet")
    except Exception:
        return []

    for c in conns:
        if not c.raddr:
            continue
        remote_ip = getattr(c.raddr, "ip", "") or ""
        remote_port = getattr(c.raddr, "port", 0) or 0
        if not remote_ip or remote_ip in ("127.0.0.1", "::1", "0.0.0.0"):
            continue

        pid = c.pid or 0
        if pid not in proc_cache:
            name, exe, user = "unknown", "", "unknown"
            if pid > 0:
                try:
                    p = psutil.Process(pid)
                    name = p.name()
                    exe = p.exe() or ""
                    user = p.username() or "unknown"
                except Exception:
                    pass
            proc_cache[pid] = {"name": name, "exe": exe, "user": user}

        pinfo = proc_cache[pid]
        encrypted_channel = remote_port in (443, 8443, 993, 995, 465, 587, 22)
        domain = _safe_reverse_dns(remote_ip) if resolve_dns else ""

        results.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "pid": pid,
                "application": pinfo["name"],
                "executable_path": pinfo["exe"],
                "user_account": pinfo["user"],
                "local_ip": getattr(c.laddr, "ip", "") if c.laddr else "",
                "local_port": getattr(c.laddr, "port", 0) if c.laddr else 0,
                "remote_ip": remote_ip,
                "remote_port": remote_port,
                "domain": domain,
                "channel": infer_channel_for_app(pinfo["name"]),
                "status": c.status or "UNKNOWN",
                "observation_basis": "observed",
                "tls_encrypted": encrypted_channel,
                "payload_visibility": "metadata_only_tls_encrypted" if encrypted_channel else "connection_metadata_only",
            }
        )
        if len(results) >= limit:
            break

    return results
