/**
 * config_mapper_components.js
 * Populate + build payload for: WebUI, Privacy, Agent, Reminder.
 * Depends on: config_mapper_utils.js
 */

// ── WebUI ──────────────────────────────────────────────────────────────────────
function populateWebUIConfig() {
    const c = window.cfg;
    if (!c?.plugins?.WEB_UI) return;
    const w = c.plugins.WEB_UI;
    setVal('webui-port',             w.port                    || 7070);
    setVal('webui-api-port',         w.api_port                || 5000);
    setCheck('webui-force-login',    w.force_login             ?? true);
    setCheck('webui-single-window-mode', w.single_window_mode    ?? true);
    setCheck('webui-strict-internal-backup-auth', w.strict_internal_backup_auth ?? true);
    setCheck('webui-require-auth-media', w.require_auth_media_endpoints ?? true);
    setCheck('webui-login-rate-limit', w.login_rate_limit_enabled ?? true);
    setCheck('webui-trust-proxy-headers', w.trust_proxy_headers ?? false);
    setCheck('webui-cert-include-public-ip', w.cert_include_public_ip ?? false);
    setVal('webui-extra-cert-sans', w.extra_cert_sans || '');
    setVal('webui-public-ip-providers', w.public_ip_providers || '');
    setCheck('webui-ddns-enabled', w.ddns_enabled ?? false);
    setVal('webui-ddns-domain', w.ddns_domain || '');
    setVal('webui-ddns-url', w.ddns_update_url || '');
    setVal('webui-ddns-interval', w.ddns_interval_minutes ?? 15);
    setVal('webui-reverse-proxy-domain', w.reverse_proxy_domain || '');
    setCheck('webui-https-enabled',  w.https_enabled           ?? false);
    setVal('webui-cert-file',        w.cert_file               || 'certs/cert.pem');
    setVal('webui-key-file',         w.key_file                || 'certs/key.pem');
    setCheck('wui-control-room-panel', w.control_room_panel    ?? true);
    setCheck('wui-control-room-home',  w.control_room_home     ?? true);
    setVal('chatui-welcome-mode',    w.chatui_welcome_mode     || 'hybrid');
    setVal('chatui-cursor-style',    w.chatui_cursor_style     || 'console');
    setCheck('wui-dcc-new-first',    w.dcc_new_first           ?? true);
    setVal('wui-dcc-highlight-hours', w.dcc_new_highlight_hours || 72);
    setCheck('wui-show-msg-save-btn',      w.chatui_show_msg_save_btn      ?? true);
    setCheck('wui-tb-pill-server',         w.chatui_show_topbar_server_pill    ?? true);
    setCheck('wui-tb-pill-backend',        w.chatui_show_topbar_backend_pill   ?? true);
    setCheck('wui-tb-pill-tools',          w.chatui_show_topbar_tools_pill     ?? true);
    setCheck('wui-tb-pill-companion',      w.chatui_show_topbar_companion_pill ?? true);
    setCheck('wui-tb-pill-vision',         w.chatui_show_topbar_vision_pill    ?? true);
    setVal('wui-export-default-format',    w.chatui_export_default_format  || 'md');
    setCheck('wui-export-quick-save',      w.chatui_export_quick_save      ?? false);
    setCheck('wui-export-include-meta',    w.chatui_export_include_meta    ?? true);
    setCheck('wui-export-include-trace',   w.chatui_export_include_trace   ?? true);
    setCheck('wui-export-include-thinking',w.chatui_export_include_thinking?? false);
    setVal('wui-export-default-dir',       w.chatui_export_default_dir     || '');
    if (typeof window._updateWelcomeModeDesc === 'function') {
        window._updateWelcomeModeDesc(w.chatui_welcome_mode || 'hybrid');
    }
    if (typeof window._updateCursorStylePreview === 'function') {
        window._updateCursorStylePreview(w.chatui_cursor_style || 'console');
    }
}

