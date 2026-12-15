/**
 * ch_render.js
 * ─────────────────────────────────────────────────────────────────────────────
 * Hecos Chat History — UI Rendering & Data Fetching
 * ─────────────────────────────────────────────────────────────────────────────
 */

window.loadChatSessions = async function () {
    const [resSessions, resActive] = await Promise.all([
        window._historyGet(`/api/chat/sessions${window.chatHistoryState.showArchived ? '?archived=1' : ''}`),
        window._historyGet('/api/chat/sessions/active')
    ]);

    if (resSessions.ok) {
        window.chatHistoryState.sessions = resSessions.sessions || [];
    }
    if (resActive.ok) {
        const isNewSession = window.chatHistoryState.activeSessionId !== resActive.session_id;
        window.chatHistoryState.activeSessionId = resActive.session_id;
        window.chatHistoryState.activeMode      = window.normalizePrivacyMode ? window.normalizePrivacyMode(resActive.mode) : (resActive.mode || 'normal');
        // Ensure chatHistory is empty for a new session until messages are loaded
        if (isNewSession) {
            window.chatHistory = []; 
            if (window.sfLoadActiveSessionState) window.sfLoadActiveSessionState();
        }
        if (resActive.session_id) {
            localStorage.setItem('hecos_active_session_id', resActive.session_id);
        }
    }

    // Restore lock state
    const activeSess = window.chatHistoryState.sessions.find(
        s => s.id === window.chatHistoryState.activeSessionId
    );
    window.chatHistoryState.chatModeHasMessages = activeSess
        ? (activeSess.message_count || 0) > 0
        : false;

    renderSessionList();
    if (window.updateModeUI) window.updateModeUI();
    if (window.AgentResume && typeof window.AgentResume.refreshBanner === 'function') {
        window.AgentResume.refreshBanner(window.chatHistoryState.activeSessionId);
    }
    if (window.ActionPlanChat && typeof window.ActionPlanChat.refreshForSession === 'function') {
        window.ActionPlanChat.refreshForSession(window.chatHistoryState.activeSessionId);
    }
};

function _dayKey(dateStr) {
    return dateStr ? dateStr.slice(0, 10) : '';
}

function _dateSeparatorLabel(dayKey) {
    if (!dayKey) return '';
    if (window.HecosDateTime) {
        return window.HecosDateTime.formatDayHeading(dayKey, {
            includeDateWithRelative: false,
            includeWeekday: true,
            includeYear: false,
        });
    }
    const today     = new Date();
    const yesterday = new Date(today);
    yesterday.setDate(yesterday.getDate() - 1);
    const fmt = d => d.toISOString().slice(0, 10);

    if (dayKey === fmt(today))     return window.I18N?.webui_date_today     || 'Today';
    if (dayKey === fmt(yesterday)) return window.I18N?.webui_date_yesterday  || 'Yesterday';

    const [y, m, d] = dayKey.split('-').map(Number);
    const dateObj = new Date(y, m - 1, d);
    const fallbackLocale = (document.documentElement && document.documentElement.lang) || 'en-US';
    return dateObj.toLocaleDateString(fallbackLocale, {
        weekday: 'short', day: 'numeric', month: 'short'
    });
}

window.addEventListener('hecos:datetime-changed', function () {
    if (window.chatHistoryState && Array.isArray(window.chatHistoryState.sessions) && window.chatHistoryState.sessions.length) {
        renderSessionList();
    }
});

