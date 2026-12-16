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
                    <div class="card-title" style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                        <i class="fas fa-eye"></i><span>Continuous Live Vision ("Eyes Always Open")</span>
                        <span class="vc-lock-status-pill is-inactive" id="vc-live-status-pill">
                            <i class="fas fa-circle" style="font-size:7px; opacity:0.65;"></i> INACTIVE
                        </span>
                        ${tip('Lets Hecos continuously observe your selected cameras via a 2-stage RAM-only pipeline (CPU motion gate -> privacy-locked VLM semantic diff) and spontaneously comment or alert via Proactive Companion.', 'Continuous Live Vision')}
                    </div>
                    <div class="card-desc">
                        Real-time visual awareness across one or more cameras. Reactions and voice output are managed by
                        <strong>Proactive Companion</strong> (<code>vision.live.*</code> rules, Quiet Hours &amp; DND respected).
                    </div>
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
                    <div class="field">
                        <label for="vc-live-max-res">VLM Frame Resolution ${tip('Choose whether Live Vision downscales frames for faster local inference or sends Native/Maximum camera resolution (0 = No Downscale).', 'VLM Frame Resolution')}</label>
                        <select id="vc-live-max-res" class="config-input" onchange="window.vcSaveConfig()">
                            <option value="0">Native / Maximum (No Downscale)</option>
                            <option value="384">384 px (Ultra-Fast)</option>
                            <option value="512">512 px (Fast)</option>
                            <option value="640" selected>640 px (Balanced Speed)</option>
                            <option value="768">768 px (Crisp)</option>
                            <option value="1024">1024 px (High Detail)</option>
                            <option value="1536">1536 px (Ultra Detail)</option>
                            <option value="2048">2048 px (2K)</option>
                        </select>
                    </div>
                    <div class="field">
                        <label for="vc-live-jpeg-q">VLM JPEG Quality (30-100) ${tip('JPEG compression quality used when frames are resized below Native resolution.', 'VLM JPEG Quality')}</label>
                        <input type="number" id="vc-live-jpeg-q" min="30" max="100" step="1" value="82" class="config-input" onchange="window.vcSaveConfig()">
                    </div>
                    <div class="field">
                        <label for="vc-live-rapid-voice">Rapid Voice Cooldown ${tip('Auto bypasses Companion Global Voice Cooldown (45s) while in Live profile so visual reactions speak immediately.', 'Rapid Voice Cooldown')}</label>
                        <select id="vc-live-rapid-voice" class="config-input" onchange="window.vcSaveConfig()">
                            <option value="auto" selected>Auto (Bypass in Live Profile)</option>
                            <option value="always">Always Bypass Global Voice Cooldown</option>
                            <option value="respect">Respect Global Voice Cooldown</option>
                        </select>
                    </div>
                </div>

                <details class="vc-live-advanced" style="margin-top:12px; padding:10px 12px; border:1px solid var(--border); border-radius:10px; background:rgba(0,0,0,0.16);">
                    <summary style="cursor:pointer; font-weight:600; font-size:12.5px; color:var(--accent); display:flex; align-items:center; gap:6px;">
                        <i class="fas fa-sliders-h"></i> Advanced Cadence, Sensitivity, Tokens &amp; Per-Category Cooldowns
                    </summary>
                    <div class="vc-grid-3" style="margin-top:12px;">
                        <div class="field">
                            <label for="vc-live-motion">Motion Threshold (0=Auto) ${tip('Normalized frame change [0.004-0.5] needed to trigger VLM inspection (0 uses profile default).', 'Motion Threshold')}</label>
                            <input type="number" id="vc-live-motion" min="0" max="0.5" step="0.002" value="0" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-live-min-vlm">Min VLM Interval (sec, 0=Auto) ${tip('Minimum seconds between VLM calls per camera (0 uses profile default).', 'Min VLM Interval')}</label>
                            <input type="number" id="vc-live-min-vlm" min="0" max="300" step="0.5" value="0" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-live-min-comment">Min Comment Interval (sec, 0=Auto) ${tip('Minimum global cooldown between non-critical visual comments (0 uses profile default).', 'Min Comment Interval')}</label>
                            <input type="number" id="vc-live-min-comment" min="0" max="600" step="1" value="0" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-live-num-predict">VLM Max Output Tokens ${tip('Maximum output tokens generated per Live Vision JSON inspection (64-1024).', 'VLM Max Tokens')}</label>
                            <input type="number" id="vc-live-num-predict" min="64" max="1024" step="16" value="240" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-live-timeout">VLM Timeout (sec) ${tip('HTTP timeout in seconds per Live Vision VLM check (5-120).', 'VLM Timeout')}</label>
                            <input type="number" id="vc-live-timeout" min="5" max="120" step="1" value="25" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-live-cat-scale">Live Profile Cooldown Scale ${tip('Multiplier applied to per-category cooldowns when Reactivity Profile is Live (0.25 = 4x faster, 1.0 = unscaled).', 'Live Cooldown Scale')}</label>
                            <input type="number" id="vc-live-cat-scale" min="0.05" max="1" step="0.05" value="0.25" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                    </div>

                    <div class="field" style="margin-top:12px;">
                        <label style="font-size:12px; color:var(--muted);">Per-Category Anti-Spam Cooldowns (base seconds)</label>
                        <div class="vc-grid-3" id="vc-live-cat-cooldowns" style="margin-top:6px;">
                            <div class="field"><label for="vc-lv-cd-object_shown" style="font-size:11px;">Object Shown</label><input type="number" min="4" max="7200" id="vc-lv-cd-object_shown" class="config-input" value="60" onchange="window.vcSaveConfig()"></div>
                            <div class="field"><label for="vc-lv-cd-gesture" style="font-size:11px;">Gesture</label><input type="number" min="4" max="7200" id="vc-lv-cd-gesture" class="config-input" value="60" onchange="window.vcSaveConfig()"></div>
                            <div class="field"><label for="vc-lv-cd-pet" style="font-size:11px;">Pet</label><input type="number" min="4" max="7200" id="vc-lv-cd-pet" class="config-input" value="600" onchange="window.vcSaveConfig()"></div>
                            <div class="field"><label for="vc-lv-cd-person_entered" style="font-size:11px;">Person Entered</label><input type="number" min="4" max="7200" id="vc-lv-cd-person_entered" class="config-input" value="300" onchange="window.vcSaveConfig()"></div>
                            <div class="field"><label for="vc-lv-cd-activity_change" style="font-size:11px;">Activity Change</label><input type="number" min="4" max="7200" id="vc-lv-cd-activity_change" class="config-input" value="420" onchange="window.vcSaveConfig()"></div>
                            <div class="field"><label for="vc-lv-cd-eating" style="font-size:11px;">Eating</label><input type="number" min="4" max="7200" id="vc-lv-cd-eating" class="config-input" value="2700" onchange="window.vcSaveConfig()"></div>
                            <div class="field"><label for="vc-lv-cd-drinking" style="font-size:11px;">Drinking</label><input type="number" min="4" max="7200" id="vc-lv-cd-drinking" class="config-input" value="1800" onchange="window.vcSaveConfig()"></div>
                            <div class="field"><label for="vc-lv-cd-environment" style="font-size:11px;">Environment</label><input type="number" min="4" max="7200" id="vc-lv-cd-environment" class="config-input" value="900" onchange="window.vcSaveConfig()"></div>
                            <div class="field"><label for="vc-lv-cd-alert" style="font-size:11px;">Safety Alert</label><input type="number" min="4" max="7200" id="vc-lv-cd-alert" class="config-input" value="30" onchange="window.vcSaveConfig()"></div>
                        </div>
                    </div>
                </details>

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

                <!-- Optical Telemetry HUD (Webcam Feed Monitor Configuration) -->
                <details style="margin-top:12px;border:1px solid rgba(56,189,248,0.22);border-radius:8px;padding:10px 12px;background:rgba(15,23,42,0.38);">
                    <summary style="cursor:pointer;font-size:12px;font-weight:600;color:#e2e8f0;user-select:none;">
                        <i class="fas fa-crosshairs" style="margin-right:6px;color:#38bdf8;"></i>Optical Telemetry HUD (Webcam Feed Monitor)
                    </summary>
                    <div class="vc-grid-2" style="margin-top:10px;">
                        <div class="toggle-row">
                            <div class="toggle-info">
                                Enable Optical Telemetry HUD
                                ${tip('Turns the Webcam Feed widget into a synchronized optical monitor showing live detection state, VLM frame-capture lock pulse, face tracking brackets, and scrolling event logs.', 'Optical Telemetry HUD')}
                                <div class="toggle-sub">Master toggle for live monitor overlays in the Webcam Feed widget.</div>
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-hud-enabled" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>
                        <div class="toggle-row">
                            <div class="toggle-info">
                                Face Tracking Reticles
                                ${tip('Draws precision corner brackets, recognized name, and similarity confidence directly over detected faces on the Webcam Feed.', 'Face Tracking Reticles')}
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-hud-reticles" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>
                        <div class="toggle-row">
                            <div class="toggle-info">
                                CPU Motion Gate Meter
                                ${tip('Shows real-time normalized CPU motion level against the active threshold bar so you know what triggers VLM inspection.', 'CPU Motion Gate Meter')}
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-hud-motion" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>
                        <div class="toggle-row">
                            <div class="toggle-info">
                                VLM Capture &amp; Lock Sync Pulse
                                ${tip('Highlights the feed frame in cyan the exact instant a VLM frame is captured and in emerald when an object/gesture/event is confirmed.', 'VLM Sync Pulse')}
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-hud-sync" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>
                        <div class="toggle-row">
                            <div class="toggle-info">
                                Scrolling Event Ticker Log
                                ${tip('Displays the live optical event console inside Webcam Feed (face locks, motion spikes, VLM captures, and detected objects/actions).', 'Event Ticker Log')}
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-hud-log" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>
                        <div class="field">
                            <label for="vc-hud-max-lines">Max Log Lines (4–200)</label>
                            <input type="number" id="vc-hud-max-lines" min="4" max="200" step="1" value="80" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                    </div>

                    <div class="vc-grid-2" style="margin-top:10px; padding-top:10px; border-top:1px solid rgba(255,255,255,0.08);">
                        <div class="toggle-row">
                            <div class="toggle-info">
                                Show Filtered Phantoms (Ghost Debug)
                                ${tip('Draws dashed orange debug reticles over suppressed background shadows or false secondary detections so you can locate and cover them physically.', 'Filtered Phantom Debug Reticles')}
                                <div class="toggle-sub">Reveals exactly where false background faces occur on the video feed.</div>
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-hud-phantoms" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>
                        <div class="toggle-row">
                            <div class="toggle-info">
                                CPU Motion Regions Overlay
                                ${tip('Draws real-time dashed cyan bounding boxes around active movement contours (zero extra VRAM/models).', 'CPU Motion Regions')}
                                <div class="toggle-sub">Highlights live moving areas (~1 ms CPU).</div>
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-hud-motion-regions" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>
                        <div class="toggle-row" style="grid-column: 1 / -1;">
                            <div class="toggle-info" style="display:flex; flex-direction:column; gap:4px;">
                                <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                                    <span>Multi-Object Tracking (YOLOv8n ONNX · CPU)</span>
                                    <span class="vc-lock-status-pill is-inactive" id="vc-obj-model-pill">NOT INSTALLED</span>
                                    ${tip('Runs a local 12 MB YOLOv8n COCO detector on CPU to draw labeled multi-target reticles across people, cups, bottles, phones, pets, laptops, chairs, etc.', 'Local Multi-Object Tracking')}
                                    <button type="button" class="vc-reset-btn" id="vc-obj-dl-btn" onclick="window.vcDownloadObjectModel && window.vcDownloadObjectModel()">
                                        <i class="fas fa-download"></i> Download YOLOv8n (12.2 MB)
                                    </button>
                                </div>
                                <div class="toggle-sub">100% local &amp; offline CPU detector (80 COCO classes). Independent from Face Identity and Motion Regions.</div>
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-hud-objects" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>
                    </div>

                    <div class="vc-grid-3" style="margin-top:10px;">
                        <div class="field">
                            <label for="vc-hud-obj-conf">Object Min Confidence ${tip('Minimum YOLOv8n confidence score (0.15-0.90) to draw an object reticle (default: 0.42).', 'Object Confidence')}</label>
                            <input type="number" id="vc-hud-obj-conf" min="0.15" max="0.90" step="0.02" value="0.42" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-hud-obj-interval">Object Scan Interval (sec) ${tip('Seconds between CPU multi-object passes (0.2-10s; default: 1.2s).', 'Object Scan Interval')}</label>
                            <input type="number" id="vc-hud-obj-interval" min="0.2" max="10" step="0.2" value="1.2" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-hud-obj-classes">Object Class Filter (Blank = All 80) ${tip('Comma-separated COCO labels to highlight, e.g. person, cup, bottle, cell phone, cat, dog, laptop. Leave blank to track all 80 classes.', 'Object Class Filter')}</label>
                            <input type="text" id="vc-hud-obj-classes" class="config-input" placeholder="All 80 (or: person, cup, cell phone, cat)" onchange="window.vcSaveConfig()">
                        </div>
                    </div>
                </details>

                <!-- Live Scene Readout -->
                <div class="vc-model-cap-note is-auto" id="vc-live-telemetry-box" style="margin-top:12px;">
                    <i class="fas fa-wave-square"></i>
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

    const LIVE_COOLDOWN_KEYS = [
        'object_shown', 'gesture', 'pet', 'person_entered',
        'activity_change', 'eating', 'drinking', 'environment', 'alert'
    ];

    VC.collectLiveVisionPayload = function () {
        const getChk = (id, fb = false) => { const el = document.getElementById(id); return el ? el.checked : fb; };
        const getVal = (id, fb = '') => { const el = document.getElementById(id); return el ? el.value : fb; };
        const watched = [...document.querySelectorAll('.vc-live-cam-chk:checked')]
            .map((el) => String(el.value || '').trim())
            .filter(Boolean);
        const rapidSel = getVal('vc-live-rapid-voice', 'auto');
        const bypassVoice = rapidSel === 'always' ? true : (rapidSel === 'respect' ? false : null);
        const maxResRaw = getVal('vc-live-max-res', '640');
        const maxResVal = Number.isFinite(Number(maxResRaw)) ? Math.max(0, Math.min(4096, Number(maxResRaw))) : 640;

        const categoryCooldowns = {};
        LIVE_COOLDOWN_KEYS.forEach((cat) => {
            const raw = getVal(`vc-lv-cd-${cat}`, '');
            if (raw !== '') {
                const n = Number(raw);
                if (Number.isFinite(n) && n >= 4) categoryCooldowns[cat] = Math.round(n);
            }
        });

        const payload = {
            enabled: getChk('vc-live-enabled', false),
            reactivity_profile: getVal('vc-live-profile', 'balanced') || 'balanced',
            poll_interval_sec: Math.max(0, Number(getVal('vc-live-poll', '0')) || 0),
            motion_threshold: Math.max(0, Math.min(0.5, Number(getVal('vc-live-motion', '0')) || 0)),
            min_vlm_interval_sec: Math.max(0, Number(getVal('vc-live-min-vlm', '0')) || 0),
            min_comment_interval_sec: Math.max(0, Number(getVal('vc-live-min-comment', '0')) || 0),
            heartbeat_vlm_sec: Math.max(0, Number(getVal('vc-live-heartbeat', '45')) || 0),
            vlm_max_resolution_px: maxResVal,
            vlm_jpeg_quality: Math.max(30, Math.min(100, Number(getVal('vc-live-jpeg-q', '82')) || 82)),
            vlm_num_predict: Math.max(64, Math.min(1024, Number(getVal('vc-live-num-predict', '240')) || 240)),
            vlm_timeout_sec: Math.max(5, Math.min(120, Number(getVal('vc-live-timeout', '25')) || 25)),
            live_category_cooldown_scale: Math.max(0.05, Math.min(1.0, Number(getVal('vc-live-cat-scale', '0.25')) || 0.25)),
            bypass_global_voice_cooldown: bypassVoice,
            inject_scene_in_chat: getChk('vc-live-chat-inject', true),
            pause_when_llm_busy: getChk('vc-live-pause-busy', true),
            emit_bus_events: getChk('vc-live-bus', true),
            watched_camera_ids: watched,
        };
        if (Object.keys(categoryCooldowns).length) {
            payload.category_cooldowns = categoryCooldowns;
        }
        return payload;
    };

    VC.applyLiveVisionToUI = function (cfg, status) {
        const setChk = (id, v) => { const el = document.getElementById(id); if (el) el.checked = Boolean(v); };
        const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v ?? ''; };
        const lv = (cfg && cfg.live_vision) || {};
        setChk('vc-live-enabled', lv.enabled);
        setVal('vc-live-profile', lv.reactivity_profile || 'balanced');
        setVal('vc-live-poll', lv.poll_interval_sec ?? 0);
        setVal('vc-live-motion', lv.motion_threshold ?? 0);
        setVal('vc-live-min-vlm', lv.min_vlm_interval_sec ?? 0);
        setVal('vc-live-min-comment', lv.min_comment_interval_sec ?? 0);
        setVal('vc-live-heartbeat', lv.heartbeat_vlm_sec ?? 45);
        setVal('vc-live-max-res', String(lv.vlm_max_resolution_px ?? 640));
        setVal('vc-live-jpeg-q', lv.vlm_jpeg_quality ?? 82);
        setVal('vc-live-num-predict', lv.vlm_num_predict ?? 240);
        setVal('vc-live-timeout', lv.vlm_timeout_sec ?? 25);
        setVal('vc-live-cat-scale', lv.live_category_cooldown_scale ?? 0.25);
        const bypassVal = lv.bypass_global_voice_cooldown === true
            ? 'always'
            : (lv.bypass_global_voice_cooldown === false ? 'respect' : 'auto');
        setVal('vc-live-rapid-voice', bypassVal);
        const cds = lv.category_cooldowns || {};
        LIVE_COOLDOWN_KEYS.forEach((cat) => {
            if (cds[cat] !== undefined) setVal(`vc-lv-cd-${cat}`, cds[cat]);
        });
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
                    ? '<i class="fas fa-circle" style="font-size:7px;"></i> WATCHING LIVE'
                    : (lvStatus.enabled && !lvStatus.shutter_open
                        ? '<i class="fas fa-lock"></i> SHUTTER CLOSED'
                        : '<i class="fas fa-circle" style="font-size:7px; opacity:0.65;"></i> INACTIVE'));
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
