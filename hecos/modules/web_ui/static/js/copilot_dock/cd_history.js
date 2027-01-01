/**
 * cd_history.js — Per-context persistent session history API & dropdown UI for Hecos Copilot Dock.
 */
window.HecosCopilotHistory = (function () {
  'use strict';

  const esc = (s) => (window.HecosCopilotMarkdown ? window.HecosCopilotMarkdown.escapeHtml(s) : String(s || ''));
  let _sessionsByCtx = {};
  let _activeIdByCtx = {};

  function _renderSelect(ctxId) {
    const sel = document.getElementById('hcd-session-select');
    if (!sel) return;
    const list = _sessionsByCtx[ctxId] || [];
    const activeId = _activeIdByCtx[ctxId] || '';
    if (!list.length) {
      sel.innerHTML = '<option value="">New Session</option>';
      return;
    }
    sel.innerHTML = list.map((s) => {
      const cnt = Number(s.message_count || 0);
      const label = `${s.title || 'New Session'}${cnt ? ` (${cnt})` : ''}`;
      return `<option value="${esc(s.id)}">${esc(label)}</option>`;
    }).join('');
    if (activeId && list.some((s) => s.id === activeId)) {
      sel.value = activeId;
    }
  }

  async function loadContext(ctxId) {
    try {
      const res = await fetch(`/api/copilot/history?context_id=${encodeURIComponent(ctxId)}`, { cache: 'no-store' });
      if (!res.ok) return { sessionId: '', messages: [] };
      const data = await res.json();
      _sessionsByCtx[ctxId] = Array.isArray(data.sessions) ? data.sessions : [];
      _activeIdByCtx[ctxId] = String(data.active_session_id || '');
      _renderSelect(ctxId);
      const msgs = (data.active_session && Array.isArray(data.active_session.messages))
        ? data.active_session.messages
        : [];
      return { sessionId: _activeIdByCtx[ctxId], messages: msgs };
    } catch (_) {
      return { sessionId: '', messages: [] };
    }
  }

  async function createNew(ctxId) {
    try {
      const res = await fetch('/api/copilot/history/new', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ context_id: ctxId }),
      });
      if (!res.ok) return '';
      const data = await res.json();
      _sessionsByCtx[ctxId] = Array.isArray(data.sessions) ? data.sessions : [];
      _activeIdByCtx[ctxId] = String((data.session && data.session.id) || data.active_session_id || '');
      _renderSelect(ctxId);
      return _activeIdByCtx[ctxId];
    } catch (_) {
      return '';
    }
  }

  async function switchSession(ctxId, sessionId) {
    if (!sessionId) return [];
    try {
      const res = await fetch(`/api/copilot/history/${encodeURIComponent(sessionId)}?context_id=${encodeURIComponent(ctxId)}`, { cache: 'no-store' });
      if (!res.ok) return [];
      const data = await res.json();
      _activeIdByCtx[ctxId] = sessionId;
      _renderSelect(ctxId);
      return (data.session && Array.isArray(data.session.messages)) ? data.session.messages : [];
    } catch (_) {
      return [];
    }
  }

  async function saveMessages(ctxId, sessionId, messages) {
    try {
      const res = await fetch(`/api/copilot/history/${encodeURIComponent(sessionId || 'auto')}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ context_id: ctxId, messages: messages || [] }),
      });
      if (!res.ok) return sessionId || '';
      const data = await res.json();
      _sessionsByCtx[ctxId] = Array.isArray(data.sessions) ? data.sessions : [];
      _activeIdByCtx[ctxId] = String((data.session && data.session.id) || data.active_session_id || sessionId || '');
      _renderSelect(ctxId);
      return _activeIdByCtx[ctxId];
    } catch (_) {
      return sessionId || '';
    }
  }

  async function removeSession(ctxId, sessionId) {
    if (!sessionId) return { sessionId: '', messages: [] };
    try {
      const res = await fetch(`/api/copilot/history/${encodeURIComponent(sessionId)}?context_id=${encodeURIComponent(ctxId)}`, {
        method: 'DELETE',
        credentials: 'same-origin',
      });
      if (!res.ok) return { sessionId: '', messages: [] };
      const data = await res.json();
      _sessionsByCtx[ctxId] = Array.isArray(data.sessions) ? data.sessions : [];
      _activeIdByCtx[ctxId] = String(data.active_session_id || '');
      _renderSelect(ctxId);
      const msgs = (data.active_session && Array.isArray(data.active_session.messages))
        ? data.active_session.messages
        : [];
      return { sessionId: _activeIdByCtx[ctxId], messages: msgs };
    } catch (_) {
      return { sessionId: '', messages: [] };
    }
  }

  function getActiveId(ctxId) { return _activeIdByCtx[ctxId] || ''; }

  function bindEvents({ getContextId, onSelect, onNew, onDelete }) {
    const sel = document.getElementById('hcd-session-select');
    if (sel && !sel._hcdBound) {
      sel._hcdBound = true;
      sel.addEventListener('change', () => {
        if (typeof onSelect === 'function') onSelect(sel.value);
      });
    }
    const newBtn = document.getElementById('hcd-session-new');
    if (newBtn && !newBtn._hcdBound) {
      newBtn._hcdBound = true;
      newBtn.addEventListener('click', () => {
        if (typeof onNew === 'function') onNew();
      });
    }
    const delBtn = document.getElementById('hcd-session-del');
    if (delBtn && !delBtn._hcdBound) {
      delBtn._hcdBound = true;
      delBtn.addEventListener('click', () => {
        if (typeof onDelete === 'function') onDelete(getActiveId(getContextId()));
      });
    }
  }

  return { loadContext, createNew, switchSession, saveMessages, removeSession, getActiveId, bindEvents, renderSelect: _renderSelect };
})();
