/* hecos/modules/web_ui/extensions/vision_core/static/js/vision_hub_recording.js
 * Renders & manages the NVR Video Recording Card inside Multimodal Perception (#vc-mount-cameras):
 * FPS, segmentation, retention (days + GB quota), auto-record triggers (motion & unknown face),
 * active recording Start/Stop controls, clip library with inline HTML5 player, Drive shortcut, and cleanup.
 */
(function () {
    'use strict';
    const VC = (window.HecosVisionCoreHub = window.HecosVisionCoreHub || {});

    let _lastRecStatus = null;

    VC.renderRecordingCard = function () {
        const tip = typeof VC.tip === 'function'
            ? VC.tip
            : ((text, title) => `<span class="tooltip-icon vc-help-tip"${title ? ` data-hecos-tip-title="${String(title).replace(/"/g, '&quot;')}"` : ''} data-hecos-tip="${String(text || '').replace(/"/g, '&quot;')}">?</span>`);
        return `
        <div class="card" id="vc-recording-card" style="margin-top:16px;">
            <div class="card-header">
                <div class="card-title-group">
                    <div class="card-title">
                        <i class="fas fa-film" style="color:#f87171;"></i> NVR Video Recording &amp; Security Clips
                        ${tip('Record manual or event-triggered MP4 clips from your browser webcam or RTSP/USB cameras. Automatically respects Optical Privacy Shutter, Incognito mode, and False-Positive Ignored Zones.', 'NVR Video Recording')}
                    </div>
                    <div class="card-desc">
                        Manage server-side &amp; Control Room camera recording, storage retention, automatic motion/visitor triggers, and recorded clips stored in <code>hecos/media/video</code>.
                    </div>
                </div>
                <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
                    <span class="vc-lock-status-pill is-inactive" id="vc-rec-live-pill">STANDBY</span>
                    <button type="button" class="vc-btn-mini vc-btn-primary" id="vc-rec-start-btn" onclick="window.vcStartRecording()" title="Start recording the currently selected camera">
                        <i class="fas fa-circle" style="color:#f87171;"></i> Start Recording
                    </button>
                    <button type="button" class="vc-btn-mini vc-btn-danger" id="vc-rec-stop-btn" onclick="window.vcStopRecording()" style="display:none;" title="Stop active camera recording">
                        <i class="fas fa-stop"></i> Stop Recording
                    </button>
                </div>
            </div>

            <div class="card-body">
                <div class="vc-form-grid">
                    <div class="vc-field">
                        <label>Target Camera FPS ${tip('Frames per second for server-side USB/RTSP recordings (WebRTC browser clips record at native stream smoothness).', 'Recording FPS')}</label>
                        <input type="number" id="vc-rec-fps" class="config-input" min="5" max="60" value="15" onchange="window.vcSaveConfig()">
                    </div>
                    <div class="vc-field">
                        <label>Segment Length (minutes) ${tip('Split long continuous recordings into safe MP4 segments every N minutes.', 'Segment Length')}</label>
                        <input type="number" id="vc-rec-seg-min" class="config-input" min="1" max="120" value="15" onchange="window.vcSaveConfig()">
                    </div>
                    <div class="vc-field">
                        <label>Retention Days (0 = unlimited) ${tip('Automatically delete clips older than this many days.', 'Retention Days')}</label>
                        <input type="number" id="vc-rec-ret-days" class="config-input" min="0" max="365" value="7" onchange="window.vcSaveConfig()">
                    </div>
                    <div class="vc-field">
                        <label>Max Disk Quota (GB) ${tip('FIFO automatic rotation: oldest clips are deleted when total recording size exceeds this limit.', 'Storage Quota')}</label>
                        <input type="number" id="vc-rec-max-gb" class="config-input" min="0.5" max="500" step="0.5" value="10" onchange="window.vcSaveConfig()">
                    </div>
                </div>

                <div class="vc-form-grid" style="margin-top:10px;">
                    <div class="vc-field">
                        <label>Pre-Roll Buffer (sec) ${tip('RAM ring-buffer seconds prepended before automatic event triggers (instantly wiped on privacy lock).', 'Pre-Roll Seconds')}</label>
                        <input type="number" id="vc-rec-preroll" class="config-input" min="0" max="15" value="4" onchange="window.vcSaveConfig()">
                    </div>
                    <div class="vc-field">
                        <label>Post-Roll Duration (sec) ${tip('Keep recording this many seconds after the last motion or unknown-person trigger.', 'Post-Roll Seconds')}</label>
                        <input type="number" id="vc-rec-postroll" class="config-input" min="2" max="120" value="10" onchange="window.vcSaveConfig()">
                    </div>
                </div>

                <div class="toggle-row">
                    <div class="toggle-info">
                        Burn-in Real-Time Date, Time &amp; Camera OSD onto Recorded Video
                        ${tip('Embeds date, time, camera ID, and trigger event directly onto the video frame for forensic/documentation proof (applies to both server NVR and WebRTC clips).', 'OSD Forensic Timestamp')}
                    </div>
                    <label class="switch">
                        <input type="checkbox" id="vc-rec-osd" checked onchange="window.vcSaveConfig()">
                        <span class="slider"></span>
                    </label>
                </div>

                <div class="toggle-row">
                    <div class="toggle-info">
                        Include Microphone Audio by Default (Browser WebRTC)
                        ${tip('Privacy-first: OFF by default. When enabled, manual WebRTC recordings in Webcam Feed request microphone audio alongside video.', 'Default WebRTC Audio')}
                    </div>
                    <label class="switch">
                        <input type="checkbox" id="vc-rec-audio-default" onchange="window.vcSaveConfig()">
                        <span class="slider"></span>
                    </label>
                </div>

                <div class="toggle-row">
                    <div class="toggle-info">
                        Auto-Record on Motion Detection (Respects Ignored Zones)
                        ${tip('Starts an NVR clip when Continuous Live Vision detects real motion outside your masked Ignored Zones.', 'Motion Auto-Record')}
                    </div>
                    <label class="switch">
                        <input type="checkbox" id="vc-rec-auto-motion" onchange="window.vcSaveConfig()">
                        <span class="slider"></span>
                    </label>
                </div>

                <div class="toggle-row">
                    <div class="toggle-info">
                        Auto-Record on Unrecognized Visitor
                        ${tip('Starts a security clip when Presence Tracking confirms an unrecognized face outside Masked Zones.', 'Unknown Face Auto-Record')}
                    </div>
                    <label class="switch">
                        <input type="checkbox" id="vc-rec-auto-unknown" onchange="window.vcSaveConfig()">
                        <span class="slider"></span>
                    </label>
                </div>

                <!-- Clips Library -->
                <div style="margin-top:14px; padding-top:12px; border-top:1px dashed var(--border);">
                    <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap; margin-bottom:8px;">
                        <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                            <strong><i class="fas fa-photo-film"></i> Recorded Clips</strong>
                            <span id="vc-rec-stats-badge" class="vc-badge vc-badge-info">0 clips · 0 MB</span>
                        </div>
                        <div style="display:flex; gap:6px; flex-wrap:wrap;">
                            <button type="button" class="vc-btn-mini" onclick="window.vcRefreshRecordings()" title="Refresh clip list">
                                <i class="fas fa-sync-alt"></i> Refresh
                            </button>
                            <button type="button" class="vc-btn-mini" onclick="window.vcOpenRecordingsFolder()" title="Open recordings folder in OS file explorer (Windows Explorer / Finder)">
                                <i class="fas fa-folder-open"></i> Open Folder
                            </button>
                            <button type="button" class="vc-btn-mini" onclick="window.vcOpenRecordingsInDrive()" title="Open recordings folder in Hecos Drive">
                                <i class="fas fa-hdd"></i> Open in Drive
                            </button>
                            <button type="button" class="vc-btn-mini vc-btn-danger" id="vc-rec-clear-btn" onclick="window.vcClearRecordings()" style="display:none;" title="Delete all recorded clips">
                                <i class="fas fa-trash-can"></i> Clear All
                            </button>
                        </div>
                    </div>
                    <div id="vc-rec-clips-list" class="vc-custom-cams-list"></div>
                </div>
            </div>
        </div>`;
    };

    VC.applyRecordingConfigToUI = function (recCfg, recStatus) {
        const r = recCfg || {};
        const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v ?? ''; };
        const setChk = (id, v) => { const el = document.getElementById(id); if (el) el.checked = Boolean(v); };

        setVal('vc-rec-fps', r.fps ?? 15);
        setVal('vc-rec-seg-min', r.max_segment_minutes ?? 15);
        setVal('vc-rec-ret-days', r.retention_days ?? 7);
        setVal('vc-rec-max-gb', r.max_storage_gb ?? 10.0);
        setVal('vc-rec-preroll', r.pre_roll_seconds ?? 4);
        setVal('vc-rec-postroll', r.post_roll_seconds ?? 10);
        setChk('vc-rec-osd', r.burn_in_timestamp !== false);
        setChk('vc-rec-audio-default', Boolean(r.record_audio_default));
        setChk('vc-rec-auto-motion', Boolean(r.auto_record_on_motion));
        setChk('vc-rec-auto-unknown', Boolean(r.auto_record_on_unknown_face));

        if (recStatus) {
            _lastRecStatus = recStatus;
            VC.renderRecordingStatus(recStatus);
        }
        window.vcRefreshRecordings(true);
    };

    VC.collectRecordingPayload = function () {
        const num = (id, fb, lo, hi) => {
            const v = parseFloat(document.getElementById(id)?.value);
            if (isNaN(v)) return fb;
            return Math.min(hi, Math.max(lo, v));
        };
        const chk = (id, fb) => {
            const el = document.getElementById(id);
            return el ? Boolean(el.checked) : fb;
        };
        return {
            enabled: true,
            fps: Math.round(num('vc-rec-fps', 15, 5, 60)),
            max_segment_minutes: Math.round(num('vc-rec-seg-min', 15, 1, 120)),
            retention_days: Math.round(num('vc-rec-ret-days', 7, 0, 365)),
            max_storage_gb: num('vc-rec-max-gb', 10.0, 0.5, 500.0),
            pre_roll_seconds: Math.round(num('vc-rec-preroll', 4, 0, 15)),
            post_roll_seconds: Math.round(num('vc-rec-postroll', 10, 2, 120)),
            burn_in_timestamp: chk('vc-rec-osd', true),
            record_audio_default: chk('vc-rec-audio-default', false),
            auto_record_on_motion: chk('vc-rec-auto-motion', false),
            auto_record_on_unknown_face: chk('vc-rec-auto-unknown', false),
        };
    };

    VC.renderRecordingStatus = function (st) {
        const pill = document.getElementById('vc-rec-live-pill');
        const startBtn = document.getElementById('vc-rec-start-btn');
        const stopBtn = document.getElementById('vc-rec-stop-btn');
        const statsBadge = document.getElementById('vc-rec-stats-badge');
        const clearBtn = document.getElementById('vc-rec-clear-btn');
        if (!st) return;
        const active = Array.isArray(st.active_recordings) ? st.active_recordings : [];
        const isRec = active.length > 0;
        if (pill) {
            pill.className = 'vc-lock-status-pill ' + (isRec ? 'is-active' : 'is-inactive');
            pill.textContent = isRec ? `REC (${active.map((a) => a.camera_id).join(', ')})` : 'STANDBY';
        }
        if (startBtn) startBtn.style.display = isRec ? 'none' : '';
        if (stopBtn) stopBtn.style.display = isRec ? '' : 'none';
        if (statsBadge) {
            const mb = (Number(st.total_bytes || 0) / (1024 * 1024)).toFixed(1);
            statsBadge.textContent = `${st.total_clips || 0} clip(s) · ${mb} MB`;
        }
        if (clearBtn) clearBtn.style.display = (st.total_clips || 0) > 0 ? '' : 'none';
    };

    window.vcRefreshRecordings = async function (silent = false) {
        try {
            const res = await fetch('/api/ext/vision_core/recordings?limit=50');
            const data = await res.json();
            if (!res.ok || !data.ok) return;
            if (data.status) {
                _lastRecStatus = data.status;
                VC.renderRecordingStatus(data.status);
            }
            const list = document.getElementById('vc-rec-clips-list');
            if (!list) return;
            const clips = Array.isArray(data.clips) ? data.clips : [];
            const esc = VC.escHtml;
            if (!clips.length) {
                list.innerHTML = '<div style="font-size:0.76rem; color:var(--muted);">No video clips recorded yet. Press <strong>Rec</strong> on any Webcam Feed widget or <strong>Start Recording</strong> above.</div>';
                return;
            }
            list.innerHTML = clips.map((c) => {
                const mb = (Number(c.size_bytes || 0) / (1024 * 1024)).toFixed(2);
                const dur = c.duration_sec ? `${Math.round(c.duration_sec)}s` : '';
                const dt = (c.date_str && c.time_str) ? `${c.date_str} ${c.time_str}` : String(c.created_at || '').slice(0, 19).replace('T', ' ');
                const res = c.resolution ? `<span class="vc-badge">${esc(c.resolution)}</span>` : '';
                const enc = c.codec ? `<span class="vc-badge">${esc(c.codec)}${c.fps ? ` ${Math.round(c.fps)}fps` : ''}</span>` : '';
                const br = c.bitrate_kbps ? `${c.bitrate_kbps} kbps · ` : '';
                const shaTag = c.sha256_short ? ` · <code style="font-size:0.7rem;" title="SHA-256">${esc(c.sha256_short)}</code>` : '';
                const audioTag = c.has_audio ? ` <span class="vc-badge vc-badge-ok" title="${esc(c.audio_device || 'Microphone')}">Audio</span>` : '';
                const thumbUrl = c.thumb_url || `/api/ext/vision_core/recordings/thumb/${encodeURIComponent(c.filename)}`;
                return `
                <div class="vc-custom-cam-row" style="gap:12px;">
                    <div class="vc-rec-thumb-wrap" onclick="window.vcPlayRecording('${esc(c.url)}', '${esc(c.filename)}')" title="Play preview">
                        <img class="vc-rec-thumb" src="${esc(thumbUrl)}" alt="${esc(c.filename)}" loading="lazy" onerror="this.style.display='none'">
                        <span class="vc-rec-play-badge"><i class="fas fa-play"></i></span>
                    </div>
                    <div style="display:flex; flex-direction:column; gap:3px; min-width:0; flex:1;">
                        <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
                            <strong style="word-break:break-all;">${esc(c.filename)}</strong>
                            <span class="vc-badge vc-badge-info">${esc(c.camera_id)}</span>
                            <span class="vc-badge vc-badge-warn">${esc(c.trigger || 'manual')}</span>${audioTag}
                        </div>
                        <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap; color:var(--muted); font-size:0.74rem;">
                            <span><i class="far fa-clock"></i> ${esc(dt)} ${esc(c.timezone || '')}</span>
                            ${res} ${enc}
                            <span>${dur ? `${dur} · ` : ''}${br}${mb} MB${shaTag}</span>
                        </div>
                    </div>
                    <div style="display:flex; gap:6px; flex-shrink:0;">
                        <button type="button" class="vc-btn-mini vc-btn-primary" onclick="window.vcPlayRecording('${esc(c.url)}', '${esc(c.filename)}')" title="Play video clip">
                            <i class="fas fa-play"></i> Play
                        </button>
                        <button type="button" class="vc-btn-mini" onclick="window.vcInspectRecording('${esc(c.filename)}')" title="Technical Documentation & SHA-256">
                            <i class="fas fa-info-circle"></i> Specs
                        </button>
                        <a class="vc-btn-mini" href="${esc(c.url)}?download=1" title="Download MP4">
                            <i class="fas fa-download"></i>
                        </a>
                        <button type="button" class="vc-btn-mini vc-btn-danger" onclick="window.vcDeleteRecording('${esc(c.filename)}')" title="Delete clip">
                            <i class="fas fa-trash"></i>
                        </button>
                    </div>
                </div>`;
            }).join('');
        } catch (err) {
            if (!silent) VC.toast('Failed loading recordings: ' + err.message, true);
        }
    };

    window.vcStartRecording = async function () {
        const camId = document.getElementById('vc-active-camera')?.value || 'usb_0';
        try {
            const res = await fetch('/api/ext/vision_core/recordings/start', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ camera_id: camId, trigger: 'manual' }),
            });
            const data = await res.json();
            if (!res.ok || !data.ok) {
                VC.toast(data.error || 'Could not start recording', true);
                return;
            }
            if (data.status) VC.renderRecordingStatus(data.status);
            VC.toast(`Recording started on camera '${camId}'.`);
        } catch (err) {
            VC.toast('Start recording error: ' + err.message, true);
        }
    };

    window.vcStopRecording = async function () {
        try {
            const res = await fetch('/api/ext/vision_core/recordings/stop', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({}),
            });
            const data = await res.json();
            if (data.status) VC.renderRecordingStatus(data.status);
            await window.vcRefreshRecordings(true);
            VC.toast('Recording stopped & finalized.');
        } catch (err) {
            VC.toast('Stop recording error: ' + err.message, true);
        }
    };

    window.vcInspectRecording = async function (filename) {
        try {
            const res = await fetch(`/api/ext/vision_core/recordings/meta/${encodeURIComponent(filename)}`);
            const data = await res.json();
            if (!res.ok || !data.ok || !data.clip) {
                VC.toast((data && data.error) || 'Failed loading technical report', true);
                return;
            }
            const c = data.clip;
            const esc = VC.escHtml;
            const mb = (Number(c.size_bytes || 0) / (1024 * 1024)).toFixed(2);
            const rows = [
                ['Filename', c.filename],
                ['Date / Time', `${c.date_str || ''} ${c.time_str || ''} (${c.timezone || 'LOCAL'})`],
                ['Camera Source', c.camera_id],
                ['Trigger', String(c.trigger || 'manual').toUpperCase()],
                ['Resolution', c.resolution || 'N/A'],
                ['FPS / Codec', `${c.fps || '?'} fps · ${c.codec || 'N/A'} (${c.container || 'MP4'})`],
                ['Duration', `${c.duration_sec || 0} s (${c.frames || '?'} frames)`],
                ['Bitrate / Size', `${c.bitrate_kbps || 0} kbps · ${mb} MB (${c.size_bytes || 0} B)`],
                ['Audio Track', c.has_audio ? (c.audio_device || 'Microphone') : 'None'],
                ['OSD Watermark', c.osd_stamped ? 'Enabled (Date/Time/Camera burned in)' : 'Disabled'],
                ['SHA-256 Digest', c.sha256 || 'N/A'],
                ['Disk Path', c.abs_path || 'hecos/media/video'],
            ];
            document.getElementById('vc-rec-specs-modal')?.remove();
            const wrap = document.createElement('div');
            wrap.id = 'vc-rec-specs-modal';
            wrap.className = 'vc-lightbox-backdrop';
            wrap.onclick = (e) => { if (e.target === wrap) wrap.remove(); };
            wrap.innerHTML = `
                <div class="vc-lightbox-card" style="max-width:560px;">
                    <div class="vc-lightbox-head">
                        <strong><i class="fas fa-file-shield"></i> Recording Technical Sheet</strong>
                        <button type="button" class="vc-btn-mini" onclick="document.getElementById('vc-rec-specs-modal')?.remove()"><i class="fas fa-times"></i></button>
                    </div>
                    <div style="display:grid; grid-template-columns:130px 1fr; gap:6px 12px; font-size:0.8rem; padding:6px 2px;">
                        ${rows.map(([k, v]) => `<div style="color:var(--muted); font-weight:600;">${esc(k)}</div><div style="font-family:monospace; word-break:break-all;">${esc(v)}</div>`).join('')}
                    </div>
                    <div style="display:flex; justify-content:flex-end; gap:8px; margin-top:10px;">
                        <a class="vc-btn-mini vc-btn-primary" href="/api/ext/vision_core/recordings/meta/${encodeURIComponent(c.filename)}?download=1"><i class="fas fa-file-code"></i> Export JSON Report</a>
                    </div>
                </div>`;
            document.body.appendChild(wrap);
        } catch (err) {
            VC.toast('Specs load error: ' + err.message, true);
        }
    };

    window.vcPlayRecording = function (url, title) {
        document.getElementById('vc-video-player-modal')?.remove();
        const esc = VC.escHtml;
        const wrap = document.createElement('div');
        wrap.id = 'vc-video-player-modal';
        wrap.className = 'vc-lightbox-backdrop';
        wrap.onclick = (e) => { if (e.target === wrap) wrap.remove(); };
        wrap.innerHTML = `
            <div class="vc-lightbox-card" style="max-width:760px;">
                <div class="vc-lightbox-head">
                    <strong><i class="fas fa-film"></i> ${esc(title || 'Recording')}</strong>
                    <button type="button" class="vc-btn-mini" onclick="document.getElementById('vc-video-player-modal')?.remove()"><i class="fas fa-times"></i></button>
                </div>
                <video src="${esc(url)}" controls autoplay style="width:100%; max-height:68vh; border-radius:8px; background:#000;"></video>
            </div>`;
        document.body.appendChild(wrap);
    };

    window.vcDeleteRecording = async function (filename) {
        if (typeof VC.confirm === 'function') {
            const yes = await VC.confirm(`Delete recording "${filename}" permanently?`, {
                title: 'Delete Recording',
                confirmText: 'Delete',
                danger: true,
            });
            if (!yes) return;
        }
        try {
            const res = await fetch(`/api/ext/vision_core/recordings/file/${encodeURIComponent(filename)}`, { method: 'DELETE' });
            const data = await res.json();
            if (res.ok && data.ok) {
                VC.toast(`Deleted "${filename}"`);
                if (data.status) VC.renderRecordingStatus(data.status);
                await window.vcRefreshRecordings(true);
            }
        } catch (err) {
            VC.toast('Delete error: ' + err.message, true);
        }
    };

    window.vcClearRecordings = async function () {
        if (typeof VC.confirm === 'function') {
            const yes = await VC.confirm('Delete ALL recorded video clips permanently?', {
                title: 'Clear All Recordings',
                confirmText: 'Delete All',
                danger: true,
            });
            if (!yes) return;
        }
        try {
            const res = await fetch('/api/ext/vision_core/recordings/clear', { method: 'POST' });
            const data = await res.json();
            if (res.ok && data.ok) {
                VC.toast(`Removed ${data.removed || 0} clip(s).`);
                if (data.status) VC.renderRecordingStatus(data.status);
                await window.vcRefreshRecordings(true);
            }
        } catch (err) {
            VC.toast('Clear failed: ' + err.message, true);
        }
    };

    window.vcOpenRecordingsInDrive = function () {
        const outDir = (_lastRecStatus && _lastRecStatus.output_dir) || 'hecos/media/video';
        if (typeof window.openDrivePath === 'function') {
            window.openDrivePath(outDir);
        } else {
            window.open(`/drive?path=${encodeURIComponent(outDir)}`, '_blank', 'noopener');
        }
    };

    window.vcOpenRecordingsFolder = async function () {
        try {
            const res = await fetch('/api/ext/vision_core/recordings/open-folder', { method: 'POST' });
            const data = await res.json();
            if (!res.ok || !data.ok) {
                VC.toast((data && data.error) || 'Failed to open recordings folder', true);
                return;
            }
            VC.toast(`Opened OS folder: ${data.path}`);
        } catch (err) {
            VC.toast('Error opening folder: ' + err.message, true);
        }
    };

    window.addEventListener('hecos:recordings-updated', () => window.vcRefreshRecordings(true));
})();
