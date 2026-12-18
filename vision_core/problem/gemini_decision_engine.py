"""
FIXMATE Gemini Investigative & Hybrid Decision-Based Troubleshooting Engine.

100% REAL Gemini API + Live Windows Probes + Safe Deterministic Remediation + Visual GUI (zero mocks):
1. INVESTIGATE: Runs Gemini-selected strictly read-only PowerShell probes to discover the
   actual live Windows state (exact PnP InstanceIds, Service statuses, Adapters, Errors).
2. HYPOTHESIZE: Builds 3-4 distinct, ranked solution paths (H1 -> H2 -> H3 -> H4).
3. HYBRID ACT & PIVOT:
   - RUN_SAFE_FIX: Executes strictly allowlisted, reversible Windows repair commands
     (Enable-PnpDevice, Start-Service, Restart-Service, Enable-NetAdapter, Clear-DnsClientCache,
      pnputil /scan-devices, etc.) — 100% deterministic, zero pixel-click errors, zero MMC UIPI drops!
     Automatically handles UAC elevation cleanly when FixMate is non-elevated.
   - OPEN_URI + FREEFALL_STEP: Used for user-level Windows Settings UI (ms-settings:*) and
     desktop apps where UIPI does not block clicks.
   - RE_INVESTIGATE: Re-runs read-only OS probes to VERIFY the fix actually worked.
   - NEXT_HYPOTHESIS: Automatically abandons failed/stalled solutions and pivots to H2, H3, H4.
"""

from __future__ import annotations

import ctypes
import io
import json
import os
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from providers.factory import ProviderFactory

# Strict allowlist for deterministic Windows Settings / built-in control entry points
SAFE_MS_SETTINGS_RE = re.compile(r"^ms-settings:[a-z0-9\-_]+$", re.IGNORECASE)
SAFE_WIN_TOOLS = {
    "devmgmt.msc",
    "services.msc",
    "mmsys.cpl",
    "ncpa.cpl",
    "appwiz.cpl",
    "powercfg.cpl",
    "main.cpl",
    "desk.cpl",
    "timedate.cpl",
    "sysdm.cpl",
    "inetcpl.cpl",
    "control.exe",
    "taskmgr.exe",
}

# Strict read-only PowerShell cmdlet allowlist for live OS investigation
READONLY_PS_PREFIXES = (
    "get-service",
    "get-pnpdevice",
    "get-netadapter",
    "get-netipconfiguration",
    "get-netconnectionprofile",
    "get-dnsclientserveraddress",
    "get-volume",
    "get-disk",
    "get-ciminstance",
    "get-process",
    "get-itemproperty",
    "get-printer",
    "get-appxpackage",
    "get-scheduledtask",
    "get-winevent",
    "get-hotfix",
    "get-netfirewallprofile",
    "test-netconnection",
)

# Strict allowlist for reversible, safe Windows remediation commands (zero destructive ops)
SAFE_REMEDIATION_PREFIXES = (
    "enable-pnpdevice ",
    "start-service ",
    "restart-service ",
    "set-service ",
    "enable-netadapter ",
    "restart-netadapter ",
    "clear-dnsclientcache",
    "ipconfig /flushdns",
    "ipconfig /renew",
    "pnputil /scan-devices",
)

FORBIDDEN_PS_TOKENS = (
    ";", "&&", "||", "`", "$(", "invoke-", "iex", "start-process",
    "remove-", "new-", "reg delete", "del ", "rm ", "format-", "format ",
    "shutdown", "stop-computer", "restart-computer", "out-file", ">", ">>",
    "disable-netfirewall", "set-netfirewallprofile", "netsh advfirewall set",
)


def _is_admin() -> bool:
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _extract_json_object(raw_text: str) -> Dict[str, Any]:
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("Empty response from Gemini API.")
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL | re.IGNORECASE)
    if fenced:
        text = fenced.group(1).strip()
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("Gemini response JSON was not an object.")
    return parsed


def is_safe_readonly_probe(cmd: str) -> bool:
    c = (cmd or "").strip()
    if not c or len(c) > 280:
        return False
    low = c.lower()
    if any(tok in low for tok in FORBIDDEN_PS_TOKENS):
        return False
    if any(w in low for w in ("stop-", "restart-", "set-", "enable-", "disable-", "start-service")):
        return False
    segments = [s.strip() for s in low.split("|") if s.strip()]
    if not segments:
        return False
    if not any(segments[0].startswith(p) for p in READONLY_PS_PREFIXES):
        return False
    allowed_pipe_stages = (
        "select-object", "select ", "where-object", "where ", "sort-object",
        "format-table", "format-list", "ft ", "fl ", "convertto-json", "measure-object",
    )
    for seg in segments[1:]:
        if not any(seg.startswith(a) for a in allowed_pipe_stages):
            return False
    return True


