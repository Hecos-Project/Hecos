/* hecos/modules/web_ui/static/js/quick_controls/qc_core.js
 * Modular Quick Controls controller:
 *  - Mode row (Night Mode, Companion DND, External Notifications)
 *  - Detachable draggable Floating Remote inside Chat (DOM reparenting — zero broken IDs)
 *  - Multi-monitor Pop-out Remote (/quick_controls) synced via BroadcastChannel
 */
(function () {
    'use strict';

    const FLOAT_KEY = 'hecos_qc_floating_v1';
    const POS_KEY = 'hecos_qc_float_pos_v1';
    const CHANNEL_NAME = 'hecos_quick_controls';

    let _bc = null;
    try {
        if (typeof BroadcastChannel !== 'undefined') _bc = new BroadcastChannel(CHANNEL_NAME);
    } catch (_) {}

    let _qState = {
        enabled: true,
        session_paused: false,
        quiet_hours_enabled: true,
        quiet_hours_active: false,
        quiet_hours_override: null,
        quiet_hours_window: '',
        external_enabled: true,
        sound_cues_enabled: true,
        automation_frozen: false,
    };

    function _toast(msg, type) {
        if (typeof window.showToast === 'function') window.showToast(msg, type || 'info');
    }

    function _emitSync(kind, payload) {
        if (!_bc) return;
        try { _bc.postMessage({ kind, payload, ts: Date.now() }); } catch (_) {}
    }

    function renderModeButtons() {
        const nightBtn = document.getElementById('qc-night-btn');
        const nightIcon = document.getElementById('qc-night-icon');
        const nightLbl = document.getElementById('qc-night-label');
        if (nightBtn) {
            const isNight = Boolean(_qState.quiet_hours_enabled && _qState.quiet_hours_active);
            const ov = _qState.quiet_hours_override;
            const win = _qState.quiet_hours_window ? ` (${_qState.quiet_hours_window})` : '';
            nightBtn.classList.toggle('qc-is-night', isNight);
            nightBtn.classList.toggle('off', !isNight);
            if (nightIcon) nightIcon.className = isNight ? 'fas fa-moon' : 'fas fa-sun';
            if (nightLbl) nightLbl.textContent = isNight ? (ov === 'on' ? 'NIGHT*' : 'NIGHT') : 'DAY';
            nightBtn.title = isNight
                ? `Night Mode ACTIVE${win}${ov === 'on' ? ' [Manual]' : ''} — Click to turn OFF · Right-click to reset Auto`
                : `Night Mode INACTIVE${win}${ov === 'off' ? ' [Temp OFF]' : ''} — Click to turn ON · Right-click to reset Auto`;
        }

        const dndBtn = document.getElementById('qc-dnd-btn');
        const dndIcon = document.getElementById('qc-dnd-icon');
        const dndLbl = document.getElementById('qc-dnd-label');
        if (dndBtn) {
            const paused = Boolean(_qState.session_paused);
            dndBtn.classList.toggle('qc-is-dnd', paused);
            dndBtn.classList.toggle('off', !paused);
            if (dndIcon) dndIcon.className = paused ? 'fas fa-bell-slash' : 'fas fa-bell';
            if (dndLbl) dndLbl.textContent = paused ? 'DND' : 'LIVE';
            dndBtn.title = paused
                ? 'Proactive Companion PAUSED (DND) — Click to resume alerts'
                : 'Proactive Companion LIVE — Click to pause session (DND)';
        }

        const extBtn = document.getElementById('qc-ext-btn');
        const extLbl = document.getElementById('qc-ext-label');
        if (extBtn) {
            const on = Boolean(_qState.external_enabled);
            extBtn.classList.toggle('qc-is-on', on);
            extBtn.classList.toggle('qc-is-off', !on);
            extBtn.classList.toggle('off', !on);
            if (extLbl) extLbl.textContent = on ? 'EXT' : 'EXT OFF';
            extBtn.title = on
                ? 'External Notifications (Mail/Telegram/WhatsApp) ON — Click to mute'
                : 'External Notifications OFF — Click to re-enable';
        }

        const panicBtn = document.getElementById('qc-panic-btn');
        const panicIcon = document.getElementById('qc-panic-icon');
        const panicLbl = document.getElementById('qc-panic-label');
        if (panicBtn) {
            const frozen = Boolean(_qState.automation_frozen);
            panicBtn.classList.toggle('is-frozen', frozen);
            if (panicIcon) panicIcon.className = frozen ? 'fas fa-play' : 'fas fa-hand';
            if (panicLbl) panicLbl.textContent = frozen ? 'FROZEN · CLICK TO RESUME' : 'PANIC STOP · FREEZE ALL';
            panicBtn.title = frozen
                ? 'Automations & Flows are FROZEN — Click or press Esc×2 to unfreeze and resume'
                : 'PANIC STOP: cut ALL audio (TTS + alarms + SFX), kill all Flows, and freeze automations until resumed  [Esc×2]';
        }

        syncVoiceMuteUI();
    }

    function syncVoiceMuteUI() {
        const ttsBtn = document.getElementById('tts-btn');
        const ttsOn = ttsBtn ? !ttsBtn.classList.contains('off') : (window.currentTTSOn !== false);
        const advBtn = document.getElementById('adv-voice-mute-btn');
        if (advBtn) {
            const ico = advBtn.querySelector('i');
            if (ico) {
                ico.className = ttsOn ? 'fas fa-volume-up' : 'fas fa-volume-xmark';
                ico.style.color = ttsOn ? 'var(--accent, #22d3ee)' : 'var(--red, #f87171)';
            }
            advBtn.style.opacity = ttsOn ? '1' : '0.65';
        }
    }

    async function refreshQuickState() {
        try {
            const [res, pres] = await Promise.all([
                fetch('/api/ext/companion/quick_state', { cache: 'no-store' }).catch(() => null),
                fetch('/api/system/panic_status', { cache: 'no-store' }).catch(() => null),
            ]);
            if (res && res.ok) {
                const data = await res.json();
                if (data.ok) _qState = { ..._qState, ...data };
            }
            if (pres && pres.ok) {
                const pdata = await pres.json();
                if (pdata.ok) _qState.automation_frozen = Boolean(pdata.frozen);
            }
            renderModeButtons();
        } catch (_) {}
    }

    window.qcTogglePanic = async function () {
        const isFrozen = Boolean(_qState.automation_frozen);
        const url = isFrozen ? '/api/system/panic_resume' : '/api/system/panic_stop';
        try {
            const res = await fetch(url, { method: 'POST' });
            const data = await res.json();
            if (res.ok && data.ok) {
                _qState.automation_frozen = Boolean(data.frozen);
                if (data.companion_paused !== undefined) _qState.session_paused = Boolean(data.companion_paused);
                if (!isFrozen && typeof window.companionStopSound === 'function') {
                    window.companionStopSound(true);
                }
                renderModeButtons();
                _emitSync('quick_state', _qState);
                if (_qState.automation_frozen) {
                    _toast(`PANIC STOP: all audio silenced, ${data.aborted_count || 0} flow(s) killed, automations FROZEN.`, 'warning');
                } else {
                    _toast('Automation Freeze released — Flows & Companion resumed.', 'success');
                }
            }
        } catch (err) {
            _toast('Panic control error: ' + err, 'error');
        }
    };

    window.qcToggleNightMode = async function (ev) {
        const isReset = Boolean(ev && (ev.type === 'contextmenu' || ev.shiftKey));
        if (ev && ev.type === 'contextmenu') ev.preventDefault();
        const action = isReset ? 'reset' : 'toggle';
        try {
            const res = await fetch('/api/ext/companion/night_mode', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ action }),
            });
            const data = await res.json();
            if (res.ok && data.ok && data.status) {
                _qState.quiet_hours_enabled = Boolean(data.status.quiet_hours_enabled);
                _qState.quiet_hours_active = Boolean(data.status.quiet_hours_active);
                _qState.quiet_hours_override = data.status.quiet_hours_override;
                _qState.quiet_hours_window = data.status.quiet_hours_window || '';
                renderModeButtons();
                _emitSync('quick_state', _qState);
                if (isReset) _toast('Night Mode reset to Auto schedule.', 'info');
                else _toast(_qState.quiet_hours_active ? 'Night Mode ON (non-critical TTS muted).' : 'Night Mode OFF (voice active).', 'info');
            }
        } catch (err) {
            _toast('Night Mode error: ' + err, 'error');
        }
    };

    window.qcToggleDnd = async function () {
        const nextPaused = !_qState.session_paused;
        try {
            const res = await fetch('/api/ext/companion/toggle', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ session_paused: nextPaused }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                _qState.session_paused = Boolean(data.session_paused);
                renderModeButtons();
                _emitSync('quick_state', _qState);
                _toast(_qState.session_paused ? 'Proactive Companion paused (DND).' : 'Proactive Companion resumed.', 'info');
            }
        } catch (err) {
            _toast('DND toggle error: ' + err, 'error');
        }
    };

    window.qcToggleExternal = async function () {
        const nextExt = !_qState.external_enabled;
        try {
            const res = await fetch('/api/ext/companion/quick_toggle', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ external_enabled: nextExt }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                _qState.external_enabled = Boolean(data.external_enabled);
                renderModeButtons();
                _emitSync('quick_state', _qState);
                _toast(_qState.external_enabled ? 'External Notifications (Mail/Telegram) enabled.' : 'External Notifications muted.', 'info');
            }
        } catch (err) {
            _toast('External toggle error: ' + err, 'error');
        }
    };

    // ── Draggable Floating Remote inside Chat ──────────────────────────────────
    function _ensureFloatingShell() {
        let shell = document.getElementById('qc-floating-shell');
        if (shell) return shell;
        shell = document.createElement('div');
        shell.id = 'qc-floating-shell';
        shell.innerHTML = `
            <div class="qc-float-head" id="qc-float-drag-handle" title="Drag anywhere">
                <span><i class="fas fa-sliders" style="margin-right:5px;"></i>QUICK CONTROLS</span>
                <div class="qc-title-actions">
                    <button type="button" class="qc-head-icon-btn" id="qc-sfx-float-btn" onclick="window.qcToggleSfx && window.qcToggleSfx(event)" title="Quick Controls audio feedback: ON — Click to mute" aria-pressed="true">
                        <i class="fas fa-volume-high"></i>
                    </button>
                    <button type="button" class="qc-head-icon-btn" onclick="window.qcOpenPopout()" title="Pop out to a separate window (for another monitor)">
                        <i class="fas fa-up-right-from-square"></i>
                    </button>
                    <button type="button" class="qc-head-icon-btn" onclick="window.qcSetFloating(false)" title="Dock back into Sidebar">
                        <i class="fas fa-compress-alt"></i>
                    </button>
                </div>
            </div>
            <div id="qc-floating-body"></div>
        `;
        document.body.appendChild(shell);

        // Restore saved position (clamped inside viewport)
        let left = Math.max(16, window.innerWidth - 300);
        let top = 74;
        try {
            const raw = JSON.parse(localStorage.getItem(POS_KEY) || 'null');
            if (raw && Number.isFinite(raw.left) && Number.isFinite(raw.top)) {
                left = Math.max(8, Math.min(window.innerWidth - 280, raw.left));
                top = Math.max(8, Math.min(window.innerHeight - 160, raw.top));
            }
        } catch (_) {}
        shell.style.left = `${left}px`;
        shell.style.top = `${top}px`;

        // Dragging logic
        const handle = shell.querySelector('#qc-float-drag-handle');
        let dragging = false, offX = 0, offY = 0;
        handle.addEventListener('mousedown', (e) => {
            if (e.target.closest('button')) return;
            dragging = true;
            const rect = shell.getBoundingClientRect();
            offX = e.clientX - rect.left;
            offY = e.clientY - rect.top;
            e.preventDefault();
        });
        window.addEventListener('mousemove', (e) => {
            if (!dragging) return;
            const nx = Math.max(6, Math.min(window.innerWidth - shell.offsetWidth - 6, e.clientX - offX));
            const ny = Math.max(6, Math.min(window.innerHeight - 60, e.clientY - offY));
            shell.style.left = `${nx}px`;
            shell.style.top = `${ny}px`;
        });
        window.addEventListener('mouseup', () => {
            if (!dragging) return;
            dragging = false;
            try {
                const rect = shell.getBoundingClientRect();
                localStorage.setItem(POS_KEY, JSON.stringify({ left: Math.round(rect.left), top: Math.round(rect.top) }));
            } catch (_) {}
        });
        return shell;
    }

    window.qcSetFloating = function (enable) {
        const inner = document.getElementById('qc-controls-inner');
        const dockHost = document.getElementById('qc-dock-host');
        const placeholder = document.getElementById('qc-docked-placeholder');
        if (!inner || !dockHost) return;
        const shell = _ensureFloatingShell();
        const floatBody = document.getElementById('qc-floating-body');

        if (enable) {
            floatBody.appendChild(inner);
            shell.classList.add('is-open');
            if (placeholder) placeholder.style.display = 'flex';
            try { localStorage.setItem(FLOAT_KEY, '1'); } catch (_) {}
            if (window.HecosQcSfx && typeof window.HecosQcSfx.syncMuteButtons === 'function') window.HecosQcSfx.syncMuteButtons();
        } else {
            dockHost.appendChild(inner);
            shell.classList.remove('is-open');
            if (placeholder) placeholder.style.display = 'none';
            try { localStorage.setItem(FLOAT_KEY, '0'); } catch (_) {}
        }
    };

    window.qcToggleFloating = function (ev) {
        if (ev) ev.stopPropagation();
        const shell = document.getElementById('qc-floating-shell');
        const isOpen = Boolean(shell && shell.classList.contains('is-open'));
        window.qcSetFloating(!isOpen);
    };

    window.qcOpenPopout = function (ev) {
        if (ev) ev.stopPropagation();
        const w = 356, h = 470;
        const left = Math.max(20, window.screenX + window.outerWidth - w - 30);
        const top = Math.max(20, window.screenY + 60);
        const win = window.open(
            '/quick_controls',
            'hecos_quick_controls_remote',
            `width=${w},height=${h},left=${left},top=${top},resizable=yes,scrollbars=no`
        );
        if (win) win.focus();
        else _toast('Pop-up blocked by browser — allow pop-ups for Hecos.', 'warning');
    };

    // Listen for live commands from the Pop-out Remote or Central Hub
    if (_bc) {
        _bc.onmessage = (ev) => {
            const msg = ev && ev.data;
            if (!msg) return;
            if (msg.kind === 'quick_state' && msg.payload) {
                _qState = { ..._qState, ...msg.payload };
                renderModeButtons();
            } else if (msg.kind === 'remote_cmd') {
                const cmd = msg.payload;
                if (cmd === 'mic' && typeof window.toggleMic === 'function') window.toggleMic();
                else if (cmd === 'tts' && typeof window.toggleTTS === 'function') window.toggleTTS();
                else if (cmd === 'ptt' && typeof window.togglePTT === 'function') window.togglePTT();
                else if (cmd === 'vision' && typeof window.toggleLiveVision === 'function') window.toggleLiveVision();
                else if (cmd === 'vision_profile' && typeof window.cycleVisionProfile === 'function') window.cycleVisionProfile();
                else if (cmd === 'vision_snap') {
                    if (typeof window.handleVisionSnapPress === 'function') window.handleVisionSnapPress();
                    else if (typeof window.triggerInstantVisionRead === 'function') window.triggerInstantVisionRead();
                } else if (cmd === 'stop_voice' && typeof window.stopVoice === 'function') window.stopVoice();
                setTimeout(_broadcastLocalUiSnapshot, 280);
            } else if (msg.kind === 'request_snapshot') {
                _broadcastLocalUiSnapshot();
            }
        };
    }

    function _broadcastLocalUiSnapshot() {
        const snap = {
            micOn: !document.getElementById('mic-btn')?.classList.contains('off'),
            ttsOn: !document.getElementById('tts-btn')?.classList.contains('off'),
            pttOn: !document.getElementById('ptt-btn')?.classList.contains('off'),
            visionOn: !document.getElementById('vision-btn')?.classList.contains('off'),
            visionProfile: document.getElementById('vision-profile-label')?.textContent || 'BAL',
            quickState: _qState,
        };
        _emitSync('ui_snapshot', snap);
    }

    window.HecosQuickControls = {
        refreshQuickState,
        setFloating: window.qcSetFloating,
        openPopout: window.qcOpenPopout,
        broadcastSnapshot: _broadcastLocalUiSnapshot,
    };

    document.addEventListener('DOMContentLoaded', () => {
        syncVoiceMuteUI();
        const ttsBtn = document.getElementById('tts-btn');
        if (ttsBtn && typeof MutationObserver !== 'undefined') {
            new MutationObserver(syncVoiceMuteUI).observe(ttsBtn, { attributes: true, attributeFilter: ['class'] });
        }
        refreshQuickState();
        // Restore floating remote if previously detached (desktop only)
        try {
            if (window.innerWidth > 768 && localStorage.getItem(FLOAT_KEY) === '1') {
                window.qcSetFloating(true);
            }
        } catch (_) {}
        setInterval(refreshQuickState, 30000);
    });
})();
