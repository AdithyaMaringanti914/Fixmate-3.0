# Design: AI Intelligent IT Fleet Agent
**Date:** 2026-02-25
**Track:** AI/ML Hackathon
**Team size:** 3–4 people
**Status:** Approved

---

## 1. Problem Statement

The current project is a single-machine Windows troubleshooter with 15 hardcoded issues, a fake embedding function, stub plugin endpoints, and unused execution logs. It cannot win a national AI/ML hackathon in its current state.

**Transformed pitch:**
> "An AI-powered IT helpdesk that monitors your entire organization's Windows fleet, automatically diagnoses issues using real semantic AI and computer vision, pushes fixes to all affected machines simultaneously, and gets smarter with every resolved incident."

---

## 2. Architecture

```
┌─────────────────────────────────────────────────────────┐
│                   CENTRAL SERVER                        │
│  Flask API  +  SQLite DB  +  AI Engine  +  Web Dashboard│
└───────────────────────┬─────────────────────────────────┘
                        │ REST API (JSON over HTTP)
         ┌──────────────┼──────────────┐
         │              │              │
   ┌─────▼────┐  ┌──────▼───┐  ┌──────▼───┐
   │ Agent PC1│  │ Agent PC2│  │ Agent PC3│
   │ (Windows)│  │ (Windows)│  │ (Windows)│
   └──────────┘  └──────────┘  └──────────┘
```

- **Central Server**: Upgraded Flask app with SQLite, real AI engine, fleet dashboard
- **Client Agent**: Lightweight Python script (packaged as .exe) — reports system health every 60s, polls for commands, executes approved fixes
- **Communication**: REST — agents POST `/agent/heartbeat`, server sends back pending fix commands

---

## 3. AI Engine (Core Differentiator)

### 3a. Real Semantic Search
- **Replace** the fake `embed()` keyword counter with `sentence-transformers` (`all-MiniLM-L6-v2`)
- Runs **fully offline**, ~80MB model, no API key required
- Pre-embed all 200+ issues at startup → cache embeddings in SQLite
- User query → embed → cosine similarity → top-5 matches
- This is provable, real ML. Judges can verify it.

### 3b. Gemini Vision for Screenshot Diagnosis
- New UI input: upload a screenshot of an error dialog / BSOD / event log
- Gemini Vision extracts the error code, message, and context automatically
- Extracted text is fed into the semantic search pipeline
- **Demo moment**: user uploads a blue screen screenshot → AI reads error code → suggests fix

### 3c. Knowledge Base Expansion
- Expand `issues.json` from 15 → 200+ issues covering:
  - BSOD stop codes (0x0000007E, 0xC000021A, etc.)
  - Windows Event Log error IDs
  - Driver failure patterns
  - Common app crash signatures
  - Network diagnostic patterns
- Use Gemini to generate these offline before the hackathon

### 3d. Context-Aware Gemini Prompting
- Instead of "pick a number 1–15", send Gemini:
  - The user's problem description
  - Top-5 semantic matches from sentence-transformers
  - The machine's current system info (RAM, disk, running processes)
- Ask for a **tailored fix sequence** with explanation
- Result: AI responses that feel genuinely intelligent and personalized

### 3e. Self-Learning Feedback Loop
- After executing a fix, user sees "Did this fix your problem?" → Yes / No / Partially
- Outcome written to SQLite: `fix_outcomes(issue_id, solution_id, machine_id, result, timestamp)`
- Solution ranking reweights based on real success rates
- Dashboard shows live success rate per solution
- Over time: solutions that consistently work rank higher; failed ones demoted

---

## 4. Client Agent

A new lightweight script (`agent.py`) packaged as a standalone `.exe`:

```
Loop every 60 seconds:
  1. Collect system info (psutil — RAM, disk, CPU, processes, network)
  2. POST /agent/heartbeat  {machine_id, hostname, system_info}
  3. GET  /agent/commands   {machine_id}  → list of pending fix commands
  4. For each command: execute with subprocess, POST result back
  5. Server marks command as executed
```

- Machine ID generated once, stored in `agent_config.json`
- Admin privilege escalation on startup (same pattern as existing app.py)
- No persistent storage on agent — all data lives on central server

