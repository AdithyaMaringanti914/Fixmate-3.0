/* FIXMATE Unified WFP Firewall & Network Security Dashboard Controller (12 Sections) */
(function () {
    function csrf() {
        const m = document.querySelector('meta[name="csrf-token"]');
        return m ? m.getAttribute('content') || '' : '';
    }

    async function fwFetch(url, opts = {}) {
        const headers = Object.assign({ 'Content-Type': 'application/json' }, opts.headers || {});
        if (opts.method && opts.method.toUpperCase() !== 'GET') {
            headers['X-CSRF-Token'] = csrf();
        }
        const r = await fetch(url, Object.assign({}, opts, { headers }));
        return r.json().catch(() => ({ success: false, error: 'Invalid JSON' }));
    }

    function esc(s) {
        return String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    function setSection(sec) {
        document.querySelectorAll('.wfp-nav-btn').forEach(b => b.classList.toggle('active', b.dataset.sec === sec));
        document.querySelectorAll('.wfp-sec-pane').forEach(p => {
            p.style.display = p.id === 'wfp-sec-' + sec ? 'block' : 'none';
        });
        if (sec === 'overview') loadOverview();
        if (sec === 'apps') loadApps(true);
        if (sec === 'rules') loadRules();
        if (sec === 'connections') loadConnections();
        if (sec === 'blocked') loadBlocked();
        if (sec === 'allowed') loadAllowed();
        if (sec === 'dns') loadDns();
        if (sec === 'blocklists') loadBlocklists();
        if (sec === 'history') loadHistory();
        if (sec === 'notifications') loadNotifications();
        if (sec === 'ai') loadAiAlerts();
        if (sec === 'settings') loadSettings();
    }

    async function loadOverview() {
        const res = await fwFetch('/api/firewall/status');
        if (!res.success) return;
        const wfp = res.wfp_engine || {};
        const def = res.windows_defender_profiles || {};
        const el = document.getElementById('wfpOverviewGrid');
        if (el) {
            el.innerHTML = `
                <div class="sec-kpi"><div class="sec-kpi-label">Service Status</div><div class="sec-kpi-val" style="color:var(--jade)">${esc(res.service_status)}</div></div>
                <div class="sec-kpi"><div class="sec-kpi-label">WFP Engine</div><div class="sec-kpi-val">${esc(wfp.backend)} (${wfp.engine_accessible ? 'CONNECTED' : 'READ-ONLY/NON-ADMIN'})</div></div>
                <div class="sec-kpi"><div class="sec-kpi-label">Windows Defender</div><div class="sec-kpi-val">${def.any_profile_on ? 'ACTIVE' : 'INACTIVE'}</div></div>
                <div class="sec-kpi"><div class="sec-kpi-label">Active Rules</div><div class="sec-kpi-val">${esc(res.active_fixmate_rules)}</div></div>
                <div class="sec-kpi"><div class="sec-kpi-label">Monitored Apps</div><div class="sec-kpi-val">${esc(res.monitored_applications)}</div></div>
                <div class="sec-kpi"><div class="sec-kpi-label">Live Connections</div><div class="sec-kpi-val">${esc(res.current_connections)}</div></div>
                <div class="sec-kpi"><div class="sec-kpi-label">Confirmed Blocked</div><div class="sec-kpi-val" style="color:var(--crimson)">${esc(res.blocked_events)}</div></div>
                <div class="sec-kpi"><div class="sec-kpi-label">Confirmed Allowed</div><div class="sec-kpi-val" style="color:var(--jade)">${esc(res.allowed_events)}</div></div>
                <div class="sec-kpi"><div class="sec-kpi-label">AI Security Alerts</div><div class="sec-kpi-val" style="color:var(--amber)">${esc(res.security_alerts)}</div></div>
            `;
        }
        const note = document.getElementById('wfpOverviewNote');
        if (note) {
            note.textContent = `Provider: ${wfp.provider_guid || ''} | Sublayer: ${wfp.sublayer_guid || ''} | ${wfp.note || ''}`;
        }
    }

    async function loadApps(refresh = false) {
        const q = (document.getElementById('wfpAppSearch') || {}).value || '';
        const res = await fwFetch(`/api/firewall/applications?refresh=${refresh ? 1 : 0}&search=${encodeURIComponent(q)}`);
        const tb = document.getElementById('wfpAppsBody');
        if (!tb || !res.success) return;
        tb.innerHTML = (res.applications || []).slice(0, 60).map(a => `
            <tr>
                <td><b>${esc(a.app_name)}</b>${a.is_essential_windows ? ' <span class="sec-badge sec-badge-allow">ESSENTIAL</span>' : ''}</td>
                <td style="font-family:var(--mono); font-size:0.7rem;">${esc(a.executable_path)}</td>
                <td>${esc(a.last_pid)}</td>
                <td><b>${esc(a.policy)}</b></td>
                <td>
                    <button class="sec-mini-btn" onclick="WfpFirewall.appAction('allow','${esc(a.app_name)}','${esc(a.executable_path).replace(/\\/g, '\\\\')}')">Allow</button>
                    <button class="sec-mini-btn" onclick="WfpFirewall.appAction('allow-once','${esc(a.app_name)}','${esc(a.executable_path).replace(/\\/g, '\\\\')}')">Once</button>
                    <button class="sec-mini-btn sec-mini-danger" onclick="WfpFirewall.appAction('block','${esc(a.app_name)}','${esc(a.executable_path).replace(/\\/g, '\\\\')}')">Block</button>
                </td>
            </tr>
        `).join('') || '<tr><td colspan="5">No applications discovered yet.</td></tr>';
    }

    async function appAction(act, appName, exePath) {
        const res = await fwFetch(`/api/firewall/application/${act}`, {
            method: 'POST',
            body: JSON.stringify({ app_name: appName, executable_path: exePath }),
        });
        const fb = document.getElementById('wfpAppFeedback');
        if (fb) fb.textContent = res.success ? `Updated ${appName} policy (${act}).` : `Blocked/Error: ${res.error}`;
        loadApps(false);
    }

    async function loadRules() {
        const res = await fwFetch('/api/firewall/rules');
        const tb = document.getElementById('wfpRulesBody');
        if (!tb || !res.success) return;
        tb.innerHTML = (res.rules || []).map(r => `
            <tr>
                <td><b>${esc(r.rule_name)}</b></td>
                <td>${esc(r.application || 'Global')}</td>
                <td>${esc(r.direction)} / ${esc(r.protocol)} (${esc(r.address_family)})</td>
                <td>${esc(r.remote_address)}:${esc(r.remote_port || '*')}</td>
                <td><span class="sec-badge sec-badge-${r.action === 'BLOCK' ? 'block' : 'allow'}">${esc(r.action)}</span></td>
                <td>${esc(r.session_mode)} ${r.wfp_verified ? '(WFP OK)' : '(Staged)'}</td>
                <td><button class="sec-mini-btn sec-mini-danger" onclick="WfpFirewall.deleteRule(${r.id})">Delete</button></td>
            </tr>
        `).join('') || '<tr><td colspan="7">No FIXMATE firewall rules created yet.</td></tr>';
    }

    async function createRule() {
        const payload = {
            rule_name: document.getElementById('wfpRuleName').value.trim(),
            application: document.getElementById('wfpRuleApp').value.trim(),
            executable_path: document.getElementById('wfpRuleExe').value.trim(),
            direction: document.getElementById('wfpRuleDir').value,
            protocol: document.getElementById('wfpRuleProto').value,
            remote_address: document.getElementById('wfpRuleRemoteIp').value.trim() || '*',
            remote_port: parseInt(document.getElementById('wfpRuleRemotePort').value || '0', 10),
            action: document.getElementById('wfpRuleAction').value,
        };
        const res = await fwFetch('/api/firewall/rules', { method: 'POST', body: JSON.stringify(payload) });
        const fb = document.getElementById('wfpRuleFeedback');
        if (fb) {
            fb.textContent = res.success
                ? `Rule saved. Conflicts: ${(res.conflicts || []).length}. WFP: ${res.wfp_installation && res.wfp_installation.installed_in_wfp ? 'Installed' : (res.wfp_installation && res.wfp_installation.reason) || 'Staged'}`
                : `Error: ${res.error}`;
        }
        loadRules();
    }

    async function deleteRule(id) {
        await fwFetch(`/api/firewall/rules/${id}`, { method: 'DELETE' });
        loadRules();
    }

    async function rollbackRules() {
        const res = await fwFetch('/api/firewall/rules/rollback', { method: 'POST', body: '{}' });
        const fb = document.getElementById('wfpRuleFeedback');
        if (fb) fb.textContent = res.success ? `Rolled back to snapshot #${res.snapshot_id} (${res.restored_rule_count} rules).` : `Rollback error: ${res.error}`;
        loadRules();
    }

    async function loadConnections() {
        const res = await fwFetch('/api/firewall/connections?limit=60&persist=1');
        const tb = document.getElementById('wfpConnsBody');
        if (!tb || !res.success) return;
        tb.innerHTML = (res.connections || []).map(c => `
            <tr>
                <td><b>${esc(c.application)}</b> (${esc(c.pid)})</td>
                <td>${esc(c.protocol)} / ${esc(c.direction)}</td>
                <td style="font-family:var(--mono); font-size:0.72rem;">${esc(c.local_ip)}:${esc(c.local_port)}</td>
                <td style="font-family:var(--mono); font-size:0.72rem;">${esc(c.remote_ip || '*')}:${esc(c.remote_port || '*')}</td>
                <td>${esc(c.state)}</td>
                <td><span class="sec-badge sec-badge-alert">${esc(c.observed_decision)}</span></td>
            </tr>
        `).join('') || '<tr><td colspan="6">No live connections observed.</td></tr>';
    }

    async function loadBlocked() {
        const res = await fwFetch('/api/firewall/blocked');
        const tb = document.getElementById('wfpBlockedBody');
        if (!tb || !res.success) return;
        tb.innerHTML = (res.blocked || []).map(e => `<tr><td>${esc(e.timestamp.slice(0, 19))}</td><td>${esc(e.application)}</td><td>${esc(e.remote_ip)}:${esc(e.remote_port)}</td><td>${esc(e.protocol)}</td><td>${esc(e.decision)}</td></tr>`).join('') || '<tr><td colspan="5">No confirmed blocked WFP events recorded.</td></tr>';
    }

    async function loadAllowed() {
        const res = await fwFetch('/api/firewall/allowed');
        const tb = document.getElementById('wfpAllowedBody');
        if (!tb || !res.success) return;
        tb.innerHTML = (res.allowed || []).map(e => `<tr><td>${esc(e.timestamp.slice(0, 19))}</td><td>${esc(e.application)}</td><td>${esc(e.remote_ip)}:${esc(e.remote_port)}</td><td>${esc(e.protocol)}</td><td>${esc(e.decision)}</td></tr>`).join('') || '<tr><td colspan="5">No confirmed allowed WFP events recorded.</td></tr>';
    }

    async function loadDns() {
        const res = await fwFetch('/api/firewall/dns');
        const tb = document.getElementById('wfpDnsBody');
        if (!tb || !res.success) return;
        const rows = [...(res.dns_activity || []), ...(res.windows_cache_sample || [])].slice(0, 40);
        tb.innerHTML = rows.map(d => `
            <tr>
                <td style="font-family:var(--mono); font-size:0.74rem;">${esc(d.domain)}</td>
                <td style="font-family:var(--mono); font-size:0.72rem;">${esc((d.resolved_ips || []).join(', '))}</td>
                <td><b>${esc(d.category)}</b></td>
                <td>${esc(d.matched_blocklist || '-')}</td>
            </tr>
        `).join('') || '<tr><td colspan="4">No DNS entries observed.</td></tr>';
        const note = document.getElementById('wfpDnsNote');
        if (note) note.textContent = res.correlation_limitation || '';
    }

    async function loadBlocklists() {
        const res = await fwFetch('/api/firewall/blocklists');
        const el = document.getElementById('wfpBlocklistsBox');
        if (!el || !res.success) return;
        el.innerHTML = (res.blocklists || []).map(b => `
            <div class="sec-list-item">
                <b>${esc(b.name)}</b> (${esc(b.category)} | ${esc(b.entry_count)} domains | ${b.enabled ? 'ENABLED' : 'DISABLED'})
                <div style="font-size:0.74rem; color:var(--text-dim);">${esc(b.description)}</div>
            </div>
        `).join('');
    }

    async function loadHistory() {
        const res = await fwFetch('/api/firewall/history?limit=60');
        const tb = document.getElementById('wfpHistoryBody');
        if (!tb || !res.success) return;
        tb.innerHTML = (res.history || []).map(h => `
            <tr>
                <td>${esc((h.timestamp || '').slice(0, 19))}</td>
                <td>${esc(h.application)}</td>
                <td>${esc(h.protocol)} / ${esc(h.direction)}</td>
                <td>${esc(h.remote_ip)}:${esc(h.remote_port)}</td>
                <td>${esc(h.observed_decision)}</td>
            </tr>
        `).join('') || '<tr><td colspan="5">No connection history yet.</td></tr>';
    }

    async function loadNotifications() {
        const res = await fwFetch('/api/firewall/notifications');
        const el = document.getElementById('wfpNotifsBox');
        if (!el || !res.success) return;
        el.innerHTML = (res.notifications || []).map(n => `
            <div class="sec-list-item">
                <b>${esc(n.application)}</b> (${esc(n.direction)} ${esc(n.protocol)} &rarr; ${esc(n.destination_ip)}:${esc(n.destination_port)}) — <b>${esc(n.status)}</b>
                ${n.status === 'PENDING' ? `
                    <div style="margin-top:6px;">
                        <button class="sec-mini-btn" onclick="WfpFirewall.resolveNotif(${n.id},'ALLOW_ONCE')">Allow Once</button>
                        <button class="sec-mini-btn" onclick="WfpFirewall.resolveNotif(${n.id},'ALWAYS_ALLOW')">Always Allow</button>
                        <button class="sec-mini-btn sec-mini-danger" onclick="WfpFirewall.resolveNotif(${n.id},'BLOCK_ONCE')">Block Once</button>
                        <button class="sec-mini-btn sec-mini-danger" onclick="WfpFirewall.resolveNotif(${n.id},'ALWAYS_BLOCK')">Always Block</button>
                    </div>
                ` : `<div style="font-size:0.72rem; color:var(--text-dim);">Decision: ${esc(n.user_action)} (Fallback: ${esc(n.fallback_action)})</div>`}
            </div>
        `).join('') || '<div style="color:var(--text-dim);">No pending firewall connection notifications.</div>';
    }

    async function resolveNotif(id, action) {
        await fwFetch(`/api/firewall/notifications/${id}/resolve`, { method: 'POST', body: JSON.stringify({ action }) });
        loadNotifications();
    }

    async function loadAiAlerts() {
        const res = await fwFetch('/api/firewall/alerts');
        const el = document.getElementById('wfpAiBox');
        if (!el || !res.success) return;
        el.innerHTML = (res.alerts || []).map(a => `
            <div class="sec-list-item">
                <span class="sec-badge sec-sev-${esc((a.severity || 'MEDIUM').toLowerCase())}">${esc(a.severity)}</span>
                <b>${esc(a.threat_description)}</b> (Confidence: ${Math.round((a.confidence || 0) * 100)}%)
                <div style="font-size:0.74rem; color:var(--text-dim);">${esc(a.evidence)} | ${esc(a.recommended_action)}</div>
                <div style="font-size:0.7rem; color:var(--amber);">Status: ${esc(a.approval_status)} (AI never auto-installs firewall rules)</div>
            </div>
        `).join('') || '<div style="color:var(--text-dim);">No AI network security findings yet. Click "Run AI Security Analysis".</div>';
    }

    async function runAiAnalysis() {
        await fwFetch('/api/firewall/ai/analyze', { method: 'POST', body: '{}' });
        loadAiAlerts();
    }

    async function loadSettings() {
        const res = await fwFetch('/api/firewall/settings');
        const el = document.getElementById('wfpSettingsBox');
        if (!el || !res.success) return;
        const s = res.settings || {};
        el.innerHTML = `
            <div style="font-size:0.8rem; line-height:1.7;">
                <div><b>WFP Session Mode:</b> ${esc(s.session_mode || 'DYNAMIC')} (Safe dynamic cleanup by default)</div>
                <div><b>Notification Timeout:</b> ${esc(s.notification_timeout_sec || 30)}s | <b>Safe Fallback:</b> ${esc(s.notification_fallback_action || 'ALLOW_ONCE')}</div>
                <div><b>DoH Provider Preference:</b> ${esc(s.doh_provider || '')} (System DNS is NOT silently overwritten)</div>
                <div><b>Emergency Disabled:</b> ${s.emergency_disabled ? 'YES' : 'NO'}</div>
            </div>
            <div style="margin-top:10px;">
                <button class="sec-mini-btn sec-mini-danger" onclick="WfpFirewall.emergencyDisable()"><i class="fas fa-power-off"></i> Emergency Disable All FIXMATE WFP Rules</button>
            </div>
        `;
    }

    async function emergencyDisable() {
        const res = await fwFetch('/api/firewall/emergency-disable', { method: 'POST', body: '{}' });
        alert(res.success ? 'Emergency Disable complete: all FIXMATE-owned rules disabled; Windows Defender untouched.' : 'Emergency disable failed.');
        loadOverview();
        loadSettings();
    }

    window.WfpFirewall = {
        setSection,
        loadOverview,
        loadApps,
        appAction,
        loadRules,
        createRule,
        deleteRule,
        rollbackRules,
        loadConnections,
        loadBlocked,
        loadAllowed,
        loadDns,
        loadBlocklists,
        loadHistory,
        loadNotifications,
        resolveNotif,
        loadAiAlerts,
        runAiAnalysis,
        loadSettings,
        emergencyDisable,
    };
})();