def is_safe_remediation_command(cmd: str) -> bool:
    """Validate that a remediation command is strictly in the safe, reversible Windows repair allowlist."""
    c = (cmd or "").strip()
    if not c or len(c) > 320:
        return False
    low = c.lower()
    if any(tok in low for tok in FORBIDDEN_PS_TOKENS) or "|" in low:
        return False
    if not any(low.startswith(p) for p in SAFE_REMEDIATION_PREFIXES):
        return False
    # Set-Service may only set StartupType to Automatic or Manual (never Disabled)
    if low.startswith("set-service ") and "disabled" in low:
        return False
    return True


def run_readonly_probe(cmd: str, timeout_sec: int = 8) -> Dict[str, Any]:
    if not is_safe_readonly_probe(cmd):
        return {"command": cmd, "ok": False, "output": "", "error": "Rejected by read-only probe allowlist."}
    if os.name != "nt":
        return {"command": cmd, "ok": False, "output": "", "error": "Windows required."}
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        out = (proc.stdout or "").strip()[:3500]
        err = (proc.stderr or "").strip()[:400]
        return {"command": cmd, "ok": proc.returncode == 0, "output": out, "error": err}
    except Exception as exc:
        return {"command": cmd, "ok": False, "output": "", "error": str(exc)[:300]}


def run_safe_remediation_command(cmd: str, timeout_sec: int = 25) -> Dict[str, Any]:
    """
    Execute a strictly allowlisted reversible Windows remediation command.
    - If FixMate is already Administrator: runs directly with captured output.
    - If FixMate is non-elevated: requests a single clean Windows UAC elevation prompt
      via Start-Process -Verb RunAs and captures stdout/stderr + exit code via temp files.
    """
    if not is_safe_remediation_command(cmd):
        return {"command": cmd, "ok": False, "output": "", "error": "Rejected by safe remediation allowlist."}
    if os.name != "nt":
        return {"command": cmd, "ok": False, "output": "", "error": "Windows required."}

    if _is_admin():
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
                shell=False,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return {
                "command": cmd,
                "ok": proc.returncode == 0,
                "elevated": True,
                "output": (proc.stdout or "").strip()[:1000] or "Command succeeded.",
                "error": (proc.stderr or "").strip()[:400],
            }
        except Exception as exc:
            return {"command": cmd, "ok": False, "elevated": True, "output": "", "error": str(exc)[:300]}

    # Non-elevated: run via a temporary wrapper script with UAC RunAs so the user approves once
    tmp_dir = Path(tempfile.mkdtemp(prefix="fixmate_fix_"))
    script_path = tmp_dir / "fix.ps1"
    out_path = tmp_dir / "out.txt"
    code_path = tmp_dir / "code.txt"
    try:
        ps_body = (
            "$ErrorActionPreference = 'Continue'\n"
            f"$res = ({cmd}) 2>&1 | Out-String\n"
            f"$res | Out-File -FilePath '{out_path}' -Encoding utf8\n"
            f"if ($?) {{ '0' | Out-File -FilePath '{code_path}' -Encoding ascii }} "
            f"else {{ '1' | Out-File -FilePath '{code_path}' -Encoding ascii }}\n"
        )
        script_path.write_text(ps_body, encoding="utf-8")

        launcher = (
            f"$p = Start-Process powershell.exe "
            f"-ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','{script_path}' "
            f"-Verb RunAs -WindowStyle Hidden -Wait -PassThru; exit $p.ExitCode"
        )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", launcher],
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout_sec + 15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        output = out_path.read_text(encoding="utf-8", errors="ignore").strip()[:1000] if out_path.exists() else ""
        rc_text = code_path.read_text(encoding="ascii", errors="ignore").strip() if code_path.exists() else ""
        ok = (proc.returncode == 0) and (rc_text == "0")
        err = (proc.stderr or "").strip()[:400]
        if not ok and not err:
            err = output or "Elevation cancelled or command returned non-zero."
        return {
            "command": cmd,
            "ok": ok,
            "elevated": True,
            "output": output or ("Elevated fix completed." if ok else ""),
            "error": err if not ok else "",
        }
    except Exception as exc:
        return {"command": cmd, "ok": False, "elevated": False, "output": "", "error": str(exc)[:300]}
    finally:
        for f in (script_path, out_path, code_path):
            try:
                f.unlink(missing_ok=True)
            except Exception:
                pass
        try:
            tmp_dir.rmdir()
        except Exception:
            pass


