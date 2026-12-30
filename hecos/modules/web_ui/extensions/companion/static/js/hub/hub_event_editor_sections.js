/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_event_editor_sections.js
 * Pure HTML builders for the 3-step Flow-style Dynamic Proactive Event Editor:
 *   1. WHEN   — Trigger, Thresholds, and Condition Filter
 *   2. DO     — Unified Execution Action (Slash / Tool / Opt-in Console / Flow)
 *   3. NOTIFY — Channels, Precision, Tone & Message Template
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    const WEEKDAYS = [
        { id: 'mon', label: 'Mon' }, { id: 'tue', label: 'Tue' }, { id: 'wed', label: 'Wed' },
        { id: 'thu', label: 'Thu' }, { id: 'fri', label: 'Fri' }, { id: 'sat', label: 'Sat' }, { id: 'sun', label: 'Sun' },
    ];

    function esc(x) {
        return (NS.escHtml || ((v) => String(v)))(x);
    }

    function tipIcon(text, title) {
        const tAttr = title ? ` data-hecos-tip-title="${esc(title)}"` : '';
        return `<span class="tooltip-icon cmp-help-tip"${tAttr} data-hecos-tip="${esc(text)}" aria-label="${esc(text)}">?</span>`;
    }

    function stepHeaderHtml(num, icon, title, subtitle) {
        return `
            <div class="cmp-field full-span" style="margin-top:${num === '1' ? '0' : '10px'}; padding-top:${num === '1' ? '0' : '10px'}; border-top:${num === '1' ? 'none' : '1px solid var(--border)'};">
                <div style="display:flex; align-items:center; gap:8px;">
                    <span style="display:inline-flex; align-items:center; justify-content:center; width:20px; height:20px; border-radius:999px; background:var(--accent); color:#0b1220; font-size:11px; font-weight:800;">${esc(num)}</span>
                    <strong style="font-size:12px; text-transform:uppercase; letter-spacing:0.04em; color:var(--accent);"><i class="fas ${esc(icon)}"></i> ${esc(title)}</strong>
                    <span style="font-size:11px; color:var(--muted);">${esc(subtitle)}</span>
                </div>
            </div>`;
    }

    function renderWeekdayPillsHtml() {
        return WEEKDAYS.map((d) =>
            `<button type="button" class="cmp-ch-pill cmp-ev-day-pill" data-ev-day="${d.id}" aria-pressed="false"
                onclick="this.classList.toggle('is-active'); this.setAttribute('aria-pressed', this.classList.contains('is-active') ? 'true' : 'false');">${d.label}</button>`
        ).join('');
    }

    function renderChannelPillsHtml() {
        const channels = NS.CHANNELS_ALL || [
            { id: 'voice_tts', label: 'Voice TTS', icon: 'fa-volume-high', desc: 'Speak the alert aloud via TTS.' },
            { id: 'webui_toast', label: 'Toast', icon: 'fa-bell', desc: 'Show a popup toast in the WebUI.' },
            { id: 'webui_chat', label: 'Chat', icon: 'fa-comment-dots', desc: 'Post the alert into the active chat.' },
            { id: 'presenter_feed', label: 'Presenter', icon: 'fa-chalkboard-user', desc: 'Mirror to the Presenter live feed.' },
            { id: 'os_tray', label: 'OS Tray', icon: 'fa-desktop', desc: 'Send a desktop tray notification.' },
            { id: 'sound_cue', label: 'Sound', icon: 'fa-music', desc: 'Play a configurable alert sound (Event -> Category -> Severity -> Default).' },
            { id: 'notifications_ext', label: 'External', icon: 'fa-paper-plane', desc: 'Send via Mail, Telegram, WhatsApp, or Address Book Contacts (configured in the External tab).' },
        ];
        return channels.map((ch) =>
            `<button type="button" class="cmp-ch-pill cmp-ev-ch-pill" data-ev-ch="${esc(ch.id)}" aria-pressed="false"
                title="${esc(ch.desc ? `${ch.label} — ${ch.desc}` : ch.label)}"
                onclick="this.classList.toggle('is-active'); this.setAttribute('aria-pressed', this.classList.contains('is-active') ? 'true' : 'false');">
                <i class="fas ${esc(ch.icon)}"></i> ${esc(ch.label)}
            </button>`
        ).join('');
    }

    function buildStepWhenHtml() {
        return `
            ${stepHeaderHtml('1', 'fa-diagram-project', 'WHEN', 'Trigger source, schedule & optional condition filter')}

            <div class="cmp-field">
                <label for="cmp-ev-label">Event Name * ${tipIcon('Friendly title shown in the Event Rules Matrix and Live Journal.', 'Event Name')}</label>
                <input type="text" id="cmp-ev-label" placeholder="e.g. Cat Spotted Alert" oninput="window.companionAutoFillEventTopic()">
            </div>
            <div class="cmp-field">
                <label for="cmp-ev-topic">Topic ID * ${tipIcon('Unique dotted ID (e.g. custom.cat_alert). Auto-generated from Event Name so you never accidentally overwrite a built-in signal.', 'Topic ID')}</label>
                <input type="text" id="cmp-ev-topic" placeholder="e.g. custom.cat_alert">
            </div>

            <div class="cmp-field full-span">
                <label for="cmp-ev-description">Description ${tipIcon('Short explanation shown inside the Event Rules Matrix.', 'Event Description')}</label>
                <textarea id="cmp-ev-description" rows="2" maxlength="320" placeholder="What this event reacts to and what it does..."></textarea>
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

            <div class="cmp-field full-span">
                <label for="cmp-ev-trigger-type">Trigger Type ${tipIcon('Choose when this event fires: daily time, interval, inactivity, no-code metric sensor, manual test, or any internal Hecos Event Bus signal.', 'Trigger Type')}</label>
                <select id="cmp-ev-trigger-type" onchange="window.companionSyncEditorDynamicFields()">
                    <option value="daily_time">Daily Scheduled Time (HH:MM)</option>
                    <option value="interval">Recurring Interval (Every N Minutes)</option>
                    <option value="inactivity">Daytime User Inactivity Watch</option>
                    <option value="metric_watch">System Metric / Condition Watch (No-Code Sensor)</option>
                    <option value="manual">Manual / On-Demand / Quick Test</option>
                    <option value="bus_event">Internal Event Bus Signal (Module -&gt; Signal)</option>
                </select>
                <div id="cmp-ev-trigger-hint" class="cmp-ev-hint-box" style="margin-top:6px;"></div>
            </div>

            <div class="cmp-field" id="cmp-ev-row-bus-mod" style="display:none;">
                <label for="cmp-ev-bus-module">Source Module</label>
                <select id="cmp-ev-bus-module" onchange="window.companionOnBusModuleChange && window.companionOnBusModuleChange(this.value)">
                    <option value="">All Modules</option>
                </select>
            </div>
            <div class="cmp-field" id="cmp-ev-row-bus-sig" style="display:none;">
                <label for="cmp-ev-bus-signal">Module Signal ${tipIcon('Bound as source_topic so you can create multiple independent rules reacting to the same signal.', 'Module Signal')}</label>
                <select id="cmp-ev-bus-signal" onchange="window.companionOnBusSignalChange && window.companionOnBusSignalChange(this.value)">
                    <option value="">-- Choose signal --</option>
                </select>
            </div>

            <div class="cmp-field full-span" id="cmp-ev-row-metric-watch" style="display:none; padding:10px; border:1px solid var(--border); border-radius:8px; background:var(--bg3);">
                <div style="font-size:11px; font-weight:700; text-transform:uppercase; color:var(--accent); margin-bottom:8px;">
                    <i class="fas fa-gauge-high"></i> Custom Condition Sensor (Safe Whitelist)
                </div>
                <div class="cmp-form-grid">
                    <div class="cmp-field" style="margin:0;"><label for="cmp-ev-mw-metric">Metric / Probe</label><select id="cmp-ev-mw-metric" onchange="window.companionOnMetricSpecChange && window.companionOnMetricSpecChange()"></select></div>
                    <div class="cmp-field" id="cmp-ev-mw-target-wrap" style="margin:0;"><label for="cmp-ev-mw-target" id="cmp-ev-mw-target-lbl">Target</label><input type="text" id="cmp-ev-mw-target" placeholder="e.g. C: or ollama"></div>
                    <div class="cmp-field" style="margin:0;"><label for="cmp-ev-mw-op">Condition</label><select id="cmp-ev-mw-op"></select></div>
                    <div class="cmp-field" id="cmp-ev-mw-thresh-wrap" style="margin:0;"><label for="cmp-ev-mw-threshold" id="cmp-ev-mw-thresh-lbl">Threshold</label><input type="number" id="cmp-ev-mw-threshold" step="any" value="85"></div>
                    <div class="cmp-field" style="margin:0;"><label for="cmp-ev-mw-hits">Consecutive Checks (anti-spike)</label><input type="number" id="cmp-ev-mw-hits" min="1" max="10" value="1"></div>
                    <div class="cmp-field" style="margin:0;"><label for="cmp-ev-mw-poll">Check Every (sec)</label><input type="number" id="cmp-ev-mw-poll" min="10" max="3600" value="30"></div>
                </div>
            </div>

            <div class="cmp-field full-span" id="cmp-ev-row-params" style="display:none; padding:10px; border:1px solid var(--border); border-radius:8px; background:var(--bg3);">
                <div style="font-size:11px; font-weight:700; text-transform:uppercase; color:var(--accent); margin-bottom:8px;">
                    <i class="fas fa-sliders"></i> Event Thresholds &amp; Details
                </div>
                <div class="cmp-form-grid" id="cmp-ev-params-grid"></div>
            </div>

            <div class="cmp-field" id="cmp-ev-row-time" style="display:none;">
                <label for="cmp-ev-time">Scheduled Time (HH:MM)</label>
                <input type="text" readonly data-hecos-picker="time" data-hwp-title="Scheduled Time" id="cmp-ev-time" value="09:00" placeholder="HH:MM">
            </div>
            <div class="cmp-field" id="cmp-ev-row-days" style="display:none;">
                <label>Days of Week (none = Every Day)</label>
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
                    <input type="text" readonly data-hecos-picker="time" data-hwp-title="Window Start" id="cmp-ev-win-start" value="09:00" placeholder="HH:MM">
                    <span style="color:var(--muted);">to</span>
                    <input type="text" readonly data-hecos-picker="time" data-hwp-title="Window End" id="cmp-ev-win-end" value="21:00" placeholder="HH:MM">
                </div>
            </div>

            <div class="cmp-field full-span" id="cmp-ev-row-filter" style="padding:10px; border:1px solid var(--border); border-radius:8px; background:var(--bg3);">
                <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; margin-bottom:6px; flex-wrap:wrap;">
                    <div style="font-size:11px; font-weight:700; text-transform:uppercase; color:var(--accent);">
                        <i class="fas fa-filter"></i> Condition Filter (Optional — Trigger Only If...)
                    </div>
                    <div style="display:flex; align-items:center; gap:6px;">
                        <select id="cmp-ev-flt-logic" title="How multiple conditions are combined" style="font-size:11px; padding:2px 6px; width:auto;">
                            <option value="AND">ALL (AND)</option>
                            <option value="OR">ANY (OR)</option>
                        </select>
                        <button type="button" class="btn btn-sm btn-secondary" style="font-size:11px; padding:2px 8px;" onclick="window.companionAddConditionRow && window.companionAddConditionRow()">
                            <i class="fas fa-plus"></i> Add Condition
                        </button>
                    </div>
                </div>
                <datalist id="cmp-ev-payload-fields-dl"></datalist>
                <div style="display:grid; grid-template-columns:1fr 130px 1.4fr; gap:8px; align-items:end;">
                    <div class="cmp-field" style="margin:0;">
                        <label for="cmp-ev-flt-field">Payload Field</label>
                        <input type="text" id="cmp-ev-flt-field" list="cmp-ev-payload-fields-dl" placeholder="e.g. label or text">
                    </div>
                    <div class="cmp-field" style="margin:0;">
                        <label for="cmp-ev-flt-op">Operator</label>
                        <select id="cmp-ev-flt-op">
                            <option value="contains">contains</option>
                            <option value="equals">equals</option>
                            <option value="not_contains">does not contain</option>
                            <option value="gte">&gt;= (number)</option>
                            <option value="lte">&lt;= (number)</option>
                            <option value="gt">&gt; (number)</option>
                            <option value="lt">&lt; (number)</option>
                        </select>
                    </div>
                    <div class="cmp-field" style="margin:0;">
                        <label for="cmp-ev-flt-value">Value (CSV keywords supported)</label>
                        <input type="text" id="cmp-ev-flt-value" placeholder="e.g. cat, gatto or montagne, mountain">
                    </div>
                </div>
                <div id="cmp-ev-flt-extra-rows" style="display:flex; flex-direction:column; gap:6px; margin-top:8px;"></div>
            </div>`;
    }

    function buildStepDoHtml() {
        return `
            ${stepHeaderHtml('2', 'fa-play-circle', 'DO', 'Simple action or full stacked Logic & Blocks backed by the Flows pipeline engine')}

            <div class="cmp-field full-span" style="padding:10px; border:1px solid var(--border); border-radius:8px; background:var(--bg3);">
                <div class="cmp-do-mode-bar">
                    <div class="cmp-do-mode-tabs" role="tablist" aria-label="Action Mode">
                        <button type="button" class="cmp-do-mode-btn is-active" data-do-mode="simple" onclick="window.cmpSetDoMode && window.cmpSetDoMode('simple')">
                            <i class="fas fa-bolt"></i> Simple Action
                        </button>
                        <button type="button" class="cmp-do-mode-btn" data-do-mode="blocks" onclick="window.cmpSetDoMode && window.cmpSetDoMode('blocks')">
                            <i class="fas fa-code-branch"></i> Logic &amp; Blocks (Flows)
                        </button>
                    </div>
                    <span style="font-size:10.5px; color:var(--muted);">Same YAML pipeline &amp; engine as Hecos Flows</span>
                </div>

                <div id="cmp-ev-do-blocks-wrap" style="display:none;">
                    <div id="cmp-ev-blocks-host"></div>
                </div>

                <div id="cmp-ev-do-simple-wrap">
                <div class="cmp-form-grid">
                    <div class="cmp-field" style="margin:0;">
                        <label for="cmp-ev-exec-action">Execution Action ${tipIcon('Reusable dynamic actions: run any /command (e.g. /img {text}), call any module tool (e.g. WEATHER_PRO, CONTACTS, NETSEARCH), run an opt-in console command, or trigger a Hecos Flow.', 'Execution Action')}</label>
                        <select id="cmp-ev-exec-action" onchange="window.companionSyncEditorDynamicFields()">
                            <option value="none">None — Notification Only</option>
                            <option value="run_slash_command">Direct Slash Command (Module -&gt; /cmd)</option>
                            <option value="run_module_tool">Module Tool (Module -&gt; Method + JSON)</option>
                            <option value="run_shell_command">Console / Shell Command (Opt-In)</option>
                            <option value="trigger_flow">Trigger Hecos Flow</option>
                        </select>
                    </div>
                    <div class="cmp-field" id="cmp-ev-row-exec-mode" style="margin:0; display:none;">
                        <label for="cmp-ev-exec-mode">Run Mode ${tipIcon('After & Append: runs after announcement and appends output in Chat. Before (Context): runs first and feeds {action_output} into the announcement/LLM. Silent Only: runs the action with zero notifications.', 'Run Mode')}</label>
                        <select id="cmp-ev-exec-mode" onchange="window.companionSyncEditorDynamicFields()">
                            <option value="after_append">After Announcement &amp; Append Output</option>
                            <option value="before_context">Before Announcement (Feed {action_output})</option>
                            <option value="silent_only">Silent Only (No Chat / Voice Notice)</option>
                        </select>
                    </div>
                </div>

                <div id="cmp-ev-row-exec-sup-empty" style="display:none; margin-top:8px;">
                    <label style="display:inline-flex; align-items:center; gap:7px; font-size:12px; cursor:pointer; margin:0;">
                        <input type="checkbox" id="cmp-ev-exec-suppress-empty">
                        <span>Suppress announcement if action returns empty output (e.g. no birthdays today, nobody visible)</span>
                    </label>
                </div>

                <div id="cmp-ev-row-exec-cmd" style="display:none; margin-top:10px;">
                    <div class="cmp-form-grid" style="margin-bottom:6px;">
                        <div class="cmp-field" style="margin:0;"><label for="cmp-ev-exec-cmd-mod">Module</label><select id="cmp-ev-exec-cmd-mod" onchange="window.companionOnExecCmdModChange && window.companionOnExecCmdModChange(this.value)"><option value="">All Modules</option></select></div>
                        <div class="cmp-field" style="margin:0;"><label for="cmp-ev-exec-cmd-pick">Direct Command</label><select id="cmp-ev-exec-cmd-pick" onchange="window.companionOnExecCmdPickChange && window.companionOnExecCmdPickChange()"><option value="">-- Choose command --</option></select></div>
                    </div>
                    <label for="cmp-ev-exec-cmd-args">Arguments (click variables below to insert)</label>
                    <input type="text" id="cmp-ev-exec-cmd-args" placeholder="e.g. {text}" oninput="window.companionOnExecCmdArgsInput && window.companionOnExecCmdArgsInput()">
                    <input type="hidden" id="cmp-ev-exec-cmd">
                    <div id="cmp-ev-exec-cmd-chips" style="display:flex; flex-wrap:wrap; gap:4px; margin-top:5px;"></div>
                    <div id="cmp-ev-exec-cmd-hint" style="font-size:10.5px; color:var(--muted); margin-top:5px; line-height:1.4;"></div>
                </div>

                <div id="cmp-ev-row-exec-tool" style="display:none; margin-top:10px;">
                    <div class="cmp-form-grid" style="margin-bottom:6px;">
                        <div class="cmp-field" style="margin:0;"><label for="cmp-ev-exec-tool-mod">Module</label><select id="cmp-ev-exec-tool-mod" onchange="window.companionOnExecToolModChange && window.companionOnExecToolModChange(this.value)"><option value="">All Modules</option></select></div>
                        <div class="cmp-field" style="margin:0;"><label for="cmp-ev-exec-tool-pick">Tool Method</label><select id="cmp-ev-exec-tool-pick" onchange="window.companionOnExecToolPickChange && window.companionOnExecToolPickChange()"><option value="">-- Choose tool --</option></select></div>
                    </div>
                    <div id="cmp-ev-exec-tool-hint" style="font-size:10.5px; color:var(--muted); margin-bottom:5px; line-height:1.4;"></div>
                    <label for="cmp-ev-exec-tool-args">Parameters (JSON — supports trigger variables)</label>
                    <textarea id="cmp-ev-exec-tool-args" rows="3" style="font-family:var(--font-mono, monospace); font-size:11.5px;" placeholder='{"query": "{text}"}'></textarea>
                    <div id="cmp-ev-exec-tool-chips" style="display:flex; flex-wrap:wrap; gap:4px; margin-top:5px;"></div>
                </div>

                <div id="cmp-ev-row-exec-shell" style="display:none; margin-top:10px;">
                    <div id="cmp-ev-shell-locked-banner" style="display:none; margin-bottom:8px; padding:8px 10px; border-radius:6px; background:rgba(245,158,11,0.14); border:1px solid rgba(245,158,11,0.45); font-size:11.5px;">
                        <i class="fas fa-lock" style="color:#f59e0b;"></i>
                        <strong>Console actions are currently locked.</strong>
                        <button type="button" class="btn btn-sm btn-secondary" style="margin-left:8px; padding:2px 8px; font-size:11px;" onclick="window.companionOpenGuardsConsoleLock()">
                            Unlock in Guards, Net &amp; ICE
                        </button>
                    </div>
                    <label for="cmp-ev-exec-shell-cmd">Console / Shell Command (supports trigger variables)</label>
                    <input type="text" id="cmp-ev-exec-shell-cmd" style="font-family:var(--font-mono, monospace); font-size:12px;" placeholder="e.g. echo Alert {current_value}">
                    <div id="cmp-ev-exec-shell-chips" style="display:flex; flex-wrap:wrap; gap:4px; margin-top:5px;"></div>
                    <div class="cmp-form-grid" style="margin-top:8px;">
                        <div class="cmp-field" style="margin:0;"><label for="cmp-ev-exec-shell-cwd">Working Dir (optional)</label><input type="text" id="cmp-ev-exec-shell-cwd" placeholder="default workspace"></div>
                        <div class="cmp-field" style="margin:0;"><label for="cmp-ev-exec-shell-timeout">Timeout (sec, 5–180)</label><input type="number" id="cmp-ev-exec-shell-timeout" min="5" max="180" value="30"></div>
                    </div>
                    <label style="display:inline-flex; align-items:center; gap:7px; font-size:12px; cursor:pointer; margin-top:8px;">
                        <input type="checkbox" id="cmp-ev-exec-shell-show" checked>
                        <span>Show command output in Chat</span>
                    </label>
                </div>

                <div id="cmp-ev-row-exec-flow" style="display:none; margin-top:10px;">
                    <label for="cmp-ev-exec-flow-pick">Select Hecos Flow (or enter ID below)</label>
                    <select id="cmp-ev-exec-flow-pick" style="margin-bottom:6px; display:none;" onchange="window.companionOnExecFlowPickChange && window.companionOnExecFlowPickChange(this.value)">
                        <option value="">-- Choose Flow --</option>
                    </select>
                    <input type="text" id="cmp-ev-exec-flow" placeholder="e.g. morning_routine_01">
                </div>
                </div>
            </div>`;
    }

    function buildStepNotifyHtml() {
        return `
            ${stepHeaderHtml('3', 'fa-bell', 'NOTIFY', 'Delivery channels, register & message template')}

            <div class="cmp-field full-span">
                <div class="cmp-ev-channels-bar">
                    <div style="display:flex; flex-direction:column; gap:6px; flex:1;">
                        <label style="margin:0;">Delivery Channels ${tipIcon('Select where this event is delivered when triggered.', 'Delivery Channels')}</label>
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
                <div style="display:flex; flex-direction:column; gap:8px; margin-top:10px; padding:8px 10px; border:1px solid var(--border); border-radius:8px; background:rgba(0,0,0,0.16);">
                    <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                        <span style="font-size:11.5px; font-weight:600; color:var(--muted); white-space:nowrap;">
                            <i class="fas fa-music" style="color:var(--accent); margin-right:4px;"></i> Alert Sound
                        </span>
                        <select id="cmp-ev-sound-file" style="flex:1; min-width:190px;" onchange="window.companionStopSound(true); window.HecosCompanionHub?.SoundPlayer?.syncFromSelect?.()">
                            <option value="">Inherit (Category → Severity → Global Default)</option>
                            <option value="none">Mute (none)</option>
                        </select>
                        <button type="button" class="btn btn-secondary btn-sm" onclick="window.companionTestSelectedSound()" title="Preview the selected (or inherited) sound">
                            <i class="fas fa-play"></i> Test
                        </button>
                        <button type="button" class="btn btn-secondary btn-sm" onclick="window.companionStopSound(false)" title="Stop the currently playing preview sound">
                            <i class="fas fa-stop"></i> Stop
                        </button>
                        <button type="button" class="btn btn-secondary btn-sm" onclick="window.companionTriggerSoundUpload('cmp-ev-sound-file')" title="Upload a custom .wav, .mp3, or .ogg file into hecos/assets/sounds/">
                            <i class="fas fa-upload"></i> Upload
                        </button>
                        <button type="button" class="btn btn-secondary btn-sm" onclick="window.companionOpenSoundDefaults()" title="Configure Global Default, Volume, Severity &amp; Category sounds">
                            <i class="fas fa-sliders"></i> Defaults
                        </button>
                        <button type="button" id="cmp-ev-sound-adv-btn" class="btn btn-secondary btn-sm" onclick="window.companionToggleSoundPlayer()" title="Open Advanced Sound Audition Player (Prev / Next / Auto-Next / Loop / Pause)">
                            <i class="fas fa-compact-disc"></i> Advanced
                        </button>
                    </div>
                    <div id="cmp-ev-sound-player" class="cmp-sound-player" style="display:none;"></div>
                </div>
            </div>

            <div class="cmp-field">
                <label for="cmp-ev-precision-mode">Precision / Register ${tipIcon('Keeps your active Soul voice while tuning how factual vs conversational the phrasing stays.', 'Precision / Register')}</label>
                <select id="cmp-ev-precision-mode">
                    <option value="">Inherit Global Default</option>
                    <option value="operational">Operational (Serious &amp; Exact)</option>
                    <option value="balanced">Balanced (Facts + Brief Remark)</option>
                    <option value="conversational">Conversational (Free &amp; Warm)</option>
                </select>
            </div>
            <div class="cmp-field">
                <label for="cmp-ev-cooldown">Cooldown (seconds) ${tipIcon('Minimum delay before this rule can fire again (0 = no per-rule cooldown).', 'Cooldown')}</label>
                <input type="number" id="cmp-ev-cooldown" min="0" max="86400" value="300">
            </div>

            <div class="cmp-field full-span" style="padding:10px 12px; border:1px solid var(--border); border-radius:10px; background:rgba(0,0,0,0.2);">
                <div style="font-size:11px; font-weight:700; text-transform:uppercase; color:var(--accent); margin-bottom:8px;">
                    <i class="fas fa-clock"></i> Timing &amp; Schedule Gate (Optional — Synced with Flows)
                </div>
                <div class="cmp-form-grid">
                    <div class="cmp-field" style="margin:0;">
                        <label>Active Time Window ${tipIcon('Only fire between these hours (supports overnight ranges like 22:00 to 07:00). Leave blank for 24/7.', 'Time Window')}</label>
                        <div style="display:flex; gap:6px; align-items:center;">
                            <input type="text" readonly data-hecos-picker="time" data-hwp-clear="1" data-hwp-title="Active Window Start" id="cmp-ev-tw-start" placeholder="--:--">
                            <span style="color:var(--muted); font-size:11px;">to</span>
                            <input type="text" readonly data-hecos-picker="time" data-hwp-clear="1" data-hwp-title="Active Window End" id="cmp-ev-tw-end" placeholder="--:--">
                            <button type="button" class="btn btn-sm btn-secondary" title="Clear time window (24/7)"
                                onclick="document.getElementById('cmp-ev-tw-start').value=''; document.getElementById('cmp-ev-tw-end').value='';">
                                <i class="fas fa-times"></i>
                            </button>
                        </div>
                    </div>
                    <div class="cmp-field" style="margin:0;">
                        <label for="cmp-ev-debounce">Stabilize / Debounce (sec) ${tipIcon('Ignore sensor spikes / rapid bounces shorter than this duration.', 'Debounce')}</label>
                        <input type="number" id="cmp-ev-debounce" min="0" max="600" value="0">
                    </div>
                    <div class="cmp-field" style="margin:0;">
                        <label for="cmp-ev-timer">Auto-Off / Rearm Timer (sec) ${tipIcon('Optional non-blocking countdown timer paired with this rule (0 = disabled).', 'Auto-Off Timer')}</label>
                        <input type="number" id="cmp-ev-timer" min="0" max="86400" value="0">
                    </div>
                    <div class="cmp-field" style="margin:0;">
                        <label>Allowed Days (none = Every Day)</label>
                        <div class="cmp-channels-row" id="cmp-ev-tw-days-wrap">
                            ${WEEKDAYS.map((d) =>
                                `<button type="button" class="cmp-ch-pill cmp-ev-tw-day-pill" data-ev-tw-day="${d.id}" aria-pressed="false"
                                    onclick="this.classList.toggle('is-active'); this.setAttribute('aria-pressed', this.classList.contains('is-active') ? 'true' : 'false');">${d.label}</button>`
                            ).join('')}
                        </div>
                    </div>
                </div>
            </div>

            <div class="cmp-field full-span" id="cmp-ev-row-placeholders" style="display:none;">
                <label>Available Variables (click to insert into Template)</label>
                <div id="cmp-ev-placeholders-wrap" style="display:flex; flex-wrap:wrap; gap:5px;"></div>
            </div>

            <div class="cmp-field full-span">
                <label for="cmp-ev-directive">LLM Persona Directive ${tipIcon('Optional instruction sent to your LLM in Creative Live or Guided LLM mode.', 'LLM Persona Directive')}</label>
                <textarea id="cmp-ev-directive" rows="2" placeholder="Optional tone &amp; content guidance for this specific event..."></textarea>
            </div>
            <div class="cmp-field full-span">
                <label for="cmp-ev-template">Static Fallback Template (optional) ${tipIcon('Used in Static Template mode or offline. Leave blank on built-in events to keep automatic i18n translation. Supports {user}, {current_time}, {action_output}.', 'Static Fallback Template')}</label>
                <input type="text" id="cmp-ev-template" placeholder="Leave blank for automatic i18n template, or enter a custom offline phrase...">
            </div>`;
    }

    NS.EventEditorSections = {
        tipIcon,
        renderWeekdayPillsHtml,
        renderChannelPillsHtml,
        buildFormGridHtml() {
            return [buildStepWhenHtml(), buildStepDoHtml(), buildStepNotifyHtml()].join('\n');
        },
    };
})();
