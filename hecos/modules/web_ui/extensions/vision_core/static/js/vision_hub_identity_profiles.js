/* vision_hub_identity_profiles.js — Face Vault Profile List Renderer (extracted from vision_hub_identity.js) */
(function () {
    'use strict';
    const VC = (window.HecosVisionCoreHub = window.HecosVisionCoreHub || {});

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

    const _expandedProfiles = new Set();
    const _collapsedGroups = new Set();
    let _profileSearch = '';
    let _lastProfiles = [];

    const _REL_GROUPS = [
        { key: 'owner', label: 'Owner', icon: 'fa-crown' },
        { key: 'family', label: 'Family', icon: 'fa-house-user' },
        { key: 'friend', label: 'Friends', icon: 'fa-user-group' },
        { key: 'colleague', label: 'Colleagues', icon: 'fa-briefcase' },
        { key: 'guest', label: 'Guests', icon: 'fa-user' },
    ];

    function _normRel(rel) {
        const r = String(rel || 'guest').trim().toLowerCase();
        return _REL_GROUPS.some((g) => g.key === r) ? r : 'guest';
    }

    VC.isProfileExpanded = (personKey) => _expandedProfiles.has(personKey);

    window.vcToggleProfileExpand = function (personKey, forceState) {
        if (!personKey) return;
        const card = document.querySelector(`.vc-profile-card[data-person-key="${CSS.escape(personKey)}"]`);
        const open = typeof forceState === 'boolean' ? forceState : !_expandedProfiles.has(personKey);
        if (open) {
            _expandedProfiles.add(personKey);
            const prof = _lastProfiles.find((p) => p.person_key === personKey);
            if (prof) {
                const rel = _normRel(prof.relation);
                if (_collapsedGroups.has(rel)) {
                    _collapsedGroups.delete(rel);
                    const grpEl = document.querySelector(`.vc-profile-group[data-rel-group="${CSS.escape(rel)}"]`);
                    if (grpEl) {
                        grpEl.classList.remove('is-collapsed');
                        const grpBody = grpEl.querySelector('.vc-profile-group-body');
                        if (grpBody) grpBody.style.display = 'flex';
                        const grpIcon = grpEl.querySelector('.vc-group-toggle-btn i');
                        if (grpIcon) grpIcon.className = 'fas fa-minus';
                    }
                }
            }
        } else {
            _expandedProfiles.delete(personKey);
        }
        if (card) {
            card.classList.toggle('is-collapsed', !open);
            card.classList.toggle('is-expanded', open);
            const details = card.querySelector('.vc-profile-details');
            if (details) details.style.display = open ? 'flex' : 'none';
            const btn = card.querySelector('.vc-profile-toggle-btn');
            if (btn) {
                btn.title = open ? 'Collapse samples & details' : 'Expand samples & details';
                btn.setAttribute('aria-expanded', open ? 'true' : 'false');
                const icon = btn.querySelector('i');
                if (icon) icon.className = `fas ${open ? 'fa-minus' : 'fa-plus'}`;
            }
        }
    };

    window.vcToggleProfileGroup = function (relKey, forceState) {
        if (!relKey) return;
        const grp = document.querySelector(`.vc-profile-group[data-rel-group="${CSS.escape(relKey)}"]`);
        const collapsed = typeof forceState === 'boolean' ? forceState : !_collapsedGroups.has(relKey);
        if (collapsed) _collapsedGroups.add(relKey);
        else _collapsedGroups.delete(relKey);
        if (grp) {
            grp.classList.toggle('is-collapsed', collapsed);
            const body = grp.querySelector('.vc-profile-group-body');
            if (body) body.style.display = collapsed ? 'none' : 'flex';
            const btn = grp.querySelector('.vc-profile-group-head');
            if (btn) {
                btn.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
                btn.title = collapsed ? 'Expand group' : 'Collapse group';
                const icon = btn.querySelector('.vc-group-toggle-btn i');
                if (icon) icon.className = `fas ${collapsed ? 'fa-plus' : 'fa-minus'}`;
            }
        }
    };

    window.vcExpandAllProfiles = function (expandAll) {
        if (expandAll) {
            _collapsedGroups.clear();
            _lastProfiles.forEach((p) => _expandedProfiles.add(p.person_key));
        } else {
            _expandedProfiles.clear();
        }
        VC.renderProfiles(_lastProfiles);
    };

    window.vcFilterProfiles = function (query) {
        _profileSearch = String(query || '');
        const cursorPos = document.getElementById('vc-profile-search-input')?.selectionStart;
        VC.renderProfiles(_lastProfiles);
        const input = document.getElementById('vc-profile-search-input');
        if (input) {
            input.focus();
            if (typeof cursorPos === 'number') {
                try { input.setSelectionRange(cursorPos, cursorPos); } catch (_) {}
            }
        }
    };

    function _renderSingleProfileCard(p, selectedKey, esc) {
        const isSelected = Boolean(selectedKey && selectedKey === p.person_key);
        const isExpanded = _expandedProfiles.has(p.person_key);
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
            : `<div class="vc-profile-monogram" title="No reference photo stored yet — expand and click Add Photos to add visual samples">${esc(_initials(p.display_name))}</div>`;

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

        const userOpts = '<option value="">None (Guest / Friend)</option>' + (VC._getIdentityUsers ? VC._getIdentityUsers() : []).map((u) => {
            const sel = (u.username === p.linked_username) ? ' selected' : '';
            return `<option value="${esc(u.username)}"${sel}>${esc(u.display_name || u.username)} (@${esc(u.username)})</option>`;
        }).join('');

        const relOpts = ['owner', 'family', 'friend', 'colleague', 'guest'].map((r) =>
            `<option value="${r}"${p.relation === r ? ' selected' : ''}>${r.charAt(0).toUpperCase() + r.slice(1)}</option>`
        ).join('');

        return `
        <div class="vc-profile-card${isSelected ? ' is-selected' : ''}${isExpanded ? ' is-expanded' : ' is-collapsed'}" data-person-key="${esc(p.person_key)}" onclick="if(!event.target.closest('button,input,select,label,a,.vc-profile-details')) window.vcSelectProfileCard('${esc(p.person_key)}')">
            <div class="vc-profile-top">
                <div class="vc-profile-left">
                    <button type="button" class="vc-profile-toggle-btn" onclick="window.vcToggleProfileExpand('${esc(p.person_key)}')" aria-expanded="${isExpanded ? 'true' : 'false'}" title="${isExpanded ? 'Collapse samples &amp; details' : 'Expand samples &amp; details'}">
                        <i class="fas ${isExpanded ? 'fa-minus' : 'fa-plus'}"></i>
                    </button>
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
                    </div>
                </div>

                <div class="vc-profile-actions">
                    <button type="button" class="vc-btn-mini" onclick="window.vcToggleProfileEdit('${esc(p.person_key)}')" title="Edit profile name, linked account, notes, or Face Login">
                        <i class="fas fa-pen"></i> Edit
                    </button>
                    <button type="button" class="vc-btn-mini vc-btn-primary" onclick="window.vcPrefillProfile('${esc(p.person_key)}')" title="Prefill studio to capture live camera angles or upload more photos">
                        <i class="fas fa-camera-retro"></i> + Angles
                    </button>
                    <button type="button" class="vc-btn-mini vc-btn-danger" onclick="window.vcDeleteProfile('${esc(p.person_key)}')" title="Delete face profile and all vectors">
                        <i class="fas fa-trash"></i>
                    </button>
                </div>
            </div>

            <div class="vc-profile-details" style="display:${isExpanded ? 'flex' : 'none'};">
                ${p.notes ? `<div class="vc-profile-notes"><i class="fas fa-note-sticky"></i> ${esc(p.notes)}</div>` : ''}

                <!-- Sample Gallery -->
                <div class="vc-samples-strip">
                    ${samplesHtml}
                    <button type="button" class="vc-sample-add-tile" onclick="window.vcQuickAddPhotosFor('${esc(p.person_key)}')" title="Upload more face photos for ${esc(p.display_name)}">
                        <i class="fas fa-plus"></i>
                        <span>Add Photos</span>
                    </button>
                    ${thumbCount > 0 ? `
                    <button type="button" class="vc-sample-add-tile vc-sample-strip-btn" onclick="window.vcClearProfileThumbs('${esc(p.person_key)}')" title="Remove stored face preview photos while keeping all 128-D recognition vectors">
                        <i class="fas fa-eye-slash"></i>
                        <span>Strip Photos</span>
                    </button>` : ''}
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
            </div>
        </div>`;
    }

    VC.renderProfiles = function (profiles) {
        const list = document.getElementById('vc-profiles-list');
        const cnt = document.getElementById('vc-profiles-count');
        const pills = document.getElementById('vc-vault-summary-pills');
        const items = Array.isArray(profiles) ? profiles : [];
        _lastProfiles = items;
        const validKeys = new Set(items.map((p) => p.person_key));
        Array.from(_expandedProfiles).forEach((k) => { if (!validKeys.has(k)) _expandedProfiles.delete(k); });

        if (cnt) cnt.textContent = String(items.length);
        const tabProfBadge = document.getElementById('vc-tab-badge-profiles');
        if (tabProfBadge) {
            tabProfBadge.textContent = String(items.length);
            tabProfBadge.classList.toggle('is-zero', items.length === 0);
        }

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
                            Use the studio below to enter a name and capture live angles or drop 1–5 portrait photos to get started.
                        </div>
                    </div>
                </div>`;
            if (typeof window.vcSyncEnrollStudioState === 'function') {
                window.vcSyncEnrollStudioState(items);
            }
            return;
        }

        const selectedKey = (typeof VC.getSelectedEnrollTarget === 'function') ? VC.getSelectedEnrollTarget() : '';
        const q = _profileSearch.trim().toLowerCase();
        const filtered = q
            ? items.filter((p) => {
                const hay = `${p.display_name || ''} ${p.linked_username || ''} ${p.relation || ''} ${p.notes || ''}`.toLowerCase();
                return hay.includes(q);
            })
            : items;

        const toolbarHtml = items.length >= 2 ? `
            <div class="vc-profiles-toolbar">
                ${items.length >= 4 ? `
                <div class="vc-profiles-search-wrap">
                    <i class="fas fa-search"></i>
                    <input type="text" id="vc-profile-search-input" class="config-input vc-profiles-search" value="${esc(_profileSearch)}" placeholder="Filter ${items.length} profiles by name, @account, role..." oninput="window.vcFilterProfiles(this.value)">
                </div>` : '<span class="vc-profiles-toolbar-hint"><i class="fas fa-layer-group"></i> Grouped by role &middot; Click <strong>+</strong> on a person to inspect photos &amp; details</span>'}
                <div class="vc-profiles-toolbar-actions">
                    <button type="button" class="vc-btn-mini" onclick="window.vcExpandAllProfiles(true)" title="Expand all profile cards and groups">
                        <i class="fas fa-plus"></i> Expand All
                    </button>
                    <button type="button" class="vc-btn-mini" onclick="window.vcExpandAllProfiles(false)" title="Collapse all profile cards to compact view">
                        <i class="fas fa-minus"></i> Collapse All
                    </button>
                </div>
            </div>` : '';

        if (!filtered.length) {
            list.innerHTML = toolbarHtml + `
                <div class="vc-vault-empty">
                    <i class="fas fa-filter"></i>
                    <div>
                        <strong>No profiles match "${esc(_profileSearch)}".</strong>
                        <div style="font-size:12px; color:var(--muted); margin-top:2px;">
                            Clear the filter or click Add Profile to enroll a new person.
                        </div>
                    </div>
                </div>`;
        } else {
            const groupsHtml = _REL_GROUPS.map((g) => {
                const members = filtered.filter((p) => _normRel(p.relation) === g.key);
                if (!members.length) return '';
                const isGroupCollapsed = !q && _collapsedGroups.has(g.key);
                const grpSamples = members.reduce((acc, p) => acc + Number(p.sample_count || 0), 0);
                const cardsHtml = members.map((p) => _renderSingleProfileCard(p, selectedKey, esc)).join('');
                return `
                <div class="vc-profile-group${isGroupCollapsed ? ' is-collapsed' : ''}" data-rel-group="${esc(g.key)}">
                    <button type="button" class="vc-profile-group-head" onclick="window.vcToggleProfileGroup('${esc(g.key)}')" aria-expanded="${isGroupCollapsed ? 'false' : 'true'}">
                        <span class="vc-group-toggle-btn" aria-hidden="true">
                            <i class="fas ${isGroupCollapsed ? 'fa-plus' : 'fa-minus'}"></i>
                        </span>
                        <i class="fas ${g.icon} vc-group-role-icon"></i>
                        <span class="vc-group-title">${esc(g.label)}</span>
                        <span class="vc-badge">${members.length}</span>
                        <span class="vc-group-meta">${grpSamples} angle sample(s)</span>
                    </button>
                    <div class="vc-profile-group-body" style="display:${isGroupCollapsed ? 'none' : 'flex'};">
                        ${cardsHtml}
                    </div>
                </div>`;
            }).join('');

            list.innerHTML = toolbarHtml + groupsHtml;
        }

        if (typeof window.vcSyncEnrollStudioState === 'function') {
            window.vcSyncEnrollStudioState(items);
        }
    };
})();
