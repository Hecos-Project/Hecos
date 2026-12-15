/* hecos/modules/web_ui/extensions/vision_core/static/js/vision_hub_identity.js
 * Renders & manages Card 5 inside Multimodal Perception (#tab-vision):
 * Local CPU Face Identity Engine (YuNet + SFace ONNX, 0 VRAM), 1-click model download,
 * Face Identity Vault (vectors only), Chat Viewer Awareness, Live Recognition Test,
 * and Opt-In Biometric Face Login settings.
 */
(function () {
    'use strict';
    const VC = (window.HecosVisionCoreHub = window.HecosVisionCoreHub || {});

    let _dlPollTimer = null;
    let _enrCamStream = null;
    let _pendingPhotoFiles = [];

    VC.renderIdentityCard = function () {
        const tip = typeof VC.tip === 'function'
            ? VC.tip
            : ((text, title) => `<span class="tooltip-icon vc-help-tip"${title ? ` data-hecos-tip-title="${String(title).replace(/"/g, '&quot;')}"` : ''} data-hecos-tip="${String(text || '').replace(/"/g, '&quot;')}">?</span>`);
        return `
        <div class="card" id="vc-identity-card">
            <div class="card-header">
                <div class="card-title-group">
                    <div class="card-title">
                        <i class="fas fa-user-check"></i> Local Face Identity Vault, Chat Awareness &amp; Face Login
                        ${tip('100% local CPU biometric identity engine (OpenCV YuNet + SFace ONNX, 0 MB VRAM). Stores only 128-D normalized float vectors in SQLite—no raw photos are ever saved.', 'Local Face Identity Vault')}
                    </div>
                    <div class="card-desc">
                        Recognize who is physically sitting in front of the screen (Owner, Family, Friends, or Unknown Visitor)
                        and optionally unlock Hecos via Face Login. Runs 100% locally on CPU (0 MB VRAM, vector-only SQLite vault — zero photos saved).
                    </div>
                </div>
            </div>

            <!-- 1. Local ONNX Models Banner -->
            <div class="vc-model-banner" id="vc-model-banner">
                <div>
                    <div id="vc-model-title" class="vc-model-banner-title">
                        <i class="fas fa-microchip" style="color:var(--accent);"></i> Local Face Models (OpenCV YuNet + SFace ONNX)
                        ${tip('Lightweight OpenCV ONNX weights (~37 MB total) executed strictly offline on CPU without consuming GPU VRAM.', 'Local Face Models')}
                    </div>
                    <div id="vc-model-sub" style="font-size:12px; color:var(--muted); margin-top:3px;">Checking local model files...</div>
                </div>
                <button type="button" class="vc-btn-mini vc-btn-primary" id="vc-model-dl-btn" onclick="window.vcDownloadFaceModels()" title="Download YuNet & SFace ONNX models (~37 MB) into local cache">
                    <i class="fas fa-download"></i> Download Models (~37 MB)
                </button>
            </div>

            <!-- 2. Identity & Security Controls -->
            <div class="field-group">
                <div class="vc-grid-2">
                    <div class="toggle-row">
                        <div class="toggle-info">
                            Enable Face Identity Engine
                            ${tip('Master switch for YuNet face detection and SFace identity matching across Chat, Presence Tracker, and Face Login.', 'Enable Face Identity Engine')}
                            <div class="toggle-sub">Activates local YuNet + SFace recognition for identity queries, Chat, and Companion.</div>
                        </div>
                        <label class="switch">
                            <input type="checkbox" id="vc-fi-enabled" onchange="window.vcSaveConfig()">
                            <span class="slider"></span>
                        </label>
                    </div>

                    <div class="toggle-row">
                        <div class="toggle-info">
                            Background Presence Tracking
                            ${tip('Periodically checks the selected camera in RAM to detect arrivals, departures, identity changes, and unknown visitors (requires Master Optical Shutter OPEN).', 'Background Presence Tracking')}
                            <div class="toggle-sub">Periodically verifies who is at the desk (requires Optical Shutter OPEN).</div>
                        </div>
                        <label class="switch">
                            <input type="checkbox" id="vc-fi-presence" onchange="window.vcSaveConfig()">
                            <span class="slider"></span>
                        </label>
                    </div>

                    <div class="toggle-row">
                        <div class="toggle-info">
                            Inject Live Viewer Identity into Chat
                            ${tip('Informs the active Soul LLM who is physically seated at the screen (or alerts if someone else replaces the logged-in owner) without guessing faces from old profile photos.', 'Inject Live Viewer Identity')}
                            <div class="toggle-sub">Tells Hecos if another person (e.g. Bob or a stranger) sits down at your logged-in PC.</div>
                        </div>
                        <label class="switch">
                            <input type="checkbox" id="vc-fi-chat-inject" onchange="window.vcSaveConfig()">
                            <span class="slider"></span>
                        </label>
                    </div>

                    <div class="toggle-row">
                        <div class="toggle-info">
                            On-Demand Glance on Chat Turn
                            ${tip('Performs a single ephemeral RAM frame check right before sending a chat turn if Background Presence Tracking is turned OFF (requires Optical Shutter OPEN).', 'On-Demand Glance on Chat Turn')}
                            <div class="toggle-sub">Checks camera automatically when sending a chat message (if background polling is OFF).</div>
                        </div>
                        <label class="switch">
                            <input type="checkbox" id="vc-fi-chat-glance" onchange="window.vcSaveConfig()">
                            <span class="slider"></span>
                        </label>
                    </div>

                    <div class="toggle-row">
                        <div class="toggle-info">
                            Emit Event Bus Identity Events
                            ${tip('Publishes vision.identity.recognized, vision.identity.unknown_person, and vision.presence.left envelopes to Proactive Companion and automations.', 'Emit Event Bus Identity Events')}
                            <div class="toggle-sub">Broadcasts <code>vision.identity.*</code> &amp; <code>vision.presence.left</code> for Companion &amp; Flows.</div>
                        </div>
                        <label class="switch">
                            <input type="checkbox" id="vc-fi-bus" onchange="window.vcSaveConfig()">
                            <span class="slider"></span>
                        </label>
                    </div>

                    <div class="toggle-row">
                        <div class="toggle-info">
                            <strong>Enable Face Login on /login (Opt-In)</strong>
                            ${tip('Adds biometric Sign in with Face on the /login screen. Only enrolled profiles linked to a Hecos account AND explicitly marked "Allow Face Login" can authenticate.', 'Enable Face Login on /login')}
                            <div class="toggle-sub">Allows biometric sign-in for enrolled users explicitly marked "Allow Face Login" below.</div>
                        </div>
                        <label class="switch">
                            <input type="checkbox" id="vc-fi-login" onchange="window.vcSaveConfig()">
                            <span class="slider"></span>
                        </label>
                    </div>
                </div>

                <div class="vc-grid-3" style="margin-top:12px;">
                    <div class="field">
                        <label for="vc-fi-poll">Presence Poll Interval (sec) ${tip('Seconds between background presence scans when Background Presence Tracking is ON. Lower values react faster; higher values reduce CPU wakeups (default: 8s).', 'Presence Poll Interval')}</label>
                        <input type="number" id="vc-fi-poll" min="2" max="300" step="1" value="8" class="config-input" onchange="window.vcSaveConfig()">
                    </div>
                    <div class="field">
                        <label for="vc-fi-sim">Recognition Threshold (Cosine) ${tip('Minimum SFace cosine similarity (0.20–0.85) needed to recognize a face in chat/presence. Higher = stricter fewer false positives; lower = recognizes farther away (default: 0.38).', 'Recognition Threshold')}</label>
                        <input type="number" id="vc-fi-sim" min="0.20" max="0.85" step="0.01" value="0.38" class="config-input" onchange="window.vcSaveConfig()">
                    </div>
                    <div class="field">
                        <label for="vc-fi-login-sim">Face Login Threshold (Stricter) ${tip('Stricter cosine similarity threshold (0.30–0.90) enforced exclusively during biometric /login sign-in (recommended: 0.45–0.55).', 'Face Login Threshold')}</label>
                        <input type="number" id="vc-fi-login-sim" min="0.30" max="0.90" step="0.01" value="0.45" class="config-input" onchange="window.vcSaveConfig()">
                    </div>
                </div>

                <div class="toggle-row" style="margin-top:10px;">
                    <div class="toggle-info">
                        Require 2-Frame Liveness Check for Face Login
                        ${tip('Captures two sequential frames during Face Login and verifies subtle natural facial micro-motion to help block static printed or screen photo spoofing.', 'Require 2-Frame Liveness Check')}
                        <div class="toggle-sub">Compares two sequential frames to resist static photo spoofing during login.</div>
                    </div>
                    <label class="switch">
                        <input type="checkbox" id="vc-fi-liveness" onchange="window.vcSaveConfig()">
                        <span class="slider"></span>
                    </label>
                </div>

                <details style="margin-top:12px;border:1px solid rgba(255,255,255,0.08);border-radius:8px;padding:10px 12px;background:rgba(15,23,42,0.35);">
                    <summary style="cursor:pointer;font-size:12px;font-weight:600;color:#cbd5e1;user-select:none;">
                        <i class="fas fa-sliders-h" style="margin-right:6px;color:#38bdf8;"></i>Advanced Distance, Continuity &amp; False-Alert Filtering
                    </summary>
                    <div class="vc-grid-2" style="margin-top:10px;">
                        <div class="toggle-row">
                            <div class="toggle-info">
                                Full-Resolution Native Face Crop
                                ${tip('Maps detected face landmarks back to the native camera resolution (1080p/4K) before SFace recognition, sharply improving identification across the room (at ~2m+ distance).', 'Full-Resolution Native Face Crop')}
                                <div class="toggle-sub">Samples SFace directly from native Full HD/4K pixels instead of downscaled preview frames.</div>
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-fi-align-native" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>

                        <div class="toggle-row">
                            <div class="toggle-info">
                                Static Background Ghost Filter
                                ${tip('Suppresses stationary non-human false positives (walls, posters, chairs, shadows) that remain motionless at the exact same coordinates during background presence checks.', 'Static Background Ghost Filter')}
                                <div class="toggle-sub">Prevents motionless room objects from triggering false Unknown Visitor alerts when you step away.</div>
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-fi-static-ghost" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>

                        <div class="toggle-row">
                            <div class="toggle-info">
                                Suppress Double Changed Event on Unknown
                                ${tip('Emits only vision.identity.unknown_person instead of firing both identity.changed and unknown_person on unknown transitions.', 'Suppress Double Changed Event')}
                                <div class="toggle-sub">Avoids duplicate Proactive Companion triggers when an unknown person appears.</div>
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-fi-suppress-changed" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>
                    </div>

                    <div class="vc-grid-3" style="margin-top:10px;">
                        <div class="field">
                            <label for="vc-fi-ghost-motion">Ghost Filter Min Motion ${tip('Minimum normalized pixel luminance change inside a stationary unknown face box (0.001–0.10). Higher ignores subtle light flicker; lower reacts to subtler movement (default: 0.008).', 'Ghost Filter Min Motion')}</label>
                            <input type="number" id="vc-fi-ghost-motion" min="0.001" max="0.10" step="0.001" value="0.008" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-fi-unknown-misses">Confirm Unknown Polls ${tip('Consecutive non-inconclusive unrecognized background polls required before confirming Unknown Visitor — applies both when leaving desk and when returning from absent (default: 3).', 'Confirm Unknown Polls')}</label>
                            <input type="number" id="vc-fi-unknown-misses" min="1" max="10" step="1" value="3" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-fi-absence">Absence Timeout (sec) ${tip('Seconds without a visible face before emitting vision.presence.left (default: 20s).', 'Absence Timeout')}</label>
                            <input type="number" id="vc-fi-absence" min="5" max="600" step="1" value="20" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-fi-cont-delta">Continuity Grace Delta ${tip('Cosine similarity margin (0.00–0.15) keeping an already-confirmed viewer recognized when moving farther away or holding a mic (never used on Face Login; default: 0.06).', 'Continuity Grace Delta')}</label>
                            <input type="number" id="vc-fi-cont-delta" min="0" max="0.15" step="0.01" value="0.06" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-fi-cont-win">Continuity Window (sec) ${tip('Seconds since last confirmed recognition during which the continuity grace margin remains active (default: 120s).', 'Continuity Window')}</label>
                            <input type="number" id="vc-fi-cont-win" min="10" max="600" step="5" value="120" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-fi-unknown-min-px">Unknown Min Face Size (px) ${tip('Minimum face pixel width/height required to trigger an Unknown Visitor alert (smaller blurry shapes are treated as inconclusive; default: 44px).', 'Unknown Min Face Size')}</label>
                            <input type="number" id="vc-fi-unknown-min-px" min="16" max="200" step="1" value="44" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-fi-unknown-min-score">Unknown Min Det Score ${tip('Minimum YuNet face confidence score (0.50–0.98) required to trigger an Unknown Visitor alert (default: 0.78).', 'Unknown Min Det Score')}</label>
                            <input type="number" id="vc-fi-unknown-min-score" min="0.50" max="0.98" step="0.01" value="0.78" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                    </div>
                </details>
            </div>

            <!-- 3. Enrollment Studio (Live Camera + Photo Multi-Upload) -->
            <div class="vc-enroll-box" id="vc-enroll-box">
                <div class="vc-enroll-head">
                    <div class="vc-enroll-title">
                        <i class="fas fa-id-badge"></i> Enroll Face Profile (Vectors Only &middot; 3&ndash;5 Angles Recommended)
                        ${tip('Create or enrich a biometric profile using live camera captures or 1–5 uploaded photos. Only mathematical 128-D face vectors are kept; photos are discarded immediately from RAM.', 'Enroll Face Profile')}
                    </div>
                    <button type="button" class="vc-btn-mini vc-btn-primary" onclick="window.vcIdentifyNow()" title="Run an immediate one-shot live recognition test on the active camera and display confidence score">
                        <i class="fas fa-user-secret"></i> Who Is Here Now? (Test)
                    </button>
                </div>

                <div class="vc-grid-3">
                    <div class="field">
                        <label for="vc-enr-name">Display Name (e.g. Tony, Bob) ${tip('Name shown in Live Viewer, Chat awareness context, and Proactive Companion greetings.', 'Display Name')}</label>
                        <input type="text" id="vc-enr-name" class="config-input" placeholder="Tony">
                    </div>
                    <div class="field">
                        <label for="vc-enr-user">Link to Hecos Account (Optional) ${tip('Associates this face profile with a local Hecos user account (required for Face Login and for owner-mismatch warnings).', 'Link to Hecos Account')}</label>
                        <select id="vc-enr-user" class="config-input">
                            <option value="">None (Named Guest / Friend)</option>
                        </select>
                    </div>
                    <div class="field">
                        <label for="vc-enr-rel">Relationship ${tip('Relationship role injected into chat and proactive events so Hecos addresses owners, family, friends, or guests appropriately.', 'Relationship')}</label>
                        <select id="vc-enr-rel" class="config-input">
                            <option value="owner">Owner</option>
                            <option value="family">Family</option>
                            <option value="friend">Friend</option>
                            <option value="colleague">Colleague</option>
                            <option value="guest" selected>Guest</option>
                        </select>
                    </div>
                </div>

                <div class="vc-grid-2">
                    <div class="field" style="margin-bottom:0;">
                        <label for="vc-enr-notes">Optional Context Note (e.g. "My friend Bob") ${tip('Short optional hint given to the AI when this person is recognized on camera.', 'Optional Context Note')}</label>
                        <input type="text" id="vc-enr-notes" class="config-input" placeholder="Optional note for Chat awareness">
                    </div>
                    <div class="toggle-row" style="align-self:end;">
                        <div class="toggle-info">
                            Save Face Crop Previews in Vault
                            ${tip('Saves compact 192px face crop thumbnails inside local face_identities.db so uploaded/captured photos appear under Enrolled Face Profiles. Turn OFF for vectors-only mode; you can also strip photos anytime.', 'Save Face Crop Previews')}
                        </div>
                        <label class="switch">
                            <input type="checkbox" id="vc-enr-save-thumb" checked>
                            <span class="slider"></span>
                        </label>
                    </div>
                </div>

                <div class="vc-enroll-studio-grid">
                    <!-- Option A: Live Camera Capture -->
                    <div class="vc-enr-pane">
                        <div class="vc-enr-pane-title">
                            <i class="fas fa-video"></i> Option 1 &middot; Live Camera Capture
                            ${tip('Capture 3–5 angles directly from your live browser preview or active USB/IP camera. Slightly turning your head improves recognition from any posture.', 'Live Camera Capture')}
                        </div>
                        <div class="vc-enr-cam-preview">
                            <video id="vc-enr-live-video" autoplay playsinline muted></video>
                            <div id="vc-enr-cam-placeholder" class="vc-enr-cam-placeholder">
                                <i class="fas fa-camera" style="font-size:18px; color:var(--accent); display:block; margin-bottom:5px;"></i>
                                Start Live Preview to frame yourself, or click Capture directly using active USB/IP camera.
                            </div>
                        </div>
                        <div style="display:flex; gap:8px; flex-wrap:wrap;">
                            <button type="button" class="vc-btn-mini" id="vc-enr-cam-btn" onclick="window.vcToggleEnrollPreview()" title="Open local browser camera preview for framing before capturing samples">
                                <i class="fas fa-video"></i> Start Live Preview
                            </button>
                            <button type="button" class="vc-btn-mini vc-btn-primary" id="vc-enr-capture-btn" onclick="window.vcEnrollSample()" title="Capture one frame in RAM, extract 128-D SFace vector, and add it to the profile above">
                                <i class="fas fa-camera-retro"></i> Capture &amp; Enroll Vector Sample
                            </button>
                        </div>
                    </div>

                    <!-- Option B: Multi-Photo File Upload -->
                    <div class="vc-enr-pane">
                        <div class="vc-enr-pane-title">
                            <i class="fas fa-images"></i> Option 2 &middot; Upload Photos (Multi-Angle)
                            ${tip('Select or drop 1–5 portrait photos (front + slight left/right). Extracts 128-D vectors locally and optionally stores compact 192px face crop previews in the Vault below.', 'Upload Photos for Enrollment')}
                        </div>
                        <input type="file" id="vc-enr-files" accept="image/jpeg,image/png,image/webp,image/bmp" multiple style="display:none;" onchange="window.vcHandlePhotoSelect(this.files)">
                        <div id="vc-enr-dropzone" class="vc-dropzone"
                            onclick="document.getElementById('vc-enr-files')?.click()"
                            ondragover="event.preventDefault(); this.classList.add('is-dragover');"
                            ondragleave="this.classList.remove('is-dragover');"
                            ondrop="event.preventDefault(); this.classList.remove('is-dragover'); window.vcHandlePhotoSelect(event.dataTransfer?.files);">
                            <i class="fas fa-cloud-arrow-up vc-dropzone-ico"></i>
                            <div class="vc-dropzone-main">Click or Drop 1&ndash;5 Photos Here</div>
                            <div class="vc-dropzone-sub">
                                JPG, PNG or WebP (front, slight left/right). Extracts 128-D vectors + face crop preview thumbnails.
                            </div>
                        </div>
                        <div id="vc-enr-thumbs" class="vc-enr-thumbs" style="display:none;"></div>
                        <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
                            <button type="button" class="vc-btn-mini vc-btn-primary" id="vc-enr-upload-btn" onclick="window.vcEnrollUploadedPhotos()" disabled title="Extract 128-D face vectors from queued photos and save to the profile above">
                                <i class="fas fa-file-import"></i> Enroll Selected Photos (0)
                            </button>
                            <button type="button" class="vc-btn-mini" id="vc-enr-clear-files-btn" onclick="window.vcClearEnrollPhotos()" style="display:none;" title="Clear queued photos without enrolling">
                                <i class="fas fa-xmark"></i> Clear
                            </button>
                        </div>
                    </div>
                </div>

                <div id="vc-identity-result" class="vc-result-box" style="display:none;"></div>
            </div>

            <!-- 4. Enrolled Profiles Vault -->
            <div class="vc-vault-wrap" style="margin-top:18px;">
                <div class="vc-vault-head">
                    <div class="vc-section-label">
                        Enrolled Face Profiles (<span id="vc-profiles-count">0</span>)
                        ${tip('Local SQLite vault storing enrolled identities, angle coverage, face crop thumbnails (optional), linked Hecos accounts, and individual biometric samples. Click any photo to enlarge or × to remove an angle.', 'Enrolled Face Profiles Vault')}
                    </div>
                    <div id="vc-vault-summary-pills" class="vc-vault-summary-pills"></div>
                </div>
                <div id="vc-profiles-list" class="vc-profiles-list"></div>
            </div>
        </div>`;
    };

    VC.renderModelsStatus = function (models) {
        const banner = document.getElementById('vc-model-banner');
        const sub = document.getElementById('vc-model-sub');
        const btn = document.getElementById('vc-model-dl-btn');
        const statEl = document.getElementById('vc-stat-models');
        if (!models) return;

        const ready = Boolean(models.ready);
        const dl = models.download || {};
        if (banner) banner.classList.toggle('is-ready', ready);

        if (statEl) {
            statEl.textContent = ready ? 'READY (CPU · 0 VRAM)' : (dl.downloading ? `DOWNLOADING ${dl.progress_pct || 0}%` : 'NOT INSTALLED');
            statEl.className = 'vc-stat-val ' + (ready ? 'is-ok' : (dl.downloading ? 'is-warn' : 'is-err'));
        }

        if (ready) {
            const yMb = models.models?.yunet?.size_mb || 0.23;
            const sMb = models.models?.sface?.size_mb || 36.9;
            if (sub) sub.textContent = `Installed locally (YuNet ${yMb} MB + SFace ${sMb} MB) — 100% offline CPU inference.`;
            if (btn) { btn.style.display = 'none'; }
        } else if (dl.downloading) {
            if (sub) sub.textContent = `Downloading ${dl.current_model || 'ONNX models'}... ${dl.progress_pct || 0}%`;
            if (btn) { btn.disabled = true; btn.innerHTML = `<i class="fas fa-spinner fa-spin"></i> ${dl.progress_pct || 0}%`; }
        } else {
            const errTxt = dl.error ? ` (Last error: ${dl.error})` : '';
            if (sub) sub.textContent = `Download open-source OpenCV Zoo weights (YuNet 0.2 MB + SFace 37 MB) into hecos/data/models/vision/.${errTxt}`;
            if (btn) { btn.style.display = 'inline-flex'; btn.disabled = false; btn.innerHTML = '<i class="fas fa-download"></i> Download Models (~37 MB)'; }
        }
    };

    let _usersList = [];

    VC.populateUsersSelect = function (users) {
        _usersList = Array.isArray(users) ? users : [];
        const sel = document.getElementById('vc-enr-user');
        if (!sel) return;
        const esc = VC.escHtml;
        const prev = sel.value;
        sel.innerHTML = '<option value="">None (Named Guest / Friend)</option>' + _usersList.map((u) =>
            `<option value="${esc(u.username)}">${esc(u.display_name || u.username)} (@${esc(u.username)} · ${esc(u.role)})</option>`
        ).join('');
        if (prev) sel.value = prev;
    };

    function _formatShortDate(isoStr) {
        if (!isoStr) return '';
        try {
            const d = new Date(isoStr);
            if (isNaN(d.getTime())) return String(isoStr).slice(0, 10);
            return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' }) + ' ' +
                   d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
        } catch (_) {
            return String(isoStr).slice(0, 10);
        }
    }

    function _initials(name) {
        const parts = String(name || 'P').trim().split(/\s+/).filter(Boolean);
        if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
        return String(parts[0] || 'P').slice(0, 2).toUpperCase();
    }

    VC.renderProfiles = function (profiles) {
        const list = document.getElementById('vc-profiles-list');
        const cnt = document.getElementById('vc-profiles-count');
        const pills = document.getElementById('vc-vault-summary-pills');
        const items = Array.isArray(profiles) ? profiles : [];
        if (cnt) cnt.textContent = String(items.length);

        if (pills) {
            const totalSamples = items.reduce((acc, p) => acc + Number(p.sample_count || 0), 0);
            const loginCount = items.filter((p) => p.can_face_login).length;
            pills.innerHTML = items.length ? `
                <span class="vc-badge">${totalSamples} Vector Sample(s)</span>
                ${loginCount > 0 ? `<span class="vc-badge vc-badge-ok"><i class="fas fa-key"></i> ${loginCount} Face Login Ready</span>` : ''}
            ` : '';
        }

        if (!list) return;
        const esc = VC.escHtml;
        if (!items.length) {
            list.innerHTML = `
                <div class="vc-vault-empty">
                    <i class="fas fa-user-astronaut"></i>
                    <div>
                        <strong>No face profiles enrolled yet.</strong>
                        <div style="font-size:12px; color:var(--muted); margin-top:2px;">
                            Enter a name in the studio above and capture live angles or drop 1–5 portrait photos to get started.
                        </div>
                    </div>
                </div>`;
            return;
        }

        list.innerHTML = items.map((p) => {
            const samples = Array.isArray(p.samples) ? p.samples : [];
            const sampleCount = Number(p.sample_count || samples.length || 0);
            const avgDet = Number(p.avg_det_score || 0);
            const thumbCount = Number(p.thumb_count || samples.filter((s) => s.has_thumb).length || 0);
            const latestThumbId = p.latest_thumb_sample_id || (samples.slice().reverse().find((s) => s.has_thumb)?.id);
            const relClass = p.relation === 'owner'
                ? 'vc-rel-owner'
                : (p.relation === 'family' ? 'vc-rel-family' : (p.relation === 'friend' ? 'vc-badge-info' : ''));
            const coveragePct = Math.min(100, Math.round((sampleCount / 5) * 100));
            const updatedTxt = _formatShortDate(p.updated_at);

            const avatarHtml = latestThumbId
                ? `<button type="button" class="vc-profile-avatar-btn" onclick="window.vcOpenSampleModal('${esc(p.person_key)}', ${latestThumbId})" title="Click to preview latest enrolled face">
                       <img src="/api/ext/vision_core/identities/samples/${latestThumbId}/thumb?v=${encodeURIComponent(p.updated_at || '')}" alt="${esc(p.display_name)}" class="vc-profile-avatar-img">
                   </button>`
                : `<div class="vc-profile-monogram" title="No reference photo stored yet — click + Photos to add visual samples">${esc(_initials(p.display_name))}</div>`;

            const samplesHtml = samples.map((s, idx) => {
                const detStr = Number(s.det_score || 0).toFixed(2);
                const lbl = esc(s.sample_label || `sample_${idx + 1}`);
                const dateTip = s.created_at ? ` · ${_formatShortDate(s.created_at)}` : '';
                if (s.has_thumb && s.thumb_url) {
                    return `
                    <div class="vc-sample-tile" title="${lbl} (det ${detStr}${dateTip})">
                        <button type="button" class="vc-sample-thumb-btn" onclick="window.vcOpenSampleModal('${esc(p.person_key)}', ${s.id})">
                            <img src="${esc(s.thumb_url)}?v=${encodeURIComponent(s.created_at || '')}" alt="${lbl}" loading="lazy">
                        </button>
                        <button type="button" class="vc-sample-del" onclick="window.vcDeleteSample('${esc(p.person_key)}', ${s.id})" title="Delete this sample">&times;</button>
                        <div class="vc-sample-meta">
                            <span class="vc-sample-lbl">${lbl}</span>
                            <span class="vc-sample-det">${detStr}</span>
                        </div>
                    </div>`;
                }
                return `
                <div class="vc-sample-tile is-vector-only" title="Vector-only sample (${lbl}, det ${detStr}${dateTip}) — no photo preview stored">
                    <div class="vc-sample-vector-box">
                        <i class="fas fa-vector-square"></i>
                        <span>Vector #${idx + 1}</span>
                    </div>
                    <button type="button" class="vc-sample-del" onclick="window.vcDeleteSample('${esc(p.person_key)}', ${s.id})" title="Delete this vector sample">&times;</button>
                    <div class="vc-sample-meta">
                        <span class="vc-sample-lbl">${lbl}</span>
                        <span class="vc-sample-det">${detStr}</span>
                    </div>
                </div>`;
            }).join('');

            const userOpts = '<option value="">None (Guest / Friend)</option>' + _usersList.map((u) => {
                const sel = (u.username === p.linked_username) ? ' selected' : '';
                return `<option value="${esc(u.username)}"${sel}>${esc(u.display_name || u.username)} (@${esc(u.username)})</option>`;
            }).join('');

            const relOpts = ['owner', 'family', 'friend', 'colleague', 'guest'].map((r) =>
                `<option value="${r}"${p.relation === r ? ' selected' : ''}>${r.charAt(0).toUpperCase() + r.slice(1)}</option>`
            ).join('');

            return `
            <div class="vc-profile-card" data-person-key="${esc(p.person_key)}">
                <div class="vc-profile-top">
                    <div class="vc-profile-left">
                        ${avatarHtml}
                        <div class="vc-profile-info">
                            <div class="vc-profile-title-row">
                                <span class="vc-profile-name">${esc(p.display_name)}</span>
                                <span class="vc-badge ${relClass}">${esc(p.relation)}</span>
                                ${p.linked_username ? `<span class="vc-badge"><i class="fas fa-user"></i> @${esc(p.linked_username)}</span>` : ''}
                                <label class="vc-face-login-pill ${p.can_face_login ? 'is-on' : 'is-off'}" title="Toggle biometric Face Login for ${esc(p.display_name)} (saves immediately; requires Linked Hecos Account)">
                                    <input type="checkbox" ${p.can_face_login ? 'checked' : ''} onchange="window.vcQuickToggleFaceLogin('${esc(p.person_key)}', this.checked, this)">
                                    <i class="fas ${p.can_face_login ? 'fa-key' : 'fa-lock'}"></i>
                                    <span>${p.can_face_login ? 'Face Login: ON' : 'Face Login: OFF'}</span>
                                </label>
                            </div>
                            <div class="vc-profile-subrow">
                                <span><i class="fas fa-layer-group"></i> <strong>${sampleCount}</strong>/5 angles</span>
                                ${avgDet > 0 ? `<span><i class="fas fa-bullseye"></i> Quality <strong>${Math.round(avgDet * 100)}%</strong></span>` : ''}
                                <span><i class="fas fa-images"></i> ${thumbCount} preview(s)</span>
                                ${updatedTxt ? `<span><i class="fas fa-clock"></i> ${esc(updatedTxt)}</span>` : ''}
                            </div>
                            <div class="vc-angle-track" title="Angle coverage: ${sampleCount} of 5 recommended angles">
                                <div class="vc-angle-fill ${sampleCount >= 3 ? 'is-good' : 'is-warn'}" style="width:${coveragePct}%;"></div>
                            </div>
                            ${p.notes ? `<div class="vc-profile-notes"><i class="fas fa-note-sticky"></i> ${esc(p.notes)}</div>` : ''}
                        </div>
                    </div>

                    <div class="vc-profile-actions">
                        <button type="button" class="vc-btn-mini" onclick="window.vcToggleProfileEdit('${esc(p.person_key)}')" title="Edit profile name, linked account, notes, or Face Login">
                            <i class="fas fa-pen"></i> Edit
                        </button>
                        <button type="button" class="vc-btn-mini vc-btn-primary" onclick="window.vcPrefillProfile('${esc(p.person_key)}')" title="Prefill studio to capture live camera angles or upload more photos">
                            <i class="fas fa-camera-retro"></i> + Angles
                        </button>
                        ${thumbCount > 0 ? `
                        <button type="button" class="vc-btn-mini" onclick="window.vcClearProfileThumbs('${esc(p.person_key)}')" title="Remove stored face preview photos while keeping all 128-D recognition vectors">
                            <i class="fas fa-eye-slash"></i> Strip Photos
                        </button>` : ''}
                        <button type="button" class="vc-btn-mini vc-btn-danger" onclick="window.vcDeleteProfile('${esc(p.person_key)}')" title="Delete face profile and all vectors">
                            <i class="fas fa-trash"></i>
                        </button>
                    </div>
                </div>

                <!-- Sample Gallery -->
                <div class="vc-samples-strip">
                    ${samplesHtml}
                    <button type="button" class="vc-sample-add-tile" onclick="window.vcQuickAddPhotosFor('${esc(p.person_key)}')" title="Upload more face photos for ${esc(p.display_name)}">
                        <i class="fas fa-plus"></i>
                        <span>Add Photos</span>
                    </button>
                </div>
                ${thumbCount === 0 && sampleCount > 0
                    ? `<div class="vc-legacy-hint"><i class="fas fa-circle-info"></i> Existing sample(s) were enrolled in vectors-only mode before thumbnails were saved. Click <strong>Add Photos</strong> or <strong>+ Angles</strong> to attach visual previews.</div>`
                    : ''}

                <!-- Inline Edit Drawer -->
                <div id="vc-edit-${esc(p.person_key)}" class="vc-inline-edit" style="display:none;">
                    <div class="vc-grid-3">
                        <div class="field" style="margin-bottom:0;">
                            <label>Display Name</label>
                            <input type="text" class="config-input" id="vc-ed-name-${esc(p.person_key)}" value="${esc(p.display_name)}">
                        </div>
                        <div class="field" style="margin-bottom:0;">
                            <label>Linked Hecos Account</label>
                            <select class="config-input" id="vc-ed-user-${esc(p.person_key)}">${userOpts}</select>
                        </div>
                        <div class="field" style="margin-bottom:0;">
                            <label>Relationship</label>
                            <select class="config-input" id="vc-ed-rel-${esc(p.person_key)}">${relOpts}</select>
                        </div>
                    </div>
                    <div class="vc-grid-2" style="margin-top:8px;">
                        <div class="field" style="margin-bottom:0;">
                            <label>Context Note</label>
                            <input type="text" class="config-input" id="vc-ed-notes-${esc(p.person_key)}" value="${esc(p.notes || '')}" placeholder="Optional context note">
                        </div>
                        <div class="toggle-row" style="align-self:end;">
                            <div class="toggle-info">Allow Biometric Face Login</div>
                            <label class="switch">
                                <input type="checkbox" id="vc-ed-login-${esc(p.person_key)}" ${p.can_face_login ? 'checked' : ''}>
                                <span class="slider"></span>
                            </label>
                        </div>
                    </div>
                    <div style="display:flex; justify-content:flex-end; gap:8px; margin-top:10px;">
                        <button type="button" class="vc-btn-mini" onclick="window.vcToggleProfileEdit('${esc(p.person_key)}', false)">Cancel</button>
                        <button type="button" class="vc-btn-mini vc-btn-primary" onclick="window.vcSaveInlineProfile('${esc(p.person_key)}')">
                            <i class="fas fa-check"></i> Save Changes
                        </button>
                    </div>
                </div>
            </div>`;
        }).join('');
    };

    function showIdentityResult(html, isErr) {
        const box = document.getElementById('vc-identity-result');
        if (!box) return;
        box.style.display = 'block';
        box.classList.toggle('is-err', Boolean(isErr));
        box.innerHTML = html;
    }

    function showEnrollError(dataOrMsg) {
        if (dataOrMsg && typeof dataOrMsg === 'object' && dataOrMsg.code === 'models_missing') {
            const banner = document.getElementById('vc-model-banner');
            if (banner) {
                banner.classList.add('is-highlight');
                banner.scrollIntoView({ behavior: 'smooth', block: 'center' });
                setTimeout(() => banner.classList.remove('is-highlight'), 2400);
            }
            showIdentityResult(
                `${VC.escHtml(dataOrMsg.error || 'Local face models are not installed yet.')} ` +
                `<button type="button" class="vc-btn-mini vc-btn-primary" style="margin-left:8px;" onclick="window.vcDownloadFaceModels()">` +
                `<i class="fas fa-download"></i> Download Models (~37 MB)</button>`,
                true
            );
            return;
        }
        const msg = (dataOrMsg && typeof dataOrMsg === 'object') ? (dataOrMsg.error || 'Enrollment failed') : String(dataOrMsg || 'Enrollment failed');
        showIdentityResult(VC.escHtml(msg), true);
    }

    function renderEnrollPhotoQueue() {
        const thumbs = document.getElementById('vc-enr-thumbs');
        const upBtn = document.getElementById('vc-enr-upload-btn');
        const clrBtn = document.getElementById('vc-enr-clear-files-btn');
        const count = _pendingPhotoFiles.length;
        if (upBtn) {
            upBtn.disabled = count === 0;
            upBtn.innerHTML = `<i class="fas fa-file-import"></i> Enroll Selected Photos (${count})`;
        }
        if (clrBtn) clrBtn.style.display = count > 0 ? 'inline-flex' : 'none';
        if (!thumbs) return;
        if (count === 0) {
            thumbs.style.display = 'none';
            thumbs.innerHTML = '';
            return;
        }
        thumbs.style.display = 'flex';
        thumbs.innerHTML = _pendingPhotoFiles.map((item, idx) => `
            <div class="vc-enr-thumb" title="${VC.escHtml(item.file.name)}">
                <img src="${item.previewUrl}" alt="Sample ${idx + 1}">
                <button type="button" class="vc-enr-thumb-rm" onclick="window.vcRemoveEnrollPhoto(${idx})" title="Remove photo">&times;</button>
            </div>
        `).join('');
    }

    async function fileToNormalizedJpegB64(file, maxDim = 960) {
        const url = URL.createObjectURL(file);
        try {
            const img = new Image();
            await new Promise((resolve, reject) => {
                img.onload = resolve;
                img.onerror = () => reject(new Error(`Unsupported or unreadable image: ${file.name}`));
                img.src = url;
            });
            const srcW = img.naturalWidth || img.width || 640;
            const srcH = img.naturalHeight || img.height || 480;
            const scale = Math.min(1, maxDim / Math.max(srcW, srcH));
            const dstW = Math.max(64, Math.round(srcW * scale));
            const dstH = Math.max(64, Math.round(srcH * scale));
            const canvas = document.createElement('canvas');
            canvas.width = dstW;
            canvas.height = dstH;
            const ctx = canvas.getContext('2d');
            ctx.drawImage(img, 0, 0, dstW, dstH);
            return canvas.toDataURL('image/jpeg', 0.90);
        } finally {
            URL.revokeObjectURL(url);
        }
    }

    window.vcHandlePhotoSelect = function (fileList) {
        if (!fileList || !fileList.length) return;
        const incoming = Array.from(fileList).filter((f) => String(f.type || '').startsWith('image/') || /\.(jpe?g|png|webp|bmp)$/i.test(f.name || ''));
        if (!incoming.length) {
            showIdentityResult('Please select valid image files (JPG, PNG, WebP, or BMP).', true);
            return;
        }
        for (const f of incoming) {
            if (_pendingPhotoFiles.length >= 10) break;
            _pendingPhotoFiles.push({ file: f, previewUrl: URL.createObjectURL(f) });
        }
        const inputEl = document.getElementById('vc-enr-files');
        if (inputEl) inputEl.value = '';
        renderEnrollPhotoQueue();
    };

    window.vcRemoveEnrollPhoto = function (idx) {
        const removed = _pendingPhotoFiles.splice(idx, 1);
        removed.forEach((it) => { try { URL.revokeObjectURL(it.previewUrl); } catch (_) {} });
        renderEnrollPhotoQueue();
    };

    window.vcClearEnrollPhotos = function () {
        _pendingPhotoFiles.forEach((it) => { try { URL.revokeObjectURL(it.previewUrl); } catch (_) {} });
        _pendingPhotoFiles = [];
        renderEnrollPhotoQueue();
    };

    window.vcToggleEnrollPreview = async function () {
        const vid = document.getElementById('vc-enr-live-video');
        const ph = document.getElementById('vc-enr-cam-placeholder');
        const btn = document.getElementById('vc-enr-cam-btn');
        if (!vid) return;

        if (_enrCamStream) {
            if (!_enrCamStream._sharedFromHub) {
                _enrCamStream.getTracks().forEach((t) => t.stop());
            }
            _enrCamStream = null;
            vid.srcObject = null;
            vid.style.display = 'none';
            if (ph) ph.style.display = 'block';
            if (btn) btn.innerHTML = '<i class="fas fa-video"></i> Start Live Preview';
            return;
        }

        try {
            const existingHubStream = VC.getBrowserStream ? VC.getBrowserStream() : null;
            if (existingHubStream && existingHubStream.active) {
                _enrCamStream = existingHubStream;
                _enrCamStream._sharedFromHub = true;
            } else {
                _enrCamStream = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1920 }, height: { ideal: 1080 } } });
            }
            vid.srcObject = _enrCamStream;
            vid.style.display = 'block';
            if (ph) ph.style.display = 'none';
            if (btn) btn.innerHTML = '<i class="fas fa-stop"></i> Stop Preview';
        } catch (err) {
            showIdentityResult('Camera preview error: ' + VC.escHtml(err.message || String(err)), true);
        }
    };

    window.vcDownloadFaceModels = async function () {
        try {
            const res = await fetch('/api/ext/vision_core/models/download', { method: 'POST' });
            const data = await res.json();
            if (data.models) VC.renderModelsStatus(data.models);
            if (!data.already_ready && !_dlPollTimer) {
                _dlPollTimer = setInterval(async () => {
                    try {
                        const sr = await fetch('/api/ext/vision_core/models/status');
                        const sd = await sr.json();
                        if (sd.models) VC.renderModelsStatus(sd.models);
                        if (sd.models && (sd.models.ready || !sd.models.download?.downloading)) {
                            clearInterval(_dlPollTimer);
                            _dlPollTimer = null;
                            if (sd.models.ready) VC.toast('Local Face Models (YuNet + SFace) installed!', false);
                        }
                    } catch (_) {}
                }, 1200);
            }
        } catch (err) {
            VC.toast('Model download failed: ' + err, true);
        }
    };

    window.vcPrefillProfile = function (personKey) {
        const prof = (VC.getProfiles() || []).find((p) => p.person_key === personKey);
        if (!prof) return;
        const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v ?? ''; };
        setVal('vc-enr-name', prof.display_name);
        setVal('vc-enr-user', prof.linked_username || '');
        setVal('vc-enr-rel', prof.relation || 'guest');
        setVal('vc-enr-notes', prof.notes || '');
        showIdentityResult(
            `Ready to add another angle for <strong>${VC.escHtml(prof.display_name)}</strong> ` +
            `(${prof.sample_count} sample(s) stored). Capture a live frame or upload photos below.`,
            false
        );
        const box = document.getElementById('vc-enroll-box');
        if (box) box.scrollIntoView({ behavior: 'smooth', block: 'center' });
        document.getElementById('vc-enr-name')?.focus();
    };

    function _findExistingProfileByName(name) {
        const norm = String(name || '').trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '_').replace(/^_+|_+$/g, '');
        return (VC.getProfiles() || []).find((p) =>
            p.person_key === norm || String(p.display_name || '').trim().toLowerCase() === String(name || '').trim().toLowerCase()
        ) || null;
    }

    function collectEnrollMeta() {
        const displayName = (document.getElementById('vc-enr-name')?.value || '').trim();
        const existing = _findExistingProfileByName(displayName);
        return {
            display_name: displayName,
            linked_username: document.getElementById('vc-enr-user')?.value || (existing?.linked_username || ''),
            relation: document.getElementById('vc-enr-rel')?.value || 'guest',
            notes: (document.getElementById('vc-enr-notes')?.value || '').trim(),
            can_face_login: existing ? Boolean(existing.can_face_login) : false,
            save_thumbnail: Boolean(document.getElementById('vc-enr-save-thumb')?.checked ?? true),
            camera_id: document.getElementById('vc-active-camera')?.value || 'usb_0',
        };
    }

    window.vcQuickToggleFaceLogin = async function (personKey, enabled, checkboxEl) {
        const prof = (VC.getProfiles() || []).find((p) => p.person_key === personKey);
        if (!prof) return;
        let linkedUser = prof.linked_username || '';
        if (enabled && !linkedUser) {
            if (_usersList.length === 1 && _usersList[0]?.username) {
                linkedUser = _usersList[0].username;
            } else {
                if (checkboxEl) checkboxEl.checked = false;
                window.vcToggleProfileEdit(personKey, true);
                VC.toast('Select a Linked Hecos Account in Edit before enabling Face Login.', true);
                document.getElementById(`vc-ed-user-${personKey}`)?.focus();
                return;
            }
        }
        try {
            const res = await fetch('/api/ext/vision_core/identities/profile', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    person_key: prof.person_key,
                    display_name: prof.display_name,
                    linked_username: linkedUser,
                    relation: prof.relation || 'guest',
                    notes: prof.notes || '',
                    can_face_login: Boolean(enabled),
                }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                VC.setProfiles(data.profiles || []);
                VC.renderProfiles(data.profiles || []);
                if (typeof VC.refreshStatus === 'function') VC.refreshStatus();
                const saved = data.profile || {};
                VC.toast(
                    saved.can_face_login
                        ? `✓ Face Login ENABLED for ${saved.display_name} (@${saved.linked_username}).`
                        : `Face Login disabled for ${saved.display_name || prof.display_name}.`,
                    false
                );
            } else {
                if (checkboxEl) checkboxEl.checked = !enabled;
                VC.toast(data.error || 'Failed to update Face Login.', true);
            }
        } catch (err) {
            if (checkboxEl) checkboxEl.checked = !enabled;
            VC.toast('Face Login update error: ' + err, true);
        }
    };

    window.vcQuickAddPhotosFor = function (personKey) {
        window.vcPrefillProfile(personKey);
        document.getElementById('vc-enr-files')?.click();
    };

    window.vcToggleProfileEdit = function (personKey, forceState) {
        const el = document.getElementById(`vc-edit-${personKey}`);
        if (!el) return;
        const open = typeof forceState === 'boolean' ? forceState : (el.style.display === 'none' || !el.style.display);
        el.style.display = open ? 'block' : 'none';
    };

    window.vcSaveInlineProfile = async function (personKey) {
        const displayName = (document.getElementById(`vc-ed-name-${personKey}`)?.value || '').trim();
        const linkedUsername = document.getElementById(`vc-ed-user-${personKey}`)?.value || '';
        const relation = document.getElementById(`vc-ed-rel-${personKey}`)?.value || 'guest';
        const notes = (document.getElementById(`vc-ed-notes-${personKey}`)?.value || '').trim();
        const canFaceLogin = Boolean(document.getElementById(`vc-ed-login-${personKey}`)?.checked);
        if (!displayName) {
            VC.toast('Display Name cannot be empty.', true);
            return;
        }
        if (canFaceLogin && !linkedUsername) {
            VC.toast('Select a Linked Hecos Account before enabling Face Login.', true);
            return;
        }
        try {
            const res = await fetch('/api/ext/vision_core/identities/profile', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    person_key: personKey,
                    display_name: displayName,
                    linked_username: linkedUsername,
                    relation,
                    notes,
                    can_face_login: canFaceLogin,
                }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                VC.setProfiles(data.profiles || []);
                VC.renderProfiles(data.profiles || []);
                VC.toast(`Saved profile '${displayName}'.`, false);
            } else {
                VC.toast(data.error || 'Failed to save profile.', true);
            }
        } catch (err) {
            VC.toast('Save profile error: ' + err, true);
        }
    };

    window.vcDeleteSample = async function (personKey, sampleId) {
        const ok = await VC.confirm({
            title: 'Remove Face Sample',
            message: 'Remove this face sample from the profile? Recognition vectors for remaining samples stay intact.',
            confirmText: 'Remove Sample',
            danger: true,
        });
        if (!ok) return;
        try {
            const res = await fetch(`/api/ext/vision_core/identities/${encodeURIComponent(personKey)}/samples/${sampleId}`, {
                method: 'DELETE',
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                VC.setProfiles(data.profiles || []);
                VC.renderProfiles(data.profiles || []);
                document.getElementById('vc-sample-lightbox')?.remove();
                VC.toast('Sample removed.', false);
            }
        } catch (err) {
            VC.toast('Failed deleting sample: ' + err, true);
        }
    };

    window.vcClearProfileThumbs = async function (personKey) {
        const ok = await VC.confirm({
            title: 'Strip Reference Photos',
            message: 'Remove stored face preview photos for this profile? All 128-D mathematical recognition vectors will remain intact.',
            confirmText: 'Strip Photos',
            danger: false,
        });
        if (!ok) return;
        try {
            const res = await fetch(`/api/ext/vision_core/identities/${encodeURIComponent(personKey)}/clear-thumbs`, {
                method: 'POST',
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                VC.setProfiles(data.profiles || []);
                VC.renderProfiles(data.profiles || []);
                VC.toast('Stripped stored photos (vectors kept).', false);
            }
        } catch (err) {
            VC.toast('Failed clearing thumbnails: ' + err, true);
        }
    };

    window.vcOpenSampleModal = function (personKey, sampleId) {
        const prof = (VC.getProfiles() || []).find((p) => p.person_key === personKey);
        const sample = (prof?.samples || []).find((s) => Number(s.id) === Number(sampleId));
        if (!prof || !sample || !sample.thumb_url) return;
        document.getElementById('vc-sample-lightbox')?.remove();
        const esc = VC.escHtml;
        const wrap = document.createElement('div');
        wrap.id = 'vc-sample-lightbox';
        wrap.className = 'vc-lightbox-backdrop';
        wrap.onclick = (e) => { if (e.target === wrap) wrap.remove(); };
        wrap.innerHTML = `
            <div class="vc-lightbox-card">
                <div class="vc-lightbox-head">
                    <strong>${esc(prof.display_name)} &middot; ${esc(sample.sample_label || 'sample')}</strong>
                    <button type="button" class="vc-btn-mini" onclick="document.getElementById('vc-sample-lightbox')?.remove()"><i class="fas fa-times"></i></button>
                </div>
                <img src="${esc(sample.thumb_url)}?v=${encodeURIComponent(sample.created_at || '')}" alt="${esc(prof.display_name)}" class="vc-lightbox-img">
                <div class="vc-lightbox-foot">
                    <span>Det quality: <strong>${Math.round(Number(sample.det_score || 0) * 100)}%</strong> &middot; ${esc(_formatShortDate(sample.created_at))}</span>
                    <button type="button" class="vc-btn-mini vc-btn-danger" onclick="window.vcDeleteSample('${esc(prof.person_key)}', ${sample.id})">
                        <i class="fas fa-trash"></i> Delete Sample
                    </button>
                </div>
            </div>`;
        document.body.appendChild(wrap);
    };

    window.vcEnrollSample = async function () {
        const meta = collectEnrollMeta();
        if (!meta.display_name) {
            showIdentityResult('Please enter a Display Name (e.g. Tony or Bob) first.', true);
            document.getElementById('vc-enr-name')?.focus();
            return;
        }
        const browserB64 = VC.grabBrowserVideoB64 ? VC.grabBrowserVideoB64() : null;

        const btn = document.getElementById('vc-enr-capture-btn');
        if (btn) { btn.disabled = true; btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Capturing...'; }
        try {
            const res = await fetch('/api/ext/vision_core/identities/enroll', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    ...meta,
                    person_key: meta.display_name,
                    sample_label: 'camera_live',
                    image_b64: browserB64,
                }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                VC.setProfiles(data.profiles || []);
                VC.renderProfiles(data.profiles || []);
                const p = data.profile || {};
                showIdentityResult(
                    `✓ Enrolled live vector sample for <strong>${VC.escHtml(p.display_name)}</strong> ` +
                    `(total samples: <strong>${p.sample_count}</strong>, det_score: ${Number(data.det_score || 0).toFixed(2)}, RAM-only frame wiped).`,
                    false
                );
            } else {
                showEnrollError(data);
            }
        } catch (err) {
            showIdentityResult('Enrollment error: ' + VC.escHtml(String(err)), true);
        } finally {
            if (btn) { btn.disabled = false; btn.innerHTML = '<i class="fas fa-camera-retro"></i> Capture &amp; Enroll Vector Sample'; }
        }
    };

    window.vcEnrollUploadedPhotos = async function () {
        const meta = collectEnrollMeta();
        if (!meta.display_name) {
            showIdentityResult('Please enter a Display Name (e.g. Tony or Bob) before enrolling photos.', true);
            document.getElementById('vc-enr-name')?.focus();
            return;
        }
        if (!_pendingPhotoFiles.length) {
            showIdentityResult('Please select or drop at least one face photo first.', true);
            return;
        }

        const btn = document.getElementById('vc-enr-upload-btn');
        const total = _pendingPhotoFiles.length;
        if (btn) btn.disabled = true;

        let okCount = 0;
        let lastProfile = null;
        const details = [];
        let abortedByMissingModels = false;

        try {
            for (let i = 0; i < total; i++) {
                const fname = _pendingPhotoFiles[i].file.name;
                if (btn) btn.innerHTML = `<i class="fas fa-spinner fa-spin"></i> Processing ${i + 1}/${total}...`;
                showIdentityResult(`<i class="fas fa-spinner fa-spin"></i> Extracting 128-D face vector from <strong>${VC.escHtml(fname)}</strong> (${i + 1}/${total})...`, false);
                try {
                    const imgB64 = await fileToNormalizedJpegB64(_pendingPhotoFiles[i].file, 960);
                    const res = await fetch('/api/ext/vision_core/identities/enroll', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            ...meta,
                            person_key: meta.display_name,
                            sample_label: `upload_${i + 1}`,
                            image_b64: imgB64,
                        }),
                    });
                    const data = await res.json();
                    if (res.ok && data.ok) {
                        okCount++;
                        lastProfile = data.profile || lastProfile;
                        VC.setProfiles(data.profiles || []);
                        VC.renderProfiles(data.profiles || []);
                        details.push(`✓ ${VC.escHtml(fname)} (det ${Number(data.det_score || 0).toFixed(2)})`);
                    } else {
                        if (data && data.code === 'models_missing') {
                            showEnrollError(data);
                            abortedByMissingModels = true;
                            break;
                        }
                        details.push(`✕ ${VC.escHtml(fname)}: ${VC.escHtml(data.error || 'No face detected')}`);
                    }
                } catch (err) {
                    details.push(`✕ ${VC.escHtml(fname)}: ${VC.escHtml(err.message || String(err))}`);
                }
            }
            if (!abortedByMissingModels) {
                const summary = okCount > 0 && lastProfile
                    ? `Enrolled <strong>${okCount}/${total}</strong> photo sample(s) for <strong>${VC.escHtml(lastProfile.display_name)}</strong> (total vectors: <strong>${lastProfile.sample_count}</strong> · RAM-only photos wiped).`
                    : `No face vectors enrolled (${okCount}/${total}). Check details below.`;
                showIdentityResult(`${summary}<div style="margin-top:6px; font-size:11.5px; color:var(--muted);">${details.join('<br>')}</div>`, okCount === 0);
                if (okCount > 0) window.vcClearEnrollPhotos();
            }
        } finally {
            renderEnrollPhotoQueue();
        }
    };

    window.vcSaveProfile = async function () {
        const meta = collectEnrollMeta();
        if (!meta.display_name) {
            showIdentityResult('Please select a profile (click Edit) or enter a Display Name before saving.', true);
            document.getElementById('vc-enr-name')?.focus();
            return;
        }
        if (meta.can_face_login && !meta.linked_username) {
            showIdentityResult(
                'Please choose a <strong>Linked Hecos Account</strong> (e.g. <code>admin</code>) before enabling biometric Face Login.',
                true
            );
            document.getElementById('vc-enr-user')?.focus();
            return;
        }
        const btn = document.getElementById('vc-enr-save-btn');
        if (btn) btn.disabled = true;
        try {
            const res = await fetch('/api/ext/vision_core/identities/profile', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    ...meta,
                    person_key: meta.display_name,
                }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                VC.setProfiles(data.profiles || []);
                VC.renderProfiles(data.profiles || []);
                const saved = data.profile || {};
                const loginMsg = saved.can_face_login
                    ? `Face Login <strong>ENABLED</strong> for account <strong>${VC.escHtml(saved.linked_username)}</strong>.`
                    : 'Face Login disabled (requires Linked Hecos Account + checkbox).';
                showIdentityResult(
                    `Profile <strong>${VC.escHtml(saved.display_name || meta.display_name)}</strong> (${VC.escHtml(saved.relation || meta.relation)}) saved. ${loginMsg}`,
                    false
                );
            } else {
                showIdentityResult(VC.escHtml((data && data.error) || 'Failed to save profile settings.'), true);
            }
        } catch (err) {
            showIdentityResult('Save profile error: ' + VC.escHtml(String(err)), true);
        } finally {
            if (btn) btn.disabled = false;
        }
    };

    function mountSaveProfileControls() {
        // Controls now live directly inside each Enrolled Face Profile card (per-person 1-click toggle & Edit drawer).
    }

    const _origRenderProfiles = VC.renderProfiles;
    VC.renderProfiles = function (profiles) {
        if (typeof _origRenderProfiles === 'function') _origRenderProfiles(profiles);
        mountSaveProfileControls();
    };
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', mountSaveProfileControls);
    } else {
        setTimeout(mountSaveProfileControls, 0);
    }

    window.vcDeleteProfile = async function (personKey) {
        const ok = await VC.confirm({
            title: 'Delete Face Profile',
            message: `Delete face profile '${personKey}' along with all stored vectors and thumbnails? This cannot be undone.`,
            confirmText: 'Delete Profile',
            danger: true,
        });
        if (!ok) return;
        try {
            const res = await fetch(`/api/ext/vision_core/identities/${encodeURIComponent(personKey)}`, { method: 'DELETE' });
            const data = await res.json();
            if (res.ok && data.ok) {
                VC.setProfiles(data.profiles || []);
                VC.renderProfiles(data.profiles || []);
                showIdentityResult(`Profile <strong>${VC.escHtml(personKey)}</strong> deleted.`, false);
            }
        } catch (err) {
            showIdentityResult('Delete failed: ' + VC.escHtml(String(err)), true);
        }
    };

    window.vcIdentifyNow = async function () {
        const camId = document.getElementById('vc-active-camera')?.value || 'usb_0';
        const browserB64 = VC.grabBrowserVideoB64 ? VC.grabBrowserVideoB64() : null;
        showIdentityResult('<i class="fas fa-spinner fa-spin"></i> Running local CPU face recognition...', false);
        try {
            const res = await fetch('/api/ext/vision_core/identify', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ camera_id: camId, image_b64: browserB64 }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                const esc = VC.escHtml;
                if (!data.present) {
                    showIdentityResult('No face detected in frame (status: <strong>absent</strong>).', false);
                } else if (data.primary_person) {
                    const p = data.primary_person;
                    const mismatchTag = data.matches_logged_in_user === false
                        ? ' <span class="vc-badge vc-badge-warn">≠ Logged-in User (Different Person!)</span>'
                        : (data.matches_logged_in_user === true ? ' <span class="vc-badge vc-badge-ok">✓ Matches Logged-in User</span>' : '');
                    showIdentityResult(
                        `Recognized: <strong>${esc(p.display_name)}</strong> (${esc(p.relation)}, confidence: <strong>${(Number(p.confidence || 0) * 100).toFixed(1)}%</strong>)${mismatchTag}`,
                        false
                    );
                } else {
                    showIdentityResult(`Face detected (${data.face_count}), but <strong>NOT recognized</strong> in Face Identity Vault (Unknown Visitor).`, true);
                }
                if (typeof VC.refreshStatus === 'function') VC.refreshStatus();
            } else {
                showIdentityResult(VC.escHtml(data.error || 'Recognition failed'), true);
            }
        } catch (err) {
            showIdentityResult('Recognition error: ' + VC.escHtml(String(err)), true);
        }
    };
})();
