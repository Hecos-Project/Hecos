/* ⚡ PRESET MANAGER: gp_ui.js — Core Panel UI, Diff Engine, Summaries & Topbar Sync */

window._sfEscHtml = function(str) {
    return String(str ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
};

window._sfSetSliderVal = function(id, val) {
    if (val !== undefined && val !== null) {
        const el = document.getElementById(id);
        if (el) {
            el.value = val;
            window.sfUpdateSliderVal(el, id.replace('sf-', 'sf-val-'));
        }
    }
};

window.sfTogglePanel = function(force) {
    const panel = document.getElementById('preset-manager-panel') || document.getElementById('soul-forge-panel');
    const overlay = document.getElementById('preset-manager-overlay') || document.getElementById('soul-forge-overlay');
    if (!panel || !overlay) return;
    const isOpen = panel.classList.contains('open');

    const shouldOpen = force !== undefined ? force : !isOpen;

    if (shouldOpen) {
        try {
            const audio = new Audio('/assets/sounds/beep-6.mp3');
            audio.volume = 1.0;
            audio.play().catch(() => {});
        } catch (e) {}

        window.sfUpdateFallbackLabels();
        panel.style.display = 'flex';
        panel.classList.add('open');
        overlay.style.display = 'block';
        window.sfLoadData();
        setTimeout(() => {
            const soulBtn = document.getElementById('sf-soul-picker-btn');
            if (soulBtn && panel.classList.contains('open')) {
                soulBtn.focus({ preventScroll: true });
            }
        }, 40);
    } else {
        panel.classList.remove('open');
        panel.style.display = 'none';
        overlay.style.display = 'none';
        if (window.sfCloseSoulPicker) window.sfCloseSoulPicker();
        if (window.sfCloseModelPicker) window.sfCloseModelPicker();
        if (window.sfStopVoicePreview) window.sfStopVoicePreview();
    }
};

// Backwards-compatible aliases
window.soTogglePanel = window.sfTogglePanel;
window.pmTogglePanel = window.sfTogglePanel;

window.sfToggleDrawer = function(drawerId, btnEl) {
    const drawer = document.getElementById(drawerId);
    if (!drawer) return;
    const isHidden = drawer.style.display === 'none' || !drawer.style.display;
    drawer.style.display = isHidden ? 'block' : 'none';
    if (btnEl) {
        btnEl.classList.toggle('open', isHidden);
    }
};

window.sfUpdateFallbackLabels = async function() {
    try {
        const [cfgRes, audRes] = await Promise.all([
            fetch('/hecos/config'),
            fetch('/api/audio/config')
        ]);

        let bType = 'unknown';
        let bModel = 'unknown';
        let pName = 'unknown';

        if (cfgRes.ok) {
            const cfg = await cfgRes.json();
            window.HecosSystemConfig = cfg;
            pName = cfg.ai?.active_personality || 'unknown';

            bType = cfg.backend?.type || 'ollama';
            if (bType === 'hybrid') {
                bType = cfg.backend?.active_model_source || 'cloud';
            }
            if (cfg.backend) {
                if (bType === 'ollama') bModel = cfg.backend.ollama?.model || 'unknown';
                else if (bType === 'cloud') bModel = cfg.backend.cloud?.model || 'unknown';
                else if (bType === 'kobold') bModel = cfg.backend.kobold?.model || 'unknown';
                else if (bType === 'llama_cpp') bModel = cfg.backend.llama_cpp?.model || 'unknown';
            }
        }

        let tEngine = 'unknown';
        let tVoice = 'unknown';
        let sttEngine = 'whisper_local';
        let sttModel = 'small';
        let fishApiUrl = '';
        if (audRes.ok) {
            const audRaw = await audRes.json();
            const aud = audRaw.config || {};
            tEngine = aud.active_engine || 'piper';
            if (tEngine === 'piper') {
                tVoice = aud.onnx_model ? aud.onnx_model.replace('.onnx', '').split(/[\\/]/).pop() : 'unknown';
            } else if (tEngine === 'kokoro') {
                tVoice = aud.kokoro?.voice || 'unknown';
            } else if (tEngine === 'xtts2') {
                tVoice = aud.xtts?.speaker || 'unknown';
            } else if (tEngine === 'fish_speech') {
                tVoice = aud.fish_speech?.reference_audio || 'default';
            }
            sttEngine = aud.stt_engine || 'whisper_local';
            sttModel = (sttEngine === 'google')
                ? 'Web Speech'
                : (aud.stt_whisper?.model_size || 'small');
            fishApiUrl = aud.fish_speech?.api_url || '';
        }

        window.sfSystemFallbacks = {
            persona: pName,
            backend: bType,
            model: bModel,
            tts_engine: tEngine,
            tts_voice: tVoice,
            stt_engine: sttEngine,
            stt_model: sttModel,
            fish_api_url: fishApiUrl,
        };
        window.soSystemFallbacks = window.sfSystemFallbacks;
        if (window.updateSidebarAudioTooltips) {
            window.updateSidebarAudioTooltips(window.HecosAudioStatus || window.sfSystemFallbacks);
        }
    } catch (e) {
        console.error('Failed to fetch system fallbacks for Soul Forge UI', e);
    }
};

window.sfComputeDiff = function() {
    const base = window.sfState.baselineState;
    const result = { total: 0, instructions: false, inference: false, voice: false, payload: false, model: false, persona: false };
    if (!base) return result;

    const curr = window.sfCollectUIState();
    const eq = (a, b) => {
        if ((a === null || a === undefined || a === '') && (b === null || b === undefined || b === '')) return true;
        if (typeof a === 'number' && typeof b === 'number') return Math.abs(a - b) < 0.001;
        return a === b;
    };

    if (!eq(curr.persona?.soul_file, base.persona?.soul_file)) { result.persona = true; result.total++; }
    for (const k of ['use_global_direct_instructions', 'use_global_safety_instructions', 'custom_instructions', 'user_notes', 'send_notes_to_ai']) {
        if (!eq(curr.persona?.[k], base.persona?.[k])) { result.instructions = true; result.total++; }
    }
    for (const k of ['backend_type', 'model_name']) {
        if (!eq(curr.model?.[k], base.model?.[k])) { result.model = true; result.total++; }
    }
    for (const k of ['preset_name', 'temperature', 'top_p', 'repeat_penalty', 'num_predict', 'num_ctx', 'n_gpu_layers']) {
        if (!eq(curr.inference?.[k], base.inference?.[k])) { result.inference = true; result.total++; }
    }
    for (const k of ['send_tools', 'send_slash_commands', 'send_personality', 'send_memory', 'include_thinking_in_history', 'enable_thinking', 'tool_selection_mode']) {
        if (!eq(curr.payload?.[k], base.payload?.[k])) { result.payload = true; result.total++; }
    }
    const _normSel = (arr) => Array.isArray(arr) ? [...new Set(arr.map(String))].sort().join('|') : '';
    if (_normSel(curr.payload?.selected_tools) !== _normSel(base.payload?.selected_tools)) {
        result.payload = true;
        result.total++;
    }
    const voiceKeys = [
        'tts_engine', 'tts_voice',
        'piper_preset', 'piper_inference_preset', 'piper_speed', 'piper_sentence_silence', 'piper_noise_scale', 'piper_noise_w', 'piper_volume',
        'xtts_preset', 'xtts_inference_preset', 'xtts_speaker_wav', 'xtts_temperature', 'xtts_speed', 'xtts_top_k', 'xtts_repetition_penalty', 'xtts_top_p', 'xtts_length_penalty',
        'fish_preset', 'fish_inference_preset', 'fish_reference_audio', 'fish_temperature', 'fish_top_p', 'fish_repetition_penalty', 'fish_chunk_length', 'fish_max_new_tokens',
        'kokoro_preset', 'kokoro_inference_preset', 'kokoro_blend_voice', 'kokoro_speed', 'kokoro_silence', 'kokoro_alpha', 'kokoro_beta', 'kokoro_volume'
    ];
    for (const k of voiceKeys) {
        if (!eq(curr.voice?.[k], base.voice?.[k])) { result.voice = true; result.total++; }
    }
    return result;
};

window.sfRefreshUIVisibilityAndSummaries = function() {
    // 1. Toggle TTS Engine controls visibility
    const ttsEngine = document.getElementById('sf-tts-engine-select')?.value || 'piper';
    const showEl = (id, cond) => {
        const el = document.getElementById(id);
        if (el) el.style.display = cond ? 'block' : 'none';
    };
    showEl('sf-xtts-controls', ttsEngine === 'xtts2');
    showEl('sf-xtts-fine', ttsEngine === 'xtts2');
    showEl('sf-fish-controls', ttsEngine === 'fish_speech' || ttsEngine === 'fish');
    showEl('sf-fish-fine', ttsEngine === 'fish_speech' || ttsEngine === 'fish');
    showEl('sf-kokoro-controls', ttsEngine === 'kokoro');
    showEl('sf-kokoro-fine', ttsEngine === 'kokoro');
    showEl('sf-piper-controls', ttsEngine === 'piper');
    showEl('sf-piper-fine', ttsEngine === 'piper');

    // 2. Check and update clone / preset disabled state on voice select
    if (window.sfUpdateCloneState) window.sfUpdateCloneState();

    // 3. Update compact inline summaries
    const infSummary = document.getElementById('sf-inference-summary');
    if (infSummary) {
        const t = document.getElementById('sf-temp')?.value ?? '0.7';
        const tp = document.getElementById('sf-topp')?.value ?? '0.9';
        const ctx = document.getElementById('sf-ctx')?.value;
        const ctxStr = (!ctx || ctx == 0) ? 'Auto' : `${Math.round(ctx / 1024)}k`;
        infSummary.textContent = `Temp ${t} · TopP ${tp} · Ctx ${ctxStr}`;
    }

    const scopePanel = document.getElementById('sf-tools-scope-panel');
    const paySummary = document.getElementById('sf-payload-summary');
    const toolsBadge = document.getElementById('sf-payload-tools-badge');
    const tOn = document.getElementById('sf-payload-tools')?.checked !== false;
    if (scopePanel) scopePanel.classList.toggle('sf-tools-disabled', !tOn);

    const tMode = (window.sfState?.toolSelectionMode === 'custom') ? 'custom' : 'all';
    const telemetry = window.sfComputeToolsTelemetry ? window.sfComputeToolsTelemetry() : null;
    const fmtTok = (n) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : `${n}`);

    if (toolsBadge) {
        if (!tOn) {
            toolsBadge.textContent = 'OFF';
        } else if (tMode === 'custom' && telemetry) {
            toolsBadge.textContent = `${telemetry.selectedCount}/${telemetry.totalCount} tools · ~${fmtTok(telemetry.selectedTokens)} tok`;
        } else if (telemetry) {
            toolsBadge.textContent = `All · ~${fmtTok(telemetry.eagerTokens)} tok`;
        } else {
            toolsBadge.textContent = 'Auto';
        }
    }

    if (paySummary) {
        const slOn = document.getElementById('sf-payload-slash')?.checked !== false;
        const sOn = document.getElementById('sf-payload-soul')?.checked !== false;
        const mOn = document.getElementById('sf-payload-memory')?.checked !== false;
        const thOn = document.getElementById('sf-payload-thinking')?.checked === true;
        const slashBadge = document.getElementById('sf-payload-slash-badge');
        if (slashBadge) {
            slashBadge.textContent = slOn ? (tOn ? 'Included' : 'Slash-Only') : 'OFF';
        }
        let tDesc = 'OFF';
        if (tOn) {
            tDesc = (tMode === 'custom' && telemetry)
                ? `${telemetry.selectedCount}/${telemetry.totalCount} (~${fmtTok(telemetry.selectedTokens)} tok)`
                : 'ON (All)';
        }
        const slDesc = slOn ? 'ON' : 'OFF';
        paySummary.textContent = `Tools ${tDesc} · Slash ${slDesc} · Soul ${sOn ? 'ON' : 'OFF'} · Mem ${mOn ? 'ON' : 'OFF'}${thOn ? ' · <think>' : ''}`;
        if (window.updateToolModeBadge && !window._sfApplyingSoul) {
            window.updateToolModeBadge(tOn ? (tMode === 'custom' ? 'custom' : 'native') : (slOn ? 'direct' : 'off'));
        }

        // Live compact Context Budget % pill (fetched dynamically from /api/system/payload once)
        const budgetPill = document.getElementById('sf-payload-budget-pill');
        if (budgetPill) {
            if (!window._sfLastPayloadFetched && !window._sfLastPayloadFetching) {
                window._sfLastPayloadFetching = true;
                fetch('/api/system/payload')
                    .then(r => r.json())
                    .then(d => {
                        if (d && d.ok && d.payload) window._sfLastPayload = d.payload;
                    })
                    .catch(() => {})
                    .finally(() => {
                        window._sfLastPayloadFetched = true;
                        window._sfLastPayloadFetching = false;
                        if (window.sfRefreshUIVisibilityAndSummaries) window.sfRefreshUIVisibilityAndSummaries();
                    });
            }
            const lp = window._sfLastPayload || {};
            const ctxRaw = parseInt(document.getElementById('sf-ctx')?.value || '0', 10);
            const effCtx = (ctxRaw > 0) ? ctxRaw : Number(lp.num_ctx || 0);
            const estToolsTok = tOn
                ? (tMode === 'custom' && telemetry
                    ? Math.round(telemetry.selectedTokens * 1.25)
                    : (lp.tools_chars > 0 ? Math.round(lp.tools_chars / 3) : (telemetry ? Math.round(telemetry.eagerTokens * 1.25) : 0)))
                : (slOn ? 450 : 0);
            const baseSysTok = lp.system_chars ? Math.round(lp.system_chars / 3) : 0;
            const estTotalTok = estToolsTok + baseSysTok;
            if (effCtx > 0 && estTotalTok > 0) {
                const pct = Math.round((estTotalTok * 100) / effCtx);
                const color = pct >= 85 ? '#f87171' : (pct >= 60 ? '#fbbf24' : '#4ade80');
                const fmtK = (n) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : `${n}`);
                budgetPill.textContent = `~${fmtK(estTotalTok)}/${fmtK(effCtx)} (${pct}%)`;
                budgetPill.style.color = color;
                budgetPill.style.borderColor = color;
                budgetPill.style.display = 'inline-flex';
                budgetPill.title = `Est. ~${estTotalTok.toLocaleString()} / ${effCtx.toLocaleString()} tokens (${pct}%) — Tools: ~${estToolsTok.toLocaleString()} tok, System/Soul/Mem baseline: ~${baseSysTok.toLocaleString()} tok. Open Payload Inspector for full breakdown.`;
            } else {
                budgetPill.style.display = 'none';
            }
        }
    }

    // 4. Compute diff & update status badges
    const diff = window.sfComputeDiff();
    const presetDiffersFromGlobal = (window.sfState.activeSoulId || null) !== (window.sfState.globalDefaultSoulId || null);
    window.sfState.isDirty = diff.total > 0;
    window.sfState.sessionHasDraft = diff.total > 0 || presetDiffersFromGlobal;

    const getPresetLabelHtml = (id) => {
        if (!id) return '<i class="fas fa-sliders sf-inline-icon is-muted"></i> Base Configuration';
        const found = (window.sfState.souls || []).find(s => s.meta.id === id);
        const name = found ? found.meta.name : id;
        return `<i class="fas fa-bolt sf-inline-icon"></i> ${window._sfEscHtml(name)}`;
    };

    const chatLabel = document.getElementById('sf-chat-preset-label');
    if (chatLabel) {
        const baseHtml = getPresetLabelHtml(window.sfState.activeSoulId);
        chatLabel.innerHTML = diff.total > 0 ? `${baseHtml} (modified)` : baseHtml;
    }
    const globalLabel = document.getElementById('sf-global-preset-label');
    if (globalLabel) {
        globalLabel.innerHTML = getPresetLabelHtml(window.sfState.globalDefaultSoulId);
    }

    const badge = document.getElementById('sf-draft-badge');
    if (badge) {
        if (diff.total > 0) {
            badge.textContent = `● Live draft (${diff.total} mod.)`;
            badge.classList.add('dirty');
        } else if (presetDiffersFromGlobal) {
            badge.textContent = window.sfState.activeSoulId ? `● Session Preset` : `● Base Configuration (No Preset)`;
            badge.classList.add('dirty');
        } else {
            badge.textContent = `✓ Synced with Defaults`;
            badge.classList.remove('dirty');
        }
    }

    const setDot = (id, show) => {
        const d = document.getElementById(id);
        if (d) d.style.display = show ? 'inline-block' : 'none';
    };
    setDot('sf-dot-instructions', diff.instructions);
    setDot('sf-dot-inference', diff.inference);
    setDot('sf-dot-voice', diff.voice);
    setDot('sf-dot-payload', diff.payload);

    // Enable preset-specific action buttons only when a Global Preset is selected
    const hasActiveSoul = !!window.sfState.activeSoulId;
    const topSaveBtn = document.getElementById('sf-top-save-btn');
    if (topSaveBtn) {
        topSaveBtn.disabled = !hasActiveSoul;
        topSaveBtn.style.opacity = hasActiveSoul ? '1' : '0.45';
    }
    const dupBtn = document.getElementById('sf-duplicate-preset-btn');
    if (dupBtn) {
        dupBtn.disabled = !hasActiveSoul;
        dupBtn.style.opacity = hasActiveSoul ? '1' : '0.45';
    }

    if (window.sfUpdateTooltip) {
        window.sfUpdateTooltip(window.sfCollectUIState(), window.sfState.activeSoulId);
    }
};

