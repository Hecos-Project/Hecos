/**
 * packages_panel_store.js
 * ─────────────────────────────────────────────────────────────────────────────
 * Hecos Package Store — Frontend Module
 * Handles: catalog loading, rendering, search/filter, detail modal, install via SSE
 */

// ── State ─────────────────────────────────────────────────────────────────────
window.HPM_STORE_STATE = window.HPM_STORE_STATE || {
  catalog: null,
  filtered: [],
  activeType: 'all',
  installFilter: 'all', // 'all' | 'installed' | 'not_installed'
  searchQuery: '',
};

// Carousel state for the detail modal
let _detailCarousel = { images: [], index: 0 };

const TYPE_META = {
  plugin:      { label: 'Plugin',      icon: 'fa-plug',              color: '#3b82f6' },
  extension:   { label: 'Extension',   icon: 'fa-puzzle-piece',      color: '#45a29e' },
  app:         { label: 'App',         icon: 'fa-th-large',          color: '#8b5cf6' },
  widget:      { label: 'Widget',      icon: 'fa-expand-arrows-alt', color: '#f59e0b' },
  persona:     { label: _t('Soul', 'Anima', 'Alma'),   icon: 'fa-masks-theater',     color: '#ec4899' },
  personas:    { label: _t('Souls', 'Anime', 'Almas'), icon: 'fa-masks-theater',     color: '#ec4899' },
  theme:       { label: 'Theme',       icon: 'fa-palette',           color: '#10b981' },
  skill_pack:  { label: 'Skill Pack',  icon: 'fa-graduation-cap',    color: '#f97316' },
  core_module: { label: 'Core',        icon: 'fa-microchip',         color: '#ff4444' },
};

// ── i18n helper ───────────────────────────────────────────────────────────────
function _t(en, it, es) {
  const l = (document.documentElement.lang || 'en').toLowerCase();
  if (l.startsWith('it')) return it;
  if (l.startsWith('es')) return es;
  return en;
}

// ── Entry Point ───────────────────────────────────────────────────────────────
window.hpmStoreInit = async function () {
  const pane = document.getElementById('hpm-pane-store');
  if (!pane) return;
  pane.innerHTML = _hpmStoreBuildShell();
  if (typeof window.hpmStoreResetSelection === 'function') {
    window.hpmStoreResetSelection();
  }

  // Populate repository selector if helper is available
  if (typeof window.hpmPopulateRepoSelect === 'function') {
    window.hpmPopulateRepoSelect('hpm-store-repo-select');
  }

  const searchEl = document.getElementById('hpm-store-search');
  if (searchEl) {
    searchEl.addEventListener('input', (e) => {
      window.HPM_STORE_STATE.searchQuery = e.target.value.trim().toLowerCase();
      _hpmStoreApplyFilters();
    });
  }
  const tasks = [window.hpmStoreLoad()];
  if (typeof window.hpmLoadStoreTags === 'function') {
    tasks.push(window.hpmLoadStoreTags(window._hpmActiveRepoUrl, false));
  }
  await Promise.allSettled(tasks);
};

// ── Catalog Loading ───────────────────────────────────────────────────────────
window.hpmStoreSetTypeFilter = function (type) {
  window.HPM_STORE_STATE.activeType = type;
  document.querySelectorAll('.hpm-store-type-btn').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.type === type);
  });
  _hpmStoreApplyFilters();
};

window.hpmStoreSetInstallFilter = function (status) {
  const valid = (status === 'installed' || status === 'not_installed') ? status : 'all';
  window.HPM_STORE_STATE.installFilter = valid;
  _hpmStoreSyncInstallFilterUI();
  _hpmStoreApplyFilters();
};

function _hpmStoreSyncInstallFilterUI(scopedPkgs) {
  const cur = window.HPM_STORE_STATE.installFilter || 'all';
  document.querySelectorAll('.hpm-store-install-btn').forEach(btn => {
    const active = btn.dataset.install === cur;
    btn.classList.toggle('active', active);
    btn.style.background = active ? 'var(--accent)' : 'transparent';
    btn.style.color = active ? '#0b0c10' : 'var(--muted)';
    btn.style.fontWeight = active ? '700' : '600';
  });
  if (Array.isArray(scopedPkgs)) {
    const total = scopedPkgs.length;
    const inst = scopedPkgs.filter(p => !!p.installed).length;
    const notInst = total - inst;
    const cAll = document.getElementById('hpm-store-cnt-all');
    const cInst = document.getElementById('hpm-store-cnt-installed');
    const cNot = document.getElementById('hpm-store-cnt-not-installed');
    if (cAll) cAll.textContent = String(total);
    if (cInst) cInst.textContent = String(inst);
    if (cNot) cNot.textContent = String(notInst);
  }
}

