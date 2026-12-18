# FixMate AI — Architecture Baseline & System Audit

**Status**: Baseline Established & Architecture Frozen  
**Date**: August 2026  
**Role**: Principal Systems Architect  

---

## 1. Executive Summary

This document establishes the frozen architectural baseline for **FixMate AI**, an autonomous AI troubleshooter and desktop automation platform.

Before introducing the complex problem-solving pipeline, all duplicate planners, state machines, world-state managers, and false-positive verification loops were audited, isolated, and brought to a clean, canonical execution standard.

### Core Invariants Enforced
1. **Single Canonical Runtime Path**: User Request → SemanticParser → TaskGraphBuilder → ExecutionFSM → CapabilityRegistry → Executor → Verification → WorldState.
2. **Capability Integrity**: Unrecognized actions or capabilities resolve to `UnknownCapability` with explicit failure logs—they **never** default to `OpenApplication`.
3. **No False-Positive Executions**: When element resolution fails (`target-not-found`), capabilities return `False`. Simulated click coordinates (e.g. `(500, 300)`) have been eliminated.
4. **Deterministic Multi-Signal Verification**: URL, window, and process verification fail explicitly on mismatch. Browser running status no longer acts as a false-positive bypass.
5. **Clean WorldState**: Hardcoded fake processes (`browser.exe`, `firefox.exe`) and URLs (`mail.google.com`) have been removed from `MemoryManager.sync_os_state()` in favor of dynamic inspection.
6. **Isolated & Mocked Test Suite**: Test suites are strictly divided into `tests/unit/`, `tests/integration/`, and `tests/gui/` with complete headless mocks for GUI (`pyautogui`), OS, LLM, and vision.

---

## 2. Current Architecture Overview

```
                                  ┌────────────────────────┐
                                  │      User Request      │
                                  └───────────┬────────────┘
                                              │
                                              ▼
                                  ┌────────────────────────┐
                                  │     SemanticParser     │ (Extracts Goals & Actions via LLM)
                                  └───────────┬────────────┘
                                              │
                                              ▼
                                  ┌────────────────────────┐
                                  │    TaskGraphBuilder    │ (Constructs Deterministic DAG)
                                  └───────────┬────────────┘
                                              │
                                              ▼
                                  ┌────────────────────────┐
                                  │      ExecutionFSM      │ (Advances through State Machine Loop)
                                  └─────┬────────────▲─────┘
                                        │            │
                           ┌────────────┴──┐      ┌──┴─────────────┐
                           │               │      │                │
                           ▼               ▼      ▼                ▼
                     ┌───────────┐   ┌───────────────┐       ┌────────────┐
                     │Capability │   │ Multi-Signal  │       │ WorldState │
                     │ Registry  │   │ Verification  │       │  & Memory  │
                     └─────┬─────┘   └───────────────┘       └────────────┘
                           │
                           ▼
                     ┌───────────┐
                     │ Executor  │ (PyAutoGUI / BrowserPlugin / OS Native)
                     └───────────┘
```

### Component Catalog
- **`SemanticParser`** (`vision_core/nlu/semantic_parser.py`): Parses plain English instructions into structured `Goal` objects with discrete `SemanticAction` entries using schema-constrained LLM output.
- **`TaskGraphBuilder`** (`vision_core/planner/task_graph_builder.py`): Maps `Goal` actions into a directed acyclic graph (`DAG`) of `TaskNode` objects with explicit linear dependencies and capability bindings. Delegates specialized workflows (e.g., `GmailWorkflow`).
- **`ExecutionFSM`** (`vision_core/execution/execution_engine.py`): Manages the step-by-step state machine (`NEXT_NODE` → `PLAN` → `EXECUTE` → `WAIT` → `VERIFY` → `UPDATE_WORLD`), supporting pause, resume, cancel, skip, retry, and recovery rules.
- **`CapabilityRegistry`** (`vision_core/capabilities/registry.py`): Central repository mapping capability identifiers to concrete `PhysicalCapability` instances (`OpenBrowser`, `NavigateURL`, `TypeText`, `LocatePageControl`, `CloseApplication`, etc.).
- **`VerificationEngine`** (`vision_core/verification/verification_engine.py`): Evaluates execution outcomes using a 6-tier deterministic signal hierarchy:
  1. `PROCESS_RUNNING` (OS process list)
  2. `WINDOW_OPEN` (Window title matching)
  3. `URL_MATCH` (Exact and domain URL matching via active browser state)
  4. `PAGE_LOADED` (Browser readiness check)
  5. `FOCUSED_CONTROL` (UI accessibility focus check)
  6. `MULTI_SIGNAL` / Vision fallback (Visual verification via model observation)
