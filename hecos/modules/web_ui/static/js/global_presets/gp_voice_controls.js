/* ⚡ PRESET MANAGER: gp_voice_controls.js — TTS Voices Dropdown, Inference/Voice Presets & Clone Lock State */

window.sfUpdateVoicesDropdown = async function() {
    const engine = document.getElementById('sf-tts-engine-select')?.value;
    const vSel = document.getElementById('sf-tts-voice-select');
    if (!vSel) return;
    vSel.innerHTML = '';
    if (!engine) return;

    try {
        const res = await fetch(`/api/audio/voices?engine=${engine}`);
        if (res.ok) {
            const voices = await res.json();
            const voiceMap = (!Array.isArray(voices) && voices[engine]) ? voices[engine] : voices;
            const keys = Array.isArray(voiceMap) ? voiceMap : Object.keys(voiceMap);
            keys.forEach(v => {
                const opt = document.createElement('option');
                opt.value = v;
                opt.textContent = (!Array.isArray(voiceMap) && voiceMap[v]) ? voiceMap[v] : v;
                vSel.appendChild(opt);
            });

            if (engine === 'kokoro') {
                const bSel = document.getElementById('sf-kokoro-blend-voice');
                if (bSel) {
                    const prevVal = bSel.value;
                    bSel.innerHTML = '<option value="">None (Pure Voice)</option>';
                    keys.forEach(v => {
                        const opt = document.createElement('option');
                        opt.value = v;
                        opt.textContent = (!Array.isArray(voiceMap) && voiceMap[v]) ? voiceMap[v] : v;
                        bSel.appendChild(opt);
                    });
                    bSel.value = prevVal;
                }
            }
        }
    } catch (e) {}
};

window.sfApplyInferencePreset = function(presetName) {
    if (!presetName || !window.sfState.inferencePresets[presetName]) {
        window.sfDirty();
        return;
    }
    const p = window.sfState.inferencePresets[presetName];
    const setVal = window._sfSetSliderVal;

    setVal('sf-temp', p.temperature);
    setVal('sf-topp', p.top_p);
    setVal('sf-reppen', p.repeat_penalty);
    setVal('sf-predict', p.num_predict);

    window.sfDirty();
};

window.sfApplyXttsPreset = function(presetName) {
    if (!presetName || !window.sfState.xttsPresets || !window.sfState.xttsPresets[presetName]) {
        document.getElementById('sf-xtts-speaker-wav').value = '';
        const xttsInfSel = document.getElementById('sf-xtts-inference-preset-select');
        if (xttsInfSel) xttsInfSel.value = '';
        window.sfUpdateCloneState();
        window.sfDirty();
        return;
    }
    const p = window.sfState.xttsPresets[presetName];
    const setVal = window._sfSetSliderVal;

    setVal('sf-xtts-temp', p.temperature);
    setVal('sf-xtts-speed', p.speed);
    setVal('sf-xtts-topk', p.top_k);
    setVal('sf-xtts-reppen', p.repetition_penalty);
    setVal('sf-xtts-topp', p.top_p);

    document.getElementById('sf-xtts-speaker-wav').value = p.speaker_wav || '';

    let matchedInf = '';
    if (window.sfState.xttsInferencePresets) {
        for (const [k, inf] of Object.entries(window.sfState.xttsInferencePresets)) {
            if (
                (!p.temperature || Math.abs(inf.temperature - p.temperature) < 0.01) &&
                (!p.speed || Math.abs(inf.speed - p.speed) < 0.01) &&
                (!p.top_k || inf.top_k === p.top_k) &&
                (!p.repetition_penalty || Math.abs(inf.repetition_penalty - p.repetition_penalty) < 0.01)
            ) {
                matchedInf = k;
                break;
            }
        }
    }
    const xttsInfSel = document.getElementById('sf-xtts-inference-preset-select');
    if (xttsInfSel) xttsInfSel.value = matchedInf;

    window.sfUpdateCloneState();
    window.sfDirty();
};

window.sfApplyXttsInferencePreset = function(presetName) {
    if (!presetName || !window.sfState.xttsInferencePresets[presetName]) return;
    const p = window.sfState.xttsInferencePresets[presetName];
    const setVal = window._sfSetSliderVal;

    setVal('sf-xtts-temp', p.temperature);
    setVal('sf-xtts-speed', p.speed);
    setVal('sf-xtts-topk', p.top_k);
    setVal('sf-xtts-reppen', p.repetition_penalty);
    setVal('sf-xtts-topp', p.top_p);
    setVal('sf-xtts-length-penalty', p.length_penalty);

    window.sfDirty();
};

