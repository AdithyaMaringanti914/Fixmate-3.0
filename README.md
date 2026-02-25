# FIXMATE Intelligent Fleet Agent (Hackathon Build)

FIXMATE is a Flask-based Windows troubleshooting assistant with semantic search, screenshot diagnosis, Claude safety checks, SQLite feedback learning, and executable remediation commands.

## Core Workflow
1. User provides issue text or uploads an error screenshot.
2. Gemini Vision extracts visible error text from screenshots.
3. Local semantic model (`sentence-transformers`) finds top matching issue(s) in `issues.json`.
4. If `Claude Safety Verification` is enabled, Claude filters/reorders proposed fixes.
5. If no confident semantic match exists, Claude generates fallback fixes.
6. User executes fixes and submits feedback; success rates update in SQLite.

## Features
- Local semantic retrieval via `all-MiniLM-L6-v2`
- Claude verification and fallback generation
- Gemini screenshot parsing (`/analyze-image`)
- Feedback endpoint (`/feedback`) with per-command success tracking
- SQLite-backed runtime logs and stats (`/logs`, `/stats`)
- UI safety toggle, screenshot upload, success badges, Claude notes

## Requirements
- Python 3.10+
- Dependencies in `requirements.txt`

## Setup
```powershell
cd "D:\HackSRM 7.0 Hackathon\FIXMATE"
pip install -r requirements.txt
copy .env.example .env
# fill GEMINI_API_KEY and ANTHROPIC_API_KEY
python app.py
```

Open `http://127.0.0.1:5050`.

## Environment
```env
GEMINI_API_KEY=...
ANTHROPIC_API_KEY=...
GEMINI_MODEL=gemini-2.5-flash
ANTHROPIC_MODEL=claude-opus-4-6
AI_TS_DEBUG=0
AI_TS_DEBUG_GEMINI=0
```

## Project Structure
- `app.py` - Flask API routes and orchestration
- `ai_engine.py` - semantic embedding + match engine
- `db.py` - SQLite schema and analytics helpers
- `templates/enhanced_index.html` - frontend UI
- `issues.json` - issue knowledge base
- `scripts/expand_kb.py` - generate/expand KB entries
- `scripts/demo_setup.py` - seed demo feedback history

## Useful Commands
```powershell
python -m py_compile app.py ai_engine.py db.py
python scripts/demo_setup.py
python scripts/expand_kb.py
```

## API Endpoints
- `POST /analyze`
- `POST /analyze-image`
- `POST /execute`
- `POST /execute-all`
- `POST /feedback`
- `GET /logs`
- `GET /stats`
- `GET /plugins`
- `GET /system-info`
- `GET /health`

## Notes
- Execute routes require admin privileges on Windows.
- If AI keys are missing, semantic matching still works for known issues, but Claude/Gemini features are unavailable.
