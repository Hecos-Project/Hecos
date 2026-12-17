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
    if (typeof window.updateTopbarPinButton === 'function') window.updateTopbarPinButton();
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
    const fmt = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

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

function _renderSessionItemHtml(s, activeId) {
    const isActive    = s.id === activeId;
    const isPinned    = Boolean(Number(s.is_pinned)) && !window.chatHistoryState.showArchived;
    const normMode    = window.normalizePrivacyMode ? window.normalizePrivacyMode(s.privacy_mode) : (s.privacy_mode || 'normal');
    const isIncognito = normMode === 'incognito';
    const modeIconHtml = isIncognito
        ? '<i class="fas fa-user-secret is-incognito"></i>'
        : '<i class="far fa-comment-dots"></i>';
    const msgCount    = s.message_count || 0;
    const timeStr     = s.updated_at ? s.updated_at.slice(11, 16) : '';
    const title       = escapeHistoryHtml(s.title || 'Chat senza titolo');
    const isNormal    = normMode === 'normal';

    let actionsHtml = '';

    if (!window.chatHistoryState.showArchived) {
        const pinTitle = isPinned
            ? (window.I18N?.webui_chat_unpin || 'Unpin conversation')
            : (window.I18N?.webui_chat_pin || 'Pin conversation');
        const pinFn = `window.pinChatSession(event, '${s.id}', ${!isPinned})`;
        actionsHtml += `<button class="history-action-btn is-pin${isPinned ? ' is-active' : ''}" title="${escapeHistoryHtml(pinTitle)}" aria-pressed="${isPinned ? 'true' : 'false'}" onclick="${pinFn}"><i class="fas fa-thumbtack"></i></button>`;
    }

    const expTitle = window.I18N?.webui_chat_export_item || 'Export conversation';
    const expFn    = `event.stopPropagation(); window.HecosChatExport && window.HecosChatExport.exportSessionById('${s.id}')`;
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
    const pinBadge = isPinned
        ? `<button type="button" class="history-pin-indicator" title="${escapeHistoryHtml(window.I18N?.webui_chat_unpin || 'Unpin conversation')}" onclick="window.pinChatSession(event, '${s.id}', false)"><i class="fas fa-thumbtack"></i></button>`
        : '';

    return `
        <div class="history-item${isActive ? ' active' : ''}${isPinned ? ' is-pinned' : ''}${statusCls}" data-id="${s.id}" data-pinned="${isPinned ? '1' : '0'}" onclick="window.activateChatSession('${s.id}')">
          <div class="history-item-main">
            <span class="chat-status-led is-${ledStatus}" data-session-led="${s.id}" title="${ledTitle}"></span>
            <span class="history-icon">${modeIconHtml}</span>
            <div class="history-item-info">
              <div class="history-title" title="${window.I18N?.webui_chat_rename_hint || 'Double click to rename'}" ondblclick="window.startRenameSession(event, '${s.id}')">${title}</div>
              <div class="history-meta">${timeStr} · ${msgCount} msg</div>
            </div>
            ${pinBadge}
            <span class="history-speaking-tag" data-session-speaking-tag="${s.id}" style="display:${ledStatus === 'speaking' ? 'inline-flex' : 'none'};" title="Audio attivo"><i class="fas fa-volume-up"></i></span>
          </div>
          <div class="history-item-actions">
            ${actionsHtml}
          </div>
        </div>`;
}

window.updateTopbarPinButton = function () {
    const btn = document.getElementById('topbar-pin-btn');
    if (!btn) return;
    const activeId = window.chatHistoryState.activeSessionId;
    const sessions = window.chatHistoryState.sessions || [];
    const active = activeId ? sessions.find(s => s.id === activeId) : null;
    if (!active || window.chatHistoryState.showArchived) {
        btn.style.display = 'none';
        btn.classList.remove('is-pinned');
        btn.setAttribute('aria-pressed', 'false');
        return;
    }
    const isPinned = Boolean(Number(active.is_pinned));
    btn.style.display = '';
    btn.classList.toggle('is-pinned', isPinned);
    btn.setAttribute('aria-pressed', isPinned ? 'true' : 'false');
    btn.title = isPinned
        ? (window.I18N?.webui_chat_unpin || 'Unpin conversation')
        : (window.I18N?.webui_chat_pin || 'Pin conversation');
};

const _CH_GROUP_STATE_KEY = 'hecos_ch_group_state_v1';

function _localTodayKey() {
    const now = new Date();
    const y = now.getFullYear();
    const m = String(now.getMonth() + 1).padStart(2, '0');
    const d = String(now.getDate()).padStart(2, '0');
    return `${y}-${m}-${d}`;
}

function _monthKey(dayOrDateStr) {
    return dayOrDateStr ? dayOrDateStr.slice(0, 7) : '';
}

