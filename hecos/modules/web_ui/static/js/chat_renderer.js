// chat_renderer.js
// Handles DOM manipulation, Markdown parsing, and UI Bubble logic

window.currentAudio = null;

// Initialize reasoning display defaults EARLY so renderThinkBlock is never
// skipped due to a race condition with the /hecos/status poll.
// The status poll will override these values once it resolves.
if (window.HecosShowReasoning === undefined)      window.HecosShowReasoning      = true;
if (window.HecosReasoningCollapsed === undefined)  window.HecosReasoningCollapsed = true;

function addBubble(role, text, id, opts) {
  const isUser = role === 'user';
  const msg = document.createElement('div');
  msg.className = `msg ${isUser?'user':'ai'}`;
  if(id) msg.id = id;

  const avatar = document.createElement('div');
  avatar.className = `msg-avatar`;
  
  if (isUser) {
    const usrSrc = window.HecosUserAvatar;
    if (usrSrc) {
        avatar.innerHTML = `
        <div class="avatar-zoom-wrapper" style="width:100%; height:100%; display:flex; align-items:center; justify-content:center;" onclick="if(window.openUserGallery) window.openUserGallery('${usrSrc}'); else window.openAvatarFull('${usrSrc}', 'image', true)">
          <img src="${usrSrc}" style="width:100%; height:100%; object-fit:cover; border-radius:50%;" onerror="this.outerHTML='<i class=\\'fas fa-user\\'></i>'">
          <div class="avatar-zoom-icon"><i class="fas fa-search-plus"></i></div>
        </div>`;
    } else {
        avatar.innerHTML = '<i class="fas fa-user"></i>';
    }
  } else {
    const defaultAvatarSrc = window.HecosAvatar || "/assets/Hecos_Logo_SQR_NBG_LogoOnly.png";
    // Use the persona_name snapshot frozen at message-write time (if available), else current avatar
    const personaForAvatar = (opts && opts.persona_name) ? opts.persona_name : null;

    const renderAvatar = (avatarInfo) => {
      // Allow legacy path string fallback
      const avatarSrc = typeof avatarInfo === 'string' ? avatarInfo : (avatarInfo.url || "/assets/Hecos_Logo_SQR_NBG_LogoOnly.png");
      const avatarType = typeof avatarInfo === 'string' ? 'image' : (avatarInfo.type || 'image');
      
      if (avatarType === 'video') {
          const autoPlayAttr = (window.HecosAvatarAnimate !== false) ? 'autoplay loop' : '';
          avatar.innerHTML = `
            <div class="avatar-zoom-wrapper" style="width:100%; height:100%; display:flex; align-items:center; justify-content:center;" onclick="if(window.openSoulGallery) window.openSoulGallery('${avatarSrc}'); else window.openAvatarFull('${avatarSrc}', 'video')">
              <video src="${avatarSrc}" ${autoPlayAttr} muted playsinline style="width:100%; height:100%; object-fit:cover; border-radius:50%;"></video>
              <div class="avatar-zoom-icon"><i class="fas fa-search-plus"></i></div>
            </div>`;
      } else {
          const imgStyle = avatarSrc !== "/assets/Hecos_Logo_SQR_NBG_LogoOnly.png"
            ? "object-fit:cover; border-radius:50%;"
            : "filter:drop-shadow(0 0 5px rgba(108,140,255,0.4));";
          avatar.innerHTML = `
            <div class="avatar-zoom-wrapper" style="width:100%; height:100%; display:flex; align-items:center; justify-content:center;" onclick="if(window.openSoulGallery) window.openSoulGallery('${avatarSrc}'); else window.openAvatarFull('${avatarSrc}', 'image')">
              <img src="${avatarSrc}" onerror="this.src='/assets/Hecos_Logo_SQR_NBG_LogoOnly.png';" style="${imgStyle}">
              <div class="avatar-zoom-icon"><i class="fas fa-search-plus"></i></div>
            </div>`;
      }
    };

    if (personaForAvatar) {
      // Start with current avatar, then async-update to the frozen persona avatar
      renderAvatar(defaultAvatarSrc);
      fetch(`/api/persona/avatar?persona=${encodeURIComponent(personaForAvatar)}`)
        .then(r => r.json())
        .then(d => { if (d.ok && d.avatar_path) renderAvatar({url: d.avatar_path, type: d.avatar_type || 'image'}); })
        .catch(() => {});
    } else {
      renderAvatar(defaultAvatarSrc);
    }
  }
  
  const wrapper = document.createElement('div');
  wrapper.className = 'msg-content-wrapper';

  // Detect Flows automation metadata (new structured model_info OR legacy "[Flow] " prompt prefix)
  let _earlyParsedMI = null;
  if (opts && opts.model_info) {
      try {
          _earlyParsedMI = typeof opts.model_info === 'string' ? JSON.parse(opts.model_info) : opts.model_info;
      } catch (_) {}
  }
  const _earlySrc = String((_earlyParsedMI && _earlyParsedMI.source) || '').toUpperCase();
  const _isLegacyFlowPrompt = Boolean(isUser && typeof text === 'string' && text.startsWith('[Flow] '));
  const _isFlowAuto = Boolean(
      (_earlyParsedMI && (_earlyParsedMI.automation === true || _earlySrc.startsWith('FLOW_'))) ||
      _isLegacyFlowPrompt
  );
  const _displayText = _isLegacyFlowPrompt ? text.slice(7) : text;

  const header = document.createElement('div');
  header.className = 'msg-header';

  const nameEl = document.createElement('span');
  nameEl.className = 'msg-name';
  if (isUser) {
    nameEl.textContent = _isFlowAuto ? 'Flow Automation' : (window.HecosUserName || 'User');
  } else {
    // Use the persona_name frozen at write time (historical restore), else fall back to current
    const rawName = (opts && opts.persona_name) ? opts.persona_name : (window.HecosPersonaName || 'Hecos');
    nameEl.textContent = rawName.replace(/_/g, ' ').replace(/\.yaml$/i, '');
  }

  const timeEl = document.createElement('span');
  timeEl.className = 'msg-time';
  const rawTs = (opts && opts.timestamp) ? opts.timestamp : new Date().toISOString();
  const ts = (window.HecosDateTime && window.HecosDateTime.parseDate(rawTs)) || new Date(rawTs);
  timeEl.textContent = window.HecosDateTime
    ? window.HecosDateTime.formatTime(ts)
    : ts.toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'});
  msg.dataset.timestamp = String(rawTs);
  if (_displayText) msg.dataset.rawContent = String(_displayText);

  header.appendChild(nameEl);
  if (_isFlowAuto) {
      msg.classList.add('is-proactive', 'flow-auto-msg', isUser ? 'flow-auto-prompt' : 'flow-auto-reply');
      const flowName = String((_earlyParsedMI && (_earlyParsedMI.flow_name || _earlyParsedMI.flow_id)) || '').trim();
      const flowRole = String((_earlyParsedMI && _earlyParsedMI.flow_role) || (isUser ? 'prompt' : 'reply')).toLowerCase();
      const badge = document.createElement('span');
      badge.className = `flow-chat-badge${isUser ? ' is-prompt' : ''}`;
      const prefix = isUser ? 'Flow Prompt' : (flowRole === 'message' ? 'Flow' : 'Flow Reply');
      const badgeText = flowName ? `${prefix} · ${flowName}` : prefix;
      badge.title = flowName ? `Automated by Hecos Flows: ${flowName}` : 'Automated by Hecos Flows';
      badge.innerHTML = `<i class="fas fa-diagram-project" aria-hidden="true"></i> <span></span>`;
      badge.querySelector('span').textContent = badgeText;
      header.appendChild(badge);
      if (typeof window.hecosBuildEventQuickLinks === 'function') {
          const ql = window.hecosBuildEventQuickLinks({
              eventType: (_earlyParsedMI && _earlyParsedMI.event_type) || '',
              flowId: (_earlyParsedMI && _earlyParsedMI.flow_id) || '',
              source: (_earlyParsedMI && _earlyParsedMI.source) || '',
          });
          if (ql) header.appendChild(ql);
      }
  }
  header.appendChild(timeEl);
  wrapper.appendChild(header);

  const bubble = document.createElement('div');
  bubble.className = 'msg-bubble';
  if(_displayText) {
      bubble.innerHTML = renderMarkdown(_displayText);
      if (bubble.querySelector('.chat-pdf-preview, .chat-html-preview')) {
          bubble.classList.add('has-pdf');
          msg.classList.add('has-pdf');
      }
      if (window.HecosMermaid && typeof window.HecosMermaid.renderInContainer === 'function') {
          window.HecosMermaid.renderInContainer(bubble, { streaming: Boolean(opts && opts.streaming) });
      }
  }
  if (!isUser && typeof window.syncBubbleVisualState === 'function') {
      window.syncBubbleVisualState(bubble, _displayText, opts);
  }
  
  wrapper.appendChild(bubble);
  msg.appendChild(avatar);
  msg.appendChild(wrapper);

  if (opts && opts.model_info) {
      msg.dataset.modelInfo = typeof opts.model_info === 'string' ? opts.model_info : JSON.stringify(opts.model_info);
      let parsedModelInfo = _earlyParsedMI;
      if (!parsedModelInfo) {
          try {
              parsedModelInfo = typeof opts.model_info === 'string' ? JSON.parse(opts.model_info) : opts.model_info;
          } catch (e) {}
      }

      window.attachModelInfoTooltip(bubble, opts.model_info);

      // Tag proactive/vision/flow bubbles so the toolbar filter can hide/show them instantly
      if (parsedModelInfo) {
          const src = String(parsedModelInfo.source || '').toUpperCase();
          if (
              parsedModelInfo.proactive === true ||
              parsedModelInfo.automation === true ||
              src.startsWith('PROACTIVE_') ||
              src.startsWith('FLOW_') ||
              src.startsWith('VISION_LIVE') ||
              src.startsWith('VISION_CORE') ||
              src.startsWith('HECOS_BOOT')
          ) {
              msg.classList.add('is-proactive');
          }
      }

      // Restore persisted Agent Trace timeline if present in model_info
      if (parsedModelInfo && parsedModelInfo.agent_trace && window.AgentUI && typeof window.AgentUI.renderHistoricalTrace === 'function') {
          window.AgentUI.renderHistoricalTrace(parsedModelInfo.agent_trace, msg);
      }
  }
  
  const chatArea = document.getElementById('chat-area');
  if (chatArea) {
      chatArea.appendChild(msg);
      chatArea.scrollTop = chatArea.scrollHeight;
  }
  
  // Track last real AI bubble for audio_ready (don't use :last-child which breaks when action-log divs follow)
  if (!isUser) {
      window._lastAiBubble = bubble;
      if (opts && opts.audio_file) {
          bubble.dataset.audioId = opts.audio_file;
          // Pre-load the audio badge for historical messages (without autoplay)
          if (typeof window.tryLoadAudio === 'function') {
              window.tryLoadAudio(bubble, false);
          }
      }
  }
  
  const hIdx = (opts && opts.historyIndex !== undefined) ? opts.historyIndex : 
               ((window.chatHistory) ? window.chatHistory.length - 1 : -1);

  if (typeof window.attachMessageActions === 'function') {
    window.attachMessageActions(msg, isUser ? 'user' : 'ai', hIdx);
  }
  return { msg, bubble };
}

