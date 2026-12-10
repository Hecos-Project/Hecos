/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_presets.js
 * Companion Presets Bar (Apply, Save, Save As, Delete/Reset, Privacy-Sanitized
 * Export & Import Pack .json) plus Useful & Emergency Contacts editor.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    let _companionPresets = [];

    NS.getCompanionPresets = () => _companionPresets;

    function notifyPresetManagerSync() {
        try {
            if (typeof BroadcastChannel !== 'undefined') {
                const ch = new BroadcastChannel('hecos_companion_sync');
                ch.postMessage({ type: 'companion_presets_changed', ts: Date.now() });
                ch.close();
            }
        } catch (_) {}
    }

    function renderDependencyBanner(opts) {
        const banner = document.getElementById('cmp-preset-dep-banner');
        if (!banner) return;
        const esc = NS.escHtml;
        if (!opts) {
            banner.style.display = 'none';
            banner.innerHTML = '';
            return;
        }
        const rep = opts.dependency_report || {};
        const presetId = opts.preset_id || '';
        const presetName = opts.preset_name || rep.preset_name || presetId;

        if (opts.requires_dependencies) {
            const missingAll = []
                .concat((rep.missing_event_packs || []).map((x) => ({ ...x, labelKind: 'Event Pack' })))
                .concat((rep.missing_plugins || []).map((x) => ({ ...x, labelKind: 'Plugin' })));
            const itemsHtml = missingAll.map((m) =>
                `<span class="cmp-dep-chip"><i class="fas fa-cube"></i> ${esc(m.labelKind)}: <strong>${esc(m.name || m.id)}</strong>${m.version ? ` v${esc(m.version)}` : ''}</span>`
            ).join('');
            const canAuto = missingAll.length > 0 && missingAll.every((m) => m.installable_from_store);
            const missingTopics = (rep.missing_topics || []).length
                ? `<div style="font-size:0.78rem; color:var(--muted); margin-top:4px;">Missing event topics: <code>${rep.missing_topics.map(esc).join(', ')}</code></div>`
                : '';

            banner.className = 'cmp-preset-dep-banner is-missing';
            banner.style.display = 'flex';
            banner.innerHTML = `
                <div class="cmp-dep-info">
                    <strong><i class="fas fa-puzzle-piece"></i> Preset "${esc(presetName)}" requires missing HPM modules</strong>
                    <div class="cmp-dep-chips">${itemsHtml}</div>
                    ${missingTopics}
                </div>
                <div class="cmp-dep-actions">
                    ${canAuto ? `<button type="button" class="btn btn-sm btn-primary" onclick="window.companionInstallPresetDeps('${esc(presetId)}', this)">
                        <i class="fas fa-download"></i> Install Missing Packs &amp; Apply
                    </button>` : ''}
                    <button type="button" class="btn btn-sm btn-secondary" onclick="window.companionApplyPreset('${esc(presetId)}', true)">
                        Apply Anyway
                    </button>
                    <button type="button" class="btn btn-sm btn-secondary" onclick="window.companionDismissDepBanner()">
                        Cancel
                    </button>
                </div>`;
            return;
        }

        const em = rep.emergency_suggestion;
        if (em && em.needs_prompt) {
            const libInstalled = Boolean(em.library_installed);
            const libName = em.library_name || 'Emergency Numbers Pack';
            const subtitle = libInstalled
                ? `Your Address Book has no Public Emergency Pack yet. Load <strong>${esc(em.flag)} ${esc(em.label)}</strong>?`
                : `Your Address Book has no Public Emergency Pack yet. Install the <strong>${esc(libName)}</strong> library from Store and load <strong>${esc(em.recommended_code)}</strong> numbers (or install manually in <em>Module Manager &rarr; Store</em> / add custom numbers in Address Book).`;
            const primaryBtn = libInstalled
                ? `<button type="button" class="btn btn-sm btn-primary" onclick="window.companionAcceptSuggestedEmergency('${esc(em.recommended_code)}')">
                        <i class="fas fa-kit-medical"></i> Load ${esc(em.recommended_code)} Pack
                   </button>`
                : (em.library_in_store
                    ? `<button type="button" class="btn btn-sm btn-primary" onclick="window.companionInstallEmergencyLibAndSeed('${esc(em.recommended_code)}', this)">
                            <i class="fas fa-download"></i> Install Library &amp; Load ${esc(em.recommended_code)}
                       </button>`
                    : `<button type="button" class="btn btn-sm btn-primary" onclick="window.companionOpenAddressBook('public')">
                            <i class="fas fa-address-book"></i> Open Address Book
                       </button>`);
            banner.className = 'cmp-preset-dep-banner is-suggestion';
            banner.style.display = 'flex';
            banner.innerHTML = `
                <div class="cmp-dep-info">
                    <strong><i class="fas fa-kit-medical" style="color:var(--red,#ef4444);"></i> Regional Emergency Numbers Recommended</strong>
                    <div style="font-size:0.81rem; color:var(--muted); margin-top:2px;">
                        ${subtitle}
                    </div>
                </div>
                <div class="cmp-dep-actions">
                    ${primaryBtn}
                    <button type="button" class="btn btn-sm btn-secondary" onclick="window.companionDismissDepBanner()">
                        Later
                    </button>
                </div>`;
            return;
        }

        banner.style.display = 'none';
        banner.innerHTML = '';
    }

    NS.renderInstalledEventPacks = function (packs) {
        const row = document.getElementById('cmp-installed-epacks-row');
        if (!row) return;
        const arr = Array.isArray(packs) ? packs : [];
        if (!arr.length) {
            row.style.display = 'none';
            row.innerHTML = '';
            return;
        }
        const esc = NS.escHtml;
        row.style.display = 'flex';
        row.innerHTML = `<span class="cmp-epacks-lbl"><i class="fas fa-cubes"></i> Installed Event Packs:</span>` +
            arr.map((p) => `<span class="cmp-dep-chip is-ok" title="${esc((p.topics || []).join(', '))}">
                <i class="fas fa-check-circle"></i> ${esc(p.name || p.pack_id)} (${Number(p.events_count || 0)} events)
            </span>`).join('');
    };

    window.companionDismissDepBanner = function () {
        renderDependencyBanner(null);
        const sel = document.getElementById('cmp-active-preset-select');
        const cfg = NS.getConfig && NS.getConfig();
        if (sel && cfg && cfg.active_companion_preset) {
            sel.value = cfg.active_companion_preset;
        }
    };

    window.companionAcceptSuggestedEmergency = async function (code) {
        await window.companionSeedEmergencyPackFromHub(code);
        renderDependencyBanner(null);
    };

    window.companionInstallEmergencyLibAndSeed = async function (code, btnEl) {
        const origHtml = btnEl ? btnEl.innerHTML : '';
        if (btnEl) {
            btnEl.disabled = true;
            btnEl.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Installing Library...';
        }
        try {
            NS.showStatus('Installing Emergency Numbers Pack HPM library from Store...', false);
            const res = await fetch('/api/contacts/emergency-packs/install-library', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({}),
            });
            const data = await res.json();
            if (!res.ok || !data.ok) {
                throw new Error(data.error || 'Library install failed');
            }
            if (code) {
                await window.companionSeedEmergencyPackFromHub(code);
            } else {
                await NS.refreshAddressBookEmergencyBridge();
            }
            renderDependencyBanner(null);
        } catch (err) {
            NS.showStatus('Emergency Library install failed: ' + err.message, true);
            if (btnEl) {
                btnEl.disabled = false;
                btnEl.innerHTML = origHtml;
            }
        }
    };

    window.companionInstallEmergencyLibraryFromHub = async function (btnEl) {
        await window.companionInstallEmergencyLibAndSeed('', btnEl);
    };

    window.companionInstallPresetDeps = async function (presetId, btnEl) {
        const origHtml = btnEl ? btnEl.innerHTML : '';
        if (btnEl) {
            btnEl.disabled = true;
            btnEl.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Installing...';
        }
        NS.showStatus(`Installing required HPM packages for '${presetId}'...`, false);
        try {
            const res = await fetch('/api/ext/companion/presets/install-deps', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ preset_id: presetId, apply_after: true }),
            });
            const data = await res.json();
            if (!res.ok || !data.ok) {
                throw new Error(data.error || 'Dependency installation failed');
            }
            if (typeof NS.applyFullServerPayload === 'function') {
                NS.applyFullServerPayload(data);
            }
            const installedList = (data.installed || []).join(', ');
            NS.showStatus(`✓ Installed [${installedList}] & activated preset!`, false);
            NS.showToast(`Event Pack installed: ${installedList}`, false);
            renderDependencyBanner(data.dependency_report ? { preset_id: presetId, dependency_report: data.dependency_report } : null);
            notifyPresetManagerSync();
        } catch (err) {
            NS.showStatus('Install failed: ' + err.message, true);
            if (btnEl) {
                btnEl.disabled = false;
                btnEl.innerHTML = origHtml;
            }
        }
    };

    NS.renderCompanionPresetsBar = function (presetsList, activeId) {
        _companionPresets = Array.isArray(presetsList) ? presetsList : [];
        const sel = document.getElementById('cmp-active-preset-select');
        const descEl = document.getElementById('cmp-preset-desc');
        const delBtn = document.getElementById('cmp-preset-delete-btn');
        const badgeEl = document.getElementById('cmp-preset-meta-badge');
        if (!sel) return;

        sel.innerHTML = '';
        _companionPresets.forEach((p) => {
            const opt = document.createElement('option');
            opt.value = p.id;
            const kind = p.is_builtin ? 'Built-in' : 'Custom';
            const packNote = (p.required_event_packs && p.required_event_packs.length)
                ? ` · Req: ${p.required_event_packs.join('+')}`
                : '';
            opt.textContent = `${p.name} [${kind} · ${p.rules_active}/${p.rules_total}${packNote}]`;
            sel.appendChild(opt);
        });

        const currentId = activeId || (_companionPresets[0] && _companionPresets[0].id) || 'hecos_default';
        sel.value = currentId;

        const activeObj = _companionPresets.find((p) => p.id === sel.value) || _companionPresets[0] || null;
        if (descEl) {
            descEl.textContent = activeObj && activeObj.description
                ? activeObj.description
                : 'Select a Companion Preset Pack or save your current Rules Matrix as a reusable preset.';
        }
        if (badgeEl && activeObj) {
            const customCnt = activeObj.custom_events_count ? ` · ${activeObj.custom_events_count} custom` : '';
            const reqCnt = (activeObj.required_event_packs && activeObj.required_event_packs.length)
                ? ` · ${activeObj.required_event_packs.length} pack req`
                : '';
            badgeEl.textContent = `${activeObj.rules_active} / ${activeObj.rules_total} rules${customCnt}${reqCnt}`;
        }
        if (delBtn && activeObj) {
            delBtn.innerHTML = activeObj.is_builtin
                ? '<i class="fas fa-rotate-left"></i> Reset Pack'
                : '<i class="fas fa-trash"></i> Delete';
            delBtn.title = activeObj.is_builtin
                ? 'Reset this built-in Companion Preset back to factory defaults'
                : 'Delete this custom Companion Preset';
        }
    };

    window.companionApplyPreset = async function (presetId, force = false) {
        const pid = String(presetId || document.getElementById('cmp-active-preset-select')?.value || '').trim();
        if (!pid) return;
        NS.showStatus(`Applying Companion Preset '${pid}'...`, false);
        try {
            const res = await fetch('/api/ext/companion/presets/apply', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ preset_id: pid, force: Boolean(force) }),
            });
            const data = await res.json();
            if (data.requires_dependencies) {
                renderDependencyBanner({
                    requires_dependencies: true,
                    preset_id: pid,
                    preset_name: data.target_preset && data.target_preset.name,
                    dependency_report: data.dependency_report,
                });
                NS.showStatus(`Preset '${pid}' requires HPM packages to be installed first.`, true);
                return;
            }
            if (res.ok && data.ok) {
                if (typeof NS.applyFullServerPayload === 'function') {
                    NS.applyFullServerPayload(data);
                } else {
                    await window.companionLoadPanel();
                }
                renderDependencyBanner(
                    data.dependency_report ? { preset_id: pid, dependency_report: data.dependency_report } : null
                );
                const nm = (data.applied_preset && data.applied_preset.name) || pid;
                NS.showStatus(`✓ Companion Preset applied: ${nm}`, false);
                NS.showToast(`Companion Preset active: ${nm}`, false);
                notifyPresetManagerSync();
            } else {
                NS.showStatus('Apply preset error: ' + (data.error || 'Unknown error'), true);
            }
        } catch (err) {
            NS.showStatus('Apply preset failed: ' + err, true);
        }
    };

    window.companionSaveCurrentPreset = async function (saveAsNew) {
        const sel = document.getElementById('cmp-active-preset-select');
        const activeId = (sel && sel.value) || 'hecos_default';
        const activeObj = _companionPresets.find((p) => p.id === activeId);

        let targetId = activeId;
        let targetName = activeObj ? activeObj.name : activeId;
        let targetDesc = activeObj ? (activeObj.description || '') : '';

        if (saveAsNew) {
            const enteredName = prompt('Name for the new Companion Preset (e.g. "Senior Care Nonno Mario"):', `${targetName} Copy`);
            if (!enteredName || !enteredName.trim()) return;
            targetName = enteredName.trim();
            targetId = '';
            const enteredDesc = prompt('Short description (optional):', targetDesc);
            if (enteredDesc !== null) targetDesc = enteredDesc.trim();
        }

        // First flush current form fields to companion.yaml so snapshot is up to date
        if (typeof window.companionSaveConfig === 'function') {
            await window.companionSaveConfig({ silent: true });
        }

        try {
            const res = await fetch('/api/ext/companion/presets/save', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    id: targetId,
                    name: targetName,
                    description: targetDesc,
                }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                if (typeof NS.applyFullServerPayload === 'function') {
                    NS.applyFullServerPayload(data);
                }
                const savedNm = (data.saved_preset && data.saved_preset.name) || targetName;
                NS.showStatus(`✓ Saved Companion Preset: ${savedNm}`, false);
                NS.showToast(`Preset saved: ${savedNm}`, false);
                notifyPresetManagerSync();
            } else {
                NS.showStatus('Save preset error: ' + (data.error || 'Unknown error'), true);
            }
        } catch (err) {
            NS.showStatus('Save preset failed: ' + err, true);
        }
    };

    window.companionDeleteOrResetPreset = async function () {
        const sel = document.getElementById('cmp-active-preset-select');
        const activeId = (sel && sel.value) || '';
        if (!activeId) return;
        const activeObj = _companionPresets.find((p) => p.id === activeId);
        const isBuiltin = Boolean(activeObj && activeObj.is_builtin);
        const msg = isBuiltin
            ? `Reset built-in preset "${activeObj.name}" back to factory defaults?`
            : `Permanently delete custom preset "${activeObj ? activeObj.name : activeId}"?`;
        if (!confirm(msg)) return;

        try {
            const res = await fetch(`/api/ext/companion/presets/${encodeURIComponent(activeId)}`, { method: 'DELETE' });
            const data = await res.json();
            if (res.ok && data.ok) {
                if (typeof NS.applyFullServerPayload === 'function') {
                    NS.applyFullServerPayload(data);
                }
                NS.showStatus(isBuiltin ? '✓ Built-in preset restored to factory defaults.' : '✓ Custom preset deleted.', false);
                notifyPresetManagerSync();
            } else {
                NS.showStatus('Delete preset error: ' + (data.error || 'Unknown error'), true);
            }
        } catch (err) {
            NS.showStatus('Delete preset failed: ' + err, true);
        }
    };

    window.companionExportPresetPack = async function () {
        const stripCb = document.getElementById('cmp-export-strip-phones');
        const stripPhones = stripCb ? stripCb.checked : true;
        try {
            // Ensure current edits are saved first
            if (typeof window.companionSaveConfig === 'function') {
                await window.companionSaveConfig({ silent: true });
            }
            const url = `/api/ext/companion/presets/__current__/export?strip_phones=${stripPhones ? '1' : '0'}`;
            const res = await fetch(url);
            const data = await res.json();
            if (!res.ok || !data.ok || !data.pack) {
                NS.showStatus('Export failed: ' + (data.error || 'Unknown error'), true);
                return;
            }
            const blob = new Blob([JSON.stringify(data.pack, null, 2)], { type: 'application/json' });
            const a = document.createElement('a');
            a.href = URL.createObjectURL(blob);
            a.download = data.filename || 'hecos_companion_pack.json';
            document.body.appendChild(a);
            a.click();
            setTimeout(() => {
                URL.revokeObjectURL(a.href);
                a.remove();
            }, 250);
            NS.showStatus(`✓ Exported ${data.filename} (${stripPhones ? 'personal phone numbers sanitized' : 'full contacts included'}).`, false);
        } catch (err) {
            NS.showStatus('Export error: ' + err, true);
        }
    };

    window.companionTriggerImportPack = function () {
        const input = document.getElementById('cmp-import-pack-input');
        if (input) {
            input.value = '';
            input.click();
        }
    };

    window.companionHandleImportPackFile = async function (fileInput) {
        const file = fileInput && fileInput.files && fileInput.files[0];
        if (!file) return;
        try {
            const rawText = await file.text();
            const parsed = JSON.parse(rawText);
            const res = await fetch('/api/ext/companion/presets/import', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ pack: parsed, overwrite: false, apply_now: true }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                if (typeof NS.applyFullServerPayload === 'function') {
                    NS.applyFullServerPayload(data);
                }
                const nm = (data.imported_preset && data.imported_preset.name) || file.name;
                if (data.requires_dependencies && data.dependency_report) {
                    renderDependencyBanner({
                        requires_dependencies: true,
                        preset_id: data.imported_preset.id,
                        preset_name: nm,
                        dependency_report: data.dependency_report,
                    });
                    NS.showStatus(`Imported '${nm}' — install missing HPM packages to activate.`, true);
                } else {
                    renderDependencyBanner(
                        data.dependency_report ? { preset_id: data.imported_preset.id, dependency_report: data.dependency_report } : null
                    );
                    NS.showStatus(`✓ Imported & activated Companion Pack: ${nm}`, false);
                    NS.showToast(`Imported pack: ${nm}`, false);
                }
                notifyPresetManagerSync();
            } else {
                NS.showStatus('Import rejected: ' + (data.error || 'Invalid pack format'), true);
            }
        } catch (err) {
            NS.showStatus('Import failed: ' + err, true);
        }
    };

    // ── Centralized Address Book Emergency (ICE) Bridge ──────────────────────
    function _primaryPhone(c) {
        const fields = Array.isArray(c && c.fields) ? c.fields : [];
        const p = fields.find((f) => f.field_type === 'phone' && f.is_primary) || fields.find((f) => f.field_type === 'phone');
        return (p && p.value) ? String(p.value) : '';
    }

    NS.refreshAddressBookEmergencyBridge = async function () {
        const list = document.getElementById('cmp-contacts-bridge-list');
        const sumBadge = document.getElementById('cmp-sum-contacts');
        const esc = NS.escHtml;
        try {
            const [res, packsRes] = await Promise.all([
                fetch('/api/contacts/emergency?include_public=1'),
                fetch('/api/contacts/emergency-packs').catch(() => null),
            ]);
            if (packsRes && packsRes.ok) {
                const pData = await packsRes.json();
                const sel = document.getElementById('cmp-epack-select');
                const clrBtn = document.getElementById('cmp-epack-clear-btn');
                const instBtn = document.getElementById('cmp-epack-install-btn');
                const packsArr = (pData && pData.ok && Array.isArray(pData.packs)) ? pData.packs : [];
                const libInstalled = Boolean(pData && pData.library_installed);

                if (instBtn) {
                    instBtn.style.display = (!libInstalled && !packsArr.length) ? 'inline-flex' : 'none';
                }
                if (sel && pData && pData.ok) {
                    sel.style.display = (libInstalled || packsArr.length > 0) ? 'inline-block' : 'none';
                    const rec = pData.recommended_country || 'IT';
                    sel.innerHTML = [
                        '<option value="">Emergency Pack: None</option>',
                        `<option value="AUTO">🌐 Auto (${esc(rec)})</option>`,
                    ].concat(
                        packsArr.map((p) => {
                            const code = p.country || p.code || '';
                            const flag = p.flag ? p.flag + ' ' : '';
                            const ctag = p.is_custom ? ' [Custom]' : '';
                            return `<option value="${esc(code)}">${flag}${esc(p.name || p.label || code)} (${p.count})${ctag}</option>`;
                        })
                    ).join('');
                    sel.value = pData.active_country || '';
                }
                if (clrBtn && pData && pData.ok) {
                    clrBtn.style.display = Number(pData.active_count || 0) > 0 ? 'inline-flex' : 'none';
                }
            }
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const data = await res.json();
            const arr = (data && data.ok && Array.isArray(data.contacts)) ? data.contacts : [];

            if (sumBadge) {
                sumBadge.textContent = arr.length === 1 ? '1 ICE' : `${arr.length} ICE`;
                sumBadge.classList.toggle('is-zero', arr.length === 0);
            }
            if (!list) return;

            if (!arr.length) {
                list.innerHTML = `<div style="color:var(--muted); font-size:0.82rem; padding:6px 2px;">
                    No Emergency (ICE) contacts in Address Book yet. Click <strong>Load Emergency Pack</strong> for official national numbers (112/118/911) or open <strong>Address Book</strong> to mark family &amp; doctor contacts as ICE.
                </div>`;
                return;
            }

            list.innerHTML = arr.slice(0, 12).map((c) => {
                const name = c.display_name || `${c.first_name || ''} ${c.last_name || ''}`.trim() || 'Contact';
                const rel = c.relationship || c.role || c.company || '';
                const phone = _primaryPhone(c);
                const initials = name.split(/\s+/).slice(0, 2).map((s) => s[0] || '').join('') || '?';
                const avatarHtml = c.photo_url
                    ? `<img class="cmp-ab-avatar" src="${esc(c.photo_url)}" alt="${esc(name)}" loading="lazy">`
                    : `<div class="cmp-ab-avatar-ph">${esc(initials)}</div>`;
                const pubBadge = c.is_public_service
                    ? '<span class="cmp-ab-pill is-pub">Public</span>'
                    : '<span class="cmp-ab-pill is-ice">ICE</span>';

                return `
                    <div class="cmp-ab-item">
                        ${avatarHtml}
                        <div class="cmp-ab-meta">
                            <div class="cmp-ab-name">
                                <span class="cmp-ab-name-text" title="${esc(name)}">${esc(name)}</span>
                                ${pubBadge}
                            </div>
                            ${rel ? `<div class="cmp-ab-rel" title="${esc(rel)}">${esc(rel)}</div>` : ''}
                        </div>
                        <div class="cmp-ab-phone" title="${esc(phone)}">${phone ? esc(phone) : '<span style="opacity:0.45;">—</span>'}</div>
                    </div>
                `;
            }).join('');
        } catch (_) {
            if (sumBadge) {
                sumBadge.textContent = 'Address Book';
                sumBadge.classList.add('is-zero');
            }
            if (list) {
                list.innerHTML = '<div style="color:var(--muted); font-size:0.82rem; padding:4px 2px;">Address Book plugin is not loaded right now — fallback preset contacts will be used if configured.</div>';
            }
        }
    };

    window.companionOpenAddressBook = function (filterKey) {
        if (typeof window.showPanel === 'function') {
            window.showPanel('contacts');
            if (filterKey) {
                setTimeout(() => {
                    if (window.contactsUI && typeof window.contactsUI.setFilter === 'function') {
                        window.contactsUI.setFilter(filterKey);
                    }
                }, 140);
            }
        }
    };

    window.companionSeedEmergencyPackFromHub = async function (explicitCountry) {
        const sel = document.getElementById('cmp-epack-select');
        const raw = (typeof explicitCountry === 'string') ? explicitCountry : ((sel && sel.value) || '');
        const country = String(raw || '').trim().toUpperCase();
        try {
            let msg = '';
            if (!country || country === 'NONE') {
                NS.showStatus('Removing Public Emergency Pack from Address Book...', false);
                const res = await fetch('/api/contacts/emergency-packs', { method: 'DELETE' });
                const data = await res.json();
                if (!res.ok || !data.ok) throw new Error(data.error || 'Failed to remove pack');
                msg = `✓ Public Emergency Pack removed (${data.removed || 0} cleared; personal contacts untouched).`;
            } else {
                NS.showStatus(`Switching Address Book Emergency Pack to ${country}...`, false);
                const res = await fetch('/api/contacts/emergency-packs/seed', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ country, replace: true }),
                });
                const data = await res.json();
                if (!res.ok || !data.ok) throw new Error(data.error || 'Failed to switch pack');
                const parts = [];
                if (data.added > 0) parts.push(`${data.added} added`);
                if (data.removed > 0) parts.push(`${data.removed} old pack removed`);
                if (data.skipped > 0 && !data.added && !data.removed) parts.push(`${data.skipped} already active`);
                msg = `✓ ${data.pack_name || country}: ${parts.join(', ') || 'up to date'}.`;
            }
            NS.showStatus(msg, false);
            NS.showToast(msg, false);
            await NS.refreshAddressBookEmergencyBridge();
            if (window.contactsUI) {
                if (typeof window.contactsUI._loadEmergencyPackOptions === 'function') window.contactsUI._loadEmergencyPackOptions();
                if (typeof window.contactsUI.load === 'function') window.contactsUI.load();
            }
        } catch (err) {
            NS.showStatus('Emergency pack error: ' + err.message, true);
        }
    };

    window.addEventListener('hecos:contacts-updated', () => {
        if (typeof NS.refreshAddressBookEmergencyBridge === 'function') {
            NS.refreshAddressBookEmergencyBridge();
        }
    });
})();
