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
        <div class="card vc-card-collapsible" id="vc-identity-card">
            <details class="vc-collapsible-card" id="vc-identity-details">
                <summary class="vc-collapsible-summary" onclick="if(event.target.closest('.vc-help-tip')){event.preventDefault();}">
                    <div class="card-title-group">
                        <div class="card-title" style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                            <i class="fas fa-user-check"></i>
                            <span>Local Face Identity Vault, Chat Awareness &amp; Face Login</span>
                            ${tip('100% local CPU biometric identity engine (OpenCV YuNet + SFace ONNX, 0 MB VRAM). Stores only 128-D normalized float vectors in SQLite—no raw photos are ever saved.', 'Local Face Identity Vault')}
                        </div>
                        <div class="card-desc">
                            Recognize who is physically sitting in front of the screen (Owner, Family, Friends, or Unknown Visitor)
                            and optionally unlock Hecos via Face Login. Runs 100% locally on CPU (0 MB VRAM, vector-only SQLite vault — zero photos saved).
                        </div>
                    </div>
                    <span class="vc-collapse-pill" aria-hidden="true">
                        <span class="vc-collapse-label-closed">Configure</span>
                        <span class="vc-collapse-label-open">Collapse</span>
                        <i class="fas fa-chevron-down vc-collapse-chevron"></i>
                    </span>
                </summary>

                <div class="vc-collapsible-body">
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
                        <input type="number" id="vc-fi-sim" min="0.20" max="0.85" step="0.01" value="0.35" class="config-input" onchange="window.vcSaveConfig()">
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
                                Solo / Home Desk Shield (Anti-Phantom)
                                ${tip('Recommended when only you use this desk: raises unknown-visitor gates (det >= 0.88, size >= 56px, 4+ misses) and remembers stationary room shadows/corners for 10 minutes so looking sideways or distant views do not trigger stranger alerts.', 'Solo / Home Desk Shield')}
                                <div class="toggle-sub">Strict false-alarm protection against dark room corners, chairs, and sideways poses at a solo desk.</div>
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-fi-solo-desk" onchange="window.vcSaveConfig()">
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
                            <label for="vc-fi-ghost-motion">Ghost Filter Min Motion ${tip('Minimum normalized pixel luminance change inside a stationary unknown face box (0.001-0.20). Higher ignores subtle light flicker; lower reacts to subtler movement (default: 0.020).', 'Ghost Filter Min Motion')}</label>
                            <input type="number" id="vc-fi-ghost-motion" min="0.001" max="0.20" step="0.002" value="0.020" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-fi-unknown-misses">Confirm Unknown Polls ${tip('Consecutive non-inconclusive unrecognized background polls required before confirming Unknown Visitor — applies both when leaving desk and when returning from absent (default: 3, or 4 in Solo Desk mode).', 'Confirm Unknown Polls')}</label>
                            <input type="number" id="vc-fi-unknown-misses" min="1" max="10" step="1" value="3" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-fi-absence">Absence Timeout (sec) ${tip('Seconds without a visible face before emitting vision.presence.left (default: 45s).', 'Absence Timeout')}</label>
                            <input type="number" id="vc-fi-absence" min="5" max="600" step="1" value="45" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-fi-cont-delta">Continuity Grace Delta ${tip('Cosine similarity margin (0.00-0.18) keeping an already-confirmed viewer recognized when moving farther away, leaning, or looking sideways (never used on Face Login; default: 0.10).', 'Continuity Grace Delta')}</label>
                            <input type="number" id="vc-fi-cont-delta" min="0" max="0.18" step="0.01" value="0.10" class="config-input" onchange="window.vcSaveConfig()">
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
                </div>
            </details>
        </div>

        <!-- Card 2: Enrolled Face Profiles (Separate Section matching Live Vision & Snap) -->
        <div class="card" id="vc-enrolled-profiles-card">
            <div class="card-header">
                <div class="card-title-group">
                    <div class="card-title" style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                        <i class="fas fa-face-smile"></i>
                        <span>Enrolled Face Profiles (<span id="vc-profiles-count">0</span>)</span>
                        ${tip('Local SQLite vault storing enrolled identities, angle coverage, face crop thumbnails (optional), linked Hecos accounts, and individual biometric samples. Click any person card to select/edit their details, or click + Angles / Add Photos to train more angles.', 'Enrolled Face Profiles')}
                    </div>
                    <div class="card-desc">
                        Select a person to edit details, account link, and Face Login, or capture extra angles.
                    </div>
                    <div id="vc-vault-summary-pills" class="vc-vault-summary-pills" style="margin-top:8px;"></div>
                </div>
                <div class="vc-vault-head-actions">
                    <button type="button" class="vc-btn-mini vc-btn-primary" id="vc-add-profile-btn" onclick="window.vcOpenNewProfileStudio()" title="Create a new Face Identity profile via live camera or photo upload">
                        <i class="fas fa-user-plus"></i> Add Profile
                    </button>
                    <button type="button" class="vc-btn-mini" onclick="window.vcIdentifyNow()" title="Run an immediate one-shot live recognition test on the active camera and display confidence score">
                        <i class="fas fa-user-secret"></i> Who Is Here Now? (Test)
                    </button>
                </div>
            </div>
            <div id="vc-profiles-list" class="vc-profiles-list" style="margin-top:0;"></div>
        </div>

        <!-- Card 3: Enrollment Studio (Separate Section, shown when + Add Profile or + Angles is clicked) -->
        <div class="card vc-enroll-card" id="vc-enroll-box" style="display:none;">
            <div class="card-header">
                <div class="card-title-group">
                    <div class="card-title" style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                        <i class="fas fa-id-badge"></i>
                        <span id="vc-enroll-title-text">New Face Profile (Vectors Only &middot; 3&ndash;5 Angles Recommended)</span>
                        ${tip('Create a new biometric profile or capture extra angles for an existing person using live camera captures or 1–5 uploaded photos. Only mathematical 128-D face vectors are kept.', 'Face Enrollment Studio')}
                    </div>
                    <div class="card-desc">
                        Capture 3&ndash;5 angles from your live webcam or upload portrait photos. Photos are processed locally in RAM and stored as 128-D vectors.
                    </div>
                </div>
                <div class="vc-enroll-head-actions">
                    <select id="vc-enr-target-select" class="config-input vc-enr-target-select" onchange="window.vcOnEnrollTargetChange(this.value)" title="Choose whether to create a new profile or add angles to an existing person">
                        <option value="__new__">+ New Profile</option>
                    </select>
                    <button type="button" class="vc-btn-mini" id="vc-enroll-close-btn" onclick="window.vcCloseEnrollStudio()" title="Close enrollment studio">
                        <i class="fas fa-times"></i> Close
                    </button>
                </div>
            </div>

            <div class="field-group">
                <!-- Banner shown when enrolling extra angles for an existing profile -->
                <div id="vc-enr-target-banner" class="vc-enr-target-banner" style="display:none;"></div>

                <!-- Metadata fields shown ONLY when creating a new profile -->
                <div id="vc-enr-meta-fields">
                    <div class="vc-grid-3">
                        <div class="field">
                            <label for="vc-enr-name">Display Name (e.g. Tony, Rowena) ${tip('Name shown in Live Viewer, Chat awareness context, and Proactive Companion greetings.', 'Display Name')}</label>
                            <input type="text" id="vc-enr-name" class="config-input" placeholder="e.g. Tony or Rowena">
                        </div>
                        <div class="field">
                            <label for="vc-enr-user">Link to Hecos Account (Optional) ${tip('Associates this new profile with a local Hecos user account (required for Face Login and for owner-mismatch warnings).', 'Link to Hecos Account')}</label>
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

                    <div class="field" style="margin-top:10px; margin-bottom:0;">
                        <label for="vc-enr-notes">Optional Context Note (e.g. "My partner Rowena") ${tip('Short optional hint given to the AI when this person is recognized on camera.', 'Optional Context Note')}</label>
                        <input type="text" id="vc-enr-notes" class="config-input" placeholder="Optional note for Chat awareness">
                    </div>
                </div>

                <div class="toggle-row">
                    <div class="toggle-info">
                        Save Face Crop Previews in Vault
                        ${tip('Saves compact 192px face crop thumbnails inside local face_identities.db so uploaded/captured photos appear under Enrolled Face Profiles. Turn OFF for vectors-only mode; you can also strip photos anytime.', 'Save Face Crop Previews')}
                    </div>
                    <label class="switch">
                        <input type="checkbox" id="vc-enr-save-thumb" checked>
                        <span class="slider"></span>
                    </label>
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
                            <button type="button" class="vc-btn-mini vc-btn-primary" id="vc-enr-capture-btn" onclick="window.vcEnrollSample()" title="Capture one frame in RAM, extract 128-D SFace vector, and add it to the selected profile">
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
                            <button type="button" class="vc-btn-mini vc-btn-primary" id="vc-enr-upload-btn" onclick="window.vcEnrollUploadedPhotos()" disabled title="Extract 128-D face vectors from queued photos and save to the selected profile">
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

    VC._getIdentityUsers = () => _usersList;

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

    VC._identityBridge = {
        showResult: showIdentityResult,
        showEnrollError: showEnrollError,
        getUsersList: () => _usersList,
        getPendingFiles: () => _pendingPhotoFiles,
        renderPhotoQueue: renderEnrollPhotoQueue,
        fileToJpegB64: fileToNormalizedJpegB64,
        formatShortDate: _formatShortDate,
    };
})();
