/**
 * chat_ui.js
 * Handles general DOM interactions, keyboard shortcuts, plugins sidebar, and UI state polling.
 */

window.I18N = window.I18N || {};

const chatArea   = document.getElementById('chat-area');
const userInput  = document.getElementById('user-input');
const sendBtn    = document.getElementById('send-btn');

window.chatArea = chatArea;
window.userInput = userInput;
window.sendBtn = sendBtn;

window.isMobile = /Android|webOS|iPhone|iPad|iPod|BlackBerry|IEMobile|Opera Mini/i.test(navigator.userAgent);

// --- Typing / Streaming Cursor Variants (console | cli_squares | dots) ---
window.getTypingCursorStyle = function() {
    const raw = (window.cfg && window.cfg.plugins && window.cfg.plugins.WEB_UI)
        ? window.cfg.plugins.WEB_UI.chatui_cursor_style
        : 'console';
    return ['console', 'cli_squares', 'dots'].includes(raw) ? raw : 'console';
};

window.createTypingCursor = function(styleOverride) {
    const style = ['console', 'cli_squares', 'dots'].includes(styleOverride)
        ? styleOverride
        : window.getTypingCursorStyle();
    const el = document.createElement('span');
    el.className = `cursor cursor-${style}`;
    if (style === 'cli_squares') {
        el.innerHTML = '<i></i><i></i><i></i><i></i>';
    } else if (style === 'dots') {
        el.innerHTML = '<i></i><i></i><i></i>';
    }
    return el;
};

window.getTypingCursorHtml = function(styleOverride) {
    return window.createTypingCursor(styleOverride).outerHTML;
};

window.applyTypingCursorStyle = function(style) {
    const norm = ['console', 'cli_squares', 'dots'].includes(style) ? style : 'console';
    window.cfg = window.cfg || {};
    window.cfg.plugins = window.cfg.plugins || {};
    window.cfg.plugins.WEB_UI = Object.assign(window.cfg.plugins.WEB_UI || {}, {
        chatui_cursor_style: norm
    });
    document.querySelectorAll('#chat-area .cursor').forEach(oldEl => {
        const fresh = window.createTypingCursor(norm);
        if (oldEl.parentNode) oldEl.parentNode.replaceChild(fresh, oldEl);
    });
};

window.applyAgentConfigLive = function(agentCfg) {
    if (!agentCfg || typeof agentCfg !== 'object') return;
    window.cfg = window.cfg || {};
    window.cfg.agent = Object.assign(window.cfg.agent || {}, agentCfg);
};

// Cross-tab instant sync from Settings panel without page reload
try {
    if (typeof BroadcastChannel !== 'undefined') {
        const _chUi = new BroadcastChannel('hecos_chat_ui');
        _chUi.onmessage = (e) => {
            const d = e && e.data;
            if (!d) return;
            if (d.type === 'chat_ui_config_updated' && d.chatui_cursor_style) {
                window.applyTypingCursorStyle(d.chatui_cursor_style);
            } else if (d.type === 'agent_config_updated' && d.agent) {
                window.applyAgentConfigLive(d.agent);
            }
        };
    }
    window.addEventListener('storage', (e) => {
        if (!e || e.key !== 'hecos_chat_ui_sync' || !e.newValue) return;
        try {
            const d = JSON.parse(e.newValue);
            if (d && d.type === 'chat_ui_config_updated' && d.chatui_cursor_style) {
                window.applyTypingCursorStyle(d.chatui_cursor_style);
            } else if (d && d.type === 'agent_config_updated' && d.agent) {
                window.applyAgentConfigLive(d.agent);
            }
        } catch (_) {}
    });
} catch (_) {}

// --- Input History Logic ---
window._ihIndex = -1;
window._ihDraft = "";

