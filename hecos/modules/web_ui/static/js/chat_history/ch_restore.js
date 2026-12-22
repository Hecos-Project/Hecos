/**
 * ch_restore.js
 * ─────────────────────────────────────────────────────────────────────────────
 * Hecos Chat History — UI Visual Restoration Pipeline
 * ─────────────────────────────────────────────────────────────────────────────
 */

const _CH_INITIAL_RENDER_LIMIT = 80;
const _CH_LOAD_MORE_STEP = 100;
let _chRenderSeq = 0;

function _appendHistoryItem(msg, idx) {
    if (typeof window.appendMessage !== 'function') return;
    window.appendMessage(
        msg.role,
        msg.message || msg.content,
        {
            timestamp: msg.timestamp,
            noSave: true,
            historyIndex: idx,
            persona_name: msg.persona_name || null,
            audio_file: msg.audio_file || null,
            model_info: msg.model_info || null
        }
    );
}

function _formatLoadMoreLabel(step, remaining) {
    const raw = window.I18N && window.I18N.webui_chat_load_more_messages;
    const tpl = (raw && raw !== 'webui_chat_load_more_messages')
        ? raw
        : 'Load {step} older messages ({remaining} hidden)';
    return tpl.replace('{step}', String(step)).replace('{remaining}', String(remaining));
}

function _buildLoadMoreBanner(remainingCount, onLoadMore) {
    const wrap = document.createElement('div');
    wrap.className = 'ch-load-more-banner';
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'ch-load-more-btn';
    const step = Math.min(_CH_LOAD_MORE_STEP, remainingCount);
    btn.textContent = _formatLoadMoreLabel(step, remainingCount);
    btn.onclick = onLoadMore;
    wrap.appendChild(btn);
    return wrap;
}

window.renderHistoryMessages = function (messages) {
    const chatArea = document.getElementById('chat-area');
    if (!chatArea) return;

    const mySeq = ++_chRenderSeq;
    const list = Array.isArray(messages) ? messages : [];

    window.chatHistoryState.isUIRendered = true;

    // Sync the internal history state array for the LLM context and actions
    window.chatHistory = list.map(m => ({
        role: m.role === 'assistant' ? 'assistant' : (m.role === 'ai' ? 'assistant' : 'user'),
        content: m.message
    }));

    // Render only the tail on very large chats so switching never freezes the UI
    let renderedStart = list.length > _CH_INITIAL_RENDER_LIMIT + 40
        ? list.length - _CH_INITIAL_RENDER_LIMIT
        : 0;

    if (renderedStart > 0) {
        const banner = _buildLoadMoreBanner(renderedStart, () => {
            if (mySeq !== _chRenderSeq) return;
            const prevStart = renderedStart;
            const nextStart = Math.max(0, prevStart - _CH_LOAD_MORE_STEP);
            const prevLastAiBubble = window._lastAiBubble;
            const oldScrollHeight = chatArea.scrollHeight;
            const oldScrollTop = chatArea.scrollTop;
            const oldCount = chatArea.children.length;
            const anchor = banner.nextSibling;

            for (let idx = nextStart; idx < prevStart; idx++) {
                _appendHistoryItem(list[idx], idx);
            }

            const newNodes = Array.from(chatArea.children).slice(oldCount);
            if (newNodes.length) {
                const frag = document.createDocumentFragment();
                newNodes.forEach(n => frag.appendChild(n));
                chatArea.insertBefore(frag, anchor);
            }

            window._lastAiBubble = prevLastAiBubble;
            renderedStart = nextStart;

            if (renderedStart > 0) {
                const btn = banner.querySelector('.ch-load-more-btn');
                const step = Math.min(_CH_LOAD_MORE_STEP, renderedStart);
                if (btn) btn.textContent = _formatLoadMoreLabel(step, renderedStart);
            } else {
                banner.remove();
            }

            chatArea.scrollTop = oldScrollTop + (chatArea.scrollHeight - oldScrollHeight);
        });
        chatArea.appendChild(banner);
    }

    for (let idx = renderedStart; idx < list.length; idx++) {
        _appendHistoryItem(list[idx], idx);
    }
    if (typeof window.updateProactiveToolbarBadge === 'function') {
        window.updateProactiveToolbarBadge();
    }
    chatArea.scrollTop = chatArea.scrollHeight;
};
