// chat_audio_player.js
// Handles Audio playback, TTS blobs, and iOS autoplay unlock logic

// --- Global TTS Player (Blessed for Autoplay) ---
const SILENT_WAV = "data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA";
window.HecosTTSPlayer = document.createElement('audio');
window.HecosTTSPlayer.controls = true;
window.HecosTTSPlayer.style.display = 'block';
window.HecosTTSPlayer.style.marginTop = '10px';

function _ensureHecosPlayerContainer() {
  let container = document.getElementById('hecos-player-container');
  if (!container && document.body) {
    container = document.createElement('div');
    container.id = 'hecos-player-container';
    container.style.display = 'none';
    document.body.appendChild(container);
    container.appendChild(window.HecosTTSPlayer);
  }
  return container;
}

function _initHecosAudioPlayerDom() {
  _ensureHecosPlayerContainer();

  // Prevent <audio> elements from trapping the ESC key inside browser Shadow DOM.
  // Instead of blurring unconditionally on focus (which breaks the three-dots menu),
  // we intercept the ESC key during the capture phase and blur the audio element, 
  // allowing the event to propagate normally to our other document-level listeners.
  if (!window._hecosAudioEscHooked) {
    window._hecosAudioEscHooked = true;
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && document.activeElement && document.activeElement.tagName === 'AUDIO') {
            document.activeElement.blur();
        }
    }, true);
  }
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', _initHecosAudioPlayerDom);
} else {
  _initHecosAudioPlayerDom();
}

// ── Output VU Meter Hook ──
function initOutVuMeter(audioElement) {
    if (!window.outAudioContext) {
        window.outAudioContext = new (window.AudioContext || window.webkitAudioContext)();
        window.outAnalyser = window.outAudioContext.createAnalyser();
        window.outAnalyser.fftSize = 256;
        window.outAnalyser.connect(window.outAudioContext.destination);
        window.outDataArray = new Uint8Array(window.outAnalyser.frequencyBinCount);
        
        function drawOutVu() {
            requestAnimationFrame(drawOutVu);
            if (!window.outAnalyser) return;
            const meter = document.getElementById('out-vu-meter');
            const pctText = document.getElementById('out-pct');
            if (!meter) return;
            
            window.outAnalyser.getByteFrequencyData(window.outDataArray);
            let sum = 0;
            for(let i=0; i<window.outDataArray.length; i++) sum += window.outDataArray[i];
            let avg = sum / window.outDataArray.length;
            let percent = Math.min(100, (avg / 64) * 100);
            meter.style.width = percent + '%';
            if (pctText) pctText.textContent = Math.round(percent) + '%';
        }
        drawOutVu();
    }
    
    if (window.outAudioContext.state === 'suspended') {
        window.outAudioContext.resume().catch(()=>{});
    }
    
    if (!audioElement.dataset.vuHooked) {
        audioElement.dataset.vuHooked = "true";
        try {
            const source = window.outAudioContext.createMediaElementSource(audioElement);
            source.connect(window.outAnalyser);
        } catch (e) {
            console.warn("[OutVu] Could not hook audio element:", e);
        }
    }
}

// Helper to unlock autoplay on mobile during user interaction (called from sendMessage/bindWebPTT)
window.unlockAudioContext = function() {
  if (window.HecosTTSPlayer.src !== SILENT_WAV && !window.HecosTTSPlayer.src.includes('blob:')) {
    window.HecosTTSPlayer.src = SILENT_WAV;
    window.HecosTTSPlayer.play().catch(e => { console.warn("[Audio] Silent unlock failed:", e); });
  }
  
  // Also unlock the VU meter AudioContexts if suspended
  if (window.micAudioContext && window.micAudioContext.state === 'suspended') {
      window.micAudioContext.resume().catch(e => { console.warn("[Audio] Mic unlock failed:", e); });
  }
  if (window.outAudioContext && window.outAudioContext.state === 'suspended') {
      window.outAudioContext.resume().catch(e => { console.warn("[Audio] Out unlock failed:", e); });
  }
};

