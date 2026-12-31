/**
 * Hecos WebUI - Audio Configuration Logic
 * Handles STT/TTS settings, device scanning and testing.
 */

function populateAudioUI() {
    const v = (window.audioConfig && typeof window.audioConfig === 'object')
        ? window.audioConfig
        : ((typeof audioConfig !== 'undefined' && audioConfig) ? audioConfig : {});
    setCheck('v-piper-autostart', v.piper_autostart !== undefined ? v.piper_autostart : true);
    setVal('v-piper', v.piper_path || '');
    const curOnnx = (v.onnx_model || '').split('\\').pop().split('/').pop();
    populateSelect('v-onnx-model', sysOptions.piper_voices || [], curOnnx, true);
    setVal('v-speed', v.speed ?? 1.2);
    setVal('v-speed-range', v.speed ?? 1.2);
    setVal('v-noise', v.noise_scale ?? 0.817);
    setVal('v-noise-range', v.noise_scale ?? 0.817);
    setVal('v-noisew', v.noise_w ?? 0.9);
    setVal('v-noisew-range', v.noise_w ?? 0.9);
    setVal('v-silence', v.sentence_silence ?? 0.1);
    setVal('v-silence-range', v.sentence_silence ?? 0.1);
    setVal('v-volume', v.volume ?? 1.0);
    setVal('v-volume-range', v.volume ?? 1.0);
    setVal('v-timeout', v.piper_timeout ?? 180);
    setVal('v-timeout-range', v.piper_timeout ?? 180);
    setVal('v-tts-history-max', v.tts_history_max_files ?? 100);
    setVal('v-active-engine', v.active_engine ?? 'piper');
    // Kokoro
    setCheck('v-kokoro-autostart', (v.kokoro && v.kokoro.autostart !== undefined) ? v.kokoro.autostart : true);
    setVal('v-kokoro-speed', (v.kokoro && v.kokoro.speed) ? v.kokoro.speed : 1.0);
    setVal('v-kokoro-speed-range', (v.kokoro && v.kokoro.speed) ? v.kokoro.speed : 1.0);

    const curKokoroVoice = (v.kokoro && v.kokoro.voice) ? v.kokoro.voice : 'af_heart';
    const vKokoroSel = document.getElementById('v-kokoro-voice');
    if (vKokoroSel) {
        let hasOpt = Array.from(vKokoroSel.options).some(o => o.value === curKokoroVoice);
        if (!hasOpt && curKokoroVoice) {
            const opt = document.createElement('option');
            opt.value = curKokoroVoice;
            opt.textContent = `🎭 ${curKokoroVoice} (Custom Cloned)`;
            vKokoroSel.appendChild(opt);
        }
        vKokoroSel.value = curKokoroVoice;
    }

    setVal('v-kokoro-lang', (v.kokoro && v.kokoro.lang_code) ? v.kokoro.lang_code : 'auto');

    const curBlendVoice = (v.kokoro && v.kokoro.blend_voice) ? v.kokoro.blend_voice : '';
    const vBlendSel = document.getElementById('v-kokoro-blend-voice');
    if (vBlendSel) {
        if (curBlendVoice) {
            let hasOpt = Array.from(vBlendSel.options).some(o => o.value === curBlendVoice);
            if (!hasOpt) {
                const opt = document.createElement('option');
                opt.value = curBlendVoice;
                opt.textContent = `🎭 ${curBlendVoice} (Custom Cloned)`;
                vBlendSel.appendChild(opt);
            }
        }
        vBlendSel.value = curBlendVoice;
    }

    setVal('v-kokoro-alpha', (v.kokoro && v.kokoro.alpha !== undefined) ? v.kokoro.alpha : 1.0);
    setVal('v-kokoro-alpha-range', (v.kokoro && v.kokoro.alpha !== undefined) ? v.kokoro.alpha : 1.0);
    setVal('v-kokoro-beta', (v.kokoro && v.kokoro.beta !== undefined) ? v.kokoro.beta : 1.0);
    setVal('v-kokoro-beta-range', (v.kokoro && v.kokoro.beta !== undefined) ? v.kokoro.beta : 1.0);
    setVal('v-kokoro-silence', (v.kokoro && v.kokoro.sentence_silence !== undefined) ? v.kokoro.sentence_silence : 0.0);
    setVal('v-kokoro-silence-range', (v.kokoro && v.kokoro.sentence_silence !== undefined) ? v.kokoro.sentence_silence : 0.0);
    setVal('v-kokoro-model', (v.kokoro && v.kokoro.model_path) ? v.kokoro.model_path : '');
    setVal('v-kokoro-volume', (v.kokoro && v.kokoro.volume !== undefined) ? v.kokoro.volume : 1.0);
    setVal('v-kokoro-volume-range', (v.kokoro && v.kokoro.volume !== undefined) ? v.kokoro.volume : 1.0);
    setCheck('v-kokoro-normalize', (v.kokoro && v.kokoro.normalize !== undefined) ? v.kokoro.normalize : true);
    const kokoroAlphaLbl = document.getElementById('kokoro-alpha-label');
    if (kokoroAlphaLbl) kokoroAlphaLbl.textContent = parseFloat((v.kokoro && v.kokoro.alpha !== undefined) ? v.kokoro.alpha : 1.0).toFixed(2);
    const kokoroBetaLbl = document.getElementById('kokoro-beta-label');
    if (kokoroBetaLbl) kokoroBetaLbl.textContent = parseFloat((v.kokoro && v.kokoro.beta !== undefined) ? v.kokoro.beta : 1.0).toFixed(2);
    if (typeof window.syncKokoroBlendVoiceOptions === 'function') window.syncKokoroBlendVoiceOptions();
    if (typeof window.onKokoroBlendVoiceChange === 'function') window.onKokoroBlendVoiceChange();
    if (typeof window.loadKokoroInstalledClones === 'function') window.loadKokoroInstalledClones();
    // XTTS
    setCheck('v-xtts-autostart', (v.xtts && v.xtts.autostart !== undefined) ? v.xtts.autostart : true);
    setVal('v-xtts-speed', (v.xtts && v.xtts.speed) ? v.xtts.speed : 1.0);
    setVal('v-xtts-lang', (v.xtts && v.xtts.language) ? v.xtts.language : 'it');
    setVal('v-xtts-speaker', (v.xtts && v.xtts.speaker) ? v.xtts.speaker : 'Claribel Dervla');
    setVal('v-xtts-gpu', (v.xtts && v.xtts.gpu_acceleration) ? v.xtts.gpu_acceleration : 'auto');
    setCheck('v-xtts-chunk', (v.xtts && v.xtts.chunk_sentences !== undefined) ? v.xtts.chunk_sentences : true);
    setVal('v-xtts-speaker-wav', (v.xtts && v.xtts.speaker_wav) ? v.xtts.speaker_wav : '');
    setVal('v-xtts-temperature', (v.xtts && v.xtts.temperature !== undefined) ? v.xtts.temperature : 0.75);
    setVal('v-xtts-repetition_penalty', (v.xtts && v.xtts.repetition_penalty !== undefined) ? v.xtts.repetition_penalty : 5.0);
    setVal('v-xtts-topk', (v.xtts && v.xtts.top_k !== undefined) ? v.xtts.top_k : 50);
    setVal('v-xtts-topp', (v.xtts && v.xtts.top_p !== undefined) ? v.xtts.top_p : 0.85);
    setVal('v-xtts-length-penalty', (v.xtts && v.xtts.length_penalty !== undefined) ? v.xtts.length_penalty : 1.0);

    // Fish Speech
    setCheck('v-fish-autostart', (v.fish_speech && v.fish_speech.autostart !== undefined) ? v.fish_speech.autostart : true);
    const rawFishUrl = (v.fish_speech && v.fish_speech.api_url) ? v.fish_speech.api_url : 'http://127.0.0.1:18480/v1/tts';
    const normFishUrl = (rawFishUrl === 'http://127.0.0.1:8080/v1/tts' || rawFishUrl === 'http://localhost:8080/v1/tts')
        ? 'http://127.0.0.1:18480/v1/tts'
        : rawFishUrl;
    setVal('v-fish-api-url', normFishUrl);
    setVal('v-fish-api-key', (v.fish_speech && v.fish_speech.api_key) ? v.fish_speech.api_key : '');
    setVal('v-fish-speaker-wav', (v.fish_speech && v.fish_speech.reference_audio) ? v.fish_speech.reference_audio : '');
    setVal('v-fish-reference-id', (v.fish_speech && v.fish_speech.reference_id) ? v.fish_speech.reference_id : '');
    setVal('v-fish-reference-text', (v.fish_speech && v.fish_speech.reference_text) ? v.fish_speech.reference_text : '');
    setVal('v-fish-temperature', (v.fish_speech && v.fish_speech.temperature !== undefined) ? v.fish_speech.temperature : 0.7);
    setVal('v-fish-temperature-range', (v.fish_speech && v.fish_speech.temperature !== undefined) ? v.fish_speech.temperature : 0.7);
    setVal('v-fish-topp', (v.fish_speech && v.fish_speech.top_p !== undefined) ? v.fish_speech.top_p : 0.7);
    setVal('v-fish-topp-range', (v.fish_speech && v.fish_speech.top_p !== undefined) ? v.fish_speech.top_p : 0.7);
    setVal('v-fish-repetition', (v.fish_speech && v.fish_speech.repetition_penalty !== undefined) ? v.fish_speech.repetition_penalty : 1.2);
    setVal('v-fish-repetition-range', (v.fish_speech && v.fish_speech.repetition_penalty !== undefined) ? v.fish_speech.repetition_penalty : 1.2);
    setVal('v-fish-chunk-length', (v.fish_speech && v.fish_speech.chunk_length !== undefined) ? v.fish_speech.chunk_length : 200);
    setVal('v-fish-chunk-length-range', (v.fish_speech && v.fish_speech.chunk_length !== undefined) ? v.fish_speech.chunk_length : 200);
    setVal('v-fish-max-tokens', (v.fish_speech && v.fish_speech.max_new_tokens !== undefined) ? v.fish_speech.max_new_tokens : 1024);
    setVal('v-fish-max-tokens-range', (v.fish_speech && v.fish_speech.max_new_tokens !== undefined) ? v.fish_speech.max_new_tokens : 1024);
    setVal('v-fish-seed', (v.fish_speech && v.fish_speech.seed !== undefined) ? v.fish_speech.seed : 0);
    setCheck('v-fish-normalize', (v.fish_speech && v.fish_speech.normalize !== undefined) ? v.fish_speech.normalize : true);
    setCheck('v-fish-memory-cache', (v.fish_speech && v.fish_speech.use_memory_cache !== undefined) ? v.fish_speech.use_memory_cache : true);
    setCheck('v-fish-chunk', (v.fish_speech && v.fish_speech.chunk_sentences !== undefined) ? v.fish_speech.chunk_sentences : true);
    setVal('v-fish-volume', (v.fish_speech && v.fish_speech.volume !== undefined) ? v.fish_speech.volume : 1.0);
    setVal('v-fish-volume-range', (v.fish_speech && v.fish_speech.volume !== undefined) ? v.fish_speech.volume : 1.0);

    // Update value displays
    const spVal = document.getElementById('v-xtts-speed-val'); if (spVal) spVal.textContent = getV('v-xtts-speed');
    const tpVal = document.getElementById('v-xtts-temperature-val'); if (tpVal) tpVal.textContent = getV('v-xtts-temperature');
    const rpVal = document.getElementById('v-xtts-repetition-val'); if (rpVal) rpVal.textContent = getV('v-xtts-repetition_penalty');
    const tkVal = document.getElementById('v-xtts-topk-val'); if (tkVal) tkVal.textContent = getV('v-xtts-topk');
    const tppVal = document.getElementById('v-xtts-topp-val'); if (tppVal) tppVal.textContent = getV('v-xtts-topp');
    const lpVal = document.getElementById('v-xtts-length-penalty-val'); if (lpVal) lpVal.textContent = getV('v-xtts-length-penalty');

    // Populate XTTS Presets
    const presetSel = document.getElementById('v-xtts-preset');
    if (presetSel) {
        presetSel.innerHTML = '<option value="default">Default (Built-in)</option>';
        if (v.xtts_presets) {
            for (const pName in v.xtts_presets) {
                const opt = document.createElement('option');
                opt.value = pName;
                opt.textContent = pName;
                presetSel.appendChild(opt);
            }
        }
        if (v.xtts && v.xtts.current_preset && v.xtts_presets && v.xtts_presets[v.xtts.current_preset]) {
            presetSel.value = v.xtts.current_preset;
        } else {
            presetSel.value = 'default';
        }
    }

    // Populate XTTS Inference Presets
    const infPresetSel = document.getElementById('v-xtts-inference-preset');
    if (infPresetSel) {
        infPresetSel.innerHTML = '<option value="">-- Nessun Preset --</option>';
        if (v.xtts_inference_presets) {
            for (const pName in v.xtts_inference_presets) {
                const opt = document.createElement('option');
                opt.value = pName;
                opt.textContent = pName;
                infPresetSel.appendChild(opt);
            }
        }
    }

    // Populate Fish Speech Presets
    const fishPresetSel = document.getElementById('v-fish-preset');
    if (fishPresetSel) {
        fishPresetSel.innerHTML = '<option value="default">Default (Base / Zero-Shot)</option>';
        if (v.fish_speech_presets) {
            for (const pName in v.fish_speech_presets) {
                const opt = document.createElement('option');
                opt.value = pName;
                opt.textContent = pName;
                fishPresetSel.appendChild(opt);
            }
        }
        if (v.fish_speech && v.fish_speech.current_preset && v.fish_speech_presets && v.fish_speech_presets[v.fish_speech.current_preset]) {
            fishPresetSel.value = v.fish_speech.current_preset;
        } else {
            fishPresetSel.value = 'default';
        }
    }

    // Populate Fish Speech Inference Presets
    const fishInfPresetSel = document.getElementById('v-fish-inference-preset');
    if (fishInfPresetSel) {
        fishInfPresetSel.innerHTML = '<option value="">-- No Preset Selected --</option>';
        if (v.fish_speech_inference_presets) {
            for (const pName in v.fish_speech_inference_presets) {
                const opt = document.createElement('option');
                opt.value = pName;
                opt.textContent = pName;
                fishInfPresetSel.appendChild(opt);
            }
        }
        if (v.fish_speech && v.fish_speech.current_inference_preset && v.fish_speech_inference_presets && v.fish_speech_inference_presets[v.fish_speech.current_inference_preset]) {
            fishInfPresetSel.value = v.fish_speech.current_inference_preset;
        }
    }

    // Populate Kokoro Presets
    const kokoroPresetSel = document.getElementById('v-kokoro-preset');
    if (kokoroPresetSel) {
        kokoroPresetSel.innerHTML = '<option value="default">Default</option>';
        if (v.kokoro_presets) {
            for (const pName in v.kokoro_presets) {
                const opt = document.createElement('option');
                opt.value = pName;
                opt.textContent = pName;
                kokoroPresetSel.appendChild(opt);
            }
        }
        if (v.kokoro && v.kokoro.current_preset && v.kokoro_presets && v.kokoro_presets[v.kokoro.current_preset]) {
            kokoroPresetSel.value = v.kokoro.current_preset;
        } else {
            kokoroPresetSel.value = 'default';
        }
    }

    // Populate Kokoro Inference Presets
    const kokoroInfPresetSel = document.getElementById('v-kokoro-inference-preset');
    if (kokoroInfPresetSel) {
        kokoroInfPresetSel.innerHTML = '<option value="">-- No Preset Selected --</option>';
        if (v.kokoro_inference_presets) {
            for (const pName in v.kokoro_inference_presets) {
                const opt = document.createElement('option');
                opt.value = pName;
                opt.textContent = pName;
                kokoroInfPresetSel.appendChild(opt);
            }
        }
        if (v.kokoro && v.kokoro.current_inference_preset && v.kokoro_inference_presets && v.kokoro_inference_presets[v.kokoro.current_inference_preset]) {
            kokoroInfPresetSel.value = v.kokoro.current_inference_preset;
        }
    }

    if (typeof populatePiperPresets === 'function') populatePiperPresets();
    if (typeof populatePiperInferencePresets === 'function') populatePiperInferencePresets();

    refreshAudioHistoryCount();
    checkTTSEngineStatus();
    if (typeof loadVoiceCloneList === 'function') loadVoiceCloneList();
    if (typeof loadFishVoiceCloneList === 'function') loadFishVoiceCloneList();
    // Activate the tab matching the current engine
    const activeEngine = (v.active_engine || 'piper');
    if (typeof switchAudioEngineTab === 'function') switchAudioEngineTab(activeEngine, false);


    const a = (window.audioConfig && typeof window.audioConfig === 'object')
        ? window.audioConfig
        : ((typeof audioConfig !== 'undefined' && audioConfig) ? audioConfig : {});
    if (typeof window.populateSttUI === 'function') {
        window.populateSttUI(a);
    } else {
        setVal('a-stt-language', a.stt_language || 'auto');
        setVal('a-threshold', a.energy_threshold ?? 450);
        setVal('a-timeout', a.silence_timeout ?? 5);
        setVal('a-limit', a.phrase_limit ?? 15);
    }
    if (typeof window.populateAmbientPerceptionUI === 'function') {
        window.populateAmbientPerceptionUI(a);
    }

    setCheck('sys-mic-status', a.listening_status ?? false);
    setCheck('sys-voice-status', a.voice_status ?? false);
    applyGlobalAudioPanelLocks(a.listening_status ?? false, a.voice_status ?? false);

    if (audioDevices) {
        const inSel = document.getElementById('audio-input-device');
        const outSel = document.getElementById('audio-output-device');
        if (inSel) {
            inSel.innerHTML = '';
            (audioDevices.input_devices || []).forEach(d => {
                const opt = document.createElement('option');
                opt.value = d.index;
                opt.textContent = `${d.index}: ${d.name}`;
                if (d.index === audioDevices.selected_input_index) opt.selected = true;
                inSel.appendChild(opt);
            });
        }
        if (outSel) {
            outSel.innerHTML = '';
            (audioDevices.output_devices || []).forEach(d => {
                const opt = document.createElement('option');
                opt.value = d.index;
                opt.textContent = `${d.index}: ${d.name}`;
                if (d.index === audioDevices.selected_output_index) opt.selected = true;
                outSel.appendChild(opt);
            });
        }
    }

    if (typeof window.onVoiceClonePathInput === 'function') {
        window.onVoiceClonePathInput();
    }
    if (typeof window.onFishVoiceClonePathInput === 'function') {
        window.onFishVoiceClonePathInput();
    }
    if (typeof window.checkFishServerStatus === 'function') {
        window.checkFishServerStatus();
    }
    if (typeof window.refreshTTSEnginesRuntime === 'function') {
        window.refreshTTSEnginesRuntime(false);
    }
}

