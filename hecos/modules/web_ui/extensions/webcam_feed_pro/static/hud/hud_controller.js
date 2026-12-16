/* webcam_feed/static/hud/hud_controller.js
 * Coordinates the Webcam Feed Optical Telemetry HUD:
 * - Connects to Vision Core /api/ext/vision_core/monitor/stream (SSE) with poll fallback
 * - Merges Vision Core central optical_hud settings with local widget toggles
 * - Adapts compact vs wide split layout on Control Room resize
 */
(function () {
    'use strict';

    const LS_KEYS = {
        ENABLED: 'hecos_wf_hud_enabled',
        RETICLES: 'hecos_wf_hud_reticles',
        PHANTOMS: 'hecos_wf_hud_phantoms',
        MOTION_REGIONS: 'hecos_wf_hud_motion_regions',
        OBJECTS: 'hecos_wf_hud_objects',
        MOTION: 'hecos_wf_hud_motion',
        LOG: 'hecos_wf_hud_log',
        LAYOUT: 'hecos_wf_hud_layout',
        LOG_H: 'hecos_wf_log_h',
        LOG_COLLAPSED: 'hecos_wf_log_collapsed',
    };

    const controller = {
        _sse: null,
        _pollTimer: null,
        _resizeObs: null,
        _lastSeq: 0,
        _lastCmdSeq: 0,
        _lastSnapshot: null,
        _serverHudCfg: null,
        _wfHost: null,
        _logHeightPx: 0,
        _logCollapsed: false,
        _logResizerBound: false,

        _getBoolPref(lsKey, serverKey, fallback = true) {
            if (this._serverHudCfg && typeof this._serverHudCfg[serverKey] === 'boolean') {
                return this._serverHudCfg[serverKey];
            }
            const raw = localStorage.getItem(lsKey);
            if (raw === 'true') return true;
            if (raw === 'false') return false;
            return fallback;
        },

        getOptions() {
            const serverEnabled = this._serverHudCfg ? (this._serverHudCfg.enabled !== false) : true;
            const localRaw = localStorage.getItem(LS_KEYS.ENABLED);
            const localEnabled = localRaw === 'false' ? false : true;
            return {
                hudEnabled: Boolean(serverEnabled && localEnabled),
                showReticles: this._getBoolPref(LS_KEYS.RETICLES, 'show_face_reticles', true),
                showFilteredPhantoms: this._getBoolPref(LS_KEYS.PHANTOMS, 'show_filtered_phantoms', false),
                showMotionRegions: this._getBoolPref(LS_KEYS.MOTION_REGIONS, 'show_motion_regions', false),
                showObjectReticles: this._getBoolPref(LS_KEYS.OBJECTS, 'show_object_reticles', false),
                showMotion: this._getBoolPref(LS_KEYS.MOTION, 'show_motion_bar', true),
                showLog: this._getBoolPref(LS_KEYS.LOG, 'show_event_log', true),
                showVlmSync: this._serverHudCfg ? (this._serverHudCfg.show_vlm_sync_banner !== false) : true,
                maxLines: Number((this._serverHudCfg && this._serverHudCfg.max_log_lines) || 80),
                wfState: this._wfHost ? {
                    fitMode: this._wfHost.fitMode,
                    zoom: this._wfHost.zoom,
                    panX: this._wfHost.panX,
                    panY: this._wfHost.panY,
                    mirror: this._wfHost.mirror,
                } : null,
            };
        },

        _syncControlCheckboxes() {
            const opts = this.getOptions();
            const setChk = (id, v) => { const el = document.getElementById(id); if (el) el.checked = Boolean(v); };
            setChk('webcam-feed-hud-enabled', opts.hudEnabled);
            setChk('webcam-feed-hud-reticles', opts.showReticles);
            setChk('webcam-feed-hud-phantoms', opts.showFilteredPhantoms);
            setChk('webcam-feed-hud-motion-regions', opts.showMotionRegions);
            setChk('webcam-feed-hud-objects', opts.showObjectReticles);
            setChk('webcam-feed-hud-motion', opts.showMotion);
            setChk('webcam-feed-hud-log', opts.showLog);
            const btn = document.getElementById('webcam-feed-hud-btn');
            if (btn) btn.classList.toggle('is-active', opts.hudEnabled);

            const mode = this.getLayoutMode();
            const sel = document.getElementById('webcam-feed-hud-layout-select');
            if (sel) sel.value = mode;
            const profSel = document.getElementById('webcam-feed-live-profile');
            if (profSel && this._lastSnapshot && this._lastSnapshot.reactivity_profile) {
                profSel.value = this._lastSnapshot.reactivity_profile;
            }
            const lBtn = document.getElementById('webcam-feed-hud-layout-btn');
            if (lBtn) {
                const map = {
                    auto: ['fa-columns', 'Auto'],
                    side: ['fa-columns', '2-Col'],
                    stack_top: ['fa-arrow-up', 'Top'],
                    stack_bottom: ['fa-arrow-down', '1-Col'],
                };
                const [ic, txt] = map[mode] || map.auto;
                lBtn.innerHTML = `<i class="fas ${ic}"></i> <span>${txt}</span>`;
            }
        },

        getLayoutMode() {
            const raw = localStorage.getItem(LS_KEYS.LAYOUT) || 'auto';
            return ['auto', 'side', 'stack_top', 'stack_bottom'].includes(raw) ? raw : 'auto';
        },

        setLayoutMode(mode) {
            const norm = ['auto', 'side', 'stack_top', 'stack_bottom'].includes(mode) ? mode : 'auto';
            localStorage.setItem(LS_KEYS.LAYOUT, norm);
            this.renderFrame();
            if (this._wfHost && typeof this._wfHost._applyTransform === 'function') {
                setTimeout(() => this._wfHost._applyTransform(), 30);
            }
        },

        cycleLayout() {
            const cur = this.getLayoutMode();
            const widget = document.getElementById('webcam-feed-widget');
            const isCurrentlyWide = Boolean(widget && widget.classList.contains('wf-hud-wide'));
            let next = 'side';
            if (cur === 'auto') {
                next = isCurrentlyWide ? 'stack_top' : 'side';
            } else if (cur === 'side') {
                next = 'stack_top';
            } else if (cur === 'stack_top') {
                next = 'stack_bottom';
            } else {
                next = 'side';
            }
            this.setLayoutMode(next);
        },

        _syncWideLayout() {
            const widget = document.getElementById('webcam-feed-widget');
            if (!widget) return;
            const opts = this.getOptions();
            const panelActive = Boolean(opts.hudEnabled && (opts.showMotion || opts.showLog));
            const mode = this.getLayoutMode();

            const isWide = panelActive && (mode === 'side' || (mode === 'auto' && widget.clientWidth >= 520));
            const isTop = panelActive && mode === 'stack_top';

            widget.classList.toggle('wf-hud-wide', isWide);
            widget.classList.toggle('wf-hud-stack-top', isTop && !isWide);
        },

        renderFrame(draftIgnoreBox = null) {
            const opts = this.getOptions();
            opts.draftIgnoreBox = draftIgnoreBox || null;
            this._syncControlCheckboxes();
            this._syncWideLayout();
            if (window.webcamFeedHudOverlay) {
                window.webcamFeedHudOverlay.render(this._lastSnapshot, opts);
            }
            if (window.webcamFeedHudTicker) {
                window.webcamFeedHudTicker.update(this._lastSnapshot, opts);
            }
        },

        _applySnapshot(data) {
            if (!data || !data.ok) return;
            if (data.hud_config && typeof data.hud_config === 'object') {
                this._serverHudCfg = data.hud_config;
            }
            if (data.seq && data.seq > this._lastSeq) {
                this._lastSeq = Number(data.seq);
            }
            if (typeof data.cmd_seq === 'number' && data.cmd_seq > this._lastCmdSeq) {
                this._lastCmdSeq = Number(data.cmd_seq);
            }
            this._lastSnapshot = data;
            if (Array.isArray(data.commands) && data.commands.length && window.webcamFeedRemote) {
                try {
                    window.webcamFeedRemote.handleCommands(data.commands);
                } catch (_) {}
            }
            this.renderFrame();
        },

        async fetchSnapshot() {
            try {
                const cmdQs = this._lastCmdSeq ? `&since_cmd_seq=${this._lastCmdSeq}` : '';
                const res = await fetch(`/api/ext/vision_core/monitor/snapshot?since_seq=${this._lastSeq}${cmdQs}`, { cache: 'no-store' });
                if (!res.ok) return;
                const data = await res.json();
                this._applySnapshot(data);
            } catch (_) {}
        },

        _connectStream() {
            if (this._sse) return;
            if (typeof EventSource === 'undefined') {
                this._startPollFallback();
                return;
            }
            try {
                const es = new EventSource(`/api/ext/vision_core/monitor/stream?since_seq=${this._lastSeq}`);
                this._sse = es;
                es.onmessage = (ev) => {
                    try {
                        const data = JSON.parse(ev.data || '{}');
                        this._applySnapshot(data);
                    } catch (_) {}
                };
                es.onerror = () => {
                    try { es.close(); } catch (_) {}
                    this._sse = null;
                    this._startPollFallback();
                };
            } catch (_) {
                this._startPollFallback();
            }
        },

        _startPollFallback() {
            if (this._pollTimer) return;
            this._pollTimer = setInterval(() => {
                this.fetchSnapshot();
            }, 2000);
        },

        _disconnectStream() {
            if (this._sse) {
                try { this._sse.close(); } catch (_) {}
                this._sse = null;
            }
            if (this._pollTimer) {
                clearInterval(this._pollTimer);
                this._pollTimer = null;
            }
        },

        async setLiveProfile(profile) {
            const norm = ['quiet', 'balanced', 'live'].includes(profile) ? profile : 'balanced';
            try {
                const res = await fetch('/api/ext/vision_core/live/profile', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ reactivity_profile: norm }),
                });
                const data = await res.json();
                if (res.ok && data.ok) {
                    await this.fetchSnapshot();
                    if (typeof window.showToast === 'function') {
                        window.showToast(`Live Vision speed set to ${norm.toUpperCase()}`, 2200, 'info');
                    }
                }
            } catch (_) {}
        },

        toggleHud(forceVal) {
            const cur = this.getOptions().hudEnabled;
            const next = (typeof forceVal === 'boolean') ? forceVal : !cur;
            localStorage.setItem(LS_KEYS.ENABLED, String(next));
            if (next) {
                this.fetchSnapshot();
            }
            this._connectStream();
            this.renderFrame();
        },

        async setSubPref(kind, checked) {
            const map = {
                reticles: [LS_KEYS.RETICLES, 'show_face_reticles'],
                phantoms: [LS_KEYS.PHANTOMS, 'show_filtered_phantoms'],
                motionRegions: [LS_KEYS.MOTION_REGIONS, 'show_motion_regions'],
                objects: [LS_KEYS.OBJECTS, 'show_object_reticles'],
                motion: [LS_KEYS.MOTION, 'show_motion_bar'],
                log: [LS_KEYS.LOG, 'show_event_log'],
            };
            const entry = map[kind];
            if (entry) {
                const [lsKey, serverKey] = entry;
                localStorage.setItem(lsKey, String(Boolean(checked)));
                if (this._serverHudCfg) {
                    this._serverHudCfg[serverKey] = Boolean(checked);
                }
                this.renderFrame();
                try {
                    const patch = {};
                    patch[serverKey] = Boolean(checked);
                    await fetch('/api/ext/vision_core/config', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ optical_hud: patch }),
                    });
                    if (kind === 'objects' && checked) {
                        const stRes = await fetch('/api/ext/vision_core/object-models/status');
                        const stData = await stRes.json();
                        if (stData.object_model && !stData.object_model.ready) {
                            await fetch('/api/ext/vision_core/object-models/download', { method: 'POST' });
                            if (typeof window.showToast === 'function') {
                                window.showToast('Downloading YOLOv8n ONNX (12.2 MB) for local object reticles...', 3500, 'info');
                            }
                        }
                    }
                    await this.fetchSnapshot();
                } catch (_) {}
            } else {
                this.renderFrame();
            }
        },

        clearLog() {
            if (window.webcamFeedHudTicker) {
                window.webcamFeedHudTicker.clear();
            }
        },

        _bindLogHeightResizer() {
            const handle = document.getElementById('webcam-feed-log-resizer');
            const logBox = document.getElementById('webcam-feed-monitor-log');
            if (!handle || !logBox || this._logResizerBound) return;
            this._logResizerBound = true;

            let dragState = null;
            handle.addEventListener('pointerdown', (ev) => {
                if (ev.target && ev.target.closest('button')) return;
                if (ev.button !== 0) return;
                ev.preventDefault();
                const startH = this._logCollapsed ? 0 : (logBox.getBoundingClientRect().height || 98);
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
                if (rawH < 24) {
                    this._setLogCollapsed(true, false);
                } else {
                    const maxH = Math.max(1200, (window.innerHeight || 800) * 2);
                    const clamped = Math.max(36, Math.min(maxH, rawH));
                    this._setLogCollapsed(false, false);
                    this._logHeightPx = clamped;
                    this._applyLogHeight();
                }
            });

            const finishResize = () => {
                if (!dragState) return;
                try { handle.releasePointerCapture(dragState.pointerId); } catch (_) {}
                dragState = null;
                handle.classList.remove('is-resizing');
                try {
                    if (this._logHeightPx) {
                        localStorage.setItem(LS_KEYS.LOG_H, String(this._logHeightPx));
                    }
                    localStorage.setItem(LS_KEYS.LOG_COLLAPSED, this._logCollapsed ? 'true' : 'false');
                } catch (_) {}
            };
            handle.addEventListener('pointerup', finishResize);
            handle.addEventListener('pointercancel', finishResize);
            handle.addEventListener('dblclick', (ev) => {
                if (ev.target && ev.target.closest('button')) return;
                this.toggleLogCollapse();
            });
        },

        _applyLogHeight() {
            const panel = document.getElementById('webcam-feed-telemetry-panel');
            const logBox = document.getElementById('webcam-feed-monitor-log');
            const lbl = document.getElementById('webcam-feed-log-resizer-lbl');
            const ico = document.getElementById('webcam-feed-collapse-log-ico');
            if (!logBox) return;

            logBox.classList.toggle('is-log-collapsed', Boolean(this._logCollapsed));
            if (panel) panel.classList.toggle('is-log-collapsed', Boolean(this._logCollapsed));
            if (ico) ico.className = this._logCollapsed ? 'fas fa-chevron-down' : 'fas fa-chevron-up';

            if (this._logCollapsed) {
                logBox.classList.remove('has-custom-log-h');
                if (panel) panel.classList.remove('has-custom-log-h');
                logBox.style.height = '0px';
                logBox.style.maxHeight = '0px';
                if (lbl) lbl.textContent = 'Logs Collapsed (click ▼ or drag down)';
            } else if (this._logHeightPx && this._logHeightPx >= 36) {
                const px = `${Math.round(this._logHeightPx)}px`;
                logBox.classList.add('has-custom-log-h');
                if (panel) panel.classList.add('has-custom-log-h');
                logBox.style.height = px;
                logBox.style.maxHeight = px;
                if (lbl) lbl.textContent = `Log ${px}`;
            } else {
                logBox.classList.remove('has-custom-log-h');
                if (panel) panel.classList.remove('has-custom-log-h');
                logBox.style.height = '';
                logBox.style.maxHeight = '';
                if (lbl) lbl.textContent = 'Log Height (Auto-Fill · drag)';
            }
        },

        toggleLogCollapse() {
            this._setLogCollapsed(!this._logCollapsed, true);
        },

        _setLogCollapsed(collapsed, persist = true) {
            this._logCollapsed = Boolean(collapsed);
            if (!this._logCollapsed && (!this._logHeightPx || this._logHeightPx < 36)) {
                this._logHeightPx = 0;
            }
            this._applyLogHeight();
            if (persist) {
                try { localStorage.setItem(LS_KEYS.LOG_COLLAPSED, this._logCollapsed ? 'true' : 'false'); } catch (_) {}
            }
        },

        resetLogHeight() {
            this._logCollapsed = false;
            this._logHeightPx = 0;
            try {
                localStorage.removeItem(LS_KEYS.LOG_H);
                localStorage.setItem(LS_KEYS.LOG_COLLAPSED, 'false');
            } catch (_) {}
            this._applyLogHeight();
        },

        onTransformChange() {
            if (this.getOptions().hudEnabled && window.webcamFeedHudOverlay) {
                window.webcamFeedHudOverlay.render(this._lastSnapshot, this.getOptions());
            }
        },

        async addIgnoredZone(payload) {
            try {
                const res = await fetch('/api/ext/vision_core/ignored-zones/add', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload || {}),
                });
                const data = await res.json();
                if (!res.ok || !data.ok) {
                    if (typeof window.showToast === 'function') {
                        window.showToast(data.error || 'Could not add masked zone', 3200, 'error');
                    }
                    return;
                }
                this._lastSnapshot = this._lastSnapshot || { ok: true };
                this._lastSnapshot.ignored_zones = data.ignored_zones || [];
                this.renderFrame();
                window.dispatchEvent(new CustomEvent('hecos:ignored-zones-updated', {
                    detail: { ignored_zones: data.ignored_zones || [] },
                }));
                this.fetchSnapshot();
                if (typeof window.showToast === 'function') {
                    const lbl = (data.zone && data.zone.label) || 'False Positive Zone';
                    window.showToast(`Masked "${lbl}" — detections ignored here (Ctrl+Click zone again to unmask).`, 3600, 'info');
                }
            } catch (err) {
                if (typeof window.showToast === 'function') {
                    window.showToast('Failed to add masked zone: ' + err.message, 3200, 'error');
                }
            }
        },

        async removeIgnoredZone(zoneId, label) {
            try {
                const res = await fetch(`/api/ext/vision_core/ignored-zones/${encodeURIComponent(zoneId)}`, {
                    method: 'DELETE',
                });
                const data = await res.json();
                if (!res.ok || !data.ok) return;
                this._lastSnapshot = this._lastSnapshot || { ok: true };
                this._lastSnapshot.ignored_zones = data.ignored_zones || [];
                this.renderFrame();
                window.dispatchEvent(new CustomEvent('hecos:ignored-zones-updated', {
                    detail: { ignored_zones: data.ignored_zones || [] },
                }));
                this.fetchSnapshot();
                if (typeof window.showToast === 'function') {
                    window.showToast(`Unmasked "${label || 'Zone'}" — detection resumed in this area.`, 2600, 'info');
                }
            } catch (_) {}
        },

        _bindStageMaskEvents() {
            if (this._maskEventsBound) return;
            const stage = document.getElementById('webcam-feed-stage');
            const getVisualTarget = () => (this._wfHost && typeof this._wfHost._getActiveVisualEl === 'function')
                ? this._wfHost._getActiveVisualEl()
                : document.getElementById('webcam-feed-video');
            const mediaReady = (el) => Boolean(el && ((el.videoWidth || 0) > 0 || (el.naturalWidth || 0) > 0));
            if (!stage) return;
            this._maskEventsBound = true;

            stage.addEventListener('pointerdown', (ev) => {
                if (!ev.ctrlKey || ev.button !== 0) return;
                if (this._wfHost && this._wfHost._viewMode === 'playback') return;
                const targetEl = getVisualTarget();
                if (!mediaReady(targetEl) || !window.webcamFeedHudOverlay) return;
                ev.preventDefault();
                ev.stopPropagation();
                this._maskDrag = {
                    pointerId: ev.pointerId,
                    startX: ev.clientX,
                    startY: ev.clientY,
                    curX: ev.clientX,
                    curY: ev.clientY,
                };
                stage.classList.add('is-masking');
                try { stage.setPointerCapture(ev.pointerId); } catch (_) {}
            }, true);

            stage.addEventListener('pointermove', (ev) => {
                if (!this._maskDrag) return;
                this._maskDrag.curX = ev.clientX;
                this._maskDrag.curY = ev.clientY;
                const dist = Math.hypot(ev.clientX - this._maskDrag.startX, ev.clientY - this._maskDrag.startY);
                if (dist >= 12 && window.webcamFeedHudOverlay && this._wfHost) {
                    const draft = window.webcamFeedHudOverlay.clientRectToNormBox(
                        this._maskDrag.startX, this._maskDrag.startY,
                        ev.clientX, ev.clientY,
                        stage, getVisualTarget(), this.getOptions().wfState
                    );
                    this.renderFrame(draft);
                }
            }, true);

            const cancelMaskDrag = () => {
                if (!this._maskDrag) return;
                try { stage.releasePointerCapture(this._maskDrag.pointerId); } catch (_) {}
                this._maskDrag = null;
                stage.classList.remove('is-masking');
                this.renderFrame(null);
            };

            stage.addEventListener('pointerup', (ev) => {
                if (!this._maskDrag) return;
                ev.preventDefault();
                ev.stopPropagation();
                const drag = this._maskDrag;
                try { stage.releasePointerCapture(drag.pointerId); } catch (_) {}
                this._maskDrag = null;
                stage.classList.remove('is-masking');
                this.renderFrame(null);

                const overlay = window.webcamFeedHudOverlay;
                const targetEl = getVisualTarget();
                if (!overlay || !mediaReady(targetEl)) return;
                const wfState = this.getOptions().wfState;
                const dist = Math.hypot(ev.clientX - drag.startX, ev.clientY - drag.startY);

                if (dist >= 12) {
                    const box = overlay.clientRectToNormBox(drag.startX, drag.startY, ev.clientX, ev.clientY, stage, targetEl, wfState);
                    if (box) {
                        this.addIgnoredZone({ norm_bbox: box, label: 'Masked Region', camera_id: (this._wfHost && this._wfHost._getActiveCameraId ? this._wfHost._getActiveCameraId() : '') });
                    }
                    return;
                }

                const pt = overlay.clientPointToNorm(ev.clientX, ev.clientY, stage, targetEl, wfState);
                if (!pt || !pt.inFrame) return;
                const hit = overlay.hitTestTargets(pt.nx, pt.ny, this._lastSnapshot, this.getOptions());
                if (hit && hit.type === 'ignored_zone' && hit.item && hit.item.id) {
                    this.removeIgnoredZone(hit.item.id, hit.item.label);
                } else if (hit && hit.type === 'reticle' && Array.isArray(hit.norm_bbox)) {
                    this.addIgnoredZone({ norm_bbox: hit.norm_bbox, label: hit.label || 'False Positive Reticle' });
                } else {
                    const w = 0.18;
                    const h = 0.22;
                    const nx = Math.max(0.0, Math.min(1.0 - w, pt.nx - w / 2));
                    const ny = Math.max(0.0, Math.min(1.0 - h, pt.ny - h / 2));
                    this.addIgnoredZone({
                        norm_bbox: [
                            Math.round(nx * 10000) / 10000,
                            Math.round(ny * 10000) / 10000,
                            w,
                            h,
                        ],
                        label: 'Masked Spot',
                    });
                }
            }, true);

            stage.addEventListener('pointercancel', cancelMaskDrag, true);

            window.addEventListener('hecos:ignored-zones-updated', (ev) => {
                const zones = ev?.detail?.ignored_zones;
                if (!Array.isArray(zones)) return;
                this._lastSnapshot = this._lastSnapshot || { ok: true };
                this._lastSnapshot.ignored_zones = zones;
                this.renderFrame();
            });
        },

        init(wfHost) {
            this._wfHost = wfHost || null;
            this._logHeightPx = Number(localStorage.getItem(LS_KEYS.LOG_H) || 0) || 0;
            this._logCollapsed = localStorage.getItem(LS_KEYS.LOG_COLLAPSED) === 'true';
            this._bindLogHeightResizer();
            this._applyLogHeight();
            this._bindStageMaskEvents();
            const widget = document.getElementById('webcam-feed-widget');
            if (widget && typeof ResizeObserver !== 'undefined' && !this._resizeObs) {
                this._resizeObs = new ResizeObserver(() => this.renderFrame());
                this._resizeObs.observe(widget);
            }
            this.fetchSnapshot().then(() => {
                this._connectStream();
                this.renderFrame();
            });
        },
    };

    window.webcamFeedHud = controller;
})();
