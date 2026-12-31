/**
 * config_core_navigation.js
 * Tab switching, lazy panel loading, view mode, category filters.
 * Depends on: config_core_utils.js (fetchWithTimeout)
 * Uses globals: _panelCache, _panelFetching, viewMode, activeTab, uiState
 *               (all declared in config_core.js entry point)
 */

/**
 * Tab switching — supports lazy-loaded panels.
 * First click: fetches HTML from server, injects into #panel-container.
 * Subsequent clicks served from DOM (no fetch).
 */
async function showTab(name, skipScroll = false) {
  if (name && typeof name === "string" && name.startsWith("tab-")) {
    name = name.slice(4);
  }
  // Legacy alias: media_player was packaged out of core 'media' tab
  if (name === 'media') {
    name = 'media_player';
  }
  let targetId = name;
  const hub = window.CONFIG_HUB;
  const mod = (hub && hub.modules) ? hub.modules.find(m => m.id === name) : null;

  // Welcome & Standalone Package Manager screen toggling
  const centerWrap          = document.getElementById('hub-control-center');
  const mainWrapper         = document.getElementById('config-main-ui-wrapper');
  const welcomeContainer    = document.getElementById('config-welcome-container');
  const tBar                = document.getElementById('tabs-bar-container');
  const wall                = document.getElementById('config-wall');
  const isStandaloneManager = (name === 'packages' || name === 'hpm-settings');
  const isFocusMode         = !isStandaloneManager && name !== 'welcome' && !!(centerWrap && centerWrap.classList.contains('hub-panel-focus'));
  const searchBar           = document.getElementById('hecos-search-bar');

  if (centerWrap) {
      centerWrap.classList.toggle('hub-standalone-manager', isStandaloneManager);
  }

  if (name === 'welcome') {
      if (welcomeContainer) welcomeContainer.style.display = 'block';
      if (mainWrapper)      mainWrapper.style.setProperty('display', 'none', 'important');
      if (searchBar)        searchBar.style.display = '';
  } else if (isStandaloneManager) {
      if (welcomeContainer) welcomeContainer.style.display = 'none';
      if (searchBar)        searchBar.style.setProperty('display', 'none', 'important');
      if (tBar)             tBar.style.setProperty('display', 'none', 'important');
      if (wall)             wall.style.setProperty('display', 'none', 'important');
      if (mainWrapper)      mainWrapper.style.setProperty('display', 'none', 'important');
      try {
          if (window.location.hash !== '#' + name) {
              history.replaceState(null, '', '#' + name);
          }
      } catch (_) {}
  } else if (isFocusMode) {
      if (welcomeContainer) welcomeContainer.style.display = 'none';
      if (searchBar)        searchBar.style.setProperty('display', 'none', 'important');
      if (tBar)             tBar.style.setProperty('display', 'none', 'important');
      if (wall)             wall.style.setProperty('display', 'none', 'important');
      if (mainWrapper)      mainWrapper.style.setProperty('display', 'none', 'important');
  } else {
      if (welcomeContainer) welcomeContainer.style.display = 'none';
      if (searchBar)        searchBar.style.removeProperty('display');
      if (mainWrapper) {
          mainWrapper.style.removeProperty('display');
          mainWrapper.style.display = 'block';
      }
      if (tBar) {
          tBar.style.removeProperty('display');
          tBar.style.display = (viewMode === 'tabs') ? 'block' : 'none';
      }
      if (wall) {
          wall.style.removeProperty('display');
          wall.style.display = (viewMode === 'wall') ? 'flex' : 'none';
      }
  }

  // Resolve target ID via tagMap or MCP category
  if (hub.tagMap && hub.tagMap[mod?.pluginTag]) {
      targetId = hub.tagMap[mod.pluginTag];
  } else if (mod && mod.cat === 'MCP') {
      targetId = 'mcp';
  }

  // Fallback redirect for plugins without a dedicated panel
  if (!_panelCache[targetId] && mod && mod.cat === 'PLUGINS') {
      console.log(`Panel ${targetId} not found. Redirecting to plugins toggle list.`);
      targetId = 'plugins';
  }

  activeTab = name;
  sessionStorage.setItem('hecos-config-tab', name);
  if (window.HubPanelNav && typeof window.HubPanelNav.onTabShown === 'function') {
      window.HubPanelNav.onTabShown(name);
  }

  if (name !== 'welcome' && activeTab === 'welcome') {
    sessionStorage.setItem('hecos-config-welcome-seen', 'true');
    uiState.collapsedCategories = [];
  }

  // Clear NEW badge if present
  try {
      let newPanels = JSON.parse(localStorage.getItem('hpm_new_panels') || '[]');
      let newPanelsTs = JSON.parse(localStorage.getItem('hpm_new_panels_ts') || '{}');
      if (newPanels.includes(targetId) || newPanels.includes(name)) {
          newPanels = newPanels.filter(p => p !== targetId && p !== name);
          delete newPanelsTs[targetId];
          delete newPanelsTs[name];
          localStorage.setItem('hpm_new_panels', JSON.stringify(newPanels));
          localStorage.setItem('hpm_new_panels_ts', JSON.stringify(newPanelsTs));
          // Remove badge from DOM immediately
          document.querySelectorAll(`#tab-${name} .new-badge, button.tab[onclick="showTab('${name}')"] .new-badge, div.module-card[onclick="showTab('${name}')"] .new-badge`).forEach(el => el.remove());
      }
  } catch(e) {}



  // Lazy load: fetch panel HTML if not yet in DOM
  if (name !== 'welcome' && !_panelCache[targetId]) {
    if (_panelFetching[targetId]) {
      await _panelFetching[targetId];
    } else {
      _panelFetching[targetId] = _loadPanel(targetId);
      await _panelFetching[targetId];
      delete _panelFetching[targetId];
    }
  }

  let panel = document.getElementById('tab-' + targetId);

  // After lazy load, handle plugins fallback scroll
  if (!panel && mod && mod.cat === 'PLUGINS') {
      targetId = 'plugins';
      panel    = document.getElementById('tab-plugins');
      setTimeout(() => {
          const row = document.querySelector(`[data-plugin="${mod.pluginTag || name.toUpperCase().replace('-','_')}"]`);
          if (row) {
              const parentRow = row.closest('.plugin-row');
              if (parentRow) {
                  parentRow.scrollIntoView({ behavior: 'smooth', block: 'center' });
                  parentRow.style.background = 'rgba(108,140,255,0.1)';
                  setTimeout(() => { parentRow.style.background = ''; }, 2000);
              }
          }
      }, 300);
  }

  document.querySelectorAll('.panel').forEach(p       => p.classList.remove('active'));
  document.querySelectorAll('.tab').forEach(t         => t.classList.remove('active'));
  document.querySelectorAll('.module-card').forEach(c => c.classList.remove('active'));

  if (panel) panel.classList.add('active');

  // Highlight active tab button
  const tabBtn = document.querySelector(`.tab[onclick*="'${name}'"]`);
  if (tabBtn) tabBtn.classList.add('active');
  else {
      const containerTab = document.querySelector(`.tab[onclick*="'${targetId}'"]`);
      if (containerTab) containerTab.classList.add('active');
  }

  const card = document.querySelector(`.module-card[onclick*="'${name}'"]`);
  if (card) card.classList.add('active');

  // Sync Left Sidebar Rail state between Categories vs standalone Module Manager vs Focus Mode
  const railPmBtn = document.getElementById('hub-rail-packages-btn');
  if (railPmBtn) railPmBtn.classList.toggle('active', isStandaloneManager);
  const inFocusMode = !!(centerWrap && centerWrap.classList.contains('hub-panel-focus'));
  if (isStandaloneManager) {
      if (centerWrap) centerWrap.classList.remove('hub-panel-focus');
      document.querySelectorAll('#config-filter-tabs .filter-btn').forEach(b => b.classList.remove('active'));
      window.scrollTo({ top: 0, behavior: 'auto' });
  } else if (inFocusMode && panel) {
      // Hybrid Page-Flip Mode: cards hidden above, align panel title flush with sidebar rail
      window.scrollTo({ top: 0, behavior: 'auto' });
  } else if (panel && !skipScroll) {
      _scrollPanelAlignedToRail(panel);
  }

  // Call panel-specific load functions
  if (name === 'users'   || targetId === 'users') {
      if (typeof loadMyProfile  === 'function') loadMyProfile();
      if (typeof loadUsersData  === 'function') loadUsersData();
  }
  if (name === 'payload' && typeof loadPayloadData === 'function') loadPayloadData();
  if (name === 'drive'   && typeof loadDriveConfig === 'function') loadDriveConfig();
  if (name === 'reminder' && typeof window.refreshReminderConfig === 'function') {
      window.refreshReminderConfig();
      if (typeof window.refreshPresetRingtones === 'function') window.refreshPresetRingtones();
  }
  if (name === 'calendar' && typeof window.hcal !== 'undefined') {
      if (typeof window.hcal.refresh === 'function') window.hcal.refresh();
  }
  if (name === 'logs' && typeof startLogStream === 'function') {
      startLogStream();
      if (typeof refreshLogFiles === 'function') refreshLogFiles();
      setTimeout(() => {
          if (typeof activeLogWindows !== 'undefined') {
              activeLogWindows.forEach(w => { if (w && w.body) w.body.scrollTop = w.body.scrollHeight; });
          }
      }, 50);
  }
  if ((name === 'keymanager' || targetId === 'keymanager') && typeof kmRefresh    === 'function') kmRefresh();
  if ((name === 'ia'         || name === 'persona')        && typeof personaRefresh === 'function') personaRefresh();
  if ((name === 'lists'      || targetId === 'lists')      && typeof listsInit     === 'function') listsInit();
  if ((name === 'backup'     || targetId === 'backup')     && typeof backupPanelInit === 'function') backupPanelInit();
  if (name === 'builder' && typeof window.builderRefreshSources === 'function') window.builderRefreshSources();
  if (name === 'hpm-settings' && typeof window.hpmLoadSettingsRepos === 'function') window.hpmLoadSettingsRepos();
  if (name === 'packages' && typeof window.hpmLoadRepositories === 'function') window.hpmLoadRepositories();
  if ((name === 'netsearch' || targetId === 'netsearch') && typeof window.loadNetSearchPanelConfig === 'function') window.loadNetSearchPanelConfig();
  if ((name === 'presenter' || targetId === 'presenter') && typeof window.loadPresenterConfig === 'function') window.loadPresenterConfig();
  if ((name === 'playbooks' || targetId === 'playbooks') && window.HecosPlaybooks && typeof window.HecosPlaybooks.reloadList === 'function') window.HecosPlaybooks.reloadList();
  if ((name === 'action-plans' || targetId === 'action-plans') && window.ActionPlansHub && typeof window.ActionPlansHub.refresh === 'function') {
      window.ActionPlansHub.refresh();
  }
  if ((name === 'awareness' || targetId === 'awareness') && typeof window.awLoadPanel === 'function') {
      window.awLoadPanel();
  }
  if ((name === 'companion' || targetId === 'companion') && typeof window.companionLoadPanel === 'function') {
      window.companionLoadPanel();
  }
  if ((name === 'flows' || targetId === 'flows') && typeof window.refreshFlowsHub === 'function') {
      window.refreshFlowsHub();
  }
  if ((name === 'automation' || targetId === 'automation') && typeof window.reloadAutomationPanel === 'function') {
      window.reloadAutomationPanel();
  }
  if ((name === 'hdcs' || targetId === 'hdcs') && window.HDCS_Panel && typeof window.HDCS_Panel.init === 'function') {
      window.HDCS_Panel.init();
  }
  if (name === 'voice' || targetId === 'voice' || name === 'audio' || targetId === 'audio') {
      if (typeof window.refreshTTSEnginesRuntime === 'function') window.refreshTTSEnginesRuntime(false);
  }
  if (name === 'igen' || targetId === 'igen') {
      if (typeof window.initImageGenPanel === 'function') {
          window.initImageGenPanel(false);
      } else if (typeof window.reloadIgenPanel === 'function') {
          window.reloadIgenPanel();
      }
  }
  
  // Scroll panel container to top
  if (!skipScroll) {
    const panelContainer = document.getElementById('panel-container');
    if (panelContainer) panelContainer.scrollTop = 0;
  }
}

