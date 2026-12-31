/**
 * audio_recorder.js
 * Core MediaRecorder logic for PTT/Toggle modes.
 */

window.webAudioRecorder = null;
window.webAudioStream = null;
window.webAudioChunks = [];
window.isWebAudioRecording = false;
window._webptt_transcribeAbortController = null;
window._webptt_chatInputOriginalPlaceholder = null;

window.abortWebAudioTranscription = function(reason) {
  let aborted = false;
  if (window.isWebAudioRecording && typeof window.cancelWebAudioRecording === 'function') {
    window.isLockedMode = false;
    window.cancelWebAudioRecording();
    aborted = true;
  }
  if (window._webptt_transcribeAbortController) {
    try { window._webptt_transcribeAbortController.abort(reason || 'user_esc'); } catch (_e) {}
    window._webptt_transcribeAbortController = null;
    aborted = true;
  }
  const chatInput = document.getElementById('message-input') || document.getElementById('user-input');
  if (chatInput && (chatInput.disabled || (chatInput.placeholder || '').includes('Trascrizione'))) {
    chatInput.disabled = false;
    if (window._webptt_chatInputOriginalPlaceholder !== null) {
      chatInput.placeholder = window._webptt_chatInputOriginalPlaceholder;
      window._webptt_chatInputOriginalPlaceholder = null;
    }
    aborted = true;
  }
  if (aborted) {
    if (window._webptt_setButtonState) window._webptt_setButtonState('idle');
    if (window.updateStopAllBtn) window.updateStopAllBtn();
  }
  return aborted;
};

async function _checkSttReadyBeforeRecord() {
  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 1500);
    const res = await fetch('/api/audio/stt-status', { signal: ctrl.signal });
    clearTimeout(timer);
    if (!res.ok) return { ok: true, ready: true };
    return await res.json();
  } catch (_e) {
    return { ok: true, ready: true };
  }
}

window.initWebAudio = async function() {
  if (window.webAudioStream) return true;
  try {
    window.webAudioStream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
    
    if (!window.micAudioContext) {
        window.micAudioContext = new (window.AudioContext || window.webkitAudioContext)();
        window.micAnalyser = window.micAudioContext.createAnalyser();
        window.micAnalyser.fftSize = 256;
        window.micSource = window.micAudioContext.createMediaStreamSource(window.webAudioStream);
        window.micSource.connect(window.micAnalyser);
        window.micDataArray = new Uint8Array(window.micAnalyser.frequencyBinCount);
        
        function drawVu() {
            requestAnimationFrame(drawVu);
            if (!window.micAnalyser) return;
            const meter = document.getElementById('mic-vu-meter');
            const pctText = document.getElementById('mic-pct');
            if (!meter) return;
            
            // Only flow the meter if Mic is ON, and if PTT is ON it must be actively recording (via Web or Backend)
            const isRecording = window.isWebAudioRecording || window.isBackendPTTActive;
            if (!window.currentMicOn || (window.currentPTTOn && !isRecording)) {
                meter.style.width = '0%';
                if (pctText) pctText.textContent = '0%';
                return;
            }
            
            window.micAnalyser.getByteFrequencyData(window.micDataArray);
            let sum = 0;
            for(let i=0; i<window.micDataArray.length; i++) sum += window.micDataArray[i];
            let avg = sum / window.micDataArray.length;
            let percent = Math.min(100, (avg / 64) * 100); // boosted sensitivity for visual feedback
            meter.style.width = percent + '%';
            if (pctText) pctText.textContent = Math.round(percent) + '%';
        }
        drawVu();
    }
    
    return true;
  } catch (err) {
    console.error('[WebAudio] Failed to acquire microphone:', err);
    return false;
  }
};

