# -*- coding: utf-8 -*-
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Sanitize cache env vars if pointing to a missing drive (e.g., disconnected D:\ drive)
for _var in ("HF_HOME", "HUGGINGFACE_HUB_CACHE", "TRANSFORMERS_CACHE", "TORCH_HOME", "XDG_CACHE_HOME", "HF_DATASETS_CACHE"):
    _val = os.environ.get(_var)
    if _val:
        try:
            _drive, _ = os.path.splitdrive(_val)
            if _drive and not os.path.exists(_drive + "\\"):
                del os.environ[_var]
        except Exception:
            pass

import json
import logging
import concurrent.futures
import base64
import ctypes
import hashlib
import ipaddress
import re
import socket
import subprocess
import threading
import time
import webbrowser
from ctypes import wintypes
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple
import sys
import platform

from flask import Flask, render_template, request, jsonify, session
from ai_engine import find_matches, precompute
try:
    from db import init_db
except Exception:
    init_db = None
try:
    import psutil  # type: ignore
except Exception:
    psutil = None
try:
    from dotenv import load_dotenv  # type: ignore
except Exception:
    load_dotenv = None

try:
    import anthropic  # type: ignore
except Exception:
    anthropic = None
try:
    from groq import Groq  # type: ignore
except ImportError:
    Groq = None

FROZEN = bool(getattr(sys, "frozen", False))
BASE_PATH = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) if FROZEN else Path(__file__).resolve().parent
RUNTIME_PATH = Path(sys.executable).resolve().parent if FROZEN else BASE_PATH

if load_dotenv:
    dotenv_path = RUNTIME_PATH / ".env"
    if dotenv_path.exists():
        load_dotenv(dotenv_path=dotenv_path)
    else:
        load_dotenv()

ISSUES_PATH = BASE_PATH / "issues.json"
EXEC_LOG_PATH = RUNTIME_PATH / "execution_log.json"

app = Flask(__name__, template_folder=str(BASE_PATH / "templates"), static_folder=str(BASE_PATH / "static"))
_secret = os.environ.get("AI_TS_SESSION_SECRET", "")
if not _secret:
    import secrets as _secrets_mod
    _secret = _secrets_mod.token_hex(32)
    logging.warning("AI_TS_SESSION_SECRET not set; using ephemeral session secret. Set this in production.")
app.secret_key = _secret
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024  # 8MB max upload

_GEMINI_MODEL = None
_GEMINI_MODEL_NAME = None
_GEMINI_MODEL_LOCK = threading.Lock()

_CLAUDE_CLIENT = None
_CLAUDE_CLIENT_LOCK = threading.Lock()

_GROQ_CLIENT = None
_GROQ_CLIENT_LOCK = threading.Lock()

from vision_core.security.csrf_guard import csrf_protect, generate_csrf_token
from vision_core.security.command_policy import CommandPolicy, PolicyCategory


def _run_safe_command(cmd: str, user_approved: bool = False) -> dict:
    """Execute an allowlisted command safely without arbitrary shell execution."""
    if not cmd or not cmd.strip():
        raise ValueError("Empty command")

    policy = CommandPolicy()
    decision = policy.evaluate(cmd)

    if not decision.approved:
        return {
            "success": False,
            "output": "",
            "error": f"[POLICY BLOCKED] {decision.rejection_reason}",
            "return_code": -1,
            "simulation_mode": False,
            "policy_blocked": True,
        }

    if decision.requires_approval and not user_approved:
        return {
            "success": False,
            "output": "",
            "error": f"Explicit user approval required for operation: {decision.description}",
            "return_code": -1,
            "simulation_mode": False,
            "requires_approval": True,
            "action_id": decision.action_id,
            "description": decision.description,
        }

    try:
        proc = subprocess.run(
            decision.safe_args,
            shell=False,
            capture_output=True,
            text=True,
            timeout=30
        )
        return {
            "success": proc.returncode == 0,
            "output": proc.stdout.strip(),
            "error": proc.stderr.strip(),
            "return_code": proc.returncode,
            "simulation_mode": False,
            "action_id": decision.action_id,
        }
    except subprocess.TimeoutExpired:
        raise

if os.environ.get("AI_TS_DEBUG_GEMINI", "").strip().lower() in {"1", "true", "yes", "on"}:
    app.logger.setLevel(logging.INFO)