function _resolveAudioMeta(bubble, meta = null) {
  const activeSid = window.chatHistoryState?.activeSessionId || null;
  const resolvedSid = (meta && meta.sessionId) || bubble?.dataset?.sessionId || activeSid || null;
  return {
    sessionId: resolvedSid,
    sessionTitle: (meta && meta.sessionTitle)
      || (window.HecosChatStatus?.resolveSessionTitle?.(resolvedSid))
      || '',
    personaName: (meta && meta.personaName)
      || bubble?.dataset?.personaTitle
      || (window.HecosChatStatus?.resolvePersonaName?.())
      || ''
  };
}

function _notifySpeakingStart(audioMeta) {
  if (!(audioMeta && audioMeta.isProactive) && typeof window.companionStopAudio === 'function') {
    try { window.companionStopAudio({ fromStopAll: true }); } catch (_) {}
  }
  if (window.HecosAudioBus) window.HecosAudioBus.claim('main_chat', audioMeta || {});
  if (window.HecosChatStatus && audioMeta && audioMeta.sessionId) {
    window.HecosChatStatus.setLocalState(audioMeta.sessionId, 'speaking', audioMeta);
  }
}

function _notifySpeakingEnd(audioMeta) {
  if (window.HecosChatStatus && audioMeta && audioMeta.sessionId) {
    if (typeof window.HecosChatStatus.isSessionStreaming === 'function' && window.HecosChatStatus.isSessionStreaming(audioMeta.sessionId)) {
      window.HecosChatStatus.setLocalState(audioMeta.sessionId, 'running', audioMeta);
    } else {
      window.HecosChatStatus.setLocalState(audioMeta.sessionId, 'idle', audioMeta);
    }
  }
}



function _wireStandardAudioHandlers(audioEl, audioMeta, { notifyServerStop = true, isSingleton = false } = {}) {
  audioEl._audioMeta = audioMeta;
  audioEl.onplay = () => {
    if (window.HecosCompanionChat && typeof window.HecosCompanionChat.markChatAudioStarting === 'function') {
      window.HecosCompanionChat.markChatAudioStarting(false);
    }
    if (window.HecosCompanionChat && typeof window.HecosCompanionChat.dequeueBubbleAudio === 'function') {
      const parentBubble = audioEl.closest ? audioEl.closest('.msg-bubble') : null;
      if (parentBubble) window.HecosCompanionChat.dequeueBubbleAudio(parentBubble);
    }
    _notifySpeakingStart(audioEl._audioMeta);
    window.currentAudio = audioEl;
    window.showStopVoiceBtn(true);
    if (typeof initOutVuMeter === 'function') initOutVuMeter(audioEl);
    try {
      fetch('/api/audio/speaking/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: (audioEl._audioMeta && audioEl._audioMeta.sessionId) || '',
          persona_name: (audioEl._audioMeta && audioEl._audioMeta.personaName) || '',
          source: (audioEl._audioMeta && audioEl._audioMeta.isProactive) ? 'companion' : (isSingleton ? 'chat' : 'chat_clip'),
        }),
      }).catch(() => {});
    } catch (_) {}
  };
  audioEl.onpause = () => {
    _notifySpeakingEnd(audioEl._audioMeta);
    window.showStopVoiceBtn(false);
    if (notifyServerStop) fetch('/api/audio/speaking/stop', { method: 'POST' }).catch(() => {});
  };
  audioEl.onended = () => {
    _notifySpeakingEnd(audioEl._audioMeta);
    window.showStopVoiceBtn(false);
    if (notifyServerStop) fetch('/api/audio/speaking/stop', { method: 'POST' }).catch(() => {});
    if (window.HecosCompanionChat && typeof window.HecosCompanionChat.onAudioTrackEnded === 'function') {
      window.HecosCompanionChat.onAudioTrackEnded();
    }
  };
  audioEl.onerror = () => {
    console.error("[Audio] Player error:", audioEl.error ? audioEl.error.code : 'unknown');
    if (isSingleton && window.currentAudio === audioEl) window.currentAudio = null;
    _notifySpeakingEnd(audioEl._audioMeta);
    window.showStopVoiceBtn(false);
    if (notifyServerStop) fetch('/api/audio/speaking/stop', { method: 'POST' }).catch(() => {});
    if (window.HecosCompanionChat && typeof window.HecosCompanionChat.onAudioTrackEnded === 'function') {
      window.HecosCompanionChat.onAudioTrackEnded();
    }
  };
}

