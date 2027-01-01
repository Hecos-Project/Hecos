/**
 * chat_api.js — Streaming & Message Dispatch (telemetry helpers in chat_api_telemetry.js)
 */

const _activeChatStreams = new Set();

function _finalizeAbortedStreamHandle(handle, reason) {
  if (!handle) return;
  handle.aborted = true;
  if (handle.fetchCtrl) {
    try { handle.fetchCtrl.abort(reason || 'stopped'); } catch (_) {}
    handle.fetchCtrl = null;
  }
  if (handle.evtSrc) {
    try { handle.evtSrc.close(); } catch (_) {}
    handle.evtSrc = null;
  }
  if (handle.cursor && handle.cursor.parentNode) {
    try { handle.cursor.remove(); } catch (_) {}
  }
  if (handle.aiBubble && handle.aiBubble.isConnected) {
    const partial = (typeof handle.getText === 'function') ? String(handle.getText() || '') : '';
    const stoppedLabel = window.I18N?.webui_chat_interrupted || 'Stopped';
    const stoppedHtml = `<em style="color:var(--muted)"><i class="fas fa-ban"></i> ${stoppedLabel}</em>`;
    const existingBadge = handle.aiBubble.querySelector('.audio-badge');
    if (partial.trim()) {
      const rendered = (typeof window.renderMarkdown === 'function') ? window.renderMarkdown(partial) : partial;
      handle.aiBubble.innerHTML = `${rendered}<div style="margin-top:6px;">${stoppedHtml}</div>`;
    } else {
      handle.aiBubble.innerHTML = stoppedHtml;
    }
    if (existingBadge && !handle.aiBubble.contains(existingBadge)) {
      handle.aiBubble.appendChild(existingBadge);
    }
    if (typeof window.syncBubbleVisualState === 'function') {
      window.syncBubbleVisualState(handle.aiBubble, partial || stoppedLabel, { streaming: false });
    }
  }
  _activeChatStreams.delete(handle);
}

window.hasActiveChatStreams = function() {
  return _activeChatStreams.size > 0;
};

window.abortActiveChatStreams = function(reason = 'stopped') {
  if (_activeChatStreams.size === 0) return false;
  const snapshot = Array.from(_activeChatStreams);
  for (const handle of snapshot) {
    _finalizeAbortedStreamHandle(handle, reason);
  }
  return true;
};

