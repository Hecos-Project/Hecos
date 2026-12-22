/**
 * config_mapper_plugins.js
 * ─────────────────────────────────────────────────────────────────────────────
 * Core & Native Plugin Manager rendering, live state sync, and payload builder.
 * Renders the "Core System" (tab-plugins) list in the Central Hub / Packet Manager.
 * Depends on: config_mapper_utils.js
 */

// Modern Core System view state (matches Package Library UX)
window._coreModulesState = window._coreModulesState || {
  viewMode: localStorage.getItem('hpm_builtin_view_mode') || 'list',
  catFilter: 'ALL',
  search: '',
};

function _coreEsc(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;')
    .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function _coreTi(en, it, es) {
  const l = (document.documentElement.lang || 'en').toLowerCase();
  if (l.startsWith('it')) return it;
  if (l.startsWith('es')) return es;
  return en;
}

function _coreEnsureInfoScript(cb) {
  if (typeof window.hpmShowCapabilities === 'function' && typeof window.hpmShowDocs === 'function') {
    cb();
    return;
  }
  const s = document.createElement('script');
  s.src = '/static/js/packages_panel_manage_info.js';
  s.onload = cb;
  document.head.appendChild(s);
}

window.coreShowCapabilities = function(id, name) {
  _coreEnsureInfoScript(() => window.hpmShowCapabilities(id, name));
};

window.coreShowDocs = function(id, name) {
  _coreEnsureInfoScript(() => window.hpmShowDocs(id, name));
};

window.coreSetViewMode = function(mode) {
  window._coreModulesState.viewMode = (mode === 'wall') ? 'wall' : 'list';
  try { localStorage.setItem('hpm_builtin_view_mode', window._coreModulesState.viewMode); } catch (_) {}
  renderPlugins(window.cfg?.plugins || {});
};

window.coreSetCategory = function(cat) {
  window._coreModulesState.catFilter = cat || 'ALL';
  renderPlugins(window.cfg?.plugins || {});
};

window.coreSetSearch = function(val) {
  window._coreModulesState.search = String(val || '');
  renderPlugins(window.cfg?.plugins || {});
  const inp = document.getElementById('core-modules-search-input');
  if (inp) {
    inp.focus();
    const len = inp.value.length;
    try { inp.setSelectionRange(len, len); } catch (_) {}
  }
};

function renderPlugins(plugins) {
  const cont = document.getElementById('plugin-list');
  if (!cont) return;
  const hub = window.CONFIG_HUB;
  if (!hub || !Array.isArray(hub.modules)) return;
  const I18N = window.I18N || {};
  plugins = plugins || (window.cfg && window.cfg.plugins) || {};

  const st = window._coreModulesState;
  const query = (st.search || '').trim().toLowerCase();

  const CORE_RED = (window.HPM_TYPE_META && window.HPM_TYPE_META.core_module && window.HPM_TYPE_META.core_module.color) || '#ff4444';

  // Collect all built-in Core & native modules (excluding HPM packages & meta tabs)
  const items = [];
  const catCounts = { ALL: 0 };

  hub.modules.forEach(m => {
    if (m.id === 'plugins' || m.id === 'packages' || m.id === 'hpm-settings' || m.isExtension) return;
    if (m.isHpm) return;

    const tag = m.pluginTag || (m.id ? m.id.toUpperCase().replace(/-/g, '_') : null);
    if (!tag) return;

    const pCfg = plugins[tag] || { enabled: true };
    const on = pCfg.enabled !== false;
    const lazyOn = pCfg.lazy_load === true;
    let name = window.t ? window.t(m.label) : m.label;
    if (name === m.label && name === name.toUpperCase()) {
      name = name.charAt(0) + name.slice(1).toLowerCase();
    }

    const descKey = 'webui_conf_plugin_desc_' + tag.toLowerCase();
    const descAlt = 'webui_desc_' + tag.toLowerCase();
    let desc = '';
    if (window.t && window.t(descKey) !== descKey) desc = window.t(descKey);
    else if (window.t && window.t(descAlt) !== descAlt) desc = window.t(descAlt);
    else if (I18N['plugin_desc_' + tag.toLowerCase()]) desc = I18N['plugin_desc_' + tag.toLowerCase()];
    else if (m.descKey && window.t && window.t(m.descKey) !== m.descKey) desc = window.t(m.descKey);
    else if (m.description) desc = m.description;
    else desc = name;

    const icon = window.getIconForModule ? window.getIconForModule(m.id, name, m.icon) : (m.icon || '<i class="fas fa-cube"></i>');
    const mType = m.isCore ? 'core_module' : (pCfg.module_type || 'plugin');
    const normCat = (typeof window.normalizeHubCategory === 'function')
      ? window.normalizeHubCategory(m.cat, m.id, mType)
      : (m.cat || 'SYSTEM');

    const disableLazy = ['REMINDER','CALENDAR','WEB_UI','MCP_BRIDGE','DASHBOARD','SYSTEM','KEYMANAGER','SHORTCUTS','LOGS','USERS','PRIVACY','COMPANION','VISION'].includes(tag);
    const disableEnabled = ['WEB_UI','SYSTEM','KEYMANAGER','PAYLOAD','HELP'].includes(tag);

    // Child extensions
    const children = [];
    hub.modules.forEach(child => {
      if (!child.isExtension || child.parentPluginTag !== tag) return;
      const childTag = child.pluginTag;
      const extId = childTag.replace(tag + '_', '').toLowerCase();
      const extCfg = (pCfg.extensions || {})[extId] || {};
      const childName = window.t ? window.t(child.label) : child.label;
      const childDescKey = 'webui_desc_' + childTag.toLowerCase();
      const childDesc = (window.t && window.t(childDescKey) !== childDescKey) ? window.t(childDescKey) : childName;
      children.push({
        tag: childTag,
        extId,
        enabled: extCfg.enabled !== false,
        name: childName,
        desc: childDesc,
        icon: child.icon || '<i class="fas fa-plug"></i>',
      });
    });

    catCounts.ALL += 1;
    catCounts[normCat] = (catCounts[normCat] || 0) + 1;

    items.push({
      id: m.id,
      tag,
      name,
      desc,
      icon,
      mType,
      cat: normCat,
      color: CORE_RED,
      on,
      lazyOn,
      disableLazy,
      disableEnabled,
      children,
    });
  });

  // Update badge count with true total built-in modules
  if (items.length > 0 && typeof window.hpmUpdateCount === 'function') {
    window.hpmUpdateCount('builtin', items.length);
  }

  // Filter by category & search
  const visible = items.filter(it => {
    if (st.catFilter !== 'ALL' && it.cat !== st.catFilter) return false;
    if (query) {
      const hay = `${it.name} ${it.id} ${it.tag} ${it.desc} ${it.cat}`.toLowerCase();
      if (!hay.includes(query)) return false;
    }
    return true;
  });

  // Toolbar: Search + List/Wall Switcher + Category Filter Pills
  const catOrder = ['ALL', 'INTELLIGENCE', 'MULTIMEDIA', 'CONNECTIVITY', 'AUTOMATION', 'SYSTEM'];
  const catPillsHtml = catOrder
    .filter(c => c === 'ALL' || (catCounts[c] || 0) > 0)
    .map(c => {
      const active = st.catFilter === c;
      const label = c === 'ALL'
        ? _coreTi('All', 'Tutti', 'Todos')
        : ((hub.categories && hub.categories[c] && window.t)
            ? (window.t(hub.categories[c].label) !== hub.categories[c].label ? window.t(hub.categories[c].label) : hub.categories[c].fallback)
            : c);
      return `<button type="button" class="filter-btn ${active ? 'active' : ''}" style="font-size:11.5px;padding:5px 11px;" onclick="window.coreSetCategory('${c}')">
        ${_coreEsc(label)} <span style="opacity:0.6;font-size:0.85em;margin-left:3px;">(${catCounts[c] || 0})</span>
      </button>`;
    }).join('');

  let html = `
    <div style="display:flex;align-items:center;gap:8px;padding:2px 0 12px;flex-wrap:wrap;">
      <div style="display:flex;align-items:center;flex:1;min-width:200px;background:rgba(255,255,255,0.05);border:1px solid var(--border-color, #333);border-radius:10px;overflow:hidden;">
        <span style="padding:0 10px;font-size:13px;color:var(--muted);user-select:none;">🔍</span>
        <input id="core-modules-search-input" type="search" value="${_coreEsc(st.search)}"
               placeholder="${_coreTi('Search Core System modules...', 'Cerca moduli Core System...', 'Buscar módulos Core System...')}"
               style="flex:1;background:transparent;border:none;outline:none;color:var(--text);font-size:13px;padding:8px 4px;font-family:inherit;"
               oninput="window.coreSetSearch(this.value)">
        ${st.search ? `<button type="button" style="background:none;border:none;cursor:pointer;padding:4px 10px;color:var(--muted);" onclick="window.coreSetSearch('')">✕</button>` : ''}
      </div>
      <div class="view-switcher" style="display:flex;background:var(--bg3);border-radius:8px;padding:3px;border:1px solid var(--border-color);">
        <button type="button" class="btn-icon ${st.viewMode === 'list' ? 'active' : ''}" onclick="window.coreSetViewMode('list')" title="List View" style="padding:5px 10px;border-radius:6px;"><i class="fas fa-list"></i></button>
        <button type="button" class="btn-icon ${st.viewMode === 'wall' ? 'active' : ''}" onclick="window.coreSetViewMode('wall')" title="Wall View" style="padding:5px 10px;border-radius:6px;"><i class="fas fa-th-large"></i></button>
      </div>
    </div>

    <div class="filter-tabs" style="margin-bottom:14px;justify-content:flex-start;gap:6px;flex-wrap:wrap;">
      ${catPillsHtml}
    </div>
  `;

  if (visible.length === 0) {
    html += `<div style="text-align:center;padding:32px;color:var(--muted);font-size:0.9em;">
      <i class="fas fa-microchip" style="font-size:1.8em;opacity:0.35;display:block;margin-bottom:8px;"></i>
      ${_coreTi('No built-in modules match this filter.', 'Nessun modulo core corrisponde al filtro.', 'Ningún módulo core coincide.')}
    </div>`;
  } else if (st.viewMode === 'wall') {
    const btnActive = 'font-size:13px;padding:6px 10px;background:var(--bg3);border:1px solid var(--border-color);color:var(--text);border-radius:8px;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;transition:background .15s;flex:1;';
    const btnGhost = 'font-size:13px;padding:6px 10px;background:transparent;border:1px solid rgba(255,255,255,0.07);color:var(--muted);border-radius:8px;cursor:default;display:inline-flex;align-items:center;justify-content:center;opacity:0.4;flex:1;';

    html += `<div style="display:grid;grid-template-columns:repeat(auto-fill, minmax(255px, 1fr));gap:14px;">`;
    visible.forEach(it => {
      const safeId = _coreEsc(it.id).replace(/'/g, "\\'");
      const safeName = _coreEsc(it.name).replace(/'/g, "\\'");
      const statusDot = it.on
        ? `<span style="width:8px;height:8px;border-radius:50%;background:#10b981;position:absolute;top:12px;right:12px;box-shadow:0 0 6px #10b981;" title="Active"></span>`
        : `<span style="width:8px;height:8px;border-radius:50%;background:#6b7280;position:absolute;top:12px;right:12px;" title="Disabled"></span>`;

      html += `
        <div class="hpm-wall-card ${!it.on ? 'disabled' : ''}" onclick="window.coreShowCapabilities('${safeId}','${safeName}')">
          ${statusDot}
          <div style="display:flex;align-items:flex-start;gap:12px;">
            <div style="width:42px;height:42px;border-radius:11px;flex-shrink:0;background:${it.color}20;color:${it.color};display:flex;align-items:center;justify-content:center;font-size:18px;">
              ${it.icon}
            </div>
            <div style="flex:1;min-width:0;padding-top:1px;">
              <div style="font-weight:700;font-size:0.95em;color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="${_coreEsc(it.name)}">
                ${_coreEsc(it.name)}
              </div>
              <div style="display:flex;align-items:center;gap:5px;margin-top:4px;flex-wrap:wrap;">
                <span style="font-size:0.7em;font-weight:700;letter-spacing:.5px;text-transform:uppercase;color:${it.color};background:${it.color}18;padding:2px 7px;border-radius:20px;border:1px solid ${it.color}44;">CORE</span>
                <span style="font-size:0.7em;color:var(--muted);background:var(--bg3);padding:2px 7px;border-radius:20px;border:1px solid var(--border-color);">${_coreEsc(it.tag)}</span>
              </div>
            </div>
          </div>

          <div style="font-size:0.8em;color:var(--muted);line-height:1.45;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;min-height:2.9em;">
            ${_coreEsc(it.desc)}
          </div>

          <div style="display:flex;gap:6px;margin-top:auto;">
            <button type="button" style="${btnActive}" onclick="event.stopPropagation();window.coreShowCapabilities('${safeId}','${safeName}')" title="${_coreTi('View Capabilities','Vedi Funzionalità','Ver Capacidades')}">
              <i class="fas fa-info-circle" style="color:#3b82f6;"></i>
            </button>
            <button type="button" style="${btnActive}" onclick="event.stopPropagation();window.coreShowDocs('${safeId}','${safeName}')" title="${_coreTi('Read Docs','Leggi Docs','Leer Documentación')}">
              <i class="fas fa-book" style="color:#10b981;"></i>
            </button>
            <button type="button" style="${btnActive}" onclick="event.stopPropagation();if(typeof showTab==='function'){showTab('${safeId}');}" title="${_coreTi('Open Configuration','Apri Configurazione','Abrir Configuración')}">
              <i class="fas fa-cogs" style="color:var(--accent);"></i>
            </button>
            <span style="${btnGhost}" title="${_coreTi('Built-in Core module — cannot be removed','Modulo Core integrato — non rimovibile','Módulo Core integrado — no removible')}">
              <i class="fas fa-lock"></i>
            </span>
          </div>

          <div style="display:flex;align-items:center;justify-content:space-between;padding-top:8px;border-top:1px solid rgba(255,255,255,0.06);" onclick="event.stopPropagation()">
            <div style="display:flex;align-items:center;gap:6px;">
              ${it.disableLazy
                ? `<span style="font-size:11px;color:var(--muted);opacity:0.55;"><i class="fas fa-shield-halved" style="margin-right:4px;"></i>Built-in</span>`
                : `<label class="lazy-label no-autosave" style="font-size:11.5px;display:inline-flex;align-items:center;gap:4px;cursor:pointer;color:var(--muted);padding:3px 7px;background:var(--bg3);border:1px solid var(--border-color);border-radius:7px;">
                    <input type="checkbox" data-plugin-lazy="${_coreEsc(it.tag)}" ${it.lazyOn ? 'checked' : ''}> Lazy
                  </label>`}
            </div>
            <label class="switch no-autosave" ${it.disableEnabled ? 'style="visibility:hidden;pointer-events:none;"' : ''} title="${_coreTi('Enable / Disable','Abilita / Disabilita','Activar / Desactivar')}">
              <input type="checkbox" data-plugin="${_coreEsc(it.tag)}" ${it.on ? 'checked' : ''} ${it.disableEnabled ? 'disabled' : ''}>
              <span class="slider"></span>
            </label>
          </div>
        </div>
      `;
    });
    html += `</div>`;
  } else {
    // Modern List View (identical visual language to Package Library hpmRenderRow)
    html += `<div style="display:grid;gap:9px;">`;
    visible.forEach(it => {
      const safeId = _coreEsc(it.id).replace(/'/g, "\\'");
      const safeName = _coreEsc(it.name).replace(/'/g, "\\'");
      const statusDot = it.on
        ? `<span style="width:7px;height:7px;border-radius:50%;background:#10b981;flex-shrink:0;" title="Active"></span>`
        : `<span style="width:7px;height:7px;border-radius:50%;background:#6b7280;flex-shrink:0;" title="Disabled"></span>`;

      html += `
        <div class="hpm-card" data-plugin-row="${_coreEsc(it.tag)}"
             style="width:100%;box-sizing:border-box;background:var(--bg2);border:1px solid var(--border-color, var(--border));
                    border-radius:10px;padding:10px 14px;display:flex;align-items:center;gap:12px;flex-wrap:wrap;
                    transition:border-color .15s,opacity .2s;${!it.on ? 'opacity:0.6;' : ''}">
          <div style="width:36px;height:36px;border-radius:9px;flex-shrink:0;background:${it.color}1c;color:${it.color};
                      display:flex;align-items:center;justify-content:center;font-size:15px;">
            ${it.icon}
          </div>

          <div style="flex:1;min-width:190px;cursor:pointer;" onclick="window.coreShowCapabilities('${safeId}','${safeName}')">
            <div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap;">
              ${statusDot}
              <span style="font-weight:700;font-size:0.92em;color:var(--text);">${_coreEsc(it.name)}</span>
              <span style="font-size:0.66em;font-weight:700;letter-spacing:.5px;color:${it.color};background:${it.color}18;padding:2px 7px;border-radius:20px;border:1px solid ${it.color}44;">CORE</span>
              <span style="font-size:0.66em;color:var(--muted);background:var(--bg3);padding:2px 7px;border-radius:20px;border:1px solid var(--border-color);">${_coreEsc(it.tag)}</span>
              <span style="font-size:0.66em;color:var(--muted);opacity:0.75;">built-in</span>
            </div>
            <div style="font-size:0.78em;color:var(--muted);margin-top:3px;line-height:1.35;">${_coreEsc(it.desc)}</div>
          </div>

          <div style="display:flex;align-items:center;gap:5px;flex-shrink:0;margin-left:auto;">
            ${it.disableLazy ? '' : `
              <label class="lazy-label no-autosave" style="font-size:10.5px;margin-right:6px;display:inline-flex;align-items:center;gap:4px;cursor:pointer;color:var(--muted);">
                <input type="checkbox" data-plugin-lazy="${_coreEsc(it.tag)}" ${it.lazyOn ? 'checked' : ''}> Lazy
              </label>`}

            <button type="button" class="btn btn-sm"
                    style="font-size:10px;padding:5px 10px;background:var(--bg3);border:1px solid var(--border-color);color:var(--text);"
                    onclick="window.coreShowCapabilities('${safeId}','${safeName}')"
                    title="${_coreTi('View Capabilities','Vedi Funzionalità','Ver Capacidades')}">
              <i class="fas fa-info-circle" style="font-size:11px;color:#3b82f6;"></i>
            </button>

            <button type="button" class="btn btn-sm"
                    style="font-size:10px;padding:5px 10px;background:var(--bg3);border:1px solid var(--border-color);color:var(--text);"
                    onclick="window.coreShowDocs('${safeId}','${safeName}')"
                    title="${_coreTi('Read Docs','Leggi Docs','Leer Documentación')}">
              <i class="fas fa-book" style="font-size:11px;color:#10b981;"></i>
            </button>

            <button type="button" class="btn btn-sm"
                    style="font-size:10px;padding:5px 10px;background:var(--bg3);border:1px solid var(--border-color);color:var(--text);"
                    onclick="if(typeof showTab==='function'){showTab('${safeId}');}"
                    title="${_coreTi('Open Configuration','Apri Configurazione','Abrir Configuración')}">
              <i class="fas fa-cogs" style="font-size:11px;color:var(--accent);"></i>
            </button>

            <span title="${_coreTi('Built-in Core module — cannot be removed','Modulo Core integrato — non rimovibile','Módulo Core integrado — no removible')}"
                  style="font-size:10px;color:var(--muted);opacity:0.45;padding:0 5px;">
              <i class="fas fa-lock"></i>
            </span>

            <label class="switch no-autosave" ${it.disableEnabled ? 'style="visibility:hidden;pointer-events:none;"' : ''}
                   title="${_coreTi('Enable / Disable','Abilita / Disabilita','Activar / Desactivar')}">
              <input type="checkbox" data-plugin="${_coreEsc(it.tag)}" ${it.on ? 'checked' : ''} ${it.disableEnabled ? 'disabled' : ''}>
              <span class="slider"></span>
            </label>
          </div>
        </div>
      `;

      // Optional child extensions
      it.children.forEach(ch => {
        const dimStyle = !it.on ? 'opacity:0.4;pointer-events:none;' : '';
        html += `
          <div class="plugin-row-extension" style="margin-left:28px;border-left:2px solid rgba(102,252,241,0.2);padding:8px 12px;border-radius:8px;background:rgba(255,255,255,0.02);display:flex;align-items:center;justify-content:space-between;gap:10px;${dimStyle}">
            <div style="display:flex;align-items:center;gap:10px;">
              <span style="font-size:13px;color:var(--muted);">└─ ${ch.icon}</span>
              <div>
                <div style="font-size:12px;font-weight:600;color:var(--text);">${_coreEsc(ch.name)}
                  <span style="font-size:9px;opacity:0.65;margin-left:4px;">${_coreEsc(ch.tag)}</span>
                  <span style="font-size:9px;background:rgba(69,162,158,0.2);color:#45a29e;padding:1px 6px;border-radius:10px;margin-left:4px;">EXT</span>
                </div>
                <div style="font-size:11px;color:var(--muted);">${_coreEsc(ch.desc)}</div>
              </div>
            </div>
            <label class="switch is-small"><input type="checkbox"
              data-extension="true" data-parent="${_coreEsc(it.tag)}" data-ext-id="${_coreEsc(ch.extId)}"
              ${ch.enabled ? 'checked' : ''} ${!it.on ? 'disabled' : ''}>
              <span class="slider"></span>
            </label>
          </div>
        `;
      });
    });
    html += `</div>`;
  }

  cont.innerHTML = html;

  // Wire parent toggles
  cont.querySelectorAll('[data-plugin]').forEach(parentCb => {
    parentCb.addEventListener('change', function() {
      const parentTag = this.dataset.plugin;
      syncPluginStateToMemory(parentTag, this.checked);
      cont.querySelectorAll(`[data-extension="true"][data-parent="${parentTag}"]`).forEach(childCb => {
        childCb.disabled = !this.checked;
        const row = childCb.closest('.plugin-row-extension');
        if (row) {
          row.style.opacity = this.checked ? '' : '0.4';
          row.style.pointerEvents = this.checked ? '' : 'none';
        }
      });
    });
  });

  // Wire extension toggles
  cont.querySelectorAll('[data-extension="true"]').forEach(extCb => {
    extCb.addEventListener('change', function() {
      syncPluginStateToMemory(this.dataset.parent, this.checked, this.dataset.extId);
    });
  });

  // Wire lazy load checkboxes
  cont.querySelectorAll('[data-plugin-lazy]').forEach(lazyCb => {
    lazyCb.addEventListener('change', function() {
      const tag = this.dataset.pluginLazy;
      if (!window.cfg) window.cfg = {};
      if (!window.cfg.plugins) window.cfg.plugins = {};
      window.cfg.plugins[tag] = window.cfg.plugins[tag] || {};
      window.cfg.plugins[tag].lazy_load = this.checked;
      if (typeof saveConfig === 'function') {
        saveConfig(true);
      }
    });
  });
}

/**
 * Syncs a plugin/extension toggle directly into window.cfg and re-renders tabs.
 */
function syncPluginStateToMemory(tag, enabled, extId = null) {
  if (!window.cfg) window.cfg = {};
  if (!window.cfg.plugins) window.cfg.plugins = {};
  window.cfg.plugins[tag] = window.cfg.plugins[tag] || {};

  if (extId) {
    window.cfg.plugins[tag].extensions = window.cfg.plugins[tag].extensions || {};
    window.cfg.plugins[tag].extensions[extId] = window.cfg.plugins[tag].extensions[extId] || {};
    window.cfg.plugins[tag].extensions[extId].enabled = enabled;
  } else {
    window.cfg.plugins[tag].enabled = enabled;
  }
  if (typeof renderConfigHub === 'function') renderConfigHub(window.viewMode);

  if (tag === 'EXECUTOR' && !extId) {
    if (typeof window.broadcastWorkspaceCodingVisibility === 'function') {
      window.broadcastWorkspaceCodingVisibility();
    } else {
      const execCfg = window.cfg.plugins.EXECUTOR || {};
      const payload = {
        type: 'wr_coding_visibility',
        enabled: Boolean(execCfg.enabled !== false && execCfg.coding_enabled === true),
        tabId: 'hub_' + Date.now(),
        seq: Date.now(),
        ts: Date.now()
      };
      try {
        if (typeof BroadcastChannel !== 'undefined') {
          const ch = new BroadcastChannel('hecos_workspace_bus');
          ch.postMessage(payload);
          ch.close();
        }
      } catch (_) {}
      try { localStorage.setItem('hecos_workspace_bus_event', JSON.stringify(payload)); } catch (_) {}
    }
  }

  if (tag === 'PRESENTER' && !extId) {
    const payload = {
      type: 'module_enabled_changed',
      enabled: Boolean(enabled),
      ts: Date.now()
    };
    try {
      if (typeof BroadcastChannel !== 'undefined') {
        const ch = new BroadcastChannel('hecos_presenter_sync');
        ch.postMessage(payload);
        ch.close();
      }
    } catch (_) {}
    try { localStorage.setItem('hecos_presenter_module_enabled_event', JSON.stringify(payload)); } catch (_) {}
  }

  if (tag === 'COMPANION' && !extId) {
    const payload = {
      type: 'module_enabled_changed',
      enabled: Boolean(enabled),
      ts: Date.now()
    };
    try {
      if (typeof BroadcastChannel !== 'undefined') {
        const ch = new BroadcastChannel('hecos_companion_sync');
        ch.postMessage(payload);
        ch.close();
      }
    } catch (_) {}
    try { localStorage.setItem('hecos_companion_module_enabled_event', JSON.stringify(payload)); } catch (_) {}
    try {
      fetch('/api/ext/companion/toggle', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: Boolean(enabled) })
      }).catch(() => {});
    } catch (_) {}
  }

  if (tag === 'VISION' && !extId) {
    window.cfg.vision = window.cfg.vision || {};
    window.cfg.vision.enabled = Boolean(enabled);
    const payload = {
      type: 'module_enabled_changed',
      enabled: Boolean(enabled),
      ts: Date.now()
    };
    try {
      if (typeof BroadcastChannel !== 'undefined') {
        const ch = new BroadcastChannel('hecos_vision_sync');
        ch.postMessage(payload);
        ch.close();
      }
    } catch (_) {}
    try { localStorage.setItem('hecos_vision_module_enabled_event', JSON.stringify(payload)); } catch (_) {}
    try {
      fetch('/api/ext/vision_core/toggle', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: Boolean(enabled) })
      }).catch(() => {});
    } catch (_) {}
  }

  // Auto-save silently so the backend knows and the UI responds
  if (typeof saveConfig === 'function') {
    saveConfig(true);
  }
}

