/**
 * Hecos WebUI - Fish Speech Inference Presets, Tags & Scenarios
 * Extracted from ca_fish_presets.js.
 */
(function () {
    'use strict';

    const _ctx = () => window._FishPresetsCtx || {};
    const BUILTIN_FISH_INFERENCE_KEYS = (_ctx().BUILTIN_FISH_INFERENCE_KEYS) || ['balanced', 'expressive', 'calm', 'concise'];
    const _getAudioConfig = () => _ctx().getAudioConfig();
    const _getInferencePresets = () => _ctx().getInferencePresets();

    // ══════════════════════════════════════════════════════════════════════════
    // 2. INFERENCE PRESETS
    // ══════════════════════════════════════════════════════════════════════════

    window.saveFishInferencePreset = function() {
        const presets = _getInferencePresets();
        const defName = window.getNextCustomPresetName ? window.getNextCustomPresetName(presets, 'custom') : 'custom_1';
        const promptFn = window.hecosPrompt || prompt;

        promptFn("Fish Speech Inference Preset Name:", function(name) {
            if (!name || !name.trim()) return;
            name = name.trim();

            presets[name] = {
                temperature: parseFloat(document.getElementById('v-fish-temperature')?.value || 0.7),
                top_p: parseFloat(document.getElementById('v-fish-topp')?.value || 0.7),
                repetition_penalty: parseFloat(document.getElementById('v-fish-repetition')?.value || 1.2),
                chunk_length: parseInt(document.getElementById('v-fish-chunk-length')?.value || 200),
                max_new_tokens: parseInt(document.getElementById('v-fish-max-tokens')?.value || 1024),
                seed: parseInt(document.getElementById('v-fish-seed')?.value || 0),
                normalize: document.getElementById('v-fish-normalize')?.checked ?? true,
                use_memory_cache: document.getElementById('v-fish-memory-cache')?.checked ?? true,
                volume: parseFloat(document.getElementById('v-fish-volume')?.value || 1.0)
            };

            const cfg = _getAudioConfig();
            if (!cfg.fish_speech) cfg.fish_speech = {};
            cfg.fish_speech.current_inference_preset = name;

            saveAudioConfig().then(() => {
                populateAudioUI();
                const sel = document.getElementById('v-fish-inference-preset');
                if (sel) sel.value = name;
                if (window.showToast) window.showToast(`Inference Preset '${name}' saved!`, "success");
            });
        }, defName);
    };

    window.updateFishInferencePreset = function() {
        const sel = document.getElementById('v-fish-inference-preset');
        const name = sel ? sel.value : '';
        if (!name) {
            if (window.showToast) window.showToast("Select an Inference Preset first.", "error");
            return;
        }

        const presets = _getInferencePresets();
        const isDefault = window.isDefaultPresetName ? window.isDefaultPresetName(name, BUILTIN_FISH_INFERENCE_KEYS) : BUILTIN_FISH_INFERENCE_KEYS.includes(name);

        if (isDefault) {
            const defName = window.getNextCustomPresetName ? window.getNextCustomPresetName(presets, 'custom') : 'custom_1';
            const promptFn = window.hecosPrompt || prompt;
            promptFn(`The default preset '${name}' cannot be overwritten.\nEnter a name to save as a new custom preset:`, function(customName) {
                if (!customName || !customName.trim()) return;
                customName = customName.trim();

                presets[customName] = {
                    temperature: parseFloat(document.getElementById('v-fish-temperature')?.value || 0.7),
                    top_p: parseFloat(document.getElementById('v-fish-topp')?.value || 0.7),
                    repetition_penalty: parseFloat(document.getElementById('v-fish-repetition')?.value || 1.2),
                    chunk_length: parseInt(document.getElementById('v-fish-chunk-length')?.value || 200),
                    max_new_tokens: parseInt(document.getElementById('v-fish-max-tokens')?.value || 1024),
                    seed: parseInt(document.getElementById('v-fish-seed')?.value || 0),
                    normalize: document.getElementById('v-fish-normalize')?.checked ?? true,
                    use_memory_cache: document.getElementById('v-fish-memory-cache')?.checked ?? true,
                    volume: parseFloat(document.getElementById('v-fish-volume')?.value || 1.0)
                };

                const cfg = _getAudioConfig();
                if (!cfg.fish_speech) cfg.fish_speech = {};
                cfg.fish_speech.current_inference_preset = customName;

                saveAudioConfig().then(() => {
                    populateAudioUI();
                    if (sel) sel.value = customName;
                    if (window.showToast) window.showToast(`Saved as new custom preset '${customName}'!`, "success");
                });
            }, defName);
            return;
        }

        presets[name] = {
            temperature: parseFloat(document.getElementById('v-fish-temperature')?.value || 0.7),
            top_p: parseFloat(document.getElementById('v-fish-topp')?.value || 0.7),
            repetition_penalty: parseFloat(document.getElementById('v-fish-repetition')?.value || 1.2),
            chunk_length: parseInt(document.getElementById('v-fish-chunk-length')?.value || 200),
            max_new_tokens: parseInt(document.getElementById('v-fish-max-tokens')?.value || 1024),
            seed: parseInt(document.getElementById('v-fish-seed')?.value || 0),
            normalize: document.getElementById('v-fish-normalize')?.checked ?? true,
            use_memory_cache: document.getElementById('v-fish-memory-cache')?.checked ?? true,
            volume: parseFloat(document.getElementById('v-fish-volume')?.value || 1.0)
        };

        const cfg = _getAudioConfig();
        if (!cfg.fish_speech) cfg.fish_speech = {};
        cfg.fish_speech.current_inference_preset = name;

        saveAudioConfig().then(() => {
            if (window.showToast) window.showToast(`Inference Preset '${name}' updated!`, "success");
        });
    };

    window.renameFishInferencePreset = function() {
        const sel = document.getElementById('v-fish-inference-preset');
        const oldName = sel ? sel.value : '';
        if (!oldName) {
            if (window.showToast) window.showToast("No preset selected.", "error");
            return;
        }

        const isDefault = window.isDefaultPresetName ? window.isDefaultPresetName(oldName, BUILTIN_FISH_INFERENCE_KEYS) : BUILTIN_FISH_INFERENCE_KEYS.includes(oldName);
        if (isDefault) {
            if (window.showToast) window.showToast("Cannot rename a built-in default preset. Create a New preset first.", "warning");
            else alert("Cannot rename a built-in default preset. Create a New preset first.");
            return;
        }

        const presets = _getInferencePresets();
        const promptFn = window.hecosPrompt || prompt;

        promptFn(`Rename Fish Speech Inference Preset '${oldName}' to:`, function(newName) {
            if (!newName || !newName.trim() || newName.trim() === oldName) return;
            newName = newName.trim();
            if (presets[newName] && newName !== oldName) {
                if (window.showToast) window.showToast(`A preset named '${newName}' already exists.`, "error");
                else alert(`A preset named '${newName}' already exists.`);
                return;
            }

            presets[newName] = presets[oldName];
            delete presets[oldName];

            const cfg = _getAudioConfig();
            if (cfg.fish_speech && cfg.fish_speech.current_inference_preset === oldName) {
                cfg.fish_speech.current_inference_preset = newName;
            }
            if (cfg.fish_speech_presets) {
                for (const k in cfg.fish_speech_presets) {
                    if (cfg.fish_speech_presets[k].inference_preset === oldName) {
                        cfg.fish_speech_presets[k].inference_preset = newName;
                    }
                }
            }

            saveAudioConfig().then(() => {
                populateAudioUI();
                if (sel) sel.value = newName;
                if (window.showToast) window.showToast(`Preset renamed to '${newName}'!`, "success");
            });
        }, oldName);
    };

    window.resetFishInferencePreset = function() {
        const sel = document.getElementById('v-fish-inference-preset');
        const name = sel ? sel.value : '';
        const presets = _getInferencePresets();

        if (name && presets[name]) {
            const p = presets[name];
            if (document.getElementById('v-fish-temperature')) document.getElementById('v-fish-temperature').value = p.temperature ?? 0.7;
            if (document.getElementById('v-fish-temperature-range')) document.getElementById('v-fish-temperature-range').value = p.temperature ?? 0.7;
            if (document.getElementById('v-fish-topp')) document.getElementById('v-fish-topp').value = p.top_p ?? 0.7;
            if (document.getElementById('v-fish-topp-range')) document.getElementById('v-fish-topp-range').value = p.top_p ?? 0.7;
            if (document.getElementById('v-fish-repetition')) document.getElementById('v-fish-repetition').value = p.repetition_penalty ?? 1.2;
            if (document.getElementById('v-fish-repetition-range')) document.getElementById('v-fish-repetition-range').value = p.repetition_penalty ?? 1.2;
            if (document.getElementById('v-fish-chunk-length')) document.getElementById('v-fish-chunk-length').value = p.chunk_length ?? 200;
            if (document.getElementById('v-fish-chunk-length-range')) document.getElementById('v-fish-chunk-length-range').value = p.chunk_length ?? 200;
            if (document.getElementById('v-fish-max-tokens')) document.getElementById('v-fish-max-tokens').value = p.max_new_tokens ?? 1024;
            if (document.getElementById('v-fish-max-tokens-range')) document.getElementById('v-fish-max-tokens-range').value = p.max_new_tokens ?? 1024;
            if (document.getElementById('v-fish-seed')) document.getElementById('v-fish-seed').value = p.seed ?? 0;
            if (document.getElementById('v-fish-normalize')) document.getElementById('v-fish-normalize').checked = p.normalize ?? true;
            if (document.getElementById('v-fish-memory-cache')) document.getElementById('v-fish-memory-cache').checked = p.use_memory_cache ?? true;
            if (p.volume !== undefined) {
                if (document.getElementById('v-fish-volume')) document.getElementById('v-fish-volume').value = p.volume;
                if (document.getElementById('v-fish-volume-range')) document.getElementById('v-fish-volume-range').value = p.volume;
            }

            document.getElementById('v-fish-temperature')?.dispatchEvent(new Event('input'));
            document.getElementById('v-fish-topp')?.dispatchEvent(new Event('input'));
            document.getElementById('v-fish-repetition')?.dispatchEvent(new Event('input'));
            document.getElementById('v-fish-chunk-length')?.dispatchEvent(new Event('input'));
            document.getElementById('v-fish-max-tokens')?.dispatchEvent(new Event('input'));

            if (window.showToast) window.showToast(`Inference parameters reloaded from '${name}'.`, 'info');
        } else {
            if (document.getElementById('v-fish-temperature')) document.getElementById('v-fish-temperature').value = 0.7;
            if (document.getElementById('v-fish-temperature-range')) document.getElementById('v-fish-temperature-range').value = 0.7;
            if (document.getElementById('v-fish-topp')) document.getElementById('v-fish-topp').value = 0.7;
            if (document.getElementById('v-fish-topp-range')) document.getElementById('v-fish-topp-range').value = 0.7;
            if (document.getElementById('v-fish-repetition')) document.getElementById('v-fish-repetition').value = 1.2;
            if (document.getElementById('v-fish-repetition-range')) document.getElementById('v-fish-repetition-range').value = 1.2;
            if (document.getElementById('v-fish-chunk-length')) document.getElementById('v-fish-chunk-length').value = 200;
            if (document.getElementById('v-fish-chunk-length-range')) document.getElementById('v-fish-chunk-length-range').value = 200;
            if (document.getElementById('v-fish-max-tokens')) document.getElementById('v-fish-max-tokens').value = 1024;
            if (document.getElementById('v-fish-max-tokens-range')) document.getElementById('v-fish-max-tokens-range').value = 1024;
            if (document.getElementById('v-fish-seed')) document.getElementById('v-fish-seed').value = 0;
            if (document.getElementById('v-fish-normalize')) document.getElementById('v-fish-normalize').checked = true;
            if (document.getElementById('v-fish-memory-cache')) document.getElementById('v-fish-memory-cache').checked = true;
            if (document.getElementById('v-fish-volume')) document.getElementById('v-fish-volume').value = 1.0;
            if (document.getElementById('v-fish-volume-range')) document.getElementById('v-fish-volume-range').value = 1.0;

            document.getElementById('v-fish-temperature')?.dispatchEvent(new Event('input'));
            document.getElementById('v-fish-topp')?.dispatchEvent(new Event('input'));
            document.getElementById('v-fish-repetition')?.dispatchEvent(new Event('input'));
            document.getElementById('v-fish-chunk-length')?.dispatchEvent(new Event('input'));
            document.getElementById('v-fish-max-tokens')?.dispatchEvent(new Event('input'));

            if (sel) sel.value = '';
            if (window.showToast) window.showToast("Inference parameters reset to standard defaults.", "info");
        }
    };

    window.deleteFishInferencePreset = function() {
        const sel = document.getElementById('v-fish-inference-preset');
        const name = sel ? sel.value : '';
        if (!name) {
            if (window.showToast) window.showToast("No preset selected.", "error");
            return;
        }

        const isDefault = window.isDefaultPresetName ? window.isDefaultPresetName(name, BUILTIN_FISH_INFERENCE_KEYS) : BUILTIN_FISH_INFERENCE_KEYS.includes(name);
        if (isDefault) {
            if (window.showToast) window.showToast("Cannot delete a built-in default preset.", "error");
            else alert("Cannot delete a built-in default preset.");
            return;
        }

        window.hecosConfirm(`Do you want to delete the Inference Preset '${name}'?`, function() {
            const presets = _getInferencePresets();
            if (presets[name]) {
                delete presets[name];
                const cfg = _getAudioConfig();
                if (cfg.fish_speech && cfg.fish_speech.current_inference_preset === name) {
                    cfg.fish_speech.current_inference_preset = '';
                }
                saveAudioConfig().then(() => {
                    populateAudioUI();
                    if (window.showToast) window.showToast(`Preset '${name}' deleted.`, "info");
                });
            }
        });
    };

    window.loadFishInferencePreset = function() {
        const sel = document.getElementById('v-fish-inference-preset');
        const name = sel ? sel.value : '';
        const presets = _getInferencePresets();
        const cfg = _getAudioConfig();
        if (!cfg.fish_speech) cfg.fish_speech = {};
        if (!name || !presets[name]) {
            cfg.fish_speech.current_inference_preset = '';
            if (typeof saveAudioConfig === 'function') saveAudioConfig();
            return;
        }

        const p = presets[name];
        cfg.fish_speech.current_inference_preset = name;
        if (document.getElementById('v-fish-temperature')) document.getElementById('v-fish-temperature').value = p.temperature ?? 0.7;
        if (document.getElementById('v-fish-temperature-range')) document.getElementById('v-fish-temperature-range').value = p.temperature ?? 0.7;
        if (document.getElementById('v-fish-topp')) document.getElementById('v-fish-topp').value = p.top_p ?? 0.7;
        if (document.getElementById('v-fish-topp-range')) document.getElementById('v-fish-topp-range').value = p.top_p ?? 0.7;
        if (document.getElementById('v-fish-repetition')) document.getElementById('v-fish-repetition').value = p.repetition_penalty ?? 1.2;
        if (document.getElementById('v-fish-repetition-range')) document.getElementById('v-fish-repetition-range').value = p.repetition_penalty ?? 1.2;
        if (document.getElementById('v-fish-chunk-length')) document.getElementById('v-fish-chunk-length').value = p.chunk_length ?? 200;
        if (document.getElementById('v-fish-chunk-length-range')) document.getElementById('v-fish-chunk-length-range').value = p.chunk_length ?? 200;
        if (document.getElementById('v-fish-max-tokens')) document.getElementById('v-fish-max-tokens').value = p.max_new_tokens ?? 1024;
        if (document.getElementById('v-fish-max-tokens-range')) document.getElementById('v-fish-max-tokens-range').value = p.max_new_tokens ?? 1024;
        if (document.getElementById('v-fish-seed')) document.getElementById('v-fish-seed').value = p.seed ?? 0;
        if (document.getElementById('v-fish-normalize')) document.getElementById('v-fish-normalize').checked = p.normalize ?? true;
        if (document.getElementById('v-fish-memory-cache')) document.getElementById('v-fish-memory-cache').checked = p.use_memory_cache ?? true;
        if (p.volume !== undefined) {
            if (document.getElementById('v-fish-volume')) document.getElementById('v-fish-volume').value = p.volume;
            if (document.getElementById('v-fish-volume-range')) document.getElementById('v-fish-volume-range').value = p.volume;
        }

        document.getElementById('v-fish-temperature')?.dispatchEvent(new Event('input'));
        document.getElementById('v-fish-topp')?.dispatchEvent(new Event('input'));
        document.getElementById('v-fish-repetition')?.dispatchEvent(new Event('input'));
        document.getElementById('v-fish-chunk-length')?.dispatchEvent(new Event('input'));
        document.getElementById('v-fish-max-tokens')?.dispatchEvent(new Event('input'));
        if (typeof saveAudioConfig === 'function') saveAudioConfig();
    };

    // ── Expressive Emotion Tags & Test Scenarios ────────────────────────────────

    window.insertFishEmotionTag = function(tag) {
        const input = document.getElementById('v-fish-test-text');
        if (!input) return;

        const tagStr = `[${tag}] `;
        const start = input.selectionStart ?? input.value.length;
        const end = input.selectionEnd ?? input.value.length;
        const val = input.value;

        input.value = val.substring(0, start) + tagStr + val.substring(end);
        input.focus();
        input.selectionStart = input.selectionEnd = start + tagStr.length;

        if (window.showToast) {
            window.showToast(`Expressive directive [${tag}] inserted!`, "info");
        }
    };

    window.insertFishProsodyMark = function(mark) {
        const input = document.getElementById('v-fish-test-text');
        if (!input) return;

        const str = `${mark} `;
        const start = input.selectionStart ?? input.value.length;
        const end = input.selectionEnd ?? input.value.length;
        const val = input.value;

        input.value = val.substring(0, start) + str + val.substring(end);
        input.focus();
        input.selectionStart = input.selectionEnd = start + str.length;
    };

    window.loadFishTestScenario = function(key) {
        const input = document.getElementById('v-fish-test-text');
        if (!input || !key) return;

        const scenarios = {
            laugh: "[laughing] You won't believe what happened today... haha, I was about to cause an absolute disaster! I still can't believe it!",
            whisper: "[whisper] Come closer, don't let anyone overhear us... I just discovered the core system secrets. Shh, stay quiet...",
            excited: "[excited] This is incredible news! Absolutely fantastic, I can't wait to share all of this progress with you!",
            dramatic: "[dramatic] Complete silence suddenly fell over the room... Every single decision made right now will change our future forever.",
            calm: "[calm] All Hecos neural modules are operating smoothly and reliably. The voice synthesis pipeline responds with high fidelity.",
            surprised: "[surprised] Are you serious?! I can't believe it! I never expected we could achieve this kind of quality so quickly!"
        };

        if (scenarios[key]) {
            input.value = scenarios[key];
            if (window.showToast) window.showToast("Test scenario loaded with S2-Pro expressive tag!", "info");
        }
    };
})();
