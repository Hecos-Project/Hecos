/**
 * audio_controls.js
 * Handles UI toggles and API calls for Mic, TTS, and routing.
 */

window.currentMicOn  = true;
window.currentTTSOn  = true;
window.currentPTTOn  = true;
window.currentSTTSource = 'web';
window.currentTTSDest   = 'web';

function _applyMicState(on) {
  window.currentMicOn = on;
  const label = on ? 'ON' : 'OFF';
  const labelEl = document.getElementById('mic-label');
  if (labelEl) labelEl.textContent = label;
  const micBtn = document.getElementById('mic-btn');
  if (micBtn) micBtn.className = 'audio-toggle-btn ' + (on ? 'on' : 'off');
  const chip = document.getElementById('chip-mic');
  if (chip) {
      chip.textContent = '🎤 MIC: ' + label;
      chip.className   = 'topbar-chip ' + (on ? 'on' : 'off');
  }
  const pttBtn = document.getElementById('ptt-btn');
  const webMicBtn = document.getElementById('web-ptt-btn');
  // If MIC is turned OFF, also reset PTT state visually and lock chat mic button
  if (!on) {
    _applyPTTState(false);
    // Gray out PTT button to signal it's unavailable
    if (pttBtn) pttBtn.title = 'Abilita prima il MIC per usare PTT';
    if (webMicBtn) {
      webMicBtn.disabled = true;
      webMicBtn.style.opacity = '0.35';
      webMicBtn.style.filter = 'grayscale(1)';
      webMicBtn.title = 'System Listening (F4) is OFF — enable MIC to record';
    }
  } else {
    if (pttBtn) pttBtn.title = 'Toggle Push-To-Talk (F8)';
    if (webMicBtn) {
      webMicBtn.disabled = false;
      webMicBtn.style.opacity = '';
      webMicBtn.style.filter = '';
      webMicBtn.title = 'Microphone — hold for PTT, tap to toggle lock';
    }
  }
  
  // Sync with Configuration Hub state to avoid auto-save regressions
  if (typeof audioConfig !== 'undefined' && audioConfig) {
      audioConfig.listening_status = on;
  }
  const domChk = document.getElementById('sys-mic-status');
  if (domChk) domChk.checked = on;
}

function _applyTTSState(on) {
  window.currentTTSOn = on;
  const label = on ? 'ON' : 'OFF';
  const labelEl = document.getElementById('tts-label');
  if (labelEl) labelEl.textContent = label;
  const ttsBtn = document.getElementById('tts-btn');
  if (ttsBtn) ttsBtn.className = 'audio-toggle-btn ' + (on ? 'on' : 'off');
  const chip = document.getElementById('chip-tts');
  if (chip) {
      chip.textContent = '🔊 TTS: ' + label;
      chip.className   = 'topbar-chip ' + (on ? 'on' : 'off');
  }
  
  // Sync with Configuration Hub state
  if (typeof audioConfig !== 'undefined' && audioConfig) {
      audioConfig.voice_status = on;
  }
  const domChk = document.getElementById('sys-voice-status');
  if (domChk) domChk.checked = on;
}

function _applyPTTState(on) {
  window.currentPTTOn = on;
  const label = on ? 'ON' : 'OFF';
  const labelEl = document.getElementById('ptt-label');
  if (labelEl) labelEl.textContent = label;
  const pttBtn = document.getElementById('ptt-btn');
  if (pttBtn) pttBtn.className = 'audio-toggle-btn ' + (on ? 'on' : 'off');
  const chip = document.getElementById('chip-ptt');
  if (chip) {
      chip.textContent = '⌨️ PTT: ' + label;
      chip.className   = 'topbar-chip ' + (on ? 'on' : 'off');
  }
  
  // Sync with Configuration Hub state
  if (typeof audioConfig !== 'undefined' && audioConfig) {
      audioConfig.push_to_talk = on;
  }
  
  const hintEle = document.querySelector('.input-hint');
  if (hintEle) {
    if (on && !window.isMobile) {
      hintEle.innerHTML = `${window.I18N?.chat_hint || ''} <span style="color:var(--accent); font-weight:600;">· ${window.I18N?.ptt_hint || ''}</span>`;
    } else {
      hintEle.textContent = (window.isMobile ? '' : (window.I18N?.chat_hint || ''));
    }
  }
}



