import time
import threading
import subprocess
import json
import logging
from typing import List

def _show_toast(title: str, message: str) -> None:
    ps_cmd = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$notify = New-Object System.Windows.Forms.NotifyIcon; "
        "$notify.Icon = [System.Drawing.SystemIcons]::Information; "
        "$notify.Visible = $true; "
        f"$notify.ShowBalloonTip(5000, '{title}', '{message}', [System.Windows.Forms.ToolTipIcon]::Info)"
    )
    subprocess.run(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd])

def get_recent_errors(minutes=5) -> List[dict]:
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

def autopilot_loop():
    from app import load_issues, _run_safe_command, app
    from ai_engine import find_matches

    # Keep track of recently fixed errors so we don't loop endlessly
    recently_fixed = set()

    while True:
        try:
            issues = load_issues()
            if not issues:
                time.sleep(60)
                continue

            errors = get_recent_errors(minutes=5)
            for err in errors:
                err_msg = err.get("Message", "")
                if not err_msg:
                    continue
                
                # Check if we already handled this type of error recently
                err_hash = hash(err_msg)
                if err_hash in recently_fixed:
                    continue

                # Query the AI engine
                # We use a strict threshold (0.75) to ensure we only apply fixes to issues we are highly confident about
                matches, is_good_match = find_matches(err_msg, issues, top_k=1, threshold=0.75)
                if is_good_match and matches:
                    best_match = matches[0][0]
                    solutions = best_match.get("solutions", [])
                    
                    if not solutions:
                        continue
                        
                    # Execute the first safe solution
                    sol = solutions[0]
                    cmd = sol.get("command", "")
                    if cmd:
                        app.logger.info("AUTOPILOT: Executing fix for %s", best_match.get('problem'))
                        res = _run_safe_command(cmd)
                        if res.get("success"):
                            recently_fixed.add(err_hash)
                            app.logger.info("AUTOPILOT: Fix applied successfully")
                            _show_toast("FixMate Autopilot", f"Silently fixed system issue:\n{best_match.get('problem')}")
                        else:
                            app.logger.error("AUTOPILOT: Fix failed: %s", res.get("error"))
        except Exception as e:
            pass
        
        time.sleep(300) # Check every 5 minutes

def start_autopilot():
    t = threading.Thread(target=autopilot_loop, daemon=True, name="AutopilotThread")
    t.start()