/**
 * Fetches a config panel fragment and injects it into #panel-container.
 */
async function _loadPanel(panelId) {
  const container = document.getElementById('panel-container');
  const skeleton  = document.getElementById('panel-skeleton');
  if (!container) return;

  if (skeleton) skeleton.style.display = 'block';
  try {
    let html;
    if (window._panelHTMLCache && window._panelHTMLCache[panelId]) {
        // Served from in-memory prefetch cache — no network request needed
        html = window._panelHTMLCache[panelId];
        delete window._panelHTMLCache[panelId];
    } else {
        const res = await fetchWithTimeout(`/hecos/config/fragment/${panelId}`);
        if (!res.ok) {
            // Read error body — the server now returns detailed exception info
            let errBody = '';
            try { errBody = await res.text(); } catch(_) {}
            console.error(`[LazyHub] Panel '${panelId}' server error ${res.status}:`, errBody);
            container.insertAdjacentHTML('beforeend',
              `<div class="panel active" id="tab-${panelId}" style="padding:30px; color:var(--red);">
                ⚠️ Failed to load panel <strong>${panelId}</strong> (HTTP ${res.status}).<br>
                <details style="margin-top:10px;font-size:12px;opacity:.7">
                  <summary>Server error details</summary>
                  <div style="margin-top:8px;padding:10px;background:rgba(255,0,0,.1);border-radius:6px">${errBody || 'No details available.'}</div>
                </details>
              </div>`
            );
            return;
        }
        html = await res.text();
    }

    const tmp = document.createElement('div');
    tmp.innerHTML = html;

    // Extract scripts before injecting (they won't auto-run)
    const scripts = Array.from(tmp.querySelectorAll('script'));
    scripts.forEach(s => s.parentNode.removeChild(s));

    while (tmp.firstChild) {
      container.appendChild(tmp.firstChild);
    }
    _panelCache[panelId] = true;

    // Remove the search-only prefetch copy (script-stripped) now that the real panel is loaded
    const prefetchWrap = document.getElementById('_prefetch-hidden-wrap');
    if (prefetchWrap) {
        const stale = prefetchWrap.querySelector(`[id="tab-${panelId}"]`);
        if (stale) stale.remove();
    }

    // Execute scripts sequentially to preserve dependency order
    for (const oldScript of scripts) {
      await new Promise((resolve) => {
        const newScript = document.createElement('script');
        Array.from(oldScript.attributes).forEach(attr => newScript.setAttribute(attr.name, attr.value));
        newScript.textContent = oldScript.textContent;
        if (newScript.src) {
          newScript.onload  = () => resolve();
          newScript.onerror = () => { console.error(`[LazyHub] Failed to load script: ${newScript.src}`); resolve(); };
        } else {
          document.head.appendChild(newScript);
          resolve();
          return;
        }
        document.head.appendChild(newScript);
      });
    }

    window.injectIconsInPanel(panelId);
    if (typeof populateUI            === 'function') populateUI();
    if (typeof initRestartIndicators === 'function') initRestartIndicators();
    if (window.HecosSearch && typeof window.HecosSearch.run === 'function') {
        const inp = document.getElementById('zs-input');
        if (inp && inp.value.trim()) {
            window.HecosSearch.run(inp.value.trim());
        }
    }
    console.log(`[LazyHub] Panel '${panelId}' loaded and injected.`);
  } catch (e) {
    console.error(`[LazyHub] Failed to load panel '${panelId}':`, e);
    container.insertAdjacentHTML('beforeend',
      `<div class="panel active" id="tab-${panelId}" style="padding:30px; color:var(--red);">
        ⚠️ Failed to load panel <strong>${panelId}</strong>. Please try again.<br>
        <small style="opacity:.6">${e.message || e}</small>
      </div>`
    );
  } finally {
    if (skeleton) skeleton.style.display = 'none';
  }
}

