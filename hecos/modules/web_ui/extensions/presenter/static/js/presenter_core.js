/**
 * Hecos Presenter — Core Notification, Overlay/Embedded Show & Feed Helpers
 * Extracted from presenter.js.
 */
window._HBSPresenterCreateCore = function (ctx) {
    'use strict';

    const { STATE, UI, PLAYBOOK, getPresenter, isPopoutWindow: _isPopoutWindow, isDetachedPopoutInChat: _isDetachedPopoutInChat } = ctx;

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

            const _p = (typeof getPresenter === 'function' ? getPresenter() : window.Presenter);
            if (_p && typeof _p.trimFeed === 'function') {
                _p.trimFeed();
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

    return {
        show: _show,
        hide: _hide,
        addToFeed: _addToFeed,
        notify: _notify,
        briefing: _briefing,
        updatePlaybookStatus: _updatePlaybookStatus,
        initOverlay: _initOverlay,
        initEmbedded: _initEmbedded,
    };
};
