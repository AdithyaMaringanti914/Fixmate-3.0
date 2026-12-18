"""
Freefall Visual Agent Bridge for FixMate AI.

Connects FixMate's diagnose-and-fix workflow to a local Freefall brain +
Windows Rust client (`freefall-windows.exe`) for supervised visual observation
and GUI remediation.

Safety guarantees:
- Defaults to `dry-run` (plans without clicking or typing).
- Supports `guide` (points/explains, never acts) and `background` (acts only on
  a single bound app via Windows UI Automation, never moving the user's cursor).
- Refuses `drive` mode in headless execution.
- Exposes `stop_active_task()` so FixMate's Stop button immediately halts any
  running Freefall task (in addition to Freefall's global Esc-twice kill switch).
- Never logs or prints API keys.
"""

from __future__ import annotations

import os
import re
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlparse


DEFAULT_FREEFALL_REPO = Path(r"C:\Users\adith\.gemini\antigravity\scratch\freefall")
DEFAULT_BRAIN_URL = "ws://127.0.0.1:8765/v1/session"
ALLOWED_MODES = ("dry-run", "guide", "background", "live")


class FreefallBridge:
    """Manages the local Freefall brain and Windows client subprocesses."""

    _instance: Optional["FreefallBridge"] = None
    _instance_lock = threading.Lock()

    def __init__(
        self,
        repo_dir: Optional[Path] = None,
        brain_url: Optional[str] = None,
        provider: Optional[str] = None,
        decider: Optional[str] = None,
    ):
        self.repo_dir = Path(
            repo_dir
            or os.getenv("FREEFALL_REPO_DIR", str(DEFAULT_FREEFALL_REPO))
        )
        self.brain_url = brain_url or os.getenv("FREEFALL_BRAIN_URL", DEFAULT_BRAIN_URL)
        self._explicit_provider = provider or os.getenv("FREEFALL_PROVIDER", "").strip()
        self.decider = decider or os.getenv("FREEFALL_DECIDER", "local").strip() or "local"

        self._brain_proc: Optional[subprocess.Popen] = None
        self._active_client_proc: Optional[subprocess.Popen] = None
        self._proc_lock = threading.Lock()

    @classmethod
    def get_instance(cls) -> "FreefallBridge":
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    # ------------------------------------------------------------------
    # Paths & Provider Resolution
    # ------------------------------------------------------------------

    @property
    def freefall_cli_path(self) -> Path:
        override = os.getenv("FREEFALL_CLI_BIN", "").strip()
        if override:
            return Path(override)
        return self.repo_dir / ".venv" / "Scripts" / "freefall.exe"

    @property
    def client_bin_path(self) -> Path:
        override = os.getenv("FREEFALL_CLIENT_BIN", "").strip()
        if override:
            return Path(override)
        release_bin = self.repo_dir / "clients" / "target" / "release" / "freefall-windows.exe"
        if release_bin.exists():
            return release_bin
        return self.repo_dir / "clients" / "target" / "debug" / "freefall-windows.exe"

    def resolve_provider(self) -> str:
        """Pick the Freefall provider string, preferring Gemini when configured."""
        if self._explicit_provider:
            return self._explicit_provider
        env_provider = os.getenv("FREEFALL_PROVIDER", "").strip()
        if env_provider:
            return env_provider

        gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if gemini_key and gemini_key.strip() and "your-gemini-api-key" not in gemini_key.lower():
            model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
            return f"gemini:{model}"

        return "fake:demo"

    def _brain_host_port(self) -> Tuple[str, int]:
        parsed = urlparse(self.brain_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 8765
        return host, port

    def is_brain_listening(self, timeout: float = 0.5) -> bool:
        host, port = self._brain_host_port()
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            return False

    def is_available(self) -> Dict[str, Any]:
        """Return diagnostic status without exposing any secret values."""
        cli_exists = self.freefall_cli_path.exists()
        client_exists = self.client_bin_path.exists()
        brain_up = self.is_brain_listening()
        gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
        gemini_configured = bool(
            gemini_key.strip() and "your-gemini-api-key" not in gemini_key.lower()
        )
        provider = self.resolve_provider()
        with self._proc_lock:
            task_running = (
                self._active_client_proc is not None
                and self._active_client_proc.poll() is None
            )

        return {
            "ready": cli_exists and client_exists,
            "cli_found": cli_exists,
            "client_found": client_exists,
            "brain_listening": brain_up,
            "brain_url": self.brain_url,
            "provider": provider,
            "decider": self.decider,
            "gemini_configured": gemini_configured,
            "task_running": task_running,
            "allowed_modes": list(ALLOWED_MODES),
        }

    # ------------------------------------------------------------------
    # Brain Lifecycle
    # ------------------------------------------------------------------

    def ensure_brain_running(self, timeout_sec: float = 15.0) -> Tuple[bool, str]:
        """Ensure a Freefall brain WebSocket server is listening locally."""
        if self.is_brain_listening():
            return True, f"Brain already listening at {self.brain_url}"

        if not self.freefall_cli_path.exists():
            return False, f"Freefall CLI not found at {self.freefall_cli_path}"

        provider = self.resolve_provider()
        host, port = self._brain_host_port()
        cmd = [
            str(self.freefall_cli_path),
            "serve",
            "--host",
            host,
            "--port",
            str(port),
            "--provider",
            provider,
            "--decider",
            self.decider,
        ]

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        with self._proc_lock:
            self._brain_proc = subprocess.Popen(
                cmd,
                cwd=str(self.repo_dir),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=os.environ.copy(),
                creationflags=creationflags,
            )

        deadline = time.time() + timeout_sec
        while time.time() < deadline:
            if self.is_brain_listening(timeout=0.3):
                return True, f"Started Freefall brain at {self.brain_url} (provider={provider})"
            with self._proc_lock:
                if self._brain_proc and self._brain_proc.poll() is not None:
                    out = ""
                    if self._brain_proc.stdout:
                        out = self._brain_proc.stdout.read().strip()
                    return False, f"Freefall brain exited early: {out[:400]}"
            time.sleep(0.25)

        return False, f"Timed out waiting for Freefall brain at {self.brain_url}"

    def stop_brain(self) -> bool:
        """Stop the brain process if this bridge started it."""
        with self._proc_lock:
            proc = self._brain_proc
            self._brain_proc = None
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
            return True
        return False

    # ------------------------------------------------------------------
    # Task Execution & Cancellation
    # ------------------------------------------------------------------

    def stop_active_task(self) -> bool:
        """Immediately terminate any running freefall-windows client task."""
        with self._proc_lock:
            proc = self._active_client_proc
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
            return True
        return False

    @staticmethod
    def _parse_client_output(lines: List[str]) -> Dict[str, Any]:
        session_id = None
        hosted_services = ""
        commands_ok = 0
        commands_failed = 0
        replies: List[str] = []

        for line in lines:
            stripped = line.strip()
            m_sess = re.match(r"^session\s+(\S+)", stripped)
            if m_sess:
                session_id = m_sess.group(1)
            elif stripped.startswith("hosted services:"):
                hosted_services = stripped.split(":", 1)[1].strip()
            elif re.match(r"^c_\d+\s+ok=true\b", stripped):
                commands_ok += 1
            elif re.match(r"^c_\d+\s+ok=false\b", stripped):
                commands_failed += 1
            elif stripped.startswith("say:"):
                replies.append(stripped.split(":", 1)[1].strip())

        return {
            "session_id": session_id,
            "hosted_services": hosted_services,
            "commands_ok": commands_ok,
            "commands_failed": commands_failed,
            "replies": replies,
            "raw_lines": lines,
        }

    def run_task(
        self,
        instruction: str,
        mode: str = "dry-run",
        private_app: Optional[str] = None,
        timeout_sec: int = 90,
        fake: Optional[bool] = None,
        yes: bool = True,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> Tuple[bool, str, Dict[str, Any]]:
        """
        Run a visual task through `freefall-windows.exe`.

        Returns (ok, summary_message, parsed_details).
        """
        instruction = (instruction or "").strip()
        if not instruction:
            return False, "Instruction text cannot be empty.", {}

        mode = (mode or "dry-run").strip().lower()
        if mode not in ALLOWED_MODES:
            return (
                False,
                f"Unsupported mode '{mode}'. Allowed supervised modes on Windows: {', '.join(ALLOWED_MODES)}.",
                {},
            )

        if mode == "background" and not (private_app and private_app.strip()):
            return (
                False,
                "Background mode requires 'private_app' (executable name, e.g. 'notepad') so Freefall only acts on that app.",
                {},
            )

        use_fake = (
            fake
            if fake is not None
            else os.getenv("FREEFALL_USE_FAKE", "0").strip() in ("1", "true", "yes")
        )

        # Live desktop execution (and non-fake dry-run previews without private_app)
        # use `freefall run`, which prints the exact planned commands and injects
        # real Windows input in `--live --yes-live` mode with Esc-twice + takeover safety.
        if mode == "live" or (mode == "dry-run" and not use_fake and not (private_app and private_app.strip())):
            return self._run_cli_desktop(
                instruction=instruction,
                live=(mode == "live"),
                timeout_sec=timeout_sec,
                log_callback=log_callback,
            )

        if not self.client_bin_path.exists():
            return False, f"freefall-windows binary not found at {self.client_bin_path}", {}

        brain_ok, brain_msg = self.ensure_brain_running()
        if not brain_ok:
            return False, brain_msg, {}
        if log_callback:
            log_callback(f"[Freefall] {brain_msg}")

        cmd = [
            str(self.client_bin_path),
            "--brain",
            self.brain_url,
            "--mode",
            mode,
            "--seconds",
            str(max(5, int(timeout_sec))),
            "--text",
            instruction,
        ]
        if private_app and private_app.strip():
            cmd.extend(["--private", private_app.strip()])
        if use_fake:
            cmd.append("--fake")
        elif yes:
            cmd.append("--yes")

        if log_callback:
            scope = f"private={private_app.strip()}" if private_app else "full-screen"
            log_callback(f"[Freefall] Running mode={mode} ({scope}): {instruction}")

        lines: List[str] = []
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(self.repo_dir),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=os.environ.copy(),
                creationflags=creationflags,
            )
            with self._proc_lock:
                self._active_client_proc = proc

            deadline = time.time() + max(10, int(timeout_sec) + 15)
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                line = raw_line.rstrip("\r\n")
                if line:
                    lines.append(line)
                    if log_callback:
                        log_callback(f"[Freefall] {line}")
                if time.time() > deadline:
                    proc.terminate()
                    break

            exit_code = proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.stop_active_task()
            parsed = self._parse_client_output(lines)
            return False, f"Freefall task timed out after {timeout_sec}s.", parsed
        except Exception as exc:
            parsed = self._parse_client_output(lines)
            return False, f"Failed to run freefall-windows: {exc}", parsed
        finally:
            with self._proc_lock:
                self._active_client_proc = None

        parsed = self._parse_client_output(lines)
        parsed["exit_code"] = exit_code
        parsed["mode"] = mode
        parsed["private_app"] = private_app

        if exit_code == 0:
            reply_text = " | ".join(parsed["replies"]) if parsed["replies"] else (
                f"Completed {parsed['commands_ok']} step(s) in {mode} mode."
            )
            return True, reply_text, parsed

        tail = lines[-1] if lines else f"exit code {exit_code}"
        return False, f"Freefall failed ({tail})", parsed

    def _run_cli_desktop(
        self,
        instruction: str,
        live: bool = False,
        timeout_sec: int = 90,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> Tuple[bool, str, Dict[str, Any]]:
        """
        Execute a desktop task via `freefall run` (`--dry-run` or `--live --yes-live`).
        Provides full command-line transparency in dry-run and real Windows mouse/keyboard
        execution in live mode (with Esc-twice and mouse/keyboard takeover safety).
        """
        if not self.freefall_cli_path.exists():
            return False, f"Freefall CLI not found at {self.freefall_cli_path}", {}

        provider = self.resolve_provider()
        mode_name = "live" if live else "dry-run"
        prompt_text = (
            f"{instruction} (Perform this directly in Windows; ignore the FixMate browser UI.)"
            if live
            else instruction
        )
        cmd = [
            str(self.freefall_cli_path),
            "run",
            "--provider",
            provider,
            "--decider",
            self.decider,
            "--text",
            prompt_text,
        ]
        if live:
            # User already accepted execution in FixMate's UI; --no-confirm runs
            # automatically without interactive prompts. Esc-twice, mouse/keyboard
            # takeover, and FixMate's Stop button remain active.
            cmd.extend(["--live", "--yes-live", "--no-confirm"])
        else:
            cmd.append("--dry-run")

        if log_callback:
            log_callback(f"[Freefall] Running {mode_name} desktop session (provider={provider}): {instruction}")

        lines: List[str] = []
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(self.repo_dir),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=os.environ.copy(),
                creationflags=creationflags,
            )
            with self._proc_lock:
                self._active_client_proc = proc

            deadline = time.time() + max(15, int(timeout_sec))
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                line = raw_line.rstrip("\r\n")
                if line:
                    lines.append(line)
                    if log_callback:
                        log_callback(f"[Freefall] {line}")
                if time.time() > deadline:
                    proc.terminate()
                    break

            exit_code = proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.stop_active_task()
            return False, f"Freefall {mode_name} task timed out after {timeout_sec}s.", {"raw_lines": lines, "mode": mode_name}
        except Exception as exc:
            return False, f"Failed to run freefall {mode_name}: {exc}", {"raw_lines": lines, "mode": mode_name}
        finally:
            with self._proc_lock:
                self._active_client_proc = None

        planned_cmds = [
            l.strip() for l in lines
            if re.match(r"^(?:\[dry-run\]\s*|>\s*)?(click|double|move|drag|scroll|type|press|hold|release|open|wait|say|done)\b", l.strip(), re.I)
        ]
        details = {
            "exit_code": exit_code,
            "mode": mode_name,
            "provider": provider,
            "commands_ok": len(planned_cmds),
            "planned_commands": planned_cmds,
            "raw_lines": lines,
        }

        if exit_code == 0:
            if planned_cmds:
                preview = " → ".join(planned_cmds[:6])
                return True, preview, details
            summary = lines[-1] if lines else f"Completed in {mode_name} mode."
            return True, summary, details

        tail = lines[-1] if lines else f"exit code {exit_code}"
        return False, f"Freefall {mode_name} failed ({tail})", details

    def preview_plan(
        self,
        instruction: str,
        private_app: Optional[str] = None,
        timeout_sec: int = 60,
        fake: Optional[bool] = None,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> Tuple[bool, str, Dict[str, Any]]:
        """Dry-run preview: plans GUI actions without clicking or typing."""
        return self.run_task(
            instruction=instruction,
            mode="dry-run",
            private_app=private_app,
            timeout_sec=timeout_sec,
            fake=fake,
            yes=True,
            log_callback=log_callback,
        )

    def execute_supervised(
        self,
        instruction: str,
        private_app: Optional[str] = None,
        mode: Optional[str] = None,
        timeout_sec: int = 90,
        fake: Optional[bool] = None,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> Tuple[bool, str, Dict[str, Any]]:
        """
        Execute an approved GUI fix under supervision.
        Uses `background` when bound to a specific app (`private_app`),
        otherwise falls back to `guide` mode so it never hijacks the pointer.
        """
        chosen_mode = (mode or ("background" if private_app else "guide")).strip().lower()
        return self.run_task(
            instruction=instruction,
            mode=chosen_mode,
            private_app=private_app,
            timeout_sec=timeout_sec,
            fake=fake,
            yes=True,
            log_callback=log_callback,
        )