- **`MemoryManager` & `WorldState`** (`vision_core/memory/`): Holds persistent runtime telemetry: `running_processes`, `window_titles`, `focused_window`, `focused_control`, `browser_state`, `completed_nodes`, `pending_nodes`, and `action_history`.
- **`BrowserPlugin`** (`vision_core/plugins/browser_plugin.py`): Provides deterministic, keyboard-driven browser automation (Ctrl+L address bar focus, URL typing, load waiting) across Firefox, Chrome, Edge, Brave, and Opera.
- **`ExecutionManager` & `EventBus`** (`vision_core/control/`): Singleton control center broadcasting execution events (`WORKFLOW_STARTED`, `NODE_STARTED`, `NODE_COMPLETED`, `LLM_THOUGHT_UPDATED`) via Server-Sent Events (SSE) and managing interactive user actions.
- **`ProviderFactory`** (`providers/factory.py`): Instantiates unified LLM adapters (`APIMasterProvider`, `GeminiProvider`) with exponential backoff and 429 retry management.

---

## 3. Canonical Runtime Path

All end-to-end autonomous actions now traverse one canonical path:

```
[1. User Input]
     │
     ▼
[2. SemanticParser.parse(text)] ──────────► Extracts Goal(actions=[SemanticAction(...)])
     │
     ▼
[3. TaskGraphBuilder.build(goal)] ────────► Builds DAG with TaskNode(id, capability, action, deps)
     │
     ▼
[4. ExecutionFSM.start(dag)]
     │
     ├──► State: PLAN
     │      CapabilityRegistry.get_capability(node.capability).plan(action)
     │
     ├──► State: EXECUTE
     │      capability.execute(action) ───► Executes OS/Browser/GUI actions
     │
     ├──► State: WAIT (propagation delay)
     │
     ├──► State: VERIFY
     │      VerificationEngine.verify(node) ──► Returns VerificationResult(success, error_code)
     │      ├─ IF False: Trigger FSM recovery rule / retry loop
     │      └─ IF True:  Advance to UPDATE_WORLD
     │
     ├──► State: UPDATE_WORLD
     │      MemoryManager.sync_os_state()
     │      ExecutionManager.on_node_success(node)
     │      WorldStatePublisher.publish_update()
     │
     └──► State: NEXT_NODE (or FINISHED when all nodes complete)
```

---

## 4. Known Problems & Audit Findings

During the architectural inspection, the following critical issues were identified and addressed:

| Category | Finding | Impact | Resolution |
|---|---|---|---|
| **Capability Resolution** | `TaskGraphBuilder` defaulted unknown verbs to `OpenApplication`. `CapabilityRegistry.get_capability` defaulted missing keys to `OpenApplication()`. | Any unrecognized action launched the Start menu / app opener. | Added `UnknownCapability` and `TypeText`. Mapped unrecognized actions to `UnknownCapability` with explicit execution failure (`return False`). |
| **Locator Fallback** | `SemanticLocator.resolve()` returned a fake element `UIElement(x=500, y=300, match="simulated")` when vision lookups failed or timed out. | Agent clicked randomly on the user's screen at (500, 300) and claimed success. | Eliminated fake coordinates; failed lookups now strictly return `None`. |
| **Physical Capability Fallback** | `PhysicalCapability.execute()` returned `True` when `element` was `None` or blocked. | Missing UI elements resulted in false `COMPLETED` node statuses. | Changed return value to `False` on target-not-found, triggering proper FSM error/retry cycles. |
| **Verification False-Positive** | `VerificationEngine` had a fallback assigning `matched = True` on URL verification failure if `browser_running` was `True`. | URL navigation failures passed verification automatically. | Removed fallback; URL checks strictly match against active browser state. |
| **Vision Observer Fallback** | `VisionObserver.did_action_succeed()` returned `True` on screenshot failure, missing provider, JSON parse error, and unhandled exceptions. | Broken vision models and screenshot errors reported 100% success. | Changed all error/failure branches to strictly return `False`. |
| **Hardcoded WorldState** | `MemoryManager.sync_os_state()` hardcoded `running_processes.add("browser.exe")`, `firefox.exe`, `chrome.exe`, `window_titles.add("Settings")`, `wifi_status = "connected"`. | WorldState reflected synthetic data instead of actual OS reality. | Replaced with dynamic `psutil` process introspection and dynamic browser plugin synchronization. |
| **Method Signatures** | `ExecutionManager` methods (`emergency_stop`, `skip_current_step`, `retry_current_step`, `retry_failed_step`, `restart_workflow`) were missing `self`. | Invoking interactive controls raised `TypeError: takes 0 positional arguments but 1 was given`. | Added `self` parameter across all manager instance methods. |
| **Test Display Side-Effects** | Unit tests imported `pyautogui` and `BrowserPlugin` directly, firing live Windows keystrokes (Win key, Ctrl+L) and mouse clicks on developer desktops during test runs. | Dangerous host interference and test flakiness. | Created global isolation fixtures in `tests/conftest.py` mocking `pyautogui`, `requests.post`, and scaling sleep times to 0.001s. |
| **Loose Test Files** | Root-level script files (`test_fsm.py`, `test_planner.py`, `test_vision.py`) were unstructured and ran infinite 60s vision loops during discovery. | Pytest discovery hangs and duplicate test module errors. | Restructured test baseline into `tests/unit/`, `tests/integration/`, and `tests/gui/`. |

