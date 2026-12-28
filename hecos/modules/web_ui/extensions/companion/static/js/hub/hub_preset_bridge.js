/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_preset_bridge.js
 * Centralized Address Book Emergency (ICE) & Public Emergency Pack Bridge inside Companion Hub.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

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
            const tabIceBadge = document.getElementById('cmp-tab-badge-ice');
            if (tabIceBadge) {
                tabIceBadge.textContent = String(arr.length);
                tabIceBadge.classList.toggle('is-zero', arr.length === 0);
            }
            if (!list) return;

            if (!arr.length) {
                list.innerHTML = `<div style="color:var(--muted); font-size:0.82rem; padding:6px 2px;">
                    No Emergency (ICE) contacts in Address Book yet. Select a country under <strong>Emergency Pack</strong> below for official national numbers (112/118/911) or open <strong>Address Book</strong> to mark family &amp; doctor contacts as ICE.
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

    window.companionOpenHubTab = function (tabId) {
        if (typeof window.showTab === 'function') {
            window.showTab(tabId);
            return true;
        }
        if (typeof window.showPanel === 'function') {
            window.showPanel(tabId);
            return true;
        }
        NS.showStatus(`Cannot open '${tabId}' tab from this view.`, true);
        return false;
    };

    window.companionOpenAddressBook = function (filterKey) {
        const opened = window.companionOpenHubTab('contacts');
        if (opened && filterKey) {
            setTimeout(() => {
                if (window.contactsUI && typeof window.contactsUI.setFilter === 'function') {
                    window.contactsUI.setFilter(filterKey);
                }
            }, 220);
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