---

## 5. Fleet Dashboard

New dashboard (`templates/fleet_dashboard.html`) replacing `enhanced_index.html` as the primary view:

**Layout:**
```
┌──────────────────────────────────────────────────────────┐
│  AI IT Fleet Manager           [N machines online]       │
├──────────────┬───────────────────────────────────────────┤
│ FLEET HEALTH │  Machine cards:                           │
│              │  [hostname] [status] [RAM%] [Disk%]       │
│ N/N online   │  ⚠ Issue detected → [Diagnose] [Fix] [→] │
│ N issues     │                                           │
│ XX% fix rate │  ...per machine...                        │
│              │                                           │
│ [Fix All]    │                                           │
├──────────────┴───────────────────────────────────────────┤
│  RECENT ACTIVITY       │  AI FLEET INSIGHTS              │
│  (live log feed)       │  (Gemini cross-machine analysis) │
└────────────────────────┴─────────────────────────────────┘
```

**Key interactions:**
- Click a machine → drill down to its issues + fix history
- "Fix All" button → sends same fix command to all machines with matching issue
- "Diagnose" button → opens analyze modal (text input OR screenshot upload)
- AI Insights panel → Gemini analyzes patterns across fleet every 5 minutes

---

## 6. Database Schema (SQLite replaces flat JSON logs)

```sql
machines(id TEXT PK, hostname, last_seen, status, system_info JSON)
issues(id INTEGER PK, problem TEXT, category TEXT, embedding BLOB)
solutions(id INTEGER PK, issue_id FK, command, description, source, success_rate REAL)
fix_outcomes(id INTEGER PK, machine_id FK, issue_id FK, solution_id FK, result TEXT, timestamp)
pending_commands(id INTEGER PK, machine_id FK, command, description, status, created_at)
```

---

## 7. Team Split

| Person | Module | Deliverables |
|--------|--------|--------------|
| P1 (Python/Backend lead) | AI Engine + Core API | sentence-transformers integration, 200+ issues.json, Gemini Vision endpoint, feedback endpoints, SQLite migration |
| P2 | Client Agent | agent.py with heartbeat loop, command polling, .exe packaging |
| P3 | Fleet Dashboard | fleet_dashboard.html, live machine cards, fix-all button, AI insights panel |
| P4 (if available) | Self-Learning + Demo | feedback loop weighting, knowledge base generation script, scripted demo setup |

---

## 8. Demo Script (What Judges See)

1. Three agent terminal windows running simultaneously (can all be on same machine)
2. Open fleet dashboard → 3 machines visible, live RAM/disk bars updating
3. PC-002 shows ⚠ disk at 89% → click Diagnose → upload screenshot of fake disk error
4. Gemini Vision reads the screenshot → semantic search returns top fix with "91% success rate"
5. Click "Fix All Machines" → command sent to all 3 agents → they execute → results stream back
6. Click "That fixed it!" → success rate updates live from 91% → 92%
7. AI Insights panel: "3/3 machines had DNS-related issues this session — pattern detected"

**Time for demo: ~3 minutes. Every 30 seconds has a visible, impressive action.**

---

## 9. What NOT to Build

- No real user authentication (waste of hackathon time)
- No real network security / TLS (demo environment)
- No mobile app
- No support for macOS/Linux (Windows-only is fine, just don't advertise it as a limitation)
- No plugin system (remove the fake one)

---

## 10. Scoring Impact

| Criteria | Before | After |
|----------|--------|-------|
| Originality | 2/10 | 8/10 — fleet AI agent is genuinely novel |
| Technical Depth | 3/10 | 9/10 — real embeddings, vision AI, SQLite, distributed agents |
| Completeness | 4/10 — fake plugins | 9/10 — every feature actually works |
| Scalability | 2/10 — flat files | 9/10 — SQLite + agent architecture scales |
| Demo-ability | 5/10 | 10/10 — scripted 3-machine demo is cinematic |
| Code Quality | 4/10 | 8/10 — modular, real DB, no stubs |
| **OVERALL** | **3.5/10** | **9/10** |