window.sfApplyFishPreset = function(presetName) {
    if (!presetName || !window.sfState.fishSpeechPresets || !window.sfState.fishSpeechPresets[presetName]) {
        if (document.getElementById('sf-fish-speaker-wav')) document.getElementById('sf-fish-speaker-wav').value = '';
        if (document.getElementById('sf-fish-ref-text')) document.getElementById('sf-fish-ref-text').value = '';
        const fishInfSel = document.getElementById('sf-fish-inference-preset-select');
        if (fishInfSel) fishInfSel.value = '';
        window.sfUpdateCloneState();
        window.sfDirty();
        return;
    }
    const p = window.sfState.fishSpeechPresets[presetName];
    const setVal = window._sfSetSliderVal;
    if (document.getElementById('sf-fish-speaker-wav')) document.getElementById('sf-fish-speaker-wav').value = p.reference_audio || '';
    if (document.getElementById('sf-fish-ref-text')) document.getElementById('sf-fish-ref-text').value = p.reference_text || '';

    setVal('sf-fish-temp', p.temperature);
    setVal('sf-fish-topp', p.top_p);
    setVal('sf-fish-reppen', p.repetition_penalty);

    let matchedInf = p.inference_preset || '';
    if (!matchedInf && window.sfState.fishSpeechInferencePresets) {
        for (const [k, inf] of Object.entries(window.sfState.fishSpeechInferencePresets)) {
            if (
                (!p.temperature || Math.abs(inf.temperature - p.temperature) < 0.01) &&
                (!p.top_p || Math.abs(inf.top_p - p.top_p) < 0.01) &&
                (!p.repetition_penalty || Math.abs(inf.repetition_penalty - p.repetition_penalty) < 0.01)
            ) {
                matchedInf = k;
                break;
            }
        }
    }
    const fishInfSel = document.getElementById('sf-fish-inference-preset-select');
    if (fishInfSel) fishInfSel.value = matchedInf;

    window.sfUpdateCloneState();
    window.sfDirty();
};

window.sfApplyFishInferencePreset = function(presetName) {
    if (!presetName || !window.sfState.fishSpeechInferencePresets || !window.sfState.fishSpeechInferencePresets[presetName]) return;
    const p = window.sfState.fishSpeechInferencePresets[presetName];
    const setVal = window._sfSetSliderVal;

    setVal('sf-fish-temp', p.temperature);
    setVal('sf-fish-topp', p.top_p);
    setVal('sf-fish-reppen', p.repetition_penalty);
    setVal('sf-fish-chunk-length', p.chunk_length ?? 200);
    setVal('sf-fish-max-tokens', p.max_new_tokens ?? 1024);

    window.sfDirty();
};

window.sfApplyPiperPreset = function(presetName) {
    if (!presetName || !window.sfState.piperPresets || !window.sfState.piperPresets[presetName]) {
        const pInfSel = document.getElementById('sf-piper-inference-preset-select');
        if (pInfSel) pInfSel.value = '';
        if (window.sfUpdateCloneState) window.sfUpdateCloneState();
        window.sfDirty();
        return;
    }
    const p = window.sfState.piperPresets[presetName];
    const setVal = window._sfSetSliderVal;

    if (p.onnx_model) {
        const modelName = String(p.onnx_model).split(/[/\\]/).pop().replace(/\.onnx$/i, '');
        const vSel = document.getElementById('sf-tts-voice-select');
        if (vSel) vSel.dataset.prevRealVoice = modelName;
    }

    setVal('sf-piper-speed', p.speed ?? 1.0);
    setVal('sf-piper-silence', p.sentence_silence ?? 0.2);
    setVal('sf-piper-noise-scale', p.noise_scale ?? 0.67);
    setVal('sf-piper-noise-w', p.noise_w ?? 0.8);
    setVal('sf-piper-volume', p.volume ?? 1.0);

    let matchedInf = p.inference_preset || '';
    if (!matchedInf && window.sfState.piperInferencePresets) {
        for (const [k, inf] of Object.entries(window.sfState.piperInferencePresets)) {
            if (
                (!p.speed || Math.abs(inf.speed - p.speed) < 0.01) &&
                (p.noise_scale === undefined || Math.abs(inf.noise_scale - p.noise_scale) < 0.02) &&
                (p.noise_w === undefined || Math.abs(inf.noise_w - p.noise_w) < 0.02) &&
                (p.sentence_silence === undefined || Math.abs(inf.sentence_silence - p.sentence_silence) < 0.01)
            ) {
                matchedInf = k;
                break;
            }
        }
    }
    const pInfSel = document.getElementById('sf-piper-inference-preset-select');
    if (pInfSel) pInfSel.value = matchedInf;

    if (window.sfUpdateCloneState) window.sfUpdateCloneState();
    window.sfDirty();
};

window.sfApplyPiperInferencePreset = function(presetName) {
    if (!presetName || !window.sfState.piperInferencePresets || !window.sfState.piperInferencePresets[presetName]) return;
    const p = window.sfState.piperInferencePresets[presetName];
    const setVal = window._sfSetSliderVal;

    setVal('sf-piper-speed', p.speed);
    setVal('sf-piper-silence', p.sentence_silence);
    setVal('sf-piper-noise-scale', p.noise_scale);
    setVal('sf-piper-noise-w', p.noise_w);
    setVal('sf-piper-volume', p.volume);

    window.sfDirty();
};