const _chatAudioStateChannel = (typeof BroadcastChannel !== 'undefined') ? new BroadcastChannel('hecos_audio_state') : null;
if (_chatAudioStateChannel) {
  _chatAudioStateChannel.onmessage = (ev) => {
    const d = ev.data || {};
    if (d.type !== 'audio_state_changed') return;
    if (typeof d.listening_status === 'boolean') _applyMicState(d.listening_status);
    if (typeof d.voice_status === 'boolean') _applyTTSState(d.voice_status);
    if (typeof d.push_to_talk === 'boolean') _applyPTTState(Boolean(window.currentMicOn && d.push_to_talk));
  };
}

function _broadcastChatAudioState(patch) {
  if (_chatAudioStateChannel) {
    _chatAudioStateChannel.postMessage({ type: 'audio_state_changed', ...patch });
  }
}

window.toggleMic = async function() {
  try {
    const url = window.location.origin + '/api/audio/toggle/mic';
    const r = await fetch(url, {method:'POST'});
    if (!r.ok) return;
    const data = await r.json();
    if (data.ok) {
        _applyMicState(data.listening_status);
        if (window.updateSidebarAudioTooltips) window.updateSidebarAudioTooltips();
        if (data.listening_status && window.initWebAudio) {
            window.initWebAudio();
        }
        if (data.ptt_forced_off) {
            _applyPTTState(false);
        }
        _broadcastChatAudioState({
            listening_status: Boolean(data.listening_status),
            push_to_talk: Boolean(data.push_to_talk)
        });
    }
  } catch(e) { console.error('[DEBUG-UI] toggleMic exception:', e); }
};

window.toggleTTS = async function() {
  try {
    const url = window.location.origin + '/api/audio/toggle/tts';
    const r = await fetch(url, {method:'POST'});
    if (!r.ok) return;
    const data = await r.json();
    if (data.ok) {
        _applyTTSState(data.voice_status);
        if (window.updateSidebarAudioTooltips) window.updateSidebarAudioTooltips();
        if (!data.voice_status) {
            if (window.companionStopAudio) window.companionStopAudio({ fromStopAll: true });
            if (window.stopAudioPlayback) window.stopAudioPlayback();
            else if (window.stopVoice) window.stopVoice();
        }
        _broadcastChatAudioState({ voice_status: Boolean(data.voice_status) });
    }
  } catch(e) { console.error('[DEBUG-UI] toggleTTS exception:', e); }
};

window.togglePTT = async function() {
  if (!window.currentMicOn) {
    if (window.showToast) showToast('🎤 Abilita prima il MIC per usare PTT');
    return;
  }
  try {
    const url = window.location.origin + '/api/audio/toggle/ptt';
    const r = await fetch(url, {method:'POST'});
    const data = await r.json();
    if (r.ok && data.ok) {
        _applyPTTState(data.push_to_talk);
        _broadcastChatAudioState({ push_to_talk: Boolean(data.push_to_talk) });
    } else {
        const msg = data.error || 'PTT non disponibile';
        if (window.showToast) showToast('⚠️ ' + msg);
        _applyPTTState(false);
    }
  } catch(e) { console.error('[DEBUG-UI] togglePTT exception:', e); }
};

