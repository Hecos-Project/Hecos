/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_event_editor.js
 * Dynamic Proactive Event Editor modal (+ New Event / Edit / Delete Custom Event).
 * Supports temporal triggers (daily_time, interval, inactivity, bus_event, manual)
 * and strictly whitelisted context actions (useful_contacts, targeted_web_search,
 * system_health, interactive_question).
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    let _editingTopic = null;

    function slugifyTopic(raw) {
        let s = String(raw || '').trim().toLowerCase().replace(/[^a-z0-9._-]+/g, '_');
        s = s.replace(/[._-]{2,}/g, '.').replace(/^[._-]+|[._-]+$/g, '');
        if (!s) return '';
        if (!s.includes('.')) s = 'custom.' + s;
        return s.slice(0, 76);
    }

    function ensureEditorModal() {
        let bg = document.getElementById('cmp-event-editor-modal');
        if (bg) return bg;

        bg = document.createElement('div');
        bg.id = 'cmp-event-editor-modal';
        bg.className = 'hecos-modal-bg';
        bg.addEventListener('click', (e) => {
            if (e.target === bg) window.companionCloseEventEditor();
        });

        bg.innerHTML = `
        <div class="cmp-modal-card" role="dialog" aria-modal="true" aria-labelledby="cmp-ev-modal-title">
            <div class="cmp-modal-head">
                <div class="cmp-sec-title" style="margin:0;">
                    <i class="fas fa-bolt" style="color:var(--accent);"></i>
                    <span id="cmp-ev-modal-title">New Dynamic Proactive Event</span>
                </div>
                <button type="button" class="btn-icon" onclick="window.companionCloseEventEditor()" title="Close">
                    <i class="fas fa-times"></i>
                </button>
            </div>

            <div class="cmp-modal-body">
                <div class="cmp-form-grid">
                    <div class="cmp-field">
                        <label for="cmp-ev-label">Event Name *</label>
                        <input type="text" id="cmp-ev-label" placeholder="e.g. Morning Pharmacy & Weather Check" oninput="window.companionAutoFillEventTopic()">
                    </div>
                    <div class="cmp-field">
                        <label for="cmp-ev-topic">Topic ID *</label>
                        <input type="text" id="cmp-ev-topic" placeholder="e.g. care.senior.pharmacy_check">
                    </div>
                    <div class="cmp-field">
                        <label for="cmp-ev-category">Category</label>
                        <select id="cmp-ev-category">
                            <option value="care">Care &amp; Senior Assistance</option>
                            <option value="companion">Companion &amp; Wellbeing</option>
                            <option value="routine">Daily Routine &amp; Smart Lookup</option>
                            <option value="network">Network &amp; Connectivity</option>
                            <option value="security">Security &amp; Defense</option>
                            <option value="system">System &amp; Hardware</option>
                            <option value="ecosystem">HPM &amp; Ecosystem</option>
                            <option value="other">Custom &amp; Other Triggers</option>
                        </select>
                    </div>
                    <div class="cmp-field">
                        <label for="cmp-ev-severity">Severity</label>
                        <select id="cmp-ev-severity">
                            <option value="info">Info</option>
                            <option value="important">Important</option>
                            <option value="critical">Critical</option>
                        </select>
                    </div>

                    <div class="cmp-field">
                        <label for="cmp-ev-trigger-type">Trigger Type</label>
                        <select id="cmp-ev-trigger-type" onchange="window.companionSyncEditorDynamicFields()">
                            <option value="daily_time">Daily Scheduled Time (HH:MM)</option>
                            <option value="interval">Recurring Interval (Every N Minutes)</option>
                            <option value="inactivity">Daytime User Inactivity Watch</option>
                            <option value="manual">Manual / On-Demand / Quick Test</option>
                            <option value="bus_event">Internal System Event Bus Signal</option>
                        </select>
                    </div>
                    <div class="cmp-field">
                        <label for="cmp-ev-cooldown">Cooldown (seconds)</label>
                        <input type="number" id="cmp-ev-cooldown" min="0" max="86400" value="300">
                    </div>

                    <!-- Dynamic Trigger Config Fields -->
                    <div class="cmp-field" id="cmp-ev-row-time" style="display:none;">
                        <label for="cmp-ev-time">Scheduled Time (HH:MM)</label>
                        <input type="time" id="cmp-ev-time" value="09:00">
                    </div>
                    <div class="cmp-field" id="cmp-ev-row-interval" style="display:none;">
                        <label for="cmp-ev-interval-min">Interval (minutes)</label>
                        <input type="number" id="cmp-ev-interval-min" min="5" max="1440" value="120">
                    </div>
                    <div class="cmp-field" id="cmp-ev-row-inactivity" style="display:none;">
                        <label for="cmp-ev-inactivity-min">Inactivity Threshold (minutes)</label>
                        <input type="number" id="cmp-ev-inactivity-min" min="15" max="720" value="180">
                    </div>
                    <div class="cmp-field" id="cmp-ev-row-window" style="display:none;">
                        <label>Active Daytime Window (Start – End)</label>
                        <div style="display:flex; gap:8px; align-items:center;">
                            <input type="time" id="cmp-ev-win-start" value="09:00">
                            <span style="color:var(--muted);">to</span>
                            <input type="time" id="cmp-ev-win-end" value="21:00">
                        </div>
                    </div>

                    <!-- Whitelisted Context Action -->
                    <div class="cmp-field full-span">
                        <label for="cmp-ev-action-type">Smart Context Action (Safe Whitelist)</label>
                        <select id="cmp-ev-action-type" onchange="window.companionSyncEditorDynamicFields()">
                            <option value="none">None — Spoken / Chat Announcement Only</option>
                            <option value="useful_contacts">Useful &amp; Emergency Numbers Card (Live from Address Book ICE)</option>
                            <option value="contacts_birthdays">Address Book Birthdays Check (Today &amp; Upcoming)</option>
                            <option value="targeted_web_search">Targeted Web Search via NetSearch (Weather, Pharmacies, Tips...)</option>
                            <option value="system_health">Live System Health Digest (CPU, RAM, Disk, Network)</option>
                            <option value="interactive_question">Interactive Caring Check-In Question</option>
                        </select>
                    </div>

                    <div class="cmp-field full-span" id="cmp-ev-row-tags" style="display:none;">
                        <label for="cmp-ev-tags-filter">Optional Address Book Tags Filter (leave blank for all ICE contacts)</label>
                        <input type="text" id="cmp-ev-tags-filter" placeholder="e.g. family, medical, emergency">
                    </div>

                    <div class="cmp-field full-span" id="cmp-ev-row-search" style="display:none;">
                        <label for="cmp-ev-search-query">Targeted Search Query (supports <code>{user_city}</code>, <code>{today}</code>)</label>
                        <input type="text" id="cmp-ev-search-query" placeholder="e.g. farmacia di turno aperta oggi {user_city}">
                    </div>
                    <div class="cmp-field full-span" id="cmp-ev-row-goal" style="display:none;">
                        <label for="cmp-ev-action-goal">Summary Goal / Question Hint</label>
                        <input type="text" id="cmp-ev-action-goal" placeholder="e.g. Summarize clearly in calm everyday language">
                    </div>

                    <div class="cmp-field full-span">
                        <label for="cmp-ev-directive">LLM Persona Directive (for Creative Live / Guided LLM)</label>
                        <textarea id="cmp-ev-directive" rows="2" placeholder="Optional tone &amp; content guidance for this specific event..."></textarea>
                    </div>
                    <div class="cmp-field full-span">
                        <label for="cmp-ev-template">Static Fallback Template (optional, supports <code>{user}</code>, <code>{action_summary}</code>)</label>
                        <input type="text" id="cmp-ev-template" placeholder="Leave blank for automatic localized template or enter a custom offline line...">
                    </div>
                </div>
            </div>

            <div class="cmp-modal-foot">
                <button type="button" class="btn btn-secondary" onclick="window.companionCloseEventEditor()">Cancel</button>
                <button type="button" class="btn btn-primary" onclick="window.companionSaveEventFromEditor()">
                    <i class="fas fa-check"></i> Save Event
                </button>
            </div>
        </div>`;

        document.body.appendChild(bg);
        return bg;
    }

    window.companionSyncEditorDynamicFields = function () {
        const tType = document.getElementById('cmp-ev-trigger-type')?.value || 'manual';
        const aType = document.getElementById('cmp-ev-action-type')?.value || 'none';
        const show = (id, flag) => {
            const el = document.getElementById(id);
            if (el) el.style.display = flag ? '' : 'none';
        };
        show('cmp-ev-row-time', tType === 'daily_time');
        show('cmp-ev-row-interval', tType === 'interval');
        show('cmp-ev-row-inactivity', tType === 'inactivity');
        show('cmp-ev-row-window', tType === 'interval' || tType === 'inactivity');
        show('cmp-ev-row-tags', aType === 'useful_contacts');
        show('cmp-ev-row-search', aType === 'targeted_web_search');
        show('cmp-ev-row-goal', aType === 'targeted_web_search' || aType === 'interactive_question');
    };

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
        const bg = ensureEditorModal();
        const catalog = (NS.getCatalog && NS.getCatalog()) || {};
        const cfg = (NS.getConfig && NS.getConfig()) || {};
        const rules = cfg.rules || {};
        const existingMeta = topic ? (catalog[topic] || null) : null;
        const existingRule = topic ? (rules[topic] || null) : null;

        _editingTopic = existingMeta ? topic : null;
        const titleEl = document.getElementById('cmp-ev-modal-title');
        if (titleEl) titleEl.textContent = _editingTopic ? `Edit Event: ${topic}` : 'New Dynamic Proactive Event';

        const topicInput = document.getElementById('cmp-ev-topic');
        if (topicInput) {
            topicInput.value = existingMeta ? existingMeta.id : '';
            topicInput.readOnly = Boolean(_editingTopic);
            topicInput.dataset.userEdited = _editingTopic ? '1' : '0';
            topicInput.oninput = () => { topicInput.dataset.userEdited = '1'; };
        }

        const catSel = document.getElementById('cmp-ev-category');
        if (catSel) {
            const cats = (NS.getCategories && NS.getCategories()) || {};
            const esc = NS.escHtml || ((x) => String(x));
            const entries = Object.entries(cats).sort((a, b) => (a[1].order || 99) - (b[1].order || 99));
            if (entries.length) {
                catSel.innerHTML = entries.map(([cid, cmeta]) =>
                    `<option value="${esc(cid)}">${esc(cmeta.label_en || cid)}</option>`
                ).join('');
            }
        }

        const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v ?? ''; };
        setVal('cmp-ev-label', existingMeta ? (existingMeta.label_en || existingMeta.id) : '');
        setVal('cmp-ev-category', existingMeta ? (existingMeta.category || 'care') : 'care');
        setVal('cmp-ev-severity', (existingRule && existingRule.severity) || (existingMeta && existingMeta.severity) || 'info');
        setVal('cmp-ev-trigger-type', existingMeta ? (existingMeta.trigger_type || 'manual') : 'daily_time');
        setVal('cmp-ev-cooldown', existingRule ? (existingRule.cooldown_sec ?? 300) : 300);

        const tCfg = (existingMeta && existingMeta.trigger_config) || {};
        setVal('cmp-ev-time', tCfg.time || '09:00');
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

        const tpls = (existingMeta && existingMeta.templates) || {};
        setVal('cmp-ev-template', (existingRule && existingRule.fallback_template) || tpls.en || tpls.it || '');

        window.companionSyncEditorDynamicFields();
        bg.classList.add('show');
    };

    window.companionCloseEventEditor = function () {
        const bg = document.getElementById('cmp-event-editor-modal');
        if (bg) bg.classList.remove('show');
        _editingTopic = null;
    };

    window.companionSaveEventFromEditor = async function () {
        const getVal = (id) => (document.getElementById(id)?.value || '').trim();
        const label = getVal('cmp-ev-label');
        const topic = slugifyTopic(getVal('cmp-ev-topic') || label);
        if (!label || !topic) {
            NS.showStatus('Event Name and Topic ID are required.', true);
            return;
        }

        const tType = getVal('cmp-ev-trigger-type') || 'manual';
        const tCfg = {};
        if (tType === 'daily_time') {
            tCfg.time = getVal('cmp-ev-time') || '09:00';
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
            aParams.query = getVal('cmp-ev-search-query');
            aParams.summary_goal = getVal('cmp-ev-action-goal');
            aParams.max_results = 3;
        } else if (aType === 'interactive_question') {
            aParams.question_hint = getVal('cmp-ev-action-goal');
        }

        const tplText = getVal('cmp-ev-template');
        const templates = tplText ? { en: tplText, it: tplText } : {};
        const severity = getVal('cmp-ev-severity') || 'info';
        const cooldown = Math.max(0, Number(getVal('cmp-ev-cooldown')) || 300);

        const payload = {
            event: {
                id: topic,
                category: getVal('cmp-ev-category') || 'other',
                severity,
                offline_safe: aType !== 'targeted_web_search',
                label_en: label,
                label_it: label,
                trigger_type: tType,
                trigger_config: tCfg,
                context_action: aType,
                action_params: aParams,
                llm_directive: getVal('cmp-ev-directive'),
                templates,
                default_enabled: true,
                default_cooldown_sec: cooldown,
                default_channels: ['voice_tts', 'webui_chat'],
            },
            rule: {
                enabled: true,
                severity,
                cooldown_sec: cooldown,
                fallback_template: tplText,
            },
        };

        try {
            const res = await fetch('/api/ext/companion/events', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                window.companionCloseEventEditor();
                if (typeof NS.applyFullServerPayload === 'function') {
                    NS.applyFullServerPayload(data);
                }
                NS.showStatus(`✓ Saved dynamic event '${topic}'.`, false);
            } else {
                NS.showStatus('Save event error: ' + (data.error || 'Unknown error'), true);
            }
        } catch (err) {
            NS.showStatus('Save event failed: ' + err, true);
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
                    NS.applyFullServerPayload(data);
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
