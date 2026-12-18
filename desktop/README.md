# NETRA Desktop (Tauri v2)

Native Windows desktop wrapper for the NETRA AI Windows Troubleshooter Flask application.

## Features
- **Full Flask Parity**: Launches the local Netra Python/Flask backend (`../app.py`) automatically and renders the complete War Room UI (`enhanced_index.html`) inside a native WebView2 window — including semantic search, Claude/Groq/Gemini AI layers, Vision Agent, Freefall Bridge, Control Center SSE streaming, Autopilot, and SQLite stats/logs.
- **Zero Console Clutter**: Spawns the Python backend silently (`CREATE_NO_WINDOW`) and automatically cleans up all child processes when NETRA exits.
- **War Room Bootloader**: Shows live startup progress and backend logs while `sentence-transformers` initializes, then transitions smoothly into the app.
- **System Tray**: Quick access to Show/Focus NETRA, Open in External Browser, Restart AI Engine, or Quit.
- **Automatic Port Handling**: Prefers `127.0.0.1:5050` and falls back to any free local port if 5050 is occupied.

## Quick Start

```powershell
cd desktop
npm install
npm run dev
```

## Build Release Installer / Executable

```powershell
cd desktop
npm run build
```

The standalone executable is created at `desktop/src-tauri/target/release/netra-desktop.exe` (and installers under `target/release/bundle/`).
