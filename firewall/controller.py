"""
FIXMATE External Firewall Controller.

Manages the single Admin ON/OFF Firewall Protection toggle with:
- Live process, Windows service, and local API verification
- Windows Defender Firewall coexistence check (read-only)
- Explicit warnings when the host has no active firewall protection
- Full audit history persisted in SQLite
- Zero forced process termination
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from firewall.adapters import (
    SUPPORTED_ADAPTERS,
    FirewallAdapterSpec,
    check_local_api,
    find_executable,
    inspect_processes,
    inspect_windows_services,
    request_controlled_start,
    request_controlled_stop,
)
from firewall.defender import check_windows_defender_firewall
from security_migrations import get_security_conn, run_security_migrations


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class FirewallController:
    """
    Controls and verifies the selected external firewall application.

    Dependency-injectable probe/control hooks allow deterministic unit testing
    of launch, shutdown, crash, restart, and Windows Defender coexistence
    without altering host firewall state during test runs.
    """

    def __init__(
        self,
        db_path: Optional[Path | str] = None,
        process_inspector: Optional[Callable[[List[str]], Dict[str, Any]]] = None,
        service_inspector: Optional[Callable[[List[str]], Dict[str, Any]]] = None,
        api_checker: Optional[Callable[[str], Dict[str, Any]]] = None,
        defender_checker: Optional[Callable[[], Dict[str, Any]]] = None,
        start_handler: Optional[Callable[[FirewallAdapterSpec, Optional[str]], Dict[str, Any]]] = None,
        stop_handler: Optional[Callable[[FirewallAdapterSpec, Optional[str]], Dict[str, Any]]] = None,
        executable_finder: Optional[Callable[[FirewallAdapterSpec, str], Optional[str]]] = None,
        verify_delay_sec: float = 0.0,
    ) -> None:
        self.db_path = db_path
        run_security_migrations(self.db_path)
        self._inspect_processes = process_inspector or inspect_processes
        self._inspect_services = service_inspector or inspect_windows_services
        self._check_api = api_checker or check_local_api
        self._check_defender = defender_checker or check_windows_defender_firewall
        self._start_handler = start_handler or request_controlled_start
        self._stop_handler = stop_handler or request_controlled_stop
        self._find_executable = executable_finder or find_executable
        self._verify_delay_sec = max(0.0, float(verify_delay_sec))
        self._event_monitoring_active = False

    def _get_config_row(self) -> Dict[str, Any]:
        conn = get_security_conn(self.db_path)
        try:
            row = conn.execute("SELECT * FROM firewall_configuration WHERE id = 1").fetchone()
            return dict(row) if row else {
                "selected_firewall": "simplewall",
                "desired_state": "OFF",
                "verified_state": "UNKNOWN",
                "executable_path": "",
                "service_name": "",
                "api_endpoint": "",
                "last_verified_at": None,
                "last_error": "",
                "defender_status_json": "{}",
            }
        finally:
            conn.close()

    def _get_spec(self, firewall_id: str) -> FirewallAdapterSpec:
        fid = (firewall_id or "simplewall").strip().lower()
        if fid not in SUPPORTED_ADAPTERS:
            raise ValueError(f"Unsupported firewall '{firewall_id}'. Supported: {', '.join(SUPPORTED_ADAPTERS.keys())}")
        return SUPPORTED_ADAPTERS[fid]

    def configure(self, selected_firewall: str, executable_path: str = "", actor: str = "admin") -> Dict[str, Any]:
        """Select which external firewall application the single ON/OFF toggle controls."""
        spec = self._get_spec(selected_firewall)
        now = _utc_now()
        conn = get_security_conn(self.db_path)
        try:
            conn.execute(
                """
                UPDATE firewall_configuration
                SET selected_firewall = ?, executable_path = ?, service_name = ?,
                    api_endpoint = ?, updated_at = ?
                WHERE id = 1
                """,
                (
                    spec.id,
                    (executable_path or "").strip(),
                    spec.service_names[0] if spec.service_names else "",
                    spec.api_health_url,
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return self.get_status()

    def verify_live_state(self) -> Dict[str, Any]:
        """
        Independently verify actual external firewall process, service, API,
        and Windows Defender Firewall status. Never guesses or trusts cached state.
        """
        cfg = self._get_config_row()
        spec = self._get_spec(cfg.get("selected_firewall", "simplewall"))
        exe_path = self._find_executable(spec, cfg.get("executable_path", ""))

        proc_info = self._inspect_processes(spec.process_names)
        svc_info = self._inspect_services(spec.service_names)
        api_info = self._check_api(spec.api_health_url)
        defender_info = self._check_defender()

        process_healthy = bool(proc_info.get("running"))
        service_healthy = bool(svc_info.get("running")) if svc_info.get("applicable") else process_healthy
        api_healthy = bool(api_info.get("reachable")) if api_info.get("applicable") else True

        # Actual enforcement status requires verified runtime presence
        if svc_info.get("applicable"):
            is_active = service_healthy and (process_healthy or api_healthy)
        else:
            is_active = process_healthy

        verified_state = "ON" if is_active else "OFF"
        now = _utc_now()

        # Detect crash: desired ON, but verified OFF
        desired = (cfg.get("desired_state") or "OFF").upper()
        warnings: List[str] = []
        if desired == "ON" and verified_state == "OFF":
            warnings.append(
                f"{spec.display_name} was expected to be ON but is currently NOT running (possible crash or manual stop)."
            )
        if verified_state == "OFF" and not defender_info.get("any_profile_on", False):
            warnings.append(
                "CRITICAL WARNING: External firewall is OFF and Windows Defender Firewall is NOT active. "
                "This computer may be left without active firewall protection."
            )

        self._event_monitoring_active = verified_state == "ON"

        conn = get_security_conn(self.db_path)
        try:
            conn.execute(
                """
                UPDATE firewall_configuration
                SET verified_state = ?, last_verified_at = ?, defender_status_json = ?, updated_at = ?
                WHERE id = 1
                """,
                (verified_state, now, json.dumps(defender_info), now),
            )
            conn.commit()
        finally:
            conn.close()

        return {
            "selected_firewall": spec.id,
            "display_name": spec.display_name,
            "repo_url": spec.repo_url,
            "desired_state": desired,
            "verified_state": verified_state,
            "protection_active": verified_state == "ON",
            "installed": exe_path is not None or process_healthy or service_healthy,
            "executable_path": exe_path or "",
            "process_health": proc_info,
            "service_health": svc_info,
            "api_health": api_info,
            "defender_firewall": defender_info,
            "event_monitoring_active": self._event_monitoring_active,
            "dlp_monitoring_preserved": True,
            "audit_logging_preserved": True,
            "supports_programmatic_on": spec.supports_programmatic_on,
            "supports_programmatic_off": spec.supports_programmatic_off,
            "limitation_note": spec.limitation_note,
            "native_ui_url": spec.native_ui_url,
            "warnings": warnings,
            "last_verified_at": now,
            "supported_firewalls": [
                {
                    "id": s.id,
                    "display_name": s.display_name,
                    "repo_url": s.repo_url,
                    "supports_programmatic_on": s.supports_programmatic_on,
                    "supports_programmatic_off": s.supports_programmatic_off,
                    "limitation_note": s.limitation_note,
                }
                for s in SUPPORTED_ADAPTERS.values()
            ],
        }

    def get_status(self) -> Dict[str, Any]:
        return self.verify_live_state()

    def get_health(self) -> Dict[str, Any]:
        status = self.verify_live_state()
        healthy = (
            status["verified_state"] == status["desired_state"]
            and (status["protection_active"] or status["defender_firewall"].get("any_profile_on", False))
        )
        return {
            "healthy": healthy,
            "selected_firewall": status["selected_firewall"],
            "desired_state": status["desired_state"],
            "verified_state": status["verified_state"],
            "process_healthy": status["process_health"]["running"],
            "service_healthy": (
                status["service_health"]["running"]
                if status["service_health"]["applicable"]
                else status["process_health"]["running"]
            ),
            "defender_active": bool(status["defender_firewall"].get("any_profile_on", False)),
            "warnings": status["warnings"],
            "last_verified_at": status["last_verified_at"],
            "history": self.get_history(limit=10),
        }

    def get_history(self, limit: int = 25) -> List[Dict[str, Any]]:
        conn = get_security_conn(self.db_path)
        try:
            rows = conn.execute(
                """
                SELECT id, firewall_name, requested_action, previous_state, verified_state,
                       process_healthy, service_healthy, defender_active, warning_message,
                       actor, details_json, timestamp
                FROM firewall_status_history
                ORDER BY id DESC
                LIMIT ?
                """,
                (max(1, min(int(limit), 200)),),
            ).fetchall()
            out = []
            for r in rows:
                item = dict(r)
                try:
                    item["details"] = json.loads(item.pop("details_json") or "{}")
                except Exception:
                    item["details"] = {}
                out.append(item)
            return out
        finally:
            conn.close()

    def toggle(
        self,
        enabled: bool,
        actor: str = "admin",
        selected_firewall: Optional[str] = None,
        executable_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Single Admin ON/OFF toggle for external firewall protection.
        - ON: launch/activate via supported interface, verify process/service, start monitoring.
        - OFF: request controlled shutdown, verify actual stop, preserve DLP/audit/analysis,
               check Windows Defender Firewall and warn if unprotected.
        """
        if selected_firewall:
            self.configure(selected_firewall, executable_path or "", actor=actor)

        before = self.verify_live_state()
        spec = self._get_spec(before["selected_firewall"])
        exe_path = before["executable_path"] or None
        desired_state = "ON" if enabled else "OFF"

        if enabled:
            control_result = self._start_handler(spec, exe_path)
        else:
            control_result = self._stop_handler(spec, exe_path)

        if self._verify_delay_sec > 0:
            time.sleep(self._verify_delay_sec)

        # Persist desired state first so verification compares against it
        now = _utc_now()
        conn = get_security_conn(self.db_path)
        try:
            conn.execute(
                """
                UPDATE firewall_configuration
                SET desired_state = ?, last_error = ?, updated_at = ?
                WHERE id = 1
                """,
                (
                    desired_state,
                    "" if control_result.get("requested") else str(control_result.get("message", ""))[:500],
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()

        after = self.verify_live_state()
        state_matched = after["verified_state"] == desired_state

        warnings = list(after["warnings"])
        if not state_matched:
            if not control_result.get("supported", True):
                warnings.append(
                    control_result.get("message")
                    or f"{spec.display_name} does not expose a supported {desired_state} interface. Use its native interface."
                )
            else:
                warnings.append(
                    f"Requested firewall {desired_state}, but live verification still reports {after['verified_state']}. "
                    "FIXMATE does not claim state changes without verification."
                )

        if not enabled:
            if after["verified_state"] == "OFF":
                warnings.append(
                    "Administrator notice: External firewall protection is OFF. "
                    "FIXMATE DLP monitoring, audit logging, and security analysis remain active."
                )

        # Record immutable history entry
        conn = get_security_conn(self.db_path)
        try:
            conn.execute(
                """
                INSERT INTO firewall_status_history
                (firewall_name, requested_action, previous_state, verified_state,
                 process_healthy, service_healthy, defender_active, warning_message,
                 actor, details_json, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    spec.id,
                    f"TOGGLE_{desired_state}",
                    before["verified_state"],
                    after["verified_state"],
                    1 if after["process_health"]["running"] else 0,
                    1 if (after["service_health"]["running"] if after["service_health"]["applicable"] else after["process_health"]["running"]) else 0,
                    1 if after["defender_firewall"].get("any_profile_on", False) else 0,
                    " | ".join(warnings)[:1000],
                    actor,
                    json.dumps({"control_result": control_result}),
                    _utc_now(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

        return {
            "success": state_matched,
            "requested_state": desired_state,
            "verified_state": after["verified_state"],
            "state_verified": state_matched,
            "control_result": control_result,
            "status": {**after, "warnings": warnings},
            "warnings": warnings,
            "preserved_controls": {
                "dlp_monitoring": True,
                "audit_logging": True,
                "fixmate_security_analysis": True,
                "windows_defender_untouched": True,
            },
        }

    def launch_native_interface(self) -> Dict[str, Any]:
        """Provide safe native interface launch path or URL for the selected firewall."""
        status = self.verify_live_state()
        spec = self._get_spec(status["selected_firewall"])
        exe_path = status["executable_path"]
        if spec.native_ui_url:
            return {
                "success": True,
                "method": "url",
                "native_ui_url": spec.native_ui_url,
                "message": f"Open {spec.display_name} native interface at {spec.native_ui_url}",
            }
        if exe_path and os.name == "nt" and Path(exe_path).exists():
            try:
                subprocess.Popen([exe_path], shell=False)
                return {
                    "success": True,
                    "method": "executable",
                    "executable_path": exe_path,
                    "message": f"Launched {spec.display_name} native interface.",
                }
            except Exception as exc:
                return {"success": False, "error": str(exc)[:300]}
        return {
            "success": False,
            "error": f"{spec.display_name} executable not found locally. Repository: {spec.repo_url}",
            "repo_url": spec.repo_url,
        }