---

## 5. Duplicate & Legacy Paths Audit

### Duplicate Planners
- `vision_core/planner/task_graph_builder.py` is the **canonical** DAG builder.
- Legacy `workflows/workflow_builder.py` and `workflows/nlu_pipeline.py` were previously deleted and remain removed.
- Sandbox planning (`ExecutionSandbox.analyze`) in `vision_core/planner/sandbox.py` strictly evaluates DAG risk, permissions, and duration without duplicating graph creation.

### Duplicate FSMs
- `vision_core/execution/execution_engine.py` (`ExecutionFSM`) is the **canonical** FSM.
- Legacy `vision_agent_v2/core/state_machine/state_machine.py` was removed in previous refactors and is not present in runtime.

### Duplicate World State Managers
- `vision_core/memory/world_state.py` (`WorldState`) and `vision_core/memory/memory_manager.py` (`MemoryManager`) are the **canonical** state containers.
- Legacy `vision_agent_v2/core/world_state/` remains deleted.

### Duplicate Verification Engines
- `vision_core/verification/verification_engine.py` (`VerificationEngine`) is the **canonical** multi-signal verifier.
- Legacy `vision_core/verification/verifier.py` and `recovery_engine.py` remain deleted.

---

## 6. Test Baseline & Suite Verification

The test suite is partitioned into three discrete layers:

```
FixMate/tests/
├── conftest.py                   # Global mock fixtures (pyautogui, ProviderFactory, fast sleep)
├── unit/                         # Pure, fast, fully-mocked unit tests
│   ├── test_capability_registry.py
│   ├── test_hud_masker.py
│   ├── test_providers.py
│   ├── test_sandbox.py
│   ├── test_semantic_locator.py
│   ├── test_semantic_parser.py
│   ├── test_system_info.py
│   ├── test_task_graph_builder.py
│   ├── test_url_resolver.py
│   ├── test_verification_engine.py
│   └── test_world_state.py
├── integration/                  # Multi-component pipeline execution tests
│   ├── test_canonical_pipeline.py
│   ├── test_fsm_control.py
│   └── test_gmail_workflow.py
└── gui/                          # Live desktop / display tests (marked with @pytest.mark.gui)
    └── test_live_gui.py
```

### Complete Test Results

| Test Category | Suite File | Tests | Result | Execution Time |
|---|---|---|---|---|
| **Integration** | `test_canonical_pipeline.py` | 1 | **PASS** | ~0.05s |
| **Integration** | `test_fsm_control.py` | 2 | **PASS** | ~0.08s |
| **Integration** | `test_gmail_workflow.py` | 1 | **PASS** | ~0.15s |
| **Unit** | `test_capability_registry.py` | 3 | **PASS** | ~0.02s |
| **Unit** | `test_hud_masker.py` | 2 | **PASS** | ~0.03s |
| **Unit** | `test_providers.py` | 3 | **PASS** | ~0.04s |
| **Unit** | `test_sandbox.py` | 4 | **PASS** | ~0.02s |
| **Unit** | `test_semantic_locator.py` | 4 | **PASS** | ~0.03s |
| **Unit** | `test_semantic_parser.py` | 3 | **PASS** | ~0.03s |
| **Unit** | `test_system_info.py` | 1 | **PASS** | ~0.12s |
| **Unit** | `test_task_graph_builder.py` | 3 | **PASS** | ~0.02s |
| **Unit** | `test_url_resolver.py` | 1 | **PASS** | ~0.01s |
| **Unit** | `test_verification_engine.py` | 5 | **PASS** | ~0.04s |
| **Unit** | `test_world_state.py` | 3 | **PASS** | ~0.02s |
| **GUI** | `test_live_gui.py` | 2 | **PASS** | ~1.86s |
| **TOTAL** | **38 Tests** | **38** | **38 PASS, 0 FAIL, 0 BLOCKED** | **~19.27s (full run)** |

---

## 7. Migration Strategy & Rules for Phase 1

1. **Strict Pipeline Integrity**:
   - New intelligent features or problem-solving capabilities must interface via `TaskGraphBuilder` and register actions through `CapabilityRegistry`.
   - Never instantiate secondary FSM loops or parallel planners.
2. **Capability Registration Invariant**:
   - Any new capability must inherit from `BaseCapability` and implement `plan()`, `execute()`, `verify()`, `recover()`.
   - Capabilities must register in `CapabilityRegistry.__init__()`.
3. **Verification Rigor**:
   - All capabilities must specify unambiguous success conditions.
   - If visual verification is required, `VisionObserver` must only be used as a supplementary signal—never as the sole signal for navigation.
4. **Test-Driven Expansion**:
   - Pure unit tests must accompany every new capability, utilizing `conftest.py` mock fixtures to preserve headless CI/CD execution.
   - Tests requiring live desktop interaction must be placed in `tests/gui/` and decorated with `@pytest.mark.gui`.
