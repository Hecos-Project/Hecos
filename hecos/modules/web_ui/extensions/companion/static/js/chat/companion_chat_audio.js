/* hecos/modules/web_ui/extensions/companion/static/js/chat/companion_chat_audio.js
 * Proactive Companion audio playback coordinator in Chat UI:
 * - Sequential FIFO queue so Proactive messages NEVER cut off ongoing chat TTS
 *   or earlier Proactive messages (each finishes cleanly before the next starts).
 * - Full HecosAudioBus integration, autoplay-unlock fallback, and instant Stop/ESC
 *   cancellation (stops active playback AND clears all queued items).
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionChat = window.HecosCompanionChat || {});

    const MAX_QUEUE_LEN = 6;
    const QUEUE_GAP_MS  = 260;

    let _activeAudio = null;
    let _pendingUnlockCleanup = null;
    let _busSubscribed = false;
    let _proactiveQueue = [];
    let _queueTimer = null;
    let _queueEpoch = 0;
    let _draining = false;
    let _pendingAutoplayUntil = 0; // Guards the async fetch/decode window before audioEl.onplay fires

    function _clearUnlockListeners() {
        if (typeof _pendingUnlockCleanup === 'function') {
            try { _pendingUnlockCleanup(); } catch (_) {}
            _pendingUnlockCleanup = null;
        }
    }

    function _clearQueueTimer() {
        if (_queueTimer !== null) {
            clearTimeout(_queueTimer);
            _queueTimer = null;
        }
    }

    function _isAudioElPlaying(el) {
        if (!el) return false;
        const src = String(el.currentSrc || el.src || '');
        if (!src || src.startsWith('data:')) return false;
        return !el.paused && !el.ended;
    }

    function _isMainAudioPlaying() {
        return Boolean(
            _isAudioElPlaying(window.currentAudio)
            || _isAudioElPlaying(window.HecosTTSPlayer)
            || _isAudioElPlaying(window._hecosAckAudio)
            || (window._lastAiBubble && window._lastAiBubble._isCurrentlyPlaying)
        );
    }

    function _isChatBusyOrStreaming() {
        return Boolean(
            _isMainAudioPlaying()
            || window.isStreaming
            || Date.now() < _pendingAutoplayUntil
        );
    }

    function _isUserUsingMic() {
        return Boolean(
            window.isWebAudioRecording
            || window.isBackendPTTActive
            || window.isTouchHold
            || window._webptt_transcribeAbortController
        );
    }

    function _isAnyTtsBusy() {
        return Boolean(
            _isChatBusyOrStreaming()
            || _isAudioElPlaying(_activeAudio)
            || _isUserUsingMic()
            || _pendingUnlockCleanup
            || _draining
            || _queueTimer !== null
        );
    }

    NS.markChatAudioStarting = function (active) {
        if (active) {
            _pendingAutoplayUntil = Date.now() + 4500;
        } else {
            _pendingAutoplayUntil = 0;
        }
    };

    function _syncStopButtons() {
        const active = _isMainAudioPlaying() || window.companionIsAudioPlaying();
        try {
            if (typeof window.showStopVoiceBtn === 'function') {
                window.showStopVoiceBtn(active);
            } else if (typeof window.updateStopAllBtn === 'function') {
                window.updateStopAllBtn();
            }
        } catch (_) {}
    }

    function _stopOtherBrowserAudioPlayers() {
        if (window._hecosAckAudio) {
            try { window._hecosAckAudio.pause(); } catch (_) {}
            window._hecosAckAudio = null;
        }
        if (window.currentAudio) {
            try { window.currentAudio.pause(); } catch (_) {}
            if (window.currentAudio === window.HecosTTSPlayer) {
                try { window.currentAudio.src = ''; } catch (_) {}
            }
            window.currentAudio = null;
        }
    }

    function _playNowDirect(audioUrl, meta, epochAtStart) {
        if (!audioUrl || epochAtStart !== _queueEpoch) return;
        if (window.currentTTSOn === false) return;
        // Final safety guard: never interrupt active/loading chat TTS!
        if (_isChatBusyOrStreaming()) {
            _proactiveQueue.unshift({ type: 'direct', audioUrl, audioMeta: meta || {} });
            _scheduleNextDrain(600);
            return;
        }
        const m = (meta && typeof meta === 'object') ? meta : {};
        const sid = m.sessionId || (window.chatHistoryState && window.chatHistoryState.activeSessionId) || null;
        try {
            NS.bindAudioBusOnce();
            _clearUnlockListeners();
            if (_activeAudio) {
                const prev = _activeAudio;
                _activeAudio = null;
                try { prev.pause(); } catch (_) {}
            }

            if (window.HecosAudioBus && typeof window.HecosAudioBus.claim === 'function') {
                try { window.HecosAudioBus.claim('companion_chat', { sessionId: sid, personaName: m.personaName || '' }); } catch (_) {}
            }

            const audio = new Audio(audioUrl);
            if (typeof window.globalTTSVolume === 'number' && !Number.isNaN(window.globalTTSVolume)) {
                audio.volume = Math.max(0, Math.min(1, window.globalTTSVolume));
            }
            _activeAudio = audio;

            const markSpeaking = (speaking) => {
                if (window.HecosChatStatus && sid && typeof window.HecosChatStatus.setLocalState === 'function') {
                    window.HecosChatStatus.setLocalState(sid, speaking ? 'speaking' : 'idle', { personaName: m.personaName || '' });
                }
                if (speaking) {
                    try {
                        fetch('/api/audio/speaking/start', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ session_id: sid || '', persona_name: m.personaName || '', source: 'companion' }),
                        }).catch(() => {});
                    } catch (_) {}
                } else if (_proactiveQueue.length === 0) {
                    try { fetch('/api/audio/speaking/stop', { method: 'POST' }).catch(() => {}); } catch (_) {}
                }
            };

            const onFinish = (triggerNext) => {
                if (_activeAudio === audio) {
                    _activeAudio = null;
                }
                _clearUnlockListeners();
                markSpeaking(false);
                _syncStopButtons();
                if (triggerNext && epochAtStart === _queueEpoch) {
                    NS.onAudioTrackEnded();
                }
            };
            audio.addEventListener('playing', () => {
                markSpeaking(true);
                _syncStopButtons();
            });
            audio.addEventListener('ended', () => onFinish(true));
            audio.addEventListener('error', () => onFinish(true));
            audio.addEventListener('pause', () => {
                if (_activeAudio === audio && !audio.ended) {
                    markSpeaking(false);
                    _syncStopButtons();
                }
            });

            _syncStopButtons();
            audio.play().catch(() => {
                if (_activeAudio !== audio || epochAtStart !== _queueEpoch) return;
                const unlockOnce = (ev) => {
                    _clearUnlockListeners();
                    if (ev && ev.key === 'Escape') return;
                    if (_activeAudio === audio && epochAtStart === _queueEpoch) {
                        audio.play().catch(() => onFinish(true));
                    }
                };
                _pendingUnlockCleanup = () => {
                    document.removeEventListener('pointerdown', unlockOnce);
                    document.removeEventListener('keydown', unlockOnce);
                };
                document.addEventListener('pointerdown', unlockOnce, { once: true });
                document.addEventListener('keydown', unlockOnce, { once: true });
                _syncStopButtons();
            });
        } catch (_) {}
    }

    async function _playNextQueued(expectedEpoch) {
        if (expectedEpoch !== _queueEpoch) return;
        if (window.currentTTSOn === false) {
            _proactiveQueue = [];
            _syncStopButtons();
            return;
        }
        if (_draining || _isChatBusyOrStreaming() || _isAudioElPlaying(_activeAudio) || _isUserUsingMic()) {
            // Keep polling gently if chat is still streaming/loading so queued items never stall
            if (_proactiveQueue.length > 0 && !_isAudioElPlaying(_activeAudio) && !_isMainAudioPlaying()) {
                _scheduleNextDrain(700);
            }
            return;
        }
        const next = _proactiveQueue.shift();
        if (!next) {
            _syncStopButtons();
            return;
        }

        _draining = true;
        try {
            if (next.type === 'bubble') {
                if (next.loadPromise) {
                    try { await next.loadPromise; } catch (_) {}
                }
                if (expectedEpoch !== _queueEpoch) return;
                if (window.currentTTSOn === false) return;

                const bubble = next.bubble;
                const el = (bubble && document.body.contains(bubble)) ? bubble.querySelector('audio') : null;
                if (el && el.src) {
                    if (typeof window.globalTTSVolume === 'number' && !Number.isNaN(window.globalTTSVolume)) {
                        el.volume = Math.max(0, Math.min(1, window.globalTTSVolume));
                    }
                    el.currentTime = 0;
                    _draining = false;
                    NS.markChatAudioStarting(true);
                    try {
                        await el.play();
                        _syncStopButtons();
                        return;
                    } catch (_) {
                        NS.markChatAudioStarting(false);
                        // Browser blocked autoplay or element couldn't play; advance cleanly
                        if (expectedEpoch === _queueEpoch) {
                            NS.onAudioTrackEnded();
                        }
                        return;
                    }
                }
                // Bubble detached (e.g., user switched chat) — still play seamlessly via direct Audio
                _draining = false;
                _playNowDirect(next.audioUrl, next.audioMeta, expectedEpoch);
                return;
            }

            _draining = false;
            _playNowDirect(next.audioUrl, next.audioMeta, expectedEpoch);
        } finally {
            _draining = false;
        }
    }

    function _scheduleNextDrain(delayMs) {
        _clearQueueTimer();
        if (!_proactiveQueue.length) {
            _syncStopButtons();
            return;
        }
        const snapEpoch = _queueEpoch;
        _syncStopButtons();
        _queueTimer = setTimeout(() => {
            _queueTimer = null;
            _playNextQueued(snapEpoch);
        }, Math.max(0, Number(delayMs || 0)));
    }

    function _enqueueItem(item) {
        if (_proactiveQueue.length >= MAX_QUEUE_LEN) {
            _proactiveQueue.shift();
        }
        _proactiveQueue.push(item);
        _syncStopButtons();
    }

    // Called by chat_audio_player.js (audioEl.onended) and by _playNowDirect (ended/error)
    NS.onAudioTrackEnded = function () {
        if (!_proactiveQueue.length) {
            _syncStopButtons();
            return;
        }
        if (_isMainAudioPlaying() || _isAudioElPlaying(_activeAudio) || _isUserUsingMic()) {
            return;
        }
        _scheduleNextDrain(QUEUE_GAP_MS);
    };

    // Called when user releases PTT / finishes mic recording or transcription so deferred proactive messages can play
    NS.onUserMicReleased = function () {
        if (typeof NS.flushDeferredEvents === 'function') {
            NS.flushDeferredEvents(650);
        }
        if (!_proactiveQueue.length) {
            _syncStopButtons();
            return;
        }
        if (_isMainAudioPlaying() || _isAudioElPlaying(_activeAudio) || _isUserUsingMic()) {
            return;
        }
        _scheduleNextDrain(900);
    };

    // If user manually clicks play on a queued bubble before its turn, remove it from queue
    NS.dequeueBubbleAudio = function (bubble) {
        if (!bubble || !_proactiveQueue.length) return;
        _proactiveQueue = _proactiveQueue.filter((item) => item.bubble !== bubble);
        _syncStopButtons();
    };

    window.companionIsAudioPlaying = function () {
        return Boolean(
            _isAudioElPlaying(_activeAudio)
            || _pendingUnlockCleanup
            || _proactiveQueue.length > 0
            || _queueTimer !== null
            || _draining
        );
    };

    window.companionSetVolume = function (vol) {
        if (typeof vol !== 'number' || Number.isNaN(vol)) return;
        const clamped = Math.max(0, Math.min(1, vol));
        if (_activeAudio) {
            try { _activeAudio.volume = clamped; } catch (_) {}
        }
    };

    window.companionStopAudio = function (opts) {
        const hadAudio = window.companionIsAudioPlaying();
        _queueEpoch += 1;
        _proactiveQueue = [];
        _draining = false;
        _pendingAutoplayUntil = 0;
        _clearQueueTimer();
        _clearUnlockListeners();
        if (_activeAudio) {
            const ref = _activeAudio;
            _activeAudio = null;
            try { ref.pause(); } catch (_) {}
            try { ref.currentTime = 0; } catch (_) {}
            try { ref.removeAttribute('src'); } catch (_) {}
        }
        _syncStopButtons();
        const fromExternal = Boolean(opts && (opts.fromStopAll || opts.fromBus));
        if (!fromExternal) {
            try {
                if (window.HecosAudioBus && typeof window.HecosAudioBus.stopAll === 'function') {
                    window.HecosAudioBus.stopAll('companion_chat');
                }
            } catch (_) {}
            try { fetch('/api/audio/stop', { method: 'POST' }).catch(() => {}); } catch (_) {}
            try { fetch('/api/audio/speaking/stop', { method: 'POST' }).catch(() => {}); } catch (_) {}
        }
        try {
            if (window.HecosChatStatus && typeof window.HecosChatStatus.clearSpeakingLocal === 'function') {
                window.HecosChatStatus.clearSpeakingLocal();
            }
        } catch (_) {}
        return hadAudio;
    };

    NS.bindAudioBusOnce = function () {
        if (_busSubscribed || !window.HecosAudioBus) return;
        _busSubscribed = true;
        try {
            if (typeof window.HecosAudioBus.onStopAll === 'function') {
                window.HecosAudioBus.onStopAll(() => {
                    window.companionStopAudio({ fromBus: true });
                });
            }
            if (typeof window.HecosAudioBus.onClaim === 'function') {
                window.HecosAudioBus.onClaim((msg) => {
                    if (!msg || msg.owner !== 'companion_chat') {
                        window.companionStopAudio({ fromBus: true });
                    }
                });
            }
        } catch (_) {}
    };

    NS.playCompanionAudio = function (audioUrl, meta) {
        if (!audioUrl) return;
        if (window.currentTTSOn === false) return;
        NS.bindAudioBusOnce();

        // Queue behind any currently playing TTS (normal chat OR earlier proactive message)
        if (_isAnyTtsBusy() || _proactiveQueue.length > 0) {
            _enqueueItem({ type: 'direct', audioUrl, audioMeta: meta || {} });
            return;
        }
        _playNowDirect(audioUrl, meta, _queueEpoch);
    };

    NS.attachBubbleAudioPlayer = function (msgEl, audioUrl, opts) {
        if (!msgEl || !audioUrl) return;
        const bubble = msgEl.querySelector('.msg-bubble');
        if (!bubble) return;
        if (msgEl.dataset.cmpAudioAttached === '1' || bubble.querySelector('.audio-badge')) return;
        msgEl.dataset.cmpAudioAttached = '1';

        const autoplay = Boolean(opts && opts.autoplay);
        const silentOnError = Boolean(opts && opts.silentOnError);
        const resolvedSid = (opts && opts.sessionId) || (window.chatHistoryState && window.chatHistoryState.activeSessionId) || undefined;
        const audioMeta = {
            sessionId: resolvedSid,
            personaName: (opts && opts.personaName) || undefined,
            silentOnError,
            isProactive: true,
        };

        if (typeof window.tryLoadAudio === 'function') {
            if (!autoplay) {
                window.tryLoadAudio(bubble, false, audioUrl, audioMeta);
                return;
            }
            // If anything is already speaking or queued, attach waveform silently and enqueue!
            if (_isAnyTtsBusy() || _proactiveQueue.length > 0) {
                const loadPromise = window.tryLoadAudio(bubble, false, audioUrl, audioMeta);
                _enqueueItem({
                    type: 'bubble',
                    bubble,
                    audioUrl,
                    audioMeta,
                    loadPromise,
                });
                return;
            }
            // Nothing is currently speaking — mark pending guard immediately so rapid follow-ups queue instead of interrupting!
            NS.markChatAudioStarting(true);
            window.tryLoadAudio(bubble, true, audioUrl, audioMeta);
            return;
        }
        if (autoplay) {
            NS.playCompanionAudio(audioUrl, audioMeta);
        }
    };
})();
