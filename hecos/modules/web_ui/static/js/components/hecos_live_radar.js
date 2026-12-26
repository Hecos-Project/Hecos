/* hecos/modules/web_ui/static/js/components/hecos_live_radar.js
 * Shared detachable, draggable, resizable & multi-monitor pop-out Live Radar
 * command panel for Hecos Flows and Proactive Companion Hub.
 */
(function () {
  'use strict';
  if (window.HecosLiveRadar) return;

  const STORAGE_KEY = 'hecos_live_radar_state_v1';
  const POLL_ENDPOINT = '/api/ext/companion/activity';
  const CLEAR_ENDPOINT = '/api/ext/companion/activity/clear';

  let _state = _loadState();
  let _panel = null;
  let _visual = null;
  let _isFullscreen = false;
  let _lastSnapshot = { active: [], recent: [], active_count: 0, server_ts: 0 };
  let _seenAudioIds = new Set();
  let _audioPrimed = false;
  let _pollTimer = null;
  let _popoutWin = null;

  function _defaultState() {
    return { open: false, view: 'feed', filter: 'all', left: null, top: null, width: 680, height: 380 };
  }

  function _loadState() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return _defaultState();
      return Object.assign(_defaultState(), JSON.parse(raw) || {});
    } catch (_) {
      return _defaultState();
    }
  }

  function _saveState() {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(_state)); } catch (_) {}
  }

  function _esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function _fmtTime(ts) {
    if (!ts) return '--:--:--';
    try {
      const d = new Date(Number(ts));
      return d.toLocaleTimeString([], { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' });
    } catch (_) {
      return '--:--:--';
    }
  }

  function _ensureStylesheet() {
    if (!document.getElementById('hecos-live-radar-css')) {
      const link = document.createElement('link');
      link.id = 'hecos-live-radar-css';
      link.rel = 'stylesheet';
      link.href = '/static/css/components/hecos_live_radar.css?v=20261226_lr12';
      document.head.appendChild(link);
    }
    if (!document.getElementById('hecos-live-radar-vis-css')) {
      const vlink = document.createElement('link');
      vlink.id = 'hecos-live-radar-vis-css';
      vlink.rel = 'stylesheet';
      vlink.href = '/static/css/components/hecos_live_radar_visual.css?v=20261226_lr7';
      document.head.appendChild(vlink);
    }
  }

  function _buildPanelHTML() {
    return `
      <div class="hlr-header" id="hlr-drag-handle" title="Drag to move anywhere on screen">
        <div class="hlr-title-group" title="Live Radar shows your Flows and Proactive Companion automations firing in real time. Switch between Feed, Lamp, Brain, and Bridge views.">
          <span class="hlr-radar-dot"></span>
          <span class="hlr-title">Live Radar</span>
          <span class="hlr-stats-pill" id="hlr-stats-pill">0 active</span>
        </div>
        <div class="hlr-view-switcher" onmousedown="event.stopPropagation()" role="tablist" aria-label="Radar visualization mode">
          <button type="button" class="hlr-view-btn" data-hlr-view="feed" title="Chronological Live Event Feed"><i class="fas fa-list-ul"></i> Feed</button>
          <button type="button" class="hlr-view-btn" data-hlr-view="lamp" title="Galaxy Express 999 Glass Lamp Matrix"><i class="fas fa-lightbulb"></i> Lamp</button>
          <button type="button" class="hlr-view-btn" data-hlr-view="brain" title="Neural Brain Synapse Map"><i class="fas fa-brain"></i> Brain</button>
          <button type="button" class="hlr-view-btn" data-hlr-view="bridge" title="Modern Star Trek Bridge Rack + Oscilloscope"><i class="fas fa-wave-square"></i> Bridge</button>
        </div>
        <div class="hlr-header-btns" onmousedown="event.stopPropagation()">
          <button type="button" class="hlr-icon-btn hlr-audio-btn" id="hlr-btn-audio" title="Mute / Unmute Live Radar sci-fi sounds"><i class="fas fa-volume-high"></i></button>
          <button type="button" class="hlr-icon-btn" id="hlr-btn-fullscreen" title="Toggle Fullscreen"><i class="fas fa-expand"></i></button>
          <button type="button" class="hlr-icon-btn" id="hlr-btn-popout" title="Pop out to separate window (drag to another monitor)"><i class="fas fa-up-right-from-square"></i></button>
          <button type="button" class="hlr-icon-btn" id="hlr-btn-reset" title="Reset position &amp; size"><i class="fas fa-compress-arrows-alt"></i></button>
          <button type="button" class="hlr-icon-btn" id="hlr-btn-clear" title="Clear feed"><i class="fas fa-eraser"></i></button>
          <button type="button" class="hlr-icon-btn" id="hlr-btn-close" title="Close Live Radar"><i class="fas fa-times"></i></button>
        </div>
      </div>
      <div class="hlr-filters" id="hlr-filters">
        <button type="button" class="hlr-filter-btn" data-hlr-filter="all">All</button>
        <button type="button" class="hlr-filter-btn" data-hlr-filter="active">Active</button>
        <button type="button" class="hlr-filter-btn" data-hlr-filter="companion">Companion</button>
        <button type="button" class="hlr-filter-btn" data-hlr-filter="flow">Flows</button>
        <button type="button" class="hlr-filter-btn" data-hlr-filter="error">Errors</button>
      </div>
      <div class="hlr-active-strip is-empty" id="hlr-active-strip"></div>
      <div class="hlr-feed" id="hlr-feed">
        <div class="hlr-empty">Waiting for live events from Companion &amp; Flows…</div>
      </div>
      <div class="hlr-visual-stage is-hidden" id="hlr-visual-stage"></div>
      <div class="hlr-vis-footer is-hidden" id="hlr-vis-footer"></div>
    `;
  }

  function _applyGeometry() {
    if (!_panel) return;
    _panel.style.width = `${Math.max(340, Math.min(window.innerWidth - 16, Number(_state.width) || 680))}px`;
    _panel.style.height = `${Math.max(200, Math.min(window.innerHeight - 16, Number(_state.height) || 380))}px`;
    if (_state.left !== null && _state.top !== null) {
      const l = Math.max(8, Math.min(window.innerWidth - 120, Number(_state.left)));
      const t = Math.max(8, Math.min(window.innerHeight - 60, Number(_state.top)));
      _panel.style.left = `${l}px`;
      _panel.style.top = `${t}px`;
      _panel.style.right = 'auto';
      _panel.style.bottom = 'auto';
    } else {
      _panel.style.left = '';
      _panel.style.top = '';
      _panel.style.right = '18px';
      _panel.style.bottom = '18px';
    }
  }

  function _initDragAndResize() {
    const handle = _panel.querySelector('#hlr-drag-handle');
    if (handle) {
      let dragging = false, offX = 0, offY = 0;
      handle.addEventListener('mousedown', (e) => {
        if (e.button !== 0 || _isFullscreen) return;
        const rect = _panel.getBoundingClientRect();
        dragging = true;
        offX = e.clientX - rect.left;
        offY = e.clientY - rect.top;
        _panel.style.left = `${rect.left}px`;
        _panel.style.top = `${rect.top}px`;
        _panel.style.right = 'auto';
        _panel.style.bottom = 'auto';
        e.preventDefault();
      });
      document.addEventListener('mousemove', (e) => {
        if (!dragging) return;
        const l = Math.max(4, Math.min(window.innerWidth - 80, e.clientX - offX));
        const t = Math.max(4, Math.min(window.innerHeight - 40, e.clientY - offY));
        _panel.style.left = `${l}px`;
        _panel.style.top = `${t}px`;
      });
      document.addEventListener('mouseup', () => {
        if (!dragging) return;
        dragging = false;
        const rect = _panel.getBoundingClientRect();
        _state.left = Math.round(rect.left);
        _state.top = Math.round(rect.top);
        _saveState();
      });
    }

    if (typeof ResizeObserver !== 'undefined') {
      const ro = new ResizeObserver(() => {
        if (!_panel || _panel.classList.contains('is-hidden') || _isFullscreen) return;
        const w = Math.round(_panel.offsetWidth);
        const h = Math.round(_panel.offsetHeight);
        if (w >= 300 && h >= 180) {
          _state.width = w;
          _state.height = h;
          _saveState();
        }
      });
      ro.observe(_panel);
    }
  }

  function _ensurePanel() {
    if (_panel) return _panel;
    _ensureStylesheet();
    _panel = document.createElement('div');
    _panel.id = 'hecos-live-radar';
    _panel.className = _state.open ? '' : 'is-hidden';
    _panel.innerHTML = _buildPanelHTML();
    document.body.appendChild(_panel);

    _applyGeometry();
    _initDragAndResize();

    _panel.querySelector('#hlr-btn-close').addEventListener('click', () => {
      if (_isFullscreen) _setFullscreen(false);
      API.setOpen(false);
    });
    const audioBtn = _panel.querySelector('#hlr-btn-audio');
    if (audioBtn && window.HecosLiveRadarSFX) {
      const syncAudioBtn = () => {
        const m = window.HecosLiveRadarSFX.isMuted();
        audioBtn.classList.toggle('is-muted', m);
        audioBtn.title = m ? 'Unmute Live Radar sci-fi sounds' : 'Mute Live Radar sci-fi sounds';
        audioBtn.innerHTML = m ? '<i class="fas fa-volume-xmark"></i>' : '<i class="fas fa-volume-high"></i>';
      };
      syncAudioBtn();
      audioBtn.addEventListener('click', () => window.HecosLiveRadarSFX.toggleMute());
    }
    _panel.querySelector('#hlr-btn-fullscreen').addEventListener('click', () => _setFullscreen(!_isFullscreen));
    _panel.querySelector('#hlr-btn-reset').addEventListener('click', () => {
      if (_isFullscreen) _setFullscreen(false);
      _state.left = null;
      _state.top = null;
      _state.width = 680;
      _state.height = 380;
      _saveState();
      _applyGeometry();
    });
    _panel.querySelector('#hlr-btn-clear').addEventListener('click', async () => {
      try { await fetch(CLEAR_ENDPOINT, { method: 'POST' }); } catch (_) {}
      _lastSnapshot.recent = [];
      _render(_lastSnapshot);
    });
    _panel.querySelector('#hlr-btn-popout').addEventListener('click', () => API.popOut());
    _panel.querySelectorAll('.hlr-filter-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        _state.filter = btn.dataset.hlrFilter || 'all';
        _saveState();
        _syncFilterButtons();
        _render(_lastSnapshot);
      });
    });
    _panel.querySelectorAll('.hlr-view-btn').forEach((btn) => {
      btn.addEventListener('click', () => _applyView(btn.dataset.hlrView || 'feed', true));
    });

    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && _isFullscreen) _setFullscreen(false);
    });

    if (window.HecosLiveRadarVisual && typeof window.HecosLiveRadarVisual.createInstance === 'function') {
      _visual = window.HecosLiveRadarVisual.createInstance(
        document,
        _panel.querySelector('#hlr-visual-stage'),
        _panel.querySelector('#hlr-vis-footer'),
      );
    }

    _syncFilterButtons();
    _applyView(_state.view || 'feed', false);
    return _panel;
  }

  function _setFullscreen(flag) {
    if (!_panel) return;
    _isFullscreen = Boolean(flag);
    _panel.classList.toggle('is-fullscreen', _isFullscreen);
    if (window.HecosLiveRadarSFX) window.HecosLiveRadarSFX.play('transition');
    const btn = _panel.querySelector('#hlr-btn-fullscreen');
    if (btn) {
      btn.title = _isFullscreen ? 'Exit Fullscreen (Esc)' : 'Toggle Fullscreen';
      btn.innerHTML = _isFullscreen ? '<i class="fas fa-compress"></i>' : '<i class="fas fa-expand"></i>';
    }
    if (!_isFullscreen) _applyGeometry();
    if (_visual && _state.view !== 'feed') _visual.update(_lastSnapshot);
  }

  function _applyView(viewName, persist) {
    const valid = ['feed', 'lamp', 'brain', 'bridge'];
    const v = valid.includes(viewName) ? viewName : 'feed';
    if (persist && v !== _state.view && window.HecosLiveRadarSFX) {
      window.HecosLiveRadarSFX.play('view');
    }
    _state.view = v;
    if (persist) _saveState();
    if (!_panel) return;
    _panel.querySelectorAll('.hlr-view-btn').forEach((btn) => {
      btn.classList.toggle('is-active', btn.dataset.hlrView === v);
    });
    const isFeed = v === 'feed';
    const filtersEl = _panel.querySelector('#hlr-filters');
    const feedEl = _panel.querySelector('#hlr-feed');
    const stripEl = _panel.querySelector('#hlr-active-strip');
    if (filtersEl) filtersEl.style.display = isFeed ? '' : 'none';
    if (feedEl) feedEl.style.display = isFeed ? '' : 'none';
    if (stripEl) stripEl.style.display = (isFeed && Number(_lastSnapshot.active_count || 0) > 0) ? '' : 'none';
    if (_visual) {
      _visual.setMode(v).then(() => _visual.update(_lastSnapshot));
    }
  }

  function _syncFilterButtons() {
    if (!_panel) return;
    _panel.querySelectorAll('.hlr-filter-btn').forEach((btn) => {
      btn.classList.toggle('is-active', btn.dataset.hlrFilter === _state.filter);
    });
  }

  function _syncToggleButtons(activeCount) {
    document.querySelectorAll('.hlr-toolbar-btn').forEach((btn) => {
      btn.classList.toggle('is-active', Boolean(_state.open));
      const dot = btn.querySelector('.hlr-btn-dot');
      if (dot) dot.classList.toggle('has-active', activeCount > 0);
      const badge = btn.querySelector('.hlr-btn-count');
      if (badge) {
        badge.textContent = activeCount > 0 ? String(activeCount) : '';
        badge.style.display = activeCount > 0 ? 'inline' : 'none';
      }
    });
  }

  function _buildFeedRowsHTML(snap, filter) {
    const recent = Array.isArray(snap.recent) ? snap.recent : [];
    const filtered = recent.filter((ev) => {
      if (filter === 'all') return true;
      if (filter === 'active') return ev.state === 'firing' || ev.state === 'running';
      if (filter === 'companion') return ev.kind === 'companion';
      if (filter === 'flow') return ev.kind === 'flow';
      if (filter === 'error') return ev.state === 'error' || ev.state === 'aborted';
      return true;
    });
    if (!filtered.length) {
      return '<div class="hlr-empty">No matching live events yet. Trigger a rule or run a flow to see real-time telemetry.</div>';
    }
    return filtered.slice(0, 60).map((ev) => {
      const kindCls = ev.kind === 'flow' ? 'flw' : 'cmp';
      const kindLbl = ev.kind === 'flow' ? 'FLW' : 'CMP';
      const st = String(ev.state || 'delivered').toLowerCase();
      const dur = ev.duration_ms ? `${ev.duration_ms}ms` : '';
      const subParts = [ev.group || '', ev.topic || ev.flow_id || '', ev.reason || '', ev.summary || '', dur].filter(Boolean);
      return `
        <div class="hlr-row is-${_esc(st)}">
          <span class="hlr-ts">${_fmtTime(ev.ts)}</span>
          <span class="hlr-kind ${kindCls}">${kindLbl}</span>
          <div class="hlr-main">
            <span class="hlr-name">${_esc(ev.label || ev.topic || ev.flow_id || 'Event')}</span>
            <span class="hlr-sub">${_esc(subParts.join(' · '))}</span>
          </div>
          <span class="hlr-badge ${_esc(st)}">${_esc(st)}</span>
        </div>`;
    }).join('');
  }

  function _buildActiveChipsHTML(snap) {
    const active = Array.isArray(snap.active) ? snap.active : [];
    return active.map((it) => {
      const isErr = (it.last_state || it.state) === 'error';
      const cls = isErr ? 'is-error' : (it.kind === 'flow' ? 'is-flow' : '');
      return `<span class="hlr-active-chip ${cls}" title="${_esc(it.topic || it.flow_id)}">
        <span class="hlr-chip-dot"></span>${_esc(it.label || it.topic || it.flow_id)}
      </span>`;
    }).join('');
  }

  function _playNewEventSounds(snap) {
    const recent = Array.isArray(snap && snap.recent) ? snap.recent : [];
    if (!_audioPrimed) {
      // Prime existing feed IDs silently on initial load so refresh never blasts old sounds
      recent.forEach(ev => { if (ev && ev.id) _seenAudioIds.add(ev.id); });
      _audioPrimed = true;
      return;
    }
    const popOpen = Boolean(_popoutWin && !_popoutWin.closed);
    if (!_state.open && !popOpen) return;
    if (!window.HecosLiveRadarSFX) return;

    let soundKey = null;
    for (let i = 0; i < Math.min(recent.length, 6); i++) {
      const ev = recent[i];
      if (!ev || !ev.id || _seenAudioIds.has(ev.id)) continue;
      _seenAudioIds.add(ev.id);
      if (_seenAudioIds.size > 250) {
        const first = _seenAudioIds.values().next().value;
        _seenAudioIds.delete(first);
      }
      const st = String(ev.state || '').toLowerCase();
      if (st === 'error' || st === 'aborted') soundKey = st;
      else if (st === 'running' && soundKey !== 'error') soundKey = 'running';
      else if (st === 'firing' && !soundKey) soundKey = 'firing';
      else if ((st === 'delivered' || st === 'done') && !soundKey) soundKey = st;
    }
    if (soundKey) window.HecosLiveRadarSFX.play(soundKey);
  }

  function _render(snap) {
    if (!snap || typeof snap !== 'object') return;
    _lastSnapshot = snap;
    _playNewEventSounds(snap);
    const activeCount = Number(snap.active_count || (Array.isArray(snap.active) ? snap.active.length : 0));
    _syncToggleButtons(activeCount);

    if (_panel) {
      _panel.classList.toggle('has-active', activeCount > 0);
      const pill = _panel.querySelector('#hlr-stats-pill');
      if (pill) {
        const recentN = Array.isArray(snap.recent) ? snap.recent.length : 0;
        pill.textContent = activeCount > 0 ? `${activeCount} firing · ${recentN} logged` : `Idle · ${recentN} logged`;
      }
      const strip = _panel.querySelector('#hlr-active-strip');
      if (strip) {
        if (activeCount > 0) {
          strip.classList.remove('is-empty');
          strip.innerHTML = _buildActiveChipsHTML(snap);
        } else {
          strip.classList.add('is-empty');
          strip.innerHTML = '';
        }
        strip.style.display = (_state.view === 'feed' && activeCount > 0) ? '' : 'none';
      }
      const feed = _panel.querySelector('#hlr-feed');
      if (feed && _state.open && _state.view === 'feed') {
        feed.innerHTML = _buildFeedRowsHTML(snap, _state.filter || 'all');
      }
      if (_visual && _state.open && _state.view !== 'feed') {
        _visual.update(snap);
      }
    }

    // Mirror to detached multi-monitor pop-out window if open
    if (_popoutWin && !_popoutWin.closed && typeof _popoutWin._hlrRender === 'function') {
      try { _popoutWin._hlrRender(snap); } catch (_) {}
    }
  }

  async function _pollOnce() {
    try {
      const res = await fetch(POLL_ENDPOINT, { cache: 'no-store' });
      if (!res.ok) return;
      const d = await res.json();
      if (d && d.ok) _render(d);
    } catch (_) {}
  }

  function _startPolling() {
    if (_pollTimer) return;
    _pollOnce();
    _pollTimer = setInterval(() => {
      const popOpen = Boolean(_popoutWin && !_popoutWin.closed);
      if (_state.open || popOpen) {
        _pollOnce();
      }
    }, 2000);
  }

  function _bindSSE() {
    window._hecosSSEHandlers = window._hecosSSEHandlers || {};
    const prev = window._hecosSSEHandlers['companion_activity'];
    window._hecosSSEHandlers['companion_activity'] = function (ev) {
      if (typeof prev === 'function') {
        try { prev(ev); } catch (_) {}
      }
      const d = (ev && ev.data) || ev || {};
      if (!d || typeof d !== 'object') return;
      // Fast-path: prepend immediately to local feed & re-poll snapshot shortly for exact afterglow
      if (!_lastSnapshot.recent) _lastSnapshot.recent = [];
      if (!d.id || !_lastSnapshot.recent.some(x => x.id === d.id)) {
        _lastSnapshot.recent.unshift(d);
        if (_lastSnapshot.recent.length > 80) _lastSnapshot.recent.length = 80;
      }
      _render(_lastSnapshot);
      setTimeout(_pollOnce, 120);
    };
  }

  const API = {
    init() {
      if (window._hecosRadarSuppressAutoOpen) {
        // Control Room widget owns the inline UI; keep floating overlay hidden unless explicitly toggled
        _bindSSE();
        if (_panel) _panel.classList.add('is-hidden');
        return;
      }
      _ensurePanel();
      _bindSSE();
      _startPolling();
      _syncToggleButtons(Number(_lastSnapshot.active_count || 0));
    },
    setOpen(isOpen) {
      _ensurePanel();
      _state.open = Boolean(isOpen);
      _saveState();
      _panel.classList.toggle('is-hidden', !_state.open);
      if (_state.open) {
        _applyGeometry();
        _pollOnce();
      }
      _syncToggleButtons(Number(_lastSnapshot.active_count || 0));
    },
    toggle() {
      _ensurePanel();
      API.setOpen(!_state.open);
    },
    update(snapshot) {
      if (snapshot && typeof snapshot === 'object') {
        _render(snapshot);
      }
    },
    popOut() {
      if (_popoutWin && !_popoutWin.closed) {
        _popoutWin.focus();
        return;
      }
      const w = window.open('', 'hecos_live_radar_popout', 'width=980,height=660,resizable=yes,scrollbars=yes');
      if (!w) {
        alert('Pop-up blocked by browser. Allow pop-ups for Hecos to detach Live Radar to another monitor.');
        return;
      }
      _popoutWin = w;
      const cssUrl = new URL('/static/css/components/hecos_live_radar.css?v=20261226_lr12', location.origin).href;
      const visCssUrl = new URL('/static/css/components/hecos_live_radar_visual.css?v=20261226_lr7', location.origin).href;
      w.document.open();
      w.document.write(`<!DOCTYPE html><html><head><meta charset="utf-8"><title>Hecos Live Radar</title>
        <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
        <link rel="stylesheet" href="${cssUrl}">
        <link rel="stylesheet" href="${visCssUrl}">
        <style>
          html,body{margin:0;padding:0;width:100%;height:100%;background:#0a0e1a;overflow:hidden;font-family:'Inter',system-ui,sans-serif;color:#e2e8f0;}
          #hecos-live-radar{position:static!important;width:100%!important;height:100%!important;max-width:none!important;max-height:none!important;resize:none!important;border-radius:0!important;border:none!important;}
          .hlr-header{cursor:default!important;}
        </style></head><body>
        <div id="hecos-live-radar">${_buildPanelHTML()}</div>
        </body></html>`);
      w.document.close();

      let popFilter = _state.filter || 'all';
      let popView = _state.view || 'feed';
      const popVisual = (window.HecosLiveRadarVisual && typeof window.HecosLiveRadarVisual.createInstance === 'function')
        ? window.HecosLiveRadarVisual.createInstance(
            w.document,
            w.document.querySelector('#hlr-visual-stage'),
            w.document.querySelector('#hlr-vis-footer'),
          )
        : null;

      function applyPopView(v) {
        popView = v;
        w.document.querySelectorAll('.hlr-view-btn').forEach(b => b.classList.toggle('is-active', b.dataset.hlrView === v));
        const isFeed = v === 'feed';
        w.document.querySelector('#hlr-filters').style.display = isFeed ? '' : 'none';
        w.document.querySelector('#hlr-feed').style.display = isFeed ? '' : 'none';
        w.document.querySelector('#hlr-active-strip').style.display = (isFeed && Number(_lastSnapshot.active_count || 0) > 0) ? '' : 'none';
        if (popVisual) popVisual.setMode(v).then(() => popVisual.update(_lastSnapshot));
      }

      w.document.querySelector('#hlr-btn-popout').style.display = 'none';
      w.document.querySelector('#hlr-btn-reset').style.display = 'none';
      w.document.querySelector('#hlr-btn-fullscreen').style.display = 'none';
      const popAudioBtn = w.document.querySelector('#hlr-btn-audio');
      if (popAudioBtn && window.HecosLiveRadarSFX) {
        const syncPopAudio = () => {
          const m = window.HecosLiveRadarSFX.isMuted();
          popAudioBtn.classList.toggle('is-muted', m);
          popAudioBtn.title = m ? 'Unmute Live Radar sci-fi sounds' : 'Mute Live Radar sci-fi sounds';
          popAudioBtn.innerHTML = m ? '<i class="fas fa-volume-xmark"></i>' : '<i class="fas fa-volume-high"></i>';
        };
        syncPopAudio();
        popAudioBtn.addEventListener('click', () => {
          window.HecosLiveRadarSFX.toggleMute();
          syncPopAudio();
        });
      }
      if (window.HecosLiveRadarSFX) window.HecosLiveRadarSFX.play('transition');
      const dockBack = () => {
        try { w.close(); } catch (_) {}
        _popoutWin = null;
        if (!window._hecosRadarSuppressAutoOpen) {
          if (_panel) _panel.classList.remove('is-hidden');
          _state.open = true;
          _saveState();
          _applyGeometry();
        }
        _syncToggleButtons(Number(_lastSnapshot.active_count || 0));
      };
      w.document.querySelector('#hlr-btn-close').addEventListener('click', dockBack);
      w.addEventListener('beforeunload', () => {
        if (popVisual) popVisual.destroy();
        _popoutWin = null;
        if (!window._hecosRadarSuppressAutoOpen && _panel && _state.open) {
          _panel.classList.remove('is-hidden');
        }
      });
      if (_panel) _panel.classList.add('is-hidden');
      w.document.querySelector('#hlr-btn-clear').addEventListener('click', async () => {
        try { await fetch(CLEAR_ENDPOINT, { method: 'POST' }); } catch (_) {}
        _lastSnapshot.recent = [];
        w._hlrRender(_lastSnapshot);
      });
      w.document.querySelectorAll('.hlr-filter-btn').forEach((btn) => {
        btn.classList.toggle('is-active', btn.dataset.hlrFilter === popFilter);
        btn.addEventListener('click', () => {
          popFilter = btn.dataset.hlrFilter || 'all';
          w.document.querySelectorAll('.hlr-filter-btn').forEach(b => b.classList.toggle('is-active', b.dataset.hlrFilter === popFilter));
          w._hlrRender(_lastSnapshot);
        });
      });
      w.document.querySelectorAll('.hlr-view-btn').forEach((btn) => {
        btn.addEventListener('click', () => applyPopView(btn.dataset.hlrView || 'feed'));
      });
      w._hlrRender = (snap) => {
        const root = w.document.querySelector('#hecos-live-radar');
        const activeCount = Number(snap.active_count || (snap.active || []).length || 0);
        if (root) root.classList.toggle('has-active', activeCount > 0);
        const pill = w.document.querySelector('#hlr-stats-pill');
        if (pill) pill.textContent = activeCount > 0 ? `${activeCount} firing · ${(snap.recent || []).length} logged` : `Idle · ${(snap.recent || []).length} logged`;
        const strip = w.document.querySelector('#hlr-active-strip');
        if (strip) {
          strip.classList.toggle('is-empty', activeCount === 0);
          strip.style.display = (popView === 'feed' && activeCount > 0) ? '' : 'none';
          strip.innerHTML = activeCount > 0 ? _buildActiveChipsHTML(snap) : '';
        }
        const feed = w.document.querySelector('#hlr-feed');
        if (feed && popView === 'feed') feed.innerHTML = _buildFeedRowsHTML(snap, popFilter);
        if (popVisual && popView !== 'feed') popVisual.update(snap);
      };
      applyPopView(popView);
      w._hlrRender(_lastSnapshot);
      _pollOnce();
    },
  };

  window.HecosLiveRadar = API;

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => API.init());
  } else {
    API.init();
  }
})();
