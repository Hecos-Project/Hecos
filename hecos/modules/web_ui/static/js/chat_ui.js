// chat_ui.js — Audio/Stream Stop Controls, Status Polling & UI Toggles (input helpers in chat_ui_input.js)

window.stopAudioPlayback = function() {
  if (window._hecosAckAudio) {
    try { window._hecosAckAudio.pause(); } catch (_) {}
    window._hecosAckAudio = null;
  }
  if (window.currentAudio) {
    try { window.currentAudio.pause(); } catch (_) {}
    // Keep blob-backed player src intact so the inline Play button and Spacebar can still replay/toggle
    const src = String(window.currentAudio.src || '');
    if (window.currentAudio === window.HecosTTSPlayer && src.startsWith('data:')) {
      window.currentAudio.src = '';
      window.currentAudio = null;
    } else if (Number.isFinite(window.currentAudio.duration)) {
      try { window.currentAudio.currentTime = 0; } catch (_) {}
    }
  }
  if (typeof window.companionStopAudio === 'function') {
    try { window.companionStopAudio({ fromStopAll: true }); } catch (_) {}
  }
  try { fetch('/api/audio/stop', {method: 'POST'}).catch(()=>{}); } catch(e) {}
};

// ── Granular Stop Functions (Phase 2: Ghost Fire) ────────────────────────────

/**
 * Stop ONLY TTS audio playback. Does not affect LLM generation.
 * Returns true if there was audio to stop, false otherwise.
 */
window.stopTTS = function() {
  const hasMainAudio = !!(window.currentAudio && !window.currentAudio.paused);
  const hasCompanionAudio = !!(typeof window.companionIsAudioPlaying === 'function' && window.companionIsAudioPlaying());
  let hadAudio = hasMainAudio || hasCompanionAudio;
  console.log("[Audio] stopTTS triggered, hadAudio:", hadAudio);
  window.stopAudioPlayback();
  if (window.HecosAudioBus) window.HecosAudioBus.stopAll('main_chat');
  
  if (window.DocReader && typeof window.DocReader.isReading === 'function' && window.DocReader.isReading()) {
    window.DocReader.stop();
    hadAudio = true;
  }

  if (window.showStopVoiceBtn) window.showStopVoiceBtn(false);
  if (window.updateStopAllBtn) window.updateStopAllBtn();
  return hadAudio;
};

function _hasActiveGenerationState() {
  const hasLocalStream = typeof window.hasActiveChatStreams === 'function' && window.hasActiveChatStreams();
  const hasTrackerStream = Boolean(window.HecosChatStatus && typeof window.HecosChatStatus.hasActiveStream === 'function' && window.HecosChatStatus.hasActiveStream());
  return Boolean(window.isStreaming || window._liveBackendAiBubble || hasLocalStream || hasTrackerStream);
}

/**
 * Stop ONLY LLM generation + reset chat state so new commands can be sent.
 * Returns true if there was an active generation, false otherwise.
 */
window.stopGeneration = function() {
  const wasActive = _hasActiveGenerationState();
  console.log("[Chat] stopGeneration triggered, wasActive:", wasActive);
  if (!wasActive) return false;

  try { fetch('/api/system/stop', {method: 'POST'}).catch(()=>{}); } catch(e) {}
  if (typeof window.abortActiveChatStreams === 'function') {
    window.abortActiveChatStreams('stopped');
  }

  if (window.HecosChatStatus) {
    const activeSids = typeof window.HecosChatStatus.getActiveStreamingSessionIds === 'function'
      ? window.HecosChatStatus.getActiveStreamingSessionIds()
      : [];
    const curSid = window.chatHistoryState?.activeSessionId;
    if (curSid && !activeSids.includes(curSid)) activeSids.push(curSid);
    activeSids.forEach(sid => window.HecosChatStatus.markStreamEnd(sid, 'stopped'));
  }
  if (window.AgentUI) window.AgentUI.finalize();
  window.isStreaming = false;
  if (window.sendBtn) window.sendBtn.disabled = false;
  if (window._liveBackendAiBubble) {
    window._liveBackendAiBubble.innerHTML = `<em style="color:var(--muted)"><i class="fas fa-ban"></i> ${window.I18N?.webui_chat_interrupted || 'Stopped'}</em>`;
    window._liveBackendAiBubble = null;
  }
  if (window.updateStopAllBtn) window.updateStopAllBtn();
  return true;
};