function _hpmStoreApplyFilters() {
  const { catalog, activeType, installFilter, searchQuery } = window.HPM_STORE_STATE;
  if (!catalog) return;
  let pkgs = catalog.packages || [];
  if (activeType !== 'all') pkgs = pkgs.filter(p => ((p.category && p.category.trim() !== "") ? p.category.toLowerCase() : p.type) === activeType);
  if (searchQuery) {
    pkgs = pkgs.filter(p => {
      const hay = [p.name, p.description, p.author, ...(p.tags || [])].join(' ').toLowerCase();
      return hay.includes(searchQuery);
    });
  }
  _hpmStoreSyncInstallFilterUI(pkgs);

  if (installFilter === 'installed') {
    pkgs = pkgs.filter(p => !!p.installed);
  } else if (installFilter === 'not_installed') {
    pkgs = pkgs.filter(p => !p.installed);
  }

  window.HPM_STORE_STATE.filtered = pkgs;
  _hpmStoreRenderGrid(pkgs);
  if (typeof window.hpmStoreUpdateSelectionUI === 'function') {
    window.hpmStoreUpdateSelectionUI();
  }
}
window._hpmStoreApplyFilters = _hpmStoreApplyFilters;

// ── Shell ─────────────────────────────────────────────────────────────────────
function _hpmStoreBuildShell() {
  return `
    <div id="hpm-store-offline-banner" style="display:none;"></div>
    <div id="hpm-store-ref-banner" style="display:none;"></div>
    <!-- Store Repository Selector Bar -->
    <div class="hpm-store-repo-bar" style="display:flex;align-items:center;justify-content:space-between;background:var(--bg2);border:1px solid var(--border-color);border-radius:10px;padding:8px 14px;margin-bottom:14px;gap:12px;flex-wrap:wrap;">
      <div style="display:flex;align-items:center;gap:10px;flex:1;min-width:260px;">
        <i class="fas fa-database" style="color:var(--accent);font-size:15px;"></i>
        <label for="hpm-store-repo-select" style="font-size:0.85em;color:var(--text);font-weight:600;white-space:nowrap;">Repository:</label>
        <select id="hpm-store-repo-select" onchange="window.hpmSelectRepository(this.value)" style="flex:1;min-width:220px;max-width:460px;background:var(--bg3);border:1px solid var(--border-color);border-radius:8px;padding:6px 10px;color:var(--text);font-size:0.82em;outline:none;cursor:pointer;text-overflow:ellipsis;">
          <option value="">Loading repositories...</option>
        </select>
      </div>
      <!-- Channel / Git Tag Selector (auto-hidden for non-GitHub / local repos) -->
      <div id="hpm-store-ref-wrap" style="display:none;align-items:center;gap:8px;flex-wrap:wrap;">
        <i class="fas fa-code-branch" style="color:var(--accent);font-size:13px;"></i>
        <label for="hpm-store-ref-select" style="font-size:0.82em;color:var(--text);font-weight:600;white-space:nowrap;">${_t('Tag:', 'Tag:', 'Tag:')}</label>
        <select id="hpm-store-ref-select" onchange="window.hpmSelectStoreRef(this.value)"
                title="${_t('Select a release tag snapshot or use main (Latest)', 'Seleziona uno snapshot tag o usa main (Ultima)', 'Selecciona un snapshot de tag o usa main (Última)')}"
                style="min-width:150px;max-width:220px;background:var(--bg3);border:1px solid var(--border-color);border-radius:8px;padding:6px 10px;color:var(--text);font-size:0.82em;outline:none;cursor:pointer;">
          <option value="main">${_t('main (Latest)', 'main (Ultima)', 'main (Última)')}</option>
        </select>
        <div id="hpm-store-ref-custom-wrap" style="display:none;align-items:center;gap:5px;">
          <input id="hpm-store-ref-custom-input" type="text"
                 placeholder="${_t('e.g. compat-0.59.x', 'es. compat-0.59.x', 'ej. compat-0.59.x')}"
                 autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" data-lpignore="true" data-1p-ignore="true"
                 onkeydown="if(event.key==='Enter'){event.preventDefault();window.hpmApplyCustomStoreRef();}else if(event.key==='Escape'){window.hpmCancelCustomStoreRef();}"
                 style="width:150px;background:var(--bg3);border:1px solid var(--accent);border-radius:7px;padding:5px 9px;color:var(--text);font-size:0.8em;outline:none;">
          <button type="button" class="btn-icon" onclick="window.hpmApplyCustomStoreRef()"
                  title="${_t('Load tag', 'Carica tag', 'Cargar tag')}"
                  style="padding:5px 8px;border-radius:6px;font-size:0.78em;color:var(--accent);border:1px solid var(--border-color);background:var(--bg3);cursor:pointer;">
            <i class="fas fa-check"></i>
          </button>
          <button type="button" class="btn-icon" onclick="window.hpmCancelCustomStoreRef()"
                  title="${_t('Cancel', 'Annulla', 'Cancelar')}"
                  style="padding:5px 8px;border-radius:6px;font-size:0.78em;color:var(--muted);border:1px solid var(--border-color);background:var(--bg3);cursor:pointer;">
            <i class="fas fa-times"></i>
          </button>
        </div>
      </div>
      <div id="hpm-store-active-repo-badge" style="display:inline-flex;align-items:center;gap:8px;background:rgba(102,252,241,0.08);border:1px solid rgba(102,252,241,0.25);border-radius:20px;padding:6px 14px;font-size:0.84em;font-weight:600;color:var(--accent);max-width:320px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="Active Repository">
        <i class="fas fa-server" style="font-size:12px;opacity:0.85;"></i>
        <span id="hpm-store-repo-name-text">Official Store</span>
      </div>
    </div>
    <div style="display:flex;align-items:center;gap:12px;margin-bottom:18px;flex-wrap:wrap;">
      <div style="position:relative;flex:1;min-width:220px;">
        <i class="fas fa-search" style="position:absolute;left:12px;top:50%;transform:translateY(-50%);color:var(--muted);font-size:13px;pointer-events:none;"></i>
        <input id="hpm-store-search" type="search" placeholder="Search modules…"
               name="hpm_store_search_q_nope" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" data-lpignore="true" data-1p-ignore="true"
               style="width:100%;box-sizing:border-box;background:var(--bg2);border:1px solid var(--border-color);
                      border-radius:10px;padding:9px 12px 9px 34px;color:var(--text);font-size:0.88em;outline:none;transition:border-color .2s;"
               onfocus="this.style.borderColor='var(--accent)'"
               onblur="this.style.borderColor='var(--border-color)'">
      </div>
      <div id="hpm-store-install-filter" role="group" aria-label="${_t('Filter by install status', 'Filtra per stato installazione', 'Filtrar por estado de instalación')}"
           style="display:flex;align-items:center;gap:2px;background:var(--bg3);border-radius:8px;padding:3px;border:1px solid var(--border-color);flex-shrink:0;">
        <button type="button" class="hpm-store-install-btn ${(window.HPM_STORE_STATE.installFilter || 'all') === 'all' ? 'active' : ''}"
                data-install="all" onclick="window.hpmStoreSetInstallFilter('all')"
                title="${_t('Show all packages', 'Mostra tutti i pacchetti', 'Mostrar todos los paquetes')}"
                style="padding:5px 10px;border:none;border-radius:6px;font-size:0.78em;cursor:pointer;display:inline-flex;align-items:center;gap:5px;transition:all .15s;background:${(window.HPM_STORE_STATE.installFilter || 'all') === 'all' ? 'var(--accent)' : 'transparent'};color:${(window.HPM_STORE_STATE.installFilter || 'all') === 'all' ? '#0b0c10' : 'var(--muted)'};font-weight:${(window.HPM_STORE_STATE.installFilter || 'all') === 'all' ? '700' : '600'};">
          <span>${_t('All', 'Tutti', 'Todos')}</span>
          <span id="hpm-store-cnt-all" style="font-size:0.88em;opacity:0.8;">0</span>
        </button>
        <button type="button" class="hpm-store-install-btn ${window.HPM_STORE_STATE.installFilter === 'installed' ? 'active' : ''}"
                data-install="installed" onclick="window.hpmStoreSetInstallFilter('installed')"
                title="${_t('Show only installed packages', 'Mostra solo pacchetti installati', 'Mostrar solo paquetes instalados')}"
                style="padding:5px 10px;border:none;border-radius:6px;font-size:0.78em;cursor:pointer;display:inline-flex;align-items:center;gap:5px;transition:all .15s;background:${window.HPM_STORE_STATE.installFilter === 'installed' ? 'var(--accent)' : 'transparent'};color:${window.HPM_STORE_STATE.installFilter === 'installed' ? '#0b0c10' : 'var(--muted)'};font-weight:${window.HPM_STORE_STATE.installFilter === 'installed' ? '700' : '600'};">
          <i class="fas fa-check-circle" style="font-size:0.9em;"></i>
          <span>${_t('Installed', 'Installati', 'Instalados')}</span>
          <span id="hpm-store-cnt-installed" style="font-size:0.88em;opacity:0.8;">0</span>
        </button>
        <button type="button" class="hpm-store-install-btn ${window.HPM_STORE_STATE.installFilter === 'not_installed' ? 'active' : ''}"
                data-install="not_installed" onclick="window.hpmStoreSetInstallFilter('not_installed')"
                title="${_t('Show only packages not yet installed', 'Mostra solo pacchetti non installati', 'Mostrar solo paquetes no instalados')}"
                style="padding:5px 10px;border:none;border-radius:6px;font-size:0.78em;cursor:pointer;display:inline-flex;align-items:center;gap:5px;transition:all .15s;background:${window.HPM_STORE_STATE.installFilter === 'not_installed' ? 'var(--accent)' : 'transparent'};color:${window.HPM_STORE_STATE.installFilter === 'not_installed' ? '#0b0c10' : 'var(--muted)'};font-weight:${window.HPM_STORE_STATE.installFilter === 'not_installed' ? '700' : '600'};">
          <i class="fas fa-download" style="font-size:0.9em;"></i>
          <span>${_t('Not installed', 'Non installati', 'No instalados')}</span>
          <span id="hpm-store-cnt-not-installed" style="font-size:0.88em;opacity:0.8;">0</span>
        </button>
      </div>
      <div style="display:flex;background:var(--bg3);border-radius:8px;padding:3px;border:1px solid var(--border-color);">
        <button id="hpm-store-btn-select-mode" class="btn-icon" onclick="window.hpmStoreToggleSelectionMode()"
                title="${_t('Select multiple', 'Seleziona multipli', 'Seleccionar múltiples')}"
                style="padding:6px 10px;border-radius:6px;font-size:0.78em;">
          <i class="fas fa-check-square"></i>
        </button>
        <button class="btn-icon" onclick="window.hpmStoreLoad(true)"
                title="${_t('Force refresh catalog', 'Aggiorna catalogo', 'Actualizar catálogo')}"
                style="padding:6px 10px;border-radius:6px;font-size:0.78em;">
          <i class="fas fa-sync-alt"></i>
        </button>
      </div>
    </div>
    <div id="hpm-store-type-filters" style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px;"></div>
    <div id="hpm-store-selection-toolbar" style="display:none;background:var(--bg3, #2a2a35);border-radius:8px;padding:10px 14px;margin-bottom:14px;align-items:center;justify-content:space-between;border:1px solid var(--accent);gap:12px;flex-wrap:wrap;">
      <div style="display:flex;align-items:center;gap:12px;">
        <input type="checkbox" id="hpm-store-select-all" onchange="window.hpmStoreToggleSelectAll()" style="accent-color:var(--accent);width:16px;height:16px;cursor:pointer;">
        <label for="hpm-store-select-all" id="lbl-hpm-store-select-all" style="font-size:0.9em;font-weight:600;cursor:pointer;">${_t('Select all', 'Seleziona tutti', 'Seleccionar todo')}</label>
        <span id="hpm-store-selected-count" class="badge-pill badge-accent" style="min-height:18px;padding:1px 8px;">0</span>
      </div>
      <div style="display:flex;gap:8px;">
        <button id="btn-hpm-store-cancel-sel" class="btn btn-sm btn-secondary" onclick="window.hpmStoreToggleSelectionMode()">${_t('Cancel', 'Annulla', 'Cancelar')}</button>
        <button id="hpm-store-btn-install-selected" class="btn btn-sm" style="background:linear-gradient(135deg,var(--accent),var(--accent2,#7c3aed));border:none;color:#fff;font-weight:700;opacity:0.5;pointer-events:none;" onclick="window.hpmStoreInstallSelected()">
          <i class="fas fa-download" style="margin-right:6px;"></i> ${_t('Install', 'Installa', 'Instalar')}
        </button>
      </div>
    </div>
    <div id="hpm-store-grid" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px;">
      <div style="text-align:center;padding:50px;color:var(--muted);grid-column:1/-1;">
        <i class="fas fa-spinner fa-spin" style="font-size:1.8em;opacity:.4;"></i>
      </div>
    </div>
    ${_hpmStoreBuildDetailModal()}
    ${_hpmStoreBuildProgressModal()}`;
}

