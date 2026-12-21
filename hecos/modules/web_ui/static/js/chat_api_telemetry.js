/**
 * chat_api.js
 * Handles sending messages to the backend and processing the SSE stream for the chat response.
 */

window.chatHistory = [];
window.isStreaming = false;
window.hecosTabId = Math.random().toString(36).substring(2, 15);

function _syncPdfPreviewClasses(bubble) {
    if (!bubble) return;
    if (bubble.querySelector('.chat-pdf-preview, .chat-html-preview')) {
        bubble.classList.add('has-pdf');
        const msg = bubble.closest('.msg');
        if (msg) msg.classList.add('has-pdf');
    }
}

function _extractHSearchTokens(rawText) {
    const found = [];
    const seen = new Set();
    const re = /\[\[H(SEARCH|MEDIA):([a-zA-Z0-9_-]+)\]\]/g;
    let m;
    while ((m = re.exec(rawText || '')) !== null) {
        const sid = m[2];
        if (sid && !seen.has(sid)) {
            seen.add(sid);
            found.push({ sid, isMedia: m[1] === 'MEDIA' });
        }
    }
    return found;
}

function _renderBubbleWithHSearch(aiBubble, aiText, cursor, isFinal, fallbackErrorText) {
    const sourceText = aiText || (fallbackErrorText ? ('❌ ' + fallbackErrorText) : '');
    if (typeof window.syncBubbleVisualState === 'function') {
        window.syncBubbleVisualState(aiBubble, sourceText, {
            streaming: !isFinal,
            isError: Boolean(fallbackErrorText)
        });
    }
    const tokens = _extractHSearchTokens(sourceText);
    const existingCards = aiBubble.querySelectorAll('.hsearch-chat-card');

    if (tokens.length === 0 && existingCards.length === 0) {
        if (!isFinal || fallbackErrorText || aiBubble.dataset.renderedText !== sourceText) {
            aiBubble.innerHTML = window.renderMarkdown(sourceText);
            aiBubble.dataset.renderedText = sourceText;
        }
        if (window.HecosMermaid && typeof window.HecosMermaid.renderInContainer === 'function') {
            window.HecosMermaid.renderInContainer(aiBubble, { streaming: !isFinal });
        }
        _syncPdfPreviewClasses(aiBubble);
        if (!isFinal && cursor) aiBubble.appendChild(cursor);
        return;
    }

    const textPart = sourceText.replace(/\[\[H(?:SEARCH|MEDIA):[a-zA-Z0-9_-]+\]\]/g, '');
    let textEl = aiBubble.querySelector('.hsearch-pre-text');
    if (!textEl && existingCards.length === 0) {
        aiBubble.innerHTML = '';
    }
    if (!textEl) {
        textEl = document.createElement('div');
        textEl.className = 'hsearch-pre-text';
        if (aiBubble.firstChild) {
            aiBubble.insertBefore(textEl, aiBubble.firstChild);
        } else {
            aiBubble.appendChild(textEl);
        }
    }
    textEl.innerHTML = window.renderMarkdown(textPart);
    if (window.HecosMermaid && typeof window.HecosMermaid.renderInContainer === 'function') {
        window.HecosMermaid.renderInContainer(textEl, { streaming: !isFinal });
    }

    tokens.forEach(({ sid, isMedia }) => {
        if (aiBubble.querySelector(`.hsearch-chat-card[data-session-id="${sid}"]`)) return;
        const cardHtml = (typeof window.renderHSearchCard === 'function')
            ? window.renderHSearchCard(sid, isMedia)
            : '';
        if (cardHtml) {
            const tmp = document.createElement('div');
            tmp.innerHTML = cardHtml;
            while (tmp.firstChild) aiBubble.appendChild(tmp.firstChild);
        }
    });

    aiBubble.dataset.renderedText = sourceText;
    _syncPdfPreviewClasses(aiBubble);
    if (isFinal && typeof window.linkifyHSearchCitations === 'function') {
        window.linkifyHSearchCitations(aiBubble);
    }
    if (!isFinal && cursor) {
        aiBubble.appendChild(cursor);
    }
}