/** Switches between tabs/wall view and persists the choice. */
function setViewMode(mode, silent = false) {
    const normMode = (mode === 'tabs' || mode === 'wall')
        ? mode
        : ((localStorage.getItem('hecos-config-view') === 'tabs') ? 'tabs' : 'wall');
    viewMode = normMode;
    window.viewMode = normMode;
    localStorage.setItem('hecos-config-view', normMode);

    const centerWrap    = document.getElementById('hub-control-center');
    const tabsContainer = document.getElementById('tabs-bar-container');
    const wallContainer = document.getElementById('config-wall');
    const switcherTabs  = document.getElementById('view-tabs');
    const switcherWall  = document.getElementById('view-wall');

    // If user explicitly clicks Tabs/Wall in header while inside standalone Package Manager or Page Only mode, return to Hub
    const inFocus = !!(centerWrap && centerWrap.classList.contains('hub-panel-focus'));
    if (!silent && (activeTab === 'packages' || activeTab === 'hpm-settings' || inFocus)) {
        _exitWelcomeIfActive();
    }

    const inStandalone = silent && (activeTab === 'packages' || activeTab === 'hpm-settings' || !!(centerWrap && centerWrap.classList.contains('hub-standalone-manager')) || inFocus);

    if (normMode === 'wall') {
        if (!inStandalone) {
            if (tabsContainer) tabsContainer.style.display = 'none';
            if (wallContainer) wallContainer.style.display = 'flex';
        }
        if (switcherWall)  switcherWall.classList.add('active');
        if (switcherTabs)  switcherTabs.classList.remove('active');
        renderConfigHub('wall');
    } else {
        if (!inStandalone) {
            if (tabsContainer) tabsContainer.style.display = 'block';
            if (wallContainer) wallContainer.style.display = 'none';
        }
        if (switcherTabs)  switcherTabs.classList.add('active');
        if (switcherWall)  switcherWall.classList.remove('active');
        renderConfigHub('tabs');
    }
}