window.hecosBuildEventQuickLinks = function (opts) {
  const rawEv = String((opts && opts.eventType) || '').trim();
  const rawSrc = String((opts && opts.source) || '').trim();
  let flowId = String((opts && opts.flowId) || '').trim();
  if (!flowId && /^FLOW:/i.test(rawSrc)) {
    flowId = rawSrc.slice(5).trim();
  }
  const cmpTarget = rawEv || flowId;
  if (!cmpTarget && !flowId) return null;

  const wrap = document.createElement('span');
  wrap.className = 'hecos-ev-quicklinks';

  if (cmpTarget) {
    const cmpBtn = document.createElement('button');
    cmpBtn.type = 'button';
    cmpBtn.className = 'hecos-ev-qbtn is-cmp';
    cmpBtn.title = `Configure '${cmpTarget}' in Proactive Companion`;
    cmpBtn.innerHTML = '<i class="fas fa-sliders" aria-hidden="true"></i>';
    cmpBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      const url = `/hecos/config/ui?edit_event=${encodeURIComponent(cmpTarget)}#companion`;
      window.open(url, '_blank');
    });
    wrap.appendChild(cmpBtn);
  }

  const flowBtn = document.createElement('button');
  flowBtn.type = 'button';
  flowBtn.className = 'hecos-ev-qbtn is-flow';
  flowBtn.title = flowId
    ? `Open flow '${flowId}' in Hecos Flows Studio`
    : `Sync & open '${rawEv}' in Hecos Flows Studio`;
  flowBtn.innerHTML = '<i class="fas fa-diagram-project" aria-hidden="true"></i>';
  flowBtn.addEventListener('click', async (e) => {
    e.stopPropagation();
    if (flowId) {
      window.open(`/flows?open=${encodeURIComponent(flowId)}`, '_blank');
      return;
    }
    if (!rawEv) return;
    flowBtn.disabled = true;
    const popup = window.open('about:blank', '_blank');
    try {
      const res = await fetch(`/api/ext/companion/events/${encodeURIComponent(rawEv)}/open-in-flows`, { method: 'POST' });
      const data = await res.json();
      if (res.ok && data.ok && data.url) {
        if (popup) popup.location.href = data.url;
        else window.open(data.url, '_blank');
      } else {
        if (popup) popup.close();
        if (typeof window.showToast === 'function') {
          window.showToast('Open in Flows error: ' + ((data && data.error) || 'Flows unavailable'), 'error');
        }
      }
    } catch (err) {
      if (popup) popup.close();
      if (typeof window.showToast === 'function') {
        window.showToast('Open in Flows failed: ' + err, 'error');
      }
    } finally {
      flowBtn.disabled = false;
    }
  });
  wrap.appendChild(flowBtn);

  return wrap;
};