function escapeHistoryHtml(str) {
    return (str || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function renderSessionList() {
    const container = document.getElementById('chat-history-list');
    if (!container) return;

    const sessions = window.chatHistoryState.sessions;
    const activeId = window.chatHistoryState.activeSessionId;

    if (!sessions.length) {
        container.innerHTML = `<div class="history-empty">${window.I18N?.webui_chat_history_empty || 'No conversations saved'}</div>`;
        return;
    }

    const groups = []; 
    const keyMap = {};
    sessions.forEach(s => {
        const key = _dayKey(s.updated_at || s.created_at || '');
        if (!keyMap[key]) {
            keyMap[key] = { dayKey: key, label: _dateSeparatorLabel(key), sessions: [] };
            groups.push(keyMap[key]);
        }
        keyMap[key].sessions.push(s);
    });

    let html = '';
    groups.forEach(group => {
        html += `<div class="history-date-group"><span class="history-date-label">${escapeHistoryHtml(group.label)}</span></div>`;

        group.sessions.forEach(s => {
            const isActive   = s.id === activeId;
            const normMode   = window.normalizePrivacyMode ? window.normalizePrivacyMode(s.privacy_mode) : (s.privacy_mode || 'normal');
            const isIncognito = normMode === 'incognito';
            const modeIconHtml = isIncognito
                ? '<i class="fas fa-user-secret is-incognito"></i>'
                : '<i class="far fa-comment-dots"></i>';
            const msgCount   = s.message_count || 0;
            const timeStr    = s.updated_at ? s.updated_at.slice(11, 16) : '';
            const title      = escapeHistoryHtml(s.title || 'Chat senza titolo');
            const isNormal   = normMode === 'normal';
            
            let actionsHtml = '';
            
            const expTitle  = window.I18N?.webui_chat_export_item || 'Export conversation';
            const expFn     = `event.stopPropagation(); window.HecosChatExport && window.HecosChatExport.exportSessionById('${s.id}')`;
            actionsHtml += `<button class="history-action-btn" title="${expTitle}" onclick="${expFn}"><i class="fas fa-file-export"></i></button>`;

            const editTitle = window.I18N?.webui_chat_rename_hint || 'Rename';
            const editFn    = `window.startRenameSession(event, '${s.id}')`;
            actionsHtml += `<button class="history-action-btn" style="margin-left:2px;" title="${editTitle}" onclick="${editFn}"><i class="fas fa-pen"></i></button>`;
            
            if (isNormal) {
                if (window.chatHistoryState.showArchived) {
                    const restoreTitle = window.I18N?.webui_chat_archive_restore || 'Restore';
                    const restoreFn    = `window.archiveChatSession(event, '${s.id}', false)`;
                    actionsHtml += `<button class="history-action-btn" style="margin-left:2px;" title="${restoreTitle}" onclick="${restoreFn}"><i class="fas fa-rotate-left"></i></button>`;
                    
                    const delTitle = window.I18N?.webui_chat_delete || 'Delete forever';
                    const delFn    = `window.deleteChatSession(event, '${s.id}')`;
                    actionsHtml += `<button class="history-action-btn is-danger" style="margin-left:2px;" title="${delTitle}" onclick="${delFn}"><i class="fas fa-trash-can"></i></button>`;
                } else {
                    const arcTitle = window.I18N?.webui_chat_archive_close || 'Archive';
                    const arcFn    = `window.archiveChatSession(event, '${s.id}', true)`;
                    actionsHtml += `<button class="history-action-btn" style="margin-left:2px;" title="${arcTitle}" onclick="${arcFn}"><i class="fas fa-box-archive"></i></button>`;
                }
            } else {
                const descTitle = window.I18N?.webui_chat_delete || 'Delete';
                const descFn    = `window.deleteChatSession(event, '${s.id}')`;
                actionsHtml += `<button class="history-action-btn is-danger" style="margin-left:2px;" title="${descTitle}" onclick="${descFn}"><i class="fas fa-trash-can"></i></button>`;
            }

            const st = window.HecosChatStatus && typeof window.HecosChatStatus.getSessionState === 'function'
                ? window.HecosChatStatus.getSessionState(s.id)
                : { status: 'idle' };
            const ledStatus = st.status || 'idle';
            const ledTitle = _getChatLedLabel(ledStatus);
            const statusCls = ledStatus !== 'idle' ? ` status-${ledStatus}` : '';

            html += `
        <div class="history-item${isActive ? ' active' : ''}${statusCls}" data-id="${s.id}" onclick="window.activateChatSession('${s.id}')">
          <div class="history-item-main">
            <span class="chat-status-led is-${ledStatus}" data-session-led="${s.id}" title="${ledTitle}"></span>
            <span class="history-icon">${modeIconHtml}</span>
            <div class="history-item-info">
              <div class="history-title" title="${window.I18N?.webui_chat_rename_hint || 'Double click to rename'}" ondblclick="window.startRenameSession(event, '${s.id}')">${title}</div>
              <div class="history-meta">${timeStr} · ${msgCount} msg</div>
            </div>
            <span class="history-speaking-tag" data-session-speaking-tag="${s.id}" style="display:${ledStatus === 'speaking' ? 'inline-flex' : 'none'};" title="Audio attivo"><i class="fas fa-volume-up"></i></span>
          </div>
          <div class="history-item-actions">
            ${actionsHtml}
          </div>
        </div>`;
        });
    });

    container.innerHTML = html;
    if (typeof window.updateChatSessionLeds === 'function') {
        window.updateChatSessionLeds();
    }
}

function _getChatLedLabel(status) {
    const labels = {
        idle: 'Idle',
        running: 'In esecuzione…',
        speaking: 'Voce attiva…',
        stopped: 'Interrotta',
        error: 'Errore'
    };
    return labels[status] || 'Idle';
}

window.updateChatSessionLeds = function () {
    const container = document.getElementById('chat-history-list');
    if (!container) return;

    const statusClasses = ['status-running', 'status-speaking', 'status-stopped', 'status-error'];
    const ledClasses = ['is-idle', 'is-running', 'is-speaking', 'is-stopped', 'is-error'];

    container.querySelectorAll('.history-item[data-id]').forEach((item) => {
        const sid = item.dataset.id;
        const st = window.HecosChatStatus && typeof window.HecosChatStatus.getSessionState === 'function'
            ? window.HecosChatStatus.getSessionState(sid)
            : { status: 'idle' };
        const status = st.status || 'idle';

        item.classList.remove(...statusClasses);
        if (status !== 'idle') item.classList.add(`status-${status}`);

        const led = item.querySelector('.chat-status-led');
        if (led) {
            led.classList.remove(...ledClasses);
            led.classList.add(`is-${status}`);
            led.title = _getChatLedLabel(status);
        }

        const spTag = item.querySelector('.history-speaking-tag');
        if (spTag) {
            spTag.style.display = (status === 'speaking') ? 'inline-flex' : 'none';
        }
    });
};