/** Collapses/expands a category group and persists the state. */
function toggleCategory(catId) {
    if (catId) window.hpmMarkCategorySeen?.(catId);
    const idx = uiState.collapsedCategories.indexOf(catId);
    if (idx === -1) {
        uiState.collapsedCategories.push(catId);
    } else {
        uiState.collapsedCategories.splice(idx, 1);
    }
    saveUIState();
    renderConfigHub();
}

/** Expands or collapses all category groups. */
function toggleAllCategories(expanded) {
    const hub = window.CONFIG_HUB;
    if (!hub || !hub.categories) return;
    uiState.collapsedCategories = expanded ? [] : Object.keys(hub.categories);
    saveUIState();
    renderConfigHub();
}

function _syncHubStickyTop() {
    const header = document.querySelector('header');
    let topOffset = 76;
    if (header) {
        const hdrH = Math.ceil(header.getBoundingClientRect().height);
        if (hdrH > 0) topOffset = Math.max(76, hdrH + 16);
    }
    document.documentElement.style.setProperty('--hub-sticky-top', `${topOffset}px`);
    return topOffset;
}
window._syncHubStickyTop = _syncHubStickyTop;

function _initHubStickyObserver() {
    _syncHubStickyTop();
    const header = document.querySelector('header');
    if (header && typeof ResizeObserver !== 'undefined' && !window._hubHdrResizeObs) {
        window._hubHdrResizeObs = new ResizeObserver(() => _syncHubStickyTop());
        window._hubHdrResizeObs.observe(header);
    }
    window.addEventListener('resize', _syncHubStickyTop);
}
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', _initHubStickyObserver, { once: true });
} else {
    _initHubStickyObserver();
}

