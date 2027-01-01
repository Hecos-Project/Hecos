/* ⚡ PRESET MANAGER: gp_form_io.js — Form Hydration (Preset & Draft Overrides) and State Collection */

function _sfApplyCtxControl(rawVal, fallbackVal) {
    const ctxEl = document.getElementById('sf-ctx');
    if (!ctxEl) return;
    ctxEl.value = (rawVal !== undefined && rawVal !== null) ? rawVal : fallbackVal;
    const valEl = document.getElementById('sf-val-ctx');
    if (valEl) valEl.textContent = ctxEl.value == 0 ? 'Auto' : ctxEl.value;
}

function _sfApplyGpuControl(rawVal, fallbackVal) {
    const gpuEl = document.getElementById('sf-gpu');
    if (!gpuEl) return;
    gpuEl.value = (rawVal !== undefined && rawVal !== null) ? rawVal : fallbackVal;
    const valEl = document.getElementById('sf-val-gpu');
    if (!valEl) return;
    let txt = gpuEl.value;
    if (gpuEl.value == -2) txt = 'Auto';
    else if (gpuEl.value == -1) txt = 'Max (-1)';
    valEl.textContent = txt;
}

window.sfApplySoulToUI = async function(soul) {
    if (!soul) return;
    window._sfApplyingSoul = true; // suppress pill update during bulk-populate

    const fallbacks = window.sfSystemFallbacks || {};
    const setVal = window._sfSetSliderVal;

    // Persona
    const pSel = document.getElementById('sf-persona-select');
    const targetPersona = soul.persona?.soul_file || fallbacks.persona || '';
    if (pSel && targetPersona && targetPersona !== 'unknown') {
        let opt = Array.from(pSel.options).find(o => o.value === targetPersona || o.value === targetPersona + '.yaml');
        if (!opt) {
            opt = document.createElement('option');
            opt.value = targetPersona;
            opt.textContent = targetPersona.replace('.yaml', '');
            pSel.appendChild(opt);
        }
        pSel.value = opt.value;
    }

    document.getElementById('sf-use-global-direct').checked = soul.persona?.use_global_direct_instructions !== false;
    document.getElementById('sf-use-global-safety').checked = soul.persona?.use_global_safety_instructions !== false;
    document.getElementById('sf-custom-instructions').value = soul.persona?.custom_instructions || '';
    document.getElementById('sf-user-notes').value = soul.persona?.user_notes || '';
    document.getElementById('sf-send-notes-ai').checked = soul.persona?.send_notes_to_ai === true;

    // Payload & Tools Control
    const payloadTools = document.getElementById('sf-payload-tools');
    if (payloadTools) payloadTools.checked = soul.payload?.send_tools !== false;
    const payloadSlash = document.getElementById('sf-payload-slash');
    if (payloadSlash) payloadSlash.checked = soul.payload?.send_slash_commands !== false;
    const payloadSoul = document.getElementById('sf-payload-soul');
    if (payloadSoul) payloadSoul.checked = soul.payload?.send_personality !== false;
    const payloadMem = document.getElementById('sf-payload-memory');
    if (payloadMem) payloadMem.checked = soul.payload?.send_memory !== false;
    const payloadThinking = document.getElementById('sf-payload-thinking');
    if (payloadThinking) payloadThinking.checked = soul.payload?.include_thinking_in_history === true;
    const payloadEnableThinking = document.getElementById('sf-payload-enable-thinking');
    if (payloadEnableThinking) payloadEnableThinking.checked = soul.payload?.enable_thinking !== false;
    window.sfState.toolSelectionMode = (soul.payload?.tool_selection_mode === 'custom') ? 'custom' : 'all';
    window.sfState.selectedTools = Array.isArray(soul.payload?.selected_tools) ? [...soul.payload.selected_tools] : [];
    if (window.sfSyncToolsSelectorUI) window.sfSyncToolsSelectorUI();

    // Model
    document.getElementById('sf-backend-select').value = soul.model?.backend_type || fallbacks.backend || 'ollama';
    window.sfUpdateModelsDropdown();
    document.getElementById('sf-model-select').value = soul.model?.model_name || fallbacks.model || '';
    if (window.sfSyncModelUI) window.sfSyncModelUI();

    // Voice
    const currentEng = (soul.voice?.tts_engine && soul.voice.tts_engine !== 'unknown')
        ? soul.voice.tts_engine
        : ((fallbacks.tts_engine && fallbacks.tts_engine !== 'unknown') ? fallbacks.tts_engine : 'piper');
    document.getElementById('sf-tts-engine-select').value = currentEng;
    await window.sfUpdateVoicesDropdown();

    let targetVoice = soul.voice?.tts_voice || fallbacks.tts_voice || '';
    if (currentEng === 'fish_speech' || currentEng === 'fish') {
        const refAudio = soul.voice?.fish_reference_audio || soul.voice?.fish_speaker_wav;
        if (refAudio) {
            targetVoice = refAudio.split(/[/\\]/).pop();
        }
    }
    const voiceSel = document.getElementById('sf-tts-voice-select');
    if (voiceSel) {
        if (targetVoice && targetVoice !== 'unknown') {
            const match = Array.from(voiceSel.options).find(o => o.value === targetVoice || o.value.split(/[/\\]/).pop() === targetVoice);
            voiceSel.value = match ? match.value : targetVoice;
        } else if (voiceSel.options.length > 0) {
            voiceSel.selectedIndex = 0;
        }
    }

    // Inference
    document.getElementById('sf-inference-preset-select').value = soul.inference?.preset_name || '';
    setVal('sf-temp', soul.inference?.temperature ?? 0.7);
    setVal('sf-topp', soul.inference?.top_p ?? 0.9);
    setVal('sf-reppen', soul.inference?.repeat_penalty ?? 1.1);
    setVal('sf-predict', soul.inference?.num_predict ?? 1024);
    _sfApplyCtxControl(soul.inference?.num_ctx, 0);
    _sfApplyGpuControl(soul.inference?.n_gpu_layers, -2);

    // XTTS
    document.getElementById('sf-xtts-preset-select').value = soul.voice?.xtts_preset || '';
    const xttsInfSel = document.getElementById('sf-xtts-inference-preset-select');
    if (xttsInfSel) xttsInfSel.value = soul.voice?.xtts_inference_preset || '';
    document.getElementById('sf-xtts-speaker-wav').value = soul.voice?.xtts_speaker_wav || '';
    setVal('sf-xtts-temp', soul.voice?.xtts_temperature ?? 0.75);
    setVal('sf-xtts-speed', soul.voice?.xtts_speed ?? 1.0);
    setVal('sf-xtts-topk', soul.voice?.xtts_top_k ?? 50);
    setVal('sf-xtts-reppen', soul.voice?.xtts_repetition_penalty ?? 5.0);
    setVal('sf-xtts-topp', soul.voice?.xtts_topp ?? 0.85);
    setVal('sf-xtts-length-penalty', soul.voice?.xtts_length_penalty ?? 1.0);

    // Fish Speech
    const sfFishPresetSel = document.getElementById('sf-fish-preset-select');
    if (sfFishPresetSel) sfFishPresetSel.value = soul.voice?.fish_preset || '';
    const sfFishInfSel = document.getElementById('sf-fish-inference-preset-select');
    if (sfFishInfSel) sfFishInfSel.value = soul.voice?.fish_inference_preset || '';
    if (document.getElementById('sf-fish-speaker-wav')) document.getElementById('sf-fish-speaker-wav').value = soul.voice?.fish_reference_audio || soul.voice?.fish_speaker_wav || '';
    if (document.getElementById('sf-fish-ref-text')) document.getElementById('sf-fish-ref-text').value = soul.voice?.fish_reference_text || '';
    setVal('sf-fish-temp', soul.voice?.fish_temperature ?? 0.7);
    setVal('sf-fish-topp', soul.voice?.fish_top_p ?? 0.7);
    setVal('sf-fish-reppen', soul.voice?.fish_repetition_penalty ?? 1.2);
    setVal('sf-fish-chunk-length', soul.voice?.fish_chunk_length ?? 200);
    setVal('sf-fish-max-tokens', soul.voice?.fish_max_new_tokens ?? 1024);

    // Kokoro
    const sfKokoroPresetSel = document.getElementById('sf-kokoro-preset-select');
    if (sfKokoroPresetSel) {
        const kp = soul.voice?.kokoro_preset || '';
        sfKokoroPresetSel.value = (kp && Array.from(sfKokoroPresetSel.options).some(o => o.value === kp)) ? kp : '';
    }
    const sfKokoroInfSel = document.getElementById('sf-kokoro-inference-preset-select');
    if (sfKokoroInfSel) sfKokoroInfSel.value = soul.voice?.kokoro_inference_preset || '';
    const sfKokoroBlendSel = document.getElementById('sf-kokoro-blend-voice');
    if (sfKokoroBlendSel) sfKokoroBlendSel.value = soul.voice?.kokoro_blend_voice || '';
    setVal('sf-kokoro-speed', soul.voice?.kokoro_speed ?? 1.0);
    setVal('sf-kokoro-silence', soul.voice?.kokoro_silence ?? 0.0);
    setVal('sf-kokoro-alpha', soul.voice?.kokoro_alpha ?? 1.0);
    setVal('sf-kokoro-beta', soul.voice?.kokoro_beta ?? 1.0);
    setVal('sf-kokoro-volume', soul.voice?.kokoro_volume ?? 1.0);

    // Piper
    const sfPiperPresetSel = document.getElementById('sf-piper-preset-select');
    if (sfPiperPresetSel) {
        const pp = soul.voice?.piper_preset || '';
        sfPiperPresetSel.value = (pp && Array.from(sfPiperPresetSel.options).some(o => o.value === pp)) ? pp : '';
    }
    const sfPiperInfSel = document.getElementById('sf-piper-inference-preset-select');
    if (sfPiperInfSel) sfPiperInfSel.value = soul.voice?.piper_inference_preset || '';
    setVal('sf-piper-speed', soul.voice?.piper_speed ?? 1.0);
    setVal('sf-piper-silence', soul.voice?.piper_sentence_silence ?? 0.2);
    setVal('sf-piper-noise-scale', soul.voice?.piper_noise_scale ?? 0.67);
    setVal('sf-piper-noise-w', soul.voice?.piper_noise_w ?? 0.8);
    setVal('sf-piper-volume', soul.voice?.piper_volume ?? 1.0);

    window._sfApplyingSoul = false;
    window.sfRefreshUIVisibilityAndSummaries();
};

