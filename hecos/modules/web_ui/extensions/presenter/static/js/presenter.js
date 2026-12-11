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

    function _extractThinkTags(raw) {
        let thinkText = null;
        let displayHtml = raw || '';
        const thinkMatch = displayHtml.match(/<think>([\s\S]*?)<\/think>/i);
        if (thinkMatch) {
            thinkText = thinkMatch[1].trim();
            displayHtml = displayHtml.replace(/<think>[\s\S]*?<\/think>/gi, '').trim();
        } else if (displayHtml.includes('</think>')) {
            const parts = displayHtml.split('</think>');
            thinkText = parts[0].trim();
            displayHtml = parts.slice(1).join('').trim();
        } else if (displayHtml.includes('<think>')) {
            const parts = displayHtml.split('<think>');
            thinkText = parts.slice(1).join('').trim();
            displayHtml = parts[0].trim();
        }
        return { thinkText, displayHtml };
    }

    // ── Core Show ────────────────────────────────────────────────────
    function _show(message, title, duration, type, timestamp, rawText, thinkText) {
        if (!STATE.presenterEnabled) return;

        const isOverlay = !_isPopoutWindow() && STATE.displayMode === 'overlay' && STATE.detachMode === 'docked';
        const target = isOverlay ? UI.getOverlay() : UI.getEmbedded();
        if (!target) return;

        UI.ensureBuilt(target);

        const isHiddenForPopout = !_isPopoutWindow() && (
            target.classList.contains('hbs-presenter-popout-hidden') ||
            STATE.detachMode === 'popout'
        );

        const msgEl = target.querySelector('.hbs-presenter-body');
        const titleEl = target.querySelector('.hbs-presenter-title');
        const avatarEl = target.querySelector('.hbs-presenter-avatar i');

        if (titleEl) titleEl.innerText = title || 'Presenter';
        if (avatarEl && type) {
            const m = UI.resolveMeta(type);
            avatarEl.className = m.icon;
            avatarEl.closest('.hbs-presenter-avatar').style.background = `linear-gradient(135deg, ${m.color}99, ${m.color}55)`;
            avatarEl.closest('.hbs-presenter-avatar').title = m.tooltip || type;
        }

        if (msgEl) {
            const emptyNotice = msgEl.querySelector('.hbs-presenter-empty-search');
            if (emptyNotice) emptyNotice.remove();
            const modeNotice = msgEl.querySelector('.hbs-presenter-mode-notice');
            if (modeNotice && STATE.mode !== 'off') modeNotice.remove();

            const dateObj = timestamp ? new Date(timestamp) : new Date();
            const timeStr = dateObj.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
            let line;
            if (!isOverlay && typeof UI.buildFeedLine === 'function' && rawText !== undefined) {
                line = UI.buildFeedLine(type || 'system_info', rawText, thinkText, timeStr);
            } else {
                line = document.createElement('div');
                line.className = 'hbs-presenter-line';
                line.dataset.logType = type || 'system_info';
                line.style.animation = 'presenterFadeIn 0.25s ease';
                line.innerHTML = `<span style="font-size: 10px; color: var(--muted); margin-right: 8px; opacity: 0.7;">[${timeStr}]</span> ${message}`;
            }

            const modeAllowed = typeof STATE.isAllowedByMode === 'function'
                ? STATE.isAllowedByMode(line.dataset.logType, STATE.mode)
                : (STATE.mode !== 'off');
            const hidden = STATE.presenterHiddenTypes.has(line.dataset.logType);
            const searchHidden = STATE.presenterSearchQuery && !line.textContent.toLowerCase().includes(STATE.presenterSearchQuery.toLowerCase());
            if (!modeAllowed || hidden || searchHidden) line.style.display = 'none';

            msgEl.appendChild(line);
            msgEl.scrollTop = msgEl.scrollHeight;

            if (window.Presenter.trimFeed) {
                window.Presenter.trimFeed();
            }
            _saveCurrentSessionFeed();
        }

        if (!isHiddenForPopout) {
            if (_isPopoutWindow() || STATE.detachMode === 'floating' || localStorage.getItem('hecos_presenter_active') !== 'false' || STATE.displayMode === 'overlay') {
                target.classList.add('active');
                if (!_isPopoutWindow() && STATE.displayMode !== 'overlay') {
                    localStorage.setItem('hecos_presenter_active', 'true');
                }
            }

            clearTimeout(STATE.hideTimeout);
            if (duration > 0 && !_isPopoutWindow() && STATE.displayMode === 'overlay' && STATE.detachMode === 'docked') {
                STATE.hideTimeout = setTimeout(() => _hide(), duration);
            }
        }
    }

    function _hide() {
        const overlay = UI.getOverlay();
        if (overlay) overlay.classList.remove('active');
    }

    function _saveCurrentSessionFeed(targetSid) {
        if (UI && UI.saveCurrentSessionFeed) UI.saveCurrentSessionFeed(targetSid);
    }

    function _addToFeed(entry) {
        STATE.feedHistory.push(entry);
        if (STATE.feedHistory.length > STATE.MAX_FEED) STATE.feedHistory.shift();
    }

    // ── UNIFIED NOTIFICATION API ─────────────────────────────────────
    function _notify(opts) {
        if (!STATE.presenterEnabled) return;
        const type = opts.type || 'system_info';
        const rawText = opts.text || '';
        const title = opts.title || 'Presenter';
        const duration = opts.duration !== undefined ? opts.duration : 6000;
        const persist = opts.persist !== undefined ? opts.persist : true;
        const entryId = opts.entryId || null;

        if (entryId && STATE.seenEntryIds) {
            if (STATE.seenEntryIds.has(entryId)) return;
            STATE.seenEntryIds.add(entryId);
            if (STATE.seenEntryIds.size > 300) {
                const first = STATE.seenEntryIds.values().next().value;
                STATE.seenEntryIds.delete(first);
            }
        }

        if (!opts.bypassMode && typeof STATE.isAllowedByMode === 'function') {
            if (!STATE.isAllowedByMode(type, STATE.mode)) return;
        }

        if (_isDetachedPopoutInChat() && !opts.fromSSE && !opts.fromSync && window.HBSPresenterDetach) {
            window.HBSPresenterDetach.forwardFrontendNotify({
                type,
                text: rawText,
                title,
                duration,
                persist,
                timestamp: opts.timestamp || new Date().toISOString(),
                entryId: entryId || ('fe_' + Date.now() + '_' + Math.random().toString(36).slice(2, 7)),
            }, STATE.currentSessionId);
        }

        if (window.HBSPresenterStats) {
            window.HBSPresenterStats.increment(type);
        }

        const { thinkText, displayHtml } = _extractThinkTags(rawText);
        const timestamp = opts.timestamp || new Date().toISOString();
        const formatted = UI.formatMessage(type, displayHtml, thinkText);
        _show(formatted, title, duration, type, timestamp, displayHtml, thinkText);

        if (persist) {
            _addToFeed({ timestamp, type, text: rawText, title });
        }
    }

    function _briefing() {
        if (PLAYBOOK && typeof PLAYBOOK.runBriefing === 'function') {
            return PLAYBOOK.runBriefing(_notify, () => _updatePlaybookStatus(false));
        }
    }

    function _updatePlaybookStatus(notify = false) {
        if (PLAYBOOK && typeof PLAYBOOK.updatePlaybookStatus === 'function') {
            return PLAYBOOK.updatePlaybookStatus(notify, _notify);
        }
    }

    function _initOverlay() {
        if (document.getElementById('hbs-presenter-overlay')) return;
        const el = document.createElement('div');
        el.id = 'hbs-presenter-overlay';
        document.body.appendChild(el);
        UI.ensureBuilt(el);
    }

    function _initEmbedded() {
        const el = UI.getEmbedded();
        if (!el) return;
        if (el.dataset.moduleEnabled === '0') {
            STATE.presenterEnabled = false;
            window._presenterEnabled = false;
            el.classList.remove('active');
            const tbBtn = document.getElementById('btn-toolbar-presenter');
            if (tbBtn) tbBtn.style.display = 'none';
            return;
        }
        UI.ensureBuilt(el);
        const isVisible = localStorage.getItem('hecos_presenter_active') !== 'false';
        el.classList.toggle('active', isVisible);
        if (localStorage.getItem('hecos_presenter_active') === null) {
            localStorage.setItem('hecos_presenter_active', 'true');
        }
        if (window.HBSPresenterStatsUI && typeof window.HBSPresenterStatsUI.render === 'function') {
            window.HBSPresenterStatsUI.render();
        }
    }

    // ── Public API ───────────────────────────────────────────────────
    const Presenter = {
        notify: _notify,

        saveUIState: function() {
            const emb = UI.getEmbedded();
            if (!emb) return;
            const cb = emb.querySelector('#hbs-presenter-remember-size');
            const linesInput = emb.querySelector('#hbs-presenter-max-lines');
            const bodyEl = emb.querySelector('.hbs-presenter-body');

            if (cb && linesInput && bodyEl) {
                const state = {
                    save: cb.checked,
                    lines: parseInt(linesInput.value) || 4,
                    height: cb.checked ? bodyEl.offsetHeight : ''
                };
                localStorage.setItem('hecos_presenter_ui_state', JSON.stringify(state));
            }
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
                this.saveUIState();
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
                const maxLines = linesInput ? (parseInt(linesInput.value) || 4) : 4;
                const rowPx = (STATE.feedStyle === 'cards') ? 60 : 30;
                bodyEl.style.height = (maxLines * rowPx + 12) + 'px';
                this.saveUIState();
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
