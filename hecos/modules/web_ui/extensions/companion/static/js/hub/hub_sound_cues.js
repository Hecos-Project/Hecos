/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_sound_cues.js
 * Dynamic sound dropdown loader, live preview tester, safe uploader, and
 * compact 4-tier Sound Defaults modal (Event -> Category -> Severity -> Default).
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    let _sounds = [];
    let _soundCfg = {
        enabled: true,
        volume: 0.85,
        max_duration_sec: 5,
        default_sound: 'Default_System_Alert.mp3',
        respect_quiet_hours: true,
        severity_sounds: {},
        category_sounds: {},
    };
    let _loaded = false;
    let _previewAudio = null;
    let _previewSeq = 0;
    let _serverPreviewActive = false;
    const _MUTE_TOKENS = new Set(['none', 'mute', 'muted', 'off', 'silent']);

    function _esc(s) {
        return String(s ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function _toast(msg, type) {
        if (typeof window.showToast === 'function') window.showToast(msg, type || 'info');
    }

    async function ensureLoaded(force = false) {
        if (_loaded && !force) return { sounds: _sounds, config: _soundCfg };
        try {
            const res = await fetch('/api/ext/companion/sounds', { cache: 'no-store' });
            const data = await res.json();
            if (res.ok && data.ok) {
                _sounds = Array.isArray(data.sounds) ? data.sounds : [];
                if (data.config && typeof data.config === 'object') _soundCfg = data.config;
                _loaded = true;
            }
        } catch (_) {}
        return { sounds: _sounds, config: _soundCfg };
    }

    function _buildOptionsHtml(selectedVal, includeInherit = true) {
        const cur = String(selectedVal || '');
        const head = includeInherit
            ? `<option value=""${cur === '' ? ' selected' : ''}>Inherit (Category → Severity → Default)</option>`
            : '';
        const muteOpt = `<option value="none"${cur === 'none' ? ' selected' : ''}>Mute (none)</option>`;
        const items = _sounds.map((s) => {
            const durTxt = s.duration_label ? ` · ${s.duration_label}${s.is_long ? ' ⚠' : ''}` : '';
            return `<option value="${_esc(s.filename)}"${cur === s.filename ? ' selected' : ''}>${_esc(s.label)} (${_esc(s.ext.toUpperCase())}${_esc(durTxt)})</option>`;
        }).join('');
        return head + muteOpt + items;
    }

    async function populateEventEditorSelect(selectedVal = '') {
        await ensureLoaded(false);
        const sel = document.getElementById('cmp-ev-sound-file');
        if (!sel) return;
        sel.innerHTML = _buildOptionsHtml(selectedVal, true);
        sel.value = selectedVal || '';
        if (NS.SoundPlayer && typeof NS.SoundPlayer.syncFromSelect === 'function') {
            NS.SoundPlayer.syncFromSelect();
        }
    }

    function _resolveEffectiveSound(soundFile, opts = {}) {
        const raw = String(soundFile || '').trim();
        if (raw) return _MUTE_TOKENS.has(raw.toLowerCase()) ? '' : raw;
        const cat = String(opts.category || '').trim().toLowerCase();
        const sev = String(opts.severity || 'info').trim().toLowerCase();
        const catMap = _soundCfg.category_sounds || {};
        if (cat && catMap[cat]) {
            const c = String(catMap[cat]).trim();
            return _MUTE_TOKENS.has(c.toLowerCase()) ? '' : c;
        }
        const sevMap = _soundCfg.severity_sounds || {};
        if (sev && sevMap[sev]) {
            const s = String(sevMap[sev]).trim();
            return _MUTE_TOKENS.has(s.toLowerCase()) ? '' : s;
        }
        const d = String(_soundCfg.default_sound || '').trim();
        return (!d || _MUTE_TOKENS.has(d.toLowerCase())) ? '' : d;
    }

    function _stopBrowserAudio() {
        if (_previewAudio) {
            try {
                _previewAudio.pause();
                _previewAudio.currentTime = 0;
                _previewAudio.src = '';
            } catch (_) {}
            _previewAudio = null;
        }
    }

    async function stopSound(silent = false) {
        _previewSeq += 1;
        const hadBrowserAudio = Boolean(_previewAudio);
        _stopBrowserAudio();
        if (NS.SoundPlayer && typeof NS.SoundPlayer.stop === 'function') {
            NS.SoundPlayer.stop();
        }
        const hadServerAudio = _serverPreviewActive;
        _serverPreviewActive = false;
        try {
            if (hadServerAudio || !hadBrowserAudio) {
                await fetch('/api/ext/companion/sounds/stop', { method: 'POST' });
            }
            if (!silent) _toast('Sound preview stopped.', 'info');
        } catch (_) {
            if (!silent && (hadBrowserAudio || hadServerAudio)) _toast('Sound preview stopped.', 'info');
        }
    }

    async function testSound(soundFile, opts = {}) {
        const mySeq = ++_previewSeq;
        _stopBrowserAudio();
        if (_serverPreviewActive) {
            _serverPreviewActive = false;
            fetch('/api/ext/companion/sounds/stop', { method: 'POST' }).catch(() => {});
        }
        await ensureLoaded(false);
        if (mySeq !== _previewSeq) return;

        const resolved = _resolveEffectiveSound(soundFile, opts);
        if (!resolved) {
            _toast('No sound selected or sound is muted.', 'info');
            return;
        }

        const rawVol = opts.volume !== undefined ? Number(opts.volume) : Number(_soundCfg.volume ?? 0.85);
        const vol = Number.isFinite(rawVol) ? Math.max(0, Math.min(1, rawVol)) : 0.85;
        if (vol <= 0) {
            _toast('Sound volume is 0% (muted).', 'info');
            return;
        }

        // Primary preview path: HTML5 Audio from the authenticated endpoint (works on desktop & mobile, zero SDL conflicts)
        try {
            const url = `/api/ext/companion/sounds/file/${encodeURIComponent(resolved)}?t=${Date.now()}`;
            const audio = new Audio(url);
            audio.volume = vol;
            _previewAudio = audio;
            audio.addEventListener('ended', () => {
                if (_previewAudio === audio) _previewAudio = null;
            }, { once: true });
            await audio.play();
            if (mySeq !== _previewSeq) {
                if (_previewAudio === audio) _stopBrowserAudio();
                return;
            }
            _toast(`Playing: ${resolved}`, 'info');
            return;
        } catch (browserErr) {
            if (_previewAudio) _stopBrowserAudio();
            if (mySeq !== _previewSeq || (browserErr && browserErr.name === 'AbortError')) {
                return;
            }
            // Fallback to server-side PC speaker playback if browser audio failed/blocked
            try {
                const body = {
                    sound_file: resolved,
                    category: opts.category || '',
                    severity: opts.severity || 'info',
                    volume: vol,
                };
                const res = await fetch('/api/ext/companion/sounds/test', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(body),
                });
                const data = await res.json();
                if (!res.ok || !data.ok) {
                    _toast(data.error || `Could not play sound (${browserErr.message || browserErr})`, 'error');
                    return;
                }
                _serverPreviewActive = true;
                _toast(`Playing (PC): ${data.played}`, 'info');
            } catch (err) {
                _toast(`Sound test error: ${err.message || err}`, 'error');
            }
        }
    }

    async function companionTestSelectedSound() {
        const sel = document.getElementById('cmp-ev-sound-file');
        const cat = document.getElementById('cmp-ev-category')?.value || '';
        const sev = document.getElementById('cmp-ev-severity')?.value || 'info';
        await testSound(sel ? sel.value : '', { category: cat, severity: sev });
    }

    function companionTriggerSoundUpload(targetSelectId = 'cmp-ev-sound-file') {
        const inp = document.createElement('input');
        inp.type = 'file';
        inp.accept = '.wav,.mp3,.ogg';
        inp.onchange = async () => {
            const file = inp.files && inp.files[0];
            if (!file) return;
            const fd = new FormData();
            fd.append('file', file);
            try {
                const res = await fetch('/api/ext/companion/sounds/upload', { method: 'POST', body: fd });
                const data = await res.json();
                if (!res.ok || !data.ok) {
                    _toast(data.error || 'Upload failed', 'error');
                    return;
                }
                _sounds = Array.isArray(data.sounds) ? data.sounds : _sounds;
                _loaded = true;
                const sel = document.getElementById(targetSelectId);
                if (sel) {
                    sel.innerHTML = _buildOptionsHtml(data.filename, true);
                    sel.value = data.filename;
                }
                _toast(`Uploaded sound: ${data.filename}`, 'success');
            } catch (err) {
                _toast(`Upload error: ${err.message || err}`, 'error');
            }
        };
        inp.click();
    }

    async function companionOpenSoundDefaults() {
        await ensureLoaded(true);
        let bg = document.getElementById('cmp-sound-defaults-modal');
        if (!bg) {
            bg = document.createElement('div');
            bg.id = 'cmp-sound-defaults-modal';
            bg.className = 'hecos-modal-bg';
            bg.style.zIndex = '10040';
            document.body.appendChild(bg);
            bg.addEventListener('click', (e) => {
                if (e.target === bg) {
                    stopSound(true);
                    bg.classList.remove('show');
                }
            });
        }

        const catDefs = (NS.DEFAULT_CATEGORIES || {});
        const catIds = Object.keys(catDefs);
        const sevSounds = _soundCfg.severity_sounds || {};
        const catSounds = _soundCfg.category_sounds || {};

        const catRows = catIds.map((cid) => {
            const label = (catDefs[cid] && catDefs[cid].label_en) || cid;
            return `
                <div style="display:flex; align-items:center; gap:8px;">
                    <span style="width:180px; font-size:11.5px; color:var(--text-soft, #cbd5e1);">${_esc(label)}</span>
                    <select class="cmp-sd-cat" data-cat="${_esc(cid)}" style="flex:1;" onchange="window.companionStopSound(true)">
                        ${_buildOptionsHtml(catSounds[cid] || '', true)}
                    </select>
                    <button type="button" class="btn btn-secondary btn-sm" onclick="window.companionTestSoundById(this.previousElementSibling.value, {category:'${_esc(cid)}'})"><i class="fas fa-play"></i></button>
                </div>`;
        }).join('');

        bg.innerHTML = `
            <div class="cmp-modal-card" role="dialog" aria-modal="true" style="max-width:700px; width:94vw;">
                <div class="cmp-modal-head">
                    <div class="cmp-sec-title" style="margin:0;">
                        <i class="fas fa-music" style="color:var(--accent);"></i>
                        <span>Sound Channel Defaults (<code>sound_cue</code>)</span>
                    </div>
                    <button type="button" class="btn-icon" onclick="window.companionStopSound(true); document.getElementById('cmp-sound-defaults-modal').classList.remove('show')" title="Close"><i class="fas fa-times"></i></button>
                </div>

                <div class="cmp-modal-body" style="max-height:70vh; overflow-y:auto;">
                    <div style="font-size:11.5px; color:var(--muted); margin-bottom:12px;">
                        Priority: <strong>Single Event</strong> → <strong>Category</strong> → <strong>Severity</strong> → <strong>Global Default</strong>. Choose <code>Mute (none)</code> to silence any tier.
                    </div>

                    <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-bottom:12px;">
                        <label style="display:flex; align-items:center; gap:8px; font-size:12px; cursor:pointer;">
                            <input type="checkbox" id="cmp-sd-enabled" ${_soundCfg.enabled !== false ? 'checked' : ''}> Master Sound Channel Enabled
                        </label>
                        <label style="display:flex; align-items:center; gap:8px; font-size:12px; cursor:pointer;">
                            <input type="checkbox" id="cmp-sd-qh" ${_soundCfg.respect_quiet_hours !== false ? 'checked' : ''}> Respect Quiet Hours (non-critical)
                        </label>
                    </div>

                    <div style="display:grid; grid-template-columns:1fr 190px; gap:10px; margin-bottom:10px; align-items:end;">
                        <div class="cmp-field" style="margin:0;">
                            <label>Volume: <span id="cmp-sd-vol-lbl">${Math.round(Number(_soundCfg.volume ?? 0.85) * 100)}%</span></label>
                            <input type="range" id="cmp-sd-volume" min="0" max="1" step="0.05" value="${Number(_soundCfg.volume ?? 0.85)}" oninput="document.getElementById('cmp-sd-vol-lbl').textContent = Math.round(this.value * 100) + '%'">
                        </div>
                        <div class="cmp-field" style="margin:0;">
                            <label for="cmp-sd-maxdur" title="Automatically cut alert sounds after N seconds (default 5s; set 0 to play full file)">Max Duration (sec, 0=full)</label>
                            <input type="number" id="cmp-sd-maxdur" min="0" max="300" step="0.5" value="${Number(_soundCfg.max_duration_sec ?? 5)}">
                        </div>
                    </div>

                    <div class="cmp-field" style="margin-bottom:12px;">
                        <label>Global Default Sound</label>
                        <div style="display:flex; gap:6px;">
                            <select id="cmp-sd-default" style="flex:1;" onchange="window.companionStopSound(true)">${_buildOptionsHtml(_soundCfg.default_sound || '', false)}</select>
                            <button type="button" class="btn btn-secondary btn-sm" onclick="window.companionTestSoundById(document.getElementById('cmp-sd-default').value)"><i class="fas fa-play"></i> Test</button>
                            <button type="button" class="btn btn-secondary btn-sm" onclick="window.companionStopSound(false)" title="Stop preview"><i class="fas fa-stop"></i></button>
                        </div>
                    </div>

                    <div style="margin-bottom:12px; padding-top:10px; border-top:1px dashed var(--border);">
                        <div style="font-size:11.5px; font-weight:700; margin-bottom:8px;">By Severity</div>
                        <div style="display:flex; flex-direction:column; gap:6px;">
                            ${['info', 'important', 'critical'].map((sv) => `
                                <div style="display:flex; align-items:center; gap:8px;">
                                    <span style="width:180px; font-size:11.5px; text-transform:capitalize;">${sv}</span>
                                    <select class="cmp-sd-sev" data-sev="${sv}" style="flex:1;" onchange="window.companionStopSound(true)">${_buildOptionsHtml(sevSounds[sv] || '', true)}</select>
                                    <button type="button" class="btn btn-secondary btn-sm" onclick="window.companionTestSoundById(this.previousElementSibling.value, {severity:'${sv}'})"><i class="fas fa-play"></i></button>
                                </div>
                            `).join('')}
                        </div>
                    </div>

                    <div style="padding-top:10px; border-top:1px dashed var(--border);">
                        <div style="font-size:11.5px; font-weight:700; margin-bottom:8px;">By Category</div>
                        <div style="display:flex; flex-direction:column; gap:6px;">${catRows}</div>
                    </div>
                </div>

                <div class="cmp-modal-foot" style="justify-content:space-between; flex-wrap:wrap; gap:8px;">
                    <button type="button" class="btn btn-secondary btn-sm" onclick="window.companionTriggerSoundUpload('cmp-sd-default')"><i class="fas fa-upload"></i> Upload New Sound</button>
                    <div style="display:flex; gap:8px;">
                        <button type="button" class="btn btn-secondary btn-sm" onclick="window.companionStopSound(false)" title="Stop preview"><i class="fas fa-stop"></i> Stop Sound</button>
                        <button type="button" class="btn btn-secondary btn-sm" onclick="window.companionStopSound(true); document.getElementById('cmp-sound-defaults-modal').classList.remove('show')">Cancel</button>
                        <button type="button" class="btn btn-primary btn-sm" onclick="window.companionSaveSoundDefaults()"><i class="fas fa-save"></i> Save Sound Defaults</button>
                    </div>
                </div>
            </div>
        `;
        bg.classList.add('show');
    }

    async function companionSaveSoundDefaults() {
        const sevMap = {};
        document.querySelectorAll('.cmp-sd-sev').forEach((el) => {
            if (el.value) sevMap[el.dataset.sev] = el.value;
        });
        const catMap = {};
        document.querySelectorAll('.cmp-sd-cat').forEach((el) => {
            if (el.value) catMap[el.dataset.cat] = el.value;
        });
        const rawMaxDur = Number(document.getElementById('cmp-sd-maxdur')?.value ?? 5);
        const payload = {
            enabled: Boolean(document.getElementById('cmp-sd-enabled')?.checked),
            respect_quiet_hours: Boolean(document.getElementById('cmp-sd-qh')?.checked),
            volume: Number(document.getElementById('cmp-sd-volume')?.value ?? 0.85),
            max_duration_sec: Number.isFinite(rawMaxDur) ? Math.max(0, Math.min(300, rawMaxDur)) : 5,
            default_sound: document.getElementById('cmp-sd-default')?.value || 'none',
            severity_sounds: sevMap,
            category_sounds: catMap,
        };
        try {
            const res = await fetch('/api/ext/companion/sounds/config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            });
            const data = await res.json();
            if (!res.ok || !data.ok) {
                _toast(data.error || 'Failed saving sound defaults', 'error');
                return;
            }
            _soundCfg = data.config || payload;
            document.getElementById('cmp-sound-defaults-modal')?.classList.remove('show');
            _toast('Sound channel defaults saved.', 'success');
        } catch (err) {
            _toast(`Save error: ${err.message || err}`, 'error');
        }
    }

    NS.SoundCues = {
        ensureLoaded,
        populateEventEditorSelect,
        testSound,
        getSounds: () => _sounds,
        getConfig: () => _soundCfg,
    };

    window.companionTestSoundById = (file, opts) => {
        const rawVol = document.getElementById('cmp-sd-volume')?.value;
        const extra = (rawVol !== undefined && rawVol !== '' && Number.isFinite(Number(rawVol)))
            ? { volume: Number(rawVol) }
            : {};
        testSound(file, { ...(opts || {}), ...extra });
    };
    window.companionTestSelectedSound = companionTestSelectedSound;
    window.companionStopSound = stopSound;
    window.companionTriggerSoundUpload = companionTriggerSoundUpload;
    window.companionOpenSoundDefaults = companionOpenSoundDefaults;
    window.companionSaveSoundDefaults = companionSaveSoundDefaults;
})();
