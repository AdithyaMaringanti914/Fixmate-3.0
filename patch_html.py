import sys
import re

file_path = 'c:/Users/adith/Downloads/FixMate/FixMate/templates/enhanced_index.html'
with open(file_path, 'r', encoding='utf-8') as f:
    src = f.read()

modal_html = '''
<!-- Execution Sandbox Modal -->
<div class="modal fade" id="sandboxModal" tabindex="-1" aria-labelledby="sandboxModalLabel" aria-hidden="true" data-bs-backdrop="static">
  <div class="modal-dialog modal-xl modal-dialog-scrollable">
    <div class="modal-content text-light" style="background-color: #1e1e2e; border: 1px solid #333;">
      <div class="modal-header" style="border-bottom: 1px solid #333;">
        <h5 class="modal-title" id="sandboxModalLabel">Execution Sandbox: DAG Review</h5>
        <button type="button" class="btn-close btn-close-white" data-bs-dismiss="modal" aria-label="Close"></button>
      </div>
      <div class="modal-body">
        <div class="row">
          <div class="col-md-8">
            <h6>Task DAG</h6>
            <div id="sandboxDagContainer" style="background: #111; padding: 10px; border-radius: 5px; max-height: 400px; overflow-y: auto;">
              <!-- DAG Nodes will be injected here -->
            </div>
          </div>
          <div class="col-md-4">
            <h6>Execution Analysis</h6>
            <ul class="list-group list-group-flush mb-3" style="border-radius: 5px; overflow: hidden;">
              <li class="list-group-item" style="background: #2a2a35; border-color: #333; color: #fff;">
                <strong>Est. Time:</strong> <span id="sbTime"></span> sec
              </li>
              <li class="list-group-item" style="background: #2a2a35; border-color: #333; color: #fff;">
                <strong>Risk Level:</strong> <span id="sbRisk" class="badge"></span>
              </li>
              <li class="list-group-item" style="background: #2a2a35; border-color: #333; color: #fff;">
                <strong>Internet Required:</strong> <span id="sbInternet"></span>
              </li>
              <li class="list-group-item" style="background: #2a2a35; border-color: #333; color: #fff;">
                <strong>Login Required:</strong> <span id="sbLogin"></span>
              </li>
            </ul>
            <h6>Required Applications</h6>
            <div id="sbApps" class="mb-3"></div>
            <h6>Required Permissions</h6>
            <div id="sbPerms"></div>
          </div>
        </div>
      </div>
      <div class="modal-footer" style="border-top: 1px solid #333;">
        <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Cancel</button>
        <button type="button" class="btn btn-primary" id="btnExecuteSandbox" onclick="executeSandboxDag()">Execute</button>
      </div>
    </div>
  </div>
</div>
'''

if 'sandboxModal' not in src:
    src = src.replace('</body>', modal_html + '\n</body>')

js_old = '''    async function startVisionAgent() {
        const goal = document.getElementById('visionGoal').value.trim();
        if (!goal) {
            showNotification('Please enter a goal for the agent', 'warning');
            return;
        }
        setupControlSSE();
        try {
            const res = await fetch('/vision/start', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ goal })
            });
            const data = await res.json();
            if (data.success) {
                updateControlUI('RUNNING');
                if (!visionPolling) visionPolling = setInterval(pollVisionStatus, 1000);
            } else {
                showNotification('Failed to start vision agent: ' + (data.error || ''), 'danger');
            }
        } catch (e) {
            showNotification('Error starting agent', 'danger');
        }
    }'''

