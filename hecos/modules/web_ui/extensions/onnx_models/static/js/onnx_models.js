/**
 * onnx_models.js
 * Clean client controller for the unified Local ONNX Models registry panel.
 */
(function () {
    'use strict';

    let _models = [];
    let _registries = [];
    let _downloads = {};
    let _inspected = {};
    let _pollTimer = null;
    let _activeCategory = 'all';
    let _busyIds = new Set();

    function _esc(s) {
        return String(s ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function _toast(msg, type) {
        if (typeof window.showToast === 'function') {
            window.showToast(msg, type || 'info');
        }
    }

    function _statusPill(m) {
        if (m.installed && m.update_status === 'update_available') {
            return '<span class="onnx-status-pill is-update"><i class="fas fa-arrow-up"></i> Update Available</span>';
        }
        if (m.runtime_state === 'active') {
            return '<span class="onnx-status-pill is-active"><i class="fas fa-check-circle"></i> Active</span>';
        }
        if (m.runtime_state === 'off') {
            return '<span class="onnx-status-pill is-off"><i class="fas fa-pause-circle"></i> Installed (OFF)</span>';
        }
        if (m.runtime_state === 'staged') {
            return '<span class="onnx-status-pill is-staged"><i class="fas fa-box"></i> Downloaded · Staged</span>';
        }
        return '<span class="onnx-status-pill is-missing"><i class="fas fa-cloud-download-alt"></i> Not Installed</span>';
    }

    function _renderSummary(summary) {
        const s = summary || {};
        const set = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = String(v); };
        set('onnx-sum-active', s.active ?? 0);
        set('onnx-sum-installed', s.installed ?? 0);
        set('onnx-sum-available', s.available ?? 0);
        set('onnx-sum-updates', s.updates_available ?? 0);
        set('onnx-sum-disk', `${Number(s.disk_mb || 0).toFixed(2)} MB`);
    }

    function _renderDependencies(deps) {
        const box = document.getElementById('onnx-deps-strip');
        if (!box) return;
        if (!deps || !Array.isArray(deps.items)) {
            box.innerHTML = '';
            return;
        }
        const pyChip = `<span class="onnx-dep-chip is-ok" title="${_esc(deps.python_executable || '')}"><i class="fab fa-python"></i> Python ${_esc(deps.python_version || '')}</span>`;
        const itemChips = deps.items.map(d => {
            const cls = d.installed ? 'is-ok' : 'is-missing';
            const ico = d.installed ? 'fa-check-circle' : 'fa-exclamation-triangle';
            const tip = d.installed ? `${d.label} (${d.domain}) v${d.version}` : `Missing: ${d.module} (${d.error || 'not installed'})`;
            return `<span class="onnx-dep-chip ${cls}" title="${_esc(tip)}"><i class="fas ${ico}"></i> ${_esc(d.module)}${d.version ? ` ${_esc(d.version)}` : ''}</span>`;
        }).join('');
        box.innerHTML = pyChip + itemChips;
    }

    function _ensurePollTimer() {
        const anyRunning = Object.values(_downloads || {}).some(j => j && j.running);
        if (anyRunning && !_pollTimer) {
            _pollTimer = setInterval(_pollDownloadStatus, 650);
        } else if (!anyRunning && _pollTimer) {
            clearInterval(_pollTimer);
            _pollTimer = null;
        }
    }

    async function _pollDownloadStatus() {
        try {
            const res = await fetch('/api/ext/onnx_models/status', { cache: 'no-store' });
            const data = await res.json();
            if (!res.ok || !data.ok) return;
            const prevRunning = new Set(Object.entries(_downloads || {}).filter(([, j]) => j && j.running).map(([k]) => k));
            _downloads = data.downloads || {};
            let finishedAny = false;
            prevRunning.forEach((id) => {
                const job = _downloads[id];
                if (!job || !job.running) {
                    _busyIds.delete(id);
                    finishedAny = true;
                    if (job && job.state === 'completed') {
                        _toast(`ONNX ready: ${job.name || id} (verified)`, 'success');
                    } else if (job && job.state === 'error') {
                        _toast(job.error || `Download failed: ${id}`, 'error');
                    }
                }
            });
            _ensurePollTimer();
            if (finishedAny) {
                await loadOnnxModels();
            } else {
                _renderModels();
            }
        } catch (_) {}
    }

    function _renderRegistries() {
        const box = document.getElementById('onnx-official-registries');
        if (!box) return;
        box.innerHTML = _registries.map(r => `
            <a class="onnx-reg-link" href="${_esc(r.url)}" target="_blank" rel="noopener noreferrer">
                <span class="onnx-reg-link-title">
                    <span><i class="fas fa-external-link-alt" style="color:var(--accent);margin-right:5px;"></i>${_esc(r.name)}</span>
                </span>
                <span class="onnx-reg-link-desc">${_esc(r.description)}</span>
            </a>
        `).join('');
    }

    function _renderModels() {
        const grid = document.getElementById('onnx-models-grid');
        if (!grid) return;
        const filtered = _activeCategory === 'all'
            ? _models
            : (_activeCategory === 'custom'
                ? _models.filter(m => String(m.category || '').toLowerCase() === 'custom' || (m.origin && m.origin !== 'official'))
                : _models.filter(m => String(m.category || '').toLowerCase() === _activeCategory));

        if (!filtered.length) {
            grid.innerHTML = '<div style="color:var(--muted);font-size:12px;">No ONNX models in this category.</div>';
            return;
        }

        grid.innerHTML = filtered.map(m => {
            const job = _downloads[m.id];
            const isDl = Boolean(job && job.running);
            const busy = _busyIds.has(m.id) || isDl;
            const pct = job ? Number(job.percent || 0) : 0;
            const dlMb = job ? (Number(job.downloaded_bytes || 0) / (1024 * 1024)).toFixed(2) : '0.00';
            const totMb = job ? (Number(job.total_bytes || 0) / (1024 * 1024)).toFixed(2) : '0.00';
            const spd = job && job.speed_kbps ? `${job.speed_kbps} KB/s` : '';
            const stateLbl = job && job.state === 'validating' ? 'Validating with ONNX Runtime…' : `Downloading ${pct}% (${dlMb}/${totMb} MB${spd ? ` · ${spd}` : ''})`;
            const dlProgressHtml = isDl
                ? `<div class="onnx-dl-progress"><div class="onnx-dl-bar"><span style="width:${pct}%;"></span></div><div><i class="fas fa-spinner fa-spin"></i> ${_esc(stateLbl)}</div></div>`
                : '';
            const sizeTxt = m.installed ? `${m.size_mb.toFixed(2)} MB on disk` : `~${Number(m.approx_mb || 0).toFixed(2)} MB`;
            const shaTxt = m.sha256_short ? `<code>${_esc(m.sha256_short)}…</code>` : '—';
            const updNote = m.update_status === 'up_to_date'
                ? 'Up to date'
                : (m.update_status === 'update_available' ? 'Newer upstream build detected' : (m.update_status === 'unknown_offline' ? 'Offline / could not check' : 'Not checked yet'));
            const canDl = !m.installed || m.update_status === 'update_available';
            const dlLabel = m.installed ? 'Update' : 'Download';
            const isActive = m.runtime_state === 'active';
            const sharedNote = m.shared_group === 'face_identity' ? ' (shared with YuNet/SFace)' : '';
            const runtimeBar = m.runtime_controllable
                ? `
                    <div class="onnx-runtime-bar">
                        <span style="color:var(--muted);">
                            <i class="fas fa-sliders-h" style="margin-right:4px;"></i>${_esc(m.config_label)}${_esc(sharedNote)}
                        </span>
                        <label class="switch" title="Toggle ${_esc(m.config_key)} in real config">
                            <input type="checkbox" ${isActive ? 'checked' : ''} ${busy ? 'disabled' : ''} onchange="window.onnxToggleModel('${_esc(m.id)}', this.checked)">
                            <span class="slider"></span>
                        </label>
                    </div>
                `
                : `
                    <div class="onnx-runtime-bar">
                        <span style="color:var(--muted);"><i class="fas fa-clock" style="margin-right:4px;"></i>Staged — runtime inference hook not yet wired</span>
                    </div>
                `;
            const isUserCustom = m.origin === 'user_url' || m.origin === 'user_local' || m.origin === 'user_linked';
            const originChip = m.origin === 'user_url'
                ? '<span class="onnx-origin-chip">Custom · URL</span>'
                : (m.origin === 'user_local'
                    ? '<span class="onnx-origin-chip">Custom · Local</span>'
                    : (m.origin === 'user_linked'
                        ? '<span class="onnx-origin-chip">Linked</span>'
                        : (m.origin === 'discovered' ? '<span class="onnx-origin-chip">On Disk</span>' : '')));
            const insp = _inspected[m.id];
            const inspHtml = insp
                ? `<div class="onnx-inspect-box"><strong>Graph (${_esc(insp.load_ms)} ms · ${_esc((insp.providers || []).join(', '))}):</strong><br><strong>In:</strong> ${_esc((insp.inputs || []).map(x => `${x.name}[${(x.shape || []).join(',')}]`).join(', ') || '—')}<br><strong>Out:</strong> ${_esc((insp.outputs || []).map(x => `${x.name}[${(x.shape || []).join(',')}]`).join(', ') || '—')}</div>`
                : '';
            const cfgBtn = m.config_panel
                ? `<button type="button" class="btn btn-sm" onclick="window.onnxOpenConfigPanel('${_esc(m.config_panel)}')" title="Open ${_esc(m.config_label)}"><i class="fas fa-cog"></i> Configure</button>`
                : '';
            const inspBtn = m.installed
                ? `<button type="button" class="btn btn-sm" ${busy ? 'disabled' : ''} onclick="window.onnxInspectModel('${_esc(m.id)}')" title="Inspect ONNX tensor inputs/outputs with CPU Runtime"><i class="fas fa-microscope"></i> Inspect</button>`
                : '';
            const refBtn = m.official_url
                ? `<a href="${_esc(m.official_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-sm" title="Open source URL"><i class="fas fa-book"></i> Ref</a>`
                : '';
            const rmAction = isUserCustom
                ? `window.onnxDeleteCustomModel('${_esc(m.id)}', ${m.is_external_link ? 'true' : 'false'})`
                : `window.onnxRemoveModel('${_esc(m.id)}')`;
            const rmLabel = m.is_external_link ? 'Unlink' : 'Remove';
            return `
                <div class="onnx-model-card ${isActive ? 'is-active-card' : ''}" data-model-id="${_esc(m.id)}">
                    <div class="onnx-model-head">
                        <div>
                            <div class="onnx-model-name">${_esc(m.name)}${originChip}</div>
                            <div class="onnx-model-task">${_esc(m.category.toUpperCase())} · ${_esc(m.task)} · ${_esc(m.license)}</div>
                        </div>
                        ${_statusPill(m)}
                    </div>
                    ${runtimeBar}
                    ${dlProgressHtml}
                    <div class="onnx-model-desc">${_esc(m.description)}</div>
                    <div class="onnx-model-meta">
                        <div><strong>Detects:</strong> ${_esc(m.classes_info)}</div>
                        <div><strong>File:</strong> <code>${_esc(m.filename)}</code> (${_esc(sizeTxt)})</div>
                        <div><strong>SHA-256:</strong> ${shaTxt} · <strong>Upstream:</strong> ${_esc(updNote)}</div>
                        <div><strong>Integration:</strong> ${_esc(m.used_by)}</div>
                    </div>
                    ${inspHtml}
                    <div class="onnx-model-actions">
                        <div class="onnx-action-group">
                            ${cfgBtn}
                            ${inspBtn}
                            ${refBtn}
                        </div>
                        <div class="onnx-action-group">
                            ${canDl ? `
                                <button type="button" class="btn btn-sm btn-primary" ${busy ? 'disabled' : ''} onclick="window.onnxDownloadModel('${_esc(m.id)}')">
                                    <i class="fas ${busy ? 'fa-spinner fa-spin' : 'fa-download'}"></i> ${busy ? 'Working…' : dlLabel}
                                </button>
                            ` : ''}
                            ${(m.installed || isUserCustom) ? `
                                <button type="button" class="btn btn-sm" ${busy ? 'disabled' : ''} onclick="${rmAction}" title="${m.is_external_link ? 'Unlink from registry (keeps file on disk)' : 'Remove model'}">
                                    <i class="fas fa-trash-alt"></i> ${rmLabel}
                                </button>
                            ` : ''}
                        </div>
                    </div>
                </div>
            `;
        }).join('');
    }

    async function loadOnnxModels() {
        try {
            const res = await fetch('/api/ext/onnx_models/list', { cache: 'no-store' });
            const data = await res.json();
            if (!res.ok || !data.ok) throw new Error(data.error || 'Failed to load ONNX catalog');
            _models = Array.isArray(data.models) ? data.models : [];
            _registries = Array.isArray(data.official_registries) ? data.official_registries : [];
            _downloads = data.active_downloads || {};
            _renderSummary(data.summary);
            _renderDependencies(data.dependencies);
            _renderRegistries();
            _renderModels();
            _ensurePollTimer();
        } catch (err) {
            _toast(`ONNX Registry error: ${err.message || err}`, 'error');
        }
    }

    async function checkOnnxUpdates() {
        const btn = document.getElementById('onnx-check-updates-btn');
        if (btn) btn.disabled = true;
        try {
            const res = await fetch('/api/ext/onnx_models/check-updates', { method: 'POST' });
            const data = await res.json();
            if (!res.ok || !data.ok) throw new Error(data.error || 'Update check failed');
            _models = Array.isArray(data.models) ? data.models : [];
            _renderSummary(data.summary);
            _renderModels();
            const upd = Number(data.summary?.updates_available || 0);
            _toast(upd > 0 ? `${upd} ONNX model update(s) available.` : 'All installed ONNX models are up to date.', upd > 0 ? 'warning' : 'success');
        } catch (err) {
            _toast(`Update check failed: ${err.message || err}`, 'error');
        } finally {
            if (btn) btn.disabled = false;
        }
    }

    async function onnxDownloadModel(modelId) {
        _busyIds.add(modelId);
        _renderModels();
        try {
            const res = await fetch('/api/ext/onnx_models/download', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ model_id: modelId, async: true }),
            });
            const data = await res.json();
            if (!res.ok || !data.ok) throw new Error(data.error || 'Download failed');
            if (data.job) {
                _downloads[modelId] = data.job;
                _toast(`Download started: ${data.job.name || modelId} (check Log Command Center & Presenter).`, 'info');
                _ensurePollTimer();
                _renderModels();
                return;
            }
            _toast(`Downloaded ${modelId} (${data.size_mb} MB).`, 'success');
            _busyIds.delete(modelId);
            await loadOnnxModels();
        } catch (err) {
            _busyIds.delete(modelId);
            _toast(`Download failed: ${err.message || err}`, 'error');
            _renderModels();
        }
    }

    async function onnxRemoveModel(modelId) {
        if (!confirm(`Remove local ONNX model "${modelId}" from disk?`)) return;
        _busyIds.add(modelId);
        _renderModels();
        try {
            const res = await fetch('/api/ext/onnx_models/remove', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ model_id: modelId }),
            });
            const data = await res.json();
            if (!res.ok || !data.ok) throw new Error(data.error || 'Remove failed');
            _toast(`Removed ${modelId}.`, 'info');
            await loadOnnxModels();
        } catch (err) {
            _toast(`Remove failed: ${err.message || err}`, 'error');
        } finally {
            _busyIds.delete(modelId);
            _renderModels();
        }
    }

    function setOnnxCategoryFilter(cat, btnEl) {
        _activeCategory = String(cat || 'all').toLowerCase();
        document.querySelectorAll('#onnx-filter-row .type-filter-chip').forEach(b => b.classList.remove('active'));
        if (btnEl) btnEl.classList.add('active');
        _renderModels();
    }

    async function onnxToggleModel(modelId, enabled) {
        _busyIds.add(modelId);
        _renderModels();
        try {
            const res = await fetch('/api/ext/onnx_models/toggle', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ model_id: modelId, enabled: Boolean(enabled) }),
            });
            const data = await res.json();
            if (!res.ok || !data.ok) throw new Error(data.error || 'Toggle failed');
            _models = Array.isArray(data.models) ? data.models : [];
            _renderSummary(data.summary);
            _renderModels();
            _toast(`${modelId} ${enabled ? 'enabled' : 'disabled'} in live config.`, 'success');
        } catch (err) {
            _toast(`Toggle failed: ${err.message || err}`, 'error');
            await loadOnnxModels();
        } finally {
            _busyIds.delete(modelId);
            _renderModels();
        }
    }

    async function onnxToggleAll(enabled) {
        const b1 = document.getElementById('onnx-enable-all-btn');
        const b2 = document.getElementById('onnx-disable-all-btn');
        if (b1) b1.disabled = true;
        if (b2) b2.disabled = true;
        try {
            const res = await fetch('/api/ext/onnx_models/toggle-all', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ enabled: Boolean(enabled) }),
            });
            const data = await res.json();
            if (!res.ok || !data.ok) throw new Error(data.error || 'Bulk toggle failed');
            _models = Array.isArray(data.models) ? data.models : [];
            _renderSummary(data.summary);
            _renderModels();
            _toast(enabled ? 'All integrated ONNX models enabled.' : 'All integrated ONNX models disabled.', 'success');
        } catch (err) {
            _toast(`Bulk toggle failed: ${err.message || err}`, 'error');
        } finally {
            if (b1) b1.disabled = false;
            if (b2) b2.disabled = false;
        }
    }

    function onnxOpenConfigPanel(panelId) {
        if (!panelId) return;
        if (typeof window.showTab === 'function') {
            window.showTab(panelId);
        } else if (typeof window.showPanel === 'function') {
            window.showPanel(panelId);
        } else {
            window.location.hash = '#' + encodeURIComponent(panelId);
        }
    }

    function toggleOnnxAddDrawer(forceState) {
        const el = document.getElementById('onnx-add-drawer');
        if (!el) return;
        const show = typeof forceState === 'boolean' ? forceState : el.style.display === 'none';
        el.style.display = show ? 'block' : 'none';
    }

    async function submitOnnxUrlModel() {
        const name = (document.getElementById('onnx-url-name')?.value || '').trim();
        const url = (document.getElementById('onnx-url-input')?.value || '').trim();
        const category = document.getElementById('onnx-url-cat')?.value || 'custom';
        const task = (document.getElementById('onnx-url-task')?.value || '').trim();
        if (!name || !url) {
            _toast('Please enter both model name and direct .onnx URL.', 'warning');
            return;
        }
        try {
            const res = await fetch('/api/ext/onnx_models/custom/url', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ name, url, category, task, download_now: true }),
            });
            const data = await res.json();
            if (!res.ok || !data.ok) throw new Error(data.error || 'Failed to add model');
            document.getElementById('onnx-url-name').value = '';
            document.getElementById('onnx-url-input').value = '';
            document.getElementById('onnx-url-task').value = '';
            toggleOnnxAddDrawer(false);
            if (data.job && data.entry) {
                _downloads[data.entry.id] = data.job;
                _ensurePollTimer();
            }
            _toast(`Added "${name}" — download started (check Log Command Center & Presenter).`, 'info');
            await loadOnnxModels();
        } catch (err) {
            _toast(`Add URL model failed: ${err.message || err}`, 'error');
        }
    }

    function browseOnnxLocalFile() {
        if (window.HecosFilePicker && typeof window.HecosFilePicker.open === 'function') {
            window.HecosFilePicker.open({
                title: 'Select Local .onnx Model File',
                mode: 'file',
                onSelect: (p) => {
                    const inp = document.getElementById('onnx-local-path');
                    if (inp) inp.value = p;
                },
            });
        } else {
            document.getElementById('onnx-local-path')?.focus();
        }
    }

    async function submitOnnxLocalImport() {
        const path = (document.getElementById('onnx-local-path')?.value || '').trim();
        const name = (document.getElementById('onnx-local-name')?.value || '').trim();
        const category = document.getElementById('onnx-local-cat')?.value || 'custom';
        const copyFile = Boolean(document.getElementById('onnx-local-copy')?.checked);
        if (!path) {
            _toast('Select or enter a local .onnx file path.', 'warning');
            return;
        }
        try {
            const res = await fetch('/api/ext/onnx_models/custom/import', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ path, name, category, copy_file: copyFile }),
            });
            const data = await res.json();
            if (!res.ok || !data.ok) throw new Error(data.error || 'Import failed');
            document.getElementById('onnx-local-path').value = '';
            document.getElementById('onnx-local-name').value = '';
            toggleOnnxAddDrawer(false);
            if (data.entry && data.probe) _inspected[data.entry.id] = data.probe;
            _toast(`Imported "${data.entry?.name || 'model'}" (${data.probe?.size_mb || 0} MB · verified).`, 'success');
            await loadOnnxModels();
        } catch (err) {
            _toast(`Import failed: ${err.message || err}`, 'error');
        }
    }

    async function onnxDeleteCustomModel(modelId, isExternal) {
        const msg = isExternal
            ? `Unlink external model "${modelId}"? (Your file on disk will NOT be deleted.)`
            : `Remove custom model "${modelId}" and delete its local file?`;
        if (!confirm(msg)) return;
        try {
            const res = await fetch('/api/ext/onnx_models/custom/delete', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ model_id: modelId, delete_file: !isExternal }),
            });
            const data = await res.json();
            if (!res.ok || !data.ok) throw new Error(data.error || 'Delete failed');
            delete _inspected[modelId];
            _toast(isExternal ? `Unlinked ${modelId}.` : `Removed ${modelId}.`, 'info');
            await loadOnnxModels();
        } catch (err) {
            _toast(`Remove failed: ${err.message || err}`, 'error');
        }
    }

    async function onnxInspectModel(modelId) {
        _busyIds.add(modelId);
        _renderModels();
        try {
            const res = await fetch('/api/ext/onnx_models/inspect', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ model_id: modelId }),
            });
            const data = await res.json();
            if (!res.ok || !data.ok) throw new Error(data.error || 'Inspection failed');
            _inspected[modelId] = data;
            _toast(`Graph verified: ${data.inputs.length} input(s), ${data.outputs.length} output(s) (${data.load_ms} ms).`, 'success');
        } catch (err) {
            _toast(`Inspect failed: ${err.message || err}`, 'error');
        } finally {
            _busyIds.delete(modelId);
            _renderModels();
        }
    }

    window.loadOnnxModels = loadOnnxModels;
    window.checkOnnxUpdates = checkOnnxUpdates;
    window.onnxDownloadModel = onnxDownloadModel;
    window.onnxRemoveModel = onnxRemoveModel;
    window.onnxToggleModel = onnxToggleModel;
    window.onnxToggleAll = onnxToggleAll;
    window.setOnnxCategoryFilter = setOnnxCategoryFilter;
    window.onnxOpenConfigPanel = onnxOpenConfigPanel;
    window.toggleOnnxAddDrawer = toggleOnnxAddDrawer;
    window.submitOnnxUrlModel = submitOnnxUrlModel;
    window.browseOnnxLocalFile = browseOnnxLocalFile;
    window.submitOnnxLocalImport = submitOnnxLocalImport;
    window.onnxDeleteCustomModel = onnxDeleteCustomModel;
    window.onnxInspectModel = onnxInspectModel;

    function _boot() {
        if (document.getElementById('onnx-models-grid')) {
            loadOnnxModels();
        }
    }
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', _boot);
    } else {
        _boot();
    }
})();
