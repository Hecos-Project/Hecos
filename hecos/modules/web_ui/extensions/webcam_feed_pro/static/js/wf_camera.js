/* webcam_feed/static/js/wf_camera.js
 * Stage interactions (zoom/pan/mirror/fit), device enumeration, and WebRTC camera startup.
 */
(function () {
    'use strict';
    const MIN_ZOOM = 1.0;

    window.WebcamFeedCameraMixin = {
        _bindStageInteractions () {
            const stage = this.$('webcam-feed-stage');
            const video = this.$('webcam-feed-video');
            if (!stage) return;

            if (typeof ResizeObserver !== 'undefined') {
                this._resizeObs = new ResizeObserver(() => {
                    this._clampPan();
                    this._applyTransform();
                });
                this._resizeObs.observe(stage);
            }

            if (video) {
                video.addEventListener('loadedmetadata', () => {
                    this._syncStageAspect();
                    this._applyTransform();
                });
            }
            const pbVideo = this.$('webcam-feed-playback-video');
            if (pbVideo) {
                pbVideo.addEventListener('loadedmetadata', () => {
                    this._syncStageAspect();
                    this._applyTransform();
                });
            }

            stage.addEventListener('dblclick', () => {
                if (this.isLive || this._viewMode === 'playback') this.fitCenter();
            });
            stage.addEventListener('wheel', (ev) => {
                if (!this.isLive && this._viewMode !== 'playback') return;
                ev.preventDefault();
                this.adjustZoom(ev.deltaY < 0 ? 0.15 : -0.15);
            }, { passive: false });

            stage.addEventListener('pointerdown', (ev) => {
                if ((!this.isLive && this._viewMode !== 'playback') || ev.ctrlKey || this.zoom <= 1.001) return;
                this._dragging = true;
                this._dragStartX = ev.clientX;
                this._dragStartY = ev.clientY;
                this._dragOriginX = this.panX;
                this._dragOriginY = this.panY;
                stage.classList.add('is-dragging');
                try { stage.setPointerCapture(ev.pointerId); } catch (_) {}
            });

            stage.addEventListener('pointermove', (ev) => {
                if (!this._dragging) return;
                this.panX = this._dragOriginX + (ev.clientX - this._dragStartX);
                this.panY = this._dragOriginY + (ev.clientY - this._dragStartY);
                this._clampPan();
                this._applyTransform();
            });

            const endDrag = () => {
                if (!this._dragging) return;
                this._dragging = false;
                stage.classList.remove('is-dragging');
            };
            stage.addEventListener('pointerup', endDrag);
            stage.addEventListener('pointercancel', endDrag);
            if (typeof this._bindStageHeightResizer === 'function') {
                this._bindStageHeightResizer();
            }
        },

        _bindStageHeightResizer () {
            const handle = this.$('webcam-feed-stage-resizer');
            const stage = this.$('webcam-feed-stage');
            if (!handle || !stage || this._stageResizerBound) return;
            this._stageResizerBound = true;

            let dragState = null;
            handle.addEventListener('pointerdown', (ev) => {
                if (ev.target && ev.target.closest('button')) return;
                if (ev.button !== 0) return;
                ev.preventDefault();
                const startH = this._videoCollapsed ? 0 : (stage.getBoundingClientRect().height || 180);
                dragState = {
                    pointerId: ev.pointerId,
                    startY: ev.clientY,
                    startH: startH,
                };
                handle.classList.add('is-resizing');
                try { handle.setPointerCapture(ev.pointerId); } catch (_) {}
            });

            handle.addEventListener('pointermove', (ev) => {
                if (!dragState) return;
                const dy = ev.clientY - dragState.startY;
                const rawH = Math.round(dragState.startH + dy);
                if (rawH < 36) {
                    this._setVideoCollapsed(true, false);
                } else {
                    const maxH = Math.max(240, window.innerHeight - 130);
                    const clamped = Math.max(56, Math.min(maxH, rawH));
                    this._setVideoCollapsed(false, false);
                    this._stageHeightPx = clamped;
                    this._applyStageHeight();
                }
            });

            const finishResize = () => {
                if (!dragState) return;
                try { handle.releasePointerCapture(dragState.pointerId); } catch (_) {}
                dragState = null;
                handle.classList.remove('is-resizing');
                if (this._stageHeightPx) {
                    try { localStorage.setItem(this.KEY_STAGE_H, String(this._stageHeightPx)); } catch (_) {}
                }
                try { localStorage.setItem(this.KEY_STAGE_COLLAPSED, this._videoCollapsed ? 'true' : 'false'); } catch (_) {}
            };
            handle.addEventListener('pointerup', finishResize);
            handle.addEventListener('pointercancel', finishResize);
            handle.addEventListener('dblclick', (ev) => {
                if (ev.target && ev.target.closest('button')) return;
                this.toggleVideoCollapse();
            });
        },

        _applyStageHeight () {
            const stage = this.$('webcam-feed-stage');
            const lbl = this.$('webcam-feed-resizer-lbl');
            const ico = this.$('webcam-feed-collapse-video-ico');
            if (!stage) return;

            stage.classList.toggle('is-video-collapsed', Boolean(this._videoCollapsed));
            if (ico) ico.className = this._videoCollapsed ? 'fas fa-chevron-down' : 'fas fa-chevron-up';

            if (this._videoCollapsed) {
                stage.style.height = '0px';
                stage.style.aspectRatio = 'auto';
                if (lbl) lbl.textContent = 'Video Collapsed (click ▼ or drag down)';
            } else if (this._stageHeightPx && this._stageHeightPx >= 56) {
                stage.style.height = `${Math.round(this._stageHeightPx)}px`;
                stage.style.aspectRatio = 'auto';
                if (lbl) lbl.textContent = `Video ${Math.round(this._stageHeightPx)}px`;
            } else {
                stage.style.height = '';
                this._syncStageAspect();
                if (lbl) lbl.textContent = 'Video Height (drag to shrink)';
            }
            this._clampPan();
            if (window.webcamFeedHud && this._viewMode !== 'playback') {
                window.webcamFeedHud.onTransformChange();
            }
        },

        toggleVideoCollapse () {
            this._setVideoCollapsed(!this._videoCollapsed, true);
        },

        _setVideoCollapsed (collapsed, persist = true) {
            this._videoCollapsed = Boolean(collapsed);
            if (!this._videoCollapsed && (!this._stageHeightPx || this._stageHeightPx < 56)) {
                this._stageHeightPx = 0; // Restore clean tight aspect height
            }
            this._applyStageHeight();
            if (persist) {
                try { localStorage.setItem(this.KEY_STAGE_COLLAPSED, this._videoCollapsed ? 'true' : 'false'); } catch (_) {}
            }
        },

        fitTightToVideo () {
            this._videoCollapsed = false;
            this._stageHeightPx = 0;
            try {
                localStorage.removeItem(this.KEY_STAGE_H);
                localStorage.setItem(this.KEY_STAGE_COLLAPSED, 'false');
            } catch (_) {}
            this._applyStageHeight();
            this._syncStageAspect();
        },

        resetStageHeight () {
            this.fitTightToVideo();
        },

        _syncStageAspect () {
            const stage = this.$('webcam-feed-stage');
            if (!stage || this._videoCollapsed || (this._stageHeightPx && this._stageHeightPx >= 56)) return;
            const media = (this._viewMode === 'playback')
                ? this.$('webcam-feed-playback-video')
                : (typeof this._getActiveVisualEl === 'function' ? this._getActiveVisualEl() : this.$('webcam-feed-video'));
            const mw = media ? (media.videoWidth || media.naturalWidth || 0) : 0;
            const mh = media ? (media.videoHeight || media.naturalHeight || 0) : 0;
            if (mw && mh) {
                stage.style.aspectRatio = `${mw} / ${mh}`;
            } else {
                stage.style.aspectRatio = '16 / 9';
            }
        },

        _clampPan () {
            const stage = this.$('webcam-feed-stage');
            if (!stage || this.zoom <= 1.001) {
                this.panX = 0;
                this.panY = 0;
                return;
            }
            const maxX = (stage.clientWidth * (this.zoom - 1)) / 2;
            const maxY = (stage.clientHeight * (this.zoom - 1)) / 2;
            this.panX = Math.max(-maxX, Math.min(maxX, this.panX));
            this.panY = Math.max(-maxY, Math.min(maxY, this.panY));
        },

        _applyTransform () {
            const video = this.$('webcam-feed-video');
            const mjpeg = this.$('webcam-feed-mjpeg');
            const pbVideo = this.$('webcam-feed-playback-video');
            const stage = this.$('webcam-feed-stage');
            const readout = this.$('webcam-feed-zoom-val');
            const fitBtn = this.$('webcam-feed-fit-btn');
            const hud = this.$('webcam-feed-hud');
            const btnOut = this.$('webcam-feed-zoom-out');

            const z = Math.round(this.zoom * 100) / 100;
            this.zoom = z;

            const scaleX = this.mirror ? -z : z;
            const tf = `translate3d(${this.panX.toFixed(1)}px, ${this.panY.toFixed(1)}px, 0) scale(${scaleX}, ${z})`;
            const pbTf = `translate3d(${this.panX.toFixed(1)}px, ${this.panY.toFixed(1)}px, 0) scale(${z}, ${z})`;
            if (video) {
                video.classList.toggle('wf-mode-fill', this.fitMode === 'cover');
                video.style.transform = tf;
            }
            if (mjpeg) {
                mjpeg.classList.toggle('wf-mode-fill', this.fitMode === 'cover');
                mjpeg.style.transform = tf;
            }
            if (pbVideo) {
                pbVideo.classList.toggle('wf-mode-fill', this.fitMode === 'cover');
                pbVideo.style.transform = pbTf;
            }
            if (stage) stage.classList.toggle('is-zoomed', z > 1.001);
            if (readout) readout.textContent = `${z.toFixed(1)}x`;
            if (btnOut) btnOut.disabled = z <= MIN_ZOOM + 0.01;

            const isCleanFit = (this.fitMode === 'contain' && z <= 1.01 && Math.abs(this.panX) < 1 && Math.abs(this.panY) < 1);
            if (fitBtn) fitBtn.classList.toggle('is-active', isCleanFit);
            if (hud) {
                hud.textContent = `${z.toFixed(1)}x · ${this.fitMode === 'cover' ? 'FILL' : 'FIT'}`;
                hud.classList.toggle('is-visible', (this.isLive || this._viewMode === 'playback') && (!isCleanFit || z > 1.01));
            }
            if (window.webcamFeedHud && this._viewMode !== 'playback') {
                window.webcamFeedHud.onTransformChange();
            }
        },

        adjustZoom (delta) {
            const step = (this.zoom >= 3.0) ? (delta > 0 ? 0.3 : -0.3) : delta;
            this.zoom = Math.max(MIN_ZOOM, Math.round((this.zoom + step) * 100) / 100);
            this._clampPan();
            localStorage.setItem(this.KEY_ZOOM, String(this.zoom));
            this._applyTransform();
        },

        fitCenter () {
            this.zoom = 1.0;
            this.panX = 0;
            this.panY = 0;
            this.fitMode = 'contain';
            localStorage.setItem(this.KEY_ZOOM, '1.0');
            localStorage.setItem(this.KEY_FIT_MODE, 'contain');
            if (this.$('webcam-feed-fit-select')) this.$('webcam-feed-fit-select').value = 'contain';
            this._syncStageAspect();
            this._applyTransform();
        },

        setFitMode (mode) {
            this.fitMode = (mode === 'cover') ? 'cover' : 'contain';
            this.panX = 0;
            this.panY = 0;
            localStorage.setItem(this.KEY_FIT_MODE, this.fitMode);
            this._applyTransform();
        },

        toggleMirror (enabled) {
            this.mirror = Boolean(enabled);
            localStorage.setItem(this.KEY_MIRROR, this.mirror ? 'true' : 'false');
            this._applyTransform();
        },

        async populateDevices (opts = {}) {
            const allowProbe = opts && opts.allowProbe !== undefined ? Boolean(opts.allowProbe) : true;
            const select = this.$('webcam-feed-device-select');
            if (!select) return;
            try {
                let cameras = [];
                if (navigator.mediaDevices && navigator.mediaDevices.enumerateDevices) {
                    let devices = await navigator.mediaDevices.enumerateDevices();
                    cameras = devices.filter(d => d.kind === 'videoinput');
                    if (allowProbe && !this.isLive && cameras.length > 0 && cameras.every(c => !c.label) && navigator.mediaDevices.getUserMedia) {
                        try {
                            const tmp = await navigator.mediaDevices.getUserMedia({ video: true });
                            tmp.getTracks().forEach(t => t.stop());
                            devices = await navigator.mediaDevices.enumerateDevices();
                            cameras = devices.filter(d => d.kind === 'videoinput');
                        } catch (_) {}
                    }
                }
                select.innerHTML = '';
                cameras.forEach((cam, i) => {
                    const opt = document.createElement('option');
                    opt.value = cam.deviceId;
                    opt.text = cam.label || `Browser Camera ${i + 1}`;
                    select.appendChild(opt);
                });

                // Append Vision Core IP/USB/RTSP cameras so multi-cam grids can pick any backend camera
                try {
                    const vcRes = await fetch('/api/ext/vision_core/cameras');
                    if (vcRes.ok) {
                        const vcData = await vcRes.json();
                        const extCams = (vcData && Array.isArray(vcData.cameras)) ? vcData.cameras : [];
                        const nonBrowser = extCams.filter(c => c.id && c.id !== 'browser' && c.kind !== 'browser');
                        if (nonBrowser.length) {
                            const grp = document.createElement('optgroup');
                            grp.label = 'Vision Core Cameras (RTSP / USB / HTTP)';
                            nonBrowser.forEach((c) => {
                                const opt = document.createElement('option');
                                opt.value = `vcam:${c.id}`;
                                opt.text = `${c.name || c.id} (${String(c.kind || 'cam').toUpperCase()})`;
                                grp.appendChild(opt);
                            });
                            select.appendChild(grp);
                        }
                    }
                } catch (_) {}

                if (!select.options.length) {
                    select.innerHTML = '<option value="">No camera found</option>';
                    return;
                }
                const saved = localStorage.getItem(this.KEY_DEVICE);
                if (saved && [...select.options].some(o => o.value === saved)) {
                    select.value = saved;
                } else if (window.HECOS_PRESELECT_CAMERA && [...select.options].some(o => o.value === window.HECOS_PRESELECT_CAMERA)) {
                    select.value = window.HECOS_PRESELECT_CAMERA;
                }
            } catch (err) {
                select.innerHTML = '<option value="">Permission denied</option>';
                console.warn('[Webcam Feed] Camera enumeration error:', err);
            }
        },

        onDeviceChange () {
            const deviceId = this.$('webcam-feed-device-select')?.value || '';
            localStorage.setItem(this.KEY_DEVICE, deviceId);
            if (typeof this._updateRelayVisibility === 'function') this._updateRelayVisibility();
            if (this.isLive) this.start();
        },

        async populateAudioDevices (opts = {}) {
            const allowProbe = Boolean(opts && opts.allowProbe);
            const select = this.$('webcam-feed-audio-select');
            if (!select || !navigator.mediaDevices || !navigator.mediaDevices.enumerateDevices) return;
            try {
                let devices = await navigator.mediaDevices.enumerateDevices();
                let mics = devices.filter(d => d.kind === 'audioinput');
                if (allowProbe && mics.length > 0 && mics.every(m => !m.label) && navigator.mediaDevices.getUserMedia) {
                    try {
                        const tmp = await navigator.mediaDevices.getUserMedia({ audio: true });
                        tmp.getTracks().forEach(t => t.stop());
                        devices = await navigator.mediaDevices.enumerateDevices();
                        mics = devices.filter(d => d.kind === 'audioinput');
                    } catch (_) {}
                }
                const prevVal = select.value;
                select.innerHTML = '';
                const defOpt = document.createElement('option');
                defOpt.value = '';
                defOpt.text = 'System Default Microphone';
                select.appendChild(defOpt);

                mics.forEach((mic, i) => {
                    if (!mic.deviceId || mic.deviceId === 'default' || mic.deviceId === 'communications') {
                        if (mic.label && mic.deviceId === 'default') {
                            defOpt.text = mic.label;
                        }
                        return;
                    }
                    const opt = document.createElement('option');
                    opt.value = mic.deviceId;
                    opt.text = mic.label || `Audio Input ${i + 1}`;
                    select.appendChild(opt);
                });

                const saved = localStorage.getItem(this.KEY_AUDIO_DEVICE);
                if (saved && [...select.options].some(o => o.value === saved)) {
                    select.value = saved;
                } else if (prevVal && [...select.options].some(o => o.value === prevVal)) {
                    select.value = prevVal;
                }
            } catch (err) {
                console.warn('[Webcam Feed] Audio input enumeration error:', err);
            }
        },

        onAudioDeviceChange () {
            const audioDevId = this.$('webcam-feed-audio-select')?.value || '';
            localStorage.setItem(this.KEY_AUDIO_DEVICE, audioDevId);
            const sel = this.$('webcam-feed-audio-select');
            const label = sel && sel.selectedOptions && sel.selectedOptions[0] ? sel.selectedOptions[0].text : 'Default';
            if (typeof this._notify === 'function') {
                this._notify(`Audio input set to: ${label}`, 'info');
            }
        },

        _getCachedCapturePrefs () {
            const fallback = { mode: 'auto_max', width: 3840, height: 2160, quality: 0.90 };
            try {
                const raw = localStorage.getItem(this.KEY_PREFS);
                if (raw) {
                    const parsed = JSON.parse(raw);
                    if (parsed && typeof parsed === 'object') {
                        return {
                            mode: String(parsed.mode || 'auto_max'),
                            width: Number(parsed.width) || 3840,
                            height: Number(parsed.height) || 2160,
                            quality: Math.max(0.4, Math.min(1.0, Number(parsed.quality) || 0.90)),
                        };
                    }
                }
            } catch (_) {}
            return fallback;
        },

        _signalBrowserClaim (claiming = true) {
            try {
                fetch('/api/ext/vision_core/browser-claim', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ claiming: Boolean(claiming), ttl_sec: claiming ? 8.0 : 0.0 }),
                    keepalive: true,
                }).catch(() => {});
            } catch (_) {}
        },

        async _resolveCapturePrefs () {
            const fb = this._getCachedCapturePrefs();
            try {
                const res = await fetch('/api/ext/vision_core/config');
                if (res.ok) {
                    const data = await res.json();
                    const hub = data?.config?.camera_hub || {};
                    const mode = String(hub.capture_resolution_mode || 'auto_max');
                    const quality = Math.max(0.4, Math.min(1.0, ((data?.config?.jpeg_quality ?? 90) / 100)));
                    const resolved = (mode === 'auto_max')
                        ? { mode, width: 3840, height: 2160, quality }
                        : {
                            mode,
                            width: parseInt(hub.capture_width, 10) || 1920,
                            height: parseInt(hub.capture_height, 10) || 1080,
                            quality,
                        };
                    this._capturePrefs = resolved;
                    try { localStorage.setItem(this.KEY_PREFS, JSON.stringify(resolved)); } catch (_) {}
                    return resolved;
                }
            } catch (_) {}
            return fb;
        },

        async _acquireStreamFast (deviceId, prefs) {
            const tries = [];
            if (deviceId) {
                tries.push({ video: { deviceId: { exact: deviceId }, width: { ideal: prefs.width }, height: { ideal: prefs.height } } });
                tries.push({ video: { deviceId: { ideal: deviceId }, width: { ideal: 1920 }, height: { ideal: 1080 } } });
            } else {
                tries.push({ video: { width: { ideal: prefs.width }, height: { ideal: prefs.height } } });
                tries.push({ video: { width: { ideal: 1920 }, height: { ideal: 1080 } } });
            }
            tries.push({ video: true });

            let lastErr = null;
            for (const c of tries) {
                try {
                    return await navigator.mediaDevices.getUserMedia(c);
                } catch (err) {
                    lastErr = err;
                    const name = String(err && err.name || '');
                    if (name === 'NotAllowedError' || name === 'SecurityError' || name === 'NotReadableError' || name === 'AbortError') {
                        throw err;
                    }
                }
            }
            throw lastErr || new Error('Unable to acquire webcam stream');
        },
    };
})();