function _attachChatStreamListeners({ evtSrc, sessionId, aiBubble, cursor, streamHandle }) {
  let aiText = '';
  if (streamHandle) {
    streamHandle.evtSrc = evtSrc;
    streamHandle.sessionId = sessionId || streamHandle.sessionId;
    streamHandle.getText = () => aiText;
    _activeChatStreams.add(streamHandle);
  }
  const _cleanupStreamHandle = () => {
    if (streamHandle) {
      streamHandle.evtSrc = null;
      streamHandle.fetchCtrl = null;
      _activeChatStreams.delete(streamHandle);
    }
  };
  const resolveMeta = () => ({
    sessionId,
    sessionTitle: window.HecosChatStatus?.resolveSessionTitle?.(sessionId) || '',
    personaName: aiBubble?.dataset?.personaTitle || window.HecosChatStatus?.resolvePersonaName?.() || ''
  });
  const isCurrentView = () => !sessionId || !window.chatHistoryState?.activeSessionId || window.chatHistoryState.activeSessionId === sessionId;

  if (aiBubble && sessionId) aiBubble.dataset.sessionId = sessionId;
  if (window.HecosChatStatus && sessionId) {
    window.HecosChatStatus.markStreamStart(sessionId, resolveMeta());
  }

  evtSrc.onmessage = (e) => {
    const ev = JSON.parse(e.data);
    if (ev.type === 'action_plan') {
      if (window.ActionPlanChat && isCurrentView()) {
        window.ActionPlanChat.handleSseEvent(ev);
      }
    } else if (ev.type === 'agent_trace') {
      if (window.AgentUI && isCurrentView()) {
        window.AgentUI.handleEvent(ev, aiBubble.closest('.msg') || aiBubble.parentElement);
      }
      const trStep = ev.step || {};
      const trText = `${trStep.module_name || ''} ${trStep.label || ''} ${trStep.result_preview || ''} ${ev.message || ''}`;
      if (/Executor|verified on disk|Directory created|patched|write_file|patch_file|create_dir|delete_file|move_path|run_aider|start_app|stop_app/i.test(trText)) {
        window._HecosWorkspaceShared?.notifyFilesChanged?.('chat_trace');
      }
    } else if (ev.type === 'tools_override_state') {
      if (window.HecosQuickControls && typeof window.HecosQuickControls.setToolsOverrideState === 'function') {
        window.HecosQuickControls.setToolsOverrideState(ev);
      }
    } else if (ev.type === 'status_ack') {
      if (!aiText && ev.text) {
        const ackEl = document.createElement('div');
        ackEl.className = 'ap-live-status-ack';
        ackEl.textContent = String(ev.text);
        aiBubble.innerHTML = '';
        aiBubble.appendChild(ackEl);
        aiBubble.appendChild(cursor);
        if (isCurrentView() && window.chatArea) window.chatArea.scrollTop = window.chatArea.scrollHeight;
      }
    } else if (ev.type === 'ack_audio') {
      if (ev.audio_id && isCurrentView()) {
        (async () => {
          try {
            if (window._hecosAckAudio) {
              try { window._hecosAckAudio.pause(); } catch (_) {}
              window._hecosAckAudio = null;
            }
            const resp = await fetch(`/api/audio?id=${encodeURIComponent(ev.audio_id)}`);
            if (!resp.ok) return;
            const blob = await resp.blob();
            const blobUrl = URL.createObjectURL(blob);
            const ackPlayer = new Audio(blobUrl);
            if (window.globalTTSVolume !== undefined) ackPlayer.volume = window.globalTTSVolume;
            window._hecosAckAudio = ackPlayer;
            const cleanup = () => {
              try { URL.revokeObjectURL(blobUrl); } catch (_) {}
              if (window._hecosAckAudio === ackPlayer) window._hecosAckAudio = null;
            };
            ackPlayer.onended = cleanup;
            ackPlayer.onerror = cleanup;
            await ackPlayer.play().catch(cleanup);
          } catch (_) {}
        })();
      }
    } else if (ev.type === 'think') {
      if (window.renderThinkBlock) window.renderThinkBlock(ev.text, aiBubble);
    } else if (ev.type === 'token') {
      const tokenText = (ev.text !== undefined && ev.text !== null) ? ev.text : (ev.token || '');
      aiText += tokenText;
      _renderBubbleWithHSearch(aiBubble, aiText, cursor, false, null);
      if (isCurrentView() && window.chatArea) window.chatArea.scrollTop = window.chatArea.scrollHeight;
    } else if (ev.type === 'camera_request') {
      if (isCurrentView() && window.ClientCameraManager) window.ClientCameraManager.showCameraButton(aiBubble);
    } else if (ev.type === 'trace_done') {
      window._HecosWorkspaceShared?.notifyFilesChanged?.('trace_done');
      if (window.AgentUI && isCurrentView()) window.AgentUI.finalize(ev.trace_summary || null);
      if (isCurrentView() && window.chatHistory.length > 0) {
        window.chatHistory[window.chatHistory.length - 1].content = aiText;
      }

      if (ev.model_info && typeof window.attachModelInfoTooltip === 'function') {
        window.attachModelInfoTooltip(aiBubble, ev.model_info);
      }
      if (ev.model_info && aiBubble) {
        const msgBox = aiBubble.closest('.msg');
        if (msgBox) {
          msgBox.dataset.modelInfo = typeof ev.model_info === 'string' ? ev.model_info : JSON.stringify(ev.model_info);
        }
      }

      if (ev.persona_name) {
        const personaTitle = ev.persona_name.replace(/_/g, ' ').replace(/\.yaml$/i, '');
        aiBubble.dataset.personaTitle = personaTitle;
        const msgContainer = aiBubble.closest('.msg');
        if (msgContainer) {
          const nameEl = msgContainer.querySelector('.msg-name');
          if (nameEl) {
            const existingBadge = nameEl.querySelector('.think-badge');
            nameEl.textContent = personaTitle;
            if (existingBadge) nameEl.appendChild(existingBadge);
          }
          const avatarEl = msgContainer.querySelector('.msg-avatar');
          if (avatarEl) {
            fetch(`/api/persona/avatar?persona=${encodeURIComponent(ev.persona_name)}`)
              .then(r => r.json())
              .then(d => {
                if (d.ok && d.avatar_path) {
                  if (d.avatar_type === 'video') {
                    avatarEl.innerHTML = `
                      <div class="avatar-zoom-wrapper" style="width:100%; height:100%; display:flex; align-items:center; justify-content:center;" onclick="if(window.openSoulGallery) window.openSoulGallery('${d.avatar_path}'); else window.openAvatarFull('${d.avatar_path}', 'video')">
                        <video src="${d.avatar_path}" autoplay loop muted playsinline style="width:100%; height:100%; object-fit:cover; border-radius:50%;"></video>
                        <div class="avatar-zoom-icon"><i class="fas fa-search-plus"></i></div>
                      </div>`;
                  } else {
                    const imgStyle = d.avatar_path !== "/assets/Hecos_Logo_SQR_NBG_LogoOnly.png"
                      ? "object-fit:cover; border-radius:50%;"
                      : "filter:drop-shadow(0 0 5px rgba(108,140,255,0.4));";
                    avatarEl.innerHTML = `
                      <div class="avatar-zoom-wrapper" style="width:100%; height:100%; display:flex; align-items:center; justify-content:center;" onclick="if(window.openSoulGallery) window.openSoulGallery('${d.avatar_path}'); else window.openAvatarFull('${d.avatar_path}', 'image')">
                        <img src="${d.avatar_path}" onerror="this.src='/assets/Hecos_Logo_SQR_NBG_LogoOnly.png';" style="${imgStyle}">
                        <div class="avatar-zoom-icon"><i class="fas fa-search-plus"></i></div>
                      </div>`;
                  }
                }
              }).catch(() => {});
          }
        }
      }

      if (window.HecosChatStatus && sessionId) {
        window.HecosChatStatus.markInputReady(sessionId);
      } else {
        window.isStreaming = false;
        if (window.updateStopAllBtn) window.updateStopAllBtn();
        if (window.sendBtn) window.sendBtn.disabled = false;
      }

    } else if (ev.type === 'audio_chunk') {
      // Ignored: single consolidated audio player used per message
    } else if (ev.type === 'audio_ready') {
      if (window._hecosAckAudio) {
        try { window._hecosAckAudio.pause(); } catch (_) {}
        window._hecosAckAudio = null;
      }
      if (ev.audio_id) aiBubble.dataset.audioId = ev.audio_id;
      const meta = resolveMeta();
      if (window.tryLoadAudio) window.tryLoadAudio(aiBubble, true, null, meta);
    } else if (ev.type === 'system_audio_playing') {
      const meta = { ...resolveMeta(), ttlMs: 65000 };
      if (window.HecosChatStatus && sessionId) {
        window.HecosChatStatus.setLocalState(sessionId, 'speaking', meta);
      }
      if (window.showStopVoiceBtn) window.showStopVoiceBtn(true);
      if (window._stopTimeout) clearTimeout(window._stopTimeout);
      window._stopTimeout = setTimeout(() => {
        if (window.showStopVoiceBtn) window.showStopVoiceBtn(false);
        if (window.HecosChatStatus && sessionId) {
          const cur = window.HecosChatStatus.getSessionState(sessionId);
          if (cur && cur.status === 'speaking') {
            window.HecosChatStatus.setLocalState(sessionId, 'idle', meta);
          }
        }
      }, 60000);
    } else if (ev.type === 'superseded') {
      cursor.remove();
      const existingBadge = aiBubble.querySelector('.audio-badge');
      _renderBubbleWithHSearch(aiBubble, aiText, null, true, null);
      if (existingBadge && !aiBubble.contains(existingBadge)) {
        aiBubble.appendChild(existingBadge);
      }
      evtSrc.close();
      _cleanupStreamHandle();
    } else if (ev.type === 'done' || ev.type === 'error') {
      if (window.AgentUI && isCurrentView()) window.AgentUI.finalize();
      cursor.remove();
      const existingBadge = aiBubble.querySelector('.audio-badge');
      _renderBubbleWithHSearch(aiBubble, aiText, null, true, ev.type === 'error' ? ev.text : null);
      const aiMsgContainer = aiBubble.closest('.msg');
      if (aiMsgContainer && aiText) {
        aiMsgContainer.dataset.rawContent = aiText;
      }
      if (existingBadge && !aiBubble.contains(existingBadge)) {
        aiBubble.appendChild(existingBadge);
      }
      evtSrc.close();
      _cleanupStreamHandle();

      if (window.HecosChatStatus && sessionId) {
        window.HecosChatStatus.markStreamEnd(sessionId, ev.type === 'error' ? 'error' : 'done', resolveMeta());
      } else {
        window.isStreaming = false;
        if (window.updateStopAllBtn) window.updateStopAllBtn();
        if (window.sendBtn) window.sendBtn.disabled = false;
      }
      if (window.loadChatSessions) window.loadChatSessions();
      if (window.AgentResume && typeof window.AgentResume.refreshBanner === 'function') {
        window.AgentResume.refreshBanner(sessionId);
      }
      if (window.ActionPlanChat && typeof window.ActionPlanChat.refreshForSession === 'function') {
        window.ActionPlanChat.refreshForSession(sessionId);
      }
    }
  };

  evtSrc.onerror = () => {
    if (streamHandle && streamHandle.aborted) {
      _cleanupStreamHandle();
      return;
    }
    const wasStreaming = window.HecosChatStatus && sessionId
      ? window.HecosChatStatus.isSessionStreaming(sessionId)
      : !!window.isStreaming;
    if (window.AgentUI && isCurrentView()) window.AgentUI.finalize();
    cursor.remove();
    if (!wasStreaming && aiText) {
      evtSrc.close();
      _cleanupStreamHandle();
      if (window.HecosChatStatus && sessionId) window.HecosChatStatus.markStreamEnd(sessionId, 'done');
      return;
    }
    evtSrc.close();
    _cleanupStreamHandle();
    if (window.HecosChatStatus && sessionId) {
      window.HecosChatStatus.markStreamEnd(sessionId, 'error');
    } else {
      window.isStreaming = false;
      if (window.updateStopAllBtn) window.updateStopAllBtn();
      if (window.sendBtn) window.sendBtn.disabled = false;
    }

    const existingBadge = aiBubble.querySelector('.audio-badge');
    if (!aiText) {
      const connErr = '❌ ' + (window.I18N?.err_connected || 'Connection error') + ' - Reconnecting...';
      aiBubble.textContent = connErr;
      if (typeof window.syncBubbleVisualState === 'function') {
        window.syncBubbleVisualState(aiBubble, connErr, { isError: true });
      }
    } else {
      if (typeof window.syncBubbleVisualState === 'function') {
        window.syncBubbleVisualState(aiBubble, aiText, { streaming: false });
      }
      if (!aiBubble._chunksFinished && (!aiBubble._audioChunks || aiBubble._audioChunks.length === 0) && !aiBubble._isCurrentlyPlaying) {
        aiBubble.innerHTML = window.renderMarkdown(aiText) + '<br><br><span style="color:var(--state-warn);font-size:0.9em;opacity:0.88;">⚠️ Connection lost. Waiting for Hecos to restart...</span>';
        if (existingBadge) aiBubble.appendChild(existingBadge);
      }
    }

    if (!window.isReconnectingAuto) {
      window.isReconnectingAuto = true;
      let sawDown = false;
      const poller = setInterval(async () => {
        try {
          const r = await fetch('/hecos/status');
          if (!r.ok) {
            sawDown = true;
          } else if (sawDown) {
            clearInterval(poller);
            window.location.reload();
          } else {
            clearInterval(poller);
            window.isReconnectingAuto = false;
          }
        } catch (e) {
          sawDown = true;
        }
      }, 2000);
    }
  };
}

