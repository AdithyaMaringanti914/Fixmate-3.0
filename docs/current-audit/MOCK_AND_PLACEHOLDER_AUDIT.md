# Mock and Placeholder Audit

## The "Green Mirage" Table

| FILE | LOCATION | MOCK TYPE | USED IN PRODUCTION? | SEVERITY |
|------|----------|-----------|---------------------|----------|
| `tests/conftest.py` | Global | `mock_provider` for ALL LLM calls | No (Test Only) | HIGH (hides runtime bugs) |
| `tests/conftest.py` | Global | `mock_pag` for PyAutoGUI | No (Test Only) | HIGH |
| `tests/unit/test_diagnostic_engine.py` | `mock_collector` | Hardcoded WiFi evidence | No | HIGH |
| `ai_engine.py` | `RootCauseAnalyzer` | Placeholder pass-through | YES | CRITICAL |
| `ai_engine.py` | `DiagnosticPlanner` | Hardcoded branching | YES | HIGH |
| `vision_agent.py` | Click verification | Assumes click success if coordinate exists | YES | CRITICAL |
| `execution/` | State Verification | Checks exit code == 0 instead of state | YES | CRITICAL |

## Summary
The codebase is polluted with test fixtures that artificially stabilize the cognitive architecture. In production, the engines that appear intelligent in the design docs (Diagnostic, Hypothesis, Root Cause) degrade into static string parsers passing data to a generic execution DAG.
