import os
import time
import threading
import subprocess
import json
import logging
from typing import List, Dict, Any, Optional
from vision_core.security.command_policy import CommandPolicy, PolicyCategory

_AUTOPILOT_STOP = threading.Event()
_PROPOSALS_LOCK = threading.Lock()
_PROPOSALS: List[Dict[str, Any]] = []


def is_dry_run() -> bool:
    """Check if autopilot is in dry-run mode (defaults to True for security)."""
    val = os.environ.get("AUTOPILOT_DRY_RUN", "1").strip().lower()
    return val not in {"0", "false", "no", "off"}


def stop_autopilot() -> None:
    """Signal autopilot loop to stop immediately."""
    _AUTOPILOT_STOP.set()


def reset_autopilot() -> None:
    """Reset the stop signal."""
    _AUTOPILOT_STOP.clear()


def get_autopilot_proposals() -> List[Dict[str, Any]]:
    """Retrieve recorded autopilot proposals."""
    with _PROPOSALS_LOCK:
        return list(_PROPOSALS)


def clear_autopilot_proposals() -> None:
    """Clear autopilot proposals."""
    with _PROPOSALS_LOCK:
        _PROPOSALS.clear()


def _log_proposed_action(
    problem: str,
    cmd: str,
    score: float,
    status: str = "PENDING",
    evidence: str = "",
    outcome: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    record = {
        "timestamp": time.time(),
        "problem": problem,
        "command": cmd,
        "confidence": score,
        "status": status,
        "evidence": evidence,
        "outcome": outcome or {}
    }
    with _PROPOSALS_LOCK:
        _PROPOSALS.append(record)
    return record


def _run_actual_command(cmd: str) -> dict:
    """Execute command through safe policy gateway."""
    from app import _run_safe_command
    return _run_safe_command(cmd)


def _show_toast(title: str, message: str) -> None:
    # Escape single quotes in title and message to prevent PowerShell injection
    safe_title = title.replace("'", "''")
    safe_msg = message.replace("'", "''")
    ps_cmd = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$notify = New-Object System.Windows.Forms.NotifyIcon; "
        "$notify.Icon = [System.Drawing.SystemIcons]::Information; "
        "$notify.Visible = $true; "
        f"$notify.ShowBalloonTip(5000, '{safe_title}', '{safe_msg}', [System.Windows.Forms.ToolTipIcon]::Info)"
    )
    try:
        subprocess.run(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd], timeout=10)
    except Exception:
        pass


def get_recent_errors(minutes: int = 5) -> List[dict]:
    cmd = [
        "powershell", "-NoProfile", "-Command",
        f"Get-WinEvent -FilterHashtable @{{LogName='System'; Level=1,2; StartTime=(Get-Date).AddMinutes(-{minutes})}} -MaxEvents 5 -ErrorAction SilentlyContinue | Select-Object Id, Message | ConvertTo-Json -Compress"
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        if proc.returncode == 0 and proc.stdout.strip():
            out = proc.stdout.strip()
            if not out:
                return []
            data = json.loads(out)
            if isinstance(data, dict):
                return [data]
            return data
    except Exception:
        pass
    return []


def process_autopilot_iteration(issues=None, errors=None, recently_fixed=None) -> int:
    """
    Runs a single autopilot evaluation iteration.
    Returns the count of actions proposed or evaluated.
    """
    from app import load_issues, app
    from ai_engine import find_matches

    if issues is None:
        issues = load_issues()
    if not issues:
        return 0

    if errors is None:
        errors = get_recent_errors(minutes=5)
    if not errors:
        return 0

    if recently_fixed is None:
        recently_fixed = set()

    policy = CommandPolicy()
    processed_count = 0

    for err in errors:
        if _AUTOPILOT_STOP.is_set():
            break

        err_msg = err.get("Message", "")
        if not err_msg:
            continue

        err_hash = hash(err_msg)
        if err_hash in recently_fixed:
            continue

        # AI Engine threshold matching
        matches, is_good_match = find_matches(err_msg, issues, top_k=1, threshold=0.75)
        if not is_good_match or not matches:
            continue

        best_match = matches[0][0]
        score = matches[0][1] if len(matches[0]) > 1 else 1.0
        solutions = best_match.get("solutions", [])
        if not solutions:
            continue

        sol = solutions[0]
        cmd = sol.get("command", "")
        problem_title = best_match.get("problem", "")

        if not cmd:
            continue

        processed_count += 1

        # 1. DRY-RUN CHECK
        if is_dry_run():
            app.logger.info("AUTOPILOT [DRY-RUN]: Proposed fix for '%s': %s (Confidence: %.2f)", problem_title, cmd, score)
            _log_proposed_action(
                problem=problem_title,
                cmd=cmd,
                score=score,
                status="DRY_RUN_PROPOSED",
                evidence=f"System error: {err_msg[:200]}"
            )
            _show_toast("FixMate Autopilot (Dry-Run)", f"Proposed fix (not applied):\n{problem_title}")
            recently_fixed.add(err_hash)
            continue

        # 2. NON-DRY RUN: Check deterministic policy
        decision = policy.evaluate(cmd)
        if not decision.approved:
            app.logger.warning("AUTOPILOT: Policy blocked fix '%s': %s", cmd, decision.rejection_reason)
            _log_proposed_action(
                problem=problem_title,
                cmd=cmd,
                score=score,
                status="BLOCKED_BY_POLICY",
                evidence=f"Rejection: {decision.rejection_reason}"
            )
            continue

        # 3. SAFETY SEPARATION: Diagnostics (READ_ONLY) vs System Modifications
        if decision.category != PolicyCategory.READ_ONLY:
            # System modifications require explicit approval before execution!
            app.logger.info("AUTOPILOT: Modification requires user approval for '%s': %s", problem_title, cmd)
            _log_proposed_action(
                problem=problem_title,
                cmd=cmd,
                score=score,
                status="REQUIRES_USER_APPROVAL",
                evidence=f"Action ID: {decision.action_id}, Category: {decision.category}"
            )
            _show_toast("FixMate Autopilot", f"Repair requires your approval:\n{problem_title}")
            recently_fixed.add(err_hash)
            continue

        # 4. READ_ONLY Diagnostics can proceed safely
        app.logger.info("AUTOPILOT: Executing read-only diagnostic for %s", problem_title)
        res = _run_actual_command(cmd)
        outcome_status = "SUCCESS" if res.get("success") else "FAILED"
        _log_proposed_action(
            problem=problem_title,
            cmd=cmd,
            score=score,
            status=outcome_status,
            evidence=f"Exit code: {res.get('return_code')}",
            outcome=res
        )
        if res.get("success"):
            recently_fixed.add(err_hash)
            app.logger.info("AUTOPILOT: Diagnostic executed successfully")
        else:
            app.logger.error("AUTOPILOT: Diagnostic failed: %s", res.get("error"))

    return processed_count


def autopilot_loop():
    recently_fixed = set()
    while not _AUTOPILOT_STOP.is_set():
        try:
            process_autopilot_iteration(recently_fixed=recently_fixed)
        except Exception:
            pass

        # Check every 5 minutes in small sleep chunks to allow immediate stop
        for _ in range(60):
            if _AUTOPILOT_STOP.is_set():
                break
            time.sleep(5)


def start_autopilot():
    reset_autopilot()
    t = threading.Thread(target=autopilot_loop, daemon=True, name="AutopilotThread")
    t.start()
