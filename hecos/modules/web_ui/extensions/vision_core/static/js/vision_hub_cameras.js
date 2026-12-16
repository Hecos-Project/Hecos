/* hecos/modules/web_ui/extensions/vision_core/static/js/vision_hub_cameras.js
 * Renders & manages Card 4 inside Multimodal Perception (#tab-vision):
 * Shared Multi-Camera Hub, Optical Privacy Shutter, 2-Step Cloud Vision Lock,
 * Custom IP/RTSP cameras, OmniStage relay hook, and RAM-only Test Capture.
 */
(function () {
    'use strict';
    const VC = (window.HecosVisionCoreHub = window.HecosVisionCoreHub || {});

    let _browserStream = null;
    let _browserRelayTimer = null;

    VC.escHtml = function (s) {
        return String(s ?? '')
            .replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    };

    VC.tip = function (text, title) {
        const t = VC.escHtml(text || '');
        const ttl = title ? ` data-hecos-tip-title="${VC.escHtml(title)}"` : '';
        return `<span class="tooltip-icon vc-help-tip"${ttl} data-hecos-tip="${t}" aria-label="${t}">?</span>`;
    };

    VC.renderCameraCard = function () {
        const tip = VC.tip;
        return `
        <div class="card" id="vc-camera-card">
            <div class="card-header">
                <div class="card-title-group">
                    <div class="card-title">
                        <i class="fas fa-video"></i> Shared Multi-Camera Hub &amp; Optical Privacy Shutter
                        ${tip('Unified RAM-only camera broker shared by Chat, Webcam Feed, Face Identity, and Proactive Companion. No frames are written to disk unless you click Save to snapshots/.', 'Shared Multi-Camera Hub')}
                    </div>
                    <div class="card-desc">
                        Unified camera broker shared across Chat, Face Identity, Proactive Companion, and future OmniStage Viewer.
                        All optical frames stay strictly in RAM (zero disk snapshots).
                    </div>
                </div>
            </div>

            <div class="vc-stats-grid">
                <div class="vc-stat-tile">
                    <span class="vc-stat-val is-safe" id="vc-stat-shutter">CLOSED (SAFE)</span>
                    <span class="vc-stat-lbl">Optical Shutter ${tip('Master hardware privacy gate. When CLOSED (SAFE), background loops and proactive triggers can never capture webcam frames.', 'Optical Shutter')}</span>
                </div>
                <div class="vc-stat-tile">
                    <span class="vc-stat-val is-inactive" id="vc-stat-cloud-lock">INACTIVE (LOCKED)</span>
                    <span class="vc-stat-lbl">Camera Cloud Lock ${tip('Indicates whether live webcam frames are allowed to leave local Ollama and reach Cloud Vision models. Locked & inactive by default.', 'Camera Cloud Lock')}</span>
                </div>
                <div class="vc-stat-tile">
                    <span class="vc-stat-val" id="vc-stat-models">CHECKING...</span>
                    <span class="vc-stat-lbl">Face ONNX Engine ${tip('Status of the offline CPU face recognition models (OpenCV YuNet detector + SFace 128-D embedder, 0 MB VRAM).', 'Face ONNX Engine')}</span>
                </div>
                <div class="vc-stat-tile">
                    <span class="vc-stat-val" id="vc-stat-viewer">STANDBY</span>
                    <span class="vc-stat-lbl">Live Viewer ${tip('Latest identity recognized in front of the screen (Owner, Family, Guest, Unknown Visitor, or Shutter Closed).', 'Live Viewer')}</span>
                </div>
            </div>

            <div class="field-group">
                <div class="toggle-row">
                    <div class="toggle-info">
                        <strong>Master Optical Privacy Shutter (Allow Live Camera Perception)</strong>
                        ${tip('Safety switch (CLOSED by default). Turn ON only when you want Face Identity, Presence Tracking, or Proactive Companion to observe the selected camera.', 'Master Optical Privacy Shutter')}
                        <div class="toggle-sub">CLOSED by default. When OFF, background presence tracking and proactive triggers can never touch any camera.</div>
                    </div>
                    <label class="switch">
                        <input type="checkbox" id="vc-shutter-open" onchange="window.vcSaveConfig()">
                        <span class="slider"></span>
                    </label>
                </div>

                <div class="vc-grid-2" style="margin-top:10px;">
                    <div class="toggle-row">
                        <div class="toggle-info">
                            Prefer Browser / Webcam Feed Relay
                            ${tip('When the browser Webcam Feed widget or Browser Relay is live, Hecos pulls ephemeral JPEG frames from it instead of opening USB hardware directly—avoiding Windows DirectShow lock conflicts.', 'Prefer Browser Relay')}
                            <div class="toggle-sub">Shares live browser camera stream to prevent Windows DirectShow device-busy locks.</div>
                        </div>
                        <label class="switch">
                            <input type="checkbox" id="vc-prefer-browser" onchange="window.vcSaveConfig()">
                            <span class="slider"></span>
                        </label>
                    </div>
                    <div class="toggle-row">
                        <div class="toggle-info">
                            Auto-Pause in Incognito Mode
                            ${tip('Automatically freezes all background webcam polling and clears live viewer injection whenever Hecos enters Incognito privacy mode.', 'Auto-Pause in Incognito')}
                            <div class="toggle-sub">Immediately suspends background presence checks whenever Privacy Mode is Incognito.</div>
                        </div>
                        <label class="switch">
                            <input type="checkbox" id="vc-pause-incognito" onchange="window.vcSaveConfig()">
                            <span class="slider"></span>
                        </label>
                    </div>
                </div>

                <!-- Primary Camera Selector -->
                <div class="field" style="margin-top:14px;">
                    <label for="vc-active-camera">Primary Camera Source (USB / Integrated / Browser / IP RTSP / OmniStage) ${tip('Active optical device used across Hecos vision features. Use Scan / Detect to probe camera resolutions, Test RAM Snapshot to preview, or Start Browser Relay to share the browser camera stream.', 'Primary Camera Source')}</label>
                    <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
                        <select id="vc-active-camera" class="config-input" style="flex:1; min-width:220px;" onchange="window.vcOnCameraSelected()"></select>
                        <button type="button" class="vc-btn-mini" onclick="window.vcScanCameras(true)" title="Probe USB/DirectShow & browser camera capabilities (supported resolutions & native max)">
                            <i class="fas fa-magnifying-glass"></i> Scan &amp; Detect
                        </button>
                        <button type="button" class="vc-btn-mini vc-btn-primary" onclick="window.vcTestCapture()" title="Capture a single ephemeral frame in RAM only (nothing written to disk)">
                            <i class="fas fa-camera"></i> Test RAM Snapshot
                        </button>
                        <button type="button" class="vc-btn-mini" id="vc-browser-relay-btn" onclick="window.vcToggleBrowserRelay()" title="Stream your browser webcam into Hecos RAM relay so Chat, Presence, and Central Hub can share one camera cleanly">
                            <i class="fas fa-tower-broadcast"></i> Start Browser Relay
                        </button>
                    </div>
                    <div id="vc-cam-caps-box" class="vc-model-cap-note is-auto" style="margin-top:8px;">
                        <i class="fas fa-sliders-h"></i>
                        <span id="vc-cam-caps-text">Click <strong>Scan &amp; Detect</strong> to inspect native hardware resolutions supported by your webcam.</span>
                    </div>
                </div>

                <!-- Camera Capture Resolution -->
                <div class="vc-grid-3" style="margin-top:10px;">
                    <div class="field">
                        <label for="vc-capture-res-mode">Camera Capture Resolution ${tip('Hardware acquisition resolution requested from the webcam. Auto Maximum automatically selects the highest supported resolution detected on the selected camera.', 'Camera Capture Resolution')}</label>
                        <select id="vc-capture-res-mode" class="config-input" onchange="window.vcOnCaptureResModeChange()">
                            <option value="auto_max">🔥 Auto Maximum (Best Supported)</option>
                            <option value="3840x2160">3840 × 2160 (4K UHD)</option>
                            <option value="2560x1440">2560 × 1440 (2K QHD)</option>
                            <option value="1920x1080">1920 × 1080 (Full HD)</option>
                            <option value="1280x720">1280 × 720 (HD 720p)</option>
                            <option value="640x480">640 × 480 (VGA 480p)</option>
                            <option value="custom">Custom Width × Height</option>
                        </select>
                    </div>
                    <div class="field" id="vc-custom-cap-w-wrap">
                        <label for="vc-cap-width">Capture Width (px) ${tip('Fallback or custom frame width requested when opening USB/Browser camera streams.', 'Capture Width')}</label>
                        <input type="number" id="vc-cap-width" min="320" max="3840" step="16" value="1920" class="config-input" onchange="window.vcSaveConfig()">
                    </div>
                    <div class="field" id="vc-custom-cap-h-wrap">
                        <label for="vc-cap-height">Capture Height (px) ${tip('Fallback or custom frame height requested when opening USB/Browser camera streams.', 'Capture Height')}</label>
                        <input type="number" id="vc-cap-height" min="240" max="2160" step="16" value="1080" class="config-input" onchange="window.vcSaveConfig()">
                    </div>
                </div>

                <!-- Optional OmniStage / go2rtc Relay URL -->
                <div class="field" style="margin-top:10px;">
                    <label for="vc-omnistage-url">OmniStage / go2rtc Snapshot Relay URL (Optional) ${tip('Optional HTTP snapshot endpoint (e.g. go2rtc or OmniStage frame URL). When set, Hecos can fetch low-latency shared frames without exclusive hardware locks.', 'OmniStage / go2rtc Relay URL')}</label>
                    <input type="text" id="vc-omnistage-url" class="config-input"
                        placeholder="e.g. http://127.0.0.1:1984/api/frame.jpeg?src=webcam" onchange="window.vcSaveConfig()">
                </div>

                <!-- Custom IP / RTSP Cameras -->
                <div style="margin-top:12px;">
                    <div class="vc-section-label" style="margin-bottom:6px;">
                        Custom IP / RTSP / HTTP Cameras
                        ${tip('Register external IP cameras, RTSP streams, or HTTP snapshot endpoints so they appear as selectable camera sources above.', 'Custom IP / RTSP / HTTP Cameras')}
                    </div>
                    <div id="vc-custom-cams-list" style="display:flex; flex-direction:column; gap:6px; margin:6px 0;"></div>
                    <div style="display:flex; gap:8px; flex-wrap:wrap; margin-top:6px;">
                        <input type="text" id="vc-new-cam-name" class="config-input" placeholder="Camera Name (e.g. Desk IP Cam)" style="flex:1; min-width:150px;" title="Friendly display name for this camera">
                        <select id="vc-new-cam-kind" class="config-input" style="width:145px;" title="Stream protocol (RTSP video stream or HTTP JPEG snapshot)">
                            <option value="rtsp">RTSP Stream</option>
                            <option value="http_mjpeg">HTTP Snapshot</option>
                        </select>
                        <input type="text" id="vc-new-cam-url" class="config-input" placeholder="rtsp://user:pass@192.168.1.50/stream1" style="flex:2; min-width:200px;" title="Full RTSP or HTTP snapshot URL (credentials stay in local vision.yaml)">
                        <button type="button" class="vc-btn-mini" onclick="window.vcAddCustomCamera()" title="Save this IP/HTTP camera into vision.yaml">
                            <i class="fas fa-plus"></i> Add Cam
                        </button>
                    </div>
                </div>

                <!-- False-Positive Ignored Zones (Ctrl+Click on Webcam Feed) -->
                <div style="margin-top:12px; padding-top:12px; border-top:1px dashed var(--border);">
                    <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap; margin-bottom:6px;">
                        <div style="display:flex; align-items:center; gap:6px; font-size:0.84rem; font-weight:600; color:var(--text);">
                            <i class="fas fa-ban" style="color:#f87171;"></i>
                            <span>False-Positive Masked Zones (Ctrl+Click on Webcam)</span>
                            ${tip('Areas masked out on the live webcam feed (such as mirrors, reflections, or wall posters). Hold Ctrl and Click (or Ctrl+Drag a rectangle) directly over any false reticle on the Webcam Feed widget to ignore faces, objects, and motion inside it. Preserved across Vision Preset switches.', 'False-Positive Masked Zones')}
                        </div>
                        <button type="button" class="vc-btn-mini vc-btn-danger" id="vc-clear-ignored-zones-btn" onclick="window.vcClearIgnoredZones()" style="display:none;" title="Remove all masked false-positive zones">
                            <i class="fas fa-trash-can"></i> Clear All
                        </button>
                    </div>
                    <div id="vc-ignored-zones-list" class="vc-custom-cams-list"></div>
                </div>

                <!-- RAM-Only Test Preview Stage -->
                <div id="vc-preview-stage" class="vc-preview-stage" style="display:none;">
                    <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap; font-size:0.78rem; color:var(--muted);">
                        <span id="vc-preview-caption">RAM-only preview</span>
                        <div style="display:flex; gap:6px; align-items:center;">
                            <button type="button" class="vc-btn-mini" onclick="window.vcTestCapture(true)" title="Explicitly save a JPG copy into hecos/media/snapshots">
                                <i class="fas fa-floppy-disk"></i> Save to snapshots/
                            </button>
                            <button type="button" class="vc-btn-mini" onclick="document.getElementById('vc-preview-stage').style.display='none';">
                                <i class="fas fa-times"></i> Hide
                            </button>
                        </div>
                    </div>
                    <img id="vc-preview-img" class="vc-preview-media" alt="Ephemeral RAM Snapshot">
                    <video id="vc-browser-video" class="vc-preview-media" autoplay playsinline muted style="display:none;"></video>
                </div>

                <!-- 2-Step Privacy Lock for Cloud Vision on Camera Frames -->
                <div class="vc-lock-box is-inactive" id="vc-cloud-lock-box">
                    <div class="vc-lock-banner">
                        <i class="fas fa-lock" id="vc-cloud-lock-icon" style="margin-top:2px; font-size:1rem;"></i>
                        <div style="flex:1;">
                            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap; margin-bottom:2px;">
                                <strong>Privacy Lock: Camera Frames &rarr; Cloud Vision LLM</strong>
                                <span class="vc-lock-status-pill is-inactive" id="vc-cloud-lock-badge">
                                    <i class="fas fa-ban"></i> INACTIVE
                                </span>
                                ${tip('Double safety lock keeping live webcam frames strictly local on your machine. Even if enabled, camera uploads to Cloud remain permanently blocked during Incognito mode.', 'Privacy Lock: Camera Frames to Cloud')}
                            </div>
                            <span>LOCKED BY DEFAULT (INACTIVE). Live webcam frames stay strictly on local Ollama vision models (and local CPU YuNet/SFace). Unlock only if you intentionally authorize sending live camera frames to Cloud Vision models (always blocked in Incognito).</span>
                        </div>
                    </div>
                    <div class="toggle-row vc-lock-step1-row">
                        <div class="toggle-info">
                            Step 1: Intentionally Unlock Cloud Vision for Camera Frames
                            ${tip('Safety interlock gate: must be turned ON first before Step 2 becomes editable. Turning Step 1 OFF immediately locks and disables Step 2.', 'Step 1: Unlock Camera Cloud Gate')}
                        </div>
                        <label class="switch">
                            <input type="checkbox" id="vc-cloud-unlock" onchange="window.vcOnCloudLockChange()">
                            <span class="slider"></span>
                        </label>
                    </div>
                    <div class="toggle-row vc-locked-row" id="vc-cloud-allow-row">
                        <div class="toggle-info">
                            Step 2: Allow Camera Frames to Use Cloud Vision Bridge (Gemini / OpenAI)
                            ${tip('Explicitly permits sending ephemeral camera frames to Cloud Vision Bridge when local inspection is unavailable (permanently overridden to OFF in Incognito mode).', 'Step 2: Allow Camera Cloud Bridge')}
                        </div>
                        <label class="switch">
                            <input type="checkbox" id="vc-cloud-allow" disabled onchange="window.vcSaveConfig()">
                            <span class="slider"></span>
                        </label>
                    </div>
                </div>
            </div>
        </div>`;
    };

    VC.applyCloudLockUI = function (unlocked, allowed) {
        const box = document.getElementById('vc-cloud-lock-box');
        const icon = document.getElementById('vc-cloud-lock-icon');
        const badge = document.getElementById('vc-cloud-lock-badge');
        const row = document.getElementById('vc-cloud-allow-row');
        const cbUnlock = document.getElementById('vc-cloud-unlock');
        const cbAllow = document.getElementById('vc-cloud-allow');
        const isUnlocked = Boolean(unlocked);
        const isAllowed = Boolean(isUnlocked && allowed);
        if (cbUnlock) cbUnlock.checked = isUnlocked;
        if (cbAllow) {
            cbAllow.disabled = !isUnlocked;
            cbAllow.checked = isAllowed;
        }
        if (row) row.classList.toggle('vc-locked-row', !isUnlocked);
        if (box) {
            box.classList.toggle('is-unlocked', isAllowed);
            box.classList.toggle('is-inactive', !isAllowed);
        }
        if (icon) icon.className = isAllowed ? 'fas fa-lock-open' : 'fas fa-lock';
        if (badge) {
            badge.className = 'vc-lock-status-pill ' + (isAllowed ? 'is-active' : 'is-inactive');
            badge.innerHTML = isAllowed
                ? '<i class="fas fa-triangle-exclamation"></i> ACTIVE (CLOUD UNLOCKED)'
                : (isUnlocked
                    ? '<i class="fas fa-lock"></i> INACTIVE (STEP 2 OFF)'
                    : '<i class="fas fa-ban"></i> INACTIVE (LOCKED)');
        }
    };

    let _lastCamerasCache = [];

    VC.populateCameraSelect = function (cameras, selectedId) {
        const sel = document.getElementById('vc-active-camera');
        _lastCamerasCache = Array.isArray(cameras) ? cameras : [];
        if (!sel) return;
        const esc = VC.escHtml;
        sel.innerHTML = _lastCamerasCache.map((c) => {
            const tag = c.kind === 'browser'
                ? (c.available ? ` [LIVE ${c.resolution || ''}]`.replace(' ]', ']') : ' [idle]')
                : (c.resolution ? ` [${c.resolution}]` : '');
            return `<option value="${esc(c.id)}">${esc(c.name)}${esc(tag)}</option>`;
        }).join('');
        if (selectedId && [...sel.options].some((o) => o.value === selectedId)) {
            sel.value = selectedId;
        }
        VC.renderSelectedCameraCaps();
        if (typeof VC.renderWatchedCamerasCheckboxes === 'function') {
            const cfg = typeof VC.getConfig === 'function' ? VC.getConfig() : null;
            const picked = (cfg && cfg.live_vision && cfg.live_vision.watched_camera_ids) || [];
            VC.renderWatchedCamerasCheckboxes(_lastCamerasCache, picked);
        }
    };

    VC.renderSelectedCameraCaps = function (browserTrackCaps) {
        const box = document.getElementById('vc-cam-caps-text');
        if (!box) return;
        const selId = document.getElementById('vc-active-camera')?.value || 'usb_0';
        const cam = _lastCamerasCache.find((c) => c.id === selId);
        const parts = [];
        if (cam) {
            if (cam.max_resolution && cam.max_resolution !== 'auto') {
                parts.push(`<strong>Max Detected:</strong> ${VC.escHtml(cam.max_resolution)}`);
            } else if (cam.resolution && cam.resolution !== 'auto') {
                parts.push(`<strong>Detected:</strong> ${VC.escHtml(cam.resolution)}`);
            }
            if (Array.isArray(cam.supported_resolutions) && cam.supported_resolutions.length) {
                parts.push(`<strong>Supported Modes:</strong> ${cam.supported_resolutions.map(VC.escHtml).join(', ')}`);
            }
            if (cam.fps) {
                parts.push(`<strong>FPS:</strong> ${VC.escHtml(cam.fps)}`);
            }
        }
        if (browserTrackCaps && browserTrackCaps.maxW && browserTrackCaps.maxH) {
            parts.push(`<strong>Browser Camera Max:</strong> ${browserTrackCaps.maxW}x${browserTrackCaps.maxH}` + (browserTrackCaps.activeW ? ` (Active: ${browserTrackCaps.activeW}x${browserTrackCaps.activeH})` : ''));
        }
        if (!parts.length) {
            box.innerHTML = 'Click <strong>Scan &amp; Detect</strong> to inspect native hardware &amp; browser camera capabilities.';
        } else {
            box.innerHTML = parts.join(' &nbsp;&middot;&nbsp; ');
        }
    };

    VC.applyCaptureResolutionUI = function (mode, width, height) {
        const modeEl = document.getElementById('vc-capture-res-mode');
        const wWrap = document.getElementById('vc-custom-cap-w-wrap');
        const hWrap = document.getElementById('vc-custom-cap-h-wrap');
        const m = String(mode || 'auto_max');
        if (modeEl && [...modeEl.options].some((o) => o.value === m)) {
            modeEl.value = m;
        }
        const isCustom = (modeEl?.value || m) === 'custom';
        if (wWrap) wWrap.style.opacity = isCustom ? '1' : '0.6';
        if (hWrap) hWrap.style.opacity = isCustom ? '1' : '0.6';
        const wEl = document.getElementById('vc-cap-width');
        const hEl = document.getElementById('vc-cap-height');
        if (!isCustom && m.includes('x')) {
            const [pw, ph] = m.split('x').map((n) => parseInt(n, 10));
            if (wEl && pw > 0) wEl.value = pw;
            if (hEl && ph > 0) hEl.value = ph;
        } else {
            if (wEl && width) wEl.value = width;
            if (hEl && height) hEl.value = height;
        }
    };

    window.vcOnCameraSelected = function () {
        VC.renderSelectedCameraCaps();
        window.vcSaveConfig();
    };

    window.vcOnCaptureResModeChange = function () {
        const mode = document.getElementById('vc-capture-res-mode')?.value || 'auto_max';
        VC.applyCaptureResolutionUI(mode);
        window.vcSaveConfig();
    };

    VC.renderCustomCamerasList = function (customCams) {
        const list = document.getElementById('vc-custom-cams-list');
        if (!list) return;
        const esc = VC.escHtml;
        if (!customCams || !customCams.length) {
            list.innerHTML = '<div style="font-size:0.76rem; color:var(--muted);">No custom RTSP/HTTP cameras configured yet.</div>';
            return;
        }
        list.innerHTML = customCams.map((c) => `
            <div class="vc-custom-cam-row">
                <div>
                    <strong>${esc(c.name)}</strong>
                    <span class="vc-badge vc-badge-info" style="margin-left:6px;">${esc(c.kind)}</span>
                    <code style="margin-left:6px; color:var(--muted); font-size:0.74rem;">${esc(c.url)}</code>
                </div>
                <button type="button" class="vc-btn-mini vc-btn-danger" onclick="window.vcRemoveCustomCamera('${esc(c.id)}')">
                    <i class="fas fa-trash"></i>
                </button>
            </div>
        `).join('');
    };

    VC.getBrowserStream = function () {
        return _browserStream;
    };

    VC.grabBrowserVideoB64 = function () {
        const candidates = [
            document.getElementById('vc-enr-live-video'),
            document.getElementById('vc-browser-video'),
            document.getElementById('webcam-feed-video'),
        ];
        const vid = candidates.find((el) => el && el.srcObject && el.readyState >= 2);
        if (!vid) return null;
        const canvas = document.createElement('canvas');
        canvas.width = vid.videoWidth || 640;
        canvas.height = vid.videoHeight || 480;
        const ctx = canvas.getContext('2d');
        ctx.drawImage(vid, 0, 0, canvas.width, canvas.height);
        return canvas.toDataURL('image/jpeg', 0.88);
    };

    window.vcOnCloudLockChange = function () {
        const unlocked = Boolean(document.getElementById('vc-cloud-unlock')?.checked);
        const cbAllow = document.getElementById('vc-cloud-allow');
        if (!unlocked && cbAllow) cbAllow.checked = false;
        VC.applyCloudLockUI(unlocked, Boolean(cbAllow && cbAllow.checked));
        window.vcSaveConfig();
    };

    window.vcScanCameras = async function (force) {
        try {
            const res = await fetch(`/api/ext/vision_core/cameras?probe=1&force=${force ? '1' : '0'}`);
            const data = await res.json();
            let browserCaps = null;
            if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
                try {
                    const tmpStream = _browserStream || await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 3840 }, height: { ideal: 2160 } } });
                    const track = tmpStream.getVideoTracks()[0];
                    if (track) {
                        const caps = typeof track.getCapabilities === 'function' ? track.getCapabilities() : {};
                        const sets = typeof track.getSettings === 'function' ? track.getSettings() : {};
                        browserCaps = {
                            maxW: caps.width?.max || sets.width || 0,
                            maxH: caps.height?.max || sets.height || 0,
                            activeW: sets.width || 0,
                            activeH: sets.height || 0,
                        };
                    }
                    if (!_browserStream) tmpStream.getTracks().forEach((t) => t.stop());
                } catch (_) {}
            }
            if (res.ok && data.ok) {
                const cfg = VC.getConfig();
                VC.populateCameraSelect(data.cameras || [], cfg?.camera_hub?.active_camera_id || 'usb_0');
                VC.renderSelectedCameraCaps(browserCaps);
                VC.toast(`Detected ${(data.cameras || []).length} camera source(s).`, false);
            }
        } catch (err) {
            VC.toast('Camera scan failed: ' + err, true);
        }
    };

    window.vcTestCapture = async function (saveToDisk) {
        const stage = document.getElementById('vc-preview-stage');
        const img = document.getElementById('vc-preview-img');
        const vid = document.getElementById('vc-browser-video');
        const cap = document.getElementById('vc-preview-caption');
        const camId = document.getElementById('vc-active-camera')?.value || 'usb_0';
        const browserB64 = VC.grabBrowserVideoB64 ? VC.grabBrowserVideoB64() : null;
        try {
            const res = await fetch('/api/ext/vision_core/test-capture', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    camera_id: camId,
                    image_b64: browserB64,
                    save_to_snapshots: Boolean(saveToDisk),
                }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                if (stage) stage.style.display = 'flex';
                if (vid && !_browserStream) vid.style.display = 'none';
                if (img) { img.src = data.data_url; img.style.display = 'block'; }
                if (cap) {
                    cap.textContent = data.saved_path
                        ? `Saved Snapshot -> ${data.saved_path} (${data.width}x${data.height})`
                        : `RAM-Only Snapshot — ${data.source_id} (${data.source_kind}, ${data.width}x${data.height}) · Zero disk write`;
                }
                if (data.saved_path) VC.toast(`Saved to ${data.saved_path}`, false);
            } else {
                VC.toast(data.error || 'Capture failed', true);
            }
        } catch (err) {
            VC.toast('Capture error: ' + err, true);
        }
    };

    window.vcToggleBrowserRelay = async function () {
        const btn = document.getElementById('vc-browser-relay-btn');
        const vid = document.getElementById('vc-browser-video');
        const stage = document.getElementById('vc-preview-stage');
        const img = document.getElementById('vc-preview-img');
        const cap = document.getElementById('vc-preview-caption');

        if (_browserStream) {
            _browserStream.getTracks().forEach((t) => t.stop());
            _browserStream = null;
            if (_browserRelayTimer) { clearInterval(_browserRelayTimer); _browserRelayTimer = null; }
            if (vid) { vid.srcObject = null; vid.style.display = 'none'; }
            if (stage && (!img || img.style.display === 'none')) stage.style.display = 'none';
            if (btn) btn.innerHTML = '<i class="fas fa-tower-broadcast"></i> Start Browser Relay';
            return;
        }

        try {
            const mode = document.getElementById('vc-capture-res-mode')?.value || 'auto_max';
            const reqW = mode === 'auto_max' ? 3840 : (parseInt(document.getElementById('vc-cap-width')?.value || '1920', 10) || 1920);
            const reqH = mode === 'auto_max' ? 2160 : (parseInt(document.getElementById('vc-cap-height')?.value || '1080', 10) || 1080);
            _browserStream = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: reqW }, height: { ideal: reqH } } });
            const track = _browserStream.getVideoTracks()[0];
            if (track && typeof VC.renderSelectedCameraCaps === 'function') {
                const caps = typeof track.getCapabilities === 'function' ? track.getCapabilities() : {};
                const sets = typeof track.getSettings === 'function' ? track.getSettings() : {};
                VC.renderSelectedCameraCaps({
                    maxW: caps.width?.max || sets.width || 0,
                    maxH: caps.height?.max || sets.height || 0,
                    activeW: sets.width || 0,
                    activeH: sets.height || 0,
                });
            }
            if (stage) stage.style.display = 'flex';
            if (img) img.style.display = 'none';
            if (vid) { vid.srcObject = _browserStream; vid.style.display = 'block'; }
            if (cap) cap.textContent = 'Live Browser Relay Active (RAM-only frames shared zero-conflict with Hecos Vision Core)';
            if (btn) btn.innerHTML = '<i class="fas fa-stop"></i> Stop Browser Relay';

            const pushOnce = async () => {
                const b64 = VC.grabBrowserVideoB64();
                if (!b64) return;
                try {
                    await fetch('/api/ext/vision_core/frame-relay', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ image_b64: b64, source_label: 'Multimodal Hub WebRTC' }),
                    });
                } catch (_) {}
            };
            setTimeout(pushOnce, 400);
            _browserRelayTimer = setInterval(pushOnce, 3000);
        } catch (err) {
            VC.toast('Browser camera permission error: ' + err.message, true);
        }
    };

    window.vcAddCustomCamera = function () {
        const name = (document.getElementById('vc-new-cam-name')?.value || '').trim();
        const kind = document.getElementById('vc-new-cam-kind')?.value || 'rtsp';
        const url = (document.getElementById('vc-new-cam-url')?.value || '').trim();
        if (!name || !url) {
            VC.toast('Enter both a Camera Name and Stream/Snapshot URL.', true);
            return;
        }
        const cfg = VC.getConfig();
        if (!cfg) return;
        cfg.camera_hub = cfg.camera_hub || {};
        cfg.camera_hub.custom_cameras = Array.isArray(cfg.camera_hub.custom_cameras) ? cfg.camera_hub.custom_cameras : [];
        const id = `${kind}_${name.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '') || Date.now()}`;
        cfg.camera_hub.custom_cameras.push({ id, name, kind, index: null, url, enabled: true });
        document.getElementById('vc-new-cam-name').value = '';
        document.getElementById('vc-new-cam-url').value = '';
        VC.renderCustomCamerasList(cfg.camera_hub.custom_cameras);
        window.vcSaveConfig();
    };

    window.vcRemoveCustomCamera = function (camId) {
        const cfg = VC.getConfig();
        if (!cfg || !cfg.camera_hub) return;
        cfg.camera_hub.custom_cameras = (cfg.camera_hub.custom_cameras || []).filter((c) => c.id !== camId);
        VC.renderCustomCamerasList(cfg.camera_hub.custom_cameras);
        window.vcSaveConfig();
    };
})();
