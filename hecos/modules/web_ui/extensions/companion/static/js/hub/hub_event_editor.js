/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_event_editor.js
 * Dynamic Proactive Event Editor controller (+ New Event / Edit / Reset Built-in / Delete).
 * Delegates DOM & hint rendering to hub_event_editor_ui.js (NS.EventEditorUI).
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    let _editingTopic = null;
    let _editingMeta = null;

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

    window.companionOpenEventEditor = function (topic) {
        const ui = NS.EventEditorUI;
        const bg = ui.ensureEditorModal();
        ui.showModalError('');
        const catalog = (NS.getCatalog && NS.getCatalog()) || {};
        const cfg = (NS.getConfig && NS.getConfig()) || {};
        const rules = cfg.rules || {};
        const existingMeta = topic ? (catalog[topic] || null) : null;
        const existingRule = topic ? (rules[topic] || null) : null;

        _editingTopic = existingMeta ? topic : null;
        _editingMeta = existingMeta;

        const titleEl = document.getElementById('cmp-ev-modal-title');
        if (titleEl) titleEl.textContent = _editingTopic ? `Edit Event: ${topic}` : 'New Dynamic Proactive Event';

        const resetBtn = document.getElementById('cmp-ev-reset-builtin-btn');
        if (resetBtn) {
            const canResetBuiltin = Boolean(existingMeta && existingMeta.is_builtin && existingMeta.is_overridden_builtin);
            resetBtn.style.display = canResetBuiltin ? 'inline-flex' : 'none';
        }

        const topicInput = document.getElementById('cmp-ev-topic');
        if (topicInput) {
            topicInput.value = existingMeta ? existingMeta.id : '';
            topicInput.readOnly = Boolean(_editingTopic);
            topicInput.dataset.userEdited = _editingTopic ? '1' : '0';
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
        const labelDisplay = existingMeta
            ? (NS.pickLocalizedLabel ? NS.pickLocalizedLabel(existingMeta, existingMeta.id) : (existingMeta.label_en || existingMeta.id))
            : '';
        setVal('cmp-ev-label', labelDisplay);
        setVal('cmp-ev-description', (existingMeta && existingMeta.description) || '');
        setVal('cmp-ev-category', existingMeta ? (existingMeta.category || 'care') : 'care');
        setVal('cmp-ev-severity', (existingRule && existingRule.severity) || (existingMeta && existingMeta.severity) || 'info');
        setVal('cmp-ev-trigger-type', existingMeta ? (existingMeta.trigger_type || 'manual') : 'daily_time');
        const cdVal = (existingRule && existingRule.cooldown_sec !== undefined) ? existingRule.cooldown_sec : 300;
        setVal('cmp-ev-cooldown', cdVal);

        const enCb = document.getElementById('cmp-ev-enabled');
        if (enCb) enCb.checked = existingRule ? Boolean(existingRule.enabled) : true;

        ui.setActiveChannels(existingRule && Array.isArray(existingRule.channels)
            ? existingRule.channels
            : ((existingMeta && existingMeta.default_channels) || ['voice_tts', 'webui_chat']));

        const tCfg = (existingMeta && existingMeta.trigger_config) || {};
        setVal('cmp-ev-time', tCfg.time || '09:00');
        ui.setActiveDays(tCfg.days || []);
        setVal('cmp-ev-interval-min', tCfg.every_minutes || 120);
        setVal('cmp-ev-inactivity-min', tCfg.inactivity_minutes || 180);
        setVal('cmp-ev-win-start', tCfg.active_start || '09:00');
        setVal('cmp-ev-win-end', tCfg.active_end || '21:00');

        const aType = (existingMeta && existingMeta.context_action) || 'none';
        const aParams = (existingMeta && existingMeta.action_params) || {};
        setVal('cmp-ev-action-type', aType);
        const rawTags = aParams.tags_filter;
        setVal('cmp-ev-tags-filter', Array.isArray(rawTags) ? rawTags.join(', ') : (rawTags || ''));
        setVal('cmp-ev-search-query', aParams.query || '');
        setVal('cmp-ev-action-goal', aParams.summary_goal || aParams.question_hint || '');
        setVal('cmp-ev-directive', (existingMeta && existingMeta.llm_directive) || '');

        let tplVal = '';
        if (existingRule && existingRule.fallback_template) {
            tplVal = existingRule.fallback_template;
        } else if (existingMeta && !existingMeta.is_builtin) {
            const tpls = existingMeta.templates || {};
            tplVal = tpls.it || tpls.en || tpls.es || '';
        }
        setVal('cmp-ev-template', tplVal);

        window.companionSyncEditorDynamicFields();
        bg.classList.add('show');
        setTimeout(() => { document.getElementById('cmp-ev-label')?.focus(); }, 40);
    };

    window.companionCloseEventEditor = function () {
        const bg = document.getElementById('cmp-event-editor-modal');
        if (bg) bg.classList.remove('show');
        if (NS.EventEditorUI) NS.EventEditorUI.showModalError('');
        _editingTopic = null;
        _editingMeta = null;
    };

    window.companionSaveEventFromEditor = async function (runTestAfter = false) {
        const ui = NS.EventEditorUI;
        ui.showModalError('');
        const getVal = (id) => (document.getElementById(id)?.value || '').trim();
        const label = getVal('cmp-ev-label');
        const topic = _editingTopic ? _editingTopic : ui.slugifyTopic(getVal('cmp-ev-topic') || label);
        if (!label || !topic) {
            ui.showModalError('Event Name and Topic ID are required.');
            return;
        }

        const tType = getVal('cmp-ev-trigger-type') || 'manual';
        const tCfg = {};
        if (tType === 'daily_time') {
            tCfg.time = getVal('cmp-ev-time') || '09:00';
            const selDays = ui.getSelectedDays();
            if (selDays.length > 0 && selDays.length < 7) {
                tCfg.days = selDays;
            }
        } else if (tType === 'interval') {
            tCfg.every_minutes = Math.max(5, Number(getVal('cmp-ev-interval-min')) || 120);
            tCfg.active_start = getVal('cmp-ev-win-start') || '09:00';
            tCfg.active_end = getVal('cmp-ev-win-end') || '21:00';
        } else if (tType === 'inactivity') {
            tCfg.inactivity_minutes = Math.max(15, Number(getVal('cmp-ev-inactivity-min')) || 180);
            tCfg.active_start = getVal('cmp-ev-win-start') || '09:00';
            tCfg.active_end = getVal('cmp-ev-win-end') || '21:00';
        }

        const aType = getVal('cmp-ev-action-type') || 'none';
        const aParams = {};
        if (aType === 'useful_contacts') {
            const tagsStr = getVal('cmp-ev-tags-filter');
            if (tagsStr) aParams.tags_filter = tagsStr;
            aParams.include_public = true;
        } else if (aType === 'contacts_birthdays') {
            aParams.upcoming_days = 3;
        } else if (aType === 'targeted_web_search') {
            const q = getVal('cmp-ev-search-query');
            if (!q) {
                ui.showModalError('Targeted Web Search requires a search query (e.g. "weather forecast today {user_city}").');
                document.getElementById('cmp-ev-search-query')?.focus();
                return;
            }
            aParams.query = q;
            aParams.summary_goal = getVal('cmp-ev-action-goal');
            aParams.max_results = 3;
        } else if (aType === 'interactive_question') {
            aParams.question_hint = getVal('cmp-ev-action-goal');
        }

        const selectedChannels = ui.getSelectedChannels();
        if (!selectedChannels.length) {
            ui.showModalError('Select at least one delivery channel (e.g. Voice TTS, Chat, or Toast).');
            return;
        }

        const tplText = getVal('cmp-ev-template');
        const templates = tplText ? { en: tplText, it: tplText, es: tplText } : {};
        const severity = getVal('cmp-ev-severity') || 'info';
        const rawCd = Number(getVal('cmp-ev-cooldown'));
        const cooldown = Number.isFinite(rawCd) ? Math.max(0, Math.min(86400, Math.floor(rawCd))) : 300;
        const enabledFlag = Boolean(document.getElementById('cmp-ev-enabled')?.checked);

        const isEditingBuiltin = Boolean(_editingMeta && _editingMeta.is_builtin);
        const origLabel = _editingMeta && NS.pickLocalizedLabel ? NS.pickLocalizedLabel(_editingMeta, topic) : '';
        const payload = {
            event: {
                id: topic,
                category: getVal('cmp-ev-category') || 'other',
                severity,
                offline_safe: aType !== 'targeted_web_search',
                label_en: (isEditingBuiltin && _editingMeta.label_en && label === origLabel) ? _editingMeta.label_en : label,
                label_it: (isEditingBuiltin && _editingMeta.label_it && label === origLabel) ? _editingMeta.label_it : label,
                description: getVal('cmp-ev-description'),
                trigger_type: tType,
                trigger_config: tCfg,
                context_action: aType,
                action_params: aParams,
                llm_directive: getVal('cmp-ev-directive'),
                templates,
                default_enabled: enabledFlag,
                default_cooldown_sec: cooldown,
                default_channels: selectedChannels,
            },
            rule: {
                enabled: enabledFlag,
                severity,
                cooldown_sec: cooldown,
                channels: selectedChannels,
                fallback_template: tplText,
            },
        };

        const saveBtn = document.getElementById('cmp-ev-save-btn');
        const testBtn = document.getElementById('cmp-ev-save-test-btn');
        if (saveBtn) saveBtn.disabled = true;
        if (testBtn) testBtn.disabled = true;

        try {
            const res = await fetch('/api/ext/companion/events', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                const savedTopic = (data.saved_event && data.saved_event.id) || topic;
                window.companionCloseEventEditor();
                if (typeof NS.applyFullServerPayload === 'function') {
                    NS.applyFullServerPayload(data, { resetDirty: false });
                }
                NS.showStatus(`✓ Saved dynamic event '${savedTopic}'.`, false);
                if (runTestAfter && typeof window.companionRunQuickTest === 'function') {
                    window.companionRunQuickTest(savedTopic, false);
                }
            } else {
                ui.showModalError(data.error || 'Unknown error while saving event.');
            }
        } catch (err) {
            ui.showModalError('Save event failed: ' + err);
        } finally {
            if (saveBtn) saveBtn.disabled = false;
            if (testBtn) testBtn.disabled = false;
        }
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
                if (typeof NS.applyFullServerPayload === 'function') {
                    NS.applyFullServerPayload(data, { resetDirty: false });
                }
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
                if (typeof NS.applyFullServerPayload === 'function') {
                    NS.applyFullServerPayload(data, { resetDirty: false });
                }
                NS.showStatus(`✓ Deleted custom event '${topic}'.`, false);
            } else {
                NS.showStatus('Delete event error: ' + (data.error || 'Unknown error'), true);
            }
        } catch (err) {
            NS.showStatus('Delete event failed: ' + err, true);
        }
    };
})();
