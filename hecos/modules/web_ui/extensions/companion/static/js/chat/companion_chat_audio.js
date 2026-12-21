/* hecos/modules/web_ui/extensions/companion/static/js/chat/companion_chat_audio.js
 * Proactive Companion audio playback coordinator in Chat UI:
 * HecosAudioBus integration, autoplay-unlock fallback, and global Stop/ESC support.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionChat = window.HecosCompanionChat || {});

    let _activeAudio = null;
    let _pendingUnlockCleanup = null;
    let _busSubscribed = false;

    function _clearUnlockListeners() {
        if (typeof _pendingUnlockCleanup === 'function') {
            try { _pendingUnlockCleanup(); } catch (_) {}
            _pendingUnlockCleanup = null;
        }
    }

    function _isMainAudioPlaying() {
        return Boolean(window.currentAudio && !window.currentAudio.paused && !window.currentAudio.ended);
    }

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

    window.companionIsAudioPlaying = function () {
        return Boolean((_activeAudio && !_activeAudio.paused && !_activeAudio.ended) || _pendingUnlockCleanup);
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
            _stopOtherBrowserAudioPlayers();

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
                } else {
                    try { fetch('/api/audio/speaking/stop', { method: 'POST' }).catch(() => {}); } catch (_) {}
                }
            };

            const onFinish = () => {
                if (_activeAudio === audio) {
                    _activeAudio = null;
                }
                _clearUnlockListeners();
                markSpeaking(false);
                _syncStopButtons();
            };
            audio.addEventListener('playing', () => {
                markSpeaking(true);
                _syncStopButtons();
            });
            audio.addEventListener('ended', onFinish);
            audio.addEventListener('error', onFinish);
            audio.addEventListener('pause', () => {
                if (_activeAudio === audio && !audio.ended) {
                    markSpeaking(false);
                    _syncStopButtons();
                }
            });

            _syncStopButtons();
            audio.play().catch(() => {
                if (_activeAudio !== audio) return;
                const unlockOnce = (ev) => {
                    _clearUnlockListeners();
                    if (ev && ev.key === 'Escape') return;
                    if (_activeAudio === audio) {
                        audio.play().catch(onFinish);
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
        };

        if (typeof window.tryLoadAudio === 'function') {
            if (autoplay) {
                window.companionStopAudio({ fromStopAll: true });
            }
            window.tryLoadAudio(bubble, autoplay, audioUrl, audioMeta);
            return;
        }
        if (autoplay) {
            NS.playCompanionAudio(audioUrl, audioMeta);
        }
    };
})();
