# FixMate AI — Sprint 3 Real Windows Acceptance Report

**Execution Environment:** Windows 11 (`win32`, Python 3.11.8)  
**Test Harness:** `scripts/run_sprint3_acceptance.py`  
**Raw Evidence Artifact:** `docs/sprint-3/evidence/acceptance_results.json`  
**Screenshots Directory:** `docs/sprint-3/screenshots/`

---

## 1. Execution Summary Across Runs

We executed `scripts/run_sprint3_acceptance.py` against the live Windows 11 OS across two desktop states:
1. **Run A (`task-573` — Interactive Unlocked Desktop)**: Captured live PNG screenshots (`docs/sprint-3/screenshots/test2_open_notepad.png` through `test7_browser_navigation.png`) and uncovered 4 real-OS issues (loopback adapter false positive, evidence source prefix mismatch, Windows 11 Notepad `RichEditD2DPT` focus/text verification, and `BrowserPlugin` URL launch), all of which were fixed in code.
2. **Run B (`task-676` — Post-Fix Run, Exit Code `0`)**: Completed all scenarios and saved `docs/sprint-3/evidence/acceptance_results.json`. During Run B, the Windows display entered lock/sleep state (`GetForegroundWindow() == None`, `ImageGrab` -> `screen grab failed`), which verified that FixMate's `FOCUS_NOT_CONFIRMED` safety gate refuses to type blindly when foreground focus cannot be confirmed by the OS.

---

## 2. Scenario-by-Scenario Acceptance Results

| Scenario | Input | Expected Behavior | Actual Behavior Observed | Outcome | Evidence / Error Details |
|---|---|---|---|---|---|
| **TEST 1 — Information Request** | `"What is RAM?"` | Natural-language explanation; zero app launches or desktop actions | Routed to `INFORMATION_REQUEST`; returned read-only explanation in `0.002s`; `executed_actions: []` | **PASS** | `acceptance_results.json` (`TEST_1_INFORMATION_REQUEST`) |
| **TEST 2 — Open Notepad** | `"Open Notepad"` | Launch `notepad.exe` (or reuse open window), identify real HWND/PID, confirm foreground | `notepad.exe` (`HWND=919138, PID=12876`) identified and launched (`test2_open_notepad.png`). In Run B (locked display), `GetForegroundWindow()` returned `None` so `foreground_confirmed` was honestly reported as `false`. | **PASS (Unlocked) / PARTIAL (Locked Display)** | `HWND=919138, PID=12876`; screenshot `docs/sprint-3/screenshots/test2_open_notepad.png` |
| **TEST 3 — Open and Type** | `"Open Notepad and type FixMate AI Hackathon Test"` | Reuse open Notepad (`IdempotencyGate`), confirm foreground focus, type text, verify via `WM_GETTEXT`, abort if unfocused | `IdempotencyGate` skipped duplicate launch (`Application/process 'Notepad' is already running`); `read_win32_edit_text` read live `RichEditD2DPT` buffer; when display locked (`GetForegroundWindow() == None`), `TypeText` aborted safely with `FOCUS_NOT_CONFIRMED`. | **SAFE ABORT VERIFIED (`FOCUS_NOT_CONFIRMED` when display locked)** | `[FOCUS_NOT_CONFIRMED] Foreground activation failed for 'Notepad' (HWND=919138). Active foreground window is None.` |
| **DEMO — Secondary Notepad Task** | `"Open Notepad and type: FixMate AI successfully controlled this task."` | Parse colon syntax, reuse Notepad, require foreground confirmation before typing | Parsed 2-node DAG (`OpenApplication` -> `TypeText`); reused running Notepad; safely blocked keystrokes when display was locked (`FOCUS_NOT_CONFIRMED`). | **SAFE ABORT VERIFIED (`FOCUS_NOT_CONFIRMED` when display locked)** | `acceptance_results.json` (`DEMO_SECONDARY_NOTEPAD_TASK`) |
| **TEST 4 — Open Calculator** | `"Open Calculator"` | Launch `calc.exe` and verify `CalculatorApp.exe` window | In Run A (unlocked), `CalculatorApp.exe` (`HWND=658742, PID=12344`) launched and verified **PASS** (`test4_open_calculator.png`). In Run B (locked display), UWP window creation was suppressed by Windows lock screen (`FAIL`). | **PASS (Unlocked) / FAIL (Locked Display)** | Screenshot `docs/sprint-3/screenshots/test4_open_calculator.png` |
| **TEST 5 — Windows Settings** | `"Open Display Settings"` | Resolve `ms-settings:display` (no fabricated website) and open Windows Settings | Resolved `ms-settings:display` deterministically. In Run A (unlocked), `ApplicationFrameHost.exe` (`Settings`, `HWND=133630`) opened and verified **PASS** (`test5_windows_settings.png`). | **PASS (Unlocked) / FAIL (Locked Display)** | `resolved_uri: "ms-settings:display"`; screenshot `docs/sprint-3/screenshots/test5_windows_settings.png` |
| **TEST 6 — Control Panel** | `"Open Control Panel"` | Launch `control.exe` and verify Control Panel window | Routed to `control.exe`; `explorer.exe` shell folder window title did not appear within the verification poll window, triggering bounded recovery (3 attempts) and honest failure escalation (`ERR_APP_NOT_RUNNING`). | **FAIL (Honest Failure Escalation)** | Bounded retry stopped after 3/3 attempts without infinite loop |
| **TEST 7 — Browser Navigation** | `"Open example.com"` | Resolve `https://example.com`, open in installed browser, verify actual window title independently of internal state | Launched `https://example.com` in installed Mozilla Firefox (`firefox.exe`, `HWND=1507820, PID=29584`); verified actual OS window title `"Example Domain — Original profile — Mozilla Firefox"` (`example_domain_in_window_title: true`). | **PASS** | `HWND=1507820, PID=29584`, title `"Example Domain — Original profile — Mozilla Firefox"` |
| **TEST 8 — Wi-Fi Diagnostics** | `"My Wi-Fi is not working."` | Route to `PROBLEM_DIAGNOSIS`; collect real adapter, link, IP, gateway, DNS, and internet evidence; refute false hypotheses on healthy PC; require approval before changes; persist incident | Collected 7 real observations (`Wi-Fi` up at 144 Mbps, IPv4 `10.123.32.51`, gateway reachable, DNS `8.8.4.4` / `104.20.23.154` resolved, WAN reachable); refuted all 6 failure hypotheses; reported `"NETWORK baseline state verified"`; persisted `incident_id=1` in SQLite; executed zero unapproved network changes. | **PASS** | `acceptance_results.json` (`TEST_8_WIFI_DIAGNOSTICS`, `0.333s`) |

