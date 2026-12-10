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
            clEl.textContent = locked ? 'LOCKED (LOCAL)' : 'CLOUD UNLOCKED';
            clEl.className = 'vc-stat-val ' + (locked ? 'is-safe' : 'is-warn');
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

        renderTelemetry(status);
    }

    function collectPayload() {
        const getChk = (id, fb = false) => { const el = document.getElementById(id); return el ? el.checked : fb; };
        const getVal = (id, fb = '') => { const el = document.getElementById(id); return el ? el.value : fb; };

        const unlocked = getChk('vc-cloud-unlock', false);
        const allowCloud = unlocked && getChk('vc-cloud-allow', false);

        return {
            camera_hub: {
                active_camera_id: getVal('vc-active-camera', 'usb_0'),
                prefer_browser_relay: getChk('vc-prefer-browser', true),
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
                poll_interval_sec: Math.max(2, Number(getVal('vc-fi-poll', '8')) || 8),
                similarity_threshold: Math.max(0.20, Math.min(0.85, Number(getVal('vc-fi-sim', '0.38')) || 0.38)),
                face_login_threshold: Math.max(0.30, Math.min(0.90, Number(getVal('vc-fi-login-sim', '0.45')) || 0.45)),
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
        if (!VC.renderCameraCard || !VC.renderIdentityCard) {
            if (_mountTries++ < 80) setTimeout(mountIntoMultimodalPerception, 40);
            return;
        }
        mount.dataset.vcMounted = '1';
        mount.innerHTML = VC.renderCameraCard() + VC.renderIdentityCard();
        VC.refreshStatus();
    }
    VC.tryMount = mountIntoMultimodalPerception;

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', mountIntoMultimodalPerception);
    } else {
        mountIntoMultimodalPerception();
    }
})();