window.saveInputHistory = function(text) {
    const cfg = (window.cfg && window.cfg.input_history) ? window.cfg.input_history : { enabled: true, persist: true, deduplicate: true, max_entries: 5 };
    console.log('[InputHistory:Web] saveInputHistory called. enabled=', cfg.enabled, 'text=', text);
    if (!cfg.enabled) { console.log('[InputHistory:Web] Disabled, skipping.'); return; }
    
    let hist = [];
    const storage = cfg.persist ? localStorage : sessionStorage;
    try { hist = JSON.parse(storage.getItem('hecos_ih') || '[]'); } catch(e){ console.warn('[InputHistory:Web] Parse error:', e); }
    
    if (cfg.deduplicate && hist.length > 0 && hist[hist.length - 1] === text) {
        console.log('[InputHistory:Web] Deduplicate: same as last entry, skipping.');
        window._ihIndex = -1;
        return;
    }
    
    hist.push(text);
    if (hist.length > (cfg.max_entries || 5)) hist = hist.slice(-(cfg.max_entries || 5));
    
    storage.setItem('hecos_ih', JSON.stringify(hist));
    window._ihIndex = -1;
    window._ihDraft = "";
    console.log('[InputHistory:Web] Saved. Total entries:', hist.length, '| Storage:', cfg.persist ? 'localStorage' : 'sessionStorage');
};

window.clearInputHistory = function() {
    localStorage.removeItem('hecos_ih');
    sessionStorage.removeItem('hecos_ih');
    window._ihIndex = -1;
    console.log('[InputHistory:Web] History cleared.');
};

function _initInputHistoryListener() {
    const inp = document.getElementById('user-input');
    if (!inp) {
        console.warn('[InputHistory:Web] user-input element not found, will retry...');
        setTimeout(_initInputHistoryListener, 500);
        return;
    }
    console.log('[InputHistory:Web] Listener registered on #user-input');
    inp.addEventListener('keydown', function(e) {
        if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return;
        
        const cfg = (window.cfg && window.cfg.input_history) ? window.cfg.input_history : { enabled: true, persist: true };
        if (!cfg.enabled) { console.log('[InputHistory:Web] Disabled.'); return; }
        
        const storage = cfg.persist ? localStorage : sessionStorage;
        let hist = [];
        try { hist = JSON.parse(storage.getItem('hecos_ih') || '[]'); } catch(err){}
        
        console.log('[InputHistory:Web] ArrowKey pressed. History size:', hist.length, '| idx:', window._ihIndex);
        
        if (hist.length === 0) {
            console.log('[InputHistory:Web] No history in storage.');
            // Show a brief hint below the input box
            let hint = document.getElementById('_ih_empty_hint');
            if (!hint) {
                hint = document.createElement('div');
                hint.id = '_ih_empty_hint';
                hint.style.cssText = [
                    'position:absolute', 'bottom:calc(100% + 6px)', 'left:50%',
                    'transform:translateX(-50%)', 'background:rgba(30,30,40,0.92)',
                    'color:#aaa', 'font-size:12px', 'padding:5px 14px',
                    'border-radius:8px', 'pointer-events:none',
                    'border:1px solid rgba(255,255,255,0.08)',
                    'white-space:nowrap', 'opacity:0',
                    'transition:opacity 0.2s ease', 'z-index:9999'
                ].join(';');
                hint.textContent = '⏱ No input history yet — type a message and press Enter';
                (inp.parentElement || document.body).style.position = 'relative';
                (inp.parentElement || document.body).appendChild(hint);
            }
            hint.style.opacity = '1';
            clearTimeout(hint._hideTimer);
            hint._hideTimer = setTimeout(() => { hint.style.opacity = '0'; }, 2000);
            e.preventDefault();
            return;
        }

        if (window._ihIndex === -1) {
            window._ihDraft = inp.value;
            window._ihIndex = hist.length;
        }

        if (e.key === 'ArrowUp') {
            if (window._ihIndex > 0) window._ihIndex--;
        } else {
            if (window._ihIndex < hist.length) window._ihIndex++;
        }

        if (window._ihIndex >= hist.length) {
            inp.value = window._ihDraft;
            window._ihIndex = -1;
        } else {
            inp.value = hist[window._ihIndex];
        }
        if (typeof window.autoResize === 'function') window.autoResize(inp);
        console.log('[InputHistory:Web] Set input to:', inp.value, '| idx:', window._ihIndex);
        e.preventDefault();
    });
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', _initInputHistoryListener);
} else {
    _initInputHistoryListener();
}
// ---------------------------

window.hideWelcome = function() {
  if (window.HecosWelcome) window.HecosWelcome.hide();
};

window.autoResize = function(ta) {
  ta.style.height = 'auto';
  ta.style.height = Math.min(ta.scrollHeight, 160) + 'px';
};