// ── Engine Tab Switcher ──────────────────────────────────────────────────────

window.switchAudioEngineTab = function (engine, saveEngine = true) {
    const engines = ['piper', 'kokoro', 'xtts2', 'fish_speech'];

    // Show/hide engine cards explicitly using 'block' and 'none'
    engines.forEach(e => {
        const card = document.getElementById(`card-${e}`);
        if (card) {
            card.style.display = (e === engine) ? 'block' : 'none';
        }
    });

    // Style tab buttons: active = var(--bg3), inactive = transparent
    engines.forEach(e => {
        const btn = document.getElementById(`btn-tab-${e}`);
        if (!btn) return;
        if (e === engine) {
            btn.style.background = 'var(--bg3)';
            btn.style.color = 'var(--accent)';
            btn.style.borderBottom = '2px solid var(--accent)';
            btn.style.marginBottom = '-1px';
        } else {
            btn.style.background = 'transparent';
            btn.style.color = 'var(--muted)';
            btn.style.borderBottom = 'none';
            btn.style.marginBottom = '0';
        }
    });

    const activeSel = document.getElementById('v-active-engine');
    if (activeSel && activeSel.value !== engine) {
        activeSel.value = engine;
    }

    if (engine === 'fish_speech') {
        if (typeof window.checkFishServerStatus === 'function') window.checkFishServerStatus();
        if (typeof window.loadFishModelList === 'function') window.loadFishModelList();
        if (typeof window.loadFishVoiceCloneList === 'function') window.loadFishVoiceCloneList();
    } else if (engine === 'kokoro') {
        if (typeof window.loadKokoroModelList === 'function') window.loadKokoroModelList();
        if (typeof window.refreshKokoroClonesAll === 'function') window.refreshKokoroClonesAll();
    }

    if (typeof window.refreshTTSEnginesRuntime === 'function') {
        window.refreshTTSEnginesRuntime(false);
    }

    if (saveEngine && typeof window.saveAudioConfig === 'function') {
        Promise.resolve(window.saveAudioConfig()).then(() => {
            if (typeof window.refreshTTSEnginesRuntime === 'function') {
                setTimeout(() => window.refreshTTSEnginesRuntime(false), 800);
            }
        });
    }
};


