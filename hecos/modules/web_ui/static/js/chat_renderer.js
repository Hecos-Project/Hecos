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

  const header = document.createElement('div');
  header.className = 'msg-header';

  const nameEl = document.createElement('span');
  nameEl.className = 'msg-name';
  if (isUser) {
    nameEl.textContent = window.HecosUserName || 'User';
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
  if (text) msg.dataset.rawContent = String(text);

  header.appendChild(nameEl);
  header.appendChild(timeEl);
  wrapper.appendChild(header);

  const bubble = document.createElement('div');
  bubble.className = 'msg-bubble';
  if(text) {
      bubble.innerHTML = renderMarkdown(text);
      if (bubble.querySelector('.chat-pdf-preview, .chat-html-preview')) {
          bubble.classList.add('has-pdf');
          msg.classList.add('has-pdf');
      }
      if (window.HecosMermaid && typeof window.HecosMermaid.renderInContainer === 'function') {
          window.HecosMermaid.renderInContainer(bubble, { streaming: Boolean(opts && opts.streaming) });
      }
  }
  if (!isUser && typeof window.syncBubbleVisualState === 'function') {
      window.syncBubbleVisualState(bubble, text, opts);
  }
  
  wrapper.appendChild(bubble);
  msg.appendChild(avatar);
  msg.appendChild(wrapper);

  if (opts && opts.model_info) {
      msg.dataset.modelInfo = typeof opts.model_info === 'string' ? opts.model_info : JSON.stringify(opts.model_info);
      let parsedModelInfo = null;
      try {
          parsedModelInfo = typeof opts.model_info === 'string' ? JSON.parse(opts.model_info) : opts.model_info;
      } catch (e) {}

      window.attachModelInfoTooltip(bubble, opts.model_info);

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


function _makeSafeExternalLink(href, titleText) {
  const a = document.createElement('a');
  a.setAttribute('href', href);
  a.setAttribute('target', '_blank');
  a.setAttribute('rel', 'noopener noreferrer');
  a.setAttribute('title', titleText || href);
  return a;
}

const _PLAN_BADGE_MAP = {
  NEW: 'ap-md-new',
  MODIFY: 'ap-md-modify',
  DELETE: 'ap-md-delete',
  RENAME: 'ap-md-info',
  TEST: 'ap-md-test'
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

window.hecosCopyCodeBlock = function(btn) {
  if (!btn || !btn.closest) return;
  const block = btn.closest('.hecos-code-block');
  const pre = block ? block.querySelector('pre') : null;
  if (!pre) return;
  const codeText = pre.textContent || '';

  const showCopied = () => {
    btn.classList.add('is-copied');
    btn.innerHTML = '<i class="fas fa-check" aria-hidden="true"></i> <span>Copied</span>';
    clearTimeout(btn._copyResetTimer);
    btn._copyResetTimer = setTimeout(() => {
      btn.classList.remove('is-copied');
      btn.innerHTML = '<i class="fas fa-copy" aria-hidden="true"></i> <span>Copy</span>';
    }, 1600);
  };

  if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
    navigator.clipboard.writeText(codeText).then(showCopied).catch(() => {
      _fallbackCopyText(codeText, showCopied);
    });
  } else {
    _fallbackCopyText(codeText, showCopied);
  }
};

function _fallbackCopyText(text, onDone) {
  try {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    document.execCommand('copy');
    ta.remove();
    if (typeof onDone === 'function') onDone();
  } catch (_) {}
}

function _normalizeLinksInHtml(rawHtml) {
  if (!rawHtml || typeof document === 'undefined') return rawHtml || '';
  const tmp = document.createElement('div');
  tmp.innerHTML = rawHtml;

  // 1. Convert inline `http://...` code spans into clickable links & decorate inline `[MODIFY] path` badges
  tmp.querySelectorAll('code').forEach((codeEl) => {
    if (codeEl.closest('pre') || codeEl.closest('a')) return;
    const raw = (codeEl.textContent || '').trim();
    if (/^https?:\/\/[^\s<>"'`)\]]+$/i.test(raw)) {
      const cleanHref = raw.replace(/[.,;:!?)]+$/, '');
      const link = _makeSafeExternalLink(cleanHref, cleanHref);
      codeEl.parentNode.insertBefore(link, codeEl);
      link.appendChild(codeEl);
      return;
    }
    const badgeMatch = raw.match(/^\[(NEW|MODIFY|DELETE|RENAME|TEST)\]\s+(.+)$/i);
    if (badgeMatch) {
      const badgeEl = _createPlanBadgeEl(badgeMatch[1]);
      if (badgeEl) {
        codeEl.textContent = '';
        codeEl.appendChild(badgeEl);
        codeEl.appendChild(document.createTextNode(' ' + badgeMatch[2]));
      }
    }
  });

  // 2. Linkify bare http(s):// URLs and convert [NEW]/[MODIFY]/[DELETE]/[RENAME]/[TEST] badges in prose text nodes
  if (typeof document.createTreeWalker === 'function' && typeof NodeFilter !== 'undefined') {
    const walker = document.createTreeWalker(tmp, NodeFilter.SHOW_TEXT, null);
    const textNodes = [];
    let node;
    while ((node = walker.nextNode())) {
      const parentEl = node.parentElement;
      if (!parentEl || parentEl.closest('a, pre, code, script, style, textarea, .ap-md-badge')) continue;
      const nv = node.nodeValue || '';
      if (/https?:\/\/|\[(NEW|MODIFY|DELETE|RENAME|TEST)\]/i.test(nv)) {
        textNodes.push(node);
      }
    }
    const tokenRe = /(https?:\/\/[^\s<>"'`\]]+)|\[(NEW|MODIFY|DELETE|RENAME|TEST)\]/gi;
    textNodes.forEach((tn) => {
      const val = tn.nodeValue || '';
      tokenRe.lastIndex = 0;
      let lastIdx = 0;
      let match;
      const frag = document.createDocumentFragment();
      while ((match = tokenRe.exec(val)) !== null) {
        if (match.index > lastIdx) {
          frag.appendChild(document.createTextNode(val.slice(lastIdx, match.index)));
        }
        if (match[1]) {
          const rawUrl = match[1];
          const cleanUrl = rawUrl.replace(/[.,;:!?)]+$/, '');
          const trailing = rawUrl.slice(cleanUrl.length);
          const link = _makeSafeExternalLink(cleanUrl, cleanUrl);
          link.textContent = cleanUrl;
          frag.appendChild(link);
          if (trailing) frag.appendChild(document.createTextNode(trailing));
        } else if (match[2]) {
          const badgeEl = _createPlanBadgeEl(match[2]);
          if (badgeEl) {
            frag.appendChild(badgeEl);
          } else {
            frag.appendChild(document.createTextNode(match[0]));
          }
        }
        lastIdx = match.index + match[0].length;
      }
      if (lastIdx > 0) {
        if (lastIdx < val.length) frag.appendChild(document.createTextNode(val.slice(lastIdx)));
        tn.parentNode.replaceChild(frag, tn);
      }
    });
  }

  // 3. Ensure all existing http(s) links open safely in a new tab with explicit URL title
  tmp.querySelectorAll('a[href]').forEach((a) => {
    const href = a.getAttribute('href') || '';
    if (/^https?:\/\//i.test(href)) {
      if (!a.getAttribute('target')) a.setAttribute('target', '_blank');
      const existingRel = a.getAttribute('rel') || '';
      if (!existingRel.includes('noopener')) {
        a.setAttribute('rel', (existingRel ? existingRel + ' ' : '') + 'noopener noreferrer');
      }
      if (!a.getAttribute('title')) {
        a.setAttribute('title', href);
      }
    }
  });

  // 4. Dynamic ordered-list gutter (--ol-digits) so 1..9, 10..99, 100..9999+ never clip or overflow
  tmp.querySelectorAll('ol').forEach((ol) => {
    const startAttr = parseInt(ol.getAttribute('start') || '1', 10);
    const startNum = Number.isFinite(startAttr) ? startAttr : 1;
    let directCount = 0;
    let maxExplicitVal = startNum;
    for (let i = 0; i < ol.children.length; i++) {
      const ch = ol.children[i];
      if (ch && ch.tagName === 'LI') {
        directCount++;
        const liVal = parseInt(ch.getAttribute('value') || '', 10);
        if (Number.isFinite(liVal) && liVal > maxExplicitVal) {
          maxExplicitVal = liVal;
        }
      }
    }
    const maxNum = Math.max(maxExplicitVal, startNum + Math.max(0, directCount - 1));
    const digits = Math.max(2, String(Math.abs(maxNum)).length + (maxNum < 0 ? 1 : 0));
    ol.style.setProperty('--ol-digits', String(digits));
  });

  // 5. Wrap standalone Markdown tables in horizontal scroll container (.hecos-table-wrap)
  tmp.querySelectorAll('table').forEach((table) => {
    if (table.closest('.hecos-table-wrap')) return;
    const wrap = document.createElement('div');
    wrap.className = 'hecos-table-wrap';
    table.parentNode.insertBefore(wrap, table);
    wrap.appendChild(table);
  });

  // 6. Wrap <pre> code blocks in modern cyber frame (.hecos-code-block) with language pill & copy button
  tmp.querySelectorAll('pre').forEach((pre) => {
    if (pre.closest('.hecos-code-block')) return;
    const codeEl = pre.querySelector('code');
    let lang = 'code';
    if (codeEl && codeEl.className) {
      const m = codeEl.className.match(/\b(?:language|lang)-([a-z0-9_+#.-]+)/i);
      if (m && m[1]) lang = m[1].toLowerCase();
    }
    const block = document.createElement('div');
    block.className = 'hecos-code-block';

    const header = document.createElement('div');
    header.className = 'hecos-code-header';

    const langSpan = document.createElement('span');
    langSpan.className = 'hecos-code-lang';
    langSpan.textContent = lang;

    const copyBtn = document.createElement('button');
    copyBtn.type = 'button';
    copyBtn.className = 'hecos-code-copy-btn';
    copyBtn.setAttribute('title', 'Copy code');
    copyBtn.setAttribute('onclick', 'window.hecosCopyCodeBlock(this)');
    copyBtn.innerHTML = '<i class="fas fa-copy" aria-hidden="true"></i> <span>Copy</span>';

    header.appendChild(langSpan);
    header.appendChild(copyBtn);
    pre.parentNode.insertBefore(block, pre);
    block.appendChild(header);
    block.appendChild(pre);
  });

  return tmp.innerHTML;
}

window.attachModelInfoTooltip = function(bubbleEl, modelInfo) {
  if (!bubbleEl || !modelInfo) return;

  // Ensure the message body itself never carries the preset/model tooltip or help cursor
  bubbleEl.removeAttribute('title');
  if (bubbleEl.style.cursor === 'help') bubbleEl.style.cursor = '';

  let parsed = null;
  try {
    parsed = typeof modelInfo === 'string' ? JSON.parse(modelInfo) : modelInfo;
  } catch (e) {}

  let tooltipText = typeof modelInfo === 'string' ? modelInfo : JSON.stringify(modelInfo);
  if (typeof window.formatModelTooltip === 'function') {
    const rawForFormat = typeof modelInfo === 'string' ? modelInfo : JSON.stringify(modelInfo);
    tooltipText = window.formatModelTooltip(rawForFormat);
  } else if (parsed && parsed.model) {
    const bMeta = (window.HecosTooltip && typeof window.HecosTooltip.formatBackendMeta === 'function')
      ? window.HecosTooltip.formatBackendMeta(parsed.backend, parsed.model, parsed.backend_mode, parsed.provider)
      : { label: parsed.backend_label || parsed.backend || 'Unknown' };
    tooltipText = `Model: ${parsed.model}\nBackend: ${parsed.backend_label || bMeta.label}\nTemp: ${parsed.temperature} | Ctx: ${parsed.num_ctx} | GPU: ${parsed.num_gpu}\nTop P: ${parsed.top_p} | Predict: ${parsed.num_predict} | Rep Pen: ${parsed.repeat_penalty}`;
  }

  const containerEl = bubbleEl.closest('.msg') || bubbleEl.closest('.msg-content-wrapper') || bubbleEl.parentElement;
  const headerEl = containerEl ? containerEl.querySelector('.msg-header') : null;
  if (!headerEl) return;

  let badge = headerEl.querySelector('.msg-info-badge');
  if (!badge) {
    badge = document.createElement('span');
    badge.className = 'msg-info-badge';
    headerEl.appendChild(badge);
  }

  const rawPreset = parsed ? (parsed.session_preset || parsed.global_preset || '') : '';
  const presetLabel = rawPreset
    ? String(rawPreset).replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
    : '';

  badge.innerHTML = '';
  const iconEl = document.createElement('i');
  iconEl.className = 'fas fa-info-circle';
  iconEl.setAttribute('aria-hidden', 'true');
  badge.appendChild(iconEl);

  if (presetLabel) {
    const labelSpan = document.createElement('span');
    labelSpan.className = 'msg-info-preset';
    labelSpan.textContent = presetLabel;
    badge.appendChild(labelSpan);
  }

  const richTip = (
    window.HecosTooltip
    && typeof window.HecosTooltip.setRichTip === 'function'
    && typeof window.buildRichModelTooltip === 'function'
  ) ? window.buildRichModelTooltip(parsed || modelInfo) : null;

  if (richTip) {
    window.HecosTooltip.setRichTip(badge, richTip);
  } else {
    badge.setAttribute('title', tooltipText);
  }
  badge.setAttribute('aria-label', tooltipText.replace(/\n+/g, ' | '));
};

function renderMarkdown(text) {
  let html = "";
  
  if (text) {
    // Auto-correct AI's persistent markdown syntax mistake: !(path) -> ![Image](path)
    text = text.replace(/!\(([^)]+)\)/g, '![Image]($1)');
    
    // Fix Windows paths and spaces inside markdown links so marked.js parses them correctly
    text = text.replace(/(\[[^\]]*\]\()([^)]+)(\))/g, function(match, p1, p2, p3) {
      let cleanUrl = p2.replace(/\\/g, '/');
      if (cleanUrl.includes(' ')) {
         cleanUrl = encodeURI(cleanUrl);
      }
      return p1 + cleanUrl + p3;
    });
  }
  
  if (typeof marked !== 'undefined') {
    // Optionally configure marked (e.g. breaks: true)
    html = marked.parse(text, { breaks: true });

  } else {
    html = (text || '')
      .replace(/```(\w+)?\n([\s\S]*?)```/g, (_, lang, code) => `<pre><code${lang ? ` class="language-${lang}"` : ''}>${code}</code></pre>`)
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/\*(.+?)\*/g, '<em>$1</em>')
      .replace(/(https?:\/\/[^\s<>"'`)\]]+)/gi, '<a href="$1" target="_blank" rel="noopener noreferrer">$1</a>')
      .replace(/\n/g, '<br>');
  }

  html = _normalizeLinksInHtml(html);

  if (typeof window.processAiMedia === 'function') {
    html = window.processAiMedia(html);
  } else if (typeof window.processAiImages === 'function') {
    html = window.processAiImages(html);
  }
  return html;
}

// Global Exports
window.addBubble = addBubble;
window.renderMarkdown = renderMarkdown;

// Live-sync message timestamps when user updates Time Notation (24h/12h) in Profile Hub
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