function _scrollPanelAlignedToRail(panel) {
    if (!panel) return;
    const doAlign = (behavior) => {
        if (!panel.classList.contains('active')) return;
        const targetOffset = _syncHubStickyTop();
        const rail = document.getElementById('hub-sidebar-rail');
        const railTop = rail ? Math.round(rail.getBoundingClientRect().top) : targetOffset;
        // Align panel top flush with whichever sits lower: the sticky rail or the header clearance
        const alignY = Math.max(targetOffset, railTop > 0 && railTop <= targetOffset + 24 ? railTop : targetOffset);
        const rect = panel.getBoundingClientRect();
        const destY = Math.max(0, Math.round(window.pageYOffset + rect.top - alignY));
        window.scrollTo({ top: destY, behavior });
    };
    requestAnimationFrame(() => doAlign('auto'));
    // Re-align after lazy panel CSS/sub-layout finishes settling
    setTimeout(() => doAlign('auto'), 180);
    setTimeout(() => doAlign('auto'), 420);
}

function _exitWelcomeIfActive() {
    const centerWrap = document.getElementById('hub-control-center');
    const wasStandalone = (activeTab === 'packages' || activeTab === 'hpm-settings' || !!(centerWrap && centerWrap.classList.contains('hub-standalone-manager')));
    const wasFocus = !!(centerWrap && centerWrap.classList.contains('hub-panel-focus'));

    if (centerWrap) {
        centerWrap.classList.remove('hub-standalone-manager');
        centerWrap.classList.remove('hub-panel-focus');
    }
    if (wasFocus) {
        if (window.HubPanelNav && typeof window.HubPanelNav.syncFocusState === 'function') {
            window.HubPanelNav.syncFocusState(false);
        } else {
            try { localStorage.setItem('hecos-hub-panel-focus', '0'); } catch (_) {}
        }
    }
    const railPmBtn = document.getElementById('hub-rail-packages-btn');
    if (railPmBtn) railPmBtn.classList.remove('active');

    if (activeTab === 'welcome' || wasStandalone || wasFocus) {
        const welcomeContainer = document.getElementById('config-welcome-container');
        if (welcomeContainer) welcomeContainer.style.display = 'none';
        const searchBar = document.getElementById('hecos-search-bar');
        if (searchBar) searchBar.style.removeProperty('display');
        if (wasStandalone) {
            document.querySelectorAll('#tab-packages, #tab-hpm-settings').forEach(p => p.classList.remove('active'));
            try {
                if (window.location.hash === '#packages' || window.location.hash === '#hpm-settings') {
                    history.replaceState(null, '', window.location.pathname + window.location.search);
                }
            } catch (_) {}
        }
        if (activeTab === 'welcome' || wasStandalone) {
            sessionStorage.setItem('hecos-config-welcome-seen', 'true');
            sessionStorage.setItem('hecos-config-tab', '');
            activeTab = '';
            uiState.collapsedCategories = [];
        }
        const mainWrapper = document.getElementById('config-main-ui-wrapper');
        if (mainWrapper) {
            mainWrapper.style.removeProperty('display');
            mainWrapper.style.display = 'block';
        }
        const tBar = document.getElementById('tabs-bar-container');
        if (tBar) {
            tBar.style.removeProperty('display');
            tBar.style.display = (viewMode === 'tabs') ? 'block' : 'none';
        }
        const wall = document.getElementById('config-wall');
        if (wall) {
            wall.style.removeProperty('display');
            wall.style.display = (viewMode === 'wall') ? 'flex' : 'none';
        }
    }
}

