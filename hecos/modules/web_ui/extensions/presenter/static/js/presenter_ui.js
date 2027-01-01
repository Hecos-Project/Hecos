/**
 * Hecos Presenter — UI & Shell Rendering Facade
 * Delegates feed formatting, cache & filters to `presenter_ui_feed.js` and
 * subbar playbook pill/simulation controls to `presenter_ui_playbook_pill.js`.
 */
(function () {
    'use strict';

    const FEED = window.HBSPresenterFeedUI;
    const PB_PILL = window.HBSPresenterPlaybookPill;

    function getEmbedded() {
        return document.getElementById('hbs-presenter-embedded');
    }

    function getOverlay() {
        return document.getElementById('hbs-presenter-overlay');
    }

    function resolveMeta(type) {
        const state = window.HBSPresenterState;
        return state.TYPE_META[type] || state.TYPE_META.default;
    }

    function _renderOverlayShell(container) {
        container.innerHTML = `
            <div class="hbs-presenter-header">
                <div class="hbs-presenter-brand">
                    <div class="hbs-presenter-avatar"><i class="fas fa-tower-broadcast"></i></div>
                    <div class="hbs-presenter-title">Presenter</div>
                </div>
                <div class="hbs-presenter-spacer"></div>
                <button type="button" class="hbs-presenter-toggle-btn" onclick="window.Presenter.hide()" title="Close notification">
                    <i class="fas fa-times"></i>
                </button>
            </div>
            <div class="hbs-presenter-body"></div>
            <div class="hbs-presenter-footer" style="display:none;"></div>
        `;
    }

    function ensureBuilt(container) {
        if (!container || container.dataset.presenterBuilt) return;
        container.dataset.presenterBuilt = '1';

        if (container.id === 'hbs-presenter-overlay') {
            _renderOverlayShell(container);
            return;
        }

        const rawUi = (() => {
            try { return JSON.parse(localStorage.getItem('hecos_presenter_ui_state') || '{}') || {}; } catch (_) { return {}; }
        })();
        const uiLines = Math.max(1, Math.min(500, parseInt(rawUi.lines, 10) || 4));
        const uiHeight = parseInt(rawUi.height, 10);
        const uiState = {
            save: Boolean(rawUi.save),
            lines: uiLines,
            height: (Number.isFinite(uiHeight) && uiHeight >= 44) ? uiHeight : 0,
        };
        const state = window.HBSPresenterState;
        const defaultRowPx = (state.feedStyle === 'cards') ? 60 : 30;
        const initialBodyPx = uiState.height >= 44 ? uiState.height : (uiState.lines * defaultRowPx + 12);
        const isPopoutWin = Boolean(window.HECOS_PRESENTER_WINDOW || container.dataset.presenterWindow === '1');
        const isNetSearch = !isPopoutWin && (container.classList.contains('netsearch-presenter-embedded') || container.closest('.search-copilot') || (window.location && window.location.pathname.includes('/netsearch')));
        const filterTypes = isNetSearch
            ? Object.entries(state.TYPE_META).filter(([k]) => ['search_milestone', 'search_commentary'].includes(k))
            : Object.entries(state.TYPE_META).filter(([k]) => k !== 'default' && !['search_milestone', 'search_commentary'].includes(k));

        const subbarHidden = isNetSearch ? 'display:none;' : '';
        const isMobileView = !isPopoutWin && window.innerWidth <= 768;
        const subbarStored = localStorage.getItem('hecos_presenter_subbar_open');
        const subbarOpen = subbarStored !== null ? subbarStored !== 'false' : !isMobileView;

        const windowControlsHtml = isNetSearch ? '' : (isPopoutWin ? `
                    <button id="hbs-presenter-dock-btn" class="hbs-presenter-win-btn is-dock" onclick="window.Presenter.dockToChat(event)"
                        title="Dock back into Chat (closes this window)">
                        <i class="fas fa-compress-alt"></i> <span class="presenter-btn-text">Dock</span>
                    </button>
        ` : `
                    <button id="hbs-presenter-float-btn" class="hbs-presenter-win-btn" onclick="window.Presenter.toggleFloating(event)"
                        title="Float as draggable in-page window">
                        <i class="fas fa-window-restore"></i>
                    </button>
                    <button id="hbs-presenter-dock-btn" class="hbs-presenter-win-btn is-dock" style="display:none;" onclick="window.Presenter.dockToChat(event)"
                        title="Dock back into Chat">
                        <i class="fas fa-compress-alt"></i>
                    </button>
                    <button id="hbs-presenter-popout-btn" class="hbs-presenter-win-btn" onclick="window.Presenter.detachPopout(event)"
                        title="Pop out as separate window (movable anywhere / multi-monitor)">
                        <i class="fas fa-external-link-alt"></i>
                    </button>
        `);

        container.innerHTML = `
            <div class="hbs-presenter-header" style="cursor: pointer;">
                <div class="hbs-presenter-brand">
                    <div class="hbs-presenter-avatar"><i class="fas fa-tower-broadcast"></i></div>
                    <div class="hbs-presenter-title">Presenter</div>
                    <div id="hbs-presenter-mode-seg" class="hbs-presenter-mode-seg" role="group" aria-label="Presenter mode">
                        <button type="button" id="hbs-presenter-power-btn" class="hbs-mode-btn hbs-power-btn is-off" data-power-btn="1" onclick="window.Presenter.togglePower(event)"
                            title="Turn Presenter ON or OFF">
                            <i class="fas fa-power-off"></i><span class="power-label">OFF</span>
                        </button>
                        <button type="button" class="hbs-mode-btn" data-mode="notifications" onclick="window.Presenter.setMode('notifications', { event: event })"
                            title="System notifications only — zero AI model usage">
                            <i class="fas fa-bell"></i><span class="mode-lbl">Notifications</span>
                        </button>
                        <button type="button" class="hbs-mode-btn" data-mode="comments" onclick="window.Presenter.setMode('comments', { event: event })"
                            title="AI commentary only — hides system notifications">
                            <i class="fas fa-comment-dots"></i><span class="mode-lbl">Comments</span>
                        </button>
                        <button type="button" class="hbs-mode-btn" data-mode="both" onclick="window.Presenter.setMode('both', { event: event })"
                            title="System notifications + AI commentary">
                            <i class="fas fa-layer-group"></i><span class="mode-lbl">All</span>
                        </button>
                    </div>
                </div>

                <div class="hbs-presenter-spacer"></div>

                <div class="hbs-presenter-controls">
                    <div id="hbs-presenter-style-seg" class="hbs-presenter-style-seg" role="group" aria-label="Notification style">
                        <button type="button" class="hbs-style-btn" data-style="console" onclick="window.Presenter.setFeedStyle('console', { event: event })"
                            title="Console Pro — compact high-density rows">
                            <i class="fas fa-bars"></i><span class="style-lbl">Console</span>
                        </button>
                        <button type="button" class="hbs-style-btn" data-style="cards" onclick="window.Presenter.setFeedStyle('cards', { event: event })"
                            title="Event Feed — structured cards">
                            <i class="fas fa-th-list"></i><span class="style-lbl">Cards</span>
                        </button>
                    </div>
                    ${!isPopoutWin ? `
                    <label class="hbs-presenter-ctrl-label" title="Remember height and max lines for next sessions">
                        <input type="checkbox" id="hbs-presenter-remember-size" ${uiState.save ? 'checked' : ''} onchange="window.Presenter.saveUIState({ immediate: true })"> Save UI
                    </label>
                    <div class="hbs-presenter-max-lines-box">
                        <span>Max lines:</span>
                        <input type="number" id="hbs-presenter-max-lines" class="presenter-dark-input" value="${uiState.lines}" min="1" max="500" onchange="window.Presenter.adaptHeight()">
                        <button onclick="window.Presenter.adaptHeight()" title="Fit height to visible lines">Adapt</button>
                    </div>` : ''}
                    <button id="hbs-presenter-reset-btn" onclick="window.Presenter.resetFeed(event)" title="Reset &amp; reload Presenter feed" style="background: rgba(255,255,255,0.07); border: 1px solid rgba(255,255,255,0.1); color: var(--muted); font-size: 10px; padding: 2px 8px; border-radius: 3px; cursor: pointer; display:flex; align-items:center; gap:4px; transition: all 0.2s; white-space:nowrap; flex-shrink:0;" onmouseover="this.style.background='rgba(255,255,255,0.15)'; this.style.color='var(--text)';" onmouseout="this.style.background='rgba(255,255,255,0.07)'; this.style.color='var(--muted)';">
                        <i class="fas fa-sync-alt"></i> <span class="presenter-btn-text">Reset</span>
                    </button>
                    <button id="hbs-presenter-advanced-toggle" onclick="window.Presenter.toggleAdvanced()" title="Advanced filters &amp; search" style="background: rgba(255,255,255,0.07); border: 1px solid rgba(255,255,255,0.1); color: var(--muted); font-size: 10px; padding: 2px 8px; border-radius: 3px; cursor: pointer; display:flex; align-items:center; gap:4px; transition: background 0.2s; white-space:nowrap; flex-shrink:0;" onmouseover="this.style.background='rgba(255,255,255,0.14)'" onmouseout="this.style.background='rgba(255,255,255,0.07)'">
                        <i class="fas fa-sliders-h"></i> <span class="presenter-btn-text">Advanced</span>
                    </button>
                    ${windowControlsHtml}
                    <a href="/hecos/config/ui#presenter" target="_blank" title="Open Presenter Settings" style="display:flex; align-items:center; justify-content:center; width:24px; height:24px; border-radius:50%; background: rgba(255,255,255,0.07); border: 1px solid rgba(255,255,255,0.1); color: var(--muted); font-size: 11px; cursor: pointer; transition: all 0.2s; text-decoration:none; flex-shrink:0;" onmouseover="this.style.background='rgba(255,255,255,0.18)'; this.style.color='var(--text)';" onmouseout="this.style.background='rgba(255,255,255,0.07)'; this.style.color='var(--muted)';">
                        <i class="fas fa-cog"></i>
                    </a>
                    ${!isNetSearch ? `
                    <button id="hbs-presenter-subbar-btn"
                        title="${subbarOpen ? 'Hide info bar (Playbook & Stats)' : 'Show info bar (Playbook & Stats)'}"
                        onclick="window.HBSPresenterUI.toggleSubbar(event)"
                        style="display:inline-flex; align-items:center; justify-content:center; width:22px; height:22px; border-radius:4px; background: ${subbarOpen ? 'rgba(99,102,241,0.18)' : 'rgba(255,255,255,0.07)'}; border: 1px solid ${subbarOpen ? 'rgba(99,102,241,0.4)' : 'rgba(255,255,255,0.1)'}; color: ${subbarOpen ? '#a5b4fc' : 'var(--muted)'}; font-size: 11px; cursor: pointer; transition: all 0.2s; flex-shrink:0;"
                        onmouseover="this.style.background='rgba(99,102,241,0.28)'; this.style.borderColor='rgba(99,102,241,0.55)'; this.style.color='#c7d2fe';"
                        onmouseout="this.style.background=window.HBSPresenterUI.isSubbarOpen()?'rgba(99,102,241,0.18)':'rgba(255,255,255,0.07)'; this.style.borderColor=window.HBSPresenterUI.isSubbarOpen()?'rgba(99,102,241,0.4)':'rgba(255,255,255,0.1)'; this.style.color=window.HBSPresenterUI.isSubbarOpen()?'#a5b4fc':'var(--muted)';">
                        <i class="fas fa-layer-group" style="font-size:9.5px;"></i>
                    </button>` : ''}
                </div>

                ${!isPopoutWin ? `
                <button id="hbs-presenter-toggle" class="hbs-presenter-toggle-btn" onclick="window.Presenter.toggleCollapse(event)" title="Show/Hide Presenter Panel">
                    <i class="fas fa-chevron-up"></i>
                </button>` : ''}
            </div>

            <div id="hbs-presenter-subbar" class="hbs-presenter-subbar ${subbarOpen ? 'open' : ''}" style="${subbarHidden}">
                <div id="hbs-presenter-playbook-pill" class="hbs-presenter-playbook-pill" style="display:none;"></div>
                <div id="hbs-presenter-stats-container" class="hbs-presenter-stats-container"></div>
                <div class="hbs-presenter-subbar-spacer"></div>
            </div>

            <div id="hbs-presenter-advanced" style="display:none; padding: 6px 12px 8px 12px; background: rgba(0,0,0,0.2); border-bottom: 1px solid rgba(255,255,255,0.06);">
                <div style="display:flex; align-items:center; gap:8px; margin-bottom:8px;">
                    <i class="fas fa-search" style="color:var(--muted); font-size:11px;"></i>
                    <input id="hbs-presenter-search" type="text" placeholder="${isNetSearch ? 'Search events &amp; commentary...' : 'Search messages...'}" oninput="window.Presenter.setSearch(this.value)" style="flex:1; background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.1); border-radius: 4px; padding: 4px 8px; color: var(--text); font-size: 11px; outline: none;">
                    <button onclick="document.getElementById('hbs-presenter-search').value=''; window.Presenter.setSearch('');" title="Clear search" style="background:none; border:none; color:var(--muted); cursor:pointer; font-size:12px;"><i class="fas fa-times"></i></button>
                </div>
                <div style="font-size:10px; color:var(--muted); margin-bottom:5px; letter-spacing:0.5px; text-transform:uppercase;">${isNetSearch ? 'Filter search events:' : 'Filter by type:'}</div>
                <div id="hbs-presenter-filter-chips" style="display:flex; flex-wrap:wrap; gap:5px;">
                    <button id="hbs-presenter-filter-all" onclick="window.Presenter.toggleAllFilters(this)"
                        title="Toggle all categories"
                        style="display:inline-flex;align-items:center;gap:4px; font-size:10px; padding:2px 8px; border-radius:12px; border:1px solid rgba(255,255,255,0.25); background: rgba(255,255,255,0.12); color:var(--text); cursor:pointer; transition: all 0.15s; font-weight:700;">
                        <i class="fas fa-eye" style="font-size:9px;"></i> All
                    </button>
                    ${filterTypes.map(([k, v]) => `
                        <button data-filter-type="${k}" onclick="window.Presenter.toggleFilter('${k}', this)"
                            title="Toggle ${v.tooltip || k}"
                            style="display:inline-flex;align-items:center;gap:4px; font-size:10px; padding:2px 8px; border-radius:12px; border:1px solid ${v.color}44; background: ${v.color}22; color:${v.color}; cursor:pointer; transition: all 0.15s; opacity:1;">
                            <i class="${v.icon}" style="font-size:9px;"></i> ${v.tooltip || k}
                        </button>
                    `).join('')}
                    <button onclick="window.Presenter.resetFilters()" title="Reset all filters &amp; search" style="display:inline-flex;align-items:center;gap:4px; font-size:10px; padding:2px 8px; border-radius:12px; border:1px solid rgba(255,255,255,0.15); background: rgba(255,255,255,0.05); color:var(--muted); cursor:pointer; transition: all 0.15s;">
                        <i class="fas fa-undo" style="font-size:9px;"></i> Reset
                    </button>
                </div>
            </div>

            <div class="hbs-presenter-body" style="${(!isPopoutWin && !isMobileView) ? 'flex:0 0 auto; overflow-y:auto; height:' + initialBodyPx + 'px; max-height:' + initialBodyPx + 'px;' : 'height: auto;'}"></div>
            <div class="hbs-presenter-footer" style="display:none;"></div>
            ${!isPopoutWin && !isNetSearch ? '<div id="hbs-presenter-resize-handle" class="hbs-presenter-resize-handle" title="Resize window"></div>' : ''}
        `;

        const bodyEl = container.querySelector('.hbs-presenter-body');
        if (bodyEl && !isPopoutWin) {
            // Only persist resized height after an actual USER drag — never on boot/reflow/style switch!
            let _userResizing = false;
            const _markResizeStart = () => {
                _userResizing = true;
                bodyEl.style.maxHeight = '';
            };
            const _markResizeEnd = () => {
                if (!_userResizing) return;
                _userResizing = false;
                if (container.classList.contains('hbs-presenter-floating') ||
                    container.classList.contains('hbs-presenter-popout-hidden') ||
                    container.classList.contains('collapsed') ||
                    !container.classList.contains('active')) return;
                const h = Math.round(bodyEl.offsetHeight || 0);
                if (h >= 44) {
                    bodyEl.style.maxHeight = h + 'px';
                    if (document.getElementById('hbs-presenter-remember-size')?.checked) {
                        window.Presenter.saveUIState({ heightOverride: h, immediate: true });
                    }
                }
            };
            bodyEl.addEventListener('pointerdown', _markResizeStart);
            const rHandle = container.querySelector('#hbs-presenter-resize-handle');
            if (rHandle) rHandle.addEventListener('pointerdown', _markResizeStart);
            window.addEventListener('pointerup', _markResizeEnd);
            window.addEventListener('pointercancel', _markResizeEnd);
        }
        updateModeUI(state.mode || 'notifications');
        updateFeedStyleUI(state.feedStyle || 'console');
        updateTokenStyleUI(state.tokenStyle || 'terminal');
        updateDetachUI(isPopoutWin ? 'popout' : (state.detachMode || 'docked'));
    }

    function renderDisabledState() {
        const emb = getEmbedded();
        if (!emb) return;
        ensureBuilt(emb);
        const msgEl = emb.querySelector('.hbs-presenter-body');
        if (!msgEl || emb.querySelector('#hbs-presenter-disabled-notice')) return;
        const notice = document.createElement('div');
        notice.id = 'hbs-presenter-disabled-notice';
        notice.style.cssText = 'display:flex; flex-direction:column; align-items:center; justify-content:center; padding:20px 16px; gap:10px; text-align:center;';
        notice.innerHTML = `
            <div style="font-size:28px; opacity:0.25;"><i class="fas fa-tower-broadcast"></i></div>
            <div style="font-size:13px; font-weight:600; color:var(--text); opacity:0.7;">Presenter is disabled</div>
            <div style="font-size:11px; color:var(--muted); line-height:1.6; max-width:260px;">
                The Presenter module is currently disabled. Enable it from
                <a href="/hecos/config/ui#packages" target="_blank"
                   style="color:var(--accent,#66fcf1); text-decoration:none; font-weight:600;"
                   onmouseover="this.style.textDecoration='underline'" onmouseout="this.style.textDecoration='none'">
                   Module Manager &rarr; Built-in Modules
                </a>.
            </div>
            <a href="/hecos/config/ui#packages" target="_blank"
               style="display:inline-flex; align-items:center; gap:6px; margin-top:4px; padding:5px 14px; border-radius:20px; background:rgba(102,252,241,0.1); border:1px solid rgba(102,252,241,0.25); color:var(--accent,#66fcf1); font-size:11px; font-weight:600; text-decoration:none; transition:background 0.2s;"
               onmouseover="this.style.background='rgba(102,252,241,0.2)'" onmouseout="this.style.background='rgba(102,252,241,0.1)'">
                <i class="fas fa-cubes"></i> Open Module Manager
            </a>
        `;
        msgEl.appendChild(notice);
    }

    function clearDisabledState() {
        const notice = document.getElementById('hbs-presenter-disabled-notice');
        if (notice) notice.remove();
    }

    function updateModeUI(mode) {
        const emb = getEmbedded();
        if (!emb) return;
        const activeMode = ['off', 'notifications', 'comments', 'both'].includes(mode) ? mode : 'notifications';
        const isOn = activeMode !== 'off';
        const seg = emb.querySelector('#hbs-presenter-mode-seg');
        if (seg) {
            seg.dataset.activeMode = activeMode;
            const pwrBtn = seg.querySelector('[data-power-btn="1"]');
            if (pwrBtn) {
                pwrBtn.classList.toggle('is-on', isOn);
                pwrBtn.classList.toggle('is-off', !isOn);
                pwrBtn.setAttribute('aria-pressed', isOn ? 'true' : 'false');
                const lbl = pwrBtn.querySelector('.power-label');
                if (lbl) lbl.textContent = isOn ? 'ON' : 'OFF';
                pwrBtn.title = isOn
                    ? 'Presenter is ON — click to turn OFF'
                    : 'Presenter is OFF — click to turn ON';
            }
            seg.querySelectorAll('.hbs-mode-btn[data-mode]').forEach(btn => {
                const isAct = btn.dataset.mode === activeMode;
                btn.classList.toggle('is-active', isAct);
                btn.setAttribute('aria-pressed', isAct ? 'true' : 'false');
            });
        }
        emb.dataset.presenterMode = activeMode;
    }

    function updatePowerUI(active) {
        const state = window.HBSPresenterState;
        const mode = (state && state.mode) ? state.mode : (active ? 'both' : 'off');
        updateModeUI(mode);
    }

    function updateFeedStyleUI(style) {
        const emb = getEmbedded();
        if (!emb) return;
        const valid = (style === 'cards') ? 'cards' : 'console';
        emb.dataset.feedStyle = valid;
        const seg = emb.querySelector('#hbs-presenter-style-seg');
        if (seg) {
            seg.querySelectorAll('.hbs-style-btn[data-style]').forEach(btn => {
                const isAct = btn.dataset.style === valid;
                btn.classList.toggle('is-active', isAct);
                btn.setAttribute('aria-pressed', isAct ? 'true' : 'false');
            });
        }
    }

    function updateTokenStyleUI(tokenStyle) {
        const valid = (tokenStyle === 'subtle' || tokenStyle === 'chips') ? tokenStyle : 'terminal';
        const emb = getEmbedded();
        if (emb) emb.dataset.tokenStyle = valid;
        const ov = getOverlay();
        if (ov) ov.dataset.tokenStyle = valid;
    }

    function updateDetachUI(detachMode) {
        const emb = getEmbedded();
        if (!emb) return;
        const isPopoutWin = Boolean(window.HECOS_PRESENTER_WINDOW || emb.dataset.presenterWindow === '1');
        if (isPopoutWin) return;
        const floatBtn = emb.querySelector('#hbs-presenter-float-btn');
        const dockBtn = emb.querySelector('#hbs-presenter-dock-btn');
        const popoutBtn = emb.querySelector('#hbs-presenter-popout-btn');
        if (floatBtn) floatBtn.style.display = detachMode === 'floating' ? 'none' : 'inline-flex';
        if (dockBtn) dockBtn.style.display = detachMode === 'floating' ? 'inline-flex' : 'none';
        if (popoutBtn) popoutBtn.style.display = 'inline-flex';
    }

    function updateCollapseUI(isCollapsed) {
        const emb = getEmbedded();
        if (!emb) return;
        const toggleBtn = emb.querySelector('#hbs-presenter-toggle');
        if (toggleBtn) {
            const icon = toggleBtn.querySelector('i');
            if (icon) {
                icon.classList.toggle('fa-chevron-up', !isCollapsed);
                icon.classList.toggle('fa-chevron-down', !!isCollapsed);
            }
        }
    }

    function isSubbarOpen() {
        const stored = localStorage.getItem('hecos_presenter_subbar_open');
        return stored !== null ? stored !== 'false' : (window.innerWidth > 768);
    }

    function toggleSubbar(e) {
        if (e) e.stopPropagation();
        const subbar = document.getElementById('hbs-presenter-subbar');
        const btn = document.getElementById('hbs-presenter-subbar-btn');
        if (!subbar) return;

        const willOpen = !subbar.classList.contains('open');
        subbar.classList.toggle('open', willOpen);
        localStorage.setItem('hecos_presenter_subbar_open', willOpen ? 'true' : 'false');

        if (btn) {
            btn.title = willOpen ? 'Hide info bar (Playbook & Stats)' : 'Show info bar (Playbook & Stats)';
            btn.style.background = willOpen ? 'rgba(99,102,241,0.18)' : 'rgba(255,255,255,0.07)';
            btn.style.borderColor = willOpen ? 'rgba(99,102,241,0.4)' : 'rgba(255,255,255,0.1)';
            btn.style.color = willOpen ? '#a5b4fc' : 'var(--muted)';
        }
    }

    document.addEventListener('click', (e) => {
        if (!e.target || typeof e.target.closest !== 'function') return;
        const header = e.target.closest('.hbs-presenter-header');
        if (!header) return;

        if (e.target.closest('#hbs-presenter-subbar-btn') ||
            e.target.closest('#hbs-presenter-mode-seg') ||
            e.target.closest('#hbs-presenter-style-seg') ||
            e.target.closest('#hbs-presenter-power-btn') ||
            e.target.closest('#hbs-presenter-float-btn') ||
            e.target.closest('#hbs-presenter-dock-btn') ||
            e.target.closest('#hbs-presenter-popout-btn') ||
            e.target.closest('#hbs-presenter-toggle') ||
            e.target.closest('.hbs-presenter-controls') ||
            e.target.closest('input') ||
            e.target.closest('a') ||
            e.target.closest('.hbs-presenter-playbook-pill')) {
            return;
        }

        const container = getEmbedded();
        if (!container) return;
        if (window.HECOS_PRESENTER_WINDOW || container.dataset.presenterWindow === '1') return;
        if (container.dataset.justDragged === '1') return;

        if (window.Presenter && typeof window.Presenter.toggleCollapse === 'function') {
            window.Presenter.toggleCollapse(e);
        } else {
            container.classList.toggle('collapsed');
        }
    });

    window.HBSPresenterUI = {
        getEmbedded,
        getOverlay,
        resolveMeta,
        formatMessage: (...a) => FEED.formatMessage(...a),
        buildFeedLine: (...a) => FEED.buildFeedLine(...a),
        ensureBuilt,
        renderDisabledState,
        clearDisabledState,
        applyFilters: (...a) => FEED.applyFilters(...a),
        renderPlaybookPill: (...a) => PB_PILL.renderPlaybookPill(...a),
        updateModeUI,
        updateFeedStyleUI,
        updateTokenStyleUI,
        updatePowerUI,
        updateDetachUI,
        updateCollapseUI,
        simAction: (...a) => PB_PILL.simAction(...a),
        toggleSubbar,
        isSubbarOpen,
        saveCurrentSessionFeed: (...a) => FEED.saveCurrentSessionFeed(...a),
        restoreSessionFeed: (...a) => FEED.restoreSessionFeed(...a),
        loadSessionFeed: (...a) => FEED.loadSessionFeed(...a),
        resetFeed: (...a) => FEED.resetFeed(...a),
        toggleFilter: (...a) => FEED.toggleFilter(...a),
        resetFilters: (...a) => FEED.resetFilters(...a),
        toggleAllFilters: (...a) => FEED.toggleAllFilters(...a),
        setSearch: (...a) => FEED.setSearch(...a),
        toggleAdvanced: (...a) => FEED.toggleAdvanced(...a),
    };
})();