def is_admin() -> bool:
    if os.name != "nt":
        return True
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def load_issues() -> List[dict]:
    try:
        mtime = ISSUES_PATH.stat().st_mtime
    except FileNotFoundError:
        return []
    cached = _ISSUES_CACHE.get("data")
    if cached is not None and _ISSUES_CACHE.get("mtime") == mtime:
        return cached  # type: ignore[return-value]
    try:
        with open(ISSUES_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:
        app.logger.error("ISSUES: failed to load issues.json: %s", exc)
        return cached if cached is not None else []
    _ISSUES_CACHE["mtime"] = mtime
    _ISSUES_CACHE["data"] = data
    return data


def _extract_first_int(text: str, max_value: int) -> int | None:
    if not text:
        return None
    for match in re.finditer(r"\b(\d{1,3})\b", text):
        try:
            value = int(match.group(1))
        except Exception:
            continue
        if 1 <= value <= max_value:
            return value
    return None


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    return default


def _normalize_text(value: str) -> str:
    return " ".join((value or "").lower().split())


def _hash_texts(texts: List[str]) -> str:
    payload = "\n".join(texts)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def _get_gemini_api_key() -> str | None:
    return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or os.environ.get("LLM_API_KEY")


def _gemini_configured() -> bool:
    import os
    return bool(os.environ.get('GEMINI_API_KEY') or os.environ.get('GOOGLE_API_KEY') or os.environ.get('LLM_API_KEY'))



def _gemini_debug_enabled() -> bool:
    return _env_flag("AI_TS_DEBUG_GEMINI", default=False)


def _log_gemini_debug(message: str, payload: object | None = None) -> None:
    if not _gemini_debug_enabled():
        return
    if payload is None:
        app.logger.info("Gemini debug: %s", message)
        return
    if isinstance(payload, str):
        app.logger.info("Gemini debug: %s\n%s", message, payload)
        return
    try:
        text = json.dumps(payload, indent=2, ensure_ascii=True)
    except Exception:
        text = str(payload)
    app.logger.info("Gemini debug: %s\n%s", message, text)


def _is_windows() -> bool:
    return os.name == "nt"


def _is_frozen() -> bool:
    return FROZEN


def _console_hotkey_enabled() -> bool:
    return _env_flag("AI_TS_ENABLE_CONSOLE_HOTKEY", default=True)


def _should_hide_console() -> bool:
    return _env_flag("AI_TS_HIDE_CONSOLE", default=_is_frozen())


def _get_console_window() -> int:
    if not _is_windows():
        return 0
    return int(ctypes.windll.kernel32.GetConsoleWindow())


def _hide_console() -> None:
    if not _is_windows():
        return
    hwnd = _get_console_window()
    if hwnd:
        ctypes.windll.user32.ShowWindow(hwnd, 0)


def _show_console() -> None:
    if not _is_windows():
        return
    hwnd = _get_console_window()
    if hwnd:
        ctypes.windll.user32.ShowWindow(hwnd, 5)
        ctypes.windll.user32.SetForegroundWindow(hwnd)


def _toggle_console() -> None:
    if not _is_windows():
        return
    hwnd = _get_console_window()
    if not hwnd:
        return
    visible = ctypes.windll.user32.IsWindowVisible(hwnd)
    if visible:
        _hide_console()
    else:
        _show_console()


def _console_hotkey_loop() -> None:
    if not _is_windows():
        return
    user32 = ctypes.windll.user32
    hotkey_id = 1
    mod_control = 0x0002
    mod_shift = 0x0004
    vk_c = 0x43
    if not user32.RegisterHotKey(None, hotkey_id, mod_control | mod_shift, vk_c):
        app.logger.warning("CONSOLE: failed to register hotkey (Ctrl+Shift+C)")
        return
    try:
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == 0x0312:  # WM_HOTKEY
                _toggle_console()
    finally:
        user32.UnregisterHotKey(None, hotkey_id)


def _setup_console_hotkey() -> None:
    if not _is_windows() or not _console_hotkey_enabled():
        return
    if _should_hide_console():
        _hide_console()
    thread = threading.Thread(target=_console_hotkey_loop, daemon=True)
    thread.start()


def _should_open_browser() -> bool:
    return _env_flag("AI_TS_OPEN_BROWSER", default=True)


def _browser_url() -> str:
    return os.environ.get("AI_TS_URL", "http://127.0.0.1:5050")


def _debug_mode() -> bool:
    return _env_flag("AI_TS_DEBUG", default=True)


def _should_open_browser_now(debug_mode: bool) -> bool:
    if debug_mode and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        return False
    return True


def _open_browser_delayed() -> None:
    if not _should_open_browser():
        return
    url = _browser_url()

    def _open() -> None:
        time.sleep(1)
        webbrowser.open(url)

    threading.Thread(target=_open, daemon=True).start()

def _gemini_timeout_seconds() -> float:
    raw = os.environ.get("GEMINI_TIMEOUT_SECONDS", "20").strip()
    try:
        value = float(raw)
    except Exception:
        value = 20.0
    if value <= 0:
        value = 20.0
    return value


def _format_solution_lines(solutions: List[dict], default_source: str | None = None) -> List[str]:
    lines = []
    for idx, sol in enumerate(solutions, 1):
        cmd = (sol.get("command") or "").strip()
        desc = (sol.get("description") or "").strip()
        source = sol.get("source") or default_source
        prefix = f"[{source}] " if source else ""
        if cmd and desc:
            lines.append(f"{idx}. {prefix}{cmd} | {desc}")
        elif cmd:
            lines.append(f"{idx}. {prefix}{cmd}")
        elif desc:
            lines.append(f"{idx}. {prefix}{desc}")
    return lines


def _is_loopback_ip(value: str) -> bool:
    if not value:
        return False
    try:
        addr = value.split("%", 1)[0]
        return ipaddress.ip_address(addr).is_loopback
    except ValueError:
        return False


class _TTLCache:
    """In-process TTL cache safe for concurrent Flask request threads.

    All mutations are serialised through ``_lock`` so callers do not need
    to coordinate externally.
    """

    def __init__(self, max_entries: int, ttl_seconds: float) -> None:
        self._max_entries = max_entries
        self._ttl_seconds = ttl_seconds
        self._data: dict[tuple, tuple[float, object]] = {}
        self._lock = threading.Lock()

    def get(self, key: tuple) -> object | None:
        now = time.monotonic()
        with self._lock:
            entry = self._data.get(key)
            if not entry:
                return None
            expires_at, value = entry
            if expires_at <= now:
                del self._data[key]
                return None
            return value

    def set(self, key: tuple, value: object) -> None:
        now = time.monotonic()
        with self._lock:
            self._data[key] = (now + self._ttl_seconds, value)
            if len(self._data) > self._max_entries:
                self._prune(now)

    def _prune(self, now: float) -> None:
        # Must be called with self._lock already held.
        expired_keys = [key for key, (expiry, _) in self._data.items() if expiry <= now]
        for key in expired_keys:
            del self._data[key]
        if len(self._data) <= self._max_entries:
            return
        overflow = len(self._data) - self._max_entries
        for key in list(self._data.keys())[:overflow]:
            del self._data[key]


_ISSUES_CACHE: dict[str, object] = {"mtime": None, "data": None}
_GEMINI_SUGGEST_CACHE = _TTLCache(max_entries=256, ttl_seconds=300)


def _gemini_model_name() -> str:
    return os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")


def _suggest_cache_key(user_error: str, problem: str, existing: List[dict]) -> tuple:
    commands = [sol.get("command", "").strip() for sol in existing if sol.get("command")]
    return (
        _gemini_model_name(),
        _normalize_text(user_error),
        _normalize_text(problem),
        _hash_texts(commands),
    )


def _get_ai_mode() -> str:
    modes = ["semantic"]
    if _gemini_configured():
        modes.append("gemini")
    if _get_claude_client() is not None:
        modes.append("claude")
    if _get_groq_client() is not None:
        modes.append("groq")
    return "+".join(modes)








def _safe_run(cmd: list[str]) -> str | None:
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True, timeout=5)
        return out.strip()
    except Exception:
        return None


def collect_system_info() -> dict:
    info: dict = {
        "cpu": None,
        "ram": None,
        "disk": None,
        "battery": None,
        "network": None,
        "net_io": None,
        "wifi": None,
        "processes": [],
    }

    # CPU
    if psutil:
        try:
            cpu_pct = psutil.cpu_percent(interval=0.1)
            per_cpu = psutil.cpu_percent(interval=None, percpu=True)
            freq = psutil.cpu_freq()
            info["cpu"] = {
                "percent": round(float(cpu_pct), 1),
                "per_cpu": [round(float(x), 1) for x in (per_cpu or [])],
                "cores_logical": psutil.cpu_count(logical=True) or 1,
                "cores_physical": psutil.cpu_count(logical=False) or 1,
                "freq_ghz": round(freq.current / 1000.0, 2) if freq and freq.current else None,
            }
        except Exception:
            pass

    # RAM
    if psutil:
        vm = psutil.virtual_memory()
        info["ram"] = {"percent": vm.percent, "used_gb": round(vm.used / (1024**3), 1), "total_gb": round(vm.total / (1024**3), 1), "available_gb": round(vm.available / (1024**3), 1)}
    # Disk
    if psutil:
        root_path = Path.home().anchor or "/"
        du = psutil.disk_usage(root_path)
        info["disk"] = {"percent": du.percent, "used_gb": round(du.used / (1024**3), 1), "total_gb": round(du.total / (1024**3), 1), "free_gb": round(du.free / (1024**3), 1)}
    # Network IO counters
    if psutil and hasattr(psutil, "net_io_counters"):
        try:
            nio = psutil.net_io_counters()
            if nio:
                info["net_io"] = {
                    "sent_mb": round(nio.bytes_sent / (1024**2), 1),
                    "recv_mb": round(nio.bytes_recv / (1024**2), 1),
                    "packets_sent": nio.packets_sent,
                    "packets_recv": nio.packets_recv,
                }
        except Exception:
            pass
    # Battery
    if psutil and hasattr(psutil, "sensors_battery"):
        batt = psutil.sensors_battery()
        if batt:
            info["battery"] = {"percent": batt.percent, "plugged": bool(batt.power_plugged)}
    # Network/WiFi
    if psutil:
        stats = psutil.net_if_stats()
        addrs = psutil.net_if_addrs()
        active = []
        for name, st in stats.items():
            if not st.isup:
                continue
            if "loopback" in name.lower():
                continue
            ips = []
            for addr in addrs.get(name, []):
                if getattr(addr, "family", None) not in {socket.AF_INET, socket.AF_INET6}:
                    continue
                if not addr.address or _is_loopback_ip(addr.address):
                    continue
                ips.append(addr.address)
            if ips:
                active.append({"interface": name, "speed": st.speed, "ips": ips})
        info["network"] = active
    # Wi-Fi SSID (Windows)
    if os.name == "nt":
        wifi_out = _safe_run(["netsh", "wlan", "show", "interfaces"])
        if wifi_out:
            ssid = None
            for line in wifi_out.splitlines():
                if "SSID" in line and "BSSID" not in line:
                    parts = line.split(":", 1)
                    if len(parts) == 2:
                        ssid = parts[1].strip()
                        break
            if ssid:
                info["wifi"] = {"ssid": ssid}
    # Top processes
    if psutil:
        procs = []
        for p in psutil.process_iter(attrs=["pid", "name", "memory_percent", "cpu_percent"]):
            try:
                if p.info.get("pid") == 0:
                    continue
                if (p.info.get("name") or "").lower() == "system idle process":
                    continue
                p.info["cpu_percent"] = round(float(p.info.get("cpu_percent") or 0.0), 1)
                procs.append(p.info)
            except Exception:
                continue
        procs = sorted(
            procs,
            key=lambda x: (x.get("memory_percent", 0) or 0, x.get("cpu_percent", 0) or 0),
            reverse=True,
        )[:5]
        info["processes"] = procs

    return info