function _scrollToHubTop() {
    requestAnimationFrame(() => {
        window.scrollTo({ top: 0, behavior: 'smooth' });
        const mainWrap = document.getElementById('config-main-ui-wrapper');
        if (mainWrap && mainWrap.scrollTop > 0) mainWrap.scrollTop = 0;
        const wall = document.getElementById('config-wall');
        if (wall && wall.scrollTop > 0) wall.scrollTop = 0;
    });
}

/** Applies a category filter and re-renders the hub. */
function setCategoryFilter(cat) {
    const normCat = (!cat || cat === 'ALL')
        ? 'ALL'
        : ((typeof window.normalizeHubCategory === 'function') ? window.normalizeHubCategory(cat) : cat);
    window.activeCategoryFilter = normCat;
    sessionStorage.setItem('hecos-config-filter', normCat);
    if (normCat && normCat !== 'ALL') window.hpmMarkCategorySeen?.(normCat);

    _exitWelcomeIfActive();
    renderConfigHub(viewMode);
    _scrollToHubTop();
}

/** Applies a technical module type filter (Sidebar Rail) and re-renders the hub. */
function setTypeFilter(type) {
    const cleanType = (!type || type === 'ALL') ? 'ALL' : String(type).toLowerCase().trim();
    window.activeTypeFilter = cleanType;
    sessionStorage.setItem('hecos-config-type-filter', cleanType);
    _exitWelcomeIfActive();
    renderConfigHub(viewMode);
    _scrollToHubTop();
}

