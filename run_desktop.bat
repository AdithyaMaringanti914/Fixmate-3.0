@echo off
setlocal
set "EXE=%~dp0desktop\src-tauri\target\release\netra-desktop.exe"
if not exist "%EXE%" set "EXE=%~dp0desktop\src-tauri\target\debug\netra-desktop.exe"
if exist "%EXE%" (
    start "" "%EXE%"
) else (
    echo NETRA Desktop executable not found. Building now...
    cd /d "%~dp0desktop"
    call npm run dev
)

