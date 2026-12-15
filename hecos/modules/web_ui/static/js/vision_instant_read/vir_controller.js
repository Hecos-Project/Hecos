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
            if (typeof global.stopAll === 'function') {
                // Silence local player + active LLM without showing redundant toast
                if (typeof global.stopAudioPlayback === 'function') global.stopAudioPlayback();
                if (global.HecosAudioBus && typeof global.HecosAudioBus.stopAll === 'function') {
                    global.HecosAudioBus.stopAll('instant_vision_read');
                }
            } else if (typeof global.stopAudioPlayback === 'function') {
                global.stopAudioPlayback();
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
        // In Chat view, companion_chat_hook.js handles SSE companion_event bubble + autoplay.
        // On /home (Control Room) or Central Hub, play the returned audio directly here.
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
            global.showToast('👁️ Capturing & reading frame…', 2200, 'info');
        }

        try {
            let imageB64 = null;
            if (opts && opts.image_b64) {
                imageB64 = opts.image_b64;
            } else if (typeof NS.captureQuickFrame === 'function') {
                imageB64 = await NS.captureQuickFrame({ maxPx: 1280 });
            }

            const payload = {
                image_b64: imageB64 || undefined,
                focus_mode: (opts && opts.focus_mode) || undefined,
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
                NS.trigger();
            }
        });
    }
})(window);
