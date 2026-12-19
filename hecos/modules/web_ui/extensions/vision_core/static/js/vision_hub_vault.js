/* hecos/modules/web_ui/extensions/vision_core/static/js/vision_hub_vault.js
 * Face Identity Vault actions: profile edit/save/delete, photo/live enrollment,
 * sample thumbnail lightbox & deletion, and live identification check.
 */
(function () {
    'use strict';
    const VC = (window.HecosVisionCoreHub = window.HecosVisionCoreHub || {});

    function _b() { return VC._identityBridge || {}; }
    function showIdentityResult(html, isErr) { if (_b().showResult) _b().showResult(html, isErr); }
    function showEnrollError(d) { if (_b().showEnrollError) _b().showEnrollError(d); }

    let _enrollTargetKey = '__new__'; // '__new__' | existing person_key
    let _studioExplicitlyClosed = false;

    VC.getSelectedEnrollTarget = () => _enrollTargetKey;

    function _syncTargetDropdown(profiles) {
        const sel = document.getElementById('vc-enr-target-select');
        if (!sel) return;
        const esc = VC.escHtml;
        const items = Array.isArray(profiles) ? profiles : (VC.getProfiles() || []);
        sel.innerHTML = '<option value="__new__">+ New Profile</option>' + items.map((p) =>
            `<option value="${esc(p.person_key)}">Add angles: ${esc(p.display_name)} (${Number(p.sample_count || 0)}/5)</option>`
        ).join('');
        const valid = _enrollTargetKey === '__new__' || items.some((p) => p.person_key === _enrollTargetKey);
        sel.value = valid ? _enrollTargetKey : '__new__';
    }

    function _renderEnrollTargetMode() {
        const box = document.getElementById('vc-enroll-box');
        const metaFields = document.getElementById('vc-enr-meta-fields');
        const banner = document.getElementById('vc-enr-target-banner');
        const titleEl = document.getElementById('vc-enroll-title-text');
        const closeBtn = document.getElementById('vc-enroll-close-btn');
        const profiles = VC.getProfiles() || [];
        const prof = (_enrollTargetKey && _enrollTargetKey !== '__new__')
            ? profiles.find((p) => p.person_key === _enrollTargetKey)
            : null;

        _syncTargetDropdown(profiles);
        if (closeBtn) closeBtn.style.display = profiles.length > 0 ? 'inline-flex' : 'none';

        if (prof) {
            if (metaFields) metaFields.style.display = 'none';
            if (titleEl) titleEl.textContent = `Add Angles for ${prof.display_name} (${Number(prof.sample_count || 0)}/5 Stored)`;
            if (banner) {
                const esc = VC.escHtml;
                const latestThumbId = prof.latest_thumb_sample_id || ((prof.samples || []).slice().reverse().find((s) => s.has_thumb)?.id);
                const thumbHtml = latestThumbId
                    ? `<img src="/api/ext/vision_core/identities/samples/${latestThumbId}/thumb?v=${encodeURIComponent(prof.updated_at || '')}" alt="${esc(prof.display_name)}" class="vc-enr-target-avatar">`
                    : `<span class="vc-enr-target-mono">${esc(String(prof.display_name || 'P').slice(0, 2).toUpperCase())}</span>`;
                banner.style.display = 'flex';
                banner.innerHTML = `
                    <div class="vc-enr-target-left">
                        ${thumbHtml}
                        <div>
                            <div class="vc-enr-target-name">Enrolling samples into: <strong>${esc(prof.display_name)}</strong></div>
                            <div class="vc-enr-target-sub">
                                Role: <strong>${esc(prof.relation || 'guest')}</strong>
                                ${prof.linked_username ? ` &middot; Account: <strong>@${esc(prof.linked_username)}</strong>` : ''}
                                &middot; Profile metadata is edited inside ${esc(prof.display_name)}'s card above.
                            </div>
                        </div>
                    </div>
                    <div class="vc-enr-target-actions">
                        <button type="button" class="vc-btn-mini" onclick="window.vcToggleProfileEdit('${esc(prof.person_key)}', true); document.querySelector('.vc-profile-card[data-person-key=&quot;${esc(prof.person_key)}&quot;]')?.scrollIntoView({behavior:'smooth', block:'center'})">
                            <i class="fas fa-pen"></i> Edit Details
                        </button>
                        <button type="button" class="vc-btn-mini" onclick="window.vcOpenNewProfileStudio()">
                            <i class="fas fa-user-plus"></i> Switch to + New Profile
                        </button>
                    </div>`;
            }
        } else {
            _enrollTargetKey = '__new__';
            if (metaFields) metaFields.style.display = 'block';
            if (banner) { banner.style.display = 'none'; banner.innerHTML = ''; }
            if (titleEl) titleEl.textContent = 'New Face Profile (Vectors Only · 3–5 Angles Recommended)';
        }

        document.querySelectorAll('.vc-profile-card').forEach((card) => {
            card.classList.toggle('is-selected', Boolean(prof && card.dataset.personKey === prof.person_key));
        });
        if (box && profiles.length === 0) {
            box.style.display = 'flex';
        }
    }

    function _resetNewProfileFields() {
        const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v; };
        setVal('vc-enr-name', '');
        setVal('vc-enr-user', '');
        setVal('vc-enr-rel', 'guest');
        setVal('vc-enr-notes', '');
        const resBox = document.getElementById('vc-identity-result');
        if (resBox) { resBox.style.display = 'none'; resBox.innerHTML = ''; }
    }

    window.vcSyncEnrollStudioState = function (profiles) {
        const box = document.getElementById('vc-enroll-box');
        const items = Array.isArray(profiles) ? profiles : (VC.getProfiles() || []);
        if (_enrollTargetKey !== '__new__' && !items.some((p) => p.person_key === _enrollTargetKey)) {
            _enrollTargetKey = '__new__';
            _resetNewProfileFields();
        }
        _renderEnrollTargetMode();
        if (box) {
            if (items.length === 0) {
                _studioExplicitlyClosed = false;
                box.style.display = 'flex';
            } else if (_studioExplicitlyClosed || (box.style.display !== 'flex' && _enrollTargetKey === '__new__')) {
                box.style.display = 'none';
            }
        }
    };

    window.vcOpenNewProfileStudio = function () {
        _enrollTargetKey = '__new__';
        _studioExplicitlyClosed = false;
        _resetNewProfileFields();
        if (typeof window.vcClearEnrollPhotos === 'function') window.vcClearEnrollPhotos();
        const box = document.getElementById('vc-enroll-box');
        if (box) box.style.display = 'flex';
        _renderEnrollTargetMode();
        if (box) box.scrollIntoView({ behavior: 'smooth', block: 'center' });
        setTimeout(() => document.getElementById('vc-enr-name')?.focus(), 120);
    };

    window.vcCloseEnrollStudio = function () {
        const box = document.getElementById('vc-enroll-box');
        _studioExplicitlyClosed = true;
        _enrollTargetKey = '__new__';
        _resetNewProfileFields();
        if (box) box.style.display = 'none';
        document.querySelectorAll('.vc-profile-card.is-selected').forEach((c) => c.classList.remove('is-selected'));
    };

    window.vcOnEnrollTargetChange = function (val) {
        if (!val || val === '__new__') {
            window.vcOpenNewProfileStudio();
            return;
        }
        window.vcPrefillProfile(val);
    };

    window.vcSelectProfileCard = function (personKey) {
        const card = document.querySelector(`.vc-profile-card[data-person-key="${CSS.escape(personKey)}"]`);
        if (!card) return;
        const isExpanded = typeof VC.isProfileExpanded === 'function'
            ? VC.isProfileExpanded(personKey)
            : card.classList.contains('is-expanded');
        if (typeof window.vcToggleProfileExpand === 'function') {
            window.vcToggleProfileExpand(personKey, !isExpanded);
        }
        document.querySelectorAll('.vc-profile-card').forEach((c) => c.classList.toggle('is-selected', c === card));
    };

    window.vcPrefillProfile = function (personKey) {
        const prof = (VC.getProfiles() || []).find((p) => p.person_key === personKey);
        if (!prof) return;
        _enrollTargetKey = prof.person_key;
        _studioExplicitlyClosed = false;
        const box = document.getElementById('vc-enroll-box');
        if (box) box.style.display = 'flex';
        _renderEnrollTargetMode();
        showIdentityResult(
            `Ready to capture or upload additional angles for <strong>${VC.escHtml(prof.display_name)}</strong> ` +
            `(${prof.sample_count} sample(s) currently stored).`,
            false
        );
        if (box) box.scrollIntoView({ behavior: 'smooth', block: 'center' });
    };

    function _findExistingProfileByName(name) {
        const norm = String(name || '').trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '_').replace(/^_+|_+$/g, '');
        return (VC.getProfiles() || []).find((p) =>
            p.person_key === norm || String(p.display_name || '').trim().toLowerCase() === String(name || '').trim().toLowerCase()
        ) || null;
    }

    function collectEnrollMeta() {
        const profiles = VC.getProfiles() || [];
        const existingTarget = (_enrollTargetKey && _enrollTargetKey !== '__new__')
            ? profiles.find((p) => p.person_key === _enrollTargetKey)
            : null;
        if (existingTarget) {
            return {
                person_key: existingTarget.person_key,
                display_name: existingTarget.display_name,
                linked_username: existingTarget.linked_username || '',
                relation: existingTarget.relation || 'guest',
                notes: existingTarget.notes || '',
                can_face_login: Boolean(existingTarget.can_face_login),
                save_thumbnail: Boolean(document.getElementById('vc-enr-save-thumb')?.checked ?? true),
                camera_id: document.getElementById('vc-active-camera')?.value || 'usb_0',
            };
        }
        const displayName = (document.getElementById('vc-enr-name')?.value || '').trim();
        const existing = _findExistingProfileByName(displayName);
        return {
            person_key: existing ? existing.person_key : displayName,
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
        const usersList = _b().getUsersList ? _b().getUsersList() : [];
        let linkedUser = prof.linked_username || '';
        if (enabled && !linkedUser) {
            if (usersList.length === 1 && usersList[0]?.username) {
                linkedUser = usersList[0].username;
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
        if (open && typeof window.vcToggleProfileExpand === 'function') {
            window.vcToggleProfileExpand(personKey, true);
        }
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
        const fmtDate = _b().formatShortDate ? _b().formatShortDate(sample.created_at) : String(sample.created_at || '');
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
                    <span>Det quality: <strong>${Math.round(Number(sample.det_score || 0) * 100)}%</strong> &middot; ${esc(fmtDate)}</span>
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
                    person_key: meta.person_key || meta.display_name,
                    sample_label: 'camera_live',
                    image_b64: browserB64,
                }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                const p = data.profile || {};
                if (p.person_key) _enrollTargetKey = p.person_key;
                _resetNewProfileFields();
                VC.setProfiles(data.profiles || []);
                VC.renderProfiles(data.profiles || []);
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
        const pendingFiles = _b().getPendingFiles ? _b().getPendingFiles() : [];
        if (!pendingFiles.length) {
            showIdentityResult('Please select or drop at least one face photo first.', true);
            return;
        }

        const btn = document.getElementById('vc-enr-upload-btn');
        const total = pendingFiles.length;
        if (btn) btn.disabled = true;

        let okCount = 0;
        let lastProfile = null;
        const details = [];
        let abortedByMissingModels = false;

        try {
            for (let i = 0; i < total; i++) {
                const fname = pendingFiles[i].file.name;
                if (btn) btn.innerHTML = `<i class="fas fa-spinner fa-spin"></i> Processing ${i + 1}/${total}...`;
                showIdentityResult(`<i class="fas fa-spinner fa-spin"></i> Extracting 128-D face vector from <strong>${VC.escHtml(fname)}</strong> (${i + 1}/${total})...`, false);
                try {
                    const imgB64 = await _b().fileToJpegB64(pendingFiles[i].file, 960);
                    const res = await fetch('/api/ext/vision_core/identities/enroll', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            ...meta,
                            person_key: meta.person_key || meta.display_name,
                            sample_label: `upload_${i + 1}`,
                            image_b64: imgB64,
                        }),
                    });
                    const data = await res.json();
                    if (res.ok && data.ok) {
                        okCount++;
                        lastProfile = data.profile || lastProfile;
                        if (lastProfile && lastProfile.person_key) {
                            _enrollTargetKey = lastProfile.person_key;
                        }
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
                if (okCount > 0) _resetNewProfileFields();
                showIdentityResult(`${summary}<div style="margin-top:6px; font-size:11.5px; color:var(--muted);">${details.join('<br>')}</div>`, okCount === 0);
                if (okCount > 0 && typeof window.vcClearEnrollPhotos === 'function') window.vcClearEnrollPhotos();
            }
        } finally {
            if (_b().renderPhotoQueue) _b().renderPhotoQueue();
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