function buildWebUIPayload() {
    const w = window.cfg?.plugins?.WEB_UI || {};
    return {
        plugins: {
            WEB_UI: {
                port:                          parseInt(getV('webui-port',     w.port))         || 7070,
                api_port:                      parseInt(getV('webui-api-port', w.api_port))     || 5000,
                force_login:                   getC('webui-force-login',          w.force_login             ?? true),
                single_window_mode:            getC('webui-single-window-mode',   w.single_window_mode      ?? true),
                strict_internal_backup_auth:   getC('webui-strict-internal-backup-auth', w.strict_internal_backup_auth ?? true),
                require_auth_media_endpoints:  getC('webui-require-auth-media',   w.require_auth_media_endpoints ?? true),
                login_rate_limit_enabled:      getC('webui-login-rate-limit',     w.login_rate_limit_enabled ?? true),
                trust_proxy_headers:           getC('webui-trust-proxy-headers',  w.trust_proxy_headers     ?? false),
                cert_include_public_ip:        getC('webui-cert-include-public-ip', w.cert_include_public_ip ?? false),
                extra_cert_sans:               getV('webui-extra-cert-sans',      w.extra_cert_sans         || ''),
                public_ip_providers:           getV('webui-public-ip-providers',  w.public_ip_providers     || ''),
                ddns_enabled:                  getC('webui-ddns-enabled',         w.ddns_enabled            ?? false),
                ddns_domain:                   getV('webui-ddns-domain',          w.ddns_domain             || ''),
                ddns_update_url:               getV('webui-ddns-url',             w.ddns_update_url         || ''),
                ddns_interval_minutes:         Math.max(5, Math.min(1440, parseInt(getV('webui-ddns-interval', w.ddns_interval_minutes ?? 15), 10) || 15)),
                reverse_proxy_domain:          getV('webui-reverse-proxy-domain', w.reverse_proxy_domain    || ''),
                https_enabled:                 getC('webui-https-enabled',        w.https_enabled           ?? false),
                cert_file:                     getV('webui-cert-file',            w.cert_file),
                key_file:                      getV('webui-key-file',             w.key_file),
                control_room_panel:            getC('wui-control-room-panel',     w.control_room_panel      ?? true),
                control_room_home:             getC('wui-control-room-home',      w.control_room_home       ?? true),
                chatui_welcome_mode:           getV('chatui-welcome-mode',        w.chatui_welcome_mode     || 'hybrid'),
                chatui_cursor_style:           getV('chatui-cursor-style',        getV('agent-cursor-style', w.chatui_cursor_style || 'console')),
                dcc_new_first:                 getC('wui-dcc-new-first',          w.dcc_new_first           ?? true),
                dcc_new_highlight_hours:       parseInt(getV('wui-dcc-highlight-hours', w.dcc_new_highlight_hours || 72), 10) || 72,
                chatui_show_msg_save_btn:      getC('wui-show-msg-save-btn',      w.chatui_show_msg_save_btn      ?? true),
                chatui_show_topbar_server_pill:    getC('wui-tb-pill-server',    w.chatui_show_topbar_server_pill    ?? true),
                chatui_show_topbar_backend_pill:   getC('wui-tb-pill-backend',   w.chatui_show_topbar_backend_pill   ?? true),
                chatui_show_topbar_tools_pill:     getC('wui-tb-pill-tools',     w.chatui_show_topbar_tools_pill     ?? true),
                chatui_show_topbar_companion_pill: getC('wui-tb-pill-companion', w.chatui_show_topbar_companion_pill ?? true),
                chatui_show_topbar_vision_pill:    getC('wui-tb-pill-vision',    w.chatui_show_topbar_vision_pill    ?? true),
                chatui_export_default_format:  getV('wui-export-default-format',  w.chatui_export_default_format  || 'md'),
                chatui_export_quick_save:      getC('wui-export-quick-save',      w.chatui_export_quick_save      ?? false),
                chatui_export_include_meta:    getC('wui-export-include-meta',    w.chatui_export_include_meta    ?? true),
                chatui_export_include_trace:   getC('wui-export-include-trace',   w.chatui_export_include_trace   ?? true),
                chatui_export_include_thinking:getC('wui-export-include-thinking',w.chatui_export_include_thinking?? false),
                chatui_export_default_dir:     getV('wui-export-default-dir',     w.chatui_export_default_dir     || '')
            }
        }
    };
}

// ── Privacy ───────────────────────────────────────────────────────────────────
function populatePrivacyUI() {
    const c = window.cfg;
    if (!c?.privacy) return;
    const rawMode = String(c.privacy.default_mode || 'normal').toLowerCase();
    const normMode = (rawMode === 'incognito' || rawMode === 'auto_wipe') ? 'incognito' : 'normal';
    setVal('pr-default-mode', normMode);
    setCheck('pr-incognito-shortcut', c.privacy.incognito_shortcut ?? true);
}