function _extractModelTelemetry(jsonStr) {
    const p = typeof jsonStr === 'string' ? JSON.parse(jsonStr) : jsonStr;
    if (!p || typeof p !== 'object') return null;

    let modelName = p.model || '';
    let backendName = p.backend || '';
    const trace = (p.agent_trace && typeof p.agent_trace === 'object') ? p.agent_trace : null;

    // Recover model/backend from trace LLM step for legacy messages without top-level metadata
    if (!modelName && trace && Array.isArray(trace.steps)) {
        const llmStep = trace.steps.find((s) => s && s.kind === 'llm' && s.detail);
        if (llmStep && llmStep.detail) {
            const m = String(llmStep.detail).match(/^(.+?)\s+\(([^)]+)\)\s*$/);
            if (m) {
                modelName = m[1].trim();
                backendName = backendName || m[2].trim();
            } else {
                modelName = String(llmStep.detail).trim();
            }
        }
    }

    if (!modelName && !backendName && !trace) {
        return null;
    }

    const backendMeta = (window.HecosTooltip && typeof window.HecosTooltip.formatBackendMeta === 'function')
        ? window.HecosTooltip.formatBackendMeta(backendName, modelName, p.backend_mode, p.provider)
        : { label: p.backend_label || backendName || 'Unknown', iconClass: 'fas fa-plug', mode: '' };

    let presetVal = '';
    if (p.global_preset || p.session_preset) {
        presetVal = (p.session_preset && p.session_preset !== p.global_preset)
            ? `${p.session_preset} (override)`
            : String(p.global_preset || p.session_preset);
    }

    let voiceVal = '';
    if (p.tts_engine) {
        let vStr = p.tts_voice || '';
        if (vStr && (vStr.includes('/') || vStr.includes('\\'))) {
            vStr = vStr.split(/[/\\]/).pop().replace(/\.wav$/i, '');
        }
        voiceVal = `${p.tts_engine}${vStr ? ' / ' + vStr : ''}`;
    }

    const fbAud = window.HecosAudioStatus || window.sfSystemFallbacks || {};
    const audioBackendMeta = (window.HecosTooltip && typeof window.HecosTooltip.formatAudioBackendMeta === 'function')
        ? window.HecosTooltip.formatAudioBackendMeta({
            ttsEngine: p.tts_engine || fbAud.tts_engine || '',
            ttsVoice: p.tts_voice || fbAud.tts_voice || '',
            ttsMode: p.tts_mode || '',
            ttsModel: p.tts_model || '',
            ttsLabel: p.tts_label || '',
            sttEngine: p.stt_engine || fbAud.stt_engine || '',
            sttModel: p.stt_model || fbAud.stt_model || '',
            sttMode: p.stt_mode || '',
            sttLabel: p.stt_label || '',
            audioBackendMode: p.audio_backend_mode || '',
            audioBackendLabel: p.audio_backend_label || '',
        })
        : { label: p.audio_backend_label || '', iconClass: 'fas fa-wave-square', mode: p.audio_backend_mode || '' };

    let traceVal = '';
    if (trace) {
        const parts = [];
        if (trace.total_steps !== undefined) parts.push(`${trace.total_steps} step(s)`);
        if (typeof trace.duration_ms === 'number') parts.push(`${(trace.duration_ms / 1000).toFixed(1)}s`);
        if (trace.status) parts.push(trace.status);
        const tools = (Array.isArray(trace.tools_used) && trace.tools_used.length)
            ? ` | Tools: ${trace.tools_used.join(', ')}`
            : '';
        traceVal = `${parts.join(' · ') || 'active'}${tools}`;
    }

    return {
        p,
        modelName,
        backendName,
        backendMeta,
        backendLabel: p.backend_label || backendMeta.label,
        presetVal,
        cleanSoul: p.persona ? String(p.persona).replace(/\.yaml$/i, '') : '',
        voiceVal,
        audioBackendMeta,
        traceVal,
    };
}

