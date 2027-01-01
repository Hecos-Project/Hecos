/**
 * ch_actions.js
 * ─────────────────────────────────────────────────────────────────────────────
 * Hecos Chat History — User Actions and Interactions
 * ─────────────────────────────────────────────────────────────────────────────
 */

let _newChatSeq = 0;
let _activateSeq = 0;
let _activateAbortCtrl = null;

function _applyOptimisticActiveItem(sessionId, isSwitching = false) {
    const list = document.getElementById('chat-history-list');
    if (!list) return;
    list.querySelectorAll('.history-item.active, .history-item.is-switching').forEach((el) => {
        el.classList.remove('active', 'is-switching');
    });
    if (!sessionId) return;
    const target = Array.from(list.querySelectorAll('.history-item[data-id]'))
        .find((el) => el.dataset.id === sessionId);
    if (target) {
        target.classList.add('active');
        if (isSwitching) target.classList.add('is-switching');
    }
}

function _abortPendingActivation() {
    _activateSeq += 1;
    if (_activateAbortCtrl) {
        try { _activateAbortCtrl.abort(); } catch (_) {}
        _activateAbortCtrl = null;
    }
}

function _syncArchiveControlsToActiveView() {
    const btn = document.getElementById('toggle-archive-btn');
    if (btn) {
        btn.textContent = '📂';
        btn.title = window.I18N?.webui_chat_archive_open || 'Open Archive';
        btn.style.opacity = '0.5';
    }
    const delBtn = document.getElementById('ch-delete-all-btn');
    const newChatBtn = document.getElementById('ch-new-chat-btn');
    if (delBtn) {
        delBtn.innerHTML = '<i class="fas fa-archive"></i>';
        delBtn.title = window.I18N?.webui_chat_archive_all_title || 'Archive all active';
    }
    if (newChatBtn) {
        newChatBtn.innerHTML = '<span class="icon"><i class="fas fa-comment-dots"></i></span> <span class="ch-new-chat-text">' + (window.I18N?.webui_chat_new || 'Nuova Chat') + '</span>';
        newChatBtn.style.pointerEvents = 'auto';
        newChatBtn.style.opacity = '1';
        newChatBtn.style.background = '';
    }
}

function _buildOptimisticSession(res, privMode) {
    if (res.session && res.session.id) return res.session;
    const now = new Date();
    const p = n => String(n).padStart(2, '0');
    const stamp = `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())} ${p(now.getHours())}:${p(now.getMinutes())}:${p(now.getSeconds())}`;
    return {
        id: res.session_id,
        title: `Chat ${p(now.getDate())}/${p(now.getMonth() + 1)}/${now.getFullYear()} ${p(now.getHours())}:${p(now.getMinutes())}`,
        created_at: stamp,
        updated_at: stamp,
        privacy_mode: privMode,
        is_incognito: privMode === 'incognito' ? 1 : 0,
        is_archived: 0,
        is_pinned: 0,
        chat_message_count: 0,
        proactive_message_count: 0,
        message_count: 0,
    };
}

