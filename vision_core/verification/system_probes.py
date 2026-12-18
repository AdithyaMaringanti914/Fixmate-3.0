"""
Deterministic System Probes for FixMate AI.
Queries ground-truth Windows OS state (Services, Registry, Network, DNS, Files, Processes, Windows)
without trusting synthetic outputs or command exit codes.
"""
import os
import sys
import time
import socket
import hashlib
import subprocess
from typing import Dict, List, Any, Optional, Tuple

try:
    import winreg
except ImportError:
    winreg = None  # Non-Windows fallback for testing


class SystemProbes:
    """
    Direct, deterministic OS query layer for true state verification.
    """

    @staticmethod
    def query_service_status(service_name: str) -> Tuple[Optional[str], Optional[str]]:
        """
        Queries actual Windows Service Manager for the status of a service.
        Returns:
            (status_string, error_string)
            status_string is one of: "RUNNING", "STOPPED", "START_PENDING", "STOP_PENDING", "NOT_FOUND"
        """
        if not service_name or not isinstance(service_name, str):
            return None, "Empty service name"

        clean_name = service_name.strip()
        # On Windows, query sc.exe or PowerShell Get-Service safely
        try:
            # sc query <service_name>
            proc = subprocess.run(
                ["sc", "query", clean_name],
                capture_output=True,
                text=True,
                timeout=5,
                shell=False
            )
            stdout = proc.stdout.upper()
            stderr = proc.stderr.upper()

            if "1060" in stdout or "DOES NOT EXIST" in stdout:
                return "NOT_FOUND", None

            if "STATE" in stdout:
                if "RUNNING" in stdout:
                    return "RUNNING", None
                elif "STOPPED" in stdout:
                    return "STOPPED", None
                elif "START_PENDING" in stdout:
                    return "START_PENDING", None
                elif "STOP_PENDING" in stdout:
                    return "STOP_PENDING", None

            if proc.returncode != 0:
                return None, proc.stderr.strip() or f"sc query exited with code {proc.returncode}"

            return "UNKNOWN", None
        except Exception as e:
            return None, str(e)

    @staticmethod
    def query_network_adapter(adapter_name: Optional[str] = None) -> Tuple[bool, Dict[str, Any], Optional[str]]:
        """
        Queries physical/virtual network adapters for their operational status.
        Returns (has_up, adapter_details, error_message).
        """
        try:
            import psutil
            stats = psutil.net_if_stats()
            addrs = psutil.net_if_addrs()

            adapter_info = {}
            has_up = False

            for name, stat in stats.items():
                if name.lower().startswith("loopback"):
                    continue
                is_up = stat.isup
                speed = stat.speed
                ip_list = []
                if name in addrs:
                    for addr in addrs[name]:
                        if addr.family == socket.AF_INET:
                            ip_list.append(addr.address)

                adapter_info[name] = {
                    "is_up": is_up,
                    "speed": speed,
                    "ips": ip_list
                }
                if is_up:
                    has_up = True

            if adapter_name:
                matched = {k: v for k, v in adapter_info.items() if adapter_name.lower() in k.lower()}
                if not matched:
                    return False, {}, f"Adapter '{adapter_name}' not found"
                target_up = any(v["is_up"] for v in matched.values())
                return target_up, matched, None

            return has_up, adapter_info, None
        except Exception as e:
            return False, {}, str(e)

    @staticmethod
    def query_dns_resolution(host: str = "google.com", timeout: float = 2.0) -> Tuple[bool, Optional[str], Optional[str]]:
        """
        Tests true DNS resolution against a designated host.
        Returns (success, resolved_ip, error_message).
        """
        if not host:
            return False, None, "No host provided for DNS check"
        try:
            orig_timeout = socket.getdefaulttimeout()
            socket.setdefaulttimeout(timeout)
            try:
                ip = socket.gethostbyname(host)
                return True, ip, None
            finally:
                socket.setdefaulttimeout(orig_timeout)
        except Exception as e:
            return False, None, str(e)

    @staticmethod
    def query_registry_value(
        root_key_name: str,
        subkey_path: str,
        value_name: str
    ) -> Tuple[bool, Any, Optional[int], Optional[str]]:
        """
        Queries actual Windows Registry for key existence and value.
        Returns (found, value_data, value_type, error_message).
        """
        if winreg is None:
            return False, None, None, "winreg module not available on this platform"

        root_keys = {
            "HKEY_CURRENT_USER": winreg.HKEY_CURRENT_USER,
            "HKCU": winreg.HKEY_CURRENT_USER,
            "HKEY_LOCAL_MACHINE": winreg.HKEY_LOCAL_MACHINE,
            "HKLM": winreg.HKEY_LOCAL_MACHINE,
            "HKEY_CLASSES_ROOT": winreg.HKEY_CLASSES_ROOT,
            "HKCR": winreg.HKEY_CLASSES_ROOT,
        }

        root_hkey = root_keys.get(root_key_name.upper())
        if root_hkey is None:
            return False, None, None, f"Unsupported root key: '{root_key_name}'"

        try:
            with winreg.OpenKey(root_hkey, subkey_path, 0, winreg.KEY_READ) as key:
                data, val_type = winreg.QueryValueEx(key, value_name)
                return True, data, val_type, None
        except FileNotFoundError:
            return False, None, None, "Registry key or value does not exist"
        except Exception as e:
            return False, None, None, str(e)

    @staticmethod
    def query_file_state(
        file_path: str,
        expected_hash: Optional[str] = None
    ) -> Tuple[bool, Dict[str, Any], Optional[str]]:
        """
        Queries exact filesystem path for existence, metadata, and hash integrity.
        Returns (valid, metadata_dict, error_message).
        """
        if not file_path:
            return False, {}, "No file path provided"

        expanded_path = os.path.expandvars(os.path.expanduser(file_path))
        if not os.path.exists(expanded_path):
            return False, {"exists": False, "path": expanded_path}, f"File '{expanded_path}' does not exist"

        try:
            st = os.stat(expanded_path)
            meta = {
                "exists": True,
                "path": expanded_path,
                "size_bytes": st.st_size,
                "mtime": st.st_mtime,
                "is_file": os.path.isfile(expanded_path),
                "is_dir": os.path.isdir(expanded_path)
            }

            if expected_hash and os.path.isfile(expanded_path):
                hasher = hashlib.sha256()
                with open(expanded_path, "rb") as f:
                    while chunk := f.read(65536):
                        hasher.update(chunk)
                computed_hash = hasher.hexdigest().lower()
                meta["sha256"] = computed_hash
                if computed_hash != expected_hash.lower().strip():
                    return False, meta, f"SHA-256 hash mismatch: expected {expected_hash}, got {computed_hash}"

            return True, meta, None
        except Exception as e:
            return False, {"path": expanded_path}, str(e)

    @staticmethod
    def query_window_titles() -> List[str]:
        """
        Reliably queries visible top-level window titles using ctypes user32 on Windows.
        """
        if os.name != "nt":
            return []

        import ctypes
        titles: List[str] = []
        user32 = ctypes.windll.user32

        def enum_windows_callback(hwnd, extra):
            if user32.IsWindowVisible(hwnd):
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buffer = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buffer, length + 1)
                    val = buffer.value.strip()
                    if val:
                        titles.append(val)
            return True

        try:
            enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(enum_windows_callback)
            user32.EnumWindows(enum_proc, 0)
        except Exception:
            pass

        return titles

    @staticmethod
    def query_foreground_window_title() -> Optional[str]:
        """
        Retrieves the exact window title of the current foreground window.
        """
        if os.name != "nt":
            return None

        import ctypes
        user32 = ctypes.windll.user32
        try:
            hwnd = user32.GetForegroundWindow()
            if hwnd:
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buffer = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buffer, length + 1)
                    return buffer.value.strip() or None
        except Exception:
            pass
        return None

