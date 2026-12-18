# Flaw Register

## CRITICAL FLAWS

### 1. Vision Engine Endless Loop
- **Severity:** CRITICAL
- **What:** The system can loop endlessly if the LLM hallucinates UI coordinates but the UI does not change.
- **Why:** There is no visual state verification between clicks.
- **Where:** `vision_agent.py` and `app.py` execution loops.
- **Impact:** System hangs indefinitely, consuming LLM tokens and failing the task.

### 2. Dangerous Fallback Routing
- **Severity:** CRITICAL
- **What:** Unrecognized intents or targets silently fallback to `LAUNCH_APP`.
- **Why:** The capability router assumes that if it can't find a direct API, it must be a shell executable.
- **Where:** `CapabilityRegistry` / `DestinationClassifier`
- **Impact:** Can execute dangerous or unintended system commands based on LLM hallucination.

### 3. Verification Engine Blindness
- **Severity:** HIGH
- **What:** Verification relies purely on standard output/exit codes rather than querying actual OS state.
- **Why:** Mocked test suite drove the design to ignore real system queries.
- **Where:** `VerificationEngine`
- **Impact:** Falsely reports problem resolution.

### 4. Direct LLM-to-Action Path
- **Severity:** HIGH
- **What:** Raw LLM output is occasionally piped directly into the DAG builder without strict schema validation.
- **Why:** Missing validation layer between `ProblemSolver` and `TaskGraphBuilder`.
- **Where:** `TaskGraphBuilder`
- **Impact:** Potential prompt injection leading to unsafe commands.

### 5. Lack of Idempotency
- **Severity:** HIGH
- **What:** Actions like connecting to WiFi or starting a service are repeated without checking if they are already in the target state.
- **Where:** `ExecutionManager`
- **Impact:** Errors when trying to create/start entities that already exist.
