/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_presets.js
 * Companion Presets Toolbar (Apply, New, Update, Rename, Duplicate, Reset, Default, Delete)
 * and dirty-state tracking. Companion submodules: hub_preset_deps, hub_preset_bridge, hub_preset_io.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    let _companionPresets = [];
    let _defaultPresetId = 'hecos_default';
    let _loadedPresetId = '';
    let _loadedSnapshot = null;
    let _serverPresetDiff = null;

    function _buildComparableSnapshot(cfg) {
        if (!cfg || typeof cfg !== 'object') return null;
        const g = cfg.context_guards || {};
        const sortedRules = {};
        Object.keys(cfg.rules || {}).sort().forEach((topic) => {
            const r = cfg.rules[topic] || {};
            sortedRules[topic] = {
                enabled: Boolean(r.enabled),
                severity: String(r.severity || 'info'),
                cooldown_sec: Number(r.cooldown_sec ?? 60),
                channels: Array.isArray(r.channels) ? r.channels.slice().sort() : [],
                style_mode: String(r.style_mode || ''),
                precision_mode: String(r.precision_mode || ''),
                match_filter: r.match_filter || {},
                execution_action: String(r.execution_action || ''),
                execution_mode: String(r.execution_mode || ''),
                suppress_if_empty: r.suppress_if_empty ?? null,
                execution_params: r.execution_params || {},
                params: r.params || {},
                fallback_template: String(r.fallback_template || ''),
            };
        });
        const sortedCustom = {};
        Object.keys(cfg.custom_events || {}).sort().forEach((k) => {
            sortedCustom[k] = cfg.custom_events[k];
        });
        const sortedCatStyles = {};
        Object.keys(cfg.category_styles || {}).sort().forEach((k) => {
            if (cfg.category_styles[k]) sortedCatStyles[k] = String(cfg.category_styles[k]);
        });
        return JSON.stringify({
            min_severity: String(cfg.min_severity || 'info'),
            default_style_mode: String(cfg.default_style_mode || 'creative_live'),
            category_styles: sortedCatStyles,
            address_user_as: String(cfg.address_user_as || 'Admin'),
            max_spoken_tokens: Number(cfg.max_spoken_tokens ?? 65),
            custom_instructions: String(cfg.custom_instructions || ''),
            quiet_hours_enabled: g.quiet_hours_enabled !== false,
            quiet_hours_start: String(g.quiet_hours_start || '23:30'),
            quiet_hours_end: String(g.quiet_hours_end || '08:00'),
            custom_events: sortedCustom,
            rules: sortedRules,
        });
    }

    function _suggestCopyName(sourceName) {
        const clean = String(sourceName || 'Companion Preset').trim() || 'Companion Preset';
        const existingLower = new Set(_companionPresets.map((p) => String(p.name || '').trim().toLowerCase()));
        let cand = `${clean} (Copy)`;
        if (!existingLower.has(cand.toLowerCase())) return cand;
        let idx = 2;
        while (existingLower.has(`${clean} (Copy ${idx})`.toLowerCase())) idx++;
        return `${clean} (Copy ${idx})`;
    }

    async function _postPresetMutation(url, { method = 'POST', body = {}, resetDirty = true, errPrefix = 'Preset error', failPrefix = 'Preset failed', notifySync = true, onSuccess }) {
        try {
            const fetchOpts = { method };
            if (method !== 'DELETE') {
                fetchOpts.headers = { 'Content-Type': 'application/json' };
                fetchOpts.body = JSON.stringify(body);
            }
            const res = await fetch(url, fetchOpts);
            const data = await res.json();
            if (res.ok && data.ok) {
                if (typeof NS.applyFullServerPayload === 'function') {
                    NS.applyFullServerPayload(data, { resetDirty });
                }
                if (onSuccess) onSuccess(data);
                if (notifySync && typeof NS._notifyPresetManagerSync === 'function') {
                    NS._notifyPresetManagerSync();
                }
            } else {
                NS.showStatus(`${errPrefix}: ` + (data.error || 'Unknown error'), true);
            }
        } catch (err) {
            NS.showStatus(`${failPrefix}: ` + err, true);
        }
    }

    NS.updatePresetDirtyState = function (cfgOverride) {
        const dirtyBadge = document.getElementById('cmp-preset-dirty-badge');
        const diffBtn = document.getElementById('cmp-preset-diff-btn');
        const panel = document.getElementById('cmp-preset-diff-panel');
        const cfg = cfgOverride || (NS.getConfig && NS.getConfig());
        if (!dirtyBadge) return;
        const curr = cfg ? _buildComparableSnapshot(cfg) : null;
        const sessionDirty = Boolean(_loadedSnapshot && curr && curr !== _loadedSnapshot);
        const serverDirty = Boolean(_serverPresetDiff && _serverPresetDiff.is_modified);
        if (!sessionDirty && !serverDirty) {
            dirtyBadge.style.display = 'none';
            if (diffBtn) diffBtn.style.display = 'none';
            if (panel) panel.style.display = 'none';
            return;
        }
        dirtyBadge.style.display = 'inline-flex';
        dirtyBadge.style.cursor = 'default';
        dirtyBadge.onclick = null;
        if (serverDirty) {
            const parts = [];
            if (_serverPresetDiff.changed_rules > 0) parts.push(`${_serverPresetDiff.changed_rules} rule${_serverPresetDiff.changed_rules === 1 ? '' : 's'}`);
            if (_serverPresetDiff.changed_settings && _serverPresetDiff.changed_settings.length) parts.push(`${_serverPresetDiff.changed_settings.length} setting${_serverPresetDiff.changed_settings.length === 1 ? '' : 's'}`);
            if (_serverPresetDiff.live_channels_label) parts.push(_serverPresetDiff.live_channels_label);
            const suffix = parts.length ? ` (${parts.join(' · ')})` : '';
            dirtyBadge.textContent = sessionDirty ? `● Modified${suffix}*` : `● Modified${suffix}`;
            dirtyBadge.title = _serverPresetDiff.summary || 'Differs from saved preset.';
            if (diffBtn) {
                diffBtn.style.display = 'inline-flex';
                const open = panel && panel.style.display !== 'none';
                diffBtn.innerHTML = open
                    ? '<i class="fas fa-eye-slash"></i> Hide Diff'
                    : '<i class="fas fa-code-compare"></i> View Diff';
            }
        } else {
            dirtyBadge.textContent = '● Modified (unsaved)';
            dirtyBadge.title = 'Rules or settings were modified in this session. Click Save / Update or New to keep them.';
            if (diffBtn) diffBtn.style.display = 'none';
            if (panel) panel.style.display = 'none';
        }
    };

    window.companionTogglePresetDiffPanel = function () {
        const panel = document.getElementById('cmp-preset-diff-panel');
        const diffBtn = document.getElementById('cmp-preset-diff-btn');
        if (!panel) return;
        const showing = panel.style.display !== 'none';
        if (showing) {
            panel.style.display = 'none';
            if (diffBtn) diffBtn.innerHTML = '<i class="fas fa-code-compare"></i> View Diff';
            return;
        }
        const d = _serverPresetDiff || {};
        const items = Array.isArray(d.changed_items) ? d.changed_items : [];
        const lines = Array.isArray(d.changed_details) ? d.changed_details : [];
        const esc = NS.escHtml || ((x) => String(x));
        let bodyHtml = '';
        if (items.length) {
            const rows = items.map((it) => `
                <li style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                    <span class="cmp-meta-pill" style="font-size:0.68rem;">${esc(it.category_label || it.category_id || 'Other')}</span>
                    <strong style="font-size:0.78rem; color:#f8fafc;">${esc(it.topic)}</strong>
                    <code style="font-size:0.75rem; color:#e2e8f0;">${esc(it.detail)}</code>
                    <button type="button" class="btn btn-secondary btn-sm" style="padding:1px 7px; font-size:0.7rem;"
                        onclick="window.companionOpenEventEditor && window.companionOpenEventEditor('${esc(it.topic)}')" title="Open event editor for ${esc(it.topic)}">
                        <i class="fas fa-pen"></i> Edit
                    </button>
                </li>`).join('');
            const extraSettings = (Array.isArray(d.changed_settings) && d.changed_settings.length)
                ? `<li style="font-size:0.76rem; color:#fcd34d;">settings changed: <code>${esc(d.changed_settings.join(', '))}</code></li>`
                : '';
            const extraMore = d.changed_rules > items.length
                ? `<li style="font-size:0.74rem; color:var(--muted);">...and ${d.changed_rules - items.length} more rule(s)</li>`
                : '';
            bodyHtml = `<ul style="margin:6px 0 0 4px; padding:0; list-style:none; display:flex; flex-direction:column; gap:6px;">${rows}${extraMore}${extraSettings}</ul>`;
        } else if (lines.length) {
            bodyHtml = `<ul style="margin:6px 0 0 18px; padding:0; display:flex; flex-direction:column; gap:3px; font-size:0.78rem; color:#e2e8f0;">${lines.map((ln) => `<li><code>${esc(ln)}</code></li>`).join('')}</ul>`;
        } else {
            bodyHtml = `<div style="font-size:0.78rem; color:var(--muted); margin-top:4px;">${esc(d.summary || 'No detailed changes available.')}</div>`;
        }
        panel.innerHTML = `
            <div style="display:flex; align-items:center; justify-content:space-between; gap:8px;">
                <strong style="font-size:0.8rem; color:#fcd34d;"><i class="fas fa-code-compare"></i> Differences vs "${esc(d.preset_name || d.preset_id || 'preset')}" (${esc(d.live_rules_active ?? '?')}/${esc(d.live_rules_total ?? '?')} rules · ${esc(d.live_channels_label || '?')})</strong>
                <button type="button" class="btn btn-sm btn-secondary" style="padding:2px 7px; font-size:0.7rem;" onclick="window.companionTogglePresetDiffPanel()">Close</button>
            </div>
            ${bodyHtml}`;
        panel.style.display = 'block';
        if (diffBtn) diffBtn.innerHTML = '<i class="fas fa-eye-slash"></i> Hide Diff';
    };

    NS.getCompanionPresets = () => _companionPresets;

    NS.renderCompanionPresetsBar = function (presetsList, activeId, opts) {
        _companionPresets = Array.isArray(presetsList) ? presetsList : [];
        if (opts && opts.defaultId) _defaultPresetId = opts.defaultId;
        if (opts && opts.activePresetDiff !== undefined) _serverPresetDiff = opts.activePresetDiff;
        const sel = document.getElementById('cmp-active-preset-select');
        const descEl = document.getElementById('cmp-preset-desc');
        const typeBadge = document.getElementById('cmp-preset-type-badge');
        const countBadge = document.getElementById('cmp-preset-count-badge');
        const renameBtn = document.getElementById('cmp-preset-rename-btn');
        const delBtn = document.getElementById('cmp-preset-delete-btn');
        const defBtn = document.getElementById('cmp-preset-default-btn');
        if (!sel) return;

        sel.innerHTML = '';
        const customGroup = document.createElement('optgroup');
        customGroup.label = '👤 My Custom Presets';
        const builtinGroup = document.createElement('optgroup');
        builtinGroup.label = '⚡ Built-in Companion Presets';

        let customCount = 0;
        let builtinCount = 0;
        _companionPresets.forEach((p) => {
            const opt = document.createElement('option');
            opt.value = p.id;
            const isDef = Boolean(p.is_default || p.id === _defaultPresetId);
            const starTag = isDef ? ' ⭐ [Default]' : '';
            const reqPacks = (p.required_flow_packs && p.required_flow_packs.length) ? p.required_flow_packs : (p.required_event_packs || []);
            const packNote = reqPacks.length
                ? ` · Req: ${reqPacks.join('+')}`
                : '';
            const chNote = p.channels_label ? ` · ${p.channels_label}` : '';
            const modTag = p.is_modified ? ' · Modified' : '';
            const fullLabel = `${p.name} [${p.rules_active}/${p.rules_total} rules${chNote}${packNote}${modTag}]${starTag}`;
            // Non-breaking spaces widen the native OS <select> popup slightly so trailing "[Default]" never kisses the right border
            opt.textContent = `${fullLabel}\u00A0\u00A0\u00A0\u00A0`;
            const extraDiff = p.diff_summary ? `\n${p.diff_summary}` : '';
            opt.title = (p.description ? `${fullLabel}\n${p.description}` : fullLabel) + extraDiff;
            if (p.is_builtin) {
                builtinCount++;
                builtinGroup.appendChild(opt);
            } else {
                customCount++;
                customGroup.appendChild(opt);
            }
        });

        if (customCount > 0) sel.appendChild(customGroup);
        if (builtinCount > 0) sel.appendChild(builtinGroup);

        const currentId = activeId || (_companionPresets[0] && _companionPresets[0].id) || 'hecos_default';
        sel.value = currentId;

        const activeObj = _companionPresets.find((p) => p.id === sel.value) || _companionPresets[0] || null;
        const isBuiltin = Boolean(activeObj && activeObj.is_builtin);
        const isDefActive = Boolean(activeObj && (activeObj.is_default || activeObj.id === _defaultPresetId));

        if (activeObj) {
            const actPacks = (activeObj.required_flow_packs && activeObj.required_flow_packs.length) ? activeObj.required_flow_packs : (activeObj.required_event_packs || []);
            const actNote = actPacks.length ? ` · Req: ${actPacks.join('+')}` : '';
            const actCh = (_serverPresetDiff && _serverPresetDiff.live_channels_label)
                ? ` · ${_serverPresetDiff.live_channels_label}`
                : (activeObj.channels_label ? ` · ${activeObj.channels_label}` : '');
            const actRules = (_serverPresetDiff && _serverPresetDiff.preset_id === activeObj.id)
                ? `${_serverPresetDiff.live_rules_active}/${_serverPresetDiff.live_rules_total} rules`
                : `${activeObj.rules_active}/${activeObj.rules_total} rules`;
            const actMod = (_serverPresetDiff && _serverPresetDiff.is_modified) ? ' · Modified' : '';
            const actDef = isDefActive ? ' ⭐ [Default]' : '';
            const diffLine = (_serverPresetDiff && _serverPresetDiff.summary) ? `\n${_serverPresetDiff.summary}` : '';
            sel.title = `${activeObj.name} [${actRules}${actCh}${actNote}${actMod}]${actDef}${activeObj.description ? '\n' + activeObj.description : ''}${diffLine}`;
        } else {
            sel.title = 'Select a Companion Rules Preset';
        }

        if (typeBadge) {
            if (!activeObj) {
                typeBadge.className = 'cmp-preset-pill is-neutral';
                typeBadge.textContent = 'No Preset';
            } else if (isBuiltin) {
                typeBadge.className = 'cmp-preset-pill is-builtin';
                typeBadge.textContent = 'Built-in';
            } else {
                typeBadge.className = 'cmp-preset-pill is-custom';
                typeBadge.textContent = 'Custom';
            }
        }
        if (countBadge) {
            countBadge.textContent = `${_companionPresets.length} presets`;
        }
        if (descEl) {
            descEl.textContent = activeObj && activeObj.description
                ? activeObj.description
                : 'Select a Companion Rules Preset or create custom configurations with New / Duplicate / Update.';
        }
        if (renameBtn) {
            renameBtn.classList.toggle('cmp-btn-muted', isBuiltin || !activeObj);
            renameBtn.title = isBuiltin
                ? 'Built-in presets cannot be renamed (use Duplicate to make an editable copy)'
                : 'Rename selected custom preset';
        }
        if (delBtn) {
            delBtn.classList.toggle('cmp-btn-muted', isBuiltin || !activeObj);
            delBtn.title = isBuiltin
                ? 'Built-in presets cannot be deleted (use Reset to restore defaults)'
                : 'Delete selected custom preset';
        }
        if (defBtn) {
            defBtn.classList.toggle('is-active', isDefActive);
            defBtn.innerHTML = isDefActive
                ? '<i class="fas fa-star"></i> Default'
                : '<i class="far fa-star"></i> Default';
            defBtn.title = isDefActive
                ? 'Currently marked as default fallback preset'
                : 'Mark selected preset as default fallback preset';
        }

        const cfg = (opts && opts.config) || (NS.getConfig && NS.getConfig());
        if (!opts || opts.resetDirty !== false || _loadedPresetId !== sel.value) {
            _loadedPresetId = sel.value;
            _loadedSnapshot = _buildComparableSnapshot(cfg);
        }
        NS.updatePresetDirtyState(cfg);
    };

    window.companionApplyPreset = async function (presetId, force = false) {
        const pid = String(presetId || document.getElementById('cmp-active-preset-select')?.value || '').trim();
        if (!pid) return;
        NS.showStatus(`Applying Companion Preset '${pid}'...`, false);
        try {
            const res = await fetch('/api/ext/companion/presets/apply', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ preset_id: pid, force: Boolean(force) }),
            });
            const data = await res.json();
            if (data.requires_dependencies) {
                NS._renderDependencyBanner({
                    requires_dependencies: true,
                    preset_id: pid,
                    preset_name: data.target_preset && data.target_preset.name,
                    dependency_report: data.dependency_report,
                });
                NS.showStatus(`Preset '${pid}' requires HPM packages to be installed first.`, true);
                return;
            }
            if (res.ok && data.ok) {
                if (typeof NS.applyFullServerPayload === 'function') {
                    NS.applyFullServerPayload(data);
                } else {
                    await window.companionLoadPanel(true);
                }
                NS._renderDependencyBanner(
                    data.dependency_report ? { preset_id: pid, dependency_report: data.dependency_report } : null
                );
                const nm = (data.applied_preset && data.applied_preset.name) || pid;
                NS.showStatus(`✓ Companion Preset applied: ${nm}`, false);
                NS.showToast(`Companion Preset active: ${nm}`, false);
                NS._notifyPresetManagerSync();
            } else {
                NS.showStatus('Apply preset error: ' + (data.error || 'Unknown error'), true);
            }
        } catch (err) {
            NS.showStatus('Apply preset failed: ' + err, true);
        }
    };

    window.companionNewPreset = async function () {
        const sel = document.getElementById('cmp-active-preset-select');
        const activeObj = _companionPresets.find((p) => p.id === (sel && sel.value));
        const defaultName = activeObj ? _suggestCopyName(activeObj.name) : 'My Custom Companion';
        const modalRes = await NS.promptModal({
            title: 'New Companion Preset',
            message: 'Save your current rules, custom events and settings as a reusable custom preset.',
            value: defaultName,
            placeholder: 'e.g. Senior Care Nonno Mario',
            showDescription: true,
            descriptionValue: activeObj ? (activeObj.description || '') : '',
            confirmLabel: 'Create Preset',
            iconClass: 'fas fa-plus-circle',
        });
        if (!modalRes || !modalRes.value) return;
        const enteredName = modalRes.value;
        const enteredDesc = modalRes.description || '';

        if (typeof window.companionSaveConfig === 'function') {
            await window.companionSaveConfig({ silent: true });
        }

        await _postPresetMutation('/api/ext/companion/presets/new', {
            body: { name: enteredName, description: enteredDesc },
            errPrefix: 'Create preset error',
            failPrefix: 'Create preset failed',
            onSuccess: (data) => {
                const savedNm = (data.saved_preset && data.saved_preset.name) || enteredName.trim();
                NS.showStatus(`✓ Created new custom preset: ${savedNm}`, false);
                NS.showToast(`Preset created: ${savedNm}`, false);
            },
        });
    };

    window.companionUpdatePreset = async function () {
        const sel = document.getElementById('cmp-active-preset-select');
        const activeId = (sel && sel.value) || 'hecos_default';
        const activeObj = _companionPresets.find((p) => p.id === activeId);

        if (!activeObj || activeObj.is_builtin) {
            const suggested = _suggestCopyName(activeObj ? activeObj.name : activeId);
            const modalRes = await NS.promptModal({
                title: 'Save As New Custom Preset',
                message: `Built-in preset "${activeObj ? activeObj.name : activeId}" is protected.\nEnter a name to save your current edits as a new editable custom preset:`,
                value: suggested,
                showDescription: true,
                descriptionValue: activeObj ? (activeObj.description || '') : '',
                confirmLabel: 'Save New',
                iconClass: 'fas fa-save',
            });
            if (!modalRes || !modalRes.value) return;
            if (typeof window.companionSaveConfig === 'function') {
                await window.companionSaveConfig({ silent: true });
            }
            await _postPresetMutation('/api/ext/companion/presets/new', {
                body: {
                    name: modalRes.value,
                    description: modalRes.description || (activeObj ? (activeObj.description || '') : ''),
                },
                errPrefix: 'Save preset error',
                failPrefix: 'Save preset failed',
                onSuccess: (dataNew) => {
                    const nm = (dataNew.saved_preset && dataNew.saved_preset.name) || modalRes.value;
                    NS.showStatus(`✓ Saved as new custom preset: ${nm}`, false);
                    NS.showToast(`Preset saved: ${nm}`, false);
                },
            });
            return;
        }

        if (typeof window.companionSaveConfig === 'function') {
            await window.companionSaveConfig({ silent: true });
        }

        await _postPresetMutation('/api/ext/companion/presets/save', {
            body: {
                id: activeId,
                name: activeObj.name,
                description: activeObj.description || '',
                strict_update: true,
            },
            errPrefix: 'Update preset error',
            failPrefix: 'Update preset failed',
            onSuccess: () => {
                const updBtn = document.getElementById('cmp-preset-update-btn');
                if (updBtn) {
                    const orig = updBtn.innerHTML;
                    updBtn.innerHTML = '<i class="fas fa-check"></i> Saved!';
                    setTimeout(() => { updBtn.innerHTML = orig; }, 1400);
                }
                NS.showStatus(`✓ Updated preset: ${activeObj.name}`, false);
                NS.showToast(`Preset updated: ${activeObj.name}`, false);
            },
        });
    };

    window.companionRenamePreset = async function () {
        const sel = document.getElementById('cmp-active-preset-select');
        const activeId = (sel && sel.value) || '';
        const activeObj = _companionPresets.find((p) => p.id === activeId);
        if (!activeObj) return;
        if (activeObj.is_builtin) {
            NS.showStatus('Built-in presets cannot be renamed. Use Duplicate or New to create an editable custom copy.', true);
            return;
        }
        const modalRes = await NS.promptModal({
            title: 'Rename Custom Preset',
            message: `Rename custom preset "${activeObj.name}" to:`,
            value: activeObj.name,
            confirmLabel: 'Rename',
            iconClass: 'fas fa-edit',
        });
        if (!modalRes || !modalRes.value || modalRes.value === activeObj.name) return;
        const entered = modalRes.value;

        await _postPresetMutation('/api/ext/companion/presets/rename', {
            body: { old_id: activeId, new_name: entered.trim() },
            errPrefix: 'Rename failed',
            failPrefix: 'Rename error',
            onSuccess: (data) => {
                const newNm = (data.renamed_preset && data.renamed_preset.name) || entered.trim();
                NS.showStatus(`✓ Preset renamed to "${newNm}".`, false);
                NS.showToast(`Renamed: ${newNm}`, false);
            },
        });
    };

    window.companionDuplicatePreset = async function () {
        const sel = document.getElementById('cmp-active-preset-select');
        const activeId = (sel && sel.value) || 'hecos_default';
        const activeObj = _companionPresets.find((p) => p.id === activeId);
        const suggested = _suggestCopyName(activeObj ? activeObj.name : activeId);
        const modalRes = await NS.promptModal({
            title: 'Duplicate Preset',
            message: `Duplicate "${activeObj ? activeObj.name : activeId}" into a new editable custom preset:`,
            value: suggested,
            confirmLabel: 'Duplicate',
            iconClass: 'fas fa-copy',
        });
        if (!modalRes || !modalRes.value) return;
        const entered = modalRes.value;

        await _postPresetMutation('/api/ext/companion/presets/duplicate', {
            body: { source_id: activeId, new_name: entered.trim() },
            errPrefix: 'Duplicate failed',
            failPrefix: 'Duplicate error',
            onSuccess: (data) => {
                const dupNm = (data.duplicated_preset && data.duplicated_preset.name) || entered.trim();
                NS.showStatus(`✓ Duplicated as custom preset: ${dupNm}`, false);
                NS.showToast(`Duplicated: ${dupNm}`, false);
            },
        });
    };

    window.companionResetPreset = async function () {
        const sel = document.getElementById('cmp-active-preset-select');
        const activeId = (sel && sel.value) || 'hecos_default';
        const activeObj = _companionPresets.find((p) => p.id === activeId);
        const label = activeObj ? activeObj.name : activeId;
        const msg = (activeObj && activeObj.is_builtin)
            ? `Restore built-in preset "${label}" to factory defaults and discard unsaved edits?`
            : `Reload saved parameters of "${label}" and discard unsaved edits?`;
        const confirmed = await NS.confirmModal({
            title: (activeObj && activeObj.is_builtin) ? 'Reset Built-in Preset' : 'Reload Saved Preset',
            message: msg,
            confirmLabel: 'Reset',
            danger: Boolean(activeObj && activeObj.is_builtin),
            iconClass: 'fas fa-undo',
        });
        if (!confirmed) return;

        await _postPresetMutation(`/api/ext/companion/presets/${encodeURIComponent(activeId)}/reset`, {
            body: { factory: Boolean(activeObj && activeObj.is_builtin) },
            errPrefix: 'Reset preset error',
            failPrefix: 'Reset preset failed',
            onSuccess: () => {
                NS.showStatus(`✓ Preset "${label}" restored cleanly.`, false);
            },
        });
    };

    window.companionToggleDefaultPreset = async function () {
        const sel = document.getElementById('cmp-active-preset-select');
        const activeId = (sel && sel.value) || 'hecos_default';
        await _postPresetMutation(`/api/ext/companion/presets/${encodeURIComponent(activeId)}/default`, {
            resetDirty: false,
            notifySync: false,
            errPrefix: 'Default toggle failed',
            failPrefix: 'Default toggle error',
            onSuccess: (data) => {
                const defId = data.default_companion_preset || activeId;
                NS.showStatus(`⭐ Startup default preset: ${defId}`, false);
                NS.showToast(`Default preset: ${defId}`, false);
            },
        });
    };

    window.companionDeletePreset = async function () {
        const sel = document.getElementById('cmp-active-preset-select');
        const activeId = (sel && sel.value) || '';
        const activeObj = _companionPresets.find((p) => p.id === activeId);
        if (!activeId || !activeObj) return;
        if (activeObj.is_builtin) {
            NS.showStatus('Built-in presets cannot be deleted (use Reset to restore factory defaults).', true);
            return;
        }
        const confirmed = await NS.confirmModal({
            title: 'Delete Custom Preset',
            message: `Are you sure you want to permanently delete "${activeObj.name}"?`,
            confirmLabel: 'Delete',
            danger: true,
            iconClass: 'fas fa-trash-alt',
        });
        if (!confirmed) return;

        await _postPresetMutation(`/api/ext/companion/presets/${encodeURIComponent(activeId)}`, {
            method: 'DELETE',
            errPrefix: 'Delete preset error',
            failPrefix: 'Delete preset failed',
            onSuccess: () => {
                NS.showStatus('✓ Custom preset deleted.', false);
            },
        });
    };

    // Legacy function aliases retained cleanly
    window.companionSaveCurrentPreset = function (saveAsNew) {
        return saveAsNew ? window.companionNewPreset() : window.companionUpdatePreset();
    };
    window.companionDeleteOrResetPreset = function () {
        const sel = document.getElementById('cmp-active-preset-select');
        const activeObj = _companionPresets.find((p) => p.id === (sel && sel.value));
        return (activeObj && activeObj.is_builtin) ? window.companionResetPreset() : window.companionDeletePreset();
    };
})();