window.sfApplySessionOverridesToUI = async function(cfg) {
    if (!cfg) return;
    const setVal = window._sfSetSliderVal;

    const pFile = cfg.persona?.soul_file || cfg.ai?.active_personality;
    if (pFile) {
        const pSel = document.getElementById('sf-persona-select');
        if (pSel) pSel.value = pFile;
    }

    const pObj = cfg.persona || {};
    if (pObj.use_global_direct_instructions !== undefined) {
        document.getElementById('sf-use-global-direct').checked = pObj.use_global_direct_instructions !== false;
    }
    if (pObj.use_global_safety_instructions !== undefined) {
        document.getElementById('sf-use-global-safety').checked = pObj.use_global_safety_instructions !== false;
    }
    if (pObj.custom_instructions !== undefined && pObj.custom_instructions !== null) {
        document.getElementById('sf-custom-instructions').value = pObj.custom_instructions;
    }
    if (pObj.user_notes !== undefined && pObj.user_notes !== null) {
        document.getElementById('sf-user-notes').value = pObj.user_notes;
    }
    if (pObj.send_notes_to_ai !== undefined && pObj.send_notes_to_ai !== null) {
        document.getElementById('sf-send-notes-ai').checked = pObj.send_notes_to_ai === true;
    }

    // Payload Control (check both payload_control and payload)
    const pCtrl = Object.assign({}, cfg.payload || {}, cfg.payload_control || {});
    if (pCtrl.send_tools !== undefined) document.getElementById('sf-payload-tools').checked = pCtrl.send_tools !== false;
    if (pCtrl.send_slash_commands !== undefined) {
        const elSl = document.getElementById('sf-payload-slash');
        if (elSl) elSl.checked = pCtrl.send_slash_commands !== false;
    }
    if (pCtrl.send_personality !== undefined) document.getElementById('sf-payload-soul').checked = pCtrl.send_personality !== false;
    if (pCtrl.send_memory !== undefined) document.getElementById('sf-payload-memory').checked = pCtrl.send_memory !== false;
    if (pCtrl.include_thinking_in_history !== undefined) document.getElementById('sf-payload-thinking').checked = pCtrl.include_thinking_in_history === true;
    if (pCtrl.enable_thinking !== undefined) {
        const elTh = document.getElementById('sf-payload-enable-thinking');
        if (elTh) elTh.checked = pCtrl.enable_thinking !== false;
    }
    if (pCtrl.tool_selection_mode !== undefined) {
        window.sfState.toolSelectionMode = (pCtrl.tool_selection_mode === 'custom') ? 'custom' : 'all';
    }
    if (pCtrl.selected_tools !== undefined) {
        window.sfState.selectedTools = Array.isArray(pCtrl.selected_tools) ? [...pCtrl.selected_tools] : [];
    }
    if (window.sfSyncToolsSelectorUI) window.sfSyncToolsSelectorUI();

    // Model / Backend
    const bType = cfg.model?.backend_type || cfg.backend?.type;
    if (bType) {
        document.getElementById('sf-backend-select').value = bType;
        window.sfUpdateModelsDropdown();
        const mName = cfg.model?.model_name || cfg.backend?.[bType]?.model;
        if (mName) document.getElementById('sf-model-select').value = mName;
        if (window.sfSyncModelUI) window.sfSyncModelUI();
    }

    // TTS Engine & Voice
    const ttsEng = cfg.voice?.tts_engine || cfg.ai?.tts_engine;
    if (ttsEng) {
        document.getElementById('sf-tts-engine-select').value = ttsEng;
        await window.sfUpdateVoicesDropdown();
    }
    const ttsV = cfg.voice?.tts_voice || cfg.ai?.tts_voice;
    if (ttsV) {
        const voiceSel = document.getElementById('sf-tts-voice-select');
        if (voiceSel) {
            const match = Array.from(voiceSel.options).find(o => o.value === ttsV || o.value.split(/[/\\]/).pop() === ttsV);
            voiceSel.value = match ? match.value : ttsV;
        }
    }

    // Inference
    if (cfg.inference) {
        if (cfg.inference.preset_name !== undefined) document.getElementById('sf-inference-preset-select').value = cfg.inference.preset_name || '';
        setVal('sf-temp', cfg.inference.temperature);
        setVal('sf-topp', cfg.inference.top_p);
        setVal('sf-reppen', cfg.inference.repeat_penalty);
        setVal('sf-predict', cfg.inference.num_predict);
        if (cfg.inference.num_ctx !== undefined) _sfApplyCtxControl(cfg.inference.num_ctx || 0, 0);
        if (cfg.inference.n_gpu_layers !== undefined) _sfApplyGpuControl(cfg.inference.n_gpu_layers, -2);
    }

    // Voice fine parameters
    if (cfg.voice) {
        if (cfg.voice.xtts_preset !== undefined) document.getElementById('sf-xtts-preset-select').value = cfg.voice.xtts_preset || '';
        if (cfg.voice.xtts_inference_preset !== undefined) document.getElementById('sf-xtts-inference-preset-select').value = cfg.voice.xtts_inference_preset || '';
        if (cfg.voice.xtts_speaker_wav !== undefined) document.getElementById('sf-xtts-speaker-wav').value = cfg.voice.xtts_speaker_wav || '';
        setVal('sf-xtts-temp', cfg.voice.xtts_temperature);
        setVal('sf-xtts-speed', cfg.voice.xtts_speed);
        setVal('sf-xtts-topk', cfg.voice.xtts_top_k);
        setVal('sf-xtts-reppen', cfg.voice.xtts_repetition_penalty);
        setVal('sf-xtts-topp', cfg.voice.xtts_top_p);
        setVal('sf-xtts-length-penalty', cfg.voice.xtts_length_penalty);

        if (cfg.voice.fish_preset !== undefined) document.getElementById('sf-fish-preset-select').value = cfg.voice.fish_preset || '';
        if (cfg.voice.fish_inference_preset !== undefined) document.getElementById('sf-fish-inference-preset-select').value = cfg.voice.fish_inference_preset || '';
        if (cfg.voice.fish_reference_audio || cfg.voice.fish_speaker_wav) {
            document.getElementById('sf-fish-speaker-wav').value = cfg.voice.fish_reference_audio || cfg.voice.fish_speaker_wav;
        }
        if (cfg.voice.fish_reference_text !== undefined) document.getElementById('sf-fish-ref-text').value = cfg.voice.fish_reference_text || '';
        setVal('sf-fish-temp', cfg.voice.fish_temperature);
        setVal('sf-fish-topp', cfg.voice.fish_top_p);
        setVal('sf-fish-reppen', cfg.voice.fish_repetition_penalty);
        setVal('sf-fish-chunk-length', cfg.voice.fish_chunk_length);
        setVal('sf-fish-max-tokens', cfg.voice.fish_max_new_tokens);

        if (cfg.voice.kokoro_preset !== undefined) document.getElementById('sf-kokoro-preset-select').value = cfg.voice.kokoro_preset || '';
        if (cfg.voice.kokoro_inference_preset !== undefined) document.getElementById('sf-kokoro-inference-preset-select').value = cfg.voice.kokoro_inference_preset || '';
        if (cfg.voice.kokoro_blend_voice !== undefined) document.getElementById('sf-kokoro-blend-voice').value = cfg.voice.kokoro_blend_voice || '';
        setVal('sf-kokoro-speed', cfg.voice.kokoro_speed);
        setVal('sf-kokoro-silence', cfg.voice.kokoro_silence);
        setVal('sf-kokoro-alpha', cfg.voice.kokoro_alpha);
        setVal('sf-kokoro-beta', cfg.voice.kokoro_beta);
        setVal('sf-kokoro-volume', cfg.voice.kokoro_volume);

        const sfPiperPresetSel = document.getElementById('sf-piper-preset-select');
        if (sfPiperPresetSel && cfg.voice.piper_preset !== undefined) sfPiperPresetSel.value = cfg.voice.piper_preset || '';
        const sfPiperInfSel = document.getElementById('sf-piper-inference-preset-select');
        if (sfPiperInfSel && cfg.voice.piper_inference_preset !== undefined) sfPiperInfSel.value = cfg.voice.piper_inference_preset || '';
        setVal('sf-piper-speed', cfg.voice.piper_speed);
        setVal('sf-piper-silence', cfg.voice.piper_sentence_silence);
        setVal('sf-piper-noise-scale', cfg.voice.piper_noise_scale);
        setVal('sf-piper-noise-w', cfg.voice.piper_noise_w);
        setVal('sf-piper-volume', cfg.voice.piper_volume);
    }
};

