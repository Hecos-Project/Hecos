// ── Repositories Management ──────────────────────────────────────────────────
window._hpmRepositories = window._hpmRepositories || [
  { name: 'Hecos Official', url: 'https://hecos-project.github.io/store/index.json' }
];
window._hpmActiveRepoUrl = window._hpmActiveRepoUrl || 'https://hecos-project.github.io/store/index.json';
window._hpmActiveStoreRef = window._hpmActiveStoreRef || 'main';
window._hpmStoreTags = window._hpmStoreTags || [];
window._hpmStoreTagsSupported = false;

window._hpmSanitizeRefClient = function (raw) {
  const cleaned = String(raw || '').trim();
  if (!cleaned || cleaned.toLowerCase() === 'main' || cleaned.toLowerCase() === 'latest') {
    return { ref: 'main', error: null };
  }
  if (cleaned.length > 128) {
    return { ref: '', error: _t('Tag/ref is too long (max 128 characters).', 'Tag/ref troppo lungo (max 128 caratteri).', 'Tag/ref demasiado largo (máx. 128 caracteres).') };
  }
  if (cleaned.includes('://') || /\s/.test(cleaned)) {
    return { ref: '', error: _t('Tag/ref cannot contain spaces or URLs.', 'Il tag non può contenere spazi o URL.', 'El tag no puede contener espacios ni URL.') };
  }
  if (!/^[A-Za-z0-9._/\-]+$/.test(cleaned) || /^[-/.]/.test(cleaned) || /[/.]$/.test(cleaned) || cleaned.endsWith('.lock') || cleaned.includes('..') || cleaned.includes('//') || cleaned.includes('@{')) {
    return { ref: '', error: _t('Invalid tag name. Allowed: letters, numbers, ., _, -, /', 'Nome tag non valido. Consentiti: lettere, numeri, ., _, -, /', 'Nombre de tag no válido. Permitidos: letras, números, ., _, -, /') };
  }
  return { ref: cleaned, error: null };
};

window.hpmPopulateRefSelect = function (tags, supported, activeRef) {
  const wrap = document.getElementById('hpm-store-ref-wrap');
  const sel = document.getElementById('hpm-store-ref-select');
  if (!wrap || !sel) return;

  if (!supported) {
    wrap.style.display = 'none';
    const customWrap = document.getElementById('hpm-store-ref-custom-wrap');
    if (customWrap) customWrap.style.display = 'none';
    return;
  }

  wrap.style.display = 'flex';
  const curRef = activeRef || window._hpmActiveStoreRef || 'main';
  const tagList = Array.isArray(tags) ? tags : [];

  sel.innerHTML = '';
  const mainOpt = document.createElement('option');
  mainOpt.value = 'main';
  mainOpt.textContent = _t('main (Latest)', 'main (Ultima)', 'main (Última)');
  sel.appendChild(mainOpt);

  tagList.forEach(tag => {
    const opt = document.createElement('option');
    opt.value = tag;
    opt.textContent = tag;
    sel.appendChild(opt);
  });

  if (curRef && curRef !== 'main' && !tagList.includes(curRef)) {
    const curCustomOpt = document.createElement('option');
    curCustomOpt.value = curRef;
    curCustomOpt.textContent = `${curRef} (${_t('custom', 'pers.', 'pers.')})`;
    sel.appendChild(curCustomOpt);
  }

  const customOpt = document.createElement('option');
  customOpt.value = '__custom__';
  customOpt.textContent = _t('Custom tag…', 'Tag personalizzato…', 'Tag personalizado…');
  sel.appendChild(customOpt);

  sel.value = curRef || 'main';
};

window.hpmLoadStoreTags = async function (repoUrl = null, forceRefresh = false) {
  const activeRepo = repoUrl || window._hpmActiveRepoUrl;
  const sel = document.getElementById('hpm-store-ref-select');
  try {
    let url = `/api/hpm/store/tags?refresh=${forceRefresh ? '1' : '0'}`;
    if (activeRepo) url += `&repo_url=${encodeURIComponent(activeRepo)}`;
    const resp = await fetch(url);
    if (!resp.ok) return;
    const data = await resp.json();
    if (!data || !data.ok) return;

    // Ignore stale response if user already switched repos
    if (activeRepo && window._hpmActiveRepoUrl && activeRepo !== window._hpmActiveRepoUrl) return;

    window._hpmStoreTagsSupported = !!data.supported;
    window._hpmStoreTags = Array.isArray(data.tags) ? data.tags : [];
    window.hpmPopulateRefSelect(window._hpmStoreTags, window._hpmStoreTagsSupported, window._hpmActiveStoreRef);

    if (sel && data.warning) {
      sel.title = data.warning;
    } else if (sel) {
      sel.title = _t('Select a release tag snapshot or use main (Latest)', 'Seleziona uno snapshot tag o usa main (Ultima)', 'Selecciona un snapshot de tag o usa main (Última)');
    }
  } catch (err) {
    console.debug('[HPM] Could not load store tags:', err);
  }
};