async function tryLoadAudio(bubble, autoplay = true, forceUrl = null, meta = null) {
  if (!bubble) return;
  const audioMeta = _resolveAudioMeta(bubble, meta);

  // Prefer the persistent audio_id stored on the bubble (survives page refresh)
  const audioId = bubble.dataset?.audioId || null;
  const url = forceUrl ? forceUrl : (audioId
    ? `/api/audio?id=${encodeURIComponent(audioId)}`
    : `/api/audio?t=${Date.now()}`);

  // Prevent duplicate load calls on the same bubble for the same audio
  if (audioId && bubble.dataset.audioLoaded === audioId && bubble.querySelector('audio')) {
    console.log("[Audio] Audio already loaded for bubble:", audioId);
    return;
  }

  console.log("[Audio] Attempting to load audio from:", url, "autoplay:", autoplay);
  
  // Remove existing audio badges and any rogue audio elements to guarantee a single player
  const existingBadges = bubble.querySelectorAll('.audio-badge');
  existingBadges.forEach(b => {
    if (typeof b._detachAudioEvents === 'function') b._detachAudioEvents();
    b.remove();
  });
  bubble.querySelectorAll('audio').forEach(a => {
    if (a !== window.HecosTTSPlayer) a.remove();
  });

  const badge = document.createElement('div');
  badge.className = 'audio-badge';
  
  // Under HTTPS, sometimes the browser blocks direct src assignment for self-signed
  // Fetch it as a blob to prevent CORS/SSL playback issues
  let blob = null;
  let blobUrl = "";
  try {
    const response = await fetch(url);
    if (!response.ok) throw new Error(`HTTP Error ${response.status}`);
    blob = await response.blob();
    blobUrl = URL.createObjectURL(blob);
    console.log("[Audio] Blob created successfully for:", audioId || 'live');
  } catch (e) {
    if (meta && meta.silentOnError) {
      console.debug("[Audio] Clip unavailable on restore (pruned/expired):", url);
      return;
    }
    console.error("[Audio] Fetch failed (possibly SSL/CORS):", e);
    badge.innerHTML = `<i class="fas fa-exclamation-triangle"></i> ${_audioTr('chat_audio_error_retry', 'Audio Error (Click to retry)')}`;
    badge.style.cursor = 'pointer';
    badge.onclick = () => tryLoadAudio(bubble, autoplay, forceUrl, meta);
    bubble.appendChild(badge);
    return;
  }

  if (autoplay && window.HecosCompanionChat && typeof window.HecosCompanionChat.markChatAudioStarting === 'function') {
    window.HecosCompanionChat.markChatAudioStarting(true);
  }
  const wfData = await _extractAudioWaveform(blob, 110);

  if (audioId) {
    bubble.dataset.audioLoaded = audioId;
  }

  // If this is a historical message (no autoplay), we don't need the global singleton player.
  if (!autoplay) {
    const historicalPlayer = document.createElement('audio');
    historicalPlayer.src = blobUrl;
    if (window.globalTTSVolume !== undefined) {
      historicalPlayer.volume = window.globalTTSVolume;
    }
    _wireStandardAudioHandlers(historicalPlayer, audioMeta, { notifyServerStop: true, isSingleton: false });
    _attachProWaveformPlayer(badge, historicalPlayer, {
      blobUrl,
      peaks: wfData.peaks,
      decodedDuration: wfData.duration,
      audioId,
    });
    bubble.appendChild(badge);
    return;
  }

  // ── Live Audio (Autoplay = true) ──
  // If the user switched to another chat while audio finished synthesizing, the target bubble
  // is detached from document.body: keep HecosTTSPlayer inside #hecos-player-container in the DOM
  // so Chromium keeps playing cleanly and Origin Pill / LEDs show which chat is speaking.
  const isBubbleInDom = document.body.contains(bubble);
  const oldParent = window.HecosTTSPlayer.parentNode;
  const isAttachedToAnotherBubble = oldParent &&
                                   document.body.contains(window.HecosTTSPlayer) &&
                                   oldParent.id !== 'hecos-player-container' &&
                                   !bubble.contains(window.HecosTTSPlayer);

  if (isAttachedToAnotherBubble) {
    const oldSrc = window.HecosTTSPlayer.src;
    const oldMeta = window.HecosTTSPlayer._audioMeta || null;
    if (typeof oldParent._detachAudioEvents === 'function') {
      oldParent._detachAudioEvents();
    }
    if (oldSrc && !oldSrc.startsWith('data:')) {
      const clone = document.createElement('audio');
      clone.src = oldSrc;
      if (window.globalTTSVolume !== undefined) {
        clone.volume = window.globalTTSVolume;
      }
      _wireStandardAudioHandlers(clone, oldMeta, { notifyServerStop: true, isSingleton: false });
      if (typeof oldParent._rebindAudio === 'function') {
        oldParent.replaceChild(clone, window.HecosTTSPlayer);
        oldParent._rebindAudio(clone);
      } else {
        clone.controls = true;
        clone.style.display = 'block';
        clone.style.marginTop = '10px';
        oldParent.replaceChild(clone, window.HecosTTSPlayer);
      }
    } else {
      oldParent.removeChild(window.HecosTTSPlayer);
    }
  } else if (isBubbleInDom && oldParent && oldParent !== badge) {
    if (typeof oldParent._detachAudioEvents === 'function') {
      oldParent._detachAudioEvents();
    }
    oldParent.removeChild(window.HecosTTSPlayer);
  }

  window.HecosTTSPlayer.oncanplaythrough = null;
  _wireStandardAudioHandlers(window.HecosTTSPlayer, audioMeta, { notifyServerStop: true, isSingleton: true });
  let _autoplayStarted = false;
  const _triggerLiveAutoplay = () => {
    if (_autoplayStarted) return;
    _autoplayStarted = true;
    window.HecosTTSPlayer.oncanplaythrough = null;
    console.log("[Audio] Can play through, attempting autoplay...");
    _notifySpeakingStart(window.HecosTTSPlayer._audioMeta);
    window.HecosTTSPlayer.play().then(() => {
      console.log("[Audio] Autoplay success");
    }).catch(err => {
      console.warn("[Audio] Autoplay blocked by browser. User must click play.", err);
      _notifySpeakingEnd(window.HecosTTSPlayer._audioMeta);
      if (!badge.querySelector('.hwf-hint')) {
        const hint = document.createElement('span');
        hint.className = 'hwf-hint';
        hint.textContent = _audioTr('chat_audio_autoplay_blocked', '👆 Click Play to listen (Browser Autoplay Blocked)');
        badge.appendChild(hint);
      }
    });
  };
  if (isBubbleInDom) {
    _attachProWaveformPlayer(badge, window.HecosTTSPlayer, {
      blobUrl,
      peaks: wfData.peaks,
      decodedDuration: wfData.duration,
      audioId,
    });
    bubble.appendChild(badge);
  } else {
    const hostContainer = _ensureHecosPlayerContainer() || document.body;
    if (window.HecosTTSPlayer.parentNode !== hostContainer) {
      hostContainer.appendChild(window.HecosTTSPlayer);
    }
  }

  window.HecosTTSPlayer.oncanplaythrough = _triggerLiveAutoplay;
  window.HecosTTSPlayer.src = blobUrl;
  if (window.globalTTSVolume !== undefined) {
    window.HecosTTSPlayer.volume = window.globalTTSVolume;
  }
  window.currentAudio = window.HecosTTSPlayer;

  if (window.HecosTTSPlayer.readyState >= 3) {
    _triggerLiveAutoplay();
  }
}