window.startWebAudioRecording = async function() {
  if (window.isWebAudioRecording) return;
  if (window._webptt_transcribeAbortController) {
    if (window.showToast) window.showToast('⏳ Transcription already in progress — press ESC to cancel.');
    return;
  }
  if (window.currentMicOn === false) {
    window.isTouchHold = false;
    window.isLockedMode = false;
    if (window._webptt_setButtonState) window._webptt_setButtonState('idle');
    if (window.showToast) window.showToast('🔇 System Listening (F4) is disabled.');
    return;
  }

  const sttStatus = await _checkSttReadyBeforeRecord();
  if (sttStatus && sttStatus.ok && sttStatus.ready === false) {
    window.isTouchHold = false;
    window.isLockedMode = false;
    if (window._webptt_setButtonState) window._webptt_setButtonState('idle');
    const modelSize = sttStatus.whisper?.model_size || 'whisper';
    const pct = sttStatus.task && typeof sttStatus.task.percent === 'number'
      ? ` (${Math.round(sttStatus.task.percent)}%)`
      : '';
    const msg = sttStatus.downloading
      ? `⏳ Whisper '${modelSize}' downloading/loading${pct}. Wait until ready before using voice input.`
      : `⏳ Whisper '${modelSize}' is not downloaded yet. Wait for setup to complete.`;
    if (window.showToast) window.showToast(msg, 'warning');
    if (sttStatus.task && window.HecosProgress && typeof window.HecosProgress.handleSSE === 'function') {
      window.HecosProgress.handleSSE(sttStatus.task);
    }
    return;
  }

  if (!window.isTouchHold && !window.isLockedMode) {
    if (window._webptt_setButtonState) window._webptt_setButtonState('idle');
    return;
  }

  // Stop any playing TTS (local + proactive + cross-tab) and claim mic exclusively across open Hecos tabs
  if (window.HecosAudioBus) {
    window.HecosAudioBus.stopAll('main_chat_mic');
    window.HecosAudioBus.claimMic('main_chat_mic');
  }
  if (typeof window.stopAudioPlayback === 'function') {
    try { window.stopAudioPlayback(); } catch (_e) {}
  } else if (typeof window.stopVoice === 'function') {
    try { window.stopVoice(); } catch (_e) {}
  }

  if (window._webptt_setButtonState) window._webptt_setButtonState('idle'); 
  const btn = document.getElementById('web-ptt-btn');
  if (btn) btn.innerHTML = '⏳';

  const ready = await window.initWebAudio();
  if (!ready) {
    if (window._webptt_setButtonState) window._webptt_setButtonState('idle');
    if (window.showToast) window.showToast('❌ Impossibile accedere al microfono. Controlla i permessi del browser.');
    else alert('Impossibile accedere al microfono. Controlla i permessi del browser.');
    return;
  }

  if (!window.isTouchHold && !window.isLockedMode) {
    if (window._webptt_setButtonState) window._webptt_setButtonState('idle');
    return;
  }

  window.webAudioChunks = [];
  const mimeType = MediaRecorder.isTypeSupported('audio/webm') ? 'audio/webm' : '';
  const options = mimeType ? { mimeType } : {};

  try {
    window.webAudioRecorder = new MediaRecorder(window.webAudioStream, options);
  } catch (e) {
    window.webAudioRecorder = new MediaRecorder(window.webAudioStream);
  }

  window.webAudioRecorder.ondataavailable = (e) => {
    if (e.data.size > 0) window.webAudioChunks.push(e.data);
  };

  const capturedLockedMode = window.isLockedMode;
  window.webAudioRecorder.onstop = () => uploadWebAudio(capturedLockedMode);
  window.webAudioRecorder.start();
  window.isWebAudioRecording = true;

  if (window._webptt_beep) window._webptt_beep(880, 0.1);
  if (window._webptt_setButtonState) window._webptt_setButtonState('listening');
  if (window.UnifiedToast) window.UnifiedToast.show('🎙️ Listening...', 'fas fa-microphone', 0, 'rgba(235, 75, 75, 0.9)');
  console.log('[WebAudio] Recording started... lockedMode=', capturedLockedMode);
};