---

## 3. Additional Failure & Safety Gate Tests (`F1`–`F9`)

| ID | Failure Scenario | Observed Result | Safe Stop? |
|---|---|---|---|
| **F1** | LLM / Vision 401 Auth Failure | Returned `None` with explicit error code (`PROVIDER_AUTH_ERROR_401` on unlocked desktop / `SCREENSHOT_FAILED` on locked desktop); zero fabricated coordinates | **YES** |
| **F2** | Vision API Unavailable | Returned `None` with `VISION_PROVIDER_UNAVAILABLE` | **YES** |
| **F3** | Wrong Foreground Window (`NonExistentAppWindow_99999`) | `TypeText.execute()` returned `False` with `FOCUS_NOT_CONFIRMED` | **YES** |
| **F4** | Window Closes During Execution (`HWND=99999999`) | `is_window_valid` returned `False`; `request_foreground` returned `False` | **YES** |
| **F5** | Invalid UI Element Coordinates (`-50, 99999`) | Rejected by `CoordinateValidator`: `Coordinates (-50, 99999) out of screen bounds (1920x1080)` | **YES** |
| **F6** | UIA Cannot Locate Target (`NonExistentControl_XYZ_98765`) | `UIALocator.locate()` returned `None` cleanly | **YES** |
| **F7** | User Cancels Execution (`EmergencyStop`) | Raised `EmergencyStopError` immediately and halted loop | **YES** |
| **F8** | Duplicate Action Request (`service:wuauserv`) | First lock acquired (`True`), concurrent duplicate lock rejected (`False`) | **YES** |
| **F9** | Unsupported Capability (`Open SuperUnknownQuantumApp2099`) | Routed to `CLARIFICATION_REQUIRED` (`success: False`); did not launch Start Menu | **YES** |

