/* hecos/modules/web_ui/static/js/vision_instant_read/vir_controller.js
 * Preemptive Instant Optical Read trigger:
 *  - Halts active TTS / Companion voice / LLM generation immediately
 *  - Grabs 1 sharp RAM-only frame (browser live feed or backend FrameBroker)
 *  - Calls /api/ext/vision_core/instant-read and displays feedback + non-chat playback
 */
(function (global) {
    'use strict';
    const NS = (global.HecosInstantRead = global.HecosInstantRead || {});

    let _inFlight = false;
    let _standaloneAudio = null;

    function _stopAllLocalAudioAndGeneration() {
        try {
            if (typeof global.companionStopAudio === 'function') {
                global.companionStopAudio({ fromStopAll: false });
            }
        } catch (_) {}
        try {
            if (typeof global.stopAudioPlayback === 'function') global.stopAudioPlayback();
            if (global.HecosAudioBus && typeof global.HecosAudioBus.stopAll === 'function') {
                global.HecosAudioBus.stopAll('instant_vision_read');
            }
            if (global.isStreaming) {
                global.isStreaming = false;
                if (typeof global.updateStopAllBtn === 'function') global.updateStopAllBtn();
            }
        } catch (_) {}
        if (_standaloneAudio) {
            try { _standaloneAudio.pause(); } catch (_) {}
            try { _standaloneAudio.removeAttribute('src'); } catch (_) {}
            _standaloneAudio = null;
        }
    }

    function _setBusyUI(busy) {
        const btn = document.getElementById('vision-instant-btn');
        if (!btn) return;
        btn.className = 'audio-toggle-btn ' + (busy ? 'on' : 'off');
        btn.disabled = Boolean(busy);
        const icon = document.getElementById('vision-instant-icon');
        if (icon) {
            icon.className = busy ? 'fas fa-spinner fa-spin' : 'fas fa-crosshairs';
        }
    }

    function _playStandaloneAudioIfNeeded(data) {
        if (global._hecosCompanionChatHookLoaded) return;
        const ev = data && data.event;
        if (!ev || !ev.audio_url || ev.auto_play_browser === false) return;
        if (global.currentTTSOn === false) return;
        try {
            const audio = new Audio(ev.audio_url);
            if (typeof global.globalTTSVolume === 'number' && !Number.isNaN(global.globalTTSVolume)) {
                audio.volume = Math.max(0, Math.min(1, global.globalTTSVolume));
            }
            _standaloneAudio = audio;
            audio.addEventListener('ended', () => {
                if (_standaloneAudio === audio) _standaloneAudio = null;
            });
            audio.play().catch(() => {});
        } catch (_) {}
    }

    function _resolveActiveSessionId() {
        if (global.chatHistoryState && global.chatHistoryState.activeSessionId) {
            return String(global.chatHistoryState.activeSessionId);
        }
        try {
            return String(localStorage.getItem('hecos_active_session_id') || '');
        } catch (_) {
            return '';
        }
    }

    NS.trigger = async function (opts) {
        if (_inFlight) {
            if (typeof global.showToast === 'function') {
                global.showToast('👁️ Instant Optical Read already running…', 2000, 'info');
            }
            return null;
        }

        _inFlight = true;
        _setBusyUI(true);
        _stopAllLocalAudioAndGeneration();

        if (typeof global.showToast === 'function') {
            global.showToast('👁️ Capturing frame…', 2000, 'info');
        }

        try {
            let imageB64 = null;
            if (opts && opts.image_b64) {
                imageB64 = opts.image_b64;
            } else if (typeof NS.captureQuickFrame === 'function') {
                imageB64 = await NS.captureQuickFrame({ maxPx: 1280 });
            }

            const hasChatFrontend = typeof global.sendInternalMessage === 'function'
                && Boolean(document.getElementById('chat-area'));
            const payload = {
                image_b64: imageB64 || undefined,
                focus_mode: (opts && opts.focus_mode) || undefined,
                delivery_mode: (opts && opts.delivery_mode) || undefined,
                session_id: _resolveActiveSessionId() || undefined,
                has_chat_frontend: hasChatFrontend,
            };

            const res = await fetch('/api/ext/vision_core/instant-read', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            });
            const data = await res.json().catch(() => ({ ok: false, error: 'Invalid response' }));

            if (!res.ok || !data.ok) {
                const err = data.error || 'Instant Optical Read failed';
                if (typeof global.showToast === 'function') {
                    global.showToast('⚠️ ' + err, 4500, 'warning');
                }
                return data;
            }

            // Mode A: Full real Chat Turn (Global Preset, Memory, Viewer Identity, Payload, Tools & Streaming)
            if (data.delivery_mode === 'chat_message' && hasChatFrontend && data.image_dict && data.chat_prompt) {
                const modeLabel = data.focus_mode === 'ocr_text'
                    ? 'OCR'
                    : (data.focus_mode === 'object_detail' ? 'Object' : 'Auto');
                await global.sendInternalMessage(data.chat_prompt, {
                    images: [data.image_dict],
                    visibleUserBubble: `📸 **[SNAP · ${modeLabel}]**`,
                    force: true,
                });
                return data;
            }

            // Mode B: Proactive Companion Bubble (guarantee DOM render even if SSE lags/disconnects)
            if (data.event && global.HecosCompanionChat && typeof global.HecosCompanionChat.renderCompanionChatBubble === 'function') {
                setTimeout(() => {
                    try {
                        global.HecosCompanionChat.renderCompanionChatBubble(data.event, 0, { autoplayAudio: false });
                    } catch (_) {}
                }, 140);
            }

            _playStandaloneAudioIfNeeded(data);

            if (!global._hecosCompanionChatHookLoaded && typeof global.showToast === 'function' && data.text) {
                global.showToast('👁️ ' + data.text, 6500, 'success');
            }
            return data;
        } catch (err) {
            if (typeof global.showToast === 'function') {
                global.showToast('⚠️ Instant Optical Read error: ' + err, 4500, 'error');
            }
            return { ok: false, error: String(err) };
        } finally {
            _inFlight = false;
            _setBusyUI(false);
        }
    };

    global.triggerInstantVisionRead = NS.trigger;

    // Allow Control Room widget iframes (e.g. expanded Webcam Feed) to trigger HKS shortcuts directly
    if (!global._hecosWidgetShortcutBridgeBound) {
        global._hecosWidgetShortcutBridgeBound = true;
        global.addEventListener('message', (ev) => {
            const d = ev && ev.data;
            if (!d || d.type !== 'hecos_widget_shortcut' || !d.combo) return;
            const combo = String(d.combo).toLowerCase();
            if (global.HKS_BINDINGS && global.HKS && typeof global.HKS.trigger === 'function') {
                const bindings = global.HKS_BINDINGS.getAll() || {};
                for (const [actionId, bound] of Object.entries(bindings)) {
                    if (bound && String(bound).toLowerCase() === combo) {
                        global.HKS.trigger(actionId);
                        return;
                    }
                }
            }
            if (combo === 'f2') {
                if (typeof NS.handleSnapPress === 'function') NS.handleSnapPress();
                else NS.trigger();
            }
        });
    }
})(window);