/** Toggles collapsed icon-only state on the desktop Central Hub sidebar rail. */
function toggleHubRailCollapse(forceState) {
    const wrap = document.getElementById('hub-control-center');
    if (!wrap) return;
    const shouldCollapse = (typeof forceState === 'boolean')
        ? forceState
        : !wrap.classList.contains('rail-collapsed');
    wrap.classList.toggle('rail-collapsed', shouldCollapse);
    try { localStorage.setItem('hecos-hub-rail-collapsed', shouldCollapse ? '1' : '0'); } catch (_) {}
    if (typeof renderFilterTabs === 'function') renderFilterTabs();
}

window.showTab               = showTab;
window.setViewMode           = setViewMode;
window.toggleCategory        = toggleCategory;
window.toggleAllCategories   = toggleAllCategories;
window.setCategoryFilter     = setCategoryFilter;
window.setTypeFilter         = setTypeFilter;
window.toggleHubRailCollapse = toggleHubRailCollapse;

/**
 * Silent background fetch for a panel.
 *
 * Strategy:
 *  1. Fetch raw HTML and store in window._panelHTMLCache (used by _loadPanel on click).
 *  2. Inject a script-stripped, style-hidden copy inside a hidden wrapper that lives
 *     inside #panel-container (and therefore #config-form), so config_search.js can
 *     find it via  document.querySelectorAll('#config-form .panel').
 *  3. When the user clicks the tab, showTab sees _panelCache[pid] is falsy, calls
 *     _loadPanel which reads from cache, injects with scripts, then REMOVES the
 *     search-only copy.
 */
async function _prefetchPanel(panelId) {
    if (_panelCache[panelId]) return;
    if (window._panelHTMLCache && window._panelHTMLCache[panelId]) return;
    try {
        const res = await fetch(`/hecos/config/fragment/${panelId}`);
        if (!res.ok) return;
        const html = await res.text();
        if (_panelCache[panelId]) return;  // User clicked while fetching

        // Store raw HTML for _loadPanel to use — avoids a second network request
        if (!window._panelHTMLCache) window._panelHTMLCache = {};
        window._panelHTMLCache[panelId] = html;

        // Build a script-stripped copy for search indexing
        const tmp = document.createElement('div');
        tmp.innerHTML = html;
        tmp.querySelectorAll('script, style').forEach(el => el.remove());
        // CRITICAL BUGFIX: Strip all IDs (except the top tab) so config_mapper doesn't 
        // accidentally read these uninitialized raw inputs and overwrite backend state!
        tmp.querySelectorAll('[id]').forEach(el => {
            if (!el.id.startsWith('tab-')) el.removeAttribute('id');
        });

        // Wrap it in a hidden container INSIDE panel-container so #config-form .panel works
        const container = document.getElementById('panel-container');
        if (!container) return;
        let wrapper = document.getElementById('_prefetch-hidden-wrap');
        if (!wrapper) {
            wrapper = document.createElement('div');
            wrapper.id = '_prefetch-hidden-wrap';
            wrapper.setAttribute('aria-hidden', 'true');
            wrapper.style.display = 'none';
            container.appendChild(wrapper);
        }
        // Only add if not already there
        if (!wrapper.querySelector(`[id="tab-${panelId}"]`)) {
            while (tmp.firstChild) wrapper.appendChild(tmp.firstChild);
        }

        // Re-run search if user is actively searching
        if (window.HecosSearch && typeof window.HecosSearch.run === 'function') {
            const inp = document.getElementById('zs-input');
            if (inp && inp.value.trim()) window.HecosSearch.run(inp.value.trim());
        }
    } catch (e) { /* silent fail */ }
}