window._attachChatStreamListeners = _attachChatStreamListeners;

window.sendMessage = async function(opts = {}) {
  if (typeof window.unlockAudioContext === 'function') {
      window.unlockAudioContext();
  }

  let text = window.userInput ? window.userInput.value.trim() : '';
  const hasAttachments = window.pendingAttachments && window.pendingAttachments.length > 0;
  if ((!text && !hasAttachments) || window.isStreaming) return;

  if (text) {
    window._lastVoiceCmdText = text;
    window._lastVoiceCmdTime = Date.now();
  }

  const isDepositOnly = Boolean(opts && opts.depositOnly === true) && hasAttachments;

  // Intercept voice dictation triggers for slash commands
  const triggers = ["comando ", "command ", "slash "];
  for (const t of triggers) {
      if (text.toLowerCase().startsWith(t)) {
          text = "/" + text.substring(t.length);
          break;
      }
  }

  let attachCtx = '';
  let attachImgs = [];
  let savedFiles = [];
  if (typeof window.getAttachmentContext === 'function') {
    const attachData = await window.getAttachmentContext();
    attachCtx = attachData.context || '';
    attachImgs = attachData.images || [];
    savedFiles = attachData.saved_files || [];
  }

  if (window.showStopVoiceBtn) window.showStopVoiceBtn(false);
  if (window.hideWelcome) window.hideWelcome();
  if (text && typeof window.saveInputHistory === 'function') window.saveInputHistory(text);
  if (text && text.startsWith('/') && window.HecosCmd && typeof window.HecosCmd.recordHistory === 'function') {
    window.HecosCmd.recordHistory(text);
  }
  if (window.userInput) { window.userInput.value = ''; window.autoResize(window.userInput); }
  if (typeof window.updateSendBtnState === 'function') window.updateSendBtnState();
  
  // Render uploaded images as inline thumbnails
  let imgHtml = '';
  if (attachImgs.length > 0) {
    imgHtml = '<div style="display:flex; gap:8px; flex-wrap:wrap; margin-bottom:8px;">';
    attachImgs.forEach(img => {
      imgHtml += `<img src="data:${img.mime_type};base64,${img.data_b64}" style="max-height:100px; border-radius:6px; background:#0d0e14; border:1px solid rgba(255,255,255,0.1); cursor:pointer;" onclick="if(window.openLightbox) window.openLightbox(this.src)" title="${img.name}">`;
    });
    imgHtml += '</div>';
  }
  
  const isExplicitCodeCmd = /^\/(code|coder|sviluppa)\b/i.test(text);
  if (isExplicitCodeCmd && window.hecosPlanFirstMode && typeof window.setPlanFirstMode === 'function') {
    window.setPlanFirstMode(false, true);
  }
  const isPlanFirstTurn = !!window.hecosPlanFirstMode && !isDepositOnly && !text.startsWith('/');

  // Construct the visible user message containing text and attachment markdown links
  let fileLinks = '';
  if (savedFiles && savedFiles.length > 0) {
    fileLinks = savedFiles.map(f => `[${f.name}](file:///${f.path.replace(/\\/g, '/')})`).join('\n\n');
  }
  const baseVisibleText = isPlanFirstTurn ? `📋 **[Plan First]** ${text}` : text;
  const visibleMessage = baseVisibleText 
    ? (baseVisibleText + (fileLinks ? '\n\n' + fileLinks : '')) 
    : (fileLinks || (attachImgs.length ? '' : '📎 Attachment'));
  
  const fullMessage = (text + attachCtx).trim() || visibleMessage || '[Attachment]';

  // Store the full message (with attachment markdown links and context) so history restore and LLM work correctly
  window.chatHistory.push({role:'user', content:fullMessage});
  
  // Render user bubble through the exact same renderMarkdown pipeline that history restore uses
  const renderedContent = (imgHtml || '') + (typeof window.renderMarkdown === 'function' ? window.renderMarkdown(visibleMessage) : visibleMessage);
  
  const { bubble: userBubble, msg: userMsg } = window.addBubble('user', '');
  if (userMsg) userMsg.dataset.rawContent = fullMessage;
  userBubble.innerHTML = renderedContent;
  if (window.HecosMermaid && typeof window.HecosMermaid.renderInContainer === 'function') {
      window.HecosMermaid.renderInContainer(userBubble, { streaming: false });
  }
  _syncPdfPreviewClasses(userBubble);
  if (typeof window.attachActionsToBubble === 'function') window.attachActionsToBubble(userBubble);
  if (typeof window.docReaderScanCards === 'function') {
    setTimeout(window.docReaderScanCards, 50);
  }

  // ── Silent Deposit Branch: Save to DB & timeline without LLM inference ──
  if (isDepositOnly) {
    try {
      const payload = {
        message: fullMessage,
        session_id: window.chatHistoryState?.activeSessionId,
        tab_id: window.hecosTabId
      };
      const res = await fetch('/api/chat/deposit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (data && data.session_id && window.chatHistoryState) {
        window.chatHistoryState.activeSessionId = data.session_id;
      }
      if (window.showToast) {
        window.showToast('📁 Document deposited into chat');
      }
    } catch(e) {
      console.error('[Chat] Deposit error:', e);
      if (window.showToast) window.showToast('❌ Deposit error: ' + e.message);
    }
    return;
  }

  window.chatHistory.push({role:'assistant', content:''});
  const pendingSid = window.chatHistoryState?.activeSessionId || null;
  const { bubble: aiBubble } = window.addBubble('ai', '', 'ai-'+Date.now(), { persona_name: window.HecosPersonaName || null, streaming: true });
  const cursor = (typeof window.createTypingCursor === 'function')
    ? window.createTypingCursor()
    : Object.assign(document.createElement('span'), { className: 'cursor' });
  aiBubble.appendChild(cursor);
  
  const fetchCtrl = (typeof AbortController !== 'undefined') ? new AbortController() : null;
  const streamHandle = {
    sessionId: pendingSid,
    fetchCtrl,
    evtSrc: null,
    aiBubble,
    cursor,
    aborted: false,
    getText: () => ''
  };
  _activeChatStreams.add(streamHandle);

  if (window.HecosChatStatus && pendingSid) {
    window.HecosChatStatus.markStreamStart(pendingSid, { personaName: window.HecosPersonaName || null });
  } else {
    if (window.sendBtn) window.sendBtn.disabled = true;
    window.isStreaming = true;
    if (window.updateStopAllBtn) window.updateStopAllBtn();
  }

  try {
    const payload = {
      message: fullMessage, 
      history: window.chatHistory, 
      images: attachImgs,
      session_id: pendingSid,
      tab_id: window.hecosTabId,
      plan_only: isPlanFirstTurn
    };
    const res = await fetch('/api/chat', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify(payload),
      signal: fetchCtrl ? fetchCtrl.signal : undefined
    });
    const data = await res.json();
    if(!data.ok) throw new Error(data.error||'Server error');
    if (streamHandle.aborted) return;

    const streamSessionId = data.session_id || pendingSid;
    streamHandle.sessionId = streamSessionId;
    if (pendingSid && streamSessionId && streamSessionId !== pendingSid && window.HecosChatStatus) {
      window.HecosChatStatus.markStreamEnd(pendingSid, 'done');
    }

    if (data.session_id && window.chatHistoryState && !window.chatHistoryState.activeSessionId) {
        window.chatHistoryState.activeSessionId = data.session_id;
        localStorage.setItem('hecos_active_session_id', data.session_id);
    }

    if (data.intercepted) {
      _activeChatStreams.delete(streamHandle);
      cursor.remove();
      const msg = window.I18N?.flows_input_sent || "Response sent to flow.";
      const flowAck = `✅ *${msg}*`;
      aiBubble.innerHTML = window.renderMarkdown(flowAck);
      if (typeof window.syncBubbleVisualState === 'function') {
        window.syncBubbleVisualState(aiBubble, flowAck, { streaming: false });
      }
      if (window.HecosChatStatus && streamSessionId) {
        window.HecosChatStatus.markStreamEnd(streamSessionId, 'done');
      } else {
        window.isStreaming = false; if (window.updateStopAllBtn) window.updateStopAllBtn();
        if (window.sendBtn) window.sendBtn.disabled = false;
      }
      return;
    }

    // Lock privacy mode on first sent message
    if (window.chatHistoryState) {
      window.chatHistoryState.chatModeHasMessages = true;
      if (window.updateModeUI) window.updateModeUI();
    }

    const evtSrc = new EventSource(`/api/stream/${data.session_id}`);
    _attachChatStreamListeners({ evtSrc, sessionId: streamSessionId, aiBubble, cursor, streamHandle });
  } catch(err) {
    _activeChatStreams.delete(streamHandle);
    if (streamHandle.aborted || err?.name === 'AbortError') {
      return;
    }
    cursor.remove();
    const errMsg = '❌ ' + (window.I18N?.err_general || 'Error') + ': ' + err.message;
    aiBubble.textContent = errMsg;
    if (typeof window.syncBubbleVisualState === 'function') {
      window.syncBubbleVisualState(aiBubble, errMsg, { isError: true });
    }
    if (window.HecosChatStatus && pendingSid) {
      window.HecosChatStatus.markStreamEnd(pendingSid, 'error');
    } else {
      window.isStreaming = false; if (window.updateStopAllBtn) window.updateStopAllBtn(); if (window.sendBtn) window.sendBtn.disabled = false;
    }
  }
};