function buildAudioPayload() {
    const cfg = (window.audioConfig && typeof window.audioConfig === 'object')
        ? window.audioConfig
        : ((typeof audioConfig !== 'undefined' && audioConfig) ? audioConfig : {});
    const v = cfg;
    window.audioConfig = cfg;
    if (typeof audioConfig !== 'undefined') {
        try { audioConfig = cfg; } catch (_) {}
    }

    const pdir = (window.sysOptions || {}).piper_dir || 'C:\\piper';
    const el = document.getElementById('v-onnx-model');
    const sel = el ? el.value : (v.onnx_model || 'it_IT-paola-medium.onnx');
    const modelFile = (sel && sel.trim() && sel !== 'null') ? sel : 'it_IT-paola-medium.onnx';

    // Merge kokoro_presets from all sources so nothing is ever dropped
    const baseKokoroPresets = Object.assign(
        {},
        (typeof audioConfig !== 'undefined' && audioConfig?.kokoro_presets) ? audioConfig.kokoro_presets : {},
        (window.audioConfig?.kokoro_presets) ? window.audioConfig.kokoro_presets : {},
        v.kokoro_presets || {}
    );
    const kokoroPresetsObj = Object.assign({}, baseKokoroPresets);

    // Current preset: prefer DOM value if set, otherwise in-memory current_preset
    const domKokoroPreset = getV('v-kokoro-preset', '');
    const curKokoroPreset = domKokoroPreset || v.kokoro?.current_preset || 'default';

    if (curKokoroPreset && curKokoroPreset !== 'default' && kokoroPresetsObj[curKokoroPreset]) {
        kokoroPresetsObj[curKokoroPreset] = Object.assign({}, kokoroPresetsObj[curKokoroPreset], {
            speed: parseFloat(getV('v-kokoro-speed', kokoroPresetsObj[curKokoroPreset].speed ?? 1.0)),
            sentence_silence: parseFloat(getV('v-kokoro-silence', kokoroPresetsObj[curKokoroPreset].sentence_silence ?? 0.15)),
            voice: getV('v-kokoro-voice', kokoroPresetsObj[curKokoroPreset].voice || 'af_heart'),
            blend_voice: getV('v-kokoro-blend-voice', kokoroPresetsObj[curKokoroPreset].blend_voice || ''),
            alpha: parseFloat(getV('v-kokoro-alpha', kokoroPresetsObj[curKokoroPreset].alpha ?? 1.0)),
            beta: parseFloat(getV('v-kokoro-beta', kokoroPresetsObj[curKokoroPreset].beta ?? 1.0)),
            volume: parseFloat(getV('v-kokoro-volume', kokoroPresetsObj[curKokoroPreset].volume ?? 1.0)),
            normalize: getC('v-kokoro-normalize', kokoroPresetsObj[curKokoroPreset].normalize ?? true),
            inference_preset: getV('v-kokoro-inference-preset', kokoroPresetsObj[curKokoroPreset].inference_preset || ''),
            lang_code: getV('v-kokoro-lang', kokoroPresetsObj[curKokoroPreset].lang_code || 'auto')
        });
    }

    const kokoroInfPresetsObj = Object.assign(
        {},
        (typeof audioConfig !== 'undefined' && audioConfig?.kokoro_inference_presets) ? audioConfig.kokoro_inference_presets : {},
        (window.audioConfig?.kokoro_inference_presets) ? window.audioConfig.kokoro_inference_presets : {},
        v.kokoro_inference_presets || {}
    );

    const xttsPresetsObj = Object.assign(
        {},
        (typeof audioConfig !== 'undefined' && audioConfig?.xtts_presets) ? audioConfig.xtts_presets : {},
        (window.audioConfig?.xtts_presets) ? window.audioConfig.xtts_presets : {},
        v.xtts_presets || {}
    );
    const xttsInfPresetsObj = Object.assign(
        {},
        (typeof audioConfig !== 'undefined' && audioConfig?.xtts_inference_presets) ? audioConfig.xtts_inference_presets : {},
        (window.audioConfig?.xtts_inference_presets) ? window.audioConfig.xtts_inference_presets : {},
        v.xtts_inference_presets || {}
    );

    const fishPresetsObj = Object.assign(
        {},
        (typeof audioConfig !== 'undefined' && audioConfig?.fish_speech_presets) ? audioConfig.fish_speech_presets : {},
        (window.audioConfig?.fish_speech_presets) ? window.audioConfig.fish_speech_presets : {},
        v.fish_speech_presets || {}
    );
    const fishInfPresetsObj = Object.assign(
        {},
        (typeof audioConfig !== 'undefined' && audioConfig?.fish_speech_inference_presets) ? audioConfig.fish_speech_inference_presets : {},
        (window.audioConfig?.fish_speech_inference_presets) ? window.audioConfig.fish_speech_inference_presets : {}
    );

    const piperPresetsObj = Object.assign(
        {},
        (typeof audioConfig !== 'undefined' && audioConfig?.piper_presets) ? audioConfig.piper_presets : {},
        (window.audioConfig?.piper_presets) ? window.audioConfig.piper_presets : {},
        v.piper_presets || {}
    );
    const piperInfPresetsObj = Object.assign(
        {},
        (typeof audioConfig !== 'undefined' && audioConfig?.piper_inference_presets) ? audioConfig.piper_inference_presets : {},
        (window.audioConfig?.piper_inference_presets) ? window.audioConfig.piper_inference_presets : {},
        v.piper_inference_presets || {}
    );

    // Sync in memory immediately
    cfg.piper_presets = piperPresetsObj;
    cfg.piper_inference_presets = piperInfPresetsObj;
    cfg.piper_current_preset = getV('v-piper-preset', v.piper_current_preset || 'default');
    cfg.kokoro_presets = kokoroPresetsObj;
    cfg.kokoro_inference_presets = kokoroInfPresetsObj;
    cfg.xtts_presets = xttsPresetsObj;
    cfg.xtts_inference_presets = xttsInfPresetsObj;
    cfg.fish_speech_presets = fishPresetsObj;
    cfg.fish_speech_inference_presets = fishInfPresetsObj;
    if (!cfg.kokoro) cfg.kokoro = {};
    cfg.kokoro.current_preset = curKokoroPreset;

    return {
        active_engine: getV('v-active-engine', v.active_engine || 'piper'),
        piper_autostart: getC('v-piper-autostart', v.piper_autostart ?? true),
        kokoro: {
            autostart: getC('v-kokoro-autostart', v.kokoro?.autostart ?? true),
            speed: parseFloat(getV('v-kokoro-speed', v.kokoro?.speed ?? 1.0)),
            voice: getV('v-kokoro-voice', v.kokoro?.voice || 'af_heart'),
            lang_code: getV('v-kokoro-lang', v.kokoro?.lang_code || 'auto'),
            blend_voice: getV('v-kokoro-blend-voice', v.kokoro?.blend_voice || ''),
            alpha: parseFloat(getV('v-kokoro-alpha', v.kokoro?.alpha ?? 1.0)),
            beta: parseFloat(getV('v-kokoro-beta', v.kokoro?.beta ?? 1.0)),
            sentence_silence: parseFloat(getV('v-kokoro-silence', v.kokoro?.sentence_silence ?? 0.15)),
            model_path: getV('v-kokoro-model', v.kokoro?.model_path || ''),
            volume: parseFloat(getV('v-kokoro-volume', v.kokoro?.volume ?? 1.0)),
            normalize: getC('v-kokoro-normalize', v.kokoro?.normalize ?? true),
            current_preset: curKokoroPreset,
            current_inference_preset: getV('v-kokoro-inference-preset', '')
        },
        kokoro_presets: kokoroPresetsObj,
        kokoro_inference_presets: kokoroInfPresetsObj,
        xtts: {
            autostart: getC('v-xtts-autostart', v.xtts?.autostart ?? true),
            speed: parseFloat(getV('v-xtts-speed', v.xtts?.speed ?? 1.0)),
            language: getV('v-xtts-lang', v.xtts?.language || 'it'),
            speaker: getV('v-xtts-speaker', v.xtts?.speaker || 'Claribel Dervla'),
            gpu_acceleration: getV('v-xtts-gpu', v.xtts?.gpu_acceleration || 'auto'),
            chunk_sentences: getC('v-xtts-chunk', v.xtts?.chunk_sentences ?? true),
            speaker_wav: getV('v-xtts-speaker-wav', v.xtts?.speaker_wav || ''),
            temperature: parseFloat(getV('v-xtts-temperature', v.xtts?.temperature ?? 0.75)),
            repetition_penalty: parseFloat(getV('v-xtts-repetition_penalty', v.xtts?.repetition_penalty ?? 5.0)),
            top_k: parseInt(getV('v-xtts-topk', v.xtts?.top_k ?? 50)),
            top_p: parseFloat(getV('v-xtts-topp', v.xtts?.top_p ?? 0.85)),
            length_penalty: parseFloat(getV('v-xtts-length-penalty', v.xtts?.length_penalty ?? 1.0)),
            current_preset: getV('v-xtts-preset', 'default')
        },
        fish_speech: {
            autostart: getC('v-fish-autostart', v.fish_speech?.autostart ?? true),
            model_checkpoint: getV('v-fish-model-checkpoint', v.fish_speech?.model_checkpoint || 's2-pro'),
            api_url: getV('v-fish-api-url', v.fish_speech?.api_url || 'http://127.0.0.1:18480/v1/tts'),
            api_key: getV('v-fish-api-key', v.fish_speech?.api_key || ''),
            reference_id: getV('v-fish-reference-id', v.fish_speech?.reference_id || ''),
            reference_audio: getV('v-fish-speaker-wav', v.fish_speech?.reference_audio || ''),
            reference_text: getV('v-fish-reference-text', v.fish_speech?.reference_text || ''),
            temperature: parseFloat(getV('v-fish-temperature', v.fish_speech?.temperature ?? 0.7)),
            top_p: parseFloat(getV('v-fish-topp', v.fish_speech?.top_p ?? 0.7)),
            repetition_penalty: parseFloat(getV('v-fish-repetition', v.fish_speech?.repetition_penalty ?? 1.2)),
            chunk_length: parseInt(getV('v-fish-chunk-length', v.fish_speech?.chunk_length ?? 200)),
            max_new_tokens: parseInt(getV('v-fish-max-tokens', v.fish_speech?.max_new_tokens ?? 1024)),
            seed: parseInt(getV('v-fish-seed', v.fish_speech?.seed ?? 0)),
            normalize: getC('v-fish-normalize', v.fish_speech?.normalize ?? true),
            use_memory_cache: getC('v-fish-memory-cache', v.fish_speech?.use_memory_cache ?? true),
            chunk_sentences: getC('v-fish-chunk', v.fish_speech?.chunk_sentences ?? true),
            volume: parseFloat(getV('v-fish-volume', v.fish_speech?.volume ?? 1.0)),
            current_preset: getV('v-fish-preset', 'default'),
            current_inference_preset: getV('v-fish-inference-preset', '')
        },
        xtts_presets: xttsPresetsObj,
        xtts_inference_presets: xttsInfPresetsObj,
        fish_speech_presets: fishPresetsObj,
        fish_speech_inference_presets: fishInfPresetsObj,
        listening_status: getC('sys-mic-status', v.listening_status ?? false),
        voice_status: getC('sys-voice-status', v.voice_status ?? false),
        ptt_hotkey: v.ptt_hotkey || 'ctrl+shift',
        ptt_sources: v.ptt_sources || { keyboard_hotkey: true },
        custom_ptt_key: v.custom_ptt_key || '',
        piper_path: getV('v-piper', v.piper_path || ''),
        piper_current_preset: getV('v-piper-preset', v.piper_current_preset || 'default'),
        piper_presets: piperPresetsObj,
        onnx_model: (modelFile.includes('\\') || modelFile.includes('/')) ? modelFile : pdir + '\\' + modelFile,
        speed: (() => { const n = parseFloat(getV('v-speed', v.speed)); return isNaN(n) ? 1.0 : n; })(),
        noise_scale: (() => { const n = parseFloat(getV('v-noise', v.noise_scale)); return isNaN(n) ? 0.667 : n; })(),
        noise_w: (() => { const n = parseFloat(getV('v-noisew', v.noise_w)); return isNaN(n) ? 0.8 : n; })(),
        sentence_silence: (() => { const n = parseFloat(getV('v-silence', v.sentence_silence)); return isNaN(n) ? 0.2 : n; })(),
        volume: (() => { const n = parseFloat(getV('v-volume', v.volume)); return isNaN(n) ? 1.0 : n; })(),
        piper_current_inference_preset: getV('v-piper-inference-preset', v.piper_current_inference_preset || ''),
        piper_inference_presets: v.piper_inference_presets || {},
        piper_timeout: parseInt(getV('v-timeout', v.piper_timeout)) || 180,
        tts_history_max_files: parseInt(getV('v-tts-history-max', v.tts_history_max_files)) || 100,
        ...(typeof window.collectSttPayload === 'function'
            ? window.collectSttPayload(v)
            : {
                stt_engine: v.stt_engine || 'whisper_local',
                stt_allow_cloud: Boolean(v.stt_allow_cloud),
                stt_allow_cloud_in_incognito: Boolean(v.stt_allow_cloud_in_incognito),
                stt_language: getV('a-stt-language', v.stt_language || 'auto'),
                stt_whisper: v.stt_whisper || {},
                energy_threshold: parseInt(getV('a-threshold', v.energy_threshold)) || 450,
                silence_timeout: parseInt(getV('a-timeout', v.silence_timeout)) || 5,
                phrase_limit: parseInt(getV('a-limit', v.phrase_limit)) || 15
            }),
        ambient_perception: (typeof window.collectAmbientPerceptionPayload === 'function')
            ? window.collectAmbientPerceptionPayload(v)
            : (v.ambient_perception || {}),
        _allow_empty_presets: !!v._allow_empty_presets
    };
}

