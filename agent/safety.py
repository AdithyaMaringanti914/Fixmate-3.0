import datetime
import json
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from agent.models import PlanStep, RiskTier


class SafetyPolicyEnforcer:
    """
    Enforces risk tiers, user approval requirements, rollback logging,
    emergency stop hotkey/callbacks, and audit logging.
    """

    def __init__(self, audit_log_path: Optional[Path] = None):
        self.audit_log_path = audit_log_path or (Path(__file__).resolve().parent / "audit_log.jsonl")
        self._abort_requested = False
        self._lock = threading.Lock()
        self.approval_callback: Optional[Callable[[PlanStep], bool]] = None
        self.medium_cancel_window_sec = 5

    def request_abort(self):
        """Global emergency cancellation."""
        with self._lock:
            self._abort_requested = True
        print("[Safety] Emergency ABORT requested!")

    def is_aborted(self) -> bool:
        with self._lock:
            return self._abort_requested

    def reset_abort(self):
        with self._lock:
            self._abort_requested = False

    def log_audit(self, action: str, args: Dict[str, Any], risk: RiskTier, result: Dict[str, Any]):
        """Persist structured audit record."""
        record = {
            "timestamp": datetime.datetime.now().isoformat(),
            "action": action,
            "args": args,
            "risk": risk,
            "result": result,
        }
        try:
            with open(self.audit_log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")
        except Exception as e:
            print(f"[Safety] Failed to write audit log: {e}")

    def create_restore_point_or_rollback_log(self, step: PlanStep) -> str:
        """Create Windows system restore point or structured rollback info before medium/high action."""
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        rollback_desc = f"Rollback checkpoint for step {step.step_id} ({step.action}) at {timestamp}: {step.rollback or 'No automatic rollback'}"

        if step.risk == "high":
            # Attempt to create Windows restore point if enabled
            try:
                ps_rp = f"Checkpoint-Computer -Description 'FixMate Auto-{step.action}' -RestorePointType 'MODIFY_SETTINGS' -ErrorAction SilentlyContinue"
                subprocess.run(["powershell", "-NoProfile", "-Command", ps_rp], timeout=15)
            except Exception:
                pass

        return rollback_desc

    def check_and_approve(
        self,
        step: PlanStep,
        ui_notifier: Optional[Callable[[str, str], None]] = None,
    ) -> Tuple[bool, str]:
        """
        Evaluates risk tier:
        - Low: Auto-runs immediately.
        - Medium: Shows in UI, waits 5s cancel window unless aborted.
        - High: Requires explicit user approval callback.
        """
        if self.is_aborted():
            return False, "Execution aborted by emergency stop."

        # Password / Payment / Security software guard
        action_str = f"{step.action} {json.dumps(step.args)}".lower()
        if any(term in action_str for term in ["password", "credential", "creditcard", "bank", "paypal", "pay"]):
            return False, "Security violation: actions attempting credential or payment manipulation are forbidden."

        if step.risk == "low":
            return True, "Low risk — auto-approved."

        # Medium Risk: 5s cancel window
        if step.risk == "medium":
            if ui_notifier:
                ui_notifier("APPROVE_PENDING", f"Medium-risk action '{step.action}' starting in {self.medium_cancel_window_sec}s. Press Stop to cancel.")

            # 5s cancellation countdown check
            for _ in range(self.medium_cancel_window_sec * 5):
                if self.is_aborted():
                    return False, "Cancelled during 5-second medium risk window."
                time.sleep(0.2)

            return True, "Medium risk — cancel window elapsed without cancellation."

        # High Risk: Explicit Approval Required
        if step.risk == "high":
            if ui_notifier:
                ui_notifier("HIGH_RISK_APPROVAL_REQUIRED", f"High-risk action '{step.action}' requires explicit approval. Expected outcome: {step.expected_outcome}")

            if self.approval_callback:
                approved = self.approval_callback(step)
                if not approved:
                    return False, f"High-risk action '{step.action}' was rejected by user."
                return True, "High risk — explicitly approved by user."
            else:
                # In headless/unattended mode, do not run high-risk actions without approval callback
                return False, f"High-risk action '{step.action}' skipped because no approval callback was registered."

        return True, "Approved."

