# FixMate AI — System Architecture

## 1. High-Level Pipeline Architecture

```mermaid
flowchart TD
    User["User Request (Web UI / API)"] --> RC["RequestClassifier (UnifiedRequestRouter)"]
    
    RC -->|PROBLEM_DIAGNOSIS| CO["CognitiveOrchestrator"]
    RC -->|DIRECT_COMPUTER_TASK| SP["SemanticParser -> DestinationClassifier -> TaskGraphBuilder"]
    RC -->|WINDOWS_NAVIGATION| WSR["WindowsSettingsResolver (ms-settings: / shell:)"]
    RC -->|BROWSER_NAVIGATION| URLR["URLResolver -> BrowserPlugin"]
    RC -->|INFORMATION_REQUEST| INFO["Read-Only Knowledge Responder (Zero OS Actions)"]
    RC -->|CLARIFICATION_REQUIRED| CLAR["Clarification Gate (Zero OS Actions)"]

    CO --> EC["EvidenceCollector (6 Real Windows Network Probes)"]
    EC --> HE["HypothesisEngine (Supports / Contradicts)"]
    HE --> RCA["RootCauseAnalyzer (Honest Healthy Detection)"]
    RCA --> RP["RemediationPlanner (Atomic Allowlisted DAG Nodes)"]

    RP --> GATE["User Approval & CommandPolicy (shell=False)"]
    SP --> FSM["ExecutionFSM + IdempotencyGate + WindowsWindowManager"]
    
    GATE --> VE["VerificationEngine (SystemProbes + UIATextVerifier)"]
    FSM --> VE
    VE --> DB[("SQLite troubleshooter.db (incident_reports)")]
```

---

## 2. Core Subsystems

1. **Unified Request Routing (`vision_core/orchestrator/unified_router.py`, `vision_core/problem/request_classifier.py`)**:
   - Single entry point for `/analyze`, `/api/diagnose`, `/vision/plan`, and `/vision/start`.
   - Eliminates legacy fallbacks that previously misrouted unknown inputs to `SLOW_PC` or `OpenApplication`.
2. **Evidence-Driven Diagnostic Engine (`vision_core/diagnostics/evidence_collector.py`, `vision_core/problem/hypothesis_engine.py`, `vision_core/problem/root_cause_analyzer.py`)**:
   - Collects live empirical telemetry from Windows (`psutil.net_if_stats`, `psutil.net_if_addrs`, socket gateway/DNS/WAN checks, CPU/memory/disk/service probes).
   - Evaluates candidate hypotheses against observed evidence and reports healthy systems honestly.
3. **Atomic Remediation & Security Containment (`vision_core/diagnostics/remediation_planner.py`, `vision_core/security/command_policy.py`)**:
   - Produces single-binary atomic `RepairContract` DAG nodes with explicit `depends_on` edges.
   - Rejects shell chaining (`&&`, `||`, `;`, `|`) and executes only allowlisted `safe_args` with `subprocess.run(..., shell=False)`.
4. **Win32 Window Management & UI Automation (`vision_core/window/windows_window_manager.py`, `vision_core/perception/uia_locator.py`)**:
   - Tracks real Win32 HWNDs, PIDs, process names, and titles via `EnumWindows` and `GetForegroundWindow`.
   - Enforces foreground focus confirmation (`FOCUS_NOT_CONFIRMED` abort gate) before any `TypeText` or coordinate click action.
   - Uses Win32 child-window enumeration (`EnumChildWindows`, `WM_GETTEXT`, `EM_REPLACESEL`) for deterministic control location and text verification before falling back to vision.
5. **Deterministic Verification & SQLite Persistence (`vision_core/verification/verification_engine.py`, `db.py`)**:
   - Returns typed `VerificationOutcome` (`PASS`, `FAIL`, `UNKNOWN`) backed by real OS probes (`SystemProbes`, `UIATextVerifier`).
   - Persists full incident reports in `troubleshooter.db` (`incident_reports` table).

