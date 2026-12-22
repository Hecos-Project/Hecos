/**
 * config_core_panel_nav.js
 * Standalone Central Hub navigation module:
 *  - Visited history stack (Back / Forward)
 *  - Filtered catalog paging ("magazine" Prev / Next respecting active Category & Technical Type filters)
 *  - Full support for expanded & collapsed sidebar rail states
 *  - Keyboard shortcuts:
 *      Alt + Left / Right           → Visited History Back / Forward
 *      Alt + Up / Down              → Catalog Prev / Next (filtered, compact keyboards)
 *      Alt + PageUp / PageDown      → Catalog Prev / Next (filtered)
 *      Alt + [ / ] (non-AltGr)      → Catalog Prev / Next (filtered)
 *      Alt + Home / End             → First / Last module (filtered)
 */
(function () {
    'use strict';

    const STORAGE_KEY_HIST = 'hecos-hub-panel-history-v1';
    const STORAGE_KEY_WRAP = 'hecos-hub-panel-nav-wrap';
    const STORAGE_KEY_FOCUS = 'hecos-hub-panel-focus';
    const MAX_HISTORY = 40;
    const IGNORED_TABS = new Set(['welcome']);

    const state = {
        history: [],
        histIndex: -1,
        currentId: null,
        wrap: true,
        focusMode: false,
        fromHistory: false,
    };

    function _loadPersisted() {
        try {
            const w = localStorage.getItem(STORAGE_KEY_WRAP);
            if (w === '0') state.wrap = false;
            else if (w === '1') state.wrap = true;
        } catch (_) {}

        try {
            state.focusMode = localStorage.getItem(STORAGE_KEY_FOCUS) === '1';
        } catch (_) {}

        try {
            const raw = JSON.parse(sessionStorage.getItem(STORAGE_KEY_HIST) || 'null');
            if (raw && Array.isArray(raw.history) && raw.history.length > 0) {
                state.history = raw.history.filter(Boolean).slice(-MAX_HISTORY);
                state.histIndex = Math.max(0, Math.min(Number(raw.histIndex) || 0, state.history.length - 1));
                state.currentId = state.history[state.histIndex] || null;
            }
        } catch (_) {}
    }

    function _persistFocus(on) {
        state.focusMode = Boolean(on);
        try { localStorage.setItem(STORAGE_KEY_FOCUS, state.focusMode ? '1' : '0'); } catch (_) {}
    }

    function _persist() {
        try {
            sessionStorage.setItem(STORAGE_KEY_HIST, JSON.stringify({
                history: state.history,
                histIndex: state.histIndex,
            }));
        } catch (_) {}
    }

    function _t(key, fallback) {
        if (typeof window._hubT === 'function') return window._hubT(key, fallback);
        if (typeof window.t === 'function') {
            const v = window.t(key);
            if (v && v !== key) return v;
        }
        return fallback;
    }

    function _moduleLabel(id) {
        if (!id) return '';
        const hub = window.CONFIG_HUB;
        const mod = (hub && Array.isArray(hub.modules)) ? hub.modules.find((m) => m.id === id) : null;
        if (mod) return _t(mod.label, mod.label || id);
        if (id === 'packages') return _t('hub_mod_hpm_settings', 'Module Manager');
        return id;
    }

    function _getFilteredModules() {
        const hub = window.CONFIG_HUB;
        if (!hub || !Array.isArray(hub.modules)) return [];

        const visible = (typeof window._hubGetVisibleModules === 'function')
            ? window._hubGetVisibleModules(hub)
            : hub.modules.slice();

        const rawCat = window.activeCategoryFilter || 'ALL';
        const normCat = (!rawCat || rawCat === 'ALL')
            ? 'ALL'
            : ((typeof window.normalizeHubCategory === 'function') ? window.normalizeHubCategory(rawCat) : rawCat);
        const activeType = window.activeTypeFilter || 'ALL';

        const filtered = visible.filter((m) => {
            const catOk = (normCat === 'ALL') || (m.cat === normCat);
            const typeOk = (activeType === 'ALL') || (
                typeof window._hubResolveModuleTechType === 'function'
                    ? window._hubResolveModuleTechType(m) === activeType
                    : true
            );
            return catOk && typeOk;
        });

        filtered.sort((a, b) => {
            const catA = (hub.categories && hub.categories[a.cat]) || { order: 99 };
            const catB = (hub.categories && hub.categories[b.cat]) || { order: 99 };
            if (catA.order !== catB.order) return catA.order - catB.order;
            return String(_t(a.label, a.label)).localeCompare(String(_t(b.label, b.label)));
        });

        return filtered;
    }

    function _getScopeLabel() {
        const hub = window.CONFIG_HUB;
        const rawCat = window.activeCategoryFilter || 'ALL';
        const normCat = (!rawCat || rawCat === 'ALL')
            ? 'ALL'
            : ((typeof window.normalizeHubCategory === 'function') ? window.normalizeHubCategory(rawCat) : rawCat);
        const catPart = normCat === 'ALL'
            ? _t('hub_rail_all_categories', 'All Categories')
            : (() => {
                const c = hub && hub.categories && hub.categories[normCat];
                return c ? _t(c.label, c.fallback || normCat) : normCat;
            })();
        const activeType = window.activeTypeFilter || 'ALL';
        if (activeType === 'ALL') return catPart;
        const meta = window.HPM_TYPE_META && window.HPM_TYPE_META[activeType];
        const typePart = meta ? _t(meta.shortLabel || meta.label, meta.shortLabel || activeType) : activeType;
        return `${catPart} · ${typePart}`;
    }

    function _getCatalogNav() {
        const list = _getFilteredModules();
        const active = state.currentId || (typeof window.activeTab === 'string' ? window.activeTab : null);
        const idx = active ? list.findIndex((m) => m.id === active) : -1;

        if (!list.length) {
            return { list, idx: -1, prev: null, next: null };
        }
        if (idx === -1) {
            return { list, idx: -1, prev: list[list.length - 1], next: list[0] };
        }
        if (list.length === 1) {
            return { list, idx, prev: null, next: null };
        }
        const prev = idx > 0 ? list[idx - 1] : (state.wrap ? list[list.length - 1] : null);
        const next = idx < list.length - 1 ? list[idx + 1] : (state.wrap ? list[0] : null);
        return { list, idx, prev, next };
    }

    function _esc(str) {
        return String(str ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function _renderBreadcrumb(navInfo) {
        const bc = document.getElementById('hub-footer-breadcrumb');
        if (!bc) return;

        const hub = window.CONFIG_HUB;
        const activeId = state.currentId || (typeof window.activeTab === 'string' ? window.activeTab : '');
        const info = navInfo || _getCatalogNav();
        const scope = _getScopeLabel();
        const hubHomeLabel = _t('hub_bc_home', 'Hub');

        if (!activeId || activeId === 'welcome') {
            bc.innerHTML = `
                <button type="button" class="hub-footer-bc-link" onclick="window.HubPanelNav.goHome()" title="${_esc(_t('hub_nav_show_cards_tip', 'Show Hub search bar and module cards'))}">
                    <i class="fas fa-house"></i>
                    <span>${_esc(hubHomeLabel)}</span>
                </button>
                <span class="hub-footer-bc-sep" aria-hidden="true">›</span>
                <span class="hub-footer-bc-current">${_esc(scope)}</span>
            `;
            return;
        }

        const mod = (hub && Array.isArray(hub.modules)) ? hub.modules.find((m) => m.id === activeId) : null;
        const modLabel = _moduleLabel(activeId);
        const modIconHtml = (mod && mod.icon && String(mod.icon).includes('<'))
            ? String(mod.icon)
            : (activeId === 'packages' ? '<i class="fas fa-cube"></i>' : '<i class="fas fa-sliders"></i>');

        const rawCat = (mod && mod.cat) ? mod.cat : '';
        const normCat = rawCat
            ? ((typeof window.normalizeHubCategory === 'function') ? window.normalizeHubCategory(rawCat, activeId, mod && mod.moduleType) : rawCat)
            : '';
        const catMeta = (hub && hub.categories && normCat) ? hub.categories[normCat] : null;
        const catLabel = catMeta ? _t(catMeta.label, catMeta.fallback || normCat) : '';
        const catIconHtml = (catMeta && catMeta.icon && String(catMeta.icon).includes('<')) ? String(catMeta.icon) : '';

        const catPart = (normCat && catLabel) ? `
            <span class="hub-footer-bc-sep" aria-hidden="true">›</span>
            <button type="button" class="hub-footer-bc-link" onclick="window.HubPanelNav.openCategory('${_esc(normCat)}')" title="${_esc(_t('hub_bc_open_cat', 'Open category'))}: ${_esc(catLabel)}">
                ${catIconHtml}
                <span>${_esc(catLabel)}</span>
            </button>
        ` : '';

        const posPart = info.idx >= 0
            ? `<span class="hub-footer-bc-pos" title="${_esc(scope)}">${info.idx + 1}/${info.list.length}</span>`
            : '';

        const guideBtnPart = (activeId && activeId !== 'packages' && activeId !== 'hpm-settings' && activeId !== 'welcome')
            ? `<button type="button" class="hub-footer-bc-link" style="margin-left:6px;padding:2px 8px;border-radius:999px;border:1px solid rgba(16,185,129,0.35);background:rgba(16,185,129,0.12);color:#34d399;font-size:0.85em;" onclick="window.HubPanelNav.openGuide('${_esc(activeId)}','${_esc(modLabel)}')" title="${_esc(_t('hub_bc_guide_tip', 'Read Docs'))}">
                <i class="fas fa-book"></i>
                <span>${_esc(_t('hub_bc_guide', 'Docs'))}</span>
              </button>`
            : '';

        const backName = state.histIndex > 0 ? _moduleLabel(state.history[state.histIndex - 1]) : '';
        const curTip = backName ? `${modLabel} · ${_t('hub_nav_back', 'Back')}: ${backName}` : modLabel;

        bc.innerHTML = `
            <button type="button" class="hub-footer-bc-link" onclick="window.HubPanelNav.goHome()" title="${_esc(_t('hub_bc_all_tip', 'Return to Hub cards (All Categories)'))}">
                <i class="fas fa-house"></i>
                <span>${_esc(hubHomeLabel)}</span>
            </button>
            ${catPart}
            <span class="hub-footer-bc-sep" aria-hidden="true">›</span>
            <span class="hub-footer-bc-current" title="${_esc(curTip)}">
                ${modIconHtml}
                <span>${_esc(modLabel)}</span>
            </span>
            ${posPart}
            ${guideBtnPart}
        `;
    }

    function openGuide(moduleId, label) {
        if (!moduleId) return;
        const launch = () => {
            if (typeof window.hpmOpenModuleGuide === 'function') {
                window.hpmOpenModuleGuide(moduleId, label || moduleId);
            } else if (typeof window.hpmShowDocs === 'function') {
                window.hpmShowDocs(moduleId, label || moduleId);
            }
        };
        if (typeof window.hpmOpenModuleGuide === 'function' || typeof window.hpmShowDocs === 'function') {
            launch();
            return;
        }
        const s = document.createElement('script');
        s.src = '/static/js/packages_panel_manage_info.js';
        s.onload = launch;
        s.onerror = () => {
            if (window.showToast) window.showToast('Could not load guide viewer.', 'error');
        };
        document.head.appendChild(s);
    }

    function goHome() {
        setFocusMode(false, true);
        if (typeof window.setCategoryFilter === 'function') {
            window.setCategoryFilter('ALL');
        }
        window.scrollTo({ top: 0, behavior: 'smooth' });
    }

    function openCategory(catId) {
        if (!catId) return;
        setFocusMode(false, true);
        if (typeof window.setCategoryFilter === 'function') {
            window.setCategoryFilter(catId);
        }
        window.scrollTo({ top: 0, behavior: 'smooth' });
    }

    function _isFocusMode() {
        const cc = document.getElementById('hub-control-center');
        if (cc) return cc.classList.contains('hub-panel-focus');
        return state.focusMode;
    }

    function _applyChromeVisibility(focusOn) {
        const searchBar = document.getElementById('hecos-search-bar');
        const tBar = document.getElementById('tabs-bar-container');
        const mainWrapper = document.getElementById('config-main-ui-wrapper');
        const wall = document.getElementById('config-wall');
        const welcome = document.getElementById('config-welcome-container');
        const mode = (() => {
            if (typeof window.viewMode === 'string' && (window.viewMode === 'tabs' || window.viewMode === 'wall')) {
                return window.viewMode;
            }
            if (typeof viewMode === 'string' && (viewMode === 'tabs' || viewMode === 'wall')) {
                return viewMode;
            }
            try {
                const saved = localStorage.getItem('hecos-config-view');
                if (saved === 'tabs' || saved === 'wall') return saved;
            } catch (_) {}
            return 'wall';
        })();

        if (focusOn) {
            if (welcome) welcome.style.display = 'none';
            if (searchBar) searchBar.style.setProperty('display', 'none', 'important');
            if (tBar) tBar.style.setProperty('display', 'none', 'important');
            if (wall) wall.style.setProperty('display', 'none', 'important');
            if (mainWrapper) mainWrapper.style.setProperty('display', 'none', 'important');
        } else {
            if (searchBar) searchBar.style.removeProperty('display');
            if (mainWrapper) {
                mainWrapper.style.removeProperty('display');
                mainWrapper.style.display = 'block';
            }
            if (tBar) {
                tBar.style.removeProperty('display');
                tBar.style.display = (mode === 'tabs') ? 'block' : 'none';
            }
            if (wall) {
                wall.style.removeProperty('display');
                wall.style.display = (mode === 'wall') ? 'flex' : 'none';
            }
        }
    }

    function setFocusMode(enabled, persist = true) {
        const cc = document.getElementById('hub-control-center');
        const on = Boolean(enabled);
        if (persist) _persistFocus(on);
        else state.focusMode = on;
        if (cc) cc.classList.toggle('hub-panel-focus', on);
        _applyChromeVisibility(on);
        if (on) {
            window.scrollTo({ top: 0, behavior: 'auto' });
        }
        render();
    }

    function syncFocusState(enabled) {
        _persistFocus(enabled);
        const cc = document.getElementById('hub-control-center');
        if (cc) cc.classList.toggle('hub-panel-focus', state.focusMode);
        render();
    }

    function toggleFocusMode() {
        const next = !_isFocusMode();
        setFocusMode(next, true);
        if (!next && typeof window.renderConfigHub === 'function') {
            window.renderConfigHub(window.viewMode || 'wall');
            window.scrollTo({ top: 0, behavior: 'smooth' });
        }
    }

    function _navigateTo(id, opts) {
        if (!id || typeof window.showTab !== 'function') return;
        if (opts && opts.fromHistory) {
            state.fromHistory = true;
        }
        if (opts && opts.focusMode !== false) {
            const cc = document.getElementById('hub-control-center');
            if (cc && id !== 'packages' && id !== 'hpm-settings') {
                _persistFocus(true);
                cc.classList.add('hub-panel-focus');
                _applyChromeVisibility(true);
            }
        }
        const res = window.showTab(id);
        if (res && typeof res.finally === 'function') {
            res.finally(() => {
                state.fromHistory = false;
                if (_isFocusMode()) window.scrollTo({ top: 0, behavior: 'auto' });
                render();
            });
        } else {
            state.fromHistory = false;
            if (_isFocusMode()) window.scrollTo({ top: 0, behavior: 'auto' });
            render();
        }
    }

    function goBack() {
        if (state.histIndex <= 0) return;
        state.histIndex -= 1;
        const target = state.history[state.histIndex];
        _persist();
        _navigateTo(target, { fromHistory: true, toast: `← ${_moduleLabel(target)}` });
    }

    function goForward() {
        if (state.histIndex >= state.history.length - 1) return;
        state.histIndex += 1;
        const target = state.history[state.histIndex];
        _persist();
        _navigateTo(target, { fromHistory: true, toast: `→ ${_moduleLabel(target)}` });
    }

    function goPrev() {
        const { prev } = _getCatalogNav();
        if (!prev) return;
        _navigateTo(prev.id, { toast: `◀ ${_t(prev.label, prev.label)}` });
    }

    function goNext() {
        const { next } = _getCatalogNav();
        if (!next) return;
        _navigateTo(next.id, { toast: `▶ ${_t(next.label, next.label)}` });
    }

    function goFirst() {
        const { list } = _getCatalogNav();
        if (!list.length) return;
        const first = list[0];
        _navigateTo(first.id, { toast: `⏮ ${_t(first.label, first.label)}` });
    }

    function goLast() {
        const { list } = _getCatalogNav();
        if (!list.length) return;
        const last = list[list.length - 1];
        _navigateTo(last.id, { toast: `⏭ ${_t(last.label, last.label)}` });
    }

    function toggleWrap() {
        state.wrap = !state.wrap;
        try { localStorage.setItem(STORAGE_KEY_WRAP, state.wrap ? '1' : '0'); } catch (_) {}
        render();
    }

    function onTabShown(name) {
        if (!name || IGNORED_TABS.has(name)) {
            render();
            return;
        }
        state.currentId = name;
        const cc = document.getElementById('hub-control-center');
        if (cc && name !== 'packages' && name !== 'hpm-settings') {
            cc.classList.toggle('hub-panel-focus', state.focusMode);
            _applyChromeVisibility(state.focusMode);
        }
        if (!state.fromHistory) {
            if (state.history[state.histIndex] !== name) {
                state.history = state.history.slice(0, state.histIndex + 1);
                state.history.push(name);
                if (state.history.length > MAX_HISTORY) {
                    state.history.shift();
                }
                state.histIndex = state.history.length - 1;
                _persist();
            }
        }
        render();
    }

    function render() {
        const host = document.getElementById('hub-rail-panel-nav');
        if (!host) return;

        const { list, idx, prev, next } = _getCatalogNav();
        const canBack = state.histIndex > 0;
        const canFwd = state.histIndex < state.history.length - 1;
        const backLbl = canBack ? _moduleLabel(state.history[state.histIndex - 1]) : '';
        const fwdLbl = canFwd ? _moduleLabel(state.history[state.histIndex + 1]) : '';
        const prevLbl = prev ? _t(prev.label, prev.label) : '';
        const nextLbl = next ? _t(next.label, next.label) : '';
        const posText = idx >= 0 ? `${idx + 1}/${list.length}` : `–/${list.length}`;
        const scope = _getScopeLabel();

        const tBack = canBack ? `${_t('hub_nav_back', 'Back')}: ${backLbl} (Alt+←)` : `${_t('hub_nav_no_back', 'No previous visited panel')} (Alt+←)`;
        const tFwd = canFwd ? `${_t('hub_nav_forward', 'Forward')}: ${fwdLbl} (Alt+→)` : `${_t('hub_nav_no_forward', 'No next visited panel')} (Alt+→)`;
        const tPrev = prev ? `${_t('hub_nav_prev', 'Previous')}: ${prevLbl} (Alt+↑ / PgUp)` : `${_t('hub_nav_start', 'Start of list')} (Alt+↑ / PgUp)`;
        const tNext = next ? `${_t('hub_nav_next', 'Next')}: ${nextLbl} (Alt+↓ / PgDn)` : `${_t('hub_nav_end', 'End of list')} (Alt+↓ / PgDn)`;
        const tLoop = state.wrap
            ? _t('hub_nav_loop_on', 'Loop ON: wrap last → first')
            : _t('hub_nav_loop_off', 'Loop OFF: stop at first/last');

        const focusOn = _isFocusMode();
        const focusLabel = focusOn ? _t('hub_nav_show_cards', 'Show Cards') : _t('hub_nav_focus_mode', 'Page Only');
        const focusTitle = focusOn
            ? _t('hub_nav_show_cards_tip', 'Show Hub search bar and module cards above the panel')
            : _t('hub_nav_focus_mode_tip', 'Hide Hub cards and align the active panel directly with the sidebar');

        host.innerHTML = `
            <div class="hub-rail-pnav-head">
                <span class="hub-rail-pnav-title">${_esc(_t('hub_nav_title', 'Panel Nav'))}</span>
                <span class="hub-rail-pnav-meta">
                    <span class="hub-rail-pnav-pos" title="${_esc(scope)}">${_esc(posText)}</span>
                    <button type="button" class="hub-rail-pnav-loop${state.wrap ? ' is-on' : ''}" onclick="window.HubPanelNav.toggleWrap()" title="${_esc(tLoop)}" aria-pressed="${state.wrap ? 'true' : 'false'}">
                        <i class="fas fa-repeat"></i>
                    </button>
                </span>
            </div>

            <div class="hub-rail-pnav-row" aria-label="Visited panel history">
                <button type="button" class="hub-rail-pnav-btn" onclick="window.HubPanelNav.back()" ${canBack ? '' : 'disabled'} title="${_esc(tBack)}" aria-label="${_esc(tBack)}">
                    <i class="fas fa-arrow-left"></i>
                    <span class="hub-rail-pnav-btn-label">${_esc(_t('hub_nav_back_short', 'Back'))}</span>
                </button>
                <button type="button" class="hub-rail-pnav-btn" onclick="window.HubPanelNav.forward()" ${canFwd ? '' : 'disabled'} title="${_esc(tFwd)}" aria-label="${_esc(tFwd)}">
                    <span class="hub-rail-pnav-btn-label">${_esc(_t('hub_nav_fwd_short', 'Fwd'))}</span>
                    <i class="fas fa-arrow-right"></i>
                </button>
            </div>

            <div class="hub-rail-pnav-mini-pos" title="${_esc(scope)}">${_esc(posText)}</div>

            <div class="hub-rail-pnav-row" aria-label="Filtered module sequence">
                <button type="button" class="hub-rail-pnav-btn" onclick="window.HubPanelNav.prev()" ${prev ? '' : 'disabled'} title="${_esc(tPrev)}" aria-label="${_esc(tPrev)}">
                    <i class="fas fa-chevron-left"></i>
                    <span class="hub-rail-pnav-btn-label">${_esc(_t('hub_nav_prev_short', 'Prev'))}</span>
                </button>
                <button type="button" class="hub-rail-pnav-btn" onclick="window.HubPanelNav.next()" ${next ? '' : 'disabled'} title="${_esc(tNext)}" aria-label="${_esc(tNext)}">
                    <span class="hub-rail-pnav-btn-label">${_esc(_t('hub_nav_next_short', 'Next'))}</span>
                    <i class="fas fa-chevron-right"></i>
                </button>
            </div>

            <button type="button" class="hub-rail-pnav-focus-btn${focusOn ? ' is-active' : ''}" onclick="window.HubPanelNav.toggleFocus()" title="${_esc(focusTitle)}" aria-label="${_esc(focusTitle)}" aria-pressed="${focusOn ? 'true' : 'false'}">
                <i class="fas ${focusOn ? 'fa-grip' : 'fa-expand'}"></i>
                <span class="hub-rail-pnav-btn-label">${_esc(focusLabel)}</span>
            </button>

            <div class="hub-rail-pnav-scope" title="${_esc(scope)}">
                ${_esc(_t('hub_nav_scope', 'Filter'))}: <strong>${_esc(scope)}</strong>
            </div>
        `;
        _renderBreadcrumb({ list, idx, prev, next });
    }

    function _isTypingTarget(el) {
        if (!el) return false;
        const tag = (el.tagName || '').toLowerCase();
        return tag === 'input' || tag === 'textarea' || tag === 'select' || el.isContentEditable;
    }

    function _handleKeydown(e) {
        if (!e.altKey || e.ctrlKey || e.metaKey) return;
        if (e.getModifierState && e.getModifierState('AltGraph')) return;
        if (_isTypingTarget(e.target)) return;

        // Do not hijack while modal/overlay dialogs are open
        if (document.querySelector('#hdcs-overlay:not([style*="display: none"]), #hwp-overlay, .hks-modal, .modal.open')) {
            return;
        }

        if (e.key === 'ArrowLeft') {
            e.preventDefault();
            goBack();
        } else if (e.key === 'ArrowRight') {
            e.preventDefault();
            goForward();
        } else if (e.key === 'ArrowUp' || e.key === 'PageUp' || e.code === 'PageUp' || e.key === '[') {
            e.preventDefault();
            goPrev();
        } else if (e.key === 'ArrowDown' || e.key === 'PageDown' || e.code === 'PageDown' || e.key === ']') {
            e.preventDefault();
            goNext();
        } else if (e.key === 'Home') {
            e.preventDefault();
            goFirst();
        } else if (e.key === 'End') {
            e.preventDefault();
            goLast();
        }
    }

    _loadPersisted();
    window.addEventListener('keydown', _handleKeydown);

    window.HubPanelNav = {
        back: goBack,
        forward: goForward,
        prev: goPrev,
        next: goNext,
        first: goFirst,
        last: goLast,
        goHome,
        openCategory,
        openGuide,
        toggleWrap,
        setFocusMode,
        syncFocusState,
        toggleFocus: toggleFocusMode,
        onTabShown,
        refresh: render,
    };

    function _initOnReady() {
        const cc = document.getElementById('hub-control-center');
        const savedTab = (() => {
            try { return sessionStorage.getItem('hecos-config-tab') || ''; } catch (_) { return ''; }
        })();
        const hashTab = (window.location && window.location.hash || '').replace(/^#(?:tab-)?/, '');
        const active = hashTab || savedTab;
        if (cc && state.focusMode && active && active !== 'welcome' && active !== 'packages' && active !== 'hpm-settings') {
            cc.classList.add('hub-panel-focus');
            _applyChromeVisibility(true);
        }
        render();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', _initOnReady, { once: true });
    } else {
        _initOnReady();
    }
})();
