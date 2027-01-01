/**
 * cd_core.js — Unified Hecos Copilot Dock Shell.
 * 1 Core UI + N Context Adapters (Flows, NetSearch, General, future studios).
 * Supports Docked, Floating, and Standalone Pop-out (/copilot) with BroadcastChannel sync.
 */
window.HecosCopilot = (function () {
  'use strict';

  const OPEN_KEY = 'hecos_copilot_open_v1';
  const MODE_KEY = 'hecos_copilot_mode_v1';
  const CHANNEL_NAME = 'hecos_copilot_dock';

  const _adapters = {};
  let _contexts = [];
  let _contextConfigs = {};
  let _activeContext = 'general';
  let _histories = {}; // contextId -> [{ role, content, meta }]
  let _sessionIds = {}; // contextId -> active persistent session_id
  let _isPopout = false;
  let _isSending = false;
  let _activeAbort = null;
  let _userAvatarUrl = window.HecosUserAvatar || '';
  let _bc = null;

  function _setSendBusy(busy) {
    _isSending = Boolean(busy);
    const btn = document.getElementById('hcd-send-btn');
    if (!btn) return;
    btn.classList.toggle('is-stop', _isSending);
    btn.innerHTML = _isSending ? '<i class="fas fa-stop"></i>' : '<i class="fas fa-paper-plane"></i>';
    btn.title = _isSending ? 'Stop generation' : 'Send (Enter)';
  }

  function stopGeneration() {
    if (_activeAbort) {
      try { _activeAbort.abort(); } catch (_) {}
      _activeAbort = null;
    }
    _setSendBusy(false);
  }

  async function _persistHistory(ctxId) {
    if (!window.HecosCopilotHistory) return;
    const sid = await window.HecosCopilotHistory.saveMessages(ctxId, _sessionIds[ctxId] || '', _histories[ctxId] || []);
    if (sid) _sessionIds[ctxId] = sid;
  }

  async function _resolveUserAvatar() {
    if (_userAvatarUrl) return;
    try {
      const res = await fetch('/hecos/api/users/me/avatar');
      if (res.ok && res.url && !res.url.includes('/login')) {
        _userAvatarUrl = res.url;
        window.HecosUserAvatar = res.url;
        document.querySelectorAll('#hcd-messages .hcd-msg-user .hcd-avatar').forEach((el) => {
          el.innerHTML = `<img src="${window.HecosCopilotMarkdown.escapeHtml(_userAvatarUrl)}" alt="User" onerror="this.outerHTML='<i class=\\'fas fa-user\\'></i>';">`;
        });
      }
    } catch (_) {}
  }

  try {
    if (typeof BroadcastChannel !== 'undefined') _bc = new BroadcastChannel(CHANNEL_NAME);
  } catch (_) {}

  function _getDock() { return document.getElementById('hecos-copilot-dock'); }

  function bringToFront() {
    const dock = _getDock();
    if (!dock || _isPopout) return;
    if (typeof window.flowsBringToFront === 'function') {
      window.flowsBringToFront(dock);
      return;
    }
    window._hcdHighestZ = Math.min(9890, Math.max(9020, (window._hcdHighestZ || 9020) + 1));
    dock.style.zIndex = String(window._hcdHighestZ);
  }

  function _broadcast(kind, payload) {
    if (!_bc) return;
    try { _bc.postMessage({ kind, payload, context: _activeContext, ts: Date.now() }); } catch (_) {}
  }

  function _saveRemoteConfig(ctxId, patch) {
    return fetch('/api/copilot/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify({ context_id: ctxId, ...patch }),
    }).catch(() => {});
  }

  function registerAdapter(id, adapter) {
    const cid = String(id || '').toLowerCase();
    if (!cid || !adapter) return;
    _adapters[cid] = adapter;
    if (cid === _activeContext) _renderContextChrome();
  }

  function _getAdapter(cid) {
    return _adapters[String(cid || _activeContext).toLowerCase()] || null;
  }

  function _getContextMeta(cid) {
    const key = String(cid || _activeContext).toLowerCase();
    return _contexts.find((c) => c.id === key) || {
      id: key,
      label: key.charAt(0).toUpperCase() + key.slice(1),
      icon: 'fa-comments',
      chat_endpoint: '/api/copilot/chat',
      quick_chips: [],
      supports_presenter: false,
    };
  }

  function _renderContextOptions() {
    const sel = document.getElementById('hcd-context-select');
    if (!sel) return;
    const list = _contexts.length ? _contexts : [
      { id: 'general', label: 'General' },
      { id: 'flows', label: 'Flows' },
      { id: 'netsearch', label: 'NetSearch' },
    ];
    sel.innerHTML = list.map((c) => `<option value="${c.id}">${c.label}</option>`).join('');
    sel.value = _activeContext;
  }

  function _renderContextChrome() {
    const meta = _getContextMeta(_activeContext);
    const adapter = _getAdapter(_activeContext);

    const iconEl = document.getElementById('hcd-context-icon');
    if (iconEl) iconEl.className = `fas ${meta.icon || 'fa-comments'} hcd-logo-icon`;

    const badge = document.getElementById('hcd-context-badge');
    if (badge) badge.textContent = String(meta.label || _activeContext).toUpperCase();

    const sel = document.getElementById('hcd-context-select');
    if (sel) sel.value = _activeContext;

    // Optional slot (e.g. Presenter on NetSearch; hidden on Flows by default)
    const slotEl = document.getElementById('hcd-context-slot');
    if (slotEl) {
      if (adapter && typeof adapter.renderSlot === 'function') {
        const shown = adapter.renderSlot(slotEl);
        slotEl.style.display = shown ? 'block' : 'none';
      } else {
        slotEl.innerHTML = '';
        slotEl.style.display = 'none';
      }
    }

    // Adapter header action buttons
    const actsEl = document.getElementById('hcd-adapter-actions');
    if (actsEl) {
      actsEl.innerHTML = '';
      if (adapter && typeof adapter.renderHeaderActions === 'function') {
        adapter.renderHeaderActions(actsEl);
      }
    }

    // Quick chips
    const chipsEl = document.getElementById('hcd-chips');
    if (chipsEl) {
      const chips = (adapter && Array.isArray(adapter.quickChips)) ? adapter.quickChips : (meta.quick_chips || []);
      chipsEl.innerHTML = '';
      chips.forEach((chip) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'hcd-chip';
        btn.innerHTML = `<i class="fas ${chip.icon || 'fa-comment-dots'}"></i> ${window.HecosCopilotMarkdown.escapeHtml(chip.label)}`;
        btn.onclick = () => send(chip.prompt);
        chipsEl.appendChild(btn);
      });
    }

    // Apply per-context preset & voice settings
    const cCfg = _contextConfigs[_activeContext] || meta.config || { preset_id: 'default', voice_enabled: false };
    window.HecosCopilotPresets?.setSelectedPreset(cCfg.preset_id || 'default');
    window.HecosCopilotVoice?.setEnabled(Boolean(cCfg.voice_enabled));

    if (window.HecosCopilotHistory && !_histories[_activeContext]) {
      window.HecosCopilotHistory.loadContext(_activeContext).then((loaded) => {
        if (loaded.sessionId) _sessionIds[_activeContext] = loaded.sessionId;
        _histories[_activeContext] = loaded.messages || [];
        _renderHistory();
      });
    } else {
      window.HecosCopilotHistory?.renderSelect?.(_activeContext);
    }

    _renderHistory();
  }

  function _appendMessageEl(role, text, meta, histIndex) {
    const box = document.getElementById('hcd-messages');
    if (!box) return null;

    if (role === 'system') {
      const sysEl = document.createElement('div');
      sysEl.className = 'hcd-msg-system';
      sysEl.innerHTML = text;
      box.appendChild(sysEl);
      box.scrollTop = box.scrollHeight;
      return sysEl;
    }

    const row = document.createElement('div');
    row.className = `hcd-msg hcd-msg-${role}`;

    const av = document.createElement('div');
    av.className = 'hcd-avatar';
    if (role === 'user') {
      const usrSrc = window.HecosUserAvatar || _userAvatarUrl;
      if (usrSrc) {
        av.innerHTML = `<img src="${window.HecosCopilotMarkdown.escapeHtml(usrSrc)}" alt="User" onerror="this.outerHTML='<i class=\\'fas fa-user\\'></i>';">`;
      } else {
        av.innerHTML = '<i class="fas fa-user"></i>';
      }
    } else {
      av.innerHTML = window.HecosCopilotPresets?.getAvatarHtml() || '<i class="fas fa-robot"></i>';
    }

    const bubble = document.createElement('div');
    bubble.className = 'hcd-bubble';
    const body = document.createElement('div');
    body.className = 'hcd-bubble-body';
    const adapter = _getAdapter(_activeContext);

    if (role === 'assistant') {
      window.HecosCopilotMarkdown.renderInto(body, text, {
        meta,
        codeBlockActions: adapter && adapter.codeBlockActions,
      });
    } else {
      body.textContent = text;
    }
    bubble.appendChild(body);

    const metaRow = document.createElement('div');
    metaRow.className = 'hcd-bubble-meta';
    if (role === 'assistant' && meta && meta.model) {
      const ms = document.createElement('span');
      ms.className = 'hcd-meta-model';
      ms.textContent = `${meta.persona_name || 'AI'} · ${meta.model}`;
      metaRow.appendChild(ms);
    }

    const acts = document.createElement('div');
    acts.className = 'hcd-msg-acts';

    const _mkAct = (icon, title, onClick, extraCls) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = `hcd-act-btn${extraCls ? ' ' + extraCls : ''}`;
      b.innerHTML = `<i class="fas ${icon}"></i>`;
      b.title = title;
      b.onclick = onClick;
      return b;
    };

    // Copy
    acts.appendChild(_mkAct('fa-copy', 'Copy message', (e) => {
      navigator.clipboard?.writeText(text).then(() => {
        e.currentTarget.innerHTML = '<i class="fas fa-check"></i>';
        setTimeout(() => { e.currentTarget.innerHTML = '<i class="fas fa-copy"></i>'; }, 1200);
      }).catch(() => {});
    }));

    if (role === 'assistant') {
      acts.appendChild(_mkAct('fa-volume-up', 'Listen (TTS)', () => {
        window.HecosCopilotVoice?.speak(text, window.HecosCopilotPresets?.getSelectedPresetId());
      }));
      if (typeof histIndex === 'number') {
        acts.appendChild(_mkAct('fa-rotate-right', 'Regenerate response', () => _regenerateAt(histIndex)));
      }
    } else if (role === 'user' && typeof histIndex === 'number') {
      acts.appendChild(_mkAct('fa-pen', 'Edit & resend', () => _editAndResendAt(histIndex, body)));
    }

    if (typeof histIndex === 'number') {
      acts.appendChild(_mkAct('fa-trash-can', 'Delete message', () => _deleteAt(histIndex), 'is-danger'));
    }

    metaRow.appendChild(acts);
    bubble.appendChild(metaRow);

    row.appendChild(av);
    row.appendChild(bubble);
    box.appendChild(row);
    box.scrollTop = box.scrollHeight;
    return row;
  }

  function _deleteAt(idx) {
    const ctxId = _activeContext;
    const hist = _histories[ctxId] || [];
    if (idx < 0 || idx >= hist.length) return;
    hist.splice(idx, 1);
    _renderHistory();
    _persistHistory(ctxId);
  }

  function _regenerateAt(assistantIdx) {
    if (_isSending) return;
    const ctxId = _activeContext;
    const hist = _histories[ctxId] || [];
    if (assistantIdx <= 0 || assistantIdx >= hist.length) return;
    let userIdx = assistantIdx - 1;
    while (userIdx >= 0 && hist[userIdx].role !== 'user') userIdx -= 1;
    if (userIdx < 0) return;
    const promptText = hist[userIdx].content;
    hist.splice(userIdx);
    _renderHistory();
    send(promptText);
  }

  function _editAndResendAt(userIdx, bodyEl) {
    if (_isSending) return;
    const ctxId = _activeContext;
    const hist = _histories[ctxId] || [];
    if (userIdx < 0 || userIdx >= hist.length || !bodyEl) return;
    const orig = hist[userIdx].content;
    bodyEl.innerHTML = '';
    const ta = document.createElement('textarea');
    ta.className = 'hcd-edit-ta';
    ta.value = orig;
    ta.rows = Math.min(6, Math.max(2, orig.split('\n').length));
    const btnRow = document.createElement('div');
    btnRow.className = 'hcd-edit-btns';
    const saveBtn = document.createElement('button');
    saveBtn.type = 'button';
    saveBtn.className = 'hcd-code-btn is-primary';
    saveBtn.innerHTML = '<i class="fas fa-paper-plane"></i> Resend';
    saveBtn.onclick = () => {
      const next = ta.value.trim();
      if (!next) return;
      hist.splice(userIdx);
      _renderHistory();
      send(next);
    };
    const cancelBtn = document.createElement('button');
    cancelBtn.type = 'button';
    cancelBtn.className = 'hcd-code-btn';
    cancelBtn.textContent = 'Cancel';
    cancelBtn.onclick = () => _renderHistory();
    btnRow.appendChild(saveBtn);
    btnRow.appendChild(cancelBtn);
    bodyEl.appendChild(ta);
    bodyEl.appendChild(btnRow);
    ta.focus();
  }

  function _renderHistory() {
    const box = document.getElementById('hcd-messages');
    if (!box) return;
    box.innerHTML = '';
    const hist = _histories[_activeContext] || [];
    if (!hist.length) {
      const adapter = _getAdapter(_activeContext);
      const greeting = (adapter && adapter.greeting)
        || `Context: <strong>${window.HecosCopilotMarkdown.escapeHtml(_getContextMeta(_activeContext).label)}</strong>. Pick a dedicated Global Preset above — independent from your main Chat deck.`;
      _appendMessageEl('system', greeting);
      return;
    }
    hist.forEach((m, idx) => _appendMessageEl(m.role, m.content, m.meta, idx));
  }

  function appendSystemNotice(html) {
    _appendMessageEl('system', html);
  }

  async function switchContext(nextContextId) {
    const cid = String(nextContextId || 'general').toLowerCase();
    if (!_contexts.some((c) => c.id === cid) && !_adapters[cid]) return;
    _activeContext = cid;
    _renderContextChrome();
    _saveRemoteConfig(cid, { set_active: true });
    _broadcast('context_changed', { context_id: cid });
  }

  async function send(explicitText) {
    if (_isSending) return;
    const inp = document.getElementById('hcd-input');
    const text = String(explicitText !== undefined ? explicitText : (inp ? inp.value : '')).trim();
    if (!text) return;
    if (inp && explicitText === undefined) inp.value = '';

    const ctxId = _activeContext;
    const meta = _getContextMeta(ctxId);
    const adapter = _getAdapter(ctxId);
    const presetId = window.HecosCopilotPresets?.getSelectedPresetId() || 'default';

    if (!_histories[ctxId]) _histories[ctxId] = [];
    const priorHistory = _histories[ctxId].map((h) => ({ role: h.role, content: h.content }));
    const userIdx = _histories[ctxId].length;
    _histories[ctxId].push({ role: 'user', content: text });
    _appendMessageEl('user', text, null, userIdx);
    _persistHistory(ctxId);

    const statusEl = _appendMessageEl('system', `<span class="hcd-status-pill"><i class="fas fa-spinner fa-spin"></i> Thinking...</span>`);
    _activeAbort = new AbortController();
    _setSendBusy(true);

    const payload = {
      context_id: ctxId,
      message: text,
      preset_id: presetId,
      history: priorHistory.slice(-12),
      stream: true,
      ...(adapter && typeof adapter.buildRequestPayload === 'function' ? (adapter.buildRequestPayload() || {}) : {}),
    };

    const endpoint = (adapter && adapter.chatEndpoint) || meta.chat_endpoint || '/api/copilot/chat';
    let replyText = '';
    let replyMeta = {};

    try {
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        signal: _activeAbort.signal,
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.error || `HTTP ${res.status}`);
      }
      const ctype = res.headers.get('content-type') || '';
      if (ctype.includes('text/event-stream') && res.body) {
        const reader = res.body.getReader();
        const dec = new TextDecoder();
        let buf = '';
        let curEvent = 'message';
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buf += dec.decode(value, { stream: true });
          const lines = buf.split('\n');
          buf = lines.pop() || '';
          for (const rawLine of lines) {
            const line = rawLine.trim();
            if (line.startsWith('event:')) {
              curEvent = line.slice(6).trim();
            } else if (line.startsWith('data:')) {
              let evData = null;
              try {
                evData = JSON.parse(line.slice(5).trim());
              } catch (_) { continue; }
              const evType = (evData && evData.type) ? String(evData.type) : curEvent;
              if (evType === 'heartbeat') continue;
              if (evType === 'status' && statusEl && (evData.text || evData.message)) {
                const msgTxt = evData.text || evData.message;
                statusEl.innerHTML = `<span class="hcd-status-pill"><i class="fas fa-spinner fa-spin"></i> ${window.HecosCopilotMarkdown.escapeHtml(msgTxt)}</span>`;
              } else if (evType === 'meta') {
                replyMeta = { ...replyMeta, ...evData };
              } else if ((evType === 'token' || evType === 'chunk') && typeof (evData.text ?? evData.token ?? evData.delta) === 'string') {
                replyText += (evData.text ?? evData.token ?? evData.delta);
              } else if (evType === 'done' || evType === 'complete') {
                if (typeof evData.reply === 'string' && evData.reply) replyText = evData.reply;
                if (typeof evData.response === 'string' && evData.response && !replyText) replyText = evData.response;
                if (evData.yaml_validation) replyMeta.yaml_validation = evData.yaml_validation;
              } else if (evType === 'error') {
                throw new Error(evData.error || evData.message || 'Copilot stream error');
              }
              curEvent = 'message';
            }
          }
        }
      } else {
        const data = await res.json();
        if (!data.ok) throw new Error(data.error || 'Copilot error');
        replyText = data.reply || data.response || '';
        replyMeta = {
          persona_name: data.persona_name,
          model: data.model,
          yaml_validation: data.yaml_validation,
        };
      }

      if (statusEl) statusEl.remove();
      const asstIdx = _histories[ctxId].length;
      _histories[ctxId].push({ role: 'assistant', content: replyText, meta: replyMeta });
      _appendMessageEl('assistant', replyText, replyMeta, asstIdx);
      _persistHistory(ctxId);

      if (window.HecosCopilotVoice?.isEnabled()) {
        window.HecosCopilotVoice.speak(replyText, presetId);
      }
      if (adapter && typeof adapter.onReply === 'function') {
        adapter.onReply(replyText, replyMeta);
      }
    } catch (err) {
      if (statusEl) statusEl.remove();
      if (err && err.name === 'AbortError') {
        _appendMessageEl('system', '<i class="fas fa-stop"></i> Generation stopped.');
      } else {
        _appendMessageEl('system', `<span style="color:#fca5a5;"><i class="fas fa-triangle-exclamation"></i> ${window.HecosCopilotMarkdown.escapeHtml(err.message || String(err))}</span>`);
      }
    } finally {
      _activeAbort = null;
      _setSendBusy(false);
    }
  }

  function open() {
    const dock = _getDock();
    if (!dock) return;
    dock.classList.remove('is-closed');
    bringToFront();
    try { localStorage.setItem(`${OPEN_KEY}_${_activeContext}`, '1'); } catch (_) {}
    document.querySelectorAll('[data-hcd-toggle]').forEach((b) => b.classList.add('is-active'));
  }

  function close() {
    const dock = _getDock();
    if (!dock || _isPopout) return;
    dock.classList.add('is-closed');
    try { localStorage.setItem(`${OPEN_KEY}_${_activeContext}`, '0'); } catch (_) {}
    document.querySelectorAll('[data-hcd-toggle]').forEach((b) => b.classList.remove('is-active'));
  }

  function toggle() {
    const dock = _getDock();
    if (!dock) return;
    if (dock.classList.contains('is-closed')) open();
    else close();
  }

  async function init(opts) {
    const o = opts || {};
    _isPopout = Boolean(o.isPopout);
    const dock = _getDock();
    if (!dock) return;

    _activeContext = String(o.initialContext || dock.dataset.hcdContext || 'general').toLowerCase();
    if (_isPopout) {
      dock.classList.remove('is-closed', 'is-docked', 'is-floating');
      dock.classList.add('is-popout');
    }

    // Bring Copilot above all other studio panels on any click/pointerdown
    if (!_isPopout && !dock._hcdFocusBound) {
      dock._hcdFocusBound = true;
      dock.addEventListener('pointerdown', bringToFront, true);
      dock.addEventListener('mousedown', bringToFront, true);
    }

    // Bind controls
    const ctxSel = document.getElementById('hcd-context-select');
    if (ctxSel && !ctxSel._hcdBound) {
      ctxSel._hcdBound = true;
      ctxSel.addEventListener('change', () => switchContext(ctxSel.value));
    }

    const closeBtn = document.getElementById('hcd-btn-close');
    if (closeBtn && !closeBtn._hcdBound) {
      closeBtn._hcdBound = true;
      closeBtn.addEventListener('click', close);
    }

    const clearBtn = document.getElementById('hcd-btn-clear');
    if (clearBtn && !clearBtn._hcdBound) {
      clearBtn._hcdBound = true;
      clearBtn.addEventListener('click', () => {
        _histories[_activeContext] = [];
        _renderHistory();
        _persistHistory(_activeContext);
      });
    }

    const sendBtn = document.getElementById('hcd-send-btn');
    if (sendBtn && !sendBtn._hcdBound) {
      sendBtn._hcdBound = true;
      sendBtn.addEventListener('click', () => {
        if (_isSending) stopGeneration();
        else send();
      });
    }

    window.HecosCopilotHistory?.bindEvents({
      getContextId: () => _activeContext,
      onSelect: async (sid) => {
        if (!sid) return;
        const msgs = await window.HecosCopilotHistory.switchSession(_activeContext, sid);
        _sessionIds[_activeContext] = sid;
        _histories[_activeContext] = msgs;
        _renderHistory();
      },
      onNew: async () => {
        const sid = await window.HecosCopilotHistory.createNew(_activeContext);
        _sessionIds[_activeContext] = sid;
        _histories[_activeContext] = [];
        _renderHistory();
      },
      onDelete: async (sid) => {
        const res = await window.HecosCopilotHistory.removeSession(_activeContext, sid);
        _sessionIds[_activeContext] = res.sessionId || '';
        _histories[_activeContext] = res.messages || [];
        _renderHistory();
      },
    });

    const inp = document.getElementById('hcd-input');
    if (inp && !inp._hcdBound) {
      inp._hcdBound = true;
      inp.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
          e.preventDefault();
          send();
        }
      });
    }

    window.HecosCopilotPresets?.bindEvents((presetId) => {
      _contextConfigs[_activeContext] = { ...(_contextConfigs[_activeContext] || {}), preset_id: presetId };
      _saveRemoteConfig(_activeContext, { preset_id: presetId });
      _broadcast('preset_changed', { context_id: _activeContext, preset_id: presetId });
    });

    window.HecosCopilotVoice?.bindEvents((voiceEnabled) => {
      _contextConfigs[_activeContext] = { ...(_contextConfigs[_activeContext] || {}), voice_enabled: voiceEnabled };
      _saveRemoteConfig(_activeContext, { voice_enabled: voiceEnabled });
    });

    window.HecosCopilotMic?.bindEvents((text) => {
      if (inp) inp.value = text;
      send(text);
    });

    window.HecosCopilotFloating?.bindEvents({
      getContextId: () => _activeContext,
      onModeChange: (m) => {
        bringToFront();
        try { localStorage.setItem(`${MODE_KEY}_${_activeContext}`, m); } catch (_) {}
        _saveRemoteConfig(_activeContext, { dock_mode: m });
      },
      onGeoChange: (geo) => _saveRemoteConfig(_activeContext, { floating: geo }),
    });

    if (_bc) {
      _bc.addEventListener('message', (ev) => {
        const msg = ev && ev.data;
        if (!msg) return;
        if (msg.kind === 'preset_changed' && msg.payload && msg.payload.context_id === _activeContext) {
          _contextConfigs[_activeContext] = { ...(_contextConfigs[_activeContext] || {}), preset_id: msg.payload.preset_id };
          window.HecosCopilotPresets?.setSelectedPreset(msg.payload.preset_id);
        } else if (msg.kind === 'adapter_event') {
          const ad = _getAdapter(msg.payload && msg.payload.context_id);
          if (ad && typeof ad.onBroadcast === 'function') ad.onBroadcast(msg.payload);
        }
      });
    }

    // Load contexts & presets in parallel
    try {
      const [ctxRes] = await Promise.all([
        fetch('/api/copilot/contexts', { cache: 'no-store' }),
        window.HecosCopilotPresets?.loadPresets(),
      ]);
      if (ctxRes && ctxRes.ok) {
        const data = await ctxRes.json();
        _contexts = Array.isArray(data.contexts) ? data.contexts : [];
        _contexts.forEach((c) => { _contextConfigs[c.id] = c.config || { preset_id: 'default', voice_enabled: false }; });
      }
    } catch (_) {}

    _renderContextOptions();
    _renderContextChrome();
    window.HecosCopilotFloating?.applyChatHeight?.();
    _resolveUserAvatar();

    if (!_isPopout) {
      const savedMode = localStorage.getItem(`${MODE_KEY}_${_activeContext}`) || 'docked';
      window.HecosCopilotFloating?.setMode(savedMode, { persist: false });
      const savedOpen = localStorage.getItem(`${OPEN_KEY}_${_activeContext}`);
      const shouldOpen = savedOpen !== null ? (savedOpen === '1') : Boolean(o.defaultOpen);
      if (shouldOpen) open();
      else close();
    }
  }

  function broadcastAdapterEvent(contextId, eventName, data) {
    _broadcast('adapter_event', { context_id: contextId, event: eventName, data });
  }

  return {
    init,
    registerAdapter,
    open,
    close,
    toggle,
    switchContext,
    send,
    stopGeneration,
    appendSystemNotice,
    broadcastAdapterEvent,
    bringToFront,
    getActiveContext: () => _activeContext,
    getActivePresetId: () => window.HecosCopilotPresets?.getSelectedPresetId() || 'default',
  };
})();