window.handleKey = function(e) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    if (window.sendMessage) window.sendMessage();
  }
};

window.startPrompt = function(text) {
  if (window.HecosWelcome) {
    window.HecosWelcome.startPrompt(text);
  } else if (userInput) {
    userInput.value = text;
    window.autoResize(userInput);
    if (window.sendMessage) window.sendMessage();
  }
};

window.clearChat = async function() {
  // If chat history manager is available, create a new session (handles auto-wipe internally)
  if (window.newChatSession) {
    await window.newChatSession();
    return;  // newChatSession already calls clearChat UI-side
  }
  // Fallback: just clear the DOM
  window.chatHistory = [];
  if (chatArea) chatArea.innerHTML = '';
  if (window.HecosWelcome) window.HecosWelcome.show();
};

window._clearChatDOM = function() {
  window.chatHistory = [];
  if (chatArea) chatArea.innerHTML = '';
  if (window.HecosWelcome) window.HecosWelcome.show();
};

window.clearInput = function() {
  if (window.userInput) {
    window.userInput.value = '';
    window.autoResize(window.userInput);
    if (!window.isMobile && window.innerWidth > 768) {
      window.userInput.focus();
    }
  }
};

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

/**
 * Stop ONLY LLM generation + reset chat state so new commands can be sent.
 * Returns true if there was an active generation, false otherwise.
 */
window.stopGeneration = function() {
  const wasStreaming = !!window.isStreaming;
  console.log("[Chat] stopGeneration triggered, wasStreaming:", wasStreaming);
  if (!wasStreaming) return false;

  try { fetch('/api/system/stop', {method: 'POST'}).catch(()=>{}); } catch(e) {}
  
  if (window.HecosChatStatus && window.chatHistoryState?.activeSessionId) {
    window.HecosChatStatus.markStreamEnd(window.chatHistoryState.activeSessionId, 'stopped');
  }
  if (window.AgentUI) window.AgentUI.finalize();
  window.isStreaming = false;
  if (sendBtn) sendBtn.disabled = false;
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

  // Stop audio
  window.stopAudioPlayback();
  if (window.HecosAudioBus) window.HecosAudioBus.stopAll('main_chat');
  if (window.showStopVoiceBtn) window.showStopVoiceBtn(false);

  // Stop backend generation
  try { fetch('/api/audio/stop', {method: 'POST'}).catch(()=>{}); } catch(e) {}
  try { fetch('/api/system/stop', {method: 'POST'}).catch(()=>{}); } catch(e) {}

  // Reset chat state unconditionally to recover from any stuck state
  if (window.HecosChatStatus) {
    if (window.chatHistoryState?.activeSessionId) {
      window.HecosChatStatus.markStreamEnd(window.chatHistoryState.activeSessionId, 'stopped');
    }
    window.HecosChatStatus.clearSpeakingLocal();
  }
  if (window.AgentUI) window.AgentUI.finalize();
  window.isStreaming = false;
  if (sendBtn) sendBtn.disabled = false;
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
  const isLLMActive = !!window.isStreaming;
  const isActive = isTTSActive || isLLMActive;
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

    const isConnected = !!d.model;
    if (tbM) {
        tbM.textContent = isConnected ? 'Online' : (window.I18N?.webui_chat_offline || 'Offline');
        tbM.style.color = isConnected ? 'var(--green)' : 'var(--red)';
    }
    const tbDot = document.getElementById('tb-status-dot');
    if (tbDot) {
        tbDot.style.background = isConnected ? 'var(--green)' : 'var(--red)';
        tbDot.style.boxShadow = isConnected ? '0 0 8px var(--green)' : '0 0 8px var(--red)';
        tbDot.className = isConnected ? 'pulsing' : '';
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

    const tbM = document.getElementById('tb-model');
    const tbDot = document.getElementById('tb-status-dot');
    if (tbM) {
        tbM.textContent = (window.I18N && window.I18N.webui_chat_offline) ? window.I18N.webui_chat_offline : 'Offline';
        tbM.style.color = 'var(--red)';
    }
    if (tbDot) {
        tbDot.style.background = 'var(--red)';
        tbDot.style.boxShadow = '0 0 8px var(--red)';
        tbDot.className = '';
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
