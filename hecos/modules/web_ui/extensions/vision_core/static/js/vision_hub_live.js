/* hecos/modules/web_ui/extensions/vision_core/static/js/vision_hub_live.js
 * Renders & manages Card 6 inside Multimodal Perception (#tab-vision):
 * Continuous Live Vision ("Eyes Always Open"): multi-camera round-robin watch list,
 * reactivity profile (Quiet / Balanced / Live), CPU motion gate overrides, Chat scene injection,
 * and live scene telemetry synchronized with Proactive Companion (`vision.live.*`).
 */
(function () {
    'use strict';
    const VC = (window.HecosVisionCoreHub = window.HecosVisionCoreHub || {});

    VC.renderLiveVisionCard = function () {
        const tip = VC.tip || (() => '');
        return `
        <div class="card" id="vc-live-vision-card">
            <div class="card-header">
                <div class="card-title-group">
                    <div class="card-title">
                        <i class="fas fa-eye"></i> Continuous Live Vision ("Eyes Always Open")
                        ${tip('Lets Hecos continuously observe your selected cameras via a 2-stage RAM-only pipeline (CPU motion gate -> privacy-locked VLM semantic diff) and spontaneously comment or alert via Proactive Companion.', 'Continuous Live Vision')}
                    </div>
                    <div class="card-desc">
                        Real-time visual awareness across one or more cameras. Reactions and voice output are managed by
                        <strong>Proactive Companion</strong> (<code>vision.live.*</code> rules, Quiet Hours &amp; DND respected).
                    </div>
                </div>
                <div style="display:flex; gap:8px; align-items:center;">
                    <span class="vc-lock-status-pill is-inactive" id="vc-live-status-pill">
                        <i class="fas fa-eye-slash"></i> INACTIVE
                    </span>
                </div>
            </div>

            <div class="field-group">
                <div class="toggle-row">
                    <div class="toggle-info">
                        <strong>Enable Continuous Live Vision Watcher</strong>
                        ${tip('Also toggleable anytime from the Chat sidebar (VISION button or Alt+V). Requires Master Optical Privacy Shutter OPEN; auto-pauses in Incognito mode.', 'Enable Continuous Live Vision')}
                        <div class="toggle-sub">Uses Local Ollama Vision by default. Uses Cloud Vision ONLY when the 2-Step Camera Cloud Lock above is unlocked.</div>
                    </div>
                    <label class="switch">
                        <input type="checkbox" id="vc-live-enabled" onchange="window.vcSaveConfig()">
                        <span class="slider"></span>
                    </label>
                </div>

                <div class="vc-grid-3" style="margin-top:14px;">
                    <div class="field">
                        <label for="vc-live-profile">Reactivity Profile ${tip('Controls how often Hecos inspects movement and comments spontaneously: Quiet = conservative, Balanced = natural friend, Live = fast real-time.', 'Reactivity Profile')}</label>
                        <select id="vc-live-profile" class="config-input" onchange="window.vcSaveConfig()">
                            <option value="quiet">Quiet (Minimal Commentary)</option>
                            <option value="balanced" selected>Balanced (Natural Companion)</option>
                            <option value="live">Live (Fast Real-Time)</option>
                        </select>
                    </div>
                    <div class="field">
                        <label for="vc-live-poll">Motion Poll Override (sec, 0=Auto) ${tip('How often CPU inspects RAM frames for visual change (0 uses the selected Reactivity Profile default).', 'Motion Poll Override')}</label>
                        <input type="number" id="vc-live-poll" min="0" max="60" step="0.5" value="0" class="config-input" onchange="window.vcSaveConfig()">
                    </div>
                    <div class="field">
                        <label for="vc-live-heartbeat">Low-Motion Heartbeat (sec) ${tip('Periodic fallback VLM glance interval even when scene movement stays low (0 disables low-motion checks).', 'Low-Motion Heartbeat')}</label>
                        <input type="number" id="vc-live-heartbeat" min="0" max="600" step="5" value="45" class="config-input" onchange="window.vcSaveConfig()">
                    </div>
                </div>

                <div class="vc-grid-3" style="margin-top:10px;">
                    <div class="toggle-row">
                        <div class="toggle-info">
                            Inject Scene into Chat
                            ${tip('Shares a short live scene block from watched cameras with Chat LLM so Hecos knows what you are doing or showing right now.', 'Inject Scene into Chat')}
                        </div>
                        <label class="switch">
                            <input type="checkbox" id="vc-live-chat-inject" onchange="window.vcSaveConfig()">
                            <span class="slider"></span>
                        </label>
                    </div>
                    <div class="toggle-row">
                        <div class="toggle-info">
                            Pause When TTS / Chat Busy
                            ${tip('Skips background VLM ticks while Hecos is actively speaking or generating a reply to avoid interrupting you or swapping VRAM.', 'Pause When Busy')}
                        </div>
                        <label class="switch">
                            <input type="checkbox" id="vc-live-pause-busy" onchange="window.vcSaveConfig()">
                            <span class="slider"></span>
                        </label>
                    </div>
                    <div class="toggle-row">
                        <div class="toggle-info">
                            Emit Proactive Events
                            ${tip('Publishes vision.live.commentary, vision.live.interaction, and vision.live.alert onto the Event Bus.', 'Emit Proactive Events')}
                        </div>
                        <label class="switch">
                            <input type="checkbox" id="vc-live-bus" onchange="window.vcSaveConfig()">
                            <span class="slider"></span>
                        </label>
                    </div>
                </div>

                <!-- Watched Cameras Multi-Select -->
                <div class="field" style="margin-top:14px;">
                    <label>
                        Watched Cameras for Continuous Vision
                        ${tip('Leave all unchecked to automatically follow the Primary Camera selected above, or check multiple cameras (USB, Browser Relay, IP RTSP) to monitor all of them in round-robin.', 'Watched Cameras')}
                    </label>
                    <div id="vc-live-cameras-list" style="display:flex; flex-wrap:wrap; gap:8px; margin-top:6px;"></div>
                    <div class="field-help">Leave unchecked to follow your Primary Camera automatically, or select multiple cameras to watch every feed together.</div>
                </div>

                <!-- Live Scene Readout -->
                <div class="vc-model-cap-note is-auto" id="vc-live-telemetry-box" style="margin-top:12px;">
                    <i class="fas fa-radar"></i>
                    <span id="vc-live-telemetry-text">Continuous Live Vision standby. Toggle ON here or via the Chat sidebar VISION button.</span>
                </div>
            </div>
        </div>`;
    };

    VC.renderWatchedCamerasCheckboxes = function (cameras, selectedIds) {
        const host = document.getElementById('vc-live-cameras-list');
        if (!host) return;
        const esc = VC.escHtml || ((s) => String(s ?? ''));
        const cams = Array.isArray(cameras) ? cameras : [];
        const picked = new Set(Array.isArray(selectedIds) ? selectedIds : []);
        if (!cams.length) {
            host.innerHTML = '<span style="font-size:12px; color:var(--muted);">No cameras listed yet — click Scan &amp; Detect above.</span>';
            return;
        }
        host.innerHTML = cams.map((c) => {
            const isChecked = picked.has(c.id);
            return `
            <label style="display:inline-flex; align-items:center; gap:6px; padding:6px 10px; border-radius:8px; border:1px solid var(--border); background:var(--glass); cursor:pointer; font-size:12px;">
                <input type="checkbox" class="vc-live-cam-chk" value="${esc(c.id)}" ${isChecked ? 'checked' : ''} onchange="window.vcSaveConfig()">
                <span>${esc(c.name || c.id)}</span>
                <span style="opacity:0.65; font-size:10px;">(${esc(c.kind || 'cam')})</span>
            </label>`;
        }).join('');
    };

    VC.collectLiveVisionPayload = function () {
        const getChk = (id, fb = false) => { const el = document.getElementById(id); return el ? el.checked : fb; };
        const getVal = (id, fb = '') => { const el = document.getElementById(id); return el ? el.value : fb; };
        const watched = [...document.querySelectorAll('.vc-live-cam-chk:checked')]
            .map((el) => String(el.value || '').trim())
            .filter(Boolean);
        return {
            enabled: getChk('vc-live-enabled', false),
            reactivity_profile: getVal('vc-live-profile', 'balanced') || 'balanced',
            poll_interval_sec: Math.max(0, Number(getVal('vc-live-poll', '0')) || 0),
            heartbeat_vlm_sec: Math.max(0, Number(getVal('vc-live-heartbeat', '45')) || 0),
            inject_scene_in_chat: getChk('vc-live-chat-inject', true),
            pause_when_llm_busy: getChk('vc-live-pause-busy', true),
            emit_bus_events: getChk('vc-live-bus', true),
            watched_camera_ids: watched,
        };
    };

    VC.applyLiveVisionToUI = function (cfg, status) {
        const setChk = (id, v) => { const el = document.getElementById(id); if (el) el.checked = Boolean(v); };
        const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v ?? ''; };
        const lv = (cfg && cfg.live_vision) || {};
        setChk('vc-live-enabled', lv.enabled);
        setVal('vc-live-profile', lv.reactivity_profile || 'balanced');
        setVal('vc-live-poll', lv.poll_interval_sec ?? 0);
        setVal('vc-live-heartbeat', lv.heartbeat_vlm_sec ?? 45);
        setChk('vc-live-chat-inject', lv.inject_scene_in_chat !== false);
        setChk('vc-live-pause-busy', lv.pause_when_llm_busy !== false);
        setChk('vc-live-bus', lv.emit_bus_events !== false);

        VC.renderWatchedCamerasCheckboxes((status && status.cameras) || [], lv.watched_camera_ids || []);
        VC.renderLiveTelemetry(status && status.live_vision);
    };

    VC.renderLiveTelemetry = function (lvStatus) {
        const pill = document.getElementById('vc-live-status-pill');
        const txt = document.getElementById('vc-live-telemetry-text');
        if (!lvStatus) return;
        const active = Boolean(lvStatus.active);
        if (pill) {
            pill.className = 'vc-lock-status-pill ' + (active ? 'is-active' : 'is-inactive');
            pill.innerHTML = lvStatus.incognito_active
                ? '<i class="fas fa-user-secret"></i> INCOGNITO PAUSED'
                : (active
                    ? '<i class="fas fa-eye"></i> WATCHING LIVE'
                    : (lvStatus.enabled && !lvStatus.shutter_open
                        ? '<i class="fas fa-lock"></i> SHUTTER CLOSED'
                        : '<i class="fas fa-eye-slash"></i> INACTIVE'));
        }
        if (txt) {
            const esc = VC.escHtml || ((s) => String(s ?? ''));
            if (lvStatus.last_observation) {
                const modeLbl = lvStatus.vlm_mode === 'cloud_unlocked' ? 'Cloud Opt-In' : 'Local Ollama';
                txt.innerHTML = `<strong>Active Mode:</strong> ${esc(modeLbl)} &middot; <strong>VLM Checks:</strong> ${Number(lvStatus.total_vlm_calls || 0)} &middot; <strong>Last Scene:</strong> ${esc(lvStatus.last_observation)}`;
            } else if (lvStatus.last_error) {
                txt.innerHTML = `<strong>Status Notice:</strong> ${esc(lvStatus.last_error)}`;
            } else if (active) {
                const cams = Array.isArray(lvStatus.watched_cameras) ? lvStatus.watched_cameras.map((c) => c.name).join(', ') : 'Primary Camera';
                txt.innerHTML = `<strong>Watching:</strong> ${esc(cams)} &middot; Waiting for motion or next VLM inspection tick...`;
            } else {
                txt.textContent = 'Continuous Live Vision standby. Toggle ON here or via the Chat sidebar VISION button.';
            }
        }
    };
})();