window.openAvatarFull = function(src, type = 'image', isUser = false) {
  if (window.HecosGallery) {
    const itemName = isUser ? (window.HecosUserName || 'Admin') : (window.HecosPersonaName || 'Avatar');
    const opts = {
      title: '<i class="fas fa-user-circle"></i> Avatar',
      hideFolder: true
    };
    if (!isUser) {
        opts.extraActions = () => window.HecosGallery.button('⚙️ Manage', () => window.open('/hecos/config/ui#ia', '_blank'));
    }
    window.HecosGallery.open([{ url: src, name: itemName, type: type }], 0, opts);
  } else {
    // Fallback if gallery not loaded
    let lb = document.getElementById('avatar-lightbox');
    if (!lb) {
      lb = document.createElement('div');
      lb.id = 'avatar-lightbox';
      lb.onclick = () => lb.classList.remove('active');
      document.body.appendChild(lb);
    }
    
    if (type === 'video') {
      lb.innerHTML = `<video src="${src}" autoplay loop muted playsinline></video>`;
    } else {
      lb.innerHTML = `<img src="${src}">`;
    }
    
    setTimeout(() => lb.classList.add('active'), 10);
  }
};

function _createPlanBadgeEl(tag) {
  const upper = String(tag || '').toUpperCase();
  const cls = _PLAN_BADGE_MAP[upper];
  if (!cls) return null;
  const span = document.createElement('span');
  span.className = `ap-md-badge ${cls}`;
  span.textContent = upper;
  return span;
}