window._sfSoulDescCache = window._sfSoulDescCache || {};

window.sfSyncActiveSoulDescription = function(personaVal) {
    const box = document.getElementById('sf-soul-desc-hint');
    if (!box) return;
    const clean = String(personaVal || '').replace(/\.yaml$/i, '').trim();
    if (!clean || clean === 'unknown') {
        box.style.display = 'none';
        box.textContent = '';
        return;
    }
    const renderDesc = (desc) => {
        const t = String(desc || '').trim();
        if (t) {
            box.textContent = t;
            box.style.display = 'block';
        } else {
            box.textContent = '';
            box.style.display = 'none';
        }
    };
    if (Object.prototype.hasOwnProperty.call(window._sfSoulDescCache, clean)) {
        renderDesc(window._sfSoulDescCache[clean]);
        return;
    }
    fetch(`/api/persona/yaml?persona=${encodeURIComponent(clean)}`)
        .then(r => r.json())
        .then(d => {
            const desc = (d && d.ok && d.parsed && d.parsed.description) ? String(d.parsed.description) : '';
            window._sfSoulDescCache[clean] = desc;
            const currentClean = String(document.getElementById('sf-persona-select')?.value || window.sfSystemFallbacks?.persona || '').replace(/\.yaml$/i, '').trim();
            if (currentClean === clean) renderDesc(desc);
        })
        .catch(() => {});
};