def capture_live_screen_png(max_width: int = 1280) -> Optional[bytes]:
    try:
        from PIL import ImageGrab  # type: ignore

        img = ImageGrab.grab(all_screens=False)
        if img.width > max_width:
            ratio = max_width / float(img.width)
            img = img.resize((max_width, max(1, int(img.height * ratio))))
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        return buf.getvalue()
    except Exception:
        return None


def get_active_window_title() -> str:
    if os.name != "nt":
        return ""
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value.strip()
    except Exception:
        return ""


def open_safe_windows_entrypoint(target: str) -> Tuple[bool, str]:
    t = (target or "").strip()
    if not t:
        return False, "No entrypoint target specified."
    if os.name != "nt":
        return False, "Windows entrypoint launching requires Windows."

    if SAFE_MS_SETTINGS_RE.match(t):
        try:
            os.startfile(t)  # type: ignore[attr-defined]
            return True, f"Opened Windows Settings URI: {t}"
        except Exception as exc:
            return False, f"Failed to open {t}: {exc}"

    if t.lower() in SAFE_WIN_TOOLS:
        try:
            if t.lower().endswith(".cpl"):
                subprocess.Popen(["control.exe", t], shell=False)
            else:
                os.startfile(t)  # type: ignore[attr-defined]
            return True, f"Launched Windows built-in tool: {t}"
        except Exception as exc:
            return False, f"Failed to launch {t}: {exc}"

    return False, f"Entrypoint '{t}' rejected by safety allowlist."


PROBE_GENERATION_PROMPT = """You are FIXMATE's Windows Diagnostic Investigator.
First decide whether the user's input is a PROBLEM_REPORT (something is broken, missing, failing, slow, not working) OR a DIRECT_GOAL (user simply wants to open an app/file/game, click something, or change a setting — e.g. "open Raji", "launch Notepad", "open Chrome").

- If it is a DIRECT_GOAL: return {"is_problem_report": false, "probes": []}. Do NOT run diagnostic probes for simple app/game/file launches!
- If it is a PROBLEM_REPORT: suggest 2 to 3 STRICTLY READ-ONLY PowerShell commands to inspect the real current state of the PC BEFORE attempting any fix. Always include `InstanceId` when querying `Get-PnpDevice`.

ALLOWED starting cmdlets ONLY: Get-Service, Get-PnpDevice, Get-NetAdapter, Get-NetIPConfiguration, Get-DnsClientServerAddress, Get-Volume, Get-CimInstance, Get-Process, Get-ItemProperty, Get-Printer, Get-AppxPackage, Get-WinEvent, Get-NetFirewallProfile.
NO semicolons, NO Set-/Stop-/Restart-/Start-/Remove- commands, NO redirects.

Examples:
- "open Raji - An Ancient Epic" -> {"is_problem_report": false, "probes": []}
- "Bluetooth not working" -> {"is_problem_report": true, "probes": ["Get-Service bthserv,BTAGService | Select-Object Name,Status,StartType", "Get-PnpDevice -Class Bluetooth | Select-Object Status,FriendlyName,Problem,InstanceId"]}
- "Wi-Fi keeps disconnecting" -> {"is_problem_report": true, "probes": ["Get-NetAdapter | Select-Object Name,Status,LinkSpeed", "Get-Service WlanSvc | Select-Object Name,Status,StartType"]}

Return ONLY valid JSON:
{
  "is_problem_report": true,
  "probes": ["<readonly powershell command 1>", "<readonly powershell command 2>"]
}
"""