// ── Agent ─────────────────────────────────────────────────────────────────────
function populateAgentUI() {
    const c = window.cfg;
    if (!c?.agent) return;
    const a = c.agent;
    const traceMode = a.trace_mode || (a.verbose_traces === false ? 'off' : 'detailed');
    const actionMode = a.action_console_mode || (a.action_console_enabled === false ? 'off' : 'inline');

    setCheck('agent-enabled',           a.enabled                ?? true);
    setVal('agent-max-iter',            a.max_iterations         ?? 15);
    setVal('agent-trace-style',         a.trace_style            || 'natural');
    const cStyle = (c.plugins && c.plugins.WEB_UI && c.plugins.WEB_UI.chatui_cursor_style) || 'console';
    setVal('agent-cursor-style',        cStyle);
    if (typeof window._updateCursorStylePreview === 'function') {
        window._updateCursorStylePreview(cStyle);
    }
    setVal('agent-trace-mode',          traceMode);
    setVal('agent-trace-after-done',    a.trace_after_done       || 'summary');
    setCheck('agent-trace-show-args',   a.trace_show_args        ?? true);
    setCheck('agent-trace-persist',     a.trace_persist_history  ?? true);
    setVal('agent-action-console-mode', actionMode);
    setCheck('agent-cli-traces',        a.cli_traces_enabled     ?? true);
}

function buildAgentPayload() {
    const a = window.cfg?.agent || {};
    const traceMode = getV('agent-trace-mode', a.trace_mode || 'detailed');
    const actionMode = getV('agent-action-console-mode', a.action_console_mode || 'inline');
    const maxIterRaw = parseInt(getV('agent-max-iter', a.max_iterations ?? 15), 10);
    const maxIter = isNaN(maxIterRaw) ? 15 : Math.max(1, Math.min(50, maxIterRaw));

    return {
        agent: {
            enabled:                getC('agent-enabled',          a.enabled                ?? true),
            max_iterations:         maxIter,
            verbose_traces:         traceMode !== 'off',
            trace_style:            getV('agent-trace-style', a.trace_style || 'natural'),
            trace_mode:             traceMode,
            trace_after_done:       getV('agent-trace-after-done', a.trace_after_done       || 'summary'),
            trace_show_args:        getC('agent-trace-show-args',  a.trace_show_args        ?? true),
            trace_persist_history:  getC('agent-trace-persist',    a.trace_persist_history  ?? true),
            cli_traces_enabled:     getC('agent-cli-traces',       a.cli_traces_enabled     ?? true),
            action_console_enabled: actionMode !== 'off',
            action_console_mode:    actionMode
        }
    };
}

// ── Reminder ──────────────────────────────────────────────────────────────────
function populateReminderUI() {
    const c = window.cfg;
    if (!c?.plugins?.REMINDER) return;
    const s = c.plugins.REMINDER;
    setVal('rem-mode',      s.reminder_mode           || 'voice');
    setVal('rem-ringtone',  s.ringtone_path            || '');
    setVal('rem-time-format', s.time_format            || '24h');
    setVal('rem-max',       s.max_reminders            ?? 50);
    setVal('rem-snooze',    s.snooze_default_minutes   ?? 15);
    setCheck('rem-snooze-ui', s.reminder_snooze_ui     ?? false);
}

function buildReminderPayload() {
    const s = window.cfg?.plugins?.REMINDER;
    if (!s) return { plugins: {} };
    return {
        plugins: {
            REMINDER: {
                reminder_mode:          getV('rem-mode',      s.reminder_mode    || 'voice'),
                ringtone_path:          getV('rem-ringtone',  s.ringtone_path    || ''),
                time_format:            getV('rem-time-format', s.time_format    || '24h'),
                max_reminders:          parseInt(getV('rem-max',   s.max_reminders))  || 50,
                snooze_default_minutes: parseInt(getV('rem-snooze',s.snooze_default_minutes)) || 15,
                reminder_snooze_ui:     getC('rem-snooze-ui', s.reminder_snooze_ui ?? false)
            }
        }
    };
}


