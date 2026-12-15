/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_utils.js
 * Shared UI utilities for the Proactive Companion Central Hub panel:
 * HTML escaping, safe toast notifications, status banner, and audio playback.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    let _statusTimer = null;
    let _activeAudio = null;
    let _hubBusBound = false;

    window.companionIsAudioPlaying = function () {
        return Boolean(_activeAudio && !_activeAudio.paused && !_activeAudio.ended);
    };

    window.companionStopAudio = function (opts) {
        const had = window.companionIsAudioPlaying();
        if (_activeAudio) {
            const ref = _activeAudio;
            _activeAudio = null;
            try { ref.pause(); } catch (_) {}
            try { ref.currentTime = 0; } catch (_) {}
            try { ref.removeAttribute('src'); } catch (_) {}
        }
        if (!(opts && (opts.fromBus || opts.fromStopAll))) {
            try { window.HecosAudioBus?.stopAll?.('companion_hub'); } catch (_) {}
            try { fetch('/api/audio/stop', { method: 'POST' }).catch(() => {}); } catch (_) {}
        }
        return had;
    };

    function _bindHubStopHooks() {
        if (_hubBusBound) return;
        _hubBusBound = true;
        try {
            window.HecosAudioBus?.onStopAll?.(() => window.companionStopAudio({ fromBus: true }));
            window.HecosAudioBus?.onClaim?.((msg) => {
                if (!msg || msg.owner !== 'companion_hub') {
                    window.companionStopAudio({ fromBus: true });
                }
            });
        } catch (_) {}
        // Hook HKS ESC Priority 10 when running in Central Hub (where chat_ui.js is absent)
        if (typeof window.stopTTS !== 'function') {
            window.stopTTS = function () {
                return window.companionStopAudio();
            };
        }
    }

    NS.escHtml = function (str) {
        return String(str ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    };

    NS.getUiLang = function () {
        const raw = (window.currentLang || (document.documentElement && document.documentElement.lang) || 'en');
        return String(raw).trim().toLowerCase().slice(0, 2) || 'en';
    };

    NS.pickLocalizedLabel = function (meta, fallback) {
        if (!meta || typeof meta !== 'object') return String(fallback || '');
        const lang = NS.getUiLang();
        if (lang === 'it' && meta.label_it) return String(meta.label_it);
        if (lang === 'es' && meta.label_es) return String(meta.label_es);
        return String(meta.label_en || meta.label_it || meta.label_es || fallback || '');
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
            _bindHubStopHooks();
            window.companionStopAudio({ fromStopAll: true });
            try { window.HecosAudioBus?.claim?.('companion_hub'); } catch (_) {}
            const audio = new Audio(audioUrl);
            _activeAudio = audio;
            const clearRef = () => {
                if (_activeAudio === audio) _activeAudio = null;
            };
            audio.addEventListener('ended', clearRef);
            audio.addEventListener('error', clearRef);
            audio.play().catch((err) => {
                clearRef();
                NS.showToast('Audio ready — click Replay if browser blocked autoplay.', true);
                console.debug('[Companion] Audio play notice:', err);
            });
        } catch (_) {}
    };

    /**
     * Native Hecos Confirm Dialog (matches Module Manager #hpm-confirm-modal aesthetic).
     * Resolves Promise<boolean> cleanly without blocking browser popups.
     */
    NS.confirmModal = function (opts) {
        const cfg = opts && typeof opts === 'object' ? opts : { message: String(opts || '') };
        const title = cfg.title || 'Confirm Action';
        const message = cfg.message || 'Are you sure?';
        const confirmLabel = cfg.confirmLabel || 'Confirm';
        const cancelLabel = cfg.cancelLabel || 'Cancel';
        const isDanger = Boolean(cfg.danger);
        const iconClass = cfg.iconClass || (isDanger ? 'fas fa-exclamation-triangle' : 'fas fa-question-circle');
        const iconColor = isDanger ? '#ef4444' : '#f59e0b';

        return new Promise((resolve) => {
            const modalId = 'cmp-native-confirm-modal';
            let overlay = document.getElementById(modalId);
            if (!overlay) {
                overlay = document.createElement('div');
                overlay.id = modalId;
                overlay.className = 'cmp-dialog-overlay';
                overlay.innerHTML = `
                    <div class="cmp-dialog-card cmp-dialog-confirm" role="dialog" aria-modal="true">
                        <div class="cmp-dialog-hero-icon" id="${modalId}-icon-wrap"></div>
                        <h3 class="cmp-dialog-title is-center" id="${modalId}-title"></h3>
                        <div class="cmp-dialog-message is-center" id="${modalId}-msg"></div>
                        <div class="cmp-dialog-actions">
                            <button type="button" class="btn btn-secondary" id="${modalId}-cancel" style="flex:1;"></button>
                            <button type="button" class="btn" id="${modalId}-ok" style="flex:1;"></button>
                        </div>
                    </div>
                `;
                document.body.appendChild(overlay);
            }

            const iconWrap = document.getElementById(`${modalId}-icon-wrap`);
            const titleEl = document.getElementById(`${modalId}-title`);
            const msgEl = document.getElementById(`${modalId}-msg`);
            const cancelBtn = document.getElementById(`${modalId}-cancel`);
            const okBtn = document.getElementById(`${modalId}-ok`);

            iconWrap.innerHTML = `<i class="${NS.escHtml(iconClass)}" style="color:${iconColor};"></i>`;
            titleEl.textContent = title;
            msgEl.textContent = message;
            cancelBtn.textContent = cancelLabel;
            okBtn.textContent = confirmLabel;
            okBtn.className = isDanger ? 'btn btn-danger' : 'btn btn-primary';

            let settled = false;
            const close = (result) => {
                if (settled) return;
                settled = true;
                overlay.style.display = 'none';
                document.removeEventListener('keydown', onKey);
                resolve(Boolean(result));
            };
            const onKey = (e) => {
                if (e.key === 'Escape') {
                    e.preventDefault();
                    close(false);
                } else if (e.key === 'Enter') {
                    e.preventDefault();
                    close(true);
                }
            };

            cancelBtn.onclick = () => close(false);
            okBtn.onclick = () => close(true);
            overlay.onclick = (e) => { if (e.target === overlay) close(false); };
            document.addEventListener('keydown', onKey);

            overlay.style.display = 'flex';
            setTimeout(() => okBtn.focus(), 40);
        });
    };

    /**
     * Native Hecos Prompt Dialog (matches Module Manager / Preset Manager dark modal aesthetic).
     * Resolves Promise<{ value: string, description: string } | null>.
     */
    NS.promptModal = function (opts) {
        const cfg = opts && typeof opts === 'object' ? opts : { message: String(opts || '') };
        const title = cfg.title || 'Preset Name';
        const message = cfg.message || '';
        const defaultVal = cfg.value != null ? String(cfg.value) : '';
        const placeholder = cfg.placeholder || 'Enter name...';
        const showDescription = Boolean(cfg.showDescription);
        const defaultDesc = cfg.descriptionValue != null ? String(cfg.descriptionValue) : '';
        const confirmLabel = cfg.confirmLabel || 'Save';
        const cancelLabel = cfg.cancelLabel || 'Cancel';
        const iconClass = cfg.iconClass || 'fas fa-keyboard';

        return new Promise((resolve) => {
            const modalId = 'cmp-native-prompt-modal';
            let overlay = document.getElementById(modalId);
            if (!overlay) {
                overlay = document.createElement('div');
                overlay.id = modalId;
                overlay.className = 'cmp-dialog-overlay';
                overlay.innerHTML = `
                    <div class="cmp-dialog-card cmp-dialog-prompt" role="dialog" aria-modal="true">
                        <div class="cmp-dialog-head">
                            <span class="cmp-dialog-title"><i id="${modalId}-icon" class="fas fa-keyboard" style="color:var(--accent);"></i> <span id="${modalId}-title"></span></span>
                            <button type="button" class="btn btn-sm btn-secondary" id="${modalId}-close-x" aria-label="Close"><i class="fas fa-times"></i></button>
                        </div>
                        <p class="cmp-dialog-message" id="${modalId}-msg"></p>
                        <div class="cmp-dialog-field">
                            <label for="${modalId}-input" id="${modalId}-input-lbl">Name</label>
                            <input type="text" id="${modalId}-input" class="config-input" autocomplete="off">
                        </div>
                        <div class="cmp-dialog-field" id="${modalId}-desc-wrap" style="display:none;">
                            <label for="${modalId}-desc">Description (optional)</label>
                            <input type="text" id="${modalId}-desc" class="config-input" placeholder="Short description for this preset..." autocomplete="off">
                        </div>
                        <div class="cmp-dialog-error" id="${modalId}-err" style="display:none;"></div>
                        <div class="cmp-dialog-actions" style="justify-content:flex-end;">
                            <button type="button" class="btn btn-secondary btn-sm" id="${modalId}-cancel"></button>
                            <button type="button" class="btn btn-primary btn-sm" id="${modalId}-ok"></button>
                        </div>
                    </div>
                `;
                document.body.appendChild(overlay);
            }

            const iconEl = document.getElementById(`${modalId}-icon`);
            const titleEl = document.getElementById(`${modalId}-title`);
            const msgEl = document.getElementById(`${modalId}-msg`);
            const inputEl = document.getElementById(`${modalId}-input`);
            const descWrap = document.getElementById(`${modalId}-desc-wrap`);
            const descEl = document.getElementById(`${modalId}-desc`);
            const errEl = document.getElementById(`${modalId}-err`);
            const cancelBtn = document.getElementById(`${modalId}-cancel`);
            const closeXBtn = document.getElementById(`${modalId}-close-x`);
            const okBtn = document.getElementById(`${modalId}-ok`);

            iconEl.className = iconClass;
            titleEl.textContent = title;
            msgEl.textContent = message;
            msgEl.style.display = message ? 'block' : 'none';
            inputEl.value = defaultVal;
            inputEl.placeholder = placeholder;
            descWrap.style.display = showDescription ? 'flex' : 'none';
            descEl.value = defaultDesc;
            errEl.style.display = 'none';
            errEl.textContent = '';
            cancelBtn.textContent = cancelLabel;
            okBtn.textContent = confirmLabel;

            let settled = false;
            const close = (result) => {
                if (settled) return;
                settled = true;
                overlay.style.display = 'none';
                document.removeEventListener('keydown', onKey);
                resolve(result);
            };
            const submit = () => {
                const val = inputEl.value.trim();
                if (!val) {
                    errEl.textContent = 'Please enter a valid name.';
                    errEl.style.display = 'block';
                    inputEl.focus();
                    return;
                }
                close({
                    value: val,
                    description: showDescription ? descEl.value.trim() : '',
                });
            };
            const onKey = (e) => {
                if (e.key === 'Escape') {
                    e.preventDefault();
                    close(null);
                } else if (e.key === 'Enter') {
                    e.preventDefault();
                    submit();
                }
            };

            cancelBtn.onclick = () => close(null);
            closeXBtn.onclick = () => close(null);
            okBtn.onclick = submit;
            overlay.onclick = (e) => { if (e.target === overlay) close(null); };
            inputEl.oninput = () => { if (errEl.style.display !== 'none') errEl.style.display = 'none'; };
            document.addEventListener('keydown', onKey);

            overlay.style.display = 'flex';
            setTimeout(() => {
                inputEl.focus();
                if (inputEl.value && inputEl.select) inputEl.select();
            }, 50);
        });
    };
})();