window.newChatSession = async function (mode = null, opts = {}) {
    _abortPendingActivation();
    const seq = ++_newChatSeq;
    const defaultMode = window.getDefaultPrivacyMode ? window.getDefaultPrivacyMode() : 'normal';
    const privMode = window.normalizePrivacyMode ? window.normalizePrivacyMode(mode || defaultMode) : (mode || defaultMode);
    const reuseEmpty = opts && opts.reuseEmpty !== undefined ? Boolean(opts.reuseEmpty) : true;
    const res = await window._historyPost('/api/chat/sessions', {
        privacy_mode: privMode,
        reuse_empty: reuseEmpty,
    });
    
    if (!res.ok) {
        alert(`Errore creazione sessione: ${res.error || 'Unknown'}`);
        return;
    }

    if (seq !== _newChatSeq) return;

    window.chatHistoryState.activeSessionId     = res.session_id;
    window.chatHistoryState.activeMode          = privMode;
    window.chatHistoryState.chatModeHasMessages = false;
    if (window.chatHistoryState.showArchived) {
        window.chatHistoryState.showArchived = false;
        _syncArchiveControlsToActiveView();
    }
    localStorage.setItem('hecos_active_session_id', res.session_id);
    window.chatHistoryState.isUIRendered = true;

    // Render the new tab immediately in the sidebar without waiting on secondary fetches
    const newSessObj = _buildOptimisticSession(res, privMode);
    const existingList = Array.isArray(window.chatHistoryState.sessions) ? window.chatHistoryState.sessions : [];
    if (!existingList.some(s => s && s.id === res.session_id)) {
        window.chatHistoryState.sessions = [newSessObj, ...existingList];
    }
    if (typeof window.ensureSessionVisibleInHistory === 'function') {
        window.ensureSessionVisibleInHistory(res.session_id);
    }
    if (typeof window.renderSessionList === 'function') {
        window.renderSessionList();
    }
    if (typeof window.ensureSessionVisibleInHistory === 'function') {
        window.ensureSessionVisibleInHistory(res.session_id);
    }

    if (window._clearChatDOM) window._clearChatDOM();
    else if (window.clearChat) {
        window._clearChatDOM = window.clearChat;
        window.chatArea && (window.chatArea.innerHTML = '');
    }

    try {
        if (window.Presenter && typeof window.Presenter.loadSessionFeed === 'function') {
            window.Presenter.loadSessionFeed(res.session_id, true);
        } else if (window.Presenter && typeof window.Presenter.updatePlaybookStatus === 'function') {
            window.Presenter.updatePlaybookStatus(false);
        }
    } catch (e) {
        console.warn('[HISTORY] Presenter feed sync failed on new chat:', e);
    }

    if (window.loadChatSessions) {
        await window.loadChatSessions();
        if (typeof window.ensureSessionVisibleInHistory === 'function') {
            window.ensureSessionVisibleInHistory(res.session_id);
        }
    }

    // Reset Soul Forge / overrides panel without blocking sidebar rendering
    if (window.soLoadActiveSessionState) {
        Promise.resolve(window.soLoadActiveSessionState()).catch((e) => {
            console.warn('[HISTORY] soLoadActiveSessionState failed on new chat:', e);
        });
    }
    if (window.HecosChatStatus && typeof window.HecosChatStatus.syncActiveViewControls === 'function') {
        window.HecosChatStatus.syncActiveViewControls();
    }
    if (window.ActionPlanChat && typeof window.ActionPlanChat.clear === 'function') {
        window.ActionPlanChat.clear();
    }
    if (window.HecosChatSearch && typeof window.HecosChatSearch.clearHighlights === 'function') {
        window.HecosChatSearch.clearHighlights();
    }
    if (typeof window.updateProactiveToolbarBadge === 'function') {
        window.updateProactiveToolbarBadge();
    }
};


