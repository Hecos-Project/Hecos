/**
 * audio_ui.js
 * DOM interactions for the voice configuration panel and the PTT button.
 */

window.isTouchHold = false;
window.isLockedMode = false;
window.pressStartTime = 0;
window._webptt_audioCtx = null;

window._webptt_shouldAutoSend = function(lockedMode) {
  if (lockedMode) {
    const previewOn = localStorage.getItem('webptt_toggle_preview') === 'true';
    return !previewOn;
  } else {
    const previewOn = localStorage.getItem('webptt_ptt_preview') === 'true';
    return !previewOn;
  }
};

window._webptt_setStatus = function(text) {
  const el = document.getElementById('web-ptt-status-bar');
  if (el) el.textContent = text;
};

window._webptt_setButtonState = function(state) {
  const btn = document.getElementById('web-ptt-btn');
  if (!btn) return;
  btn.classList.remove('listening', 'transcribing');
  switch (state) {
    case 'idle':
      btn.innerHTML = '🎙️';
      btn.setAttribute('aria-label', 'Microphone — hold for PTT, tap to toggle lock');
      window._webptt_setStatus('MIC: Hold to talk · Tap to lock (Toggle)');
      break;
    case 'listening':
      btn.innerHTML = '🔴';
      btn.classList.add('listening');
      btn.setAttribute('aria-label', 'Recording in progress — release to send');
      window._webptt_setStatus(window.isLockedMode ? '🔴 Listening (Locked) — tap to stop' : '🔴 Listening...');
      break;
    case 'transcribing':
      btn.innerHTML = '⏳';
      btn.classList.add('transcribing');
      btn.setAttribute('aria-label', 'Transcribing...');
      window._webptt_setStatus('🗣️ Transcribing...');
      break;
  }
};

window._webptt_beep = function(freq, duration) {
  try {
    if (!window._webptt_audioCtx) {
      const AudioContext = window.AudioContext || window.webkitAudioContext;
      window._webptt_audioCtx = new AudioContext();
    }
    if (window._webptt_audioCtx.state === 'suspended') {
      window._webptt_audioCtx.resume();
    }
    const osc = window._webptt_audioCtx.createOscillator();
    const gain = window._webptt_audioCtx.createGain();
    osc.connect(gain);
    gain.connect(window._webptt_audioCtx.destination);
    
    osc.type = 'sine';
    osc.frequency.setValueAtTime(freq, window._webptt_audioCtx.currentTime);
    
    gain.gain.setValueAtTime(0, window._webptt_audioCtx.currentTime);
    gain.gain.linearRampToValueAtTime(0.08, window._webptt_audioCtx.currentTime + 0.01);
    gain.gain.linearRampToValueAtTime(0, window._webptt_audioCtx.currentTime + duration);
    
    osc.start();
    osc.stop(window._webptt_audioCtx.currentTime + duration);
  } catch(e) {
    console.error("[WebAudio] Beep error:", e);
  }
};

window.bindWebPTT = function(buttonId) {
  const btn = document.getElementById(buttonId);
  if (!btn) return;

  const startFn = (e) => {
    e.preventDefault();
    if (typeof window.unlockAudioContext === 'function') window.unlockAudioContext();

    if (window._webptt_transcribeAbortController) {
      if (typeof window.abortWebAudioTranscription === 'function') {
        window.abortWebAudioTranscription('user_mic_click');
      }
      return;
    }

    if (window.isWebAudioRecording) {
      if (window.isLockedMode) {
        window.isLockedMode = false;
        if (window.stopWebAudioRecording) window.stopWebAudioRecording();
      }
      return;
    }
    window.pressStartTime = Date.now();
    window.isTouchHold = true;
    if (window.startWebAudioRecording) window.startWebAudioRecording();
  };

  const stopFn = (e) => {
    e.preventDefault();
    if (!window.isTouchHold) return;
    window.isTouchHold = false;

    const elapsed = Date.now() - window.pressStartTime;
    const isTapEvent = e.type === 'mouseup' || e.type === 'touchend';

    if (isTapEvent && elapsed < 400 && !window.isLockedMode) {
      window.isLockedMode = true;
      if (window.isWebAudioRecording) {
        window._webptt_setButtonState('listening');
      }
      return;
    }

    if (!window.isWebAudioRecording) return;
    if (window.isLockedMode && e.type === 'mouseleave') return;

    window.isLockedMode = false;
    if (window.stopWebAudioRecording) window.stopWebAudioRecording();
  };

  btn.addEventListener('mousedown', startFn);
  btn.addEventListener('mouseup', stopFn);
  btn.addEventListener('mouseleave', stopFn);
  btn.addEventListener('touchstart', startFn, { passive: false });
  btn.addEventListener('touchend', stopFn, { passive: false });
  btn.addEventListener('touchcancel', stopFn, { passive: false });
};