window.hpmSelectStoreRef = async function (val) {
  const customWrap = document.getElementById('hpm-store-ref-custom-wrap');
  const customInput = document.getElementById('hpm-store-ref-custom-input');

  if (val === '__custom__') {
    if (customWrap) customWrap.style.display = 'flex';
    if (customInput) {
      customInput.value = (window._hpmActiveStoreRef && window._hpmActiveStoreRef !== 'main') ? window._hpmActiveStoreRef : '';
      customInput.focus();
      customInput.select();
    }
    return;
  }

  if (customWrap) customWrap.style.display = 'none';
  if (typeof window.hpmStoreResetSelection === 'function') {
    window.hpmStoreResetSelection();
  }
  const nextRef = String(val || 'main').trim() || 'main';
  await window.hpmStoreLoad(false, null, nextRef);
};

window.hpmCancelCustomStoreRef = function () {
  const customWrap = document.getElementById('hpm-store-ref-custom-wrap');
  const sel = document.getElementById('hpm-store-ref-select');
  if (customWrap) customWrap.style.display = 'none';
  if (sel) sel.value = window._hpmActiveStoreRef || 'main';
};

window.hpmApplyCustomStoreRef = async function () {
  const customInput = document.getElementById('hpm-store-ref-custom-input');
  const customWrap = document.getElementById('hpm-store-ref-custom-wrap');
  if (!customInput) return;

  const { ref, error } = window._hpmSanitizeRefClient(customInput.value);
  if (error) {
    if (typeof _hpmStoreShowRefBanner === 'function') {
      _hpmStoreShowRefBanner(error, 'error', window._hpmActiveStoreRef !== 'main');
    }
    customInput.focus();
    return;
  }

  if (customWrap) customWrap.style.display = 'none';
  if (typeof window.hpmStoreResetSelection === 'function') {
    window.hpmStoreResetSelection();
  }
  await window.hpmStoreLoad(true, null, ref);
};

window.hpmResetStoreRef = async function () {
  const customWrap = document.getElementById('hpm-store-ref-custom-wrap');
  if (customWrap) customWrap.style.display = 'none';
  if (typeof window.hpmStoreResetSelection === 'function') {
    window.hpmStoreResetSelection();
  }
  await window.hpmStoreLoad(false, null, 'main');
};

