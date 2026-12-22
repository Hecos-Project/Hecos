/**
 * ch_state.js
 * ─────────────────────────────────────────────────────────────────────────────
 * Hecos Chat History — State, API & Init
 * ─────────────────────────────────────────────────────────────────────────────
 */

window.chatHistoryState = {
    sessions: [],
    activeSessionId: null,
    activeMode: 'normal',
    chatModeHasMessages: false,  // true after first message → mode picker locks
    showArchived: false,
    isUIRendered: false
};

// ─── API helpers ──────────────────────────────────────────────────────────────

async function _historyGet(url, opts = {}) {
    if (window.HECOS_DEBUG) console.log(`[HISTORY-DEBUG] GET Request to: ${url}`);
    try {
        const r = await fetch(url, { cache: 'no-store', ...opts });
        const data = await r.json();
        return data;
    } catch (e) {
        if (e && e.name === 'AbortError') {
            return { ok: false, aborted: true, error: 'aborted' };
        }
        if (window.HECOS_DEBUG) console.error(`[HISTORY-DEBUG] GET Error:`, e);
        return { ok: false, error: e.message };
    }
}

async function _historyPost(url, body = {}, method = 'POST') {
    if (window.HECOS_DEBUG) console.log(`[HISTORY-DEBUG] ${method} Request to: ${url}`);
    try {
        const r = await fetch(url, {
            method,
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        });
        const data = await r.json();
        return data;
    } catch (e) {
        if (window.HECOS_DEBUG) console.error(`[HISTORY-DEBUG] ${method} Error:`, e);
        return { ok: false, error: e.message };
    }
}

// Ensure these are globally accessible for siblings
window._historyGet = _historyGet;
window._historyPost = _historyPost;

// ─── Init ─────────────────────────────────────────────────────────────────────

document.addEventListener('DOMContentLoaded', async () => {
    const localSid   = localStorage.getItem('hecos_active_session_id');
    const storedBoot = localStorage.getItem('hecos_server_boot_id');

    // 1. Check current server active session & server boot_id
    const res          = await _historyGet('/api/chat/sessions/active');
    const serverBootId = (res && res.boot_id) ? String(res.boot_id) : '';
    const isRestart    = Boolean(serverBootId && storedBoot !== serverBootId);

    if (serverBootId) {
        localStorage.setItem('hecos_server_boot_id', serverBootId);
    }

    const defMode = window.getDefaultPrivacyMode ? window.getDefaultPrivacyMode() : 'normal';
    let targetSid = null;

    if (isRestart) {
        // Fresh server boot: reuse an existing empty auto-titled chat if present
        // instead of creating empty-chat spam on every restart.
        if (typeof window.newChatSession === 'function') {
            await window.newChatSession(defMode, { reuseEmpty: true });
            return;
        }
        const created = await _historyPost('/api/chat/sessions', {
            title: null,
            privacy_mode: defMode,
            reuse_empty: true,
        });
        if (created.ok && created.session_id) {
            targetSid = created.session_id;
            localStorage.setItem('hecos_active_session_id', targetSid);
        }
    } else if (res.ok && res.session_id) {
        // Same server run (browser refresh): keep active session and hydrate its messages
        targetSid = res.session_id;
        localStorage.setItem('hecos_active_session_id', targetSid);
    } else if (localSid) {
        console.log(`[HISTORY] Server lost active session. Attempting to reclaim: ${localSid}`);
        const reclaim = await _historyPost('/api/chat/sessions/active', { session_id: localSid });
        if (reclaim.ok && reclaim.session_id) {
            targetSid = reclaim.session_id;
        } else {
            const created = await _historyPost('/api/chat/sessions', { title: null, privacy_mode: defMode });
            if (created.ok && created.session_id) {
                targetSid = created.session_id;
                localStorage.setItem('hecos_active_session_id', targetSid);
            }
        }
    } else {
        // No session anywhere: create fresh using configured default privacy mode
        const created = await _historyPost('/api/chat/sessions', { title: null, privacy_mode: defMode });
        if (created.ok && created.session_id) {
            targetSid = created.session_id;
            localStorage.setItem('hecos_active_session_id', targetSid);
        }
    }

    if (window.loadChatSessions) await window.loadChatSessions();

    const activeId = targetSid || window.chatHistoryState.activeSessionId;
    if (activeId && !window.chatHistoryState.isUIRendered && typeof window.activateChatSession === 'function') {
        await window.activateChatSession(activeId);
    }
});