function _monthLabel(monthKey) {
    if (!monthKey || monthKey.length < 7) return window.I18N?.webui_chat_older_group || 'Earlier';
    const [y, m] = monthKey.split('-').map(Number);
    if (!y || !m) return monthKey;
    const locale = (document.documentElement && document.documentElement.lang) || 'en-US';
    return new Date(y, m - 1, 1).toLocaleDateString(locale, { month: 'long', year: 'numeric' });
}

function _loadGroupStateMap() {
    try {
        const raw = localStorage.getItem(_CH_GROUP_STATE_KEY);
        const parsed = raw ? JSON.parse(raw) : {};
        return (parsed && typeof parsed === 'object') ? parsed : {};
    } catch (_) {
        return {};
    }
}

function _saveGroupStateMap(map) {
    try {
        localStorage.setItem(_CH_GROUP_STATE_KEY, JSON.stringify(map));
    } catch (_) {}
}

function _isGroupOpen(groupKey, defaultOpen, stateMap) {
    if (stateMap && Object.prototype.hasOwnProperty.call(stateMap, groupKey)) {
        return Boolean(stateMap[groupKey]);
    }
    return Boolean(defaultOpen);
}

function _renderCollapsibleGroupHtml({ groupKey, labelHtml, count, extraHeaderCls = '', containerCls = 'ch-group', bodyCls = 'ch-group-items', isOpen = true, bodyHtml = '' }) {
    const safeKey = escapeHistoryHtml(groupKey);
    const toggleTip = escapeHistoryHtml(window.I18N?.webui_chat_group_toggle_tip || 'Click to expand or collapse');
    return `
      <div class="${containerCls}" data-group-container="${safeKey}">
        <div class="ch-group-header${extraHeaderCls ? ' ' + extraHeaderCls : ''}"
             data-group-key="${safeKey}"
             role="button"
             tabindex="0"
             aria-expanded="${isOpen ? 'true' : 'false'}"
             title="${toggleTip}"
             onclick="window.toggleChatHistoryGroup('${safeKey}')"
             onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault();window.toggleChatHistoryGroup('${safeKey}');}">
          <span class="ch-group-toggle"><i class="fas ${isOpen ? 'fa-minus' : 'fa-plus'}"></i></span>
          <span class="ch-group-label">${labelHtml}</span>
          <span class="ch-group-badge">${count}</span>
        </div>
        <div class="${bodyCls}${isOpen ? '' : ' is-collapsed'}" data-group-body="${safeKey}">
          ${bodyHtml}
        </div>
      </div>`;
}

function _applyGroupExpandedDom(headerEl, open) {
    const key = headerEl?.dataset?.groupKey;
    const container = headerEl?.closest('[data-group-container]');
    const bodyEl = container && key
        ? Array.from(container.children).find(el => el.dataset?.groupBody === key)
        : null;
    headerEl.setAttribute('aria-expanded', open ? 'true' : 'false');
    const icon = headerEl.querySelector('.ch-group-toggle i');
    if (icon) {
        icon.classList.toggle('fa-minus', open);
        icon.classList.toggle('fa-plus', !open);
    }
    if (bodyEl) {
        bodyEl.classList.toggle('is-collapsed', !open);
    }
}

window.toggleChatHistoryGroup = function (groupKey) {
    const container = document.getElementById('chat-history-list');
    if (!container || !groupKey) return;
    const header = Array.from(container.querySelectorAll('.ch-group-header[data-group-key]'))
        .find(el => el.dataset.groupKey === groupKey);
    if (!header) return;
    const nextOpen = header.getAttribute('aria-expanded') !== 'true';
    const stateMap = _loadGroupStateMap();
    stateMap[groupKey] = nextOpen;
    _saveGroupStateMap(stateMap);
    _applyGroupExpandedDom(header, nextOpen);
};

window.toggleAllChatHistoryGroups = function (expand) {
    const container = document.getElementById('chat-history-list');
    if (!container) return;
    const open = Boolean(expand);
    const stateMap = _loadGroupStateMap();
    container.querySelectorAll('.ch-group-header[data-group-key]').forEach((header) => {
        stateMap[header.dataset.groupKey] = open;
        _applyGroupExpandedDom(header, open);
    });
    _saveGroupStateMap(stateMap);
};

