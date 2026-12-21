/**
 * audio_autoplay_unlock.js
 * Zero-friction audio autoplay unlocker replacing the full-screen Neural Link overlay.
 * Unlocks browser AudioContext & HecosTTSPlayer on the user's very first click/tap/keypress
 * anywhere in chat, with an unobtrusive toast prompt only if the browser starts suspended.
 */
(function () {
    'use strict';
    if (window._hecosAutoplayUnlockLoaded) return;
    window._hecosAutoplayUnlockLoaded = true;

    let _unlocked = false;
    let _prompted = false;
    let _listenersBound = false;

    function _getMsgs() {
        const lang = (document.documentElement.lang || navigator.language || 'en').toLowerCase().slice(0, 2);
        if (lang === 'it') {
            return {
                prompt: 'Clicca o tocca un punto qualsiasi per sbloccare la voce automatica',
                done: 'Audio vocale sbloccato',
            };
        }
        if (lang === 'es') {
            return {
                prompt: 'Haz clic o toca en cualquier lugar para activar la voz automática',
                done: 'Audio de voz desbloqueado',
            };
        }
        return {
            prompt: 'Click or tap anywhere to enable automatic voice playback',
            done: 'Voice audio unlocked',
        };
    }

    function _removeListeners() {
        if (!_listenersBound) return;
        _listenersBound = false;
        document.removeEventListener('pointerdown', _onFirstGesture, true);
        document.removeEventListener('keydown', _onFirstGesture, true);
        document.removeEventListener('touchstart', _onFirstGesture, true);
    }

    function _finishUnlock(showConfirmToast) {
        if (_unlocked) return;
        _unlocked = true;
        window.hecosAudioAutoplayUnlocked = true;
        _removeListeners();

        try {
            if (typeof window.unlockAudioContext === 'function') {
                window.unlockAudioContext();
            }
            const Ctx = window.AudioContext || window.webkitAudioContext;
            if (Ctx) {
                if (!window.HecosAudioCtx) {
                    window.HecosAudioCtx = new Ctx();
                }
                if (window.HecosAudioCtx.state === 'suspended') {
                    window.HecosAudioCtx.resume().catch(() => {});
                }
            }
        } catch (err) {
            console.debug('[AudioUnlock] Context resume skipped:', err);
        }

        if (showConfirmToast && _prompted && typeof window.showToast === 'function') {
            window.showToast(_getMsgs().done, 2000, 'success');
        }
        document.dispatchEvent(new CustomEvent('hecos:audio_unlocked'));
    }

    function _onFirstGesture() {
        _finishUnlock(true);
    }

    function _bindGestureListeners() {
        if (_listenersBound || _unlocked) return;
        _listenersBound = true;
        document.addEventListener('pointerdown', _onFirstGesture, { capture: true, passive: true });
        document.addEventListener('keydown', _onFirstGesture, { capture: true, passive: true });
        document.addEventListener('touchstart', _onFirstGesture, { capture: true, passive: true });
    }

    function _probeAndInit() {
        let alreadyRunning = false;
        try {
            const Ctx = window.AudioContext || window.webkitAudioContext;
            if (Ctx) {
                const probe = window.HecosAudioCtx || new Ctx();
                window.HecosAudioCtx = probe;
                if (probe.state === 'running') {
                    alreadyRunning = true;
                }
            }
        } catch (_) {}

        if (alreadyRunning) {
            _finishUnlock(false);
            return;
        }

        _bindGestureListeners();

        // Inform user unobtrusively only when TTS is enabled and browser awaits a gesture
        setTimeout(() => {
            if (_unlocked) return;
            if (window.currentTTSOn === false) return;
            if (typeof window.showToast === 'function') {
                _prompted = true;
                window.showToast(_getMsgs().prompt, 5200, 'fas fa-volume-up');
            }
        }, 450);
    }

    window.unlockBrowserAudioNow = () => _finishUnlock(false);

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', _probeAndInit);
    } else {
        _probeAndInit();
    }
})();
