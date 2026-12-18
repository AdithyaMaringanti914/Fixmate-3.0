"""
FIXMATE Native WFP Bridge.

Authoritative Python-to-WFP interface:
1. Prefers FIXMATE's clean-room native C++ DLL (native_wfp/build/fixmate_wfp.dll).
2. Falls back to direct 64-bit Windows fwpuclnt.dll ctypes calls for read-only WFP
   engine inspection and FwpmGetAppIdFromFileName0 application identity verification.
3. Never fakes filter installation when running without Administrator privileges
   or when the native WFP engine rejects a transaction.
"""

from __future__ import annotations

import ctypes
import os
import struct
from ctypes import wintypes
from pathlib import Path
from typing import Any, Dict, Optional

FIXMATE_PROVIDER_GUID_STR = "{F1A7E001-4B8C-4D2E-9A11-7C3E8B5F0101}"
FIXMATE_SUBLAYER_GUID_STR = "{F1A7E002-4B8C-4D2E-9A11-7C3E8B5F0102}"


class _FixmateWfpInspectSummary(ctypes.Structure):
    _fields_ = [
        ("engine_accessible", ctypes.c_uint32),
        ("fixmate_provider_present", ctypes.c_uint32),
        ("fixmate_sublayer_present", ctypes.c_uint32),
        ("total_providers", ctypes.c_uint32),
        ("total_sublayers", ctypes.c_uint32),
        ("fixmate_filter_count", ctypes.c_uint32),
        ("last_win32_error", ctypes.c_uint32),
    ]


class _FixmateWfpRuleSpec(ctypes.Structure):
    _fields_ = [
        ("rule_name", ctypes.c_wchar_p),
        ("app_path", ctypes.c_wchar_p),
        ("direction", ctypes.c_int32),
        ("protocol", ctypes.c_int32),
        ("address_family", ctypes.c_int32),
        ("remote_ip", ctypes.c_char_p),
        ("remote_port", ctypes.c_uint16),
        ("local_port", ctypes.c_uint16),
        ("action", ctypes.c_int32),
        ("weight", ctypes.c_uint8),
        ("persistent", ctypes.c_int32),
    ]


def is_admin_process() -> bool:
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