let currentTestAudio = null;
let currentTestTimer = null;
let testStartTime = 0;

window.switchVoiceSectionTab = function (section) {
    const target = (section === 'stt') ? 'stt' : 'tts';
    ['tts', 'stt'].forEach(sec => {
        const pane = document.getElementById(`voice-macro-${sec}`);
        if (pane) pane.style.display = (sec === target) ? 'block' : 'none';
        const btn = document.getElementById(`btn-voice-macro-${sec}`);
        if (btn) {
            if (sec === target) {
                btn.style.background = 'var(--bg3)';
                btn.style.color = 'var(--accent)';
                btn.style.borderBottom = '2px solid var(--accent)';
                btn.classList.add('active');
            } else {
                btn.style.background = 'transparent';
                btn.style.color = 'var(--muted)';
                btn.style.borderBottom = '2px solid transparent';
                btn.classList.remove('active');
            }
        }
    });
    if (target === 'stt' && typeof window.refreshSttStatus === 'function') {
        window.refreshSttStatus();
    } else if (target === 'tts' && typeof window.switchAudioEngineTab === 'function') {
        const activeEngine = document.getElementById('v-active-engine')?.value || 'piper';
        window.switchAudioEngineTab(activeEngine, false);
    }
};

function _setSectionLockState(bodyId, bannerId, offBadgeId, isEnabled) {
    const body = document.getElementById(bodyId);
    const banner = document.getElementById(bannerId);
    const badge = document.getElementById(offBadgeId);
    if (banner) banner.style.display = isEnabled ? 'none' : 'block';
    if (badge) badge.style.display = isEnabled ? 'none' : 'inline-flex';
    if (!body) return;

    if (!isEnabled) {
        body.style.opacity = '0.35';
        body.style.filter = 'grayscale(1) brightness(0.75)';
        body.style.pointerEvents = 'none';
        body.setAttribute('aria-disabled', 'true');
        body.querySelectorAll('input, select, button, textarea').forEach(el => {
            if (!el.disabled) {
                el.dataset.sysAudioLocked = '1';
                el.disabled = true;
            }
        });
    } else {
        body.style.opacity = '';
        body.style.filter = '';
        body.style.pointerEvents = '';
        body.removeAttribute('aria-disabled');
        body.querySelectorAll('[data-sys-audio-locked="1"]').forEach(el => {
            delete el.dataset.sysAudioLocked;
            el.disabled = false;
        });
    }
}

