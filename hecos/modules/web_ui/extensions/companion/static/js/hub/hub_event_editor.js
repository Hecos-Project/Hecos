/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_event_editor.js
 * Dynamic Proactive Event Manager controller:
 *   + New Event / Edit / Duplicate (Clone) / Export JSON / Import JSON / Reset Built-in / Delete
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    let _editingTopic = null;
    let _editingMeta = null;

    window.companionAddConditionRow = function (cond) {
        const host = document.getElementById('cmp-ev-flt-extra-rows');
        if (!host) return;
        const c = (cond && typeof cond === 'object') ? cond : {};
        const row = document.createElement('div');
        row.className = 'cmp-ev-flt-extra-row';
        row.style.cssText = 'display:grid; grid-template-columns:1fr 130px 1.4fr auto; gap:8px; align-items:center;';
        const esc = NS.escHtml || ((x) => String(x));
        const opVal = String(c.operator || 'contains').toLowerCase();
        const opts = [
            ['contains', 'contains'],
            ['equals', 'equals'],
            ['not_contains', 'does not contain'],
            ['gte', '&gt;= (number)'],
            ['lte', '&lt;= (number)'],
            ['gt', '&gt; (number)'],
            ['lt', '&lt; (number)'],
        ].map(([v, lbl]) => `<option value="${v}"${v === opVal ? ' selected' : ''}>${lbl}</option>`).join('');
        row.innerHTML = `
            <input type="text" class="cmp-ev-flt-x-field" list="cmp-ev-payload-fields-dl" placeholder="Payload field" value="${esc(c.field || '')}">
            <select class="cmp-ev-flt-x-op">${opts}</select>
            <input type="text" class="cmp-ev-flt-x-value" placeholder="Value (CSV supported)" value="${esc(c.value !== undefined ? String(c.value) : '')}">
            <button type="button" class="btn btn-sm btn-secondary" title="Remove condition" onclick="this.parentElement.remove();" style="padding:4px 8px;">
                <i class="fas fa-times"></i>
            </button>`;
        host.appendChild(row);
    };

    function suggestDuplicateTopic(srcTopic) {
        const catalog = (NS.getCatalog && NS.getCatalog()) || {};
        const base = String(srcTopic || 'event').toLowerCase().replace(/^custom\./, '').replace(/[^a-z0-9_]+/g, '_').slice(0, 44);
        let cand = `custom.${base}_copy`;
        let n = 2;
        while (catalog[cand]) { cand = `custom.${base}_copy_${n++}`; }
        return cand;
    }

    window.companionAutoFillEventTopic = function () {
        if (_editingTopic) return;
        const topicEl = document.getElementById('cmp-ev-topic');
        const labelEl = document.getElementById('cmp-ev-label');
        const catEl = document.getElementById('cmp-ev-category');
        if (!topicEl || !labelEl || topicEl.dataset.userEdited === '1') return;
        const cat = (catEl && catEl.value) || 'custom';
        const slug = String(labelEl.value || '').trim().toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 42);
        topicEl.value = slug ? `${cat === 'other' ? 'custom' : cat}.${slug}` : '';
    };

    window.companionOpenEventEditor = function (topic, opts) {
        const duplicate = Boolean(opts && opts.duplicate);
        const ui = NS.EventEditorUI;
        const bg = ui.ensureEditorModal();
        ui.showModalError('');
        const catalog = (NS.getCatalog && NS.getCatalog()) || {};
        const cfg = (NS.getConfig && NS.getConfig()) || {};
        const rules = cfg.rules || {};
        const srcMeta = topic ? (catalog[topic] || null) : null;
        const srcRule = topic ? (rules[topic] || null) : null;

        _editingTopic = (!duplicate && srcMeta) ? topic : null;
        _editingMeta = duplicate ? null : srcMeta;

        const titleEl = document.getElementById('cmp-ev-modal-title');
        if (titleEl) {
            if (duplicate && srcMeta) titleEl.textContent = `Duplicate Event: ${topic}`;
            else titleEl.textContent = _editingTopic ? `Edit Event: ${topic}` : 'New Dynamic Proactive Event';
        }

        const resetBtn = document.getElementById('cmp-ev-reset-builtin-btn');
        if (resetBtn) {
            const canResetBuiltin = Boolean(!duplicate && srcMeta && srcMeta.is_builtin && srcMeta.is_overridden_builtin);
            resetBtn.style.display = canResetBuiltin ? 'inline-flex' : 'none';
        }

        const topicInput = document.getElementById('cmp-ev-topic');
        if (topicInput) {
            if (duplicate && srcMeta) {
                topicInput.value = suggestDuplicateTopic(srcMeta.id);
                topicInput.readOnly = false;
                topicInput.dataset.userEdited = '1';
            } else {
                topicInput.value = srcMeta ? srcMeta.id : '';
                topicInput.readOnly = Boolean(_editingTopic);
                topicInput.dataset.userEdited = _editingTopic ? '1' : '0';
            }
            topicInput.oninput = () => { topicInput.dataset.userEdited = '1'; ui.showModalError(''); };
        }

        const catSel = document.getElementById('cmp-ev-category');
        if (catSel) {
            const cats = (NS.getCategories && NS.getCategories()) || {};
            const esc = NS.escHtml || ((x) => String(x));
            const entries = Object.entries(cats).sort((a, b) => (a[1].order || 99) - (b[1].order || 99));
            if (entries.length) {
                catSel.innerHTML = entries.map(([cid, cmeta]) => {
                    const lbl = (NS.pickLocalizedLabel ? NS.pickLocalizedLabel(cmeta, cid) : (cmeta.label_en || cid));
                    return `<option value="${esc(cid)}">${esc(lbl)}</option>`;
                }).join('');
            }
        }

        const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v ?? ''; };
        const labelDisplay = srcMeta
            ? (NS.pickLocalizedLabel ? NS.pickLocalizedLabel(srcMeta, srcMeta.id) : (srcMeta.label_en || srcMeta.id))
            : '';
        setVal('cmp-ev-label', duplicate && labelDisplay ? `${labelDisplay} (Copy)` : labelDisplay);
        setVal('cmp-ev-description', (srcMeta && srcMeta.description) || '');
        setVal('cmp-ev-category', srcMeta ? (srcMeta.category || 'care') : 'other');
        setVal('cmp-ev-severity', (srcRule && srcRule.severity) || (srcMeta && srcMeta.severity) || 'info');
        setVal('cmp-ev-trigger-type', srcMeta ? (srcMeta.trigger_type || 'manual') : 'bus_event');
        setVal('cmp-ev-precision-mode', (srcRule && srcRule.precision_mode) || '');
        setVal('cmp-ev-cooldown', (srcRule && srcRule.cooldown_sec !== undefined) ? srcRule.cooldown_sec : 300);
        setVal('cmp-ev-debounce', (srcRule && srcRule.debounce_sec !== undefined) ? srcRule.debounce_sec : 0);
        setVal('cmp-ev-timer', (srcRule && srcRule.timer_sec !== undefined) ? srcRule.timer_sec : 0);
        setVal('cmp-ev-tw-start', (srcRule && srcRule.time_window_start) || '');
        setVal('cmp-ev-tw-end', (srcRule && srcRule.time_window_end) || '');
        const twDays = (srcRule && Array.isArray(srcRule.time_window_days)) ? srcRule.time_window_days.map(String) : [];
        document.querySelectorAll('.cmp-ev-tw-day-pill').forEach((btn) => {
            const on = twDays.includes(btn.dataset.evTwDay);
            btn.classList.toggle('is-active', on);
            btn.setAttribute('aria-pressed', on ? 'true' : 'false');
        });

        const enCb = document.getElementById('cmp-ev-enabled');
        if (enCb) enCb.checked = srcRule ? Boolean(srcRule.enabled) : true;

        ui.setActiveChannels(srcRule && Array.isArray(srcRule.channels)
            ? srcRule.channels
            : ((srcMeta && srcMeta.default_channels) || ['voice_tts', 'webui_chat']));

        const tCfg = (srcMeta && srcMeta.trigger_config) || {};
        setVal('cmp-ev-time', tCfg.time || '09:00');
        ui.setActiveDays(tCfg.days || []);
        setVal('cmp-ev-interval-min', tCfg.every_minutes || 120);
        setVal('cmp-ev-inactivity-min', tCfg.inactivity_minutes || 180);
        setVal('cmp-ev-win-start', tCfg.active_start || '09:00');
        setVal('cmp-ev-win-end', tCfg.active_end || '21:00');
        setVal('cmp-ev-directive', (srcMeta && srcMeta.llm_directive) || '');

        const mf = (srcRule && srcRule.match_filter && Object.keys(srcRule.match_filter).length)
            ? srcRule.match_filter
            : ((srcMeta && srcMeta.match_filter) || {});
        const extraHost = document.getElementById('cmp-ev-flt-extra-rows');
        if (extraHost) extraHost.innerHTML = '';
        if (Array.isArray(mf.conditions) && mf.conditions.length) {
            setVal('cmp-ev-flt-logic', String(mf.logic || 'AND').toUpperCase() === 'OR' ? 'OR' : 'AND');
            const first = mf.conditions[0] || {};
            setVal('cmp-ev-flt-field', first.field || '');
            setVal('cmp-ev-flt-op', first.operator || 'contains');
            setVal('cmp-ev-flt-value', first.value !== undefined ? String(first.value) : '');
            mf.conditions.slice(1).forEach((c) => window.companionAddConditionRow(c));
        } else {
            setVal('cmp-ev-flt-logic', 'AND');
            setVal('cmp-ev-flt-field', mf.field || '');
            setVal('cmp-ev-flt-op', mf.operator || 'contains');
            setVal('cmp-ev-flt-value', mf.value !== undefined ? String(mf.value) : '');
        }

        const exAct = (srcRule && srcRule.execution_action) || (srcMeta && srcMeta.execution_action) || 'none';
        const exMode = (srcRule && srcRule.execution_mode) || (srcMeta && srcMeta.execution_mode) || 'after_append';
        const exSup = (srcRule && srcRule.suppress_if_empty !== null && srcRule.suppress_if_empty !== undefined)
            ? Boolean(srcRule.suppress_if_empty)
            : Boolean(srcMeta && srcMeta.suppress_if_empty);
        const exP = (srcRule && srcRule.execution_params && Object.keys(srcRule.execution_params).length)
            ? srcRule.execution_params
            : ((srcMeta && srcMeta.execution_params) || {});

        setVal('cmp-ev-exec-action', exAct === 'generate_image' ? 'run_slash_command' : exAct);
        setVal('cmp-ev-exec-mode', exMode);
        const supCb = document.getElementById('cmp-ev-exec-suppress-empty');
        if (supCb) supCb.checked = exSup;

        const cmdInit = exAct === 'generate_image' ? `/img ${exP.prompt || '{text}'}` : (exP.command || '');
        setVal('cmp-ev-exec-cmd', cmdInit);
        const cmdSplit = String(cmdInit).trim().match(/^(\/\S+)(?:\s+([\s\S]*))?$/);
        setVal('cmp-ev-exec-cmd-args', cmdSplit ? (cmdSplit[2] || '') : '');
        setVal('cmp-ev-exec-tool-args', exP.args ? (typeof exP.args === 'string' ? exP.args : JSON.stringify(exP.args, null, 2)) : '{}');
        setVal('cmp-ev-exec-shell-cmd', exAct === 'run_shell_command' ? (exP.command || '') : '');
        setVal('cmp-ev-exec-shell-cwd', exP.cwd || '');
        setVal('cmp-ev-exec-shell-timeout', exP.timeout_sec || 30);
        const shShowCb = document.getElementById('cmp-ev-exec-shell-show');
        if (shShowCb) shShowCb.checked = exP.show_output_in_chat !== false;
        setVal('cmp-ev-exec-flow', exP.flow_id || '');

        let tplVal = '';
        if (srcRule && srcRule.fallback_template) tplVal = srcRule.fallback_template;
        else if (srcMeta && !srcMeta.is_builtin) {
            const tpls = srcMeta.templates || {};
            tplVal = tpls.it || tpls.en || tpls.es || '';
        }
        setVal('cmp-ev-template', tplVal);
        if (NS.SoundCues && typeof NS.SoundCues.populateEventEditorSelect === 'function') {
            NS.SoundCues.populateEventEditorSelect((srcRule && srcRule.sound_file) || '');
        }

        window.companionSyncEditorDynamicFields();
        const srcHelper = NS.EventEditorSources;
        if (srcHelper) {
            srcHelper.renderParamsSchema((srcMeta && srcMeta.params_schema) || [], (srcRule && srcRule.params) || {});
            srcHelper.renderPlaceholderChips((srcMeta && srcMeta.payload_fields) || []);
            srcHelper.ensureSourcesLoaded(false).then(() => {
                const boundTopic = (tCfg && tCfg.source_topic) || (srcMeta ? srcMeta.id : '');
                srcHelper.populateBusDropdowns(boundTopic);
                srcHelper.populateMetricSpecs(tCfg);
            });
        }
        const tgtHelper = NS.EventEditorTargets;
        if (tgtHelper) {
            tgtHelper.renderExecPlaceholders((srcMeta && srcMeta.payload_fields) || []);
            tgtHelper.ensureTargetsLoaded(false).then(() => {
                tgtHelper.populatePickers({ ...exP, command: cmdInit });
            });
        }
        if (NS.BlocksEditor) {
            const autoOpenBlocks = Boolean(!duplicate && (
                (tCfg && tCfg.flow_graph_mode === 'advanced')
                || exAct === 'trigger_flow'
            ));
            NS.BlocksEditor.loadForTopic(duplicate ? '' : (_editingTopic || ''), autoOpenBlocks);
        }
        bg.classList.add('show');
        setTimeout(() => { document.getElementById('cmp-ev-label')?.focus(); }, 40);
    };

    window.companionCloseEventEditor = function () {
        if (typeof window.companionStopSound === 'function') window.companionStopSound(true);
        const bg = document.getElementById('cmp-event-editor-modal');
        if (bg) bg.classList.remove('show');
        if (NS.EventEditorUI) NS.EventEditorUI.showModalError('');
        if (NS.BlocksEditor) NS.BlocksEditor.reset();
        _editingTopic = null;
        _editingMeta = null;
    };

    window.companionSaveEventFromEditor = async function (runTestAfter = false) {
        const ui = NS.EventEditorUI;
        ui.showModalError('');
        const useBlocks = Boolean(NS.BlocksEditor && NS.BlocksEditor.getMode() === 'blocks');
        const parsed = NS.EventEditorPayload.readAndValidatePayload({
            editingTopic: _editingTopic,
            editingMeta: _editingMeta,
            skipExecValidation: useBlocks,
        });
        if (!parsed.ok) {
            ui.showModalError(parsed.error || 'Please review the highlighted fields.');
            if (parsed.focusId) document.getElementById(parsed.focusId)?.focus();
            return;
        }
        const saveBtn = document.getElementById('cmp-ev-save-btn');
        const testBtn = document.getElementById('cmp-ev-save-test-btn');
        if (saveBtn) saveBtn.disabled = true;
        if (testBtn) testBtn.disabled = true;
        try {
            let res;
            let data;
            if (useBlocks) {
                const tree = NS.BlocksEditor.getTree();
                res = await fetch(`/api/ext/companion/events/${encodeURIComponent(parsed.topic)}/pipeline`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        tree,
                        event: parsed.payload.event,
                        rule: parsed.payload.rule,
                    }),
                });
                data = await res.json();
                if (res.ok && data.ok) {
                    NS.BlocksEditor.setLastSavedMeta(data);
                    const savedTopic = data.topic || parsed.topic;
                    window.companionCloseEventEditor();
                    if (typeof NS.applyFullServerPayload === 'function') NS.applyFullServerPayload(data, { resetDirty: false });
                    NS.showStatus(`✓ Saved Logic & Blocks for '${savedTopic}' -> Flow '${data.flow_id}'.`, false);
                    if (runTestAfter && typeof window.companionRunQuickTest === 'function') window.companionRunQuickTest(savedTopic, false);
                    return;
                }
            } else {
                res = await fetch('/api/ext/companion/events', {
                    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(parsed.payload),
                });
                data = await res.json();
                if (res.ok && data.ok) {
                    const savedTopic = (data.saved_event && data.saved_event.id) || parsed.topic;
                    window.companionCloseEventEditor();
                    if (typeof NS.applyFullServerPayload === 'function') NS.applyFullServerPayload(data, { resetDirty: false });
                    NS.showStatus(`✓ Saved dynamic event '${savedTopic}'.`, false);
                    if (runTestAfter && typeof window.companionRunQuickTest === 'function') window.companionRunQuickTest(savedTopic, false);
                    return;
                }
            }
            ui.showModalError((data && data.error) || 'Unknown error while saving event.');
        } catch (err) {
            ui.showModalError('Save event failed: ' + err);
        } finally {
            if (saveBtn) saveBtn.disabled = false;
            if (testBtn) testBtn.disabled = false;
        }
    };

    window.companionOpenEventInFlows = async function (topic) {
        if (!topic) return;
        try {
            const res = await fetch(`/api/ext/companion/events/${encodeURIComponent(topic)}/open-in-flows`, { method: 'POST' });
            const data = await res.json();
            if (res.ok && data.ok && data.url) {
                window.open(data.url, '_blank');
                NS.showStatus(`✓ Synced '${topic}' -> Flow '${data.flow_id}'.`, false);
            } else {
                NS.showStatus('Open in Flows error: ' + (data.error || 'Flows unavailable'), true);
            }
        } catch (err) {
            NS.showStatus('Open in Flows failed: ' + err, true);
        }
    };

    window.companionOpenCurrentInFlows = async function () {
        const ui = NS.EventEditorUI;
        ui.showModalError('');
        const useBlocks = Boolean(NS.BlocksEditor && NS.BlocksEditor.getMode() === 'blocks');
        const parsed = NS.EventEditorPayload.readAndValidatePayload({
            editingTopic: _editingTopic,
            editingMeta: _editingMeta,
            skipExecValidation: useBlocks,
        });
        if (!parsed.ok) {
            ui.showModalError(parsed.error || 'Complete the required fields before opening in Flows.');
            if (parsed.focusId) document.getElementById(parsed.focusId)?.focus();
            return;
        }
        try {
            let res;
            if (useBlocks) {
                res = await fetch(`/api/ext/companion/events/${encodeURIComponent(parsed.topic)}/pipeline`, {
                    method: 'POST', headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ tree: NS.BlocksEditor.getTree(), event: parsed.payload.event, rule: parsed.payload.rule }),
                });
            } else {
                res = await fetch('/api/ext/companion/events', {
                    method: 'POST', headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ ...parsed.payload, sync_to_flows: true }),
                });
            }
            const data = await res.json();
            if (!res.ok || !data.ok) {
                ui.showModalError(data.error || 'Could not save event before opening in Flows.');
                return;
            }
            const savedTopic = data.topic || (data.saved_event && data.saved_event.id) || parsed.topic;
            window.companionCloseEventEditor();
            if (typeof NS.applyFullServerPayload === 'function') NS.applyFullServerPayload(data, { resetDirty: false });
            await window.companionOpenEventInFlows(savedTopic);
        } catch (err) {
            ui.showModalError('Open in Flows failed: ' + err);
        }
    };

    window.companionExportEvent = function (topic) {
        if (!topic) return;
        const url = `/api/ext/companion/events/export?topic=${encodeURIComponent(topic)}`;
        const a = document.createElement('a');
        a.href = url;
        a.download = `${String(topic).replace(/[^a-z0-9._-]+/gi, '_')}.yaml`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        NS.showStatus(`✓ Exported '${topic}' as Flows-compatible YAML.`, false);
    };

    window.companionExportAllEvents = function () {
        const url = '/api/ext/companion/events/export?scope=custom';
        const a = document.createElement('a');
        a.href = url;
        a.download = 'hecos_proactive_events.yaml';
        document.body.appendChild(a);
        a.click();
        a.remove();
        NS.showStatus('✓ Exported proactive events as YAML.', false);
    };

    window.companionImportEventFile = function () {
        const inp = document.createElement('input');
        inp.type = 'file';
        inp.accept = '.yaml,.yml,.json,text/yaml,application/x-yaml,application/json';
        inp.onchange = async () => {
            const file = inp.files && inp.files[0];
            if (!file) return;
            try {
                const rawText = await file.text();
                const res = await fetch('/api/ext/companion/events/import', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ yaml: rawText }),
                });
                const data = await res.json();
                if (res.ok && data.ok) {
                    if (typeof NS.applyFullServerPayload === 'function') NS.applyFullServerPayload(data, { resetDirty: false });
                    const ids = Array.isArray(data.imported_events) ? data.imported_events : [];
                    NS.showStatus(`✓ Imported ${ids.length || 1} event(s) from YAML/JSON.`, false);
                } else {
                    NS.showStatus('Import error: ' + (data.error || 'Unknown error'), true);
                }
            } catch (err) {
                NS.showStatus('Import failed: ' + err.message, true);
            }
        };
        inp.click();
    };

    window.companionResetBuiltinEventFromEditor = async function () {
        if (!_editingTopic) return;
        const topic = _editingTopic;
        const confirmed = await NS.confirmModal({
            title: 'Reset Built-in Event',
            message: `Discard custom edits on "${topic}" and restore its factory trigger, action, and templates?`,
            confirmLabel: 'Restore Built-in',
            iconClass: 'fas fa-rotate-left',
        });
        if (!confirmed) return;
        try {
            const res = await fetch(`/api/ext/companion/events/${encodeURIComponent(topic)}/reset`, { method: 'POST' });
            const data = await res.json();
            if (res.ok && data.ok) {
                window.companionCloseEventEditor();
                if (typeof NS.applyFullServerPayload === 'function') NS.applyFullServerPayload(data, { resetDirty: false });
                NS.showStatus(`✓ Restored built-in event '${topic}' to factory defaults.`, false);
            } else {
                NS.EventEditorUI.showModalError(data.error || 'Could not reset built-in event.');
            }
        } catch (err) {
            NS.EventEditorUI.showModalError('Reset failed: ' + err);
        }
    };

    window.companionDeleteCustomEvent = async function (topic) {
        if (!topic) return;
        const confirmed = await NS.confirmModal({
            title: 'Delete Custom Event',
            message: `Delete custom event "${topic}" from the active rules matrix?`,
            confirmLabel: 'Delete',
            danger: true,
            iconClass: 'fas fa-trash-alt',
        });
        if (!confirmed) return;
        try {
            const res = await fetch(`/api/ext/companion/events/${encodeURIComponent(topic)}`, { method: 'DELETE' });
            const data = await res.json();
            if (res.ok && data.ok) {
                if (typeof NS.applyFullServerPayload === 'function') NS.applyFullServerPayload(data, { resetDirty: false });
                NS.showStatus(`✓ Deleted custom event '${topic}'.`, false);
            } else {
                NS.showStatus('Delete event error: ' + (data.error || 'Unknown error'), true);
            }
        } catch (err) {
            NS.showStatus('Delete event failed: ' + err, true);
        }
    };
})();
