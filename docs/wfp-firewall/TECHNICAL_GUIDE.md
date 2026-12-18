# FIXMATE Unified Windows Firewall & Network Security — Technical Guide

## Architecture
```
FIXMATE Dashboard (templates/enhanced_index.html + static/js/wfp_firewall.js)
        |  (CSRF-protected JSON REST API)
        v
FIXMATE Flask API (wfp_firewall_api.py -> registered in app.py)
        |  (HMAC-SHA256 Authenticated Restricted Command Allowlist)
        v
RestrictedFirewallServiceIPC (wfp_firewall/windows_service.py)
        |
        v
FixmateFirewallManager (wfp_firewall/manager.py)
  ├── ApplicationManager   (PID, full exe path, UWP/Store, essential Windows protection)
  ├── RuleManager          (IPv4/IPv6, TCP/UDP, conflict detection, preview, rollback)
  ├── ConnectionMonitor    (psutil inventory vs confirmed WFP events, CSV export)
  ├── DNSPrivacyManager    (DNS cache visibility, tracker/malware blocklists, DoH/DoT prefs)
  ├── NotificationManager  (Allow/Block Once/Always, safe timeout + fallback)
  └── AISecurityIntelligence (Evidence-based findings, recommend-only, never auto-install)
        |
        v
NativeWFPBridge (wfp_firewall/native_bridge.py)
  ├── Primary: native_wfp/fixmate_wfp.dll (clean-room C++17 WFP DLL, dynamic sessions)
  └── Fallback: Direct Windows fwpuclnt.dll ctypes bridge (read-only engine & AppId)
        |
        v
Windows Filtering Platform (Provider {F1A7E001-...}, Sublayer {F1A7E002-...})
```

## Key Safety Controls
- **No Default-Deny During Development:** Dynamic sessions (`FWPM_SESSION_FLAG_DYNAMIC`) are used by default so filters auto-clean on exit or crash.
- **Windows Defender Coexistence:** FIXMATE never disables or alters Windows Defender Firewall profiles.
- **Essential Windows Service Protection:** `svchost.exe`, `lsass.exe`, `services.exe`, `System`, `msmpeng.exe`, etc. are protected against accidental auto-blocking.
- **Honest Telemetry:** Connection inventory entries are labeled `OBSERVED_ONLY`; FIXMATE never fabricates `CONFIRMED_BLOCK` or `CONFIRMED_ALLOW` from a socket snapshot.
- **DNS Honesty:** IP-to-domain correlation limitations are documented on every DNS response; FIXMATE never silently modifies system DNS servers.
- **AI Approval Gate:** AI Security Intelligence can recommend rules (`AWAITING_USER_APPROVAL`) but can never install or execute them independently.
