# FIXMATE Admin Security Platform — Architecture & Security Requirements Specification

**Date:** 2026-12-18
**Target Project:** `FIXMATE (netra)` — Existing Flask + SQLite + AI Troubleshooter
**Scope:** External Firewall Protection Toggle + Data Loss Prevention (DLP) Engine + Encrypted Official Security Reports & Key Management

---

## 1. Existing FIXMATE Baseline (Preserved Intact)

- **Backend:** `app.py` (Flask 3.0.3, CSRF protection via `vision_core.security.csrf_guard`, allowlisted command execution via `vision_core.security.command_policy`, AI providers in `providers/` + `ai_engine.py`).
- **Database:** `troubleshooter.db` managed by `db.py` (`fix_outcomes`, `command_executions`, `incident_reports`).
- **Frontend:** `templates/enhanced_index.html` (Light/Dark SaaS theme, Bootstrap 5, Font Awesome, 3 existing tabs: `Issue Analysis`, `System Status`, `Visual Agent`).
- **Existing Security Modules:** `vision_core/security/` (`csrf_guard.py`, `command_policy.py`, `coordinate_validator.py`, `emergency_stop.py`).
- **Preservation Guarantee:** All existing routes, database tables, AI diagnostic flows, and UI tabs remain untouched and fully functional. New functionality is integrated via dedicated packages (`firewall/`, `dlp/`, `reports/`), idempotent SQLite migrations, a Flask Blueprint (`admin_security_bp`), and an integrated **Admin Security** tab in `enhanced_index.html`.

---

## 2. Unified Security Architecture

```
FIXMATE Admin Dashboard (enhanced_index.html + static/js/admin_security.js)
  ├── A. Firewall Protection (Single ON/OFF Toggle, Health, Defender Check, Native UI)
  ├── B. Data Protection (DLP Engine, Outbound Transfers, Policies, Scanner)
  ├── C. Security Alerts (Severity Triage, Acknowledge, Notes, Approvals, CSV Export)
  ├── D. Secure Reports (PDF/JSON Generation, Envelope Encryption, Signature Verification)
  └── E. Official Key Management (Public-Key Registry, Expiry, Revocation, Rotation, Audit)
        │
        ▼  (CSRF-protected JSON REST API, Input Validation, Admin Audit Logging)
FIXMATE Flask Admin Security Blueprint (admin_security_api.py -> registered in app.py)
        ├── /api/admin/firewall/*   -> firewall/controller.py
        ├── /api/admin/dlp/*        -> dlp/engine.py
        ├── /api/admin/reports/*    -> reports/generator.py + encryption.py + verification.py
        └── /api/admin/keys/*       -> reports/key_manager.py + audit.py
        │
        ▼
Local SQLite Database (troubleshooter.db — Migrated Schema, Zero Private Keys Stored)
```

---

## 3. Subsystem Specifications & Security Controls

### 3.1 Firewall Protection Toggle (`firewall/`)
- **Single Admin Control:** One prominent ON/OFF toggle in the dashboard; no exposed operating-mode matrix.
- **Supported External Firewalls Evaluated:**
  1. **simplewall** (`https://github.com/henrypp/simplewall.git`) — Supports controlled CLI enable/disable (`simplewall.exe -install -temp` / `-uninstall` or native GUI launch); process + WFP sublayer verification.
  2. **Portmaster** (`https://github.com/safing/portmaster.git`) — Service-based (`PortmasterCore` / `portmaster-core.exe`) with local API (`http://127.0.0.1:817/api/v1/...`) and controlled `sc` service start/stop; process + service + API health verification.
  3. **CyberWall** (`https://github.com/CyberGems/CyberWall.git`) — Process/service detection + native UI launch. Where a safe, documented CLI/API OFF interface is not exposed by the installed version, FIXMATE explicitly reports the limitation and provides a safe launch link to the native interface rather than forcefully terminating the process.
- **Strict Safety Rules:**
  - **NEVER** `taskkill /F` or `proc.kill()` an external firewall process as a substitute for controlled shutdown.
  - **NEVER** claim ON or OFF without live process/service/status verification.
  - **NEVER** automatically disable Windows Defender Firewall.
  - When turning OFF: verify actual shutdown, preserve DLP + audit logging + FIXMATE analysis, query Windows Defender Firewall profiles (`Domain`, `Private`, `Public`), and issue a prominent warning if the host is left unprotected.