function applyGlobalAudioPanelLocks(micOn, ttsOn) {
    _setSectionLockState('voice-macro-stt-body', 'stt-disabled-banner', 'badge-voice-macro-stt-off', Boolean(micOn));
    _setSectionLockState('voice-macro-tts-body', 'tts-disabled-banner', 'badge-voice-macro-tts-off', Boolean(ttsOn));
}

const _audioStateChannel = (typeof BroadcastChannel !== 'undefined') ? new BroadcastChannel('hecos_audio_state') : null;
if (_audioStateChannel) {
    _audioStateChannel.onmessage = (ev) => {
        const d = ev.data || {};
        if (d.type !== 'audio_state_changed') return;
        const a = window.audioConfig || (typeof audioConfig !== 'undefined' ? audioConfig : null);
        if (typeof d.listening_status === 'boolean') {
            setCheck('sys-mic-status', d.listening_status);
            if (a) a.listening_status = d.listening_status;
        }
        if (typeof d.voice_status === 'boolean') {
            setCheck('sys-voice-status', d.voice_status);
            if (a) a.voice_status = d.voice_status;
        }
        if (typeof d.push_to_talk === 'boolean' && a) {
            a.push_to_talk = d.push_to_talk;
        }
        const micState = document.getElementById('sys-mic-status')?.checked ?? false;
        const ttsState = document.getElementById('sys-voice-status')?.checked ?? false;
        applyGlobalAudioPanelLocks(micState, ttsState);
    };
}

