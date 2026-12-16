// chat_html_preview.js — Persistent Static vs Live Dynamic HTML Preview Manager
(function () {
  if (window.HecosHtmlPreview) return;

  const STORAGE_KEY = 'hecos_html_preview_mode';
  const FIT_STORAGE_KEY = 'hecos_html_preview_fit';
  const VIRTUAL_W = 1280;
  const VIRTUAL_H = 820;
  const _watchers = new Map();
  let _memMode = 'static';
  let _memFit = true;
  try {
    if (localStorage.getItem(STORAGE_KEY) === 'dynamic') _memMode = 'dynamic';
    if (localStorage.getItem(FIT_STORAGE_KEY) === 'false') _memFit = false;
  } catch (e) {}

  function getFit() {
    try {
      const saved = localStorage.getItem(FIT_STORAGE_KEY);
      if (saved === 'false' || saved === 'true') _memFit = (saved === 'true');
    } catch (e) {}
    return _memFit;
  }

  function applyViewportFit(box) {
    if (!box) return;
    const fitOn = getFit();
    const isExpanded = box.classList.contains('expanded');
    const fitBtn = box.querySelector('.chat-preview-fit-btn');
    const bodyEl = box.querySelector('.chat-html-preview-body');
    const iframe = document.getElementById(box.dataset.iframeId || '') || box.querySelector('iframe');
    box.classList.toggle('is-fit', fitOn);
    if (fitBtn) {
      fitBtn.classList.toggle('is-active', fitOn);
      fitBtn.innerHTML = fitOn
        ? '<i class="fas fa-desktop"></i> Fit Page'
        : '<i class="fas fa-expand"></i> 1:1';
    }
    if (!bodyEl || !iframe) return;
    if (!fitOn || isExpanded) {
      iframe.style.transform = '';
      bodyEl.style.height = '';
      bodyEl.style.overflow = '';
      return;
    }
    const availW = bodyEl.clientWidth || box.clientWidth || 780;
    const scale = Math.min(1, Math.max(0.28, availW / VIRTUAL_W));
    iframe.style.transform = `scale(${scale.toFixed(4)})`;
    bodyEl.style.height = `${Math.round(VIRTUAL_H * scale)}px`;
    bodyEl.style.overflow = 'hidden';
  }

  function toggleFit() {
    _memFit = !getFit();
    try {
      localStorage.setItem(FIT_STORAGE_KEY, _memFit ? 'true' : 'false');
    } catch (e) {}
    document.querySelectorAll('.chat-html-preview').forEach((b) => applyViewportFit(b));
    return _memFit;
  }

  function getMode() {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved === 'dynamic' || saved === 'static') _memMode = saved;
    } catch (e) {}
    return _memMode;
  }

  function setMode(mode) {
    const clean = mode === 'dynamic' ? 'dynamic' : 'static';
    _memMode = clean;
    try {
      localStorage.setItem(STORAGE_KEY, clean);
    } catch (e) {}
    syncAll();
    return clean;
  }

  function toggleMode() {
    return setMode(getMode() === 'dynamic' ? 'static' : 'dynamic');
  }

  function _clearWatcher(boxId) {
    if (_watchers.has(boxId)) {
      clearInterval(_watchers.get(boxId));
      _watchers.delete(boxId);
    }
  }

  function _withCacheBust(url) {
    if (!url) return url;
    const sep = url.includes('?') ? '&' : '?';
    return `${url}${sep}_t=${Date.now()}`;
  }

  function _withStaticFlag(url) {
    if (!url || !url.includes('/api/serve_html')) return url;
    if (url.includes('static=')) return url;
    const sep = url.includes('?') ? '&' : '?';
    return `${url}${sep}static=1`;
  }

  async function _syncBox(box, forceReload) {
    if (!box || !box.id) return;
    box.dataset.hpInit = '1';
    const mode = getMode();
    const isDyn = mode === 'dynamic';
    const iframe = document.getElementById(box.dataset.iframeId || '') || box.querySelector('iframe');
    const modeBtn = box.querySelector('.chat-preview-mode-btn');
    const metaEl = box.querySelector('.chat-preview-live-meta');
    const startBtn = box.querySelector('.chat-preview-start-btn');
    const staticSrc = box.dataset.staticSrc || (iframe ? iframe.getAttribute('src') : '');
    const docPath = box.dataset.docPath || '';

    box.classList.toggle('is-dynamic', isDyn);
    box.classList.toggle('is-static', !isDyn);
    applyViewportFit(box);
    if (modeBtn) {
      modeBtn.classList.toggle('is-dynamic', isDyn);
      modeBtn.innerHTML = isDyn
        ? '<i class="fas fa-bolt"></i> Live Dynamic'
        : '<i class="fas fa-lock"></i> Static Frame';
    }

    if (!isDyn) {
      _clearWatcher(box.id);
      box.dataset.lastSig = '';
      box.dataset.lastRunId = '';
      box.dataset.backendEntry = '';
      if (metaEl) metaEl.textContent = '🔒 Privacy Static';
      if (startBtn) startBtn.style.display = 'none';
      if (iframe) {
        iframe.setAttribute('sandbox', 'allow-same-origin');
        const curSrc = iframe.getAttribute('src') || '';
        const safeStaticUrl = _withStaticFlag(staticSrc);
        if (safeStaticUrl && (forceReload || curSrc.includes('/api/workspace/preview_proxy/'))) {
          iframe.setAttribute('src', forceReload ? _withCacheBust(safeStaticUrl) : safeStaticUrl);
        }
      }
      return;
    }

    if (iframe) {
      iframe.setAttribute('sandbox', 'allow-same-origin allow-scripts allow-forms allow-popups allow-modals');
    }

    async function _probeAndApply(allowSetNow) {
      if (!document.body.contains(box) || getMode() !== 'dynamic') {
        _clearWatcher(box.id);
        return;
      }
      try {
        const resp = await fetch(`/api/workspace/preview_target?path=${encodeURIComponent(docPath)}`);
        if (!resp.ok) {
          if (allowSetNow && iframe && staticSrc) {
            iframe.setAttribute('src', _withCacheBust(staticSrc));
          }
          if (metaEl) metaEl.textContent = '⚡ Live JS';
          return;
        }
        const info = await resp.json();
        const prevSig = box.dataset.lastSig || '';
        const prevRun = box.dataset.lastRunId || '';
        const newSig = String(info.signature || '');
        const newRun = String(info.run_id || '');
        const targetBase = (info.backend_running && info.proxy_url) ? info.proxy_url : staticSrc;
        box.dataset.backendEntry = info.backend_entry_path || '';

        if (startBtn) {
          startBtn.style.display = (!info.backend_running && info.backend_entry_path) ? 'inline-flex' : 'none';
        }
        if (metaEl) {
          metaEl.textContent = info.backend_running
            ? '⚡ Live Backend + Auto-Refresh'
            : '⚡ Live Dynamic + Auto-Refresh';
        }

        const changed = (prevSig && newSig !== prevSig) || (prevRun !== '' && newRun !== prevRun) || (!prevRun && newRun !== '');
        box.dataset.lastSig = newSig;
        box.dataset.lastRunId = newRun;

        if (iframe && (allowSetNow || changed)) {
          iframe.setAttribute('src', _withCacheBust(targetBase));
        }
      } catch (e) {
        if (allowSetNow && iframe && staticSrc) {
          iframe.setAttribute('src', _withCacheBust(staticSrc));
        }
      }
    }

    await _probeAndApply(true);
    _clearWatcher(box.id);
    const timer = setInterval(() => _probeAndApply(false), 2000);
    _watchers.set(box.id, timer);
  }

  async function startBackendForBox(boxId) {
    const box = document.getElementById(boxId);
    if (!box) return;
    const entry = box.dataset.backendEntry;
    const btn = box.querySelector('.chat-preview-start-btn');
    if (!entry) return;
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Starting...';
    }
    try {
      const resp = await fetch('/api/workspace/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: entry, mode: 'app', wait_seconds: 1.5 }),
      });
      await resp.json();
      await _syncBox(box, true);
    } catch (e) {
      if (window.showToast) window.showToast('Failed to start backend: ' + e, true);
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.innerHTML = '<i class="fas fa-play"></i> Start Backend';
      }
    }
  }

  function reloadBox(boxId) {
    const box = document.getElementById(boxId);
    if (box) _syncBox(box, true);
  }

  function syncAll() {
    document.querySelectorAll('.chat-html-preview').forEach((box) => _syncBox(box, true));
  }

  function initPending() {
    document.querySelectorAll('.chat-html-preview:not([data-hp-init])').forEach((box) => _syncBox(box, false));
  }

  function _attachObserver() {
    if (!document.body || typeof MutationObserver === 'undefined') return;
    initPending();
    const obs = new MutationObserver(() => initPending());
    obs.observe(document.body, { childList: true, subtree: true });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', _attachObserver);
  } else {
    _attachObserver();
  }
  window.addEventListener('resize', () => {
    document.querySelectorAll('.chat-html-preview').forEach((b) => applyViewportFit(b));
  });

  window.HecosHtmlPreview = {
    getMode,
    setMode,
    toggleMode,
    getFit,
    toggleFit,
    applyViewportFit,
    reloadBox,
    startBackendForBox,
    syncAll,
    initPending,
  };
})();
