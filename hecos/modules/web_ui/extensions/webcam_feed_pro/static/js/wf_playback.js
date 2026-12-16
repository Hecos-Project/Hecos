/* webcam_feed/static/js/wf_playback.js
 * SmartPSS-style NVR Playback Mode inside #webcam-feed-stage:
 * Switch seamlessly between Live Camera and Recorded Clip Playback in the exact same
 * window without opening external tabs or exiting Browser Fullscreen / Control Room.
 */
(function () {
    'use strict';

    window.WebcamFeedPlaybackMixin = {
        _viewMode: 'live',     // 'live' | 'playback'
        _pbClips: [],
        _pbIndex: -1,
        _pbSpeed: 1.0,

        setViewMode (mode) {
            const next = (mode === 'playback') ? 'playback' : 'live';
            if (this._viewMode === next) return;
            this._viewMode = next;

            const widget = this.$('webcam-feed-widget');
            const stage = this.$('webcam-feed-stage');
            const btnLive = this.$('webcam-feed-mode-live');
            const btnPb = this.$('webcam-feed-mode-playback');
            const pbVideo = this.$('webcam-feed-playback-video');
            const drawer = this.$('webcam-feed-clips-drawer');

            if (widget) widget.classList.toggle('wf-mode-playback', next === 'playback');
            if (stage) stage.classList.toggle('wf-mode-playback', next === 'playback');
            if (btnLive) btnLive.classList.toggle('is-active', next === 'live');
            if (btnPb) btnPb.classList.toggle('is-active', next === 'playback');

            if (next === 'playback') {
                if (drawer) {
                    this._clipsOpen = true;
                    drawer.style.display = 'flex';
                    this.$('webcam-feed-clips-btn')?.classList.add('is-active');
                }
                this.loadPlaybackClips(false);
            } else {
                if (pbVideo) {
                    try { pbVideo.pause(); } catch (_) {}
                }
                this._applyTransform();
            }
        },

        toggleViewMode () {
            this.setViewMode(this._viewMode === 'playback' ? 'live' : 'playback');
        },

        async loadPlaybackClips (autoPlayIfEmpty = false) {
            try {
                const res = await fetch('/api/ext/vision_core/recordings?limit=50', { cache: 'no-store' });
                const data = await res.json().catch(() => ({}));
                if (!res.ok || !data || data.ok === false) {
                    const errMsg = (data && data.error) || `HTTP ${res.status}`;
                    const list = this.$('webcam-feed-clips-list');
                    if (list) list.innerHTML = `<div class="wf-clips-empty">Could not load clips (${errMsg}).</div>`;
                    this._notify(`Could not load recorded clips: ${errMsg}`, 'error');
                    return;
                }
                const clips = Array.isArray(data.clips) ? data.clips : [];
                this._pbClips = clips;
                if (typeof this._renderClipsIntoDrawer === 'function') {
                    this._renderClipsIntoDrawer(clips);
                }
                if (!clips.length) {
                    this._pbIndex = -1;
                    this._updatePlaybackUI(null);
                    this._notify('No recorded clips yet.', 'info');
                    return;
                }
                if (autoPlayIfEmpty && (this._pbIndex < 0 || this._pbIndex >= clips.length)) {
                    this._loadClipAtIndex(0, true);
                } else if (this._pbIndex >= 0 && this._pbIndex < clips.length) {
                    this._updatePlaybackUI(clips[this._pbIndex]);
                } else {
                    this._updatePlaybackUI(null);
                }
            } catch (err) {
                this._notify('Could not load recorded clips: ' + err.message, 'error');
            }
        },

        async playClip (clipOrFilename) {
            if (this._viewMode !== 'playback') {
                this._viewMode = 'playback';
                this.$('webcam-feed-widget')?.classList.add('wf-mode-playback');
                this.$('webcam-feed-stage')?.classList.add('wf-mode-playback');
                this.$('webcam-feed-mode-live')?.classList.remove('is-active');
                this.$('webcam-feed-mode-playback')?.classList.add('is-active');
                const drawer = this.$('webcam-feed-clips-drawer');
                if (drawer) {
                    this._clipsOpen = true;
                    drawer.style.display = 'flex';
                    this.$('webcam-feed-clips-btn')?.classList.add('is-active');
                }
            }

            if (!this._pbClips.length) {
                await this.loadPlaybackClips(false);
            }

            const targetName = (typeof clipOrFilename === 'string')
                ? clipOrFilename
                : (clipOrFilename && clipOrFilename.filename);
            let idx = this._pbClips.findIndex((c) => c.filename === targetName);
            if (idx < 0 && clipOrFilename && clipOrFilename.url) {
                this._pbClips.unshift(clipOrFilename);
                idx = 0;
            }
            if (idx < 0 && this._pbClips.length > 0) idx = 0;
            if (idx >= 0) {
                this._loadClipAtIndex(idx, true);
            }
        },

        _loadClipAtIndex (idx, autoplay = true) {
            if (!this._pbClips.length || idx < 0 || idx >= this._pbClips.length) {
                this._updatePlaybackUI(null);
                return;
            }
            this._pbIndex = idx;
            const clip = this._pbClips[idx];
            const pbVideo = this.$('webcam-feed-playback-video');
            if (pbVideo) {
                pbVideo.src = clip.url;
                pbVideo.playbackRate = Number(this._pbSpeed || 1.0);
                pbVideo.onended = () => {
                    // Auto-advance sequentially if there's an older/next clip or loop gracefully
                };
                if (autoplay) {
                    pbVideo.play?.().catch(() => {});
                }
            }
            this._updatePlaybackUI(clip);
            if (typeof this._renderClipsIntoDrawer === 'function') {
                this._renderClipsIntoDrawer(this._pbClips);
            }
        },

        _updatePlaybackUI (clip) {
            const pillTxt = this.$('webcam-feed-pb-pill-txt');
            const counter = this.$('webcam-feed-pb-counter');
            const prevBtn = this.$('webcam-feed-pb-prev');
            const nextBtn = this.$('webcam-feed-pb-next');
            const dlBtn = this.$('webcam-feed-pb-dl');
            const delBtn = this.$('webcam-feed-pb-del');
            const infoBtn = this.$('webcam-feed-pb-info');
            const specsEl = this.$('webcam-feed-pb-specs');
            const pbVideo = this.$('webcam-feed-playback-video');

            const total = this._pbClips.length;
            if (pillTxt) {
                pillTxt.textContent = clip
                    ? `PLAYBACK · ${clip.date_str || ''} ${clip.time_str || ''} · ${clip.camera_id || ''}`
                    : (total ? 'PLAYBACK · SELECT A CLIP TO PLAY' : 'PLAYBACK · NO CLIPS');
            }
            if (specsEl) {
                if (clip) {
                    const mb = (Number(clip.size_bytes || 0) / (1024 * 1024)).toFixed(2);
                    const parts = [
                        `${clip.date_str || ''} ${clip.time_str || ''} ${clip.timezone || ''}`.trim(),
                        clip.resolution || '',
                        clip.codec ? `${clip.codec}${clip.fps ? ` @ ${clip.fps}fps` : ''}` : '',
                        clip.bitrate_kbps ? `${clip.bitrate_kbps} kbps` : '',
                        `${mb} MB`,
                        clip.has_audio ? `Audio: ${clip.audio_device || 'Mic'}` : 'No Audio',
                        clip.sha256_short ? `SHA256:${clip.sha256_short}` : '',
                    ].filter(Boolean);
                    specsEl.textContent = parts.join(' · ');
                    specsEl.style.display = 'block';
                } else {
                    specsEl.textContent = '';
                    specsEl.style.display = 'none';
                }
            }
            if (counter) {
                counter.textContent = (clip && total) ? `${this._pbIndex + 1}/${total}` : (total ? `0/${total}` : '0/0');
            }
            if (prevBtn) prevBtn.disabled = !clip || this._pbIndex <= 0;
            if (nextBtn) nextBtn.disabled = !total || (clip && this._pbIndex >= total - 1);
            if (dlBtn) {
                dlBtn.href = clip ? `${clip.url}?download=1` : '#';
                dlBtn.classList.toggle('is-disabled', !clip);
            }
            if (delBtn) delBtn.disabled = !clip;
            if (infoBtn) infoBtn.disabled = !clip;
            if (pbVideo && !clip) {
                pbVideo.removeAttribute('src');
                pbVideo.load?.();
            }
            this._applyTransform();
        },

        showCurrentClipSpecs () {
            if (this._pbIndex >= 0 && this._pbClips[this._pbIndex]) {
                this.showClipSpecs(this._pbClips[this._pbIndex].filename);
            }
        },

        async showClipSpecs (filename) {
            let clip = (this._pbClips || []).find((c) => c.filename === filename);
            try {
                const res = await fetch(`/api/ext/vision_core/recordings/meta/${encodeURIComponent(filename)}`);
                if (res.ok) {
                    const data = await res.json();
                    if (data && data.clip) clip = data.clip;
                }
            } catch (_) {}
            if (!clip) return;

            document.getElementById('wf-specs-overlay')?.remove();
            const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
            const mb = (Number(clip.size_bytes || 0) / (1024 * 1024)).toFixed(2);
            const rows = [
                ['Filename', clip.filename],
                ['Recorded Date / Time', `${clip.date_str || ''} ${clip.time_str || ''} (${clip.timezone || 'LOCAL'})`],
                ['Camera Source', clip.camera_id || 'unknown'],
                ['Event Trigger', String(clip.trigger || 'manual').toUpperCase()],
                ['Resolution', clip.resolution || 'Unknown'],
                ['Frame Rate (FPS)', clip.fps ? `${clip.fps} fps` : 'N/A'],
                ['Codec / Container', `${clip.codec || 'N/A'} / ${clip.container || 'MP4'}`],
                ['Duration', clip.duration_sec ? `${clip.duration_sec} s (${clip.frames || '?'} frames)` : 'N/A'],
                ['Bitrate', clip.bitrate_kbps ? `${clip.bitrate_kbps} kbps` : 'N/A'],
                ['File Size', `${mb} MB (${clip.size_bytes || 0} bytes)`],
                ['Audio Track', clip.has_audio ? (clip.audio_device || 'Microphone') : 'None (Video only)'],
                ['OSD Watermark', clip.osd_stamped ? 'Burned-in Date/Time/Camera' : 'Clean Video'],
                ['SHA-256 Digest', clip.sha256 || 'N/A'],
                ['Local Path', clip.abs_path || 'hecos/media/video'],
            ];

            const modal = document.createElement('div');
            modal.id = 'wf-specs-overlay';
            modal.className = 'wf-specs-backdrop';
            modal.onclick = (e) => { if (e.target === modal) modal.remove(); };
            modal.innerHTML = `
                <div class="wf-specs-card">
                    <div class="wf-specs-head">
                        <span><i class="fas fa-file-shield"></i> Recording Technical Report</span>
                        <button type="button" class="wf-btn wf-btn-sq" onclick="document.getElementById('wf-specs-overlay')?.remove()"><i class="fas fa-times"></i></button>
                    </div>
                    <div class="wf-specs-grid">
                        ${rows.map(([k, v]) => `<div class="wf-specs-k">${esc(k)}</div><div class="wf-specs-v">${esc(v)}</div>`).join('')}
                    </div>
                    <div class="wf-specs-foot">
                        <a class="wf-btn" href="/api/ext/vision_core/recordings/meta/${encodeURIComponent(clip.filename)}?download=1" style="text-decoration:none;"><i class="fas fa-file-code"></i> Export JSON Report</a>
                        <button type="button" class="wf-btn" onclick="navigator.clipboard?.writeText(${JSON.stringify(JSON.stringify(clip, null, 2))}); webcamFeed._notify('Technical specs copied to clipboard.', 'info');"><i class="fas fa-copy"></i> Copy Specs</button>
                    </div>
                </div>`;
            const host = this.$('webcam-feed-widget') || document.body;
            host.appendChild(modal);
        },

        playPrevClip () {
            if (this._pbIndex > 0) this._loadClipAtIndex(this._pbIndex - 1, true);
        },

        playNextClip () {
            if (this._pbIndex < 0 && this._pbClips.length > 0) {
                this._loadClipAtIndex(0, true);
            } else if (this._pbIndex >= 0 && this._pbIndex < this._pbClips.length - 1) {
                this._loadClipAtIndex(this._pbIndex + 1, true);
            }
        },

        setPlaybackSpeed (val) {
            const r = Math.max(0.25, Math.min(8.0, parseFloat(val) || 1.0));
            this._pbSpeed = r;
            const pbVideo = this.$('webcam-feed-playback-video');
            if (pbVideo) pbVideo.playbackRate = r;
        },

        async deleteCurrentClip () {
            if (this._pbIndex < 0 || this._pbIndex >= this._pbClips.length) return;
            const clip = this._pbClips[this._pbIndex];
            const pbVideo = this.$('webcam-feed-playback-video');
            if (pbVideo) {
                try { pbVideo.pause(); } catch (_) {}
                pbVideo.removeAttribute('src');
                pbVideo.load?.();
            }
            try {
                const res = await fetch(`/api/ext/vision_core/recordings/file/${encodeURIComponent(clip.filename)}`, {
                    method: 'DELETE',
                });
                const data = await res.json();
                if (!res.ok || !data.ok) {
                    this._notify((data && data.error) || 'Failed deleting clip', 'error');
                    return;
                }
                this._notify(`Deleted recording: ${clip.filename}`, 'info');
                const nextIdx = Math.min(this._pbIndex, Math.max(0, this._pbClips.length - 2));
                await this.loadPlaybackClips(false);
                if (this._pbClips.length > 0) {
                    this._loadClipAtIndex(nextIdx, false);
                } else {
                    this._pbIndex = -1;
                    this._updatePlaybackUI(null);
                }
                window.dispatchEvent(new CustomEvent('hecos:recordings-updated'));
            } catch (err) {
                this._notify('Delete failed: ' + err.message, 'error');
            }
        },
    };
})();
