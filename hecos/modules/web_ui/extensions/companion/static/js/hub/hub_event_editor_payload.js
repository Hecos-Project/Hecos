/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_event_editor_payload.js
 * Reads, validates, and builds the event/rule save payload from the 3-step
 * Dynamic Proactive Event Editor DOM. Zero hardcoded context actions.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    function getVal(id) {
        return (document.getElementById(id)?.value || '').trim();
    }

    function existingRuleParamsFallback(topic) {
        const cfg = (NS.getConfig && NS.getConfig()) || {};
        return (cfg.rules && topic && cfg.rules[topic] && cfg.rules[topic].params) || {};
    }

    function readTriggerConfig(ui, topic) {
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
        } else if (tType === 'metric_watch' && NS.EventEditorSources) {
            Object.assign(tCfg, NS.EventEditorSources.collectMetricWatchConfig());
            if ((tCfg.metric === 'process_state' || tCfg.metric === 'http_health' || tCfg.metric === 'dir_size_mb') && !tCfg.target) {
                return { error: 'Enter a target process name, URL, or folder path for this condition sensor.', focusId: 'cmp-ev-mw-target' };
            }
        } else if (tType === 'bus_event') {
            const sigTopic = getVal('cmp-ev-bus-signal');
            if (sigTopic && sigTopic !== topic) {
                tCfg.source_topic = sigTopic;
            }
        }
        return { tType, tCfg };
    }

    function readExecutionAction() {
        const execAction = getVal('cmp-ev-exec-action') || 'none';
        const execMode = getVal('cmp-ev-exec-mode') || 'after_append';
        const suppressIfEmpty = execMode === 'before_context'
            ? Boolean(document.getElementById('cmp-ev-exec-suppress-empty')?.checked)
            : false;
        const execParams = {};

        if (execAction === 'run_slash_command') {
            const pick = getVal('cmp-ev-exec-cmd-pick');
            const args = getVal('cmp-ev-exec-cmd-args');
            const cmd = pick ? (args ? `${pick} ${args}` : pick) : getVal('cmp-ev-exec-cmd');
            if (!cmd) {
                return { error: 'Select a module command (e.g. /img {text}).', focusId: 'cmp-ev-exec-cmd-pick' };
            }
            execParams.command = cmd;
        } else if (execAction === 'run_module_tool') {
            const modTag = getVal('cmp-ev-exec-tool-mod');
            const method = getVal('cmp-ev-exec-tool-pick');
            if (!modTag || !method) {
                return { error: 'Select both a Module and a Tool Method.', focusId: 'cmp-ev-exec-tool-pick' };
            }
            let parsedArgs = {};
            const rawArgs = getVal('cmp-ev-exec-tool-args');
            if (rawArgs) {
                try {
                    parsedArgs = JSON.parse(rawArgs);
                    if (!parsedArgs || typeof parsedArgs !== 'object' || Array.isArray(parsedArgs)) {
                        throw new Error('Must be a JSON object');
                    }
                } catch (err) {
                    return { error: 'Invalid JSON in Tool Parameters: ' + err.message, focusId: 'cmp-ev-exec-tool-args' };
                }
            }
            execParams.module = modTag;
            execParams.method = method;
            execParams.args = parsedArgs;
        } else if (execAction === 'run_shell_command') {
            const cmd = getVal('cmp-ev-exec-shell-cmd');
            if (!cmd) {
                return { error: 'Enter a console/shell command.', focusId: 'cmp-ev-exec-shell-cmd' };
            }
            execParams.command = cmd;
            const cwd = getVal('cmp-ev-exec-shell-cwd');
            if (cwd) execParams.cwd = cwd;
            const tRaw = parseInt(getVal('cmp-ev-exec-shell-timeout') || '30', 10);
            execParams.timeout_sec = Math.max(5, Math.min(180, Number.isFinite(tRaw) ? tRaw : 30));
            execParams.show_output_in_chat = Boolean(document.getElementById('cmp-ev-exec-shell-show')?.checked);
        } else if (execAction === 'trigger_flow') {
            const fid = getVal('cmp-ev-exec-flow');
            if (!fid) {
                return { error: 'Enter an existing Hecos Flow ID.', focusId: 'cmp-ev-exec-flow' };
            }
            execParams.flow_id = fid;
        }
        return { execAction, execMode, suppressIfEmpty, execParams };
    }

    NS.EventEditorPayload = {
        readAndValidatePayload({ editingTopic, editingMeta, skipExecValidation }) {
            const ui = NS.EventEditorUI;
            const label = getVal('cmp-ev-label');
            const topic = editingTopic ? editingTopic : ui.slugifyTopic(getVal('cmp-ev-topic') || label);
            if (!label || !topic) {
                return { ok: false, error: 'Event Name and Topic ID are required.' };
            }

            const trig = readTriggerConfig(ui, topic);
            if (trig.error) return { ok: false, error: trig.error, focusId: trig.focusId };

            const exec = skipExecValidation
                ? { execAction: 'trigger_flow', execMode: 'silent_only', suppressIfEmpty: false, execParams: {} }
                : readExecutionAction();
            if (exec.error) return { ok: false, error: exec.error, focusId: exec.focusId };

            const selectedChannels = ui.getSelectedChannels();
            if (exec.execMode !== 'silent_only' && !selectedChannels.length) {
                return { ok: false, error: 'Select at least one delivery channel (or switch Run Mode to Silent Only).' };
            }

            const fltField = getVal('cmp-ev-flt-field');
            const fltOp = getVal('cmp-ev-flt-op') || 'contains';
            const fltVal = getVal('cmp-ev-flt-value');
            const activeConds = [];
            if (fltField && fltVal) {
                activeConds.push({ field: fltField, operator: fltOp, value: fltVal });
            }
            document.querySelectorAll('.cmp-ev-flt-extra-row').forEach((row) => {
                const xf = (row.querySelector('.cmp-ev-flt-x-field')?.value || '').trim();
                const xo = (row.querySelector('.cmp-ev-flt-x-op')?.value || 'contains').trim();
                const xv = (row.querySelector('.cmp-ev-flt-x-value')?.value || '').trim();
                if (xf && xv) activeConds.push({ field: xf, operator: xo, value: xv });
            });
            let matchFilter = {};
            if (activeConds.length === 1) {
                matchFilter = activeConds[0];
            } else if (activeConds.length > 1) {
                const fltLogic = (getVal('cmp-ev-flt-logic') || 'AND').toUpperCase() === 'OR' ? 'OR' : 'AND';
                matchFilter = { logic: fltLogic, conditions: activeConds };
            }

            const tplText = getVal('cmp-ev-template');
            const templates = tplText ? { en: tplText, it: tplText, es: tplText } : {};
            const severity = getVal('cmp-ev-severity') || 'info';
            const rawCd = Number(getVal('cmp-ev-cooldown'));
            const cooldown = Number.isFinite(rawCd) ? Math.max(0, Math.min(86400, Math.floor(rawCd))) : 300;
            const enabledFlag = Boolean(document.getElementById('cmp-ev-enabled')?.checked);

            const isEditingBuiltin = Boolean(editingMeta && editingMeta.is_builtin);
            const origLabel = editingMeta && NS.pickLocalizedLabel ? NS.pickLocalizedLabel(editingMeta, topic) : '';
            const rawPrec = getVal('cmp-ev-precision-mode');

            return {
                ok: true,
                topic,
                payload: {
                    event: {
                        id: topic,
                        category: getVal('cmp-ev-category') || 'other',
                        severity,
                        offline_safe: !(exec.execAction === 'run_module_tool' && String(exec.execParams.module || '').toUpperCase() === 'NETSEARCH'),
                        label_en: (isEditingBuiltin && editingMeta.label_en && label === origLabel) ? editingMeta.label_en : label,
                        label_it: (isEditingBuiltin && editingMeta.label_it && label === origLabel) ? editingMeta.label_it : label,
                        description: getVal('cmp-ev-description'),
                        trigger_type: trig.tType,
                        trigger_config: trig.tCfg,
                        context_action: 'none',
                        action_params: {},
                        match_filter: matchFilter,
                        execution_action: exec.execAction,
                        execution_mode: exec.execMode,
                        suppress_if_empty: exec.suppressIfEmpty,
                        execution_params: exec.execParams,
                        llm_directive: getVal('cmp-ev-directive'),
                        templates,
                        default_enabled: enabledFlag,
                        default_cooldown_sec: cooldown,
                        default_channels: selectedChannels.length ? selectedChannels : ['webui_chat'],
                    },
                    rule: {
                        enabled: enabledFlag,
                        severity,
                        cooldown_sec: cooldown,
                        debounce_sec: Math.max(0, Math.min(600, parseInt(getVal('cmp-ev-debounce') || '0', 10) || 0)),
                        timer_sec: Math.max(0, Math.min(86400, parseInt(getVal('cmp-ev-timer') || '0', 10) || 0)),
                        time_window_start: getVal('cmp-ev-tw-start'),
                        time_window_end: getVal('cmp-ev-tw-end'),
                        time_window_days: Array.from(document.querySelectorAll('.cmp-ev-tw-day-pill.is-active')).map(el => el.dataset.evTwDay).filter(Boolean),
                        channels: selectedChannels.length ? selectedChannels : ['webui_chat'],
                        precision_mode: rawPrec || '',
                        match_filter: matchFilter,
                        execution_action: exec.execAction,
                        execution_mode: exec.execMode,
                        suppress_if_empty: exec.suppressIfEmpty,
                        execution_params: exec.execParams,
                        params: NS.EventEditorSources
                            ? NS.EventEditorSources.collectParamsValues()
                            : ((editingMeta && existingRuleParamsFallback(editingTopic)) || {}),
                        sound_file: getVal('cmp-ev-sound-file'),
                        fallback_template: tplText,
                    },
                },
            };
        },
    };
})();
