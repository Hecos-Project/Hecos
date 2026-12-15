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
  if (typeof window.companionStopAudio === 'function') {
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

// ── Pro Waveform Extraction & HiDPI Renderer ──
const _HwfSpeedSteps = [1, 1.25, 1.5, 2, 0.85];
let _hwfDecodeCtx = null;

function _getWaveformDecodeCtx() {
  if (!_hwfDecodeCtx) {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (AudioCtx) _hwfDecodeCtx = new AudioCtx();
  }
  return _hwfDecodeCtx;
}

function _fallbackSpeechPeaks(bins = 110) {
  const out = [];
  for (let i = 0; i < bins; i++) {
    const t = i / bins;
    const phraseEnv = 0.45 + 0.55 * Math.abs(Math.sin(t * Math.PI * 5.3 + 0.4));
    const syllable = 0.35 + 0.65 * Math.abs(Math.sin(i * 1.73) * Math.cos(i * 0.61));
    out.push(Math.max(0.12, Math.min(1, phraseEnv * syllable)));
  }
  return out;
}

async function _extractAudioWaveform(blob, bins = 110) {
  try {
    const ctx = _getWaveformDecodeCtx();
    if (!ctx || !blob || typeof blob.arrayBuffer !== 'function') {
      return { peaks: _fallbackSpeechPeaks(bins), duration: 0 };
    }
    const arrBuf = await blob.arrayBuffer();
    const audioBuf = await ctx.decodeAudioData(arrBuf);
    const chData = audioBuf.getChannelData(0);
    const len = chData.length;
    if (!len) return { peaks: _fallbackSpeechPeaks(bins), duration: audioBuf.duration || 0 };

    const blockSize = Math.max(1, Math.floor(len / bins));
    const raw = new Float32Array(bins);
    let maxPeak = 0.0001;
    for (let i = 0; i < bins; i++) {
      const start = i * blockSize;
      const end = Math.min(len, start + blockSize);
      let sumSq = 0;
      let localMax = 0;
      for (let j = start; j < end; j++) {
        const v = Math.abs(chData[j]);
        sumSq += v * v;
        if (v > localMax) localMax = v;
      }
      const rms = Math.sqrt(sumSq / Math.max(1, end - start));
      // Blend RMS + peak for crisp vocal transients without losing body
      const blended = rms * 0.65 + localMax * 0.35;
      raw[i] = blended;
      if (blended > maxPeak) maxPeak = blended;
    }
    const peaks = Array.from(raw, (v) => {
      const norm = Math.pow(v / maxPeak, 0.82);
      return Math.max(0.1, Math.min(1, norm));
    });
    return { peaks, duration: audioBuf.duration || 0 };
  } catch (e) {
    console.debug("[Audio] Waveform PCM decode fallback:", e);
    return { peaks: _fallbackSpeechPeaks(bins), duration: 0 };
  }
}

function _audioTr(key, fallback) {
  if (window.I18N && window.I18N[key]) return window.I18N[key];
  if (typeof window.t === 'function') {
    const val = window.t(key);
    if (val && val !== key) return val;
  }
  return fallback;
}

function _formatAudioTime(sec) {
  if (!Number.isFinite(sec) || sec < 0) return '0:00';
  const total = Math.floor(sec);
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`;
}

function _attachProWaveformPlayer(badge, initialAudioEl, { blobUrl, peaks, decodedDuration, audioId }) {
  badge.innerHTML = '';

  const row = document.createElement('div');
  row.className = 'hwf-row';

  const playBtn = document.createElement('button');
  playBtn.type = 'button';
  playBtn.className = 'hwf-play-btn';
  playBtn.title = _audioTr('chat_audio_play_pause', 'Play / Pause');
  playBtn.innerHTML = '<i class="fas fa-play" style="margin-left:1px;"></i>';

  const waveWrap = document.createElement('div');
  waveWrap.className = 'hwf-wave-wrap';
  const canvas = document.createElement('canvas');
  canvas.className = 'hwf-canvas';
  const hoverTip = document.createElement('span');
  hoverTip.className = 'hwf-hover-tip';
  waveWrap.appendChild(canvas);
  waveWrap.appendChild(hoverTip);

  const metaBox = document.createElement('div');
  metaBox.className = 'hwf-meta';

  const timeEl = document.createElement('span');
  timeEl.className = 'hwf-time';
  timeEl.textContent = `0:00 / ${_formatAudioTime(decodedDuration || 0)}`;

  const speedBtn = document.createElement('button');
  speedBtn.type = 'button';
  speedBtn.className = 'hwf-chip-btn';
  speedBtn.title = _audioTr('chat_audio_speed_tip', 'Playback speed');
  speedBtn.textContent = '1x';

  const dlBtn = document.createElement('a');
  dlBtn.className = 'hwf-chip-btn';
  dlBtn.href = blobUrl;
  dlBtn.download = `${audioId ? `hecos_${audioId}` : 'hecos_voice'}.wav`;
  dlBtn.title = _audioTr('chat_audio_download_tip', 'Download audio (.wav)');
  dlBtn.innerHTML = '<i class="fas fa-download"></i>';

  metaBox.appendChild(timeEl);
  metaBox.appendChild(speedBtn);
  metaBox.appendChild(dlBtn);

  row.appendChild(playBtn);
  row.appendChild(waveWrap);
  row.appendChild(metaBox);
  badge.appendChild(row);

  let currentAudio = null;
  let hoverRatio = null;
  let speedIdx = 0;
  let rafId = null;
  let isScrubbing = false;
  let lastRenderedPlaying = null;
  const barPeaks = Array.isArray(peaks) && peaks.length ? peaks : _fallbackSpeechPeaks(110);

  function _getDuration() {
    const d = currentAudio ? currentAudio.duration : 0;
    if (Number.isFinite(d) && d > 0) return d;
    return decodedDuration || 0;
  }

  function _resolveColors() {
    const cs = getComputedStyle(badge);
    const accent = cs.getPropertyValue('--accent').trim() || '#6c8cff';
    const accent2 = cs.getPropertyValue('--accent2').trim() || '#a78bfa';
    const accentRgb = cs.getPropertyValue('--accent-rgb').trim() || '108, 140, 255';
    return { accent, accent2, accentRgb };
  }

  function _drawWaveform() {
    const w = waveWrap.clientWidth || 180;
    const h = 32;
    const dpr = Math.min(2.5, window.devicePixelRatio || 1);
    const targetW = Math.max(1, Math.round(w * dpr));
    const targetH = Math.round(h * dpr);
    if (canvas.width !== targetW || canvas.height !== targetH) {
      canvas.width = targetW;
      canvas.height = targetH;
    }
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    const { accent, accent2, accentRgb } = _resolveColors();
    const grad = ctx.createLinearGradient(0, 0, w, 0);
    grad.addColorStop(0, accent);
    grad.addColorStop(1, accent2);

    // Ultra-fine DAW-like ticks: ~1.5px tick + ~1.5px gap (3px pitch => ~70-120 bars)
    const pitch = 3;
    const barW = 1.6;
    const count = Math.max(24, Math.floor((w + 1.4) / pitch));
    const dur = _getDuration();
    const cur = currentAudio ? (currentAudio.currentTime || 0) : 0;
    const progressRatio = dur > 0 ? Math.max(0, Math.min(1, cur / dur)) : 0;
    const isPlaying = Boolean(currentAudio && !currentAudio.paused && !currentAudio.ended);

    const midY = h / 2;
    const maxHalfH = (h - 6) / 2;

    for (let i = 0; i < count; i++) {
      const samplePos = (i / Math.max(1, count - 1)) * (barPeaks.length - 1);
      const idx0 = Math.floor(samplePos);
      const idx1 = Math.min(barPeaks.length - 1, idx0 + 1);
      const frac = samplePos - idx0;
      const amp = barPeaks[idx0] * (1 - frac) + barPeaks[idx1] * frac;

      const x = i * pitch;
      const barRatio = i / Math.max(1, count - 1);
      const halfH = Math.max(2, amp * maxHalfH);

      if (barRatio <= progressRatio && (progressRatio > 0 || isPlaying)) {
        ctx.fillStyle = grad;
      } else if (hoverRatio !== null && barRatio <= hoverRatio) {
        ctx.fillStyle = `rgba(${accentRgb}, 0.58)`;
      } else {
        ctx.fillStyle = `rgba(${accentRgb}, 0.24)`;
      }

      const topY = midY - halfH;
      const rectH = halfH * 2;
      if (ctx.roundRect) {
        ctx.beginPath();
        ctx.roundRect(x, topY, barW, rectH, 1);
        ctx.fill();
      } else {
        ctx.fillRect(x, topY, barW, rectH);
      }
    }

    // Crisp playhead marker when active or scrubbed
    if (progressRatio > 0 && progressRatio < 1) {
      const px = Math.round(progressRatio * w) + 0.5;
      ctx.save();
      ctx.strokeStyle = accent;
      ctx.lineWidth = 1.4;
      ctx.shadowColor = `rgba(${accentRgb}, 0.85)`;
      ctx.shadowBlur = 5;
      ctx.beginPath();
      ctx.moveTo(px, 2);
      ctx.lineTo(px, h - 2);
      ctx.stroke();
      ctx.restore();
    }
  }

  function _syncUI() {
    const dur = _getDuration();
    const cur = currentAudio ? (currentAudio.currentTime || 0) : 0;
    const isPlaying = Boolean(currentAudio && !currentAudio.paused && !currentAudio.ended);
    // Only mutate play/pause button DOM when state actually changes; replacing innerHTML every
    // 16ms RAF tick detaches the <i> target mid-click and prevents mouse pause in Chromium.
    if (lastRenderedPlaying !== isPlaying) {
      lastRenderedPlaying = isPlaying;
      badge.classList.toggle('is-playing', isPlaying);
      playBtn.setAttribute('aria-pressed', isPlaying ? 'true' : 'false');
      playBtn.innerHTML = isPlaying
        ? '<i class="fas fa-pause"></i>'
        : '<i class="fas fa-play" style="margin-left:1px;"></i>';
    }
    timeEl.textContent = `${_formatAudioTime(cur)} / ${_formatAudioTime(dur)}`;
    if (isPlaying) {
      const existingHint = badge.querySelector('.hwf-hint');
      if (existingHint) existingHint.remove();
    }
    _drawWaveform();
  }

  function _startRaf() {
    if (rafId) return;
    const tick = () => {
      if (!currentAudio || currentAudio.paused || currentAudio.ended || !document.body.contains(badge)) {
        rafId = null;
        _syncUI();
        return;
      }
      _syncUI();
      rafId = requestAnimationFrame(tick);
    };
    rafId = requestAnimationFrame(tick);
  }

  function _stopRaf() {
    if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
    _syncUI();
  }

  function _seekFromPointer(clientX) {
    if (!currentAudio) return;
    const rect = waveWrap.getBoundingClientRect();
    if (!rect.width) return;
    const ratio = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
    const dur = _getDuration();
    if (dur > 0) {
      currentAudio.currentTime = ratio * dur;
      _syncUI();
    }
  }

  waveWrap.addEventListener('pointerdown', (e) => {
    isScrubbing = true;
    waveWrap.setPointerCapture?.(e.pointerId);
    _seekFromPointer(e.clientX);
  });
  waveWrap.addEventListener('pointermove', (e) => {
    const rect = waveWrap.getBoundingClientRect();
    if (!rect.width) return;
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    hoverRatio = ratio;
    const dur = _getDuration();
    if (dur > 0) {
      hoverTip.textContent = _formatAudioTime(ratio * dur);
      hoverTip.style.left = `${Math.max(16, Math.min(rect.width - 16, e.clientX - rect.left))}px`;
      hoverTip.style.opacity = '1';
    }
    if (isScrubbing) {
      _seekFromPointer(e.clientX);
    } else if (!currentAudio || currentAudio.paused) {
      _drawWaveform();
    }
  });
  const _endScrub = () => { isScrubbing = false; };
  waveWrap.addEventListener('pointerup', _endScrub);
  waveWrap.addEventListener('pointercancel', _endScrub);
  waveWrap.addEventListener('pointerleave', () => {
    isScrubbing = false;
    hoverRatio = null;
    hoverTip.style.opacity = '0';
    if (!currentAudio || currentAudio.paused) _drawWaveform();
  });

  playBtn.onclick = () => {
    if (!currentAudio) return;
    if (currentAudio.paused || currentAudio.ended) {
      // Silence any other active browser/companion/backend TTS before playing this clip
      if (window.currentAudio && window.currentAudio !== currentAudio) {
        try { window.currentAudio.pause(); } catch (_) {}
      }
      if (typeof window.companionStopAudio === 'function') {
        try { window.companionStopAudio({ fromStopAll: true }); } catch (_) {}
      }
      if (window.HecosChatStatus?.isBackendSpeaking?.() && (!window.currentAudio || window.currentAudio.paused)) {
        try { fetch('/api/audio/stop', { method: 'POST' }).catch(() => {}); } catch (_) {}
        try { window.HecosChatStatus.syncBackendSpeaking(false); } catch (_) {}
      }
      if (currentAudio.ended) {
        try { currentAudio.currentTime = 0; } catch (_) {}
      }
      currentAudio.playbackRate = _HwfSpeedSteps[speedIdx];
      currentAudio.play().catch((err) => console.warn("[Audio] Manual play failed:", err));
    } else {
      try { currentAudio.pause(); } catch (_) {}
      if (typeof window.companionStopAudio === 'function') {
        try { window.companionStopAudio({ fromStopAll: true }); } catch (_) {}
      }
      if (window.HecosAudioBus && typeof window.HecosAudioBus.stopAll === 'function') {
        try { window.HecosAudioBus.stopAll('user_pause_btn'); } catch (_) {}
      }
      try { fetch('/api/audio/stop', { method: 'POST' }).catch(() => {}); } catch (_) {}
      if (window.HecosChatStatus?.syncBackendSpeaking) {
        window.HecosChatStatus.syncBackendSpeaking(false);
      }
      _notifySpeakingEnd(currentAudio._audioMeta);
      window.showStopVoiceBtn(false);
      _syncUI();
    }
  };

  speedBtn.onclick = () => {
    speedIdx = (speedIdx + 1) % _HwfSpeedSteps.length;
    const rate = _HwfSpeedSteps[speedIdx];
    speedBtn.textContent = `${rate}x`;
    if (currentAudio) currentAudio.playbackRate = rate;
  };

  if (typeof ResizeObserver !== 'undefined') {
    const ro = new ResizeObserver(() => _drawWaveform());
    ro.observe(waveWrap);
  }

  let _boundCleanup = null;
  function bindAudioElement(audioEl) {
    if (_boundCleanup) {
      _boundCleanup();
      _boundCleanup = null;
    }
    currentAudio = audioEl;
    if (!audioEl) return;

    audioEl.controls = false;
    audioEl.classList.add('hecos-hidden-audio');
    if (audioEl.parentNode !== badge) {
      badge.appendChild(audioEl);
    }
    audioEl.playbackRate = _HwfSpeedSteps[speedIdx];

    const onPlay = () => _startRaf();
    const onStop = () => _stopRaf();
    const onMeta = () => _syncUI();
    audioEl.addEventListener('play', onPlay);
    audioEl.addEventListener('playing', onPlay);
    audioEl.addEventListener('pause', onStop);
    audioEl.addEventListener('ended', onStop);
    audioEl.addEventListener('error', onStop);
    audioEl.addEventListener('loadedmetadata', onMeta);
    audioEl.addEventListener('durationchange', onMeta);
    audioEl.addEventListener('timeupdate', onMeta);

    _boundCleanup = () => {
      audioEl.removeEventListener('play', onPlay);
      audioEl.removeEventListener('playing', onPlay);
      audioEl.removeEventListener('pause', onStop);
      audioEl.removeEventListener('ended', onStop);
      audioEl.removeEventListener('error', onStop);
      audioEl.removeEventListener('loadedmetadata', onMeta);
      audioEl.removeEventListener('durationchange', onMeta);
      audioEl.removeEventListener('timeupdate', onMeta);
    };
    _syncUI();
    if (!audioEl.paused && !audioEl.ended) _startRaf();
  }

  badge._rebindAudio = bindAudioElement;
  badge._detachAudioEvents = () => {
    if (_boundCleanup) {
      _boundCleanup();
      _boundCleanup = null;
    }
    _stopRaf();
  };

  bindAudioElement(initialAudioEl);
}

function _wireStandardAudioHandlers(audioEl, audioMeta, { notifyServerStop = true, isSingleton = false } = {}) {
  audioEl._audioMeta = audioMeta;
  audioEl.onplay = () => {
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
          source: isSingleton ? 'chat' : 'chat_clip',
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
  };
  audioEl.onerror = () => {
    console.error("[Audio] Player error:", audioEl.error ? audioEl.error.code : 'unknown');
    if (isSingleton && window.currentAudio === audioEl) window.currentAudio = null;
    _notifySpeakingEnd(audioEl._audioMeta);
    window.showStopVoiceBtn(false);
    if (notifyServerStop) fetch('/api/audio/speaking/stop', { method: 'POST' }).catch(() => {});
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
    console.log(`[Audio] Remote tab (${msg.owner}) claimed audio — pausing Main Chat player.`);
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
