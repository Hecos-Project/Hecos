/**
 * chat_events.js
 * Handles backend notification streams (/api/events)
 */

window.areVoicePhrasesSimilar = function(phrase1, phrase2, threshold = 0.65) {
  if (!phrase1 || !phrase2) return false;
  const clean = (s) => {
    const numMap = {'zero':'0','uno':'1','una':'1','un':'1','due':'2','tre':'3','quattro':'4','cinque':'5','sei':'6','sette':'7','otto':'8','nove':'9','dieci':'10'};
    return (s || '')
      .toLowerCase()
      .replace(/[^\w\s]/g, ' ')
      .trim()
      .split(/\s+/)
      .filter(Boolean)
      .map(t => numMap[t] || t);
  };
  const t1 = clean(phrase1);
  const t2 = clean(phrase2);
  if (!t1.length || !t2.length) return false;
  if (t1.join(' ') === t2.join(' ')) return true;

  const s1 = new Set(t1);
  const s2 = new Set(t2);
  let intersectionCount = 0;
  for (const item of s1) {
    if (s2.has(item)) intersectionCount++;
  }
  const unionSize = new Set([...s1, ...s2]).size;
  const jaccard = unionSize > 0 ? (intersectionCount / unionSize) : 0;
  const minLen = Math.min(s1.size, s2.size);
  const overlapRatio = minLen > 0 ? (intersectionCount / minLen) : 0;

  return (jaccard >= threshold || overlapRatio >= 0.75);
};