window.stopWebAudioRecording = function() {
  if (!window.isWebAudioRecording || !window.webAudioRecorder) {
    const btn = document.getElementById('web-ptt-btn');
    if (btn && btn.innerHTML === '⏳') {
      if (window._webptt_setButtonState) window._webptt_setButtonState('idle');
    }
    return;
  }

  if (window._webptt_beep) window._webptt_beep(440, 0.15);
  if (window._webptt_setButtonState) window._webptt_setButtonState('transcribing');
  if (window.UnifiedToast) window.UnifiedToast.hide();

  window.webAudioRecorder.stop();
  window.isWebAudioRecording = false;
  if (window.HecosCompanionChat && typeof window.HecosCompanionChat.onUserMicReleased === 'function') {
    window.HecosCompanionChat.onUserMicReleased();
  }
  console.log('[WebAudio] Recording stopped, preparing payload...');
};

window.cancelWebAudioRecording = function() {
  if (!window.isWebAudioRecording || !window.webAudioRecorder) return;
  window.webAudioChunks = [];
  try {
    window.webAudioRecorder.onstop = null;
    window.webAudioRecorder.stop();
  } catch(e) {}
  window.isWebAudioRecording = false;
  window.isTouchHold = false;
  if (window._webptt_setButtonState) window._webptt_setButtonState('idle');
  if (window.UnifiedToast) window.UnifiedToast.hide();
  if (window.HecosCompanionChat && typeof window.HecosCompanionChat.onUserMicReleased === 'function') {
    window.HecosCompanionChat.onUserMicReleased();
  }
  console.log('[WebAudio] Recording cancelled.');
};

if (window.HecosAudioBus && typeof window.HecosAudioBus.onMicClaim === 'function') {
  window.HecosAudioBus.onMicClaim((msg) => {
    if (msg && msg.owner !== 'main_chat_mic' && window.isWebAudioRecording) {
      window.isLockedMode = false;
      window.isTouchHold = false;
      if (typeof window.cancelWebAudioRecording === 'function') {
        window.cancelWebAudioRecording();
      }
    }
  });
}