window.sfUpdateCloneState = function() {
    const engine = document.getElementById('sf-tts-engine-select')?.value;
    const voiceSelect = document.getElementById('sf-tts-voice-select');
    if (!voiceSelect) return;

    let isCloneOrPreset = false;
    let titleDesc = '';
    let customOptionLabel = '-- Voice Clone Active --';
    let customOptionValue = 'CLONE';

    if (engine === 'xtts2') {
        const wavInput = document.getElementById('sf-xtts-speaker-wav');
        const presetSel = document.getElementById('sf-xtts-preset-select');
        if ((wavInput && wavInput.value.trim() !== '') || (presetSel && presetSel.value.trim() !== '')) {
            isCloneOrPreset = true;
            titleDesc = 'Using XTTS Preset / Voice Clone (.wav)';
            customOptionLabel = '-- Voice Clone Active --';
            customOptionValue = 'CLONE';
        }
    } else if (engine === 'fish_speech' || engine === 'fish') {
        const fishWav = document.getElementById('sf-fish-speaker-wav');
        const fishPresetSel = document.getElementById('sf-fish-preset-select');
        if ((fishPresetSel && fishPresetSel.value.trim() !== '') || (fishWav && fishWav.value.trim() !== '')) {
            isCloneOrPreset = true;
            titleDesc = 'Using Fish Speech Preset / Voice Clone (.wav)';
            customOptionLabel = '-- Voice Clone Active --';
            customOptionValue = 'CLONE';
        }
    } else if (engine === 'kokoro') {
        const kokoroPresetSel = document.getElementById('sf-kokoro-preset-select');
        const presetName = kokoroPresetSel ? kokoroPresetSel.value.trim() : '';
        if (presetName !== '') {
            isCloneOrPreset = true;
            const p = (window.sfState && window.sfState.kokoroPresets) ? window.sfState.kokoroPresets[presetName] : null;
            const hasBlend = p && p.blend_voice && p.blend_voice.trim() !== '';
            if (hasBlend) {
                const primary = p.voice || 'Primary';
                const blend = p.blend_voice;
                titleDesc = `Kokoro Preset '${presetName}' (Mixed Voice: ${primary} + ${blend})`;
                customOptionLabel = `-- Mixed Voice (${primary} + ${blend}) --`;
                customOptionValue = 'MIXED';
            } else {
                const vName = (p && p.voice) ? p.voice : 'Preset Voice';
                titleDesc = `Kokoro Preset '${presetName}' (Voice: ${vName})`;
                customOptionLabel = `-- Preset Voice (${vName}) --`;
                customOptionValue = 'KOKORO_PRESET';
            }
        }
    } else if (engine === 'piper') {
        const piperPresetSel = document.getElementById('sf-piper-preset-select');
        const presetName = piperPresetSel ? piperPresetSel.value.trim() : '';
        if (presetName !== '') {
            const p = (window.sfState && window.sfState.piperPresets) ? window.sfState.piperPresets[presetName] : null;
            const rawModel = (p && p.onnx_model) ? String(p.onnx_model).split(/[/\\]/).pop().replace(/\.onnx$/i, '') : '';
            if (rawModel) {
                isCloneOrPreset = true;
                titleDesc = `Piper Preset '${presetName}' (Model: ${rawModel})`;
                customOptionLabel = `-- Preset Model (${rawModel}) --`;
                customOptionValue = 'PIPER_PRESET';
            }
        }
    }

    if (isCloneOrPreset) {
        if (voiceSelect.value && !['CLONE', 'MIXED', 'KOKORO_PRESET', 'PIPER_PRESET'].includes(voiceSelect.value)) {
            voiceSelect.dataset.prevRealVoice = voiceSelect.value;
        }
        voiceSelect.disabled = true;
        voiceSelect.title = titleDesc;
        let opt = Array.from(voiceSelect.options).find(o => o.dataset?.virtual === 'true' || ['CLONE', 'MIXED', 'KOKORO_PRESET', 'PIPER_PRESET'].includes(o.value));
        if (!opt) {
            opt = document.createElement('option');
            opt.dataset.virtual = 'true';
            voiceSelect.appendChild(opt);
        }
        opt.value = customOptionValue;
        opt.textContent = customOptionLabel;
        voiceSelect.value = customOptionValue;
    } else {
        const wasVirtual = ['CLONE', 'MIXED', 'KOKORO_PRESET', 'PIPER_PRESET'].includes(voiceSelect.value);
        voiceSelect.disabled = false;
        voiceSelect.title = '';
        Array.from(voiceSelect.options).forEach(o => {
            if (o.dataset?.virtual === 'true' || o.value === 'CLONE' || o.value === 'MIXED' || o.value === 'KOKORO_PRESET' || o.value === 'PIPER_PRESET') {
                o.remove();
            }
        });
        if (wasVirtual) {
            const fallbackVoice = voiceSelect.dataset.prevRealVoice || window.sfSystemFallbacks?.tts_voice || '';
            if (fallbackVoice && Array.from(voiceSelect.options).some(o => o.value === fallbackVoice)) {
                voiceSelect.value = fallbackVoice;
            } else if (voiceSelect.options.length > 0) {
                voiceSelect.selectedIndex = 0;
            }
        }
    }
};