window.syncBubbleVisualState = function(bubbleEl, rawText, opts = {}) {
  if (!bubbleEl || !bubbleEl.classList) return;
  const msgEl = bubbleEl.closest ? bubbleEl.closest('.msg') : null;
  if (msgEl && msgEl.classList.contains('user')) return;

  bubbleEl.classList.remove('is-streaming', 'is-error', 'is-system-ok');
  const txt = String(rawText || '');

  if (opts && opts.streaming) {
    bubbleEl.classList.add('is-streaming');
    return;
  }
  if ((opts && opts.isError) || /^\s*(?:❌|⚠️\s*\*\*(?:Error|Errore))/i.test(txt)) {
    bubbleEl.classList.add('is-error');
    return;
  }
  if (/^\s*✅/.test(txt) && txt.length < 300) {
    bubbleEl.classList.add('is-system-ok');
  }
};

window.addEventListener('hecos:datetime-changed', function () {
    if (!window.HecosDateTime) return;
    document.querySelectorAll('#chat-area .msg[data-timestamp]').forEach(function (msgEl) {
        const tEl = msgEl.querySelector('.msg-time');
        if (tEl && msgEl.dataset.timestamp) {
            tEl.textContent = window.HecosDateTime.formatTime(msgEl.dataset.timestamp);
        }
    });
});

