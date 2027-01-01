/**
 * cd_voice.js — Per-context optional TTS voice output using the selected Global Preset.
 */
window.HecosCopilotVoice = (function () {
  'use strict';

  let enabled = false;
  let activeAudio = null;
  let activeEvt = null;
  let activeToken = 0;

  function _setStopBtn(visible) {
    const b = document.getElementById('hcd-stop-voice-btn');
    if (b) b.style.display = visible ? 'inline-flex' : 'none';
  }

  function updateUI() {
    const btn = document.getElementById('hcd-tts-toggle');
    if (!btn) return;
    btn.classList.toggle('is-active', enabled);
    btn.classList.toggle('is-muted', !enabled);
    btn.innerHTML = enabled
      ? '<i class="fas fa-volume-up"></i> Voice: ON'
      : '<i class="fas fa-volume-xmark"></i> Voice: OFF';
  }

  function setEnabled(val) {
    enabled = Boolean(val);
    updateUI();
    if (!enabled) stop();
  }

  function isEnabled() { return enabled; }

  function stop() {
    activeToken += 1;
    if (activeEvt) { try { activeEvt.close(); } catch (_) {} activeEvt = null; }
    if (activeAudio) { try { activeAudio.pause(); } catch (_) {} activeAudio = null; }
    _setStopBtn(false);
    try { fetch('/api/audio/speaking/stop', { method: 'POST' }).catch(() => {}); } catch (_) {}
  }

  function _cleanForSpeech(raw) {
    const body = window.HecosCopilotMarkdown ? window.HecosCopilotMarkdown.splitThinking(raw).body : String(raw || '');
    return body
      .replace(/```[\s\S]*?```/g, ' ')
      .replace(/`([^`]+)`/g, '$1')
      .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
      .replace(/https?:\/\/\S+/g, '')
      .replace(/\*{1,3}|_{1,3}|~{1,2}/g, '')
      .replace(/\s+/g, ' ')
      .trim();
  }

  async function speak(rawText, presetId) {
    const text = _cleanForSpeech(rawText);
    if (!text) return;
    stop();
    const tok = ++activeToken;
    _setStopBtn(true);
    try {
      const res = await fetch('/api/audio/test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({
          text,
          mode: 'web',
          bypass_cache: true,
          preset_id: presetId || window.HecosCopilotPresets?.getSelectedPresetId?.() || 'default',
        }),
      });
      const data = await res.json();
      if (tok !== activeToken || !res.ok || !data.ok || !data.job_id) {
        if (tok === activeToken) _setStopBtn(false);
        return;
      }
      const evt = new EventSource(`/api/audio/test/progress/${encodeURIComponent(data.job_id)}`);
      activeEvt = evt;
      evt.onmessage = (event) => {
        if (tok !== activeToken) { evt.close(); return; }
        try {
          const prog = JSON.parse(event.data);
          if (prog.status === 'error' || prog.status === 'not_found') {
            evt.close();
            if (activeEvt === evt) activeEvt = null;
            _setStopBtn(false);
            return;
          }
          if (prog.status === 'done') {
            evt.close();
            if (activeEvt === evt) activeEvt = null;
            const url = prog.audio_id ? `/api/audio?id=${encodeURIComponent(prog.audio_id)}` : `/api/audio?t=${Date.now()}`;
            const audio = new Audio(url);
            activeAudio = audio;
            audio.onended = () => { if (tok === activeToken) _setStopBtn(false); };
            audio.onerror = () => { if (tok === activeToken) _setStopBtn(false); };
            audio.play().catch(() => { if (tok === activeToken) _setStopBtn(false); });
          }
        } catch (_) {}
      };
      evt.onerror = () => {
        evt.close();
        if (activeEvt === evt) activeEvt = null;
        if (tok === activeToken) _setStopBtn(false);
      };
    } catch (_) {
      if (tok === activeToken) _setStopBtn(false);
    }
  }

  function bindEvents(onToggle) {
    const btn = document.getElementById('hcd-tts-toggle');
    if (btn && !btn._hcdBound) {
      btn._hcdBound = true;
      btn.addEventListener('click', () => {
        setEnabled(!enabled);
        if (typeof onToggle === 'function') onToggle(enabled);
      });
    }
    const stopBtn = document.getElementById('hcd-stop-voice-btn');
    if (stopBtn && !stopBtn._hcdBound) {
      stopBtn._hcdBound = true;
      stopBtn.addEventListener('click', stop);
    }
  }

  return { setEnabled, isEnabled, updateUI, speak, stop, bindEvents };
})();
