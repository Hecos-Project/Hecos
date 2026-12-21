/**
 * config_mapper_plugins.js
 * ─────────────────────────────────────────────────────────────────────────────
 * Core & Native Plugin Manager rendering, live state sync, and payload builder.
 * Renders the "Core System" (tab-plugins) list in the Central Hub / Packet Manager.
 * Depends on: config_mapper_utils.js
 */

function renderPlugins(plugins) {
  const cont = document.getElementById('plugin-list');
  if (!cont) return;
  const hub  = window.CONFIG_HUB;
  if (!hub || !Array.isArray(hub.modules)) return;
  const I18N = window.I18N || {};
  plugins = plugins || (window.cfg && window.cfg.plugins) || {};

  // Count modules for section headers
  let coreCount = 0, pluginCount = 0, extensionCount = 0;
  hub.modules.forEach(m => {
    if (m.id === 'plugins' || m.id === 'packages' || m.id === 'hpm-settings') return;
    if (m.isHpm) return; // HPM packages are managed via Package Manager
    if (m.isExtension) extensionCount++;
    else if (m.isCore) coreCount++;
    else pluginCount++;
  });

  const coreLabel = (window.t ? window.t('hub_mod_plugins') : 'Built-in Modules') || 'Built-in Modules';
  const nativeLabel = (window.t ? window.t('hub_mod_plugins_native') : 'Native Plugins & Extensions') || 'Native Plugins & Extensions';

  let htmlCore = `<details open style="margin-bottom:10px;">
    <summary style="cursor:pointer; margin-bottom:12px; padding-bottom:8px; border-bottom:1px solid rgba(102,252,241,0.2); user-select:none; display:flex; align-items:center; gap:10px;">
      <strong style="color:var(--cyan);font-size:11px;opacity:0.8;letter-spacing:1px;text-transform:uppercase;">${coreLabel} (Level 1)</strong>
      <span class="p-tag core">CORE</span>
      <span style="margin-left:auto; font-size:10px; color:var(--muted); font-weight:800; background:rgba(255,255,255,0.05); padding:2px 8px; border-radius:10px;">${coreCount}</span>
    </summary>`;

  let htmlPlugins = `<details open style="margin-top:25px; margin-bottom:10px;">
    <summary style="cursor:pointer; margin-bottom:12px; padding-bottom:8px; border-bottom:1px solid rgba(102,252,241,0.2); user-select:none; display:flex; align-items:center; gap:10px;">
      <strong style="color:var(--cyan);font-size:11px;opacity:0.8;letter-spacing:1px;text-transform:uppercase;">${nativeLabel} (Level 2 & 3)</strong>
      <span class="p-tag plugin">PLUGIN</span>
      <span class="p-tag extension">EXT</span>
      <span style="margin-left:auto; font-size:10px; color:var(--muted); font-weight:800; background:rgba(255,255,255,0.05); padding:2px 8px; border-radius:10px;">${pluginCount + extensionCount}</span>
    </summary>`;

  let addedCore = false, addedPlugins = false;

  hub.modules.forEach(m => {
    if (m.id === 'plugins' || m.id === 'packages' || m.id === 'hpm-settings' || m.isExtension) return;
    if (m.isHpm) return; // Managed via HPM

    const tag  = m.pluginTag || (m.id ? m.id.toUpperCase().replace('-', '_') : null);
    if (!tag) return;

    const pCfg = plugins[tag] || { enabled: true };
    const on   = pCfg.enabled !== false;
    const lazyOn = pCfg.lazy_load === true;
    let name = window.t ? window.t(m.label) : m.label;
    if (name === m.label && name === name.toUpperCase()) {
        name = name.charAt(0) + name.slice(1).toLowerCase();
    }

    const descKey = 'webui_conf_plugin_desc_' + tag.toLowerCase();
    const descAlt = 'webui_desc_' + tag.toLowerCase();
    let desc = '';
    if (window.t && window.t(descKey) !== descKey) {
        desc = window.t(descKey);
    } else if (window.t && window.t(descAlt) !== descAlt) {
        desc = window.t(descAlt);
    } else if (I18N['plugin_desc_' + tag.toLowerCase()]) {
        desc = I18N['plugin_desc_' + tag.toLowerCase()];
    } else if (m.descKey && window.t && window.t(m.descKey) !== m.descKey) {
        desc = window.t(m.descKey);
    } else if (m.description) {
        desc = m.description;
    } else {
        desc = name;
    }

    const icon = window.getIconForModule ? window.getIconForModule(m.id, name, m.icon) : (m.icon || '<i class="fas fa-cube"></i>');
    const mType = m.isCore ? 'core_module' : (pCfg.module_type || 'plugin');

    const disableLazy    = ['REMINDER','CALENDAR','WEB_UI','MCP_BRIDGE','DASHBOARD','SYSTEM','KEYMANAGER','SHORTCUTS','LOGS','USERS','PRIVACY','COMPANION','VISION'].includes(tag);
    const disableEnabled = ['WEB_UI','SYSTEM','KEYMANAGER','PAYLOAD','HELP'].includes(tag);

    let badges = `<span class="p-tag">${tag}</span>`;
    badges += mType === 'core_module'
      ? ` <span class="p-tag core" style="font-size:9px;">CORE</span>`
      : ` <span class="p-tag plugin" style="font-size:9px;">PLUGIN</span>`;

    let rowHtml = `<div class="plugin-row">
      <div class="plugin-info-main">
        <span class="p-icon">${icon}</span>
        <div class="plugin-meta">
          <div class="plugin-name">${name} ${badges}
            ${disableLazy ? '' : `<label class="lazy-label"><input type="checkbox" data-plugin-lazy="${tag}" ${lazyOn?'checked':''}> Lazy</label>`}
          </div>
          <div class="plugin-desc">${desc}</div>
        </div>
      </div>
      <label class="switch" ${disableEnabled ? 'style="visibility:hidden;pointer-events:none;"' : ''}><input type="checkbox" data-plugin="${tag}" ${on?'checked':''} ${disableEnabled?'disabled':''}><span class="slider"></span></label>
    </div>`;

    // Child extensions
    hub.modules.forEach(child => {
      if (!child.isExtension || child.parentPluginTag !== tag) return;
      const childTag  = child.pluginTag;
      const extId     = childTag.replace(tag + '_', '').toLowerCase();
      const extCfg    = (pCfg.extensions || {})[extId] || {};
      const extOn     = extCfg.enabled !== false;
      const childName = window.t ? window.t(child.label) : child.label;
      const childDescKey = 'webui_desc_' + childTag.toLowerCase();
      const childDesc = (window.t && window.t(childDescKey) !== childDescKey) ? window.t(childDescKey) : childName;
      const childIcon = child.icon || '<i class="fas fa-plug"></i>';
      const dimStyle  = !on ? 'opacity:0.4; pointer-events:none;' : '';

      rowHtml += `<div class="plugin-row plugin-row-extension" style="margin-left:28px; border-left:2px solid rgba(102,252,241,0.15); padding-left:12px; ${dimStyle}">
        <div class="plugin-info-main">
          <span class="p-icon" style="font-size:14px;">└─ ${childIcon}</span>
          <div class="plugin-meta">
            <div class="plugin-name" style="font-size:12px;">${childName}
              <span class="p-tag" style="font-size:9px; opacity:0.6;">${childTag}</span>
              <span class="p-tag" style="font-size:9px; background:rgba(69,162,158,0.2); color:#45a29e; border-color:#45a29e;">EXT</span>
            </div>
            <div class="plugin-desc" style="font-size:11px; opacity:0.7;">${childDesc}</div>
          </div>
        </div>
        <label class="switch is-small"><input type="checkbox"
          data-extension="true" data-parent="${tag}" data-ext-id="${extId}"
          ${extOn?'checked':''} ${!on?'disabled':''}
        ><span class="slider"></span></label>
      </div>`;
    });

    if (mType === 'core_module') { htmlCore += rowHtml; addedCore = true; }
    else { htmlPlugins += rowHtml; addedPlugins = true; }
  });

  if (addedCore)    htmlCore    += '</details>';
  if (addedPlugins) htmlPlugins += '</details>';

  let html = '';
  if (addedCore)    html += htmlCore;
  if (addedPlugins) html += htmlPlugins;
  cont.innerHTML = html || `<p style="color:var(--muted)">${I18N.no_plugins || 'No modules discovered'}</p>`;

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

  // Update builtin badge count
  const totalCount = cont.querySelectorAll('[data-plugin]').length;
  if (totalCount > 0 && typeof window.hpmUpdateCount === 'function') {
    window.hpmUpdateCount('builtin', totalCount);
  }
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
