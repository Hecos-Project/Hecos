/* webcam_feed/static/js/wf_recorder.js
 * Dual-mode video recording inside Webcam Feed widget:
 * 1. Browser WebRTC camera: native MediaRecorder (with optional mic audio) -> server upload + FFmpeg MP4 remux.
 * 2. Vision Core server camera (vcam:*): starts/stops server-side NVR VideoRecorderManager directly.
 * Also provides a compact Recent Clips drawer right inside the widget.
 */
(function () {
    'use strict';

    window.WebcamFeedRecorderMixin = {
        _recActive: false,
        _recMode: '',          // 'browser' | 'server'
        _mediaRec: null,
        _recChunks: [],
        _recAudioStream: null,
        _recHasAudio: false,
        _recStartTs: 0,
        _recTimer: null,
        _recOsdTimer: null,
        _recOsdCanvas: null,
        _recMicLabel: '',
        _recOsdStamped: false,
        _clipsOpen: false,
        _clipsViewMode: 'list',

        setClipsViewMode (mode) {
            const next = (mode === 'cards') ? 'cards' : 'list';
            this._clipsViewMode = next;
            try { localStorage.setItem(this.KEY_CLIPS_VIEW || 'hecos_wf_clips_view', next); } catch (_) {}
            this.$('webcam-feed-clips-mode-list')?.classList.toggle('is-active', next === 'list');
            this.$('webcam-feed-clips-mode-cards')?.classList.toggle('is-active', next === 'cards');
            this._renderClipsIntoDrawer(this._pbClips || []);
        },

        _formatDur (sec) {
            const total = Math.max(0, Math.floor(sec || 0));
            const m = String(Math.floor(total / 60)).padStart(2, '0');
            const s = String(total % 60).padStart(2, '0');
            return `${m}:${s}`;
        },

        _updateRecUI () {
            const btn = this.$('webcam-feed-rec-btn');
            const lbl = this.$('webcam-feed-rec-label');
            const ico = btn ? btn.querySelector('i') : null;
            const badge = this.$('webcam-feed-rec-badge');
            const timerEl = this.$('webcam-feed-rec-timer');

            if (btn) {
                btn.disabled = !this.isLive && !this._recActive;
                btn.classList.toggle('is-recording', this._recActive);
            }
            if (lbl) lbl.textContent = this._recActive ? 'Stop Rec' : 'Rec';
            if (ico) ico.className = this._recActive ? 'fas fa-stop-circle' : 'fas fa-circle';
            if (badge) badge.classList.toggle('is-visible', this._recActive);
            if (timerEl && this._recActive) {
                const elapsed = (Date.now() - this._recStartTs) / 1000;
                timerEl.textContent = `REC ${this._formatDur(elapsed)}${this._recHasAudio ? ' · MIC' : ''}`;
            }
        },

        toggleRecOsdPref () {
            const chk = this.$('webcam-feed-rec-osd');
            const val = Boolean(chk && chk.checked);
            try { localStorage.setItem(this.KEY_REC_OSD || 'hecos_wf_rec_osd', val ? 'true' : 'false'); } catch (_) {}
        },

        toggleRecAudioPref () {
            const chk = this.$('webcam-feed-rec-audio');
            const val = Boolean(chk && chk.checked);
            try { localStorage.setItem(this.KEY_REC_AUDIO || 'hecos_wf_rec_audio', val ? 'true' : 'false'); } catch (_) {}
            if (val && typeof this.populateAudioDevices === 'function') {
                this.populateAudioDevices({ allowProbe: true });
            }
        },

        async toggleRecording () {
            if (this._recActive) {
                await this.stopRecording();
            } else {
                await this.startRecording();
            }
        },

        async startRecording () {
            if (!this.isLive || this._recActive) return;

            // Server camera branch (USB / RTSP / HTTP MJPEG)
            if (this.activeVisionCamId) {
                try {
                    const res = await fetch('/api/ext/vision_core/recordings/start', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ camera_id: this.activeVisionCamId, trigger: 'manual' }),
                    });
                    const data = await res.json();
                    if (!res.ok || !data.ok) {
                        this._notify(data.error || 'Could not start camera recording.', 'error');
                        return;
                    }
                    this._recActive = true;
                    this._recMode = 'server';
                    this._recHasAudio = false;
                    this._recStartTs = Date.now();
                    this._recTimer = setInterval(() => this._updateRecUI(), 500);
                    this._updateRecUI();
                    this._notify(`Recording started for ${this.activeVisionCamId}.`, 'info');
                } catch (err) {
                    this._notify('Recording start error: ' + err.message, 'error');
                }
                return;
            }

            // Browser WebRTC branch
            if (!this.stream || typeof MediaRecorder === 'undefined') {
                this._notify('Browser MediaRecorder unavailable or stream inactive.', 'warning');
                return;
            }

            const wantAudio = Boolean(this.$('webcam-feed-rec-audio')?.checked);
            let videoTrackForRec = this.stream.getVideoTracks()[0];
            this._recOsdStamped = false;
            const videoEl = this.$('webcam-feed-video');
            const osdChk = this.$('webcam-feed-rec-osd');
            const wantOsd = osdChk ? Boolean(osdChk.checked) : Boolean(window.cfg?.vision?.recording?.burn_in_timestamp ?? true);

            if (wantOsd && videoEl && videoEl.videoWidth > 0 && typeof document.createElement('canvas').captureStream === 'function') {
                try {
                    const cw = videoEl.videoWidth || 1280;
                    const ch = videoEl.videoHeight || 720;
                    const cvs = document.createElement('canvas');
                    cvs.width = cw;
                    cvs.height = ch;
                    const ctx = cvs.getContext('2d');
                    const camSelect = this.$('webcam-feed-device-select');
                    const camName = (typeof this._getRecordingCamTag === 'function')
                        ? this._getRecordingCamTag()
                        : ((camSelect && camSelect.selectedOptions && camSelect.selectedOptions[0])
                            ? camSelect.selectedOptions[0].text.slice(0, 28)
                            : 'browser');
                    const drawOsdFrame = () => {
                        if (!ctx || !videoEl || videoEl.readyState < 2) return;
                        ctx.drawImage(videoEl, 0, 0, cw, ch);
                        const now = new Date();
                        const pad = (n) => String(n).padStart(2, '0');
                        const stamp = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;
                        const barText = `HECOS Helping Companion System | ${camName} | ${stamp} | REC`;
                        const fontSize = Math.max(10, Math.min(18, Math.round(cw / 74)));
                        ctx.font = `700 ${fontSize}px "JetBrains Mono", monospace`;
                        const tw = Math.min(cw - 32, ctx.measureText(barText).width);
                        const bw = Math.min(cw - 14, tw + 18);
                        const bh = fontSize + 10;
                        const bx = 8;
                        const by = ch - bh - 8;
                        ctx.fillStyle = 'rgba(10, 14, 24, 0.72)';
                        ctx.fillRect(bx, by, bw, bh);
                        ctx.fillStyle = '#ebf5ff';
                        ctx.fillText(barText, bx + 9, by + fontSize + 2, bw - 16);
                    };
                    drawOsdFrame();
                    this._recOsdTimer = setInterval(drawOsdFrame, 42);
                    this._recOsdCanvas = cvs;
                    const cvsStream = cvs.captureStream(24);
                    const cvsTrack = cvsStream.getVideoTracks()[0];
                    if (cvsTrack) {
                        videoTrackForRec = cvsTrack;
                        this._recOsdStamped = true;
                    }
                } catch (_) {
                    if (this._recOsdTimer) { clearInterval(this._recOsdTimer); this._recOsdTimer = null; }
                }
            }

            const combinedTracks = [videoTrackForRec];
            this._recHasAudio = false;
            this._recAudioStream = null;
            this._recMicLabel = '';

            let micLabel = '';
            if (wantAudio && navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
                const audioSel = this.$('webcam-feed-audio-select');
                const audioDevId = (audioSel && audioSel.value) || localStorage.getItem(this.KEY_AUDIO_DEVICE || 'hecos_wf_audio_device') || '';
                const audioTries = audioDevId
                    ? [{ audio: { deviceId: { exact: audioDevId } } }, { audio: { deviceId: { ideal: audioDevId } } }, { audio: true }]
                    : [{ audio: true }];
                let audStream = null;
                for (const ac of audioTries) {
                    try {
                        audStream = await navigator.mediaDevices.getUserMedia(ac);
                        break;
                    } catch (_) {}
                }
                if (audStream) {
                    const tracks = audStream.getAudioTracks();
                    tracks.forEach((t) => combinedTracks.push(t));
                    micLabel = (tracks[0] && tracks[0].label) || (audioSel && audioSel.selectedOptions && audioSel.selectedOptions[0] ? audioSel.selectedOptions[0].text : 'Mic');
                    this._recAudioStream = audStream;
                    this._recMicLabel = micLabel;
                    this._recHasAudio = tracks.length > 0;
                } else {
                    this._notify('Microphone unavailable — recording video only.', 'warning');
                }
            }

            const recStream = new MediaStream(combinedTracks);
            const mimes = [
                'video/webm;codecs=vp9,opus',
                'video/webm;codecs=vp8,opus',
                'video/webm;codecs=vp9',
                'video/webm;codecs=vp8',
                'video/webm',
            ];
            const mimeType = mimes.find((m) => {
                try { return MediaRecorder.isTypeSupported(m); } catch (_) { return false; }
            }) || '';

            this._recChunks = [];
            try {
                const mr = mimeType ? new MediaRecorder(recStream, { mimeType }) : new MediaRecorder(recStream);
                this._mediaRec = mr;
                mr.ondataavailable = (ev) => {
                    if (ev.data && ev.data.size > 0) this._recChunks.push(ev.data);
                };
                mr.onstop = () => this._uploadBrowserRecording(mimeType || 'video/webm');
                mr.start(1000);

                this._recActive = true;
                this._recMode = 'browser';
                this._recStartTs = Date.now();
                this._recTimer = setInterval(() => this._updateRecUI(), 500);
                this._updateRecUI();
                this._notify(
                    `Recording started${this._recHasAudio ? ` (Video + Audio: ${micLabel || 'Mic'})` : ' (Video only)'}.`,
                    'info'
                );
            } catch (err) {
                this._cleanupAudioTrack();
                this._notify('Failed starting recorder: ' + err.message, 'error');
            }
        },

        async stopRecording () {
            if (!this._recActive) return;
            if (this._recTimer) { clearInterval(this._recTimer); this._recTimer = null; }

            if (this._recMode === 'server') {
                const camId = this.activeVisionCamId;
                this._recActive = false;
                this._recMode = '';
                this._updateRecUI();
                try {
                    const res = await fetch('/api/ext/vision_core/recordings/stop', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ camera_id: camId }),
                    });
                    const data = await res.json();
                    if (res.ok && data.ok) {
                        this._notify('Recording saved cleanly to Video NVR.', 'success');
                        if (this._clipsOpen) this.loadRecentClips();
                        window.dispatchEvent(new CustomEvent('hecos:recordings-updated'));
                    }
                } catch (_) {}
                return;
            }

            this._recActive = false;
            this._recMode = '';
            this._updateRecUI();
            if (this._mediaRec && this._mediaRec.state !== 'inactive') {
                try { this._mediaRec.stop(); } catch (_) {}
            }
            this._cleanupAudioTrack();
        },

        _stopRecordingOnMediaStop () {
            if (this._recActive) {
                this.stopRecording();
            }
        },

        _cleanupAudioTrack () {
            if (this._recOsdTimer) {
                clearInterval(this._recOsdTimer);
                this._recOsdTimer = null;
            }
            this._recOsdCanvas = null;
            if (this._recAudioStream) {
                try { this._recAudioStream.getTracks().forEach((t) => t.stop()); } catch (_) {}
                this._recAudioStream = null;
            }
        },

        async _uploadBrowserRecording (mimeType) {
            const chunks = this._recChunks.splice(0, this._recChunks.length);
            this._cleanupAudioTrack();
            if (!chunks.length) return;

            const durSec = Math.max(0.5, (Date.now() - this._recStartTs) / 1000);
            const blob = new Blob(chunks, { type: mimeType || 'video/webm' });
            const video = this.$('webcam-feed-video');
            const fd = new FormData();
            const recCamId = (typeof this._getRecordingCamTag === 'function')
                ? this._getRecordingCamTag()
                : 'browser';
            fd.append('video', blob, 'recording.webm');
            fd.append('camera_id', recCamId);
            fd.append('trigger', 'manual');
            fd.append('has_audio', this._recHasAudio ? 'true' : 'false');
            fd.append('audio_device', this._recMicLabel || '');
            fd.append('osd_stamped', this._recOsdStamped ? 'true' : 'false');
            fd.append('started_at', new Date(this._recStartTs || Date.now()).toISOString());
            fd.append('duration_sec', durSec.toFixed(1));
            fd.append('width', String((video && video.videoWidth) || 0));
            fd.append('height', String((video && video.videoHeight) || 0));

            this._notify('Saving & optimizing MP4 clip...', 'info');
            try {
                const res = await fetch('/api/ext/vision_core/recordings/upload', { method: 'POST', body: fd });
                const data = await res.json();
                if (res.ok && data.ok) {
                    const cname = (data.clip && data.clip.filename) || 'clip.mp4';
                    this._notify(`Saved recording: ${cname}`, 'success');
                    if (this._clipsOpen) this.loadRecentClips();
                    window.dispatchEvent(new CustomEvent('hecos:recordings-updated'));
                } else {
                    this._notify((data && data.error) || 'Upload failed', 'error');
                }
            } catch (err) {
                this._notify('Recording upload failed: ' + err.message, 'error');
            }
        },

        async openRecordingsFolder () {
            try {
                const res = await fetch('/api/ext/vision_core/recordings/open-folder', { method: 'POST' });
                const data = await res.json();
                if (!res.ok || !data.ok) {
                    this._notify((data && data.error) || 'Could not open recordings folder.', 'error');
                    return;
                }
                this._notify(`Opened folder: ${data.path}`, 'info');
            } catch (err) {
                this._notify('Open folder failed: ' + err.message, 'error');
            }
        },

        toggleClipsDrawer () {
            const drawer = this.$('webcam-feed-clips-drawer');
            if (!drawer) return;
            this._clipsOpen = !this._clipsOpen;
            drawer.style.display = this._clipsOpen ? 'flex' : 'none';
            const btn = this.$('webcam-feed-clips-btn');
            if (btn) btn.classList.toggle('is-active', this._clipsOpen);
            if (this._clipsOpen) this.loadRecentClips();
        },

        _renderClipsIntoDrawer (clips) {
            const list = this.$('webcam-feed-clips-list');
            const cntEl = this.$('webcam-feed-clips-count');
            if (cntEl) cntEl.textContent = (clips && clips.length) ? `(${clips.length})` : '';
            if (!list) return;

            const savedMode = this._clipsViewMode || localStorage.getItem(this.KEY_CLIPS_VIEW || 'hecos_wf_clips_view') || 'list';
            const viewMode = (savedMode === 'cards') ? 'cards' : 'list';
            this._clipsViewMode = viewMode;
            list.classList.toggle('is-cards', viewMode === 'cards');
            this.$('webcam-feed-clips-mode-list')?.classList.toggle('is-active', viewMode === 'list');
            this.$('webcam-feed-clips-mode-cards')?.classList.toggle('is-active', viewMode === 'cards');

            if (!clips || !clips.length) {
                list.innerHTML = '<div class="wf-clips-empty">No video clips recorded yet.</div>';
                return;
            }
            const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
            const activeName = (this._viewMode === 'playback' && this._pbIndex >= 0 && this._pbClips && this._pbClips[this._pbIndex])
                ? this._pbClips[this._pbIndex].filename
                : '';

            if (viewMode === 'cards') {
                list.innerHTML = clips.map((c) => {
                    const mb = (Number(c.size_bytes || 0) / (1024 * 1024)).toFixed(1);
                    const dur = c.duration_sec ? `${Math.round(c.duration_sec)}s` : `${mb}M`;
                    const dtShort = (c.date_str && c.time_str) ? `${c.date_str} ${c.time_str.slice(0, 5)}` : String(c.created_at || '').slice(0, 16).replace('T', ' ');
                    const resTag = c.resolution ? ` · ${c.resolution}` : '';
                    const thumbUrl = c.thumb_url || `/api/ext/vision_core/recordings/thumb/${encodeURIComponent(c.filename)}`;
                    const isAct = activeName && c.filename === activeName;
                    return `
                    <div class="wf-clip-card${isAct ? ' is-playing' : ''}" onclick="webcamFeed.playClip('${esc(c.filename)}')" title="${esc(c.filename)} | ${esc(dtShort)}${esc(resTag)} | ${esc(c.codec || '')}">
                        <div class="wf-clip-card-thumb">
                            <img src="${esc(thumbUrl)}" alt="${esc(c.filename)}" loading="lazy" onerror="this.style.display='none'">
                            <span class="wf-clip-play-ico"><i class="fas fa-play"></i></span>
                            <span class="wf-clip-card-dur">${esc(dur)}</span>
                            <span class="wf-clip-card-cam">${esc(c.camera_id)}</span>
                        </div>
                        <div class="wf-clip-card-foot">
                            <div style="min-width:0; flex:1;">
                                <div class="wf-clip-card-name">${esc(dtShort || c.filename)}</div>
                                <div class="wf-clip-sub">${esc(c.resolution || c.codec || '')} · ${mb} MB</div>
                            </div>
                            <button type="button" class="wf-btn wf-btn-sq" style="width:18px !important; min-width:18px !important; height:18px !important; min-height:18px !important; font-size:9px !important;" onclick="event.stopPropagation(); webcamFeed.showClipSpecs('${esc(c.filename)}')" title="Technical Documentation & SHA-256"><i class="fas fa-info-circle"></i></button>
                            <a class="wf-btn wf-btn-sq" style="width:18px !important; min-width:18px !important; height:18px !important; min-height:18px !important; font-size:9px !important;" href="${esc(c.url)}?download=1" onclick="event.stopPropagation()" title="Download MP4"><i class="fas fa-download"></i></a>
                        </div>
                    </div>`;
                }).join('');
                return;
            }

            list.innerHTML = clips.map((c) => {
                const kb = (Number(c.size_bytes || 0) / (1024 * 1024)).toFixed(1);
                const dur = c.duration_sec ? `${Math.round(c.duration_sec)}s · ` : '';
                const dtShort = (c.date_str && c.time_str) ? `${c.date_str} ${c.time_str}` : String(c.created_at || '').slice(0, 19).replace('T', ' ');
                const techBits = [
                    c.resolution || '',
                    c.codec ? `${c.codec}${c.fps ? ` ${Math.round(c.fps)}fps` : ''}` : '',
                    c.bitrate_kbps ? `${c.bitrate_kbps}k` : '',
                    c.has_audio ? 'MIC' : '',
                ].filter(Boolean).join(' · ');
                const thumbUrl = c.thumb_url || `/api/ext/vision_core/recordings/thumb/${encodeURIComponent(c.filename)}`;
                const isAct = activeName && c.filename === activeName;
                return `
                <div class="wf-clip-row${isAct ? ' is-playing' : ''}">
                    <div class="wf-clip-thumb-wrap" onclick="webcamFeed.playClip('${esc(c.filename)}')" title="Play in viewer: ${esc(c.filename)}">
                        <img class="wf-clip-thumb" src="${esc(thumbUrl)}" alt="${esc(c.filename)}" loading="lazy" onerror="this.style.display='none'">
                        <span class="wf-clip-play-ico"><i class="fas fa-play"></i></span>
                    </div>
                    <div class="wf-clip-meta" onclick="webcamFeed.playClip('${esc(c.filename)}')" style="cursor:pointer;">
                        <span class="wf-clip-name" title="${esc(c.filename)}">${esc(dtShort)} · ${esc(c.camera_id)}</span>
                        <span class="wf-clip-sub">${dur}${kb} MB${techBits ? ` · ${esc(techBits)}` : ''} · ${esc(String(c.trigger || 'manual').toUpperCase())}</span>
                    </div>
                    <div class="wf-clip-acts">
                        <button type="button" class="wf-btn wf-btn-sq" onclick="webcamFeed.showClipSpecs('${esc(c.filename)}')" title="Technical details & SHA-256"><i class="fas fa-info-circle"></i></button>
                        <a class="wf-btn wf-btn-sq" href="${esc(c.url)}?download=1" title="Download clip"><i class="fas fa-download"></i></a>
                        <button type="button" class="wf-btn wf-btn-sq" onclick="webcamFeed.playClip('${esc(c.filename)}')" title="Play in viewer"><i class="fas fa-play"></i></button>
                    </div>
                </div>`;
            }).join('');
        },

        async loadRecentClips () {
            const list = this.$('webcam-feed-clips-list');
            if (!list) return;
            list.innerHTML = '<div class="wf-clips-empty">Loading clips...</div>';
            try {
                const res = await fetch('/api/ext/vision_core/recordings?limit=50', { cache: 'no-store' });
                const data = await res.json().catch(() => ({}));
                if (!res.ok || !data || data.ok === false) {
                    const errMsg = (data && data.error) || `HTTP ${res.status}`;
                    list.innerHTML = `<div class="wf-clips-empty">Could not load clips (${errMsg}).</div>`;
                    this._notify(`Could not load clips: ${errMsg}`, 'error');
                    return;
                }
                const clips = Array.isArray(data.clips) ? data.clips : [];
                this._pbClips = clips;
                this._renderClipsIntoDrawer(clips);
            } catch (err) {
                list.innerHTML = `<div class="wf-clips-empty">Could not load clips: ${err?.message || 'network error'}</div>`;
            }
        },
    };
})();
