/**
 * hecos_cmd_palette.js — HDCS Command Palette
 * Self-contained, no ES module imports needed.
 *
 * Mode A: Typing "/" in the chat textarea → inline hint dropdown (no focus steal)
 * Mode B: Clicking the palette icon button or pressing Ctrl+Shift+Space → full spotlight modal
 *
 * For Mode A: on Enter/click, the chat input is sent via window.sendMessage()
 *             which goes through /api/stream → loop.py HDCS → one single path, no double render.
 * For Mode B: executes via /api/commands/run and injects response directly in DOM.
 */

(function () {
    'use strict';

    const HISTORY_KEY = 'hecos_hdcs_recent_commands';
    const HISTORY_MAX = 15;

    let _allCommands = [];
    let _hintVisible = false;
    let _spotlightVisible = false;
    let _spotlightSelected = 0;
    let _spotlightResults = [];
    let _lastActiveElement = null;

    // ── Recent Commands History (localStorage) ────────────────────────────────
    function _loadHistory() {
        try {
            const raw = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]');
            return Array.isArray(raw) ? raw.filter(it => it && typeof it.cmd === 'string' && it.cmd.trim()) : [];
        } catch (_) { return []; }
    }

    function _saveHistory(list) {
        try { localStorage.setItem(HISTORY_KEY, JSON.stringify(list.slice(0, HISTORY_MAX))); } catch (_) {}
    }

    function _recordHistory(cmdStr) {
        const clean = String(cmdStr || '').trim();
        if (!clean || !clean.startsWith('/')) return;
        const list = _loadHistory();
        const existingIdx = list.findIndex(it => it.cmd.toLowerCase() === clean.toLowerCase());
        let count = 1;
        if (existingIdx !== -1) {
            count = (Number(list[existingIdx].count) || 1) + 1;
            list.splice(existingIdx, 1);
        }
        list.unshift({ cmd: clean, ts: Date.now(), count });
        _saveHistory(list);
    }

    function _removeHistoryItem(cmdStr) {
        const clean = String(cmdStr || '').trim().toLowerCase();
        _saveHistory(_loadHistory().filter(it => it.cmd.toLowerCase() !== clean));
    }

    function _clearHistory() {
        try { localStorage.removeItem(HISTORY_KEY); } catch (_) {}
    }

    function _formatRelTime(ts) {
        const diff = Math.max(0, Math.floor((Date.now() - Number(ts || 0)) / 1000));
        if (diff < 60) return 'now';
        if (diff < 3600) return `${Math.floor(diff / 60)}m`;
        if (diff < 86400) return `${Math.floor(diff / 3600)}h`;
        return `${Math.floor(diff / 86400)}d`;
    }

    function _escHtml(s) {
        return String(s || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    function _makeRecentPseudoCmd(entry) {
        const baseAlias = entry.cmd.split(/\s+/)[0].toLowerCase();
        const match = _allCommands.find(c => (c.aliases || []).some(a => a.toLowerCase() === baseAlias));
        return {
            id: `__recent__${entry.cmd}`,
            aliases: [entry.cmd],
            description: match ? match.description : 'Recently executed command',
            usage: match ? (match.usage || '') : '',
            example: match ? (match.example || '') : '',
            _baseAliases: match ? (match.aliases || []) : [],
            category: 'RECENT',
            icon: match ? match.icon : '🕒',
            requires_args: false,
            _isRecent: true,
            _rawCmd: entry.cmd,
            _ts: entry.ts,
            _count: entry.count || 1,
        };
    }

    // Helper to bypass Vue/React setter overrides so v-model updates correctly
    function _forceSetValue(el, val) {
        let setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
        if (el.tagName === 'TEXTAREA') setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, "value").set;
        if (setter) {
            setter.call(el, val);
        } else {
            el.value = val;
        }
        el.dispatchEvent(new Event('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
    }

    // ── Fetch commands from backend ───────────────────────────────────────────
    async function _fetchCommands() {
        try {
            const res = await fetch('/api/commands/list');
            if (!res.ok) return [];
            const data = await res.json();
            return data.ok ? (data.commands || []) : [];
        } catch (e) {
            console.warn('[HDCS] Could not fetch commands:', e);
            return [];
        }
    }

    // ── Filter logic ──────────────────────────────────────────────────────────
    function _filter(commands, query) {
        if (!query) return commands;
        const q = query.toLowerCase().replace(/^\//, '');
        return commands.filter(cmd => {
            const haystack = [cmd.id, ...cmd.aliases, cmd.description, cmd.category].join(' ').toLowerCase();
            return haystack.includes(q);
        });
    }

    const _EMOJI_TO_FA = {
        '⚡': 'fas fa-terminal',
        '🔌': 'fas fa-plug',
        '🌐': 'fas fa-globe',
        '📹': 'fas fa-video',
        '📋': 'fas fa-file-lines',
        '📊': 'fas fa-chart-column',
        '🗑️': 'fas fa-trash',
        '🗑': 'fas fa-trash',
        '🔍': 'fas fa-magnifying-glass',
        '🔎': 'fas fa-magnifying-glass',
        '🔄': 'fas fa-rotate',
        '📦': 'fas fa-box-open',
        '⚙️': 'fas fa-gear',
        '⚙': 'fas fa-gear',
        '🔊': 'fas fa-volume-up',
        '📄': 'fas fa-file-alt',
        '📁': 'fas fa-folder',
        '🎭': 'fas fa-masks-theater',
        '🔧': 'fas fa-wrench',
        '🧠': 'fas fa-brain',
        '🧹': 'fas fa-broom',
        '🖱️': 'fas fa-computer-mouse',
        '🖱': 'fas fa-computer-mouse',
        '⌨️': 'fas fa-keyboard',
        '⌨': 'fas fa-keyboard',
        '📸': 'fas fa-camera',
        '📷': 'fas fa-camera',
        '➕': 'fas fa-plus',
        '🧅': 'fas fa-shield-halved',
        '🎬': 'fas fa-clapperboard',
        '📡': 'fas fa-satellite-dish',
        '📅': 'fas fa-calendar',
        '⏹️': 'fas fa-stop',
        '⏹': 'fas fa-stop',
        '🔏': 'fas fa-lock',
        '🖥️': 'fas fa-desktop',
        '🖥': 'fas fa-desktop',
        '🧩': 'fas fa-puzzle-piece',
        '🗣️': 'fas fa-comment-dots',
        '🗣': 'fas fa-comment-dots',
        '🔇': 'fas fa-volume-xmark',
        '🌙': 'fas fa-moon',
        '💾': 'fas fa-floppy-disk',
        '✏️': 'fas fa-pen',
        '✏': 'fas fa-pen',
        '🎚️': 'fas fa-sliders',
        '🎛️': 'fas fa-sliders',
        '💻': 'fas fa-laptop-code',
        '⬅️': 'fas fa-arrow-left',
        '↕️': 'fas fa-arrows-up-down',
        '❌': 'fas fa-xmark',
        '🧭': 'fas fa-compass',
        '🖼️': 'fas fa-image',
        '🖼': 'fas fa-image',
        '🕵️': 'fas fa-user-secret',
        '🛰️': 'fas fa-satellite',
        '📺': 'fas fa-tv',
        '📻': 'fas fa-radio',
        '🪟': 'fas fa-window-maximize',
        '📖': 'fas fa-book-open',
        '🎧': 'fas fa-headphones',
        '📑': 'fas fa-layer-group',
        '📝': 'fas fa-note-sticky',
        '✅': 'fas fa-circle-check',
        '💥': 'fas fa-burst',
        '🕒': 'fas fa-clock-rotate-left',
        '🛡': 'fas fa-shield-halved',
        '🛡️': 'fas fa-shield-halved',
        '🚀': 'fas fa-rocket',
        '🖧': 'fas fa-network-wired',
        '⏱': 'fas fa-clock',
        '⏱️': 'fas fa-clock',
        '🤖': 'fas fa-robot',
        '💡': 'fas fa-lightbulb',
        '🔗': 'fas fa-link',
        '🔒': 'fas fa-lock',
        '🔓': 'fas fa-lock-open',
        '💬': 'fas fa-comments',
        '✉': 'fas fa-envelope',
        '✉️': 'fas fa-envelope',
        '📧': 'fas fa-envelope',
        '📞': 'fas fa-phone',
        '❓': 'fas fa-circle-question',
        'ℹ️': 'fas fa-circle-info',
        'ℹ': 'fas fa-circle-info',
        '⚠': 'fas fa-triangle-exclamation',
        '⚠️': 'fas fa-triangle-exclamation',
        '🏠': 'fas fa-house',
        '⭐': 'fas fa-star',
        '🎯': 'fas fa-bullseye',
        '🔬': 'fas fa-microscope',
        '🧰': 'fas fa-toolbox',
    };

    const _SAFE_FA_TAG_RE = /^<i\s+class="((?:fa[srbl]|fa)\s+fa-[a-z0-9-]+(?:\s+fa-[a-z0-9-]+)*)"\s*(?:aria-hidden="true")?><\/i>$/i;
    const _SAFE_FA_CLS_RE = /^(?:(fa[srbl])\s+)?(fa-[a-z0-9-]+)$/i;

    // Render any command icon as a canonical FontAwesome 6 <i> element.
    // Never falls back to fa-bolt (reserved for Global Presets per ICON_MAP.md).
    const _FA_COLORS = {
        'fa-terminal': '#00f3ff',
        'fa-plug': '#94a3b8',
        'fa-globe': '#38bdf8',
        'fa-network-wired': '#38bdf8',
        'fa-satellite-dish': '#38bdf8',
        'fa-satellite': '#38bdf8',
        'fa-compass': '#38bdf8',
        'fa-magnifying-glass': '#38bdf8',
        'fa-computer-mouse': '#38bdf8',
        'fa-laptop-code': '#38bdf8',
        'fa-desktop': '#38bdf8',
        'fa-link': '#38bdf8',
        'fa-comments': '#38bdf8',
        'fa-circle-info': '#38bdf8',
        'fa-video': '#f472b6',
        'fa-camera': '#f472b6',
        'fa-image': '#f472b6',
        'fa-clapperboard': '#f472b6',
        'fa-magic': '#c084fc',
        'fa-masks-theater': '#c084fc',
        'fa-brain': '#a78bfa',
        'fa-robot': '#a78bfa',
        'fa-puzzle-piece': '#a78bfa',
        'fa-envelope': '#a78bfa',
        'fa-user-secret': '#a78bfa',
        'fa-layer-group': '#a78bfa',
        'fa-microscope': '#a78bfa',
        'fa-calendar': '#fbbf24',
        'fa-calendar-alt': '#fbbf24',
        'fa-clock': '#fbbf24',
        'fa-clock-rotate-left': '#fbbf24',
        'fa-box-open': '#fbbf24',
        'fa-folder': '#fbbf24',
        'fa-tag': '#fbbf24',
        'fa-note-sticky': '#fbbf24',
        'fa-lock': '#fbbf24',
        'fa-pen': '#fbbf24',
        'fa-lightbulb': '#fbbf24',
        'fa-star': '#fbbf24',
        'fa-triangle-exclamation': '#fbbf24',
        'fa-volume-up': '#34d399',
        'fa-headphones': '#34d399',
        'fa-shield-halved': '#34d399',
        'fa-shield': '#34d399',
        'fa-circle-check': '#34d399',
        'fa-chart-column': '#34d399',
        'fa-phone': '#34d399',
        'fa-plus': '#34d399',
        'fa-comment-dots': '#34d399',
        'fa-lock-open': '#34d399',
        'fa-trash': '#f87171',
        'fa-stop': '#f87171',
        'fa-xmark': '#f87171',
        'fa-ban': '#f87171',
        'fa-volume-xmark': '#f87171',
        'fa-bullseye': '#f87171',
        'fa-gauge-high': '#fb923c',
        'fa-rocket': '#fb923c',
        'fa-broom': '#fb923c',
        'fa-radio': '#fb923c',
        'fa-burst': '#fb923c',
        'fa-toolbox': '#fb923c',
        'fa-book-reader': '#60a5fa',
        'fa-book-open': '#60a5fa',
        'fa-rotate': '#60a5fa',
        'fa-floppy-disk': '#60a5fa',
        'fa-window-maximize': '#60a5fa',
        'fa-tv': '#60a5fa',
        'fa-house': '#60a5fa',
        'fa-moon': '#818cf8',
        'fa-file-lines': '#cbd5e1',
        'fa-file-alt': '#cbd5e1',
        'fa-gear': '#94a3b8',
        'fa-wrench': '#94a3b8',
        'fa-sliders': '#94a3b8',
        'fa-keyboard': '#94a3b8',
    };

    function _colorForFa(clsStr) {
        const m = String(clsStr || '').match(/\b(fa-[a-z0-9-]+)\b/i);
        if (!m) return '#94a3b8';
        return _FA_COLORS[m[1].toLowerCase()] || '#94a3b8';
    }

    function _renderIconHtml(icon, fallbackCls) {
        if (window.HecosIconMap && typeof window.HecosIconMap.render === 'function') {
            return window.HecosIconMap.render(icon, fallbackCls);
        }
        const fb = fallbackCls || 'fas fa-terminal';
        const wrap = (cls) => `<i class="${_escHtml(cls)}" style="color:${_colorForFa(cls)};" aria-hidden="true"></i>`;
        const raw = String(icon || '').trim();
        if (!raw) return wrap(fb);
        if (raw.includes('ðŸ')) return wrap('fas fa-image');
        const tagM = raw.match(_SAFE_FA_TAG_RE);
        if (tagM) {
            const cls = tagM[1].replace(/\bfa-bolt\b/g, 'fa-terminal');
            return wrap(cls);
        }
        const clsM = raw.match(_SAFE_FA_CLS_RE);
        if (clsM) {
            const style = clsM[1] || 'fas';
            const name = clsM[2].toLowerCase() === 'fa-bolt' ? 'fa-terminal' : clsM[2];
            return wrap(`${style} ${name}`);
        }
        if (_EMOJI_TO_FA[raw]) {
            return wrap(_EMOJI_TO_FA[raw]);
        }
        // Strip variation selector fallback check
        const stripped = raw.replace(/\uFE0F/g, '');
        if (_EMOJI_TO_FA[stripped]) {
            return wrap(_EMOJI_TO_FA[stripped]);
        }
        return wrap(fb);
    }

    // ══════════════════════════════════════════════════════════════════════════
    // MODE A: Inline Hint Dropdown (chat input "/" trigger)
    // ══════════════════════════════════════════════════════════════════════════

    function _onChatInput(e) {
        const val = e.target.value;
        if (val.startsWith('/')) {
            const filtered = _filter(_allCommands, val);
            if (filtered.length > 0) _showHint(filtered);
            else _hideHint();
        } else {
            _hideHint();
        }
    }

    function _onChatKeydown(e) {
        if (!_hintVisible) return;
        const panel = document.getElementById('hdcs-hint-panel');
        if (!panel) return;
        const items = panel.querySelectorAll('.hdcs-hint-item');
        const activeEl = panel.querySelector('.hdcs-hint-item.active');

        if (e.key === 'ArrowDown') {
            e.preventDefault();
            if (activeEl && activeEl.nextElementSibling) {
                activeEl.classList.remove('active');
                activeEl.nextElementSibling.classList.add('active');
                _updateHintDetailFromEl(activeEl.nextElementSibling);
                activeEl.nextElementSibling.scrollIntoView({ block: 'nearest' });
            } else if (!activeEl && items[0]) {
                items[0].classList.add('active');
                _updateHintDetailFromEl(items[0]);
            }
        } else if (e.key === 'ArrowUp') {
            e.preventDefault();
            if (activeEl && activeEl.previousElementSibling) {
                activeEl.classList.remove('active');
                activeEl.previousElementSibling.classList.add('active');
                _updateHintDetailFromEl(activeEl.previousElementSibling);
                activeEl.previousElementSibling.scrollIntoView({ block: 'nearest' });
            }
        } else if (e.key === 'Tab') {
            // Tab = autocomplete alias in input
            const target = activeEl || items[0];
            if (target) {
                e.preventDefault();
                const targetInput = _lastActiveElement && (_lastActiveElement.tagName === 'INPUT' || _lastActiveElement.tagName === 'TEXTAREA') ? _lastActiveElement : document.getElementById('user-input');
                if (targetInput) {
                    _forceSetValue(targetInput, target.dataset.alias + (target.dataset.needsArgs === 'true' ? ' ' : ''));
                }
                _hideHint();
            }
        } else if (e.key === 'Enter') {
            // Record exact typed slash command into Recent History before chat sends it
            const targetInput = _lastActiveElement && (_lastActiveElement.tagName === 'INPUT' || _lastActiveElement.tagName === 'TEXTAREA') ? _lastActiveElement : document.getElementById('user-input');
            if (targetInput && targetInput.value && targetInput.value.trim().startsWith('/')) {
                _recordHistory(targetInput.value.trim());
            }
            // Don't prevent default — let the normal chat handleKey() fire
            // which calls sendMessage() → /api/stream → loop.py HDCS (one path only)
            _hideHint();
        } else if (e.key === 'Escape') {
            _hideHint();
        }
    }

    let _hintCmdMap = new Map();

    function _formatCmdDetailHtml(cmd) {
        if (!cmd) return '';
        const isRecent = Boolean(cmd._isRecent);
        // Resolve underlying full command when hovering a Recent entry
        const baseCmd = isRecent
            ? (_allCommands.find(c => (c.aliases || []).some(a => a.toLowerCase() === cmd.aliases[0].split(/\s+/)[0].toLowerCase())) || cmd)
            : cmd;
        const primary = baseCmd.aliases && baseCmd.aliases[0] ? baseCmd.aliases[0] : (cmd.aliases[0] || '');
        const extraAliases = (baseCmd.aliases || []).slice(1);
        const usage = String(baseCmd.usage || '').trim();
        const example = String(baseCmd.example || '').trim();
        const desc = String(baseCmd.description || cmd.description || '').trim();
        const props = (baseCmd.args_schema && baseCmd.args_schema.properties && typeof baseCmd.args_schema.properties === 'object')
            ? Object.entries(baseCmd.args_schema.properties)
            : [];
        const reqSet = new Set((baseCmd.args_schema && Array.isArray(baseCmd.args_schema.required)) ? baseCmd.args_schema.required : []);

        let html = `
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:6px;">
                <span style="font-family:'JetBrains Mono',monospace;font-size:13px;font-weight:700;color:${isRecent ? '#fcd34d' : '#00f3ff'};">${_escHtml(isRecent ? cmd.aliases[0] : primary)}</span>
                <span style="font-size:9.5px;padding:2px 6px;border-radius:4px;background:rgba(255,255,255,0.08);color:${isRecent ? '#f59e0b' : '#94a3b8'};text-transform:uppercase;">${_escHtml(isRecent ? 'RECENT' : (baseCmd.category || 'CMD'))}</span>
            </div>
            <div style="font-size:12px;line-height:1.45;color:#d1d5db;white-space:normal;word-break:break-word;margin-bottom:8px;">${_escHtml(desc || 'No description available.')}</div>`;

        if (usage) {
            html += `
                <div style="margin-top:6px;">
                    <div style="font-size:9.5px;text-transform:uppercase;letter-spacing:.06em;color:#64748b;margin-bottom:2px;">Usage</div>
                    <code style="display:block;font-family:'JetBrains Mono',monospace;font-size:11.5px;color:#38bdf8;background:rgba(14,165,233,0.1);border:1px solid rgba(14,165,233,0.22);border-radius:5px;padding:4px 7px;white-space:pre-wrap;word-break:break-word;">${_escHtml(usage)}</code>
                </div>`;
        }
        if (example) {
            html += `
                <div style="margin-top:6px;">
                    <div style="font-size:9.5px;text-transform:uppercase;letter-spacing:.06em;color:#64748b;margin-bottom:2px;">Example</div>
                    <code style="display:block;font-family:'JetBrains Mono',monospace;font-size:11.5px;color:#86efac;background:rgba(34,197,94,0.08);border:1px solid rgba(34,197,94,0.22);border-radius:5px;padding:4px 7px;white-space:pre-wrap;word-break:break-word;">${_escHtml(example)}</code>
                </div>`;
        }
        if (props.length > 0) {
            html += `<div style="margin-top:6px;"><div style="font-size:9.5px;text-transform:uppercase;letter-spacing:.06em;color:#64748b;margin-bottom:2px;">Parameters</div><div style="display:flex;flex-direction:column;gap:3px;">`;
            props.slice(0, 6).forEach(([pk, pv]) => {
                const pdesc = (pv && pv.description) ? ` — ${_escHtml(pv.description)}` : '';
                const reqMark = reqSet.has(pk) ? '*' : '';
                html += `<div style="font-size:11px;color:#94a3b8;line-height:1.35;"><code style="color:#e2e8f0;">${_escHtml(pk)}${reqMark}</code>${pdesc}</div>`;
            });
            html += `</div></div>`;
        }
        if (extraAliases.length > 0) {
            html += `
                <div style="margin-top:7px;padding-top:6px;border-top:1px solid rgba(255,255,255,0.06);font-size:10.5px;color:#64748b;">
                    Aliases: ${extraAliases.map(a => `<code style="color:#cbd5e1;background:rgba(255,255,255,0.06);padding:1px 4px;border-radius:3px;">${_escHtml(a)}</code>`).join(' ')}
                </div>`;
        }
        return html;
    }

    function _updateHintDetailFromEl(itemEl) {
        if (!itemEl) return;
        const cmd = _hintCmdMap.get(itemEl.dataset.cmdKey || '');
        const detail = document.getElementById('hdcs-hint-detail');
        if (!detail || !cmd) return;
        detail.innerHTML = _formatCmdDetailHtml(cmd);
    }

    function _showHint(commands) {
        _hintVisible = true;
        _hintCmdMap = new Map();
        let panel = document.getElementById('hdcs-hint-panel');
        if (!panel) {
            panel = document.createElement('div');
            panel.id = 'hdcs-hint-panel';
            document.body.appendChild(panel);
        }
        let detail = document.getElementById('hdcs-hint-detail');
        if (!detail) {
            detail = document.createElement('div');
            detail.id = 'hdcs-hint-detail';
            document.body.appendChild(detail);
        }

        const anchor = _lastActiveElement || document.getElementById('input-bar') || document.getElementById('user-input');
        let panelLeft = 24;
        let panelWidth = 560;
        let isAbove = true;
        let panelTopOrBottom = 80;
        if (anchor) {
            const rect = anchor.getBoundingClientRect();
            panelWidth = Math.min(Math.max(rect.width - 16, 360), 620);
            panelLeft = rect.left + (_lastActiveElement && _lastActiveElement.id !== 'user-input' ? 0 : 8);
            isAbove = !(_lastActiveElement && _lastActiveElement.id !== 'user-input');
            panelTopOrBottom = isAbove ? (window.innerHeight - rect.top + 8) : (rect.bottom + 4);
            panel.style.cssText = `
                position:fixed;
                z-index:9990;
                background:rgba(16,16,22,0.97);
                border:1px solid rgba(0,243,255,0.22);
                border-radius:10px;
                backdrop-filter:blur(12px);
                -webkit-backdrop-filter:blur(12px);
                box-shadow:0 -12px 40px rgba(0,0,0,0.55);
                overflow-y:auto;
                max-height:310px;
                font-family:'Inter','JetBrains Mono',monospace;
                left:${panelLeft}px;
                width:${panelWidth}px;
                ${isAbove ? `bottom:${panelTopOrBottom}px;` : `top:${panelTopOrBottom}px;`}
            `;

            // Position the live full-detail tooltip beside the dropdown (or neatly stacked above if narrow viewport)
            const detailW = 340;
            const spaceRight = window.innerWidth - (panelLeft + panelWidth + 16);
            detail.style.cssText = `
                position:fixed;
                z-index:9991;
                width:${Math.min(detailW, window.innerWidth - 24)}px;
                max-height:310px;
                overflow-y:auto;
                padding:12px 14px;
                background:rgba(13,18,28,0.98);
                border:1px solid rgba(0,243,255,0.28);
                border-radius:10px;
                box-shadow:0 12px 36px rgba(0,0,0,0.65);
                backdrop-filter:blur(12px);
                -webkit-backdrop-filter:blur(12px);
                font-family:'Inter',sans-serif;
                pointer-events:none;
            `;
            if (spaceRight >= 280) {
                detail.style.left = (panelLeft + panelWidth + 10) + 'px';
                if (isAbove) detail.style.bottom = panelTopOrBottom + 'px';
                else detail.style.top = panelTopOrBottom + 'px';
            } else {
                detail.style.left = panelLeft + 'px';
                detail.style.width = panelWidth + 'px';
                if (isAbove) detail.style.bottom = (panelTopOrBottom + 318) + 'px';
                else detail.style.top = (panelTopOrBottom + 318) + 'px';
            }
        }

        panel.innerHTML = '';
        const header = document.createElement('div');
        header.style.cssText = 'padding:6px 14px;font-size:10px;color:#64748b;text-transform:uppercase;letter-spacing:1px;border-bottom:1px solid rgba(255,255,255,0.06);position:sticky;top:0;background:rgba(16,16,22,0.98);display:flex;align-items:center;gap:6px;';
        header.innerHTML = '<i class="fas fa-terminal" style="color:#00f3ff;" aria-hidden="true"></i><span>Hecos Direct Commands &mdash; ↑↓ details · Tab complete · Enter run</span>';
        panel.appendChild(header);

        commands.forEach((cmd, i) => {
            const isRecent = Boolean(cmd._isRecent);
            const cmdKey = `${i}_${cmd.id || cmd.aliases[0]}`;
            _hintCmdMap.set(cmdKey, cmd);

            const item = document.createElement('div');
            item.className = 'hdcs-hint-item' + (i === 0 ? ' active' : '');
            item.dataset.alias = cmd.aliases[0];
            item.dataset.cmdKey = cmdKey;
            item.dataset.needsArgs = cmd.requires_args ? 'true' : 'false';
            item.title = [cmd.description, cmd.usage ? `Usage: ${cmd.usage}` : '', cmd.example ? `Example: ${cmd.example}` : ''].filter(Boolean).join('\n');
            item.style.cssText = `
                display:flex;align-items:center;gap:10px;
                padding:8px 14px;cursor:pointer;
                border-left:3px solid ${isRecent ? 'rgba(245,158,11,0.55)' : 'transparent'};
                background:${i === 0 ? 'rgba(0,243,255,0.06)' : 'transparent'};
                transition:all 0.1s;
            `;
            item.innerHTML = `
                <span style="font-size:13px;width:22px;text-align:center;flex-shrink:0;color:${isRecent ? '#f59e0b' : '#38bdf8'};">${isRecent ? '<i class="fas fa-clock-rotate-left" aria-hidden="true"></i>' : _renderIconHtml(cmd.icon)}</span>
                <span style="font-family:'JetBrains Mono',monospace;color:${isRecent ? '#fcd34d' : '#00f3ff'};min-width:115px;font-size:13px;flex-shrink:0;">${_escHtml(cmd.aliases[0])}</span>
                <span style="color:#94a3b8;flex:1;font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${_escHtml(cmd.description)}</span>
                <span style="color:${isRecent ? '#f59e0b' : '#475569'};font-size:9.5px;text-transform:uppercase;letter-spacing:0.5px;flex-shrink:0;">${isRecent ? 'RECENT' : _escHtml(cmd.category)}</span>
            `;
            item.addEventListener('mouseenter', () => {
                panel.querySelectorAll('.hdcs-hint-item').forEach(el => {
                    el.classList.remove('active');
                    el.style.background = 'transparent';
                });
                item.classList.add('active');
                item.style.background = 'rgba(0,243,255,0.06)';
                _updateHintDetailFromEl(item);
            });
            item.addEventListener('mousedown', (ev) => {
                ev.preventDefault(); // Prevent blur
                const targetInput = _lastActiveElement && (_lastActiveElement.tagName === 'INPUT' || _lastActiveElement.tagName === 'TEXTAREA') ? _lastActiveElement : document.getElementById('user-input');
                if (targetInput) {
                    _forceSetValue(targetInput, cmd.aliases[0] + (cmd.requires_args ? ' ' : ''));
                    targetInput.focus();
                }
                _hideHint();
                if (!cmd.requires_args && window.sendMessage && (!targetInput || targetInput.id === 'user-input')) {
                    _recordHistory(cmd.aliases[0]);
                    window.sendMessage(); // Fires via loop.py HDCS — one path, no double render
                }
            });
            panel.appendChild(item);
        });

        // Show full detail tooltip for the first active command immediately
        if (commands.length > 0) {
            detail.innerHTML = _formatCmdDetailHtml(commands[0]);
        }
    }

    function _hideHint() {
        _hintVisible = false;
        const panel = document.getElementById('hdcs-hint-panel');
        if (panel) panel.remove();
        const detail = document.getElementById('hdcs-hint-detail');
        if (detail) detail.remove();
    }

    // ══════════════════════════════════════════════════════════════════════════
    // MODE B: Spotlight Modal (Ctrl+Shift+Space or palette button)
    // ══════════════════════════════════════════════════════════════════════════

    function _buildSpotlightHTML() {
        if (document.getElementById('hdcs-overlay')) return;
        const el = document.createElement('div');
        el.innerHTML = `
            <div id="hdcs-overlay" style="
                position:fixed;top:0;left:0;right:0;bottom:0;
                background:rgba(0,0,0,0.45);backdrop-filter:blur(5px);-webkit-backdrop-filter:blur(5px);
                z-index:999999;display:none;align-items:flex-start;justify-content:center;
                padding-top:14vh;opacity:0;transition:opacity 0.15s;
            ">
                <div id="hdcs-modal" style="
                    width:90%;max-width:580px;
                    background:rgba(20,20,28,0.92);
                    border:1px solid rgba(255,255,255,0.1);
                    border-radius:14px;
                    box-shadow:0 24px 60px rgba(0,0,0,0.6),inset 0 1px 0 rgba(255,255,255,0.05);
                    overflow:hidden;
                    transform:translateY(-20px) scale(0.96);
                    transition:transform 0.2s cubic-bezier(0.175,0.885,0.32,1.275);
                    font-family:'Inter',sans-serif;
                ">
                    <div style="display:flex;align-items:center;padding:16px 20px;border-bottom:1px solid rgba(255,255,255,0.07)">
                        <i class="fas fa-terminal" style="color:#00f3ff;font-size:17px;margin-right:14px;text-shadow:0 0 10px rgba(0,243,255,0.4)"></i>
                        <input id="hdcs-input" type="text" placeholder="Type a command or search…" autocomplete="off"
                            style="flex:1;background:transparent;border:none;outline:none;color:#fff;font-size:17px;font-family:'JetBrains Mono',monospace;">
                        <span style="color:#444;font-size:11px;margin-left:10px">Ctrl+Space</span>
                    </div>
                    <div id="hdcs-results" style="max-height:380px;overflow-y:auto;padding:8px 0"></div>
                    <div style="
                        padding:8px 18px;background:rgba(0,0,0,0.25);
                        border-top:1px solid rgba(255,255,255,0.05);
                        display:flex;align-items:center;justify-content:space-between;
                        font-size:11px;color:#555;
                    ">
                        <div style="display:flex;gap:14px">
                            <span><kbd style="background:rgba(255,255,255,0.1);border-radius:3px;padding:1px 5px">↑↓</kbd> Navigate</span>
                            <span><kbd style="background:rgba(255,255,255,0.1);border-radius:3px;padding:1px 5px">Enter</kbd> Run</span>
                            <span><kbd style="background:rgba(255,255,255,0.1);border-radius:3px;padding:1px 5px">Esc</kbd> Close</span>
                        </div>
                        <span>HDCS — Hecos Direct Command System</span>
                    </div>
                </div>
            </div>
        `;
        document.body.appendChild(el.firstElementChild);

        // Bindings
        document.getElementById('hdcs-overlay').addEventListener('click', (e) => {
            if (e.target.id === 'hdcs-overlay') _hideSpotlight();
        });
        document.getElementById('hdcs-input').addEventListener('input', _updateSpotlight);
        document.getElementById('hdcs-input').addEventListener('keydown', (e) => {
            if (e.key === 'Escape') { _hideSpotlight(); return; }
            if (e.key === 'ArrowDown') { e.preventDefault(); _spotlightSelected = Math.min(_spotlightSelected + 1, _spotlightResults.length - 1); _renderSpotlight(); }
            if (e.key === 'ArrowUp') { e.preventDefault(); _spotlightSelected = Math.max(_spotlightSelected - 1, 0); _renderSpotlight(); }
            if (e.key === 'Enter') { e.preventDefault(); _execSpotlight(); }
        });
    }

    function _openSpotlight() {
        _lastActiveElement = document.activeElement;
        _spotlightSelected = 0;
        const overlay = document.getElementById('hdcs-overlay');
        overlay.style.display = 'flex';
        requestAnimationFrame(() => { overlay.style.opacity = '1'; document.getElementById('hdcs-modal').style.transform = 'translateY(0) scale(1)'; });
        document.getElementById('hdcs-input').value = '';
        document.getElementById('hdcs-input').focus();
        _updateSpotlight();
        _spotlightVisible = true;
    }

    function _hideSpotlight() {
        _spotlightVisible = false;
        const overlay = document.getElementById('hdcs-overlay');
        if (overlay) {
            overlay.style.opacity = '0';
            document.getElementById('hdcs-modal').style.transform = 'translateY(-20px) scale(0.96)';
            setTimeout(() => { overlay.style.display = 'none'; }, 150);
        }
    }

    function _updateSpotlight() {
        const q = document.getElementById('hdcs-input').value;
        const filtered = _filter(_allCommands, q);
        if (!q || q.trim() === '' || q.trim() === '/') {
            const recents = _loadHistory().map(_makeRecentPseudoCmd);
            _spotlightResults = recents.concat(filtered);
        } else {
            _spotlightResults = filtered;
        }
        if (_spotlightSelected >= _spotlightResults.length) _spotlightSelected = 0;
        _renderSpotlight();
    }

    function _renderSpotlight() {
        const container = document.getElementById('hdcs-results');
        if (!container) return;
        container.innerHTML = '';
        if (_spotlightResults.length === 0) {
            container.innerHTML = '<div style="padding:20px;text-align:center;color:#444;font-size:13px">No commands found.</div>';
            return;
        }

        let printedRecentHeader = false;
        let printedAllHeader = false;
        const hasRecents = _spotlightResults.some(c => c._isRecent);
        let selectedDomEl = null;

        _spotlightResults.forEach((cmd, i) => {
            if (cmd._isRecent && !printedRecentHeader) {
                printedRecentHeader = true;
                const rh = document.createElement('div');
                rh.style.cssText = 'display:flex;align-items:center;justify-content:space-between;padding:6px 18px 4px;font-size:10px;color:#f59e0b;text-transform:uppercase;letter-spacing:1px;';
                rh.innerHTML = '<span style="display:inline-flex;align-items:center;gap:6px;"><i class="fas fa-clock-rotate-left" aria-hidden="true"></i> Recent Commands (click to run)</span><button type="button" id="hdcs-clear-history" style="background:none;border:none;color:#666;font-size:10px;cursor:pointer;padding:2px 6px;border-radius:4px;">Clear</button>';
                const clrBtn = rh.querySelector('#hdcs-clear-history');
                clrBtn.addEventListener('mousedown', (ev) => {
                    ev.preventDefault();
                    ev.stopPropagation();
                    _clearHistory();
                    _spotlightSelected = 0;
                    _updateSpotlight();
                });
                container.appendChild(rh);
            } else if (!cmd._isRecent && hasRecents && !printedAllHeader) {
                printedAllHeader = true;
                const ah = document.createElement('div');
                ah.style.cssText = 'padding:10px 18px 4px;font-size:10px;color:#555;text-transform:uppercase;letter-spacing:1px;border-top:1px solid rgba(255,255,255,0.06);margin-top:6px;';
                ah.textContent = 'All Commands';
                container.appendChild(ah);
            }

            const isSelected = i === _spotlightSelected;
            const isRecent = Boolean(cmd._isRecent);
            const div = document.createElement('div');
            div.style.cssText = `
                display:flex;align-items:center;gap:12px;padding:10px 18px;cursor:pointer;
                border-left:3px solid ${isSelected ? (isRecent ? '#f59e0b' : '#00f3ff') : 'transparent'};
                background:${isSelected ? (isRecent ? 'linear-gradient(90deg,rgba(245,158,11,0.12) 0%,transparent 100%)' : 'linear-gradient(90deg,rgba(0,243,255,0.08) 0%,transparent 100%)') : 'transparent'};
                transition:all 0.1s;
            `;
            const catColor = isRecent ? '#f59e0b' : (cmd.category === 'CORE' ? '#00f3ff' : cmd.category === 'FLOWS' ? '#bb86fc' : '#aaa');
            const badgeText = isRecent ? `${_formatRelTime(cmd._ts)}${cmd._count > 1 ? ' · ×' + cmd._count : ''}` : _escHtml(cmd.category);
            div.innerHTML = `
                <span style="font-size:14px;width:24px;text-align:center;color:${isRecent ? '#f59e0b' : '#38bdf8'};">${isRecent ? '<i class="fas fa-clock-rotate-left" aria-hidden="true"></i>' : _renderIconHtml(cmd.icon)}</span>
                <div style="flex:1;min-width:0;">
                    <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:2px;gap:8px;">
                        <span style="font-family:'JetBrains Mono',monospace;color:${isRecent ? '#fcd34d' : '#00f3ff'};font-size:14px;font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${_escHtml(cmd.aliases[0])}</span>
                        <span style="display:flex;align-items:center;gap:6px;flex-shrink:0;">
                            <span style="font-size:10px;padding:2px 6px;border-radius:4px;background:rgba(255,255,255,0.07);color:${catColor}">${badgeText}</span>
                            ${isRecent ? `<button type="button" class="hdcs-rm-rec" title="Remove from history" style="background:none;border:none;color:#666;cursor:pointer;font-size:11px;padding:0 3px;">✕</button>` : ''}
                        </span>
                    </div>
                    <div style="font-size:12px;color:${isSelected ? '#cbd5e1' : '#777'};${isSelected ? 'white-space:normal;word-break:break-word;line-height:1.4;' : 'overflow:hidden;text-overflow:ellipsis;white-space:nowrap;'}">${_escHtml(cmd.description)}</div>
                    ${isSelected && cmd.usage ? `<div style="font-size:11px;color:#38bdf8;font-family:'JetBrains Mono',monospace;margin-top:4px">Usage: ${_escHtml(cmd.usage)}</div>` : ''}
                    ${isSelected && cmd.example ? `<div style="font-size:11px;color:#86efac;font-family:'JetBrains Mono',monospace;margin-top:2px">Example: ${_escHtml(cmd.example)}</div>` : ''}
                    ${isSelected && (isRecent ? (cmd._baseAliases || []) : (cmd.aliases || [])).length > 1 ? `<div style="font-size:10.5px;color:#64748b;margin-top:3px">Aliases: ${(isRecent ? cmd._baseAliases : cmd.aliases).slice(1).map(_escHtml).join(', ')}</div>` : ''}
                </div>
            `;
            const rmBtn = div.querySelector('.hdcs-rm-rec');
            if (rmBtn) {
                rmBtn.addEventListener('mousedown', (ev) => {
                    ev.preventDefault();
                    ev.stopPropagation();
                    _removeHistoryItem(cmd._rawCmd);
                    _updateSpotlight();
                });
            }
            div.addEventListener('mouseenter', () => {
                if (_spotlightSelected !== i) {
                    _spotlightSelected = i;
                    _renderSpotlight();
                }
            });
            div.addEventListener('mousedown', (e) => { e.preventDefault(); _spotlightSelected = i; _execSpotlight(); });
            container.appendChild(div);
            if (isSelected) selectedDomEl = div;
        });
        if (selectedDomEl) selectedDomEl.scrollIntoView({ block: 'nearest' });
    }

    async function _execSpotlight() {
        const query = document.getElementById('hdcs-input').value.trim();
        const cmd = _spotlightResults[_spotlightSelected];
        if (!query && !cmd) return;

        // Autocomplete if needs args (never for a saved full recent command!)
        if (cmd && !cmd._isRecent && cmd.requires_args && !query.includes(' ')) {
            if (!(_lastActiveElement && (_lastActiveElement.tagName === 'INPUT' || _lastActiveElement.tagName === 'TEXTAREA') && _lastActiveElement.id !== 'hdcs-input' && _lastActiveElement.id !== 'user-input')) {
                document.getElementById('hdcs-input').value = cmd.aliases[0] + ' ';
                _updateSpotlight();
                return;
            }
        }

        const finalInput = (cmd && cmd._isRecent && (!query || query === '/'))
            ? cmd._rawCmd
            : (query.startsWith('/') ? query : (cmd ? cmd.aliases[0] : query));
        _hideSpotlight();
        _recordHistory(finalInput);

        // Autocomplete into an active input field (like a Flows node parameter)
        if (_lastActiveElement && (_lastActiveElement.tagName === 'INPUT' || _lastActiveElement.tagName === 'TEXTAREA') && 
            _lastActiveElement.id !== 'hdcs-input' && _lastActiveElement.id !== 'user-input') {
            const start = _lastActiveElement.selectionStart || 0;
            const end = _lastActiveElement.selectionEnd || 0;
            const val = _lastActiveElement.value || "";
            _forceSetValue(_lastActiveElement, val.substring(0, start) + finalInput + val.substring(end));
            _lastActiveElement.focus();
            return;
        }

        // Route LLM-orchestrated slash commands (/plan <task>, /code, /coder) through the live chat stream when in Chat UI
        const lowCmd = finalInput.trim().toLowerCase();
        const isChatStreamCmd = (
            /^\/(?:code|coder|sviluppa)(?:\s|$)/.test(lowCmd) && !/^\/(?:code|coder|sviluppa)\s+(?:status|help|info)\b/.test(lowCmd)
        ) || (
            /^\/(?:plan|piano)\s+\S+/.test(lowCmd) && !/^\/(?:plan|piano)\s+(?:show|status|list|info|help|mode|clear|cancel|reject|reset|close|approve|accept|ok)\b/.test(lowCmd)
        );
        const chatInputEl = document.getElementById('user-input');
        if (isChatStreamCmd && chatInputEl && typeof window.sendMessage === 'function') {
            _forceSetValue(chatInputEl, finalInput);
            window.sendMessage();
            return;
        }

        try {
            const res = await fetch('/api/commands/run', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ cmd: finalInput, context: 'spotlight' })
            });
            const data = await res.json();
            if (data.ok) {
                if (window.hideWelcome) window.hideWelcome();
                if (window.addBubble) {
                    window.addBubble('user', finalInput);
                    window.addBubble('ai', data.output || '');
                    if (window.chatArea) window.chatArea.scrollTop = window.chatArea.scrollHeight;
                } else {
                    alert(`Command Executed: ${finalInput}\n\n${data.output || 'Success'}`);
                }
            } else {
                console.warn('[HDCS] Command error:', data.error);
                if (window.addBubble) {
                    window.addBubble('user', finalInput);
                    window.addBubble('ai', data.output || `❌ ${data.error}`);
                } else {
                    alert(`❌ Error executing ${finalInput}:\n${data.error}\n${data.output || ''}`);
                }
            }
        } catch (err) {
            console.error('[HDCS] Execution failed:', err);
            if (!window.addBubble) alert(`❌ Execution failed: ${err}`);
        }
    }

    // ══════════════════════════════════════════════════════════════════════════
    // INIT
    // ══════════════════════════════════════════════════════════════════════════

    function init() {
        _buildSpotlightHTML();

        // Fetch commands once
        _fetchCommands().then(cmds => {
            _allCommands = cmds;
            console.log(`[HDCS] Loaded ${cmds.length} commands.`);
        });

        // Global keyboard: Ctrl+Alt+Space → spotlight
        document.addEventListener('keydown', (e) => {
            if (e.ctrlKey && !e.altKey && !e.shiftKey && e.code === 'Space') {
                e.preventDefault();
                if (_spotlightVisible) _hideSpotlight();
                else _openSpotlight();
            }
        });

        // Global input listener: "/" trigger → inline hint (Mode A)
        document.body.addEventListener('input', (e) => {
            if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') {
                if (e.target.id === 'hdcs-input') return;
                const val = e.target.value;
                if (val.startsWith('/')) {
                    _lastActiveElement = e.target;
                    const filtered = _filter(_allCommands, val);
                    if (val.trim() === '/') {
                        const recents = _loadHistory().slice(0, 4).map(_makeRecentPseudoCmd);
                        const merged = recents.concat(filtered);
                        if (merged.length > 0) _showHint(merged);
                        else _hideHint();
                    } else if (filtered.length > 0) {
                        _showHint(filtered);
                    } else {
                        _hideHint();
                    }
                } else {
                    _hideHint();
                }
            }
        });
        document.body.addEventListener('keydown', (e) => {
            if ((e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') && e.target.id !== 'hdcs-input') {
                if (_hintVisible) {
                    _onChatKeydown(e);
                } else if (e.key === 'Enter' && !e.shiftKey && e.target.id === 'user-input' && e.target.value && e.target.value.trim().startsWith('/')) {
                    _recordHistory(e.target.value.trim());
                }
            }
        });
        document.body.addEventListener('focusout', (e) => {
            if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') {
                setTimeout(_hideHint, 200);
            }
        });
    }

    // Expose globally for palette button and programmatic use
    window.HecosCmd = {
        open: _openSpotlight,
        close: _hideSpotlight,
        toggle: () => {
            if (_spotlightVisible) _hideSpotlight();
            else _openSpotlight();
        },
        reload: () => _fetchCommands().then(c => { _allCommands = c; }),
        getHistory: _loadHistory,
        clearHistory: _clearHistory,
        recordHistory: _recordHistory,
        renderIcon: _renderIconHtml,
    };

    // Run init when DOM is ready
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }

})();