window.activateChatSession = async function (sessionId) {
    if (!sessionId) return;
    if (sessionId === window.chatHistoryState.activeSessionId && window.chatHistoryState.isUIRendered) {
        _applyOptimisticActiveItem(sessionId, false);
        return;
    }

    const prevActiveId = window.chatHistoryState.activeSessionId;
    _abortPendingActivation();
    const seq = _activateSeq;
    const ctrl = typeof AbortController === 'function' ? new AbortController() : null;
    _activateAbortCtrl = ctrl;

    // Immediately highlight ONLY the clicked tab so switching feels instant
    // and two tabs never stay highlighted as active simultaneously.
    _applyOptimisticActiveItem(sessionId, true);

    const res = await window._historyGet(
        `/api/chat/sessions/${sessionId}/messages`,
        ctrl ? { signal: ctrl.signal } : {}
    );
    if (seq !== _activateSeq || res.aborted) return;
    _activateAbortCtrl = null;

    if (!res.ok) {
        _applyOptimisticActiveItem(prevActiveId, false);
        alert(`Errore caricamento messaggi: ${res.error || 'Unknown'}`);
        return;
    }

    const session = window.chatHistoryState.sessions.find(s => s.id === sessionId);
    const rawMode = session?.privacy_mode || 'normal';
    const mode    = window.normalizePrivacyMode ? window.normalizePrivacyMode(rawMode) : rawMode;

    // Update client state and render immediately before secondary network sync
    window.chatHistoryState.activeSessionId     = sessionId;
    window.chatHistoryState.activeMode          = mode;
    window.chatHistoryState.chatModeHasMessages = (res.messages || []).length > 0;
    localStorage.setItem('hecos_active_session_id', sessionId);
    _applyOptimisticActiveItem(sessionId, false);

    if (window._clearChatDOM) window._clearChatDOM();
    else if (window.chatArea) window.chatArea.innerHTML = '';

    if (window.renderHistoryMessages) window.renderHistoryMessages(res.messages || []);

    const overlay = document.getElementById('mobile-overlay');
    if (overlay && overlay.classList.contains('active')) {
        const sidebar = document.getElementById('sidebar');
        if (sidebar) sidebar.classList.remove('open');
        overlay.classList.remove('active');
    }

    // Sync active session server-side, then refresh sidebar & side panels without blocking
    await window._historyPost('/api/chat/sessions/active', { session_id: sessionId, privacy_mode: mode });
    if (seq !== _activateSeq) return;

    if (window.soLoadActiveSessionState) {
        Promise.resolve(window.soLoadActiveSessionState()).catch(() => {});
    }

    // Load the Presenter feed for the switched-to session
    if (window.Presenter && typeof window.Presenter.loadSessionFeed === 'function') {
        window.Presenter.loadSessionFeed(sessionId, false);
    } else if (window.Presenter && typeof window.Presenter.updatePlaybookStatus === 'function') {
        window.Presenter.updatePlaybookStatus(false);
    }

    if (window.loadChatSessions) {
        Promise.resolve(window.loadChatSessions()).then(() => {
            if (seq !== _activateSeq) return;
            _applyOptimisticActiveItem(sessionId, false);
            if (typeof window.ensureSessionVisibleInHistory === 'function') {
                window.ensureSessionVisibleInHistory(sessionId);
            }
        }).catch(() => {});
    } else if (typeof window.ensureSessionVisibleInHistory === 'function') {
        window.ensureSessionVisibleInHistory(sessionId);
    }
    if (window.HecosChatStatus && typeof window.HecosChatStatus.syncActiveViewControls === 'function') {
        window.HecosChatStatus.syncActiveViewControls();
    }
    if (window.AgentResume && typeof window.AgentResume.refreshBanner === 'function') {
        window.AgentResume.refreshBanner(sessionId);
    }
    if (window.ActionPlanChat && typeof window.ActionPlanChat.refreshForSession === 'function') {
        window.ActionPlanChat.refreshForSession(sessionId);
    }
};

window.pinChatSession = async function (e, sessionId, pinnedState) {
    if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
    if (!sessionId) return;
    const payload = typeof pinnedState === 'boolean' ? { pinned: pinnedState } : {};
    await window._historyPost(`/api/chat/sessions/${sessionId}/pin`, payload);
    await window.loadChatSessions();
};

window.archiveChatSession = async function (e, sessionId, archiveState = true) {
    e.stopPropagation();
    
    await window._historyPost(`/api/chat/sessions/${sessionId}/archive`, { archived: archiveState });
    
    if (archiveState && window.chatHistoryState.activeSessionId === sessionId) {
        if (window._clearChatDOM) window._clearChatDOM();
        else if (window.chatArea) window.chatArea.innerHTML = '';
        window.chatHistoryState.activeSessionId = null;
    }
    
    await window.loadChatSessions();
    
    if (archiveState && !window.chatHistoryState.sessions.find(s => s.id === window.chatHistoryState.activeSessionId)) {
        if (window.chatHistoryState.sessions.length > 0) {
            await window.activateChatSession(window.chatHistoryState.sessions[0].id);
        } else {
            await window.newChatSession();
        }
    }
};