async function _persistGlobalAudioToggle(patch) {
    const a = window.audioConfig || (typeof audioConfig !== 'undefined' ? audioConfig : null);
    if (a) Object.assign(a, patch);
    try {
        await fetch('/api/audio/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(patch)
        });
    } catch (e) {
        console.warn('[AudioConfig] immediate toggle save failed:', e);
    }
    if (_audioStateChannel) {
        _audioStateChannel.postMessage({ type: 'audio_state_changed', ...patch });
    }
}

window.onSystemListeningToggle = function (enabled) {
    const on = Boolean(enabled);
    const ttsOn = document.getElementById('sys-voice-status')?.checked ?? false;
    applyGlobalAudioPanelLocks(on, ttsOn);
    const patch = { listening_status: on };
    if (!on) patch.push_to_talk = false;
    return _persistGlobalAudioToggle(patch);
};

window.onSystemVoiceToggle = function (enabled) {
    const on = Boolean(enabled);
    const micOn = document.getElementById('sys-mic-status')?.checked ?? false;
    applyGlobalAudioPanelLocks(micOn, on);
    if (!on) {
        fetch('/api/audio/stop', { method: 'POST' }).catch(() => {});
    }
    return _persistGlobalAudioToggle({ voice_status: on });
};

window.applyGlobalAudioPanelLocks = applyGlobalAudioPanelLocks;
window.populateAudioUI = populateAudioUI;
window.buildAudioPayload = buildAudioPayload;
window.saveAudioConfig = function () {
    if (typeof window.saveConfig === 'function') return window.saveConfig(true);
    console.warn('[AudioConfig] saveConfig not yet available');
    return Promise.resolve();
};