window.webptt_getPref = function(key) { return localStorage.getItem(key); };
window.webptt_setPref = function(key, val) { localStorage.setItem(key, val ? 'true' : 'false'); };

window.webptt_loadPrefs = function() {
  const pttPref    = localStorage.getItem('webptt_ptt_preview');
  const togglePref = localStorage.getItem('webptt_toggle_preview');
  const pttEl    = document.getElementById('webptt-ptt-preview');
  const toggleEl = document.getElementById('webptt-toggle-preview');
  
  if (pttEl)    pttEl.checked    = (pttPref === 'true');
  if (toggleEl) toggleEl.checked = (togglePref === 'true');
};

// ── Keyboard PTT (Control+Shift hold) ────────────────────────────────────
let _isPTTKeyDown = false;
let _pttAbortDueToThirdKey = false;
let _pttKeyboardBound = false;

window.bindPTTKeyboard = function() {
  if (_pttKeyboardBound) return;
  _pttKeyboardBound = true;

  const isCtrlOrShift = (e) => {
    return e.key === 'Control' || e.key === 'Shift' ||
           e.code === 'ControlLeft' || e.code === 'ControlRight' ||
           e.code === 'ShiftLeft' || e.code === 'ShiftRight';
  };

  document.addEventListener('keydown', (e) => {
    // If user presses a third non-modifier key while holding Ctrl+Shift (e.g. Ctrl+Shift+R, Ctrl+Shift+I):
    if (_isPTTKeyDown && !isCtrlOrShift(e)) {
      _pttAbortDueToThirdKey = true;
      if (window.isWebAudioRecording && window.cancelWebAudioRecording) {
        window.cancelWebAudioRecording();
      }
      return;
    }

    const isCtrlShift = (e.ctrlKey || e.metaKey) && e.shiftKey;
    if (isCtrlShift && isCtrlOrShift(e)) {
      if (_isPTTKeyDown) return; // Ignore repeat events

      // If backend hardware PTT is currently active or recently active on host, skip WebAudio
      if (window.isBackendPTTActive || (Date.now() - (window.lastBackendPTTStartTime || 0)) < 1500) {
        _isPTTKeyDown = true;
        console.log("[WebAudio] Backend hardware PTT active on host; skipping browser recording.");
        return;
      }

      _isPTTKeyDown = true;
      _pttAbortDueToThirdKey = false;
      window.isTouchHold = true;
      window.pressStartTime = Date.now();

      if (typeof window.unlockAudioContext === 'function') window.unlockAudioContext();
      if (window.startWebAudioRecording) {
        window.startWebAudioRecording();
      }
    }
  });

  document.addEventListener('keyup', (e) => {
    if (_isPTTKeyDown && isCtrlOrShift(e)) {
      _isPTTKeyDown = false;
      window.isTouchHold = false;

      if (_pttAbortDueToThirdKey) {
        _pttAbortDueToThirdKey = false;
        return;
      }

      // If backend hardware PTT was active during this interaction, cancel browser recording instead of uploading
      if (window.isBackendPTTActive || (Date.now() - (window.lastBackendPTTEndTime || 0)) < 2000) {
        if (window.isWebAudioRecording && typeof window.cancelWebAudioRecording === 'function') {
          console.log("[WebAudio] Backend PTT active or recently ended; cancelling browser recording.");
          window.cancelWebAudioRecording();
        }
        return;
      }

      if (window.isWebAudioRecording && window.stopWebAudioRecording) {
        window.stopWebAudioRecording();
      }
    }
  });

  window.addEventListener('blur', () => {
    if (_isPTTKeyDown) {
      _isPTTKeyDown = false;
      window.isTouchHold = false;
      if (window.isWebAudioRecording && window.stopWebAudioRecording) {
        window.stopWebAudioRecording();
      }
    }
  });

  document.addEventListener('visibilitychange', () => {
    if (document.hidden && _isPTTKeyDown) {
      _isPTTKeyDown = false;
      window.isTouchHold = false;
      if (window.isWebAudioRecording && window.stopWebAudioRecording) {
        window.stopWebAudioRecording();
      }
    }
  });
};

function _initAudioUI() {
  if (window.bindWebPTT) window.bindWebPTT('web-ptt-btn');
  if (window.bindPTTKeyboard) window.bindPTTKeyboard();
  if (window._webptt_setButtonState) window._webptt_setButtonState('idle');
  if (window.webptt_loadPrefs) window.webptt_loadPrefs();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', _initAudioUI);
} else {
  _initAudioUI();
}
