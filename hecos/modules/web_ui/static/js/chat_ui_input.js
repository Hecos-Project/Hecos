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
