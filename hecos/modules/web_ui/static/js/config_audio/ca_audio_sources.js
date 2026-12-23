/**
 * Hecos WebUI - Multi-Device Audio Input Sources & Web Satellite Listener
 * Manages local PC/USB/BT mic selection, remote/manual satellite registry,
 * and browser/phone continuous speech-burst capture with WebRTC echoCancellation.
 */
(function () {
    'use strict';

    const _esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    const SAT_ID_KEY = 'hecos_audio_sat_id';
    const SAT_NAME_KEY = 'hecos_audio_sat_name';

    let _satActive = false;
    let _satStream = null;
    let _satCtx = null;
    let _satProc = null;
    let _satChunks = [];
    let _satSpeaking = false;
    let _satSilenceMs = 0;
    let _satSampleRate = 16000;
    let _satUploading = false;

    function _getSatId() {
        let sid = '';
        try { sid = localStorage.getItem(SAT_ID_KEY) || ''; } catch (_) {}
        if (!sid) {
            const isMob = /android|iphone|ipad|mobile/i.test(navigator.userAgent || '');
            sid = (isMob ? 'web_phone_' : 'web_browser_') + Math.random().toString(36).slice(2, 7);
            try { localStorage.setItem(SAT_ID_KEY, sid); } catch (_) {}
        }
        return sid;
    }

    function _getSatName() {
        const el = document.getElementById('as-sat-name');
        const val = el ? el.value.trim() : '';
        if (val) {
            try { localStorage.setItem(SAT_NAME_KEY, val); } catch (_) {}
            return val;
        }
        let saved = '';
        try { saved = localStorage.getItem(SAT_NAME_KEY) || ''; } catch (_) {}
        if (saved) return saved;
        return /android|iphone|ipad|mobile/i.test(navigator.userAgent || '') ? 'Phone Satellite' : 'Browser Satellite';
    }

    function _renderSources(data) {
        if (!data || !data.ok) return;
        const micSel = document.getElementById('as-local-mic');
        const infoEl = document.getElementById('as-local-info');
        const listEl = document.getElementById('as-devices-list');
        const urlEl = document.getElementById('as-ingest-url');
        if (urlEl) urlEl.textContent = `${window.location.origin}/api/audio/sources/ingest`;

        const activeId = String(data.active_local_device || 'default');
        const mics = Array.isArray(data.local_microphones) ? data.local_microphones : [];
        if (micSel) {
            micSel.innerHTML = mics.map((m) => {
                const tag = m.kind && m.kind !== 'local' ? ` [${m.kind.toUpperCase()}]` : (m.is_default ? ' (Default)' : '');
                const sel = m.id === activeId ? ' selected' : '';
                return `<option value="${_esc(m.id)}"${sel}>${_esc(m.name)}${_esc(tag)}</option>`;
            }).join('');
        }
        if (infoEl) {
            const count = Math.max(0, mics.length - 1);
            infoEl.textContent = `${count} local input device(s) detected dynamically. Auto-falls back to OS default if unplugged.`;
        }

        if (listEl) {
            const devs = Array.isArray(data.remote_devices) ? data.remote_devices : [];
            if (!devs.length) {
                listEl.innerHTML = '<div style="color:var(--muted); padding:6px;">No remote satellites registered yet. Start Satellite on your phone/browser or click Add Device.</div>';
            } else {
                listEl.innerHTML = devs.map((d) => {
                    const dotCol = d.online ? '#34d399' : '#64748b';
                    const stateLbl = d.online ? 'ONLINE' : 'offline';
                    const perms = [
                        d.allow_wake_word ? 'Wake' : null,
                        d.allow_alerts ? 'Alerts' : null,
                        d.share_with_vision ? 'Vision' : null,
                    ].filter(Boolean).join(' · ') || 'restricted';
                    const delBtn = d.ephemeral
                        ? ''
                        : `<button type="button" class="btn btn-secondary btn-sm" style="padding:2px 7px; font-size:10px;" onclick="window.asDeleteDevice('${_esc(d.id)}')" title="Remove device"><i class="fas fa-trash"></i></button>`;
                    const tokBadge = d.has_token ? '<span class="badge-pill badge-ok" style="font-size:9.5px;">TOKEN</span>' : '';
                    return `<div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; padding:7px 10px; border:1px solid var(--border); border-radius:7px; background:rgba(0,0,0,0.2);">
                        <div style="display:flex; align-items:center; gap:8px; min-width:0;">
                            <span style="width:8px; height:8px; border-radius:50%; background:${dotCol}; flex-shrink:0;" title="${stateLbl}"></span>
                            <strong style="color:var(--text);">${_esc(d.name)}</strong>
                            <code style="font-size:10px; color:var(--muted);">${_esc(d.id)}</code>
                            <span class="badge-pill badge-neutral" style="font-size:9.5px;">${_esc(d.kind)}</span>
                            ${tokBadge}
                        </div>
                        <div style="display:flex; align-items:center; gap:8px; font-size:10.5px; color:var(--muted);">
                            <span>${_esc(perms)}</span>
                            <span>${d.event_count || 0} evt</span>
                            ${delBtn}
                        </div>
                    </div>`;
                }).join('');
            }
        }
    }

    async function asRefreshSources() {
        try {
            const res = await fetch('/api/audio/sources', { cache: 'no-store' });
            if (!res.ok) return;
            _renderSources(await res.json());
        } catch (_) {}
    }

    async function asSelectLocalMic(deviceId) {
        try {
            const res = await fetch('/api/audio/sources/active-local', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ device_id: deviceId || 'default' }),
            });
            const data = await res.json();
            if (data && data.ok) {
                _renderSources(data);
                if (typeof window.showToast === 'function') {
                    window.showToast(`Local microphone switched: ${deviceId}`, 2600, 'info');
                }
            }
        } catch (_) {}
    }

    function asToggleAddForm() {
        const el = document.getElementById('as-add-form');
        if (el) el.style.display = (el.style.display === 'none' || !el.style.display) ? 'block' : 'none';
    }

    async function asSaveNewDevice() {
        const name = (document.getElementById('as-new-name')?.value || '').trim();
        if (!name) {
            if (typeof window.showToast === 'function') window.showToast('Enter a device name.', 2400, 'warning');
            return;
        }
        const payload = {
            name,
            kind: document.getElementById('as-new-kind')?.value || 'webhook',
            token: (document.getElementById('as-new-token')?.value || '').trim(),
            enabled: true,
            allow_wake_word: Boolean(document.getElementById('as-new-wake')?.checked),
            allow_alerts: Boolean(document.getElementById('as-new-alerts')?.checked),
            share_with_vision: Boolean(document.getElementById('as-new-vision')?.checked),
        };
        try {
            const res = await fetch('/api/audio/sources/device', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            });
            const data = await res.json();
            if (data && data.ok && data.status) {
                _renderSources(data.status);
                document.getElementById('as-new-name').value = '';
                document.getElementById('as-new-token').value = '';
                document.getElementById('as-add-form').style.display = 'none';
                if (typeof window.showToast === 'function') window.showToast(`Saved audio source: ${name}`, 2600, 'info');
            }
        } catch (_) {}
    }

    async function asDeleteDevice(sourceId) {
        if (!window.confirm(`Remove audio source '${sourceId}'?`)) return;
        try {
            const res = await fetch(`/api/audio/sources/device/${encodeURIComponent(sourceId)}`, { method: 'DELETE' });
            const data = await res.json();
            if (data && data.ok && data.status) _renderSources(data.status);
        } catch (_) {}
    }

    // ── Browser / Phone Continuous Web Satellite (WAV burst encoder + echoCancellation) ──
    function _encodeWavPCM16(floatChunks, sampleRate) {
        let totalLen = 0;
        for (const c of floatChunks) totalLen += c.length;
        const buf = new ArrayBuffer(44 + totalLen * 2);
        const view = new DataView(buf);
        const writeStr = (off, s) => { for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i)); };
        writeStr(0, 'RIFF');
        view.setUint32(4, 36 + totalLen * 2, true);
        writeStr(8, 'WAVE');
        writeStr(12, 'fmt ');
        view.setUint32(16, 16, true);
        view.setUint16(20, 1, true);
        view.setUint16(22, 1, true);
        view.setUint32(24, sampleRate, true);
        view.setUint32(28, sampleRate * 2, true);
        view.setUint16(32, 2, true);
        view.setUint16(34, 16, true);
        writeStr(36, 'data');
        view.setUint32(40, totalLen * 2, true);
        let offset = 44;
        for (const chunk of floatChunks) {
            for (let i = 0; i < chunk.length; i++, offset += 2) {
                const s = Math.max(-1, Math.min(1, chunk[i]));
                view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
            }
        }
        return new Blob([buf], { type: 'audio/wav' });
    }

    async function _uploadBurst(chunks) {
        if (_satUploading || !chunks.length) return;
        _satUploading = true;
        try {
            const wav = _encodeWavPCM16(chunks, _satSampleRate);
            const fd = new FormData();
            fd.append('audio_file', wav, 'satellite.wav');
            fd.append('source_id', _getSatId());
            fd.append('source_label', _getSatName());
            fd.append('source_kind', 'web_satellite');
            await fetch('/api/audio/sources/ingest', { method: 'POST', body: fd });
            asRefreshSources();
        } catch (_) {}
        finally {
            _satUploading = false;
        }
    }

    function _updateSatUI() {
        const pill = document.getElementById('as-sat-pill');
        const btn = document.getElementById('as-sat-toggle-btn');
        if (pill) {
            pill.className = _satActive ? 'badge-pill badge-ok' : 'badge-pill badge-neutral';
            pill.textContent = _satActive ? `Web Satellite: ON (${_getSatName()})` : 'Web Satellite: OFF';
        }
        if (btn) {
            btn.className = _satActive ? 'btn btn-danger btn-sm' : 'btn btn-secondary btn-sm';
            btn.innerHTML = _satActive ? '<i class="fas fa-stop"></i> Stop Satellite' : '<i class="fas fa-broadcast-tower"></i> Start Satellite';
        }
    }

    async function _stopSatellite() {
        _satActive = false;
        _satChunks = [];
        _satSpeaking = false;
        _satSilenceMs = 0;
        try { if (_satProc) { _satProc.disconnect(); _satProc = null; } } catch (_) {}
        try { if (_satCtx) { await _satCtx.close(); _satCtx = null; } } catch (_) {}
        try { if (_satStream) { _satStream.getTracks().forEach((t) => t.stop()); _satStream = null; } } catch (_) {}
        _updateSatUI();
    }

    async function asToggleWebSatellite() {
        if (_satActive) {
            await _stopSatellite();
            return;
        }
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
            if (typeof window.showToast === 'function') {
                window.showToast('Browser mic capture requires HTTPS or localhost.', 4000, 'warning');
            }
            return;
        }
        try {
            _satStream = await navigator.mediaDevices.getUserMedia({
                audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
            });
            const AudioCtx = window.AudioContext || window.webkitAudioContext;
            _satCtx = new AudioCtx();
            _satSampleRate = _satCtx.sampleRate || 16000;
            const src = _satCtx.createMediaStreamSource(_satStream);
            _satProc = _satCtx.createScriptProcessor(4096, 1, 1);
            const bufMs = (4096 / _satSampleRate) * 1000;

            _satProc.onaudioprocess = (ev) => {
                if (!_satActive) return;
                const data = ev.inputBuffer.getChannelData(0);
                let sum = 0;
                for (let i = 0; i < data.length; i++) sum += data[i] * data[i];
                const rms = Math.sqrt(sum / data.length);
                if (rms > 0.025) {
                    _satSpeaking = true;
                    _satSilenceMs = 0;
                    _satChunks.push(new Float32Array(data));
                    if (_satChunks.length > 60) {
                        const flush = _satChunks.splice(0, _satChunks.length);
                        _satSpeaking = false;
                        _uploadBurst(flush);
                    }
                } else if (_satSpeaking) {
                    _satChunks.push(new Float32Array(data));
                    _satSilenceMs += bufMs;
                    if (_satSilenceMs >= 750) {
                        const flush = _satChunks.splice(0, _satChunks.length);
                        _satSpeaking = false;
                        _satSilenceMs = 0;
                        if (flush.length >= 2) _uploadBurst(flush);
                    }
                }
            };
            src.connect(_satProc);
            _satProc.connect(_satCtx.destination);
            _satActive = true;
            _updateSatUI();
            if (typeof window.showToast === 'function') {
                window.showToast(`Web Satellite ON (${_getSatName()}) with echo cancellation!`, 3200, 'info');
            }
        } catch (err) {
            await _stopSatellite();
            if (typeof window.showToast === 'function') {
                window.showToast('Mic permission denied: ' + (err.message || err), 4000, 'error');
            }
        }
    }

    function _initAudioSourcesUI() {
        const nameEl = document.getElementById('as-sat-name');
        if (nameEl && !nameEl.value) nameEl.value = _getSatName();
        _updateSatUI();
        asRefreshSources();
    }

    window.asRefreshSources = asRefreshSources;
    window.asSelectLocalMic = asSelectLocalMic;
    window.asToggleAddForm = asToggleAddForm;
    window.asSaveNewDevice = asSaveNewDevice;
    window.asDeleteDevice = asDeleteDevice;
    window.asToggleWebSatellite = asToggleWebSatellite;
    window.initAudioSourcesUI = _initAudioSourcesUI;

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => setTimeout(_initAudioSourcesUI, 300));
    } else {
        setTimeout(_initAudioSourcesUI, 300);
    }
    window.addEventListener('pagehide', _stopSatellite);
})();