// ── Vision / Multimodal Perception ───────────────────────────────────────────
function _updateVisionModelBadge(selectEl, statusElId, backendType) {
    const badgeEl = document.getElementById(statusElId);
    if (!badgeEl || !selectEl) return;
    const val = selectEl.value || 'default';

    if (backendType === 'cloud') {
        const policy = (typeof window._getVisionCloudPolicy === 'function')
            ? window._getVisionCloudPolicy()
            : { cloudActive: false, isLocalBackend: true, globalAllowCloud: false, cloudEnabled: false };

        if (!policy.cloudActive || val === 'disabled' || val === 'none' || val === 'off') {
            badgeEl.className = 'vc-model-cap-note is-inactive';
            const reason = policy.isLocalBackend && policy.mode !== 'cloud'
                ? 'Local backend active — Cloud Vision is hidden &amp; disabled.'
                : 'Cloud Vision is turned off by privacy policy. No images are sent to Cloud.';
            badgeEl.innerHTML = `<i class="fas fa-ban"></i> <span><strong>INACTIVE / DISABLED</strong> — ${reason}</span>`;
            return;
        }
        if (!val || val === 'default') {
            badgeEl.className = 'vc-model-cap-note is-auto';
            badgeEl.innerHTML = '<i class="fas fa-wand-magic-sparkles"></i> <span>Follows active cloud chat model (or Gemini Flash fallback).</span>';
            return;
        }
        const selOpt = selectEl.options[selectEl.selectedIndex];
        const hasVision = selOpt?.dataset?.capVision === '1';
        if (hasVision) {
            badgeEl.className = 'vc-model-cap-note is-vision';
            badgeEl.innerHTML = '<i class="fas fa-cloud"></i> <span><strong>Cloud Vision Active</strong> — Cloud multimodal inspector enabled (respects Camera Privacy Lock).</span>';
        } else {
            badgeEl.className = 'vc-model-cap-note is-auto';
            badgeEl.innerHTML = '<i class="fas fa-circle-info"></i> <span>Cloud model capabilities depend on provider support for image inputs.</span>';
        }
        return;
    }

    if (!val || val === 'default') {
        badgeEl.className = 'vc-model-cap-note is-auto';
        badgeEl.innerHTML = '<i class="fas fa-wand-magic-sparkles"></i> <span>Auto-selection: uses the active chat model if it has vision weights, otherwise selects the smallest verified local vision model.</span>';
        return;
    }
    const selOpt = selectEl.options[selectEl.selectedIndex];
    const hasVision = selOpt?.dataset?.capVision === '1';
    if (hasVision) {
        badgeEl.className = 'vc-model-cap-note is-vision';
        badgeEl.innerHTML = '<i class="fas fa-eye"></i> <span><strong>Vision Ready</strong> — Native multimodal image projector/ViT weights verified.</span>';
    } else {
        badgeEl.className = 'vc-model-cap-note is-text';
        badgeEl.innerHTML = '<i class="fas fa-triangle-exclamation"></i> <span><strong>Text-Only model</strong> — No vision weights detected. Pick a <strong>[Vision Ready]</strong> model here (e.g. moondream, qwen2.5vl, gemma3/4 vision) or keep <em>Default</em>.</span>';
    }
}

window._updateVisionModelBadge = _updateVisionModelBadge;

