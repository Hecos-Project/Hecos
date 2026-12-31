/**
 * onnx_models.js
 * Clean client controller for the unified Local ONNX Models registry panel.
 */
(function () {
    'use strict';

    let _models = [];
    let _registries = [];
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
            : _models.filter(m => String(m.category || '').toLowerCase() === _activeCategory);

        if (!filtered.length) {
            grid.innerHTML = '<div style="color:var(--muted);font-size:12px;">No ONNX models in this category.</div>';
            return;
        }

        grid.innerHTML = filtered.map(m => {
            const busy = _busyIds.has(m.id);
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
            const cfgBtn = m.config_panel
                ? `<button type="button" class="btn btn-sm" onclick="window.onnxOpenConfigPanel('${_esc(m.config_panel)}')" title="Open ${_esc(m.config_label)}"><i class="fas fa-cog"></i> Configure</button>`
                : '';
            return `
                <div class="onnx-model-card ${isActive ? 'is-active-card' : ''}" data-model-id="${_esc(m.id)}">
                    <div class="onnx-model-head">
                        <div>
                            <div class="onnx-model-name">${_esc(m.name)}</div>
                            <div class="onnx-model-task">${_esc(m.category.toUpperCase())} · ${_esc(m.task)} · ${_esc(m.license)}</div>
                        </div>
                        ${_statusPill(m)}
                    </div>
                    ${runtimeBar}
                    <div class="onnx-model-desc">${_esc(m.description)}</div>
                    <div class="onnx-model-meta">
                        <div><strong>Detects:</strong> ${_esc(m.classes_info)}</div>
                        <div><strong>File:</strong> <code>${_esc(m.filename)}</code> (${_esc(sizeTxt)})</div>
                        <div><strong>SHA-256:</strong> ${shaTxt} · <strong>Upstream:</strong> ${_esc(updNote)}</div>
                        <div><strong>Integration:</strong> ${_esc(m.used_by)}</div>
                    </div>
                    <div class="onnx-model-actions">
                        <div class="onnx-action-group">
                            ${cfgBtn}
                            <a href="${_esc(m.official_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-sm" title="Open official source page">
                                <i class="fas fa-book"></i> Ref
                            </a>
                        </div>
                        <div class="onnx-action-group">
                            ${canDl ? `
                                <button type="button" class="btn btn-sm btn-primary" ${busy ? 'disabled' : ''} onclick="window.onnxDownloadModel('${_esc(m.id)}')">
                                    <i class="fas ${busy ? 'fa-spinner fa-spin' : 'fa-download'}"></i> ${busy ? 'Working…' : dlLabel}
                                </button>
                            ` : ''}
                            ${m.installed ? `
                                <button type="button" class="btn btn-sm" ${busy ? 'disabled' : ''} onclick="window.onnxRemoveModel('${_esc(m.id)}')" title="Remove local ONNX file from disk">
                                    <i class="fas fa-trash-alt"></i> Remove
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
            _renderSummary(data.summary);
            _renderRegistries();
            _renderModels();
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
                body: JSON.stringify({ model_id: modelId }),
            });
            const data = await res.json();
            if (!res.ok || !data.ok) throw new Error(data.error || 'Download failed');
            _toast(`Downloaded ${modelId} (${data.size_mb} MB).`, 'success');
            await loadOnnxModels();
        } catch (err) {
            _toast(`Download failed: ${err.message || err}`, 'error');
        } finally {
            _busyIds.delete(modelId);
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

    window.loadOnnxModels = loadOnnxModels;
    window.checkOnnxUpdates = checkOnnxUpdates;
    window.onnxDownloadModel = onnxDownloadModel;
    window.onnxRemoveModel = onnxRemoveModel;
    window.onnxToggleModel = onnxToggleModel;
    window.onnxToggleAll = onnxToggleAll;
    window.setOnnxCategoryFilter = setOnnxCategoryFilter;
    window.onnxOpenConfigPanel = onnxOpenConfigPanel;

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
