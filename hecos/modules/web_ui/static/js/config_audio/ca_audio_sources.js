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
    const SAT_LOCK_KEY = 'hecos_audio_sat_lock';
    const SAT_AUTO_KEY = 'hecos_audio_sat_autostart';
    const SAT_OUTPUT_KEY = 'hecos_audio_sat_output';
    const VALID_OUTPUTS = ['both', 'satellite', 'server', 'silent'];

    let _satActive = false;
    let _satStream = null;
    let _satCtx = null;
    let _satProc = null;
    let _satChunks = [];
    let _satSpeaking = false;
    let _satSilenceMs = 0;
    let _satSampleRate = 16000;
    let _satUploading = false;
    let _satHeartbeatTimer = null;
    let _resumeBannerEl = null;
    let _resumeGestureBound = false;
    let _satOutputMutedUntil = 0;
    let _playedClipIds = new Set();
    let _satAudioUnlocked = false;
    let _satAudioEl = null; // Reusable HTMLAudioElement for mobile Safari autoplay rules
    let _satAudioQueue = Promise.resolve();

    function _getSatOutput() {
        try {
            const v = String(localStorage.getItem(SAT_OUTPUT_KEY) || 'both').toLowerCase();
            return VALID_OUTPUTS.includes(v) ? v : 'both';
        } catch (_) {
            return 'both';
        }
    }

    function _setSatOutputLocal(mode) {
        const clean = VALID_OUTPUTS.includes(String(mode || '').toLowerCase()) ? String(mode).toLowerCase() : 'both';
        try { localStorage.setItem(SAT_OUTPUT_KEY, clean); } catch (_) {}
        const sel = document.getElementById('as-sat-output');
        if (sel) sel.value = clean;
        return clean;
    }

    function _ensureSatAudioEl() {
        if (!_satAudioEl) {
            _satAudioEl = new Audio();
            _satAudioEl.playsInline = true;
            _satAudioEl.preload = 'auto';
        }
        return _satAudioEl;
    }

    function _unlockMobileAudio() {
        if (_satAudioUnlocked) return;
        try {
            const a = _ensureSatAudioEl();
            a.src = 'data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA';
            a.volume = 0.01;
            const p = a.play();
            if (p && typeof p.then === 'function') {
                p.then(() => { _satAudioUnlocked = true; }).catch(() => {});
            } else {
                _satAudioUnlocked = true;
            }
        } catch (_) {}
        try {
            if (_satCtx && _satCtx.state === 'suspended') {
                _satCtx.resume().catch(() => {});
            }
        } catch (_) {}
    }

    function _rememberClipId(key) {
        if (!key) return false;
        if (_playedClipIds.has(key)) return true;
        _playedClipIds.add(key);
        if (_playedClipIds.size > 60) {
            const first = _playedClipIds.values().next().value;
            _playedClipIds.delete(first);
        }
        return false;
    }

    async function _playViaWebAudio(url) {
        if (!_satCtx || _satCtx.state === 'closed') return false;
        try {
            if (_satCtx.state === 'suspended') {
                await _satCtx.resume();
            }
            const resp = await fetch(url, { credentials: 'same-origin', cache: 'no-store' });
            if (!resp.ok) return false;
            const arr = await resp.arrayBuffer();
            const audioBuf = await _satCtx.decodeAudioData(arr);
            return await new Promise((resolve) => {
                const srcNode = _satCtx.createBufferSource();
                const gainNode = _satCtx.createGain();
                gainNode.gain.value = (typeof window.globalTTSVolume === 'number')
                    ? Math.max(0, Math.min(1, window.globalTTSVolume))
                    : 1.0;
                srcNode.buffer = audioBuf;
                srcNode.connect(gainNode);
                gainNode.connect(_satCtx.destination);
                const durMs = Math.max(500, Math.ceil((audioBuf.duration || 1) * 1000));
                _satOutputMutedUntil = Math.max(_satOutputMutedUntil, Date.now() + durMs + 700);
                srcNode.onended = () => {
                    _satOutputMutedUntil = Math.max(_satOutputMutedUntil, Date.now() + 700);
                    resolve(true);
                };
                srcNode.start(0);
            });
        } catch (err) {
            console.debug('[Satellite Audio] WebAudio playback failed:', err);
            return false;
        }
    }

    async function _playUrlOnce(url) {
        if (!url) return;
        // Prefer the already-unlocked Web Audio AudioContext first (reliable async playback on iOS Safari!)
        if (_satCtx && _satCtx.state !== 'closed') {
            const ok = await _playViaWebAudio(url);
            if (ok) return;
        }
        // Fallback to single reusable HTMLAudioElement (unlocked on Start Satellite gesture)
        await new Promise((resolve) => {
            try {
                const audio = _ensureSatAudioEl();
                audio.pause();
                audio.src = url;
                audio.volume = (typeof window.globalTTSVolume === 'number')
                    ? Math.max(0, Math.min(1, window.globalTTSVolume))
                    : 1.0;
                const finish = () => {
                    _satOutputMutedUntil = Math.max(_satOutputMutedUntil, Date.now() + 700);
                    resolve();
                };
                audio.onended = finish;
                audio.onerror = finish;
                // Shorter conservative fallback window (WebAudio path uses exact buffer duration)
                _satOutputMutedUntil = Math.max(_satOutputMutedUntil, Date.now() + 2500);
                const p = audio.play();
                if (p && typeof p.catch === 'function') {
                    p.catch((err) => {
                        console.debug('[Satellite Audio] HTMLAudioElement blocked/failed:', err);
                        finish();
                    });
                }
            } catch (_) {
                resolve();
            }
        });
    }

    function _enqueueSatellitePlayback(payload) {
        if (!payload || !payload.audio_url && !payload.chime_url) return;
        const target = String(payload.target_source_id || '*');
        if (target !== '*' && target !== _getSatId()) return;
        const dedupKey = payload.clip_id || payload.audio_url || payload.chime_url;
        if (_rememberClipId(dedupKey)) return;
        _satAudioQueue = _satAudioQueue.then(async () => {
            if (payload.chime_url) await _playUrlOnce(payload.chime_url);
            if (payload.audio_url) await _playUrlOnce(payload.audio_url);
        }).catch(() => {});
    }

    function _bindSatelliteSSE() {
        window._hecosSSEHandlers = window._hecosSSEHandlers || {};
        window._hecosSSEHandlers['satellite_audio_play'] = function (ev) {
            const d = (ev && ev.data) || ev || {};
            _enqueueSatellitePlayback(d);
        };
    }

    function _isSatLockEnabled() {
        try {
            const v = localStorage.getItem(SAT_LOCK_KEY);
            return v === null ? true : v === '1';
        } catch (_) {
            return true;
        }
    }

    function _setSatAutoStart(on) {
        try {
            if (on) localStorage.setItem(SAT_AUTO_KEY, '1');
            else localStorage.removeItem(SAT_AUTO_KEY);
        } catch (_) {}
    }

    function _shouldSatAutoStart() {
        try {
            return _isSatLockEnabled() && localStorage.getItem(SAT_AUTO_KEY) === '1';
        } catch (_) {
            return false;
        }
    }

    function _hideResumeBanner() {
        if (_resumeBannerEl) {
            try { _resumeBannerEl.remove(); } catch (_) {}
            _resumeBannerEl = null;
        }
    }

    function _showResumeBanner() {
        if (_resumeBannerEl || _satActive) return;
        const div = document.createElement('div');
        div.id = 'as-sat-resume-banner';
        div.style.cssText = 'position:fixed; bottom:18px; left:50%; transform:translateX(-50%); z-index:9999; background:linear-gradient(135deg,#0ea5e9,#6366f1); color:#fff; padding:9px 15px; border-radius:999px; font-size:12px; font-weight:600; display:flex; align-items:center; gap:9px; box-shadow:0 8px 24px rgba(0,0,0,0.45); cursor:pointer; max-width:92vw;';
        div.innerHTML = `<i class="fas fa-broadcast-tower"></i><span>Tap to resume Satellite (${_esc(_getSatName())})</span><button type="button" style="background:rgba(0,0,0,0.28); border:none; color:#fff; border-radius:999px; padding:2px 8px; font-size:11px; cursor:pointer;" title="Cancel auto-resume">Off</button>`;
        div.addEventListener('click', (ev) => {
            if (ev.target && ev.target.tagName === 'BUTTON') {
                ev.stopPropagation();
                _setSatAutoStart(false);
                _hideResumeBanner();
                return;
            }
            _hideResumeBanner();
            _unlockMobileAudio();
            _startSatellite(false);
        });
        document.body.appendChild(div);
        _resumeBannerEl = div;
        if (!_resumeGestureBound) {
            _resumeGestureBound = true;
            const onFirstTap = () => {
                _resumeGestureBound = false;
                document.removeEventListener('pointerdown', onFirstTap, true);
                if (_shouldSatAutoStart() && !_satActive) {
                    _hideResumeBanner();
                    _startSatellite(false);
                }
            };
            document.addEventListener('pointerdown', onFirstTap, true);
        }
    }

    async function _sendHeartbeat(starting) {
        try {
            const res = await fetch('/api/audio/sources/heartbeat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    source_id: _getSatId(),
                    source_label: _getSatName(),
                    source_kind: 'web_satellite',
                    locked: _isSatLockEnabled(),
                    starting: Boolean(starting),
                    audio_output: _getSatOutput(),
                }),
            });
            if (!res.ok) return;
            const data = await res.json();
            if (data && data.audio_output && VALID_OUTPUTS.includes(data.audio_output)) {
                _setSatOutputLocal(data.audio_output);
            }
            if (data && data.disconnect) {
                await _stopSatellite(true);
                if (typeof window.showToast === 'function') {
                    window.showToast('Satellite unlocked/disconnected remotely.', 3200, 'warning');
                }
            }
        } catch (_) {}
    }

    function _startHeartbeat() {
        if (_satHeartbeatTimer) clearInterval(_satHeartbeatTimer);
        _satHeartbeatTimer = setInterval(() => {
            if (_satActive) _sendHeartbeat(false);
        }, 10000);
    }

    function _stopHeartbeat() {
        if (_satHeartbeatTimer) {
            clearInterval(_satHeartbeatTimer);
            _satHeartbeatTimer = null;
        }
    }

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
        let activeMicObj = null;
        if (micSel) {
            micSel.innerHTML = mics.map((m) => {
                if (m.id === activeId) activeMicObj = m;
                const kindTag = m.kind && m.kind !== 'local' ? m.kind.toUpperCase() : (m.is_default ? 'Default' : '');
                const warnTag = m.likely_unavailable ? 'WDM-KS · may fail' : '';
                const tags = [kindTag, warnTag].filter(Boolean).join(' · ');
                const suffix = tags ? ` [${tags}]` : '';
                const sel = m.id === activeId ? ' selected' : '';
                return `<option value="${_esc(m.id)}"${sel}>${_esc(m.name)}${_esc(suffix)}</option>`;
            }).join('');
        }
        if (infoEl) {
            const count = Math.max(0, mics.length - 1);
            if (activeMicObj && activeMicObj.likely_unavailable) {
                infoEl.innerHTML = `<span style="color:#fbbf24;">&#9888; ${_esc(activeMicObj.name)} uses ${_esc(activeMicObj.host_api || 'WDM-KS')}, which often cannot be opened directly on Windows (e.g. Bluetooth HFP outside an active call). If it fails, Hecos falls back to the OS default mic. For a phone mic, prefer Web Satellite.</span>`;
            } else {
                infoEl.textContent = `${count} local input device(s) detected dynamically. Auto-falls back to OS default if unplugged.`;
            }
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
                    const unlockBtn = (d.online || d.locked)
                        ? `<button type="button" class="btn btn-danger btn-sm" style="padding:2px 7px; font-size:10px;" onclick="window.asDisconnectDevice('${_esc(d.id)}')" title="Unlock &amp; stop this satellite remotely from here"><i class="fas fa-unlink"></i> Unlock</button>`
                        : '';
                    const lockBadge = d.locked ? '<span class="badge-pill badge-ok" style="font-size:9.5px;" title="Auto-reconnect lock enabled on this device"><i class="fas fa-lock"></i> LOCKED</span>' : '';
                    const tokBadge = d.has_token ? '<span class="badge-pill badge-ok" style="font-size:9.5px;">TOKEN</span>' : '';
                    const curOut = VALID_OUTPUTS.includes(d.audio_output) ? d.audio_output : 'both';
                    const outSel = `<select style="height:24px; font-size:10.5px; padding:0 5px; width:auto;" title="Reply audio output routing for this satellite" onchange="window.asSetDeviceOutput('${_esc(d.id)}', this.value)">
                        <option value="both"${curOut === 'both' ? ' selected' : ''}>Both (Satellite + Server)</option>
                        <option value="satellite"${curOut === 'satellite' ? ' selected' : ''}>Satellite Only</option>
                        <option value="server"${curOut === 'server' ? ' selected' : ''}>Server Speakers</option>
                        <option value="silent"${curOut === 'silent' ? ' selected' : ''}>Silent</option>
                    </select>`;
                    return `<div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; padding:7px 10px; border:1px solid var(--border); border-radius:7px; background:rgba(0,0,0,0.2);">
                        <div style="display:flex; align-items:center; gap:8px; min-width:0; flex-wrap:wrap;">
                            <span style="width:8px; height:8px; border-radius:50%; background:${dotCol}; flex-shrink:0;" title="${stateLbl}"></span>
                            <strong style="color:var(--text);">${_esc(d.name)}</strong>
                            <code style="font-size:10px; color:var(--muted);">${_esc(d.id)}</code>
                            <span class="badge-pill badge-neutral" style="font-size:9.5px;">${_esc(d.kind)}</span>
                            ${lockBadge}
                            ${tokBadge}
                        </div>
                        <div style="display:flex; align-items:center; gap:8px; font-size:10.5px; color:var(--muted); flex-wrap:wrap;">
                            <span>${_esc(perms)}</span>
                            ${outSel}
                            <span>${d.event_count || 0} evt</span>
                            ${unlockBtn}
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
            audio_output: document.getElementById('as-new-output')?.value || 'both',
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

    async function asDisconnectDevice(sourceId) {
        try {
            const res = await fetch(`/api/audio/sources/device/${encodeURIComponent(sourceId)}/disconnect`, { method: 'POST' });
            const data = await res.json();
            if (data && data.ok) {
                if (sourceId === _getSatId()) await _stopSatellite(true);
                if (data.status) _renderSources(data.status);
                if (typeof window.showToast === 'function') {
                    window.showToast(`Remote unlock sent to '${sourceId}'.`, 2600, 'info');
                }
            }
        } catch (_) {}
    }

    function asToggleSatLock(checked) {
        const on = Boolean(checked);
        try { localStorage.setItem(SAT_LOCK_KEY, on ? '1' : '0'); } catch (_) {}
        if (!on) _setSatAutoStart(false);
        else if (_satActive) _setSatAutoStart(true);
        if (_satActive) _sendHeartbeat(false);
        _updateSatUI();
    }

    async function asSetDeviceOutput(sourceId, mode) {
        const clean = VALID_OUTPUTS.includes(String(mode || '').toLowerCase()) ? String(mode).toLowerCase() : 'both';
        if (sourceId === _getSatId()) _setSatOutputLocal(clean);
        try {
            const res = await fetch(`/api/audio/sources/device/${encodeURIComponent(sourceId)}/output`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ audio_output: clean }),
            });
            const data = await res.json();
            if (data && data.ok && data.status) {
                _renderSources(data.status);
                if (typeof window.showToast === 'function') {
                    window.showToast(`Audio output for '${sourceId}': ${clean}`, 2200, 'info');
                }
            }
        } catch (_) {}
    }

    async function asSetSatOutput(mode) {
        const clean = _setSatOutputLocal(mode);
        await asSetDeviceOutput(_getSatId(), clean);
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
            const res = await fetch('/api/audio/sources/ingest', { method: 'POST', body: fd });
            if (res.ok) {
                const payload = await res.json();
                if (payload && payload.disconnect) {
                    await _stopSatellite(true);
                    if (typeof window.showToast === 'function') {
                        window.showToast('Satellite unlocked/disconnected remotely.', 3200, 'warning');
                    }
                    return;
                }
                if (payload && (payload.audio_url || payload.chime_url)) {
                    _enqueueSatellitePlayback({
                        target_source_id: _getSatId(),
                        audio_url: payload.audio_url,
                        chime_url: payload.chime_url,
                        clip_id: payload.clip_id,
                    });
                }
            }
            asRefreshSources();
        } catch (_) {}
        finally {
            _satUploading = false;
        }
    }

    function _updateSatUI() {
        const pill = document.getElementById('as-sat-pill');
        const btn = document.getElementById('as-sat-toggle-btn');
        const lockChk = document.getElementById('as-sat-lock');
        if (lockChk) lockChk.checked = _isSatLockEnabled();
        if (pill) {
            const lockedSuffix = (_satActive && _isSatLockEnabled()) ? ' · LOCKED' : '';
            pill.className = _satActive ? 'badge-pill badge-ok' : 'badge-pill badge-neutral';
            pill.textContent = _satActive ? `Web Satellite: ON (${_getSatName()}${lockedSuffix})` : 'Web Satellite: OFF';
        }
        if (btn) {
            btn.className = _satActive ? 'btn btn-danger btn-sm' : 'btn btn-secondary btn-sm';
            btn.innerHTML = _satActive ? '<i class="fas fa-stop"></i> Stop Satellite' : '<i class="fas fa-broadcast-tower"></i> Start Satellite';
        }
    }

    async function _stopSatellite(clearAutoStart) {
        _satActive = false;
        _satChunks = [];
        _satSpeaking = false;
        _satSilenceMs = 0;
        _stopHeartbeat();
        if (clearAutoStart) _setSatAutoStart(false);
        _hideResumeBanner();
        try { if (_satProc) { _satProc.disconnect(); _satProc = null; } } catch (_) {}
        try { if (_satCtx) { await _satCtx.close(); _satCtx = null; } } catch (_) {}
        try { if (_satStream) { _satStream.getTracks().forEach((t) => t.stop()); _satStream = null; } } catch (_) {}
        _updateSatUI();
    }

    async function _startSatellite(isAutoAttempt) {
        if (_satActive) return;
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
            if (!isAutoAttempt && typeof window.showToast === 'function') {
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
            if (_satCtx.state === 'suspended') {
                try { await _satCtx.resume(); } catch (_) {}
            }
            _satSampleRate = _satCtx.sampleRate || 16000;
            const src = _satCtx.createMediaStreamSource(_satStream);
            _satProc = _satCtx.createScriptProcessor(4096, 1, 1);
            const bufMs = (4096 / _satSampleRate) * 1000;

            _satProc.onaudioprocess = (ev) => {
                if (!_satActive) return;
                // Avoid uploading our own spoken reply playing right on this phone's speaker
                if (Date.now() < _satOutputMutedUntil) {
                    _satChunks = [];
                    _satSpeaking = false;
                    _satSilenceMs = 0;
                    return;
                }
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
            _hideResumeBanner();
            if (_isSatLockEnabled()) _setSatAutoStart(true);
            await _sendHeartbeat(!isAutoAttempt);
            _startHeartbeat();
            _updateSatUI();
            if (!isAutoAttempt && typeof window.showToast === 'function') {
                window.showToast(`Web Satellite ON (${_getSatName()}) with echo cancellation!`, 3200, 'info');
            }
        } catch (err) {
            await _stopSatellite(false);
            if (isAutoAttempt) {
                // iOS Safari/mobile browsers require a user tap before reopening mic on cold load
                _showResumeBanner();
            } else if (typeof window.showToast === 'function') {
                window.showToast('Mic permission denied: ' + (err.message || err), 4000, 'error');
            }
        }
    }

    async function asToggleWebSatellite() {
        _unlockMobileAudio();
        if (_satActive) {
            await _stopSatellite(true);
            return;
        }
        await _startSatellite(false);
    }

    let _sourcesPollTimer = null;

    function _startSourcesAutoRefresh() {
        if (_sourcesPollTimer) return;
        _sourcesPollTimer = setInterval(() => {
            if (document.hidden) return;
            const card = document.getElementById('audio-sources-card');
            if (card && card.offsetParent !== null) {
                asRefreshSources();
            }
        }, 5000);
    }

    function _initAudioSourcesUI() {
        _bindSatelliteSSE();
        const nameEl = document.getElementById('as-sat-name');
        if (nameEl && !nameEl.value) nameEl.value = _getSatName();
        _setSatOutputLocal(_getSatOutput());
        _updateSatUI();
        asRefreshSources();
        _startSourcesAutoRefresh();
        if (_shouldSatAutoStart() && !_satActive) {
            _startSatellite(true);
        }
    }

    window.asRefreshSources = asRefreshSources;
    window.asSelectLocalMic = asSelectLocalMic;
    window.asToggleAddForm = asToggleAddForm;
    window.asSaveNewDevice = asSaveNewDevice;
    window.asDeleteDevice = asDeleteDevice;
    window.asDisconnectDevice = asDisconnectDevice;
    window.asToggleSatLock = asToggleSatLock;
    window.asSetSatOutput = asSetSatOutput;
    window.asSetDeviceOutput = asSetDeviceOutput;
    window.asToggleWebSatellite = asToggleWebSatellite;
    window.initAudioSourcesUI = _initAudioSourcesUI;

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => setTimeout(_initAudioSourcesUI, 300));
    } else {
        setTimeout(_initAudioSourcesUI, 300);
    }
    // Preserve autostart flag across reload/close when "Keep locked" is ON
    window.addEventListener('pagehide', () => _stopSatellite(!_isSatLockEnabled()));
})();