// ── Type Filters ──────────────────────────────────────────────────────────────
function _hpmStoreBuildTypeFilters(packages) {
  const container = document.getElementById('hpm-store-type-filters');
  if (!container) return;
  const getCat = p => (p.category && p.category.trim() !== '') ? p.category.toLowerCase() : p.type;
  const types = ['all', ...new Set(packages.map(getCat))];
  const counts = {};
  packages.forEach(p => { 
      const c = getCat(p);
      counts[c] = (counts[c] || 0) + 1; 
  });
  container.innerHTML = types.map(type => {
    let meta = TYPE_META[type];
    if (!meta) {
      meta = { label: type.charAt(0).toUpperCase() + type.slice(1), icon: 'fa-folder-open', color: '#14b8a6' };
    }
    const count = type === 'all' ? packages.length : (counts[type] || 0);
    const isActive = window.HPM_STORE_STATE.activeType === type;
    return `
      <button class="hpm-store-type-btn filter-btn ${isActive ? 'active' : ''}"
              data-type="${type}" onclick="window.hpmStoreSetTypeFilter('${type}')"
              style="display:inline-flex;align-items:center;gap:6px;font-size:0.8em;">
        ${type !== 'all' ? `<i class="fas ${meta.icon}" style="color:${meta.color};"></i>` : '<i class="fas fa-border-all"></i>'}
        ${type === 'all' ? 'All' : meta.label}
        <span style="background:rgba(255,255,255,0.1);padding:1px 6px;border-radius:20px;font-size:0.85em;">${count}</span>
      </button>`;
  }).join('');
}

