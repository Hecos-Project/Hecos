/**
 * Hecos Presenter — Feed Formatting, Session Cache, Filtering & Search Controls
 * presenter_ui_feed.js
 */
(function () {
    'use strict';

    const FEED_SCHEMA_VER = 'v2_dual';

    function _getEmbedded() {
        return document.getElementById('hbs-presenter-embedded');
    }

    function _resolveMeta(type) {
        const state = window.HBSPresenterState;
        return state.TYPE_META[type] || state.TYPE_META.default;
    }

    function escapeHtml(str) {
        if (!str) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    function formatMessage(type, text, thinkText) {
        const m = _resolveMeta(type);
        const sizeAttr = m.iconSize ? ` style="font-size:${m.iconSize}"` : '';
        const tooltipStr = m.tooltip ? ` title="${m.tooltip}"` : ` title="${type}"`;
        const fmt = window.HBSPresenterFormatter;

        let html = '';
        if (thinkText) {
            html += fmt
                ? fmt.buildReasoningHtml(thinkText)
                : `<div class="hbs-presenter-think-block">${escapeHtml(thinkText)}</div>`;
        }

        const bodyHtml = fmt
            ? fmt.formatContent(text, { accentColor: m.color, type })
            : text;

        html += `<span style="color:${m.color}; margin-right:6px;"${tooltipStr}><i class="${m.icon}"${sizeAttr}></i></span>${bodyHtml}`;
        return html;
    }

    function buildFeedLine(type, text, thinkText, timeStr) {
        const state = window.HBSPresenterState;
        const m = _resolveMeta(type);
        const isAI = typeof state.isCommentType === 'function' ? state.isCommentType(type) : false;
        const line = document.createElement('div');
        line.className = 'hbs-presenter-line' + (isAI ? ' is-ai' : '');
        line.dataset.logType = type || 'system_info';
        line.style.setProperty('--row-accent', m.color || '#6cb4ee');
        line.style.animation = 'presenterFadeIn 0.25s ease';

        if (window.HBSPresenterFormatter && typeof window.HBSPresenterFormatter.buildLineInnerHtml === 'function') {
            line.innerHTML = window.HBSPresenterFormatter.buildLineInnerHtml({
                type: type || 'system_info',
                rawText: text,
                thinkText: thinkText,
                timeStr: timeStr,
                meta: m,
                isAI: isAI,
            });
        } else {
            line.innerHTML = `<span class="pf-row-time">[${escapeHtml(timeStr)}]</span> ${formatMessage(type, text, thinkText)}`;
        }
        return line;
    }

    function applyFilters() {
        const state = window.HBSPresenterState;
        const emb = _getEmbedded();
        if (!emb) return;
        const msgEl = emb.querySelector('.hbs-presenter-body');
        const mode = state.mode || 'notifications';
        const lines = emb.querySelectorAll('.hbs-presenter-line');

        lines.forEach(line => {
            const logType = line.dataset.logType || 'system_info';
            const modeAllowed = typeof state.isAllowedByMode === 'function'
                ? state.isAllowedByMode(logType, mode)
                : (mode !== 'off');
            const typeHidden = state.presenterHiddenTypes.has(logType);
            const searchHidden = state.presenterSearchQuery && !line.textContent.toLowerCase().includes(state.presenterSearchQuery.toLowerCase());
            line.style.display = (!modeAllowed || typeHidden || searchHidden) ? 'none' : '';
        });

        if (msgEl) {
            const existingNotice = msgEl.querySelector('.hbs-presenter-mode-notice');
            if (mode === 'off') {
                if (!existingNotice) {
                    const notice = document.createElement('div');
                    notice.className = 'hbs-presenter-mode-notice';
                    notice.innerHTML = '<i class="fas fa-power-off"></i> Presenter is OFF — click <strong>ON</strong> or select <strong>Notifications</strong> (zero AI), <strong>Comments</strong>, or <strong>All</strong> above.';
                    msgEl.appendChild(notice);
                }
            } else if (existingNotice) {
                existingNotice.remove();
            }
        }
    }

    function saveCurrentSessionFeed(targetSid) {
        const state = window.HBSPresenterState;
        const sid = targetSid || state.currentSessionId || localStorage.getItem('hecos_active_session_id') || 'global';
        if (!sid) return;
        const emb = _getEmbedded();
        if (!emb) return;
        const msgEl = emb.querySelector('.hbs-presenter-body');
        if (!msgEl) return;

        state.sessionFeeds = state.sessionFeeds || {};
        const feedData = {
            v: FEED_SCHEMA_VER,
            html: msgEl.innerHTML,
            history: [...state.feedHistory],
            timestamp: Date.now()
        };
        state.sessionFeeds[sid] = feedData;
        try {
            sessionStorage.setItem('hecos_pfeed_' + sid, JSON.stringify(feedData));
        } catch (e) {}
    }

    function restoreSessionFeed(sid) {
        if (!sid) return false;
        const emb = _getEmbedded();
        if (!emb) return false;
        const msgEl = emb.querySelector('.hbs-presenter-body');
        if (!msgEl) return false;
        const state = window.HBSPresenterState;

        let feedData = state.sessionFeeds && state.sessionFeeds[sid];
        if (!feedData || !feedData.html) {
            try {
                const raw = sessionStorage.getItem('hecos_pfeed_' + sid);
                if (raw) {
                    feedData = JSON.parse(raw);
                    state.sessionFeeds = state.sessionFeeds || {};
                    state.sessionFeeds[sid] = feedData;
                }
            } catch (e) {}
        }
        if (!feedData) return false;

        const isCurrentSchema = feedData.v === FEED_SCHEMA_VER &&
            typeof feedData.html === 'string' &&
            (feedData.html.includes('pf-row-main') || !feedData.html.includes('hbs-presenter-line'));

        if (!isCurrentSchema) {
            try { sessionStorage.removeItem('hecos_pfeed_' + sid); } catch (_) {}
            if (state.sessionFeeds) delete state.sessionFeeds[sid];

            if (Array.isArray(feedData.history) && feedData.history.length > 0) {
                msgEl.innerHTML = '';
                state.feedHistory = [];
                feedData.history.forEach((h) => {
                    const type = h.type || 'system_info';
                    const rawText = h.text || '';
                    if (!rawText) return;
                    const dateObj = h.timestamp ? new Date(h.timestamp) : new Date();
                    const timeStr = dateObj.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
                    msgEl.appendChild(buildFeedLine(type, rawText, null, timeStr));
                    state.feedHistory.push(h);
                });
                msgEl.scrollTop = msgEl.scrollHeight;
                saveCurrentSessionFeed(sid);
                applyFilters();
                if (window.HBSPresenterStats && typeof window.HBSPresenterStats.syncFromDOM === 'function') {
                    window.HBSPresenterStats.syncFromDOM();
                }
                return true;
            }
            return false;
        }

        if (typeof feedData.html === 'string' && feedData.html.trim().length > 0) {
            msgEl.innerHTML = feedData.html;
            state.feedHistory = Array.isArray(feedData.history) ? [...feedData.history] : [];
            msgEl.scrollTop = msgEl.scrollHeight;
            if (window.HBSPresenterStats && typeof window.HBSPresenterStats.syncFromDOM === 'function') {
                window.HBSPresenterStats.syncFromDOM();
            } else if (window.HBSPresenterStatsUI && typeof window.HBSPresenterStatsUI.render === 'function') {
                window.HBSPresenterStatsUI.render();
            }
            return true;
        }
        return false;
    }

    function _triggerBriefingSequence(notifyFn, startMsgText) {
        const state = window.HBSPresenterState;
        const modeAllowsNotifs = (state.mode === 'notifications' || state.mode === 'both');
        if (startMsgText && modeAllowsNotifs) {
            notifyFn({
                type: 'system_info',
                text: startMsgText,
                duration: 4000,
                persist: false
            });
        }
        if (modeAllowsNotifs) {
            setTimeout(() => { if (window.Presenter && window.Presenter.briefing) window.Presenter.briefing(); }, 400);
            setTimeout(() => { if (window.Presenter && window.Presenter.logShortcuts) window.Presenter.logShortcuts(); }, 3500);
            setTimeout(() => { if (window.Presenter && window.Presenter.updatePlaybookStatus) window.Presenter.updatePlaybookStatus(true); }, 1200);
        } else {
            setTimeout(() => { if (window.Presenter && window.Presenter.updatePlaybookStatus) window.Presenter.updatePlaybookStatus(false); }, 600);
            applyFilters();
        }
    }

    function loadSessionFeed(sessionId, isNewSession = false) {
        if (!sessionId) return;
        const state = window.HBSPresenterState;

        const prevSid = state.currentSessionId;
        if (prevSid && prevSid !== sessionId) {
            saveCurrentSessionFeed(prevSid);
        }
        state.currentSessionId = sessionId;
        localStorage.setItem('hecos_active_session_id', sessionId);

        const notifyFn = (opts) => {
            if (window.Presenter && typeof window.Presenter.notify === 'function') {
                window.Presenter.notify(opts);
            }
        };

        if (isNewSession) {
            if (state.sessionBooted && state.sessionBooted[sessionId]) {
                console.debug('[Presenter] Session already booted, ignoring duplicate boot:', sessionId);
                return;
            }
            state.sessionBooted = state.sessionBooted || {};
            state.sessionBooted[sessionId] = true;
            state.appBooted = true;

            if (window.Presenter && window.Presenter.clear) window.Presenter.clear({ skipBroadcast: true });
            _triggerBriefingSequence(notifyFn, 'Presenter core online.');
            return;
        }

        state.sessionBooted = state.sessionBooted || {};
        state.sessionBooted[sessionId] = true;

        if (restoreSessionFeed(sessionId)) {
            applyFilters();
            if (window.Presenter && window.Presenter.updatePlaybookStatus) window.Presenter.updatePlaybookStatus(false);
            return;
        }

        fetch(`/api/ext/presenter/feed?limit=30&chat_id=${encodeURIComponent(sessionId)}`)
            .then(res => res.json())
            .then(data => {
                if (state.currentSessionId !== sessionId) return;
                if (window.Presenter && window.Presenter.clear) window.Presenter.clear();
                const emb = _getEmbedded();
                const isNetSearch = (window.location && window.location.pathname.includes('/netsearch')) || (emb && emb.classList.contains('netsearch-presenter-embedded'));
                const hasEntries = data.ok && Array.isArray(data.entries) && data.entries.length > 0;
                let renderedCount = 0;

                if (hasEntries) {
                    data.entries.forEach(entry => {
                        const entryType = entry.event_name || 'system_info';
                        const entryText = entry.text || '';
                        if (isNetSearch && !entryType.startsWith('search_') && !entryText.includes('[NetSearch]')) {
                            return;
                        }
                        if (entryText) {
                            renderedCount++;
                            notifyFn({
                                type: entryType === 'presenter_feed' ? 'system_info' : entryType,
                                text: entryText,
                                title: 'Presenter',
                                duration: 0,
                                persist: true,
                                timestamp: entry.timestamp
                            });
                        }
                    });
                }

                if (window.HBSPresenterStats && typeof window.HBSPresenterStats.syncFromDOM === 'function') {
                    window.HBSPresenterStats.syncFromDOM();
                } else if (window.HBSPresenterStatsUI && typeof window.HBSPresenterStatsUI.render === 'function') {
                    window.HBSPresenterStatsUI.render();
                }

                if (isNetSearch && renderedCount === 0) {
                    const msgEl = emb ? emb.querySelector('.hbs-presenter-body') : null;
                    if (msgEl) {
                        msgEl.innerHTML = '<div class="hbs-presenter-empty-search" style="color:var(--muted);font-size:11px;font-style:italic;padding:14px 6px;text-align:center;opacity:0.7;"><i class="fas fa-satellite-dish" style="margin-right:6px;"></i>Waiting for search events &amp; live commentary...</div>';
                    }
                } else if (!isNetSearch && !hasEntries) {
                    if (window.Presenter && window.Presenter.updatePlaybookStatus) window.Presenter.updatePlaybookStatus(true);
                }
                saveCurrentSessionFeed(sessionId);
                applyFilters();
            })
            .catch(err => {
                console.debug('[Presenter] loadSessionFeed error:', err);
                if (window.Presenter && window.Presenter.updatePlaybookStatus) window.Presenter.updatePlaybookStatus(false);
            });
    }

    function resetFeed(e) {
        if (e) { e.preventDefault(); e.stopPropagation(); }

        const btn = document.getElementById('hbs-presenter-reset-btn');
        const icon = btn ? btn.querySelector('i') : null;
        if (icon) {
            icon.classList.add('fa-spin');
            setTimeout(() => icon.classList.remove('fa-spin'), 1000);
        }

        const state = window.HBSPresenterState;
        const sid = state.currentSessionId || localStorage.getItem('hecos_active_session_id') || 'global';
        if (state.sessionFeeds && sid) delete state.sessionFeeds[sid];
        try { sessionStorage.removeItem('hecos_pfeed_' + sid); } catch (err) {}

        state.sessionBooted = state.sessionBooted || {};
        state.sessionBooted[sid] = true;
        state.appBooted = true;
        window._briefingInProgress = false;

        if (window.Presenter && window.Presenter.clear) window.Presenter.clear();

        const emb = _getEmbedded();
        const isNetSearch = (window.location && window.location.pathname.includes('/netsearch')) || (emb && emb.classList.contains('netsearch-presenter-embedded'));
        if (isNetSearch) {
            loadSessionFeed('global', false);
            return;
        }

        const notifyFn = (opts) => {
            if (window.Presenter && typeof window.Presenter.notify === 'function') {
                window.Presenter.notify(opts);
            }
        };
        _triggerBriefingSequence(notifyFn, 'Presenter core reloaded.');

        // Re-display any still-running background progress tasks after Presenter reset
        try {
            fetch('/api/progress/active')
                .then(r => r.ok ? r.json() : null)
                .then(d => {
                    if (!d || !d.ok || !Array.isArray(d.active)) return;
                    d.active.forEach(t => {
                        const pct = Math.max(0, Math.min(100, Math.round(t.percent || 0)));
                        const filled = Math.round((pct / 100) * 16);
                        const bar = `[${'█'.repeat(filled)}${'░'.repeat(16 - filled)}]`;
                        const detail = t.message ? ` - ${t.message}` : '';
                        notifyFn({
                            type: 'progress_milestone',
                            text: `⚙️ [${t.source || 'SYSTEM'}] ${t.title || t.id} ${bar} ${pct}%${detail}`,
                            title: 'System Operation',
                            persist: false,
                        });
                    });
                })
                .catch(() => {});
        } catch (_err) {}
    }

    function toggleFilter(type, btn) {
        const state = window.HBSPresenterState;
        const isHidden = state.presenterHiddenTypes.has(type);
        if (isHidden) {
            state.presenterHiddenTypes.delete(type);
            if (btn) { btn.style.opacity = '1'; btn.style.textDecoration = 'none'; }
        } else {
            state.presenterHiddenTypes.add(type);
            if (btn) { btn.style.opacity = '0.35'; btn.style.textDecoration = 'line-through'; }
        }
        applyFilters();
    }

    function resetFilters() {
        const state = window.HBSPresenterState;
        state.presenterHiddenTypes.clear();
        state.presenterSearchQuery = '';
        const searchInput = document.getElementById('hbs-presenter-search');
        if (searchInput) searchInput.value = '';
        document.querySelectorAll('[data-filter-type]').forEach(btn => {
            btn.style.opacity = '1';
            btn.style.textDecoration = 'none';
        });
        const allBtn = document.getElementById('hbs-presenter-filter-all');
        if (allBtn) {
            allBtn.style.background = 'rgba(255,255,255,0.12)';
            allBtn.style.color = 'var(--text)';
            allBtn.innerHTML = '<i class="fas fa-eye" style="font-size:9px;"></i> All';
            allBtn._allHidden = false;
        }
        applyFilters();
    }

    function toggleAllFilters(btn) {
        const state = window.HBSPresenterState;
        const allHidden = btn._allHidden;
        const emb = _getEmbedded();
        const isNetSearch = (window.location && window.location.pathname.includes('/netsearch')) || (emb && emb.classList.contains('netsearch-presenter-embedded'));
        const allTypes = isNetSearch
            ? ['search_milestone', 'search_commentary']
            : Object.keys(state.TYPE_META).filter(k => k !== 'default' && !['search_milestone', 'search_commentary'].includes(k));

        if (allHidden) {
            state.presenterHiddenTypes.clear();
            document.querySelectorAll('[data-filter-type]').forEach(chip => {
                chip.style.opacity = '1';
                chip.style.textDecoration = 'none';
            });
            btn.style.background = 'rgba(255,255,255,0.12)';
            btn.style.color = 'var(--text)';
            btn.innerHTML = '<i class="fas fa-eye" style="font-size:9px;"></i> All';
            btn._allHidden = false;
        } else {
            allTypes.forEach(t => state.presenterHiddenTypes.add(t));
            document.querySelectorAll('[data-filter-type]').forEach(chip => {
                chip.style.opacity = '0.35';
                chip.style.textDecoration = 'line-through';
            });
            btn.style.background = 'rgba(239,68,68,0.15)';
            btn.style.color = '#ef4444';
            btn.innerHTML = '<i class="fas fa-eye-slash" style="font-size:9px;"></i> All';
            btn._allHidden = true;
        }
        applyFilters();
    }

    function setSearch(query) {
        const state = window.HBSPresenterState;
        state.presenterSearchQuery = (query || '').trim();
        applyFilters();
    }

    function toggleAdvanced(panel, btn) {
        if (!panel) return;
        const isOpen = panel.style.display !== 'none';
        panel.style.display = isOpen ? 'none' : 'block';
        if (btn) {
            btn.style.background = isOpen ? 'rgba(255,255,255,0.07)' : 'rgba(102,252,241,0.12)';
            btn.style.borderColor = isOpen ? 'rgba(255,255,255,0.1)' : 'rgba(102,252,241,0.3)';
            btn.style.color = isOpen ? 'var(--muted)' : 'var(--accent, #66fcf1)';
        }
    }

    window.HBSPresenterFeedUI = {
        escapeHtml,
        formatMessage,
        buildFeedLine,
        applyFilters,
        saveCurrentSessionFeed,
        restoreSessionFeed,
        loadSessionFeed,
        resetFeed,
        toggleFilter,
        resetFilters,
        toggleAllFilters,
        setSearch,
        toggleAdvanced,
    };
})();
