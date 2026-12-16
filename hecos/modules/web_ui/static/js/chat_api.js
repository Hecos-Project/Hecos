/**
 * chat_api.js
 * Handles sending messages to the backend and processing the SSE stream for the chat response.
 */

window.chatHistory = [];
window.isStreaming = false;
window.hecosTabId = Math.random().toString(36).substring(2, 15);

function _syncPdfPreviewClasses(bubble) {
    if (!bubble) return;
    if (bubble.querySelector('.chat-pdf-preview, .chat-html-preview')) {
        bubble.classList.add('has-pdf');
        const msg = bubble.closest('.msg');
        if (msg) msg.classList.add('has-pdf');
    }
}

function _extractHSearchTokens(rawText) {
    const found = [];
    const seen = new Set();
    const re = /\[\[H(SEARCH|MEDIA):([a-zA-Z0-9_-]+)\]\]/g;
    let m;
    while ((m = re.exec(rawText || '')) !== null) {
        const sid = m[2];
        if (sid && !seen.has(sid)) {
            seen.add(sid);
            found.push({ sid, isMedia: m[1] === 'MEDIA' });
        }
    }
    return found;
}

function _renderBubbleWithHSearch(aiBubble, aiText, cursor, isFinal, fallbackErrorText) {
    const sourceText = aiText || (fallbackErrorText ? ('❌ ' + fallbackErrorText) : '');
    if (typeof window.syncBubbleVisualState === 'function') {
        window.syncBubbleVisualState(aiBubble, sourceText, {
            streaming: !isFinal,
            isError: Boolean(fallbackErrorText)
        });
    }
    const tokens = _extractHSearchTokens(sourceText);
    const existingCards = aiBubble.querySelectorAll('.hsearch-chat-card');

    if (tokens.length === 0 && existingCards.length === 0) {
        if (!isFinal || fallbackErrorText || aiBubble.dataset.renderedText !== sourceText) {
            aiBubble.innerHTML = window.renderMarkdown(sourceText);
            aiBubble.dataset.renderedText = sourceText;
        }
        if (window.HecosMermaid && typeof window.HecosMermaid.renderInContainer === 'function') {
            window.HecosMermaid.renderInContainer(aiBubble, { streaming: !isFinal });
        }
        _syncPdfPreviewClasses(aiBubble);
        if (!isFinal && cursor) aiBubble.appendChild(cursor);
        return;
    }

    const textPart = sourceText.replace(/\[\[H(?:SEARCH|MEDIA):[a-zA-Z0-9_-]+\]\]/g, '');
    let textEl = aiBubble.querySelector('.hsearch-pre-text');
    if (!textEl && existingCards.length === 0) {
        aiBubble.innerHTML = '';
    }
    if (!textEl) {
        textEl = document.createElement('div');
        textEl.className = 'hsearch-pre-text';
        if (aiBubble.firstChild) {
            aiBubble.insertBefore(textEl, aiBubble.firstChild);
        } else {
            aiBubble.appendChild(textEl);
        }
    }
    textEl.innerHTML = window.renderMarkdown(textPart);
    if (window.HecosMermaid && typeof window.HecosMermaid.renderInContainer === 'function') {
        window.HecosMermaid.renderInContainer(textEl, { streaming: !isFinal });
    }

    tokens.forEach(({ sid, isMedia }) => {
        if (aiBubble.querySelector(`.hsearch-chat-card[data-session-id="${sid}"]`)) return;
        const cardHtml = (typeof window.renderHSearchCard === 'function')
            ? window.renderHSearchCard(sid, isMedia)
            : '';
        if (cardHtml) {
            const tmp = document.createElement('div');
            tmp.innerHTML = cardHtml;
            while (tmp.firstChild) aiBubble.appendChild(tmp.firstChild);
        }
    });

    aiBubble.dataset.renderedText = sourceText;
    _syncPdfPreviewClasses(aiBubble);
    if (isFinal && typeof window.linkifyHSearchCitations === 'function') {
        window.linkifyHSearchCitations(aiBubble);
    }
    if (!isFinal && cursor) {
        aiBubble.appendChild(cursor);
    }
}

