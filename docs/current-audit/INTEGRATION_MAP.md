# Integration Map

## Module Connections

1. **app.py (UI/SSE) -> ai_engine.py (Core)**
   - Status: CONNECTED
   - Notes: Streams events correctly, but UI progress indicators are decoupled from actual OS state changes.

2. **SemanticParser -> DestinationClassifier**
   - Status: CONNECTED
   - Notes: Works, but data formats occasionally mismatch requiring silent fallbacks.

3. **DestinationClassifier -> DiagnosticEngine**
   - Status: DISCONNECTED / BYPASSED
   - Notes: The system often jumps straight from target resolution to the ProblemSolver to generate a static DAG, bypassing deep diagnostics entirely.

4. **DiagnosticEngine -> RootCauseAnalyzer**
   - Status: MOCKED / ORPHANED
   - Notes: Root cause analysis is a pass-through layer.

5. **ProblemSolver -> TaskGraphBuilder**
   - Status: CONNECTED
   - Notes: LLM output is translated directly into a DAG.

6. **ExecutionManager -> VerificationEngine**
   - Status: WEAKLY CONNECTED
   - Notes: Verification runs, but uses shallow checks (exit codes) rather than deep state queries.

7. **ExecutionManager -> WorldState**
   - Status: DISCONNECTED
   - Notes: State is not refreshed after every meaningful action.

8. **VerificationEngine -> RecoveryManager**
   - Status: PARTIAL
   - Notes: Simple retry loops exist, but intelligent replanning based on new evidence does not.
