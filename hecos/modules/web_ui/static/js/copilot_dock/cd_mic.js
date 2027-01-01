/**
 * cd_mic.js — Lightweight tap-to-toggle dictation button posting to /api/audio/transcribe.
 */
window.HecosCopilotMic = (function () {
  'use strict';

  let recorder = null;
  let stream = null;
  let chunks = [];
  let recording = false;

  function _setBtnState(isRec) {
    const btn = document.getElementById('hcd-mic-btn');
    if (!btn) return;
    btn.classList.toggle('is-listening', isRec);
    btn.innerHTML = isRec ? '<i class="fas fa-stop"></i>' : '<i class="fas fa-microphone"></i>';
    btn.title = isRec ? 'Click to stop & transcribe' : 'Click to dictate';
  }

  async function toggle(onTranscript) {
    if (recording && recorder) {
      try { recorder.stop(); } catch (_) {}
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      return;
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      chunks = [];
      recorder = new MediaRecorder(stream);
      recorder.ondataavailable = (e) => { if (e.data && e.data.size > 0) chunks.push(e.data); };
      recorder.onstop = async () => {
        recording = false;
        _setBtnState(false);
        const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' });
        chunks = [];
        if (stream) { stream.getTracks().forEach((t) => t.stop()); stream = null; }
        if (blob.size < 200) return;
        const fd = new FormData();
        fd.append('audio_file', blob, 'copilot.webm');
        try {
          const res = await fetch('/api/audio/transcribe', { method: 'POST', credentials: 'same-origin', body: fd });
          const data = await res.json();
          if (data && data.ok && data.text && typeof onTranscript === 'function') {
            onTranscript(String(data.text).trim());
          }
        } catch (_) {}
      };
      recorder.start();
      recording = true;
      _setBtnState(true);
    } catch (_) {
      recording = false;
      _setBtnState(false);
    }
  }

  function bindEvents(onTranscript) {
    const btn = document.getElementById('hcd-mic-btn');
    if (btn && !btn._hcdBound) {
      btn._hcdBound = true;
      btn.addEventListener('click', () => toggle(onTranscript));
    }
  }

  return { toggle, bindEvents };
})();
