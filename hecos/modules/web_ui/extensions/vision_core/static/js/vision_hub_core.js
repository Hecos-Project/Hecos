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
        if (status.live_vision && typeof VC.renderLiveTelemetry === 'function') {
            VC.renderLiveTelemetry(status.live_vision);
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

        setChk('vc-fi-enabled', fi.enabled);
        setChk('vc-fi-presence', fi.presence_tracking_enabled);
        setChk('vc-fi-chat-inject', fi.inject_viewer_in_chat !== false);
        setChk('vc-fi-chat-glance', fi.auto_identify_on_chat_turn);
        setChk('vc-fi-bus', fi.emit_bus_events !== false);
        setChk('vc-fi-login', fi.face_login_enabled);
        setChk('vc-fi-liveness', fi.face_login_require_liveness !== false);
        setVal('vc-fi-poll', fi.poll_interval_sec ?? 8);
        setVal('vc-fi-sim', fi.similarity_threshold ?? 0.38);
        setVal('vc-fi-login-sim', fi.face_login_threshold ?? 0.45);
        setChk('vc-fi-align-native', fi.align_crop_on_native !== false);
        setChk('vc-fi-static-ghost', fi.static_ghost_filter_enabled !== false);
        setChk('vc-fi-suppress-changed', fi.suppress_changed_on_unknown !== false);
        setVal('vc-fi-ghost-motion', fi.static_ghost_min_motion ?? 0.008);
        setVal('vc-fi-unknown-misses', fi.confirm_unknown_misses ?? 3);
        setVal('vc-fi-absence', fi.absence_timeout_sec ?? 20);
        setVal('vc-fi-cont-delta', fi.continuity_threshold_delta ?? 0.06);
        setVal('vc-fi-cont-win', fi.continuity_window_sec ?? 120);
        setVal('vc-fi-unknown-min-px', fi.min_face_px_for_unknown ?? 44);
        setVal('vc-fi-unknown-min-score', fi.min_det_score_for_unknown ?? 0.78);

        const hud = cfg.optical_hud || {};
        setChk('vc-hud-enabled', hud.enabled !== false);
        setChk('vc-hud-reticles', hud.show_face_reticles !== false);
        setChk('vc-hud-motion', hud.show_motion_bar !== false);
        setChk('vc-hud-sync', hud.show_vlm_sync_banner !== false);
        setChk('vc-hud-log', hud.show_event_log !== false);
        setVal('vc-hud-max-lines', hud.max_log_lines ?? 16);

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
                similarity_threshold: getNum('vc-fi-sim', 0.38, 0.20, 0.85),
                face_login_threshold: getNum('vc-fi-login-sim', 0.45, 0.30, 0.90),
                align_crop_on_native: getChk('vc-fi-align-native', true),
                static_ghost_filter_enabled: getChk('vc-fi-static-ghost', true),
                suppress_changed_on_unknown: getChk('vc-fi-suppress-changed', true),
                static_ghost_min_motion: getNum('vc-fi-ghost-motion', 0.008, 0.001, 0.10),
                confirm_unknown_misses: Math.round(getNum('vc-fi-unknown-misses', 3, 1, 10)),
                absence_timeout_sec: Math.round(getNum('vc-fi-absence', 20, 5, 600)),
                continuity_threshold_delta: getNum('vc-fi-cont-delta', 0.06, 0.0, 0.15),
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
            optical_hud: {
                enabled: getChk('vc-hud-enabled', true),
                show_face_reticles: getChk('vc-hud-reticles', true),
                show_motion_bar: getChk('vc-hud-motion', true),
                show_vlm_sync_banner: getChk('vc-hud-sync', true),
                show_event_log: getChk('vc-hud-log', true),
                max_log_lines: Math.round(getNum('vc-hud-max-lines', 16, 4, 40)),
            },
        };
    }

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
            }
        } catch (err) {
            console.warn('[VisionCoreHub] Failed loading config:', err);
        }
    };

    let _mountTries = 0;
    function mountIntoMultimodalPerception() {
        const mount = document.getElementById('vision-core-mount');
        if (!mount || mount.dataset.vcMounted === '1') return;
        if (!VC.renderCameraCard || !VC.renderIdentityCard || !VC.renderLiveVisionCard) {
            if (_mountTries++ < 80) setTimeout(mountIntoMultimodalPerception, 40);
            return;
        }
        mount.dataset.vcMounted = '1';
        const irCard = (typeof VC.renderInstantReadCard === 'function') ? VC.renderInstantReadCard() : '';
        mount.innerHTML = VC.renderCameraCard() + VC.renderLiveVisionCard() + irCard + VC.renderIdentityCard();
        VC.refreshStatus();
    }
    VC.tryMount = mountIntoMultimodalPerception;

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', mountIntoMultimodalPerception);
    } else {
        mountIntoMultimodalPerception();
    }
})();