// Alias used by chat_history.js to restore historical messages
window.appendMessage = function(role, text, opts = {}) {
    if (!text || opts.noSave === undefined) opts.noSave = true;
    if (!text || !text.trim()) return;

    let displayHtml = text;
    let thinkText = null;

    if (role === 'user' && displayHtml && displayHtml.includes('[CONTESTO ALLEGATO]:')) {
        displayHtml = displayHtml.split('[CONTESTO ALLEGATO]:')[0].trim();
    }

    if (role !== 'user' && text) {
        // 1. Native JSON format fallback for history
        if (text.trim().startsWith('{') && text.trim().endsWith('}')) {
            try {
                const parsed = JSON.parse(text);
                if (parsed.response && parsed.response.text) {
                    displayHtml = parsed.response.text;
                    if (parsed.thought && parsed.thought.reasoning) {
                        thinkText = parsed.thought.reasoning;
                    }
                }
            } catch (e) {
                // Not JSON, ignore
            }
        }
        // 2. <think> tag extraction for history
        if (!thinkText) {
            const thinkMatch = displayHtml.match(/<think>([\s\S]*?)<\/think>/i);
            if (thinkMatch) {
                thinkText = thinkMatch[1].trim();
                displayHtml = displayHtml.replace(/<think>[\s\S]*?<\/think>/gi, '').trim();
            }
        }
        // 3. Bare </think> tag (model omitted opening tag — most common for local models)
        if (!thinkText && displayHtml.includes('</think>')) {
            const parts = displayHtml.split('</think>');
            thinkText = parts[0].trim();
            displayHtml = parts.slice(1).join('').trim();
        }
    }

    const { msg, bubble } = window.addBubble(role, displayHtml, null, opts);
    if (msg) {
        msg.dataset.rawContent = displayHtml || text || '';
    }
    if (bubble && bubble.querySelector('.chat-pdf-preview, .chat-html-preview')) {
        bubble.classList.add('has-pdf');
        if (msg) msg.classList.add('has-pdf');
    }
    if (thinkText && window.renderThinkBlock) {
        window.renderThinkBlock(thinkText, bubble);
    }
};

/**
 * renderThinkBlock — renders a collapsible reasoning block before the AI bubble.
 * @param {string} thinkText  — the raw reasoning content
 * @param {Element} aiBubble  — the current AI response .msg-bubble element
 */
window.renderThinkBlock = function(thinkText, aiBubble) {
    if (!thinkText || !thinkText.trim()) return;

    const msgContainer = aiBubble ? aiBubble.closest('.msg') : null;
    if (!msgContainer) return;

    // Attach the reasoning text as a data attribute on the message container
    // so that attachMessageActions can detect it and build the button.
    // We URI encode it to prevent breaking HTML attributes.
    msgContainer.setAttribute('data-think-text', encodeURIComponent(thinkText));

    // Add a permanent indicator to the message header (next to the name)
    const nameEl = msgContainer.querySelector('.msg-name');
    if (nameEl && !nameEl.querySelector('.think-badge')) {
        const badge = document.createElement('span');
        badge.className = 'think-badge';
        badge.title = 'Reasoning process attached (click to expand)';
        badge.innerHTML = '💡';
        badge.style.cursor = 'pointer';
        badge.style.marginLeft = '6px';
        badge.style.opacity = '0.8';
        badge.style.fontSize = '0.9em';
        badge.style.transition = 'opacity 0.2s';
        
        // Add hover effect
        badge.onmouseenter = () => badge.style.opacity = '1';
        badge.onmouseleave = () => badge.style.opacity = '0.8';
        
        // When clicked, trigger the think-btn in the action bar if it exists
        badge.onclick = (e) => {
            e.stopPropagation();
            const thinkBtn = msgContainer.querySelector('.think-btn');
            if (thinkBtn) thinkBtn.click();
        };
        
        nameEl.appendChild(badge);
    }

    // If actions are already rendered, try to update them (rare race condition fallback)
    const existingBtn = msgContainer.querySelector('.think-btn');
    if (!existingBtn && typeof window.attachMessageActions === 'function') {
        const hIdx = msgContainer.getAttribute('data-hidx');
        if (hIdx !== null) {
            // Remove old action bar and re-attach
            const actionBar = msgContainer.querySelector('.msg-actions');
            if (actionBar) actionBar.remove();
            window.attachMessageActions(msgContainer, 'ai', parseInt(hIdx, 10));
        }
    }
};