MULTI_HYPOTHESIS_PLANNER_PROMPT = """You are FIXMATE's Senior Windows Troubleshooting & Hybrid Decision Planner.
You have the user's request AND real live Windows diagnostic probe results from their PC.

CRITICAL ENGINEERING RULES:
1. Respond ONLY with a valid JSON object matching the schema below.
2. NEVER use fragile mouse-clicking in Device Manager (`devmgmt.msc`) or Services (`services.msc`) when a deterministic safe PowerShell fix is available!
   - If live evidence shows a disabled PnP device (e.g., `CM_PROB_DISABLED` with an `InstanceId`), set `fix_command` to:
     `Enable-PnpDevice -InstanceId '<exact InstanceId from evidence>' -Confirm:$false`
   - If live evidence shows a stopped Windows service (e.g., `BTAGService`, `bthserv`, `WlanSvc`, `Audiosrv`, `Spooler`), set `fix_command` to:
     `Start-Service -Name '<ServiceName>'` (or `Restart-Service -Name '<ServiceName>'`)
   - If a network adapter is disabled: `Enable-NetAdapter -Name '<AdapterName>' -Confirm:$false`
   - If DNS cache is stale: `Clear-DnsClientCache`
   - Only use `OPEN_SETTINGS_URI` (`ms-settings:...`) + `ui_goal` for user-level Windows Settings UI toggles (like Taskbar notification icons, Bluetooth toggle, Display/Sound settings)!
3. ALWAYS generate 3 to 4 DISTINCT, ORDERED hypotheses (`hypotheses[]`) so if H1 fails or doesn't fully fix the problem, FIXMATE automatically pivots to H2, H3, H4.

ALLOWED `fix_command` prefixes ONLY (no pipes, no semicolons):
`Enable-PnpDevice`, `Start-Service`, `Restart-Service`, `Set-Service`, `Enable-NetAdapter`, `Restart-NetAdapter`, `Clear-DnsClientCache`, `ipconfig /flushdns`, `ipconfig /renew`, `pnputil /scan-devices`.

JSON SCHEMA:
{
  "input_type": "PROBLEM_REPORT" | "DIRECT_GOAL",
  "understood_problem": "Clear root-cause summary incorporating live OS evidence",
  "evidence_summary": "Key facts discovered from live Windows probes",
  "hypotheses": [
    {
      "id": "H1",
      "title": "Short name of solution path #1",
      "why_likely": "Why ranked here based on live evidence",
      "execution_type": "SAFE_FIX_COMMAND" | "GUI_SETTINGS",
      "fix_command": "Exact allowlisted PowerShell fix command (or empty string if GUI_SETTINGS)",
      "verify_probe": "Read-only Get-* PowerShell probe to verify this fix worked (optional)",
      "entry_action": {
        "type": "OPEN_SETTINGS_URI" | "LAUNCH_TOOL" | "NONE",
        "target": "ms-settings:... (for GUI_SETTINGS) or empty string"
      },
      "ui_goal": "Concrete imperative UI instruction if GUI_SETTINGS",
      "when_to_abandon": "Condition to pivot to next hypothesis"
    }
  ],
  "initial_entry_action": {
    "type": "OPEN_SETTINGS_URI" | "LAUNCH_TOOL" | "NONE",
    "target": ""
  },
  "freefall_compiled_goal": "Concrete summary of H1 remediation",
  "verification_criteria": "How to verify the problem is actually solved"
}
"""

VISION_DECISION_PROMPT_TEMPLATE = """You are FIXMATE's Live Investigative & Self-Pivoting Visual Controller on Windows 10/11.
You are looking at a LIVE screenshot of the user's desktop right now.

ORIGINAL USER PROBLEM:
{user_input}

LIVE OS DIAGNOSTIC EVIDENCE:
{evidence_json}

MULTI-HYPOTHESIS PLAN (with status of each hypothesis):
{hypotheses_json}

CURRENTLY ACTIVE HYPOTHESIS:
{active_hypothesis_json}

ACTIVE FOREGROUND WINDOW TITLE:
{active_window}

STEP HISTORY:
{history_json}

DECIDE THE SINGLE BEST NEXT ACTION:
1. `RUN_SAFE_FIX`: Prefer this for enabling disabled PnP devices (`Enable-PnpDevice -InstanceId '...' -Confirm:$false`), starting/restarting services (`Start-Service -Name '...'`), enabling network adapters, or flushing DNS! Never try to click inside Device Manager or Services MMC when `RUN_SAFE_FIX` can do it reliably.
2. `OPEN_URI`: If the active hypothesis is a `GUI_SETTINGS` step and its `ms-settings:...` page is NOT open on screen, open it.
3. `FREEFALL_STEP`: ONLY when a user-level Windows Settings / app window IS visibly open and focused on screen, give ONE short, concrete UI micro-goal.
4. `RE_INVESTIGATE`: Run a read-only `Get-*` PowerShell probe to confirm whether the underlying hardware/service issue is now fixed.
5. `NEXT_HYPOTHESIS`: If the active hypothesis already succeeded partially (e.g. adapter enabled, now check taskbar icon) OR failed/doesn't apply, immediately move on to the next hypothesis!
6. `DONE`: Live evidence AND/OR screenshot confirm the user's problem is actually solved!
7. `NEEDS_USER`: Only if ALL hypotheses are exhausted or blocked by hardware/user-only input.

Respond ONLY with valid JSON:
{{
  "observation": "What you actually see on the current screenshot and evidence",
  "decision": "RUN_SAFE_FIX" | "OPEN_URI" | "FREEFALL_STEP" | "RE_INVESTIGATE" | "NEXT_HYPOTHESIS" | "DONE" | "NEEDS_USER",
  "reason": "Why you chose this exact decision",
  "fix_command": "Exact allowlisted remediation command (for RUN_SAFE_FIX)",
  "target_uri": "ms-settings:... (for OPEN_URI)",
  "micro_goal": "Concrete single UI step (for FREEFALL_STEP)",
  "probe_command": "Read-only Get-* PowerShell command (for RE_INVESTIGATE)",
  "confidence": 0.0
}}
"""