window.ensureSessionVisibleInHistory = function (sessionId) {
    const container = document.getElementById('chat-history-list');
    const sessions = window.chatHistoryState?.sessions || [];
    const sess = sessionId ? sessions.find(s => s.id === sessionId) : null;
    const showArchived = Boolean(window.chatHistoryState?.showArchived);
    const todayKey = _localTodayKey();
    const currentMonthKey = _monthKey(todayKey);

    const keysToOpen = [];
    if (sess && !showArchived && Boolean(Number(sess.is_pinned))) {
        keysToOpen.push('pinned');
    } else {
        const dayKey = sess ? (_dayKey(sess.updated_at || sess.created_at || '') || todayKey) : todayKey;
        const mKey = _monthKey(dayKey);
        if (mKey && mKey !== currentMonthKey) {
            keysToOpen.push(`month:${mKey}`);
        }
        keysToOpen.push(`day:${dayKey}`);
    }

    const stateMap = _loadGroupStateMap();
    let changed = false;
    keysToOpen.forEach((k) => {
        if (stateMap[k] !== true) {
            stateMap[k] = true;
            changed = true;
        }
    });
    if (changed) _saveGroupStateMap(stateMap);

    if (!container) return;
    keysToOpen.forEach((k) => {
        const header = Array.from(container.querySelectorAll('.ch-group-header[data-group-key]'))
            .find(el => el.dataset.groupKey === k);
        if (header) _applyGroupExpandedDom(header, true);
    });

    if (sessionId) {
        const item = Array.from(container.querySelectorAll('.history-item[data-id]'))
            .find(el => el.dataset.id === sessionId);
        if (item && typeof item.scrollIntoView === 'function') {
            try { item.scrollIntoView({ block: 'nearest' }); } catch (_) {}
        }
    }
};

function _buildDayGroupHtml(group, activeId, stateMap, todayKey) {
    const key = `day:${group.dayKey || 'unknown'}`;
    const hasActive = Boolean(activeId && group.sessions.some(s => s.id === activeId));
    const defaultOpen = (group.dayKey === todayKey) || hasActive;
    const isOpen = _isGroupOpen(key, defaultOpen, stateMap);
    const bodyHtml = group.sessions.map(s => _renderSessionItemHtml(s, activeId)).join('');
    return _renderCollapsibleGroupHtml({
        groupKey: key,
        labelHtml: escapeHistoryHtml(group.label || group.dayKey || '—'),
        count: group.sessions.length,
        isOpen,
        bodyHtml,
    });
}

function renderSessionList() {
    const container = document.getElementById('chat-history-list');
    if (!container) return;

    const sessions = window.chatHistoryState.sessions;
    const activeId = window.chatHistoryState.activeSessionId;

    if (!sessions.length) {
        container.innerHTML = `<div class="history-empty">${window.I18N?.webui_chat_history_empty || 'No conversations saved'}</div>`;
        window.updateTopbarPinButton();
        return;
    }

    const showArchived = Boolean(window.chatHistoryState.showArchived);
    const pinnedSessions = showArchived ? [] : sessions.filter(s => Boolean(Number(s.is_pinned)));
    const regularSessions = showArchived ? sessions : sessions.filter(s => !Number(s.is_pinned));
    const stateMap = _loadGroupStateMap();
    const todayKey = _localTodayKey();
    const currentMonthKey = _monthKey(todayKey);

    let html = '';
    if (pinnedSessions.length > 0) {
        const pinnedLabel = escapeHistoryHtml(window.I18N?.webui_chat_pinned_group || 'Pinned');
        const pinnedOpen = _isGroupOpen('pinned', true, stateMap);
        html += _renderCollapsibleGroupHtml({
            groupKey: 'pinned',
            labelHtml: `<i class="fas fa-thumbtack"></i> ${pinnedLabel}`,
            count: pinnedSessions.length,
            extraHeaderCls: 'is-pinned',
            isOpen: pinnedOpen,
            bodyHtml: pinnedSessions.map(s => _renderSessionItemHtml(s, activeId)).join(''),
        });
    }

    const dayGroups = [];
    const dayMap = {};
    regularSessions.forEach(s => {
        const key = _dayKey(s.updated_at || s.created_at || '');
        if (!dayMap[key]) {
            dayMap[key] = { dayKey: key, label: _dateSeparatorLabel(key), sessions: [] };
            dayGroups.push(dayMap[key]);
        }
        dayMap[key].sessions.push(s);
    });

    const recentDays = [];
    const olderMonths = [];
    const monthMap = {};
    dayGroups.forEach(group => {
        const mKey = _monthKey(group.dayKey);
        if (mKey === currentMonthKey) {
            recentDays.push(group);
        } else {
            const bucketKey = mKey || 'unknown';
            if (!monthMap[bucketKey]) {
                monthMap[bucketKey] = { monthKey: bucketKey, label: _monthLabel(bucketKey), days: [], totalCount: 0 };
                olderMonths.push(monthMap[bucketKey]);
            }
            monthMap[bucketKey].days.push(group);
            monthMap[bucketKey].totalCount += group.sessions.length;
        }
    });

    recentDays.forEach(group => {
        html += _buildDayGroupHtml(group, activeId, stateMap, todayKey);
    });

    olderMonths.forEach(month => {
        const mGroupKey = `month:${month.monthKey}`;
        const hasActive = Boolean(activeId && month.days.some(d => d.sessions.some(s => s.id === activeId)));
        const mOpen = _isGroupOpen(mGroupKey, hasActive, stateMap);
        const daysHtml = month.days.map(d => _buildDayGroupHtml(d, activeId, stateMap, todayKey)).join('');
        html += _renderCollapsibleGroupHtml({
            groupKey: mGroupKey,
            labelHtml: `<i class="fas fa-calendar-alt"></i> ${escapeHistoryHtml(month.label)}`,
            count: month.totalCount,
            extraHeaderCls: 'is-month',
            containerCls: 'ch-month-group',
            bodyCls: 'ch-month-body',
            isOpen: mOpen,
            bodyHtml: daysHtml,
        });
    });

    container.innerHTML = html;
    window.updateTopbarPinButton();
    if (typeof window.updateChatSessionLeds === 'function') {
        window.updateChatSessionLeds();
    }
}