// ── Audio Ready Handler (Single File) ──
function handleAudioReady(bubble, finalAudioId, meta = null) {
  if (!bubble || !finalAudioId) return;
  console.log("[Audio] Single consolidated audio ready:", finalAudioId);
  bubble.dataset.audioId = finalAudioId;
  tryLoadAudio(bubble, true, null, meta);
}

// ── Deprecated progressive chunk stub ──
function handleAudioChunk(bubble, ev) {
  // Ignored: audio is consolidated into a single WAV file before playback
  console.log("[Audio] Chunk progress:", (ev.chunk_index || 0) + 1, "/", ev.total_chunks);
}

function showStopVoiceBtn(visible) {
  const effectiveVisible = Boolean(
    visible
    || (typeof window.companionIsAudioPlaying === 'function' && window.companionIsAudioPlaying())
    || (window.HecosChatStatus && typeof window.HecosChatStatus.isBackendSpeaking === 'function' && window.HecosChatStatus.isBackendSpeaking())
  );
  const btn1 = document.getElementById('sidebar-stop-voice-btn');
  const btn2 = document.getElementById('topbar-stop-voice-btn');
  const display = effectiveVisible ? 'inline-flex' : 'none';
  if (btn1) btn1.style.display = display;
  if (btn2) btn2.style.display = display;
  if (window.updateStopAllBtn) window.updateStopAllBtn();
}

