/* FIXMATE Admin Security Dashboard Controller
 * Integrates:
 * A. Firewall Protection (Single ON/OFF toggle + verified status + Defender check + native UI)
 * B. Data Protection (DLP monitoring, outbound transfers, policies, local test scanner)
 * C. Security Alerts (Severity filtering, acknowledge, notes, false positive, CSV export)
 * D. Secure Reports (PDF/JSON generation, envelope encryption, signature verification, audit)
 * E. Official Key Management (Public-key registry, expiry, revocation, rotation, audit chain)
 */

(function () {
    function getCsrfToken() {
        const meta = document.querySelector('meta[name="csrf-token"]');
        return meta ? meta.getAttribute('content') || '' : '';
    }

    async function apiFetch(url, options = {}) {
        const headers = Object.assign({ 'Content-Type': 'application/json' }, options.headers || {});
        if (options.method && options.method.toUpperCase() !== 'GET') {
            headers['X-CSRF-Token'] = getCsrfToken();
        }
        const resp = await fetch(url, Object.assign({}, options, { headers }));
        const data = await resp.json().catch(() => ({ success: false, error: 'Invalid JSON response' }));
        if (!resp.ok && data.success === undefined) {
            data.success = false;
        }
        return data;
    }

    function esc(str) {
        return String(str ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function setSubTab(subId) {
        document.querySelectorAll('.sec-subtab-btn').forEach(b => {
            b.classList.toggle('active', b.dataset.subtab === subId);
        });
        document.querySelectorAll('.sec-subpane').forEach(p => {
            p.style.display = p.id === 'sec-pane-' + subId ? 'block' : 'none';
        });
        if (subId === 'firewall') loadFirewallStatus();
        if (subId === 'dlp') loadDlpOverview();
        if (subId === 'alerts') loadAlerts();
        if (subId === 'reports') loadReports();
        if (subId === 'keys') loadKeys();
    }

    // ── A. FIREWALL PROTECTION ─────────────────────────────
    let currentFwState = 'OFF';

    async function loadFirewallStatus() {
        const res = await apiFetch('/api/admin/firewall/status');
        if (!res.success) return;

        currentFwState = res.verified_state || 'OFF';
        const isOn = currentFwState === 'ON';

        const toggleBtn = document.getElementById('fwMainToggleBtn');
        const toggleLabel = document.getElementById('fwToggleStateLabel');
        if (toggleBtn) {
            toggleBtn.dataset.state = currentFwState;
            toggleBtn.style.background = isOn ? 'var(--jade)' : 'var(--crimson)';
            toggleBtn.innerHTML = isOn
                ? '<i class="fas fa-shield-halved"></i> FIREWALL PROTECTION: ON (Click to Turn OFF)'
                : '<i class="fas fa-shield"></i> FIREWALL PROTECTION: OFF (Click to Turn ON)';
        }
        if (toggleLabel) {
            toggleLabel.textContent = `Verified: ${currentFwState} | Desired: ${res.desired_state || 'OFF'}`;
        }

        const sel = document.getElementById('fwSelectedApp');
        if (sel && res.selected_firewall) sel.value = res.selected_firewall;

        const healthBox = document.getElementById('fwHealthDetails');
        if (healthBox) {
            const def = res.defender_firewall || {};
            const defProfiles = def.profiles || {};
            const procOk = res.process_health && res.process_health.running;
            const svcOk = res.service_health && res.service_health.applicable
                ? res.service_health.running
                : procOk;

            healthBox.innerHTML = `
                <div style="display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:10px;">
                    <div class="sec-kpi"><div class="sec-kpi-label">Selected Firewall</div><div class="sec-kpi-val">${esc(res.display_name)}</div></div>
                    <div class="sec-kpi"><div class="sec-kpi-label">Enforcement Status</div><div class="sec-kpi-val" style="color:${isOn ? 'var(--jade)' : 'var(--crimson)'}">${esc(currentFwState)}</div></div>
                    <div class="sec-kpi"><div class="sec-kpi-label">Process Health</div><div class="sec-kpi-val">${procOk ? 'RUNNING' : 'STOPPED'}</div></div>
                    <div class="sec-kpi"><div class="sec-kpi-label">Service Health</div><div class="sec-kpi-val">${svcOk ? 'ACTIVE' : 'INACTIVE'}</div></div>
                    <div class="sec-kpi"><div class="sec-kpi-label">Windows Defender</div><div class="sec-kpi-val">${def.any_profile_on ? 'ACTIVE' : 'INACTIVE/UNKNOWN'}</div></div>
                    <div class="sec-kpi"><div class="sec-kpi-label">Last Verified</div><div class="sec-kpi-val" style="font-size:0.72rem;">${esc((res.last_verified_at || '').slice(0, 19).replace('T', ' '))} UTC</div></div>
                </div>
                <div style="margin-top:8px; font-size:0.78rem; color:var(--text-dim);">
                    Defender Profiles — Domain: <b>${esc(defProfiles.domain || 'UNKNOWN')}</b> | Private: <b>${esc(defProfiles.private || 'UNKNOWN')}</b> | Public: <b>${esc(defProfiles.public || 'UNKNOWN')}</b>
                </div>
                <div style="margin-top:6px; font-size:0.76rem; color:var(--text-dim);">
                    ${esc(res.limitation_note || '')}
                </div>
            `;
        }

        const warnBox = document.getElementById('fwWarningsBox');
        if (warnBox) {
            const warnings = res.warnings || [];
            if (warnings.length) {
                warnBox.style.display = 'block';
                warnBox.innerHTML = warnings.map(w => `<div><i class="fas fa-triangle-exclamation"></i> ${esc(w)}</div>`).join('');
            } else {
                warnBox.style.display = 'none';
                warnBox.innerHTML = '';
            }
        }
    }

    async function toggleFirewall() {
        const targetEnabled = currentFwState !== 'ON';
        const sel = document.getElementById('fwSelectedApp');
        const payload = {
            enabled: targetEnabled,
            selected_firewall: sel ? sel.value : 'simplewall',
        };
        const res = await apiFetch('/api/admin/firewall/toggle', {
            method: 'POST',
            body: JSON.stringify(payload),
        });
        await loadFirewallStatus();
        const msgBox = document.getElementById('fwActionFeedback');
        if (msgBox) {
            const warnText = (res.warnings || []).join(' | ');
            msgBox.textContent = res.state_verified
                ? `Firewall verified ${res.verified_state}. ${warnText}`
                : `Requested ${res.requested_state}; live verification reports ${res.verified_state}. ${warnText}`;
        }
    }

    async function launchNativeFirewall() {
        const res = await apiFetch('/api/admin/firewall/launch-native', { method: 'POST', body: '{}' });
        const msgBox = document.getElementById('fwActionFeedback');
        if (res.native_ui_url) {
            window.open(res.native_ui_url, '_blank', 'noopener');
        }
        if (msgBox) {
            msgBox.textContent = res.message || res.error || 'Native interface action completed.';
        }
    }

    // ── B. DATA PROTECTION (DLP) ───────────────────────────
    async function loadDlpOverview() {
        const [st, tr, pol] = await Promise.all([
            apiFetch('/api/admin/dlp/status'),
            apiFetch('/api/admin/dlp/transfers?limit=30'),
            apiFetch('/api/admin/dlp/policies'),
        ]);

        const kpi = document.getElementById('dlpKpiGrid');
        if (kpi && st.success) {
            kpi.innerHTML = `
                <div class="sec-kpi"><div class="sec-kpi-label">DLP Engine</div><div class="sec-kpi-val" style="color:var(--jade)">${esc(st.engine_status)}</div></div>
                <div class="sec-kpi"><div class="sec-kpi-label">Active Policies</div><div class="sec-kpi-val">${esc(st.active_policies)}</div></div>
                <div class="sec-kpi"><div class="sec-kpi-label">Outbound Transfers</div><div class="sec-kpi-val">${esc(st.total_transfers)}</div></div>
                <div class="sec-kpi"><div class="sec-kpi-label">Unauthorized</div><div class="sec-kpi-val" style="color:var(--crimson)">${esc(st.unauthorized_transfers)}</div></div>
                <div class="sec-kpi"><div class="sec-kpi-label">Pending Approval</div><div class="sec-kpi-val" style="color:var(--amber)">${esc(st.pending_approvals)}</div></div>
                <div class="sec-kpi"><div class="sec-kpi-label">Local Processing</div><div class="sec-kpi-val">100% LOCAL</div></div>
            `;
        }

        const tbody = document.getElementById('dlpTransfersBody');
        if (tbody && tr.success) {
            const rows = tr.transfers || [];
            tbody.innerHTML = rows.length ? rows.map(t => `
                <tr>
                    <td style="font-size:0.72rem;">${esc((t.timestamp || '').slice(0, 19).replace('T', ' '))}</td>
                    <td>${esc(t.application)}</td>
                    <td>${esc(t.destination)}</td>
                    <td>${esc(t.channel)}</td>
                    <td><b>${esc(t.sensitivity)}</b> / ${esc(t.data_category)}</td>
                    <td><span class="sec-badge sec-badge-${esc((t.policy_result || 'ALLOW').toLowerCase())}">${esc(t.policy_result)}</span></td>
                    <td>${esc(t.action_taken)}</td>
                    <td>
                        ${t.approval_status === 'PENDING' ? `
                            <button class="sec-mini-btn" onclick="AdminSecurity.approveTransfer(${t.id})">Approve</button>
                            <button class="sec-mini-btn sec-mini-danger" onclick="AdminSecurity.blockTransfer(${t.id})">Block</button>
                        ` : esc(t.approval_status)}
                    </td>
                </tr>
            `).join('') : '<tr><td colspan="8" style="color:var(--text-dim);">No outbound transfers recorded yet.</td></tr>';
        }

        const pList = document.getElementById('dlpPoliciesList');
        if (pList && pol.success) {
            pList.innerHTML = (pol.policies || []).map(p => `
                <div class="sec-list-item">
                    <div><b>${esc(p.name)}</b> <span style="font-size:0.72rem; color:var(--text-dim);">(${esc(p.action)} | min=${esc(p.min_sensitivity)} | priority=${esc(p.priority)})</span></div>
                    <div style="font-size:0.74rem; color:var(--text-dim);">${esc(p.description)}</div>
                </div>
            `).join('');
        }
    }

    async function runLocalDlpTest() {
        const app = document.getElementById('dlpTestApp').value.trim();
        const dest = document.getElementById('dlpTestDest').value.trim();
        const chan = document.getElementById('dlpTestChan').value;
        const sample = document.getElementById('dlpTestSample').value;
        const res = await apiFetch('/api/admin/dlp/inspect', {
            method: 'POST',
            body: JSON.stringify({
                application: app || 'chrome.exe',
                destination: dest || 'unknown-paste.example',
                channel: chan,
                source_identifier: 'synthetic_test_doc.txt',
                content_sample: sample,
                inline_enforcement_supported: false,
            }),
        });
        const out = document.getElementById('dlpTestOutput');
        if (out) {
            out.textContent = res.success
                ? `Decision: ${res.decision.outcome} | Action: ${res.action_taken} | Sensitivity: ${res.classification.sensitivity_label} | ${res.decision.explanation}`
                : `Error: ${res.error}`;
        }
        loadDlpOverview();
        loadAlerts();
    }

    async function approveTransfer(id) {
        await apiFetch(`/api/admin/dlp/transfers/${id}/approve`, {
            method: 'POST',
            body: JSON.stringify({ reason: 'Approved via FIXMATE Admin Dashboard' }),
        });
        loadDlpOverview();
    }

    async function blockTransfer(id) {
        await apiFetch(`/api/admin/dlp/transfers/${id}/block`, {
            method: 'POST',
            body: JSON.stringify({ reason: 'Blocked via FIXMATE Admin Dashboard' }),
        });
        loadDlpOverview();
    }

    // ── C. SECURITY ALERTS ─────────────────────────────────
    async function loadAlerts() {
        const sev = (document.getElementById('alertSeverityFilter') || {}).value || '';
        const q = sev ? `?severity=${encodeURIComponent(sev)}` : '';
        const res = await apiFetch('/api/admin/dlp/alerts' + q);
        const body = document.getElementById('secAlertsBody');
        if (!body || !res.success) return;
        const alerts = res.alerts || [];
        body.innerHTML = alerts.length ? alerts.map(a => `
            <tr>
                <td><b>${esc(a.alert_uid)}</b></td>
                <td><span class="sec-badge sec-sev-${esc((a.severity || 'MEDIUM').toLowerCase())}">${esc(a.severity)}</span></td>
                <td>${esc(a.application)} &rarr; ${esc(a.destination)}</td>
                <td>${esc(a.data_category)} (${esc(a.sensitivity)})</td>
                <td style="font-family:var(--mono); font-size:0.72rem;">${esc(a.redacted_evidence)}</td>
                <td>${esc(a.enforcement_status)} / <b>${esc(a.status)}</b></td>
                <td>
                    ${a.status === 'OPEN' ? `
                        <button class="sec-mini-btn" onclick="AdminSecurity.ackAlert(${a.id}, false)">Acknowledge</button>
                        <button class="sec-mini-btn" onclick="AdminSecurity.ackAlert(${a.id}, true)">False +</button>
                    ` : esc(a.acknowledged_by || 'Done')}
                </td>
            </tr>
        `).join('') : '<tr><td colspan="7" style="color:var(--text-dim);">No DLP alerts matching filter.</td></tr>';
    }

    async function ackAlert(id, isFalsePositive) {
        await apiFetch(`/api/admin/dlp/alerts/${id}/acknowledge`, {
            method: 'POST',
            body: JSON.stringify({
                notes: isFalsePositive ? 'Marked false positive by admin' : 'Acknowledged by admin',
                is_false_positive: isFalsePositive,
            }),
        });
        loadAlerts();
    }

    // ── D. SECURE ENCRYPTED REPORTS ────────────────────────
    async function loadReports() {
        const [repRes, keyRes] = await Promise.all([
            apiFetch('/api/admin/reports'),
            apiFetch('/api/admin/keys'),
        ]);

        const sel = document.getElementById('reportRecipientSelect');
        if (sel && keyRes.success) {
            const usable = (keyRes.keys || []).filter(k => k.is_usable);
            sel.innerHTML = usable.length
                ? usable.map(k => `<option value="${esc(k.key_id)}">${esc(k.official_name)} (${esc(k.key_id)})</option>`).join('')
                : '<option value="">Register an official public key first</option>';
        }

        const tbody = document.getElementById('secReportsBody');
        if (tbody && repRes.success) {
            const list = repRes.reports || [];
            tbody.innerHTML = list.length ? list.map(r => `
                <tr>
                    <td><b>${esc(r.report_uid)}</b></td>
                    <td>${esc(r.title)} (${esc(r.report_format)})</td>
                    <td>${(r.recipients || []).map(x => esc(x.official_name)).join(', ')}</td>
                    <td style="font-family:var(--mono); font-size:0.7rem;">${esc((r.ciphertext_sha256 || '').slice(0, 16))}...</td>
                    <td>
                        <button class="sec-mini-btn" onclick="AdminSecurity.verifyReport(${r.id})">Verify Sig</button>
                        <a class="sec-mini-btn" href="/api/admin/reports/${r.id}/download" target="_blank" style="text-decoration:none;">Download .fxrep</a>
                    </td>
                </tr>
            `).join('') : '<tr><td colspan="5" style="color:var(--text-dim);">No encrypted security reports generated yet.</td></tr>';
        }
    }

    async function generateEncryptedReport() {
        const title = document.getElementById('reportTitleInput').value.trim();
        const fmt = document.getElementById('reportFormatSelect').value;
        const sel = document.getElementById('reportRecipientSelect');
        const keyIds = Array.from(sel.selectedOptions).map(o => o.value).filter(Boolean);
        const feedback = document.getElementById('reportActionFeedback');
        if (!keyIds.length) {
            if (feedback) feedback.textContent = 'Select at least one active official public key.';
            return;
        }
        const res = await apiFetch('/api/admin/reports/generate', {
            method: 'POST',
            body: JSON.stringify({ title, report_format: fmt, recipient_key_ids: keyIds }),
        });
        if (feedback) {
            feedback.textContent = res.success
                ? `Encrypted & signed report ${res.report.report_uid} (${res.report.encryption_algorithm}). Plaintext securely deleted.`
                : `Error: ${res.error}`;
        }
        loadReports();
    }

    async function verifyReport(id) {
        const res = await apiFetch(`/api/admin/reports/${id}/verify`);
        const feedback = document.getElementById('reportActionFeedback');
        if (feedback) {
            feedback.textContent = res.verified
                ? `VERIFIED: Report ${res.report_uid} Ed25519 signature & SHA-256 ciphertext integrity are VALID.`
                : `VERIFICATION FAILED: ${JSON.stringify(res.checks || res.error)}`;
        }
    }

    // ── E. OFFICIAL KEY MANAGEMENT ─────────────────────────
    async function loadKeys() {
        const [kRes, aRes] = await Promise.all([
            apiFetch('/api/admin/keys'),
            apiFetch('/api/admin/keys/audit?limit=25'),
        ]);
        const tbody = document.getElementById('secKeysBody');
        if (tbody && kRes.success) {
            const list = kRes.keys || [];
            tbody.innerHTML = list.length ? list.map(k => `
                <tr>
                    <td><b>${esc(k.key_id)}</b></td>
                    <td>${esc(k.official_name)}<br><span style="font-size:0.72rem; color:var(--text-dim);">${esc(k.official_email)}</span></td>
                    <td style="font-family:var(--mono); font-size:0.7rem;">${esc((k.fingerprint_sha256 || '').slice(0, 20))}...</td>
                    <td><b>${esc(k.status)}</b>${k.is_expired ? ' (EXPIRED)' : ''}</td>
                    <td style="font-size:0.74rem;">${esc((k.expires_at || '').slice(0, 10))}</td>
                    <td>
                        ${k.status === 'ACTIVE' ? `<button class="sec-mini-btn sec-mini-danger" onclick="AdminSecurity.revokeKey('${esc(k.key_id)}')">Revoke</button>` : '-'}
                    </td>
                </tr>
            `).join('') : '<tr><td colspan="6" style="color:var(--text-dim);">No official public keys registered.</td></tr>';
        }

        const chainEl = document.getElementById('secAuditChainStatus');
        if (chainEl && aRes.success && aRes.chain_integrity) {
            const ci = aRes.chain_integrity;
            chainEl.innerHTML = ci.valid
                ? `<span style="color:var(--jade); font-weight:600;"><i class="fas fa-check-circle"></i> Cryptographic Audit Chain Intact (${ci.checked_entries} entries verified)</span>`
                : `<span style="color:var(--crimson); font-weight:600;"><i class="fas fa-exclamation-triangle"></i> Audit Chain Tampered at ID ${ci.broken_at_id}</span>`;
        }
    }

    async function registerOfficialKey() {
        const name = document.getElementById('keyOfficialName').value.trim();
        const email = document.getElementById('keyOfficialEmail').value.trim();
        const pem = document.getElementById('keyPublicPem').value.trim();
        const days = parseInt(document.getElementById('keyExpiryDays').value || '365', 10);
        const fb = document.getElementById('keyActionFeedback');
        const res = await apiFetch('/api/admin/keys/register-public', {
            method: 'POST',
            body: JSON.stringify({ official_name: name, official_email: email, public_key_pem: pem, expires_in_days: days }),
        });
        if (fb) {
            fb.textContent = res.success
                ? `Registered official public key ${res.key.key_id}. Private key remains exclusively with the official.`
                : `Rejected: ${res.error}`;
        }
        if (res.success) {
            document.getElementById('keyPublicPem').value = '';
            loadKeys();
            loadReports();
        }
    }

    async function revokeKey(keyId) {
        await apiFetch('/api/admin/keys/revoke', {
            method: 'POST',
            body: JSON.stringify({ key_id: keyId, reason: 'Revoked via FIXMATE Admin Dashboard' }),
        });
        loadKeys();
        loadReports();
    }

    function refreshAll() {
        loadFirewallStatus();
        loadDlpOverview();
        loadAlerts();
        loadReports();
        loadKeys();
    }

    window.AdminSecurity = {
        setSubTab,
        refreshAll,
        loadFirewallStatus,
        toggleFirewall,
        launchNativeFirewall,
        loadDlpOverview,
        runLocalDlpTest,
        approveTransfer,
        blockTransfer,
        loadAlerts,
        ackAlert,
        loadReports,
        generateEncryptedReport,
        verifyReport,
        loadKeys,
        registerOfficialKey,
        revokeKey,
    };
})();
