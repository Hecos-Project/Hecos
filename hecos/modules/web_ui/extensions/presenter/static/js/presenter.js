/**
 * Hecos Presenter — Full Featured Extension JS (Core Module)
 * ─────────────────────────────────────────────────────────────────────
 * Unified notification system: toast, briefing, live commentary, feed.
 * Container (#hbs-presenter-embedded) lives in chat.html outside chat-area
 * so it survives SPA navigation.
 *
 * Delegates playbook/briefing/shortcuts to `presenter_playbook.js` and
 * SSE/snapshots/config/bus sync to `presenter_events.js`.
 *
 * PUBLIC API — window.Presenter:
 *   .notify({ type, text, icon, title, duration })  — unified entry point
 *   .toast(type, text)                              — shorthand for action_confirm
 *   .show(message, title, duration)                 — legacy show
 *   .hide()                                         — hide overlay
 *   .setEnabled(bool)                               — enable/disable
 *   .setDisplayMode(mode)                           — 'embedded'|'collapsed'|'overlay'|'hidden'
 *   .briefing()                                     — fetch and display system briefing
 *   .getFeed()                                      — returns recent feed entries
 * ─────────────────────────────────────────────────────────────────────
 */

(function() {
    'use strict';

    const STATE = window.HBSPresenterState;
    const UI = window.HBSPresenterUI;
    const PLAYBOOK = window.HBSPresenterPlaybook;
    const EVENTS = window.HBSPresenterEvents;

    function _isPopoutWindow() {
        return Boolean(window.HECOS_PRESENTER_WINDOW);
    }

    function _isNetSearch() {
        if (_isPopoutWindow()) return false;
        const emb = UI.getEmbedded();
        return Boolean(
            (window.location && window.location.pathname.includes('/netsearch')) ||
            (emb && (emb.classList.contains('netsearch-presenter-embedded') || emb.closest('.search-copilot')))
        );
    }

    function _isDetachedPopoutInChat() {
        return !_isPopoutWindow() && STATE.detachMode === 'popout';
    }

    const _core = window._HBSPresenterCreateCore({
        STATE, UI, PLAYBOOK,
        getPresenter: () => Presenter,
        isPopoutWindow: _isPopoutWindow,
        isDetachedPopoutInChat: _isDetachedPopoutInChat,
    });
    const _show = _core.show;
    const _hide = _core.hide;
    const _addToFeed = _core.addToFeed;
    const _notify = _core.notify;
    const _briefing = _core.briefing;
    const _updatePlaybookStatus = _core.updatePlaybookStatus;
    const _initOverlay = _core.initOverlay;
    const _initEmbedded = _core.initEmbedded;

    let _uiSaveTimer = null;

    function _readLocalUIState() {
        try {
            const raw = JSON.parse(localStorage.getItem('hecos_presenter_ui_state') || '{}') || {};
            const h = parseInt(raw.height, 10);
            return {
                save: Boolean(raw.save),
                lines: Math.max(1, Math.min(500, parseInt(raw.lines, 10) || 4)),
                height: (Number.isFinite(h) && h >= 44) ? h : 0,
            };
        } catch (_) {
            return { save: false, lines: 4, height: 0 };
        }
    }

    function _computeLinesHeight(lines, feedStyle) {
        const n = Math.max(1, Math.min(500, parseInt(lines, 10) || 4));
        const rowPx = (feedStyle === 'cards') ? 60 : 30;
        const raw = n * rowPx + 12;
        const maxPx = Math.max(180, Math.round((window.innerHeight || 900) * 0.5));
        return Math.max(44, Math.min(maxPx, raw));
    }

    function _persistUIToServer(uiState, immediate = false) {
        if (_isPopoutWindow()) return;
        const send = () => {
            fetch('/api/ext/presenter/config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    ui: {
                        save_ui: Boolean(uiState.save),
                        max_lines: Math.max(1, Math.min(500, parseInt(uiState.lines, 10) || 4)),
                        height_px: uiState.save && uiState.height >= 44 ? Math.round(uiState.height) : 0,
                    }
                }),
                keepalive: true,
            }).catch(() => {});
        };
        if (_uiSaveTimer) { clearTimeout(_uiSaveTimer); _uiSaveTimer = null; }
        if (immediate) send();
        else _uiSaveTimer = setTimeout(send, 260);
    }

    // ── Public API ───────────────────────────────────────────────────
    const Presenter = {
        notify: _notify,

        saveUIState: function(opts = {}) {
            if (_isPopoutWindow()) return;
            const emb = UI.getEmbedded();
            if (!emb) return;
            const cb = emb.querySelector('#hbs-presenter-remember-size');
            const linesInput = emb.querySelector('#hbs-presenter-max-lines');
            const bodyEl = emb.querySelector('.hbs-presenter-body');
            if (!cb || !linesInput || !bodyEl) return;

            const prev = _readLocalUIState();
            const lines = Math.max(1, Math.min(500, parseInt(linesInput.value, 10) || prev.lines || 4));
            const save = Boolean(cb.checked);

            let measuredH = 0;
            if (typeof opts.heightOverride === 'number' && opts.heightOverride >= 44) {
                measuredH = Math.round(opts.heightOverride);
            } else if (emb.classList.contains('active') && !emb.classList.contains('collapsed') && !emb.classList.contains('hbs-presenter-floating')) {
                const offH = Math.round(bodyEl.offsetHeight || 0);
                if (offH >= 44) measuredH = offH;
            }
            // Never clobber a previously saved valid height with 0 when panel is hidden/collapsed
            const height = save ? (measuredH || prev.height || _computeLinesHeight(lines, STATE.feedStyle)) : '';
            const state = { save, lines, height: save ? height : '' };
            try { localStorage.setItem('hecos_presenter_ui_state', JSON.stringify(state)); } catch (_) {}

            if (opts.syncBackend !== false) {
                _persistUIToServer(state, Boolean(opts.immediate));
            }
        },

        applySavedUIHeight: function(uiOverride) {
            if (_isPopoutWindow()) return;
            const emb = UI.getEmbedded();
            if (!emb || emb.classList.contains('hbs-presenter-floating')) return;
            if (window.innerWidth <= 768) return;
            const bodyEl = emb.querySelector('.hbs-presenter-body');
            if (!bodyEl) return;

            const cb = emb.querySelector('#hbs-presenter-remember-size');
            const linesInput = emb.querySelector('#hbs-presenter-max-lines');
            const st = uiOverride || _readLocalUIState();
            const lines = Math.max(1, Math.min(500, parseInt(st.lines, 10) || 4));
            const save = Boolean(st.save);
            const h = parseInt(st.height, 10);

            if (cb) cb.checked = save;
            if (linesInput) linesInput.value = String(lines);

            const targetPx = (save && Number.isFinite(h) && h >= 44)
                ? h
                : _computeLinesHeight(lines, STATE.feedStyle);
            bodyEl.style.flex = '0 0 auto';
            bodyEl.style.height = targetPx + 'px';
            bodyEl.style.maxHeight = targetPx + 'px';
        },

        trimFeed: function() {
            const emb = UI.getEmbedded();
            if (!emb) return;
            const msgEl = emb.querySelector('.hbs-presenter-body');
            if (!msgEl) return;

            while (msgEl.children.length > STATE.MAX_FEED) {
                msgEl.removeChild(msgEl.firstChild);
            }
        },

        setLines: function(num) {
            const emb = UI.getEmbedded();
            if (!emb) return;
            const linesInput = emb.querySelector('#hbs-presenter-max-lines');
            if (linesInput) {
                linesInput.value = num;
                this.adaptHeight();
            }
        },

        toast: function(type, text, duration) {
            _notify({
                type: type || 'action_confirm',
                text: text,
                title: 'Presenter',
                duration: duration || 3000,
                persist: type !== 'action_confirm'
            });
        },

        show: function(message, title, duration) {
            _show(message, title || 'Presenter', duration || 6000, null);
        },

        hide: _hide,

        setEnabled: function(enabled) {
            const isEnabled = Boolean(enabled);
            const prevEnabled = STATE.presenterEnabled;
            STATE.presenterEnabled = isEnabled;
            window._presenterEnabled = isEnabled;

            const tbBtn = document.getElementById('btn-toolbar-presenter');
            if (tbBtn) tbBtn.style.display = isEnabled ? '' : 'none';

            const emb = UI.getEmbedded();
            if (emb) emb.dataset.moduleEnabled = isEnabled ? '1' : '0';

            if (!isEnabled) {
                _hide();
                if (window.HBSPresenterDetach && typeof window.HBSPresenterDetach.closePopoutIfOpen === 'function') {
                    window.HBSPresenterDetach.closePopoutIfOpen();
                }
                if (emb) {
                    emb.classList.remove('active', 'hbs-presenter-floating', 'hbs-presenter-popout-hidden');
                }
                UI.renderDisabledState();
            } else {
                UI.clearDisabledState();
                if (prevEnabled === false && emb && !_isPopoutWindow()) {
                    UI.ensureBuilt(emb);
                    const shouldShow = localStorage.getItem('hecos_presenter_active') !== 'false' &&
                        STATE.displayMode !== 'hidden' &&
                        STATE.displayMode !== 'overlay';
                    if (shouldShow && STATE.detachMode !== 'popout') {
                        emb.classList.add('active');
                    }
                }
            }
        },

        setDisplayMode: function(mode) {
            STATE.displayMode = mode;
            if (_isPopoutWindow()) return;
            const emb = UI.getEmbedded();
            const ov = UI.getOverlay();
            if (_isDetachedPopoutInChat()) {
                if (emb) emb.classList.remove('active');
                if (ov) ov.classList.remove('active');
                return;
            }
            const storageKey = _isNetSearch() ? 'hecos_netsearch_presenter_collapsed' : 'hecos_chat_presenter_collapsed';
            const stored = localStorage.getItem(storageKey);
            const shouldCollapse = stored !== null ? (stored === 'true') : (window.innerWidth <= 768);

            if (STATE.detachMode === 'floating') {
                if (ov) ov.classList.remove('active');
                return;
            }

            if (mode === 'embedded') {
                if (emb) {
                    emb.classList.toggle('collapsed', shouldCollapse);
                    if (UI && typeof UI.updateCollapseUI === 'function') UI.updateCollapseUI(shouldCollapse);
                }
                if (ov) ov.classList.remove('active');
            } else if (mode === 'collapsed') {
                if (emb) {
                    emb.classList.add('collapsed');
                    if (UI && typeof UI.updateCollapseUI === 'function') UI.updateCollapseUI(true);
                }
                if (ov) ov.classList.remove('active');
            } else if (mode === 'overlay') {
                if (emb) emb.classList.remove('active');
            } else if (mode === 'hidden') {
                _hide();
                if (emb) emb.classList.remove('active');
            }
        },

        toggleVisibility: function(e) {
            if (e) { e.preventDefault(); e.stopPropagation(); }
            if (!STATE.presenterEnabled || _isPopoutWindow()) return;
            if (_isDetachedPopoutInChat() && window.HBSPresenterDetach) {
                window.HBSPresenterDetach.focusPopoutOrDock();
                return;
            }
            const emb = UI.getEmbedded();
            if (!emb) return;
            const nextVisible = !emb.classList.contains('active');
            emb.classList.toggle('active', nextVisible);
            localStorage.setItem('hecos_presenter_active', nextVisible ? 'true' : 'false');
            if (!nextVisible) {
                const ov = UI.getOverlay();
                if (ov) ov.classList.remove('active');
            }
        },

        toggleCollapse: function(e) {
            if (e) { e.preventDefault(); e.stopPropagation(); }
            if (_isPopoutWindow()) return;
            const emb = UI.getEmbedded();
            if (!emb) return;
            if (!emb.classList.contains('active')) emb.classList.add('active');
            const storageKey = _isNetSearch() ? 'hecos_netsearch_presenter_collapsed' : 'hecos_chat_presenter_collapsed';
            const nextCollapsed = !emb.classList.contains('collapsed');
            emb.classList.toggle('collapsed', nextCollapsed);
            localStorage.setItem(storageKey, nextCollapsed ? 'true' : 'false');
            if (UI && typeof UI.updateCollapseUI === 'function') UI.updateCollapseUI(nextCollapsed);
            if (window.HBSPresenterDetach && STATE.detachMode === 'floating') {
                window.HBSPresenterDetach.syncCollapsedInFloating(nextCollapsed);
            }
        },

        setMode: function(mode, opts = {}) {
            if (opts && opts.event) { opts.event.preventDefault(); opts.event.stopPropagation(); }
            if (!STATE.presenterEnabled) return;
            const validMode = ['off', 'notifications', 'comments', 'both'].includes(mode) ? mode : 'notifications';
            const ctx = _isNetSearch() ? 'netsearch' : 'chat';
            STATE.mode = validMode;
            STATE.contextActive = validMode !== 'off';
            if (validMode !== 'off') {
                STATE.lastActiveMode = validMode;
                try { localStorage.setItem('hecos_presenter_last_active_mode_' + ctx, validMode); } catch (_) {}
            }
            if (UI && typeof UI.updateModeUI === 'function') UI.updateModeUI(validMode);
            if (UI && typeof UI.applyFilters === 'function') UI.applyFilters();
            if (opts.broadcast !== false && window.HBSPresenterDetach) {
                window.HBSPresenterDetach.broadcastModeChanged(ctx, validMode);
            }
            if (opts.syncBackend !== false) {
                fetch('/api/ext/presenter/toggle_context', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ context: ctx, mode: validMode })
                }).catch(err => console.error('[Presenter] Failed to set mode:', err));
            }
        },

        getMode: function() { return STATE.mode || 'notifications'; },

        setFeedStyle: function(style, opts = {}) {
            if (opts && opts.event) { opts.event.preventDefault(); opts.event.stopPropagation(); }
            const validStyle = (style === 'cards') ? 'cards' : 'console';
            STATE.feedStyle = validStyle;
            try { localStorage.setItem('hecos_presenter_feed_style', validStyle); } catch (_) {}
            if (UI && typeof UI.updateFeedStyleUI === 'function') UI.updateFeedStyleUI(validStyle);
            if (!_isPopoutWindow()) {
                this.adaptHeight();
            }
            if (opts.broadcast !== false && window.HBSPresenterDetach) {
                window.HBSPresenterDetach.broadcastStyleChanged(validStyle);
            }
            if (opts.syncBackend !== false) {
                fetch('/api/ext/presenter/config', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ feed_style: validStyle })
                }).catch(err => console.error('[Presenter] Failed to save feed_style:', err));
            }
        },

        getFeedStyle: function() { return STATE.feedStyle || 'console'; },

        setTokenStyle: function(tokenStyle, opts = {}) {
            const validStyle = (tokenStyle === 'subtle' || tokenStyle === 'chips') ? tokenStyle : 'terminal';
            STATE.tokenStyle = validStyle;
            try { localStorage.setItem('hecos_presenter_token_style', validStyle); } catch (_) {}
            if (UI && typeof UI.updateTokenStyleUI === 'function') UI.updateTokenStyleUI(validStyle);
            if (opts.broadcast !== false && window.HBSPresenterDetach && typeof window.HBSPresenterDetach.broadcastTokenStyleChanged === 'function') {
                window.HBSPresenterDetach.broadcastTokenStyleChanged(validStyle);
            }
            if (opts.syncBackend !== false) {
                fetch('/api/ext/presenter/config', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ token_style: validStyle })
                }).catch(err => console.error('[Presenter] Failed to save token_style:', err));
            }
        },

        getTokenStyle: function() { return STATE.tokenStyle || 'terminal'; },

        togglePower: function(e) {
            if (e) { e.preventDefault(); e.stopPropagation(); }
            if (!STATE.presenterEnabled) return;
            const ctx = _isNetSearch() ? 'netsearch' : 'chat';
            let savedLast = STATE.lastActiveMode;
            if (!savedLast || savedLast === 'off') {
                try { savedLast = localStorage.getItem('hecos_presenter_last_active_mode_' + ctx); } catch (_) {}
            }
            const resumeMode = ['notifications', 'comments', 'both'].includes(savedLast) ? savedLast : 'notifications';
            Presenter.setMode((STATE.mode === 'off') ? resumeMode : 'off');
        },

        setContextEnabled: function(active) { Presenter.setMode(active ? 'both' : 'off'); },

        toggleFloating: function(e) {
            if (e) { e.preventDefault(); e.stopPropagation(); }
            if (!STATE.presenterEnabled || !window.HBSPresenterDetach || _isPopoutWindow() || _isNetSearch()) return;
            if (STATE.detachMode === 'floating') window.HBSPresenterDetach.dockBack();
            else window.HBSPresenterDetach.setFloating();
        },

        detachFloating: function(e) {
            if (e) { e.preventDefault(); e.stopPropagation(); }
            if (STATE.presenterEnabled && window.HBSPresenterDetach) window.HBSPresenterDetach.setFloating();
        },

        detachPopout: function(e) {
            if (e) { e.preventDefault(); e.stopPropagation(); }
            if (STATE.presenterEnabled && window.HBSPresenterDetach) window.HBSPresenterDetach.openPopout();
        },

        dockToChat: function(e) {
            if (e) { e.preventDefault(); e.stopPropagation(); }
            if (window.HBSPresenterDetach) window.HBSPresenterDetach.dockBack();
        },

        getDetachMode: function() { return window.HBSPresenterDetach ? window.HBSPresenterDetach.getMode() : 'docked'; },

        clear: function(opts = {}) {
            STATE.feedHistory.length = 0;
            const emb = UI.getEmbedded();
            if (emb) {
                const msgEl = emb.querySelector('.hbs-presenter-body');
                if (msgEl) msgEl.innerHTML = '';
            }
            if (window.HBSPresenterStats) window.HBSPresenterStats.clear();
            if (!opts.skipBroadcast && window.HBSPresenterDetach) {
                window.HBSPresenterDetach.broadcastCleared(STATE.currentSessionId);
            }
        },

        adaptHeight: function() {
            const emb = UI.getEmbedded();
            if (!emb) return;
            const linesInput = emb.querySelector('#hbs-presenter-max-lines');
            const bodyEl = emb.querySelector('.hbs-presenter-body');
            if (bodyEl) {
                const maxLines = linesInput ? Math.max(1, Math.min(500, parseInt(linesInput.value, 10) || 4)) : 4;
                const px = _computeLinesHeight(maxLines, STATE.feedStyle);
                bodyEl.style.flex = '0 0 auto';
                bodyEl.style.height = px + 'px';
                bodyEl.style.maxHeight = px + 'px';
                this.saveUIState({ heightOverride: px, immediate: true });
            }
        },

        toggleAdvanced: function(panel, btn) {
            if (UI && UI.toggleAdvanced) {
                UI.toggleAdvanced(panel || document.getElementById('hbs-presenter-advanced'), btn || document.getElementById('hbs-presenter-advanced-toggle'));
            }
        },

        toggleFilter: function(type, btn) { if (UI && UI.toggleFilter) UI.toggleFilter(type, btn); },
        resetFilters: function() { if (UI && UI.resetFilters) UI.resetFilters(); },
        toggleAllFilters: function(btn) { if (UI && UI.toggleAllFilters) UI.toggleAllFilters(btn); },
        setSearch: function(query) { if (UI && UI.setSearch) UI.setSearch(query); },

        briefing: _briefing,
        getFeed: function() { return [...STATE.feedHistory]; },
        updatePlaybookStatus: _updatePlaybookStatus,

        logShortcuts: function() {
            if (PLAYBOOK && typeof PLAYBOOK.logShortcuts === 'function') {
                PLAYBOOK.logShortcuts(_notify);
            }
        },

        loadSessionFeed: function(sessionId, isNewSession = false) {
            if (UI && UI.loadSessionFeed) UI.loadSessionFeed(sessionId, isNewSession);
            if (!_isPopoutWindow() && _isDetachedPopoutInChat() && window.HBSPresenterDetach) {
                window.HBSPresenterDetach.broadcastSessionChanged(sessionId, isNewSession);
            }
        },

        resetFeed: function(e) { if (UI && UI.resetFeed) UI.resetFeed(e); },
        _renderDisabledState: UI.renderDisabledState
    };

    window.Presenter = Presenter;
    window.HBSPresenter = Presenter;

    if (EVENTS && typeof EVENTS.registerSSEHandlers === 'function') {
        EVENTS.registerSSEHandlers({
            presenter: Presenter,
            isNetSearch: _isNetSearch,
            isPopoutWindow: _isPopoutWindow,
            notify: _notify,
        });
    }

    // ── On Load ──────────────────────────────────────────────────────
    function _onReady() {
        if (!_isPopoutWindow()) _initOverlay();
        _initEmbedded();

        try { sessionStorage.removeItem('hecos_presenter_booted'); } catch (e) {}

        const isNetSearchVal = _isNetSearch();
        const isPopoutVal = _isPopoutWindow();
        const targetSid = isNetSearchVal
            ? 'global'
            : ((isPopoutVal && window.HECOS_PRESENTER_WINDOW_CHAT_ID) || localStorage.getItem('hecos_active_session_id') || 'global');

        if (EVENTS) {
            EVENTS.initDetachBindings({
                presenter: Presenter,
                isNetSearchVal,
                isPopoutVal,
                targetSid,
                isPopoutWindow: _isPopoutWindow,
                saveFeed: _saveCurrentSessionFeed,
                notify: _notify,
                updatePlaybookStatus: _updatePlaybookStatus,
            });
        }

        if (!isPopoutVal) {
            const storageKey = isNetSearchVal ? 'hecos_netsearch_presenter_collapsed' : 'hecos_chat_presenter_collapsed';
            const storedCollapsed = localStorage.getItem(storageKey);
            const isSavedCollapsed = storedCollapsed !== null ? (storedCollapsed === 'true') : (window.innerWidth <= 768);
            const embInit = UI.getEmbedded();
            if (embInit && STATE.detachMode === 'docked') {
                embInit.classList.toggle('collapsed', isSavedCollapsed);
                if (UI && typeof UI.updateCollapseUI === 'function') UI.updateCollapseUI(isSavedCollapsed);
            }
        }

        fetch('/api/ext/presenter/config')
            .then(res => res.json())
            .then(d => {
                if (d.ok && d.config && EVENTS) {
                    EVENTS.applyServerConfig(d.config, {
                        presenter: Presenter,
                        isNetSearch: isNetSearchVal,
                        isPopoutWin: isPopoutVal,
                        applyDisplayMode: true,
                        renderDisabled: true,
                    });
                }
            })
            .catch(err => console.error('[Presenter] Load config failed', err))
            .finally(() => {
                if (STATE.presenterEnabled && !STATE.appBooted) {
                    Presenter.loadSessionFeed(targetSid, false);
                    STATE.appBooted = true;
                }
                if (UI && typeof UI.applyFilters === 'function') UI.applyFilters();
            });

        setTimeout(() => { if (STATE.presenterEnabled) _updatePlaybookStatus(false); }, 800);

        if (!isPopoutVal && !isNetSearchVal) {
            setTimeout(() => {
                if (!STATE.presenterEnabled) return;
                fetch('/api/ext/presenter/tip-of-day', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ check_due: true, session_id: targetSid }),
                }).catch(() => {});
            }, 9000);
        }

        setTimeout(() => {
            if (window.HBSPresenterStats && typeof window.HBSPresenterStats.syncFromDOM === 'function') {
                window.HBSPresenterStats.syncFromDOM();
            } else if (window.HBSPresenterStatsUI && typeof window.HBSPresenterStatsUI.render === 'function') {
                window.HBSPresenterStatsUI.render();
            }
        }, 500);

        if (EVENTS) {
            EVENTS.bindWindowAndBusListeners({
                isPopoutVal,
                notify: _notify,
                updatePlaybookStatus: _updatePlaybookStatus,
            });
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', _onReady);
    } else {
        _onReady();
    }
})();
