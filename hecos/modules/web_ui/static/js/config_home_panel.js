/* config_home_panel.js
 * Controller for the modernized Hecos-Home Central Hub panel (Option 1 — clean & harmonized).
 * Handles sub-tabs, live KPI tiles, Quick Controls audio feedback sync, and default remote layout.
 */
(function () {
    'use strict';

    const SUBTAB_KEY = 'hecos_hh_subtab_v1';
    const QC_SFX_KEY = 'hecos_qc_sfx_enabled_v1';
    const QC_FLOAT_KEY = 'hecos_qc_floating_v1';
    const CHANNEL_NAME = 'hecos_quick_controls';
    const QC_SKIN_KEY = 'hecos_qc_skin_v1';
    const CHAT_HL_KEY = 'hecos_chat_hl_v1';
    const CHAT_HL_DEFAULTS = { enabled: true, style: 'syntax', slash_commands: true, module_tags: true, placeholders: true, custom_keywords: '' };

    function _readChatHl() {
        try {
            const raw = JSON.parse(localStorage.getItem(CHAT_HL_KEY) || 'null');
            if (raw && typeof raw === 'object') return Object.assign({}, CHAT_HL_DEFAULTS, raw);
        } catch (_) {}
        return Object.assign({}, CHAT_HL_DEFAULTS);
    }

    function _writeChatHl(next) {
        try { localStorage.setItem(CHAT_HL_KEY, JSON.stringify(next)); } catch (_) {}
        if (_bc) {
            try { _bc.postMessage({ kind: 'chat_hl_cfg', payload: next, ts: Date.now() }); } catch (_) {}
        }
    }

    function _syncChatHlUI() {
        const cfg = _readChatHl();
        const setChk = (id, v) => { const el = document.getElementById(id); if (el) el.checked = v !== false; };
        setChk('hh-hl-enabled', cfg.enabled);
        setChk('hh-hl-slash', cfg.slash_commands);
        setChk('hh-hl-modules', cfg.module_tags);
        setChk('hh-hl-placeholders', cfg.placeholders);
        const stEl = document.getElementById('hh-hl-style');
        if (stEl) stEl.value = (cfg.style === 'subtle' || cfg.style === 'badges') ? cfg.style : 'syntax';
        const cust = document.getElementById('hh-hl-custom');
        if (cust) cust.value = cfg.custom_keywords || '';
    }

    function _saveChatHlFromUI() {
        const getChk = (id) => { const el = document.getElementById(id); return el ? Boolean(el.checked) : true; };
        const stEl = document.getElementById('hh-hl-style');
        const cust = document.getElementById('hh-hl-custom');
        _writeChatHl({
            enabled: getChk('hh-hl-enabled'),
            style: stEl ? stEl.value : 'syntax',
            slash_commands: getChk('hh-hl-slash'),
            module_tags: getChk('hh-hl-modules'),
            placeholders: getChk('hh-hl-placeholders'),
            custom_keywords: cust ? cust.value : '',
        });
    }

    function _readSkin() {
        try {
            const v = localStorage.getItem(QC_SKIN_KEY);
            if (['modern', 'industrial', 'cockpit', 'classic', 'retro80s', 'minimal'].includes(v)) return v;
        } catch (_) {}
        return 'modern';
    }

    function setQcSkin(skin) {
        const val = ['industrial', 'cockpit', 'classic', 'retro80s', 'minimal'].includes(skin) ? skin : 'modern';
        try { localStorage.setItem(QC_SKIN_KEY, val); } catch (_) {}
        if (_bc) {
            try { _bc.postMessage({ kind: 'qc_skin', payload: val, ts: Date.now() }); } catch (_) {}
        }
    }

    let _bc = null;
    try {
        if (typeof BroadcastChannel !== 'undefined') _bc = new BroadcastChannel(CHANNEL_NAME);
    } catch (_) {}

    function _readBool(key, fallback) {
        try {
            const raw = localStorage.getItem(key);
            if (raw === null) return fallback;
            return raw === '1';
        } catch (_) {
            return fallback;
        }
    }

    function _writeBool(key, val) {
        try { localStorage.setItem(key, val ? '1' : '0'); } catch (_) {}
    }

    function switchSubTab(tabId) {
        const panel = document.getElementById('tab-chat_ui');
        if (!panel) return;
        const valid = ['appearance', 'controls', 'conversations'];
        const target = valid.includes(tabId) ? tabId : 'appearance';

        panel.querySelectorAll('.hh-subtab[data-hh-tab]').forEach((btn) => {
            const active = btn.dataset.hhTab === target;
            btn.classList.toggle('is-active', active);
            btn.setAttribute('aria-selected', active ? 'true' : 'false');
        });
        panel.querySelectorAll('.hh-pane[data-hh-pane]').forEach((pane) => {
            pane.classList.toggle('is-active', pane.dataset.hhPane === target);
        });
        try { sessionStorage.setItem(SUBTAB_KEY, target); } catch (_) {}
    }

    function syncStats() {
        const wMode = (document.getElementById('chatui-welcome-mode')?.value || 'hybrid').toUpperCase();
        const cursorRaw = document.getElementById('chatui-cursor-style')?.value || 'console';
        const cursorMap = { console: 'CONSOLE', cli_squares: 'CLI GRID', dots: 'DOTS' };
        const expFmt = (document.getElementById('wui-export-default-format')?.value || 'md').toUpperCase();
        const sfxOn = _readBool(QC_SFX_KEY, true);

        const elW = document.getElementById('hh-stat-welcome');
        const elC = document.getElementById('hh-stat-cursor');
        const elS = document.getElementById('hh-stat-sfx');
        const elE = document.getElementById('hh-stat-export');

        if (elW) elW.textContent = wMode;
        if (elC) elC.textContent = cursorMap[cursorRaw] || cursorRaw.toUpperCase();
        if (elS) {
            elS.textContent = sfxOn ? 'ON' : 'MUTED';
            elS.classList.toggle('is-accent', sfxOn);
            elS.classList.toggle('is-muted', !sfxOn);
        }
        if (elE) elE.textContent = `.${expFmt}`;
    }

    function syncLocalControls() {
        const sfxToggle = document.getElementById('hh-qc-sfx-toggle');
        if (sfxToggle) sfxToggle.checked = _readBool(QC_SFX_KEY, true);

        const floatToggle = document.getElementById('hh-qc-float-default');
        if (floatToggle) floatToggle.checked = _readBool(QC_FLOAT_KEY, false);

        syncStats();
    }

    function setQcSfx(enabled) {
        const val = Boolean(enabled);
        if (window.HecosQcSfx && typeof window.HecosQcSfx.setEnabled === 'function') {
            window.HecosQcSfx.setEnabled(val, { broadcast: true, preview: val });
        } else {
            _writeBool(QC_SFX_KEY, val);
            if (_bc) {
                try { _bc.postMessage({ kind: 'qc_sfx_enabled', payload: val, ts: Date.now() }); } catch (_) {}
            }
        }
        syncStats();
    }

    function testQcSfx() {
        if (window.HecosQcSfx && typeof window.HecosQcSfx.play === 'function') {
            const wasEnabled = window.HecosQcSfx.isEnabled();
            if (!wasEnabled) window.HecosQcSfx.setEnabled(true, { broadcast: true, preview: false });
            window.HecosQcSfx.play('on');
            syncLocalControls();
            return;
        }
        // Minimal inline fallback if qc_sfx.js isn't loaded yet
        try {
            const Ctx = window.AudioContext || window.webkitAudioContext;
            if (!Ctx) return;
            const ctx = new Ctx();
            const t0 = ctx.currentTime;
            const osc = ctx.createOscillator();
            const gain = ctx.createGain();
            osc.type = 'triangle';
            osc.frequency.setValueAtTime(880, t0);
            osc.frequency.exponentialRampToValueAtTime(1320, t0 + 0.08);
            gain.gain.setValueAtTime(0.08, t0);
            gain.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.1);
            osc.connect(gain);
            gain.connect(ctx.destination);
            osc.start(t0);
            osc.stop(t0 + 0.11);
        } catch (_) {}
    }

    function setQcFloatDefault(enabled) {
        _writeBool(QC_FLOAT_KEY, Boolean(enabled));
    }

    function setAllTopbarPills(visible) {
        const val = Boolean(visible);
        const ids = [
            'wui-tb-pill-server',
            'wui-tb-pill-backend',
            'wui-tb-pill-tools',
            'wui-tb-pill-companion',
            'wui-tb-pill-vision',
        ];
        ids.forEach((id) => {
            const el = document.getElementById(id);
            if (el) el.checked = val;
        });
        if (typeof window.broadcastChatUiConfig === 'function') {
            window.broadcastChatUiConfig({ persisted: false });
        }
        if (typeof window.saveConfig === 'function') {
            window.saveConfig(true);
        }
    }

    function openQuickControlsPopout() {
        const w = 356, h = 470;
        const left = Math.max(20, window.screenX + window.outerWidth - w - 30);
        const top = Math.max(20, window.screenY + 60);
        const win = window.open(
            '/quick_controls',
            'hecos_quick_controls_remote',
            `width=${w},height=${h},left=${left},top=${top},resizable=yes,scrollbars=no`
        );
        if (win) win.focus();
    }

    function initHomePanel() {
        const panel = document.getElementById('tab-chat_ui');
        if (!panel || panel.dataset.hhInit === '1') return;
        panel.dataset.hhInit = '1';

        let savedTab = 'appearance';
        try { savedTab = sessionStorage.getItem(SUBTAB_KEY) || 'appearance'; } catch (_) {}
        switchSubTab(savedTab);
        syncLocalControls();

        ['chatui-welcome-mode', 'chatui-cursor-style', 'wui-export-default-format'].forEach((id) => {
            const el = document.getElementById(id);
            if (el) el.addEventListener('change', syncStats);
        });

        const sfxEl = document.getElementById('hh-qc-sfx-toggle');
        if (sfxEl) sfxEl.addEventListener('change', () => setQcSfx(sfxEl.checked));

        const floatEl = document.getElementById('hh-qc-float-default');
        if (floatEl) floatEl.addEventListener('change', () => setQcFloatDefault(floatEl.checked));

        const skinEl = document.getElementById('hh-qc-skin-select');
        if (skinEl) {
            skinEl.value = _readSkin();
            skinEl.addEventListener('change', () => setQcSkin(skinEl.value));
        }

        _syncChatHlUI();
        ['hh-hl-enabled', 'hh-hl-style', 'hh-hl-slash', 'hh-hl-modules', 'hh-hl-placeholders'].forEach((id) => {
            const el = document.getElementById(id);
            if (el) el.addEventListener('change', _saveChatHlFromUI);
        });
        const hlCust = document.getElementById('hh-hl-custom');
        if (hlCust) {
            let hlTimer = null;
            hlCust.addEventListener('input', () => {
                clearTimeout(hlTimer);
                hlTimer = setTimeout(_saveChatHlFromUI, 280);
            });
        }

        _initChatTitleSettings();
    }

    let _ctUnlocked = false;
    let _ctDefaultPhrases = [];

    async function _initChatTitleSettings() {
        const modeEl = document.getElementById('ct-auto-mode');
        if (!modeEl) return;
        try {
            const [cfgRes, soulsRes] = await Promise.all([
                fetch('/api/chat/title/config', { cache: 'no-store' }).catch(() => null),
                fetch('/api/souls', { cache: 'no-store' }).catch(() => null),
            ]);
            const presetSel = document.getElementById('ct-ai-preset');
            if (soulsRes && soulsRes.ok && presetSel) {
                const sd = await soulsRes.json();
                presetSel.innerHTML = '<option value="">Use Active Chat Model</option>';
                if (sd && Array.isArray(sd.souls)) {
                    sd.souls.forEach((s) => {
                        const opt = document.createElement('option');
                        opt.value = s.meta?.id || '';
                        opt.textContent = s.meta?.name || s.meta?.id || '';
                        if (opt.value) presetSel.appendChild(opt);
                    });
                }
            }
            if (cfgRes && cfgRes.ok) {
                const d = await cfgRes.json();
                if (d && d.ok && d.config) {
                    _ctDefaultPhrases = Array.isArray(d.default_phrases) ? d.default_phrases : [];
                    _applyChatTitleConfigToUI(d.config);
                }
            }
        } catch (err) {
            console.debug('[HomePanel] Chat title config load skipped:', err);
        }

        ['ct-auto-mode', 'ct-trigger-after', 'ct-max-len', 'ct-ai-preset', 'ct-emit-presenter', 'ct-nl-enabled'].forEach((id) => {
            const el = document.getElementById(id);
            if (el) el.addEventListener('change', _saveChatTitleConfig);
        });
        const ta = document.getElementById('ct-trigger-phrases');
        if (ta) {
            let ctTimer = null;
            ta.addEventListener('input', () => {
                if (!_ctUnlocked) return;
                clearTimeout(ctTimer);
                ctTimer = setTimeout(_saveChatTitleConfig, 420);
            });
        }
    }

    function _applyChatTitleConfigToUI(cfg) {
        const setVal = (id, v) => { const el = document.getElementById(id); if (el && v !== undefined && v !== null) el.value = String(v); };
        const setChk = (id, v) => { const el = document.getElementById(id); if (el) el.checked = v !== false; };
        setVal('ct-auto-mode', cfg.auto_title_mode || 'smart_local');
        setVal('ct-trigger-after', cfg.trigger_after || 'first_exchange');
        setVal('ct-max-len', cfg.max_length || 48);
        setVal('ct-ai-preset', cfg.ai_preset_id || '');
        setChk('ct-emit-presenter', cfg.emit_presenter_event);
        setChk('ct-nl-enabled', cfg.nl_rename_enabled);
        const ta = document.getElementById('ct-trigger-phrases');
        if (ta) ta.value = Array.isArray(cfg.trigger_phrases) ? cfg.trigger_phrases.join('\n') : '';
    }

    async function _saveChatTitleConfig(extraPayload) {
        const ta = document.getElementById('ct-trigger-phrases');
        const body = Object.assign({
            auto_title_mode: document.getElementById('ct-auto-mode')?.value || 'smart_local',
            trigger_after: document.getElementById('ct-trigger-after')?.value || 'first_exchange',
            max_length: parseInt(document.getElementById('ct-max-len')?.value || '48', 10) || 48,
            ai_preset_id: document.getElementById('ct-ai-preset')?.value || '',
            emit_presenter_event: Boolean(document.getElementById('ct-emit-presenter')?.checked),
            nl_rename_enabled: Boolean(document.getElementById('ct-nl-enabled')?.checked),
            trigger_phrases: ta ? ta.value : '',
        }, extraPayload || {});
        try {
            const res = await fetch('/api/chat/title/config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body),
            });
            const d = await res.json();
            if (d && d.ok && d.config) {
                if (extraPayload && extraPayload.reset_phrases) _applyChatTitleConfigToUI(d.config);
                if (typeof window.showToast === 'function') window.showToast('Chat title settings saved.', 'success');
            }
        } catch (err) {
            console.warn('[HomePanel] Chat title config save error:', err);
        }
    }

    function toggleChatTitleLock() {
        _ctUnlocked = !_ctUnlocked;
        const ta = document.getElementById('ct-trigger-phrases');
        const btn = document.getElementById('ct-unlock-btn');
        if (ta) {
            ta.readOnly = !_ctUnlocked;
            ta.style.opacity = _ctUnlocked ? '1' : '0.82';
            if (_ctUnlocked) ta.focus();
        }
        if (btn) {
            btn.innerHTML = _ctUnlocked
                ? '<i class="fas fa-lock-open"></i> Lock'
                : '<i class="fas fa-lock"></i> Unlock Edit';
        }
    }

    function resetChatTitlePhrases() {
        _saveChatTitleConfig({ reset_phrases: true });
    }

    if (_bc) {
        _bc.addEventListener('message', (ev) => {
            const msg = ev && ev.data;
            if (msg && msg.kind === 'qc_sfx_enabled') syncLocalControls();
            if (msg && msg.kind === 'qc_skin') {
                const skinEl = document.getElementById('hh-qc-skin-select');
                if (skinEl) skinEl.value = _readSkin();
            }
        });
    }

    window.HecosHomePanel = {
        switchSubTab,
        syncStats,
        syncLocalControls,
        setQcSfx,
        testQcSfx,
        setQcFloatDefault,
        setQcSkin,
        setAllTopbarPills,
        openQuickControlsPopout,
        toggleChatTitleLock,
        resetChatTitlePhrases,
        init: initHomePanel,
    };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initHomePanel);
    } else {
        setTimeout(initHomePanel, 0);
    }
})();
