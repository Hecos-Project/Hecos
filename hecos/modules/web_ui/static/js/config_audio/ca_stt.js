/**
 * Hecos WebUI - Speech Recognition (STT) UI Logic
 * Manages engine switching (Google Cloud vs Local Whisper), model/quality presets,
 * runtime status pills, and VRAM preload/unload controls.
 */
(function () {
    function _setVal(id, val) {
        const el = document.getElementById(id);
        if (el && val !== undefined && val !== null) el.value = String(val);
    }

    function _getVal(id, fallback) {
        const el = document.getElementById(id);
        return el ? el.value : fallback;
    }

    function _setCheck(id, val) {
        const el = document.getElementById(id);
        if (el) el.checked = Boolean(val);
    }

    function _getCheck(id, fallback) {
        const el = document.getElementById(id);
        return el ? Boolean(el.checked) : Boolean(fallback);
    }

    function toggleWhisperPanel(engine) {
        const panel = document.getElementById('stt-whisper-panel');
        if (panel) {
            panel.style.display = (engine === 'whisper_local') ? 'block' : 'none';
        }
        const cloudPanel = document.getElementById('stt-cloud-panel');
        if (cloudPanel) {
            cloudPanel.style.display = (engine === 'google') ? 'block' : 'none';
        }
    }

    function onSttEngineChange(engine) {
        toggleWhisperPanel(engine);
        refreshSttStatus();
    }

    function populateSttUI(a) {
        const cfg = a || {};
        const engine = cfg.stt_engine || 'whisper_local';
        const w = cfg.stt_whisper || {};

        _setVal('a-stt-engine', engine);
        _setCheck('a-stt-allow-cloud', cfg.stt_allow_cloud ?? false);
        _setCheck('a-stt-allow-cloud-incognito', cfg.stt_allow_cloud_in_incognito ?? false);
        _setVal('a-stt-language', cfg.stt_language || 'auto');
        _setVal('a-threshold', cfg.energy_threshold ?? 450);
        _setVal('a-timeout', cfg.silence_timeout ?? 5);
        _setVal('a-limit', cfg.phrase_limit ?? 15);

        _setVal('a-stt-whisper-model', w.model_size || 'small');
        _setVal('a-stt-whisper-quality', w.quality_profile || 'balanced');
        _setVal('a-stt-whisper-device', w.device || 'auto');
        _setVal('a-stt-whisper-compute', w.compute_type || 'auto');
        _setVal('a-stt-whisper-backend', w.backend || 'auto');
        _setCheck('a-stt-whisper-autostart', w.autostart ?? true);

        toggleWhisperPanel(engine);
        refreshSttStatus();
    }

    function collectSttPayload(fallbackCfg) {
        const v = fallbackCfg || {};
        const vw = v.stt_whisper || {};

        return {
            stt_engine: _getVal('a-stt-engine', v.stt_engine || 'whisper_local'),
            stt_allow_cloud: _getCheck('a-stt-allow-cloud', v.stt_allow_cloud ?? false),
            stt_allow_cloud_in_incognito: _getCheck('a-stt-allow-cloud-incognito', v.stt_allow_cloud_in_incognito ?? false),
            stt_language: _getVal('a-stt-language', v.stt_language || 'auto'),
            energy_threshold: parseInt(_getVal('a-threshold', v.energy_threshold), 10) || 450,
            silence_timeout: parseInt(_getVal('a-timeout', v.silence_timeout), 10) || 5,
            phrase_limit: parseInt(_getVal('a-limit', v.phrase_limit), 10) || 15,
            stt_whisper: {
                autostart: _getCheck('a-stt-whisper-autostart', vw.autostart ?? true),
                model_size: _getVal('a-stt-whisper-model', vw.model_size || 'small'),
                quality_profile: _getVal('a-stt-whisper-quality', vw.quality_profile || 'balanced'),
                device: _getVal('a-stt-whisper-device', vw.device || 'auto'),
                compute_type: _getVal('a-stt-whisper-compute', vw.compute_type || 'auto'),
                backend: _getVal('a-stt-whisper-backend', vw.backend || 'auto')
            }
        };
    }

    function _renderSttStatus(data) {
        const pill = document.getElementById('stt-runtime-pill');
        const hwInfo = document.getElementById('stt-whisper-hw-info');
        const eng = _getVal('a-stt-engine', data?.active_engine || 'whisper_local');
        const cloudAllowed = _getCheck('a-stt-allow-cloud', data?.cloud_allowed ?? false);
        const cloudInIncognito = _getCheck('a-stt-allow-cloud-incognito', data?.cloud_allowed_in_incognito ?? false);
        const incognitoRow = document.getElementById('stt-cloud-incognito-row');
        const incognitoInput = document.getElementById('a-stt-allow-cloud-incognito');
        if (incognitoInput) incognitoInput.disabled = !cloudAllowed;
        if (incognitoRow) incognitoRow.style.opacity = cloudAllowed ? '1' : '0.5';
        const w = data?.whisper || {};
        const bs = data?.bootstrap || {};

        if (pill) {
            if (eng === 'google') {
                if (!cloudAllowed) {
                    pill.className = 'badge-pill badge-err';
                    pill.textContent = 'Google Cloud · Locked (Privacy)';
                } else if (data?.incognito_active && !cloudInIncognito) {
                    pill.className = 'badge-pill badge-err';
                    pill.textContent = 'Google Cloud · Blocked (Incognito)';
                } else if (cloudInIncognito) {
                    pill.className = 'badge-pill badge-accent';
                    pill.textContent = 'Google Cloud · Consent Enabled (Incl. Incognito)';
                } else {
                    pill.className = 'badge-pill badge-accent';
                    pill.textContent = 'Google Cloud · Consent Enabled';
                }
            } else if (bs.state === 'running') {
                pill.className = 'badge-pill badge-accent';
                pill.textContent = bs.message || 'Downloading / Loading Whisper...';
            } else if (w.loaded && w.loaded_spec) {
                pill.className = 'badge-pill badge-ok';
                pill.textContent = `Whisper ${w.loaded_spec.model_size} · ${w.loaded_spec.device.toUpperCase()} Loaded`;
            } else if (data?.whisper_local_available) {
                pill.className = 'badge-pill badge-neutral';
                const dev = w.cuda_available ? 'GPU' : 'CPU';
                const cacheTxt = w.model_cached ? `${w.model_size || 'small'} Cached` : `${w.model_size || 'small'} Auto-Download`;
                pill.textContent = `Whisper Local · ${dev} · ${cacheTxt}`;
            } else {
                pill.className = 'badge-pill badge-neutral';
                pill.textContent = 'Whisper Local · Deps Auto-Install on Start';
            }
        }

        if (hwInfo) {
            const gpuTxt = w.cuda_available ? `GPU: ${w.gpu_name}` : 'CPU only';
            const backends = [];
            if (w.faster_whisper_installed) backends.push('faster-whisper');
            if (w.transformers_installed) backends.push('transformers');
            const bkTxt = backends.length ? backends.join(' / ') : 'auto-install on demand';
            const cacheState = w.model_cached ? `Model '${w.model_size || 'small'}' cached locally` : `Model '${w.model_size || 'small'}' downloads automatically on start/Load`;
            const loadedTxt = (w.loaded && w.loaded_spec)
                ? ` · Active in RAM/VRAM: ${w.loaded_spec.model_size} (${w.loaded_spec.backend}, ${w.loaded_spec.compute_type})`
                : ` · ${cacheState}`;
            hwInfo.textContent = `${gpuTxt} · Backends: ${bkTxt}${loadedTxt}`;
        }
    }

    let _sttPollTimer = null;

    async function refreshSttStatus() {
        try {
            const r = await fetch('/api/audio/stt-status');
            if (!r.ok) return;
            const d = await r.json();
            if (d && d.ok) {
                _renderSttStatus(d);
                if (d.bootstrap?.state === 'running' && !_sttPollTimer) {
                    _sttPollTimer = setInterval(refreshSttStatus, 2500);
                } else if (d.bootstrap?.state !== 'running' && _sttPollTimer) {
                    clearInterval(_sttPollTimer);
                    _sttPollTimer = null;
                }
            }
        } catch (e) {
            console.warn('[STT UI] status fetch failed:', e);
        }
    }

    async function sttRuntimeAction(action) {
        const pill = document.getElementById('stt-runtime-pill');
        if (action === 'preload' && pill) {
            pill.className = 'badge-pill badge-accent';
            pill.textContent = 'Downloading / Loading Whisper model...';
        }
        try {
            const payload = collectSttPayload(window.audioConfig || {});
            const r = await fetch('/api/audio/stt/runtime', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ action, async: action === 'preload', stt_whisper: payload.stt_whisper })
            });
            const d = await r.json();
            if (d && d.ok && d.status) {
                _renderSttStatus(d.status);
                if (d.started && !_sttPollTimer) {
                    _sttPollTimer = setInterval(refreshSttStatus, 2000);
                }
            } else if (pill) {
                pill.className = 'badge-pill badge-err';
                pill.textContent = d?.error || 'STT runtime error';
            }
        } catch (e) {
            console.error('[STT UI] runtime action failed:', e);
            if (pill) {
                pill.className = 'badge-pill badge-err';
                pill.textContent = 'STT runtime error';
            }
        }
    }

    window.onSttEngineChange = onSttEngineChange;
    window.populateSttUI = populateSttUI;
    window.collectSttPayload = collectSttPayload;
    window.refreshSttStatus = refreshSttStatus;
    window.sttRuntimeAction = sttRuntimeAction;
})();