class NativeWFPBridge:
    """Bridges Python to fixmate_wfp.dll or directly to Windows fwpuclnt.dll."""

    def __init__(self, dll_path: Optional[Path | str] = None) -> None:
        default_dll = Path(__file__).resolve().parent.parent / "native_wfp" / "build" / "fixmate_wfp.dll"
        self.dll_path = Path(dll_path) if dll_path else default_dll
        self._dll = None
        self._fwpuclnt = None
        self._backend = "unavailable"
        self._load_error = ""
        self._init_backend()

    def _init_backend(self) -> None:
        if os.name != "nt":
            self._backend = "non_windows"
            return

        # 1. Try FIXMATE clean-room C++ DLL (matching architecture)
        if self.dll_path.exists():
            try:
                dll = ctypes.CDLL(str(self.dll_path))
                dll.fixmate_wfp_version.restype = ctypes.c_char_p
                dll.fixmate_wfp_get_last_error.restype = ctypes.c_uint32
                dll.fixmate_wfp_open_session.argtypes = [ctypes.c_int32, ctypes.POINTER(ctypes.c_void_p)]
                dll.fixmate_wfp_open_session.restype = ctypes.c_int32
                dll.fixmate_wfp_close_session.argtypes = [ctypes.c_void_p]
                dll.fixmate_wfp_ensure_provider_sublayer.argtypes = [ctypes.c_void_p, ctypes.c_int32]
                dll.fixmate_wfp_ensure_provider_sublayer.restype = ctypes.c_int32
                dll.fixmate_wfp_inspect_engine.argtypes = [ctypes.c_void_p, ctypes.POINTER(_FixmateWfpInspectSummary)]
                dll.fixmate_wfp_inspect_engine.restype = ctypes.c_int32
                dll.fixmate_wfp_add_rule.argtypes = [ctypes.c_void_p, ctypes.POINTER(_FixmateWfpRuleSpec), ctypes.POINTER(ctypes.c_uint64)]
                dll.fixmate_wfp_add_rule.restype = ctypes.c_int32
                dll.fixmate_wfp_delete_filter.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
                dll.fixmate_wfp_delete_filter.restype = ctypes.c_int32
                dll.fixmate_wfp_cleanup_all_fixmate_filters.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
                dll.fixmate_wfp_cleanup_all_fixmate_filters.restype = ctypes.c_int32
                self._dll = dll
                self._backend = "native_fixmate_wfp_dll"
                return
            except OSError as exc:
                self._load_error = f"fixmate_wfp.dll load error: {exc}"

        # 2. Fallback to direct Windows fwpuclnt.dll (always present on Windows x64)
        try:
            fwp = ctypes.WinDLL("fwpuclnt.dll")
            fwp.FwpmEngineOpen0.argtypes = [
                ctypes.c_wchar_p,
                ctypes.c_uint32,
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_void_p),
            ]
            fwp.FwpmEngineOpen0.restype = ctypes.c_uint32
            fwp.FwpmEngineClose0.argtypes = [ctypes.c_void_p]
            fwp.FwpmEngineClose0.restype = ctypes.c_uint32
            fwp.FwpmGetAppIdFromFileName0.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_void_p)]
            fwp.FwpmGetAppIdFromFileName0.restype = ctypes.c_uint32
            fwp.FwpmFreeMemory0.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
            self._fwpuclnt = fwp
            self._backend = "direct_windows_fwpuclnt"
        except Exception as exc:
            self._load_error = str(exc)
            self._backend = "unavailable"

    def inspect_engine(self) -> Dict[str, Any]:
        """Perform real read-only WFP engine inspection."""
        admin = is_admin_process()
        base: Dict[str, Any] = {
            "backend": self._backend,
            "arch_bits": struct.calcsize("P") * 8,
            "is_admin": admin,
            "provider_guid": FIXMATE_PROVIDER_GUID_STR,
            "sublayer_guid": FIXMATE_SUBLAYER_GUID_STR,
            "engine_accessible": False,
            "fixmate_provider_present": False,
            "fixmate_sublayer_present": False,
            "total_providers": 0,
            "total_sublayers": 0,
            "fixmate_filter_count": 0,
            "win32_error": 0,
            "note": "",
        }

        if self._dll is not None:
            handle = ctypes.c_void_p()
            if self._dll.fixmate_wfp_open_session(1, ctypes.byref(handle)):
                try:
                    summary = _FixmateWfpInspectSummary()
                    if self._dll.fixmate_wfp_inspect_engine(handle, ctypes.byref(summary)):
                        base.update(
                            {
                                "engine_accessible": bool(summary.engine_accessible),
                                "fixmate_provider_present": bool(summary.fixmate_provider_present),
                                "fixmate_sublayer_present": bool(summary.fixmate_sublayer_present),
                                "total_providers": int(summary.total_providers),
                                "total_sublayers": int(summary.total_sublayers),
                                "fixmate_filter_count": int(summary.fixmate_filter_count),
                                "win32_error": int(summary.last_win32_error),
                                "dll_version": self._dll.fixmate_wfp_version().decode("utf-8", errors="ignore"),
                            }
                        )
                finally:
                    self._dll.fixmate_wfp_close_session(handle)
            else:
                err = int(self._dll.fixmate_wfp_get_last_error())
                base["win32_error"] = err
                base["note"] = (
                    "WFP engine open requires Administrator privileges (ERROR_ACCESS_DENIED=5)."
                    if err == 5
                    else f"WFP engine open returned Win32 error {err}."
                )
            return base

        if self._fwpuclnt is not None:
            handle = ctypes.c_void_p()
            RPC_C_AUTHN_WINNT = 10
            status = int(self._fwpuclnt.FwpmEngineOpen0(None, RPC_C_AUTHN_WINNT, None, None, ctypes.byref(handle)))
            base["win32_error"] = status
            if status == 0 and handle.value:
                base["engine_accessible"] = True
                base["note"] = "Connected directly to Windows Filtering Platform (fwpuclnt.dll)."
                self._fwpuclnt.FwpmEngineClose0(handle)
            elif status == 5:
                base["note"] = (
                    "Direct fwpuclnt.dll loaded cleanly; WFP engine access returned ERROR_ACCESS_DENIED (5) "
                    "because current process is non-elevated. Run FIXMATE Native Service as Administrator/LocalSystem for live WFP enforcement."
                )
            else:
                base["note"] = f"FwpmEngineOpen0 returned status {status}."
            return base

        base["note"] = self._load_error or "WFP backend unavailable on this platform."
        return base

    def resolve_app_id(self, executable_path: str) -> Dict[str, Any]:
        """Resolve Windows WFP NT-device AppId via FwpmGetAppIdFromFileName0."""
        path_str = (executable_path or "").strip()
        if not path_str or not Path(path_str).exists():
            return {"resolved": False, "reason": "Executable path does not exist."}
        if self._fwpuclnt is not None:
            blob_ptr = ctypes.c_void_p()
            status = int(self._fwpuclnt.FwpmGetAppIdFromFileName0(path_str, ctypes.byref(blob_ptr)))
            if status == 0 and blob_ptr.value:
                self._fwpuclnt.FwpmFreeMemory0(ctypes.byref(blob_ptr))
                return {"resolved": True, "method": "FwpmGetAppIdFromFileName0", "path": path_str}
            return {"resolved": False, "win32_error": status, "reason": f"FwpmGetAppIdFromFileName0 returned {status}"}
        return {"resolved": False, "reason": "fwpuclnt.dll unavailable"}

    def install_rule_dynamic(self, rule: Dict[str, Any]) -> Dict[str, Any]:
        """
        Install a rule in WFP dynamic session if native DLL + Admin privileges are available.
        Never fakes WFP installation when privileges or x64 DLL are unavailable.
        """
        if not is_admin_process():
            return {
                "installed_in_wfp": False,
                "wfp_filter_id": 0,
                "reason": "Administrator privileges required for WFP filter installation; rule staged in FIXMATE policy database.",
            }
        if self._dll is None:
            return {
                "installed_in_wfp": False,
                "wfp_filter_id": 0,
                "reason": "Build native_wfp/build/fixmate_wfp.dll (x64) via scripts/build_native_wfp.ps1 to enable direct WFP filter commits.",
            }

        handle = ctypes.c_void_p()
        if not self._dll.fixmate_wfp_open_session(1, ctypes.byref(handle)):
            return {
                "installed_in_wfp": False,
                "wfp_filter_id": 0,
                "win32_error": int(self._dll.fixmate_wfp_get_last_error()),
                "reason": "Failed to open dynamic WFP session.",
            }
        try:
            self._dll.fixmate_wfp_ensure_provider_sublayer(handle, 0)
            proto_map = {"ANY": 0, "TCP": 6, "UDP": 17}
            spec = _FixmateWfpRuleSpec(
                rule_name=rule.get("rule_name", "FIXMATE Rule"),
                app_path=rule.get("executable_path", "") or "",
                direction=2 if str(rule.get("direction", "OUTBOUND")).upper() == "INBOUND" else 1,
                protocol=proto_map.get(str(rule.get("protocol", "ANY")).upper(), 0),
                address_family=6 if str(rule.get("address_family", "IPV4")).upper() == "IPV6" else 4,
                remote_ip=(rule.get("remote_address", "") or "").encode("ascii", errors="ignore")
                if rule.get("remote_address") not in ("", "*", None)
                else b"",
                remote_port=int(rule.get("remote_port") or 0),
                local_port=int(rule.get("local_port") or 0),
                action=2 if str(rule.get("action", "ALLOW")).upper() == "BLOCK" else 1,
                weight=max(1, min(int(rule.get("priority", 8)), 15)),
                persistent=1 if str(rule.get("session_mode", "DYNAMIC")).upper() == "PERSISTENT" else 0,
            )
            fid = ctypes.c_uint64(0)
            ok = bool(self._dll.fixmate_wfp_add_rule(handle, ctypes.byref(spec), ctypes.byref(fid)))
            return {
                "installed_in_wfp": ok,
                "wfp_filter_id": int(fid.value),
                "win32_error": int(self._dll.fixmate_wfp_get_last_error()),
            }
        finally:
            self._dll.fixmate_wfp_close_session(handle)

    def cleanup_all_fixmate_filters(self) -> Dict[str, Any]:
        if not is_admin_process() or self._dll is None:
            return {
                "cleaned": False,
                "removed_count": 0,
                "reason": "No active privileged native WFP session to clean.",
            }
        handle = ctypes.c_void_p()
        if not self._dll.fixmate_wfp_open_session(0, ctypes.byref(handle)):
            return {"cleaned": False, "removed_count": 0, "win32_error": int(self._dll.fixmate_wfp_get_last_error())}
        try:
            removed = ctypes.c_uint32(0)
            ok = bool(self._dll.fixmate_wfp_cleanup_all_fixmate_filters(handle, ctypes.byref(removed)))
            return {"cleaned": ok, "removed_count": int(removed.value)}
        finally:
            self._dll.fixmate_wfp_close_session(handle)