function _extractModelTelemetry(jsonStr) {
    const p = typeof jsonStr === 'string' ? JSON.parse(jsonStr) : jsonStr;
    if (!p || typeof p !== 'object') return null;

    let modelName = p.model || '';
    let backendName = p.backend || '';
    const trace = (p.agent_trace && typeof p.agent_trace === 'object') ? p.agent_trace : null;

    // Recover model/backend from trace LLM step for legacy messages without top-level metadata
    if (!modelName && trace && Array.isArray(trace.steps)) {
        const llmStep = trace.steps.find((s) => s && s.kind === 'llm' && s.detail);
        if (llmStep && llmStep.detail) {
            const m = String(llmStep.detail).match(/^(.+?)\s+\(([^)]+)\)\s*$/);
            if (m) {
                modelName = m[1].trim();
                backendName = backendName || m[2].trim();
            } else {
                modelName = String(llmStep.detail).trim();
            }
        }
    }

    if (!modelName && !backendName && !trace) {
        return null;
    }

    const backendMeta = (window.HecosTooltip && typeof window.HecosTooltip.formatBackendMeta === 'function')
        ? window.HecosTooltip.formatBackendMeta(backendName, modelName, p.backend_mode, p.provider)
        : { label: p.backend_label || backendName || 'Unknown', iconClass: 'fas fa-plug', mode: '' };

    let presetVal = '';
    if (p.global_preset || p.session_preset) {
        presetVal = (p.session_preset && p.session_preset !== p.global_preset)
            ? `${p.session_preset} (override)`
            : String(p.global_preset || p.session_preset);
    }

    let voiceVal = '';
    if (p.tts_engine) {
        let vStr = p.tts_voice || '';
        if (vStr && (vStr.includes('/') || vStr.includes('\\'))) {
            vStr = vStr.split(/[/\\]/).pop().replace(/\.wav$/i, '');
        }
        voiceVal = `${p.tts_engine}${vStr ? ' / ' + vStr : ''}`;
    }

    let traceVal = '';
    if (trace) {
        const parts = [];
        if (trace.total_steps !== undefined) parts.push(`${trace.total_steps} step(s)`);
        if (typeof trace.duration_ms === 'number') parts.push(`${(trace.duration_ms / 1000).toFixed(1)}s`);
        if (trace.status) parts.push(trace.status);
        const tools = (Array.isArray(trace.tools_used) && trace.tools_used.length)
            ? ` | Tools: ${trace.tools_used.join(', ')}`
            : '';
        traceVal = `${parts.join(' · ') || 'active'}${tools}`;
    }

    return {
        p,
        modelName,
        backendName,
        backendMeta,
        backendLabel: p.backend_label || backendMeta.label,
        presetVal,
        cleanSoul: p.persona ? String(p.persona).replace(/\.yaml$/i, '') : '',
        voiceVal,
        traceVal,
    };
}

window.buildRichModelTooltip = function(jsonStr) {
    try {
        const t = _extractModelTelemetry(jsonStr);
        if (!t) return null;
        const { p, modelName, backendMeta, backendLabel, presetVal, cleanSoul, voiceVal, traceVal } = t;

        const isProactive = Boolean(p.proactive);
        const isTemplate = String(p.backend || '').toLowerCase() === 'template';
        const hasPreset = Boolean(p.session_preset || p.global_preset);
        const rawHead = p.session_preset || p.global_preset || modelName || 'Response Info';
        const title = hasPreset
            ? String(rawHead).replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
            : String(rawHead);

        let badge = '';
        let badgeColor = '';
        if (isProactive) {
            badge = p.style_used ? `Proactive · ${p.style_used}` : 'Proactive';
        } else if (p.session_preset && p.session_preset !== p.global_preset) {
            badge = 'Session Override';
        } else if (p.global_preset) {
            badge = 'Global Preset';
        } else if (backendMeta.mode === 'cloud') {
            badge = 'Cloud';
        } else if (backendMeta.mode === 'local') {
            badge = 'Local';
        }

        const metaRows = [];
        if (modelName) {
            metaRows.push({ icon: 'fas fa-microchip', label: 'Model', value: modelName });
        }
        if (modelName || t.backendName || p.backend_mode || p.backend_label) {
            const bIcon = isTemplate ? 'fas fa-bolt' : (backendMeta.iconClass || 'fas fa-plug');
            metaRows.push({ icon: bIcon, label: 'Backend', value: backendLabel });
        }
        if (presetVal) {
            metaRows.push({ icon: 'fas fa-bolt', label: 'Preset', value: presetVal });
        }
        if (cleanSoul) {
            metaRows.push({ icon: 'fas fa-masks-theater', label: 'Soul', value: cleanSoul });
        }
        if (p.temperature !== undefined || p.top_p !== undefined || p.repeat_penalty !== undefined) {
            metaRows.push({
                icon: 'fas fa-gauge-high',
                label: 'Inference',
                value: `Temp ${p.temperature ?? '?'} · Top P ${p.top_p ?? '?'} · Rep ${p.repeat_penalty ?? '?'}`,
            });
        }
        if (p.num_ctx !== undefined || p.num_predict !== undefined || p.num_gpu !== undefined) {
            metaRows.push({
                icon: 'fas fa-sliders',
                label: 'Context',
                value: `Ctx ${p.num_ctx ?? '?'} · Predict ${p.num_predict ?? '?'} · GPU ${p.num_gpu ?? 0}`,
            });
        }
        if (voiceVal) {
            metaRows.push({ icon: 'fas fa-microphone-lines', label: 'Voice', value: voiceVal });
        }
        if (p.prompt_tokens || p.completion_tokens) {
            metaRows.push({
                icon: 'fas fa-chart-line',
                label: 'Tokens',
                value: `${p.prompt_tokens || 0} in → ${p.completion_tokens || 0} out`,
            });
        }
        if (isProactive && p.event_type) {
            metaRows.push({ icon: 'fas fa-wave-square', label: 'Event', value: String(p.event_type) });
        }
        if (traceVal) {
            metaRows.push({ icon: 'fas fa-magnifying-glass', label: 'Trace', value: traceVal });
        }

        return {
            title,
            iconHtml: (hasPreset || isProactive) ? '<i class="fas fa-bolt"></i>' : '<i class="fas fa-microchip"></i>',
            badge,
            badgeColor,
            metaRows,
        };
    } catch (e) {
        return null;
    }
};