const _prefetchQueue = {};  // panelId → Promise

window._hecosSearchIndex = window._hecosSearchIndex || {
    running: false,
    done: false,
    loaded: 0,
    total: 0
};

function _notifySearchIndex() {
    if (window.HecosSearch && typeof window.HecosSearch.onIndexProgress === 'function') {
        try { window.HecosSearch.onIndexProgress(window._hecosSearchIndex); } catch (_) {}
    }
}

/**
 * Background Progressive Hydration
 * Silently fetches all panels in the background so the search engine can
 * index ALL configuration content without the user having to open each tab.
 */
window._startProgressiveHydration = function(delayMs = 1500, force = false) {
    // Check the user-facing toggle FIRST — never lock _hydrationStarted when disabled!
    let preloadEnabled = localStorage.getItem('hecos-search-preload') === '1';
    if (!preloadEnabled) {
        try {
            const raw = JSON.parse(localStorage.getItem('hecos-search-settings') || '{}');
            if (raw && raw.preload_panels === true) {
                preloadEnabled = true;
                localStorage.setItem('hecos-search-preload', '1');
            }
        } catch (_) {}
    }
    if (!preloadEnabled) {
        console.log("[LazyHub] Search preload is disabled. Skipping background hydration.");
        return;
    }

    if (window._hydrationStarted && !force) return;
    if (window._hecosSearchIndex.running) return;
    if (window._hecosSearchIndex.done && !force) return;
    window._hydrationStarted = true;

    setTimeout(async () => {
        const hub = window.CONFIG_HUB;
        if (!hub || !Array.isArray(hub.modules)) {
            window._hydrationStarted = false;
            return;
        }

        // Build unique list of panels to index
        const seen = new Set();
        const targets = [];
        for (const mod of hub.modules) {
            if (!mod || mod.external) continue;
            let pid = mod.id;
            if (hub.tagMap && hub.tagMap[mod.pluginTag]) {
                pid = hub.tagMap[mod.pluginTag];
            } else if (mod.cat === 'MCP') {
                pid = 'mcp';
            } else if (mod.cat === 'PLUGINS') {
                pid = 'plugins';
            }
            if (!pid || seen.has(pid)) continue;
            seen.add(pid);
            targets.push(pid);
        }

        window._hecosSearchIndex = {
            running: true,
            done: false,
            loaded: 0,
            total: targets.length
        };
        _notifySearchIndex();

        console.log(`[LazyHub] Starting silent background hydration (${targets.length} panels)...`);
        let loaded = 0;
        for (const pid of targets) {
            // Stop gracefully if user turned off preload mid-run
            if (localStorage.getItem('hecos-search-preload') !== '1') {
                window._hecosSearchIndex.running = false;
                window._hydrationStarted = false;
                _notifySearchIndex();
                console.log("[LazyHub] Search preload turned off — hydration paused.");
                return;
            }
            if (!_panelCache[pid]) {
                if (!_prefetchQueue[pid]) {
                    _prefetchQueue[pid] = _prefetchPanel(pid);
                }
                await _prefetchQueue[pid];
                // Short yield so the browser stays responsive on older machines
                await new Promise(r => setTimeout(r, 150));
            }
            loaded++;
            window._hecosSearchIndex.loaded = loaded;
            _notifySearchIndex();
        }

        window._hecosSearchIndex.running = false;
        window._hecosSearchIndex.done = true;
        _notifySearchIndex();
        console.log("[LazyHub] Silent hydration done — all panels indexed.");
    }, delayMs);
};