window.sfSyncActivePersonaAvatar = function() {
    const pVal = document.getElementById('sf-persona-select')?.value || '';
    const effectivePVal = pVal || (window.sfSystemFallbacks?.persona) || '';
    window.sfSyncActiveSoulDescription(effectivePVal);
    if (window._lastSfPersonaVal === pVal) return;
    window._lastSfPersonaVal = pVal;

    if (effectivePVal && effectivePVal !== 'unknown') {
        window.HecosPersonaName = effectivePVal.replace(/\.yaml$/i, '');
        fetch(`/api/persona/avatar?persona=${encodeURIComponent(effectivePVal)}`)
            .then(r => r.json())
            .then(d => {
                if (d.ok && d.avatar_path) {
                    window.HecosAvatar = d.avatar_path;
                    window.HecosAvatarType = d.avatar_type || 'image';
                }
                if (window.HecosWelcome && window.HecosWelcome.show) window.HecosWelcome.show(true);
            })
            .catch(() => {
                if (window.HecosWelcome && window.HecosWelcome.show) window.HecosWelcome.show(true);
            });
    } else {
        window.HecosPersonaName = 'Hecos_System_Soul';
        window.HecosAvatar = null;
        window.HecosAvatarType = 'image';
        if (window.HecosWelcome && window.HecosWelcome.show) window.HecosWelcome.show(true);
    }
};