window.toggleShowArchived = async function() {
    window.chatHistoryState.showArchived = !window.chatHistoryState.showArchived;
    const btn = document.getElementById('toggle-archive-btn');
    if (btn) {
        btn.textContent = window.chatHistoryState.showArchived ? '💬' : '📂';
        btn.title = window.chatHistoryState.showArchived 
            ? (window.I18N?.webui_chat_archive_view_active || 'View Active Chats') 
            : (window.I18N?.webui_chat_archive_open || 'Open Archive');
        btn.style.opacity = window.chatHistoryState.showArchived ? '1' : '0.5';
    }
    
    // Update the Delete All button and New Chat button based on context
    const delBtn = document.getElementById('ch-delete-all-btn');
    const newChatBtn = document.getElementById('ch-new-chat-btn');
    
    if (delBtn) {
        if (window.chatHistoryState.showArchived) {
            delBtn.innerHTML = '<i class="fas fa-trash-alt"></i>';
            delBtn.title = window.I18N?.webui_chat_delete_all_title || 'Delete all archived forever';
            
            if(newChatBtn) {
                newChatBtn.innerHTML = '<span class="icon"><i class="fas fa-folder-open"></i></span> ' + (window.I18N?.webui_chat_archive_label || 'ARCHIVE MODE');
                newChatBtn.style.pointerEvents = 'none';
                newChatBtn.style.opacity = '0.7';
                newChatBtn.style.background = 'rgba(255,255,255,0.05)';
            }
        } else {
            delBtn.innerHTML = '<i class="fas fa-archive"></i>';
            delBtn.title = window.I18N?.webui_chat_archive_all_title || 'Archive all active';
            
            if(newChatBtn) {
                newChatBtn.innerHTML = '<span class="icon"><i class="fas fa-comment-dots"></i></span> ' + (window.I18N?.webui_chat_new || 'Nuova Chat');
                newChatBtn.style.pointerEvents = 'auto';
                newChatBtn.style.opacity = '1';
                newChatBtn.style.background = '';
            }
        }
    }
    
    await window.loadChatSessions();
    if (window.HecosChatStatus && typeof window.HecosChatStatus.syncActiveViewControls === 'function') {
        window.HecosChatStatus.syncActiveViewControls();
    }
    if (window.ActionPlanChat && typeof window.ActionPlanChat.clear === 'function') {
        window.ActionPlanChat.clear();
    }
    if (window.HecosChatSearch && typeof window.HecosChatSearch.clearHighlights === 'function') {
        window.HecosChatSearch.clearHighlights();
    }
    if (typeof window.updateProactiveToolbarBadge === 'function') {
        window.updateProactiveToolbarBadge();
    }
};

window.deleteChatSession = async function (e, sessionId) {
    e.stopPropagation();
    if (!confirm(window.I18N?.webui_chat_delete_confirm || 'Delete this conversation?')) return;
    
    await window._historyPost(`/api/chat/sessions/${sessionId}`, {}, 'DELETE');
    
    if (window.chatHistoryState.activeSessionId === sessionId) {
        if (window._clearChatDOM) window._clearChatDOM();
        else if (window.chatArea) window.chatArea.innerHTML = '';
        window.chatHistoryState.activeSessionId = null;
    }
    await window.loadChatSessions();
    
    if (window.chatHistoryState.sessions.length === 0) {
        await window.newChatSession();
    } else if (!window.chatHistoryState.activeSessionId) {
        await window.activateChatSession(window.chatHistoryState.sessions[0].id);
    }
};

window.deleteAllChatSessions = async function (e) {
    if (e) e.stopPropagation();
    
    const isArchiveView = window.chatHistoryState.showArchived;
    
    if (isArchiveView) {
        const res = await window._historyPost(`/api/chat/sessions/delete-archived`, {}, 'DELETE');
        if (res.ok) {
            if (window._clearChatDOM) window._clearChatDOM();
            else if (window.chatArea) window.chatArea.innerHTML = '';
            window.chatHistoryState.activeSessionId = null;
            await window.loadChatSessions();
            await window.newChatSession();
        } else {
            alert('Errore durante l\'eliminazione: ' + res.error);
        }
    } else {
        const res = await window._historyPost(`/api/chat/sessions/archive-all`, {}, 'POST');
        if (res.ok) {
            if (window._clearChatDOM) window._clearChatDOM();
            else if (window.chatArea) window.chatArea.innerHTML = '';
            window.chatHistoryState.activeSessionId = null;
            await window.loadChatSessions();
            await window.newChatSession();
        } else {
            alert('Errore durante l\'archiviazione: ' + res.error);
        }
    }
};

