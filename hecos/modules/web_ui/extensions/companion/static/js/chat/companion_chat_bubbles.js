/* hecos/modules/web_ui/extensions/companion/static/js/chat/companion_chat_bubbles.js
 * Chat UI bubble rendering, resolved Persona avatar painting, toast alerts,
 * and restored-history proactive bubble decoration.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionChat = window.HecosCompanionChat || {});
    const CSS_VERSION = '20261229_afk1';

    const EVENT_LABELS = {
        'companion.system.startup': 'Startup Check-in',
        'companion.afk.welcome_back': 'Welcome Back',
        'companion.wellbeing.late_night': 'Late Night',
        'companion.wellbeing.long_session': 'Break Reminder',
        'companion.social.friendly_checkin': 'Friendly Check-in',
        'companion.contacts.birthdays': 'Birthdays',
        'care.senior.morning_briefing': 'Morning Briefing',
        'care.senior.medication_reminder': 'Medication',
        'care.senior.hydration_stretch': 'Hydration',
        'care.senior.useful_numbers': 'Emergency Numbers',
        'care.senior.antiscam_tip': 'Safety Tip',
        'care.senior.positive_news': 'Positive News',
        'care.senior.inactivity_check': 'Inactivity Check',
        'care.senior.evening_calm': 'Evening Check-in',
        'routine.weather.daily_forecast': 'Weather Forecast',
        'routine.system.daily_health': 'System Health',
        'net.connectivity.lost': 'Network Lost',
        'net.connectivity.restored': 'Network Restored',
        'net.ip.changed': 'Public IP Changed',
        'net.vpn_or_proxy.dropped': 'VPN / Proxy Alert',
        'net.lan.unknown_device': 'Untrusted LAN Device',
        'net.lan.known_device_joined': 'Trusted LAN Device',
        'sys.storage.disk_low': 'Low Disk Space',
        'sys.gpu.vram_critical': 'GPU VRAM Alert',
        'sys.power.on_battery': 'Battery Power',
        'sys.usb.volume_mounted': 'USB Connected',
        'sys.thermal.high': 'Thermal Alert',
        'vision.identity.recognized': 'Person Recognized',
        'vision.identity.changed': 'Viewer Changed',
        'vision.identity.unknown_person': 'Unknown Person',
        'vision.presence.left': 'Viewer Left',
        'vision.scene.user_checkin': 'Visual Check-in',
        'vision.live.commentary': 'Live Vision',
        'vision.live.interaction': 'Visual Interaction',
        'vision.live.alert': 'Visual Alert',
        'audio.ambient.reaction': 'Audio Cue',
        'audio.ambient.alert': 'Audio Alert',
        'hpm.updates_available': 'HPM Updates',
    };

    function _formatEventTag(eventType) {
        if (!eventType) return 'Proactive';
        if (EVENT_LABELS[eventType]) return EVENT_LABELS[eventType];
        const parts = String(eventType).split('.').filter(Boolean);
        const tail = parts.length > 1 ? parts.slice(1).join(' ') : parts[0];
        return tail.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
    }

    NS.ensureCssLoaded = function () {
        if (document.getElementById('hecos-companion-css-link')) return;
        const link = document.createElement('link');
        link.id = 'hecos-companion-css-link';
        link.rel = 'stylesheet';
        link.href = `/ext/companion/static/css/companion.css?v=${CSS_VERSION}`;
        document.head.appendChild(link);
    };

    NS.showCompanionToast = function (message, severity) {
        if (!message) return;
        const typeMap = { critical: 'error', important: 'warning', info: 'info' };
        const level = typeMap[severity] || 'info';
        if (typeof window.showToast === 'function') {
            try {
                window.showToast(String(message), 7000, level);
                return;
            } catch (_) {}
        }
        try {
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
    };

    function _decorateProactiveBubble(msgEl, meta, opts) {
        if (!msgEl) return;
        const sev = String((meta && meta.severity) || 'info').toLowerCase();
        const safeSev = (sev === 'critical' || sev === 'important') ? sev : 'info';
        if (!msgEl.classList.contains('cmp-proactive-msg')) {
            msgEl.classList.add('cmp-proactive-msg', `cmp-sev-${safeSev}`);
        }
        if (meta && meta.event_id && !msgEl.dataset.proactiveEventId) {
            msgEl.dataset.proactiveEventId = String(meta.event_id);
        }
        if (meta && meta.event_type && !msgEl.dataset.proactiveEventType) {
            msgEl.dataset.proactiveEventType = String(meta.event_type);
        }

        const header = msgEl.querySelector('.msg-header');
        if (header) {
            const legacyBtn = header.querySelector('.cmp-chat-audio-btn');
            if (legacyBtn) legacyBtn.remove();
            if (!header.querySelector('.cmp-chat-badge')) {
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

            if (!header.querySelector('.hecos-ev-quicklinks') && typeof window.hecosBuildEventQuickLinks === 'function') {
                const ql = window.hecosBuildEventQuickLinks({
                    eventType: (meta && meta.event_type) || '',
                    flowId: (meta && meta.flow_id) || '',
                    source: (meta && meta.source) || '',
                });
                if (ql) {
                    const timeEl = header.querySelector('.msg-time');
                    if (timeEl) header.insertBefore(ql, timeEl);
                    else header.appendChild(ql);
                }
            }

            if (meta && meta.quiet_hours_muted && !header.querySelector('.cmp-quiet-badge')) {
                const qBadge = document.createElement('span');
                qBadge.className = 'cmp-quiet-badge';
                const qWin = meta.quiet_hours_window ? ` (${meta.quiet_hours_window})` : '';
                const tipTxt = `Night Mode / Quiet Hours active${qWin}: voice muted automatically. Click Listen to play audio manually.`;
                qBadge.setAttribute('data-hecos-tip', tipTxt);
                qBadge.setAttribute('data-hecos-tip-title', 'Quiet Hours (Night Mode)');
                qBadge.title = tipTxt;
                qBadge.innerHTML = '<i class="fas fa-moon" aria-hidden="true"></i> <span>Quiet</span>';
                const timeEl = header.querySelector('.msg-time');
                if (timeEl) {
                    header.insertBefore(qBadge, timeEl);
                } else {
                    header.appendChild(qBadge);
                }
            }
        }

        if (meta && meta.audio_url && typeof NS.attachBubbleAudioPlayer === 'function') {
            NS.attachBubbleAudioPlayer(msgEl, meta.audio_url, {
                autoplay: Boolean(opts && opts.autoplayAudio),
                silentOnError: !(opts && opts.isLive),
                sessionId: (opts && opts.sessionId) || (meta && meta.session_id) || '',
                personaName: (opts && opts.personaName) || (meta && meta.persona_name) || '',
            });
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

    NS.renderCompanionChatBubble = function (d, attempt, opts) {
        const retry = Number(attempt || 0);
        const text = (d && d.text) ? String(d.text).trim() : '';
        if (!text) return;

        const eventId = d.event_id ? String(d.event_id) : '';
        if (eventId && _hasBubbleInDomForEvent(eventId)) return;

        const chatArea = document.getElementById('chat-area') || window.chatArea;
        if (!chatArea) {
            if (retry < 15) {
                setTimeout(() => NS.renderCompanionChatBubble(d, retry + 1, opts), 150);
            }
            return;
        }

        NS.ensureCssLoaded();

        if (typeof window.addBubble !== 'function' && retry < 10) {
            setTimeout(() => NS.renderCompanionChatBubble(d, retry + 1, opts), 120);
            return;
        }

        if (typeof window.hideWelcome === 'function') {
            try { window.hideWelcome(); } catch (_) {}
        }

        const personaName = d.persona_name || window.HecosPersonaName || d.preset_name || 'Hecos_System_Soul';
        const cleanSoul = String(personaName).replace(/\.yaml$/i, '');
        const baseModelInfo = (d && d.model_info && typeof d.model_info === 'object') ? { ...d.model_info } : {};
        const modelInfo = {
            ...baseModelInfo,
            proactive: true,
            event_id: eventId,
            event_type: d.event_type || baseModelInfo.event_type || '',
            severity: d.severity || baseModelInfo.severity || 'info',
            source: d.source || baseModelInfo.source || 'HECOS_CORE',
            global_preset: baseModelInfo.global_preset || d.preset_name || d.preset_id || personaName,
            persona: baseModelInfo.persona || cleanSoul,
            persona_name: personaName,
            backend: baseModelInfo.backend || d.backend_used || 'proactive',
            backend_label: baseModelInfo.backend_label || `Proactive Companion (${d.style_used || 'auto'})`,
            model: baseModelInfo.model || d.backend_used || 'companion',
        };
        if (d.audio_url) modelInfo.audio_url = String(d.audio_url);
        if (d.quiet_hours_muted) {
            modelInfo.quiet_hours_muted = true;
            if (d.quiet_hours_window) modelInfo.quiet_hours_window = String(d.quiet_hours_window);
        }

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
            const prevLastAiBubble = window._lastAiBubble;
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
            } finally {
                // Never hijack window._lastAiBubble from an in-flight normal chat reply
                window._lastAiBubble = prevLastAiBubble;
            }
        }

        if (!createdMsg) {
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
            msg.dataset.modelInfo = JSON.stringify(modelInfo);
            chatArea.appendChild(msg);
            if (typeof window.renderModelBadge === 'function') {
                window.renderModelBadge(msg.querySelector('.msg-bubble'), modelInfo);
            }
            createdMsg = msg;
        }

        if (d.avatar_url) {
            _applyResolvedAvatar(createdMsg, d.avatar_url, d.avatar_type);
        }

        _decorateProactiveBubble(createdMsg, {
            event_id: eventId,
            event_type: d.event_type || '',
            source: d.source || modelInfo.source || '',
            flow_id: d.flow_id || modelInfo.flow_id || '',
            severity: d.severity || 'info',
            audio_url: d.audio_url || '',
            quiet_hours_muted: Boolean(d.quiet_hours_muted),
            quiet_hours_window: d.quiet_hours_window || '',
            session_id: d.session_id || '',
            persona_name: personaName,
        }, {
            autoplayAudio: Boolean(opts && opts.autoplayAudio),
            isLive: true,
            sessionId: d.session_id || (window.chatHistoryState && window.chatHistoryState.activeSessionId) || '',
            personaName: personaName,
        });

        try {
            if (typeof window.updateProactiveToolbarBadge === 'function') {
                window.updateProactiveToolbarBadge();
            }
            chatArea.scrollTop = chatArea.scrollHeight;
        } catch (_) {}
    };

    NS.decorateRestoredProactiveBubbles = function () {
        const chatArea = document.getElementById('chat-area');
        if (!chatArea) return;
        const msgs = chatArea.querySelectorAll('.msg.ai[data-model-info]:not(.cmp-proactive-msg):not(.flow-auto-msg)');
        if (!msgs.length) return;
        NS.ensureCssLoaded();
        msgs.forEach((msgEl) => {
            try {
                const mi = JSON.parse(msgEl.dataset.modelInfo || '{}');
                if (mi && mi.proactive && !mi.automation) {
                    msgEl.classList.add('is-proactive');
                    _decorateProactiveBubble(msgEl, mi, { autoplayAudio: false, isLive: false });
                }
            } catch (_) {}
        });
        if (typeof window.updateProactiveToolbarBadge === 'function') {
            window.updateProactiveToolbarBadge();
        }
    };
})();
