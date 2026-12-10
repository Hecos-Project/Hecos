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

    VC.renderIdentityCard = function () {
        return `
        <div class="card" id="vc-identity-card">
            <div class="card-header">
                <div class="card-title-group">
                    <div class="card-title" style="color:var(--accent);">
                        <i class="fas fa-user-check"></i> Local Face Identity Vault, Chat Awareness &amp; Face Login
                    </div>
                    <div class="card-desc">
                        Recognize who is physically sitting in front of the screen (Owner, Family, Friends like Bob, or Unknown Visitor)
                        and optionally unlock Hecos via Face Login. Runs 100% locally on CPU (0 MB VRAM, vector-only SQLite vault — zero photos saved).
                    </div>
                </div>
            </div>

            <!-- 1. Local ONNX Models Banner -->
            <div class="vc-model-banner" id="vc-model-banner">
                <div>
                    <strong id="vc-model-title"><i class="fas fa-microchip"></i> Local Face Models (OpenCV YuNet + SFace ONNX)</strong>
                    <div id="vc-model-sub" style="font-size:0.78rem; color:var(--muted); margin-top:2px;">Checking local model files...</div>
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

            <!-- 3. Enrollment Studio & Live Test -->
            <div class="vc-enroll-box">
                <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap;">
                    <strong style="font-size:0.88rem;"><i class="fas fa-id-badge" style="color:var(--accent);"></i> Enroll Face Profile (Vectors Only · 3–5 Angles Recommended)</strong>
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
                    <div class="field">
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

                <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
                    <button type="button" class="vc-btn-mini vc-btn-primary" id="vc-enr-capture-btn" onclick="window.vcEnrollSample()">
                        <i class="fas fa-camera-retro"></i> Capture &amp; Enroll Vector Sample
                    </button>
                    <span style="font-size:0.75rem; color:var(--muted);">
                        Uses Browser Relay video if running, otherwise active PC/IP camera. Zero photos saved to disk.
                    </span>
                </div>

                <div id="vc-identity-result" class="vc-result-box" style="display:none;"></div>
            </div>

            <!-- 4. Enrolled Profiles Vault -->
            <div style="margin-top:14px;">
                <strong style="font-size:0.84rem; color:var(--muted); text-transform:uppercase; letter-spacing:0.6px;">
                    Enrolled Face Profiles (<span id="vc-profiles-count">0</span>)
                </strong>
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
                        <strong>${esc(p.display_name)}</strong>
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
        showIdentityResult(`Ready to capture another angle sample for <strong>${VC.escHtml(prof.display_name)}</strong> (${prof.sample_count} stored).`, false);
    };

    window.vcEnrollSample = async function () {
        const name = (document.getElementById('vc-enr-name')?.value || '').trim();
        if (!name) {
            showIdentityResult('Please enter a Display Name (e.g. Tony or Bob) first.', true);
            return;
        }
        const linkedUser = document.getElementById('vc-enr-user')?.value || '';
        const relation = document.getElementById('vc-enr-rel')?.value || 'guest';
        const notes = (document.getElementById('vc-enr-notes')?.value || '').trim();
        const canLogin = Boolean(document.getElementById('vc-enr-can-login')?.checked);
        const camId = document.getElementById('vc-active-camera')?.value || 'usb_0';
        const browserB64 = VC.grabBrowserVideoB64 ? VC.grabBrowserVideoB64() : null;

        const btn = document.getElementById('vc-enr-capture-btn');
        if (btn) { btn.disabled = true; btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Capturing...'; }
        try {
            const res = await fetch('/api/ext/vision_core/identities/enroll', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    display_name: name,
                    person_key: name,
                    linked_username: linkedUser,
                    relation,
                    can_face_login: canLogin,
                    notes,
                    camera_id: camId,
                    image_b64: browserB64,
                }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                VC.setProfiles(data.profiles || []);
                VC.renderProfiles(data.profiles || []);
                const p = data.profile || {};
                showIdentityResult(
                    `✓ Enrolled vector sample for <strong>${VC.escHtml(p.display_name)}</strong> ` +
                    `(total samples: <strong>${p.sample_count}</strong>, det_score: ${Number(data.det_score || 0).toFixed(2)}, RAM-only frame wiped).`,
                    false
                );
            } else {
                showIdentityResult(VC.escHtml(data.error || 'Enrollment failed'), true);
            }
        } catch (err) {
            showIdentityResult('Enrollment error: ' + VC.escHtml(String(err)), true);
        } finally {
            if (btn) { btn.disabled = false; btn.innerHTML = '<i class="fas fa-camera-retro"></i> Capture &amp; Enroll Vector Sample'; }
        }
    };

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
