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

    VC.renderCameraCard = function () {
        return `
        <div class="card" id="vc-camera-card">
            <div class="card-header">
                <div class="card-title-group">
                    <div class="card-title">
                        <i class="fas fa-video"></i> Shared Multi-Camera Hub &amp; Optical Privacy Shutter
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
                    <span class="vc-stat-lbl">Optical Shutter</span>
                </div>
                <div class="vc-stat-tile">
                    <span class="vc-stat-val is-safe" id="vc-stat-cloud-lock">LOCKED (LOCAL)</span>
                    <span class="vc-stat-lbl">Camera Cloud Lock</span>
                </div>
                <div class="vc-stat-tile">
                    <span class="vc-stat-val" id="vc-stat-models">CHECKING...</span>
                    <span class="vc-stat-lbl">Face ONNX Engine</span>
                </div>
                <div class="vc-stat-tile">
                    <span class="vc-stat-val" id="vc-stat-viewer">STANDBY</span>
                    <span class="vc-stat-lbl">Live Viewer</span>
                </div>
            </div>

            <div class="field-group">
                <div class="toggle-row">
                    <div class="toggle-info">
                        <strong>Master Optical Privacy Shutter (Allow Live Camera Perception)</strong>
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
                    <label for="vc-active-camera">Primary Camera Source (USB / Integrated / Browser / IP RTSP / OmniStage)</label>
                    <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
                        <select id="vc-active-camera" class="config-input" style="flex:1; min-width:220px;" onchange="window.vcSaveConfig()"></select>
                        <button type="button" class="vc-btn-mini" onclick="window.vcScanCameras(true)">
                            <i class="fas fa-magnifying-glass"></i> Scan USB
                        </button>
                        <button type="button" class="vc-btn-mini vc-btn-primary" onclick="window.vcTestCapture()">
                            <i class="fas fa-camera"></i> Test RAM Snapshot
                        </button>
                        <button type="button" class="vc-btn-mini" id="vc-browser-relay-btn" onclick="window.vcToggleBrowserRelay()">
                            <i class="fas fa-tower-broadcast"></i> Start Browser Relay
                        </button>
                    </div>
                </div>

                <!-- Optional OmniStage / go2rtc Relay URL -->
                <div class="field" style="margin-top:10px;">
                    <label for="vc-omnistage-url">OmniStage / go2rtc Snapshot Relay URL (Optional)</label>
                    <input type="text" id="vc-omnistage-url" class="config-input"
                        placeholder="e.g. http://127.0.0.1:1984/api/frame.jpeg?src=webcam" onchange="window.vcSaveConfig()">
                </div>

                <!-- Custom IP / RTSP Cameras -->
                <div style="margin-top:12px;">
                    <div class="vc-section-label" style="margin-bottom:6px;">Custom IP / RTSP / HTTP Cameras</div>
                    <div id="vc-custom-cams-list" style="display:flex; flex-direction:column; gap:6px; margin:6px 0;"></div>
                    <div style="display:flex; gap:8px; flex-wrap:wrap; margin-top:6px;">
                        <input type="text" id="vc-new-cam-name" class="config-input" placeholder="Camera Name (e.g. Desk IP Cam)" style="flex:1; min-width:150px;">
                        <select id="vc-new-cam-kind" class="config-input" style="width:145px;">
                            <option value="rtsp">RTSP Stream</option>
                            <option value="http_mjpeg">HTTP Snapshot</option>
                        </select>
                        <input type="text" id="vc-new-cam-url" class="config-input" placeholder="rtsp://user:pass@192.168.1.50/stream1" style="flex:2; min-width:200px;">
                        <button type="button" class="vc-btn-mini" onclick="window.vcAddCustomCamera()">
                            <i class="fas fa-plus"></i> Add Cam
                        </button>
                    </div>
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
                <div class="vc-lock-box" id="vc-cloud-lock-box">
                    <div class="vc-lock-banner">
                        <i class="fas fa-lock" id="vc-cloud-lock-icon" style="margin-top:2px; font-size:1rem;"></i>
                        <div>
                            <strong>Privacy Lock: Camera Frames &rarr; Cloud Vision LLM</strong><br>
                            <span>LOCKED BY DEFAULT. Live webcam frames are restricted strictly to local Ollama vision models (and local CPU YuNet/SFace). Unlock only if you intentionally authorize sending live camera frames to Cloud Vision models (always blocked in Incognito).</span>
                        </div>
                    </div>
                    <div class="toggle-row">
                        <div class="toggle-info">Step 1: Intentionally Unlock Cloud Vision for Camera Frames</div>
                        <label class="switch">
                            <input type="checkbox" id="vc-cloud-unlock" onchange="window.vcOnCloudLockChange()">
                            <span class="slider"></span>
                        </label>
                    </div>
                    <div class="toggle-row vc-locked-row" id="vc-cloud-allow-row">
                        <div class="toggle-info">Step 2: Allow Camera Frames to Use Cloud Vision Bridge (Gemini / OpenAI)</div>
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
        const row = document.getElementById('vc-cloud-allow-row');
        const cbUnlock = document.getElementById('vc-cloud-unlock');
        const cbAllow = document.getElementById('vc-cloud-allow');
        if (cbUnlock) cbUnlock.checked = Boolean(unlocked);
        if (cbAllow) {
            cbAllow.disabled = !unlocked;
            cbAllow.checked = Boolean(unlocked && allowed);
        }
        if (row) row.classList.toggle('vc-locked-row', !unlocked);
        if (box) box.classList.toggle('is-unlocked', Boolean(unlocked));
        if (icon) icon.className = unlocked ? 'fas fa-lock-open' : 'fas fa-lock';
    };

    VC.populateCameraSelect = function (cameras, selectedId) {
        const sel = document.getElementById('vc-active-camera');
        if (!sel) return;
        const esc = VC.escHtml;
        sel.innerHTML = (cameras || []).map((c) => {
            const tag = c.kind === 'browser'
                ? (c.available ? ' [LIVE]' : ' [idle]')
                : (c.resolution ? ` [${c.resolution}]` : '');
            return `<option value="${esc(c.id)}">${esc(c.name)}${esc(tag)}</option>`;
        }).join('');
        if (selectedId && [...sel.options].some((o) => o.value === selectedId)) {
            sel.value = selectedId;
        }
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
            if (res.ok && data.ok) {
                const cfg = VC.getConfig();
                VC.populateCameraSelect(data.cameras || [], cfg?.camera_hub?.active_camera_id || 'usb_0');
                VC.toast(`Found ${(data.cameras || []).length} camera source(s).`, false);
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
            _browserStream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 } });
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