js_new = '''    let currentSandboxDag = null;
    let currentSandboxModal = null;

    async function startVisionAgent() {
        const goal = document.getElementById('visionGoal').value.trim();
        if (!goal) {
            showNotification('Please enter a goal for the agent', 'warning');
            return;
        }
        
        const btn = document.getElementById('btnStartVisionAgent');
        let oldText = 'Start Agent';
        if(btn) {
            oldText = btn.innerHTML;
            btn.innerHTML = '<span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span> Planning...';
            btn.disabled = true;
        }

        try {
            const res = await fetch('/vision/plan', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ goal })
            });
            const data = await res.json();
            if(btn) {
                btn.innerHTML = oldText;
                btn.disabled = false;
            }

            if (data.success) {
                showSandbox(data.analysis);
            } else {
                showNotification('Failed to plan vision agent: ' + (data.error || ''), 'danger');
            }
        } catch (e) {
            if(btn) {
                btn.innerHTML = oldText;
                btn.disabled = false;
            }
            showNotification('Error planning agent', 'danger');
        }
    }

    function showSandbox(analysis) {
        currentSandboxDag = analysis.dag_dict;
        document.getElementById('sbTime').innerText = analysis.execution_time_sec;
        
        const riskEl = document.getElementById('sbRisk');
        riskEl.innerText = analysis.risk_level;
        riskEl.className = 'badge ' + (analysis.risk_level === 'High' ? 'bg-danger' : (analysis.risk_level === 'Moderate' ? 'bg-warning text-dark' : 'bg-success'));
        
        document.getElementById('sbInternet').innerText = analysis.internet_required ? 'Yes' : 'No';
        document.getElementById('sbLogin').innerText = analysis.login_required ? 'Yes' : 'No';
        
        document.getElementById('sbApps').innerHTML = analysis.required_apps.map(a => `<span class="badge bg-secondary me-1">${a}</span>`).join('');
        document.getElementById('sbPerms').innerHTML = analysis.required_permissions.map(p => `<span class="badge bg-info text-dark me-1">${p}</span>`).join('');
        
        renderSandboxDag();
        
        if (!currentSandboxModal) {
            currentSandboxModal = new bootstrap.Modal(document.getElementById('sandboxModal'));
        }
        currentSandboxModal.show();
    }

    function renderSandboxDag() {
        const container = document.getElementById('sandboxDagContainer');
        container.innerHTML = '';
        if (!currentSandboxDag || !currentSandboxDag.nodes) return;
        
        Object.entries(currentSandboxDag.nodes).forEach(([id, node]) => {
            const el = document.createElement('div');
            el.className = 'card mb-2 bg-dark text-white border-secondary';
            if (!node.enabled) el.style.opacity = '0.5';
            
            el.innerHTML = `
                <div class="card-body p-2 d-flex justify-content-between align-items-center">
                    <div>
                        <strong>${id}:</strong> ${node.capability} 
                        <span class="text-info">${node.action_type || ''}</span> 
                        <span class="text-warning">${node.target || ''}</span>
                    </div>
                    <div>
                        <button class="btn btn-sm btn-outline-danger" onclick="toggleSandboxNode('${id}')">
                            ${node.enabled ? 'Remove' : 'Restore'}
                        </button>
                    </div>
                </div>
            `;
            container.appendChild(el);
        });
    }

    function toggleSandboxNode(id) {
        if (currentSandboxDag.nodes[id]) {
            currentSandboxDag.nodes[id].enabled = !currentSandboxDag.nodes[id].enabled;
            renderSandboxDag();
        }
    }

    async function executeSandboxDag() {
        if (currentSandboxModal) currentSandboxModal.hide();
        setupControlSSE();
        try {
            const res = await fetch('/vision/execute_plan', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ dag_dict: currentSandboxDag })
            });
            const data = await res.json();
            if (data.success) {
                updateControlUI('RUNNING');
                if (!visionPolling) visionPolling = setInterval(pollVisionStatus, 1000);
            } else {
                showNotification('Failed to execute vision agent: ' + (data.error || ''), 'danger');
            }
        } catch (e) {
            showNotification('Error starting agent execution', 'danger');
        }
    }'''

if js_old in src:
    src = src.replace(js_old, js_new)
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(src)
    print("Successfully replaced JS and injected HTML.")
else:
    print("Could not find exact JS block to replace.")
