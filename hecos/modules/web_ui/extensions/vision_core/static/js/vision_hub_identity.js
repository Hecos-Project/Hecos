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
        return `
        <div class="card" id="vc-identity-card">
            <div class="card-header">
                <div class="card-title-group">
                    <div class="card-title">
                        <i class="fas fa-user-check"></i> Local Face Identity Vault, Chat Awareness &amp; Face Login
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
                    </div>
                    <div id="vc-model-sub" style="font-size:12px; color:var(--muted); margin-top:3px;">Checking local model files...</div>
                </div>
                <button type="button" class="vc-btn-mini vc-btn-primary" id="vc-model-dl-btn" onclick="window.vcDownloadFaceModels()">
                    <i class="fas fa-download"></i> Download Models (~37 MB)
                </button>
            </div>

            <!-- 2. Identity & Security Controls -->
            <div class="field-group">
                <div class="vc-grid-2">
                    <div class="toggle-row">
                        <div class="toggle-info">
                            Enable Face Identity Engine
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
                        <label for="vc-fi-poll">Presence Poll Interval (sec)</label>
                        <input type="number" id="vc-fi-poll" min="2" max="300" step="1" value="8" class="config-input" onchange="window.vcSaveConfig()">
                    </div>
                    <div class="field">
                        <label for="vc-fi-sim">Recognition Threshold (Cosine)</label>
                        <input type="number" id="vc-fi-sim" min="0.20" max="0.85" step="0.01" value="0.38" class="config-input" onchange="window.vcSaveConfig()">
                    </div>
                    <div class="field">
                        <label for="vc-fi-login-sim">Face Login Threshold (Stricter)</label>
                        <input type="number" id="vc-fi-login-sim" min="0.30" max="0.90" step="0.01" value="0.45" class="config-input" onchange="window.vcSaveConfig()">
                    </div>
                </div>

                <div class="toggle-row" style="margin-top:10px;">
                    <div class="toggle-info">
                        Require 2-Frame Liveness Check for Face Login
                        <div class="toggle-sub">Compares two sequential frames to resist static photo spoofing during login.</div>
                    </div>
                    <label class="switch">
                        <input type="checkbox" id="vc-fi-liveness" onchange="window.vcSaveConfig()">
                        <span class="slider"></span>
                    </label>
                </div>
            </div>

            <!-- 3. Enrollment Studio (Live Camera + Photo Multi-Upload) -->
            <div class="vc-enroll-box" id="vc-enroll-box">
                <div class="vc-enroll-head">
                    <div class="vc-enroll-title">
                        <i class="fas fa-id-badge"></i> Enroll Face Profile (Vectors Only &middot; 3&ndash;5 Angles Recommended)
                    </div>
                    <button type="button" class="vc-btn-mini vc-btn-primary" onclick="window.vcIdentifyNow()">
                        <i class="fas fa-user-secret"></i> Who Is Here Now? (Test)
                    </button>
                </div>

                <div class="vc-grid-3">
                    <div class="field">
                        <label for="vc-enr-name">Display Name (e.g. Tony, Bob)</label>
                        <input type="text" id="vc-enr-name" class="config-input" placeholder="Tony">
                    </div>
                    <div class="field">
                        <label for="vc-enr-user">Link to Hecos Account (Optional)</label>
                        <select id="vc-enr-user" class="config-input">
                            <option value="">None (Named Guest / Friend)</option>
                        </select>
                    </div>
                    <div class="field">
                        <label for="vc-enr-rel">Relationship</label>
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
                        <label for="vc-enr-notes">Optional Context Note (e.g. "My friend Bob")</label>
                        <input type="text" id="vc-enr-notes" class="config-input" placeholder="Optional note for Chat awareness">
                    </div>
                    <div class="toggle-row" style="align-self:end;">
                        <div class="toggle-info">Authorize Biometric Face Login for this person</div>
                        <label class="switch">
                            <input type="checkbox" id="vc-enr-can-login">
                            <span class="slider"></span>
                        </label>
                    </div>
                </div>

                <div class="vc-enroll-studio-grid">
                    <!-- Option A: Live Camera Capture -->
                    <div class="vc-enr-pane">
                        <div class="vc-enr-pane-title">
                            <i class="fas fa-video"></i> Option 1 &middot; Live Camera Capture
                        </div>
                        <div class="vc-enr-cam-preview">
                            <video id="vc-enr-live-video" autoplay playsinline muted></video>
                            <div id="vc-enr-cam-placeholder" class="vc-enr-cam-placeholder">
                                <i class="fas fa-camera" style="font-size:18px; color:var(--accent); display:block; margin-bottom:5px;"></i>
                                Start Live Preview to frame yourself, or click Capture directly using active USB/IP camera.
                            </div>
                        </div>
                        <div style="display:flex; gap:8px; flex-wrap:wrap;">
                            <button type="button" class="vc-btn-mini" id="vc-enr-cam-btn" onclick="window.vcToggleEnrollPreview()">
                                <i class="fas fa-video"></i> Start Live Preview
                            </button>
                            <button type="button" class="vc-btn-mini vc-btn-primary" id="vc-enr-capture-btn" onclick="window.vcEnrollSample()">
                                <i class="fas fa-camera-retro"></i> Capture &amp; Enroll Vector Sample
                            </button>
                        </div>
                    </div>

                    <!-- Option B: Multi-Photo File Upload (RAM-only Vector Extraction) -->
                    <div class="vc-enr-pane">
                        <div class="vc-enr-pane-title">
                            <i class="fas fa-images"></i> Option 2 &middot; Upload Photos (Multi-Angle)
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
                                JPG, PNG or WebP (front, slight left/right). Processed in RAM only &mdash; only 128-D vectors are stored.
                            </div>
                        </div>
                        <div id="vc-enr-thumbs" class="vc-enr-thumbs" style="display:none;"></div>
                        <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
                            <button type="button" class="vc-btn-mini vc-btn-primary" id="vc-enr-upload-btn" onclick="window.vcEnrollUploadedPhotos()" disabled>
                                <i class="fas fa-file-import"></i> Enroll Selected Photos (0)
                            </button>
                            <button type="button" class="vc-btn-mini" id="vc-enr-clear-files-btn" onclick="window.vcClearEnrollPhotos()" style="display:none;">
                                <i class="fas fa-xmark"></i> Clear
                            </button>
                        </div>
                    </div>
                </div>

                <div id="vc-identity-result" class="vc-result-box" style="display:none;"></div>
            </div>

            <!-- 4. Enrolled Profiles Vault -->
            <div style="margin-top:16px;">
                <div class="vc-section-label">
                    Enrolled Face Profiles (<span id="vc-profiles-count">0</span>)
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

    VC.populateUsersSelect = function (users) {
        const sel = document.getElementById('vc-enr-user');
        if (!sel) return;
        const esc = VC.escHtml;
        const prev = sel.value;
        sel.innerHTML = '<option value="">None (Named Guest / Friend)</option>' + (users || []).map((u) =>
            `<option value="${esc(u.username)}">${esc(u.display_name || u.username)} (@${esc(u.username)} · ${esc(u.role)})</option>`
        ).join('');
        if (prev) sel.value = prev;
    };

    VC.renderProfiles = function (profiles) {
        const list = document.getElementById('vc-profiles-list');
        const cnt = document.getElementById('vc-profiles-count');
        if (cnt) cnt.textContent = String((profiles || []).length);
        if (!list) return;
        const esc = VC.escHtml;
        if (!profiles || !profiles.length) {
            list.innerHTML = '<div style="font-size:0.8rem; color:var(--muted);">No face profiles enrolled yet. Use the studio above to enroll yourself or known visitors.</div>';
            return;
        }
        list.innerHTML = profiles.map((p) => `
            <div class="vc-profile-card">
                <div style="display:flex; flex-direction:column; gap:4px;">
                    <div style="display:flex; align-items:center; gap:7px; flex-wrap:wrap;">
                        <span class="vc-profile-name">${esc(p.display_name)}</span>
                        <code style="font-size:0.74rem; color:var(--muted);">${esc(p.person_key)}</code>
                        <span class="vc-badge vc-badge-info">${esc(p.relation)}</span>
                        <span class="vc-badge ${p.sample_count >= 3 ? 'vc-badge-ok' : 'vc-badge-warn'}">${Number(p.sample_count || 0)} sample(s)</span>
                        ${p.linked_username ? `<span class="vc-badge">@${esc(p.linked_username)}</span>` : ''}
                        ${p.can_face_login ? '<span class="vc-badge vc-badge-ok"><i class="fas fa-key"></i> Face Login</span>' : ''}
                    </div>
                    ${p.notes ? `<div style="font-size:0.76rem; color:var(--muted);">${esc(p.notes)}</div>` : ''}
                </div>
                <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
                    <button type="button" class="vc-btn-mini" onclick="window.vcPrefillProfile('${esc(p.person_key)}')" title="Add another angle sample for this person">
                        <i class="fas fa-plus"></i> Add Angle
                    </button>
                    <button type="button" class="vc-btn-mini vc-btn-danger" onclick="window.vcDeleteProfile('${esc(p.person_key)}')" title="Delete face profile and all vectors">
                        <i class="fas fa-trash"></i>
                    </button>
                </div>
            </div>
        `).join('');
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
                _enrCamStream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 } });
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
        const cb = document.getElementById('vc-enr-can-login');
        if (cb) cb.checked = Boolean(prof.can_face_login);
        showIdentityResult(
            `Ready to add another angle for <strong>${VC.escHtml(prof.display_name)}</strong> ` +
            `(${prof.sample_count} sample(s) stored). Capture a live frame or upload photos below.`,
            false
        );
        const box = document.getElementById('vc-enroll-box');
        if (box) box.scrollIntoView({ behavior: 'smooth', block: 'center' });
        document.getElementById('vc-enr-name')?.focus();
    };

    function collectEnrollMeta() {
        return {
            display_name: (document.getElementById('vc-enr-name')?.value || '').trim(),
            linked_username: document.getElementById('vc-enr-user')?.value || '',
            relation: document.getElementById('vc-enr-rel')?.value || 'guest',
            notes: (document.getElementById('vc-enr-notes')?.value || '').trim(),
            can_face_login: Boolean(document.getElementById('vc-enr-can-login')?.checked),
            camera_id: document.getElementById('vc-active-camera')?.value || 'usb_0',
        };
    }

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
        const upBtn = document.getElementById('vc-enr-upload-btn');
        if (upBtn && upBtn.parentElement && !document.getElementById('vc-enr-save-btn')) {
            const saveBtn = document.createElement('button');
            saveBtn.type = 'button';
            saveBtn.id = 'vc-enr-save-btn';
            saveBtn.className = upBtn.className || 'vc-btn';
            saveBtn.innerHTML = '<i class="fas fa-save"></i> Save Profile / Face Login';
            saveBtn.title = 'Save Linked Hecos Account, Relation, and Face Login permission without capturing a new photo';
            saveBtn.onclick = window.vcSaveProfile;
            upBtn.parentElement.appendChild(saveBtn);
        }
        const card = upBtn ? (upBtn.closest('.vc-card, .vc-panel, section, div') || document) : document;
        const loginCb = document.getElementById('vc-enr-can-login') || card.querySelector('input[type="checkbox"]');
        if (loginCb && !loginCb.dataset.vcLoginHooked) {
            loginCb.dataset.vcLoginHooked = '1';
            loginCb.addEventListener('change', () => {
                const meta = collectEnrollMeta();
                if (meta.can_face_login && !meta.linked_username) {
                    showIdentityResult(
                        'Hint: select a <strong>Linked Hecos Account</strong> (e.g. <code>admin</code>) and click <strong>Save Profile / Face Login</strong> so Face Login activates on <code>/login</code>.',
                        true
                    );
                }
            });
        }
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
        if (!confirm(`Delete face profile '${personKey}' and all stored mathematical vectors?`)) return;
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