window.hpmGetRepoLabel = function (repoOrUrl) {
  if (!repoOrUrl) return 'Default Repository';
  if (typeof repoOrUrl === 'object' && repoOrUrl !== null) {
    if (repoOrUrl.name && repoOrUrl.name.trim()) return repoOrUrl.name.trim();
    repoOrUrl = repoOrUrl.url || '';
  }

  const url = String(repoOrUrl).trim();
  // Check if known in window._hpmRepositories list
  if (Array.isArray(window._hpmRepositories)) {
    const match = window._hpmRepositories.find(r => (typeof r === 'object' ? r.url : r) === url);
    if (match && typeof match === 'object' && match.name && match.name.trim()) {
      return match.name.trim();
    }
  }

  if (url === 'https://hecos-project.github.io/store/index.json' || url.includes('Hecos-Packages')) {
    return 'Hecos Official';
  }

  // GitHub repository auto-name
  const ghMatch = url.match(/github\.com\/[^/]+\/([^/#?]+)/i) || url.match(/raw\.githubusercontent\.com\/[^/]+\/([^/#?]+)/i);
  if (ghMatch) {
    let repoName = ghMatch[1];
    if (repoName.endsWith('.git')) repoName = repoName.slice(0, -4);
    return repoName;
  }

  // Local path auto-name
  if (url.includes('\\') || url.includes('/')) {
    const parts = url.replace(/\\/g, '/').split('/').filter(Boolean);
    const last = parts[parts.length - 1];
    if (last && !last.endsWith('.json')) return last;
    if (parts.length > 1) {
      const prev = parts[parts.length - 2];
      if (prev && !['store', 'packages'].includes(prev.toLowerCase())) return prev;
    }
  }

  try {
    const u = new URL(url);
    const pathSnippet = u.pathname.length > 25 ? '...' + u.pathname.slice(-22) : u.pathname;
    return `${u.hostname}${pathSnippet}`;
  } catch (_) {
    return url.length > 35 ? url.slice(0, 15) + '...' + url.slice(-15) : url;
  }
};

window.hpmUpdateRepoNameDisplay = function (url) {
  const activeUrl = url || window._hpmActiveRepoUrl;
  const nameEl = document.getElementById('hpm-store-repo-name-text');
  const badgeEl = document.getElementById('hpm-store-active-repo-badge');
  const name = window.hpmGetRepoLabel(activeUrl);

  if (nameEl) {
    nameEl.textContent = name;
  }
  if (badgeEl) {
    badgeEl.title = `Active Repository: ${name}\nURL: ${activeUrl}`;
  }
};

window.hpmPopulateRepoSelect = function (selectId) {
  const el = typeof selectId === 'string' ? document.getElementById(selectId) : selectId;
  if (!el) return;
  const rawRepos = window._hpmRepositories || [];
  const repos = rawRepos.map((r, i) => {
    if (typeof r === 'object' && r !== null) {
      return { name: r.name || window.hpmGetRepoLabel(r.url), url: r.url };
    }
    return { name: window.hpmGetRepoLabel(r), url: String(r) };
  });

  const active = window._hpmActiveRepoUrl || (repos[0] ? repos[0].url : '');

  el.innerHTML = '';
  repos.forEach(repo => {
    const opt = document.createElement('option');
    opt.value = repo.url;
    opt.textContent = repo.url;
    opt.title = `${repo.name}\n${repo.url}`;
    if (repo.url === active) opt.selected = true;
    el.appendChild(opt);
  });

  // Badge displays the clean friendly name:
  window.hpmUpdateRepoNameDisplay(active);
};

window.hpmLoadRepositories = async function () {
  try {
    const resp = await fetch('/api/hpm/settings/repositories');
    if (!resp.ok) return;
    const data = await resp.json();
    if (data.ok && Array.isArray(data.repositories)) {
      window._hpmRepositories = data.repositories;
      const firstUrl = typeof data.repositories[0] === 'object' ? data.repositories[0].url : data.repositories[0];
      window._hpmActiveRepoUrl = data.active_repository || firstUrl || '';

      if (window.cfg) {
        window.cfg.hpm = window.cfg.hpm || {};
        window.cfg.hpm.repositories = data.repositories.map(r => (r && typeof r === 'object') ? { name: r.name || '', url: r.url || '' } : r);
        window.cfg.hpm.store_catalog_url = window._hpmActiveRepoUrl;
      }

      // Update store select dropdown & active badge
      window.hpmPopulateRepoSelect('hpm-store-repo-select');
    }
  } catch (err) {
    console.warn('[HPM] Failed to load repositories:', err);
  }
};

window.hpmSelectRepository = async function (url) {
  if (!url) return;
  window._hpmActiveRepoUrl = url;
  window._hpmActiveStoreRef = 'main';
  window._hpmStoreTags = [];
  window._hpmStoreTagsSupported = false;
  const customWrap = document.getElementById('hpm-store-ref-custom-wrap');
  if (customWrap) customWrap.style.display = 'none';
  if (typeof window.hpmPopulateRefSelect === 'function') {
    window.hpmPopulateRefSelect([], false, 'main');
  }
  if (typeof window.hpmStoreResetSelection === 'function') {
    window.hpmStoreResetSelection();
  }

  // Immediately update badge display to reflect friendly name
  window.hpmUpdateRepoNameDisplay(url);

  // Sync store select element in DOM
  const sel = document.getElementById('hpm-store-repo-select');
  if (sel && sel.value !== url) sel.value = url;

  if (window.cfg) {
    window.cfg.hpm = window.cfg.hpm || {};
    window.cfg.hpm.store_catalog_url = url;
  }

  // Persist active repo to backend
  try {
    const res = await fetch('/api/hpm/settings/active_repository', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ active_repository: url }),
    });
    const resData = await res.json();
    if (resData && resData.ok && resData.active_repository) {
      window._hpmActiveRepoUrl = resData.active_repository;
      if (window.cfg && window.cfg.hpm) {
        window.cfg.hpm.store_catalog_url = resData.active_repository;
      }
    }
  } catch (e) {
    console.warn('[HPM] Failed to save active repository:', e);
  }

  // Reload store catalog & tags from new repo
  if (typeof window.hpmLoadStoreTags === 'function') {
    window.hpmLoadStoreTags(url, false);
  }
  if (typeof window.hpmStoreLoad === 'function') {
    await window.hpmStoreLoad(true, url, 'main');
  }
};