/**
 * Emergency: stop EVERYTHING (TTS + LLM) and fully reset chat state.
 * Used by the Stop All button and as the nuclear option.
 */
window.stopAll = function() {
  console.log("[System] stopAll triggered — stopping TTS + LLM");

  // Stop audio & voice transcription
  if (typeof window.abortWebAudioTranscription === 'function') {
    window.abortWebAudioTranscription('stop_all');
  }
  window.stopAudioPlayback();
  if (window.HecosAudioBus) window.HecosAudioBus.stopAll('main_chat');
  if (window.showStopVoiceBtn) window.showStopVoiceBtn(false);

  // Stop backend generation and close any active SSE/fetch stream
  try { fetch('/api/audio/stop', {method: 'POST'}).catch(()=>{}); } catch(e) {}
  try { fetch('/api/system/stop', {method: 'POST'}).catch(()=>{}); } catch(e) {}
  if (typeof window.abortActiveChatStreams === 'function') {
    window.abortActiveChatStreams('stopped');
  }

  // Reset chat state unconditionally to recover from any stuck state
  if (window.HecosChatStatus) {
    const activeSids = typeof window.HecosChatStatus.getActiveStreamingSessionIds === 'function'
      ? window.HecosChatStatus.getActiveStreamingSessionIds()
      : [];
    const curSid = window.chatHistoryState?.activeSessionId;
    if (curSid && !activeSids.includes(curSid)) activeSids.push(curSid);
    activeSids.forEach(sid => window.HecosChatStatus.markStreamEnd(sid, 'stopped'));
    window.HecosChatStatus.clearSpeakingLocal();
  }
  if (window.AgentUI) window.AgentUI.finalize();
  window.isStreaming = false;
  if (window.sendBtn) window.sendBtn.disabled = false;
  if (window._liveBackendAiBubble) {
    window._liveBackendAiBubble.innerHTML = `<em style="color:var(--muted)"><i class="fas fa-ban"></i> ${window.I18N?.webui_chat_interrupted || 'Stopped'}</em>`;
    window._liveBackendAiBubble = null;
  }
  if (window.updateStopAllBtn) window.updateStopAllBtn();
  if (window.showToast) window.showToast('⛔ All stopped', 'info');
};

/**
 * Backward-compatible alias: stopVoice → stopAll
 */
window.stopVoice = async function() {
  console.log("[Audio] stopVoice triggered (→ stopAll)");
  window.stopAll();
};

/**
 * Update the Stop All button state based on current TTS/LLM activity.
 * Called whenever streaming or audio state changes.
 */
window.updateStopAllBtn = function() {
  const btn = document.getElementById('stop-all-btn');
  if (!btn) return;
  const isCompanionActive = !!(typeof window.companionIsAudioPlaying === 'function' && window.companionIsAudioPlaying());
  const isTTSActive = !!(window.currentAudio && !window.currentAudio.paused) || isCompanionActive;
  const isLLMActive = _hasActiveGenerationState();
  const isVoiceSttActive = !!(window.isWebAudioRecording || window._webptt_transcribeAbortController);
  const isActive = isTTSActive || isLLMActive || isVoiceSttActive;
  btn.disabled = !isActive;
  btn.classList.toggle('active', isActive);
};

// Hotkeys
document.addEventListener('keydown', function(e) {

  // Toggle audio with Spacebar, but not if user is typing in an input
  if (e.key === ' ' || e.code === 'Space') {
    const active = document.activeElement;
    if (!active || (active.tagName !== 'INPUT' && active.tagName !== 'TEXTAREA' && active.tagName !== 'SELECT' && !active.isContentEditable)) {
      const targetAudio = (window.currentAudio && window.currentAudio.src)
        ? window.currentAudio
        : document.querySelector('#chat-area .msg.ai:last-of-type .audio-badge audio');
      if (targetAudio) {
        e.preventDefault();
        window.currentAudio = targetAudio;
        if (targetAudio.paused || targetAudio.ended) {
          if (targetAudio.ended) {
            try { targetAudio.currentTime = 0; } catch (_) {}
          }
          targetAudio.play().catch(err => console.warn('[Audio] Spacebar play blocked:', err));
        } else {
          targetAudio.pause();
        }
      }
    }
  }

  if (e.key === 'F4') { e.preventDefault(); if(window.toggleMic) window.toggleMic(); }
  if (e.key === 'F6') { e.preventDefault(); if(window.toggleTTS) window.toggleTTS(); }
  if (e.key === 'F7') { 
    e.preventDefault(); 
    window.open('/hecos/config/ui', '_blank'); 
  }
  if (e.key === 'F8') { e.preventDefault(); if(window.togglePTT) window.togglePTT(); }
  if (!window.HKS && e.altKey && (e.key === 'v' || e.key === 'V')) {
    e.preventDefault();
    if (window.toggleLiveVision) window.toggleLiveVision();
  }
});