window.sfDirty = function() {
    window.sfRefreshUIVisibilityAndSummaries();
    window.sfSyncActivePersonaAvatar();

    // Live auto-apply to current chat session (debounced 200ms)
    clearTimeout(window._sfDraftSaveTimeout);
    window._sfDraftSaveTimeout = setTimeout(() => {
        if (window.sfSaveDraftToSession) {
            window.sfSaveDraftToSession();
        }
    }, 200);
};

window.soDirty = window.sfDirty;

window.sfSyncToTopbar = function() {
    if (window.sfUpdateTooltip) {
        window.sfUpdateTooltip(window.sfCollectUIState(), window.sfState.activeSoulId);
    }
};

window.sfUpdateSliderVal = function(el, spanId) {
    const span = document.getElementById(spanId);
    if (span && el) span.textContent = el.value;
};

window.soUpdateSliderVal = window.sfUpdateSliderVal;

window.sfPopulateDropdowns = function(optData) {
    const soulSel = document.getElementById('sf-active-soul-select');
    if (soulSel) soulSel.innerHTML = '<option value="">-- Base Configuration (No Preset) --</option>';

    const sortedSouls = [...(window.sfState.souls || [])].sort((a, b) =>
        String(a?.meta?.name || a?.meta?.id || '').localeCompare(String(b?.meta?.name || b?.meta?.id || ''), undefined, { sensitivity: 'base' })
    );
    window.sfState.sortedSouls = sortedSouls;

    sortedSouls.forEach(s => {
        if (soulSel) {
            const opt = document.createElement('option');
            opt.value = s.meta.id;
            opt.textContent = s.meta.name;
            soulSel.appendChild(opt);
        }
    });
    if (window.sfSyncSoulPickerUI) window.sfSyncSoulPickerUI();

    const populatePresetSel = (id, placeholder, mapObj) => {
        const el = document.getElementById(id);
        if (!el) return;
        el.innerHTML = `<option value="">${placeholder}</option>`;
        Object.keys(mapObj || {}).forEach(k => {
            const opt = document.createElement('option');
            opt.value = k;
            opt.textContent = k;
            el.appendChild(opt);
        });
    };

    populatePresetSel('sf-inference-preset-select', '-- No preset (Manual values / Default) --', window.sfState.inferencePresets);
    populatePresetSel('sf-xtts-preset-select', '-- No XTTS Preset --', window.sfState.xttsPresets);
    populatePresetSel('sf-fish-preset-select', '-- No Fish Preset --', window.sfState.fishSpeechPresets);
    populatePresetSel('sf-xtts-inference-preset-select', '-- No Inference Preset --', window.sfState.xttsInferencePresets);
    populatePresetSel('sf-fish-inference-preset-select', '-- No Inference Preset --', window.sfState.fishSpeechInferencePresets);
    populatePresetSel('sf-kokoro-preset-select', '-- No Kokoro Preset --', window.sfState.kokoroPresets);
    populatePresetSel('sf-kokoro-inference-preset-select', '-- No Inference Preset --', window.sfState.kokoroInferencePresets);
    populatePresetSel('sf-piper-preset-select', '-- No Piper Preset --', window.sfState.piperPresets);
    populatePresetSel('sf-piper-inference-preset-select', '-- No Inference Preset --', window.sfState.piperInferencePresets);

    if (optData && optData.ok) {
        const pSel = document.getElementById('sf-persona-select');
        if (pSel) {
            pSel.innerHTML = '';
            (optData.personas || []).forEach(p => {
                const opt = document.createElement('option');
                opt.value = p;
                opt.textContent = p.replace('.yaml', '');
                pSel.appendChild(opt);
            });
        }
        window.sfState.allModels = optData.models;
        window.sfUpdateModelsDropdown();
    }
};

