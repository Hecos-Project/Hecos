/* hecos/modules/web_ui/static/js/components/hecos_live_radar_sfx.js
 * Cinematic sci-fi sound effects for Hecos Live Radar (Feed / Lamp / Brain / Bridge).
 * Loads user-customized sound mappings from /api/flows/radar-sounds (persisted in
 * plugins.FLOWS.radar_sounds) and falls back silently if muted or missing.
 */
(function () {
  'use strict';
  if (window.HecosLiveRadarSFX) return;

  const MUTE_KEY = 'hecos_live_radar_sfx_muted';
  const API_URL = '/api/flows/radar-sounds';
  const FILE_URL = '/api/flows/radar-sounds/file/';

  const DEFAULT_SOUNDS = {
    firing:     { file: 'button-click-1.wav',                vol: 0.28, gap: 240 },
    running:    { file: 'sci-fi-sweep-2522.wav',             vol: 0.26, gap: 650 },
    delivered:  { file: 'bleep-confirmation-2520.wav',       vol: 0.16, gap: 380 },
    done:       { file: 'bleep-confirmation-2520.wav',       vol: 0.16, gap: 380 },
    error:      { file: 'electric-buzz-glitch-2594.wav',     vol: 0.26, gap: 600 },
    aborted:    { file: 'electric-buzz-glitch-2594.wav',     vol: 0.18, gap: 600 },
    view:       { file: 'interface-option-select-2573.wav',  vol: 0.18, gap: 150 },
    click:      { file: 'on-or-off-light-switch-tap-2585.wav', vol: 0.24, gap: 90 },
    transition: { file: 'transition-slide-3120.wav',         vol: 0.20, gap: 280 },
    chirp:      { file: 'item-chirp-3212.wav',               vol: 0.18, gap: 250 },
  };

  let _sounds = JSON.parse(JSON.stringify(DEFAULT_SOUNDS));
  let _muted = false;
  let _version = Date.now();
  try { _muted = localStorage.getItem(MUTE_KEY) === 'true'; } catch (_) {}

  const _cache = {};
  const _lastPlayed = {};
  const _missing = new Set();

  async function reload() {
    try {
      const res = await fetch(API_URL, { cache: 'no-store' });
      if (!res.ok) return _sounds;
      const d = await res.json();
      if (d && d.ok && d.sounds && typeof d.sounds === 'object') {
        _version = Date.now();
        _missing.clear();
        Object.keys(_cache).forEach(k => delete _cache[k]);
        Object.entries(d.sounds).forEach(([k, spec]) => {
          _sounds[k] = {
            file: spec.file || (DEFAULT_SOUNDS[k] && DEFAULT_SOUNDS[k].file) || '',
            vol: typeof spec.vol === 'number' ? spec.vol : ((DEFAULT_SOUNDS[k] && DEFAULT_SOUNDS[k].vol) || 0.22),
            gap: typeof spec.gap === 'number' ? spec.gap : ((DEFAULT_SOUNDS[k] && DEFAULT_SOUNDS[k].gap) || 250),
            enabled: spec.enabled !== false,
            exists: spec.exists !== false,
          };
          if (spec.exists === false) _missing.add(k);
        });
      }
    } catch (_) {}
    return _sounds;
  }

  function _getAudio(key) {
    const spec = _sounds[key];
    if (!spec || _missing.has(key)) return null;
    if (!_cache[key]) {
      const url = `${FILE_URL}${encodeURIComponent(key)}?v=${_version}`;
      const a = new Audio(url);
      a.preload = 'auto';
      a.addEventListener('error', () => {
        _missing.add(key);
      }, { once: true });
      _cache[key] = a;
    }
    return _cache[key];
  }

  function play(key) {
    if (_muted) return false;
    const spec = _sounds[key];
    if (!spec || spec.enabled === false) return false;
    const now = Date.now();
    if (_lastPlayed[key] && (now - _lastPlayed[key]) < spec.gap) return false;
    const base = _getAudio(key);
    if (!base) return false;
    _lastPlayed[key] = now;
    try {
      const inst = base.cloneNode(true);
      inst.volume = Math.max(0, Math.min(1, Number(spec.vol ?? 0.22)));
      const p = inst.play();
      if (p && typeof p.catch === 'function') p.catch(() => {});
      return true;
    } catch (_) {
      return false;
    }
  }

  function setMuted(flag) {
    _muted = Boolean(flag);
    try { localStorage.setItem(MUTE_KEY, _muted ? 'true' : 'false'); } catch (_) {}
    document.querySelectorAll('.hlr-audio-btn').forEach(btn => {
      btn.classList.toggle('is-muted', _muted);
      btn.title = _muted ? 'Unmute Live Radar sci-fi sounds' : 'Mute Live Radar sci-fi sounds';
      btn.innerHTML = _muted ? '<i class="fas fa-volume-xmark"></i>' : '<i class="fas fa-volume-high"></i>';
    });
    if (!_muted) play('click');
    return _muted;
  }

  // Live cross-tab sync when user updates or resets sounds in Central Hub
  try {
    if (typeof BroadcastChannel !== 'undefined') {
      const ch = new BroadcastChannel('hecos_radar_sounds_sync');
      ch.onmessage = (ev) => {
        if (ev && ev.data && ev.data.type === 'sounds_updated') reload();
      };
    }
  } catch (_) {}

  reload();

  window.HecosLiveRadarSFX = {
    play,
    reload,
    isMuted: () => _muted,
    setMuted,
    toggleMute: () => setMuted(!_muted),
    sounds: _sounds,
  };
})();
