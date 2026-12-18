# FixMate AI — Known Limitations (Hackathon MVP)

FixMate AI is a **demonstrable hackathon MVP**, not a production-hardened enterprise agent. The following limitations are documented transparently based on live Windows 11 acceptance testing:

1. **Interactive Unlocked Desktop Required for GUI Automation**:
   - Windows restricts `GetForegroundWindow()`, `SetForegroundWindow()`, and `ImageGrab.grab()` when the workstation display is locked, sleeping, or on the UAC Secure Desktop (`WinSta0\Winlogon`).
   - When the desktop is locked, FixMate AI's safety gate (`WindowsWindowManager.ensure_foreground_for_action`) intentionally blocks `TypeText` and coordinate clicks with `FOCUS_NOT_CONFIRMED` rather than sending keystrokes into an unverified window.
2. **Windows 11 Modern UWP / WinUI3 Process Handoff**:
   - Modern Windows 11 apps (`Notepad.exe`, `CalculatorApp.exe`, `SystemSettings.exe`) use launcher executables or `ApplicationFrameHost.exe` that hand off to a secondary PID/HWND after launch. While `WindowsWindowManager` handles `Notepad`, `Calculator`, and `Settings`, third-party apps with splash screens or multi-process updaters may time out during initial HWND discovery.
3. **Control Panel Shell Hosting**:
   - Launching `control.exe` opens a shell folder hosted inside `explorer.exe`. Depending on existing File Explorer windows and Windows 11 build behavior, `VerificationEngine`'s process/title check for `"Control Panel"` can time out if Explorer takes >2 seconds to update the window title.
4. **Win32 Child-Window UIA vs. Full COM `IUIAutomation`**:
   - `UIALocator` uses Win32 `EnumChildWindows`, `GetClassNameW`, `WM_GETTEXT`, and `EM_REPLACESEL` (supporting Win32 `Edit` and Windows 11 Notepad's `RichEditD2DPT` control). It does not yet implement full COM `UIAutomationCore.dll` tree traversal for custom Chromium/Electron shadow DOM controls.
5. **Administrator Privileges Required for High-Impact Repairs**:
   - Commands such as `netsh int ip reset`, `netsh winsock reset`, and `sc start <service>` require running `python app.py` from an elevated (Administrator) PowerShell prompt, in addition to explicit user approval in the UI. Standard-user diagnostics and `ipconfig /flushdns` work without elevation.
6. **Ephemeral Session Secret by Default**:
   - Unless `$env:AI_TS_SESSION_SECRET` is set in the environment before starting `app.py`, Flask generates a random 32-byte ephemeral secret key at startup (logging `WARNING:root:AI_TS_SESSION_SECRET not set; using ephemeral session secret`), which invalidates browser sessions across server restarts.