window.sfCollectUIState = function() {
    const getVal = (id) => { const el = document.getElementById(id); return el ? (el.value === '' ? null : el.value) : null; };
    const getNum = (id) => { const el = document.getElementById(id); return (el && el.value !== '') ? parseFloat(el.value) : null; };
    const getCheck = (id) => { const el = document.getElementById(id); return el ? el.checked : false; };

    const resolvedVoice = (() => {
        const eng = getVal('sf-tts-engine-select');
        const rawVoice = getVal('sf-tts-voice-select');
        const cleanVoice = (rawVoice === 'CLONE' || rawVoice === 'MIXED' || rawVoice === 'KOKORO_PRESET' || rawVoice === 'PIPER_PRESET') ? '' : rawVoice;
        if (eng === 'fish_speech' || eng === 'fish') {
            return getVal('sf-fish-speaker-wav') || cleanVoice || 'default';
        }
        if (eng === 'xtts2' && getVal('sf-xtts-speaker-wav')) {
            return getVal('sf-xtts-speaker-wav');
        }
        if (eng === 'kokoro') {
            const pName = getVal('sf-kokoro-preset-select');
            if (pName && window.sfState?.kokoroPresets?.[pName]) {
                const p = window.sfState.kokoroPresets[pName];
                return p.voice || cleanVoice;
            }
        }
        if (eng === 'piper') {
            const pName = getVal('sf-piper-preset-select');
            if (pName && window.sfState?.piperPresets?.[pName]?.onnx_model) {
                return String(window.sfState.piperPresets[pName].onnx_model).split(/[/\\]/).pop().replace(/\.onnx$/i, '');
            }
        }
        return cleanVoice;
    })();

    const bType = getVal('sf-backend-select');
    const mName = getVal('sf-model-select');
    const payloadObj = {
        send_tools: getCheck('sf-payload-tools'),
        send_slash_commands: getCheck('sf-payload-slash'),
        send_personality: getCheck('sf-payload-soul'),
        send_memory: getCheck('sf-payload-memory'),
        include_thinking_in_history: getCheck('sf-payload-thinking'),
        enable_thinking: getCheck('sf-payload-enable-thinking'),
        tool_selection_mode: (window.sfState?.toolSelectionMode === 'custom') ? 'custom' : 'all',
        selected_tools: Array.isArray(window.sfState?.selectedTools) ? [...window.sfState.selectedTools] : []
    };

    const backendObj = bType ? { type: bType, [bType]: { model: mName } } : {};

    return {
        active_global_preset: window.sfState ? window.sfState.activeSoulId : null,
        ai: {
            tts_engine: getVal('sf-tts-engine-select'),
            tts_voice: resolvedVoice,
            active_personality: getVal('sf-persona-select')
        },
        backend: backendObj,
        payload_control: Object.assign({}, payloadObj),
        persona: {
            soul_file: getVal('sf-persona-select'),
            use_global_direct_instructions: getCheck('sf-use-global-direct'),
            use_global_safety_instructions: getCheck('sf-use-global-safety'),
            custom_instructions: getVal('sf-custom-instructions'),
            user_notes: getVal('sf-user-notes'),
            send_notes_to_ai: getCheck('sf-send-notes-ai')
        },
        model: { backend_type: bType, model_name: mName },
        payload: payloadObj,
        inference: {
            preset_name: getVal('sf-inference-preset-select'),
            temperature: getNum('sf-temp'),
            top_p: getNum('sf-topp'),
            repeat_penalty: getNum('sf-reppen'),
            num_predict: parseInt(getNum('sf-predict')),
            num_ctx: getNum('sf-ctx') === 0 ? null : parseInt(getNum('sf-ctx')),
            n_gpu_layers: getNum('sf-gpu') === -2 ? null : parseInt(getNum('sf-gpu'))
        },
        voice: {
            tts_engine: getVal('sf-tts-engine-select'),
            tts_voice: resolvedVoice,
            xtts_preset: getVal('sf-xtts-preset-select'),
            xtts_inference_preset: getVal('sf-xtts-inference-preset-select'),
            xtts_speaker_wav: getVal('sf-xtts-speaker-wav'),
            xtts_temperature: getNum('sf-xtts-temp'),
            xtts_speed: getNum('sf-xtts-speed'),
            xtts_top_k: parseInt(getNum('sf-xtts-topk')),
            xtts_repetition_penalty: getNum('sf-xtts-reppen'),
            xtts_top_p: getNum('sf-xtts-topp'),
            xtts_length_penalty: getNum('sf-xtts-length-penalty'),
            fish_preset: getVal('sf-fish-preset-select'),
            fish_inference_preset: getVal('sf-fish-inference-preset-select'),
            fish_reference_audio: getVal('sf-fish-speaker-wav'),
            fish_reference_text: getVal('sf-fish-ref-text'),
            fish_temperature: getNum('sf-fish-temp'),
            fish_top_p: getNum('sf-fish-topp'),
            fish_repetition_penalty: getNum('sf-fish-reppen'),
            fish_chunk_length: getNum('sf-fish-chunk-length'),
            fish_max_new_tokens: getNum('sf-fish-max-tokens'),
            kokoro_preset: getVal('sf-kokoro-preset-select'),
            kokoro_inference_preset: getVal('sf-kokoro-inference-preset-select'),
            kokoro_blend_voice: (() => {
                const pName = getVal('sf-kokoro-preset-select');
                if (pName && window.sfState?.kokoroPresets?.[pName]) {
                    return window.sfState.kokoroPresets[pName].blend_voice || '';
                }
                return getVal('sf-kokoro-blend-voice') || '';
            })(),
            kokoro_speed: getNum('sf-kokoro-speed'),
            kokoro_silence: getNum('sf-kokoro-silence'),
            kokoro_alpha: getNum('sf-kokoro-alpha'),
            kokoro_beta: getNum('sf-kokoro-beta'),
            kokoro_volume: getNum('sf-kokoro-volume'),
            piper_preset: getVal('sf-piper-preset-select'),
            piper_inference_preset: getVal('sf-piper-inference-preset-select'),
            piper_speed: getNum('sf-piper-speed'),
            piper_sentence_silence: getNum('sf-piper-silence'),
            piper_noise_scale: getNum('sf-piper-noise-scale'),
            piper_noise_w: getNum('sf-piper-noise-w'),
            piper_volume: getNum('sf-piper-volume')
        }
    };
};

window.soCollectUIState = window.sfCollectUIState;