window.hpmStoreLoad = async function (forceRefresh = false, repoUrl = null, refOverride = null) {
  const prevRef = window._hpmActiveStoreRef || 'main';
  const prevCatalog = window.HPM_STORE_STATE?.catalog || null;
  const activeRepo = repoUrl || window._hpmActiveRepoUrl;
  const targetRef = (refOverride !== null && refOverride !== undefined)
    ? (String(refOverride).trim() || 'main')
    : prevRef;

  if (forceRefresh && typeof window.hpmLoadStoreTags === 'function' && refOverride === null) {
    window.hpmLoadStoreTags(activeRepo, true);
  }

  _hpmStoreShowLoading();
  try {
    let url = `/api/hpm/store/catalog?refresh=${forceRefresh ? '1' : '0'}`;
    if (activeRepo) {
      url += `&repo_url=${encodeURIComponent(activeRepo)}`;
    }
    if (targetRef && targetRef !== 'main') {
      url += `&ref=${encodeURIComponent(targetRef)}`;
    }
    const resp = await fetch(url);
    const data = await resp.json();
    if (!data.ok) {
      // Resilient handling for invalid / missing / unsupported tags — never leave Store stuck
      if (data.invalid_ref || data.ref_not_found || data.unsupported_ref) {
        const errText = data.error || _t(`Tag '${targetRef}' could not be loaded.`, `Impossibile caricare il tag '${targetRef}'.`, `No se pudo cargar el tag '${targetRef}'.`);
        window._hpmActiveStoreRef = prevCatalog ? prevRef : 'main';
        if (typeof window.hpmPopulateRefSelect === 'function') {
          window.hpmPopulateRefSelect(window._hpmStoreTags, window._hpmStoreTagsSupported, window._hpmActiveStoreRef);
        }
        if (prevCatalog && (!window.HPM_STORE_STATE.loadedRepoUrl || window.HPM_STORE_STATE.loadedRepoUrl === activeRepo)) {
          _hpmStoreBuildTypeFilters(prevCatalog.packages || []);
          _hpmStoreApplyFilters();
          if (typeof _hpmStoreShowRefBanner === 'function') {
            _hpmStoreShowRefBanner(errText, 'error', window._hpmActiveStoreRef !== 'main');
          }
          return;
        }
        if (targetRef !== 'main') {
          await window.hpmStoreLoad(false, activeRepo, 'main');
          if (typeof _hpmStoreShowRefBanner === 'function') {
            _hpmStoreShowRefBanner(`${errText} ${_t('Showing main (Latest) instead.', 'Mostro main (Ultima) come fallback.', 'Mostrando main (Última) en su lugar.')}`, 'error', false);
          }
          return;
        }
      }
      throw new Error(data.error || 'Unknown error');
    }

    const activeRef = data.active_ref || targetRef || 'main';
    window._hpmActiveStoreRef = activeRef;
    if (typeof window.hpmPopulateRefSelect === 'function' && window._hpmStoreTagsSupported) {
      window.hpmPopulateRefSelect(window._hpmStoreTags, true, activeRef);
    }

    const catalog = data.catalog;
    window.HPM_STORE_STATE.catalog = catalog;
    window.HPM_STORE_STATE.loadedRepoUrl = activeRepo;
    window.HPM_STORE_STATE.loadedRef = activeRef;
    window.HPM_STORE_STATE.filtered = catalog.packages || [];

    if (data.offline) _hpmStoreShowBanner('⚠️ Offline mode — showing cached catalog', 'warning');
    else if (typeof _hpmStoreHideBanner === 'function') _hpmStoreHideBanner();

    if (typeof _hpmStoreShowRefBanner === 'function' && typeof _hpmStoreHideRefBanner === 'function') {
      if (activeRef && activeRef !== 'main') {
        _hpmStoreShowRefBanner(
          _t(
            `Viewing frozen snapshot tag: ${activeRef}. Downloads are pinned to this version.`,
            `Visualizzazione snapshot del tag: ${activeRef}. I download puntano a questa versione fissa.`,
            `Viendo snapshot del tag: ${activeRef}. Las descargas están fijadas a esta versión.`
          ),
          'snapshot',
          true
        );
      } else {
        _hpmStoreHideRefBanner();
      }
    }

    _hpmStoreBuildTypeFilters(catalog.packages || []);
    _hpmStoreApplyFilters();
    if (typeof window.hpmUpdateCount === 'function') {
      window.hpmUpdateCount('store', (catalog.packages || []).length);
    }
    if (typeof window.hpmStoreUpdateSelectionUI === 'function') {
      window.hpmStoreUpdateSelectionUI();
    }
  } catch (err) {
    _hpmStoreShowError(err.message);
  }
};

