# FIXMATE Open-Source Windows Firewall Integration — Source, Dependency & License Audit

**Audit Date:** 2026-12-18
**Git Backup Branch:** `backup/pre-wfp-firewall-integration`
**Target Project:** `C:\Users\adith\Downloads\Telegram Desktop\FixMate (5)\FixMate\netra`

---

## 1. Existing FIXMATE Project Baseline (Preserved Intact)

| Area | Current Implementation | Preservation Strategy |
|---|---|---|
| Backend | Python 3.11 / 3.13, Flask 3.0.3 (`app.py`) | Preserve all existing routes; add modular `wfp_firewall_api.py` Blueprint |
| Database | SQLite (`troubleshooter.db` via `db.py` + `security_migrations.py`) | Extend via idempotent versioned migrations (`wfp_firewall_migrations.py`) |
| Existing Security | `vision_core/security/` (`csrf_guard.py`, `command_policy.py`), `firewall/`, `dlp/`, `reports/`, `admin_security_api.py` | Keep 100% intact; compose with unified `wfp_firewall/` manager |
| AI Providers | `ai_engine.py` (SentenceTransformer), `providers/` (Gemini, APIMaster), Claude/Groq in `app.py` | Integrate read-only AI Security Intelligence analyzer that recommends rules but NEVER auto-installs them |
| Background Services | `autopilot.py` | Keep intact; add bounded-queue background monitoring workers + Windows Service IPC |
| Dashboard | `templates/enhanced_index.html` + `static/js/admin_security.js` | Integrate 12-section Firewall workspace into existing dashboard design system |

---

## 2. Upstream Repository Inventory & License Compatibility Matrix

All six upstream repositories were cloned untouched into `netra/third_party/` and remain strictly separated from FIXMATE-owned code.

| # | Repository | URL | Branch | Commit SHA | License | Language / Build | Compatibility & Integration Decision |
|---|---|---|---|---|---|---|---|
| 1 | **simplewall** | `https://github.com/henrypp/simplewall.git` | `master` | `529f5b652b53a5ef61278650fd3277ddab3ef94a` | **GPL-3.0** | C / Win32 / MSVC (`simplewall.sln`) | **Reference Study Only.** Do NOT copy GPLv3 source into proprietary FIXMATE modules. Used to study WFP sublayer/filter workflows, app rules, blocklists, and logging. |
| 2 | **CyberWall** | `https://github.com/CyberGems/CyberWall.git` | `master` | `099020069b180ad73dd38fb7f244fce70ad3736f` | **GPL-3.0** | C# / .NET (`CyberWall.slnx`) | **Reference Study Only.** Do NOT copy GPLv3 source. Used to study first-connection alerts, Allow Once / Always Allow / Block workflows, and service UX. |
| 3 | **libwfp** | `https://github.com/mullvad/libwfp.git` | `master` | `94415c7a85ea0ef728dedc6778457395185d8925` | **MIT** | C++ / MSVC (`libwfp.sln`) | **Architecture Blueprint.** MIT-licensed, but depends on `windows-libraries` (`libcommon`) which is **GPL-3.0**. Directly linking `libwfp` + `libcommon` into proprietary binaries introduces GPLv3 copyleft obligations. |
| 4 | **windows-libraries** | `https://github.com/mullvad/windows-libraries.git` | `master` | `0267555ea4a8ae6bcfd59930ce454b8614510875` | **GPL-3.0** | C++ / MSVC (`windows-libraries.sln`) | **GPLv3 Dependency Alert.** Because `windows-libraries` is GPL-3.0, FIXMATE implements a clean-room, FIXMATE-owned C++20 WFP DLL (`native_wfp/fixmate_wfp.dll`) directly against the Windows SDK (`fwpmu.h` / `fwpuclnt.lib`) to avoid any GPLv3 contamination. |
| 5 | **WFPTool** | `https://github.com/imgen/WFPTool.git` | `master` | `0465d787beb3e83ff6d7a8f7a40a9317b75a0f48` | **MIT** | C++ / C-API DLL (`src/WfpTool.sln`) | **Permissive Reference (MIT).** Evaluated C-style exported DLL API (`WfpTool.Api`) for Python `ctypes` FFI design patterns. |
| 6 | **portmaster** | `https://github.com/safing/portmaster.git` | `development` | `f6d4471bbb13d886e4dcdcd01e38e94f25b4518f` | **GPL-3.0** | Go + Angular + `windows_kext` kernel driver | **Reference Study & Optional External API.** Do NOT merge its firewall engine or install its kernel driver (`windows_kext`). Selectively implement independent compatible monitoring, DNS visibility, and tracker/malware blocklist features in FIXMATE. |

---

## 3. Licensing & Clean-Room Architecture Decision

1. **Zero GPLv3 Contamination:** No source code from `simplewall`, `CyberWall`, `windows-libraries`, or `portmaster` is copied into FIXMATE-owned files.
2. **Single Authoritative WFP Owner:** FIXMATE implements a dedicated native C++ WFP library (`native_wfp/fixmate_wfp.dll`) compiled with MSVC against the official Windows SDK (`fwpuclnt.lib`, `rpcrt4.lib`, `ws2_32.lib`, `advapi32.lib`):
   - Dedicated FIXMATE WFP Provider GUID: `{F1A7E001-4B8C-4D2E-9A11-7C3E8B5F0101}`
   - Dedicated FIXMATE WFP Sublayer GUID: `{F1A7E002-4B8C-4D2E-9A11-7C3E8B5F0102}`
   - Transaction-based (`FwpmTransactionBegin0` / `FwpmTransactionCommit0` / `FwpmTransactionAbort0`) filter management
   - Dynamic WFP sessions (`FWPM_SESSION_FLAG_DYNAMIC`) by default so filters auto-clean on crash/exit
   - Application identity via `FwpmGetAppIdFromFileName0` (NT device path AppId blob), NOT process name alone
   - Safe cleanup removing ONLY filters belonging to FIXMATE's provider/sublayer
   - Never modifies or disables Windows Defender Firewall; installs zero kernel drivers.
3. **Restricted Service IPC Boundary:** Flask routes NEVER invoke raw unrestricted WFP operations directly; all privileged commands pass through `FIXMATE Native Service IPC` (authenticated local Named Pipe / validated command dispatcher with admin privilege check, audit logging, policy backup, and rollback).