window.sendInternalMessage = async function(text, opts = {}) {
  if(!text || (window.isStreaming && !(opts && opts.force))) return;

  window._lastVoiceCmdText = text;
  window._lastVoiceCmdTime = Date.now();
  
  const triggers = ["comando ", "command ", "slash ", "barra "];
  for (const t of triggers) {
      if (text.toLowerCase().startsWith(t)) {
          text = "/" + text.substring(t.length);
          break;
      }
  }
  text = text.replace(/^\/\s+/, '/');

  if (window.showStopVoiceBtn) window.showStopVoiceBtn(false);
  if (window.hideWelcome) window.hideWelcome();

  const passedImgs = (opts && Array.isArray(opts.images)) ? opts.images : [];
  if (opts && opts.visibleUserBubble && typeof window.addBubble === 'function') {
    window.chatHistory.push({role:'user', content:text});
    const { bubble: uBubble, msg: userMsg } = window.addBubble('user', '');
    if (userMsg) userMsg.dataset.rawContent = text;
    let imgHtml = '';
    if (passedImgs.length > 0) {
      imgHtml = '<div style="display:flex; gap:8px; flex-wrap:wrap; margin-bottom:8px;">';
      passedImgs.forEach(img => {
        if (img && img.data_b64) {
          const mime = img.mime_type || 'image/jpeg';
          const src = `data:${mime};base64,${img.data_b64}`;
          imgHtml += `<img src="${src}" style="max-height:100px; border-radius:6px; background:#0d0e14; border:1px solid rgba(255,255,255,0.1); cursor:pointer;" onclick="if(window.openLightbox) window.openLightbox(this.src)" title="${img.name || 'snap'}">`;
        }
      });
      imgHtml += '</div>';
    }
    const renderedVis = typeof window.renderMarkdown === 'function'
      ? window.renderMarkdown(opts.visibleUserBubble)
      : opts.visibleUserBubble;
    uBubble.innerHTML = (imgHtml || '') + renderedVis;
    if (window.HecosMermaid && typeof window.HecosMermaid.renderInContainer === 'function') {
        window.HecosMermaid.renderInContainer(uBubble, { streaming: false });
    }
    if (typeof window.attachActionsToBubble === 'function') window.attachActionsToBubble(uBubble);
  }
  
  window.chatHistory.push({role:'assistant', content:''});
  const pendingSid = window.chatHistoryState?.activeSessionId || null;
  const { bubble: aiBubble } = window.addBubble('ai', '', 'ai-'+Date.now(), { persona_name: window.HecosPersonaName || null, streaming: true });
  const cursor = (typeof window.createTypingCursor === 'function')
    ? window.createTypingCursor()
    : Object.assign(document.createElement('span'), { className: 'cursor' });
  aiBubble.appendChild(cursor);
  
  const fetchCtrl = (typeof AbortController !== 'undefined') ? new AbortController() : null;
  const streamHandle = {
    sessionId: pendingSid,
    fetchCtrl,
    evtSrc: null,
    aiBubble,
    cursor,
    aborted: false,
    getText: () => ''
  };
  _activeChatStreams.add(streamHandle);

  if (window.HecosChatStatus && pendingSid) {
    window.HecosChatStatus.markStreamStart(pendingSid, { personaName: window.HecosPersonaName || null });
  } else {
    if (window.sendBtn) window.sendBtn.disabled = true;
    window.isStreaming = true;
    if (window.updateStopAllBtn) window.updateStopAllBtn();
  }

  try {
    const isExecOrFast = !!(opts && (opts.executePlanId || opts.fastCode));
    const effectivePlanOnly = (opts && typeof opts.planOnly === 'boolean')
      ? opts.planOnly
      : (!!window.hecosPlanFirstMode && !isExecOrFast && !(opts && opts.revisePlanId) && !text.startsWith('/'));
    const payload = {
      message: text, 
      history: window.chatHistory, 
      images: passedImgs,
      session_id: pendingSid,
      tab_id: window.hecosTabId,
      plan_only: effectivePlanOnly,
      revise_plan_id: (opts && opts.revisePlanId) || '',
      execute_plan_id: (opts && opts.executePlanId) || '',
      execute_step_index: Number((opts && opts.executeStepIndex) || 0),
      coder_preset_id: (opts && opts.coderPresetId) || '',
      fast_code: !!(opts && opts.fastCode)
    };
    const res = await fetch('/api/chat', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify(payload),
      signal: fetchCtrl ? fetchCtrl.signal : undefined
    });
    const data = await res.json();
    if(!data.ok) throw new Error(data.error||'Server error');
    if (streamHandle.aborted) return;

    const streamSessionId = data.session_id || pendingSid;
    streamHandle.sessionId = streamSessionId;
    if (pendingSid && streamSessionId && streamSessionId !== pendingSid && window.HecosChatStatus) {
      window.HecosChatStatus.markStreamEnd(pendingSid, 'done');
    }

    if (data.session_id && window.chatHistoryState && !window.chatHistoryState.activeSessionId) {
        window.chatHistoryState.activeSessionId = data.session_id;
        localStorage.setItem('hecos_active_session_id', data.session_id);
    }

    if (data.intercepted) {
      _activeChatStreams.delete(streamHandle);
      cursor.remove();
      const msg = window.I18N?.flows_input_sent || "Response sent to flow.";
      const flowAck = `✅ *${msg}*`;
      aiBubble.innerHTML = window.renderMarkdown(flowAck);
      if (typeof window.syncBubbleVisualState === 'function') {
        window.syncBubbleVisualState(aiBubble, flowAck, { streaming: false });
      }
      if (window.HecosChatStatus && streamSessionId) {
        window.HecosChatStatus.markStreamEnd(streamSessionId, 'done');
      } else {
        window.isStreaming = false; if (window.updateStopAllBtn) window.updateStopAllBtn();
        if (window.sendBtn) window.sendBtn.disabled = false;
      }
      return;
    }

    if (window.chatHistoryState) {
      window.chatHistoryState.chatModeHasMessages = true;
      if (window.updateModeUI) window.updateModeUI();
    }

    const evtSrc = new EventSource(`/api/stream/${data.session_id}`);
    _attachChatStreamListeners({ evtSrc, sessionId: streamSessionId, aiBubble, cursor, streamHandle });
  } catch(err) {
    _activeChatStreams.delete(streamHandle);
    if (streamHandle.aborted || err?.name === 'AbortError') {
      return;
    }
    cursor.remove();
    const errMsg = '❌ ' + (window.I18N?.err_general || 'Error') + ': ' + err.message;
    aiBubble.textContent = errMsg;
    if (typeof window.syncBubbleVisualState === 'function') {
      window.syncBubbleVisualState(aiBubble, errMsg, { isError: true });
    }
    if (window.HecosChatStatus && pendingSid) {
      window.HecosChatStatus.markStreamEnd(pendingSid, 'error');
    } else {
      window.isStreaming = false; if (window.updateStopAllBtn) window.updateStopAllBtn(); if (window.sendBtn) window.sendBtn.disabled = false;
    }
  }
};
