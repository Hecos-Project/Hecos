/**
 * Hecos Presenter — Full Featured Extension JS (Core Module)
 * ─────────────────────────────────────────────────────────────────────
 * Unified notification system: toast, briefing, live commentary, feed.
 * Container (#hbs-presenter-embedded) lives in chat.html outside chat-area
 * so it survives SPA navigation.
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

    // ── Core Show ────────────────────────────────────────────────────
    function _show(message, title, duration, type, timestamp, rawText, thinkText) {
        if (!STATE.presenterEnabled) return;

        let target;
        const isOverlay = !_isPopoutWindow() && STATE.displayMode === 'overlay' && STATE.detachMode === 'docked';
        if (isOverlay) {
            target = UI.getOverlay();
        } else {
            target = UI.getEmbedded();
        }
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

        // Append line instead of replacing
        if (msgEl) {
            const emptyNotice = msgEl.querySelector('.hbs-presenter-empty-search');
            if (emptyNotice) emptyNotice.remove();
            const modeNotice = msgEl.querySelector('.hbs-presenter-mode-notice');
            if (modeNotice && STATE.mode !== 'off') modeNotice.remove();

            const dateObj = timestamp ? new Date(timestamp) : new Date();
            const timeStr = dateObj.toLocaleTimeString([], {hour: '2-digit', minute:'2-digit', second:'2-digit', hour12: false});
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
            
            // Apply active mode, filters, and search
            const modeAllowed = typeof STATE.isAllowedByMode === 'function'
                ? STATE.isAllowedByMode(line.dataset.logType, STATE.mode)
                : (STATE.mode !== 'off');
            const hidden = STATE.presenterHiddenTypes.has(line.dataset.logType);
            const searchHidden = STATE.presenterSearchQuery && !line.textContent.toLowerCase().includes(STATE.presenterSearchQuery.toLowerCase());
            if (!modeAllowed || hidden || searchHidden) line.style.display = 'none';
            
            msgEl.appendChild(line);
            
            // Auto scroll to bottom
            msgEl.scrollTop = msgEl.scrollHeight;
            
            // Trim feed lines based on UI max settings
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

    // ── Session Feed Cache (Delegated to UI) ──────────────────────────
    function _saveCurrentSessionFeed(targetSid) {
        if (UI && UI.saveCurrentSessionFeed) UI.saveCurrentSessionFeed(targetSid);
    }

    function _restoreSessionFeed(sid) {
        return (UI && UI.restoreSessionFeed) ? UI.restoreSessionFeed(sid) : false;
    }

    // ── Feed ─────────────────────────────────────────────────────────
    function _addToFeed(entry) {
        STATE.feedHistory.push(entry);
        if (STATE.feedHistory.length > STATE.MAX_FEED) STATE.feedHistory.shift();
    }

    // ── UNIFIED NOTIFICATION API ─────────────────────────────────────
    function _notify(opts) {
        if (!STATE.presenterEnabled) return;
        const type     = opts.type || 'system_info';
        const rawText  = opts.text || '';
        const title    = opts.title || 'Presenter';
        const duration = opts.duration !== undefined ? opts.duration : 6000;
        const persist  = opts.persist !== undefined ? opts.persist : true;
        const entryId  = opts.entryId || null;

        // Deduplicate entries by entryId (prevents SSE + BroadcastChannel duplicates)
        if (entryId && STATE.seenEntryIds) {
            if (STATE.seenEntryIds.has(entryId)) return;
            STATE.seenEntryIds.add(entryId);
            if (STATE.seenEntryIds.size > 300) {
                const first = STATE.seenEntryIds.values().next().value;
                STATE.seenEntryIds.delete(first);
            }
        }

        // Enforce active mode ('off' | 'notifications' | 'comments' | 'both')
        if (!opts.bypassMode && typeof STATE.isAllowedByMode === 'function') {
            if (!STATE.isAllowedByMode(type, STATE.mode)) {
                return;
            }
        }

        // Forward non-SSE frontend notifications to pop-out window when detached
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

        let thinkText = null;
        let displayHtml = rawText;
        
        // Update stats counters
        if (window.HBSPresenterStats) {
            window.HBSPresenterStats.increment(type);
        }
        
        // Extract <think> tag if present
        const thinkMatch = displayHtml.match(/<think>([\s\S]*?)<\/think>/i);
        if (thinkMatch) {
            thinkText = thinkMatch[1].trim();
            displayHtml = displayHtml.replace(/<think>[\s\S]*?<\/think>/gi, '').trim();
        } else if (displayHtml.includes('</think>')) {
            // Bare </think> tag
            const parts = displayHtml.split('</think>');
            thinkText = parts[0].trim();
            displayHtml = parts.slice(1).join('').trim();
        } else if (displayHtml.includes('<think>')) {
            // Unclosed <think> tag
            const parts = displayHtml.split('<think>');
            thinkText = parts.slice(1).join('').trim();
            displayHtml = parts[0].trim();
        }

        const timestamp = opts.timestamp || new Date().toISOString();
        const formatted = UI.formatMessage(type, displayHtml, thinkText);
        _show(formatted, title, duration, type, timestamp, displayHtml, thinkText);

        if (persist) {
            // Keep the original text with tags for the feed history
            _addToFeed({ timestamp, type, text: rawText, title });
        }
    }

    // ── System Briefing ──────────────────────────────────────────────
    async function _briefing() {
        if (window._briefingInProgress) return;
        if (STATE.mode !== 'notifications' && STATE.mode !== 'both') return;
        window._briefingInProgress = true;
        try {
            const res = await fetch('/api/ext/presenter/briefing');
            const data = await res.json();
            if (data.ok && data.items && data.items.length > 0) {
                let delay = 0;
                for (const item of data.items) {
                    setTimeout(() => {
                        _notify({
                            type: item.type || 'system_info',
                            text: item.text,
                            title: 'System Briefing',
                            duration: 0,
                            persist: false
                        });
                    }, delay);
                    delay += 600;
                }
                _updatePlaybookStatus(false);
            }
        } catch (e) {
            console.warn('[Presenter] Briefing fetch failed:', e);
        } finally {
            setTimeout(() => { window._briefingInProgress = false; }, 3000);
        }
    }

    // ── Playbook Status & Header Pill ─────────────────────────────────
    async function _updatePlaybookStatus(notify = false) {
        try {
            const emb = UI.getEmbedded();
            if (emb && (emb.classList.contains('netsearch-presenter-embedded') || emb.closest('.search-copilot') || (window.location && window.location.pathname.includes('/netsearch')))) {
                const pill = emb.querySelector('#hbs-presenter-playbook-pill');
                if (pill) pill.style.display = 'none';
                return;
            }
            const chatId = (window.chatHistoryState && window.chatHistoryState.activeSessionId) ||
                           localStorage.getItem('hecos_active_session_id') ||
                           (window.privacy_manager && typeof window.privacy_manager.get_session_id === 'function' ? window.privacy_manager.get_session_id() : 'default') ||
                           'default';
            const res = await fetch(`/api/ext/presenter/playbook_status?chat_id=${encodeURIComponent(chatId)}`);
            const data = await res.json();
            if (data.ok) {
                if (UI.renderPlaybookPill) {
                    UI.renderPlaybookPill(data);
                }
                
                if (notify) {
                    if (data.has_active && data.active_playbook) {
                        const pb = data.active_playbook;
                        const tabList = (pb.tabs || [])
                            .filter(t => t.enabled !== false)
                            .map(t => `${t.name} [${(t.target || 'presenter').toUpperCase()}]`)
                            .join('  •  ');
                        
                        _notify({
                            type: 'system_status',
                            text: `📖 Playbook active: <strong>${pb.name}</strong> (${pb.mode.toUpperCase()}) — ${pb.enabled_tabs}/${pb.total_tabs} tabs enabled`,
                            title: 'Presenter',
                            duration: 7000,
                            persist: true
                        });
                        const sim = data.simulation || {};
                        function _getRoleStr(val, fallback) {
                            if (typeof val === 'string' && val.trim()) return val.trim();
                            if (val && typeof val === 'object') {
                                if (typeof val.role === 'string' && val.role.trim()) return val.role.trim();
                                if (typeof val.name === 'string' && val.name.trim()) return val.name.trim();
                            }
                            return fallback;
                        }
                        const effUser = _getRoleStr(sim.user_role, _getRoleStr(pb.effective_user_role, _getRoleStr((pb.mission || {}).user_role, 'User')));
                        const effChat = _getRoleStr(sim.chat_role, _getRoleStr(pb.effective_chat_role, _getRoleStr((pb.mission || {}).chat_role, 'Chat AI')));
                        const isSwapped = !!sim.swapped;
                        _notify({
                            type: 'system_info',
                            text: `🎭 Simulation Roles: <strong>You:</strong> ${effUser} • <strong>Chat AI:</strong> ${effChat}${isSwapped ? ' <em>(⇄ Swapped)</em>' : ''}`,
                            title: 'Presenter',
                            duration: 7000,
                            persist: true
                        });
                        if (tabList) {
                            _notify({
                                type: 'system_info',
                                text: `🎯 Playbook Targets: ${tabList}`,
                                title: 'Presenter',
                                duration: 7000,
                                persist: true
                            });
                        }
                    } else if (data.installed) {
                        _notify({
                            type: 'system_info',
                            text: `📖 Playbooks inactive: all playbooks disabled.`,
                            title: 'Presenter',
                            duration: 5000,
                            persist: true
                        });
                    }
                }
            }
        } catch (e) {
            console.debug('[Presenter] Playbook status check error:', e);
        }
    }

    // ── Init overlay container ───────────────────────────────────────
    function _initOverlay() {
        if (document.getElementById('hbs-presenter-overlay')) return;
        const el = document.createElement('div');
        el.id = 'hbs-presenter-overlay';
        document.body.appendChild(el);
        UI.ensureBuilt(el);
    }

    // ── Init embedded container ──────────────────────────────────────
    function _initEmbedded() {
        const el = UI.getEmbedded();
        if (el) {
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
            // Flush any counts that were already in memory before DOM was built
            if (window.HBSPresenterStatsUI && typeof window.HBSPresenterStatsUI.render === 'function') {
                window.HBSPresenterStatsUI.render();
            }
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
                    height: cb.checked ? bodyEl.offsetHeight : ""
                };
                localStorage.setItem('hecos_presenter_ui_state', JSON.stringify(state));
            }
        },
        
        trimFeed: function() {
            const emb = UI.getEmbedded();
            if (!emb) return;
            const msgEl = emb.querySelector('.hbs-presenter-body');
            if (!msgEl) return;
            
            // Hard limit physical DOM nodes to MAX_FEED to prevent DOM bloat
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

        // Legacy
        show: function(message, title, duration) {
            _show(message, title || 'Presenter', duration || 6000, null);
        },

        hide: _hide,

        setEnabled: function(enabled) {
            const isEnabled = Boolean(enabled);
            const prevEnabled = STATE.presenterEnabled;
            STATE.presenterEnabled = isEnabled;
            window._presenterEnabled = isEnabled; // expose for toolbar check

            const tbBtn = document.getElementById('btn-toolbar-presenter');
            if (tbBtn) {
                tbBtn.style.display = isEnabled ? '' : 'none';
            }

            const emb = UI.getEmbedded();
            if (emb) {
                emb.dataset.moduleEnabled = isEnabled ? '1' : '0';
            }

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
            const isNetSearch = _isNetSearch();
            const storageKey = isNetSearch ? 'hecos_netsearch_presenter_collapsed' : 'hecos_chat_presenter_collapsed';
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
            if (e) {
                e.preventDefault();
                e.stopPropagation();
            }
            if (!STATE.presenterEnabled) return;
            if (_isPopoutWindow()) return;
            // Mutual exclusion: if Presenter is extracted in a pop-out window, focus it (or dock if closed)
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
            if (e) {
                e.preventDefault();
                e.stopPropagation();
            }
            if (_isPopoutWindow()) return;
            const emb = UI.getEmbedded();
            if (!emb) return;
            if (!emb.classList.contains('active')) {
                emb.classList.add('active');
            }
            const isNetSearch = _isNetSearch();
            const storageKey = isNetSearch ? 'hecos_netsearch_presenter_collapsed' : 'hecos_chat_presenter_collapsed';
            const nextCollapsed = !emb.classList.contains('collapsed');
            emb.classList.toggle('collapsed', nextCollapsed);
            localStorage.setItem(storageKey, nextCollapsed ? 'true' : 'false');
            if (UI && typeof UI.updateCollapseUI === 'function') {
                UI.updateCollapseUI(nextCollapsed);
            }
            if (window.HBSPresenterDetach && STATE.detachMode === 'floating') {
                window.HBSPresenterDetach.syncCollapsedInFloating(nextCollapsed);
            }
        },

        setMode: function(mode, opts = {}) {
            if (opts && opts.event) {
                opts.event.preventDefault();
                opts.event.stopPropagation();
            }
            if (!STATE.presenterEnabled) return;
            const validMode = ['off', 'notifications', 'comments', 'both'].includes(mode) ? mode : 'notifications';
            const ctx = _isNetSearch() ? 'netsearch' : 'chat';
            STATE.mode = validMode;
            STATE.contextActive = validMode !== 'off';
            if (validMode !== 'off') {
                STATE.lastActiveMode = validMode;
                try { localStorage.setItem('hecos_presenter_last_active_mode_' + ctx, validMode); } catch (_) {}
            }

            if (UI && typeof UI.updateModeUI === 'function') {
                UI.updateModeUI(validMode);
            }
            if (UI && typeof UI.applyFilters === 'function') {
                UI.applyFilters();
            }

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

        getMode: function() {
            return STATE.mode || 'notifications';
        },

        setFeedStyle: function(style, opts = {}) {
            if (opts && opts.event) {
                opts.event.preventDefault();
                opts.event.stopPropagation();
            }
            const validStyle = (style === 'cards') ? 'cards' : 'console';
            STATE.feedStyle = validStyle;
            try { localStorage.setItem('hecos_presenter_feed_style', validStyle); } catch (_) {}

            if (UI && typeof UI.updateFeedStyleUI === 'function') {
                UI.updateFeedStyleUI(validStyle);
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

        getFeedStyle: function() {
            return STATE.feedStyle || 'console';
        },

        togglePower: function(e) {
            if (e) {
                e.preventDefault();
                e.stopPropagation();
            }
            if (!STATE.presenterEnabled) return;
            const ctx = _isNetSearch() ? 'netsearch' : 'chat';
            let savedLast = STATE.lastActiveMode;
            if (!savedLast || savedLast === 'off') {
                try { savedLast = localStorage.getItem('hecos_presenter_last_active_mode_' + ctx); } catch (_) {}
            }
            const resumeMode = ['notifications', 'comments', 'both'].includes(savedLast) ? savedLast : 'notifications';
            const nextMode = (STATE.mode === 'off') ? resumeMode : 'off';
            Presenter.setMode(nextMode);
        },

        setContextEnabled: function(active) {
            Presenter.setMode(active ? 'both' : 'off');
        },

        toggleFloating: function(e) {
            if (e) {
                e.preventDefault();
                e.stopPropagation();
            }
            if (!STATE.presenterEnabled) return;
            if (!window.HBSPresenterDetach || _isPopoutWindow() || _isNetSearch()) return;
            if (STATE.detachMode === 'floating') {
                window.HBSPresenterDetach.dockBack();
            } else {
                window.HBSPresenterDetach.setFloating();
            }
        },

        detachFloating: function(e) {
            if (e) {
                e.preventDefault();
                e.stopPropagation();
            }
            if (!STATE.presenterEnabled) return;
            if (window.HBSPresenterDetach) window.HBSPresenterDetach.setFloating();
        },

        detachPopout: function(e) {
            if (e) {
                e.preventDefault();
                e.stopPropagation();
            }
            if (!STATE.presenterEnabled) return;
            if (window.HBSPresenterDetach) window.HBSPresenterDetach.openPopout();
        },

        dockToChat: function(e) {
            if (e) {
                e.preventDefault();
                e.stopPropagation();
            }
            if (window.HBSPresenterDetach) window.HBSPresenterDetach.dockBack();
        },

        getDetachMode: function() {
            return window.HBSPresenterDetach ? window.HBSPresenterDetach.getMode() : 'docked';
        },

        clear: function(opts = {}) {
            STATE.feedHistory.length = 0;
            const emb = UI.getEmbedded();
            if (emb) {
                const msgEl = emb.querySelector('.hbs-presenter-body');
                if (msgEl) msgEl.innerHTML = '';
            }
            if (window.HBSPresenterStats) {
                window.HBSPresenterStats.clear();
            }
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
                const p = panel || document.getElementById('hbs-presenter-advanced');
                const b = btn || document.getElementById('hbs-presenter-advanced-toggle');
                UI.toggleAdvanced(p, b);
            }
        },

        toggleFilter: function(type, btn) {
            if (UI && UI.toggleFilter) UI.toggleFilter(type, btn);
        },

        resetFilters: function() {
            if (UI && UI.resetFilters) UI.resetFilters();
        },

        toggleAllFilters: function(btn) {
            if (UI && UI.toggleAllFilters) UI.toggleAllFilters(btn);
        },

        setSearch: function(query) {
            if (UI && UI.setSearch) UI.setSearch(query);
        },

        briefing: _briefing,
        getFeed: function() { return [...STATE.feedHistory]; },
        updatePlaybookStatus: _updatePlaybookStatus,
        logShortcuts: function() {
            if (window.HKS_ACTIONS && window.HKS_BINDINGS) {
                const _prettyCombo = (raw) => {
                    return String(raw || '')
                        .split('+')
                        .map((part) => {
                            const p = part.trim();
                            const low = p.toLowerCase();
                            if (low === 'ctrl') return 'Ctrl';
                            if (low === 'shift') return 'Shift';
                            if (low === 'alt') return 'Alt';
                            if (low === 'meta' || low === 'cmd') return 'Cmd';
                            if (low === 'escape' || low === 'esc') return 'Esc';
                            if (low === 'space') return 'Space';
                            if (low === 'enter') return 'Enter';
                            if (low === 'tab') return 'Tab';
                            if (low === 'home') return 'Home';
                            if (/^f\d{1,2}$/i.test(p)) return p.toUpperCase();
                            return p.length === 1 ? p.toUpperCase() : p;
                        })
                        .join('+');
                };
                const _esc = (s) => String(s || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
                const items = [];
                for (const action of window.HKS_ACTIONS.getAll()) {
                    const combo = window.HKS_BINDINGS.get(action.id);
                    if (combo) {
                        items.push(
                            `<span class="pf-shortcut-item"><kbd class="pf-kbd">${_esc(_prettyCombo(combo))}</kbd><span class="pf-shortcut-lbl">${_esc(action.label)}</span></span>`
                        );
                    }
                }
                if (items.length > 0) {
                    _notify({
                        type: 'tip',
                        text: `<span class="pf-key">Shortcuts:</span><span class="pf-shortcuts-list">${items.join('')}</span>`,
                        title: 'Presenter',
                        duration: 0,
                        persist: false
                    });
                }
            }
        },

        loadSessionFeed: function(sessionId, isNewSession = false) {
            if (UI && UI.loadSessionFeed) {
                UI.loadSessionFeed(sessionId, isNewSession);
            }
            if (!_isPopoutWindow() && _isDetachedPopoutInChat() && window.HBSPresenterDetach) {
                window.HBSPresenterDetach.broadcastSessionChanged(sessionId, isNewSession);
            }
        },

        resetFeed: function(e) {
            if (UI && UI.resetFeed) {
                UI.resetFeed(e);
            }
        },
        _renderDisabledState: UI.renderDisabledState
    };

    window.Presenter = Presenter;
    window.HBSPresenter = Presenter; // Legacy alias

    // ── SSE Handler ──────────────────────────────────────────────────
    // SSE format from state_manager: {"type":"presenter_feed", "entry_id":..., "timestamp":..., "event_name":..., "session_id":..., "text":...}
    window._hecosSSEHandlers = window._hecosSSEHandlers || {};
    window._hecosSSEHandlers["presenter_feed"] = function(ev) {
        const text = ev.text || (ev.data && ev.data.text);
        const eventType = ev.event_name || ev.type || 'system_info';
        const evSessionId = ev.session_id || null;
        const entryId = ev.entry_id || (ev.data && ev.data.entry_id) || null;

        const isNetSearch = _isNetSearch();
        if (isNetSearch) {
            const isSearch = eventType.startsWith('search_') || (text && text.includes('[NetSearch]'));
            if (!isSearch) {
                return; // Ignore non-search events in NetSearch sidebar
            }
        }

        if (eventType === 'new_chat') {
            const sid = evSessionId || localStorage.getItem('hecos_active_session_id');
            if (sid && !(STATE.sessionBooted && STATE.sessionBooted[sid])) {
                Presenter.loadSessionFeed(sid, true);
            }
            if (!text) return;
        }

        // Only render events that belong to the currently active session
        // (or global / system-level events with no session_id)
        const activeSid = STATE.currentSessionId || localStorage.getItem('hecos_active_session_id');
        if (evSessionId && activeSid && evSessionId !== 'global' && evSessionId !== activeSid) {
            // Buffer to background session cache if present
            if (STATE.sessionFeeds && STATE.sessionFeeds[evSessionId] && text) {
                try {
                    const effType = eventType === 'presenter_feed' ? 'system_info' : eventType;
                    const dateObj = new Date();
                    const timeStr = dateObj.toLocaleTimeString([], {hour: '2-digit', minute:'2-digit', second:'2-digit', hour12: false});
                    const lineEl = typeof UI.buildFeedLine === 'function'
                        ? UI.buildFeedLine(effType, text, null, timeStr)
                        : null;
                    const lineHtml = lineEl
                        ? lineEl.outerHTML
                        : `<div class="hbs-presenter-line" data-log-type="${effType}"><span class="pf-row-time">[${timeStr}]</span> ${UI.formatMessage(effType, text, null)}</div>`;
                    STATE.sessionFeeds[evSessionId].html = (STATE.sessionFeeds[evSessionId].html || '') + lineHtml;
                    if (Array.isArray(STATE.sessionFeeds[evSessionId].history)) {
                        STATE.sessionFeeds[evSessionId].history.push({ timestamp: new Date().toISOString(), type: eventType, text: text, title: 'Presenter' });
                    }
                } catch(e) {}
            }
            return; // belongs to a different session — skip rendering to active DOM
        }

        if (text) {
            _notify({
                type: eventType === 'presenter_feed' ? 'system_info' : eventType,
                text: text,
                title: 'Presenter',
                duration: 8000,
                persist: false, // already persisted on backend
                fromSSE: true,
                entryId: entryId,
                timestamp: ev.timestamp || undefined
            });
        }
    };

    window._hecosSSEHandlers["presenter_config_updated"] = function(ev) {
        const cfg = ev && (ev.config || (ev.data && ev.data.config));
        if (!cfg) return;
        const isNetSearch = _isNetSearch();
        Presenter.setEnabled(cfg.enabled !== false);
        const resolvedMode = STATE.resolveModeFromConfig(cfg, isNetSearch);
        STATE.mode = resolvedMode;
        STATE.contextActive = resolvedMode !== 'off';
        if (resolvedMode !== 'off') STATE.lastActiveMode = resolvedMode;
        if (cfg.feed_style === 'console' || cfg.feed_style === 'cards') {
            STATE.feedStyle = cfg.feed_style;
            try { localStorage.setItem('hecos_presenter_feed_style', cfg.feed_style); } catch (_) {}
            if (UI && typeof UI.updateFeedStyleUI === 'function') UI.updateFeedStyleUI(cfg.feed_style);
        }
        if (UI && typeof UI.updateModeUI === 'function') UI.updateModeUI(resolvedMode);
        if (UI && typeof UI.applyFilters === 'function') UI.applyFilters();
    };

    // ── Snapshot helpers for Pop-out ↔ Chat handoff ──────────────────
    function _captureSnapshot() {
        const emb = UI.getEmbedded();
        const msgEl = emb ? emb.querySelector('.hbs-presenter-body') : null;
        return {
            sessionId: STATE.currentSessionId || localStorage.getItem('hecos_active_session_id') || 'global',
            mode: STATE.mode,
            enabled: STATE.presenterEnabled,
            html: msgEl ? msgEl.innerHTML : '',
            history: [...STATE.feedHistory],
        };
    }

    function _applySnapshot(snap, opts = {}) {
        if (!snap) return;
        if (snap.mode) {
            STATE.mode = snap.mode;
            STATE.contextActive = snap.mode !== 'off';
            if (UI && typeof UI.updateModeUI === 'function') UI.updateModeUI(snap.mode);
        }
        if (snap.sessionId) {
            STATE.currentSessionId = snap.sessionId;
            STATE.sessionBooted = STATE.sessionBooted || {};
            STATE.sessionBooted[snap.sessionId] = true;
        }
        const emb = UI.getEmbedded();
        const msgEl = emb ? emb.querySelector('.hbs-presenter-body') : null;
        const isV2Html = typeof snap.html === 'string' && (snap.html.includes('pf-row-main') || !snap.html.includes('hbs-presenter-line'));
        if (msgEl && isV2Html && snap.html.trim().length > 0) {
            const curLines = msgEl.querySelectorAll('.hbs-presenter-line').length;
            const shouldAdopt = opts.fromPopoutClose ||
                curLines === 0 ||
                (_isPopoutWindow() && !STATE._popoutSnapshotApplied);
            if (shouldAdopt) {
                if (_isPopoutWindow()) STATE._popoutSnapshotApplied = true;
                msgEl.innerHTML = snap.html;
                STATE.feedHistory = Array.isArray(snap.history) ? [...snap.history] : [];
                msgEl.scrollTop = msgEl.scrollHeight;
                if (window.HBSPresenterStats && typeof window.HBSPresenterStats.syncFromDOM === 'function') {
                    window.HBSPresenterStats.syncFromDOM();
                }
                _saveCurrentSessionFeed();
            }
        }
        if (UI && typeof UI.applyFilters === 'function') UI.applyFilters();
    }

    // ── On Load ──────────────────────────────────────────────────────
    function _onReady() {
        if (!_isPopoutWindow()) {
            _initOverlay();
        }
        _initEmbedded();

        // Clear legacy flag
        try { sessionStorage.removeItem('hecos_presenter_booted'); } catch(e) {}

        const isNetSearch = _isNetSearch();
        const isPopoutWin = _isPopoutWindow();

        const targetSid = isNetSearch
            ? 'global'
            : ((isPopoutWin && window.HECOS_PRESENTER_WINDOW_CHAT_ID) || localStorage.getItem('hecos_active_session_id') || 'global');

        // Initialize Detach / Pop-out & Module-Manager sync BEFORE loading feed so mutual exclusion applies immediately
        if (window.HBSPresenterDetach) {
            window.HBSPresenterDetach.init({
                onRequestSnapshot: _captureSnapshot,
                onReceiveSnapshot: _applySnapshot,
                onFrontendNotify: function(opts, sessionId) {
                    if (sessionId && STATE.currentSessionId && sessionId !== 'global' && sessionId !== STATE.currentSessionId) {
                        return;
                    }
                    _notify({ ...opts, fromSync: true });
                },
                onSessionChanged: function(sessionId, isNewSession) {
                    if (UI && UI.loadSessionFeed) {
                        UI.loadSessionFeed(sessionId, isNewSession);
                    }
                },
                onModeSynced: function(context, mode) {
                    const myCtx = isNetSearch ? 'netsearch' : 'chat';
                    if (context && context !== myCtx) return;
                    Presenter.setMode(mode, { syncBackend: false, broadcast: false });
                },
                onStyleSynced: function(feedStyle) {
                    Presenter.setFeedStyle(feedStyle, { syncBackend: false, broadcast: false });
                },
                onRemoteClear: function() {
                    Presenter.clear({ skipBroadcast: true });
                },
                onPlaybookChanged: function() {
                    _updatePlaybookStatus(true);
                },
                onModuleEnabledChanged: function(enabled) {
                    Presenter.setEnabled(enabled);
                    if (enabled && !isPopoutWin) {
                        fetch('/api/ext/presenter/config')
                            .then(res => res.json())
                            .then(d => {
                                if (d && d.ok && d.config) {
                                    const resolvedMode = STATE.resolveModeFromConfig(d.config, isNetSearch);
                                    STATE.mode = resolvedMode;
                                    STATE.contextActive = resolvedMode !== 'off';
                                    if (resolvedMode !== 'off') STATE.lastActiveMode = resolvedMode;
                                    Presenter.setEnabled(d.config.enabled !== false);
                                    if (!isNetSearch) Presenter.setDisplayMode(d.config.panel_default);
                                    if (d.config.feed_style === 'console' || d.config.feed_style === 'cards') {
                                        STATE.feedStyle = d.config.feed_style;
                                        try { localStorage.setItem('hecos_presenter_feed_style', d.config.feed_style); } catch (_) {}
                                        if (UI && typeof UI.updateFeedStyleUI === 'function') UI.updateFeedStyleUI(d.config.feed_style);
                                    }
                                    if (UI && typeof UI.updateModeUI === 'function') UI.updateModeUI(resolvedMode);
                                    if (!STATE.appBooted && d.config.enabled !== false) {
                                        Presenter.loadSessionFeed(targetSid, false);
                                        STATE.appBooted = true;
                                    }
                                    if (UI && typeof UI.applyFilters === 'function') UI.applyFilters();
                                }
                            })
                            .catch(() => {});
                    }
                },
            });
        }

        if (!isPopoutWin) {
            const storageKey = isNetSearch ? 'hecos_netsearch_presenter_collapsed' : 'hecos_chat_presenter_collapsed';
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
                if (d.ok && d.config) {
                    const resolvedMode = STATE.resolveModeFromConfig(d.config, isNetSearch);
                    STATE.mode = resolvedMode;
                    STATE.contextActive = resolvedMode !== 'off';
                    if (resolvedMode !== 'off') STATE.lastActiveMode = resolvedMode;

                    Presenter.setEnabled(d.config.enabled !== false);
                    if (!isNetSearch && !isPopoutWin) {
                        Presenter.setDisplayMode(d.config.panel_default);
                    }
                    if (d.config.feed_style === 'console' || d.config.feed_style === 'cards') {
                        STATE.feedStyle = d.config.feed_style;
                        try { localStorage.setItem('hecos_presenter_feed_style', d.config.feed_style); } catch (_) {}
                        if (UI && typeof UI.updateFeedStyleUI === 'function') UI.updateFeedStyleUI(d.config.feed_style);
                    }
                    if (UI && typeof UI.updateModeUI === 'function') {
                        UI.updateModeUI(resolvedMode);
                    }

                    if (d.config.enabled === false) {
                        UI.renderDisabledState();
                    }
                }
            })
            .catch(err => console.error("[Presenter] Load config failed", err))
            .finally(() => {
                if (STATE.presenterEnabled && !STATE.appBooted) {
                    Presenter.loadSessionFeed(targetSid, false);
                    STATE.appBooted = true;
                }
                if (UI && typeof UI.applyFilters === 'function') {
                    UI.applyFilters();
                }
            });

        // Active Playbook Pill & Status Integration
        setTimeout(() => { if (STATE.presenterEnabled) _updatePlaybookStatus(false); }, 800);

        // Ensure Notification Stats are synced and rendered
        setTimeout(() => {
            if (window.HBSPresenterStats && typeof window.HBSPresenterStats.syncFromDOM === 'function') {
                window.HBSPresenterStats.syncFromDOM();
            } else if (window.HBSPresenterStatsUI && typeof window.HBSPresenterStatsUI.render === 'function') {
                window.HBSPresenterStatsUI.render();
            }
        }, 500);

        // Listen for storage events (sync when Playbooks are toggled/edited in another tab)
        window.addEventListener('storage', (e) => {
            if (e.key === 'hecos_playbook_last_update') {
                _updatePlaybookStatus(true);
            }
        });

        // Listen for internal custom event in the same window
        window.addEventListener('hecos:playbook:change', () => {
            _updatePlaybookStatus(true);
            if (window.HBSPresenterDetach) window.HBSPresenterDetach.broadcastPlaybookChanged();
        });

        // Refresh pill when window regains focus
        window.addEventListener('focus', () => {
            _updatePlaybookStatus(false);
        });

        // Listen for Unified Toast events
        if (!isPopoutWin) {
            if (window.hecos && window.hecos.core && window.hecos.core.events && window.hecos.core.events.bus) {
                window.hecos.core.events.bus.addEventListener('hecos:system:toast', (e) => {
                    if (e.detail && e.detail.message) {
                        _notify({
                            type: 'system_info',
                            text: e.detail.message,
                            title: 'Presenter',
                            duration: 0,
                            persist: true
                        });
                    }
                });
            } else {
                // Fallback: poll until bus is ready, then attach
                const _busInterval = setInterval(() => {
                    if (window.hecos && window.hecos.core && window.hecos.core.events && window.hecos.core.events.bus) {
                        clearInterval(_busInterval);
                        window.hecos.core.events.bus.addEventListener('hecos:system:toast', (e) => {
                            if (e.detail && e.detail.message) {
                                _notify({
                                    type: 'system_info',
                                    text: e.detail.message,
                                    title: 'Presenter',
                                    duration: 0,
                                    persist: true
                                });
                            }
                        });
                    }
                }, 500);
            }
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', _onReady);
    } else {
        _onReady();
    }

})();