window.updateGlobalVolume = function(val) {
  const vol = Math.max(0, Math.min(100, parseInt(val))) / 100;
  window.globalTTSVolume = vol;
  localStorage.setItem('hecos_global_volume', val);
  if (window.HecosTTSPlayer) window.HecosTTSPlayer.volume = vol;
  if (typeof window.companionSetVolume === 'function') window.companionSetVolume(vol);
  
  // Update all other historical players currently in the DOM
  document.querySelectorAll('.audio-badge audio').forEach(player => {
      player.volume = vol;
  });
};

// Initialize volume from localStorage
document.addEventListener('DOMContentLoaded', () => {
    const savedVol = localStorage.getItem('hecos_global_volume');
    if (savedVol !== null) {
        const slider = document.getElementById('global-volume-slider');
        const pct = document.getElementById('vol-pct');
        if (slider) slider.value = savedVol;
        if (pct) pct.textContent = savedVol + '%';
        window.updateGlobalVolume(savedVol);
    } else {
        window.updateGlobalVolume(100);
    }
    
});

window.refreshStatus = async function() {
  try {
    const r = await fetch('/hecos/status');
    if (!r.ok) throw new Error('offline');
    const d = await r.json();
    
    // Clear offline countdown if restored
    if (window._offlineCount !== undefined && window._offlineCount > 0) {
        window._offlineCount = 0;
        if (window._originalTitle) document.title = window._originalTitle;
    }
    
    const sbB = document.getElementById('sb-backend');
    const sbM = document.getElementById('sb-model');
    const sbS = document.getElementById('sb-soul');
    const tbM = document.getElementById('tb-model');
    if (sbB) {
        sbB.textContent = d.backend_label || d.backend || '—';
        sbB.title = d.backend_label || '';
    }
    if (sbM) {
        const fullModel = d.model || '—';
        sbM.title = fullModel;
        sbM.textContent = fullModel.includes('/') ? fullModel.split('/').pop() : fullModel;
    }
    if (sbS) sbS.textContent = d.persona || '—';

    // Only a per-session override (Quick Config draft or session preset) should prevent /hecos/status
    // from updating the persona/avatar/tool_mode.
    const sessionOverrideActive = !!(window.sfState && window.sfState.sessionHasDraft);

    // Tool-mode pill: once Quick Config is initialized (baselineState set), always read the
    // sf-payload-tools checkbox directly. sessionHasDraft only tracks *user edits* vs baseline,
    // so a soul with send_tools:false as its own default would have diff=0 → sessionHasDraft=false,
    // letting the server poll (system.yaml) overwrite the pill with the wrong value.
    // Fix: trust the live UI checkbox once QC is loaded; fall back to server only as bootstrap.
    if (d.tool_mode !== undefined && window.updateToolModeBadge) {
        // If tools are disabled at system level, that always wins
        if (d.disable_tools) {
            window.updateToolModeBadge('disabled');
        } else {
            const sfInitialized = !!(window.sfState && window.sfState.baselineState);
            const sfToolsEl = document.getElementById('sf-payload-tools');
            if (sfInitialized && sfToolsEl) {
                // QC loaded — read actual checkbox + scope mode, never the stale server value
                const isCustom = (window.sfState?.toolSelectionMode === 'custom');
                window.updateToolModeBadge(sfToolsEl.checked ? (isCustom ? 'custom' : 'native') : 'direct');
            } else if (!sfInitialized) {
                // QC not yet loaded — server value is the only source of truth
                window.updateToolModeBadge(d.tool_mode);
            }
            // sfInitialized but sfToolsEl not in DOM: panel not rendered yet — skip
        }
    }

    if (d.persona) window._globalPersonaName = d.persona;
    if (d.avatar) window._globalAvatar = d.avatar;
    
    if (!sessionOverrideActive) {
        const changed = (window.HecosAvatar !== d.avatar || window.HecosPersonaName !== d.persona);
        window.HecosPersonaName = d.persona || 'Hecos';
        if (d.avatar) window.HecosAvatar = d.avatar;
        if (changed && window.HecosWelcome && typeof window.HecosWelcome.show === 'function') {
            window.HecosWelcome.show(true);
        }
    }

    // Compact topbar pill 1: Hecos Server reachability (tooltip carries details, no text clutter)
    const serverPill = document.getElementById('tb-server-pill');
    const tbDot = document.getElementById('tb-status-dot');
    let storedOfflineTs = 0;
    try { storedOfflineTs = Number(sessionStorage.getItem('hecos_was_offline_ts') || 0); } catch (_) {}
    const wasOffline = (window._lastServerOnline === false) || (storedOfflineTs > 0);
    if (wasOffline && window.Presenter && typeof window.Presenter.notify === 'function') {
        const elapsedSec = storedOfflineTs > 0 ? Math.max(1, Math.round((Date.now() - storedOfflineTs) / 1000)) : 0;
        const durLabel = elapsedSec > 0 ? ` (after ${elapsedSec}s)` : '';
        window.Presenter.notify({
            type: 'system_status',
            text: `Hecos Server is back Online${durLabel}.`,
            title: 'Server Monitor',
            duration: 5000,
            persist: false,
        });
        try { sessionStorage.removeItem('hecos_was_offline_ts'); } catch (_) {}
    } else if (storedOfflineTs > 0 && !(window.Presenter && typeof window.Presenter.notify === 'function')) {
        // Keep flag until Presenter finishes booting so recovery notice isn't lost on refresh
    }
    window._lastServerOnline = true;
    const isServerOnline = true; // We just got a valid /hecos/status response
    if (serverPill) {
        serverPill.classList.remove('is-online', 'is-offline', 'is-unknown');
        serverPill.classList.add(isServerOnline ? 'is-online' : 'is-offline');
        serverPill.title = isServerOnline
            ? `Hecos Server: Online\nLast config save: ${d.config || '—'}`
            : `Hecos Server: ${window.I18N?.webui_chat_offline || 'Offline'}`;
    }
    if (tbDot) {
        tbDot.style.background = '';
        tbDot.style.boxShadow = '';
        tbDot.className = isServerOnline ? 'tb-status-dot pulsing' : 'tb-status-dot';
    }
    if (tbM) {
        tbM.textContent = isServerOnline ? 'Online' : (window.I18N?.webui_chat_offline || 'Offline');
        tbM.style.color = isServerOnline ? 'var(--green)' : 'var(--red)';
    }

    // Compact topbar pill 2: Active AI Backend reachability (auto-detects selected local/cloud backend)
    const backendPill = document.getElementById('tb-backend-pill');
    const backendDot = document.getElementById('tb-backend-dot');
    const backendIcon = document.getElementById('tb-backend-icon');
    const bh = d.backend_health || null;
    if (backendPill) {
        backendPill.classList.remove('is-online', 'is-offline', 'is-unknown');
        if (bh && typeof bh.online === 'boolean') {
            backendPill.classList.add(bh.online ? 'is-online' : 'is-offline');
            if (backendDot) {
                backendDot.className = bh.online ? 'tb-status-dot pulsing' : 'tb-status-dot';
            }
            if (backendIcon) {
                backendIcon.className = (bh.backend_mode === 'cloud')
                    ? 'fas fa-cloud tb-status-icon'
                    : 'fas fa-microchip tb-status-icon';
            }
            const bLabel = bh.label || d.backend_label || d.backend || 'Unknown';
            const bState = bh.online ? 'Online' : (window.I18N?.webui_chat_offline || 'Offline');
            const lines = [`AI Backend: ${bLabel} — ${bState}`];
            if (bh.model && bh.model !== '?') lines.push(`Model: ${bh.model}`);
            if (bh.endpoint) lines.push(`Endpoint: ${bh.endpoint}`);
            if (bh.detail) lines.push(`Status: ${bh.detail}`);
            backendPill.title = lines.join('\n');

            // Notify Presenter once on live backend online/offline transitions
            if (typeof window._lastBackendOnline === 'boolean' && window._lastBackendOnline !== bh.online) {
                if (window.Presenter && typeof window.Presenter.notify === 'function') {
                    window.Presenter.notify({
                        type: bh.online ? 'system_status' : 'system_warning',
                        text: bh.online
                            ? `AI Backend online: ${bLabel}${bh.model ? ' · ' + bh.model : ''}`
                            : `AI Backend offline: ${bLabel} — ${bh.detail || 'Unreachable'}`,
                        title: 'Backend Monitor',
                        duration: 6000,
                        persist: false,
                    });
                }
            }
            window._lastBackendOnline = bh.online;
        } else {
            const hasModel = !!(d.model && d.model !== '?');
            backendPill.classList.add(hasModel ? 'is-unknown' : 'is-offline');
            if (backendDot) backendDot.className = 'tb-status-dot';
            backendPill.title = `AI Backend: ${d.backend_label || d.backend || 'Unknown'}\nStatus: Checking...`;
        }
    }
    
    if (d.avatar_size) {
        window.HecosAvatarSize = d.avatar_size;
        window.HecosAvatarAnimate = d.avatar_animate !== undefined ? d.avatar_animate : true;
        // Apply size class globally to chat area
        const chatArea = document.getElementById('chat-area');
        if (chatArea) {
            chatArea.classList.remove('size-small', 'size-medium', 'size-large');
            chatArea.classList.add('size-' + d.avatar_size);
        }
    }
    // Reasoning display settings (default: show=true, collapsed=true)
    window.HecosShowReasoning      = d.show_reasoning      ?? true;
    window.HecosReasoningCollapsed = d.reasoning_collapsed ?? true;



    const micIsOn = (d.mic === 'ON');
    const pttIsOn = (d.ptt === 'ON');
    if (window._applyMicState) window._applyMicState(micIsOn);
    if (micIsOn && typeof window.initWebAudio === 'function') {
        window.initWebAudio().catch(() => {});
    }
    if (window._applyTTSState) window._applyTTSState(d.tts === 'ON');
    // PTT can only be ON if MIC is also ON — enforce this dependency client-side
    if (window._applyPTTState) window._applyPTTState(micIsOn && pttIsOn);
    if (d.audio_backend && typeof d.audio_backend === 'object') {
        window.HecosAudioStatus = d.audio_backend;
    }
    if (typeof window.updateSidebarAudioTooltips === 'function') {
        window.updateSidebarAudioTooltips(window.HecosAudioStatus);
    }
    if (!sessionOverrideActive && window.sfUpdateTooltip && window.sfState?.globalDefaultSoul) {
        window.sfUpdateTooltip(window.sfState.globalDefaultSoul, window.sfState.globalDefaultSoulId);
    }
    if (window.HecosChatStatus && typeof window.HecosChatStatus.syncBackendSpeaking === 'function') {
        window.HecosChatStatus.syncBackendSpeaking(Boolean(d.system_speaking), {
            sessionId: d.speaking_session_id || null,
            personaName: d.speaking_persona || '',
        });
    }
    


  } catch(e) {
    // Increment offline counter and update document title for background visibility
    window._offlineCount = (window._offlineCount || 0) + 1;
    if (!window._originalTitle) window._originalTitle = document.title;
    document.title = `(${window._offlineCount}) Restarting... | ${window._originalTitle.replace(/^\(\d+\) Restarting\.\.\. \| /, '')}`;

    if (window._lastServerOnline !== false) {
        try {
            if (!sessionStorage.getItem('hecos_was_offline_ts')) {
                sessionStorage.setItem('hecos_was_offline_ts', String(Date.now()));
            }
        } catch (_) {}
        if (window.Presenter && typeof window.Presenter.notify === 'function') {
            window.Presenter.notify({
                type: 'system_warning',
                text: 'Hecos Server offline or restarting — retrying...',
                title: 'Server Monitor',
                duration: 6000,
                persist: false,
            });
        }
    }
    window._lastServerOnline = false;
    const serverPill = document.getElementById('tb-server-pill');
    const tbM = document.getElementById('tb-model');
    const tbDot = document.getElementById('tb-status-dot');
    const backendPill = document.getElementById('tb-backend-pill');
    const backendDot = document.getElementById('tb-backend-dot');
    if (serverPill) {
        serverPill.classList.remove('is-online', 'is-unknown');
        serverPill.classList.add('is-offline');
        serverPill.title = `Hecos Server: ${window.I18N?.webui_chat_offline || 'Offline'} (reconnecting...)`;
    }
    if (tbM) {
        tbM.textContent = (window.I18N && window.I18N.webui_chat_offline) ? window.I18N.webui_chat_offline : 'Offline';
        tbM.style.color = 'var(--red)';
    }
    if (tbDot) {
        tbDot.style.background = '';
        tbDot.style.boxShadow = '';
        tbDot.className = 'tb-status-dot';
    }
    if (backendPill) {
        backendPill.classList.remove('is-online', 'is-offline');
        backendPill.classList.add('is-unknown');
        backendPill.title = 'AI Backend: Unknown (Hecos Server offline)';
    }
    if (backendDot) {
        backendDot.className = 'tb-status-dot';
    }
  }
};

