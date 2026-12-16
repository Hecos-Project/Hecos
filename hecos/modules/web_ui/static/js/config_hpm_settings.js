// HPM Settings Panel logic (extracted from config_hpm_settings.html)
(function() {
  const DEFAULT_REPO = 'https://hecos-project.github.io/store/index.json';
  let _activeRepoUrl = DEFAULT_REPO;

  function _isLocalUrl(url) {
    const u = String(url || '').trim();
    if (!u) return false;
    return !/^https?:\/\//i.test(u);
  }

  function _isOfficialUrl(url) {
    const u = String(url || '').trim().replace(/\/+$/, '').toLowerCase();
    return u === DEFAULT_REPO.toLowerCase();
  }

  function _deriveFriendlyName(url, fallbackIdx = 1) {
    const u = String(url || '').trim();
    if (!u) return '';
    if (typeof window.hpmGetRepoLabel === 'function') {
      return window.hpmGetRepoLabel(u);
    }
    if (_isOfficialUrl(u)) return 'Hecos Official';
    const gh = u.match(/github\.com\/[^/]+\/([^/#?]+)/i) || u.match(/raw\.githubusercontent\.com\/[^/]+\/([^/#?]+)/i);
    if (gh) return gh[1].replace(/\.git$/i, '');
    return `Repository ${fallbackIdx}`;
  }

  function _updateRowVisualState(card) {
    if (!card) return;
    const urlInput = card.querySelector('.hpm-repo-url');
    const tokInput = card.querySelector('.hpm-repo-token');
    const badge = card.querySelector('.hpm-repo-auth-badge');
    const clearBtn = card.querySelector('.hpm-repo-token-clear');
    const eyeBtn = card.querySelector('.hpm-repo-token-eye');
    const officialTag = card.querySelector('.hpm-repo-official-tag');
    const activeBtn = card.querySelector('.hpm-repo-active-btn');

    const url = (urlInput ? urlInput.value : '').trim();
    const isLocal = _isLocalUrl(url);
    const isOfficial = _isOfficialUrl(url);
    const tok = (tokInput ? tokInput.value : '').trim();

    if (officialTag) {
      officialTag.style.display = isOfficial ? 'inline-flex' : 'none';
    }

    if (tokInput) {
      tokInput.disabled = isLocal;
      if (isLocal) {
        tokInput.placeholder = 'Local folder path — no HTTP token required';
      } else if (isOfficial) {
        tokInput.placeholder = 'Not required (public official repository)';
      } else {
        tokInput.placeholder = 'Optional — ghp_... (scoped only to this repository)';
      }
    }

    if (eyeBtn) eyeBtn.style.display = isLocal ? 'none' : 'inline-flex';
    if (clearBtn) clearBtn.style.display = (!isLocal && tok.length > 0) ? 'inline-flex' : 'none';

    if (badge) {
      badge.className = 'hpm-repo-auth-badge';
      if (isLocal) {
        badge.classList.add('is-local');
        badge.innerHTML = '<i class="fas fa-folder-open"></i> Local Path';
      } else if (tok.length > 0) {
        badge.classList.add('is-private');
        badge.innerHTML = '<i class="fas fa-lock"></i> Token Set';
      } else {
        badge.classList.add('is-public');
        badge.innerHTML = '<i class="fas fa-globe"></i> Public (No Token)';
      }
    }

    const isActive = Boolean(url && _activeRepoUrl && url === _activeRepoUrl);
    card.classList.toggle('is-active', isActive);
    if (activeBtn) {
      activeBtn.innerHTML = isActive
        ? '<i class="fas fa-check-circle"></i> Active'
        : '<i class="far fa-circle"></i> Set Active';
    }
  }

  function _updateRemoveButtonsState() {
    const listEl = document.getElementById('hpm-settings-repos-list');
    if (!listEl) return;
    const cards = listEl.querySelectorAll('.hpm-repo-card');
    const disableDelete = cards.length <= 1;
    cards.forEach(c => {
      const btn = c.querySelector('.hpm-repo-remove-btn');
      if (btn) btn.disabled = disableDelete;
    });
  }

  function _createRepoCard(repo = {}, index = 1) {
    const card = document.createElement('div');
    card.className = 'hpm-repo-card';

    // Header row: active toggle, auth status badge, official tag, delete button
    const head = document.createElement('div');
    head.className = 'hpm-repo-card-head';

    const headLeft = document.createElement('div');
    headLeft.className = 'hpm-repo-head-left';

    const activeBtn = document.createElement('button');
    activeBtn.type = 'button';
    activeBtn.className = 'hpm-repo-active-btn';
    activeBtn.title = 'Use this repository as the active Store catalog';

    const authBadge = document.createElement('span');
    authBadge.className = 'hpm-repo-auth-badge is-public';

    const officialTag = document.createElement('span');
    officialTag.className = 'hpm-repo-official-tag';
    officialTag.innerHTML = '<i class="fas fa-shield-alt"></i> Official';
    officialTag.style.display = 'none';

    headLeft.appendChild(activeBtn);
    headLeft.appendChild(authBadge);
    headLeft.appendChild(officialTag);

    const removeBtn = document.createElement('button');
    removeBtn.type = 'button';
    removeBtn.className = 'hpm-repo-remove-btn';
    removeBtn.title = 'Remove this repository and its token';
    removeBtn.innerHTML = '<i class="fas fa-trash-alt"></i> Remove';

    head.appendChild(headLeft);
    head.appendChild(removeBtn);

    // Fields grid: Name + URL + Per-Repo Access Token
    const grid = document.createElement('div');
    grid.className = 'hpm-repo-grid';

    // 1. Name field
    const nameField = document.createElement('div');
    nameField.className = 'hpm-repo-field';
    const nameLbl = document.createElement('label');
    nameLbl.textContent = 'Repository Name';
    const nameInput = document.createElement('input');
    nameInput.type = 'text';
    nameInput.className = 'hpm-repo-input hpm-repo-name';
    nameInput.placeholder = 'e.g. Hecos Elite';
    nameInput.autocomplete = 'off';
    nameInput.value = repo.name || '';
    nameField.appendChild(nameLbl);
    nameField.appendChild(nameInput);

    // 2. URL field
    const urlField = document.createElement('div');
    urlField.className = 'hpm-repo-field';
    const urlLbl = document.createElement('label');
    urlLbl.textContent = 'Repository URL or Local Path';
    const urlInput = document.createElement('input');
    urlInput.type = 'text';
    urlInput.className = 'hpm-repo-input hpm-repo-url is-mono';
    urlInput.placeholder = 'https://github.com/owner/repo';
    urlInput.spellcheck = false;
    urlInput.autocomplete = 'off';
    urlInput.value = repo.url || '';
    urlField.appendChild(urlLbl);
    urlField.appendChild(urlInput);

    // 3. Per-repository Access Token field
    const tokField = document.createElement('div');
    tokField.className = 'hpm-repo-field hpm-repo-field-full';
    const tokLbl = document.createElement('label');
    tokLbl.innerHTML = '<i class="fas fa-key" style="color:var(--accent); margin-right:5px;"></i>Access Token <span style="font-weight:400; opacity:0.75;">(Optional — used ONLY for this repository)</span>';

    const tokWrap = document.createElement('div');
    tokWrap.className = 'hpm-repo-token-wrap';

    const tokInput = document.createElement('input');
    tokInput.type = 'password';
    tokInput.className = 'hpm-repo-input hpm-repo-token is-mono';
    tokInput.autocomplete = 'new-password';
    tokInput.spellcheck = false;
    tokInput.value = repo.token || '';

    const tokActions = document.createElement('div');
    tokActions.className = 'hpm-repo-token-actions';

    const clearTokBtn = document.createElement('button');
    clearTokBtn.type = 'button';
    clearTokBtn.className = 'hpm-repo-token-icon-btn hpm-repo-token-clear';
    clearTokBtn.title = 'Clear token for this repository';
    clearTokBtn.innerHTML = '<i class="fas fa-times"></i>';

    const eyeBtn = document.createElement('button');
    eyeBtn.type = 'button';
    eyeBtn.className = 'hpm-repo-token-icon-btn hpm-repo-token-eye';
    eyeBtn.title = 'Show / Hide Token';
    eyeBtn.innerHTML = '<i class="fas fa-eye"></i>';

    tokActions.appendChild(clearTokBtn);
    tokActions.appendChild(eyeBtn);
    tokWrap.appendChild(tokInput);
    tokWrap.appendChild(tokActions);
    tokField.appendChild(tokLbl);
    tokField.appendChild(tokWrap);

    grid.appendChild(nameField);
    grid.appendChild(urlField);
    grid.appendChild(tokField);

    card.appendChild(head);
    card.appendChild(grid);

    // Events
    activeBtn.addEventListener('click', () => {
      const u = urlInput.value.trim();
      if (!u) {
        urlInput.focus();
        return;
      }
      window.hpmSelectActiveRepoInSettings(u);
    });

    removeBtn.addEventListener('click', () => {
      const wasActive = card.classList.contains('is-active');
      card.remove();
      _updateRemoveButtonsState();
      if (wasActive) _activeRepoUrl = '';
      window.hpmSyncActiveRepoDropdown();
    });

    eyeBtn.addEventListener('click', () => {
      const isPwd = tokInput.type === 'password';
      tokInput.type = isPwd ? 'text' : 'password';
      eyeBtn.innerHTML = isPwd ? '<i class="fas fa-eye-slash"></i>' : '<i class="fas fa-eye"></i>';
      eyeBtn.title = isPwd ? 'Hide Token' : 'Show Token';
    });

    clearTokBtn.addEventListener('click', () => {
      tokInput.value = '';
      _updateRowVisualState(card);
    });

    nameInput.addEventListener('input', () => {
      window.hpmSyncActiveRepoDropdown(_activeRepoUrl);
    });

    urlInput.addEventListener('input', () => {
      // Convenience: if user pastes "Name | URL" into URL box, split automatically
      const raw = urlInput.value;
      if (raw.includes('|')) {
        const parts = raw.split('|').map(p => p.trim());
        if (parts.length >= 2 && parts[1]) {
          const firstIsUrl = /^(https?:\/\/|file:\/\/|[a-zA-Z]:\\|\/)/.test(parts[0]);
          if (firstIsUrl) {
            urlInput.value = parts[0];
            if (!nameInput.value.trim()) nameInput.value = parts[1];
          } else {
            if (!nameInput.value.trim()) nameInput.value = parts[0];
            urlInput.value = parts[1];
          }
        }
      }
      _updateRowVisualState(card);
      window.hpmSyncActiveRepoDropdown(_activeRepoUrl);
    });

    urlInput.addEventListener('blur', () => {
      const u = urlInput.value.trim();
      if (u && !nameInput.value.trim()) {
        nameInput.value = _deriveFriendlyName(u, index);
      }
      _updateRowVisualState(card);
      window.hpmSyncActiveRepoDropdown(_activeRepoUrl);
    });

    tokInput.addEventListener('input', () => {
      _updateRowVisualState(card);
    });

    _updateRowVisualState(card);
    return card;
  }

  function _collectRepoRows() {
    const listEl = document.getElementById('hpm-settings-repos-list');
    if (!listEl) return [];
    const cards = Array.from(listEl.querySelectorAll('.hpm-repo-card'));
    const list = [];
    const seenUrls = new Set();
    cards.forEach((card, idx) => {
      const url = (card.querySelector('.hpm-repo-url')?.value || '').trim();
      if (!url || seenUrls.has(url)) return;
      seenUrls.add(url);
      const name = (card.querySelector('.hpm-repo-name')?.value || '').trim() || _deriveFriendlyName(url, idx + 1);
      const token = _isLocalUrl(url) ? '' : (card.querySelector('.hpm-repo-token')?.value || '').trim();
      list.push({ name, url, token });
    });
    return list;
  }

  function _renderRepoRows(repos, preferredActive) {
    const listEl = document.getElementById('hpm-settings-repos-list');
    if (!listEl) return;
    listEl.innerHTML = '';
    const safeRepos = (Array.isArray(repos) && repos.length)
      ? repos
      : [{ name: 'Hecos Official', url: DEFAULT_REPO, token: '' }];

    if (preferredActive) {
      _activeRepoUrl = preferredActive;
    } else if (!_activeRepoUrl && safeRepos[0]) {
      _activeRepoUrl = safeRepos[0].url || DEFAULT_REPO;
    }

    safeRepos.forEach((r, idx) => {
      const item = (typeof r === 'object' && r !== null)
        ? { name: r.name || _deriveFriendlyName(r.url, idx + 1), url: r.url || '', token: r.token || '' }
        : { name: _deriveFriendlyName(String(r), idx + 1), url: String(r), token: '' };
      listEl.appendChild(_createRepoCard(item, idx + 1));
    });

    _updateRemoveButtonsState();
    window.hpmSyncActiveRepoDropdown(_activeRepoUrl);
  }

  window.hpmAddRepositoryRow = function(initial = null) {
    const listEl = document.getElementById('hpm-settings-repos-list');
    if (!listEl) return;
    const nextIdx = listEl.querySelectorAll('.hpm-repo-card').length + 1;
    const card = _createRepoCard(initial || { name: '', url: '', token: '' }, nextIdx);
    listEl.appendChild(card);
    _updateRemoveButtonsState();
    const urlInput = card.querySelector('.hpm-repo-url');
    if (urlInput && !initial) urlInput.focus();
  };

  window.hpmSelectActiveRepoInSettings = function(url) {
    if (!url) return;
    _activeRepoUrl = url;
    const selEl = document.getElementById('hpm-settings-active-repo');
    if (selEl && selEl.value !== url) selEl.value = url;
    const listEl = document.getElementById('hpm-settings-repos-list');
    if (listEl) {
      listEl.querySelectorAll('.hpm-repo-card').forEach(c => _updateRowVisualState(c));
    }
  };

  // Navigation back to Package Manager
  window.hpmBackToPackages = async function() {
    if (typeof window.hpmSaveRepositoriesSettings === 'function') {
      try {
        await window.hpmSaveRepositoriesSettings(true);
      } catch (err) {
        console.warn('[HPM Settings] Auto-save on back error:', err);
      }
    }
    if (typeof window.showTab === 'function') {
      window.showTab('packages');
    }
    if (typeof window.hpmLoadRepositories === 'function') {
      await window.hpmLoadRepositories();
    }
    if (typeof window.hpmPopulateRepoSelect === 'function') {
      window.hpmPopulateRepoSelect('hpm-store-repo-select');
    }
  };

  // Load repositories & per-repo tokens from server into the settings form
  window.hpmLoadSettingsRepos = async function() {
    const listEl = document.getElementById('hpm-settings-repos-list');
    const selEl = document.getElementById('hpm-settings-active-repo');
    if (!listEl || !selEl) return;

    try {
      const resp = await fetch('/api/hpm/settings/repositories');
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      const data = await resp.json();
      const repos = (data.ok && Array.isArray(data.repositories))
        ? data.repositories
        : [{ name: 'Hecos Official', url: DEFAULT_REPO, token: '' }];
      const active = data.active_repository || (repos[0] && repos[0].url ? repos[0].url : DEFAULT_REPO);

      _renderRepoRows(repos, active);
      if (data.restart_mode && typeof window.hpmSyncRestartModeUI === 'function') {
        window.hpmSyncRestartModeUI(data.restart_mode);
      }
    } catch (e) {
      console.warn('[HPM Settings] Failed to load repositories:', e);
      if (!listEl.children.length) {
        _renderRepoRows([{ name: 'Hecos Official', url: DEFAULT_REPO, token: '' }], DEFAULT_REPO);
      }
    }
  };

  // Synchronize the active repository dropdown options based on the rendered repo cards
  window.hpmSyncActiveRepoDropdown = function(preferredActive) {
    const selEl = document.getElementById('hpm-settings-active-repo');
    if (!selEl) return;

    const list = _collectRepoRows();
    const safeList = list.length ? list : [{ name: 'Hecos Official', url: DEFAULT_REPO, token: '' }];
    const currentVal = preferredActive || _activeRepoUrl || selEl.value;

    selEl.innerHTML = '';
    safeList.forEach(repo => {
      const opt = document.createElement('option');
      opt.value = repo.url;
      const shortUrl = repo.url.length > 40 ? repo.url.slice(0, 18) + '...' + repo.url.slice(-18) : repo.url;
      const lockMark = repo.token ? ' 🔒' : '';
      opt.textContent = `${repo.name}${lockMark} (${shortUrl})`;
      opt.title = `${repo.name}\n${repo.url}`;
      if (repo.url === currentVal) opt.selected = true;
      selEl.appendChild(opt);
    });

    if (!selEl.value && safeList.length) {
      selEl.value = safeList[0].url;
    }
    _activeRepoUrl = selEl.value || safeList[0].url;

    const listEl = document.getElementById('hpm-settings-repos-list');
    if (listEl) {
      listEl.querySelectorAll('.hpm-repo-card').forEach(c => _updateRowVisualState(c));
    }
  };

  // Save repositories & per-repo tokens
  window.hpmSaveRepositoriesSettings = async function(silent = false) {
    const listEl = document.getElementById('hpm-settings-repos-list');
    const selEl = document.getElementById('hpm-settings-active-repo');
    const statusEl = document.getElementById('hpm-settings-repos-status');
    if (!listEl || !selEl) return;

    let cleaned = _collectRepoRows();
    if (!cleaned.length) {
      cleaned = [{ name: 'Hecos Official', url: DEFAULT_REPO, token: '' }];
    }

    const seenUrls = new Set(cleaned.map(r => r.url));
    let active = selEl.value || _activeRepoUrl || cleaned[0].url;
    if (!seenUrls.has(active)) active = cleaned[0].url;

    const restartSel = document.getElementById('hpm-settings-restart-mode');
    const restartMode = restartSel ? restartSel.value : undefined;

    try {
      const resp = await fetch('/api/hpm/settings/repositories', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          repositories: cleaned,
          active_repository: active,
          restart_mode: restartMode
        }),
      });
      const data = await resp.json();

      if (data.ok) {
        const publicRepos = (data.repositories || []).map(r => ({ name: r.name, url: r.url }));
        window._hpmRepositories = publicRepos;
        window._hpmActiveRepoUrl = data.active_repository;
        if (data.restart_mode && typeof window.hpmSyncRestartModeUI === 'function') {
          window.hpmSyncRestartModeUI(data.restart_mode);
        }

        // CRITICAL: Keep tokens strictly out of window.cfg so they are never committed to system.yaml
        if (window.cfg) {
          window.cfg.hpm = window.cfg.hpm || {};
          window.cfg.hpm.repositories = publicRepos;
          window.cfg.hpm.store_catalog_url = data.active_repository;
          delete window.cfg.hpm.github_token;
          delete window.cfg.hpm.repo_tokens;
        }

        // Re-render cards with server-normalized values & per-repo tokens
        _renderRepoRows(data.repositories || cleaned, data.active_repository);

        // Sync dropdown in Package Manager Store tab if present in DOM
        if (typeof window.hpmPopulateRepoSelect === 'function') {
          window.hpmPopulateRepoSelect('hpm-store-repo-select');
        }
        if (typeof window.hpmUpdateRepoNameDisplay === 'function') {
          window.hpmUpdateRepoNameDisplay(data.active_repository);
        }

        // Invalidate store catalog cache so next visit will reload from active repo
        if (window.HPM_STORE_STATE) {
          window.HPM_STORE_STATE.catalog = null;
        }

        if (statusEl && !silent) {
          statusEl.style.display = 'inline-block';
          statusEl.style.background = 'rgba(34,197,94,0.15)';
          statusEl.style.color = '#22c55e';
          statusEl.style.border = '1px solid rgba(34,197,94,0.3)';
          statusEl.innerHTML = '<i class="fas fa-check-circle" style="margin-right:6px;"></i>Repositories &amp; per-repo tokens saved!';
          setTimeout(() => { statusEl.style.display = 'none'; }, 4000);
        }
      } else {
        throw new Error(data.error || 'Error while saving');
      }
    } catch (e) {
      if (statusEl && !silent) {
        statusEl.style.display = 'inline-block';
        statusEl.style.background = 'rgba(239,68,68,0.15)';
        statusEl.style.color = '#ef4444';
        statusEl.style.border = '1px solid rgba(239,68,68,0.3)';
        statusEl.innerHTML = `<i class="fas fa-exclamation-triangle" style="margin-right:6px;"></i>${e.message}`;
        setTimeout(() => { statusEl.style.display = 'none'; }, 5000);
      }
    }
  };

  // Reset to default repositories
  window.hpmResetDefaultRepositories = function() {
    _renderRepoRows([{ name: 'Hecos Official', url: DEFAULT_REPO, token: '' }], DEFAULT_REPO);
  };

  // Clear Manifest Cache
  window.hpmClearManifestCache = function() {
    const confirmText = document.getElementById('hpm-settings-confirm-modal-text');
    const confirmYes = document.getElementById('hpm-settings-confirm-modal-yes');
    const confirmModal = document.getElementById('hpm-settings-confirm-modal');
    
    if (confirmText && confirmModal && confirmYes) {
      confirmText.innerHTML = "Are you sure you want to clear the packages manifest cache? This will force Hecos to resync manifests from disk on the next startup.";
      confirmYes.onclick = async function() {
        confirmModal.style.display = 'none';
        await window._executeClearCache();
      };
      confirmModal.style.display = 'flex';
    }
  };

  window._executeClearCache = async function() {
    try {
      const resp = await fetch('/api/hpm/settings/reset_cache', { method: 'POST' });
      const data = await resp.json();
      
      const infoModal = document.getElementById('hpm-settings-info-modal');
      const infoTitle = document.getElementById('hpm-settings-info-modal-title');
      const infoText = document.getElementById('hpm-settings-info-modal-text');
      
      if (infoModal && infoTitle && infoText) {
        if (data.ok) {
          infoTitle.innerHTML = '<i class="fas fa-check-circle" style="color:#22c55e; margin-right:8px;"></i>Success';
          infoText.innerHTML = "Cache cleared successfully!<br><br><b>Please restart Hecos for changes to take effect.</b>";
        } else {
          infoTitle.innerHTML = '<i class="fas fa-exclamation-triangle" style="color:#ef4444; margin-right:8px;"></i>Error';
          infoText.innerHTML = "Failed to clear cache: " + data.error;
        }
        infoModal.style.display = 'flex';
      }
    } catch (e) {
      const infoModal = document.getElementById('hpm-settings-info-modal');
      if (infoModal) {
        document.getElementById('hpm-settings-info-modal-title').innerHTML = '<i class="fas fa-exclamation-triangle" style="color:#ef4444; margin-right:8px;"></i>Error';
        document.getElementById('hpm-settings-info-modal-text').innerHTML = "Error: " + e.message;
        infoModal.style.display = 'flex';
      }
    }
  };

  // Initial load
  window.hpmLoadSettingsRepos();
})();