/**
 * Merges plugin toggles (enabled, extensions, lazy, dashboard, browser, automation)
 * into the `out` payload object.
 */
function buildPluginsPayload(out) {
  if (!out) return;
  if (!out.plugins) out.plugins = {};

  const _getV = (id, fallback) => typeof getV === 'function' ? getV(id, fallback) : fallback;
  const _getC = (id, fallback) => typeof getC === 'function' ? getC(id, fallback) : fallback;

  // Browser engine mode & settings
  if (window.cfg?.plugins?.BROWSER || document.getElementById('browser-enabled') || document.getElementById('search-tor-enabled')) {
    out.plugins['BROWSER'] = Object.assign({}, window.cfg?.plugins?.BROWSER || {}, out.plugins['BROWSER'] || {});
    const modeEl = document.querySelector('input[name="engine_mode"]:checked');
    if (modeEl) {
      out.plugins['BROWSER'].browser_engine_mode = modeEl.value;
    } else {
      out.plugins['BROWSER'].browser_engine_mode = out.plugins['BROWSER'].browser_engine_mode || 'cdp_mode';
    }
    const bEnabledEl = document.getElementById('browser-enabled');
    if (bEnabledEl) out.plugins['BROWSER'].enabled = bEnabledEl.checked;
    out.plugins['BROWSER'].cdp_port     = parseInt(_getV('browser-cdp-port', out.plugins['BROWSER'].cdp_port)) || 9222;
    out.plugins['BROWSER'].headless     = _getC('browser-headless', out.plugins['BROWSER'].headless);
    out.plugins['BROWSER'].block_ads    = _getC('browser-block-ads', out.plugins['BROWSER'].block_ads);
    out.plugins['BROWSER'].startup_url  = _getV('browser-startup-url', out.plugins['BROWSER'].startup_url);
    out.plugins['BROWSER'].browser_type = _getV('browser-engine', out.plugins['BROWSER'].browser_type) || 'chromium';

    // Timeouts if present in DOM
    if (document.getElementById('browser-nav-timeout')) {
      out.plugins['BROWSER'].nav_timeout = parseFloat(_getV('browser-nav-timeout', out.plugins['BROWSER'].nav_timeout || 30));
      out.plugins['BROWSER'].action_timeout = parseFloat(_getV('browser-action-timeout', out.plugins['BROWSER'].action_timeout || 5));
      out.plugins['BROWSER'].wait_timeout = parseFloat(_getV('browser-wait-timeout', out.plugins['BROWSER'].wait_timeout || 8));
      out.plugins['BROWSER'].thread_timeout = parseFloat(_getV('browser-thread-timeout', out.plugins['BROWSER'].thread_timeout || 60));
    }

    // Deep Search & Intelligence subsystem toggles
    const smEl = document.getElementById('search-master-enabled');
    const storEl = document.getElementById('search-tor-enabled');
    const ssearxEl = document.getElementById('search-searxng-enabled');
    const ssearxUrl = document.getElementById('search-searxng-url');
    const svisEl = document.getElementById('search-vision-verify');
    const svisMaxEl = document.getElementById('search-vision-max-thumbs');
    if (smEl || storEl || ssearxEl || ssearxUrl || svisEl || svisMaxEl) {
      out.plugins['BROWSER'].search = out.plugins['BROWSER'].search || {};
      if (smEl) out.plugins['BROWSER'].search.enabled = smEl.checked;
      if (storEl) {
        out.plugins['BROWSER'].search.tor = out.plugins['BROWSER'].search.tor || {};
        out.plugins['BROWSER'].search.tor.enabled = storEl.checked;
      }
      if (ssearxEl || ssearxUrl) {
        out.plugins['BROWSER'].search.searxng = out.plugins['BROWSER'].search.searxng || {};
        if (ssearxEl) out.plugins['BROWSER'].search.searxng.enabled = ssearxEl.checked;
        if (ssearxUrl) out.plugins['BROWSER'].search.searxng.url = ssearxUrl.value;
      }
      if (svisEl || svisMaxEl) {
        out.plugins['BROWSER'].search.vision = out.plugins['BROWSER'].search.vision || {};
        if (svisEl) out.plugins['BROWSER'].search.vision.verify_results = svisEl.checked;
        if (svisMaxEl) out.plugins['BROWSER'].search.vision.max_thumbnails = Math.max(1, Math.min(8, parseInt(svisMaxEl.value, 10) || 4));
      }
    }
  }

  // Extension toggles
  document.querySelectorAll('[data-extension="true"]').forEach(cb => {
    const parentTag = cb.dataset.parent;
    const extId     = cb.dataset.extId;
    if (!parentTag || !extId) return;
    out.plugins[parentTag] = out.plugins[parentTag] || {};
    out.plugins[parentTag].extensions = out.plugins[parentTag].extensions || {};
    out.plugins[parentTag].extensions[extId] = out.plugins[parentTag].extensions[extId] || {};
    out.plugins[parentTag].extensions[extId].enabled = cb.checked;
  });

  // Lazy load toggles
  document.querySelectorAll('[data-plugin-lazy]').forEach(cb => {
    const tag = cb.dataset.pluginLazy;
    if (out.plugins[tag]) out.plugins[tag].lazy_load = cb.checked;
  });
}

/**
 * Top-level populator for plugins panel
 */
function populatePlugins() {
  if (typeof renderPlugins === 'function') {
    renderPlugins(window.cfg?.plugins || {});
  }
}

window.renderPlugins           = renderPlugins;
window.populatePlugins         = populatePlugins;
window.syncPluginStateToMemory = syncPluginStateToMemory;
window.buildPluginsPayload     = buildPluginsPayload;
