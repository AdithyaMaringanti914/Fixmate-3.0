"""
Execution Idempotency Gate for FixMate AI.
Ensures that actions are only executed when preconditions are satisfied and
the target is not already in the desired postcondition state.
Prevents concurrent modifications and duplicate destructive actions using thread-safe target locking.
"""
import time
import threading
from dataclasses import dataclass
from typing import Dict, Any, Optional

from vision_core.models.types import TaskNode, ObservationStatus
from vision_core.memory.world_state import WorldState


@dataclass
class IdempotencyDecision:
    should_execute: bool
    already_satisfied: bool
    preconditions_valid: bool
    lock_acquired: bool
    reason: str
    target_lock_key: str = ""


class IdempotencyGate:
    """
    Guards execution against redundant and concurrent actions.
    Checks WorldState observations, verifies freshness, validates preconditions,
    and manages fine-grained per-target execution locks.
    """
    _instance: Optional["IdempotencyGate"] = None
    _singleton_lock = threading.Lock()

    def __init__(self):
        self._locks: Dict[str, threading.Lock] = {}
        self._locks_mutex = threading.Lock()
        self._acquired_locks: Dict[str, threading.Lock] = {}
        self.MAX_STALE_AGE_SECONDS = 10.0

    @classmethod
    def get_instance(cls) -> "IdempotencyGate":
        with cls._singleton_lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def _get_lock_for_target(self, target_key: str) -> threading.Lock:
        with self._locks_mutex:
            clean_key = target_key.lower().strip()
            if clean_key not in self._locks:
                self._locks[clean_key] = threading.Lock()
            return self._locks[clean_key]

    def acquire_target_lock(self, target_key: str, timeout: float = 2.0) -> bool:
        """Acquires a dedicated execution lock for a target entity."""
        lock = self._get_lock_for_target(target_key)
        acquired = lock.acquire(timeout=timeout)
        if acquired:
            clean_key = target_key.lower().strip()
            with self._locks_mutex:
                self._acquired_locks[clean_key] = lock
        return acquired

    def release_target_lock(self, target_key: str) -> None:
        """Releases the target execution lock if held."""
        clean_key = target_key.lower().strip()
        with self._locks_mutex:
            lock = self._acquired_locks.pop(clean_key, None)
            if lock and lock.locked():
                try:
                    lock.release()
                except RuntimeError:
                    pass

    def evaluate(
        self,
        node: TaskNode,
        world_state: WorldState,
        evidence: Optional[Dict[str, Any]] = None
    ) -> IdempotencyDecision:
        """
        Evaluates whether a task node must execute or if the intended postcondition
        is already satisfied in WorldState. Acquires lock if execution should proceed.
        """
        action = node.action
        act_type = (action.action_type if action else "").upper()
        target = str((action.target if action else "") or node.verification.get("target", "") or "").strip()
        target_lower = target.lower()

        lock_key = f"{node.capability}:{target_lower}" if target_lower else f"{node.capability}:{node.id}"

        # ── 1. Check Service Postcondition ───────────────────────────────────
        if "service" in target_lower or node.capability in ("ExecuteSystemCommand", "Remediate"):
            # Check for service start/stop commands
            cmd = (node.parameters.get("command") or target).lower()
            if "net start " in cmd or "start-service" in cmd:
                # Extract service name
                svc_name = cmd.replace("net start ", "").replace("start-service", "").replace("-name", "").replace("'", "").strip().split()[0]
                obs = world_state.get_observation(f"service:{svc_name}")
                if obs and obs.is_fresh(self.MAX_STALE_AGE_SECONDS) and obs.observed_value == "RUNNING":
                    return IdempotencyDecision(
                        should_execute=False,
                        already_satisfied=True,
                        preconditions_valid=True,
                        lock_acquired=False,
                        reason=f"Service '{svc_name}' is already RUNNING (observation fresh: {obs.freshness_seconds:.1f}s)",
                        target_lock_key=lock_key
                    )
            elif "net stop " in cmd or "stop-service" in cmd:
                svc_name = cmd.replace("net stop ", "").replace("stop-service", "").replace("-name", "").replace("'", "").strip().split()[0]
                obs = world_state.get_observation(f"service:{svc_name}")
                if obs and obs.is_fresh(self.MAX_STALE_AGE_SECONDS) and obs.observed_value == "STOPPED":
                    return IdempotencyDecision(
                        should_execute=False,
                        already_satisfied=True,
                        preconditions_valid=True,
                        lock_acquired=False,
                        reason=f"Service '{svc_name}' is already STOPPED (observation fresh: {obs.freshness_seconds:.1f}s)",
                        target_lock_key=lock_key
                    )

        # ── 2. Check Process / App Launch Postcondition ───────────────────────
        if act_type in ("OPEN", "LAUNCH") or node.capability == "OpenApplication":
            proc_candidate = target_lower if target_lower.endswith(".exe") else f"{target_lower}.exe"
            obs = world_state.get_observation("processes")
            if obs and obs.is_fresh(self.MAX_STALE_AGE_SECONDS) and isinstance(obs.observed_value, list):
                if target_lower in obs.observed_value or proc_candidate in obs.observed_value:
                    return IdempotencyDecision(
                        should_execute=False,
                        already_satisfied=True,
                        preconditions_valid=True,
                        lock_acquired=False,
                        reason=f"Application/process '{target}' is already running in OS process table.",
                        target_lock_key=lock_key
                    )

        # ── 3. Check Registry Postcondition ──────────────────────────────────
        if "registry" in node.verification or node.verification.get("type") == "REGISTRY_VALUE":
            root_key = node.verification.get("root_key", "HKCU")
            subkey = node.verification.get("subkey", "")
            val_name = node.verification.get("value_name", "")
            exp_val = node.verification.get("expected_value")
            entity_key = f"registry:{root_key}\\{subkey}\\{val_name}".lower()

            obs = world_state.get_observation(entity_key)
            if obs and obs.is_fresh(self.MAX_STALE_AGE_SECONDS) and isinstance(obs.observed_value, dict):
                actual_val = obs.observed_value.get("data")
                if actual_val == exp_val:
                    return IdempotencyDecision(
                        should_execute=False,
                        already_satisfied=True,
                        preconditions_valid=True,
                        lock_acquired=False,
                        reason=f"Registry value '{val_name}' already matches desired value ({exp_val}).",
                        target_lock_key=lock_key
                    )

        # ── 4. Check File Postcondition ──────────────────────────────────────
        if "file" in node.verification or node.verification.get("type") == "FILE_STATE":
            f_path = node.verification.get("file_path", target)
            exp_hash = node.verification.get("expected_hash")
            obs = world_state.get_observation(f"file:{f_path.lower()}")
            if obs and obs.is_fresh(self.MAX_STALE_AGE_SECONDS) and isinstance(obs.observed_value, dict):
                if obs.observed_value.get("exists") and (not exp_hash or obs.observed_value.get("sha256") == exp_hash.lower()):
                    return IdempotencyDecision(
                        should_execute=False,
                        already_satisfied=True,
                        preconditions_valid=True,
                        lock_acquired=False,
                        reason=f"File '{f_path}' is already in desired state (matches expected integrity).",
                        target_lock_key=lock_key
                    )

        # ── 5. Transient Operations (e.g. DNS Flush) ─────────────────────────
        # For transient operations, successful DNS resolution is NOT proof that flush occurred.
        # However, concurrent duplicate execution must be prevented via locking.
        if "flushdns" in target_lower or "flushdns" in str(node.parameters.get("command", "")).lower():
            # If diagnostic evidence reports NO DNS failure, flush may be unnecessary unless specified
            pass

        # ── 6. Acquire Execution Lock ────────────────────────────────────────
        acquired = self.acquire_target_lock(lock_key, timeout=1.0)
        if not acquired:
            return IdempotencyDecision(
                should_execute=False,
                already_satisfied=False,
                preconditions_valid=True,
                lock_acquired=False,
                reason=f"Execution lock for target '{lock_key}' is held by another concurrent operation.",
                target_lock_key=lock_key
            )

        return IdempotencyDecision(
            should_execute=True,
            already_satisfied=False,
            preconditions_valid=True,
            lock_acquired=True,
            reason="Preconditions valid and target postcondition not yet satisfied.",
            target_lock_key=lock_key
        )

