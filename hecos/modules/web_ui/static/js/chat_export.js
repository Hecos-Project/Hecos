/**
 * MODULE: chat_export.js
 * PURPOSE: Save individual chat messages ("posts") and export full conversations
 *          (.md, printable .html, .txt, .json) with 3-tier native Save UX and
 *          live sync with Central Hub "Chat Interface" settings.
 */
(function () {
  const _tr = (key, fallback, params = {}) => {
    const raw = typeof window.t === 'function' ? window.t(key, params) : (window.I18N?.[key] || key);
    let out = (!raw || raw === key) ? fallback : raw;
    for (const [k, v] of Object.entries(params || {})) {
      out = out.replace(new RegExp(`\\{${k}\\}`, 'g'), String(v ?? ''));
    }
    return out;
  };

  function _readConfig() {
    const wui = (window.cfg && window.cfg.plugins && window.cfg.plugins.WEB_UI) ? window.cfg.plugins.WEB_UI : {};
    return {
      show_msg_save_btn: wui.chatui_show_msg_save_btn !== false,
      show_topbar_export_btn: wui.chatui_show_topbar_export_btn !== false,
      default_format: ['md', 'html', 'txt', 'json'].includes(String(wui.chatui_export_default_format || 'md').toLowerCase())
        ? String(wui.chatui_export_default_format || 'md').toLowerCase()
        : 'md',
      quick_save: Boolean(wui.chatui_export_quick_save),
      include_meta: wui.chatui_export_include_meta !== false,
      include_trace: wui.chatui_export_include_trace !== false,
      include_thinking: Boolean(wui.chatui_export_include_thinking),
      default_dir: String(wui.chatui_export_default_dir || '').trim(),
    };
  }

  function applyConfigUpdate(ev) {
    if (!ev || typeof ev !== 'object') return;
    window.cfg = window.cfg || {};
    window.cfg.plugins = window.cfg.plugins || {};
    const cur = window.cfg.plugins.WEB_UI || {};
    const fieldMap = [
      'chatui_show_msg_save_btn',
      'chatui_show_topbar_export_btn',
      'chatui_export_default_format',
      'chatui_export_quick_save',
      'chatui_export_include_meta',
      'chatui_export_include_trace',
      'chatui_export_include_thinking',
      'chatui_export_default_dir',
    ];
    fieldMap.forEach((k) => {
      if (ev[k] !== undefined) cur[k] = ev[k];
    });
    window.cfg.plugins.WEB_UI = cur;
    syncUiVisibility();
  }

  function syncUiVisibility() {
    const c = _readConfig();
    const topBtn = document.getElementById('topbar-export-btn');
    if (topBtn) {
      topBtn.style.display = c.show_topbar_export_btn ? '' : 'none';
    }
    document.querySelectorAll('.msg-save-btn').forEach((btn) => {
      btn.style.display = c.show_msg_save_btn ? '' : 'none';
    });
  }

  // Subscribe to BroadcastChannel & localStorage updates from Central Hub Chat Interface
  try {
    if (typeof BroadcastChannel !== 'undefined') {
      const ch = new BroadcastChannel('hecos_chat_ui');
      ch.addEventListener('message', (e) => {
        if (e && e.data && e.data.type === 'chat_ui_config_updated') {
          applyConfigUpdate(e.data);
        }
      });
    }
  } catch (_) {}

  window.addEventListener('storage', (e) => {
    if (e && e.key === 'hecos_chat_ui_sync' && e.newValue) {
      try {
        const parsed = JSON.parse(e.newValue);
        if (parsed && parsed.type === 'chat_ui_config_updated') applyConfigUpdate(parsed);
      } catch (_) {}
    }
  });

  function _extractSourcesFromBubble(bubbleEl) {
    if (!bubbleEl) return [];
    const seen = new Set();
    const list = [];
    bubbleEl.querySelectorAll('.hsearch-chat-card a[href], .hsearch-sources a[href]').forEach((a) => {
      const href = String(a.getAttribute('href') || '').trim();
      if (!href || !/^https?:\/\//i.test(href) || seen.has(href)) return;
      seen.add(href);
      list.push({ title: (a.textContent || href).trim(), url: href });
    });
    return list;
  }

  function extractMessageRecord(msgEl, fallbackIdx = -1) {
    if (!msgEl) return null;
    const isUser = msgEl.classList.contains('user');
    const role = isUser ? 'user' : 'assistant';
    const bubble = msgEl.querySelector('.msg-bubble');

    let idx = fallbackIdx;
    const allMsgs = Array.from(document.querySelectorAll('#chat-area > .msg'));
    const domIdx = allMsgs.indexOf(msgEl);
    if (domIdx !== -1) idx = domIdx;

    let rawContent = msgEl.dataset.rawContent || (bubble && bubble.dataset.renderedText) || '';
    if (!rawContent && idx >= 0 && Array.isArray(window.chatHistory) && window.chatHistory[idx]) {
      rawContent = window.chatHistory[idx].content || '';
    }
    if (!rawContent && bubble) {
      rawContent = bubble.innerText || bubble.textContent || '';
    }

    let thinkText = '';
    if (msgEl.dataset.thinkText) {
      try {
        thinkText = decodeURIComponent(msgEl.dataset.thinkText);
      } catch (_) {
        thinkText = msgEl.dataset.thinkText;
      }
    }

    let modelInfo = null;
    if (msgEl.dataset.modelInfo) {
      try {
        modelInfo = JSON.parse(msgEl.dataset.modelInfo);
      } catch (_) {}
    }

    const nameEl = msgEl.querySelector('.msg-name');
    const timeEl = msgEl.querySelector('.msg-time');
    const personaName = !isUser && nameEl ? nameEl.textContent.trim() : '';
    const ts = msgEl.dataset.timestamp || (timeEl ? timeEl.textContent.trim() : '');

    return {
      role,
      persona_name: personaName,
      timestamp: ts,
      raw_content: rawContent,
      think_text: thinkText,
      model_info: modelInfo,
      sources: _extractSourcesFromBubble(bubble),
    };
  }

  function _collectActiveConversation() {
    const activeSid = window.chatHistoryState?.activeSessionId || '';
    const activeSess = Array.isArray(window.chatHistoryState?.sessions)
      ? window.chatHistoryState.sessions.find((s) => s.id === activeSid)
      : null;

    const domMsgs = Array.from(document.querySelectorAll('#chat-area > .msg'));
    const messages = domMsgs.map((el, i) => extractMessageRecord(el, i)).filter(Boolean);

    if (!messages.length && Array.isArray(window.chatHistory) && window.chatHistory.length) {
      window.chatHistory.forEach((m) => {
        if (m && m.content) {
          messages.push({ role: m.role || 'assistant', raw_content: m.content });
        }
      });
    }

    const title = (activeSess && activeSess.title) ||
      (messages.find((m) => m.role === 'user')?.raw_content || '').split(/\r?\n/)[0].slice(0, 60) ||
      'Hecos Conversation';

    return { session_id: activeSid, title, messages };
  }

  function _pickerAcceptFor(fmt) {
    if (fmt === 'html') return { description: 'Printable HTML Report', accept: { 'text/html': ['.html'] } };
    if (fmt === 'txt') return { description: 'Plain Text Document', accept: { 'text/plain': ['.txt'] } };
    if (fmt === 'json') return { description: 'JSON Export', accept: { 'application/json': ['.json'] } };
    return { description: 'Markdown Document', accept: { 'text/markdown': ['.md'] } };
  }

  async function _performSave(spec) {
    const cfg = _readConfig();
    const fmt = String(spec.format || cfg.default_format || 'md').toLowerCase();
    const payload = {
      scope: spec.scope || 'conversation',
      format: fmt,
      session_id: spec.session_id || '',
      title: spec.title || '',
      messages: spec.messages || null,
      include_meta: spec.include_meta !== undefined ? spec.include_meta : cfg.include_meta,
      include_trace: spec.include_trace !== undefined ? spec.include_trace : cfg.include_trace,
      include_thinking: spec.include_thinking !== undefined ? spec.include_thinking : cfg.include_thinking,
      ai_only: Boolean(spec.ai_only),
      initialdir: cfg.default_dir || '',
    };

    // Prepare formatted payload first so Tier 1 & Tier 3 always have crisp rendered output
    const expResp = await fetch('/api/chat/export', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const expData = await expResp.json();
    if (!expResp.ok || !expData.ok) {
      throw new Error(expData.error || _tr('chat_export_toast_err', 'Export failed'));
    }

    // Tier 1: Browser Native File System Access API (HTTPS / localhost)
    if (typeof window.showSaveFilePicker === 'function') {
      try {
        const handle = await window.showSaveFilePicker({
          id: 'hecos_chat_exports',
          suggestedName: expData.filename,
          types: [_pickerAcceptFor(fmt)],
        });
        const writable = await handle.createWritable();
        await writable.write(expData.content);
        await writable.close();
        if (window.showToast) window.showToast(`✅ ${_tr('chat_export_toast_ok', 'Saved: {name}', { name: handle.name || expData.filename })}`);
        return { ok: true, via: 'browser_native', filename: handle.name || expData.filename };
      } catch (err) {
        if (err && (err.name === 'AbortError' || err.code === 20)) {
          if (window.showToast) window.showToast(_tr('chat_export_toast_cancelled', 'Save cancelled'));
          return { ok: true, cancelled: true };
        }
      }
    }

    // Tier 2: Hecos Backend Native OS SaveFileDialog (works on HTTP LAN IPs & Firefox)
    try {
      const natResp = await fetch('/api/chat/export-native', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (natResp.ok) {
        const natData = await natResp.json();
        if (natData && natData.ok) {
          if (natData.cancelled) {
            if (window.showToast) window.showToast(_tr('chat_export_toast_cancelled', 'Save cancelled'));
            return { ok: true, cancelled: true };
          }
          if (window.showToast) window.showToast(`✅ ${_tr('chat_export_toast_ok', 'Saved: {name}', { name: natData.filename || expData.filename })}`);
          return { ok: true, via: 'os_native', ...natData };
        }
      }
    } catch (_) {}

    // Tier 3: Universal Browser Blob Download fallback
    const blob = new Blob([expData.content], { type: expData.mime || 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = expData.filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    if (window.showToast) window.showToast(`✅ ${_tr('chat_export_toast_ok', 'Saved: {name}', { name: expData.filename })}`);
    return { ok: true, via: 'download', filename: expData.filename };
  }

  function _ensureModal() {
    let modalBg = document.getElementById('hecos-chat-export-modal');
    if (modalBg) return modalBg;

    modalBg = document.createElement('div');
    modalBg.id = 'hecos-chat-export-modal';
    modalBg.className = 'hecos-modal-bg';
    modalBg.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,0.62);backdrop-filter:blur(4px);z-index:10050;display:none;align-items:center;justify-content:center;padding:16px;';
    modalBg.innerHTML = `
      <div class="hecos-modal" style="max-width:460px;width:100%;background:var(--bg2,#141726);border:1px solid var(--border,#252b46);border-radius:12px;overflow:hidden;box-shadow:0 18px 42px rgba(0,0,0,0.55);">
        <div class="modal-header" style="padding:14px 18px;background:var(--bg3,#1c2033);border-bottom:1px solid var(--border,#252b46);display:flex;align-items:center;justify-content:space-between;">
          <div style="display:flex;align-items:center;gap:9px;font-weight:700;font-size:14px;color:var(--accent,#6c8cff);">
            <i class="fas fa-file-export"></i>
            <span id="hce-modal-title">Export</span>
          </div>
          <button type="button" id="hce-close-btn" style="background:none;border:none;color:var(--muted,#8b95a8);font-size:18px;cursor:pointer;">&times;</button>
        </div>
        <div style="padding:18px;display:flex;flex-direction:column;gap:14px;">
          <div id="hce-preview-meta" style="font-size:12px;color:var(--muted,#94a3b8);padding:8px 11px;background:var(--bg3,#1c2033);border:1px solid var(--border,#252b46);border-radius:8px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;"></div>
          <div>
            <label for="hce-format" style="display:block;font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.7px;color:var(--muted,#8b95a8);margin-bottom:6px;">
              ${_tr('chat_export_format_label', 'Export Format')}
            </label>
            <select id="hce-format" style="width:100%;padding:9px 12px;background:var(--bg3,#1c2033);border:1px solid var(--border,#252b46);border-radius:8px;color:var(--text,#e2e8f0);font-size:13.5px;">
              <option value="md">Markdown (.md)</option>
              <option value="html">Printable HTML Report (.html)</option>
              <option value="txt">Plain Text (.txt)</option>
              <option value="json">Structured JSON (.json)</option>
            </select>
          </div>
          <div style="display:flex;flex-direction:column;gap:8px;font-size:13px;color:var(--text,#e2e8f0);">
            <label style="display:flex;align-items:center;gap:8px;cursor:pointer;">
              <input type="checkbox" id="hce-opt-meta">
              <span>${_tr('chat_export_opt_meta', 'Include date, model, and session metadata')}</span>
            </label>
            <label style="display:flex;align-items:center;gap:8px;cursor:pointer;">
              <input type="checkbox" id="hce-opt-trace">
              <span>${_tr('chat_export_opt_trace', 'Include tools / sources trace summary')}</span>
            </label>
            <label style="display:flex;align-items:center;gap:8px;cursor:pointer;">
              <input type="checkbox" id="hce-opt-thinking">
              <span>${_tr('chat_export_opt_thinking', 'Include internal reasoning (<think>)')}</span>
            </label>
            <label id="hce-opt-aionly-row" style="display:flex;align-items:center;gap:8px;cursor:pointer;">
              <input type="checkbox" id="hce-opt-aionly">
              <span>${_tr('chat_export_opt_ai_only', 'Export AI responses only')}</span>
            </label>
          </div>
        </div>
        <div style="padding:12px 18px;background:var(--bg3,#1c2033);border-top:1px solid var(--border,#252b46);display:flex;justify-content:flex-end;gap:10px;">
          <button type="button" id="hce-cancel-btn" style="padding:7px 14px;border-radius:8px;border:1px solid var(--border,#252b46);background:var(--bg2,#141726);color:var(--text,#e2e8f0);cursor:pointer;font-size:12.5px;">
            ${_tr('chat_export_btn_cancel', 'Cancel')}
          </button>
          <button type="button" id="hce-confirm-btn" style="padding:7px 16px;border-radius:8px;border:1px solid var(--accent,#6c8cff);background:var(--accent,#6c8cff);color:#fff;cursor:pointer;font-size:12.5px;font-weight:600;">
            <i class="fas fa-download"></i> ${_tr('chat_export_btn_confirm', 'Save As...')}
          </button>
        </div>
      </div>
    `;
    document.body.appendChild(modalBg);

    const closeModal = () => { modalBg.style.display = 'none'; };
    modalBg.querySelector('#hce-close-btn').onclick = closeModal;
    modalBg.querySelector('#hce-cancel-btn').onclick = closeModal;
    modalBg.addEventListener('click', (e) => {
      if (e.target === modalBg) closeModal();
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && modalBg.style.display === 'flex') closeModal();
    });
    return modalBg;
  }

  async function _openExportFlow(spec) {
    const cfg = _readConfig();
    if (cfg.quick_save) {
      try {
        await _performSave({
          ...spec,
          format: cfg.default_format,
          include_meta: cfg.include_meta,
          include_trace: cfg.include_trace,
          include_thinking: cfg.include_thinking,
          ai_only: false,
        });
      } catch (err) {
        if (window.showToast) window.showToast(`❌ ${_tr('chat_export_toast_err', 'Export failed')}: ${err.message}`);
      }
      return;
    }

    const modalBg = _ensureModal();
    const isMsg = spec.scope === 'message';
    modalBg.querySelector('#hce-modal-title').textContent = isMsg
      ? _tr('chat_export_title_msg', 'Save Message / Post')
      : _tr('chat_export_title_chat', 'Export Conversation');

    const countInfo = Array.isArray(spec.messages) ? ` (${spec.messages.length} msg)` : '';
    modalBg.querySelector('#hce-preview-meta').textContent = `${spec.title || 'Hecos'}${countInfo}`;
    modalBg.querySelector('#hce-format').value = cfg.default_format;
    modalBg.querySelector('#hce-opt-meta').checked = cfg.include_meta;
    modalBg.querySelector('#hce-opt-trace').checked = cfg.include_trace;
    modalBg.querySelector('#hce-opt-thinking').checked = cfg.include_thinking;

    const aiOnlyRow = modalBg.querySelector('#hce-opt-aionly-row');
    const aiOnlyCb = modalBg.querySelector('#hce-opt-aionly');
    aiOnlyRow.style.display = isMsg ? 'none' : 'flex';
    aiOnlyCb.checked = false;

    const confirmBtn = modalBg.querySelector('#hce-confirm-btn');
    confirmBtn.disabled = false;
    confirmBtn.onclick = async () => {
      confirmBtn.disabled = true;
      modalBg.style.display = 'none';
      try {
        await _performSave({
          ...spec,
          format: modalBg.querySelector('#hce-format').value,
          include_meta: modalBg.querySelector('#hce-opt-meta').checked,
          include_trace: modalBg.querySelector('#hce-opt-trace').checked,
          include_thinking: modalBg.querySelector('#hce-opt-thinking').checked,
          ai_only: !isMsg && aiOnlyCb.checked,
        });
      } catch (err) {
        if (window.showToast) window.showToast(`❌ ${_tr('chat_export_toast_err', 'Export failed')}: ${err.message}`);
      } finally {
        confirmBtn.disabled = false;
      }
    };

    modalBg.style.display = 'flex';
  }

  async function saveSingleMessage(msgEl, fallbackIdx = -1) {
    const rec = extractMessageRecord(msgEl, fallbackIdx);
    if (!rec || (!rec.raw_content && !rec.think_text)) {
      if (window.showToast) window.showToast(`⚠️ ${_tr('chat_export_empty', 'No messages to export in this conversation.')}`);
      return;
    }
    const firstLine = String(rec.raw_content || '').split(/\r?\n/)[0].replace(/^#+\s*/, '').trim().slice(0, 60);
    await _openExportFlow({
      scope: 'message',
      session_id: window.chatHistoryState?.activeSessionId || '',
      title: firstLine || (rec.persona_name || 'Hecos Post'),
      messages: [rec],
    });
  }

  async function exportCurrentConversation() {
    const active = _collectActiveConversation();
    if (!active.messages.length && !active.session_id) {
      if (window.showToast) window.showToast(`⚠️ ${_tr('chat_export_empty', 'No messages to export in this conversation.')}`);
      return;
    }
    if (!active.messages.length) {
      if (window.showToast) window.showToast(`⚠️ ${_tr('chat_export_empty', 'No messages to export in this conversation.')}`);
      return;
    }
    await _openExportFlow({
      scope: 'conversation',
      session_id: active.session_id,
      title: active.title,
      messages: active.messages,
    });
  }

  async function exportSessionById(sessionId, titleHint = '') {
    if (!sessionId) return;
    if (sessionId === window.chatHistoryState?.activeSessionId && document.querySelectorAll('#chat-area > .msg').length > 0) {
      return exportCurrentConversation();
    }
    const sess = (window.chatHistoryState?.sessions || []).find((s) => s.id === sessionId);
    await _openExportFlow({
      scope: 'conversation',
      session_id: sessionId,
      title: titleHint || sess?.title || 'Hecos Conversation',
      messages: null, // Backend resolves full session history cleanly
    });
  }

  window.HecosChatExport = {
    getConfig: _readConfig,
    applyConfigUpdate,
    syncUiVisibility,
    saveSingleMessage,
    exportCurrentConversation,
    exportSessionById,
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', syncUiVisibility);
  } else {
    syncUiVisibility();
  }
})();