function _populateVisionSelect(id, plainList, currentValue, backendType, richModels, statusElId) {
    const el = document.getElementById(id);
    if (!el) return;
    el.innerHTML = '';

    // Add explicit Disabled option first for Cloud Vision
    if (backendType === 'cloud') {
        const disOpt = document.createElement('option');
        disOpt.value = 'disabled';
        disOpt.textContent = '🚫 Disabled (Never use Cloud Vision)';
        disOpt.dataset.capVision = '0';
        el.appendChild(disOpt);
    }

    // Add Default option at top
    const defOpt = document.createElement('option');
    defOpt.value = 'default';
    defOpt.textContent = '🎯 Use Active / Auto-Best Vision Model (Default)';
    defOpt.dataset.capVision = 'auto';
    el.appendChild(defOpt);

    let items = plainList;
    if (plainList && typeof plainList === 'object' && !Array.isArray(plainList)) {
        items = Object.values(plainList);
    }

    const iconMap = { 'tools': '⚙️', 'vision': '👁️', 'thinking': '💭' };
    const descMap = { 'tools': 'Tools', 'vision': 'Vision', 'thinking': 'Thinking' };

    if (Array.isArray(items)) {
        // Put Vision Ready models first when listing local Ollama models so users spot them immediately
        const sortedItems = backendType === 'ollama'
            ? [...items].filter(Boolean).sort((a, b) => {
                const ra = (richModels || []).find(rm => rm.provider === 'ollama' && rm.id === a);
                const rb = (richModels || []).find(rm => rm.provider === 'ollama' && rm.id === b);
                const va = Array.isArray(ra?.capabilities) && ra.capabilities.includes('vision') ? 1 : 0;
                const vb = Array.isArray(rb?.capabilities) && rb.capabilities.includes('vision') ? 1 : 0;
                if (vb !== va) return vb - va;
                return String(a).localeCompare(String(b));
            })
            : items.filter(Boolean);

        sortedItems.forEach(m => {
            const opt = document.createElement('option');
            opt.value = m;

            const richModel = (richModels || []).find(rm => {
                if (backendType === 'cloud') return rm.type === 'cloud' && rm.id === m;
                return rm.provider === backendType && rm.id === m;
            });

            const caps = Array.isArray(richModel?.capabilities) ? richModel.capabilities : [];
            const hasVision = caps.includes('vision');
            opt.dataset.capVision = hasVision ? '1' : '0';

            if (richModel) {
                const visionTag = hasVision ? '✅ [Vision Ready] ' : (backendType === 'ollama' ? '⚠️ [Text-Only] ' : '');
                let suffix = '';
                let sizeTag = '';

                if (richModel.parameter_size || richModel.size_bytes) {
                    const parts = [];
                    if (richModel.parameter_size) {
                        let p = richModel.parameter_size;
                        if (richModel.quantization_level) p += ' ' + richModel.quantization_level;
                        parts.push(p);
                    }
                    if (richModel.size_bytes) {
                        parts.push((richModel.size_bytes / (1024 * 1024 * 1024)).toFixed(1) + 'GB');
                    }
                    sizeTag = ' [' + parts.join(' | ') + ']';
                }

                let tooltipText = `${richModel.name}${sizeTag}`;
                const extraIcons = caps.filter(c => c !== 'vision').map(c => iconMap[c]).filter(Boolean).join('');
                if (extraIcons) suffix = ' ' + extraIcons;
                const descs = caps.map(c => descMap[c]).filter(Boolean).join(', ');
                if (descs) tooltipText += '\nCapabilities: ' + descs;

                opt.textContent = `${visionTag}${richModel.name}${sizeTag}${suffix}`;
                opt.title = tooltipText;
            } else {
                const fallbackVision = /(llava|moondream|minicpm-v|pixtral|vision|-vl|_vl|vl:|gemini|gpt-4o|gpt-4\.1|claude-3|claude-4)/i.test(String(m));
                opt.dataset.capVision = fallbackVision ? '1' : '0';
                const tag = fallbackVision ? '✅ [Vision Ready] ' : (backendType === 'ollama' ? '⚠️ [Text-Only] ' : '');
                opt.textContent = `${tag}${m}`;
                opt.title = m;
            }
            el.appendChild(opt);
        });
    }

    if (currentValue && [...el.options].some(o => o.value === currentValue)) {
        el.value = currentValue;
    } else {
        el.value = 'default';
    }

    if (statusElId) {
        _updateVisionModelBadge(el, statusElId, backendType);
        el.onchange = () => {
            _updateVisionModelBadge(el, statusElId, backendType);
            if (backendType === 'cloud' && typeof window._applyVisionModeVisibility === 'function') {
                window._applyVisionModeVisibility(document.getElementById('vision-bridge-mode')?.value || 'auto');
            }
        };
    }
}