window.buildRichModelTooltip = function(jsonStr) {
    try {
        const t = _extractModelTelemetry(jsonStr);
        if (!t) return null;
        const { p, modelName, backendMeta, backendLabel, presetVal, cleanSoul, voiceVal, audioBackendMeta, traceVal } = t;

        const isProactive = Boolean(p.proactive);
        const isTemplate = String(p.backend || '').toLowerCase() === 'template';
        const hasPreset = Boolean(p.session_preset || p.global_preset);
        const rawHead = p.session_preset || p.global_preset || modelName || 'Response Info';
        const title = hasPreset
            ? String(rawHead).replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
            : String(rawHead);

        let badge = '';
        let badgeColor = '';
        if (isProactive) {
            badge = p.style_used ? `Proactive · ${p.style_used}` : 'Proactive';
        } else if (p.session_preset && p.session_preset !== p.global_preset) {
            badge = 'Session Override';
        } else if (p.global_preset) {
            badge = 'Global Preset';
        } else if (backendMeta.mode === 'cloud') {
            badge = 'Cloud';
        } else if (backendMeta.mode === 'local') {
            badge = 'Local';
        }

        const metaRows = [];
        if (modelName) {
            metaRows.push({ icon: 'fas fa-microchip', label: 'Model', value: modelName });
        }
        if (modelName || t.backendName || p.backend_mode || p.backend_label) {
            const bIcon = isTemplate ? 'fas fa-bolt' : (backendMeta.iconClass || 'fas fa-plug');
            metaRows.push({ icon: bIcon, label: 'Backend', value: backendLabel });
        }
        if (presetVal) {
            metaRows.push({ icon: 'fas fa-bolt', label: 'Preset', value: presetVal });
        }
        if (cleanSoul) {
            metaRows.push({ icon: 'fas fa-masks-theater', label: 'Soul', value: cleanSoul });
        }
        if (p.temperature !== undefined || p.top_p !== undefined || p.repeat_penalty !== undefined) {
            metaRows.push({
                icon: 'fas fa-gauge-high',
                label: 'Inference',
                value: `Temp ${p.temperature ?? '?'} · Top P ${p.top_p ?? '?'} · Rep ${p.repeat_penalty ?? '?'}`,
            });
        }
        if (p.num_ctx !== undefined || p.num_predict !== undefined || p.num_gpu !== undefined) {
            metaRows.push({
                icon: 'fas fa-sliders',
                label: 'Context',
                value: `Ctx ${p.num_ctx ?? '?'} · Predict ${p.num_predict ?? '?'} · GPU ${p.num_gpu ?? 0}`,
            });
        }
        if (voiceVal) {
            metaRows.push({ icon: 'fas fa-microphone-lines', label: 'Voice', value: voiceVal });
        }
        if (audioBackendMeta) {
            const audioRows = (window.HecosTooltip && typeof window.HecosTooltip.buildAudioMetaRows === 'function')
                ? window.HecosTooltip.buildAudioMetaRows(audioBackendMeta)
                : (audioBackendMeta.label ? [{ icon: audioBackendMeta.iconClass || 'fas fa-wave-square', label: 'Audio Backend', value: audioBackendMeta.label }] : []);
            audioRows.forEach((r) => metaRows.push(r));
        }
        if (p.prompt_tokens || p.completion_tokens) {
            metaRows.push({
                icon: 'fas fa-chart-line',
                label: 'Tokens',
                value: `${p.prompt_tokens || 0} in → ${p.completion_tokens || 0} out`,
            });
        }
        if (isProactive && p.event_type) {
            metaRows.push({ icon: 'fas fa-wave-square', label: 'Event', value: String(p.event_type) });
        }
        if (traceVal) {
            metaRows.push({ icon: 'fas fa-magnifying-glass', label: 'Trace', value: traceVal });
        }

        return {
            title,
            iconHtml: (hasPreset || isProactive) ? '<i class="fas fa-bolt"></i>' : '<i class="fas fa-microchip"></i>',
            badge,
            badgeColor,
            metaRows,
        };
    } catch (e) {
        return null;
    }
};

window.formatModelTooltip = function(jsonStr) {
    try {
        const t = _extractModelTelemetry(jsonStr);
        if (!t) return typeof jsonStr === 'string' ? jsonStr : JSON.stringify(jsonStr);
        const { p, modelName, backendLabel, presetVal, cleanSoul, voiceVal, audioBackendMeta, traceVal } = t;

        const lines = [];
        if (modelName) lines.push(`Model: ${modelName}`);
        if (modelName || t.backendName || p.backend_mode || p.backend_label) {
            lines.push(`Backend: ${backendLabel}`);
        }
        if (presetVal) lines.push(`Preset: ${presetVal}`);
        if (cleanSoul) lines.push(`Soul: ${cleanSoul}`);
        if (p.temperature !== undefined || p.top_p !== undefined || p.repeat_penalty !== undefined) {
            lines.push(`Temp: ${p.temperature ?? '?'} | Top P: ${p.top_p ?? '?'} | Rep Pen: ${p.repeat_penalty ?? '?'}`);
        }
        if (p.num_ctx !== undefined || p.num_predict !== undefined || p.num_gpu !== undefined) {
            lines.push(`Ctx: ${p.num_ctx ?? '?'} | Predict: ${p.num_predict ?? '?'} | GPU: ${p.num_gpu ?? 0}`);
        }
        if (voiceVal) lines.push(`Voice: ${voiceVal}`);
        if (audioBackendMeta) {
            if (audioBackendMeta.ttsLabel) lines.push(`Audio Backend: ${audioBackendMeta.ttsLabel}`);
            if (audioBackendMeta.sttLabel) lines.push(`STT: ${audioBackendMeta.sttLabel}`);
            if (!audioBackendMeta.ttsLabel && !audioBackendMeta.sttLabel && audioBackendMeta.label) {
                lines.push(`Audio Backend: ${audioBackendMeta.label}`);
            }
        }
        if (p.prompt_tokens || p.completion_tokens) {
            lines.push(`Tokens: ${p.prompt_tokens || 0} in -> ${p.completion_tokens || 0} out`);
        }
        if (traceVal) lines.push(`Trace: ${traceVal}`);

        return lines.join('\n');
    } catch (e) {
        return typeof jsonStr === 'string' ? jsonStr : JSON.stringify(jsonStr);
    }
};
