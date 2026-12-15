/**
 * vision_controls.js
 * Sidebar quick toggle, topbar status pill, SSE sync, and optional automatic
 * Browser Webcam Relay for Hecos Continuous Live Vision.
 */
(function () {
  'use strict';
  if (window._hecosVisionControlsLoaded) return;
  window._hecosVisionControlsLoaded = true;

  const PROFILE_ORDER = ['quiet', 'balanced', 'live'];
  const PROFILE_SHORT = { quiet: 'QUIET', balanced: 'BAL', live: 'LIVE' };
  const PROFILE_TITLE = {
    quiet: 'Quiet (low cadence, minimal commentary)',
    balanced: 'Balanced (natural companion reactions)',
    live: 'Live (fast spontaneous commentary)',
  };

  let _state = {
    enabled: false,
    active: false,
    shutter_open: false,
    incognito_active: false,
    reactivity_profile: 'balanced',
    vlm_mode: 'local_ollama',
    watched_cameras: [],
    needs_browser_relay: false,
    last_observation: '',
    last_error: '',
  };

  let _relayStream = null;
  let _relayTimer = null;
  let _relayVideo = null;

  function _hasActiveExternalBrowserFeed() {
    const wfVid = document.getElementById('webcam-feed-video');
    return Boolean(wfVid && wfVid.srcObject && wfVid.readyState >= 2);
  }

  async function _startSilentBrowserRelay() {
    if (_relayStream || _hasActiveExternalBrowserFeed()) return;
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return;
    try {
      _relayStream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 1280 }, height: { ideal: 720 } },
      });
      if (!_relayVideo) {
        _relayVideo = document.createElement('video');
        _relayVideo.muted = true;
        _relayVideo.playsInline = true;
        _relayVideo.style.display = 'none';
        document.body.appendChild(_relayVideo);
      }
      _relayVideo.srcObject = _relayStream;
      await _relayVideo.play().catch(() => {});

      const pushFrame = async () => {
        if (!_state.active || !_relayVideo || _relayVideo.readyState < 2) return;
        try {
          const canvas = document.createElement('canvas');
          const vw = _relayVideo.videoWidth || 640;
          const vh = _relayVideo.videoHeight || 480;
          const scale = Math.min(1, 960 / Math.max(vw, vh));
          canvas.width = Math.max(160, Math.round(vw * scale));
          canvas.height = Math.max(120, Math.round(vh * scale));
          canvas.getContext('2d').drawImage(_relayVideo, 0, 0, canvas.width, canvas.height);
          const b64 = canvas.toDataURL('image/jpeg', 0.82);
          await fetch('/api/ext/vision_core/frame-relay', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ image_b64: b64, source_label: 'Chat Live Vision' }),
          });
        } catch (_) {}
      };
      setTimeout(pushFrame, 300);
      _relayTimer = setInterval(pushFrame, 2500);
    } catch (err) {
      console.warn('[VisionControls] Browser camera relay unavailable:', err);
    }
  }

  function _stopSilentBrowserRelay() {
    if (_relayTimer) {
      clearInterval(_relayTimer);
      _relayTimer = null;
    }
    if (_relayStream) {
      try {
        _relayStream.getTracks().forEach((t) => t.stop());
      } catch (_) {}
      _relayStream = null;
    }
    if (_relayVideo) {
      _relayVideo.srcObject = null;
    }
  }

  function _ensureTopbarPill() {
    let pill = document.getElementById('tb-vision-pill');
    if (pill) return pill;
    const anchor = document.getElementById('tb-companion-pill') || document.getElementById('tb-tool-mode-chip') || document.getElementById('model-badge');
    if (!anchor || !anchor.parentNode) return null;

    pill = document.createElement('div');
    pill.id = 'tb-vision-pill';
    pill.className = 'tool-mode-chip tool-mode-disabled';
    pill.style.cursor = 'pointer';
    pill.setAttribute('role', 'button');
    pill.setAttribute('tabindex', '0');
    pill.innerHTML = '<i class="fas fa-eye-slash" id="tb-vision-icon"></i> <span id="tb-vision-lbl">Vision: OFF</span>';
    pill.addEventListener('click', () => {
      if (typeof window.toggleLiveVision === 'function') window.toggleLiveVision();
    });
    pill.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        if (typeof window.toggleLiveVision === 'function') window.toggleLiveVision();
      }
    });
    anchor.parentNode.insertBefore(pill, anchor.nextSibling);
    return pill;
  }

  function _applyLiveVisionState(nextState) {
    if (nextState && typeof nextState === 'object') {
      _state = { ..._state, ...nextState };
    }
    const on = Boolean(_state.active || (_state.enabled && _state.shutter_open && !_state.incognito_active));
    const prof = PROFILE_ORDER.includes(_state.reactivity_profile) ? _state.reactivity_profile : 'balanced';

    const btn = document.getElementById('vision-btn');
    const icon = document.getElementById('vision-icon');
    const lbl = document.getElementById('vision-label');
    if (btn) {
      btn.className = 'audio-toggle-btn ' + (on ? 'on' : 'off');
      btn.title = _state.incognito_active
        ? 'Live Vision suspended in Incognito Mode'
        : (on
            ? `Continuous Live Vision ACTIVE (${prof}) · Click or Alt+V to stop`
            : 'Continuous Live Vision OFF · Click or Alt+V to let Hecos see live cameras');
    }
    if (icon) icon.className = on ? 'fas fa-eye' : 'fas fa-eye-slash';
    if (lbl) lbl.textContent = on ? 'VISION: ON' : 'VISION: OFF';

    const pBtn = document.getElementById('vision-profile-btn');
    const pLbl = document.getElementById('vision-profile-label');
    if (pLbl) pLbl.textContent = PROFILE_SHORT[prof] || 'BAL';
    if (pBtn) {
      pBtn.className = 'audio-toggle-btn ' + (on ? 'on' : '');
      pBtn.title = `Reactivity: ${PROFILE_TITLE[prof] || prof} (click to cycle)`;
    }

    const pill = _ensureTopbarPill();
    if (pill) {
      const pIcon = document.getElementById('tb-vision-icon');
      const pTxt = document.getElementById('tb-vision-lbl');
      pill.classList.remove('tool-mode-native', 'tool-mode-direct', 'tool-mode-disabled');
      if (_state.incognito_active) {
        pill.classList.add('tool-mode-disabled');
        if (pIcon) pIcon.className = 'fas fa-user-secret';
        if (pTxt) pTxt.textContent = 'Vision: Incognito';
        pill.title = 'Continuous Live Vision paused in Incognito mode';
      } else if (on) {
        pill.classList.add(_state.vlm_mode === 'cloud_unlocked' ? 'tool-mode-direct' : 'tool-mode-native');
        if (pIcon) pIcon.className = 'fas fa-eye';
        const camCount = Array.isArray(_state.watched_cameras) ? _state.watched_cameras.length : 1;
        const camSuffix = camCount > 1 ? ` · ${camCount} cams` : '';
        if (pTxt) pTxt.textContent = `Vision: LIVE (${PROFILE_SHORT[prof]})${camSuffix}`;
        const obs = _state.last_observation ? `\nLast seen: ${_state.last_observation}` : '';
        const modeTxt = _state.vlm_mode === 'cloud_unlocked' ? 'Cloud Opt-in' : 'Local Ollama';
        pill.title = `Continuous Live Vision ON (${modeTxt})${obs}\nClick to pause`;
      } else {
        pill.classList.add('tool-mode-disabled');
        if (pIcon) pIcon.className = 'fas fa-eye-slash';
        if (pTxt) pTxt.textContent = 'Vision: OFF';
        pill.title = 'Click (or press Alt+V) to enable Continuous Live Vision';
      }
    }

    if (on && _state.needs_browser_relay) {
      _startSilentBrowserRelay();
    } else if (!on) {
      _stopSilentBrowserRelay();
    }
  }

  window.toggleLiveVision = async function () {
    const targetOn = !Boolean(_state.enabled && _state.shutter_open);
    try {
      const res = await fetch('/api/ext/vision_core/live/toggle', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: targetOn, open_shutter: true }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        const msg = data.message || data.error || 'Unable to toggle Live Vision';
        if (typeof window.showToast === 'function') window.showToast('👁️ ' + msg, 5000, 'warning');
        return;
      }
      if (data.live_vision) _applyLiveVisionState(data.live_vision);
      if (typeof window.showToast === 'function') {
        const prof = PROFILE_SHORT[_state.reactivity_profile] || 'BAL';
        window.showToast(
          _state.active
            ? `👁️ Continuous Live Vision ON (${prof})`
            : '👁️ Continuous Live Vision OFF (Shutter closed)',
          3200,
          _state.active ? 'success' : 'info'
        );
      }
    } catch (err) {
      console.error('[VisionControls] toggleLiveVision failed:', err);
    }
  };

  window.cycleVisionProfile = async function () {
    const cur = PROFILE_ORDER.includes(_state.reactivity_profile) ? _state.reactivity_profile : 'balanced';
    const next = PROFILE_ORDER[(PROFILE_ORDER.indexOf(cur) + 1) % PROFILE_ORDER.length];
    try {
      const res = await fetch('/api/ext/vision_core/live/profile', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reactivity_profile: next }),
      });
      const data = await res.json();
      if (res.ok && data.ok && data.live_vision) {
        _applyLiveVisionState(data.live_vision);
        if (typeof window.showToast === 'function') {
          window.showToast(`👁️ Live Vision mode: ${PROFILE_TITLE[next] || next}`, 3000, 'info');
        }
      }
    } catch (err) {
      console.error('[VisionControls] cycleVisionProfile failed:', err);
    }
  };

  async function _refreshLiveVisionStatus() {
    try {
      const res = await fetch('/api/ext/vision_core/live/status');
      const data = await res.json();
      if (res.ok && data.ok && data.live_vision) {
        _applyLiveVisionState(data.live_vision);
      }
    } catch (_) {}
  }

  function _bindSSE() {
    window._hecosSSEHandlers = window._hecosSSEHandlers || {};
    window._hecosSSEHandlers['vision_live_updated'] = function (ev) {
      const payload = (ev && ev.data) || ev || {};
      _applyLiveVisionState(payload);
    };
  }

  function _init() {
    _bindSSE();
    _ensureTopbarPill();
    _refreshLiveVisionStatus();
  }

  window.addEventListener('beforeunload', _stopSilentBrowserRelay);

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', _init);
  } else {
    _init();
  }
})();
