# Architecture Reality Map

## Actual Runtime Flow

1. **USER INPUT** → `app.py` / `agent_hud.py` (Real)
2. **INPUT PARSING** → `SemanticParser` (Real but highly dependent on LLM structured output)
3. **DESTINATION RESOLUTION** → `DestinationClassifier` (Real, but fallback logic is flawed and dangerous)
4. **DIAGNOSTICS** → `DiagnosticEngine` (SCAFFOLDED / Hardcoded paths based on mocked evidence)
5. **EVIDENCE COLLECTION** → Static/Mocked. (e.g., WiFi disconnected is mocked in tests, runtime collection is brittle).
6. **ROOT CAUSE ANALYSIS** → Placeholder passing data through.
7. **REPAIR STRATEGY** → `ProblemSolver` (Real, but bypasses actual Decision Engine scoring)
8. **TASK GRAPH** → `TaskGraphBuilder` (Real DAG structure created)
9. **EXECUTION** → `ExecutionManager` (Real loop, but assumes success blindly)
10. **VERIFICATION** → `VerificationEngine` (Checks exit codes, NOT system state)
11. **LEARNING** → DISCONNECTED / ORPHANED. Not found in active code flow.

## Component Classification
- **A. FULLY IMPLEMENTED AND VERIFIED:** TaskGraphBuilder, FSM Control
- **B. IMPLEMENTED BUT PARTIALLY VERIFIED:** SemanticParser, DestinationClassifier
- **C. IMPLEMENTED BUT NOT INTEGRATED:** Learning / WorldState History
- **D. SCAFFOLDED / PLACEHOLDER:** RootCauseAnalyzer, DiagnosticPlanner
- **E. BROKEN:** Vision Engine verification loop, Capability fallback
- **H. DOCUMENTED BUT NOT FOUND IN CODE:** Genuine Bayesian Hypothesis scoring.

**Note on Disconnected Modules:** The strategy layer implies a dynamic decision based on evidence, but the runtime execution immediately jumps from a high-level plan directly to a pre-canned DAG script, completely bypassing dynamic adaptation.
