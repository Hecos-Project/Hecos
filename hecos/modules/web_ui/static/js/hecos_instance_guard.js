/**
 * hecos_instance_guard.js
 * ────────────────────────────────────────────────────────────────────────────
 * Cross-browser / cross-profile Single-Window Guard for Hecos WebUI.
 *
 * Uses the server-side endpoints:
 *   POST /api/session/guard/checkin
 *   POST /api/session/guard/claim
 *   POST /api/session/guard/release
 *
 * Scope: per browser profile (HttpOnly `hecos_client_id` cookie).
 * All tabs inside the same browser profile (Chat, Hub, Home, Drive, Net Search,
 * Flows, Workspace, Presenter) coexist freely without conflict.
 * Opening Hecos in another browser or separate Chrome CDP profile triggers the
 * Glass Portal + Tech Console conflict modal.
 * ────────────────────────────────────────────────────────────────────────────
 */
(function () {
  'use strict';

  if (window.__hecosInstanceGuardLoaded) return;
  window.__hecosInstanceGuardLoaded = true;

  const PATH = window.location.pathname || '/';
  if (PATH === '/login' || PATH.startsWith('/login/')) return;

  const CHECKIN_INTERVAL_MS = 5000;
  const TAB_ID_KEY = 'hecos_guard_tab_id';
  const CHANNEL_NAME = 'hecos_instance_guard';
  const OVERLAY_ID = 'hecos-instance-guard-overlay';
  const CSS_HREF = '/static/css/hecos_instance_guard.css?t=20261226_ig1';

  // Ensure stylesheet is loaded on every page (Chat, Hub, Home, Drive, Search, Flows, etc.)
  function ensureCss() {
    if (document.querySelector('link[href*="/static/css/hecos_instance_guard.css"]')) return;
    const link = document.createElement('link');
    link.rel = 'stylesheet';
    link.href = CSS_HREF;
    (document.head || document.documentElement).appendChild(link);
  }

  function getTabId() {
    try {
      let id = sessionStorage.getItem(TAB_ID_KEY);
      if (!id) {
        id = 't_' + Math.random().toString(36).slice(2, 10) + '_' + Date.now().toString(36);
        sessionStorage.setItem(TAB_ID_KEY, id);
      }
      return id;
    } catch (_) {
      return 't_' + Math.random().toString(36).slice(2, 10);
    }
  }

  function detectPageType() {
    const p = (window.location.pathname || '/').toLowerCase();
    if (p.startsWith('/home') || p.startsWith('/chat')) return 'home';
    if (p.startsWith('/control-room') || p.startsWith('/room')) return 'control_room';
    if (p.startsWith('/hecos/config')) return 'hub';
    if (p.startsWith('/drive')) return 'drive';
    if (p.startsWith('/search')) return 'search';
    if (p.startsWith('/flows')) return 'flows';
    if (p.startsWith('/workspace')) return 'workspace';
    if (p.startsWith('/presenter')) return 'presenter';
    return 'webui';
  }

  function detectLang() {
    const l = (document.documentElement.lang || (window.cfg && window.cfg.language) || navigator.language || 'en').toLowerCase();
    if (l.startsWith('it')) return 'it';
    if (l.startsWith('es')) return 'es';
    return 'en';
  }

  function tr(en, it, es) {
    const l = detectLang();
    if (l === 'it') return it;
    if (l === 'es') return es;
    return en;
  }

  function esc(val) {
    return String(val == null ? '' : val)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  const PAGE_LABELS = {
    chat: 'Chat',
    hub: 'Central Hub',
    home: 'Control Room',
    drive: 'Drive',
    search: 'Net Search',
    flows: 'Flows',
    workspace: 'Workspace',
    presenter: 'Presenter',
    webui: 'WebUI',
  };

  function formatPages(pages, fallback) {
    const arr = Array.isArray(pages) && pages.length ? pages : [fallback || 'webui'];
    return arr.map((p) => PAGE_LABELS[p] || p).join(', ');
  }

  function formatAgo(sec) {
    const s = Math.max(0, Number(sec) || 0);
    if (s <= 1) return tr('just now', 'adesso', 'ahora mismo');
    if (s < 60) return tr(`${s}s ago`, `${s}s fa`, `hace ${s}s`);
    const m = Math.round(s / 60);
    return tr(`${m}m ago`, `${m}m fa`, `hace ${m}m`);
  }

  function stopLocalMediaAndStreams() {
    try {
      if (window.webcamFeed && typeof window.webcamFeed.stop === 'function') {
        window.webcamFeed.stop(true);
      }
    } catch (_) {}
    try {
      if (window.HecosAudioBus && typeof window.HecosAudioBus.stopAll === 'function') {
        window.HecosAudioBus.stopAll('instance_guard');
      }
    } catch (_) {}
    try {
      if (window.HecosTTSPlayer) {
        window.HecosTTSPlayer.pause();
      }
    } catch (_) {}
    try {
      if (window.currentAudio && typeof window.currentAudio.pause === 'function') {
        window.currentAudio.pause();
      }
    } catch (_) {}
    try {
      if (typeof window.companionStopAudio === 'function') {
        window.companionStopAudio({ fromStopAll: true });
      }
    } catch (_) {}
    try {
      document.querySelectorAll('video').forEach((v) => {
        if (v.srcObject && typeof v.srcObject.getTracks === 'function') {
          v.srcObject.getTracks().forEach((t) => { try { t.stop(); } catch (_) {} });
          v.srcObject = null;
        }
        try { v.pause(); } catch (_) {}
      });
      document.querySelectorAll('audio').forEach((a) => {
        try { a.pause(); } catch (_) {}
      });
    } catch (_) {}
  }

  function closeSSEConnections() {
    try {
      if (window._hecosMainSSE && typeof window._hecosMainSSE.close === 'function') {
        window._hecosMainSSE.close();
        window._hecosMainSSE = null;
      }
    } catch (_) {}
  }

  const tabId = getTabId();
  const pageType = detectPageType();
  let _clientTag = '';
  let _mode = 'ok'; // 'ok' | 'conflict' | 'evicted' | 'closed'
  let _timerId = null;
  let _bc = null;

  try {
    if (typeof BroadcastChannel !== 'undefined') {
      _bc = new BroadcastChannel(CHANNEL_NAME);
      _bc.onmessage = (ev) => {
        const msg = ev && ev.data;
        if (!msg || typeof msg !== 'object') return;
        if (msg.type === 'claimed') {
          // Another tab in this same browser profile claimed ownership -> unlock silently
          if (_mode === 'conflict') {
            removeOverlay();
            _mode = 'ok';
          } else if (_mode === 'evicted' || _mode === 'closed') {
            window.location.reload();
          }
        } else if (msg.type === 'evicted') {
          if (_mode !== 'evicted' && _mode !== 'closed') {
            handleEviction(msg.payload || {});
          }
        }
      };
    }
  } catch (_) {}

  function postBC(type, payload) {
    try {
      if (_bc) _bc.postMessage({ type, payload: payload || {}, ts: Date.now() });
    } catch (_) {}
  }

  function removeOverlay() {
    const el = document.getElementById(OVERLAY_ID);
    if (el) el.remove();
  }

  function buildConsoleHtml(data, mode) {
    const active = data.active || data.evicted_by || {};
    const selfInfo = data.self_info || {};
    const cdp = data.cdp || {};

    const cdpActive = Boolean(cdp.active);
    const cdpPort = cdp.port || 9222;
    const cdpMode = cdp.engine_mode || 'cdp_mode';
    const cdpTabs = Number(cdp.hecos_tab_count || 0);

    const cdpDot = cdpActive ? 'is-green' : 'is-muted';
    const cdpStatusText = cdpActive
      ? tr(`ACTIVE · port ${cdpPort}`, `ATTIVO · porta ${cdpPort}`, `ACTIVO · puerto ${cdpPort}`)
      : tr(`INACTIVE · port ${cdpPort}`, `NON ATTIVO · porta ${cdpPort}`, `INACTIVO · puerto ${cdpPort}`);

    const cdpProfileText = cdpActive
      ? (cdpTabs > 0
          ? `<span class="hig-tag is-green">${esc(tr(`${cdpTabs} Hecos tab(s) in CDP`, `${cdpTabs} tab Hecos in CDP`, `${cdpTabs} pestaña(s) Hecos en CDP`))}</span>`
          : `<span class="hig-tag">${esc(tr('No Hecos tab in CDP', 'Nessun tab Hecos in CDP', 'Sin pestañas Hecos en CDP'))}</span>`)
      : `<span class="hig-tag">${esc('mode: ' + cdpMode)}</span>`;

    const activeBrowser = active.browser_label || active.browser || tr('Unknown browser', 'Browser sconosciuto', 'Navegador desconocido');
    const activePages = formatPages(active.pages, active.page);
    const activeUser = active.user || '—';
    const activeHost = active.host || '';
    const activeIp = active.ip || '';
    const activeWhere = [activeHost, activeIp && activeIp !== '127.0.0.1' && activeIp !== '::1' ? activeIp : ''].filter(Boolean).join(' · ') || 'localhost';
    const selfBrowser = selfInfo.browser_label || selfInfo.browser || tr('This browser', 'Questo browser', 'Este navegador');
    const selfPage = PAGE_LABELS[selfInfo.page || pageType] || pageType;
    const deviceLabel = active.device_label || selfInfo.device_label || '';

    const rows = [];
    if (deviceLabel) {
      rows.push(`
        <div class="hig-console-row">
          <span class="hig-key">${esc(tr('Device', 'Dispositivo', 'Dispositivo'))}</span>
          <span class="hig-val">
            <span>${esc(deviceLabel)}</span>
            ${Number(data.other_devices || 0) > 0 ? `<span class="hig-tag is-green">${esc(tr(`+${Number(data.other_devices)} other device(s)`, `+${Number(data.other_devices)} altro/i device`, `+${Number(data.other_devices)} otro(s) dispositivo(s)`))}</span>` : ''}
          </span>
        </div>`);
    }
    rows.push(`
      <div class="hig-console-row">
        <span class="hig-key">${esc(mode === 'evicted'
          ? tr('Moved to', 'Spostata su', 'Movida a')
          : tr('Active on', 'Attiva su', 'Activa en'))}</span>
        <span class="hig-val">
          <span class="hig-dot ${mode === 'evicted' ? 'is-red' : 'is-green'}"></span>
          <span>${esc(activeBrowser)}</span>
        </span>
      </div>`);
    rows.push(`
      <div class="hig-console-row">
        <span class="hig-key">${esc(tr('Open pages', 'Pagine aperte', 'Páginas abiertas'))}</span>
        <span class="hig-val">
          <span class="hig-tag is-yellow">${esc(activePages)}</span>
          ${active.tab_count ? `<span style="opacity:0.72;">(${Number(active.tab_count)} tab)</span>` : ''}
        </span>
      </div>`);
    if (active.last_seen_seconds !== undefined && mode === 'conflict') {
      rows.push(`
        <div class="hig-console-row">
          <span class="hig-key">${esc(tr('Last heartbeat', 'Ultimo ping', 'Último pulso'))}</span>
          <span class="hig-val">${esc(formatAgo(active.last_seen_seconds))}</span>
        </div>`);
    }
    rows.push(`
      <div class="hig-console-row">
        <span class="hig-key">${esc(tr('User / Origin', 'Utente / Origine', 'Usuario / Origen'))}</span>
        <span class="hig-val">${esc(activeUser)} · ${esc(activeWhere)}</span>
      </div>`);
    rows.push(`
      <div class="hig-console-row">
        <span class="hig-key">${esc('CDP Mode')}</span>
        <span class="hig-val">
          <span class="hig-dot ${cdpDot}"></span>
          <span>${esc(cdpStatusText)}</span>
          ${cdpProfileText}
        </span>
      </div>`);
    rows.push(`
      <div class="hig-console-row">
        <span class="hig-key">${esc(tr('This window', 'Questa finestra', 'Esta ventana'))}</span>
        <span class="hig-val">${esc(selfBrowser)} <span class="hig-tag">${esc(selfPage)}</span></span>
      </div>`);

    return `<div class="hig-console">${rows.join('')}</div>`;
  }

  function renderModal(mode, data) {
    ensureCss();
    removeOverlay();

    const active = data.active || data.evicted_by || {};
    const activeBrowser = active.browser_label || active.browser || tr('another browser', 'un altro browser', 'otro navegador');

    let pillText, subtitle, desc, actionsHtml, cardClass;
    if (mode === 'conflict') {
      cardClass = 'hig-card is-conflict';
      pillText = tr('SINGLE INSTANCE', 'FINESTRA SINGOLA', 'VENTANA ÚNICA');
      subtitle = tr('Hecos is already open on this device', 'Hecos è già aperto su questo dispositivo', 'Hecos ya está abierto en este dispositivo');
      desc = tr(
        `An active Hecos session was detected on <strong>${esc(activeBrowser)}</strong> on this same device. Other devices (phones, tablets, remote PCs) stay allowed independently. Do you want to move Hecos to this browser or keep it open there?`,
        `È stata rilevata una sessione Hecos già attiva su <strong>${esc(activeBrowser)}</strong> su questo stesso dispositivo. Gli altri dispositivi (telefono, tablet, altri PC remoti) possono restare aperti liberamente. Vuoi spostarlo qui o mantenerlo aperto sull'altro browser?`,
        `Se detectó una sesión activa de Hecos en <strong>${esc(activeBrowser)}</strong> en este mismo dispositivo. Los demás dispositivos siguen permitidos de forma independiente. ¿Quieres mover Hecos a este navegador o dejarlo abierto allí?`
      );
      actionsHtml = `
        <div class="hig-actions two-col">
          <button type="button" class="hig-btn hig-btn-primary" id="hig-btn-claim">
            <i class="fas fa-right-to-bracket"></i>
            <span>${esc(tr('Use this window', 'Usa questa finestra', 'Usar esta ventana'))}</span>
          </button>
          <button type="button" class="hig-btn hig-btn-secondary" id="hig-btn-stay">
            <i class="fas fa-xmark"></i>
            <span>${esc(tr('Keep other open', 'Resta sull’altra', 'Dejar la otra abierta'))}</span>
          </button>
        </div>`;
    } else if (mode === 'evicted') {
      cardClass = 'hig-card is-evicted';
      pillText = tr('SESSION MOVED', 'SESSIONE SPOSTATA', 'SESIÓN MOVIDA');
      subtitle = tr('This window has been disconnected', 'Questa finestra è stata disattivata', 'Esta ventana ha sido desconectada');
      desc = tr(
        `Hecos was moved to <strong>${esc(activeBrowser)}</strong>. Audio, microphone, camera and live updates on this window were stopped to prevent echoes and conflicts.`,
        `La sessione di Hecos è stata spostata su <strong>${esc(activeBrowser)}</strong>. Audio, microfono, webcam e stream attivi in questa finestra sono stati fermati per evitare eco e conflitti.`,
        `Hecos se movió a <strong>${esc(activeBrowser)}</strong>. El audio, micrófono, cámara y eventos en esta ventana se han detenido para evitar ecos y conflictos.`
      );
      actionsHtml = `
        <div class="hig-actions two-col">
          <button type="button" class="hig-btn hig-btn-primary" id="hig-btn-reclaim">
            <i class="fas fa-rotate-left"></i>
            <span>${esc(tr('Bring session back here', 'Riporta sessione qui', 'Traer sesión aquí'))}</span>
          </button>
          <button type="button" class="hig-btn hig-btn-secondary" id="hig-btn-close">
            <i class="fas fa-xmark"></i>
            <span>${esc(tr('Close tab', 'Chiudi scheda', 'Cerrar pestaña'))}</span>
          </button>
        </div>`;
    } else {
      cardClass = 'hig-card is-closed';
      pillText = tr('WINDOW PAUSED', 'FINESTRA DISATTIVATA', 'VENTANA PAUSADA');
      subtitle = tr('You can safely close this tab', 'Puoi chiudere questa scheda', 'Puedes cerrar esta pestaña');
      desc = tr(
        `Hecos remains active on <strong>${esc(activeBrowser)}</strong>. Audio and live updates in this tab are disabled.`,
        `Hecos rimane attivo su <strong>${esc(activeBrowser)}</strong>. Audio e aggiornamenti live in questa scheda sono stati disattivati.`,
        `Hecos sigue activo en <strong>${esc(activeBrowser)}</strong>. El audio y las actualizaciones en esta pestaña están desactivados.`
      );
      actionsHtml = `
        <div class="hig-actions two-col">
          <button type="button" class="hig-btn hig-btn-primary" id="hig-btn-reclaim">
            <i class="fas fa-right-to-bracket"></i>
            <span>${esc(tr('Take over here instead', 'Sposta sessione qui', 'Mover sesión aquí'))}</span>
          </button>
          <button type="button" class="hig-btn hig-btn-secondary" id="hig-btn-close">
            <i class="fas fa-xmark"></i>
            <span>${esc(tr('Close tab', 'Chiudi scheda', 'Cerrar pestaña'))}</span>
          </button>
        </div>`;
    }

    const overlay = document.createElement('div');
    overlay.id = OVERLAY_ID;
    overlay.setAttribute('role', 'dialog');
    overlay.setAttribute('aria-modal', 'true');
    overlay.innerHTML = `
      <div class="${cardClass}">
        <div class="hig-header">
          <div class="hig-logo-wrap">
            <div class="hig-logo-ring"></div>
            <img src="/assets/Hecos_Logo_SQR_NBG_LogoOnly.png" alt="Hecos" onerror="this.style.display='none'">
          </div>
          <div class="hig-title-group">
            <div class="hig-brand-row">
              <span class="hig-brand">HECOS</span>
              <span class="hig-pill"><span class="hig-pill-dot"></span>${esc(pillText)}</span>
            </div>
            <div class="hig-subtitle">${esc(subtitle)}</div>
          </div>
        </div>
        <p class="hig-desc">${desc}</p>
        ${buildConsoleHtml(data, mode)}
        ${actionsHtml}
        <div class="hig-footer">
          <span>${esc(tr('Configurable in Hub → Web Server → Single-Window Mode (per device)', 'Configurabile in Hub → Server Web → Finestra Singola (per device)', 'Configurable en Hub → Servidor Web → Ventana Única (por dispositivo)'))}</span>
          <span>Local-First Guard</span>
        </div>
      </div>
    `;

    (document.body || document.documentElement).appendChild(overlay);

    const claimBtn = overlay.querySelector('#hig-btn-claim');
    if (claimBtn) {
      claimBtn.onclick = async () => {
        claimBtn.disabled = true;
        const ok = await claimSession(false);
        if (!ok) claimBtn.disabled = false;
      };
    }

    const reclaimBtn = overlay.querySelector('#hig-btn-reclaim');
    if (reclaimBtn) {
      reclaimBtn.onclick = async () => {
        reclaimBtn.disabled = true;
        await claimSession(true);
      };
    }

    const stayBtn = overlay.querySelector('#hig-btn-stay');
    if (stayBtn) {
      stayBtn.onclick = () => {
        _mode = 'closed';
        stopLocalMediaAndStreams();
        closeSSEConnections();
        try { window.close(); } catch (_) {}
        renderModal('closed', data);
      };
    }

    const closeBtn = overlay.querySelector('#hig-btn-close');
    if (closeBtn) {
      closeBtn.onclick = () => {
        try { window.close(); } catch (_) {}
      };
    }
  }

  function handleEviction(data) {
    _mode = 'evicted';
    stopLocalMediaAndStreams();
    closeSSEConnections();
    const normalized = data && data.active ? data : {
      evicted_by: {
        browser_label: (data && data.by_browser) || tr('another browser', 'un altro browser', 'otro navegador'),
        page: (data && data.by_page) || 'webui',
        user: (data && data.by_user) || '',
        host: (data && data.by_host) || '',
        ip: (data && data.by_ip) || '',
      },
      self_info: { page: pageType },
      cdp: (data && data.cdp) || {},
    };
    renderModal('evicted', normalized);
    try { window.close(); } catch (_) {}
  }

  async function doCheckin() {
    if (_mode === 'closed') return;
    try {
      const resp = await fetch('/api/session/guard/checkin', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        cache: 'no-store',
        body: JSON.stringify({
          tab_id: tabId,
          page: pageType,
          visibility: document.hidden ? 'hidden' : 'visible',
        }),
      });
      if (!resp.ok) return;
      const data = await resp.json();
      if (!data || !data.ok) return;

      if (data.self_info && data.self_info.client_tag) {
        _clientTag = data.self_info.client_tag;
      }

      if (!data.enabled || data.status === 'disabled' || data.status === 'owner') {
        if (_mode === 'conflict') {
          removeOverlay();
          _mode = 'ok';
        } else if (_mode === 'evicted' && !data.enabled) {
          window.location.reload();
        }
        return;
      }

      if (data.status === 'conflict') {
        stopLocalMediaAndStreams();
        _mode = 'conflict';
        renderModal('conflict', data);
        return;
      }

      if (data.status === 'evicted') {
        if (_mode !== 'evicted') {
          postBC('evicted', data);
          handleEviction(data);
        }
      }
    } catch (_) {
      // Server booting or temporarily unreachable — ignore quietly
    }
  }

  async function claimSession(reloadAfter) {
    try {
      const resp = await fetch('/api/session/guard/claim', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        cache: 'no-store',
        body: JSON.stringify({
          tab_id: tabId,
          page: pageType,
          visibility: document.hidden ? 'hidden' : 'visible',
        }),
      });
      if (!resp.ok) return false;
      const data = await resp.json();
      if (!data || !data.ok) return false;

      if (data.self_info && data.self_info.client_tag) {
        _clientTag = data.self_info.client_tag;
      }
      _mode = 'ok';
      postBC('claimed', {});
      if (reloadAfter) {
        window.location.reload();
        return true;
      }
      removeOverlay();
      return true;
    } catch (_) {
      return false;
    }
  }

  function releaseTab() {
    try {
      const payload = JSON.stringify({ tab_id: tabId, page: pageType });
      if (navigator.sendBeacon) {
        const blob = new Blob([payload], { type: 'application/json' });
        navigator.sendBeacon('/api/session/guard/release', blob);
      } else {
        fetch('/api/session/guard/release', {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: payload,
          keepalive: true,
        }).catch(() => {});
      }
    } catch (_) {}
  }

  // Hook into Hecos SSE event bus for instant eviction (<100ms)
  window._hecosSSEHandlers = window._hecosSSEHandlers || {};
  window._hecosSSEHandlers.session_evicted = function (ev) {
    if (!ev || !_clientTag) return;
    if (ev.target_client_tag && ev.target_client_tag !== _clientTag) return;
    if (_mode === 'evicted' || _mode === 'closed') return;
    postBC('evicted', ev);
    handleEviction(ev);
  };

  window.HecosInstanceGuard = {
    check: doCheckin,
    claim: claimSession,
    getPageType: () => pageType,
    getClientTag: () => _clientTag,
  };

  // Start immediately (so conflict modal shows fast on open)
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => {
      ensureCss();
      doCheckin();
    });
  } else {
    ensureCss();
    doCheckin();
  }

  _timerId = setInterval(doCheckin, CHECKIN_INTERVAL_MS);

  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && _mode !== 'closed') {
      doCheckin();
    }
  });

  window.addEventListener('pagehide', releaseTab);
  window.addEventListener('beforeunload', () => {
    if (_timerId) clearInterval(_timerId);
    releaseTab();
  });
})();
