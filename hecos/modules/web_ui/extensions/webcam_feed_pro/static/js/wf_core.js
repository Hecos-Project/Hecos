/* webcam_feed/static/js/wf_core.js
 * Main controller composing WebcamFeedCameraMixin + WebcamFeedCaptureMixin + optional Recorder.
 * Supports isolated per-instance localStorage keys when multiple camera widgets live in Control Room.
 */
(function () {
    'use strict';
    if (window._webcamFeedInitDone) return;
    window._webcamFeedInitDone = true;

    const MIN_ZOOM = 1.0;

    function _resolveInstanceSuffix () {
        try {
            const sp = new URLSearchParams(window.location.search || '');
            const qId = sp.get('ext_id') || sp.get('instance') || '';
            if (qId && qId !== 'webcam_feed_pro' && qId !== 'webcam_feed') {
                return '_' + qId.replace(/[^a-zA-Z0-9_-]/g, '_');
            }
        } catch (_) {}
        try {
            if (window.HECOS_WIDGET_INSTANCE && window.HECOS_WIDGET_INSTANCE !== 'webcam_feed_pro' && window.HECOS_WIDGET_INSTANCE !== 'webcam_feed') {
                return '_' + String(window.HECOS_WIDGET_INSTANCE).replace(/[^a-zA-Z0-9_-]/g, '_');
            }
        } catch (_) {}
        return '';
    }

    const INST_SUFFIX = _resolveInstanceSuffix();

    const webcamFeed = Object.assign(
        {
            stream: null,
            isLive: false,
            activeVisionCamId: '',
            zoom: 1.0,
            panX: 0,
            panY: 0,
            fitMode: 'contain',
            mirror: true,
            shareVision: true,
            _relayTimer: null,
            _resizeObs: null,
            _dragging: false,
            _dragStartX: 0,
            _dragStartY: 0,
            _dragOriginX: 0,
            _dragOriginY: 0,
            _snapshot: null,
            _sending: false,
            _sentResetTimer: null,
            _startSeq: 0,
            _retryTimer: null,

            KEY_COLLAPSED:    'hecos_wf_collapsed' + INST_SUFFIX,
            KEY_AUTOSTART:    'hecos_wf_autostart' + INST_SUFFIX,
            KEY_DEVICE:       'hecos_wf_device' + INST_SUFFIX,
            KEY_ZOOM:         'hecos_wf_zoom' + INST_SUFFIX,
            KEY_FIT_MODE:     'hecos_wf_fit_mode' + INST_SUFFIX,
            KEY_MIRROR:       'hecos_wf_mirror' + INST_SUFFIX,
            KEY_SHARE_VISION: 'hecos_wf_share_vision' + INST_SUFFIX,
            KEY_REC_AUDIO:       'hecos_wf_rec_audio' + INST_SUFFIX,
            KEY_REC_OSD:         'hecos_wf_rec_osd' + INST_SUFFIX,
            KEY_AUDIO_DEVICE:    'hecos_wf_audio_device' + INST_SUFFIX,
            KEY_STAGE_H:         'hecos_wf_stage_h' + INST_SUFFIX,
            KEY_STAGE_COLLAPSED: 'hecos_wf_stage_collapsed' + INST_SUFFIX,
            KEY_CLIPS_VIEW:      'hecos_wf_clips_view' + INST_SUFFIX,
            KEY_CAM_NAME:        'hecos_wf_cam_name' + INST_SUFFIX,
            KEY_PREFS:           'hecos_wf_capture_prefs',
            _stageHeightPx:      0,
            _videoCollapsed:     false,
            camInstanceId:       '',
            camNumber:           1,
            camCode:             'CAM-01',
            camDisplayName:      'Camera 1',
            _renamingCam:        false,

            $ (id) { return document.getElementById(id); },

            _getActiveVisualEl () {
                const mjpeg = this.$('webcam-feed-mjpeg');
                if (this.activeVisionCamId && mjpeg) return mjpeg;
                return this.$('webcam-feed-video');
            },

            _getActiveCameraId () {
                return this.activeVisionCamId || 'browser';
            },

            _getRecordingCamTag () {
                const name = String(this.camDisplayName || '').trim();
                const code = String(this.camCode || '').trim();
                if (code && name) return `${code} ${name}`.slice(0, 32);
                return (name || code || 'browser').slice(0, 32);
            },

            _initCameraIdentity () {
                const inst = String(window.HECOS_WIDGET_INSTANCE || 'webcam_feed_pro').trim() || 'webcam_feed_pro';
                this.camInstanceId = inst;
                let num = Number(window.HECOS_WIDGET_CAM_NUMBER || 0);
                if (!num) {
                    const m = inst.match(/^webcam_feed(?:_pro)?__cam[_-]?(\d+)/i);
                    num = m ? (parseInt(m[1], 10) || 1) : 1;
                }
                this.camNumber = Math.max(1, num);
                this.camCode = String(window.HECOS_WIDGET_CAM_CODE || `CAM-${String(this.camNumber).padStart(2, '0')}`);

                let savedName = String(window.HECOS_WIDGET_CAM_NAME || '').trim();
                if (!savedName) {
                    try { savedName = String(localStorage.getItem(this.KEY_CAM_NAME) || '').trim(); } catch (_) {}
                }
                if (!savedName && window.cfg?.widgets?.per_widget?.[inst]?.display_name) {
                    savedName = String(window.cfg.widgets.per_widget[inst].display_name).trim();
                }
                this.camDisplayName = savedName || `Camera ${this.camNumber}`;
                this._syncCameraIdentityUI();
            },

            _syncCameraIdentityUI () {
                const pill = this.$('webcam-feed-cam-id-pill');
                const nameEl = this.$('webcam-feed-cam-name');
                const setInp = this.$('webcam-feed-settings-cam-name');
                const setIdEl = this.$('webcam-feed-settings-cam-id');

                if (pill) {
                    pill.textContent = this.camCode;
                    pill.title = `Auto-assigned ID: ${this.camCode} (slot: ${this.camInstanceId})`;
                }
                if (nameEl) nameEl.textContent = this.camDisplayName;
                if (setInp && document.activeElement !== setInp) setInp.value = this.camDisplayName;
                if (setIdEl) setIdEl.textContent = `${this.camCode} · ${this.camInstanceId}`;
            },

            applyExternalRename (displayName, camCode, camNumber) {
                if (camNumber) this.camNumber = Number(camNumber) || this.camNumber;
                if (camCode) this.camCode = String(camCode);
                if (displayName) this.camDisplayName = String(displayName).trim();
                try { localStorage.setItem(this.KEY_CAM_NAME, this.camDisplayName); } catch (_) {}
                this._syncCameraIdentityUI();
            },

            startRenameCamera () {
                const btn = this.$('webcam-feed-cam-name-btn');
                const inp = this.$('webcam-feed-cam-name-input');
                if (!inp || !btn) return;
                this._renamingCam = true;
                inp.value = this.camDisplayName || `Camera ${this.camNumber}`;
                btn.style.display = 'none';
                inp.style.display = 'inline-block';
                setTimeout(() => { inp.focus(); inp.select(); }, 10);
            },

            onRenameKey (ev) {
                if (ev.key === 'Enter') {
                    ev.preventDefault();
                    ev.stopPropagation();
                    this.commitRenameCamera(true);
                } else if (ev.key === 'Escape') {
                    ev.preventDefault();
                    ev.stopPropagation();
                    this.commitRenameCamera(false);
                }
            },

            async commitRenameCamera (shouldCommit = true) {
                if (!this._renamingCam) return;
                this._renamingCam = false;
                const btn = this.$('webcam-feed-cam-name-btn');
                const inp = this.$('webcam-feed-cam-name-input');
                if (btn) btn.style.display = 'inline-flex';
                if (inp) inp.style.display = 'none';
                if (!shouldCommit || !inp) return;
                const next = inp.value.trim();
                if (next !== this.camDisplayName) {
                    await this.saveCameraName(next);
                }
            },

            async saveCameraNameFromSettings () {
                const setInp = this.$('webcam-feed-settings-cam-name');
                if (!setInp) return;
                await this.saveCameraName(setInp.value.trim());
            },

            async saveCameraName (rawName) {
                const inst = this.camInstanceId || 'webcam_feed_pro';
                const clean = String(rawName || '').trim().slice(0, 48);
                try {
                    const res = await fetch(`/api/widgets/${encodeURIComponent(inst)}/room_name`, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ display_name: clean, cam_number: this.camNumber }),
                    });
                    const data = await res.json();
                    if (!res.ok || !data.ok) {
                        throw new Error(data.error || 'Rename failed');
                    }
                    this.camDisplayName = String(data.display_name || clean || `Camera ${this.camNumber}`);
                    if (data.cam_code) this.camCode = String(data.cam_code);
                    if (data.cam_number) this.camNumber = Number(data.cam_number);
                    window.HECOS_WIDGET_CAM_NAME = this.camDisplayName;
                    window.HECOS_WIDGET_CAM_CODE = this.camCode;
                    window.HECOS_WIDGET_CAM_NUMBER = this.camNumber;
                    try { localStorage.setItem(this.KEY_CAM_NAME, this.camDisplayName); } catch (_) {}
                    this._syncCameraIdentityUI();

                    if (window.parent && window.parent !== window) {
                        window.parent.postMessage({
                            type: 'hecos_widget_meta',
                            extId: inst,
                            iconClass: 'fas fa-video',
                            title: window.HECOS_WIDGET_DISPLAY_NAME || 'Webcam Feed Pro',
                            camCode: this.camCode,
                            camNumber: this.camNumber,
                        }, '*');
                    }
                    if (typeof this._notify === 'function') {
                        this._notify(`Camera renamed to ${this.camCode} · ${this.camDisplayName}`, 'success');
                    }
                } catch (err) {
                    if (typeof this._notify === 'function') {
                        this._notify('Could not rename camera: ' + err.message, 'error');
                    }
                }
            },

            async init () {
                this._initCameraIdentity();
                if (localStorage.getItem(this.KEY_COLLAPSED) === 'true') {
                    this.$('webcam-feed-body')?.classList.add('is-collapsed');
                    const ch = this.$('webcam-feed-chevron');
                    if (ch) ch.style.transform = 'rotate(-90deg)';
                }

                const savedZoom = parseFloat(localStorage.getItem(this.KEY_ZOOM) || '1.0');
                this.zoom = Number.isFinite(savedZoom) ? Math.max(MIN_ZOOM, savedZoom) : 1.0;
                this.fitMode = localStorage.getItem(this.KEY_FIT_MODE) === 'cover' ? 'cover' : 'contain';
                this.mirror = localStorage.getItem(this.KEY_MIRROR) !== 'false';
                this.shareVision = localStorage.getItem(this.KEY_SHARE_VISION) !== 'false';
                this._capturePrefs = this._getCachedCapturePrefs();
                const savedStageH = parseInt(localStorage.getItem(this.KEY_STAGE_H) || '0', 10);
                this._stageHeightPx = (Number.isFinite(savedStageH) && savedStageH >= 56) ? savedStageH : 0;
                this._videoCollapsed = localStorage.getItem(this.KEY_STAGE_COLLAPSED) === 'true';

                const autostart = localStorage.getItem(this.KEY_AUTOSTART) === 'true';
                if (this.$('webcam-feed-autostart')) this.$('webcam-feed-autostart').checked = autostart;
                if (this.$('webcam-feed-mirror')) this.$('webcam-feed-mirror').checked = this.mirror;
                if (this.$('webcam-feed-relay')) this.$('webcam-feed-relay').checked = this.shareVision;
                if (this.$('webcam-feed-fit-select')) this.$('webcam-feed-fit-select').value = this.fitMode;
                if (this.$('webcam-feed-rec-audio')) {
                    const savedAud = localStorage.getItem(this.KEY_REC_AUDIO);
                    if (savedAud !== null) {
                        this.$('webcam-feed-rec-audio').checked = savedAud === 'true';
                    } else {
                        this.$('webcam-feed-rec-audio').checked = Boolean(window.cfg?.vision?.recording?.record_audio_default);
                    }
                }
                if (this.$('webcam-feed-rec-osd')) {
                    const savedOsd = localStorage.getItem(this.KEY_REC_OSD);
                    if (savedOsd !== null) {
                        this.$('webcam-feed-rec-osd').checked = savedOsd === 'true';
                    } else {
                        this.$('webcam-feed-rec-osd').checked = Boolean(window.cfg?.vision?.recording?.burn_in_timestamp ?? true);
                    }
                }

                this._bindStageInteractions();
                if (typeof this._applyStageHeight === 'function') this._applyStageHeight();
                this._applyTransform();
                this._updateCaptureUI();
                if (window.webcamFeedHud) {
                    window.webcamFeedHud.init(this);
                }

                this._resolveCapturePrefs();

                if (autostart) {
                    if (this.shareVision && !this._isServerCamSelected()) this._signalBrowserClaim(true);
                    await this.populateDevices({ allowProbe: false });
                    await this.populateAudioDevices({ allowProbe: false });
                    await this.start({ isAutostart: true });
                } else {
                    await this.populateDevices({ allowProbe: true });
                    await this.populateAudioDevices({ allowProbe: false });
                }

                if (navigator.mediaDevices && navigator.mediaDevices.addEventListener && !this._devChangeBound) {
                    this._devChangeBound = true;
                    navigator.mediaDevices.addEventListener('devicechange', () => {
                        this.populateDevices({ allowProbe: false });
                        this.populateAudioDevices({ allowProbe: false });
                    });
                }
            },

            _isServerCamSelected () {
                const v = (this.$('webcam-feed-device-select')?.value) || localStorage.getItem(this.KEY_DEVICE) || '';
                return v.startsWith('vcam:');
            },

            toggleBody () {
                const body = this.$('webcam-feed-body');
                const chevron = this.$('webcam-feed-chevron');
                if (!body) return;
                const collapsed = body.classList.toggle('is-collapsed');
                if (chevron) chevron.style.transform = collapsed ? 'rotate(-90deg)' : 'rotate(0deg)';
                localStorage.setItem(this.KEY_COLLAPSED, collapsed ? 'true' : 'false');
            },

            toggleSettings () {
                const panel = this.$('webcam-feed-settings');
                if (!panel) return;
                panel.style.display = (panel.style.display === 'flex') ? 'none' : 'flex';
            },

            saveAutostart () {
                localStorage.setItem(this.KEY_AUTOSTART, this.$('webcam-feed-autostart')?.checked ? 'true' : 'false');
            },

            saveRelayPref () {
                this.shareVision = Boolean(this.$('webcam-feed-relay')?.checked);
                localStorage.setItem(this.KEY_SHARE_VISION, this.shareVision ? 'true' : 'false');
                if (this.isLive && !this.activeVisionCamId) {
                    if (this.shareVision) this._startVisionRelay();
                    else this._stopVisionRelay();
                }
            },

            async start (opts = {}) {
                const isAutostart = Boolean(opts && opts.isAutostart);
                const attempt = Number((opts && opts.attempt) || 1);
                const seq = Number((opts && opts.seq) || (this._startSeq + 1));
                this._startSeq = seq;
                if (this._retryTimer) { clearTimeout(this._retryTimer); this._retryTimer = null; }

                if (attempt === 1) {
                    this._stopMediaOnly();
                }

                const select = this.$('webcam-feed-device-select');
                const rawSel = (select && select.value) || localStorage.getItem(this.KEY_DEVICE) || '';

                // Server-side Vision Core camera branch (MJPEG stream)
                if (rawSel.startsWith('vcam:')) {
                    const camId = rawSel.slice(5);
                    this.activeVisionCamId = camId;
                    const mjpeg = this.$('webcam-feed-mjpeg');
                    const video = this.$('webcam-feed-video');
                    if (video) { video.srcObject = null; video.style.display = 'none'; }
                    if (mjpeg) {
                        mjpeg.onload = () => { this._syncStageAspect(); this._applyTransform(); };
                        mjpeg.onerror = () => {
                            if (this.isLive && this.activeVisionCamId === camId) {
                                this._notify(`Stream unavailable for camera "${camId}"`, 'warning');
                            }
                        };
                        mjpeg.src = `/api/ext/vision_core/cameras/${encodeURIComponent(camId)}/mjpeg?t=${Date.now()}`;
                        mjpeg.style.display = 'block';
                    }
                    if (this.$('webcam-feed-placeholder')) this.$('webcam-feed-placeholder').style.display = 'none';
                    if (this.$('webcam-feed-live-tag')) this.$('webcam-feed-live-tag').classList.add('is-live');
                    this.isLive = true;
                    this._setButtonLive(true);
                    this._applyTransform();
                    return;
                }

                this.activeVisionCamId = '';
                const mjpeg = this.$('webcam-feed-mjpeg');
                if (mjpeg) { mjpeg.removeAttribute('src'); mjpeg.style.display = 'none'; }

                const btn = this.$('webcam-feed-toggle-btn');
                const label = this.$('webcam-feed-btn-label');
                if (btn && label && !this.isLive) {
                    label.textContent = attempt > 1 ? `Retrying (${attempt})...` : 'Starting...';
                }

                if (this.shareVision) this._signalBrowserClaim(true);

                const prefs = this._capturePrefs || this._getCachedCapturePrefs();
                this._capturePrefs = prefs;

                try {
                    const stream = await this._acquireStreamFast(rawSel, prefs);
                    if (this._startSeq !== seq) {
                        stream.getTracks().forEach(t => t.stop());
                        return;
                    }
                    this.stream = stream;
                    const video = this.$('webcam-feed-video');
                    video.srcObject = this.stream;
                    video.style.display = 'block';
                    video.play?.().catch(() => {});
                    if (this.$('webcam-feed-placeholder')) this.$('webcam-feed-placeholder').style.display = 'none';
                    if (this.$('webcam-feed-live-tag')) this.$('webcam-feed-live-tag').classList.add('is-live');
                    this.isLive = true;
                    this._setButtonLive(true);
                    this._applyTransform();
                    if (this.shareVision) this._startVisionRelay();

                    if (select && [...select.options].some(o => !o.value || /^Browser Camera \d+$/.test(o.text))) {
                        this.populateDevices({ allowProbe: false });
                    }
                } catch (err) {
                    if (this._startSeq !== seq) return;
                    const errName = String(err && err.name || '');
                    const isBusy = (errName === 'NotReadableError' || errName === 'AbortError' || errName === 'TrackStartError');
                    const maxAttempts = isAutostart ? 6 : 3;
                    if (isBusy && attempt < maxAttempts) {
                        const delayMs = 350 * attempt;
                        if (this.shareVision) this._signalBrowserClaim(true);
                        this._retryTimer = setTimeout(() => {
                            if (this._startSeq === seq) {
                                this.start({ isAutostart, attempt: attempt + 1, seq });
                            }
                        }, delayMs);
                        return;
                    }
                    console.error('[Webcam Feed] Stream start error:', err);
                    this.stop(true);
                    if (!isAutostart) {
                        this._notify('Webcam Feed: access denied — ' + (err?.message || errName || 'unknown error'), 'error');
                    }
                }
            },

            _stopMediaOnly () {
                this._stopVisionRelay();
                const mjpeg = this.$('webcam-feed-mjpeg');
                if (mjpeg) { mjpeg.removeAttribute('src'); mjpeg.style.display = 'none'; }
                if (this.stream) {
                    this.stream.getTracks().forEach(t => t.stop());
                    this.stream = null;
                }
                if (typeof this._stopRecordingOnMediaStop === 'function') {
                    this._stopRecordingOnMediaStop();
                }
            },

            stop (updateUI = true) {
                this._startSeq += 1;
                if (this._retryTimer) { clearTimeout(this._retryTimer); this._retryTimer = null; }
                this._stopMediaOnly();
                this.activeVisionCamId = '';
                if (updateUI) {
                    this._signalBrowserClaim(false);
                    const video = this.$('webcam-feed-video');
                    if (video) { video.srcObject = null; video.style.display = 'none'; }
                    if (this.$('webcam-feed-placeholder')) this.$('webcam-feed-placeholder').style.display = 'flex';
                    if (this.$('webcam-feed-live-tag')) this.$('webcam-feed-live-tag').classList.remove('is-live');
                    this.isLive = false;
                    this._setButtonLive(false);
                    this._applyTransform();
                }
            },

            toggle () { this.isLive ? this.stop() : this.start(); },

            _setButtonLive (live) {
                const btn = this.$('webcam-feed-toggle-btn');
                const label = this.$('webcam-feed-btn-label');
                if (btn && label) {
                    if (live) {
                        btn.classList.add('wf-live');
                        label.textContent = 'Stop';
                        btn.querySelector('i').className = 'fas fa-stop';
                    } else {
                        btn.classList.remove('wf-live');
                        label.textContent = 'Start';
                        btn.querySelector('i').className = 'fas fa-power-off';
                    }
                }
                this._updateCaptureUI();
                if (typeof this._updateRecUI === 'function') this._updateRecUI();
            },
        },
        window.WebcamFeedCameraMixin || {},
        window.WebcamFeedCaptureMixin || {},
        window.WebcamFeedRecorderMixin || {},
        window.WebcamFeedPlaybackMixin || {}
    );

    window.webcamFeed = webcamFeed;

    window.hecosOnWidgetRename = function (d) {
        if (d && typeof webcamFeed.applyExternalRename === 'function') {
            webcamFeed.applyExternalRename(d.display_name, d.camCode, d.camNumber);
        }
    };
    window.addEventListener('hecos:widget-renamed', function (ev) {
        if (ev && ev.detail) window.hecosOnWidgetRename(ev.detail);
    });

    window.hecosGetAutoFitHeight = function () {
        const widget = document.getElementById('webcam-feed-widget');
        if (!widget) return 0;
        let probe = document.getElementById('wf-autofit-probe-style');
        if (!probe && document.head) {
            probe = document.createElement('style');
            probe.id = 'wf-autofit-probe-style';
            probe.textContent = [
                'html, body { height: auto !important; min-height: 0 !important; overflow: visible !important; }',
                '#main-wrapper, #main-wrapper #webcam-feed-widget { height: auto !important; min-height: 0 !important; }',
                '#main-wrapper #webcam-feed-body { flex: 0 0 auto !important; height: auto !important; overflow: visible !important; }',
                '#main-wrapper #webcam-feed-clips-drawer { flex: 0 0 auto !important; height: auto !important; overflow: visible !important; }',
                '#main-wrapper #webcam-feed-clips-list { flex: 0 0 auto !important; max-height: 360px !important; }',
                '#webcam-feed-widget.wf-hud-wide #webcam-feed-body { grid-template-rows: auto max-content auto auto auto auto !important; }',
                '#webcam-feed-widget.wf-hud-wide #webcam-feed-telemetry-panel { height: auto !important; align-self: start !important; }',
                '#main-wrapper #webcam-feed-telemetry-panel, #main-wrapper #wf-mon-log-wrap { flex: 0 0 auto !important; height: auto !important; }',
                '#main-wrapper #webcam-feed-monitor-log:not(.has-custom-log-h) { flex: 0 0 auto !important; max-height: 110px !important; }'
            ].join('\n');
            document.head.appendChild(probe);
        }
        try {
            void widget.offsetHeight;
            return Math.ceil(widget.getBoundingClientRect().height || widget.scrollHeight || 0);
        } finally {
            if (probe && probe.parentNode) probe.parentNode.removeChild(probe);
        }
    };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => webcamFeed.init());
    } else {
        webcamFeed.init();
    }
})();