def _normalize_command(command: str) -> str:
    return " ".join(command.lower().split())


def _merge_solutions(primary: List[dict], extra: List[dict]) -> List[dict]:
    merged: List[dict] = []
    seen = set()
    for sol in primary + extra:
        cmd = (sol.get("command") or "").strip()
        desc = (sol.get("description") or "").strip()
        if not cmd and not desc:
            continue
        key = _normalize_command(cmd) if cmd else f"desc:{desc.lower()}"
        if key in seen:
            continue
        seen.add(key)
        entry = {"command": cmd, "description": desc}
        source = sol.get("source")
        if source:
            entry["source"] = source
        merged.append(entry)
    return merged


def _claude_model_name() -> str:
    return os.environ.get("ANTHROPIC_MODEL", "claude-opus-4-6")


def _groq_model_name() -> str:
    return os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")


def _get_groq_client():
    global _GROQ_CLIENT
    if Groq is None:
        return None
    api_key = (os.environ.get("GROQ_API_KEY") or "").strip()
    if not api_key:
        return None
    if _GROQ_CLIENT is not None:
        return _GROQ_CLIENT
    with _GROQ_CLIENT_LOCK:
        if _GROQ_CLIENT is None:
            try:
                _GROQ_CLIENT = Groq(api_key=api_key)
            except Exception:
                return None
    return _GROQ_CLIENT