window.formatModelTooltip = function(jsonStr) {
    try {
        const t = _extractModelTelemetry(jsonStr);
        if (!t) return typeof jsonStr === 'string' ? jsonStr : JSON.stringify(jsonStr);
        const { p, modelName, backendLabel, presetVal, cleanSoul, voiceVal, traceVal } = t;

        const lines = [];
        if (modelName) lines.push(`Model: ${modelName}`);
        if (modelName || t.backendName || p.backend_mode || p.backend_label) {
            lines.push(`Backend: ${backendLabel}`);
        }
        if (presetVal) lines.push(`Preset: ${presetVal}`);
        if (cleanSoul) lines.push(`Soul: ${cleanSoul}`);
        if (p.temperature !== undefined || p.top_p !== undefined || p.repeat_penalty !== undefined) {
            lines.push(`Temp: ${p.temperature ?? '?'} | Top P: ${p.top_p ?? '?'} | Rep Pen: ${p.repeat_penalty ?? '?'}`);
        }
        if (p.num_ctx !== undefined || p.num_predict !== undefined || p.num_gpu !== undefined) {
            lines.push(`Ctx: ${p.num_ctx ?? '?'} | Predict: ${p.num_predict ?? '?'} | GPU: ${p.num_gpu ?? 0}`);
        }
        if (voiceVal) lines.push(`Voice: ${voiceVal}`);
        if (p.prompt_tokens || p.completion_tokens) {
            lines.push(`Tokens: ${p.prompt_tokens || 0} in -> ${p.completion_tokens || 0} out`);
        }
        if (traceVal) lines.push(`Trace: ${traceVal}`);

        return lines.join('\n');
    } catch (e) {
        return typeof jsonStr === 'string' ? jsonStr : JSON.stringify(jsonStr);
    }
};

function _attachChatStreamListeners({ evtSrc, sessionId, aiBubble, cursor }) {
  let aiText = '';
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
    const wasStreaming = window.HecosChatStatus && sessionId
      ? window.HecosChatStatus.isSessionStreaming(sessionId)
      : !!window.isStreaming;
    if (window.AgentUI && isCurrentView()) window.AgentUI.finalize();
    cursor.remove();
    if (!wasStreaming && aiText) {
      evtSrc.close();
      if (window.HecosChatStatus && sessionId) window.HecosChatStatus.markStreamEnd(sessionId, 'done');
      return;
    }
    evtSrc.close();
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
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if(!data.ok) throw new Error(data.error||'Server error');

    const streamSessionId = data.session_id || pendingSid;
    if (pendingSid && streamSessionId && streamSessionId !== pendingSid && window.HecosChatStatus) {
      window.HecosChatStatus.markStreamEnd(pendingSid, 'done');
    }

    if (data.session_id && window.chatHistoryState && !window.chatHistoryState.activeSessionId) {
        window.chatHistoryState.activeSessionId = data.session_id;
        localStorage.setItem('hecos_active_session_id', data.session_id);
    }

    if (data.intercepted) {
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
    _attachChatStreamListeners({ evtSrc, sessionId: streamSessionId, aiBubble, cursor });
  } catch(err) {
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
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if(!data.ok) throw new Error(data.error||'Server error');

    const streamSessionId = data.session_id || pendingSid;
    if (pendingSid && streamSessionId && streamSessionId !== pendingSid && window.HecosChatStatus) {
      window.HecosChatStatus.markStreamEnd(pendingSid, 'done');
    }

    if (data.session_id && window.chatHistoryState && !window.chatHistoryState.activeSessionId) {
        window.chatHistoryState.activeSessionId = data.session_id;
        localStorage.setItem('hecos_active_session_id', data.session_id);
    }

    if (data.intercepted) {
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
    _attachChatStreamListeners({ evtSrc, sessionId: streamSessionId, aiBubble, cursor });
  } catch(err) {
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