### 3.2 Data Loss Prevention Engine (`dlp/`)
Modules:
- `models.py` — Typed dataclasses for classifications, policies, outbound transfers, alerts, quarantine records.
- `classifier.py` — Local-only content & metadata classifier (PII, government IDs, financial/bank accounts, credentials/API keys/passwords, confidential/contract/medical/source-code markers, SHA-256 content fingerprints, sensitivity labels). **Never transmits documents to external AI providers.** Redacts all matched snippets before storing evidence.
- `policies.py` — Configurable policy engine evaluating 4 outcomes: `ALLOW`, `ALERT`, `REQUIRE_ADMIN_APPROVAL`, `BLOCK`. Supports approved destinations, domain/application restrictions, transfer-size anomaly thresholds, exception/false-positive rules, and explainable policy traces.
- `outbound_monitor.py`, `file_monitor.py`, `application_monitor.py`, `network_monitor.py` — Channel monitors recording timestamp, user, application, source category, destination, channel (`browser_upload`, `http_transfer`, `email_attachment`, `cloud_sync`, `file_share`, `removable_media`, `clipboard`, `app_network`), estimated size, sensitivity, observation certainty (`observed` / `inferred` / `confirmed`), policy result, confidence, and action taken.
  - Explicitly documents HTTPS/TLS encryption boundaries; **never** installs silent TLS MITM certificates and **never** claims full HTTPS payload inspection when encrypted.
  - Clipboard monitoring is opt-in and disabled by default unless explicitly authorized.
- `alerts.py` — Centralized alert manager (Critical/High/Medium/Low/Informational), acknowledgement, investigation notes, assignee, redacted evidence, policy-gated CSV export.
- `quarantine.py` — Optional local file quarantine for enforceable local/removable-media transfers with manifest + restore; never claims `BLOCKED` unless enforcement confirmed.
- `audit.py` — Tamper-evident hash-chained DLP audit trail.
- `engine.py` — Orchestrator coordinating classification, policy evaluation, enforcement verification, alerts, and admin approve/block overrides.

### 3.3 Encrypted Official Security Reports & Key Management (`reports/`)
Modules:
- `generator.py` — Aggregates firewall status/history, DLP detections/transfers/alerts, admin actions, policy violations, and system health into structured **JSON** and **PDF** reports (ReportLab with pure-Python PDF fallback). Uses secure temporary directory with immediate plaintext deletion after encryption.
- `encryption.py` — Hybrid **Envelope Encryption** using `cryptography`:
  1. Generate a unique 256-bit random Data Encryption Key (DEK) and 96-bit random nonce per report.
  2. Encrypt the report payload with **AES-256-GCM** (authenticated encryption with AAD bound to report ID + manifest version).
  3. Wrap the DEK independently for each authorized official using their registered **RSA-OAEP (SHA-256)** public key (supports multi-recipient encrypted archives `.fxrep`).
  4. Compute **SHA-256** integrity hashes over plaintext manifest and ciphertext bundle.
  5. **No unencrypted reports are stored in the permanent report archive.**
- `signatures.py` — Digital signatures over the canonical report manifest using **Ed25519** (or RSA-PSS-SHA256) signing keys. Signing private key is protected outside SQLite (Windows DPAPI / CNG-protected local keystore file, never embedded in source code or SQLite).
- `key_manager.py` — Official Public-Key Registry (register public keys in PEM, assign official identity & roles, set expiry, revoke authorization, rotate keys, verify key fingerprints). **Official private keys are NEVER stored in SQLite or FIXMATE application storage**; officials decrypt using their own private key in their local cryptographic environment (CLI helper / offline verifier provided).
- `access_control.py` — Recipient authorization checks (active, non-expired, non-revoked public key + explicit report recipient binding).
- `verification.py` — Independent verification of SHA-256 integrity hash, Ed25519/RSA signature validity, and signer certificate/key status before trusting a report.
- `audit.py` — Cryptographic audit log recording key registrations, revocations, rotations, report generations, encryptions, recipient authorizations, downloads, decryptions, and failed access attempts.

---

## 4. Database Schema Additions (Idempotent SQLite Migrations)

Added via `security_migrations.py` (invoked automatically on startup and safe to re-run without altering existing tables):
1. `firewall_configuration`
2. `firewall_status_history`
3. `dlp_policies`
4. `dlp_classifications`
5. `outbound_transfers`
6. `dlp_alerts`
7. `dlp_incidents`
8. `authorized_destinations`
9. `security_reports`
10. `report_recipients`
11. `official_public_keys`
12. `report_access_history`
13. `cryptographic_audit_log`

---

## 5. Security & Reliability Guarantees

- **Zero Private Keys in SQLite:** Enforced programmatically (key registration explicitly rejects PEM blocks containing `PRIVATE KEY`).
- **Zero External AI Document Leakage:** DLP classifier runs 100% locally using deterministic pattern + entropy + structural rules.
- **CSRF + Validation + Audit:** All state-changing `/api/admin/*` endpoints require `@csrf_protect`, strict JSON schema validation, and write to the audit log.
- **Least Privilege & Safe Defaults:** No arbitrary shell execution, no forced firewall process kills, no silent Defender tampering, no silent TLS interception.