function _stopLocalChatAudioOnly() {
  if (window.HecosTTSPlayer) {
    try { window.HecosTTSPlayer.pause(); } catch(e) {}
    window.HecosTTSPlayer._audioMeta = null;
  }
  if (window.currentAudio) {
    try { window.currentAudio.pause(); } catch(e) {}
    window.currentAudio = null;
  }
  if (window.HecosChatStatus && typeof window.HecosChatStatus.clearSpeakingLocal === 'function') {
    window.HecosChatStatus.clearSpeakingLocal();
  }
  if (window._lastAiBubble) {
    window._lastAiBubble._audioChunks = [];
    window._lastAiBubble._isCurrentlyPlaying = false;
    window._lastAiBubble._chunksFinished = true;
  }
  if (typeof window.companionStopAudio === 'function') {
    try { window.companionStopAudio({ fromBus: true }); } catch (_) {}
  }
  window.showStopVoiceBtn(false);
}

if (window.HecosAudioBus) {
  window.HecosAudioBus.onClaim((msg) => {
    // Never let a background Proactive/system message cut off an active user-initiated Chat TTS reply (e.g. /status)
    const owner = msg && msg.owner;
    const chatPlaying = (window.currentAudio && !window.currentAudio.paused && !window.currentAudio.ended)
      || (window.HecosTTSPlayer && !window.HecosTTSPlayer.paused && !window.HecosTTSPlayer.ended);
    if (owner === 'companion_chat' && chatPlaying) {
      console.log("[Audio] Ignoring companion_chat claim while Main Chat TTS is actively playing.");
      return;
    }
    console.log(`[Audio] Remote tab (${owner}) claimed audio — pausing Main Chat player.`);
    _stopLocalChatAudioOnly();
  });
  window.HecosAudioBus.onStopAll(() => {
    console.log("[Audio] Remote Stop All received — stopping Main Chat player.");
    _stopLocalChatAudioOnly();
  });
}

window.stopVoice = function(engine = null) {
  _stopLocalChatAudioOnly();
  if (window.HecosAudioBus) window.HecosAudioBus.stopAll('main_chat');
  fetch('/api/audio/speaking/stop', { method: 'POST' }).catch(() => {});
  fetch('/api/audio/stop', { method: 'POST' }).catch(() => {});
};

// Global Exports
window.tryLoadAudio = tryLoadAudio;
window.handleAudioChunk = handleAudioChunk;
window.handleAudioReady = handleAudioReady;
window.showStopVoiceBtn = showStopVoiceBtn;
