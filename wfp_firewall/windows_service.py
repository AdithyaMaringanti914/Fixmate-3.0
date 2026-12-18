"""
FIXMATE Native Windows Service & Restricted IPC Command Dispatcher.

Security Architecture:
- Flask API does NOT perform unrestricted privileged WFP operations directly.
- Privileged policy mutations are validated and dispatched through this restricted
  command allowlist with HMAC-SHA256 authentication, audit logging, and safe
  cleanup of ONLY FIXMATE-owned WFP objects on shutdown or emergency disable.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path
from typing import Any, Dict, Optional

from wfp_firewall.manager import FixmateFirewallManager

ALLOWED_SERVICE_COMMANDS = {
    "inspect_engine",
    "create_rule",
    "update_rule",
    "delete_rule",
    "rollback_policy",
    "set_app_policy",
    "emergency_disable",
}


class RestrictedFirewallServiceIPC:
    """Validated local IPC command boundary between Flask API and FIXMATE Native WFP Service."""

    def __init__(
        self,
        manager: Optional[FixmateFirewallManager] = None,
        shared_secret: Optional[str] = None,
    ) -> None:
        self.manager = manager or FixmateFirewallManager()
        self._secret = (shared_secret or os.environ.get("FIXMATE_WFP_IPC_SECRET") or secrets.token_hex(32)).encode("utf-8")

    def sign_request(self, command: str, payload: Dict[str, Any], actor: str = "admin") -> Dict[str, Any]:
        canonical = json.dumps({"command": command, "payload": payload, "actor": actor}, sort_keys=True, separators=(",", ":")).encode("utf-8")
        sig = hmac.new(self._secret, canonical, hashlib.sha256).hexdigest()
        return {"command": command, "payload": payload, "actor": actor, "hmac_sha256": sig}

    def verify_request(self, envelope: Dict[str, Any]) -> bool:
        cmd = str(envelope.get("command") or "")
        payload = envelope.get("payload") if isinstance(envelope.get("payload"), dict) else {}
        actor = str(envelope.get("actor") or "admin")
        provided = str(envelope.get("hmac_sha256") or "")
        canonical = json.dumps({"command": cmd, "payload": payload, "actor": actor}, sort_keys=True, separators=(",", ":")).encode("utf-8")
        expected = hmac.new(self._secret, canonical, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, provided)

    def dispatch(self, envelope: Dict[str, Any]) -> Dict[str, Any]:
        if not self.verify_request(envelope):
            self.manager.log_audit("IPC_AUTH_FAILED", actor=str(envelope.get("actor", "unknown")), success=False)
            raise PermissionError("IPC authentication failed (invalid HMAC signature).")

        cmd = str(envelope.get("command") or "")
        if cmd not in ALLOWED_SERVICE_COMMANDS:
            self.manager.log_audit("IPC_COMMAND_REJECTED", actor=str(envelope.get("actor", "admin")), target=cmd, success=False)
            raise ValueError(f"Command '{cmd}' is not in the restricted service allowlist.")

        payload = envelope.get("payload") or {}
        actor = str(envelope.get("actor") or "admin")

        if cmd == "inspect_engine":
            return self.manager.bridge.inspect_engine()
        if cmd == "create_rule":
            res = self.manager.rules.create_rule(payload, actor=actor)
            self.manager.log_audit("RULE_CREATED", actor=actor, target=str(res["rule"]["id"]), success=True, details={"name": res["rule"]["rule_name"]})
            return res
        if cmd == "update_rule":
            rid = int(payload["rule_id"])
            res = self.manager.rules.update_rule(rid, payload.get("updates") or {}, actor=actor)
            self.manager.log_audit("RULE_UPDATED", actor=actor, target=str(rid), success=res is not None)
            return {"rule": res}
        if cmd == "delete_rule":
            rid = int(payload["rule_id"])
            ok = self.manager.rules.delete_rule(rid, actor=actor)
            self.manager.log_audit("RULE_DELETED", actor=actor, target=str(rid), success=ok)
            return {"deleted": ok}
        if cmd == "rollback_policy":
            res = self.manager.rules.rollback_to_snapshot(payload.get("snapshot_id"), actor=actor)
            self.manager.log_audit("POLICY_ROLLBACK", actor=actor, target=str(payload.get("snapshot_id", "latest")), success=bool(res.get("success")))
            return res
        if cmd == "set_app_policy":
            res = self.manager.applications.set_application_policy(
                app_name=str(payload.get("app_name") or ""),
                executable_path=str(payload.get("executable_path") or ""),
                policy=str(payload.get("policy") or "ALLOW"),
                duration_minutes=payload.get("duration_minutes"),
            )
            self.manager.log_audit("APP_POLICY_UPDATED", actor=actor, target=str(payload.get("executable_path")), success=True, details={"policy": payload.get("policy")})
            return {"application": res}
        if cmd == "emergency_disable":
            return self.manager.emergency_disable(actor=actor)

        raise ValueError(f"Unhandled command: {cmd}")
