# Next Steps Candidates

## P0: Blocking Correctness
- **Implement True State Verification:** Rewrite `VerificationEngine` to query actual OS metrics, WMI, or Registry rather than relying on standard output of shell commands.
  - *Files:* `ai_engine.py`, `VerificationEngine`
- **Enforce Execution Idempotency:** The `ExecutionManager` must query `WorldState` before running an action to prevent duplicated destructive actions.
  - *Files:* `ExecutionManager`, `WorldState`

## P1: Core Intelligence
- **Dynamic Diagnostic Trees:** Replace hardcoded diagnostic paths with actual Bayesian inference.
  - *Files:* `DiagnosticEngine`, `RootCauseAnalyzer`
- **Strict Capability Routing Validation:** Remove `LAUNCH_APP` fallback for unknown targets. Unknowns should trigger a clarification request to the user, not a blind execution.
  - *Files:* `CapabilityRegistry`, `DestinationClassifier`

## P2: Reliability
- **Vision State-Change Verification:** The Vision engine must take a pre and post-click screenshot, generating structural diffs to verify if the UI actually changed.
  - *Files:* `vision_agent.py`
- **Loop/Stagnation Detection:** Add a circuit breaker in the `ExecutionManager` to abort if the same node fails or reports success without world-state change 3 times.

## P3: Safety
- **Destructive Action Sandbox:** Any command involving `Remove-Item`, `Stop-Service`, or network interface resets must require explicit user approval (Human-in-the-Loop) before execution.

## P4 & P5: UX and Advanced Capabilities
*(Do NOT implement yet. Core P0/P1 must be stable first.)*
- Voice interface.
- Multi-monitor vision.
- Agent Swarms.
