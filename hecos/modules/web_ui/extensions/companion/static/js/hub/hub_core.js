/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_core.js
 * Core Central Hub controller: form state, telemetry, Privacy Lock, test runner,
 * and live BroadcastChannel sync with Module Manager -> Core System (Built-in).
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    let _cmpConfig = null;
    let _cmpCatalog = {};
    let _cmpCategories = {};
    let _globalPresetsCache = [];

    const TAB_STORAGE_KEY = 'hecos_cmp_active_tab_v1';
    const VALID_TABS = new Set(['events', 'voice_safety', 'guards_ice', 'journal']);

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
        if (key === 'guards_ice' && typeof NS.refreshAddressBookEmergencyBridge === 'function') {
            NS.refreshAddressBookEmergencyBridge();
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

    const SECTION_STORAGE_KEY = 'hecos_cmp_sections_open_v1';
    const DEFAULT_SECTIONS_OPEN = {
        identity: false,
        failover: false,
        guards: false,
        contacts: false,
        journal: true,
    };

    function loadSectionOpenMap() {
        try {
            const raw = localStorage.getItem(SECTION_STORAGE_KEY);
            if (raw) {
                const parsed = JSON.parse(raw);
                if (parsed && typeof parsed === 'object') {
                    return Object.assign({}, DEFAULT_SECTIONS_OPEN, parsed);
                }
            }
        } catch (_) {}
        return Object.assign({}, DEFAULT_SECTIONS_OPEN);
    }

    function saveSectionOpenMap(map) {
        try {
            localStorage.setItem(SECTION_STORAGE_KEY, JSON.stringify(map));
        } catch (_) {}
    }

    function applySectionStateDOM(sectionId, isOpen) {
        const card = document.querySelector(`.cmp-collapsible-card[data-cmp-section="${sectionId}"]`);
        if (!card) return;
        card.classList.toggle('is-collapsed', !isOpen);
        const btn = card.querySelector('.cmp-sec-toggle-btn');
        if (btn) {
            btn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
            btn.title = isOpen ? 'Collapse section (-)' : 'Expand section (+)';
            const icon = btn.querySelector('i');
            if (icon) icon.className = isOpen ? 'fas fa-minus-circle' : 'fas fa-plus-circle';
        }
    }

    function initCollapsibleSections() {
        const map = loadSectionOpenMap();
        Object.keys(DEFAULT_SECTIONS_OPEN).forEach((secId) => {
            applySectionStateDOM(secId, Boolean(map[secId]));
        });
    }

    window.companionToggleSection = function (sectionId) {
        const key = String(sectionId || '');
        if (!key) return;
        const map = loadSectionOpenMap();
        const nextOpen = !Boolean(map[key]);
        map[key] = nextOpen;
        saveSectionOpenMap(map);
        applySectionStateDOM(key, nextOpen);
    };

    function updateSectionSummaries(cfg) {
        if (!cfg) return;
        const idBadge = document.getElementById('cmp-sum-identity');
        if (idBadge) {
            const sevMap = { info: 'All Severities', important: 'Important & Critical', critical: 'Critical Only' };
            const styleMap = { creative_live: 'Creative Live', persona_llm: 'Guided LLM', template_fast: 'Static Fast' };
            const sevTxt = sevMap[cfg.min_severity || 'info'] || 'All Severities';
            const style = styleMap[cfg.default_style_mode] || cfg.default_style_mode || 'Creative Live';
            const preset = cfg.dedicated_preset_id ? ` · ${cfg.dedicated_preset_id}` : '';
            idBadge.textContent = `${sevTxt} · ${style}${preset}`;
        }

        const foBadge = document.getElementById('cmp-sum-failover');
        if (foBadge) {
            const fo = cfg.failover || {};
            const unlocked = Boolean(fo.cloud_failover_unlocked && fo.allow_local_to_cloud_failover);
            foBadge.textContent = unlocked ? 'Cloud Opt-in Unlocked' : 'Cloud Locked (Private)';
            foBadge.classList.toggle('is-warn', unlocked);
        }

        const gdBadge = document.getElementById('cmp-sum-guards');
        if (gdBadge) {
            const wd = cfg.network_watchdog || {};
            const g = cfg.context_guards || {};
            const wdTxt = wd.enabled !== false ? 'Watchdog ON' : 'Watchdog OFF';
            const quietTxt = g.quiet_hours_enabled !== false
                ? ` · Quiet ${g.quiet_hours_start || '23:30'}–${g.quiet_hours_end || '08:00'}`
                : '';
            gdBadge.textContent = `${wdTxt}${quietTxt}`;
            gdBadge.classList.toggle('is-zero', wd.enabled === false);
        }
    }

    NS.getConfig = () => _cmpConfig;
    NS.getCatalog = () => _cmpCatalog;
    NS.getCategories = () => _cmpCategories;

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

    function renderTelemetry(status) {
        if (!status) return;
        const engEl = document.getElementById('cmp-stat-engine');
        const netEl = document.getElementById('cmp-stat-network');
        const wdEl = document.getElementById('cmp-stat-watchdog');
        const lockEl = document.getElementById('cmp-stat-cloud-lock');
        const quietEl = document.getElementById('cmp-stat-quiet');
        const quietTile = document.getElementById('cmp-stat-quiet-tile');
        const quietBadge = document.getElementById('cmp-quiet-live-badge');
        const delEl = document.getElementById('cmp-stat-delivered');
        const pauseLabel = document.getElementById('cmp-pause-label');

        if (engEl) {
            const label = !status.enabled ? 'OFF' : (status.session_paused ? 'PAUSED (DND)' : 'ACTIVE');
            engEl.textContent = label;
            engEl.className = 'cmp-stat-val ' + (!status.enabled ? 'is-err' : (status.session_paused ? 'is-warn' : 'is-ok'));
        }
        if (netEl) {
            netEl.textContent = status.network_offline ? 'OFFLINE' : 'ONLINE';
            netEl.className = 'cmp-stat-val ' + (status.network_offline ? 'is-err' : 'is-ok');
        }
        if (wdEl) {
            const wdRunning = Boolean(status.watchdog && status.watchdog.running);
            wdEl.textContent = wdRunning ? 'MONITORING' : 'STOPPED';
            wdEl.className = 'cmp-stat-val ' + (wdRunning ? 'is-ok' : 'is-warn');
        }
        if (lockEl) {
            const locked = status.cloud_failover_locked !== false;
            lockEl.textContent = locked ? 'LOCKED (SAFE)' : 'OPT-IN UNLOCKED';
            lockEl.className = 'cmp-stat-val ' + (locked ? 'is-locked' : 'is-warn');
        }
        if (quietEl) {
            const qEnabled = status.quiet_hours_enabled !== false;
            const qActive = Boolean(status.quiet_hours_active);
            const qWin = status.quiet_hours_window ? ` (${status.quiet_hours_window})` : '';
            if (!qEnabled) {
                quietEl.innerHTML = '<i class="fas fa-bell"></i> OFF';
                quietEl.className = 'cmp-stat-val';
            } else if (qActive) {
                quietEl.innerHTML = `<i class="fas fa-moon"></i> NIGHT${qWin}`;
                quietEl.className = 'cmp-stat-val is-night';
            } else {
                quietEl.innerHTML = `<i class="fas fa-sun"></i> DAYTIME`;
                quietEl.className = 'cmp-stat-val is-ok';
            }
            if (quietTile) quietTile.classList.toggle('is-night-active', Boolean(qEnabled && qActive));
            if (quietBadge) {
                quietBadge.style.display = (qEnabled && qActive) ? 'inline-flex' : 'none';
                quietBadge.title = `Night Mode / Quiet Hours is active right now${qWin}: non-critical proactive messages are delivered as text without spoken TTS.`;
            }
        }
        if (delEl) delEl.textContent = String((status.stats && status.stats.delivered) ?? 0);
        if (pauseLabel) pauseLabel.textContent = status.session_paused ? 'Resume Session' : 'Pause Session (DND)';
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
        if (typeof NS.refreshAddressBookEmergencyBridge === 'function') NS.refreshAddressBookEmergencyBridge();
        updateSectionSummaries(cfg);
        renderTelemetry(status);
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
                    resetDirty: Boolean(!opts || opts.resetDirty !== false),
                    config: data.config || _cmpConfig,
                }
            );
        } else if (typeof NS.updatePresetDirtyState === 'function') {
            NS.updatePresetDirtyState();
        }
        if (Array.isArray(data.installed_event_packs) && typeof NS.renderInstalledEventPacks === 'function') {
            NS.renderInstalledEventPacks(data.installed_event_packs);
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
            },
            useful_contacts: (_cmpConfig && _cmpConfig.useful_contacts) || [],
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
                renderTelemetry(data.status);
                NS.showStatus(data.session_paused ? 'Session DND Paused' : '✓ Session Resumed', false);
            }
        } catch (err) {
            NS.showStatus('Pause toggle failed: ' + err, true);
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
                _cmpConfig = data.config;
                if (data.catalog) _cmpCatalog = data.catalog;
                const fo = (data.config && data.config.failover) || {};
                applyCloudLockUI(Boolean(fo.cloud_failover_unlocked), Boolean(fo.allow_local_to_cloud_failover));
                updateSectionSummaries(data.config);
                renderTelemetry(data.status);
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

    window.companionRunQuickTest = async function (eventType, simulateOffline, btnEl) {
        const esc = NS.escHtml;
        const origHtml = btnEl ? btnEl.innerHTML : '';
        if (btnEl) {
            btnEl.disabled = true;
            btnEl.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Testing...';
        }
        const ruleCard = document.querySelector(`.cmp-rule-item[data-topic="${CSS.escape(eventType)}"]`);
        const inlineBox = ruleCard ? ruleCard.querySelector('.cmp-rule-test-result') : null;
        if (inlineBox) {
            inlineBox.style.display = 'block';
            inlineBox.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Generating announcement &amp; voice...';
        }
        NS.showStatus(`Running test '${eventType}'...`, false);
        try {
            const res = await fetch('/api/ext/companion/test', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    event_type: eventType,
                    simulate_offline: simulateOffline ? true : null,
                    ignore_rule_disabled: true,
                }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                if (data.status) renderTelemetry(data.status);
                if (data.suppressed) {
                    const msg = `Test suppressed by policy: ${data.reason}`;
                    if (inlineBox) inlineBox.textContent = msg;
                    NS.showStatus(msg, true);
                    NS.showToast(msg, true);
                } else {
                    const ev = data.event || {};
                    const text = ev.text || 'Delivered';
                    const fo = ev.failover_mode || 'none';
                    const langTag = ev.language ? ev.language.toUpperCase() : '';
                    const styleTag = ev.style_used || '';
                    const preset = ev.preset_name ? `[${ev.preset_name}] ` : '';
                    const audioUrl = ev.audio_url || '';

                    if (audioUrl && ev.auto_play_browser !== false) {
                        window.companionPlayAudio(audioUrl);
                    }
                    if (inlineBox) {
                        const replayBtn = audioUrl
                            ? `<button type="button" class="cmp-btn-mini" style="margin-left:8px;" onclick="window.companionPlayAudio('${esc(audioUrl)}')"><i class="fas fa-volume-high"></i> Replay</button>`
                            : '';
                        const metaChips = [langTag, styleTag, fo !== 'none' ? `failover:${fo}` : ''].filter(Boolean).join(' · ');
                        inlineBox.innerHTML = `<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
                            <span><strong>${esc(preset)}</strong>${esc(text)} <em style="color:var(--muted);font-size:0.86em;">(${esc(metaChips)})</em></span>
                            ${replayBtn}
                        </div>`;
                    }
                    NS.showStatus(`✓ Delivered (${langTag} · ${styleTag}): ${preset}${text}`, false);
                    NS.showToast(`${preset}${text}`, false);
                }
                if (typeof window.companionRefreshJournal === 'function') window.companionRefreshJournal();
            } else {
                const errMsg = 'Test failed: ' + (data.error || 'Unknown error');
                if (inlineBox) inlineBox.textContent = errMsg;
                NS.showStatus(errMsg, true);
                NS.showToast(errMsg, true);
            }
        } catch (err) {
            const errMsg = 'Test error: ' + err;
            if (inlineBox) inlineBox.textContent = errMsg;
            NS.showStatus(errMsg, true);
            NS.showToast(errMsg, true);
        } finally {
            if (btnEl) {
                btnEl.disabled = false;
                btnEl.innerHTML = origHtml;
            }
        }
    };

    let _loadPanelInFlight = null;
    let _lastLoadedAt = 0;

    window.companionLoadPanel = async function (force = false) {
        if (!force && _loadPanelInFlight) return _loadPanelInFlight;
        // Skip duplicate non-forced back-to-back calls (hub_core init + config_core_navigation showTab)
        if (!force && _lastLoadedAt && (Date.now() - _lastLoadedAt) < 1200) return;

        const run = (async () => {
            try {
                const res = await fetch('/api/ext/companion/config');
                const data = await res.json();
                if (res.ok && data.ok) {
                    NS.applyFullServerPayload(data);
                    _lastLoadedAt = Date.now();
                    if (typeof window.companionRefreshJournal === 'function') window.companionRefreshJournal();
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
    initCollapsibleSections();
    window.companionLoadPanel();
})();