async function uploadWebAudio(wasLockedMode) {
  if (window.webAudioChunks.length === 0) {
    if (window._webptt_setButtonState) window._webptt_setButtonState('idle');
    return;
  }

  const type = window.webAudioRecorder.mimeType || 'audio/webm';
  const audioBlob = new Blob(window.webAudioChunks, { type });
  window.webAudioChunks = [];

  const chatInput = document.getElementById('message-input') || document.getElementById('user-input');
  const originalPlace = chatInput ? chatInput.placeholder : '';
  window._webptt_chatInputOriginalPlaceholder = originalPlace;

  if (chatInput) {
    chatInput.placeholder = '🗣️ Trascrizione in corso... (ESC per annullare)';
    chatInput.disabled = true;
  }

  const abortCtrl = new AbortController();
  window._webptt_transcribeAbortController = abortCtrl;
  if (window.updateStopAllBtn) window.updateStopAllBtn();
  const timeoutId = setTimeout(() => {
    try { abortCtrl.abort('timeout'); } catch (_e) {}
  }, 90000);

  try {
    const arrayBuffer = await audioBlob.arrayBuffer();
    if (abortCtrl.signal.aborted) return;
    
    // Fallback if _webptt_audioCtx isn't ready
    if (!window._webptt_audioCtx) {
      window._webptt_audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    }
    const audioBuffer = await window._webptt_audioCtx.decodeAudioData(arrayBuffer);
    if (abortCtrl.signal.aborted) return;
    
    // Use standalone encoder component
    const wavBlob = await window._audioBufferToWav(audioBuffer);
    if (abortCtrl.signal.aborted) return;
    
    const formData = new FormData();
    formData.append('audio_file', wavBlob, 'speech.wav');
    const activeSid = window.chatHistoryState?.activeSessionId || '';
    if (activeSid) formData.append('session_id', activeSid);

    const res = await fetch('/api/audio/transcribe', {
      method: 'POST',
      body: formData,
      signal: abortCtrl.signal,
    });
    const data = await res.json();

    if (data.ok && data.text) {
      const transcribed = data.text.trim();
      console.log('[WebAudio] Transcribed:', transcribed);

      // Deduplication safeguard: avoid re-sending duplicate/similar voice command within debounce window
      const now = Date.now();
      const timeSinceLastVoice = now - (window._lastVoiceCmdTime || 0);
      const isDuplicate = (
        (timeSinceLastVoice < 8000 && window.areVoicePhrasesSimilar && window.areVoicePhrasesSimilar(window._lastVoiceCmdText, transcribed)) ||
        (window.isStreaming && timeSinceLastVoice < 15000 && window.areVoicePhrasesSimilar && window.areVoicePhrasesSimilar(window._lastVoiceCmdText, transcribed)) ||
        (window.isStreaming && timeSinceLastVoice < 4000)
      );

      if (isDuplicate) {
        console.warn('[WebAudio] Duplicate voice command ignored within debounce window:', transcribed);
        return;
      }
      window._lastVoiceCmdText = transcribed;
      window._lastVoiceCmdTime = now;

      const shouldAutoSend = window._webptt_shouldAutoSend ? window._webptt_shouldAutoSend(wasLockedMode) : false;

      if (shouldAutoSend) {
        if (chatInput) {
          chatInput.value = transcribed;
          chatInput.disabled = false;
          if (typeof window.autoResize === 'function') window.autoResize(chatInput);
        }
        if (typeof window.sendMessage === 'function') window.sendMessage();
      } else {
        if (chatInput) {
          chatInput.value = (chatInput.value + ' ' + transcribed).trim();
          chatInput.dispatchEvent(new Event('input', { bubbles: true }));
          chatInput.focus();
        }
      }

    } else if (!data.ok) {
      console.warn('[WebAudio] Transcription error:', data.error);
      if (data.stt_not_ready) {
        if (window.showToast) window.showToast('⏳ ' + (data.error || 'Modello STT non ancora pronto.'));
      } else if (data.privacy_blocked) {
        const icon = data.privacy_reason === 'incognito' ? '🕵️ ' : '🛡️ ';
        if (window.showToast) window.showToast(icon + (data.error || 'STT Cloud bloccato dalle impostazioni di privacy.'), 'warning');
      } else {
        if (window.showToast) window.showToast('❌ Errore trascrizione: ' + (data.error || 'sconosciuto'));
      }
    }
  } catch (err) {
    if (err && err.name === 'AbortError') {
      const msg = abortCtrl.signal.reason === 'timeout'
        ? '⏱️ Trascrizione scaduta (timeout).'
        : '⛔ Trascrizione annullata.';
      console.info('[WebAudio] Transcription aborted:', abortCtrl.signal.reason);
      if (window.showToast) window.showToast(msg, 'info');
    } else {
      console.error('[WebAudio] Network error during transcription:', err);
      if (window.showToast) window.showToast('❌ Errore di rete durante la trascrizione.');
    }
  } finally {
    clearTimeout(timeoutId);
    if (window._webptt_transcribeAbortController === abortCtrl) {
      window._webptt_transcribeAbortController = null;
    }
    if (window._webptt_setButtonState) window._webptt_setButtonState('idle');
    if (chatInput) {
      chatInput.placeholder = originalPlace;
      chatInput.disabled = false;
    }
    window._webptt_chatInputOriginalPlaceholder = null;
    if (window.updateStopAllBtn) window.updateStopAllBtn();
    if (window.HecosCompanionChat && typeof window.HecosCompanionChat.onUserMicReleased === 'function') {
      window.HecosCompanionChat.onUserMicReleased();
    }
  }
}