window._hpmStoreStreamInstallRequest = async function (pkg, { allowUnsigned = false, skipDepCheck = false, onEvent = null } = {}) {
  let donePayload = null;
  let errorPayload = null;
  let sawError = false;

  const dispatchEvent = (evtName, rawData) => {
    if (!evtName || !rawData) return;
    let payload;
    try {
      payload = JSON.parse(rawData);
    } catch (_) {
      return;
    }
    if (evtName === 'done') donePayload = payload;
    if (evtName === 'error') {
      sawError = true;
      errorPayload = payload;
    }
    if (typeof onEvent === 'function') onEvent(evtName, payload);
  };

  try {
    const resp = await fetch('/api/hpm/store/install', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        id: pkg.id,
        download_url: pkg.download_url,
        repo_url: window._hpmActiveRepoUrl || '',
        allow_unsigned: allowUnsigned,
        skip_dep_check: skipDepCheck,
      }),
    });

    if (!resp.ok || !resp.body) {
      let errMsg = `HTTP ${resp.status}`;
      try {
        const errJson = await resp.json();
        if (errJson && errJson.error) errMsg = errJson.error;
      } catch (_) {}
      const payload = { message: errMsg };
      if (typeof onEvent === 'function') onEvent('error', payload);
      return { ok: false, error: errMsg, errorPayload: payload };
    }

    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let event = null;
    let dataStr = null;

    const processLine = (rawLine) => {
      const line = rawLine.replace(/\r$/, '');
      if (line.startsWith('event: ')) event = line.slice(7).trim();
      else if (line.startsWith('data: ')) dataStr = line.slice(6).trim();
      if (event && dataStr) {
        dispatchEvent(event, dataStr);
        event = null;
        dataStr = null;
      }
    };

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop();
      lines.forEach(processLine);
    }
    if (buffer.trim()) processLine(buffer);

    if (sawError || !donePayload) {
      return {
        ok: false,
        error: (errorPayload && errorPayload.message) || 'Installation failed.',
        errorPayload,
      };
    }
    return { ok: true, donePayload };
  } catch (err) {
    const payload = { message: err.message };
    if (typeof onEvent === 'function') onEvent('error', payload);
    return { ok: false, error: err.message, errorPayload: payload };
  }
};


// ── Filtering & Search ────────────────────────────────────────────────────────
window.hpmStoreInstall = async function (pkgId, downloadUrl, pkgName, skipDepsCheck = false) {
  if (window._hpmStoreInstallRunning) return;
  await _doSingleInstall(pkgId, downloadUrl, pkgName, skipDepsCheck);
  if (window.hpmStoreReloadRemote) window.hpmStoreReloadRemote();
};

