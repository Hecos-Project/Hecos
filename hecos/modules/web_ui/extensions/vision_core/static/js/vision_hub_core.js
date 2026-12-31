/* hecos/modules/web_ui/extensions/vision_core/static/js/vision_hub_core.js
 * Orchestrator mounting Shared Vision Core cards inside Central Hub -> Multimodal Perception (#tab-vision),
 * syncing configuration with /api/ext/vision_core/config (unified vision.yaml).
 */
(function () {
    'use strict';
    const VC = (window.HecosVisionCoreHub = window.HecosVisionCoreHub || {});

    let _cfg = null;
    let _profiles = [];

    VC.getConfig = () => _cfg;
    VC.getProfiles = () => _profiles;
    VC.setProfiles = (list) => { _profiles = Array.isArray(list) ? list : []; };

    VC.toast = function (msg, isError) {
        try {
            if (typeof window.showToast === 'function') {
                window.showToast(String(msg || ''), 5500, isError ? 'error' : 'success');
            }
        } catch (_) {}
    };

    VC.confirm = function (opts) {
        const o = (typeof opts === 'string') ? { message: opts } : (opts || {});
        const title = String(o.title || 'Confirmation');
        const message = String(o.message || 'Proceed with this action?');
        const confirmLabel = String(o.confirmText || 'Confirm');
        const isDanger = Boolean(o.danger);

        return new Promise((resolve) => {
            const esc = (s) => String(s ?? '')
                .replace(/&/g, '&amp;').replace(/</g, '&lt;')
                .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');

            document.getElementById('vc-confirm-modal')?.remove();
            const backdrop = document.createElement('div');
            backdrop.id = 'vc-confirm-modal';
            backdrop.className = 'vc-lightbox-backdrop vc-confirm-backdrop';
            backdrop.innerHTML = `
                <div class="vc-confirm-card" role="dialog" aria-modal="true" aria-labelledby="vc-confirm-title">
                    <div class="vc-confirm-head">
                        <div class="vc-confirm-title" id="vc-confirm-title">
                            <i class="fas ${isDanger ? 'fa-triangle-exclamation' : 'fa-circle-question'}" style="color:${isDanger ? 'var(--red, #ef4444)' : 'var(--accent, #6c8cff)'};"></i>
                            <span>${esc(title)}</span>
                        </div>
                        <button type="button" class="vc-btn-mini vc-confirm-close" aria-label="Close"><i class="fas fa-times"></i></button>
                    </div>
                    <div class="vc-confirm-body">${esc(message)}</div>
                    <div class="vc-confirm-actions">
                        <button type="button" class="vc-btn-mini vc-confirm-cancel">Cancel</button>
                        <button type="button" class="vc-btn-mini ${isDanger ? 'vc-btn-danger' : 'vc-btn-primary'} vc-confirm-yes">${esc(confirmLabel)}</button>
                    </div>
                </div>`;

            let settled = false;
            const finish = (ok) => {
                if (settled) return;
                settled = true;
                document.removeEventListener('keydown', onKey);
                backdrop.remove();
                resolve(ok);
            };
            const onKey = (e) => {
                if (e.key === 'Escape') finish(false);
            };
            backdrop.addEventListener('click', (e) => {
                if (e.target === backdrop) finish(false);
            });
            backdrop.querySelector('.vc-confirm-close')?.addEventListener('click', () => finish(false));
            backdrop.querySelector('.vc-confirm-cancel')?.addEventListener('click', () => finish(false));
            backdrop.querySelector('.vc-confirm-yes')?.addEventListener('click', () => finish(true));
            document.addEventListener('keydown', onKey);
            document.body.appendChild(backdrop);
            setTimeout(() => backdrop.querySelector('.vc-confirm-yes')?.focus(), 20);
        });
    };

    VC.prompt = function (opts) {
        const o = opts || {};
        const title = String(o.title || 'Input');
        const message = String(o.message || '');
        const value = String(o.value ?? '');
        const placeholder = String(o.placeholder || '');
        const showDescription = Boolean(o.showDescription);
        const descriptionValue = String(o.descriptionValue ?? '');
        const confirmLabel = String(o.confirmText || 'Save');
        const iconClass = String(o.iconClass || 'fas fa-keyboard');

        return new Promise((resolve) => {
            const esc = (s) => String(s ?? '')
                .replace(/&/g, '&amp;').replace(/</g, '&lt;')
                .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');

            document.getElementById('vc-prompt-modal')?.remove();
            const backdrop = document.createElement('div');
            backdrop.id = 'vc-prompt-modal';
            backdrop.className = 'vc-lightbox-backdrop vc-confirm-backdrop';
            backdrop.innerHTML = `
                <div class="vc-confirm-card" role="dialog" aria-modal="true" style="max-width:440px;">
                    <div class="vc-confirm-head">
                        <div class="vc-confirm-title">
                            <i class="${esc(iconClass)}" style="color:var(--accent, #6c8cff);"></i>
                            <span>${esc(title)}</span>
                        </div>
                        <button type="button" class="vc-btn-mini vc-confirm-close" aria-label="Close"><i class="fas fa-times"></i></button>
                    </div>
                    <div class="vc-confirm-body" style="display:flex; flex-direction:column; gap:10px;">
                        ${message ? `<div style="white-space:pre-line;">${esc(message)}</div>` : ''}
                        <input type="text" id="vc-prompt-input" class="config-input" value="${esc(value)}" placeholder="${esc(placeholder)}">
                        ${showDescription ? `<textarea id="vc-prompt-desc" class="config-input" rows="2" placeholder="Optional description..." style="resize:vertical;">${esc(descriptionValue)}</textarea>` : ''}
                    </div>
                    <div class="vc-confirm-actions">
                        <button type="button" class="vc-btn-mini vc-confirm-cancel">Cancel</button>
                        <button type="button" class="vc-btn-mini vc-btn-primary vc-confirm-yes">${esc(confirmLabel)}</button>
                    </div>
                </div>`;

            let settled = false;
            const finish = (res) => {
                if (settled) return;
                settled = true;
                document.removeEventListener('keydown', onKey);
                backdrop.remove();
                resolve(res);
            };
            const submit = () => {
                const val = String(backdrop.querySelector('#vc-prompt-input')?.value || '').trim();
                const desc = showDescription ? String(backdrop.querySelector('#vc-prompt-desc')?.value || '').trim() : '';
                finish(val ? { value: val, description: desc } : null);
            };
            const onKey = (e) => {
                if (e.key === 'Escape') finish(null);
                else if (e.key === 'Enter' && e.target && e.target.id === 'vc-prompt-input') {
                    e.preventDefault();
                    submit();
                }
            };
            backdrop.addEventListener('click', (e) => { if (e.target === backdrop) finish(null); });
            backdrop.querySelector('.vc-confirm-close')?.addEventListener('click', () => finish(null));
            backdrop.querySelector('.vc-confirm-cancel')?.addEventListener('click', () => finish(null));
            backdrop.querySelector('.vc-confirm-yes')?.addEventListener('click', submit);
            document.addEventListener('keydown', onKey);
            document.body.appendChild(backdrop);
            setTimeout(() => {
                const inp = backdrop.querySelector('#vc-prompt-input');
                if (inp) { inp.focus(); inp.select(); }
            }, 20);
        });
    };

    function renderTelemetry(status) {
        if (!status) return;
        const shEl = document.getElementById('vc-stat-shutter');
        const clEl = document.getElementById('vc-stat-cloud-lock');
        const vwEl = document.getElementById('vc-stat-viewer');

        if (shEl) {
            const open = Boolean(status.shutter_open);
            shEl.textContent = open ? 'OPEN (ACTIVE)' : 'CLOSED (SAFE)';
            shEl.className = 'vc-stat-val ' + (open ? 'is-ok' : 'is-safe');
        }
        if (clEl) {
            const locked = status.cloud_vision_locked !== false;
            clEl.textContent = locked ? 'INACTIVE (LOCKED)' : 'CLOUD UNLOCKED';
            clEl.className = 'vc-stat-val ' + (locked ? 'is-inactive' : 'is-warn');
        }
        if (vwEl) {
            const v = status.viewer || {};
            if (!status.shutter_open) {
                vwEl.textContent = 'SHUTTER CLOSED';
                vwEl.className = 'vc-stat-val is-safe';
            } else if (v.present && v.primary_person) {
                vwEl.textContent = `${v.primary_person.display_name} (${Math.round((v.primary_person.confidence || 0) * 100)}%)`;
                vwEl.className = 'vc-stat-val is-ok';
            } else if (v.present) {
                vwEl.textContent = 'UNKNOWN VISITOR';
                vwEl.className = 'vc-stat-val is-warn';
            } else {
                vwEl.textContent = (v.status || 'STANDBY').toUpperCase();
                vwEl.className = 'vc-stat-val';
            }
        }
        if (status.models && typeof VC.renderModelsStatus === 'function') {
            VC.renderModelsStatus(status.models);
        }
        if (status.object_model && typeof VC.renderObjectModelStatus === 'function') {
            VC.renderObjectModelStatus(status.object_model);
        } else if (status.object_model) {
            const pill = document.getElementById('vc-obj-model-pill');
            const btn = document.getElementById('vc-obj-dl-btn');
            const ready = Boolean(status.object_model.ready);
            const dl = status.object_model.download || {};
            if (pill) {
                pill.className = 'vc-lock-status-pill ' + (ready ? 'is-active' : 'is-inactive');
                pill.textContent = dl.downloading ? `DOWNLOADING ${dl.progress_pct || 0}%` : (ready ? 'YOLOv8n READY' : 'NOT INSTALLED');
            }
            if (btn) btn.style.display = ready ? 'none' : '';
        }
        if (status.live_vision && typeof VC.renderLiveTelemetry === 'function') {
            VC.renderLiveTelemetry(status.live_vision);
        }
        const liveBadge = document.getElementById('vc-tab-badge-live');
        if (liveBadge && status.live_vision) {
            const on = Boolean(status.live_vision.active);
            liveBadge.textContent = on ? 'LIVE' : (status.live_vision.enabled ? 'WAIT' : 'OFF');
            liveBadge.classList.toggle('is-zero', !on);
        }
    }

    function applyConfigToUI(cfg, status) {
        _cfg = cfg;
        const setChk = (id, v) => { const el = document.getElementById(id); if (el) el.checked = Boolean(v); };
        const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v ?? ''; };

        const cam = cfg.camera_hub || {};
        const priv = cfg.optical_privacy || {};
        const fi = cfg.face_identity || {};

        setChk('vc-shutter-open', priv.shutter_open);
        setChk('vc-prefer-browser', cam.prefer_browser_relay !== false);
        setChk('vc-pause-incognito', priv.pause_in_incognito !== false);
        setVal('vc-omnistage-url', cam.omnistage_relay_url || '');
        if (typeof VC.applyCaptureResolutionUI === 'function') {
            VC.applyCaptureResolutionUI(cam.capture_resolution_mode || 'auto_max', cam.capture_width || 1920, cam.capture_height || 1080);
        }
        VC.applyCloudLockUI(Boolean(priv.cloud_vision_unlocked), Boolean(priv.allow_cloud_vision_on_camera));
        VC.populateCameraSelect((status && status.cameras) || [], cam.active_camera_id || 'usb_0');
        VC.renderCustomCamerasList(cam.custom_cameras || []);
        if (typeof VC.renderIgnoredZonesList === 'function') {
            VC.renderIgnoredZonesList(cam.ignored_zones || []);
        }
        if (typeof VC.applyRecordingConfigToUI === 'function') {
            VC.applyRecordingConfigToUI(cfg.recording || {}, status ? status.recording : null);
        }

        setChk('vc-fi-enabled', fi.enabled);
        setChk('vc-fi-presence', fi.presence_tracking_enabled);
        setChk('vc-fi-chat-inject', fi.inject_viewer_in_chat !== false);
        setChk('vc-fi-chat-glance', fi.auto_identify_on_chat_turn);
        setChk('vc-fi-bus', fi.emit_bus_events !== false);
        setChk('vc-fi-login', fi.face_login_enabled);
        setChk('vc-fi-liveness', fi.face_login_require_liveness !== false);
        setVal('vc-fi-poll', fi.poll_interval_sec ?? 8);
        setVal('vc-fi-sim', fi.similarity_threshold ?? 0.35);
        setVal('vc-fi-login-sim', fi.face_login_threshold ?? 0.45);
        setChk('vc-fi-align-native', fi.align_crop_on_native !== false);
        setChk('vc-fi-static-ghost', fi.static_ghost_filter_enabled !== false);
        setChk('vc-fi-solo-desk', Boolean(fi.solo_home_desk_mode));
        setChk('vc-fi-suppress-changed', fi.suppress_changed_on_unknown !== false);
        setVal('vc-fi-ghost-motion', fi.static_ghost_min_motion ?? 0.020);
        setVal('vc-fi-unknown-misses', fi.confirm_unknown_misses ?? 3);
        setVal('vc-fi-absence', fi.absence_timeout_sec ?? 45);
        setVal('vc-fi-cont-delta', fi.continuity_threshold_delta ?? 0.10);
        setVal('vc-fi-cont-win', fi.continuity_window_sec ?? 120);
        setVal('vc-fi-unknown-min-px', fi.min_face_px_for_unknown ?? 44);
        setVal('vc-fi-unknown-min-score', fi.min_det_score_for_unknown ?? 0.78);

        const hud = cfg.optical_hud || {};
        setChk('vc-hud-enabled', hud.enabled !== false);
        setChk('vc-hud-reticles', hud.show_face_reticles !== false);
        setChk('vc-hud-motion', hud.show_motion_bar !== false);
        setChk('vc-hud-sync', hud.show_vlm_sync_banner !== false);
        setChk('vc-hud-log', hud.show_event_log !== false);
        setVal('vc-hud-max-lines', hud.max_log_lines ?? 80);
        setChk('vc-hud-phantoms', Boolean(hud.show_filtered_phantoms));
        setChk('vc-hud-motion-regions', Boolean(hud.show_motion_regions));
        setChk('vc-hud-objects', Boolean(hud.show_object_reticles));
        setVal('vc-hud-obj-conf', hud.object_det_confidence ?? 0.42);
        setVal('vc-hud-obj-interval', hud.object_det_interval_sec ?? 1.2);
        setVal('vc-hud-obj-classes', Array.isArray(hud.object_det_classes) ? hud.object_det_classes.join(', ') : '');
        setChk('vc-hud-motion-ev-enabled', hud.motion_event_enabled !== false);
        setVal('vc-hud-motion-ev-thr', hud.motion_event_threshold ?? 0.020);
        setVal('vc-hud-motion-ev-cd', hud.motion_event_cooldown_sec ?? 10);
        setVal('vc-hud-tw-poll', hud.tripwire_poll_interval_sec ?? 0.30);
        setVal('vc-hud-motion-px-diff', hud.motion_pixel_diff ?? 32);
        setVal('vc-hud-motion-min-area', hud.motion_min_area_pct ?? 2.0);
        setVal('vc-hud-tw-confirm', hud.tripwire_confirm_frames ?? 2);
        if (typeof window.vcSyncMotionPresetHighlight === 'function') {
            window.vcSyncMotionPresetHighlight();
        }
        setChk('vc-hud-occ-enabled', hud.occlusion_detection_enabled !== false);
        setVal('vc-hud-occ-luma', hud.occlusion_max_mean_luma ?? 28);
        setVal('vc-hud-occ-std', hud.occlusion_max_std_luma ?? 12);
        setVal('vc-hud-occ-hold', hud.occlusion_min_hold_sec ?? 1.5);
        setVal('vc-hud-occ-cd', hud.occlusion_cooldown_sec ?? 30);

        if (typeof VC.applyLiveVisionToUI === 'function') {
            VC.applyLiveVisionToUI(cfg, status);
        }
        if (typeof VC.applyInstantReadToUI === 'function') {
            VC.applyInstantReadToUI(cfg);
        }

        renderTelemetry(status);
    }

    function collectPayload() {
        const getChk = (id, fb = false) => { const el = document.getElementById(id); return el ? el.checked : fb; };
        const getVal = (id, fb = '') => { const el = document.getElementById(id); return el ? el.value : fb; };
        const getNum = (id, fb, min, max) => {
            const raw = getVal(id, '');
            if (raw === '' || raw === null || raw === undefined) return fb;
            const n = Number(raw);
            return Number.isFinite(n) ? Math.max(min, Math.min(max, n)) : fb;
        };

        const unlocked = getChk('vc-cloud-unlock', false);
        const allowCloud = unlocked && getChk('vc-cloud-allow', false);

        const resMode = getVal('vc-capture-res-mode', 'auto_max') || 'auto_max';
        let capW = Math.max(320, Math.min(3840, parseInt(getVal('vc-cap-width', '1920'), 10) || 1920));
        let capH = Math.max(240, Math.min(2160, parseInt(getVal('vc-cap-height', '1080'), 10) || 1080));
        if (resMode.includes('x') && resMode !== 'custom') {
            const parts = resMode.split('x').map((n) => parseInt(n, 10));
            if (parts[0] >= 320 && parts[1] >= 240) {
                capW = parts[0];
                capH = parts[1];
            }
        }

        return {
            camera_hub: {
                active_camera_id: getVal('vc-active-camera', 'usb_0'),
                prefer_browser_relay: getChk('vc-prefer-browser', true),
                capture_resolution_mode: resMode,
                capture_width: capW,
                capture_height: capH,
                omnistage_relay_url: getVal('vc-omnistage-url', '').trim(),
                custom_cameras: (_cfg && _cfg.camera_hub && Array.isArray(_cfg.camera_hub.custom_cameras))
                    ? _cfg.camera_hub.custom_cameras : [],
                ignored_zones: (_cfg && _cfg.camera_hub && Array.isArray(_cfg.camera_hub.ignored_zones))
                    ? _cfg.camera_hub.ignored_zones : [],
            },
            optical_privacy: {
                shutter_open: getChk('vc-shutter-open', false),
                ram_only_frames: true,
                cloud_vision_unlocked: unlocked,
                allow_cloud_vision_on_camera: allowCloud,
                pause_in_incognito: getChk('vc-pause-incognito', true),
            },
            face_identity: {
                enabled: getChk('vc-fi-enabled', false),
                presence_tracking_enabled: getChk('vc-fi-presence', false),
                inject_viewer_in_chat: getChk('vc-fi-chat-inject', true),
                auto_identify_on_chat_turn: getChk('vc-fi-chat-glance', false),
                emit_bus_events: getChk('vc-fi-bus', true),
                face_login_enabled: getChk('vc-fi-login', false),
                face_login_require_liveness: getChk('vc-fi-liveness', true),
                poll_interval_sec: Math.round(getNum('vc-fi-poll', 8, 2, 300)),
                similarity_threshold: getNum('vc-fi-sim', 0.35, 0.20, 0.85),
                face_login_threshold: getNum('vc-fi-login-sim', 0.45, 0.30, 0.90),
                align_crop_on_native: getChk('vc-fi-align-native', true),
                static_ghost_filter_enabled: getChk('vc-fi-static-ghost', true),
                solo_home_desk_mode: getChk('vc-fi-solo-desk', false),
                suppress_changed_on_unknown: getChk('vc-fi-suppress-changed', true),
                static_ghost_min_motion: getNum('vc-fi-ghost-motion', 0.020, 0.001, 0.20),
                confirm_unknown_misses: Math.round(getNum('vc-fi-unknown-misses', 3, 1, 10)),
                absence_timeout_sec: Math.round(getNum('vc-fi-absence', 45, 5, 600)),
                continuity_threshold_delta: getNum('vc-fi-cont-delta', 0.10, 0.0, 0.18),
                continuity_window_sec: getNum('vc-fi-cont-win', 120, 10, 600),
                min_face_px_for_unknown: Math.round(getNum('vc-fi-unknown-min-px', 44, 16, 200)),
                min_det_score_for_unknown: getNum('vc-fi-unknown-min-score', 0.78, 0.50, 0.98),
            },
            live_vision: (typeof VC.collectLiveVisionPayload === 'function')
                ? VC.collectLiveVisionPayload()
                : undefined,
            instant_read: (typeof VC.collectInstantReadPayload === 'function')
                ? VC.collectInstantReadPayload()
                : undefined,
            recording: (typeof VC.collectRecordingPayload === 'function')
                ? VC.collectRecordingPayload()
                : undefined,
            episodes: {
                enabled: getChk('vc-ep-enabled', true),
                delivery_mode: getVal('vc-ep-delivery', 'chat_message') || 'chat_message',
                auto_record_on_alert: getChk('vc-ep-auto-rec', false),
                auto_escalate: getChk('vc-ep-auto-escalate', true),
            },
            optical_hud: {
                enabled: getChk('vc-hud-enabled', true),
                show_face_reticles: getChk('vc-hud-reticles', true),
                show_filtered_phantoms: getChk('vc-hud-phantoms', false),
                show_motion_regions: getChk('vc-hud-motion-regions', false),
                show_object_reticles: getChk('vc-hud-objects', false),
                object_det_confidence: getNum('vc-hud-obj-conf', 0.42, 0.15, 0.90),
                object_det_interval_sec: getNum('vc-hud-obj-interval', 1.2, 0.2, 10.0),
                object_det_classes: String(getVal('vc-hud-obj-classes', '') || '')
                    .split(',')
                    .map((s) => s.trim().toLowerCase())
                    .filter(Boolean),
                show_motion_bar: getChk('vc-hud-motion', true),
                show_vlm_sync_banner: getChk('vc-hud-sync', true),
                show_event_log: getChk('vc-hud-log', true),
                max_log_lines: Math.round(getNum('vc-hud-max-lines', 80, 4, 200)),
                motion_event_enabled: getChk('vc-hud-motion-ev-enabled', true),
                motion_event_threshold: getNum('vc-hud-motion-ev-thr', 0.020, 0.002, 0.500),
                motion_event_cooldown_sec: getNum('vc-hud-motion-ev-cd', 10.0, 0.5, 300.0),
                tripwire_poll_interval_sec: getNum('vc-hud-tw-poll', 0.30, 0.10, 5.0),
                motion_pixel_diff: Math.round(getNum('vc-hud-motion-px-diff', 32, 5, 120)),
                motion_min_area_pct: getNum('vc-hud-motion-min-area', 2.0, 0.2, 25.0),
                tripwire_confirm_frames: Math.round(getNum('vc-hud-tw-confirm', 2, 1, 6)),
                occlusion_detection_enabled: getChk('vc-hud-occ-enabled', true),
                occlusion_max_mean_luma: getNum('vc-hud-occ-luma', 28.0, 0.0, 255.0),
                occlusion_max_std_luma: getNum('vc-hud-occ-std', 12.0, 0.0, 100.0),
                occlusion_min_hold_sec: getNum('vc-hud-occ-hold', 1.5, 0.2, 30.0),
                occlusion_cooldown_sec: getNum('vc-hud-occ-cd', 30.0, 1.0, 600.0),
            },
        };
    }

    window.vcDownloadObjectModel = async function () {
        const btn = document.getElementById('vc-obj-dl-btn');
        if (btn) btn.disabled = true;
        try {
            const res = await fetch('/api/ext/vision_core/object-models/download', { method: 'POST' });
            const data = await res.json();
            if (data.already_ready) {
                VC.refreshStatus();
                return;
            }
            if (typeof window.showToast === 'function') {
                window.showToast('Downloading YOLOv8n ONNX (12.2 MB) in background...', 3500, 'info');
            }
            const timer = setInterval(async () => {
                try {
                    const r = await fetch('/api/ext/vision_core/object-models/status');
                    const d = await r.json();
                    const st = d.object_model || {};
                    const pill = document.getElementById('vc-obj-model-pill');
                    if (pill) {
                        const dl = st.download || {};
                        pill.textContent = st.ready ? 'YOLOv8n READY' : (dl.downloading ? `DOWNLOADING ${dl.progress_pct || 0}%` : 'ERROR');
                        pill.className = 'vc-lock-status-pill ' + (st.ready ? 'is-active' : 'is-inactive');
                    }
                    if (st.ready || !(st.download && st.download.downloading)) {
                        clearInterval(timer);
                        if (btn) { btn.disabled = false; btn.style.display = st.ready ? 'none' : ''; }
                        VC.refreshStatus();
                    }
                } catch (_) {
                    clearInterval(timer);
                }
            }, 1000);
        } catch (err) {
            if (btn) btn.disabled = false;
        }
    };

    VC.collectPayload = collectPayload;

    VC.applyFullServerPayload = function (data, opts) {
        if (!data || !data.config) return;
        applyConfigToUI(data.config || {}, data.status || {});
        try {
            window.cfg = window.cfg || {};
            window.cfg.vision = data.config;
            if (typeof window.populateVisionUI === 'function') {
                window.populateVisionUI();
            }
        } catch (_) {}
        if (Array.isArray(data.vision_presets) && typeof VC.renderPresetsBar === 'function') {
            VC.renderPresetsBar(
                data.vision_presets,
                data.active_vision_preset || data.config.active_vision_preset,
                {
                    defaultId: data.default_vision_preset || data.config.default_vision_preset,
                    config: data.config,
                    resetDirty: opts ? opts.resetDirty : true,
                }
            );
        }
    };

    window.vcSaveConfig = async function () {
        try {
            const res = await fetch('/api/ext/vision_core/config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(collectPayload()),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                applyConfigToUI(data.config || {}, data.status || {});
                if (typeof VC.updatePresetDirtyState === 'function') {
                    VC.updatePresetDirtyState();
                }
                VC.toast('✓ Vision Core settings saved.', false);
            } else {
                VC.toast('Vision Core save failed: ' + (data.error || 'Unknown error'), true);
            }
        } catch (err) {
            VC.toast('Network error saving Vision Core: ' + err, true);
        }
    };

    VC.refreshStatus = async function () {
        try {
            const res = await fetch('/api/ext/vision_core/config');
            const data = await res.json();
            if (res.ok && data.ok) {
                _profiles = data.profiles || [];
                applyConfigToUI(data.config || {}, data.status || {});
                if (typeof VC.populateUsersSelect === 'function') VC.populateUsersSelect(data.users || []);
                if (typeof VC.renderProfiles === 'function') VC.renderProfiles(_profiles);
                const profBadge = document.getElementById('vc-tab-badge-profiles');
                if (profBadge) {
                    profBadge.textContent = String(_profiles.length);
                    profBadge.classList.toggle('is-zero', _profiles.length === 0);
                }
                if (Array.isArray(data.vision_presets) && typeof VC.renderPresetsBar === 'function') {
                    VC.renderPresetsBar(
                        data.vision_presets,
                        data.active_vision_preset || (data.config && data.config.active_vision_preset),
                        {
                            defaultId: data.default_vision_preset || (data.config && data.config.default_vision_preset),
                            config: data.config || {},
                        }
                    );
                }
            }
        } catch (err) {
            console.warn('[VisionCoreHub] Failed loading config:', err);
        }
    };

    let _mountTries = 0;
    function mountIntoMultimodalPerception() {
        const camMount = document.getElementById('vc-mount-cameras');
        const liveMount = document.getElementById('vc-mount-live');
        const idMount = document.getElementById('vc-mount-identity');
        const legacyMount = document.getElementById('vision-core-mount');
        const hasTabbed = Boolean(camMount && liveMount && idMount);
        const anchor = hasTabbed ? camMount : legacyMount;
        if (!anchor || anchor.dataset.vcMounted === '1') return;
        if (!VC.renderCameraCard || !VC.renderIdentityCard || !VC.renderLiveVisionCard) {
            if (_mountTries++ < 80) setTimeout(mountIntoMultimodalPerception, 40);
            return;
        }
        anchor.dataset.vcMounted = '1';
        const irCard = (typeof VC.renderInstantReadCard === 'function') ? VC.renderInstantReadCard() : '';
        const recCard = (typeof VC.renderRecordingCard === 'function') ? VC.renderRecordingCard() : '';
        if (hasTabbed) {
            camMount.innerHTML = VC.renderCameraCard() + recCard;
            liveMount.innerHTML = VC.renderLiveVisionCard() + irCard;
            idMount.innerHTML = VC.renderIdentityCard();
        } else if (legacyMount) {
            legacyMount.innerHTML = VC.renderCameraCard() + recCard + VC.renderLiveVisionCard() + irCard + VC.renderIdentityCard();
        }
        VC.refreshStatus();
    }
    VC.tryMount = mountIntoMultimodalPerception;

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', mountIntoMultimodalPerception);
    } else {
        mountIntoMultimodalPerception();
    }
})();