window.startRenameSession = async function (e, sessionId) {
    if (e) e.stopPropagation();
    
    // Find the title element for this session item
    let titleEl = null;
    try {
        const el = e && e.target;
        const item = el && el.closest('.history-item');
        if (item) titleEl = item.querySelector('.history-title');
    } catch (_) {}
    
    // Fallback: find by data-id
    if (!titleEl) {
        const item = document.querySelector(`.history-item[data-id="${sessionId}"]`);
        if (item) titleEl = item.querySelector('.history-title');
    }
    
    if (!titleEl) return;
    
    // Already editing?
    if (titleEl.querySelector('input')) return;
    
    const originalTitle = titleEl.textContent.trim();
    
    // Build inline input + voice dictation mic button
    const wrap = document.createElement('div');
    wrap.style.cssText = 'display:flex;align-items:center;gap:4px;width:100%;';

    const input = document.createElement('input');
    input.type = 'text';
    input.value = originalTitle;
    input.className = 'history-title-input';
    input.style.cssText = 'flex:1 1 auto;min-width:0;width:100%;background:transparent;border:none;border-bottom:1px solid var(--accent,#7c6cf8);outline:none;color:inherit;font:inherit;padding:0;';

    const micBtn = document.createElement('button');
    micBtn.type = 'button';
    micBtn.className = 'history-rename-mic-btn';
    micBtn.title = window.I18N?.webui_chat_rename_mic_tip || 'Dictate new chat name';
    micBtn.style.cssText = 'flex-shrink:0;width:20px;height:20px;border:none;border-radius:4px;background:rgba(255,255,255,0.08);color:var(--muted,#94a3b8);cursor:pointer;display:inline-flex;align-items:center;justify-content:center;font-size:10px;padding:0;';
    micBtn.innerHTML = '<i class="fas fa-microphone"></i>';

    wrap.appendChild(input);
    wrap.appendChild(micBtn);
    titleEl.textContent = '';
    titleEl.appendChild(wrap);
    input.focus();
    input.select();

    let saved = false;
    let micActive = false;
    let mediaStream = null;
    let recorder = null;
    let audioChunks = [];

    function stopTracks() {
        if (mediaStream) {
            try { mediaStream.getTracks().forEach(t => t.stop()); } catch (_) {}
            mediaStream = null;
        }
    }

    async function saveRename() {
        if (saved || micActive) return;
        saved = true;
        stopTracks();
        const newTitle = input.value.trim();
        if (newTitle && newTitle !== originalTitle) {
            const res = await window._historyPost(`/api/chat/sessions/${sessionId}`, { title: newTitle, source: 'manual' }, 'PATCH');
            if (res.ok) {
                await window.loadChatSessions();
                return;
            }
        }
        // Restore original if cancelled or unchanged
        titleEl.textContent = originalTitle;
    }

    micBtn.addEventListener('mousedown', (ev) => { ev.preventDefault(); ev.stopPropagation(); });
    micBtn.addEventListener('click', async (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        if (micActive && recorder) {
            micBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i>';
            try { recorder.stop(); } catch (_) { micActive = false; stopTracks(); }
            return;
        }
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
            if (typeof window.showToast === 'function') window.showToast('Microphone unavailable in this browser.', 'warning');
            return;
        }
        if (window.HecosAudioBus) {
            window.HecosAudioBus.stopAll('chat_rename_mic');
            window.HecosAudioBus.claimMic('chat_rename_mic');
        }
        try {
            mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
        } catch (_) {
            if (typeof window.showToast === 'function') window.showToast('Microphone permission denied.', 'warning');
            return;
        }
        audioChunks = [];
        const mime = (typeof MediaRecorder !== 'undefined' && MediaRecorder.isTypeSupported('audio/webm')) ? 'audio/webm' : '';
        recorder = mime ? new MediaRecorder(mediaStream, { mimeType: mime }) : new MediaRecorder(mediaStream);
        micActive = true;
        micBtn.style.color = '#f87171';
        micBtn.style.background = 'rgba(239,68,68,0.2)';
        micBtn.innerHTML = '<i class="fas fa-microphone-lines"></i>';
        recorder.ondataavailable = (d) => { if (d.data && d.data.size > 0) audioChunks.push(d.data); };
        recorder.onstop = async () => {
            stopTracks();
            try {
                const rawBlob = new Blob(audioChunks, { type: recorder.mimeType || 'audio/webm' });
                let sendBlob = rawBlob;
                if (typeof window._audioBufferToWav === 'function') {
                    const AudioCtx = window.AudioContext || window.webkitAudioContext;
                    const ctx = new AudioCtx();
                    const buf = await ctx.decodeAudioData(await rawBlob.arrayBuffer());
                    sendBlob = window._audioBufferToWav(buf);
                    try { ctx.close(); } catch (_) {}
                }
                const fd = new FormData();
                fd.append('audio_file', sendBlob, 'rename.wav');
                fd.append('language', 'auto');
                const resp = await fetch('/api/audio/transcribe', { method: 'POST', body: fd });
                const data = await resp.json();
                if (data && data.ok && data.text) {
                    input.value = String(data.text).trim().replace(/[.?!]+$/, '');
                }
            } catch (err) {
                console.warn('[HISTORY] Rename voice transcribe error:', err);
            } finally {
                micActive = false;
                micBtn.style.color = 'var(--muted,#94a3b8)';
                micBtn.style.background = 'rgba(255,255,255,0.08)';
                micBtn.innerHTML = '<i class="fas fa-microphone"></i>';
                input.focus();
                input.select();
            }
        };
        recorder.start();
    });

    input.addEventListener('keydown', function(ev) {
        if (ev.key === 'Enter') { ev.preventDefault(); micActive = false; saveRename(); }
        if (ev.key === 'Escape') { saved = true; micActive = false; stopTracks(); titleEl.textContent = originalTitle; }
        ev.stopPropagation();
    });

    input.addEventListener('blur', () => {
        setTimeout(() => { if (!micActive) saveRename(); }, 120);
    });
    input.addEventListener('click', function(ev) { ev.stopPropagation(); });
};