// ── Card Grid ─────────────────────────────────────────────────────────────────
function _hpmStoreRenderGrid(packages) {
  const grid = document.getElementById('hpm-store-grid');
  if (!grid) return;
  if (packages.length === 0) {
    grid.innerHTML = `
      <div style="text-align:center;padding:50px;color:var(--muted);grid-column:1/-1;">
        <i class="fas fa-box-open" style="font-size:2.5em;opacity:.3;display:block;margin-bottom:12px;"></i>
        <div style="font-size:0.9em;">No modules found.</div>
      </div>`;
    return;
  }
  grid.innerHTML = packages.map(pkg => _hpmStoreRenderCard(pkg)).join('');
}

function _hpmStoreRenderCard(pkg) {
  const pcat = (pkg.category && pkg.category.trim() !== "") ? pkg.category.toLowerCase() : pkg.type;
  let meta = TYPE_META[pcat];
  if (!meta) meta = { label: pcat.charAt(0).toUpperCase() + pcat.slice(1), icon: 'fa-folder-open', color: '#14b8a6' };
  const sizeFmt = pkg.size_bytes ? `${(pkg.size_bytes / 1024).toFixed(1)} KB` : '';
  const icon = pkg.fa_icon || 'fa-cube';
  const fallbackIcon = 'https://raw.githubusercontent.com/Hecos-Project/Hecos-Packages/main/Hecos_module_Image_preview_square.png';
  const fallbackScreenshot = 'https://raw.githubusercontent.com/Hecos-Project/Hecos-Packages/main/Hecos_module_Image_preview.png';
  const finalIconUrl = pkg.icon_url || fallbackIcon;
  const screenshots = (pkg.screenshots && pkg.screenshots.length > 0) ? pkg.screenshots : [fallbackScreenshot];
  const hasMultiple = screenshots.length > 1;

  const inSelectMode = !!window._hpmStoreSelectionMode;
  const selectable = !pkg.installed || !!pkg.update_available;
  const isSelected = inSelectMode && selectable && window._hpmStoreSelectedIds?.has(pkg.id);
  const safeIdJs = _hesc(String(pkg.id || '').replace(/\\/g, '\\\\').replace(/'/g, "\\'"));
  const safeUrlJs = _hesc(String(pkg.download_url || '').replace(/\\/g, '\\\\').replace(/'/g, "\\'"));
  const safeNameJs = _hesc(String(pkg.name || '').replace(/\\/g, '\\\\').replace(/'/g, "\\'"));

  const actionBtn = pkg.installed
    ? pkg.update_available
      ? `<button onclick="event.stopPropagation();window.hpmStoreInstall('${safeIdJs}','${safeUrlJs}','${safeNameJs}')"
                style="background:linear-gradient(135deg,#f59e0b,#d97706);color:#fff;border:none;border-radius:8px;padding:7px 14px;font-size:0.78em;font-weight:700;cursor:pointer;">
           <i class="fas fa-arrow-up" style="margin-right:4px;"></i>Update to v${_hesc(pkg.catalog_version || pkg.version)}</button>`
      : `<span style="display:inline-flex;align-items:center;gap:5px;font-size:0.78em;color:var(--accent);background:rgba(99,102,241,.15);border:1px solid rgba(99,102,241,.3);padding:3px 10px;border-radius:20px;font-weight:600;">
           <i class="fas fa-check-circle"></i> Installed</span>`
    : `<button onclick="event.stopPropagation();window.hpmStoreInstall('${safeIdJs}','${safeUrlJs}','${safeNameJs}')"
              style="background:linear-gradient(135deg,var(--accent),var(--accent2,#7c3aed));color:#fff;border:none;border-radius:8px;padding:7px 14px;font-size:0.78em;font-weight:700;cursor:pointer;transition:opacity .2s;"
              onmouseover="this.style.opacity='.85'" onmouseout="this.style.opacity='1'">
         <i class="fas fa-download" style="margin-right:4px;"></i>Install</button>`;

  const readMoreLabel = _t('Read more', 'Leggi di più', 'Leer más');
  const cardBorder = isSelected ? 'var(--accent)' : 'var(--border-color)';
  const cardShadow = isSelected ? '0 0 0 1px var(--accent), 0 4px 18px rgba(102,252,241,0.16)' : 'none';
  const cardOpacity = (inSelectMode && !selectable) ? 'opacity:0.52;cursor:default;' : (inSelectMode && selectable ? 'cursor:pointer;' : '');
  const cardClickAttr = (inSelectMode && selectable) ? `onclick="window.hpmStoreTogglePackageSelection('${safeIdJs}')"` : '';
  const cardHoverAttrs = (inSelectMode && !selectable)
    ? ''
    : `onmouseover="if(!this.dataset.selected){this.style.borderColor='${meta.color}55';this.style.boxShadow='0 4px 20px ${meta.color}22';}"
       onmouseout="this.style.borderColor=this.dataset.selected?'var(--accent)':'var(--border-color)';this.style.boxShadow=this.dataset.selected?'0 0 0 1px var(--accent), 0 4px 18px rgba(102,252,241,0.16)':'none';"`;
  const checkboxHtml = (inSelectMode && selectable)
    ? `<input type="checkbox" class="hpm-store-card-checkbox" ${isSelected ? 'checked' : ''}
              onclick="event.stopPropagation();window.hpmStoreTogglePackageSelection('${safeIdJs}')"
              style="accent-color:var(--accent);width:17px;height:17px;cursor:pointer;flex-shrink:0;margin-top:2px;">`
    : '';
  const previewClickAttr = inSelectMode ? '' : `onclick="window.hpmStoreShowReadMe('${safeIdJs}')"`;

  return `
    <div class="hpm-store-card" data-store-pkg-id="${_hesc(pkg.id)}" ${isSelected ? 'data-selected="1"' : ''}
         ${cardClickAttr}
         style="background:var(--bg2);border:1px solid ${cardBorder};box-shadow:${cardShadow};border-radius:14px;
         padding:18px;display:flex;flex-direction:column;gap:14px;transition:border-color .2s,box-shadow .2s,opacity .2s;${cardOpacity}"
         ${cardHoverAttrs}>

      <!-- Header -->
      <div style="display:flex;align-items:flex-start;gap:13px;">
        ${checkboxHtml}
        <div style="width:44px;height:44px;border-radius:12px;flex-shrink:0;background:${meta.color}20;
                    display:flex;align-items:center;justify-content:center;overflow:hidden;">
          <img src="${_hesc(finalIconUrl)}" style="width:100%;height:100%;object-fit:cover;border-radius:12px;"
               onerror="this.outerHTML='<i class=\\'fas ${icon}\\' style=\\'color:${meta.color};font-size:18px;\\'></i>'">
        </div>
        <div style="flex:1;min-width:0;">
          <div style="font-weight:700;color:var(--text);font-size:0.95em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${_hesc(pkg.name)}</div>
          <div style="display:flex;align-items:center;gap:6px;margin-top:3px;flex-wrap:wrap;">
            <span style="font-size:0.72em;font-weight:700;letter-spacing:.6px;text-transform:uppercase;color:${meta.color};background:${meta.color}18;padding:2px 8px;border-radius:20px;border:1px solid ${meta.color}44;display:inline-flex;align-items:center;line-height:1.2;">${meta.shortLabel || meta.label}</span>
            <span style="font-size:0.75em;color:var(--muted);" title="Store catalog version">v${_hesc(pkg.version)}</span>
            ${pkg.installed && pkg.installed_version && pkg.update_available ? `
              <span style="font-size:0.68em;font-weight:700;color:#f59e0b;background:rgba(245,158,11,0.14);border:1px solid rgba(245,158,11,0.3);padding:1px 6px;border-radius:10px;line-height:1.2;" title="Installed: v${_hesc(pkg.installed_version)}">
                <i class="fas fa-hdd" style="font-size:0.85em;margin-right:2px;opacity:0.8;"></i>v${_hesc(pkg.installed_version)}
              </span>` : ''}
            ${pkg.installed && pkg.installed_version && !pkg.update_available && pkg.installed_version !== pkg.version ? `
              <span style="font-size:0.68em;font-weight:700;color:#10b981;background:rgba(16,185,129,0.14);border:1px solid rgba(16,185,129,0.3);padding:1px 6px;border-radius:10px;line-height:1.2;" title="Local version: v${_hesc(pkg.installed_version)}">
                <i class="fas fa-code-branch" style="font-size:0.85em;margin-right:2px;opacity:0.8;"></i>dev v${_hesc(pkg.installed_version)}
              </span>` : ''}
            ${sizeFmt ? `<span style="font-size:0.7em;color:var(--muted);">${sizeFmt}</span>` : ''}
          </div>
        </div>
      </div>

      <!-- Screenshot (first image + multi-counter badge) -->
      <div style="width:100%;aspect-ratio:16/9;border-radius:8px;overflow:hidden;border:1px solid rgba(255,255,255,0.08);
                  background:#050505;display:flex;align-items:center;justify-content:center;position:relative;cursor:pointer;"
           ${previewClickAttr}>
        <img src="${_hesc(screenshots[0])}" style="width:100%;height:100%;object-fit:contain;padding:8px;box-sizing:border-box;
             transition:transform 0.3s ease;" onmouseover="this.style.transform='scale(1.04)'" onmouseout="this.style.transform='scale(1)'"
             loading="lazy" onerror="this.src='https://raw.githubusercontent.com/Hecos-Project/Hecos-Packages/main/Hecos_module_Image_preview.png'">
        ${hasMultiple ? `<div style="position:absolute;bottom:7px;right:9px;background:rgba(0,0,0,.65);color:#fff;font-size:0.68em;padding:2px 8px;border-radius:20px;pointer-events:none;font-weight:600;">1 / ${screenshots.length}</div>` : ''}
      </div>

      <!-- Description -->
      <div style="font-size:0.8em;color:var(--muted);line-height:1.5;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;">
        ${_hesc(pkg.description || 'No description available.')}
      </div>
      <div style="margin-top:-6px;text-align:right;">
        <span onclick="event.stopPropagation();window.hpmStoreShowReadMe('${safeIdJs}')" style="font-size:0.75em;color:var(--accent);cursor:pointer;font-weight:600;">
          ${readMoreLabel} <i class="fas fa-chevron-right" style="font-size:0.8em;margin-left:2px;"></i>
        </span>
      </div>

      <!-- Tags -->
      ${pkg.tags && pkg.tags.length ? `
        <div style="display:flex;gap:5px;flex-wrap:wrap;">
          ${pkg.tags.slice(0, 4).map(t => `<span style="font-size:0.68em;background:rgba(255,255,255,.06);color:var(--muted);padding:2px 8px;border-radius:20px;border:1px solid rgba(255,255,255,.1);">#${_hesc(t)}</span>`).join('')}
        </div>` : ''}

      <!-- Footer -->
      <div style="display:flex;align-items:center;justify-content:space-between;margin-top:auto;padding-top:4px;border-top:1px solid var(--border-color);">
        <div style="font-size:0.72em;color:var(--muted);">
          <i class="fas fa-user" style="margin-right:4px;opacity:.5;"></i>${_hesc(pkg.author || 'Unknown')}
        </div>
        ${actionBtn}
      </div>
    </div>`;
}

// ── Detail Modal HTML skeleton ────────────────────────────────────────────────
function _hpmStoreShowLoading() {
  const grid = document.getElementById('hpm-store-grid');
  if (grid) grid.innerHTML = `
    <div style="text-align:center;padding:50px;color:var(--muted);grid-column:1/-1;">
      <i class="fas fa-spinner fa-spin" style="font-size:1.8em;opacity:.4;"></i>
      <div style="margin-top:10px;font-size:0.85em;">Loading catalog…</div>
    </div>`;
}

function _hpmStoreShowError(errMsg) {
  const grid = document.getElementById('hpm-store-grid');
  if (grid) grid.innerHTML = `
    <div style="text-align:center;padding:50px;color:var(--muted);grid-column:1/-1;">
      <i class="fas fa-exclamation-triangle" style="font-size:2em;color:#f59e0b;opacity:.7;display:block;margin-bottom:10px;"></i>
      <div style="font-size:0.85em;">Could not load store catalog.<br><span style="opacity:.6;">${_hesc(errMsg)}</span></div>
      <button onclick="window.hpmStoreLoad()" class="btn btn-sm btn-outline" style="margin-top:14px;">Retry</button>
    </div>`;
}

function _hpmStoreShowBanner(text, type) {
  const banner = document.getElementById('hpm-store-offline-banner');
  if (!banner) return;
  const color = type === 'warning' ? '#f59e0b' : 'var(--accent)';
  banner.innerHTML = `
    <div style="background:${color}18;border:1px solid ${color}44;color:${color};border-radius:8px;
                padding:10px 14px;font-size:0.82em;margin-bottom:14px;">
      <i class="fas fa-wifi" style="margin-right:6px;"></i>${_hesc(text)}
    </div>`;
  banner.style.display = 'block';
}

function _hpmStoreHideBanner() {
  const banner = document.getElementById('hpm-store-offline-banner');
  if (banner) banner.style.display = 'none';
}

function _hpmStoreShowRefBanner(text, kind, showResetBtn) {
  const banner = document.getElementById('hpm-store-ref-banner');
  if (!banner) return;
  const isErr = kind === 'error';
  const color = isErr ? '#f59e0b' : '#38bdf8';
  const icon = isErr ? 'fa-exclamation-triangle' : 'fa-code-branch';
  const btnHtml = showResetBtn
    ? `<button type="button" onclick="window.hpmResetStoreRef()"
               style="background:${color}22;border:1px solid ${color}66;color:${color};border-radius:7px;padding:4px 10px;font-size:0.88em;font-weight:700;cursor:pointer;white-space:nowrap;">
         <i class="fas fa-undo" style="margin-right:4px;"></i>${_t('Back to main (Latest)', 'Torna a main (Ultima)', 'Volver a main (Última)')}
       </button>`
    : '';
  const closeHtml = isErr
    ? `<button type="button" onclick="document.getElementById('hpm-store-ref-banner').style.display='none'"
               title="${_t('Dismiss', 'Chiudi', 'Cerrar')}"
               style="background:none;border:none;color:${color};cursor:pointer;font-size:14px;padding:0 4px;opacity:0.8;">✕</button>`
    : '';
  banner.innerHTML = `
    <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;
                background:${color}16;border:1px solid ${color}44;color:${color};border-radius:8px;
                padding:9px 14px;font-size:0.82em;margin-bottom:14px;">
      <div style="display:flex;align-items:center;gap:8px;min-width:0;flex:1;">
        <i class="fas ${icon}" style="flex-shrink:0;"></i>
        <span>${_hesc(text)}</span>
      </div>
      <div style="display:flex;align-items:center;gap:6px;flex-shrink:0;">
        ${btnHtml}${closeHtml}
      </div>
    </div>`;
  banner.style.display = 'block';
}

function _hpmStoreHideRefBanner() {
  const banner = document.getElementById('hpm-store-ref-banner');
  if (banner) banner.style.display = 'none';
}

document.addEventListener('hpmProgressUpdate', (e) => {
    const modal = document.getElementById('hpm-store-progress-modal');
    if (modal && modal.style.display !== 'none') {
        const msg = document.getElementById('hpm-store-progress-msg');
        if (msg) msg.textContent = e.detail.message || e.detail.step || '';
    }
});