async function _doSingleInstall(pkgId, downloadUrl, pkgName, skipDepCheck = false) {
  const modal   = document.getElementById('hpm-store-progress-modal');
  const card    = document.getElementById('hpm-store-progress-card');
  const bar     = document.getElementById('hpm-store-progress-bar');
  const msg     = document.getElementById('hpm-store-progress-msg');
  const logEl   = document.getElementById('hpm-store-progress-log');
  const queueEl = document.getElementById('hpm-store-progress-queue');
  const title   = document.getElementById('hpm-store-progress-title');
  const icon    = document.getElementById('hpm-store-progress-icon');
  const hintEl  = document.getElementById('hpm-store-progress-hint');
  if (!modal) return;

  modal.style.display = 'flex';
  modal.ondblclick = function() { this.style.display = 'none'; };
  if (card) card.style.maxWidth = '460px';
  if (queueEl) { queueEl.innerHTML = ''; queueEl.style.display = 'none'; }
  if (hintEl) hintEl.style.display = 'none';
  bar.style.width = '10%';
  bar.style.background = '';
  title.textContent = `Installing ${pkgName}…`;
  msg.textContent   = 'Connecting to store…';
  if (logEl) { logEl.textContent = ''; logEl.style.display = 'none'; }
  icon.innerHTML    = '<i class="fas fa-download" style="color:var(--accent);"></i>';

  const allowUnsigned = document.getElementById('hpm-allow-unsigned')?.checked || false;

  await window._hpmStoreStreamInstallRequest(
    { id: pkgId, download_url: downloadUrl, name: pkgName },
    {
      allowUnsigned,
      skipDepCheck,
      onEvent: (evt, payload) => {
        _hpmStoreHandleSSE(evt, payload, bar, msg, logEl, title, icon, modal, pkgId, downloadUrl, pkgName);
      },
    }
  );
}

