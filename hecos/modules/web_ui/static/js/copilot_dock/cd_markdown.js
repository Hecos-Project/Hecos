/**
 * cd_markdown.js — Safe Markdown renderer, <think> splitter, code blocks + Copy & adapter actions.
 */
window.HecosCopilotMarkdown = (function () {
  'use strict';

  function escapeHtml(str) {
    if (str === null || str === undefined) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }

  function splitThinking(rawText) {
    if (!rawText) return { thinking: '', body: '' };
    let working = String(rawText);
    const thoughts = [];
    working = working.replace(/<think>([\s\S]*?)<\/think>/gi, (_m, inner) => {
      if (inner && inner.trim()) thoughts.push(inner.trim());
      return '';
    });
    const bareClose = working.search(/<\/think>/i);
    if (bareClose !== -1 && !/<think>/i.test(working.slice(0, bareClose))) {
      thoughts.push(working.slice(0, bareClose).replace(/^\s*<\/?think>/i, '').trim());
      working = working.slice(bareClose).replace(/^<\/think>\s*/i, '');
    }
    return { thinking: thoughts.join('\n\n').trim(), body: working.trim() };
  }

  function renderInline(escaped) {
    return escaped
      .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
      .replace(/\*([^*\n]+)\*/g, '<em>$1</em>')
      .replace(/`([^`\n]+)`/g, '<code style="background:rgba(255,255,255,0.08);padding:1px 4px;border-radius:4px;font-size:11.5px;">$1</code>');
  }

  /**
   * Render text into an element DOM, attaching Copy buttons and optional adapter code actions.
   */
  function renderInto(container, rawText, opts) {
    if (!container) return;
    const { thinking, body } = splitThinking(rawText);
    const codeActionsFn = opts && typeof opts.codeBlockActions === 'function' ? opts.codeBlockActions : null;

    container.innerHTML = '';

    if (thinking) {
      const det = document.createElement('details');
      det.className = 'hcd-think-box';
      const sum = document.createElement('summary');
      sum.textContent = 'Reasoning trace';
      const pre = document.createElement('div');
      pre.style.whiteSpace = 'pre-wrap';
      pre.style.marginTop = '4px';
      pre.textContent = thinking;
      det.appendChild(sum);
      det.appendChild(pre);
      container.appendChild(det);
    }

    const src = String(body || '');
    const fenceRe = /```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g;
    let lastIdx = 0;
    let match;
    while ((match = fenceRe.exec(src)) !== null) {
      if (match.index > lastIdx) {
        const seg = document.createElement('div');
        seg.innerHTML = renderInline(escapeHtml(src.slice(lastIdx, match.index))).replace(/\n/g, '<br>');
        container.appendChild(seg);
      }
      const lang = (match[1] || 'text').toLowerCase();
      const code = match[2].replace(/\n$/, '');
      const wrap = document.createElement('div');
      wrap.className = 'hcd-code-wrap';

      const head = document.createElement('div');
      head.className = 'hcd-code-head';
      const langSpan = document.createElement('span');
      langSpan.textContent = lang.toUpperCase();
      const acts = document.createElement('div');
      acts.className = 'hcd-code-acts';

      if (codeActionsFn) {
        const customBtns = codeActionsFn(lang, code, opts && opts.meta) || [];
        customBtns.forEach((node) => { if (node) acts.appendChild(node); });
      }

      const copyBtn = document.createElement('button');
      copyBtn.type = 'button';
      copyBtn.className = 'hcd-code-btn';
      copyBtn.innerHTML = '<i class="fas fa-copy"></i> Copy';
      copyBtn.onclick = () => {
        navigator.clipboard?.writeText(code).then(() => {
          copyBtn.innerHTML = '<i class="fas fa-check"></i> Copied';
          setTimeout(() => { copyBtn.innerHTML = '<i class="fas fa-copy"></i> Copy'; }, 1400);
        }).catch(() => {});
      };
      acts.appendChild(copyBtn);

      head.appendChild(langSpan);
      head.appendChild(acts);
      const pre = document.createElement('pre');
      const codeEl = document.createElement('code');
      codeEl.textContent = code;
      pre.appendChild(codeEl);
      wrap.appendChild(head);
      wrap.appendChild(pre);
      container.appendChild(wrap);
      lastIdx = fenceRe.lastIndex;
    }

    if (lastIdx < src.length) {
      const seg = document.createElement('div');
      seg.innerHTML = renderInline(escapeHtml(src.slice(lastIdx))).replace(/\n/g, '<br>');
      container.appendChild(seg);
    }
  }

  return { escapeHtml, splitThinking, renderInto };
})();