window.renderSessionList = renderSessionList;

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

// ── Chat history frame resize handle ────────────────────────────────────────
const _HISTORY_DEFAULT_MAX_HEIGHT = 260;
const _HISTORY_MIN_HEIGHT = 96;
const _HISTORY_MAX_HEIGHT_CAP = 760;
const _HISTORY_HEIGHT_KEY = 'hecos_chat_history_height';

function _clampHistoryHeight(rawHeight) {
    const num = Number(rawHeight);
    if (!Number.isFinite(num)) return null;
    const viewportCap = Math.max(260, Math.min(_HISTORY_MAX_HEIGHT_CAP, (window.innerHeight || 900) - 160));
    return Math.round(Math.min(viewportCap, Math.max(_HISTORY_MIN_HEIGHT, num)));
}

window.applyChatHistoryHeight = function (heightPx) {
    const list = document.getElementById('chat-history-list');
    const clamped = _clampHistoryHeight(heightPx);
    if (!list || clamped === null) return null;
    list.style.height = `${clamped}px`;
    list.style.maxHeight = `${clamped}px`;
    return clamped;
};

window.resetChatHistoryHeight = function () {
    const list = document.getElementById('chat-history-list');
    if (list) {
        list.style.height = '';
        list.style.maxHeight = `${_HISTORY_DEFAULT_MAX_HEIGHT}px`;
    }
    try { localStorage.removeItem(_HISTORY_HEIGHT_KEY); } catch (_) {}
};

window.initChatHistoryResizeHandle = function () {
    const handle = document.getElementById('chat-history-resize-handle');
    const list = document.getElementById('chat-history-list');
    if (!handle || !list || handle.dataset.resizeBound === '1') return;
    handle.dataset.resizeBound = '1';

    try {
        const saved = localStorage.getItem(_HISTORY_HEIGHT_KEY);
        if (saved !== null) window.applyChatHistoryHeight(saved);
    } catch (_) {}

    let dragging = false;
    let startY = 0;
    let startHeight = _HISTORY_DEFAULT_MAX_HEIGHT;
    let moved = false;

    const finishDrag = (persist) => {
        if (!dragging) return;
        dragging = false;
        handle.classList.remove('is-dragging');
        document.body.style.userSelect = '';
        document.body.style.cursor = '';
        if (persist && moved) {
            const currentH = _clampHistoryHeight(list.getBoundingClientRect().height);
            if (currentH !== null) {
                try { localStorage.setItem(_HISTORY_HEIGHT_KEY, String(currentH)); } catch (_) {}
            }
        }
    };

    handle.addEventListener('pointerdown', (e) => {
        if (e.pointerType === 'mouse' && e.button !== 0) return;
        e.preventDefault();
        dragging = true;
        moved = false;
        startY = e.clientY;
        startHeight = list.getBoundingClientRect().height || _HISTORY_DEFAULT_MAX_HEIGHT;
        handle.classList.add('is-dragging');
        document.body.style.userSelect = 'none';
        document.body.style.cursor = 'ns-resize';
    });

    window.addEventListener('pointermove', (e) => {
        if (!dragging) return;
        const deltaY = e.clientY - startY;
        if (Math.abs(deltaY) >= 2) moved = true;
        window.applyChatHistoryHeight(startHeight + deltaY);
    });

    window.addEventListener('pointerup', () => finishDrag(true));
    window.addEventListener('pointercancel', () => finishDrag(false));

    handle.addEventListener('dblclick', (e) => {
        e.preventDefault();
        e.stopPropagation();
        finishDrag(false);
        window.resetChatHistoryHeight();
    });
};

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => window.initChatHistoryResizeHandle());
} else {
    window.initChatHistoryResizeHandle();
}
