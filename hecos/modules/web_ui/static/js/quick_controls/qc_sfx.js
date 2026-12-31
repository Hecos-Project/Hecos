/* hecos/modules/web_ui/static/js/quick_controls/qc_sfx.js
 * Tactile synthesized Web Audio feedback cues for Quick Controls.
 *  - Zero external audio fetches (instant <2ms Web Audio synthesis)
 *  - Master Mute toggle persisted in localStorage & synced via BroadcastChannel
 *  - Automatically attaches via delegated click listener on Quick Controls buttons
 */
(function () {
    'use strict';

    const STORAGE_KEY = 'hecos_qc_sfx_enabled_v1';
    const CHANNEL_NAME = 'hecos_quick_controls';

    let _ctx = null;
    let _bc = null;
    try {
        if (typeof BroadcastChannel !== 'undefined') _bc = new BroadcastChannel(CHANNEL_NAME);
    } catch (_) {}

    function isEnabled() {
        try {
            const raw = localStorage.getItem(STORAGE_KEY);
            return raw === null ? true : raw === '1';
        } catch (_) {
            return true;
        }
    }

    function setEnabled(next, { broadcast = true, preview = false } = {}) {
        const val = Boolean(next);
        try {
            localStorage.setItem(STORAGE_KEY, val ? '1' : '0');
        } catch (_) {}
        syncMuteButtons(val);
        if (broadcast && _bc) {
            try { _bc.postMessage({ kind: 'qc_sfx_enabled', payload: val, ts: Date.now() }); } catch (_) {}
        }
        if (preview && val) play('on');
    }

    function syncMuteButtons(enabled = isEnabled()) {
        ['qc-sfx-btn', 'qc-sfx-float-btn', 'qc-sfx-popout-btn'].forEach((id) => {
            const btn = document.getElementById(id);
            if (!btn) return;
            const icon = btn.querySelector('i');
            if (icon) icon.className = enabled ? 'fas fa-volume-high' : 'fas fa-volume-xmark';
            btn.style.opacity = enabled ? '1' : '0.45';
            btn.style.color = enabled ? 'var(--accent, #22d3ee)' : '';
            btn.setAttribute('aria-pressed', enabled ? 'true' : 'false');
            btn.title = enabled
                ? 'Quick Controls audio feedback: ON — Click to mute'
                : 'Quick Controls audio feedback: MUTED — Click to enable';
        });
    }

    function _getAudioCtx() {
        const Ctx = window.AudioContext || window.webkitAudioContext;
        if (!Ctx) return null;
        if (!_ctx) _ctx = new Ctx();
        if (_ctx.state === 'suspended') {
            try { _ctx.resume().catch(() => {}); } catch (_) {}
        }
        return _ctx;
    }

    function _tone(ctx, freqStart, freqEnd, startOffset, duration, type = 'triangle', peakGain = 0.08) {
        const t0 = ctx.currentTime + startOffset;
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = type;
        osc.frequency.setValueAtTime(freqStart, t0);
        if (freqEnd !== freqStart) {
            osc.frequency.exponentialRampToValueAtTime(Math.max(40, freqEnd), t0 + duration);
        }
        gain.gain.setValueAtTime(0.0001, t0);
        gain.gain.linearRampToValueAtTime(peakGain, t0 + Math.min(0.012, duration * 0.25));
        gain.gain.exponentialRampToValueAtTime(0.0001, t0 + duration);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(t0);
        osc.stop(t0 + duration + 0.01);
    }

    function play(kind = 'tick') {
        if (!isEnabled()) return;
        const ctx = _getAudioCtx();
        if (!ctx) return;

        try {
            switch (kind) {
                case 'on':
                    // Crisp dual rising confirmation tone
                    _tone(ctx, 880, 1175, 0.0, 0.055, 'triangle', 0.08);
                    _tone(ctx, 1320, 1568, 0.05, 0.075, 'sine', 0.07);
                    break;
                case 'off':
                    // Soft descending console blip
                    _tone(ctx, 740, 440, 0.0, 0.09, 'triangle', 0.065);
                    break;
                case 'snap':
                    // High-tech optical scanner chirp
                    _tone(ctx, 1600, 920, 0.0, 0.045, 'sawtooth', 0.04);
                    _tone(ctx, 1180, 1980, 0.04, 0.065, 'sine', 0.06);
                    break;
                case 'cycle':
                    // Short dashboard selector tick
                    _tone(ctx, 1040, 1310, 0.0, 0.04, 'square', 0.03);
                    break;
                case 'night_on':
                    // Deep warm low chime
                    _tone(ctx, 523, 392, 0.0, 0.14, 'sine', 0.08);
                    _tone(ctx, 261, 220, 0.04, 0.18, 'triangle', 0.05);
                    break;
                case 'night_off':
                    // Clear ascending wake chime
                    _tone(ctx, 392, 587, 0.0, 0.09, 'sine', 0.07);
                    _tone(ctx, 587, 784, 0.07, 0.11, 'triangle', 0.06);
                    break;
                case 'dnd_on':
                    // Soft muted double-pulse
                    _tone(ctx, 494, 392, 0.0, 0.06, 'sine', 0.06);
                    _tone(ctx, 370, 311, 0.08, 0.09, 'sine', 0.05);
                    break;
                case 'dnd_off':
                    // Crisp alert-ready double chime
                    _tone(ctx, 659, 880, 0.0, 0.06, 'triangle', 0.07);
                    _tone(ctx, 988, 1318, 0.065, 0.08, 'sine', 0.06);
                    break;
                case 'panic':
                    // Dramatic downward turbine power-cut sweep
                    _tone(ctx, 980, 180, 0.0, 0.24, 'sawtooth', 0.055);
                    _tone(ctx, 490, 120, 0.02, 0.26, 'triangle', 0.065);
                    break;
                case 'resume':
                    // Ascending power-up chime
                    _tone(ctx, 220, 880, 0.0, 0.16, 'triangle', 0.07);
                    _tone(ctx, 660, 1320, 0.11, 0.11, 'sine', 0.06);
                    break;
                default:
                    _tone(ctx, 980, 1120, 0.0, 0.045, 'triangle', 0.055);
                    break;
            }
        } catch (_) {}
    }

    window.qcToggleSfx = function (ev) {
        if (ev) ev.stopPropagation();
        setEnabled(!isEnabled(), { broadcast: true, preview: true });
    };

    function _inferKind(btn) {
        const id = btn.id || '';
        const isOffNow = btn.classList.contains('off') || (btn.classList.contains('qc-btn') && !btn.classList.contains('is-on'));
        if (id === 'vision-instant-btn' || id === 'r-snap') return 'snap';
        if (id === 'vision-profile-btn' || id === 'r-vprof') return 'cycle';
        if (id === 'qc-night-btn' || id === 'r-night') return (btn.classList.contains('qc-is-night') || btn.classList.contains('is-night')) ? 'night_off' : 'night_on';
        if (id === 'qc-dnd-btn' || id === 'r-dnd') return (btn.classList.contains('qc-is-dnd') || btn.classList.contains('is-warn')) ? 'dnd_off' : 'dnd_on';
        if (id === 'qc-panic-btn' || id === 'r-panic') return btn.classList.contains('is-frozen') ? 'resume' : 'panic';
        if (id === 'sidebar-stop-voice-btn') return 'off';
        if (['mic-btn', 'tts-btn', 'ptt-btn', 'vision-btn', 'qc-ext-btn', 'r-mic', 'r-tts', 'r-ptt', 'r-vision', 'r-ext', 'r-sfx'].includes(id)) {
            return isOffNow ? 'on' : 'off';
        }
        return 'tick';
    }

    // Delegated listener covers docked, floating, and pop-out Quick Controls cleanly
    document.addEventListener('click', (ev) => {
        const btn = ev.target && ev.target.closest
            ? ev.target.closest('#qc-controls-inner button, .qc-grid .qc-btn, #r-panic')
            : null;
        if (!btn) return;
        play(_inferKind(btn));
    }, true);

    if (_bc) {
        _bc.addEventListener('message', (ev) => {
            const msg = ev && ev.data;
            if (msg && msg.kind === 'qc_sfx_enabled') {
                setEnabled(Boolean(msg.payload), { broadcast: false, preview: false });
            }
        });
    }

    window.HecosQcSfx = {
        play,
        isEnabled,
        setEnabled,
        syncMuteButtons,
    };

    document.addEventListener('DOMContentLoaded', () => syncMuteButtons());
})();
