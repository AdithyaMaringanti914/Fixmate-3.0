# FixMate AI — 2-Minute Hackathon Demonstration Script

## Startup Command

Run from the inner `FixMate` directory (`c:\Users\adith\Downloads\Telegram Desktop\FixMate (5)\FixMate\FixMate`):

```powershell
$env:AI_TS_SESSION_SECRET = "fixmate-hackathon-demo-secret"
python app.py
```

Then open **http://127.0.0.1:5050** in your browser.
*(Note: Keep the Windows desktop unlocked and visible when running the Vision Agent Notepad demo so Win32 `GetForegroundWindow()` can confirm focus.)*

---

## Minute 1: Primary Demonstration — Evidence-Driven Wi-Fi Troubleshooting (`0:00 – 1:10`)

1. **Point out the Light SaaS Interface & 7-Stage Pipeline (`0:00 – 0:15`)**:
   - Show the **PIPELINE** bar at the top of the main panel:
     `1. UNDERSTAND → 2. OBSERVE → 3. REASON → 4. DECIDE → 5. EXECUTE → 6. VERIFY → 7. REPORT`
2. **Submit the Primary Request (`0:15 – 0:30`)**:
   - Click the **"My Wi-Fi is not working."** quick demo chip (or type `My Wi-Fi is not working.` into the Diagnostic Input box) and click **Analyze Issue**.
3. **Walk Judges Through the Real Windows Evidence (`0:30 – 0:50`)**:
   - Point to the **Unified Pipeline & Execution Transparency** card:
     - `CLASSIFIED INTENT`: `PROBLEM_DIAGNOSIS`
     - `CURRENT PIPELINE`: `CognitiveOrchestrator → EvidenceCollector → RootCause → RemediationPlanner`
   - Point to the **Windows Diagnostic Evidence & Root Cause Analysis** card:
     - Show the 6 real Windows network probes collected live via `psutil` and `socket`:
       1. `CHECK_ADAPTER:psutil.net_if_stats` (`Wi-Fi: is_up=true, 144 Mbps`)
       2. `CHECK_CONNECTION:os_network_link` (`connected_interfaces: ["Ethernet 3", "Wi-Fi"]`)
       3. `CHECK_IP:psutil.net_if_addrs` (`Wi-Fi: 10.123.32.51`, `has_valid_ipv4: true`)
       4. `CHECK_GATEWAY:socket.connect_gateway` (`gateway_reachable: true`)
       5. `CHECK_DNS:socket.gethostbyname` (`dns_resolution_ok: true`)
       6. `CHECK_INTERNET:socket.create_connection_wan` (`wan_reachable: true`)
     - Emphasize: **FixMate never fabricates failures.** Because the laptop's Wi-Fi is currently healthy, all 6 failure hypotheses are refuted by empirical OS evidence and FixMate reports `"NETWORK baseline state verified"`.
4. **Demonstrate Approval-Gated Remediation & Independent Verification (`0:50 – 1:10`)**:
   - In **Proposed Remediation Steps**, click **Execute** on an allowlisted diagnostic/remediation step (e.g., `ipconfig /flushdns` or `sc query winmgmt`).
   - Show the confirmation modal requiring explicit user consent before any system command runs.
   - Check the consent box and click **Execute**.
   - Show the **OS Postcondition Verification (`PASS`)** box and the new row recorded in **Incident Report History (SQLite Persisted)** at the bottom of the page.

---

## Minute 2: Secondary Demonstration — Safe Desktop UI Automation (`1:10 – 2:00`)

1. **Submit the Notepad Task (`1:10 – 1:30`)**:
   - Click the **"Open Notepad & Type Demo"** chip (`Open Notepad and type: FixMate AI successfully controlled this task.`) and click **Analyze Issue**.
   - Show that `RequestClassifier` routes this to `DIRECT_COMPUTER_TASK` (`SemanticParser → DestinationClassifier → TaskGraphBuilder → ExecutionFSM`) with a 2-node DAG:
     - `Node1`: `OpenApplication(Notepad)`
     - `Node2`: `TypeText(Notepad)` (`depends_on: ["Node1"]`)
2. **Execute & Verify in Sandbox (`1:30 – 2:00`)**:
   - Click **Review & Execute Task DAG (DIRECT_COMPUTER_TASK)** to open the **Execution Sandbox: DAG Review** modal.
   - Click **Execute**.
   - Watch FixMate check if Notepad is already open (launching `notepad.exe` only if needed), bring the Notepad window into the foreground, confirm `GetForegroundWindow()` matches Notepad's HWND, locate the `RichEditD2DPT` / `Edit` control via Win32 UIA, enter `"FixMate AI successfully controlled this task."`, and verify the text inside the control via `WM_GETTEXT`.

