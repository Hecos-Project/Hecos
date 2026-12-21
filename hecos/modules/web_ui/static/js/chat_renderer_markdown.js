// chat_renderer_markdown.js — Markdown, Links, Code Copy & Model Tooltip Renderers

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
