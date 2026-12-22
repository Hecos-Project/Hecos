/**
 * Hecos Presenter — Universal Semantic Notification Formatter
 * ─────────────────────────────────────────────────────────────────────
 * Transforms semi-structured system notifications and AI commentary into
 * clean, theme-aware highlighted HTML while safely preserving existing
 * safe inline markup (<strong>, <em>, <a>, <img>, <span>, <br>, etc.).
 *
 * Highlighted tokens:
 *   - Unicode progress bars (████░░░░ 65%) -> crisp CSS progress bar + %
 *   - Keyboard shortcuts ([Ctrl + Space])  -> tactile <kbd> chips
 *   - Source/scope tags ([HPM], [NetSearch], [severity: high]) -> mono pill
 *   - Key: Value pairs (incl. multi-segment separated by · / • / —)
 *   - Quoted identifiers ('drive', 'Urania Pro') -> code-like quote pill
 *   - Semantic statuses (Active, Online, STARTED, Warning, PAUSED, VIOLATION, failed...)
 *   - Ports, timings, counts (port 7070, 1.4s, 12 models, 18 sources)
 *   - Inline markdown (`code`, **bold**) for AI commentary & tips
 */
(function () {
    'use strict';

    const SKIP_TAGS = new Set(['CODE', 'KBD', 'PRE', 'SCRIPT', 'STYLE', 'TEXTAREA', 'A']);
    const SKIP_CLASSES = ['pf-shortcut-item', 'pf-shortcuts-list', 'pf-kbd', 'pf-tag', 'pf-progress-wrap'];
    const BLOCKED_TAGS = new Set(['SCRIPT', 'IFRAME', 'OBJECT', 'EMBED', 'LINK', 'META', 'STYLE']);

    function escHtml(s) {
        return String(s || '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function _highlightStatusesAndMetrics(fragment, hold) {
        let s = fragment;
        // Positive statuses
        s = s.replace(/\b(Active|Online|Connected|STARTED|COMPLETED|completed successfully|Native Tool Calling|valid)\b/g, (m) =>
            hold(`<span class="pf-status-ok">${m}</span>`)
        );
        // Warning / pause statuses
        s = s.replace(/\b(Warning|PAUSED|inactive|cancelled by user|Direct Commands|SWAPPED|Swapped)\b/g, (m) =>
            hold(`<span class="pf-status-warn">${m}</span>`)
        );
        // Error / violation statuses
        s = s.replace(/\b(VIOLATION|STOPPED|Error|failed|unreachable|offline|broken|denied)\b/gi, (m) =>
            hold(`<span class="pf-status-err">${m}</span>`)
        );
        // Ports, versions, durations, counts
        s = s.replace(/\b(port\s+\d{2,5}|v\d+\.\d+\.\d+|\d+(?:\.\d+)?(?:ms|s)|\d+\/\d+\s+tabs|\d+\s+(?:models|sources|tabs|files|tools|events))\b/gi, (m) =>
            hold(`<span class="pf-metric">${m}</span>`)
        );
        return s;
    }

    function formatPlainSegment(rawText, accentColor) {
        let text = String(rawText || '');
        if (!text.trim()) return escHtml(text);

        const tokens = [];
        const hold = (html) => {
            const idx = tokens.length;
            tokens.push(html);
            return `\u0000P${idx}\u0000`;
        };

        // 1. Replace ASCII/Unicode progress bars (e.g. ████░░░░ 65%) with a real CSS progress bar
        text = text.replace(/([█▓▒░■□▬▪▫]{4,})\s*(\d{1,3})%/g, (_, _bar, pctStr) => {
            const pct = Math.max(0, Math.min(100, parseInt(pctStr, 10) || 0));
            const barColor = pct >= 100 ? 'var(--green, #34d399)' : (accentColor || 'var(--accent, #6c8cff)');
            return hold(
                `<span class="pf-progress-wrap">` +
                    `<span class="pf-progress-track"><span class="pf-progress-fill" style="width:${pct}%; background:${barColor};"></span></span>` +
                    `<span class="pf-progress-pct" style="color:${barColor};">${pct}%</span>` +
                `</span>`
            );
        });

        // Escape raw HTML in this text node before injecting safe highlight spans
        text = escHtml(text);

        // 2. Markdown links [label](https://...) and bare URLs -> real clickable links
        text = text.replace(/\[([^\]]{1,160})\]\((https?:\/\/[^\s)]+)\)/gi, (_, label, url) => {
            const cleanUrl = url.replace(/[.,;:!?]+$/, '');
            return hold(`<a class="pf-link" href="${cleanUrl}" target="_blank" rel="noopener noreferrer" style="color:var(--accent, #6cb4ee); text-decoration:underline; word-break:break-word;">${label}</a>`);
        });
        text = text.replace(/(https?:\/\/[^\s<>"')]+)/gi, (rawUrl) => {
            const m = rawUrl.match(/^(.*?)([.,;:!?]+)?$/);
            const cleanUrl = (m && m[1]) || rawUrl;
            const trail = (m && m[2]) || '';
            const shortLbl = cleanUrl.length > 56 ? (cleanUrl.slice(0, 53) + '…') : cleanUrl;
            return hold(`<a class="pf-link" href="${cleanUrl}" target="_blank" rel="noopener noreferrer" title="${cleanUrl}" style="color:var(--accent, #6cb4ee); text-decoration:underline; word-break:break-word;">${shortLbl}</a>`) + trail;
        });

        // 2b. Inline markdown: headings (### ), `code`, and **bold**
        text = text.replace(/(^|\s)#{1,6}\s+/g, '$1');
        text = text.replace(/`([^`]{1,120})`/g, (_, code) => hold(`<code class="pf-code">${code}</code>`));
        text = text.replace(/\*\*([^*]{1,140})\*\*/g, (_, bold) => hold(`<strong class="pf-val">${bold}</strong>`));

        // 3. Keyboard shortcuts in brackets like [Ctrl + Space], [ctrl+,], [F1], [Escape], [?]
        text = text.replace(
            /\[((?:(?:Ctrl|Alt|Shift|Cmd|Meta)\s*\+\s*)+(?:[A-Za-z0-9/,.;\\\-?]|Space|Tab|Enter|Esc|Escape|Home|End|PageUp|PageDown|Backspace|Delete|F\d{1,2}|Shift|Ctrl|Alt)+|(?:Ctrl|Alt|Shift|Cmd|Meta)\s*\+\s*(?:Ctrl|Alt|Shift|Cmd|Meta)|F(?:1[0-2]|[1-9])|Esc|Escape|\?)\]/gi,
            (_, combo) => hold(`<kbd class="pf-kbd">${combo}</kbd>`)
        );

        // 4. Source / scope tags in brackets like [HPM], [NetSearch], [BACKUP], [PRESENTER], [severity: high]
        text = text.replace(/\[([A-Za-z][A-Za-z0-9 _.:-]{1,24})\]/g, (_, tag) => {
            return hold(`<span class="pf-tag">${tag}</span>`);
        });

        // 5. Single-quoted identifiers like 'drive', 'Urania Pro', 'quantum'
        text = text.replace(/(^|[\s(,])&#39;([^&][^']{0,70}?)&#39;(?=[\s.,;:)!?]|$)/g, (_, pre, val) => {
            return pre + hold(`<span class="pf-quote">${val}</span>`);
        });

        // 6. Key: Value highlighting across · / • / — / - separated segments
        const segments = text.split(/(\s+[·•—]\s+|\s+-\s+)/);
        text = segments.map((seg) => {
            if (/^\s+[·•—]\s+$/.test(seg) || /^\s+-\s+$/.test(seg)) {
                return hold(`<span class="pf-sep">${seg.trim()}</span>`);
            }
            // Match clean "Label: Value" (skipping http:// or bare numbers)
            const kv = seg.match(/^(\s*(?:\u0000P\d+\u0000\s*)*)([A-Za-z][A-Za-z0-9 /()_-]{1,32}):(\s+)(.+)$/);
            if (kv && !/^https?$/i.test(kv[2].trim())) {
                const prefix = kv[1] || '';
                const label = kv[2];
                const sp = kv[3];
                const val = _highlightStatusesAndMetrics(kv[4], hold);
                return `${prefix}<span class="pf-key">${label}:</span>${sp}<span class="pf-val">${val}</span>`;
            }
            return _highlightStatusesAndMetrics(seg, hold);
        }).join('');

        return text.replace(/\u0000P(\d+)\u0000/g, (_, i) => tokens[Number(i)] || '');
    }

    function _sanitizeDomTree(root) {
        const toRemove = [];
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT);
        let node;
        while ((node = walker.nextNode())) {
            if (BLOCKED_TAGS.has(node.tagName)) {
                toRemove.push(node);
                continue;
            }
            // Strip inline event handlers & javascript: URLs
            for (const attr of Array.from(node.attributes || [])) {
                const name = attr.name.toLowerCase();
                if (name.startsWith('on')) {
                    node.removeAttribute(attr.name);
                } else if ((name === 'href' || name === 'src') && /^\s*javascript:/i.test(attr.value || '')) {
                    node.removeAttribute(attr.name);
                }
            }
        }
        toRemove.forEach((el) => el.remove());
    }

    /**
     * Format a notification string (plain text or small safe HTML snippet) by
     * highlighting only text nodes while leaving existing safe tags intact.
     */
    function formatContent(rawInput, opts = {}) {
        const accentColor = opts.accentColor || 'var(--accent, #6c8cff)';
        const eventType = String(opts.type || 'system_info');
        let cleaned = String(rawInput || '').trim();

        // Strip redundant leading status emojis on system rows where our icon/badge already indicates type
        if (eventType === 'progress_milestone') {
            cleaned = cleaned.replace(/^(?:✅|⏳|⚙️|⚠️|❌)\s+/, '');
        }

        const container = document.createElement('div');
        container.innerHTML = cleaned;
        _sanitizeDomTree(container);

        // Collect text nodes first (mutating during TreeWalker traversal skips siblings)
        const textNodes = [];
        const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
        let tn;
        while ((tn = walker.nextNode())) {
            const parent = tn.parentElement;
            if (!parent) continue;
            if (SKIP_TAGS.has(parent.tagName)) continue;
            if (SKIP_CLASSES.some((cls) => parent.closest && parent.closest('.' + cls))) continue;
            if (!tn.nodeValue || !tn.nodeValue.trim()) continue;
            textNodes.push(tn);
        }

        textNodes.forEach((node) => {
            const parent = node.parentElement;
            // If parent is <strong>Key:</strong>, style as semantic key
            if (parent && (parent.tagName === 'STRONG' || parent.tagName === 'B') && /:\s*$/.test(node.nodeValue.trim())) {
                parent.classList.add('pf-key');
                return;
            }
            const formatted = formatPlainSegment(node.nodeValue, accentColor);
            const span = document.createElement('span');
            span.innerHTML = formatted;
            const frag = document.createDocumentFragment();
            while (span.firstChild) {
                frag.appendChild(span.firstChild);
            }
            node.parentNode.replaceChild(frag, node);
        });

        return container.innerHTML;
    }

    function buildReasoningHtml(thinkText) {
        if (!thinkText) return '';
        const safeThink = escHtml(thinkText);
        return `
            <div class="pf-reasoning-wrap">
                <button type="button" class="pf-reasoning-toggle" onclick="const b=this.nextElementSibling; const open=b.style.display!=='block'; b.style.display=open?'block':'none'; this.innerHTML=open?'<i class=\\'fas fa-lightbulb\\'></i> Hide Reasoning':'<i class=\\'fas fa-lightbulb\\'></i> Show Reasoning';">
                    <i class="fas fa-lightbulb"></i> Show Reasoning
                </button>
                <div class="hbs-presenter-think-block">${safeThink}</div>
            </div>
        `;
    }

    function buildLineInnerHtml({ type, rawText, thinkText, timeStr, meta, isAI }) {
        const m = meta || { icon: 'fas fa-info-circle', color: '#6cb4ee', badge: 'SYS', label: 'System Info', tooltip: type };
        const badge = m.badge || 'SYS';
        const label = m.label || m.tooltip || type || 'Notification';
        const tooltip = escHtml(m.tooltip || label);
        const formattedBody = formatContent(rawText, { accentColor: m.color, type });
        const reasoningHtml = buildReasoningHtml(thinkText);
        const iconSizeAttr = m.iconSize ? ` style="font-size:${m.iconSize}"` : '';

        return `
            <span class="pf-row-icon" title="${tooltip}"><i class="${m.icon}"${iconSizeAttr}></i></span>
            <span class="pf-row-time" title="${escHtml(timeStr)}">${escHtml(timeStr)}</span>
            <span class="pf-row-badge" title="${tooltip}">${escHtml(badge)}</span>
            <div class="pf-row-main">
                <div class="pf-row-head">
                    <div class="pf-row-head-left">
                        <span class="pf-row-pill">${escHtml(label)}</span>
                        ${isAI ? '<span class="pf-row-ai-tag">AI</span>' : ''}
                    </div>
                    <span class="pf-row-time-card">${escHtml(timeStr)}</span>
                </div>
                <div class="pf-row-body">${reasoningHtml}${formattedBody}</div>
            </div>
        `;
    }

    window.HBSPresenterFormatter = {
        escHtml,
        formatPlainSegment,
        formatContent,
        buildReasoningHtml,
        buildLineInnerHtml,
    };
})();
