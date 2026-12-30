/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_core.js
 * Core Central Hub controller: workspace tabs, form state, Privacy Lock,
 * load/save/reset config, and BroadcastChannel sync with Module Manager.
 * Telemetry, Quick Test & LAN ARP live list live in hub_telemetry_lan.js.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    let _cmpConfig = null;
    let _cmpCatalog = {};
    let _cmpCategories = {};
    let _globalPresetsCache = [];

    const TAB_STORAGE_KEY = 'hecos_cmp_active_tab_v1';
    const VALID_TABS = new Set(['events', 'voice_safety', 'guards_ice', 'external', 'journal']);

    window.companionSwitchTab = function (tabId) {
        const key = VALID_TABS.has(String(tabId)) ? String(tabId) : 'events';
        document.querySelectorAll('.cmp-tab-btn[data-cmp-tab]').forEach((btn) => {
            const active = btn.dataset.cmpTab === key;
            btn.classList.toggle('is-active', active);
            btn.setAttribute('aria-selected', active ? 'true' : 'false');
        });
        document.querySelectorAll('.cmp-tab-pane[data-cmp-pane]').forEach((pane) => {
            pane.classList.toggle('is-active', pane.dataset.cmpPane === key);
        });
        try { localStorage.setItem(TAB_STORAGE_KEY, key); } catch (_) {}
        if (key === 'journal' && typeof window.companionRefreshJournal === 'function') {
            window.companionRefreshJournal();
        }
        if (key === 'guards_ice') {
            if (typeof NS.refreshAddressBookEmergencyBridge === 'function') NS.refreshAddressBookEmergencyBridge();
            if (typeof NS.refreshLanDevices === 'function') NS.refreshLanDevices();
        }
        if (key === 'external') {
            if (typeof NS.refreshExternalOptions === 'function') NS.refreshExternalOptions();
        }
    };

    function initWorkspaceTabs() {
        let initial = 'events';
        try {
            const saved = localStorage.getItem(TAB_STORAGE_KEY);
            if (saved && VALID_TABS.has(saved)) initial = saved;
        } catch (_) {}
        window.companionSwitchTab(initial);
    }

    NS.getConfig = () => _cmpConfig;
    NS.getCatalog = () => _cmpCatalog;
    NS.getCategories = () => _cmpCategories;

    function applyConsoleLockUI(enabled) {
        const box = document.getElementById('cmp-console-lock-box');
        const cb = document.getElementById('cmp-allow-console-actions');
        if (cb) cb.checked = Boolean(enabled);
        if (box) box.classList.toggle('is-unlocked', Boolean(enabled));
    }

    window.companionOpenGuardsConsoleLock = function () {
        if (typeof window.companionCloseEventEditor === 'function') window.companionCloseEventEditor();
        window.companionSwitchTab('guards_ice');
        setTimeout(() => {
            const box = document.getElementById('cmp-console-lock-box');
            if (box) box.scrollIntoView({ behavior: 'smooth', block: 'center' });
            document.getElementById('cmp-allow-console-actions')?.focus();
        }, 80);
    };

    function applyCloudLockUI(unlocked, allowed) {
        const box = document.getElementById('cmp-cloud-lock-box');
        const icon = document.getElementById('cmp-cloud-lock-icon');
        const allowRow = document.getElementById('cmp-fo-allow-cloud-row');
        const allowCb = document.getElementById('cmp-fo-allow-cloud');
        const unlockCb = document.getElementById('cmp-fo-cloud-unlock');

        if (unlockCb) unlockCb.checked = Boolean(unlocked);
        if (allowCb) {
            allowCb.disabled = !unlocked;
            allowCb.checked = Boolean(unlocked && allowed);
        }
        if (allowRow) allowRow.classList.toggle('cmp-locked-row', !unlocked);
        if (box) box.classList.toggle('is-unlocked', Boolean(unlocked));
        if (icon) icon.className = unlocked ? 'fas fa-lock-open' : 'fas fa-lock';
    }

    function populatePresetDropdown(presets, selectedId) {
        const sel = document.getElementById('cmp-dedicated-preset');
        if (!sel) return;
        const firstOpt = sel.options[0] ? sel.options[0].textContent : 'Follow Active System Global Preset (Default)';
        sel.innerHTML = '';
        const defOpt = document.createElement('option');
        defOpt.value = '';
        defOpt.textContent = firstOpt;
        sel.appendChild(defOpt);

        (presets || []).forEach((p) => {
            const opt = document.createElement('option');
            opt.value = p.id;
            const suffix = p.backend_type ? ` (${p.backend_type}${p.model_name ? ': ' + p.model_name : ''})` : '';
            opt.textContent = `${p.name}${suffix}`;
            sel.appendChild(opt);
        });
        sel.value = selectedId || '';
    }

    function applyConfigToForm(cfg, presets, status) {
        _cmpConfig = cfg;
        const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v ?? ''; };
        const setChk = (id, v) => { const el = document.getElementById(id); if (el) el.checked = Boolean(v); };

        setVal('cmp-min-severity', cfg.min_severity || 'info');
        populatePresetDropdown(presets, cfg.dedicated_preset_id || '');
        setVal('cmp-style-mode', cfg.default_style_mode || 'creative_live');
        setVal('cmp-precision-mode', cfg.default_precision_mode || 'auto');
        setVal('cmp-language', cfg.language || 'auto');
        setVal('cmp-voice-output', cfg.voice_output || 'auto');
        setVal('cmp-journal-retention', cfg.journal_retention || '3_months');
        setVal('cmp-address-as', cfg.address_user_as || 'Admin');
        setVal('cmp-max-tokens', cfg.max_spoken_tokens ?? 65);
        setVal('cmp-instructions', cfg.custom_instructions || '');

        const fo = cfg.failover || {};
        setChk('cmp-fo-offline-local', fo.offline_fallback_to_local !== false);
        setVal('cmp-fo-local-model', fo.local_fallback_model || '');
        applyCloudLockUI(Boolean(fo.cloud_failover_unlocked), Boolean(fo.allow_local_to_cloud_failover));
        applyConsoleLockUI(Boolean(cfg.allow_console_actions));

        const g = cfg.context_guards || {};
        setChk('cmp-quiet-enabled', g.quiet_hours_enabled !== false);
        setChk('cmp-quiet-crit', g.allow_critical_during_quiet_hours !== false);
        setVal('cmp-quiet-start', g.quiet_hours_start || '23:30');
        setVal('cmp-quiet-end', g.quiet_hours_end || '08:00');
        setVal('cmp-voice-cooldown', g.global_voice_cooldown_sec ?? 45);

        const wd = cfg.network_watchdog || {};
        setChk('cmp-wd-enabled', wd.enabled !== false);
        setVal('cmp-wd-poll', wd.poll_interval_sec ?? 10);
        setChk('cmp-wd-arp', wd.arp_scan_enabled !== false);
        setChk('cmp-wd-proxy', wd.check_proxy_vpn !== false);
        setChk('cmp-wd-ip', wd.check_public_ip !== false);
        setVal('cmp-wd-macs', Array.isArray(wd.trusted_macs) ? wd.trusted_macs.join('\n') : '');

        if (typeof NS.renderRules === 'function') NS.renderRules(cfg.rules || {}, _cmpCatalog, _cmpCategories);
        if (typeof NS.applyExternalConfig === 'function') NS.applyExternalConfig(cfg.external_notifications || {});
        if (typeof NS.refreshAddressBookEmergencyBridge === 'function') NS.refreshAddressBookEmergencyBridge();
        if (typeof NS.refreshLanDevices === 'function') NS.refreshLanDevices();
        if (typeof NS.renderTelemetry === 'function') NS.renderTelemetry(status);
    }

    NS.applyFullServerPayload = function (data, opts) {
        if (!data || typeof data !== 'object') return;
        if (data.catalog) _cmpCatalog = data.catalog;
        if (data.categories) _cmpCategories = data.categories;
        if (Array.isArray(data.presets)) _globalPresetsCache = data.presets;
        if (data.config) {
            applyConfigToForm(data.config, _globalPresetsCache, data.status || {});
        }
        if (Array.isArray(data.companion_presets) && typeof NS.renderCompanionPresetsBar === 'function') {
            NS.renderCompanionPresetsBar(
                data.companion_presets,
                (data.config && data.config.active_companion_preset) || 'hecos_default',
                {
                    defaultId: data.default_companion_preset || (data.config && data.config.default_companion_preset) || 'hecos_default',
                    activePresetDiff: data.active_preset_diff || null,
                    resetDirty: Boolean(!opts || opts.resetDirty !== false),
                    config: data.config || _cmpConfig,
                }
            );
        } else if (typeof NS.updatePresetDirtyState === 'function') {
            NS.updatePresetDirtyState();
        }
        if ((Array.isArray(data.installed_event_packs) || data.flows_summary) && typeof NS.renderInstalledEventPacks === 'function') {
            NS.renderInstalledEventPacks(data.installed_event_packs || [], data.flows_summary || null);
        }
    };

    function collectFormPayload() {
        const getVal = (id, fb = '') => { const el = document.getElementById(id); return el ? el.value : fb; };
        const getChk = (id, fb = false) => { const el = document.getElementById(id); return el ? el.checked : fb; };

        const macRaw = getVal('cmp-wd-macs', '');
        const trustedMacs = macRaw.split(/\r?\n|,/).map((s) => s.trim().toLowerCase()).filter(Boolean);
        const cloudUnlocked = getChk('cmp-fo-cloud-unlock', false);
        const allowCloud = cloudUnlocked && getChk('cmp-fo-allow-cloud', false);

        return {
            min_severity: getVal('cmp-min-severity', 'info'),
            dedicated_preset_id: getVal('cmp-dedicated-preset', ''),
            default_style_mode: getVal('cmp-style-mode', 'creative_live'),
            default_precision_mode: getVal('cmp-precision-mode', 'auto'),
            language: getVal('cmp-language', 'auto'),
            voice_output: getVal('cmp-voice-output', 'auto'),
            journal_retention: getVal('cmp-journal-retention', '3_months'),
            address_user_as: getVal('cmp-address-as', 'Admin').trim() || 'Admin',
            max_spoken_tokens: Math.max(16, Math.min(300, Number(getVal('cmp-max-tokens', '65')) || 65)),
            custom_instructions: getVal('cmp-instructions', ''),
            failover: {
                offline_fallback_to_local: getChk('cmp-fo-offline-local', true),
                local_fallback_model: getVal('cmp-fo-local-model', '').trim(),
                cloud_failover_unlocked: cloudUnlocked,
                allow_local_to_cloud_failover: allowCloud,
            },
            allow_console_actions: getChk('cmp-allow-console-actions', false),
            context_guards: {
                quiet_hours_enabled: getChk('cmp-quiet-enabled', true),
                allow_critical_during_quiet_hours: getChk('cmp-quiet-crit', true),
                quiet_hours_start: getVal('cmp-quiet-start', '23:30'),
                quiet_hours_end: getVal('cmp-quiet-end', '08:00'),
                global_voice_cooldown_sec: Math.max(0, Number(getVal('cmp-voice-cooldown', '45')) || 0),
            },
            network_watchdog: {
                enabled: getChk('cmp-wd-enabled', true),
                poll_interval_sec: Math.max(3, Number(getVal('cmp-wd-poll', '10')) || 10),
                arp_scan_enabled: getChk('cmp-wd-arp', true),
                check_proxy_vpn: getChk('cmp-wd-proxy', true),
                check_public_ip: getChk('cmp-wd-ip', true),
                trusted_macs: trustedMacs,
                device_names: (_cmpConfig && _cmpConfig.network_watchdog && _cmpConfig.network_watchdog.device_names)
                    ? { ..._cmpConfig.network_watchdog.device_names }
                    : {},
            },
            external_notifications: (typeof NS.getExternalConfig === 'function')
                ? NS.getExternalConfig()
                : ((_cmpConfig && _cmpConfig.external_notifications) || {}),
            useful_contacts: (_cmpConfig && _cmpConfig.useful_contacts) || [],
            category_styles: (_cmpConfig && _cmpConfig.category_styles) ? _cmpConfig.category_styles : {},
            rules: (_cmpConfig && _cmpConfig.rules) ? _cmpConfig.rules : {},
        };
    }

    window.companionOnCloudLockChanged = function () {
        const unlocked = Boolean(document.getElementById('cmp-fo-cloud-unlock')?.checked);
        const allowCb = document.getElementById('cmp-fo-allow-cloud');
        if (!unlocked && allowCb) allowCb.checked = false;
        applyCloudLockUI(unlocked, Boolean(allowCb && allowCb.checked));
        window.companionSaveConfig();
    };

    window.companionTogglePause = async function () {
        try {
            const currPaused = Boolean(_cmpConfig && _cmpConfig.session_paused);
            const res = await fetch('/api/ext/companion/toggle', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ session_paused: !currPaused }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                if (_cmpConfig) _cmpConfig.session_paused = data.session_paused;
                if (typeof NS.renderTelemetry === 'function') NS.renderTelemetry(data.status);
                try {
                    if (typeof BroadcastChannel !== 'undefined') {
                        new BroadcastChannel('hecos_quick_controls').postMessage({ kind: 'quick_state', payload: { session_paused: Boolean(data.session_paused) } });
                    }
                } catch (_) {}
                NS.showStatus(data.session_paused ? 'Session DND Paused' : '✓ Session Resumed', false);
            }
        } catch (err) {
            NS.showStatus('Pause toggle failed: ' + err, true);
        }
    };

    window.companionToggleNightMode = async function (ev) {
        const isReset = Boolean(ev && (ev.type === 'contextmenu' || ev.shiftKey));
        if (ev && ev.type === 'contextmenu') ev.preventDefault();
        try {
            const res = await fetch('/api/ext/companion/night_mode', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ action: isReset ? 'reset' : 'toggle' }),
            });
            const data = await res.json();
            if (res.ok && data.ok && data.status) {
                if (typeof NS.renderTelemetry === 'function') NS.renderTelemetry(data.status);
                try {
                    if (typeof BroadcastChannel !== 'undefined') {
                        new BroadcastChannel('hecos_quick_controls').postMessage({
                            kind: 'quick_state',
                            payload: {
                                quiet_hours_enabled: Boolean(data.status.quiet_hours_enabled),
                                quiet_hours_active: Boolean(data.status.quiet_hours_active),
                                quiet_hours_override: data.status.quiet_hours_override,
                                quiet_hours_window: data.status.quiet_hours_window || '',
                            },
                        });
                    }
                } catch (_) {}
                if (isReset) NS.showStatus('✓ Night Mode reset to Auto schedule.', false);
                else NS.showStatus(data.status.quiet_hours_active ? 'Night Mode ON (temporary override).' : '✓ Night Mode OFF (voice active).', false);
            }
        } catch (err) {
            NS.showStatus('Night Mode toggle failed: ' + err, true);
        }
    };

    window.companionSaveConfig = async function (opts) {
        const silent = Boolean(opts && opts.silent);
        try {
            const payload = collectFormPayload();
            const res = await fetch('/api/ext/companion/config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                const prevWd = (_cmpConfig && _cmpConfig.network_watchdog) || {};
                const nextWd = (data.config && data.config.network_watchdog) || {};
                const wdFlagsChanged = (
                    prevWd.enabled !== nextWd.enabled ||
                    prevWd.arp_scan_enabled !== nextWd.arp_scan_enabled ||
                    prevWd.check_proxy_vpn !== nextWd.check_proxy_vpn ||
                    prevWd.check_public_ip !== nextWd.check_public_ip
                );
                _cmpConfig = data.config;
                if (data.catalog) _cmpCatalog = data.catalog;
                const fo = (data.config && data.config.failover) || {};
                applyCloudLockUI(Boolean(fo.cloud_failover_unlocked), Boolean(fo.allow_local_to_cloud_failover));
                applyConsoleLockUI(Boolean(data.config && data.config.allow_console_actions));
                if (wdFlagsChanged && typeof NS.renderRules === 'function') {
                    NS.renderRules(data.config.rules || {}, _cmpCatalog, _cmpCategories);
                }
                if (typeof NS.renderTelemetry === 'function') NS.renderTelemetry(data.status);
                if (typeof NS.updatePresetDirtyState === 'function') NS.updatePresetDirtyState(data.config);
                if (!silent) NS.showStatus('✓ Companion configuration saved.', false);
            } else {
                NS.showStatus('Save error: ' + (data.error || 'Unknown error'), true);
            }
        } catch (err) {
            NS.showStatus('Network error: ' + err, true);
        }
    };

    window.companionResetDefaults = async function () {
        const confirmed = await NS.confirmModal({
            title: 'Reset Companion Defaults',
            message: 'Reset all Proactive Companion settings back to factory defaults?',
            confirmLabel: 'Reset Defaults',
            danger: true,
            iconClass: 'fas fa-rotate-left',
        });
        if (!confirmed) return;
        try {
            const res = await fetch('/api/ext/companion/reset', { method: 'POST' });
            const data = await res.json();
            if (res.ok && data.ok) {
                await window.companionLoadPanel(true);
                NS.showStatus('✓ Companion settings restored to defaults.', false);
            }
        } catch (err) {
            NS.showStatus('Reset failed: ' + err, true);
        }
    };

    let _loadPanelInFlight = null;
    let _lastLoadedAt = 0;
    let _deepLinkConsumed = false;

    function _resolveDeepLinkTopic(rawKey) {
        const key = String(rawKey || '').trim();
        if (!key) return '';
        const cat = _cmpCatalog || {};
        if (cat[key]) return key;
        if (cat[`custom.${key}`]) return `custom.${key}`;
        for (const [topic, meta] of Object.entries(cat)) {
            const tc = (meta && meta.trigger_config) || {};
            const ep = (meta && meta.execution_params) || {};
            if (tc.linked_flow_id === key || ep.flow_id === key) return topic;
        }
        return '';
    }

    function _consumePendingDeepLinkEdit() {
        if (_deepLinkConsumed) return;
        try {
            const params = new URLSearchParams(window.location.search || '');
            const rawTarget = (params.get('edit_event') || '').trim();
            if (!rawTarget) return;
            _deepLinkConsumed = true;
            const resolved = _resolveDeepLinkTopic(rawTarget);
            if (typeof window.companionSwitchTab === 'function') {
                window.companionSwitchTab('events');
            }
            // Strip query param so subsequent refreshes don't re-open the modal
            try {
                params.delete('edit_event');
                const qs = params.toString();
                const cleanUrl = `${window.location.pathname}${qs ? '?' + qs : ''}${window.location.hash || ''}`;
                window.history.replaceState({}, '', cleanUrl);
            } catch (_) {}
            if (resolved && typeof window.companionOpenEventEditor === 'function') {
                setTimeout(() => window.companionOpenEventEditor(resolved), 90);
            } else if (typeof NS.showStatus === 'function') {
                NS.showStatus(`Event '${rawTarget}' not found in Companion rules catalog.`, true);
            }
        } catch (_) {}
    }

    window.companionLoadPanel = async function (force = false) {
        if (!force && _loadPanelInFlight) return _loadPanelInFlight;
        if (!force && _lastLoadedAt && (Date.now() - _lastLoadedAt) < 1200) return;

        const run = (async () => {
            try {
                const res = await fetch('/api/ext/companion/config');
                const data = await res.json();
                if (res.ok && data.ok) {
                    NS.applyFullServerPayload(data);
                    _lastLoadedAt = Date.now();
                    if (typeof window.companionRefreshJournal === 'function') window.companionRefreshJournal();
                    _consumePendingDeepLinkEdit();
                }
            } catch (err) {
                NS.showStatus('Failed loading Companion config: ' + err, true);
            } finally {
                if (_loadPanelInFlight === run) _loadPanelInFlight = null;
            }
        })();
        _loadPanelInFlight = run;
        return run;
    };

    try {
        if (typeof BroadcastChannel !== 'undefined') {
            const ch = new BroadcastChannel('hecos_companion_sync');
            ch.onmessage = (ev) => {
                if (ev && ev.data && ev.data.type === 'module_enabled_changed') {
                    window.companionLoadPanel(true);
                }
            };
        }
    } catch (_) {}

    initWorkspaceTabs();
    if (typeof NS.startLiveTelemetryPolling === 'function') NS.startLiveTelemetryPolling();
    window.companionLoadPanel();
})();
