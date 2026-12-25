/**
 * config_core_hub_meta.js
 * Shared Hub metadata, translation helper, type badges, "NEW" badge TTL tracking,
 * and unified visible-module resolution for the Central Hub.
 */

function _hexToRgb(hex) {
    if (!hex) return '100,100,100';
    const result = /^#?([a-f\d]{2})([a-f\d]{2})([a-f\d]{2})$/i.exec(hex);
    return result ? `${parseInt(result[1], 16)}, ${parseInt(result[2], 16)}, ${parseInt(result[3], 16)}` : '100,100,100';
}

/**
 * Safe translation helper: returns the localized string from window.I18N or window.t,
 * or fallbackEn if the key is missing (never returns a raw technical key).
 */
function _hubT(key, fallbackEn) {
    if (window.I18N && window.I18N[key]) return window.I18N[key];
    if (typeof window.t === 'function') {
        const val = window.t(key);
        if (val && val !== key) return val;
    }
    return fallbackEn;
}
window._hubT = _hubT;

// Ensure HPM_TYPE_META is always synchronously defined even before external scripts finish loading
if (!window.HPM_TYPE_META) {
    window.HPM_TYPE_META = {
        plugin:      { label: 'Plugins',      shortLabel: 'Plugins', icon: 'fa-plug',              color: '#3b82f6', order: 1 },
        app:         { label: 'Apps',         shortLabel: 'Apps',    icon: 'fa-th-large',          color: '#8b5cf6', order: 2 },
        system_app:  { label: 'System App',   shortLabel: 'System',  icon: 'fa-layer-group',       color: '#66fcf1', order: 3 },
        widget:      { label: 'Widgets',      shortLabel: 'Widgets', icon: 'fa-expand-arrows-alt', color: '#f59e0b', order: 4 },
        library:     { label: 'Libraries',    shortLabel: 'Libs',    icon: 'fa-book',              color: '#8b5cf6', order: 5 },
        persona:     { label: 'Souls',        shortLabel: 'Soul',    icon: 'fa-masks-theater',     color: '#ec4899', order: 6 },
        theme:       { label: 'Themes',       shortLabel: 'Themes',  icon: 'fa-palette',           color: '#10b981', order: 7 },
        extension:   { label: 'Extensions',   shortLabel: 'Ext',     icon: 'fa-puzzle-piece',      color: '#45a29e', order: 8 },
        flow_pack:   { label: 'Flow Packs',   shortLabel: 'Flows',   icon: 'fa-diagram-project',   color: '#0ea5e9', order: 8.2 },
        playbook:    { label: 'Playbooks',    shortLabel: 'Books',   icon: 'fa-book-open',         color: '#06b6d4', order: 8.5 },
        skill_pack:  { label: 'Skill Packs',  shortLabel: 'Skills',  icon: 'fa-graduation-cap',   color: '#f97316', order: 9 },
        core_module: { label: 'Core Modules', shortLabel: 'Core',    icon: 'fa-microchip',         color: '#ff4444', order: 10 },
        other:       { label: 'Other',        shortLabel: 'Other',   icon: 'fa-cube',              color: '#6b7280', order: 11 }
    };
}

window.hpmGetModuleTypeBadge = function(m, isTab = false) {
    if (!window.HPM_TYPE_META) return '';
    let type = (m.moduleType || '').toLowerCase().trim();
    if (m.isCore) type = 'core_module';
    if (!type && m.isHpm) type = 'plugin';
    if (!type) return '';

    let meta = window.HPM_TYPE_META[type];
    if (!meta && type === 'core_module') {
        meta = { label: 'Core', shortLabel: 'Core', icon: 'fa-microchip', color: '#ff4444' };
    } else if (!meta) {
        meta = window.HPM_TYPE_META['other'];
    }
    if (!meta) return '';

    const label = window.t ? (window.t(meta.shortLabel) || window.t(meta.label) || meta.label) : (meta.shortLabel || meta.label);

    if (isTab) {
        return `<span class="type-badge" style="margin-left:6px; background:rgba(${_hexToRgb(meta.color)}, 0.15); color:${meta.color}; font-size:10px; width:20px; height:20px; border-radius:50%; display:inline-flex; justify-content:center; align-items:center;" title="${label}"><i class="fas ${meta.icon}"></i></span>`;
    }

    return `<div class="module-type-badge" style="position:absolute; top:8px; left:8px; background:rgba(${_hexToRgb(meta.color)}, 0.15); color:${meta.color}; font-size:10px; width:22px; height:22px; border-radius:50%; display:flex; justify-content:center; align-items:center;" title="${label}">
        <i class="fas ${meta.icon}"></i>
    </div>`;
};