class GeminiDecisionEngine:
    """Real Gemini-powered investigative, deterministic-fix + visual-GUI decision engine."""

    def __init__(self, provider=None) -> None:
        self._provider = provider

    def _get_provider(self):
        if self._provider is not None:
            return self._provider
        return ProviderFactory.create()

    def investigate_live_system(
        self,
        user_input: str,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> List[Dict[str, Any]]:
        provider = self._get_provider()
        if log_callback:
            log_callback(f"[Investigator] Generating live Windows diagnostic probes for: {user_input}")
        try:
            raw = provider.chat(
                [
                    {"role": "system", "content": PROBE_GENERATION_PROMPT},
                    {"role": "user", "content": f"USER INPUT: {user_input}"},
                ]
            )
            parsed = _extract_json_object(raw)
            if parsed.get("is_problem_report") is False:
                if log_callback:
                    log_callback("[Investigator] Detected DIRECT_GOAL — skipping diagnostic probes.")
                return []
            probes = parsed.get("probes") or []
        except Exception as exc:
            if log_callback:
                log_callback(f"[Investigator] Probe generation skipped ({exc})")
            return []

        results: List[Dict[str, Any]] = []
        for cmd in probes[:3]:
            cmd_str = str(cmd).strip()
            if not cmd_str:
                continue
            res = run_readonly_probe(cmd_str)
            results.append(res)
            if log_callback:
                snippet = (res.get("output") or res.get("error") or "no output").replace("\r", " ").replace("\n", " | ")[:200]
                log_callback(f"[Investigator] Probe `{cmd_str}` -> {snippet}")
        return results

    def understand_and_plan(
        self,
        user_input: str,
        *,
        include_screenshot: bool = False,
        run_investigation: bool = True,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        cleaned = (user_input or "").strip()
        if not cleaned:
            raise ValueError("User input cannot be empty.")

        evidence: List[Dict[str, Any]] = []
        if run_investigation:
            evidence = self.investigate_live_system(cleaned, log_callback=log_callback)

        provider = self._get_provider()
        active_win = get_active_window_title()
        user_prompt = (
            f"USER INPUT: {cleaned}\n"
            f"CURRENT ACTIVE WINDOW: {active_win or 'Unknown'}\n"
            f"LIVE WINDOWS DIAGNOSTIC EVIDENCE:\n{json.dumps(evidence, indent=2, ensure_ascii=True)}\n"
            "Return ONLY the JSON multi-hypothesis plan."
        )

        raw_response = ""
        if include_screenshot:
            png = capture_live_screen_png()
            if png:
                raw_response = provider.vision(png, f"{MULTI_HYPOTHESIS_PLANNER_PROMPT}\n\n{user_prompt}")

        if not raw_response:
            raw_response = provider.chat(
                [
                    {"role": "system", "content": MULTI_HYPOTHESIS_PLANNER_PROMPT},
                    {"role": "user", "content": user_prompt},
                ]
            )

        plan = _extract_json_object(raw_response)
        plan["live_evidence"] = evidence
        plan.setdefault("input_type", "PROBLEM_REPORT")
        plan.setdefault("understood_problem", cleaned)
        plan.setdefault("evidence_summary", "")
        hyps = plan.get("hypotheses") or []
        if not hyps:
            hyps = [
                {
                    "id": "H1",
                    "title": "Primary remediation",
                    "why_likely": "Direct remediation for user request",
                    "execution_type": "GUI_SETTINGS",
                    "fix_command": "",
                    "verify_probe": "",
                    "entry_action": plan.get("initial_entry_action") or {"type": "NONE", "target": ""},
                    "ui_goal": plan.get("freefall_compiled_goal") or cleaned,
                    "when_to_abandon": "If control is absent or fails twice",
                }
            ]
        plan["hypotheses"] = hyps
        first_h = hyps[0]
        plan.setdefault("initial_entry_action", first_h.get("entry_action") or {"type": "NONE", "target": ""})
        plan.setdefault("freefall_compiled_goal", first_h.get("ui_goal") or first_h.get("title") or cleaned)
        plan.setdefault("verification_criteria", "Confirm the Windows problem is resolved.")

        if log_callback:
            log_callback(f"[Gemini Planner] Diagnosis: {plan['understood_problem']}")
            if plan.get("evidence_summary"):
                log_callback(f"[Gemini Planner] Live Evidence: {plan['evidence_summary'][:220]}")
            log_callback(
                f"[Gemini Planner] Prepared {len(hyps)} ranked solution path(s): "
                + " -> ".join(f"{h.get('id')}:{h.get('title')} [{h.get('execution_type', 'GUI')}]" for h in hyps)
            )

        return plan

    def decide_next_step_from_screen(
        self,
        *,
        user_input: str,
        plan: Dict[str, Any],
        hypotheses_state: List[Dict[str, Any]],
        active_hypothesis: Dict[str, Any],
        history: List[Dict[str, Any]],
        screenshot_png: Optional[bytes] = None,
    ) -> Dict[str, Any]:
        provider = self._get_provider()
        png = screenshot_png if screenshot_png is not None else capture_live_screen_png()
        active_win = get_active_window_title()

        prompt = VISION_DECISION_PROMPT_TEMPLATE.format(
            user_input=user_input,
            evidence_json=json.dumps(plan.get("live_evidence", []), ensure_ascii=True)[:2000],
            hypotheses_json=json.dumps(hypotheses_state, ensure_ascii=True)[:2000],
            active_hypothesis_json=json.dumps(active_hypothesis, ensure_ascii=True),
            active_window=active_win or "Unknown",
            history_json=json.dumps(history[-8:], ensure_ascii=True),
        )

        if png:
            raw = provider.vision(png, prompt)
        else:
            raw = provider.chat([{"role": "user", "content": prompt}])

        dec = _extract_json_object(raw)
        dec.setdefault("observation", "")
        dec.setdefault("decision", "NEEDS_USER")
        dec.setdefault("reason", "")
        dec.setdefault("fix_command", "")
        dec.setdefault("target_uri", "")
        dec.setdefault("micro_goal", "")
        dec.setdefault("probe_command", "")
        dec.setdefault("confidence", 0.5)
        return dec

    def execute_decision_loop(
        self,
        *,
        user_input: str,
        freefall_bridge: Any,
        mode: str = "live",
        private_app: Optional[str] = None,
        fake: Optional[bool] = None,
        max_steps: int = 10,
        stop_event: Optional[threading.Event] = None,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> Tuple[bool, str, Dict[str, Any]]:
        history: List[Dict[str, Any]] = []

        try:
            plan = self.understand_and_plan(
                user_input,
                include_screenshot=False,
                run_investigation=True,
                log_callback=log_callback,
            )
        except Exception as exc:
            if log_callback:
                log_callback(f"[Gemini Planner] API error ({exc}); falling back to direct Freefall execution.")
            return freefall_bridge.execute_supervised(
                instruction=user_input,
                private_app=private_app,
                mode=mode,
                fake=fake,
                log_callback=log_callback,
            )

        if mode != "live":
            compiled = plan.get("freefall_compiled_goal") or user_input
            ok, summary, details = freefall_bridge.execute_supervised(
                instruction=compiled,
                private_app=private_app,
                mode=mode,
                fake=fake,
                log_callback=log_callback,
            )
            details["gemini_plan"] = plan
            return ok, summary, details

        hypotheses_state: List[Dict[str, Any]] = [
            {**h, "status": "ACTIVE" if idx == 0 else "PENDING", "attempts": 0}
            for idx, h in enumerate(plan.get("hypotheses") or [])
        ]
        active_idx = 0
        consecutive_failures = 0

        def _prepare_hypothesis(h: Dict[str, Any], step_label: int) -> None:
            # If hypothesis is GUI_SETTINGS, open its ms-settings URI deterministically first
            if str(h.get("execution_type", "")).upper() != "SAFE_FIX_COMMAND":
                entry = h.get("entry_action") or {}
                target = str(entry.get("target") or "").strip()
                if target and entry.get("type") in ("OPEN_SETTINGS_URI", "LAUNCH_TOOL"):
                    opened, msg = open_safe_windows_entrypoint(target)
                    history.append({"step": step_label, "hypothesis": h.get("id"), "action": "OPEN_URI", "target": target, "ok": opened, "result": msg})
                    if log_callback:
                        log_callback(f"[{h.get('id')}] {msg}")
                    if opened:
                        time.sleep(1.5)

        def _pivot_to_next_hypothesis(reason_text: str, step_label: int) -> bool:
            nonlocal active_idx, consecutive_failures
            hypotheses_state[active_idx]["status"] = "EXHAUSTED"
            hypotheses_state[active_idx]["exhausted_reason"] = reason_text
            if log_callback:
                log_callback(
                    f"[Pivot] {hypotheses_state[active_idx].get('id')} ({hypotheses_state[active_idx].get('title')}) "
                    f"finished/exhausted ({reason_text}). Moving to next solution..."
                )
            active_idx += 1
            consecutive_failures = 0
            if active_idx >= len(hypotheses_state):
                return False
            hypotheses_state[active_idx]["status"] = "ACTIVE"
            nh = hypotheses_state[active_idx]
            if log_callback:
                log_callback(f"[Pivot] Now trying {nh.get('id')}: {nh.get('title')} [{nh.get('execution_type', 'GUI')}]")
            _prepare_hypothesis(nh, step_label)
            return True

        _prepare_hypothesis(hypotheses_state[active_idx], 0)

        last_summary = ""
        for step_idx in range(1, max(1, int(max_steps)) + 1):
            if stop_event is not None and stop_event.is_set():
                return False, "Decision loop stopped by user.", {
                    "gemini_plan": plan,
                    "hypotheses_state": hypotheses_state,
                    "history": history,
                }

            active_h = hypotheses_state[active_idx]

            # Automatic stuck-detection pivot
            if consecutive_failures >= 2 or active_h["attempts"] >= 3:
                if not _pivot_to_next_hypothesis("Reached attempt limit / repeated failures", step_idx):
                    return False, "All planned solution paths were tried.", {
                        "gemini_plan": plan,
                        "hypotheses_state": hypotheses_state,
                        "history": history,
                    }
                active_h = hypotheses_state[active_idx]

            # Fast deterministic path: if active hypothesis has a validated SAFE_FIX_COMMAND and hasn't run yet, run it directly!
            planned_fix = str(active_h.get("fix_command") or "").strip()
            if (
                str(active_h.get("execution_type", "")).upper() == "SAFE_FIX_COMMAND"
                and planned_fix
                and active_h["attempts"] == 0
                and is_safe_remediation_command(planned_fix)
            ):
                active_h["attempts"] += 1
                if log_callback:
                    log_callback(f"[{active_h.get('id')} | Step {step_idx}] Executing deterministic safe fix: `{planned_fix}`")
                fix_res = run_safe_remediation_command(planned_fix)
                history.append({
                    "step": step_idx,
                    "hypothesis": active_h.get("id"),
                    "action": "RUN_SAFE_FIX",
                    "command": planned_fix,
                    "ok": fix_res["ok"],
                    "result": (fix_res.get("output") or fix_res.get("error"))[:240],
                })
                if log_callback:
                    log_callback(f"[{active_h.get('id')} | Step {step_idx}] Fix result (ok={fix_res['ok']}): {(fix_res.get('output') or fix_res.get('error'))[:200]}")

                # Immediately re-investigate with verify_probe if provided
                v_probe = str(active_h.get("verify_probe") or "").strip()
                if v_probe and is_safe_readonly_probe(v_probe):
                    time.sleep(1.5)
                    v_res = run_readonly_probe(v_probe)
                    plan.setdefault("live_evidence", []).append(v_res)
                    if log_callback:
                        log_callback(f"[{active_h.get('id')} | Verify] `{v_probe}` -> {(v_res.get('output') or v_res.get('error'))[:200]}")

                last_summary = fix_res.get("output") or fix_res.get("error") or ""
                consecutive_failures = 0 if fix_res["ok"] else (consecutive_failures + 1)
                continue

            try:
                dec = self.decide_next_step_from_screen(
                    user_input=user_input,
                    plan=plan,
                    hypotheses_state=hypotheses_state,
                    active_hypothesis=active_h,
                    history=history,
                )
            except Exception as exc:
                if log_callback:
                    log_callback(f"[Decision #{step_idx}] Gemini Vision error: {exc}")
                return False, f"Gemini Vision error: {exc}", {
                    "gemini_plan": plan,
                    "hypotheses_state": hypotheses_state,
                    "history": history,
                }

            action = str(dec.get("decision") or "").upper()
            obs = str(dec.get("observation") or "")
            reason = str(dec.get("reason") or "")
            if log_callback:
                log_callback(f"[{active_h.get('id')} | Step {step_idx}] Observe: {obs[:160]}")
                log_callback(f"[{active_h.get('id')} | Step {step_idx}] Decision={action} | {reason[:160]}")

            if action == "DONE":
                active_h["status"] = "SOLVED"
                last_summary = f"Resolved via {active_h.get('id')} ({active_h.get('title')}): {reason or obs}"
                history.append({"step": step_idx, "hypothesis": active_h.get("id"), "action": "DONE", "ok": True, "result": last_summary})
                return True, last_summary, {
                    "gemini_plan": plan,
                    "hypotheses_state": hypotheses_state,
                    "history": history,
                    "verified": True,
                }

            if action == "RUN_SAFE_FIX":
                cmd = str(dec.get("fix_command") or "").strip()
                active_h["attempts"] += 1
                fix_res = run_safe_remediation_command(cmd)
                history.append({"step": step_idx, "hypothesis": active_h.get("id"), "action": "RUN_SAFE_FIX", "command": cmd, "ok": fix_res["ok"], "result": (fix_res.get("output") or fix_res.get("error"))[:240]})
                if log_callback:
                    log_callback(f"[{active_h.get('id')} | Step {step_idx}] Safe fix `{cmd}` -> ok={fix_res['ok']}: {(fix_res.get('output') or fix_res.get('error'))[:180]}")
                last_summary = fix_res.get("output") or fix_res.get("error") or ""
                consecutive_failures = 0 if fix_res["ok"] else (consecutive_failures + 1)
                time.sleep(1.5)
                continue

            if action == "NEXT_HYPOTHESIS":
                history.append({"step": step_idx, "hypothesis": active_h.get("id"), "action": "NEXT_HYPOTHESIS", "ok": True, "result": reason})
                if not _pivot_to_next_hypothesis(reason or "Moving to next hypothesis", step_idx):
                    return False, f"Exhausted all {len(hypotheses_state)} hypotheses. Last finding: {reason}", {
                        "gemini_plan": plan,
                        "hypotheses_state": hypotheses_state,
                        "history": history,
                    }
                continue

            if action == "RE_INVESTIGATE":
                probe_cmd = str(dec.get("probe_command") or "").strip()
                probe_res = run_readonly_probe(probe_cmd)
                plan.setdefault("live_evidence", []).append(probe_res)
                history.append({"step": step_idx, "hypothesis": active_h.get("id"), "action": "RE_INVESTIGATE", "command": probe_cmd, "ok": probe_res["ok"], "result": (probe_res.get("output") or probe_res.get("error"))[:240]})
                if log_callback:
                    log_callback(f"[Re-Investigate] `{probe_cmd}` -> {(probe_res.get('output') or probe_res.get('error'))[:180]}")
                continue

            if action == "NEEDS_USER":
                if active_idx + 1 < len(hypotheses_state):
                    if _pivot_to_next_hypothesis(f"Blocked ({reason}); trying alternative solution", step_idx):
                        continue
                last_summary = f"Requires user action: {reason or obs}"
                history.append({"step": step_idx, "hypothesis": active_h.get("id"), "action": "NEEDS_USER", "ok": False, "result": last_summary})
                return False, last_summary, {
                    "gemini_plan": plan,
                    "hypotheses_state": hypotheses_state,
                    "history": history,
                    "needs_user": True,
                }

            if action == "OPEN_URI":
                uri = str(dec.get("target_uri") or "").strip()
                opened, msg = open_safe_windows_entrypoint(uri)
                active_h["attempts"] += 1
                history.append({"step": step_idx, "hypothesis": active_h.get("id"), "action": "OPEN_URI", "target": uri, "ok": opened, "result": msg})
                if log_callback:
                    log_callback(f"[{active_h.get('id')} | Step {step_idx}] {msg}")
                if opened:
                    time.sleep(1.5)
                else:
                    consecutive_failures += 1
                continue

            if action == "FREEFALL_STEP":
                micro_goal = str(dec.get("micro_goal") or active_h.get("ui_goal") or user_input).strip()
                active_h["attempts"] += 1
                if log_callback:
                    log_callback(f"[{active_h.get('id')} | Step {step_idx}] Executing Freefall: {micro_goal}")
                ok, ff_summary, _ = freefall_bridge.execute_supervised(
                    instruction=micro_goal,
                    private_app=private_app,
                    mode="live",
                    timeout_sec=35,
                    fake=fake,
                    log_callback=log_callback,
                )
                history.append({
                    "step": step_idx,
                    "hypothesis": active_h.get("id"),
                    "action": "FREEFALL_STEP",
                    "micro_goal": micro_goal,
                    "ok": ok,
                    "result": ff_summary[:240],
                })
                last_summary = ff_summary
                consecutive_failures = 0 if ok else (consecutive_failures + 1)
                time.sleep(1.0)
                continue

            break

        return (
            False,
            f"Reached max decision steps ({max_steps}). Last status: {last_summary}",
            {"gemini_plan": plan, "hypotheses_state": hypotheses_state, "history": history},
        )
