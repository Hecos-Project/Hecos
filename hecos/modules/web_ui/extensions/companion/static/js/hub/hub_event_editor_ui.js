/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_event_editor_ui.js
 * Modal shell, contextual hints, weekday/channel pill toggles, and dynamic
 * field visibility for the 3-step Dynamic Proactive Event Editor modal.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    let _escBound = false;

    const TRIGGER_HINTS = {
        daily_time: 'Fires once per day at the scheduled local time (optional weekday filter). Checked every 20s by the scheduler.',
        interval: 'Fires repeatedly every N minutes inside the Active Daytime Window (auto-staggered to avoid bursts).',
        inactivity: 'Fires when no chat messages or Vision detections occur for N minutes during the Active Daytime Window.',
        metric_watch: 'Creates a brand-new system alert with ZERO code — safely polls RAM, CPU, Disk, GPU, Process, HTTP URL, or Folder Size.',
        manual: 'Never fires automatically — trigger it on demand via Test or API.',
        bus_event: 'Reacts immediately whenever an installed Hecos module emits the selected signal on the Event Bus (multiple rules can share one signal via source_topic).',
    };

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

            const formGridHtml = NS.EventEditorSections ? NS.EventEditorSections.buildFormGridHtml() : '';
            bg.innerHTML = `
            <div class="cmp-modal-card" role="dialog" aria-modal="true" aria-labelledby="cmp-ev-modal-title">
                <div class="cmp-modal-head">
                    <div class="cmp-sec-title" style="margin:0;">
                        <i class="fas fa-diagram-project" style="color:var(--accent);"></i>
                        <span id="cmp-ev-modal-title">New Dynamic Proactive Event</span>
                    </div>
                    <button type="button" class="btn-icon" onclick="window.companionCloseEventEditor()" title="Close (ESC)">
                        <i class="fas fa-times"></i>
                    </button>
                </div>

                <div class="cmp-modal-body">
                    <div id="cmp-ev-modal-error" class="cmp-dialog-error" style="display:none; margin-bottom:12px;"></div>
                    <div class="cmp-form-grid">
                        ${formGridHtml}
                    </div>
                </div>

                <div class="cmp-modal-foot" style="justify-content:space-between;">
                    <div style="display:flex; gap:8px; align-items:center;">
                        <button type="button" id="cmp-ev-reset-builtin-btn" class="btn btn-secondary btn-sm" style="display:none;" onclick="window.companionResetBuiltinEventFromEditor()" title="Discard custom overrides and restore factory built-in definition">
                            <i class="fas fa-rotate-left"></i> Reset to Built-in
                        </button>
                        <button type="button" id="cmp-ev-open-flows-btn" class="btn btn-secondary btn-sm" onclick="window.companionOpenCurrentInFlows()" title="Save this event as a Flows YAML and open it in the visual node editor (SwarmUI <-> ComfyUI)">
                            <i class="fas fa-diagram-project"></i> Open in Flows
                        </button>
                    </div>
                    <div style="display:flex; gap:8px; align-items:center;">
                        <button type="button" class="btn btn-secondary" onclick="window.companionCloseEventEditor()">Cancel</button>
                        <button type="button" class="btn btn-secondary" id="cmp-ev-save-test-btn" onclick="window.companionSaveEventFromEditor(true)" title="Save this event and immediately run a live test">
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
        const show = (id, flag) => {
            const el = document.getElementById(id);
            if (el) el.style.display = flag ? '' : 'none';
        };
        show('cmp-ev-row-time', tType === 'daily_time');
        show('cmp-ev-row-days', tType === 'daily_time');
        show('cmp-ev-row-interval', tType === 'interval');
        show('cmp-ev-row-inactivity', tType === 'inactivity');
        show('cmp-ev-row-window', tType === 'interval' || tType === 'inactivity');
        show('cmp-ev-row-bus-mod', tType === 'bus_event');
        show('cmp-ev-row-bus-sig', tType === 'bus_event');
        show('cmp-ev-row-metric-watch', tType === 'metric_watch');

        const execAct = document.getElementById('cmp-ev-exec-action')?.value || 'none';
        const execMode = document.getElementById('cmp-ev-exec-mode')?.value || 'after_append';
        show('cmp-ev-row-exec-mode', execAct !== 'none');
        show('cmp-ev-row-exec-sup-empty', execAct !== 'none' && execMode === 'before_context');
        show('cmp-ev-row-exec-cmd', execAct === 'run_slash_command');
        show('cmp-ev-row-exec-tool', execAct === 'run_module_tool');
        show('cmp-ev-row-exec-shell', execAct === 'run_shell_command');
        show('cmp-ev-row-exec-flow', execAct === 'trigger_flow');

        const cfg = (NS.getConfig && NS.getConfig()) || {};
        show('cmp-ev-shell-locked-banner', execAct === 'run_shell_command' && !cfg.allow_console_actions);

        const tHint = document.getElementById('cmp-ev-trigger-hint');
        if (tHint) {
            tHint.innerHTML = `<i class="fas fa-circle-info"></i> <span>${(NS.escHtml || String)(TRIGGER_HINTS[tType] || '')}</span>`;
        }
    };
})();