async function populateVisionUI() {
    const c = window.cfg;
    if (!c?.vision) return;
    const v = c.vision;
    const maxResVal = (v.max_resolution_px !== undefined && v.max_resolution_px !== null) ? String(v.max_resolution_px) : '0';
    setVal('vision-max-res',            maxResVal);
    setVal('vision-quality',            v.jpeg_quality             ?? 90);
    setVal('vision-timeout',            v.timeout_seconds          ?? 5);

    const b = v.bridge || {};
    setCheck('vision-bridge-enabled',       b.enabled                   ?? true);
    setVal('vision-bridge-mode',            b.mode                     || 'auto');
    setCheck('vision-bridge-cloud-enabled', b.cloud_enabled            ?? false);
    const defaultPrompt = (window._VISION_PROMPT_PRESETS && window._VISION_PROMPT_PRESETS.standard)
        || 'Describe in detail and objectively the visual elements of the image: subjects, actions, visible text, colors, setting, and notable details.';
    setVal('vision-inspection-prompt',      b.inspection_prompt        || defaultPrompt);
    const presetSel = document.getElementById('vision-inspection-preset');
    if (presetSel) {
        presetSel.value = b.inspection_prompt_preset || 'standard';
        if (typeof window._markVisionPromptCustom === 'function' && !b.inspection_prompt_preset) {
            window._markVisionPromptCustom();
        }
    }
    setCheck('vision-anti-hallucination-enabled', v.anti_hallucination_guard_enabled ?? true);
    setVal(
        'vision-anti-hallucination-prompt',
        v.anti_hallucination_prompt || window._VISION_ANTI_HALLUCINATION_DEFAULT || ''
    );

    // Populate rich dropdowns mirroring AI Backend
    const sysOptions = window.sysOptions || {};
    const richModels = (typeof _ensureRichModels === 'function') ? await _ensureRichModels() : [];
    
    // Cloud Inspector Select
    _populateVisionSelect('vision-cloud-model', sysOptions.all_cloud || [], b.cloud_model || 'gemini/gemini-2.5-flash', 'cloud', richModels, 'vision-cloud-model-status');
    
    // Local Ollama Select
    _populateVisionSelect('vision-local-model', sysOptions.ollama_models || [], b.local_model || 'default', 'ollama', richModels, 'vision-local-model-status');

    // Apply visibility & inactive privacy badges based on mode + active backend
    if (typeof window._applyVisionModeVisibility === 'function') {
        window._applyVisionModeVisibility(b.mode || 'auto');
    }
}

function buildVisionPayload() {
    const v = window.cfg?.vision || {};
    const b = v.bridge || {};

    const localModelEl = document.getElementById('vision-local-model');
    const cloudModelEl = document.getElementById('vision-cloud-model');

    const parsedMaxRes = parseInt(getV('vision-max-res', v.max_resolution_px ?? 0), 10);
    const maxResOut = Number.isFinite(parsedMaxRes) ? parsedMaxRes : (v.max_resolution_px ?? 0);
    const coreVisionEnabled = window.cfg?.plugins?.VISION?.enabled;
    const effectiveVisionEnabled = coreVisionEnabled !== undefined ? Boolean(coreVisionEnabled) : (v.enabled ?? true);

    return {
        vision: {
            enabled:                          effectiveVisionEnabled,
            max_resolution_px:                maxResOut,
            jpeg_quality:                     parseInt(getV('vision-quality', v.jpeg_quality)) || 90,
            timeout_seconds:                  parseInt(getV('vision-timeout', v.timeout_seconds)) || 5,
            anti_hallucination_guard_enabled: getC('vision-anti-hallucination-enabled', v.anti_hallucination_guard_enabled ?? true),
            anti_hallucination_prompt:        getV('vision-anti-hallucination-prompt', v.anti_hallucination_prompt || ''),
            bridge: {
                enabled:                  getC('vision-bridge-enabled',       b.enabled ?? true),
                mode:                     getV('vision-bridge-mode',          b.mode || 'auto'),
                cloud_enabled:            getC('vision-bridge-cloud-enabled', b.cloud_enabled ?? false),
                cloud_model:              cloudModelEl ? cloudModelEl.value : (b.cloud_model || 'gemini/gemini-2.5-flash'),
                local_model:              localModelEl ? localModelEl.value : (b.local_model || 'default'),
                inspection_prompt_preset: getV('vision-inspection-preset',    b.inspection_prompt_preset || 'standard'),
                inspection_prompt:        getV('vision-inspection-prompt',    b.inspection_prompt || '')
            }
        }
    };
}

window.populateWebUIConfig       = populateWebUIConfig;
window.buildWebUIPayload         = buildWebUIPayload;
window.populatePrivacyUI         = populatePrivacyUI;
window.populateAgentUI           = populateAgentUI;
window.buildAgentPayload         = buildAgentPayload;
window.populateReminderUI        = populateReminderUI;
window.buildReminderPayload      = buildReminderPayload;

window.populateVisionUI = populateVisionUI;
window.buildVisionPayload = buildVisionPayload;
