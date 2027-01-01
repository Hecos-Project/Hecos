/**
 * ch_menu.js
 * ─────────────────────────────────────────────────────────────────────────────
 * Hecos Chat History — Context Menu (⋮ / Right-Click) & Rich Hover Tooltip
 * Keeps sidebar chat rows compact at fixed height with full readable titles.
 * ─────────────────────────────────────────────────────────────────────────────
 */

(function () {
    'use strict';

    let _menuEl = null;
    let _activeItemEl = null;
    let _activeSessionId = null;

    function _esc(str) {
        return String(str == null ? '' : str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function _tr(key, fallback) {
        const val = window.I18N && window.I18N[key];
        return (val && val !== key) ? val : fallback;
    }

    function _getSession(sessionId) {
        const list = window.chatHistoryState?.sessions;
        if (!Array.isArray(list)) return null;
        return list.find(s => s && s.id === sessionId) || null;
    }

    function _ensureMenuEl() {
        if (_menuEl && document.body.contains(_menuEl)) return _menuEl;
        _menuEl = document.getElementById('ch-context-menu');
        if (!_menuEl) {
            _menuEl = document.createElement('div');
            _menuEl.id = 'ch-context-menu';
            _menuEl.className = 'ch-context-menu';
            _menuEl.setAttribute('role', 'menu');
            document.body.appendChild(_menuEl);
        }
        return _menuEl;
    }

    window.closeChatSessionMenu = function () {
        if (_menuEl) _menuEl.classList.remove('is-open');
        if (_activeItemEl) {
            _activeItemEl.classList.remove('menu-open');
            _activeItemEl = null;
        }
        _activeSessionId = null;
    };

    function _buildMenuItemHtml(iconCls, label, action, danger = false) {
        return `<button type="button" class="ch-ctx-item${danger ? ' is-danger' : ''}" role="menuitem" data-ch-action="${action}">
            <i class="${iconCls}"></i>
            <span>${_esc(label)}</span>
        </button>`;
    }

    function _formatDateParts(rawTs) {
        if (!rawTs) return { date: '—', time: '' };
        const str = String(rawTs);
        const isoDay = str.slice(0, 10);
        let dateLabel = isoDay;
        if (window.HecosDateTime && typeof window.HecosDateTime.formatDayHeading === 'function') {
            try {
                dateLabel = window.HecosDateTime.formatDayHeading(isoDay, {
                    includeDateWithRelative: true,
                    includeWeekday: true,
                    includeYear: true
                });
            } catch (_) {}
        } else if (/^\d{4}-\d{2}-\d{2}$/.test(isoDay)) {
            const [y, m, d] = isoDay.split('-');
            dateLabel = `${d}/${m}/${y}`;
        }
        const time = str.length >= 16 ? str.slice(11, 16) : '';
        return { date: dateLabel, time };
    }

    window.openChatSessionMenu = function (event, sessionId, triggerEl = null) {
        if (event) {
            if (typeof event.preventDefault === 'function') event.preventDefault();
            if (typeof event.stopPropagation === 'function') event.stopPropagation();
        }
        if (!sessionId) return;

        const sess = _getSession(sessionId);
        if (!sess) return;

        const itemEl = (triggerEl && triggerEl.closest('.history-item'))
            || (event?.target && event.target.closest?.('.history-item'))
            || document.querySelector(`.history-item[data-id="${sessionId}"]`);

        // Toggle closed if clicking the same ⋮ trigger again
        if (triggerEl && _activeSessionId === sessionId && _menuEl?.classList.contains('is-open')) {
            window.closeChatSessionMenu();
            return;
        }

        if (window.HecosTooltip && typeof window.HecosTooltip.hide === 'function') {
            window.HecosTooltip.hide(true);
        }

        window.closeChatSessionMenu();

        const showArchived = Boolean(window.chatHistoryState?.showArchived);
        const isPinned = Boolean(Number(sess.is_pinned)) && !showArchived;
        const normMode = window.normalizePrivacyMode
            ? window.normalizePrivacyMode(sess.privacy_mode)
            : (sess.privacy_mode || 'normal');
        const isNormal = normMode === 'normal';

        const rows = [];
        if (!showArchived) {
            rows.push(_buildMenuItemHtml(
                'fas fa-thumbtack',
                isPinned
                    ? _tr('webui_chat_unpin', 'Unpin conversation')
                    : _tr('webui_chat_pin', 'Pin conversation'),
                'pin'
            ));
        }
        rows.push(_buildMenuItemHtml(
            'fas fa-file-export',
            _tr('webui_chat_export_item', 'Export conversation'),
            'export'
        ));
        rows.push(_buildMenuItemHtml(
            'fas fa-pen',
            _tr('webui_chat_rename', 'Rename'),
            'rename'
        ));
        rows.push(_buildMenuItemHtml(
            'fas fa-wand-magic-sparkles',
            _tr('webui_chat_auto_title', 'Regenerate title'),
            'auto_title'
        ));
        rows.push('<div class="ch-ctx-sep"></div>');

        if (isNormal) {
            if (showArchived) {
                rows.push(_buildMenuItemHtml(
                    'fas fa-rotate-left',
                    _tr('webui_chat_archive_restore', 'Restore'),
                    'restore'
                ));
            } else {
                rows.push(_buildMenuItemHtml(
                    'fas fa-box-archive',
                    _tr('webui_chat_archive_close', 'Archive chat'),
                    'archive'
                ));
            }
            rows.push(_buildMenuItemHtml(
                'fas fa-trash-can',
                _tr('webui_chat_delete_forever', 'Delete permanently'),
                'delete',
                true
            ));
        } else {
            rows.push(_buildMenuItemHtml(
                'fas fa-trash-can',
                _tr('webui_chat_delete', 'Delete'),
                'delete',
                true
            ));
        }

        const menu = _ensureMenuEl();
        menu.innerHTML = rows.join('');
        menu.dataset.sessionId = sessionId;
        menu.classList.add('is-open');

        _activeSessionId = sessionId;
        _activeItemEl = itemEl || null;
        if (_activeItemEl) _activeItemEl.classList.add('menu-open');

        // Position within viewport bounds
        const rect = menu.getBoundingClientRect();
        let x = event?.clientX || 0;
        let y = event?.clientY || 0;
        if (triggerEl && typeof triggerEl.getBoundingClientRect === 'function') {
            const tr = triggerEl.getBoundingClientRect();
            x = tr.right - rect.width;
            y = tr.bottom + 4;
            if (x < 8) x = tr.left;
        }
        const maxX = Math.max(8, window.innerWidth - rect.width - 8);
        const maxY = Math.max(8, window.innerHeight - rect.height - 8);
        menu.style.left = `${Math.round(Math.min(maxX, Math.max(8, x)))}px`;
        menu.style.top = `${Math.round(Math.min(maxY, Math.max(8, y)))}px`;
    };

    function _handleMenuAction(action, sessionId, srcEvent) {
        const sess = _getSession(sessionId);
        const isPinned = sess ? Boolean(Number(sess.is_pinned)) : false;
        const fakeEvent = { stopPropagation: () => {}, preventDefault: () => {}, target: _activeItemEl || srcEvent?.target };
        window.closeChatSessionMenu();

        if (action === 'pin' && typeof window.pinChatSession === 'function') {
            window.pinChatSession(fakeEvent, sessionId, !isPinned);
        } else if (action === 'export' && window.HecosChatExport?.exportSessionById) {
            window.HecosChatExport.exportSessionById(sessionId);
        } else if (action === 'rename' && typeof window.startRenameSession === 'function') {
            window.startRenameSession(fakeEvent, sessionId);
        } else if (action === 'auto_title' && typeof window.regenerateChatSessionTitle === 'function') {
            window.regenerateChatSessionTitle(fakeEvent, sessionId);
        } else if (action === 'archive' && typeof window.archiveChatSession === 'function') {
            window.archiveChatSession(fakeEvent, sessionId, true);
        } else if (action === 'restore' && typeof window.archiveChatSession === 'function') {
            window.archiveChatSession(fakeEvent, sessionId, false);
        } else if (action === 'delete' && typeof window.deleteChatSession === 'function') {
            window.deleteChatSession(fakeEvent, sessionId);
        }
    }

    window.attachChatSessionTooltips = function () {
        if (!window.HecosTooltip || typeof window.HecosTooltip.setRichTip !== 'function') return;
        const container = document.getElementById('chat-history-list');
        if (!container) return;

        const showArchived = Boolean(window.chatHistoryState?.showArchived);
        container.querySelectorAll('.history-item[data-id]').forEach((item) => {
            const sid = item.dataset.id;
            const sess = _getSession(sid);
            if (!sess) return;

            const isPinned = Boolean(Number(sess.is_pinned)) && !showArchived;
            const normMode = window.normalizePrivacyMode
                ? window.normalizePrivacyMode(sess.privacy_mode)
                : (sess.privacy_mode || 'normal');
            const isIncognito = normMode === 'incognito';
            const { date, time } = _formatDateParts(sess.updated_at || sess.created_at);
            const msgCount = sess.message_count || 0;
            const chatCount = (sess.chat_message_count !== undefined && sess.chat_message_count !== null)
                ? Number(sess.chat_message_count)
                : msgCount;
            const proCount = Number(sess.proactive_message_count || 0);
            const st = window.HecosChatStatus?.getSessionState?.(sid) || { status: 'idle' };

            const badge = showArchived
                ? _tr('webui_chat_badge_archived', 'Archived')
                : (isPinned
                    ? _tr('webui_chat_badge_pinned', 'Pinned')
                    : (isIncognito ? _tr('webui_chat_badge_incognito', 'Incognito') : ''));

            const metaRows = [
                { label: _tr('webui_chat_tip_date', 'Date'), value: date },
                ...(time ? [{ label: _tr('webui_chat_tip_time', 'Time'), value: time }] : []),
                { label: _tr('webui_chat_tip_chat_messages', 'Chat messages'), value: `${chatCount}` },
                ...(proCount > 0 ? [{ label: _tr('webui_chat_tip_proactive_messages', 'Proactive / Vision'), value: `${proCount}` }] : [])
            ];
            if (st.status && st.status !== 'idle') {
                const statusMap = {
                    running: _tr('webui_chat_status_running', 'Running'),
                    speaking: _tr('webui_chat_status_speaking', 'Speaking'),
                    stopped: _tr('webui_chat_status_stopped', 'Stopped'),
                    error: _tr('webui_chat_status_error', 'Error')
                };
                metaRows.push({ label: _tr('webui_chat_tip_status', 'Status'), value: statusMap[st.status] || st.status });
            }

            window.HecosTooltip.setRichTip(item, {
                title: sess.title || _tr('webui_chat_untitled', 'Untitled chat'),
                iconHtml: isIncognito ? '<i class="fas fa-user-secret"></i>' : '<i class="far fa-comment-dots"></i>',
                badge,
                metaRows,
                footerText: _tr('webui_chat_tip_footer', 'Double-click: rename · Right-click: actions')
            });
        });
    };

    // Menu item clicks
    document.addEventListener('click', (e) => {
        const ctxBtn = e.target.closest?.('#ch-context-menu .ch-ctx-item[data-ch-action]');
        if (ctxBtn) {
            e.stopPropagation();
            const sid = _menuEl?.dataset?.sessionId;
            if (sid) _handleMenuAction(ctxBtn.dataset.chAction, sid, e);
            return;
        }
        if (_menuEl?.classList.contains('is-open') && !e.target.closest?.('#ch-context-menu')) {
            window.closeChatSessionMenu();
        }
    });

    // Right-click on any chat session row opens the context menu
    document.addEventListener('contextmenu', (e) => {
        const item = e.target.closest?.('#chat-history-list .history-item[data-id]');
        if (!item) return;
        if (e.target.closest?.('input, textarea')) return;
        window.openChatSessionMenu(e, item.dataset.id, null);
    });

    // Close on Escape, resize, or list scroll
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && _menuEl?.classList.contains('is-open')) {
            window.closeChatSessionMenu();
        }
    });
    window.addEventListener('resize', () => {
        if (_menuEl?.classList.contains('is-open')) window.closeChatSessionMenu();
    });
    document.addEventListener('scroll', (e) => {
        if (_menuEl?.classList.contains('is-open') && e.target?.id === 'chat-history-list') {
            window.closeChatSessionMenu();
        }
    }, true);
})();