window.loadPlugins = async function() {
  // HIDDEN: the user requested to remove the Active Plugins section from the sidebar for now
  // to save space and unnecessary processing.
};

window.toggleSidebarDesktop = function() {
  const sb = document.getElementById('sidebar');
  if(!sb) return;
  const isCollapsed = sb.classList.toggle('collapsed');
  localStorage.setItem('sidebarCollapsed', isCollapsed);
};

// Start periodic checks
document.addEventListener('DOMContentLoaded', () => {
    if (localStorage.getItem('sidebarCollapsed') === 'true') {
      const sb = document.getElementById('sidebar');
      if (sb) sb.classList.add('collapsed');
    }
    window.refreshStatus();
    window.loadPlugins();
    setInterval(window.refreshStatus, 4000);
    
    if (window.userInput && !window.isMobile && window.innerWidth > 768) {
      window.userInput.focus();
    }
    
    // Heartbeat
    setInterval(() => {
      fetch('/hecos/heartbeat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ type: 'chat' })
      }).catch(() => {});
    }, 5000);
});



window.updateToolModeBadge = function(mode) {
    const chip = document.getElementById('tb-tool-mode-chip');
    const icon = document.getElementById('tb-tool-mode-icon');
    const label = document.getElementById('tb-tool-mode-label');
    if (!chip || !icon || !label) return;

    chip.classList.remove('tool-mode-native', 'tool-mode-direct', 'tool-mode-disabled');
    if (mode === 'direct' || mode === false) {
        chip.classList.add('tool-mode-direct');
        icon.className = 'fas fa-forward';
        label.textContent = 'Direct Commands';
        chip.title = 'Direct Commands Mode: Tool schemas stripped for maximum speed (~8k tokens saved). Lazy-loaded plugins (IMAGE_GEN, CALENDAR, etc.) cannot be auto-triggered — use /img for images. Direct /img and /search commands active. Open Preset Manager to configure.';
    } else if (mode === 'disabled') {
        chip.classList.add('tool-mode-disabled');
        icon.className = 'fas fa-comments';
        label.textContent = 'Chat Only';
        chip.title = 'Chat Only Mode: Tool execution disabled at system level. Open Preset Manager to configure.';
    } else if (mode === 'custom') {
        chip.classList.add('tool-mode-native');
        icon.className = 'fas fa-sliders-h';
        const selCount = (window.sfState?.selectedTools || []).length;
        label.textContent = `Tools: Granular${selCount ? ' (' + selCount + ')' : ''}`;
        chip.title = 'Granular Tool Selection Mode: Only selected modules/tools are exposed to the LLM in this chat/preset. Open Preset Manager to configure.';
    } else {
        chip.classList.add('tool-mode-native');
        icon.className = 'fas fa-toolbox';
        label.textContent = 'Tools: ON';
        chip.title = 'Native Tool Calling Mode: JSON function schemas loaded in model payload. Open Preset Manager to configure.';
    }
};

window.openPayloadConfig = function() {
    if (typeof window.sfTogglePanel === 'function') {
        window.sfTogglePanel(true);
        const drawer = document.getElementById('sf-payload-drawer');
        const btn = document.getElementById('sf-toggle-payload-btn');
        if (drawer && (drawer.style.display === 'none' || !drawer.style.display)) {
            if (typeof window.sfToggleDrawer === 'function') {
                window.sfToggleDrawer('sf-payload-drawer', btn);
            }
        }
        setTimeout(() => {
            if (drawer) drawer.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }, 150);
    }
};