window.regenerateChatSessionTitle = async function (e, sessionId) {
    if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
    if (!sessionId) return;
    try {
        const res = await window._historyPost(`/api/chat/sessions/${sessionId}/auto_title`, { force: true }, 'POST');
        if (res && res.ok) {
            if (typeof window.showToast === 'function') window.showToast(`Title updated: ${res.title}`, 'success');
            if (typeof window.loadChatSessions === 'function') await window.loadChatSessions();
        } else if (typeof window.showToast === 'function') {
            window.showToast(res?.reason || res?.error || 'Could not regenerate title.', 'warning');
        }
    } catch (err) {
        console.warn('[HISTORY] regenerateChatSessionTitle error:', err);
    }
};

// Live SSE sync when backend renames a session (auto-title, /rename, or voice NL)
window._hecosSSEHandlers = window._hecosSSEHandlers || {};
window._hecosSSEHandlers['session_renamed'] = function (ev) {
    const sid = ev && (ev.session_id || (ev.data && ev.data.session_id));
    const title = ev && (ev.title || (ev.data && ev.data.title));
    if (!sid || !title) return;
    const list = window.chatHistoryState?.sessions;
    if (Array.isArray(list)) {
        const match = list.find(s => s && s.id === sid);
        if (match) match.title = title;
    }
    const item = document.querySelector(`.history-item[data-id="${sid}"] .history-title`);
    if (item && !item.querySelector('input')) {
        item.textContent = title;
    }
};
