/* hecos/modules/web_ui/extensions/companion/static/js/companion_chat_hook.js
 * Self-contained Chat UI integration for Proactive Companion:
 *   1. Injects the display-only status pill into #topbar (no template clutter).
 *   2. Immediately subscribes to window._hecosSSEHandlers['companion_event'] and
 *      ['companion_status_updated'] (avoiding race conditions with chat_events.js).
 *   3. Renders proactive AI bubbles inside #chat-area whenever `webui_chat`
 *      (`show_in_chat`) is enabled, renders unified toast alerts when `webui_toast`
 *      (`show_toast`) is enabled, and plays synthesized TTS audio clips cleanly
 *      with full event-ID deduplication across SSE and startup check-in HTTP.
 */
(function () {
    'use strict';
    if (window._hecosCompanionChatHookLoaded) return;
    window._hecosCompanionChatHookLoaded = true;

    const CSS_VERSION = '20261210_split1';
    const MAX_DEDUP_IDS = 80;

    let _pillState = { enabled: true, session_paused: false, preset_override: null };
    let _activeAudio = null;
    const _seenRenderIds = [];
    const _playedAudioIds = [];

    const EVENT_LABELS = {
        'companion.system.startup': 'Startup Check-in',
        'companion.presence.return_from_afk': 'Welcome Back',
        'companion.wellbeing.late_night': 'Late Night',
        'companion.wellbeing.long_session': 'Break Reminder',
        'companion.contacts.birthdays': 'Birthdays',
        'care.senior.useful_numbers': 'Emergency Numbers',
        'net.connectivity.lost': 'Network Lost',
        'net.connectivity.restored': 'Network Restored',
        'net.ip.changed': 'Public IP Changed',
        'net.vpn_or_proxy.dropped': 'VPN / Proxy Alert',
        'net.lan.unknown_device': 'Unknown LAN Device',
        'sys.storage.disk_low': 'Low Disk Space',
        'sys.thermal.high': 'Thermal Alert',
        'sys.battery.low': 'Low Battery',
        'sys.memory.pressure': 'Memory Pressure',
        'sys.service.down': 'Service Down',
        'sys.service.recovered': 'Service Recovered',
        'app.task.completed': 'Task Completed',
        'app.task.failed': 'Task Failed',
    };

    function _rememberId(arr, key) {
        if (!key) return false;
        if (arr.includes(key)) return true;
        arr.push(key);
        if (arr.length > MAX_DEDUP_IDS) arr.shift();
        return false;
    }

    function _buildEventDedupKey(d) {
        if (d && d.event_id) return String(d.event_id);
        const topic = (d && d.event_type) ? String(d.event_type) : 'companion';
        const ts = (d && d.ts) ? String(d.ts) : '';
        const snip = (d && d.text) ? String(d.text).slice(0, 64) : '';
        return `${topic}|${ts}|${snip}`;
    }

    function _formatEventTag(eventType) {
        if (!eventType) return 'Proactive';
        if (EVENT_LABELS[eventType]) return EVENT_LABELS[eventType];
        const parts = String(eventType).split('.').filter(Boolean);
        const tail = parts.length > 1 ? parts.slice(1).join(' ') : parts[0];
        return tail.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
    }

    function ensureCssLoaded() {
        if (document.getElementById('hecos-companion-css-link')) return;
        const link = document.createElement('link');
        link.id = 'hecos-companion-css-link';
        link.rel = 'stylesheet';
        link.href = `/ext/companion/static/css/companion.css?v=${CSS_VERSION}`;
        document.head.appendChild(link);
    }

    function updatePillUI() {
        const pill = document.getElementById('tb-companion-pill');
        if (!pill) return;
        const lbl = pill.querySelector('.cmp-pill-lbl');
        pill.classList.remove('tool-mode-native', 'tool-mode-direct', 'tool-mode-disabled', 'is-paused', 'is-off');
        if (!_pillState.enabled) {
            // Hidden when disabled from Module Manager -> Core System (Built-in), matching Presenter UX
            pill.style.display = 'none';
            return;
        }
        pill.style.display = 'inline-flex';
        if (_pillState.preset_override === false) {
            pill.classList.add('tool-mode-disabled', 'is-off');
            if (lbl) lbl.textContent = 'Companion: OFF';
            pill.title = 'Proactive Companion muted for this preset/chat — open Preset Manager to configure';
        } else if (_pillState.session_paused) {
            pill.classList.add('tool-mode-direct', 'is-paused');
            if (lbl) lbl.textContent = 'Companion: DND';
            pill.title = 'Proactive Companion paused (DND) — open Preset Manager to configure';
        } else {
            pill.classList.add('tool-mode-native');
            if (lbl) lbl.textContent = 'Companion: ON';
            pill.title = 'Proactive Companion active — open Preset Manager to configure';
        }
    }

    window.companionSyncTopbarPill = function (patch) {
        if (!patch || typeof patch !== 'object') return;
        if (typeof patch.enabled === 'boolean') _pillState.enabled = patch.enabled;
        if (typeof patch.session_paused === 'boolean') _pillState.session_paused = patch.session_paused;
        if ('preset_override' in patch) _pillState.preset_override = patch.preset_override;
        updatePillUI();
    };

    function injectTopbarPill() {
        if (document.getElementById('tb-companion-pill')) return;
        const anchor = document.getElementById('tb-tool-mode-chip') || document.getElementById('model-badge');
        if (!anchor || !anchor.parentNode) return;

        ensureCssLoaded();
        // Display-only status pill matching #tb-tool-mode-chip (non-clickable)
        const pill = document.createElement('div');
        pill.id = 'tb-companion-pill';
        pill.className = 'tool-mode-chip cmp-topbar-pill tool-mode-native';
        pill.setAttribute('role', 'status');
        pill.setAttribute('aria-live', 'polite');
        pill.innerHTML = '<i class="hecos-brand-glyph" aria-hidden="true" style="display:inline-block;width:1.15em;height:1.15em;vertical-align:-0.16em;background-color:currentColor;-webkit-mask:url(\'/assets/Hecos_Logo_SQR_NBG_LogoOnly.png\') center/contain no-repeat;mask:url(\'/assets/Hecos_Logo_SQR_NBG_LogoOnly.png\') center/contain no-repeat;"></i> <span class="cmp-pill-lbl">Companion: ON</span>';

        anchor.parentNode.insertBefore(pill, anchor.nextSibling);
        fetchInitialStatus();
    }

    async function fetchInitialStatus() {
        try {
            const res = await fetch('/api/ext/companion/status');
            const data = await res.json();
            if (res.ok && data.ok && data.status) {
                _pillState.enabled = Boolean(data.status.enabled);
                _pillState.session_paused = Boolean(data.status.session_paused);
                updatePillUI();
            }
        } catch (_) {}
    }

    function showCompanionToast(message, severity) {
        if (!message) return;
        const typeMap = { critical: 'error', important: 'warning', info: 'info' };
        const level = typeMap[severity] || 'info';
        if (typeof window.showToast === 'function') {
            try {
                // Hecos unified toast signature: showToast(msg, durationMs, typeOrIcon)
                window.showToast(String(message), 7000, level);
                return;
            } catch (_) {}
        }
        try {
            // Lightweight self-contained fallback toast
            const el = document.createElement('div');
            el.style.cssText = [
                'position:fixed', 'right:18px', 'bottom:22px', 'z-index:99999',
                'max-width:380px', 'padding:12px 15px', 'border-radius:12px',
                'background:rgba(15,23,42,0.94)', 'color:#f8fafc', 'font-size:13px',
                'border:1px solid rgba(0,210,190,0.55)', 'box-shadow:0 10px 30px rgba(0,0,0,0.45)',
            ].join(';');
            el.textContent = String(message);
            document.body.appendChild(el);
            setTimeout(() => { try { el.remove(); } catch (_) {} }, 6500);
        } catch (_) {}
    }

    function playCompanionAudio(audioUrl) {
        if (!audioUrl) return;
        try {
            if (_activeAudio) {
                _activeAudio.pause();
                _activeAudio = null;
            }
            const audio = new Audio(audioUrl);
            _activeAudio = audio;
            audio.play().catch(() => {
                // Browser autoplay policy blocked audio before first user gesture: replay cleanly on next click
                const unlockOnce = () => {
                    document.removeEventListener('pointerdown', unlockOnce);
                    document.removeEventListener('keydown', unlockOnce);
                    audio.play().catch(() => {});
                };
                document.addEventListener('pointerdown', unlockOnce, { once: true });
                document.addEventListener('keydown', unlockOnce, { once: true });
            });
        } catch (_) {}
    }

    function _decorateProactiveBubble(msgEl, meta) {
        if (!msgEl || msgEl.classList.contains('cmp-proactive-msg')) return;
        const sev = String((meta && meta.severity) || 'info').toLowerCase();
        const safeSev = (sev === 'critical' || sev === 'important') ? sev : 'info';
        msgEl.classList.add('cmp-proactive-msg', `cmp-sev-${safeSev}`);
        if (meta && meta.event_id) {
            msgEl.dataset.proactiveEventId = String(meta.event_id);
        }
        if (meta && meta.event_type) {
            msgEl.dataset.proactiveEventType = String(meta.event_type);
        }

        const header = msgEl.querySelector('.msg-header');
        if (header && !header.querySelector('.cmp-chat-badge')) {
            const badge = document.createElement('span');
            badge.className = `cmp-chat-badge cmp-sev-${safeSev}`;
            badge.title = `Proactive Companion · ${meta && meta.event_type ? meta.event_type : 'alert'}`;

            const glyph = document.createElement('i');
            glyph.className = 'hecos-brand-glyph cmp-chat-badge-glyph';
            glyph.setAttribute('aria-hidden', 'true');

            const lbl = document.createElement('span');
            lbl.textContent = _formatEventTag(meta && meta.event_type);

            badge.appendChild(glyph);
            badge.appendChild(lbl);

            const timeEl = header.querySelector('.msg-time');
            if (timeEl) {
                header.insertBefore(badge, timeEl);
            } else {
                header.appendChild(badge);
            }
        }

        if (meta && meta.audio_url && header && !header.querySelector('.cmp-chat-audio-btn')) {
            const audioBtn = document.createElement('button');
            audioBtn.type = 'button';
            audioBtn.className = 'cmp-chat-audio-btn';
            audioBtn.title = 'Play Companion Voice';
            audioBtn.innerHTML = '<i class="fas fa-volume-up" aria-hidden="true"></i><span>Voice</span>';
            audioBtn.addEventListener('click', (e) => {
                e.stopPropagation();
                playCompanionAudio(meta.audio_url);
            });
            header.appendChild(audioBtn);
        }
    }

    function _hasBubbleInDomForEvent(eventId) {
        if (!eventId) return false;
        const chatArea = document.getElementById('chat-area');
        if (!chatArea) return false;
        const esc = (typeof CSS !== 'undefined' && typeof CSS.escape === 'function')
            ? CSS.escape(eventId)
            : String(eventId).replace(/["\\]/g, '\\$&');
        if (chatArea.querySelector(`.msg[data-proactive-event-id="${esc}"]`)) {
            return true;
        }
        // Also check historical bubbles restored from DB via dataset.modelInfo
        const msgs = chatArea.querySelectorAll('.msg.ai[data-model-info]');
        for (let i = msgs.length - 1; i >= Math.max(0, msgs.length - 12); i--) {
            try {
                const mi = JSON.parse(msgs[i].dataset.modelInfo || '{}');
                if (mi && mi.proactive && mi.event_id === eventId) return true;
            } catch (_) {}
        }
        return false;
    }

    function _applyResolvedAvatar(msgEl, avatarUrl, avatarType) {
        if (!msgEl || !avatarUrl) return;
        const avatarEl = msgEl.querySelector('.msg-avatar');
        if (!avatarEl) return;
        const safeUrl = String(avatarUrl).replace(/'/g, "\\'");
        const type = String(avatarType || 'image').toLowerCase();
        if (type === 'video') {
            const autoPlayAttr = (window.HecosAvatarAnimate !== false) ? 'autoplay loop' : '';
            avatarEl.innerHTML =
                `<div class="avatar-zoom-wrapper" style="width:100%; height:100%; display:flex; align-items:center; justify-content:center;" onclick="if(window.openSoulGallery) window.openSoulGallery('${safeUrl}'); else if(window.openAvatarFull) window.openAvatarFull('${safeUrl}', 'video')">` +
                `<video src="${avatarUrl}" ${autoPlayAttr} muted playsinline style="width:100%; height:100%; object-fit:cover; border-radius:50%;"></video>` +
                `<div class="avatar-zoom-icon"><i class="fas fa-search-plus"></i></div></div>`;
        } else {
            const isLogo = avatarUrl.includes('Hecos_Logo');
            const imgStyle = isLogo
                ? 'filter:drop-shadow(0 0 5px rgba(108,140,255,0.4));'
                : 'object-fit:cover; border-radius:50%;';
            avatarEl.innerHTML =
                `<div class="avatar-zoom-wrapper" style="width:100%; height:100%; display:flex; align-items:center; justify-content:center;" onclick="if(window.openSoulGallery) window.openSoulGallery('${safeUrl}'); else if(window.openAvatarFull) window.openAvatarFull('${safeUrl}', 'image')">` +
                `<img src="${avatarUrl}" onerror="this.src='/assets/Hecos_Logo_SQR_NBG_LogoOnly.png';" style="${imgStyle}">` +
                `<div class="avatar-zoom-icon"><i class="fas fa-search-plus"></i></div></div>`;
        }
    }

    function renderCompanionChatBubble(d, attempt) {
        const retry = Number(attempt || 0);
        const text = (d && d.text) ? String(d.text).trim() : '';
        if (!text) return;

        const eventId = d.event_id ? String(d.event_id) : '';
        if (eventId && _hasBubbleInDomForEvent(eventId)) return;

        const chatArea = document.getElementById('chat-area') || window.chatArea;
        if (!chatArea) {
            if (retry < 15) {
                setTimeout(() => renderCompanionChatBubble(d, retry + 1), 150);
            }
            return;
        }

        ensureCssLoaded();

        // Wait briefly for chat_renderer.js (window.addBubble) if still initializing
        if (typeof window.addBubble !== 'function' && retry < 10) {
            setTimeout(() => renderCompanionChatBubble(d, retry + 1), 120);
            return;
        }

        if (typeof window.hideWelcome === 'function') {
            try { window.hideWelcome(); } catch (_) {}
        }

        // Use the real Soul/Persona identifier resolved from Dedicated/Active Global Preset
        const personaName = d.persona_name || window.HecosPersonaName || d.preset_name || 'Hecos_System_Soul';
        const modelInfo = {
            proactive: true,
            event_id: eventId,
            event_type: d.event_type || '',
            severity: d.severity || 'info',
            source: d.source || 'HECOS_CORE',
            global_preset: d.preset_name || d.preset_id || personaName,
            persona_name: personaName,
            backend: d.backend_used || 'proactive',
            backend_label: `Proactive Companion (${d.style_used || 'auto'})`,
            model: d.backend_used || 'companion',
        };

        let historyIdx = -1;
        if (Array.isArray(window.chatHistory)) {
            window.chatHistory.push({ role: 'assistant', content: text });
            historyIdx = window.chatHistory.length - 1;
        }
        if (window.chatHistoryState) {
            window.chatHistoryState.chatModeHasMessages = true;
        }

        let createdMsg = null;
        const domId = eventId ? `cmp-msg-${eventId.replace(/[^a-zA-Z0-9_-]/g, '')}` : `cmp-msg-${Date.now()}`;

        if (typeof window.addBubble === 'function') {
            try {
                const res = window.addBubble('ai', text, domId, {
                    persona_name: personaName,
                    timestamp: d.ts || new Date().toISOString(),
                    model_info: modelInfo,
                    historyIndex: historyIdx,
                });
                createdMsg = res && res.msg ? res.msg : document.getElementById(domId);
            } catch (err) {
                console.warn('[Companion] addBubble failed, using fallback bubble:', err);
            }
        }

        if (!createdMsg) {
            // Minimal safe fallback if addBubble is unavailable
            const msg = document.createElement('div');
            msg.className = 'msg ai';
            msg.id = domId;
            msg.innerHTML =
                '<div class="msg-avatar"><img src="/assets/Hecos_Logo_SQR_NBG_LogoOnly.png" alt="Hecos"></div>' +
                '<div class="msg-content-wrapper">' +
                '<div class="msg-header"><span class="msg-name"></span><span class="msg-time"></span></div>' +
                '<div class="msg-bubble"></div></div>';
            msg.querySelector('.msg-name').textContent = personaName.replace(/_/g, ' ');
            msg.querySelector('.msg-time').textContent = window.HecosDateTime
                ? window.HecosDateTime.formatTime(d.ts || new Date())
                : new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
            msg.querySelector('.msg-bubble').textContent = text;
            chatArea.appendChild(msg);
            createdMsg = msg;
        }

        // Immediately paint the Dedicated/Active Global Preset's resolved avatar (no fallback flash)
        if (d.avatar_url) {
            _applyResolvedAvatar(createdMsg, d.avatar_url, d.avatar_type);
        }

        _decorateProactiveBubble(createdMsg, {
            event_id: eventId,
            event_type: d.event_type || '',
            severity: d.severity || 'info',
            audio_url: d.audio_url || '',
        });

        try {
            chatArea.scrollTop = chatArea.scrollHeight;
        } catch (_) {}
    }

    function decorateRestoredProactiveBubbles() {
        const chatArea = document.getElementById('chat-area');
        if (!chatArea) return;
        const msgs = chatArea.querySelectorAll('.msg.ai[data-model-info]:not(.cmp-proactive-msg)');
        if (!msgs.length) return;
        ensureCssLoaded();
        msgs.forEach((msgEl) => {
            try {
                const mi = JSON.parse(msgEl.dataset.modelInfo || '{}');
                if (mi && mi.proactive) {
                    _decorateProactiveBubble(msgEl, mi);
                }
            } catch (_) {}
        });
    }

    function handleCompanionEvent(d, opts) {
        if (!d || typeof d !== 'object') return;
        const fromStartupHttp = Boolean(opts && opts.fromStartupHttp);
        const dedupKey = _buildEventDedupKey(d);
        const alreadyRendered = _rememberId(_seenRenderIds, dedupKey);

        const channels = Array.isArray(d.channels) ? d.channels : [];
        const wantsChat = d.show_in_chat === true || channels.includes('webui_chat');
        const wantsToast = d.show_toast === true || channels.includes('webui_toast');

        if (!alreadyRendered && d.text) {
            if (wantsChat) {
                renderCompanionChatBubble(d, 0);
            }
            if (wantsToast) {
                const prefix = d.preset_name ? `[${d.preset_name}] ` : '[Companion] ';
                showCompanionToast(prefix + d.text, d.severity || 'info');
            }
        }

        // Audio playback:
        // - Skip browser autoplay on Central Hub interactive tests (Hub tab already plays it -> zero echo).
        // - Allow startup check-in and all live background proactive events, deduplicated by event key.
        const isStartup = d.event_type === 'companion.system.startup';
        const allowAudioHere = fromStartupHttp || isStartup || !d.is_interactive_test;
        if (d.audio_url && d.auto_play_browser !== false && allowAudioHere) {
            if (!_rememberId(_playedAudioIds, dedupKey)) {
                playCompanionAudio(d.audio_url);
            }
        }
    }

    function bindSSEHandlers() {
        window._hecosSSEHandlers = window._hecosSSEHandlers || {};

        window._hecosSSEHandlers['companion_status_updated'] = function (ev) {
            const d = (ev && ev.data) || ev || {};
            if (typeof d.enabled === 'boolean') _pillState.enabled = d.enabled;
            if (typeof d.session_paused === 'boolean') _pillState.session_paused = d.session_paused;
            updatePillUI();
        };

        window._hecosSSEHandlers['companion_event'] = function (ev) {
            const d = (ev && ev.data) || ev || {};
            handleCompanionEvent(d, { fromStartupHttp: false });
        };
    }

    async function requestStartupCheckinOnce() {
        try {
            const res = await fetch('/api/ext/companion/startup-checkin', { method: 'POST' });
            const data = await res.json();
            if (res.ok && data.ok && data.delivered && data.event) {
                handleCompanionEvent(data.event, { fromStartupHttp: true });
            }
        } catch (_) {}
    }

    function bindModuleManagerSync() {
        try {
            if (typeof BroadcastChannel !== 'undefined') {
                const ch = new BroadcastChannel('hecos_companion_sync');
                ch.onmessage = (ev) => {
                    if (ev && ev.data && ev.data.type === 'module_enabled_changed') {
                        _pillState.enabled = Boolean(ev.data.enabled);
                        updatePillUI();
                    }
                };
            }
        } catch (_) {}
        window.addEventListener('storage', (ev) => {
            if (ev.key === 'hecos_companion_module_enabled_event' && ev.newValue) {
                try {
                    const parsed = JSON.parse(ev.newValue);
                    _pillState.enabled = Boolean(parsed.enabled);
                    updatePillUI();
                } catch (_) {}
            }
        });
    }

    // Bind SSE handlers immediately (before chat_events.js opens /api/events on DOMContentLoaded)
    bindSSEHandlers();

    function boot() {
        bindModuleManagerSync();
        injectTopbarPill();
        if (typeof window.renderHistoryMessages === 'function' && !window._cmpWrappedRenderHistory) {
            window._cmpWrappedRenderHistory = true;
            const _origRenderHistory = window.renderHistoryMessages;
            window.renderHistoryMessages = function () {
                const res = _origRenderHistory.apply(this, arguments);
                try { decorateRestoredProactiveBubbles(); } catch (_) {}
                return res;
            };
        }
        decorateRestoredProactiveBubbles();
        setTimeout(decorateRestoredProactiveBubbles, 900);
        setTimeout(requestStartupCheckinOnce, 1400);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => setTimeout(boot, 80));
    } else {
        setTimeout(boot, 80);
    }
})();
