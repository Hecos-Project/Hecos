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
    }

    if (_bc) {
        _bc.addEventListener('message', (ev) => {
            const msg = ev && ev.data;
            if (msg && msg.kind === 'qc_sfx_enabled') syncLocalControls();
        });
    }

    window.HecosHomePanel = {
        switchSubTab,
        syncStats,
        syncLocalControls,
        setQcSfx,
        testQcSfx,
        setQcFloatDefault,
        setAllTopbarPills,
        openQuickControlsPopout,
        init: initHomePanel,
    };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initHomePanel);
    } else {
        setTimeout(initHomePanel, 0);
    }
})();
