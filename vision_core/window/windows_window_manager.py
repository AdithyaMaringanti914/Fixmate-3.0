import ctypes
import os
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Any

try:
    import psutil
except ImportError:
    psutil = None

from vision_core.security.emergency_stop import EmergencyStop, EmergencyStopError


@dataclass
class WindowInfo:
    hwnd: int
    pid: int
    process_name: str
    title: str
    is_visible: bool = True
    is_foreground: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "hwnd": self.hwnd,
            "pid": self.pid,
            "process_name": self.process_name,
            "title": self.title,
            "is_visible": self.is_visible,
            "is_foreground": self.is_foreground,
        }


@dataclass
class ForegroundActivationResult:
    confirmed: bool
    hwnd: int = 0
    pid: int = 0
    process_name: str = ""
    title: str = ""
    error_code: str = ""
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "confirmed": self.confirmed,
            "hwnd": self.hwnd,
            "pid": self.pid,
            "process_name": self.process_name,
            "title": self.title,
            "error_code": self.error_code,
            "message": self.message,
        }


class WindowsWindowManager:
    """
    Real Windows Foreground Management using Win32 APIs:
    - EnumWindows
    - IsWindow
    - GetWindowThreadProcessId
    - GetForegroundWindow
    - SetForegroundWindow
    Enforces strict desktop execution locking and foreground confirmation before
    allowing any physical keyboard or mouse actions.
    """

    _instance: Optional["WindowsWindowManager"] = None
    _instance_lock = threading.Lock()
    _desktop_lock = threading.RLock()

    def __init__(self):
        self._user32 = ctypes.windll.user32 if os.name == "nt" else None
        self._kernel32 = ctypes.windll.kernel32 if os.name == "nt" else None

    @classmethod
    def get_instance(cls) -> "WindowsWindowManager":
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def acquire_desktop_lock(self, timeout: float = 10.0) -> bool:
        return self._desktop_lock.acquire(timeout=timeout)

    def release_desktop_lock(self) -> None:
        try:
            self._desktop_lock.release()
        except RuntimeError:
            pass

    def is_window_valid(self, hwnd: int) -> bool:
        if not hwnd or hwnd <= 0:
            return False
        if not self._user32:
            return False
        try:
            return bool(self._user32.IsWindow(wintypes.HWND(hwnd)))
        except Exception:
            return False

    def get_window_pid(self, hwnd: int) -> int:
        if not hwnd or not self._user32:
            return 0
        try:
            pid = wintypes.DWORD(0)
            self._user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
            return int(pid.value)
        except Exception:
            return 0

    def get_window_title(self, hwnd: int) -> str:
        if not hwnd or not self._user32:
            return ""
        try:
            length = self._user32.GetWindowTextLengthW(wintypes.HWND(hwnd))
            if length <= 0:
                return ""
            buf = ctypes.create_unicode_buffer(length + 1)
            self._user32.GetWindowTextW(wintypes.HWND(hwnd), buf, length + 1)
            return buf.value.strip()
        except Exception:
            return ""

    def _get_process_name(self, pid: int) -> str:
        if not pid or not psutil:
            return ""
        try:
            p = psutil.Process(pid)
            return (p.name() or "").lower()
        except Exception:
            return ""

    def enumerate_windows(self) -> List[WindowInfo]:
        """Enumerates all visible top-level windows via Win32 EnumWindows."""
        if not self._user32:
            return []

        windows: List[WindowInfo] = []
        fg_hwnd = int(self._user32.GetForegroundWindow() or 0)

        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def _callback(hwnd, lparam):
            try:
                hwnd_int = int(hwnd)
                if not self._user32.IsWindowVisible(hwnd):
                    return True
                title = self.get_window_title(hwnd_int)
                if not title:
                    return True
                pid = self.get_window_pid(hwnd_int)
                proc_name = self._get_process_name(pid)
                windows.append(
                    WindowInfo(
                        hwnd=hwnd_int,
                        pid=pid,
                        process_name=proc_name,
                        title=title,
                        is_visible=True,
                        is_foreground=(hwnd_int == fg_hwnd),
                    )
                )
            except Exception:
                pass
            return True

        try:
            self._user32.EnumWindows(WNDENUMPROC(_callback), 0)
        except Exception:
            pass
        return windows

    def find_window_by_process(self, process_name: str) -> Optional[WindowInfo]:
        """Finds a visible window belonging to the specified process name."""
        if not process_name:
            return None
        target_proc = process_name.lower().strip()
        target_stem = target_proc[:-4] if target_proc.endswith(".exe") else target_proc

        candidates = []
        for win in self.enumerate_windows():
            p_lower = win.process_name.lower()
            p_stem = p_lower[:-4] if p_lower.endswith(".exe") else p_lower
            if p_lower == target_proc or p_stem == target_stem or target_stem in p_lower:
                candidates.append(win)

        if not candidates:
            return None
        # Prefer the window that is already foreground if multiple exist
        for win in candidates:
            if win.is_foreground:
                return win
        return candidates[0]

    def find_window_by_title(self, title_substring: str) -> Optional[WindowInfo]:
        """Finds a visible window whose title contains the given substring."""
        if not title_substring:
            return None
        needle = title_substring.lower().strip()
        if needle.endswith(".exe"):
            needle = needle[:-4]

        candidates = []
        for win in self.enumerate_windows():
            if needle in win.title.lower():
                candidates.append(win)

        if not candidates:
            return None
        for win in candidates:
            if win.is_foreground:
                return win
        return candidates[0]

    def get_active_window_state(self) -> Optional[WindowInfo]:
        """Returns the current foreground window's full WindowInfo via GetForegroundWindow."""
        if not self._user32:
            return None
        try:
            hwnd = int(self._user32.GetForegroundWindow() or 0)
            if not hwnd or not self.is_window_valid(hwnd):
                return None
            pid = self.get_window_pid(hwnd)
            title = self.get_window_title(hwnd)
            proc_name = self._get_process_name(pid)
            return WindowInfo(
                hwnd=hwnd,
                pid=pid,
                process_name=proc_name,
                title=title,
                is_visible=bool(self._user32.IsWindowVisible(wintypes.HWND(hwnd))),
                is_foreground=True,
            )
        except Exception:
            return None

    def request_foreground(self, hwnd: int) -> bool:
        """
        Requests foreground activation of the target HWND using ShowWindow / SetForegroundWindow.
        Uses AttachThreadInput / Alt-key unlock when needed on Windows 10/11 so background
        processes can legitimately bring the target window to the foreground.
        Does NOT assume activation succeeded; caller must call verify_foreground().
        """
        if not hwnd or not self._user32:
            return False
        if not self.is_window_valid(hwnd):
            return False
        try:
            SW_RESTORE = 9
            SW_SHOW = 5
            target_hwnd = wintypes.HWND(hwnd)
            if self._user32.IsIconic(target_hwnd):
                self._user32.ShowWindow(target_hwnd, SW_RESTORE)
            else:
                self._user32.ShowWindow(target_hwnd, SW_SHOW)

            fg_hwnd = self._user32.GetForegroundWindow()
            curr_tid = self._kernel32.GetCurrentThreadId() if self._kernel32 else 0
            fg_tid = self._user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
            target_tid = self._user32.GetWindowThreadProcessId(target_hwnd, None)

            attached_fg = False
            attached_target = False
            try:
                if curr_tid and fg_tid and curr_tid != fg_tid:
                    attached_fg = bool(self._user32.AttachThreadInput(curr_tid, fg_tid, True))
                if curr_tid and target_tid and curr_tid != target_tid:
                    attached_target = bool(self._user32.AttachThreadInput(curr_tid, target_tid, True))

                self._user32.AllowSetForegroundWindow(-1)
                self._user32.SwitchToThisWindow(target_hwnd, True)
                self._user32.BringWindowToTop(target_hwnd)
                self._user32.SetForegroundWindow(target_hwnd)
                self._user32.SetActiveWindow(target_hwnd)
                self._user32.SetFocus(target_hwnd)
            finally:
                if attached_target:
                    self._user32.AttachThreadInput(curr_tid, target_tid, False)
                if attached_fg:
                    self._user32.AttachThreadInput(curr_tid, fg_tid, False)

            time.sleep(0.1)
            if int(self._user32.GetForegroundWindow() or 0) != int(hwnd):
                # Fallback for Windows 11 background process foreground lock:
                # Minimize and immediately restore to grant window manager activation.
                SW_MINIMIZE = 6
                self._user32.ShowWindow(target_hwnd, SW_MINIMIZE)
                time.sleep(0.08)
                self._user32.ShowWindow(target_hwnd, SW_RESTORE)
                self._user32.SetForegroundWindow(target_hwnd)
                time.sleep(0.12)
            return True
        except Exception:
            return False

    def verify_foreground(
        self,
        expected_hwnd: Optional[int] = None,
        expected_pid: Optional[int] = None,
        expected_process: Optional[str] = None,
        expected_title: Optional[str] = None,
    ) -> bool:
        """
        Reads GetForegroundWindow() and confirms it matches the intended target window,
        including HWND existence, process ID, process name, or window title.
        """
        if not self._user32:
            return False
        active = self.get_active_window_state()
        if not active or not self.is_window_valid(active.hwnd):
            return False

        if expected_hwnd is not None and expected_hwnd > 0:
            if active.hwnd != expected_hwnd:
                return False

        if expected_pid is not None and expected_pid > 0:
            if active.pid != expected_pid:
                return False

        if expected_process:
            target_stem = expected_process.lower().strip()
            if target_stem.endswith(".exe"):
                target_stem = target_stem[:-4]
            active_stem = active.process_name.lower()
            if active_stem.endswith(".exe"):
                active_stem = active_stem[:-4]
            if target_stem not in active_stem and target_stem not in active.title.lower():
                return False

        if expected_title:
            t_needle = expected_title.lower().strip()
            if t_needle.endswith(".exe"):
                t_needle = t_needle[:-4]
            if t_needle not in active.title.lower() and t_needle not in active.process_name.lower():
                return False

        return True

    def wait_for_window_ready(
        self,
        target: str,
        timeout: float = 3.0,
        poll_interval: float = 0.1,
    ) -> Optional[WindowInfo]:
        """
        Waits for a window matching `target` (by process name or title) to exist and be visible.
        Checks EmergencyStop during wait.
        """
        stop = EmergencyStop.get_instance()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            stop.check()
            win = self.find_window_by_process(target) or self.find_window_by_title(target)
            if win and self.is_window_valid(win.hwnd):
                return win
            time.sleep(poll_interval)
        stop.check()
        return self.find_window_by_process(target) or self.find_window_by_title(target)

    def ensure_foreground_for_action(
        self,
        target: str,
        timeout: float = 2.5,
    ) -> ForegroundActivationResult:
        """
        Complete 8-step foreground enforcement protocol required before typing or clicking:
        1. Acquire desktop execution lock.
        2. Identify target HWND.
        3. Check window still exists (IsWindow).
        4. Validate associated process ID (GetWindowThreadProcessId).
        5. Request foreground activation (SetForegroundWindow).
        6. Wait for bounded period.
        7. Read GetForegroundWindow() and confirm it matches intended target.
        8. Only then allow the action; otherwise return FOCUS_NOT_CONFIRMED.
        Note: Caller should wrap action execution with acquire_desktop_lock / release_desktop_lock
        or use this method inside the lock context.
        """
        stop = EmergencyStop.get_instance()
        stop.check()

        win = self.wait_for_window_ready(target, timeout=min(timeout, 1.5))
        if not win:
            return ForegroundActivationResult(
                confirmed=False,
                error_code="FOCUS_NOT_CONFIRMED",
                message=f"Target window '{target}' not found.",
            )

        # Step 3: Check window still exists
        if not self.is_window_valid(win.hwnd):
            return ForegroundActivationResult(
                confirmed=False,
                hwnd=win.hwnd,
                error_code="FOCUS_NOT_CONFIRMED",
                message=f"Target window HWND {win.hwnd} closed or no longer exists.",
            )

        # Step 4: Validate associated process ID
        actual_pid = self.get_window_pid(win.hwnd)
        if actual_pid <= 0 or (win.pid > 0 and actual_pid != win.pid):
            return ForegroundActivationResult(
                confirmed=False,
                hwnd=win.hwnd,
                pid=actual_pid,
                error_code="FOCUS_NOT_CONFIRMED",
                message=f"Process ID validation failed for HWND {win.hwnd} (expected {win.pid}, got {actual_pid}).",
            )

        # Step 5 & 6 & 7: Request foreground activation, wait bounded period, verify GetForegroundWindow()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            stop.check()
            if not self.is_window_valid(win.hwnd):
                # Check if Windows 11 spawned a replacement main window for the same target app
                refreshed = self.find_window_by_process(target) or self.find_window_by_title(target)
                if refreshed and self.is_window_valid(refreshed.hwnd):
                    win = refreshed
                    actual_pid = self.get_window_pid(win.hwnd)
                else:
                    return ForegroundActivationResult(
                        confirmed=False,
                        hwnd=win.hwnd,
                        pid=actual_pid,
                        error_code="FOCUS_NOT_CONFIRMED",
                        message=f"Target window HWND {win.hwnd} closed during foreground wait.",
                    )

            self.request_foreground(win.hwnd)
            if self.verify_foreground(expected_hwnd=win.hwnd, expected_pid=actual_pid) or self.verify_foreground(
                expected_process=target, expected_title=target
            ):
                active = self.get_active_window_state() or win
                return ForegroundActivationResult(
                    confirmed=True,
                    hwnd=active.hwnd,
                    pid=active.pid,
                    process_name=active.process_name,
                    title=active.title,
                    error_code="",
                    message=f"Foreground confirmed for '{active.title}' (HWND={active.hwnd}, PID={active.pid}).",
                )
            time.sleep(0.1)

        active = self.get_active_window_state()
        fg_desc = f"'{active.title}' (HWND={active.hwnd}, proc={active.process_name})" if active else "None"
        return ForegroundActivationResult(
            confirmed=False,
            hwnd=win.hwnd,
            pid=actual_pid,
            process_name=win.process_name,
            title=win.title,
            error_code="FOCUS_NOT_CONFIRMED",
            message=f"Foreground activation failed for '{target}' (HWND={win.hwnd}). Active foreground window is {fg_desc}.",
        )