window.updateSidebarAudioTooltips = function(audioMeta) {
  const raw = audioMeta || window.HecosAudioStatus || window.sfSystemFallbacks || {};
  const meta = (window.HecosTooltip && typeof window.HecosTooltip.formatAudioBackendMeta === 'function')
    ? window.HecosTooltip.formatAudioBackendMeta(raw)
    : null;

  const micBtn = document.getElementById('mic-btn');
  if (micBtn) {
    const sttOn = window.currentMicOn !== false;
    const sttEng = (meta && meta.sttEngine) || raw.stt_engine || 'whisper_local';
    const sttMod = (meta && meta.sttModel) || raw.stt_model || '';
    const sttMode = (meta && meta.sttMode) || raw.stt_mode || 'local';
    const sttBackendVal = (meta && meta.sttLabel) || `${sttMode === 'cloud' ? 'Cloud' : 'Local'} (${sttEng}${sttMod ? ' · ' + sttMod : ''})`;
    const sttRows = [
      { icon: sttMode === 'cloud' ? 'fas fa-cloud' : 'fas fa-desktop', label: 'Audio Backend', value: sttBackendVal },
      { icon: 'fas fa-microchip', label: 'Model', value: sttMod || sttEng },
      { icon: 'fas fa-power-off', label: 'Status', value: sttOn ? 'ON (Active)' : 'OFF (Muted)' },
    ];
    if (window.HecosTooltip && typeof window.HecosTooltip.setRichTip === 'function') {
      micBtn.removeAttribute('title');
      window.HecosTooltip.setRichTip(micBtn, {
        title: 'Microphone / STT Input',
        iconHtml: '<i class="fas fa-microphone"></i>',
        badge: sttMode === 'cloud' ? 'Cloud' : 'Local',
        metaRows: sttRows,
        footerText: 'Click to toggle System Listening',
        footerKbd: 'F4',
      });
    } else {
      micBtn.title = `Microphone / STT — ${sttBackendVal}`;
    }
  }

  const ttsBtn = document.getElementById('tts-btn');
  if (ttsBtn) {
    const ttsOn = window.currentTTSOn !== false;
    const ttsEng = (meta && meta.ttsEngine) || raw.tts_engine || 'piper';
    const ttsMod = (meta && meta.ttsModel) || raw.tts_model || '';
    const ttsVoice = (meta && meta.ttsVoice) || raw.tts_voice || '';
    const ttsMode = (meta && meta.ttsMode) || raw.tts_mode || 'local';
    const ttsBackendVal = (meta && meta.ttsLabel) || `${ttsMode === 'cloud' ? 'Cloud' : 'Local'} (${ttsEng}${ttsMod ? ' · ' + ttsMod : ''})`;
    const voiceDisp = ttsVoice ? `${ttsEng} / ${ttsVoice}` : ttsEng;
    const ttsRows = [
      { icon: 'fas fa-microphone-lines', label: 'Voice', value: voiceDisp },
      { icon: ttsMode === 'cloud' ? 'fas fa-cloud' : 'fas fa-desktop', label: 'Audio Backend', value: ttsBackendVal },
    ];
    if (ttsMod && ttsMod !== ttsVoice) {
      ttsRows.push({ icon: 'fas fa-microchip', label: 'Model', value: ttsMod });
    }
    ttsRows.push({ icon: 'fas fa-power-off', label: 'Status', value: ttsOn ? 'ON (Active)' : 'OFF (Muted)' });
    if (window.HecosTooltip && typeof window.HecosTooltip.setRichTip === 'function') {
      ttsBtn.removeAttribute('title');
      window.HecosTooltip.setRichTip(ttsBtn, {
        title: 'Voice Output / TTS',
        iconHtml: '<i class="fas fa-volume-up"></i>',
        badge: ttsMode === 'cloud' ? 'Cloud' : 'Local',
        metaRows: ttsRows,
        footerText: 'Click to toggle System Voice',
        footerKbd: 'F6',
      });
    } else {
      ttsBtn.title = `Voice / TTS — ${ttsBackendVal}`;
    }
  }
};

window._applyMicState = _applyMicState;
window._applyTTSState = _applyTTSState;
window._applyPTTState = _applyPTTState;
