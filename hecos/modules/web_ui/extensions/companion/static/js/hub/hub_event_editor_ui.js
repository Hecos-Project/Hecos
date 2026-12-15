/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_event_editor_ui.js
 * DOM builder, dynamic field toggling, contextual hints, weekday/channel pill
 * selectors, and inline error banner for the Dynamic Proactive Event Editor modal.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    let _escBound = false;

    const WEEKDAYS = [
        { id: 'mon', label: 'Mon' },
        { id: 'tue', label: 'Tue' },
        { id: 'wed', label: 'Wed' },
        { id: 'thu', label: 'Thu' },
        { id: 'fri', label: 'Fri' },
        { id: 'sat', label: 'Sat' },
        { id: 'sun', label: 'Sun' },
    ];

    const TRIGGER_HINTS = {
        daily_time: 'Fires once per day at the scheduled local time (optional weekday filter). Evaluated every 20s by the built-in scheduler.',
        interval: 'Fires repeatedly every N minutes while inside the Active Daytime Window (auto-staggered to avoid bursts).',
        inactivity: 'Fires when no chat messages or Vision detections occur for N minutes during the Active Daytime Window.',
        manual: 'Never fires automatically — trigger it on demand via the Test button or API.',
        bus_event: 'Reacts immediately whenever an internal Hecos module emits this exact Topic ID on the Event Bus (e.g. net.*, sys.*, vision.*, hpm.*).',
    };

    const ACTION_HINTS = {
        none: 'No extra data fetch — Companion delivers a direct spoken/chat announcement using your active Soul & Voice.',
        useful_contacts: 'Reads live Emergency (ICE) and Public Service numbers from Address Book and appends a clean card in Chat.',
        contacts_birthdays: 'Checks Address Book for today\'s & upcoming birthdays (stays completely silent on days with no birthdays).',
        targeted_web_search: 'Runs a safe NetSearch query (online only) and summarizes findings into the announcement.',
        system_health: 'Reads live CPU, RAM, free disk space, and network reachability metrics before announcing.',
        interactive_question: 'Flags the announcement as a gentle check-in question inviting the user to reply.',
        vision_scene_checkin: 'Captures an ephemeral RAM-only webcam check-in (respecting shutter & Incognito) when a person is visible.',
    };

    function tipIcon(text, title) {
        const esc = NS.escHtml || ((x) => String(x));
        const tAttr = title ? ` data-hecos-tip-title="${esc(title)}"` : '';
        return `<span class="tooltip-icon cmp-help-tip"${tAttr} data-hecos-tip="${esc(text)}" aria-label="${esc(text)}">?</span>`;
    }

    function renderWeekdayPillsHtml() {
        return WEEKDAYS.map((d) =>
            `<button type="button" class="cmp-ch-pill cmp-ev-day-pill" data-ev-day="${d.id}" aria-pressed="false"
                onclick="this.classList.toggle('is-active'); this.setAttribute('aria-pressed', this.classList.contains('is-active') ? 'true' : 'false');">${d.label}</button>`
        ).join('');
    }

    function renderChannelPillsHtml() {
        const channels = NS.CHANNELS_ALL || [
            { id: 'voice_tts', label: 'Voice TTS', icon: 'fa-volume-high' },
            { id: 'webui_toast', label: 'Toast', icon: 'fa-bell' },
            { id: 'webui_chat', label: 'Chat', icon: 'fa-comment-dots' },
            { id: 'presenter_feed', label: 'Presenter', icon: 'fa-chalkboard-user' },
            { id: 'os_tray', label: 'OS Tray', icon: 'fa-desktop' },
        ];
        const esc = NS.escHtml || ((x) => String(x));
        return channels.map((ch) =>
            `<button type="button" class="cmp-ch-pill cmp-ev-ch-pill" data-ev-ch="${esc(ch.id)}" aria-pressed="false"
                onclick="this.classList.toggle('is-active'); this.setAttribute('aria-pressed', this.classList.contains('is-active') ? 'true' : 'false');">
                <i class="fas ${esc(ch.icon)}"></i> ${esc(ch.label)}
            </button>`
        ).join('');
    }

    function onGlobalEsc(e) {
        if (e.key !== 'Escape') return;
        const bg = document.getElementById('cmp-event-editor-modal');
        if (bg && bg.classList.contains('show') && typeof window.companionCloseEventEditor === 'function') {
            e.preventDefault();
            window.companionCloseEventEditor();
        }
    }

    NS.EventEditorUI = {
        slugifyTopic(raw) {
            let s = String(raw || '').trim().toLowerCase().replace(/[^a-z0-9._-]+/g, '_');
            s = s.replace(/[._-]{2,}/g, '.').replace(/^[._-]+|[._-]+$/g, '');
            if (!s) return '';
            if (!s.includes('.')) s = 'custom.' + s;
            return s.slice(0, 76);
        },

        showModalError(msg) {
            const el = document.getElementById('cmp-ev-modal-error');
            if (!el) return;
            if (!msg) {
                el.style.display = 'none';
                el.textContent = '';
                return;
            }
            el.textContent = String(msg);
            el.style.display = 'block';
            try { el.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); } catch (_) {}
        },

        setActiveDays(daysList) {
            const set = new Set((Array.isArray(daysList) ? daysList : []).map((d) => String(d || '').toLowerCase().slice(0, 3)));
            document.querySelectorAll('.cmp-ev-day-pill[data-ev-day]').forEach((btn) => {
                const on = set.has(btn.getAttribute('data-ev-day'));
                btn.classList.toggle('is-active', on);
                btn.setAttribute('aria-pressed', on ? 'true' : 'false');
            });
        },

        getSelectedDays() {
            const out = [];
            document.querySelectorAll('.cmp-ev-day-pill.is-active[data-ev-day]').forEach((btn) => {
                const d = btn.getAttribute('data-ev-day');
                if (d) out.push(d);
            });
            return out;
        },

        setActiveChannels(channelsList) {
            const set = new Set(Array.isArray(channelsList) ? channelsList : ['voice_tts', 'webui_chat']);
            document.querySelectorAll('.cmp-ev-ch-pill[data-ev-ch]').forEach((btn) => {
                const on = set.has(btn.getAttribute('data-ev-ch'));
                btn.classList.toggle('is-active', on);
                btn.setAttribute('aria-pressed', on ? 'true' : 'false');
            });
        },

        getSelectedChannels() {
            const out = [];
            document.querySelectorAll('.cmp-ev-ch-pill.is-active[data-ev-ch]').forEach((btn) => {
                const c = btn.getAttribute('data-ev-ch');
                if (c) out.push(c);
            });
            return out;
        },

        ensureEditorModal() {
            let bg = document.getElementById('cmp-event-editor-modal');
            if (bg) return bg;

            bg = document.createElement('div');
            bg.id = 'cmp-event-editor-modal';
            bg.className = 'hecos-modal-bg';
            bg.addEventListener('click', (e) => {
                if (e.target === bg && typeof window.companionCloseEventEditor === 'function') {
                    window.companionCloseEventEditor();
                }
            });

            bg.innerHTML = `
            <div class="cmp-modal-card" role="dialog" aria-modal="true" aria-labelledby="cmp-ev-modal-title">
                <div class="cmp-modal-head">
                    <div class="cmp-sec-title" style="margin:0;">
                        <i class="fas fa-bolt" style="color:var(--accent);"></i>
                        <span id="cmp-ev-modal-title">New Dynamic Proactive Event</span>
                    </div>
                    <button type="button" class="btn-icon" onclick="window.companionCloseEventEditor()" title="Close (ESC)">
                        <i class="fas fa-times"></i>
                    </button>
                </div>

                <div class="cmp-modal-body">
                    <div id="cmp-ev-modal-error" class="cmp-dialog-error" style="display:none; margin-bottom:12px;"></div>

                    <div class="cmp-form-grid">
                        <div class="cmp-field">
                            <label for="cmp-ev-label">Event Name * ${tipIcon('Friendly title shown in the Event Rules Matrix and Live Journal.', 'Event Name')}</label>
                            <input type="text" id="cmp-ev-label" placeholder="e.g. Morning Pharmacy & Weather Check" oninput="window.companionAutoFillEventTopic()">
                        </div>
                        <div class="cmp-field">
                            <label for="cmp-ev-topic">Topic ID * ${tipIcon('Unique dotted identifier (e.g. custom.morning_check). Auto-filled from Event Name; for Bus Events it must match the emitted Hecos event topic.', 'Topic ID')}</label>
                            <input type="text" id="cmp-ev-topic" placeholder="e.g. care.senior.pharmacy_check">
                        </div>

                        <div class="cmp-field full-span">
                            <label for="cmp-ev-description">Description / What This Event Does ${tipIcon('Human-readable explanation shown inside the Event Rules Matrix explaining when it triggers and what Hecos should do.', 'Event Description')}</label>
                            <textarea id="cmp-ev-description" rows="2" maxlength="320" placeholder="Explain clearly what this event reacts to and what you want Hecos to do or say..."></textarea>
                        </div>

                        <div class="cmp-field">
                            <label for="cmp-ev-category">Category</label>
                            <select id="cmp-ev-category" onchange="window.companionAutoFillEventTopic()">
                                <option value="care">Care &amp; Senior Assistance</option>
                                <option value="companion">Companion &amp; Wellbeing</option>
                                <option value="routine">Daily Routine &amp; Smart Lookup</option>
                                <option value="network">Network &amp; Connectivity</option>
                                <option value="security">Security &amp; Defense</option>
                                <option value="system">System &amp; Hardware</option>
                                <option value="ecosystem">HPM &amp; Ecosystem</option>
                                <option value="vision">Vision &amp; Identity</option>
                                <option value="other">Custom &amp; Other Triggers</option>
                            </select>
                        </div>
                        <div class="cmp-field">
                            <label for="cmp-ev-severity">Severity ${tipIcon('Determines Quiet Hours bypass (Critical) and Minimum Severity filtering.', 'Severity')}</label>
                            <select id="cmp-ev-severity">
                                <option value="info">Info</option>
                                <option value="important">Important</option>
                                <option value="critical">Critical</option>
                            </select>
                        </div>

                        <div class="cmp-field">
                            <label for="cmp-ev-trigger-type">Trigger Type ${tipIcon('Choose when this event fires automatically: daily schedule, recurring interval, user inactivity, manual test, or internal Hecos Event Bus.', 'Trigger Type')}</label>
                            <select id="cmp-ev-trigger-type" onchange="window.companionSyncEditorDynamicFields()">
                                <option value="daily_time">Daily Scheduled Time (HH:MM)</option>
                                <option value="interval">Recurring Interval (Every N Minutes)</option>
                                <option value="inactivity">Daytime User Inactivity Watch</option>
                                <option value="manual">Manual / On-Demand / Quick Test</option>
                                <option value="bus_event">Internal System Event Bus Signal</option>
                            </select>
                        </div>
                        <div class="cmp-field">
                            <label for="cmp-ev-cooldown">Cooldown (seconds) ${tipIcon('Minimum delay before this specific event can fire again (0 = no per-rule cooldown).', 'Cooldown')}</label>
                            <input type="number" id="cmp-ev-cooldown" min="0" max="86400" value="300">
                        </div>

                        <div class="cmp-field full-span">
                            <div id="cmp-ev-trigger-hint" class="cmp-ev-hint-box"></div>
                        </div>

                        <div class="cmp-field" id="cmp-ev-row-time" style="display:none;">
                            <label for="cmp-ev-time">Scheduled Time (HH:MM)</label>
                            <input type="time" id="cmp-ev-time" value="09:00">
                        </div>
                        <div class="cmp-field" id="cmp-ev-row-days" style="display:none;">
                            <label>Days of Week (leave none selected = Every Day)</label>
                            <div class="cmp-channels-row" id="cmp-ev-days-wrap">${renderWeekdayPillsHtml()}</div>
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

                        <div class="cmp-field full-span">
                            <div class="cmp-ev-channels-bar">
                                <div style="display:flex; flex-direction:column; gap:6px; flex:1;">
                                    <label style="margin:0;">Delivery Channels ${tipIcon('Select where this event is delivered when triggered (Voice, Chat, Toast, Presenter, or OS Tray).', 'Delivery Channels')}</label>
                                    <div class="cmp-channels-row" id="cmp-ev-channels-wrap">${renderChannelPillsHtml()}</div>
                                </div>
                                <div style="display:flex; align-items:center; gap:8px; padding-top:14px;">
                                    <span style="font-size:0.8rem; font-weight:600; color:var(--muted);">Enabled</span>
                                    <label class="switch" style="transform:scale(0.88);">
                                        <input type="checkbox" id="cmp-ev-enabled" checked>
                                        <span class="slider"></span>
                                    </label>
                                </div>
                            </div>
                        </div>

                        <div class="cmp-field full-span">
                            <label for="cmp-ev-action-type">Smart Context Action (Safe Whitelist) ${tipIcon('Optional read-only context collector run right before Companion speaks (never executes arbitrary shell commands).', 'Smart Context Action')}</label>
                            <select id="cmp-ev-action-type" onchange="window.companionSyncEditorDynamicFields()">
                                <option value="none">None — Spoken / Chat Announcement Only</option>
                                <option value="useful_contacts">Useful &amp; Emergency Numbers Card (Live from Address Book ICE)</option>
                                <option value="contacts_birthdays">Address Book Birthdays Check (Today &amp; Upcoming)</option>
                                <option value="targeted_web_search">Targeted Web Search via NetSearch (Weather, Pharmacies, Tips...)</option>
                                <option value="system_health">Live System Health Digest (CPU, RAM, Disk, Network)</option>
                                <option value="interactive_question">Interactive Caring Check-In Question</option>
                                <option value="vision_scene_checkin">Optical Look &amp; Expression Check-In (Camera, RAM-only)</option>
                            </select>
                            <div id="cmp-ev-action-hint" class="cmp-ev-hint-box" style="margin-top:6px;"></div>
                        </div>

                        <div class="cmp-field full-span" id="cmp-ev-row-tags" style="display:none;">
                            <label for="cmp-ev-tags-filter">Optional Address Book Tags Filter (leave blank for all ICE contacts)</label>
                            <input type="text" id="cmp-ev-tags-filter" placeholder="e.g. family, medical, emergency">
                        </div>

                        <div class="cmp-field full-span" id="cmp-ev-row-search" style="display:none;">
                            <label for="cmp-ev-search-query">Targeted Search Query * (supports <code>{user_city}</code>, <code>{today}</code>, <code>{user}</code>)</label>
                            <input type="text" id="cmp-ev-search-query" placeholder="e.g. farmacia di turno aperta oggi {user_city}">
                        </div>
                        <div class="cmp-field full-span" id="cmp-ev-row-goal" style="display:none;">
                            <label for="cmp-ev-action-goal">Summary Goal / Question Hint</label>
                            <input type="text" id="cmp-ev-action-goal" placeholder="e.g. Summarize clearly in calm everyday language">
                        </div>

                        <div class="cmp-field full-span">
                            <label for="cmp-ev-directive">LLM Persona Directive ${tipIcon('Extra tone or content instruction sent to your LLM when generating Creative Live or Guided LLM announcements for this event.', 'LLM Persona Directive')}</label>
                            <textarea id="cmp-ev-directive" rows="2" placeholder="Optional tone &amp; content guidance for this specific event..."></textarea>
                        </div>
                        <div class="cmp-field full-span">
                            <label for="cmp-ev-template">Static Fallback Template (optional) ${tipIcon('Used in Static Fast Template mode or when offline. Leave blank on built-in events to keep automatic multi-language translation. Supports {user}, {current_time}, {action_summary}.', 'Static Fallback Template')}</label>
                            <input type="text" id="cmp-ev-template" placeholder="Leave blank for automatic i18n template, or enter a custom offline phrase...">
                        </div>
                    </div>
                </div>

                <div class="cmp-modal-foot" style="justify-content:space-between;">
                    <div>
                        <button type="button" id="cmp-ev-reset-builtin-btn" class="btn btn-secondary btn-sm" style="display:none;" onclick="window.companionResetBuiltinEventFromEditor()" title="Discard custom overrides and restore factory built-in definition">
                            <i class="fas fa-rotate-left"></i> Reset to Built-in
                        </button>
                    </div>
                    <div style="display:flex; gap:8px; align-items:center;">
                        <button type="button" class="btn btn-secondary" onclick="window.companionCloseEventEditor()">Cancel</button>
                        <button type="button" class="btn btn-secondary" id="cmp-ev-save-test-btn" onclick="window.companionSaveEventFromEditor(true)" title="Save this event and immediately run a live test announcement">
                            <i class="fas fa-play"></i> Save &amp; Test
                        </button>
                        <button type="button" class="btn btn-primary" id="cmp-ev-save-btn" onclick="window.companionSaveEventFromEditor(false)">
                            <i class="fas fa-check"></i> Save Event
                        </button>
                    </div>
                </div>
            </div>`;

            document.body.appendChild(bg);
            if (!_escBound) {
                document.addEventListener('keydown', onGlobalEsc);
                _escBound = true;
            }
            return bg;
        },
    };

    window.companionSyncEditorDynamicFields = function () {
        const tType = document.getElementById('cmp-ev-trigger-type')?.value || 'manual';
        const aType = document.getElementById('cmp-ev-action-type')?.value || 'none';
        const show = (id, flag) => {
            const el = document.getElementById(id);
            if (el) el.style.display = flag ? '' : 'none';
        };
        show('cmp-ev-row-time', tType === 'daily_time');
        show('cmp-ev-row-days', tType === 'daily_time');
        show('cmp-ev-row-interval', tType === 'interval');
        show('cmp-ev-row-inactivity', tType === 'inactivity');
        show('cmp-ev-row-window', tType === 'interval' || tType === 'inactivity');
        show('cmp-ev-row-tags', aType === 'useful_contacts');
        show('cmp-ev-row-search', aType === 'targeted_web_search');
        show('cmp-ev-row-goal', aType === 'targeted_web_search' || aType === 'interactive_question');

        const tHint = document.getElementById('cmp-ev-trigger-hint');
        if (tHint) {
            tHint.innerHTML = `<i class="fas fa-circle-info"></i> <span>${(NS.escHtml || String)(TRIGGER_HINTS[tType] || '')}</span>`;
        }
        const aHint = document.getElementById('cmp-ev-action-hint');
        if (aHint) {
            aHint.innerHTML = `<i class="fas fa-wand-magic-sparkles"></i> <span>${(NS.escHtml || String)(ACTION_HINTS[aType] || '')}</span>`;
        }
    };
})();
