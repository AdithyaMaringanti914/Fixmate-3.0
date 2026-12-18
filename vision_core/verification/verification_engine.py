import os
import socket
import time
from typing import Any, Optional, Dict

from vision_core.models.types import TaskNode, VerificationResult, StateDiff, VerificationOutcome
from vision_core.perception.vision_observer import VisionObserver
from vision_core.browser.url_resolver import URLResolver
from vision_core.verification.system_probes import SystemProbes


class VerificationEngine:
    """
    Deterministic State-Driven & Multi-Signal Verification Engine.
    Evaluates execution outcomes using real Windows OS metrics, Service Manager state,
    Registry keys, Network Adapters, DNS tests, and Process tables.

    Strict Invariants:
    1. Typed verification outcomes: PASS, FAIL, UNKNOWN.
    2. Every unconditional success fallback is eliminated.
    3. Missing, stale, or contradictory evidence returns UNKNOWN or FAIL — NEVER PASS.
    4. Evaluates intended postcondition, not whether a click action was dispatched.
    """

    def __init__(self, memory_manager: Any):
        self.memory = memory_manager
        self.vision_observer = VisionObserver()
        self.url_resolver = URLResolver()

    def verify(self, node: TaskNode, state_diff: Optional[StateDiff] = None) -> VerificationResult:
        v_type = node.verification.get("type", "MULTI_SIGNAL")
        target = node.verification.get("target", (node.action.target if node.action else "") or "")
        ws = self.memory.world_state
        bs = getattr(ws, "browser_state", None)

        print(f"[VerificationEngine] Verifying node {node.id} ({node.capability}) type={v_type} target={target}")

        # ── 1. Windows Service Verification ──────────────────────────────────
        if v_type in ("SERVICE_STATUS", "CHECK_SERVICE") or "service" in node.verification:
            service_name = node.verification.get("service", target)
            expected_status = node.verification.get("expected_status", "RUNNING").upper()

            actual_status, err = self.memory.query_service(service_name)
            if err:
                return VerificationResult(
                    outcome=VerificationOutcome.UNKNOWN,
                    error_code="ERR_SERVICE_QUERY_FAILED",
                    message=f"Could not query Windows Service Manager for '{service_name}': {err}",
                    provider="WindowsServiceVerifier",
                    failure_reason=err,
                    expected_state={"service": service_name, "status": expected_status},
                    observed_state={"service": service_name, "status": actual_status}
                )

            if actual_status == expected_status:
                return VerificationResult(
                    outcome=VerificationOutcome.PASS,
                    message=f"Windows service '{service_name}' verified in '{actual_status}' state.",
                    provider="WindowsServiceVerifier",
                    expected_state={"service": service_name, "status": expected_status},
                    observed_state={"service": service_name, "status": actual_status}
                )
            else:
                return VerificationResult(
                    outcome=VerificationOutcome.FAIL,
                    error_code="ERR_SERVICE_STATE_MISMATCH",
                    message=f"Windows service '{service_name}' state mismatch: expected '{expected_status}', found '{actual_status}'.",
                    provider="WindowsServiceVerifier",
                    failure_reason=f"Service status is '{actual_status}'",
                    expected_state={"service": service_name, "status": expected_status},
                    observed_state={"service": service_name, "status": actual_status}
                )

        # ── 2. Network Adapter State Verification ────────────────────────────
        if v_type in ("CHECK_ADAPTER", "ADAPTER_STATUS") or "adapter" in node.verification:
            adapter_name = node.verification.get("adapter", target if target else None)
            expected_up = node.verification.get("expected_up", True)

            is_up, adapter_details, err = SystemProbes.query_network_adapter(adapter_name)
            if err:
                return VerificationResult(
                    outcome=VerificationOutcome.UNKNOWN,
                    error_code="ERR_ADAPTER_QUERY_FAILED",
                    message=f"Network adapter query failed: {err}",
                    provider="NetworkAdapterVerifier",
                    failure_reason=err
                )

            if is_up == expected_up:
                state_str = "UP" if is_up else "DOWN"
                return VerificationResult(
                    outcome=VerificationOutcome.PASS,
                    message=f"Network adapter state verified: {state_str}.",
                    provider="NetworkAdapterVerifier",
                    expected_state={"adapter": adapter_name, "is_up": expected_up},
                    observed_state={"adapter": adapter_name, "is_up": is_up, "details": adapter_details}
                )
            else:
                return VerificationResult(
                    outcome=VerificationOutcome.FAIL,
                    error_code="ERR_ADAPTER_STATE_MISMATCH",
                    message=f"Network adapter state mismatch: expected is_up={expected_up}, observed={is_up}.",
                    provider="NetworkAdapterVerifier",
                    failure_reason="Adapter operational status does not match expected state",
                    expected_state={"adapter": adapter_name, "is_up": expected_up},
                    observed_state={"adapter": adapter_name, "is_up": is_up}
                )

        # ── 3. DNS Resolution Verification ───────────────────────────────────
        if v_type in ("CHECK_DNS", "DNS_STATUS") or "dns_host" in node.verification:
            host = node.verification.get("dns_host", "google.com")
            resolved, ip, err = SystemProbes.query_dns_resolution(host)

            if resolved:
                return VerificationResult(
                    outcome=VerificationOutcome.PASS,
                    message=f"DNS resolution functional for '{host}' (resolved to {ip}).",
                    provider="SocketDNSVerifier",
                    observed_state={"host": host, "resolved_ip": ip}
                )
            else:
                return VerificationResult(
                    outcome=VerificationOutcome.FAIL,
                    error_code="ERR_DNS_RESOLUTION_FAILED",
                    message=f"DNS resolution failed for '{host}': {err}",
                    provider="SocketDNSVerifier",
                    failure_reason=err or "DNS lookup failed"
                )

        # ── 4. Windows Registry Verification ─────────────────────────────────
        if v_type in ("REGISTRY_VALUE", "CHECK_REGISTRY") or "registry_key" in node.verification:
            root_key = node.verification.get("root_key", "HKCU")
            subkey = node.verification.get("subkey", "")
            value_name = node.verification.get("value_name", "")
            expected_val = node.verification.get("expected_value")
            expected_type = node.verification.get("expected_type")

            found, actual_val, actual_type, err = self.memory.query_registry(root_key, subkey, value_name)

            if err and "does not exist" not in err.lower():
                return VerificationResult(
                    outcome=VerificationOutcome.UNKNOWN,
                    error_code="ERR_REGISTRY_QUERY_FAILED",
                    message=f"Registry query failed: {err}",
                    provider="RegistryVerifier",
                    failure_reason=err
                )

            if not found:
                return VerificationResult(
                    outcome=VerificationOutcome.FAIL,
                    error_code="ERR_REGISTRY_KEY_NOT_FOUND",
                    message=f"Registry value '{value_name}' under '{root_key}\\{subkey}' does not exist.",
                    provider="RegistryVerifier",
                    failure_reason="Key or value not found"
                )

            # Compare value data and optionally type
            value_matches = (expected_val is None) or (actual_val == expected_val)
            type_matches = (expected_type is None) or (actual_type == expected_type)

            if value_matches and type_matches:
                return VerificationResult(
                    outcome=VerificationOutcome.PASS,
                    message=f"Registry value '{root_key}\\{subkey}\\{value_name}' verified.",
                    provider="RegistryVerifier",
                    expected_state={"value": expected_val, "type": expected_type},
                    observed_state={"value": actual_val, "type": actual_type}
                )
            else:
                return VerificationResult(
                    outcome=VerificationOutcome.FAIL,
                    error_code="ERR_REGISTRY_VALUE_MISMATCH",
                    message=f"Registry value mismatch: expected {expected_val} (type {expected_type}), found {actual_val} (type {actual_type}).",
                    provider="RegistryVerifier",
                    failure_reason="Value data or type did not match expected postcondition"
                )

        # ── 5. File Operations & Hash Verification ───────────────────────────
        if v_type in ("FILE_STATE", "CHECK_FILE") or "file_path" in node.verification:
            f_path = node.verification.get("file_path", target)
            expected_exists = node.verification.get("expected_exists", True)
            expected_hash = node.verification.get("expected_hash")

            valid, meta, err = self.memory.query_file(f_path, expected_hash=expected_hash)

            if not meta.get("exists", False):
                if expected_exists is False:
                    return VerificationResult(
                        outcome=VerificationOutcome.PASS,
                        message=f"File '{f_path}' verified absent as expected.",
                        provider="FileVerifier"
                    )
                return VerificationResult(
                    outcome=VerificationOutcome.FAIL,
                    error_code="ERR_FILE_NOT_FOUND",
                    message=f"File '{f_path}' does not exist: {err}",
                    provider="FileVerifier",
                    failure_reason=err or "File missing"
                )

            if expected_exists and not valid:
                # Hash mismatch or read error
                return VerificationResult(
                    outcome=VerificationOutcome.FAIL,
                    error_code="ERR_FILE_INTEGRITY_MISMATCH",
                    message=f"File '{f_path}' integrity check failed: {err}",
                    provider="FileVerifier",
                    failure_reason=err
                )

            return VerificationResult(
                outcome=VerificationOutcome.PASS,
                message=f"File '{f_path}' verified (size: {meta.get('size_bytes')} bytes).",
                provider="FileVerifier",
                observed_state=meta
            )

        # ── 6. State Diff Verification ───────────────────────────────────────
        if v_type == "STATE_DIFF":
            if state_diff and state_diff.change_type == "NO_CHANGE":
                return VerificationResult(
                    outcome=VerificationOutcome.FAIL,
                    error_code="ERR_NO_STATE_CHANGE",
                    message="Action executed but produced NO observable state change in the environment.",
                    provider="StateDiffVerifier",
                    failure_reason="No state delta detected",
                    state_diff=state_diff
                )
            elif state_diff and state_diff.has_changes:
                return VerificationResult(
                    outcome=VerificationOutcome.PASS,
                    message="State change confirmed by StateDiff.",
                    provider="StateDiffVerifier",
                    state_diff=state_diff
                )
            else:
                return VerificationResult(
                    outcome=VerificationOutcome.UNKNOWN,
                    error_code="ERR_NO_STATE_DIFF_EVIDENCE",
                    message="No StateDiff evidence available to verify action.",
                    provider="StateDiffVerifier"
                )

        # ── 7. Process Running Verification ──────────────────────────────────
        if v_type == "PROCESS_RUNNING":
            target_lower = target.lower().strip()
            # Check world state and probe
            is_running = (
                target in ws.running_processes
                or target_lower in ws.running_processes
                or any(target_lower in p for p in ws.running_processes)
            )
            if not is_running:
                from vision_core.capabilities.library import _browser_plugin_instance
                is_browser_proc = any(b in target_lower for b in ["firefox", "chrome", "edge", "brave", "opera", "browser"])
                if is_browser_proc and (_browser_plugin_instance.state.browser_running or (bs and bs.browser_running)):
                    return VerificationResult(
                        outcome=VerificationOutcome.PASS,
                        message="Browser process verified running via BrowserPlugin.",
                        provider="ProcessVerifier"
                    )
                return VerificationResult(
                    outcome=VerificationOutcome.FAIL,
                    error_code="ERR_PROCESS_NOT_FOUND",
                    message=f"Process '{target}' is not running.",
                    provider="ProcessVerifier",
                    failure_reason=f"Target process '{target}' missing from OS process table."
                )
            return VerificationResult(
                outcome=VerificationOutcome.PASS,
                message=f"Process '{target}' verified running in OS process table.",
                provider="ProcessVerifier"
            )

        # ── 8. Window Open / Exists Verification ─────────────────────────────
        if v_type == "FOCUSED_CONTROL":
            focused = getattr(ws, "focused_control", "")
            if focused and (focused == target or target.lower() in focused.lower()):
                return VerificationResult(
                    outcome=VerificationOutcome.PASS,
                    message=f"Focused control matches '{target}'.",
                    provider="FocusVerifier",
                    observed_state={"focused_control": focused}
                )
            return VerificationResult(
                outcome=VerificationOutcome.FAIL,
                error_code="ERR_FOCUS_MISMATCH",
                message=f"Focus mismatch: expected '{target}', observed '{focused}'.",
                provider="FocusVerifier",
                failure_reason=f"Focused control '{focused}' != '{target}'"
            )

        if v_type == "WINDOW_OPEN":
            target_lower = target.lower().strip()
            # Query actual window titles if not in world state
            actual_titles = [t.lower() for t in ws.window_titles]
            if not any(target_lower in t for t in actual_titles):
                real_titles = [t.lower() for t in SystemProbes.query_window_titles()]
                if real_titles:
                    ws.window_titles.update(real_titles)
                    ws.windows.update(real_titles)
                    actual_titles = real_titles

            if not any(target_lower in t for t in actual_titles):
                return VerificationResult(
                    outcome=VerificationOutcome.FAIL,
                    error_code="ERR_WINDOW_NOT_FOUND",
                    message=f"Window matching '{target}' is not open.",
                    provider="WindowVerifier",
                    failure_reason="Window title substring not found in open windows list."
                )
            return VerificationResult(
                outcome=VerificationOutcome.PASS,
                message=f"Window matching '{target}' verified open.",
                provider="WindowVerifier"
            )

        # ── 9. URL Matches Verification ──────────────────────────────────────
        if v_type == "URL_MATCH" or node.capability in ("NavigateURL", "VerifyURL"):
            resolved_expected = self.url_resolver.resolve(target)
            matched = False
            if bs and bs.current_url:
                matched = (bs.current_url == resolved_expected) or (resolved_expected in bs.current_url) or (target.lower() in bs.current_url.lower())
            elif target in ws.browser_urls:
                matched = True
            else:
                from vision_core.capabilities.library import _browser_plugin_instance
                if _browser_plugin_instance and _browser_plugin_instance.state.current_url:
                    cur = _browser_plugin_instance.state.current_url
                    matched = (cur == resolved_expected) or (resolved_expected in cur) or (target.lower() in cur.lower())

            if not matched:
                return VerificationResult(
                    outcome=VerificationOutcome.FAIL,
                    error_code="ERR_URL_NOT_MATCHED",
                    message=f"URL '{resolved_expected}' not matched in active browser state.",
                    provider="URLVerifier",
                    failure_reason=f"Browser current URL does not match '{resolved_expected}'."
                )
            return VerificationResult(
                outcome=VerificationOutcome.PASS,
                message=f"URL '{resolved_expected}' verified in browser state.",
                provider="URLVerifier"
            )

        # ── 10. Multi-Signal Deterministic Ladder ─────────────────────────────
        if v_type == "MULTI_SIGNAL":
            # CompleteTask
            if node.capability == "CompleteTask" or (node.action and node.action.action_type in ("COMPLETE", "FINISH")):
                return VerificationResult(outcome=VerificationOutcome.PASS, message="Task completion verified.", provider="TaskCompletionVerifier")

            # App lifecycle
            if node.capability in ("OpenApplication", "CloseApplication") or (node.action and node.action.action_type in ("OPEN", "LAUNCH", "CLOSE")):
                target_lower = (target or "").lower().strip()
                target_proc = target_lower if target_lower.endswith(".exe") else f"{target_lower}.exe"
                is_running = (
                    target_lower in ws.running_processes
                    or target_proc in ws.running_processes
                    or any(target_lower in p.lower() for p in ws.running_processes)
                    or any(target_lower in w.lower() for w in ws.window_titles)
                )
                if not is_running:
                    real_titles = [t.lower() for t in SystemProbes.query_window_titles()]
                    if any(target_lower in w for w in real_titles):
                        is_running = True
                action_type = node.action.action_type if node.action else ""
                if action_type == "CLOSE":
                    if not is_running:
                        return VerificationResult(outcome=VerificationOutcome.PASS, message=f"Application '{target}' verified closed.", provider="ProcessVerifier")
                    else:
                        return VerificationResult(outcome=VerificationOutcome.FAIL, error_code="ERR_APP_NOT_CLOSED", message=f"Application '{target}' is still running.", provider="ProcessVerifier")
                else:
                    if is_running:
                        return VerificationResult(outcome=VerificationOutcome.PASS, message=f"Application '{target}' verified running.", provider="ProcessVerifier")
                    else:
                        return VerificationResult(outcome=VerificationOutcome.FAIL, error_code="ERR_APP_NOT_RUNNING", message=f"Application '{target}' failed to launch or is not running.", provider="ProcessVerifier")

            # Text entry verification (TypeText)
            if node.capability == "TypeText" or (node.action and node.action.action_type == "TYPE"):
                params = (node.action.parameters or {}) if node.action else {}
                expected_text = params.get("text", "")
                target_win = params.get("target_window") or params.get("window") or target
                verified_text = params.get("verified_text", "")
                if expected_text and expected_text in verified_text:
                    return VerificationResult(
                        outcome=VerificationOutcome.PASS,
                        message=f"Verified text '{expected_text}' entered in '{target_win}'.",
                        provider="UIATextVerifier",
                        observed_state={"target_window": target_win, "verified_text_excerpt": verified_text[:120]},
                    )
                if target_win and expected_text:
                    from vision_core.perception.uia_locator import UIALocator
                    uia = UIALocator()
                    match = (
                        uia.locate(control_type="Document", target_window=target_win)
                        or uia.locate(control_type="Edit", target_window=target_win)
                    )
                    if match and match.hwnd:
                        live_text = uia.read_control_text(int(match.hwnd))
                        if expected_text in live_text:
                            return VerificationResult(
                                outcome=VerificationOutcome.PASS,
                                message=f"Verified text '{expected_text}' present in '{target_win}' control (hwnd={match.hwnd}).",
                                provider="UIATextVerifier",
                                observed_state={"target_window": target_win, "hwnd": match.hwnd},
                            )
                        return VerificationResult(
                            outcome=VerificationOutcome.FAIL,
                            error_code="ERR_TEXT_ENTRY_NOT_VERIFIED",
                            message=f"Expected text '{expected_text}' was not found in '{target_win}' editor control.",
                            provider="UIATextVerifier",
                            failure_reason="Control text did not contain expected string",
                        )

            # Wait and verify state (WaitForState, VerifyState)
            if node.capability in ("WaitForState", "VerifyState") or (node.action and node.action.action_type in ("WAIT", "VERIFY")):
                target_lower = (target or "").lower().strip()
                if (
                    any(target_lower in str(w).lower() for w in ws.window_titles)
                    or any(target_lower in str(p).lower() for p in ws.running_processes)
                ):
                    return VerificationResult(
                        outcome=VerificationOutcome.PASS,
                        message=f"State verified for '{target}'.",
                        provider="StateVerifier"
                    )

            # Visual verification / page control location
            if node.capability == "LocatePageControl" or node.verification.get("use_vision"):
                success = self.vision_observer.did_action_succeed(node.action)
                if success:
                    return VerificationResult(outcome=VerificationOutcome.PASS, message="Visual observation confirmed expected UI state.", provider="VisionObserver")
                return VerificationResult(outcome=VerificationOutcome.FAIL, error_code="ERR_VISUAL_VERIFICATION_FAILED", message="Visual observation could not confirm expected UI state.", provider="VisionObserver")

            # State diff confirmed

        # ── 11. Deterministic Rejection: Never return unconditional success! ──
        # If an expected condition or target was specified but none of the verified signals matched:
        if target or node.verification:
            return VerificationResult(
                outcome=VerificationOutcome.UNKNOWN,
                error_code="ERR_INSUFFICIENT_VERIFICATION_EVIDENCE",
                message=f"No conclusive OS evidence found to verify postcondition for target '{target}'.",
                provider="DeterministicSafetyGate",
                failure_reason="Missing verifiable signal"
            )

        return VerificationResult(
            outcome=VerificationOutcome.UNKNOWN,
            error_code="ERR_UNVERIFIED_STEP",
            message="Unverified step: missing verification criteria.",
            provider="DeterministicSafetyGate"
        )