// ── NEW Modules & Category Badge Tracking (with 3-day auto-expire TTL & click clearing) ──
window.hpmGetCleanNewPanels = function() {
    const TTL_MS = 3 * 24 * 60 * 60 * 1000; // 3 days (72h)
    const now = Date.now();
    let panels = [];
    let timestamps = {};
    try { panels = JSON.parse(localStorage.getItem('hpm_new_panels') || '[]'); } catch (e) {}
    try { timestamps = JSON.parse(localStorage.getItem('hpm_new_panels_ts') || '{}'); } catch (e) {}

    let modified = false;
    const validPanels = [];
    const validTimestamps = {};

    panels.forEach(id => {
        if (!id) return;
        const ts = timestamps[id];
        if (!ts) {
            validPanels.push(id);
            validTimestamps[id] = now;
            modified = true;
        } else if (now - ts < TTL_MS) {
            validPanels.push(id);
            validTimestamps[id] = ts;
        } else {
            modified = true;
        }
    });

    if (modified) {
        try {
            localStorage.setItem('hpm_new_panels', JSON.stringify(validPanels));
            localStorage.setItem('hpm_new_panels_ts', JSON.stringify(validTimestamps));
        } catch (e) {}
    }

    return { panels: validPanels, timestamps: validTimestamps };
};

window.hpmMarkCategorySeen = function(catId) {
    if (!catId || catId === 'ALL') return;
    try {
        const seenCats = JSON.parse(localStorage.getItem('hpm_seen_categories') || '{}');
        seenCats[catId] = Date.now();
        localStorage.setItem('hpm_seen_categories', JSON.stringify(seenCats));
    } catch (e) {}
    const btnBadge = document.querySelector(`.filter-btn[onclick*="'${catId}'"] .btn-badge`);
    if (btnBadge) btnBadge.classList.remove('badge-new');
    const catBadge = document.querySelector(`.category-group[data-cat-id="${catId}"] .cat-badge`);
    if (catBadge) catBadge.classList.remove('badge-new');
};

window.hpmGetNewCategories = function(modules) {
    const { panels: newPanels, timestamps: newPanelsTs } = window.hpmGetCleanNewPanels();
    let seenCats = {};
    try { seenCats = JSON.parse(localStorage.getItem('hpm_seen_categories') || '{}'); } catch (e) {}

    const newCats = new Set();
    const catMaxTs = {};

    (modules || []).forEach(m => {
        if (m && m.cat && newPanels.includes(m.id)) {
            const ts = newPanelsTs[m.id] || 0;
            if (!catMaxTs[m.cat] || ts > catMaxTs[m.cat]) {
                catMaxTs[m.cat] = ts;
            }
        }
    });

    Object.keys(catMaxTs).forEach(catId => {
        const catSeen = seenCats[catId] || 0;
        if (catMaxTs[catId] > catSeen) {
            newCats.add(catId);
        }
    });

    return { newPanels, newCats };
};

function _resolveModuleTechType(m) {
    if (!m) return 'other';
    let type = (m.moduleType || '').toLowerCase().trim();
    if (m.isCore) type = 'core_module';
    if (!type && m.isHpm) type = 'plugin';
    if (!type) type = 'core_module';
    return (window.HPM_TYPE_META && window.HPM_TYPE_META[type]) ? type : 'other';
}
window._hubResolveModuleTechType = _resolveModuleTechType;

window._hubGetVisibleModules = function(hub) {
    if (!hub || !Array.isArray(hub.modules)) return [];
    const userRole = (window.currentUser && window.currentUser.role) || 'user';
    const cfgReady = window.cfg && Object.keys(window.cfg).length > 0;
    const cache = window._panelCache || (typeof _panelCache !== 'undefined' ? _panelCache : {}) || {};

    return hub.modules.filter(m => {
        if (m.adminOnly && userRole !== 'admin') return false;
        if (typeof window.normalizeHubCategory === 'function') {
            m.cat = window.normalizeHubCategory(m.cat, m.id, m.moduleType);
        }
        if (m.isExtension && m.parentPluginTag) {
            if (cfgReady) {
                const parent = window.cfg.plugins && window.cfg.plugins[m.parentPluginTag];
                if (!parent || parent.enabled === false) return false;
                const extId = m.pluginTag.replace(m.parentPluginTag + '_', '').toLowerCase();
                const extState = (parent.extensions || {})[extId];
                if (extState && extState.enabled === false) return false;
            }
            return (cache[m.id] || !!window.LAZY_PANEL_IDS?.has(m.id) || !!document.getElementById('tab-' + m.id));
        }
        if (cfgReady && m.pluginTag) {
            const p = window.cfg.plugins && window.cfg.plugins[m.pluginTag];
            if (p && p.enabled === false) return false;
        }
        const inCache   = !!cache[m.id];
        const inLazySet = !!(window.LAZY_PANEL_IDS && window.LAZY_PANEL_IDS.has(m.id));
        const hasPanel  = !!document.getElementById('tab-' + m.id);
        const isMapped  = !!(hub.tagMap && hub.tagMap[m.pluginTag]);
        const isCore    = !!m.isCore;
        const isHpmEnabled = !!(m.isHpm && cfgReady && m.pluginTag && (() => {
            const p = window.cfg.plugins && window.cfg.plugins[m.pluginTag];
            return !p || p.enabled !== false;
        })());
        return (inCache || inLazySet || hasPanel || isMapped || isCore || isHpmEnabled);
    });
};