window.initEvents = function() {
  const chatDock = document.getElementById('chat-active-progress-dock');
  if (chatDock && window.HecosProgress && typeof window.HecosProgress.mountActiveDock === 'function') {
    window.HecosProgress.mountActiveDock(chatDock, { variant: 'inline', lingerMs: 3500 });
  }
  if (window._hecosMainSSE) {
    try { window._hecosMainSSE.close(); } catch (_) {}
    window._hecosMainSSE = null;
  }
  const evtSrc = new EventSource('/api/events');
  window._hecosMainSSE = evtSrc;
  let _sseWasDisconnected = false;
  let _sseResyncTimer = null;

  evtSrc.onerror = () => {
    _sseWasDisconnected = true;
  };
  evtSrc.onopen = () => {
    if (!_sseWasDisconnected) return;
    _sseWasDisconnected = false;
    if (_sseResyncTimer) clearTimeout(_sseResyncTimer);
    _sseResyncTimer = setTimeout(async () => {
      _sseResyncTimer = null;
      try {
        const prevActiveId = window.chatHistoryState?.activeSessionId || null;
        if (typeof window.loadChatSessions === 'function') {
          await window.loadChatSessions();
        }
        const currActiveId = window.chatHistoryState?.activeSessionId || null;
        if (!window.isStreaming && currActiveId) {
          const sess = (window.chatHistoryState?.sessions || []).find(s => s && s.id === currActiveId);
          const serverCount = Number(sess?.message_count || 0);
          const domCount = document.querySelectorAll('#chat-area .msg.user, #chat-area .msg.ai').length;
          if ((currActiveId !== prevActiveId || serverCount > domCount) && typeof window.activateChatSession === 'function') {
            await window.activateChatSession(currActiveId);
          }
        }
      } catch (err) {
        console.debug('[Events] Post-reconnect resync skipped:', err);
      }
    }, 500);
  };
  if (!window._hecosMainSSEUnloadBound) {
    window._hecosMainSSEUnloadBound = true;
    const _closeSSE = () => {
      if (window._hecosMainSSE) {
        try { window._hecosMainSSE.close(); } catch (_) {}
        window._hecosMainSSE = null;
      }
    };
    window.addEventListener('pagehide', _closeSSE);
    window.addEventListener('beforeunload', _closeSSE);
  }
  evtSrc.onmessage = (e) => {
    const ev = JSON.parse(e.data);
    
    // Support dynamic handlers from plugins (like remote_triggers.js)
    if (window._hecosSSEHandlers && window._hecosSSEHandlers[ev.type]) {
        window._hecosSSEHandlers[ev.type](ev);
        return;
    }
    
    if (ev.type === 'agent_trace') {
      if (window.AgentUI) window.AgentUI.handleEvent(ev);
      
    } else if (ev.type === 'action_console') {
      const msgDiv = document.createElement('div');
      msgDiv.className = 'msg action-log';
      msgDiv.style.opacity = '0.9';
      
      const content = document.createElement('div');
      content.className = 'action-console-block';
      content.style = "background: var(--bg2); color: var(--text); padding: 10px 15px; border-radius: 8px; font-family: 'Consolas', 'Courier New', monospace; font-size: 0.85em; width: 100%; overflow-x: auto; border: 1px solid var(--border-color); margin: 5px 0;";
      
      const header = document.createElement('div');
      header.style = "color: var(--accent); font-weight: bold; margin-bottom: 5px;";
      header.innerText = "┌── [ACTION] " + (ev.tool_name || 'SYSTEM');
      
      const cmd = document.createElement('div');
      cmd.style = "color: var(--cyan); margin-bottom: 5px;";
      cmd.innerText = "│ $ " + (ev.command || '');
      
      const outBlock = document.createElement('div');
      outBlock.style = "white-space: pre-wrap; margin-left: 2px; color: var(--muted);";
      let previewText = (ev.output || '').trim();
      if (previewText.length > 500) {
          previewText = previewText.substring(0, 500) + "\n...[truncated]";
      }
      outBlock.innerText = previewText.split('\n').map(l => "│   " + l).join('\n');
      
      const footer = document.createElement('div');
      footer.style = "color: var(--accent); margin-top: 5px;";
      footer.innerText = "└" + "─".repeat(25);
      
      content.appendChild(header);
      content.appendChild(cmd);
      content.appendChild(outBlock);
      content.appendChild(footer);
      
      msgDiv.appendChild(content);
      
      if (window.chatArea) {
          // If the AI is typing right now, we should insert this BEFORE the typing bubble
          if (window._liveBackendAiBubble) {
              const liveMsgContainer = window._liveBackendAiBubble.closest('.msg');
              if (liveMsgContainer) {
                  window.chatArea.insertBefore(msgDiv, liveMsgContainer);
              } else {
                  window.chatArea.appendChild(msgDiv);
              }
          } else {
              window.chatArea.appendChild(msgDiv);
          }
          window.chatArea.scrollTop = window.chatArea.scrollHeight;
      }
      
    } else if (ev.type === 'ptt_status') {
      const pttInd = document.getElementById('ptt-indicator');
      if (pttInd) {
          if (ev.active) pttInd.classList.add('active');
          else pttInd.classList.remove('active');
      }
      
      window.isBackendPTTActive = ev.active;
      if (window.HecosAudioBus && typeof window.HecosAudioBus.notifyBackendPtt === 'function') {
          window.HecosAudioBus.notifyBackendPtt(ev.active, ev.source);
      }
      
      if (ev.active) {
          window.lastBackendPTTStartTime = Date.now();
          // Barge-in: immediately silence any active TTS or Proactive voice when user speaks into PTT
          if (typeof window.stopAudioPlayback === 'function') {
              try { window.stopAudioPlayback(); } catch (_) {}
          } else if (typeof window.companionStopAudio === 'function') {
              try { window.companionStopAudio({ fromStopAll: true }); } catch (_) {}
          }
          // Cancel any active browser WebAudio recording immediately to prevent dual mic capture
          if (window.isWebAudioRecording && typeof window.cancelWebAudioRecording === 'function') {
              console.log("[WebAudio] Backend hardware PTT active. Cancelling concurrent browser WebAudio capture.");
              window.cancelWebAudioRecording();
          }
          if (window.UnifiedToast) {
              window.UnifiedToast.show('🎙️ Listening...', 'fas fa-microphone', 0, 'rgba(235, 75, 75, 0.9)');
          }
      } else {
          window.lastBackendPTTEndTime = Date.now();
          if (window.UnifiedToast) window.UnifiedToast.hide();
          if (window.HecosCompanionChat && typeof window.HecosCompanionChat.onUserMicReleased === 'function') {
              window.HecosCompanionChat.onUserMicReleased();
          }
      }
      
    } else if (ev.type === 'wake_word_chime') {
      const snd = String(ev.sound || '').trim();
      if (snd === 'ptt_beep') {
          if (typeof window._webptt_beep === 'function') window._webptt_beep(880, 0.1);
      } else if (snd.toLowerCase().endsWith('.wav')) {
          try {
              const a = new Audio(`/api/audio/sources/chime/${encodeURIComponent(snd)}`);
              a.volume = 0.65;
              a.play().catch(() => {});
          } catch (_) {}
      }
      if (window.UnifiedToast) {
          if (window._wakeWordToastTimer) {
              clearTimeout(window._wakeWordToastTimer);
              window._wakeWordToastTimer = null;
          }
          window._wakeWordArmed = Boolean(ev.armed);
          const dur = Math.max(800, Number(ev.duration_ms || (ev.armed ? 12000 : 1400)));
          window.UnifiedToast.show('🎙️ Listening...', 'fas fa-microphone', 0, 'rgba(235, 75, 75, 0.9)');
          window._wakeWordToastTimer = setTimeout(() => {
              window._wakeWordToastTimer = null;
              window._wakeWordArmed = false;
              if (window.UnifiedToast) window.UnifiedToast.hide();
          }, dur);
      }

    } else if (ev.type === 'wake_word_disarmed') {
      window._wakeWordArmed = false;
      if (window._wakeWordToastTimer) {
          clearTimeout(window._wakeWordToastTimer);
          window._wakeWordToastTimer = null;
      }
      if (window.UnifiedToast) window.UnifiedToast.hide();

    } else if (ev.type === 'stt_error' || ev.type === 'stt_notice') {
      const msg = (ev.message || (ev.offline ? 'STT offline: no internet connection' : 'STT unavailable')).trim();
      if (window.showToast) {
          window.showToast(`🎤 ${msg}`, ev.type === 'stt_error' ? 'error' : 'warning');
      }
      console.warn(`[STT:${ev.type}]`, msg);

    } else if (ev.type === 'voice_detected' && ev.text) {
      let voiceCmd = (ev.text || '').trim();
      voiceCmd = voiceCmd.replace(/^(slash\s+|barra\s+|\/\s*)/i, '/');
      if (!voiceCmd) return;

      const now = Date.now();
      const timeSinceLastVoice = now - (window._lastVoiceCmdTime || 0);

      // Deduplication safeguard: avoid processing duplicate/similar voice commands within debounce window
      const isDuplicate = (
          (timeSinceLastVoice < 8000 && window.areVoicePhrasesSimilar && window.areVoicePhrasesSimilar(window._lastVoiceCmdText, voiceCmd)) ||
          (window.isStreaming && timeSinceLastVoice < 15000 && window.areVoicePhrasesSimilar && window.areVoicePhrasesSimilar(window._lastVoiceCmdText, voiceCmd)) ||
          (window.isStreaming && timeSinceLastVoice < 4000)
      );

      if (isDuplicate) {
          console.warn("[Audio] Duplicate voice_detected ignored within debounce window:", voiceCmd);
          return;
      }
      window._lastVoiceCmdText = voiceCmd;
      window._lastVoiceCmdTime = now;

      console.log("[Audio] Voice command received:", voiceCmd);
      if (window.hideWelcome) window.hideWelcome();
      // Save to input history so ArrowUp can recall voice messages
      if (typeof window.saveInputHistory === 'function') window.saveInputHistory(voiceCmd);
      
      if (ev.standalone) {
          // In standalone mode, the frontend orchestrates generation
          if (window.addBubble) window.addBubble('user', voiceCmd);
          if (window.chatHistory) window.chatHistory.push({role: 'user', content: voiceCmd, images: []});
          if (window.sendInternalMessage) window.sendInternalMessage(voiceCmd);
      } else {
          // Native system is already processing it, just show the bubbles
          if (window.addBubble) window.addBubble('user', ev.text);
          
          if (window.addBubble) {
              const { bubble: aiBubble } = window.addBubble('ai', '', 'ai-live-'+Date.now());
              aiBubble.innerHTML = (typeof window.getTypingCursorHtml === 'function') ? window.getTypingCursorHtml() : '<span class="cursor"></span>';
              window._liveBackendAiBubble = aiBubble;
          }
          
          window.isStreaming = true;
          if (window.sendBtn) window.sendBtn.disabled = true;
          if (window.showStopVoiceBtn) window.showStopVoiceBtn(true);
          if (window.HecosChatStatus) {
              const sid = ev.session_id || window.chatHistoryState?.activeSessionId;
              if (sid) window.HecosChatStatus.markStreamStart(sid);
          }
          if (window.chatArea) window.chatArea.scrollTop = window.chatArea.scrollHeight;
      }

    } else if (ev.type === 'processing_start') {
      if (window.hideWelcome) window.hideWelcome();
      
    } else if (ev.type === 'system_response') {
      if (window.AgentUI) window.AgentUI.finalize();

      console.log("[Audio] Backend response received.", ev);
      let aiText = ev.ai || '';
      const displayText = aiText || '<em style="color:var(--muted)">(nessuna risposta)</em>';
      
      if (window._liveBackendAiBubble) {
        window._liveBackendAiBubble.innerHTML = aiText ? window.renderMarkdown(aiText) : displayText;
        if (aiText && window.HecosMermaid && typeof window.HecosMermaid.renderInContainer === 'function') {
          window.HecosMermaid.renderInContainer(window._liveBackendAiBubble, { streaming: false });
        }
        window._liveBackendAiBubble = null;
      } else {
        if (window.hideWelcome) window.hideWelcome();
        if (ev.user && window.addBubble) window.addBubble('user', ev.user);
        if (window.addBubble) window.addBubble('ai', aiText || '(nessuna risposta)');
      }
      
      window.isStreaming = false;
      if (window.sendBtn) window.sendBtn.disabled = false;
      if (window.showStopVoiceBtn) window.showStopVoiceBtn(false);
      if (window.HecosChatStatus) {
          const sid = ev.session_id || window.chatHistoryState?.activeSessionId;
          if (sid) window.HecosChatStatus.markStreamEnd(sid, 'done');
      }
      
      // Save voice message to input history (ev.user is the transcribed text from backend PTT)
      if (ev.user && typeof window.saveInputHistory === 'function') window.saveInputHistory(ev.user);
      if (ev.user && window.chatHistory) window.chatHistory.push({role: 'user', content: ev.user});
      if (aiText && window.chatHistory)  window.chatHistory.push({role: 'assistant', content: aiText});
      if (window.chatArea) window.chatArea.scrollTop = window.chatArea.scrollHeight;

    } else if (ev.type === 'audio_ready') {
      console.log("[Audio] Global audio ready from backend", ev);
      if (ev.tab_id && ev.tab_id === window.hecosTabId) {
        return; // Already handled by this tab's /api/stream listener
      }
      const activeSid = window.chatHistoryState?.activeSessionId || null;
      if (ev.session_id && activeSid && ev.session_id !== activeSid) {
        console.log(`[Audio] Ignoring global audio_ready for inactive session ${ev.session_id} (viewing ${activeSid})`);
        if (window.HecosChatStatus && typeof window.HecosChatStatus.noteRemoteOrBackgroundAudio === 'function') {
          window.HecosChatStatus.noteRemoteOrBackgroundAudio(ev.session_id, ev);
        }
        return;
      }
      let targetBubble = window._lastAiBubble;
      // Never attach a normal chat audio_ready clip onto a Proactive Companion bubble
      if (!targetBubble || (targetBubble.closest && targetBubble.closest('.cmp-proactive-msg'))) {
        const normalBubbles = document.querySelectorAll('#chat-area .msg.ai:not(.cmp-proactive-msg) .msg-bubble');
        targetBubble = normalBubbles.length ? normalBubbles[normalBubbles.length - 1] : null;
      }
      if (targetBubble && window.tryLoadAudio) {
        if (ev.audio_id) targetBubble.dataset.audioId = ev.audio_id;
        window.tryLoadAudio(targetBubble, true, null, {
          sessionId: ev.session_id || activeSid,
          sessionTitle: ev.session_title || '',
          personaName: ev.persona_name || ''
        });
      }

    } else if (ev.type === 'chat_background_append') {
      // ── Handler for messages injected out-of-band (e.g. by Flows engine or cross-tab sync) ──
      if (ev.tab_id && ev.tab_id === window.hecosTabId) return;
      if (ev.session_id && window.chatHistoryState && window.chatHistoryState.activeSessionId && ev.session_id !== window.chatHistoryState.activeSessionId) return;

      if (window.hideWelcome) window.hideWelcome();
      
      const role = ev.role || 'assistant';
      const rawText = ev.message || '';

      // If the AI finished speaking on another device, clean up any stale trace spinner here too
      if (role !== 'user' && window.AgentUI) window.AgentUI.finalize();
      
      if (window.addBubble) {
          window.addBubble(role === 'user' ? 'user' : 'ai', rawText, null, {
              persona_name: ev.persona_name,
              model_info: ev.model_info,
              timestamp: ev.timestamp,
          });
      }
      if (window.chatHistory) {
          window.chatHistory.push({role: role, content: rawText});
      }
      if (window.chatArea) {
          window.chatArea.scrollTop = window.chatArea.scrollHeight;
      }

    } else if (ev.type === 'reminder_fire') {
      // ── Reminder Alert Banner ────────────────────────────────────────────
      // Shows a dismissable banner at the top of the chat when a reminder fires.
      console.log('[Reminder] SSE reminder_fire received:', ev);
      const titleText = ev.title || (ev.data && ev.data.title) || 'Reminder';
      const rid = ev.id || (ev.data && ev.data.id) || '';
      const isInteractive = (typeof ev.interactive === 'boolean') ? ev.interactive
                          : !!(window.cfg && window.cfg.plugins && window.cfg.plugins.REMINDER && window.cfg.plugins.REMINDER.reminder_snooze_ui);
      _showReminderBanner(titleText, rid, isInteractive);
      // Refresh sidebar widget if present
      if (window.reminderWidget && window.reminderWidget.refresh) {
        window.reminderWidget.refresh();
      }
    } else if (ev.type === 'reminder_stop') {
      console.log('[Reminder] SSE reminder_stop received:', ev);
      const existing = document.getElementById('hecos-reminder-banner');
      if (existing) existing.remove();
    } else if (ev.type === 'progress') {
      if (window.HecosProgress) window.HecosProgress.handleSSE(ev.data || ev);
    } else if (ev.type === 'hpm:progress') {
      const payload = ev.data || ev;
      document.dispatchEvent(new CustomEvent('hpmProgressUpdate', { detail: payload }));
      if (window.HecosProgress) window.HecosProgress.handleSSE(payload);
    } else if (
      ev.type === 'widgets_refresh' ||
      ev.type === 'hpm:package_uninstalled' ||
      ev.type === 'hpm:package_removed' ||
      ev.type === 'hpm:package_installed' ||
      ev.type === 'hpm:installed' ||
      ev.type === 'hpm:package_status_changed'
    ) {
      console.log(`[WIDGETS/HPM] SSE refresh signal received: ${ev.type}`, ev);
      const pkgId = String(ev.id || (ev.data && ev.data.id) || '').toLowerCase();
      if (pkgId === 'document_reader' && typeof window.syncDocumentReaderToolbarBtn === 'function') {
        const isUninstalled = (ev.type === 'hpm:package_uninstalled' || ev.type === 'hpm:package_removed');
        const statusVal = ev.status || (ev.data && ev.data.status);
        const isDisabled = (ev.type === 'hpm:package_status_changed' && statusVal === 'disabled');
        window.syncDocumentReaderToolbarBtn(!isUninstalled && !isDisabled);
      }
      const extId = ev.ext_id || (ev.data && ev.data.ext_id) || '';
      if (ev.type === 'widgets_refresh' && extId === 'lists' && window.listsWidget && typeof window.listsWidget.refresh === 'function') {
        // Fast path: refresh lists widget in-place immediately (<30ms, preserves collapse state)
        window.listsWidget.refresh();
      } else if (ev.type === 'widgets_refresh' && extId === 'reminder' && window.reminderWidget && typeof window.reminderWidget.refresh === 'function') {
        window.reminderWidget.refresh();
      } else if (ev.type === 'widgets_refresh' && extId === 'weather_pro_widget' && window.weatherProWidget && typeof window.weatherProWidget.refresh === 'function') {
        window.weatherProWidget.refresh();
      } else if (typeof window.refreshSidebarWidgets === 'function') {
        // Full sidebar re-render (package changes or generic refresh)
        window.refreshSidebarWidgets();
      }
      // 2. Control Room refresh (Panel Mode)
      if (window.controlRoom && window.controlRoom.refresh) {
        window.controlRoom.refresh();
      }
      // 3. Soul Forge live tools catalog refresh (Granular Tool Selector)
      if (ev.type !== 'widgets_refresh' && typeof window.sfRefreshToolsCatalog === 'function') {
        window.sfRefreshToolsCatalog(false);
      }
    } else if (ev.type === 'chat_ui_config_updated') {
      if (window.HecosWelcome && typeof window.HecosWelcome.applyConfigUpdate === 'function') {
        window.HecosWelcome.applyConfigUpdate({ ...ev, persisted: true });
      }
      if (window.HecosChatExport && typeof window.HecosChatExport.applyConfigUpdate === 'function') {
        window.HecosChatExport.applyConfigUpdate({ ...ev, persisted: true });
      }
      if (ev.chatui_cursor_style && typeof window.applyTypingCursorStyle === 'function') {
        window.applyTypingCursorStyle(ev.chatui_cursor_style);
      }
      if (typeof window.applyTopbarPillsVisibility === 'function') {
        window.applyTopbarPillsVisibility(ev);
      }
    } else if (ev.type === 'agent_config_updated' && ev.agent) {
      if (typeof window.applyAgentConfigLive === 'function') {
        window.applyAgentConfigLive(ev.agent);
      }
    }
  };
};