def _get_claude_client():
    """Return a cached Anthropic client, constructing it at most once per process.

    Creating ``anthropic.Anthropic()`` on every request is wasteful — it sets up
    HTTP connection pools and reads environment state each time.  Using a module-
    level cached instance with double-checked locking is both correct under the
    GIL and avoids redundant object construction on every call.
    """
    global _CLAUDE_CLIENT
    if anthropic is None:
        return None
    api_key = (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
    if not api_key:
        return None
    # Fast path: return already-constructed client without lock overhead.
    if _CLAUDE_CLIENT is not None:
        return _CLAUDE_CLIENT
    with _CLAUDE_CLIENT_LOCK:
        # Second check inside the lock handles concurrent first callers.
        if _CLAUDE_CLIENT is None:
            try:
                _CLAUDE_CLIENT = anthropic.Anthropic(api_key=api_key)
            except Exception:
                return None
    return _CLAUDE_CLIENT


def _extract_claude_text(message: object) -> str:
    content = getattr(message, "content", None) or []
    if isinstance(content, str):
        return content
    parts: List[str] = []
    for block in content:
        text = getattr(block, "text", None)
        if text:
            parts.append(text)
    return "\n".join(parts).strip()


def _clean_json_block(text: str) -> str:
    value = (text or "").strip()
    if not value.startswith("```"):
        return value
    lines = value.splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    if lines and lines[0].strip().lower() == "json":
        lines = lines[1:]
    return "\n".join(lines).strip()




def load_exec_log() -> List[dict]:
    try:
        from db import get_recent_command_logs  # type: ignore

        return get_recent_command_logs(limit=5000)
    except Exception:
        if not EXEC_LOG_PATH.exists():
            return []
        try:
            return json.loads(EXEC_LOG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return []


def save_exec_log(entries: List[dict]) -> None:
    try:
        from db import init_db as _db_init  # type: ignore

        _db_init()
        return
    except Exception:
        EXEC_LOG_PATH.write_text(json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8")


def log_execution(user_problem: str, matched_problem: str, description: str, command: str, result: dict) -> None:
    try:
        from db import log_command_execution  # type: ignore

        log_command_execution(
            user_problem=user_problem,
            matched_problem=matched_problem,
            description=description,
            command=command,
            result=result,
            session_id=request.remote_addr or "",
        )
        return
    except Exception:
        entries = load_exec_log()
        entries.append(
            {
                "timestamp": datetime.now().isoformat(),
                "user_problem": user_problem,
                "matched_problem": matched_problem,
                "solution_description": description,
                "command_executed": command,
                "execution_success": result.get("success", False),
                "return_code": result.get("return_code", -1),
                "output": result.get("output", ""),
                "error": result.get("error", ""),
                "simulation_mode": result.get("simulation_mode", False),
                "session_id": request.remote_addr,
            }
        )
        save_exec_log(entries)


def confidence_label(score: float) -> str:
    if score >= 0.9:
        return "> 90%"
    if score >= 0.8:
        return "> 80%"
    if score >= 0.7:
        return "> 70%"
    if score >= 0.6:
        return "> 60%"
    if score >= 0.5:
        return "> 50%"
    return "Low Confidence"


def _solution_success_rate_percent(command: str) -> Optional[int]:
    try:
        from db import get_solution_success_rate, has_solution_history  # type: ignore

        if not has_solution_history(command):
            return None
        return int(get_solution_success_rate(command) * 100)
    except Exception:
        return None


def _build_solution_payload(solutions_raw: List[dict]) -> List[dict]:
    payload: List[dict] = []
    for index, sol in enumerate(solutions_raw):
        cmd = (sol.get("command") or "").strip()
        rate = _solution_success_rate_percent(cmd)
        payload.append(
            {
                "id": index,
                "command": cmd,
                "description": (sol.get("description") or "").strip(),
                "source": (sol.get("source") or "database").strip(),
                "claude_note": (sol.get("claude_note") or "").strip(),
                "confidence": (sol.get("confidence") or "").strip().lower(),
                "plain_english": (sol.get("plain_english") or "").strip(),
                "step_by_step": (sol.get("step_by_step") or "").strip(),
                "success_rate": rate,
                "has_history": rate is not None,
            }
        )
    return payload


def _analyze_issue_text(user_error: str, safety_toggle: bool) -> dict:
    issues = load_issues()
    if not issues: return {"error": "No issues database loaded", "status": 500}
    matches, found = find_matches(user_error, issues, top_k=5, threshold=0.35)
    
    from providers.factory import ProviderFactory
    provider = ProviderFactory.create()
    
    if not found:
        app.logger.warning("ANALYZE: no semantic match, trying Gemini provider fallback")
        matched_problem = "Gemini AI Diagnosis (no static KB match)"
        prompt = (
            f"User Windows error/problem: '{user_error}'. "
            f"System Context: {collect_system_info()}. "
            "Return ONLY a JSON array of 1-4 objects with keys 'command' and 'description' using safe Windows commands (no && or ;)."
        )
        try:
            from vision_core.problem.gemini_decision_engine import extract_json_payload
            parsed = extract_json_payload(provider.plan(prompt))
            solutions_raw = parsed if isinstance(parsed, list) else []
            for s in solutions_raw:
                if isinstance(s, dict):
                    s.setdefault("source", "gemini")
        except Exception as exc:
            app.logger.warning("ANALYZE: Gemini fallback JSON parse failed: %s", exc)
            solutions_raw = []
    else:
        best, score = matches[0]
        matched_problem = (best.get("problem") or "").strip()
        solutions_raw = list(best.get("solutions", []))
        if safety_toggle and solutions_raw:
            prompt = f"Verify these fixes for '{matched_problem}': {solutions_raw}. Return ONLY a valid JSON array."
            try:
                from vision_core.problem.gemini_decision_engine import extract_json_payload
                verified = extract_json_payload(provider.verify(prompt))
                if isinstance(verified, list) and verified:
                    solutions_raw = verified
            except Exception as exc:
                app.logger.warning("ANALYZE: safety verification parse failed: %s", exc)

    if not solutions_raw: return {"error": "No matching solution found", "status": 404}
    return {
        "status": 200, "problem": matched_problem, "score": score if found else 0.0,
        "match_source": "semantic" if found else "none",
        "claude_used": not found, "fallback_used": not found,
        "solutions_raw": solutions_raw, "solutions": _build_solution_payload(solutions_raw),
    }



@app.route("/")
def home():
    token = generate_csrf_token()
    return render_template("enhanced_index.html", csrf_token=token)


@app.route("/csrf-token", methods=["GET"])
def get_csrf_token():
    return jsonify({"csrf_token": generate_csrf_token()})


def _handle_unified_request(user_input: str, safety_toggle: bool = False, execute_immediately: bool = False) -> Tuple[dict, int]:
    """Shared request-routing entry point (Sprint 2 Priority 1 & 6)."""
    from vision_agent import vision_agent
    routed = vision_agent.router.route(user_input, execute_immediately=execute_immediately)
    vision_agent.last_transparency = routed.get("transparency", {})
    route_cat = routed.get("route_category", "CLARIFICATION_REQUIRED")

    # 1. CLARIFICATION_REQUIRED -> Ask user, do not execute anything, do not route to SLOW_PC
    if routed.get("clarification_required") or route_cat == "CLARIFICATION_REQUIRED":
        return {
            "success": False,
            "clarification_required": True,
            "route_category": "CLARIFICATION_REQUIRED",
            "classification": routed.get("classification", {}),
            "message": routed.get("message") or routed.get("error", "Clarification required."),
            "error": routed.get("error") or routed.get("message", "Clarification required."),
            "user_error": user_input,
            "solutions": [],
            "solution_count": 0,
            "match_source": "clarification_gate",
            "transparency": routed.get("transparency", {}),
        }, 200

    # 2. INFORMATION_REQUEST -> Answer without executing computer actions
    if routed.get("is_information") or route_cat == "INFORMATION_REQUEST":
        return {
            "success": True,
            "is_information": True,
            "route_category": "INFORMATION_REQUEST",
            "classification": routed.get("classification", {}),
            "problem": routed.get("problem", f"Information Request: {user_input}"),
            "answer": routed.get("answer", ""),
            "message": routed.get("message", ""),
            "confidence_display": "> 90%",
            "user_error": user_input,
            "solutions": [],
            "solution_count": 0,
            "match_source": "information_responder",
            "claude_used": False,
            "fallback_used": False,
            "transparency": routed.get("transparency", {}),
        }, 200

    # 3. Task / Navigation / Mixed Pipelines -> Return DAG & Sandbox Analysis for execution
    if route_cat in ("DIRECT_COMPUTER_TASK", "WINDOWS_NAVIGATION", "BROWSER_NAVIGATION", "MIXED_REQUEST"):
        analysis = routed.get("analysis") or {}
        dag_nodes = (analysis.get("dag_dict") or {}).get("nodes", {})
        task_solutions = []
        for idx, (nid, ndata) in enumerate(dag_nodes.items()):
            task_solutions.append({
                "id": idx,
                "command": f"{ndata.get('capability', 'Task')}({ndata.get('target', '')})",
                "description": f"[{nid}] {ndata.get('capability', '')}: {ndata.get('action_type', '')} -> {ndata.get('target', '')}",
                "source": route_cat.lower(),
                "confidence": "high",
                "success_rate": 95,
            })
        incident_id = 0
        try:
            from db import save_incident_report
            incident_id = save_incident_report(
                user_request=user_input,
                classified_intent=route_cat,
                agent_stage="VERIFY" if execute_immediately else "DECIDE",
                evidence_json=json.dumps(analysis.get("dag_dict", {}), default=str),
                root_cause=f"[{route_cat}] {routed.get('transparency', {}).get('resolved_target', user_input)}",
                confidence=0.95,
                remediation_plan_json=json.dumps(task_solutions, default=str),
                approval_status="APPROVED" if execute_immediately else "AWAITING_APPROVAL",
                execution_status="COMPLETED" if execute_immediately and routed.get("success", True) else "PLANNED",
                verification_result="PASS" if execute_immediately and routed.get("success", True) else "PENDING",
            )
        except Exception:
            pass
        return {
            "success": routed.get("success", True),
            "is_task": True,
            "route_category": route_cat,
            "classification": routed.get("classification", {}),
            "problem": f"[{route_cat}] {routed.get('transparency', {}).get('resolved_target', user_input)}",
            "confidence_display": "> 90%",
            "user_error": user_input,
            "analysis": analysis,
            "diagnostic_summary": routed.get("diagnostic_summary"),
            "resolved_uri": routed.get("resolved_uri"),
            "resolved_url": routed.get("resolved_url"),
            "solutions": task_solutions,
            "solution_count": len(task_solutions),
            "match_source": route_cat.lower(),
            "claude_used": False,
            "fallback_used": False,
            "transparency": routed.get("transparency", {}),
            "timeline_stages": ["UNDERSTAND", "OBSERVE", "REASON", "DECIDE", "EXECUTE", "VERIFY", "REPORT"],
            "current_stage": "REPORT" if execute_immediately else "DECIDE",
            "incident_id": incident_id,
        }, 200

    # 4. PROBLEM_DIAGNOSIS -> CognitiveOrchestrator + Gemini Problem Understanding & Decision Engine + KB
    cog_solutions = routed.get("solutions", [])
    kb_result = _analyze_issue_text(user_input, safety_toggle)
    kb_solutions_raw = kb_result.get("solutions_raw", []) if kb_result.get("status") == 200 else []

    diag_summary = dict(routed.get("diagnostic_summary") or {})
    gemini_decision_dict = None
    gemini_cmds: List[dict] = []
    try:
        from vision_core.problem.gemini_decision_engine import GeminiProblemDecisionEngine
        dec_engine = GeminiProblemDecisionEngine()
        decision = dec_engine.analyze_and_decide(
            user_input=user_input,
            system_info=collect_system_info(),
            evidence=diag_summary.get("evidence", []),
        )
        gemini_decision_dict = decision.to_dict()
        gemini_cmds = list(decision.recommended_commands or [])
        # Enrich diagnostic summary with Gemini's root cause, explanation, and movement decision
        if decision.root_cause:
            diag_summary["root_cause"] = decision.root_cause
        if decision.explanation:
            diag_summary["explanation"] = decision.explanation
        diag_summary["confidence"] = decision.confidence
        diag_summary["severity"] = decision.severity
        diag_summary["decision_mode"] = decision.decision_mode
        diag_summary["decision_rationale"] = decision.decision_rationale
        diag_summary["movement_goal"] = decision.movement_goal
        diag_summary["movement_steps"] = decision.movement_steps
        diag_summary["gemini_used"] = decision.gemini_used
    except Exception as dec_exc:
        app.logger.warning("PROBLEM_DIAGNOSIS: Gemini decision engine error: %s", dec_exc)

    merged_raw = _merge_solutions(gemini_cmds + cog_solutions, kb_solutions_raw)
    built_solutions = _build_solution_payload(merged_raw) if merged_raw else cog_solutions

    problem_label = (
        (gemini_decision_dict.get("understood_problem") if gemini_decision_dict else None)
        or routed.get("problem")
        or kb_result.get("problem")
        or user_input
    )
    score = float(diag_summary.get("confidence") or (kb_result.get("score", 0.9) if kb_result.get("status") == 200 else 0.9))

    session["matched_issue"] = {
        "problem": problem_label,
        "solutions": merged_raw or cog_solutions,
    }
    session["user_error"] = user_input
    session["confidence"] = score

    incident_id = 0
    try:
        from db import save_incident_report
        incident_id = save_incident_report(
            user_request=user_input,
            classified_intent="PROBLEM_DIAGNOSIS",
            agent_stage="DECIDE",
            evidence_json=json.dumps(diag_summary.get("evidence", []), default=str),
            root_cause=diag_summary.get("root_cause") or problem_label,
            confidence=score,
            remediation_plan_json=json.dumps(built_solutions, default=str),
            approval_status="AWAITING_APPROVAL",
            execution_status="DIAGNOSED",
            verification_result="PENDING_EXECUTION",
        )
    except Exception:
        pass

    return {
        "success": True,
        "is_problem": True,
        "route_category": "PROBLEM_DIAGNOSIS",
        "classification": routed.get("classification", {}),
        "diagnostic_summary": diag_summary,
        "gemini_decision": gemini_decision_dict,
        "analysis": routed.get("analysis"),
        "problem": problem_label,
        "confidence_display": confidence_label(score),
        "user_error": user_input,
        "solutions": built_solutions,
        "solution_count": len(built_solutions),
        "match_source": "gemini+cognitive+semantic" if (gemini_decision_dict and gemini_decision_dict.get("gemini_used")) else ("cognitive+semantic" if kb_solutions_raw else "cognitive_diagnostics"),
        "claude_used": bool(kb_result.get("claude_used", False)),
        "fallback_used": bool(kb_result.get("fallback_used", False)),
        "transparency": routed.get("transparency", {}),
        "timeline_stages": ["UNDERSTAND", "OBSERVE", "REASON", "DECIDE", "EXECUTE", "VERIFY", "REPORT"],
        "current_stage": "DECIDE",
        "incident_id": incident_id,
    }, 200


@app.route("/analyze", methods=["POST"])
def analyze():
    data = request.get_json(force=True)
    user_error = (data.get("error") or data.get("request") or data.get("goal") or "").strip()
    if not user_error:
        return jsonify({"error": "No error message provided"}), 400
    safety_toggle = bool(data.get("safety_toggle", False))
    execute_immediately = bool(data.get("execute_immediately", False))
    payload, status = _handle_unified_request(user_error, safety_toggle=safety_toggle, execute_immediately=execute_immediately)
    return jsonify(payload), status


@app.route("/api/diagnose", methods=["POST"])
def api_diagnose():
    data = request.get_json(force=True)
    user_input = (data.get("error") or data.get("request") or data.get("goal") or "").strip()
    if not user_input:
        return jsonify({"error": "No request provided"}), 400
    safety_toggle = bool(data.get("safety_toggle", False))
    execute_immediately = bool(data.get("execute_immediately", False))
    payload, status = _handle_unified_request(user_input, safety_toggle=safety_toggle, execute_immediately=execute_immediately)
    return jsonify(payload), status


@app.route("/analyze-image", methods=["POST"])
def analyze_image():
    if "image" not in request.files: return jsonify({"error": "No image provided"}), 400
    image_file = request.files["image"]
    image_bytes = image_file.read()
    if not image_bytes: return jsonify({"error": "Empty image"}), 400
    mime_type = (image_file.content_type or "").strip().lower()
    extract_prompt = "Read the screenshot and extract only the main Windows error message/code. Return a single plain text sentence. If no usable error text is visible, return exactly: no error detected"
    try:
        from providers.factory import ProviderFactory
        provider = ProviderFactory.create()
        extracted = provider.vision(image_bytes, extract_prompt, mime_type).strip()
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    if not extracted or extracted.lower().startswith("no error"): return jsonify({"error": "No error detected in image"}), 400
    return jsonify({"success": True, "error_text": extracted})



@app.route("/feedback", methods=["POST"])
@csrf_protect
def feedback():
    data = request.get_json(force=True)
    result = (data.get("result") or "unknown").strip()
    solution_command = (data.get("solution_command") or "").strip()
    solution_description = (data.get("solution_description") or "").strip()
    if not solution_command:
        return jsonify({"error": "solution_command required"}), 400

    matched = session.get("matched_issue") or {}
    user_error = session.get("user_error", "")
    matched_problem = matched.get("problem", "")

    try:
        from db import log_fix_outcome, get_solution_success_rate  # type: ignore

        log_fix_outcome(
            user_problem=user_error,
            matched_problem=matched_problem,
            solution_command=solution_command,
            solution_description=solution_description,
            result=result,
        )
        new_rate = int(get_solution_success_rate(solution_command) * 100)
        
        # Self-learning: If the fix was successful, append it to issues.json
        if result == "success" and user_error:
            try:
                issues_data = load_issues()
                problem_to_save = matched_problem if matched_problem else user_error.lower()
                
                issue_found = False
                for issue in issues_data:
                    if issue.get("problem", "").lower() == problem_to_save.lower():
                        issue_found = True
                        sol_exists = any(s.get("command", "").lower() == solution_command.lower() for s in issue.get("solutions", []))
                        if not sol_exists:
                            issue.setdefault("solutions", []).append({
                                "command": solution_command,
                                "description": solution_description
                            })
                            break
                            
                if not issue_found:
                    issues_data.append({
                        "problem": problem_to_save.lower(),
                        "solutions": [{
                            "command": solution_command,
                            "description": solution_description
                        }]
                    })
                    
                with open(ISSUES_PATH, "w", encoding="utf-8") as f:
                    json.dump(issues_data, f, indent=2)
                    
                # Update AI engine cache
                from ai_engine import precompute
                precompute(issues_data)
                app.logger.info(f"Self-learning: Added/Updated '{problem_to_save}' in issues.json")
            except Exception as e:
                app.logger.error(f"Self-learning failed to update issues.json: {e}")

        return jsonify(
            {
                "success": True,
                "new_success_rate": new_rate,
                "message": f"Thanks! Success rate updated to {new_rate}%",
            }
        )
    except Exception as exc:
        return jsonify({"error": f"feedback unavailable: {exc}"}), 500


@app.route("/api/incidents", methods=["GET"])
def api_incidents():
    try:
        from db import get_recent_incidents
        return jsonify({"success": True, "incidents": get_recent_incidents(limit=20)})
    except Exception as exc:
        return jsonify({"success": False, "incidents": [], "error": str(exc)}), 500


@app.route("/execute", methods=["POST"])
@csrf_protect
def execute():
    data = request.get_json(force=True)
    sid = int(data.get("solution_id", 0))
    confirmed = bool(data.get("confirmed", False))
    matched = session.get("matched_issue") or {}
    user_error = session.get("user_error", "")
    solutions = matched.get("solutions", [])
    if not solutions or sid >= len(solutions):
        return jsonify({"error": "No pending solutions or invalid ID"}), 400

    sol = solutions[sid]
    cmd = sol.get("command", "")
    desc = sol.get("description", "")

    from vision_core.security.command_policy import CommandPolicy
    policy_check = CommandPolicy().evaluate(cmd)
    if policy_check.requires_approval and not confirmed:
        return jsonify({
            "success": False,
            "requires_approval": True,
            "error": f"Explicit user approval required for: {policy_check.description or cmd}",
            "command": cmd,
            "description": desc,
        }), 403

    if policy_check.requires_approval and not is_admin():
        return jsonify({"error": "This action requires Administrator privileges. Please run app.py as Administrator."}), 403

    app.logger.info("APPLY: command: %s", cmd)
    try:
        _result = _run_safe_command(cmd, user_approved=confirmed)
        result = {**_result, "command": cmd, "solution_id": sid, "description": desc}
    except ValueError as e:
        result = {
            "success": False, "output": "", "error": str(e), "return_code": -1,
            "command": cmd, "simulation_mode": False, "solution_id": sid, "description": desc,
        }
    except subprocess.TimeoutExpired:
        result = {
            "success": False, "output": "", "error": "Command timed out (30s)", "return_code": -1,
            "command": cmd, "simulation_mode": False, "solution_id": sid, "description": desc,
        }
    except Exception as e:
        result = {
            "success": False, "output": "", "error": str(e), "return_code": -1,
            "command": cmd, "simulation_mode": False, "solution_id": sid, "description": desc,
        }

    # Independent OS postcondition verification via VerificationEngine
    verification_payload = {"outcome": "UNKNOWN", "message": "Not verified"}
    if result.get("success"):
        try:
            from vision_core.memory.state_memory import StateMemory
            from vision_core.verification.verification_engine import VerificationEngine
            from vision_core.planning.task_graph import TaskNode
            from vision_core.models.types import SemanticAction
            mem = StateMemory()
            ver = VerificationEngine(mem)
            v_spec = {"type": "DNS_STATE", "test_hostname": "example.com"}
            node = TaskNode(
                id="exec_verify",
                capability="ExecuteSystemCommand",
                action=SemanticAction("EXECUTE", cmd),
                verification=v_spec,
            )
            vres = ver.verify(node)
            verification_payload = {
                "outcome": vres.outcome.value,
                "message": vres.message,
                "provider": vres.provider,
            }
        except Exception as vexc:
            verification_payload = {"outcome": "UNKNOWN", "message": str(vexc)}
    else:
        verification_payload = {"outcome": "FAIL", "message": result.get("error") or "Execution failed"}

    result["verification"] = verification_payload

    try:
        from db import save_incident_report
        save_incident_report(
            user_request=user_error,
            classified_intent="PROBLEM_DIAGNOSIS",
            agent_stage="REPORT",
            evidence_json=json.dumps([{"command": cmd, "return_code": result.get("return_code")}], default=str),
            root_cause=matched.get("problem", ""),
            confidence=float(session.get("confidence", 0.9)),
            remediation_plan_json=json.dumps([sol], default=str),
            approval_status="APPROVED" if confirmed else "AUTO_APPROVED_LOW_RISK",
            execution_status="SUCCESS" if result.get("success") else "FAILED",
            verification_result=f"{verification_payload.get('outcome')}: {verification_payload.get('message')}",
        )
    except Exception:
        pass

    if result.get("success"):
        output = result.get("output") or ""
        if output:
            app.logger.info("APPLY: output: %s", output)
        else:
            app.logger.info("APPLY: output: Successfully executed (no output)")
    else:
        app.logger.error("APPLY: error: %s", result.get("error") or "Unknown error")

    log_execution(user_error, matched.get("problem", ""), desc, cmd, result)
    return jsonify(result)


@app.route("/execute-all", methods=["POST"])
@csrf_protect
def execute_all():
    data = request.get_json(silent=True) or {}
    confirmed = bool(data.get("confirmed", False))
    matched = session.get("matched_issue") or {}
    user_error = session.get("user_error", "")
    solutions = matched.get("solutions", [])
    if not solutions:
        return jsonify({"error": "No pending solutions"}), 400

    if not is_admin():
        return jsonify({"error": "This action requires Administrator privileges. Please run app.py as Administrator."}), 403

    results = []
    overall = True
    for i, sol in enumerate(solutions):
        cmd = sol.get("command", "")
        desc = sol.get("description", "")
        app.logger.info("APPLY: command: %s", cmd)
        try:
            _res_data = _run_safe_command(cmd, user_approved=confirmed)
            res = {**_res_data, "command": cmd, "description": desc, "solution_id": i}
        except ValueError as e:
            res = {
                "success": False, "output": "", "error": str(e), "return_code": -1,
                "command": cmd, "simulation_mode": False, "description": desc, "solution_id": i,
            }
        except subprocess.TimeoutExpired:
            res = {
                "success": False, "output": "", "error": "Command timed out (30s)", "return_code": -1,
                "command": cmd, "simulation_mode": False, "description": desc, "solution_id": i,
            }
        except Exception as e:
            res = {
                "success": False, "output": "", "error": str(e), "return_code": -1,
                "command": cmd, "simulation_mode": False, "description": desc, "solution_id": i,
            }
        if not res["success"]:
            overall = False
            app.logger.error("APPLY: error: %s", res.get("error") or "Unknown error")
        else:
            output = res.get("output") or ""
            if output:
                app.logger.info("APPLY: output: %s", output)
            else:
                app.logger.info("APPLY: output: Successfully executed (no output)")
        results.append(res)
        log_execution(user_error, matched.get("problem", ""), desc, cmd, res)

    return jsonify({
        "success": overall,
        "results": results,
        "total_solutions": len(results),
        "successful_solutions": sum(1 for r in results if r.get("success")),
    })


@app.route("/execute/confirm", methods=["POST"])
@csrf_protect
def execute_confirm():
    data = request.get_json(force=True)
    cmd = (data.get("command") or "").strip()
    if not cmd:
        return jsonify({"error": "No command provided", "success": False}), 400
    if not is_admin():
        return jsonify({"error": "This action requires Administrator privileges.", "success": False}), 403

    result = _run_safe_command(cmd, user_approved=True)
    return jsonify(result)


@app.route("/logs")
def logs():
    try:
        limit = max(1, min(int(request.args.get("limit", 50)), 500))
    except (TypeError, ValueError):
        limit = 50
    try:
        from db import get_recent_command_logs  # type: ignore

        entries = get_recent_command_logs(limit=limit)
    except Exception:
        entries = load_exec_log()
        entries = sorted(entries, key=lambda x: x.get("timestamp", ""), reverse=True)[:limit]
    return jsonify({"success": True, "logs": entries, "total_count": len(entries)})


@app.route("/stats")
def stats():
    recent_24h = 0
    total_analyses = 0
    total_incidents = 0
    try:
        from db import get_stats as db_get_stats, get_top_problems, get_recent_24h_count  # type: ignore

        base = db_get_stats()
        top = get_top_problems(limit=5)
        total = int(base.get("total_executions", 0))
        total_incidents = int(base.get("total_incidents", 0))
        total_analyses = int(base.get("total_analyses", total))
        success = int(base.get("successful_executions", 0))
        rate = float(base.get("success_rate", 0.0)) if total > 0 else 0.0
        recent_24h = get_recent_24h_count()
    except Exception:
        entries = load_exec_log()
        total = len(entries)
        total_analyses = total
        success = sum(1 for e in entries if e.get("execution_success"))
        rate = round((success / total * 100) if total else 0.0, 1)
        top = []
    return jsonify({
        "success": True,
        "stats": {
            "total_analyses": total_analyses,
            "total_incidents": total_incidents,
            "total_executions": total,
            "successful_executions": success,
            "success_rate": rate,
            "recent_activity_24h": recent_24h,
            "most_common_problems": top,
            "ai_mode": _get_ai_mode(),
        },
    })


@app.route("/health")
def health():
    return jsonify({
        "status": "healthy",
        "mode": _get_ai_mode(),
        "ai_components": "loaded",
        "active_plugin": "semantic-engine"
    })


@app.route("/system-info")
def system_info():
    return jsonify({"success": True, "platform": platform.system(), "data": collect_system_info()})


# Plugin stubs to satisfy UI calls
@app.route("/plugins")
def plugins():
    claude_enabled = _get_claude_client() is not None
    groq_enabled = _get_groq_client() is not None
    return jsonify({
        "success": True,
        "status": "loaded",
        "message": "Core AI components are active.",
        "active_plugin": "semantic-engine",
        "ai_components": {
            "semantic_search": "sentence-transformers/all-MiniLM-L6-v2 (local)",
            "vision": f"{_gemini_model_name()} (configured={_gemini_configured()})",
            "groq": f"{_groq_model_name()} (configured={groq_enabled})",
            "claude_safety": f"{_claude_model_name()} (configured={claude_enabled})",
            "fallback": "Groq/Gemini/Claude generated fixes when semantic match is low confidence",
        },
    })


@app.route("/plugins/switch", methods=["POST"])
def plugins_switch():
    return jsonify(
        {
            "success": False,
            "message": "Plugin switching is disabled. The semantic engine is fixed for this build.",
            "active_plugin": "semantic-engine",
        }
    ), 400


@app.route("/plugins/benchmark", methods=["POST"])
def plugins_benchmark():
    return jsonify(
        {
            "success": False,
            "message": "Synthetic plugin benchmarks removed; use /stats and /logs for real runtime data.",
            "active_plugin": "semantic-engine",
        }
    ), 400


@app.route("/vision/start", methods=["POST"])
@csrf_protect
def vision_start():
    data = request.get_json(force=True)
    goal = data.get("goal", "").strip()
    if not goal:
        return jsonify({"success": False, "error": "Goal required"}), 400
    from vision_agent import vision_agent
    success = vision_agent.start(goal)
    return jsonify({"success": success})

@app.route("/vision/plan", methods=["POST"])
@csrf_protect
def vision_plan():
    data = request.get_json(force=True)
    goal = data.get("goal", "").strip()
    if not goal:
        return jsonify({"success": False, "error": "Goal required"}), 400
    from vision_agent import vision_agent
    res = vision_agent.plan(goal)
    return jsonify(res)

@app.route("/vision/execute_plan", methods=["POST"])
@csrf_protect
def vision_execute_plan():
    data = request.get_json(force=True)
    dag_dict = data.get("dag_dict")
    if not dag_dict:
        return jsonify({"success": False, "error": "dag_dict required"}), 400
    from vision_agent import vision_agent
    success = vision_agent.execute_dag(dag_dict)
    return jsonify({"success": success})

@app.route("/vision/stop", methods=["POST"])
@csrf_protect
def vision_stop():
    from vision_agent import vision_agent
    vision_agent.stop()
    return jsonify({"success": True})

@app.route("/vision/status")
def vision_status():
    from vision_agent import vision_agent
    return jsonify(vision_agent.get_status())


@app.route("/vision/freefall/status")
def vision_freefall_status():
    from agent.actions.freefall_bridge import FreefallBridge
    return jsonify(FreefallBridge.get_instance().is_available())


@app.route("/vision/freefall/preview", methods=["POST"])
@csrf_protect
def vision_freefall_preview():
    data = request.get_json(force=True)
    goal = data.get("goal", "").strip()
    if not goal:
        return jsonify({"success": False, "error": "Goal required"}), 400
    private_app = data.get("private_app")
    fake = data.get("fake")
    from vision_agent import vision_agent
    from vision_core.problem.gemini_decision_engine import GeminiProblemDecisionEngine
    resolved = GeminiProblemDecisionEngine().resolve_visual_goal(goal, system_info=collect_system_info())
    effective_goal = resolved["effective_goal"]
    if resolved["was_problem"] and resolved.get("decision"):
        dec = resolved["decision"]
        vision_agent._append_log(
            f"[Netra] [Gemini Decision] Problem understood -> Root Cause: {dec.get('root_cause')} | "
            f"Mode: {dec.get('decision_mode')} | Movement Goal: {effective_goal}"
        )
    result = vision_agent.freefall_preview(effective_goal, private_app=private_app, fake=fake)
    result["was_problem"] = resolved["was_problem"]
    result["effective_goal"] = effective_goal
    result["gemini_decision"] = resolved.get("decision")
    return jsonify(result), (200 if result.get("success") else 400)


@app.route("/vision/freefall/execute", methods=["POST"])
@csrf_protect
def vision_freefall_execute():
    data = request.get_json(force=True)
    goal = data.get("goal", "").strip()
    if not goal:
        return jsonify({"success": False, "error": "Goal required"}), 400
    mode = (data.get("mode") or "dry-run").strip().lower()
    accepted = bool(data.get("accepted", False))
    if mode in ("background", "live") and not accepted:
        return jsonify({
            "success": False,
            "error": f"Explicit user acceptance (accepted=true) is required before executing {mode} GUI fixes.",
        }), 403
    private_app = data.get("private_app")
    fake = data.get("fake")
    from vision_agent import vision_agent
    from vision_core.problem.gemini_decision_engine import GeminiProblemDecisionEngine
    resolved = GeminiProblemDecisionEngine().resolve_visual_goal(goal, system_info=collect_system_info())
    effective_goal = resolved["effective_goal"]
    if resolved["was_problem"] and resolved.get("decision"):
        dec = resolved["decision"]
        vision_agent._append_log(
            f"[Netra] [Gemini Decision] Executing decision-based movement ({dec.get('decision_mode')}): {effective_goal}"
        )
    result = vision_agent.freefall_execute(effective_goal, mode=mode, private_app=private_app, fake=fake)
    result["was_problem"] = resolved["was_problem"]
    result["effective_goal"] = effective_goal
    result["gemini_decision"] = resolved.get("decision")
    return jsonify(result), (200 if result.get("success") else 400)


@app.route("/vision/freefall/stop", methods=["POST"])
@csrf_protect
def vision_freefall_stop():
    from agent.actions.freefall_bridge import FreefallBridge
    stopped = FreefallBridge.get_instance().stop_active_task()
    return jsonify({"success": True, "stopped": stopped})


# ==========================================
# Control Center API Endpoints
# ==========================================

@app.route("/api/control/pause", methods=["POST"])
@csrf_protect
def control_pause():
    from vision_agent import vision_agent
    success = vision_agent.pause()
    return jsonify({"success": success})

@app.route("/api/control/resume", methods=["POST"])
@csrf_protect
def control_resume():
    from vision_agent import vision_agent
    success = vision_agent.resume()
    return jsonify({"success": success})

@app.route("/api/control/stop", methods=["POST"])
@csrf_protect
def control_stop():
    from vision_agent import vision_agent
    success = vision_agent.stop()
    return jsonify({"success": success})

@app.route("/api/control/cancel", methods=["POST"])
@csrf_protect
def control_cancel():
    from vision_agent import vision_agent
    success = vision_agent.cancel()
    return jsonify({"success": success})

@app.route("/api/control/skip", methods=["POST"])
@csrf_protect
def control_skip():
    from vision_agent import vision_agent
    success = vision_agent.skip_step()
    return jsonify({"success": success})

@app.route("/api/control/retry", methods=["POST"])
@csrf_protect
def control_retry():
    from vision_agent import vision_agent
    success = vision_agent.retry_step()
    return jsonify({"success": success})

@app.route("/api/control/edit-prompt", methods=["POST"])
@csrf_protect
def control_edit_prompt():
    from vision_agent import vision_agent
    data = request.get_json(force=True)
    new_prompt = data.get("prompt", "").strip()
    if not new_prompt:
        return jsonify({"success": False, "error": "Prompt required"}), 400
    success = vision_agent.edit_prompt(new_prompt)
    return jsonify({"success": success})

@app.route("/api/control/inject-instruction", methods=["POST"])
@csrf_protect
def control_inject_instruction():
    from vision_agent import vision_agent
    data = request.get_json(force=True)
    instruction = data.get("instruction", "").strip()
    if not instruction:
        return jsonify({"success": False, "error": "Instruction required"}), 400
    success = vision_agent.inject_instruction(instruction)
    return jsonify({"success": success})

@app.route("/api/control/voice-command", methods=["POST"])
@csrf_protect
def control_voice_command():
    from vision_agent import vision_agent
    data = request.get_json(force=True)
    command = data.get("command", "").strip()
    if not command:
        return jsonify({"success": False, "error": "Voice command required"}), 400
    result = vision_agent.process_voice_command(command)
    return jsonify(result)

@app.route("/api/control/status")
def control_status():
    from vision_agent import vision_agent
    return jsonify(vision_agent.get_status())

@app.route("/api/control/stream")
def control_stream():
    from flask import Response
    import json
    from vision_core.control.event_bus import ExecutionBus
    
    bus = ExecutionBus.get_instance()
    q = bus.create_listener_queue()
    
    def generate():
        try:
            while True:
                event = q.get()
                # Yield SSE format
                data_str = json.dumps(event.to_dict())
                yield f"data: {data_str}\n\n"
        except GeneratorExit:
            bus.remove_listener_queue(q)

    return Response(generate(), mimetype="text/event-stream")

@app.route("/api/control/workflows")
def control_workflows():
    from vision_core.control.execution_manager import ExecutionManager
    mgr = ExecutionManager.get_instance()
    wfs = mgr.get_full_control_state().get("workflows", [])
    return jsonify({"success": True, "workflows": wfs})

@app.route("/api/control/workflow/edit", methods=["POST"])
@csrf_protect
def control_workflow_edit():
    from vision_core.control.execution_manager import ExecutionManager
    data = request.get_json(force=True)
    action = data.get("action")
    node_id = data.get("node_id")
    
    mgr = ExecutionManager.get_instance()
    wf = mgr.get_active_workflow()
    
    if not wf or not wf.dag:
        return jsonify({"success": False, "error": "No active workflow DAG"}), 400
        
    try:
        if action == "delete":
            success = mgr.editor.delete_node(wf.dag, node_id)
        elif action == "disable":
            success = mgr.editor.disable_node(wf.dag, node_id)
        elif action == "enable":
            success = mgr.editor.enable_node(wf.dag, node_id)
        elif action == "move":
            new_dep = data.get("dependency_id")
            success = mgr.editor.move_node(wf.dag, node_id, new_dep)
        elif action == "insert":
            after_node = data.get("after_node_id")
            cap = data.get("capability", "CustomInstruction")
            act_type = data.get("action_type", "custom")
            success = bool(mgr.editor.insert_node(wf.dag, after_node, cap, act_type, parameters=data.get("parameters")))
        else:
            return jsonify({"success": False, "error": f"Unknown edit action: {action}"}), 400
            
        return jsonify({"success": success})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


@app.route("/api/autopilot/stop", methods=["POST"])
@csrf_protect
def autopilot_stop_endpoint():
    from autopilot import stop_autopilot
    stop_autopilot()
    return jsonify({"success": True, "message": "Autopilot stopped"})


@app.route("/api/autopilot/proposals", methods=["GET"])
def autopilot_proposals_endpoint():
    from autopilot import get_autopilot_proposals
    return jsonify({"success": True, "proposals": get_autopilot_proposals()})


# Register FIXMATE Admin Security Platform (Firewall Toggle + DLP + Encrypted Reports + Key Management)
try:
    from admin_security_api import create_admin_security_blueprint
    app.register_blueprint(create_admin_security_blueprint())
except Exception as _sec_exc:
    app.logger.error("Failed to register Admin Security blueprint: %s", _sec_exc)

# Register FIXMATE Unified WFP Firewall & Network Security API (/api/firewall/*)
try:
    from wfp_firewall_api import create_wfp_firewall_blueprint
    app.register_blueprint(create_wfp_firewall_blueprint())
except Exception as _wfp_exc:
    app.logger.error("Failed to register WFP Firewall blueprint: %s", _wfp_exc)


if __name__ == "__main__":
    # Elevate on Windows if not already admin.
    # Set AI_TS_NO_ELEVATE=1 to skip this (useful for dev terminals).
    if os.name == "nt" and not _env_flag("AI_TS_NO_ELEVATE", default=False):
        try:
            if not ctypes.windll.shell32.IsUserAnAdmin():
                # Relaunch with admin privileges; pass flag so child skips re-elevation.
                script = f'"{Path(__file__).resolve()}"'
                params = script
                import ctypes as _ct
                _ct.windll.shell32.ShellExecuteW(
                    None, "runas", sys.executable, params, None, 1
                )
                raise SystemExit(0)
        except SystemExit:
            raise
        except Exception:
            pass

    issues = load_issues()
    if callable(init_db):
        init_db()
    precompute(issues)
    print(f"Embeddings ready for {len(issues)} issues.")

    debug_mode = _debug_mode()
    use_reloader = _env_flag("AI_TS_RELOAD", default=False)
    _setup_console_hotkey()
    if _should_open_browser_now(debug_mode):
        _open_browser_delayed()

    try:
        from autopilot import start_autopilot
        start_autopilot()
        app.logger.info("Autopilot background service started.")
    except Exception as e:
        app.logger.error(f"Failed to start autopilot: {e}")

    host = "0.0.0.0" if _env_flag("AI_TS_ALLOW_REMOTE", default=False) else "127.0.0.1"
    app.run(host=host, port=5050, debug=debug_mode, use_reloader=use_reloader)
