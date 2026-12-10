/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_utils.js
 * Shared UI utilities for the Proactive Companion Central Hub panel:
 * HTML escaping, safe toast notifications, status banner, and audio playback.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    let _statusTimer = null;
    let _activeAudio = null;

    NS.escHtml = function (str) {
        return String(str ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    };

    NS.showStatus = function (msg, isError) {
        const el = document.getElementById('cmp-save-status');
        if (!el) return;
        el.textContent = String(msg || '');
        el.style.color = isError ? '#f87171' : 'var(--accent, #00e5ff)';
        el.style.display = 'block';
        clearTimeout(_statusTimer);
        _statusTimer = setTimeout(() => { el.style.display = 'none'; }, 4200);
    };

    NS.showToast = function (msg, isWarn) {
        if (!msg) return;
        const level = isWarn ? 'warning' : 'info';
        if (typeof window.showToast === 'function') {
            try {
                // Hecos unified toast signature: showToast(msg, durationMs, typeOrIcon)
                window.showToast(String(msg), 6500, level);
                return;
            } catch (_) {}
        }
        try {
            const existing = document.getElementById('cmp-hub-floating-toast');
            if (existing) existing.remove();
            const el = document.createElement('div');
            el.id = 'cmp-hub-floating-toast';
            el.style.cssText = [
                'position:fixed', 'right:20px', 'bottom:22px', 'z-index:99999',
                'max-width:420px', 'padding:12px 15px', 'border-radius:12px',
                'background:rgba(15,23,42,0.95)', 'color:#f8fafc', 'font-size:13px',
                'border:1px solid ' + (isWarn ? 'rgba(245,158,11,0.6)' : 'rgba(0,210,190,0.6)'),
                'box-shadow:0 10px 30px rgba(0,0,0,0.45)',
            ].join(';');
            el.textContent = String(msg);
            document.body.appendChild(el);
            setTimeout(() => { try { el.remove(); } catch (_) {} }, 6000);
        } catch (_) {}
    };

    window.companionPlayAudio = function (audioUrl) {
        if (!audioUrl) return;
        try {
            if (_activeAudio) {
                _activeAudio.pause();
                _activeAudio = null;
            }
            const audio = new Audio(audioUrl);
            _activeAudio = audio;
            audio.play().catch((err) => {
                NS.showToast('Audio ready — click Replay if browser blocked autoplay.', true);
                console.debug('[Companion] Audio play notice:', err);
            });
        } catch (_) {}
    };
})();