window.sfUpdateModelsDropdown = function() {
    const bType = document.getElementById('sf-backend-select')?.value;
    const mSel = document.getElementById('sf-model-select');
    if (!mSel || !window.sfState.allModels) return;
    const prevModel = mSel.value;
    mSel.innerHTML = '';

    const filtered = window.sfState.allModels.filter(m => {
        if (!bType) return true;
        if (bType === 'cloud' && m.type === 'cloud') return true;
        if (bType === 'ollama' && m.type === 'local' && !m.id.includes('.gguf')) return true;
        if (bType === 'llama_cpp' && m.id.includes('.gguf')) return true;
        if (bType === 'kobold' && m.provider === 'kobold') return true;
        return false;
    });

    window.sfState.filteredModels = filtered;

    filtered.forEach(m => {
        const opt = document.createElement('option');
        opt.value = m.id;
        const d = window._sfBuildModelDisplay(m);
        opt.textContent = d.optionLabel;
        mSel.appendChild(opt);
    });

    if (prevModel && Array.from(mSel.options).some(o => o.value === prevModel)) {
        mSel.value = prevModel;
    }

    if (window.sfSyncModelUI) window.sfSyncModelUI();
};

window.sfUpdateTooltip = function(soul, explicitSoulId) {
    if (!soul) return;
    const sbGD = document.getElementById('sb-global-defaults');
    const sbGDLabel = document.getElementById('sb-global-defaults-label');
    const sbGDBtn = sbGD ? sbGD.closest('.status-pill') : null;
    const soulId = explicitSoulId !== undefined ? explicitSoulId : window.sfState.globalDefaultSoulId;

    if (sbGD && sbGDLabel) {
        const isPreset = !!soulId;
        const foundSoul = isPreset ? (window.sfState.souls || []).find(s => s.meta.id === soulId) : null;
        const presetDisplayName = (soul.meta && soul.meta.name)
            ? soul.meta.name
            : (foundSoul?.meta?.name || soulId || 'Preset');
        const isModified = !!(window.sfState && window.sfState.isDirty);

        const modelName = soul.model?.model_name || 'System Default';
        const backendName = soul.model?.backend_type || 'unknown';
        const rawSoulFile = soul.persona?.soul_file || window.sfSystemFallbacks?.persona || 'System Default';
        const cleanSoulFile = String(rawSoulFile).replace(/\.yaml$/i, '');

        const temp = soul.inference?.temperature ?? '?';
        const topP = soul.inference?.top_p ?? '?';
        const repPen = soul.inference?.repeat_penalty ?? '?';

        const backendMeta = window._sfResolveBackendMeta(backendName, modelName, soul.model);
        const metaRows = [
            { icon: 'fas fa-microchip', label: 'Model', value: modelName },
            { icon: backendMeta.iconClass, label: 'Backend', value: backendMeta.label },
            { icon: 'fas fa-masks-theater', label: 'Soul', value: cleanSoulFile },
            { icon: 'fas fa-gauge-high', label: 'Inference', value: `Temp ${temp} · Top P ${topP} · Rep ${repPen}` },
        ];

        const liveAud = window.HecosAudioStatus || {};
        const fbAud = window.sfSystemFallbacks || {};
        const rawTtsEngine = soul.voice?.tts_engine || '';
        const effTtsEngine = rawTtsEngine || (fbAud.tts_engine && fbAud.tts_engine !== 'unknown' ? fbAud.tts_engine : '') || liveAud.tts_engine || '';
        const effTtsVoice = rawTtsEngine
            ? (soul.voice?.tts_voice || '')
            : ((fbAud.tts_voice && fbAud.tts_voice !== 'unknown' ? fbAud.tts_voice : '') || liveAud.tts_voice || '');
        const effSttEngine = liveAud.stt_engine || fbAud.stt_engine || '';
        const effSttModel = liveAud.stt_model || fbAud.stt_model || '';
        const fishApiUrl = fbAud.fish_api_url || '';

        if (effTtsEngine) {
            let vDisp = String(effTtsVoice || 'Default');
            if (vDisp.includes('/') || vDisp.includes('\\')) {
                vDisp = vDisp.split(/[/\\]/).pop().replace(/\.(wav|onnx)$/i, '');
            }
            metaRows.push({
                icon: 'fas fa-microphone-lines',
                label: 'Voice',
                value: `${effTtsEngine} / ${vDisp}`
            });
        }

        const audioMeta = (window.HecosTooltip && typeof window.HecosTooltip.formatAudioBackendMeta === 'function')
            ? window.HecosTooltip.formatAudioBackendMeta({
                ttsEngine: effTtsEngine,
                ttsVoice: effTtsVoice,
                ttsMode: !rawTtsEngine ? (liveAud.tts_mode || '') : '',
                ttsModel: !rawTtsEngine ? (liveAud.tts_model || '') : '',
                sttEngine: effSttEngine,
                sttModel: effSttModel,
                sttMode: liveAud.stt_mode || '',
                fishApiUrl,
            })
            : null;
        if (audioMeta) {
            const audioRows = (window.HecosTooltip && typeof window.HecosTooltip.buildAudioMetaRows === 'function')
                ? window.HecosTooltip.buildAudioMetaRows(audioMeta)
                : (audioMeta.label ? [{ icon: audioMeta.iconClass || 'fas fa-wave-square', label: 'Audio Backend', value: audioMeta.label }] : []);
            audioRows.forEach((r) => metaRows.push(r));
        }

        let shortcutKey = 'F3';
        if (window.HKS_BINDINGS && typeof window.HKS_BINDINGS.get === 'function') {
            const raw = window.HKS_BINDINGS.get('ui.global_defaults');
            if (raw) shortcutKey = raw.toUpperCase();
        }

        const richTip = {
            title: isPreset ? presetDisplayName : 'Base Configuration',
            iconHtml: isPreset ? '<i class="fas fa-bolt"></i>' : '<i class="fas fa-sliders"></i>',
            badge: isModified ? 'Modified' : (isPreset ? 'Global Preset' : 'Default'),
            metaRows,
            footerText: 'Click to open Preset Manager',
            footerKbd: shortcutKey
        };

        const modSuffix = isModified ? ' ●' : '';

        if (isPreset) {
            sbGDLabel.innerHTML = '<i class="fas fa-bolt" style="color:var(--accent);"></i> Global Preset';
            sbGD.textContent = presetDisplayName + modSuffix;
        } else {
            sbGDLabel.innerHTML = '<i class="fas fa-sliders"></i> Preset Manager';
            sbGD.textContent = 'Configure' + modSuffix;
        }

        if (sbGDBtn) {
            if (window.HecosTooltip && typeof window.HecosTooltip.setRichTip === 'function') {
                window.HecosTooltip.setRichTip(sbGDBtn, richTip);
            } else {
                sbGDBtn.title = `${richTip.title} — Click to open Preset Manager [${shortcutKey}]`;
            }
        }

        // Keep sidebar Voice Output / TTS button tooltip immediately synchronized with active Global Preset
        if (typeof window.updateSidebarAudioTooltips === 'function' && effTtsEngine) {
            window.updateSidebarAudioTooltips({
                tts_engine: effTtsEngine,
                tts_voice: effTtsVoice,
                tts_mode: !rawTtsEngine ? (liveAud.tts_mode || '') : '',
                tts_model: !rawTtsEngine ? (liveAud.tts_model || '') : '',
                stt_engine: effSttEngine,
                stt_model: effSttModel,
                stt_mode: liveAud.stt_mode || '',
                fish_api_url: fishApiUrl,
            });
        }
    }
};