/**
 * Displays a dismissable reminder alert banner.
 * @param {string} title - Reminder title
 * @param {string} rid   - Reminder ID
 * @param {boolean} isInteractive - True = interactive mode (looping + Snooze/Stop buttons)
 */
function _showReminderBanner(title, rid, isInteractive) {
  // Remove existing banner if present
  const existing = document.getElementById('hecos-reminder-banner');
  if (existing) existing.remove();

  const banner = document.createElement('div');
  banner.id = 'hecos-reminder-banner';
  banner.style.cssText = [
    'position: fixed',
    'top: 70px',
    'left: 50%',
    'transform: translateX(-50%)',
    'background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%)',
    'color: #fff',
    'border: 1px solid rgba(255,200,60,0.5)',
    'border-radius: 12px',
    'padding: 14px 20px',
    'z-index: 9999',
    'display: flex',
    'align-items: center',
    'gap: 12px',
    'box-shadow: 0 8px 32px rgba(0,0,0,0.4)',
    'min-width: 300px',
    'max-width: 520px',
    'animation: hecos-slide-down 0.3s ease',
  ].join(';');

  const snoozeLabel = window.t ? window.t('ext_reminder_snooze') || 'Snooze' : 'Snooze';

  let actionHtml = '';
  if (isInteractive && rid) {
    actionHtml = `
      <div style="display:flex;gap:8px;">
        <button onclick="
          fetch('/api/ext/reminder/${rid}/snooze', {method:'POST'});
          fetch('/api/ext/reminder/stop', {method:'POST'});
          document.getElementById('hecos-reminder-banner').remove();
        "
        style="background:rgba(255,200,60,0.2);border:1px solid rgba(255,200,60,0.5);color:#ffc83c;border-radius:6px;padding:6px 12px;cursor:pointer;font-size:0.85em;font-weight:bold;">${snoozeLabel}</button>
        <button onclick="
          fetch('/api/ext/reminder/stop', {method:'POST'});
          document.getElementById('hecos-reminder-banner').remove();
        "
        style="background:rgba(255,50,50,0.2);border:1px solid rgba(255,50,50,0.5);color:#ff5555;border-radius:6px;padding:6px 12px;cursor:pointer;font-size:0.85em;font-weight:bold;">Stop</button>
      </div>`;
  }

  banner.innerHTML = `
    <span style="font-size:1.5em;">⏰</span>
    <div style="flex:1">
      <div style="font-weight:600;font-size:0.95em;color:#ffc83c;">Reminder</div>
      <div style="font-size:0.9em;color:#e0e0e0;margin-top:2px;">${_escapeHtml(title)}</div>
    </div>
    ${actionHtml}
  `;

  // Inject keyframe animation
  if (!document.getElementById('hecos-reminder-style')) {
    const style = document.createElement('style');
    style.id = 'hecos-reminder-style';
    style.textContent = `
      @keyframes hecos-slide-down {
        from { opacity:0; transform: translateX(-50%) translateY(-20px); }
        to   { opacity:1; transform: translateX(-50%) translateY(0); }
      }
    `;
    document.head.appendChild(style);
  }

  document.body.appendChild(banner);

  if (!isInteractive) {
    // Simple mode: dismiss on any user interaction
    const _dismiss = () => {
      if (banner.parentNode) banner.remove();
      ['keydown','click','touchstart'].forEach(evt =>
        document.removeEventListener(evt, _dismiss)
      );
    };
    ['keydown','click','touchstart'].forEach(evt =>
      document.addEventListener(evt, _dismiss, { once: true })
    );
    setTimeout(_dismiss, 20000);
  }

  // Browser notification if tab not focused
  if (document.hidden && 'Notification' in window && Notification.permission === 'granted') {
    new Notification('Hecos — Reminder', { body: title, icon: '/static/images/hecos_light.png' });
  }
}

function _escapeHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => { window.initEvents(); });
} else {
    window.initEvents();
}

// Expose globally for testing from browser console: window.showReminderBanner('Test', '')
window.showReminderBanner = _showReminderBanner;