function _hpmStoreHandleSSE(event, payload, bar, msg, logEl, title, icon, modal, pkgId, downloadUrl, pkgName) {
  if (event === 'progress') {
    if (payload.step === 'pip_log') {
        // Row 2 only — pip log lines scroll through without touching row 1
        if (logEl) {
            logEl.textContent = payload.message || '';
            logEl.style.display = payload.message ? 'block' : 'none';
        }
    } else {
        // Row 1 — step label with real percentage
        msg.textContent = payload.message || '';
        if (payload.percent != null && !isNaN(payload.percent)) {
            const p = Math.min(100, Math.max(5, Math.round(payload.percent)));
            bar.style.width = `${p}%`;
            title.textContent = `Installing ${pkgName}… (${p}%)`;
        } else {
            bar.style.width = payload.step === 'download' ? '25%' : '75%';
        }
        // Row 2 — clear pip log when a new major step begins
        if (logEl) {
            logEl.textContent = '';
            logEl.style.display = 'none';
        }
    }
  } else if (event === 'done') {
    bar.style.width    = '100%';
    msg.textContent    = payload.message || _t('Done!', 'Fatto!', '¡Hecho!');
    icon.innerHTML     = '<i class="fas fa-check-circle" style="color:var(--accent);"></i>';
    title.textContent  = _t('Installed Successfully!', 'Installato con successo!', '¡Instalado con éxito!');
    
    const hintEl = document.getElementById('hpm-store-progress-hint');
    if (hintEl) hintEl.style.display = 'block';

    let extraHTML = '';
    if (payload.install_path) {
        const lblPath = _t('Installed in:', 'Installato in:', 'Instalado en:');
        extraHTML += `<div style="margin-top:12px; font-size: 1.05em; color: var(--text);">${lblPath}<br><code style="display:inline-block; margin-top:4px; color:var(--accent); background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.1); padding: 4px 8px; border-radius: 6px;">${payload.install_path}</code></div>`;
    }
    if (payload.config_panel) {
        const lblCfg = _t('Available in the Configuration menu', 'Disponibile nel menu Configurazione', 'Disponible en el menú Configuración');
        extraHTML += `<div style="margin-top:8px; font-size: 1em; color: var(--muted);"><i class="fas fa-cogs" style="margin-right:4px;"></i>${lblCfg}</div>`;
    }
    if (payload.pip_installed && payload.pip_installed.length > 0) {
        const lblPip = _t('Installed PIP dependencies:', 'Dipendenze PIP installate:', 'Dependencias PIP instaladas:');
        extraHTML += `<div style="margin-top:8px; font-size: 1em; color: var(--text);"><i class="fab fa-python" style="margin-right:4px;color:#f59e0b;"></i>${lblPip} <span style="color:var(--muted);">${payload.pip_installed.join(', ')}</span></div>`;
    }
    if (payload.pip_failures && payload.pip_failures.length > 0) {
        const lblPipFail = _t('Failed PIP dependencies:', 'Dipendenze PIP non installate:', 'Dependencias PIP fallidas:');
        extraHTML += `<div style="margin-top:4px; font-size: 1em; color: #ef4444;"><i class="fas fa-exclamation-triangle" style="margin-right:4px;"></i>${lblPipFail} <span>${payload.pip_failures.join(', ')}</span></div>`;
    }
    if (extraHTML) {
        msg.innerHTML = (payload.message || _t('Done!', 'Fatto!', '¡Hecho!')) + extraHTML;
    }

    const sound = localStorage.getItem('hpm_install_sound') || 'success.mp3';
    if (sound !== 'none') {
        if (sound.startsWith('custom|')) {
            const path = sound.substring(7);
            new Audio('/api/local_file?path=' + encodeURIComponent(path)).play().catch(() => {});
        } else {
            new Audio(`/static/sounds/${sound}`).play().catch(() => {});
        }
    }

    // ── Save NEW badge for Central Hub ──────────────────────────────────────
    if (payload.config_panel) {
        let newPanels = [];
        let newPanelsTs = {};
        try { newPanels = JSON.parse(localStorage.getItem('hpm_new_panels') || '[]'); } catch(e) {}
        try { newPanelsTs = JSON.parse(localStorage.getItem('hpm_new_panels_ts') || '{}'); } catch(e) {}
        
        const tabId = payload.config_panel || payload.id;
        const pkgId = payload.id || '';
        const now = Date.now();
        for (const key of [tabId, pkgId]) {
            if (key) {
                if (!newPanels.includes(key)) newPanels.push(key);
                newPanelsTs[key] = now;
            }
        }
        
        try {
            localStorage.setItem('hpm_new_panels', JSON.stringify(newPanels));
            localStorage.setItem('hpm_new_panels_ts', JSON.stringify(newPanelsTs));
        } catch(e) {}
    }
    // ────────────────────────────────────────────────────────────────────────

    // Refresh store without closing modal automatically
    window.hpmStoreLoad();
    if (typeof window.hpmLoadPackages === 'function') window.hpmLoadPackages(true);
    if (typeof window.hpmRefreshConfigHub === 'function') window.hpmRefreshConfigHub();

    // ── Show Restart prompt if backend routes need a fresh boot (Removed) ────
    if (payload.requires_restart && typeof window.hpmSignalRestartPending === 'function') {
      window.hpmSignalRestartPending();
    }
    // ────────────────────────────────────────────────────────────────────────
  } else if (event === 'error') {
    if (payload.missing_deps && payload.missing_deps.length > 0) {
      bar.style.width      = '100%';
      bar.style.background = '#f59e0b';
      icon.innerHTML       = '<i class="fas fa-exclamation-triangle" style="color:#f59e0b;animation:pulse 1.5s infinite;"></i>';
      title.textContent    = _t('Missing Dependencies', 'Dipendenze Mancanti', 'Dependencias Faltantes');
      
      const lblMissing = _t('Missing required modules:', 'Moduli richiesti mancanti:', 'Módulos requeridos faltantes:');
      const question = _t('Do you want to install them automatically?', 'Vuoi installarli automaticamente?', '¿Quieres instalarlos automáticamente?');
      
      msg.innerHTML = `
        <div style="font-size:1.05em; margin-bottom:12px; color:var(--text);">${question}</div>
        <div style="font-size:1em; color:var(--muted); margin-bottom:20px;">
          <i class="fas fa-box-open" style="margin-right:6px;"></i>${lblMissing} <b style="color:var(--text);">${payload.missing_deps.join(', ')}</b>
        </div>
        <div style="display:flex; gap:10px; justify-content:center;">
          <button id="hpm-dep-install-all" style="background:linear-gradient(135deg,var(--accent),var(--accent2,#7c3aed));color:#fff;border:none;padding:10px 18px;border-radius:8px;font-weight:700;cursor:pointer;flex:1;">
            <i class="fas fa-download" style="margin-right:6px;"></i> ${_t('Install All', 'Installa Tutto', 'Instalar Todo')}
          </button>
          <button id="hpm-dep-install-only" style="background:rgba(255,255,255,0.05);color:var(--text);border:1px solid rgba(255,255,255,0.1);padding:10px 18px;border-radius:8px;font-weight:600;cursor:pointer;flex:1;">
            ${_t('Install Only', 'Installa Solo', 'Instalar Solo')}
          </button>
        </div>
      `;
      
      modal.ondblclick = null;
      
      document.getElementById('hpm-dep-install-all').onclick = async () => {
        try {
          msg.innerHTML = `<div style="padding:10px;"><i class="fas fa-spinner fa-spin" style="margin-right:6px;"></i> ${_t('Resolving...', 'Risoluzione in corso...', 'Resolviendo...')}</div>`;
          let catUrl = '/api/hpm/store/catalog?refresh=1';
          if (window._hpmActiveRepoUrl) catUrl += '&repo_url=' + encodeURIComponent(window._hpmActiveRepoUrl);
          if (window._hpmActiveStoreRef && window._hpmActiveStoreRef !== 'main') catUrl += '&ref=' + encodeURIComponent(window._hpmActiveStoreRef);
          const catResp = await fetch(catUrl);
          const catData = await catResp.json();
          if (catData && catData.catalog && catData.catalog.packages) {
            const unresolved = [];
            for (const d of payload.missing_deps) {
              const depPkg = catData.catalog.packages.find(p => p.id === d);
              if (depPkg) {
                await _doSingleInstall(depPkg.id, depPkg.download_url, depPkg.name);
              } else {
                unresolved.push(d);
              }
            }
            if (unresolved.length > 0) {
              bar.style.width = '100%';
              bar.style.background = '#f59e0b';
              icon.innerHTML = '<i class="fas fa-exclamation-triangle" style="color:#f59e0b;"></i>';
              title.textContent = _t('Unresolved Dependencies', 'Dipendenze non trovate', 'Dependencias no encontradas');
              const listHtml = unresolved.map(x => `<b>${x}</b>`).join(', ');
              msg.innerHTML = `
                <div style="font-size:0.95em; margin-bottom:14px; color:var(--text);">
                  ${_t('Not found in the Store catalog (may be a pip package or missing repo entry):', 'Non trovate nel catalogo dello Store (potrebbe essere un pacchetto pip o mancante nel repository):', 'No encontradas en el catálogo del Store (puede ser un paquete pip o faltar en el repositorio):')} ${listHtml}
                </div>
                <div style="display:flex; gap:10px; justify-content:center;">
                  <button id="hpm-dep-force-only" style="background:linear-gradient(135deg,var(--accent),var(--accent2,#7c3aed));color:#fff;border:none;padding:10px 18px;border-radius:8px;font-weight:700;cursor:pointer;flex:1;">
                    ${_t('Install Only Anyway', 'Installa comunque solo questo', 'Instalar igualmente')}
                  </button>
                  <button id="hpm-dep-close" style="background:rgba(255,255,255,0.05);color:var(--text);border:1px solid rgba(255,255,255,0.1);padding:10px 18px;border-radius:8px;font-weight:600;cursor:pointer;">
                    ${_t('Cancel', 'Annulla', 'Cancelar')}
                  </button>
                </div>
              `;
              document.getElementById('hpm-dep-force-only').onclick = () => _doSingleInstall(pkgId, downloadUrl, pkgName, true);
              document.getElementById('hpm-dep-close').onclick = () => { modal.style.display = 'none'; modal.ondblclick = function () { this.style.display = 'none'; }; };
              return;
            }
            await _doSingleInstall(pkgId, downloadUrl, pkgName, true);
            if (window.hpmStoreReloadRemote) window.hpmStoreReloadRemote();
          }
        } catch(e) {
          msg.innerHTML = `<div style="color:#ef4444;"><i class="fas fa-times"></i> Error resolving dependencies</div>`;
        }
      };
      
      document.getElementById('hpm-dep-install-only').onclick = () => {
        _doSingleInstall(pkgId, downloadUrl, pkgName, true);
      };
      
      return;
    }

    bar.style.width    = '100%';
    bar.style.background = '#ef4444';
    icon.innerHTML     = '<i class="fas fa-times-circle" style="color:#ef4444;"></i>';
    title.textContent  = _t('Installation Failed', 'Installazione Fallita', 'Instalación Fallida');

    let errHTML = `<div>${_hesc(payload.message || 'Installation failed.')}</div>`;
    if (payload.missing_deps && payload.missing_deps.length > 0) {
        const lblMissing = _t('Missing modules:', 'Moduli mancanti:', 'Módulos faltantes:');
        errHTML += `<div style="margin-top:8px;font-size:1em;"><i class="fas fa-box-open" style="margin-right:4px;"></i>${lblMissing} <span style="color:var(--text);">${payload.missing_deps.join(', ')}</span></div>`;
    }
    msg.innerHTML = errHTML;
    
    const hintEl = document.getElementById('hpm-store-progress-hint');
    if (hintEl) hintEl.style.display = 'block';
    setTimeout(() => { modal.style.display = 'none'; bar.style.background = ''; }, 6000);
  }
}

// ── Utilities ─────────────────────────────────────────────────────────────────
function _hesc(s) {
  return String(s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

