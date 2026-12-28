/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_external.js
 * Dedicated External Notifications (`notifications_ext`) tab controller.
 * Manages named destinations (`CONTACT:<uuid>[:channel]`, `MAIL:`, `MESSENGER:`),
 * live Address Book Contacts bridge, Templates library, Mail sender accounts,
 * AFK-only policy, active-rules overview, and per-target test dispatch.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    let _extState = {
        enabled: true,
        only_when_afk: false,
        allow_critical_even_when_present: true,
        destinations: {},
        default_destinations: [],
        default_mail_accounts: [],
        default_template_id: '',
        event_templates: {},
    };
    let _extOpts = {
        mail_installed: false,
        messenger_installed: false,
        contacts_installed: false,
        templates_installed: false,
        mail_accounts: [],
        contacts: [],
        templates: [],
        offline_queue_size: 0,
    };
    let _optsLoaded = false;
    let _optsLoading = false;

    function esc(x) {
        return (NS.escHtml || ((v) => String(v ?? '')))(x);
    }

    function _parseContactSpec(uri) {
        const body = String(uri || '').split(':', 2)[1] || '';
        const parts = String(uri || '').split(':');
        if (parts.length >= 3 && ['auto', 'email', 'telegram', 'whatsapp', 'all'].includes(parts[2].toLowerCase())) {
            return { id: parts[1].trim(), channel: parts[2].trim().toLowerCase() };
        }
        return { id: body.trim(), channel: 'auto' };
    }

    function _formatContactChannelsSummary(ch) {
        if (!ch || typeof ch !== 'object') return 'No email/phone/telegram saved';
        const parts = [];
        if (ch.email) parts.push(`Email: ${ch.email}`);
        if (ch.telegram) parts.push(`Telegram: ${ch.telegram}`);
        if (ch.whatsapp) parts.push(`WhatsApp: ${ch.whatsapp}`);
        if (ch.phone) parts.push(`Phone: ${ch.phone}`);
        return parts.length ? parts.join(' · ') : 'No reachable address saved';
    }

    function _formatContactChannelTags(ch) {
        if (!ch || typeof ch !== 'object') return '';
        const tags = [];
        if (ch.email) tags.push('Email');
        if (ch.telegram) tags.push('Telegram');
        if (ch.whatsapp) tags.push('WhatsApp');
        if (ch.phone) tags.push('Phone');
        return tags.length ? ` [${tags.join(' · ')}]` : ' [No address]';
    }

    function _describeDestinationUri(uri) {
        const raw = String(uri || '');
        if (raw.toUpperCase().startsWith('CONTACT:')) {
            const spec = _parseContactSpec(raw);
            const contact = (_extOpts.contacts || []).find((c) => c.id === spec.id);
            if (!contact) return { type: 'CONTACT', label: raw, detail: _optsLoaded ? 'Contact not found in Address Book' : 'Loading contact...' };
            const ch = contact.channels || {};
            let resolved = '';
            if (spec.channel === 'email') resolved = ch.email ? `Email: ${ch.email}` : 'Missing email';
            else if (spec.channel === 'telegram') resolved = ch.telegram ? `Telegram: ${ch.telegram}` : (ch.phone ? `Telegram (phone): ${ch.phone}` : 'Missing Telegram/phone');
            else if (spec.channel === 'whatsapp') resolved = ch.whatsapp ? `WhatsApp: ${ch.whatsapp}` : (ch.phone ? `WhatsApp (phone): ${ch.phone}` : 'Missing WhatsApp/phone');
            else if (spec.channel === 'all') resolved = _formatContactChannelsSummary(ch);
            else {
                if (ch.email) resolved = `Auto → Email: ${ch.email}`;
                else if (ch.telegram) resolved = `Auto → Telegram: ${ch.telegram}`;
                else if (ch.whatsapp) resolved = `Auto → WhatsApp: ${ch.whatsapp}`;
                else if (ch.phone) resolved = `Auto → WhatsApp: ${ch.phone}`;
                else resolved = 'No reachable channel saved';
            }
            return { type: `CONTACT (${spec.channel})`, label: contact.name, detail: resolved };
        }
        if (raw.toUpperCase().startsWith('MAIL:')) {
            return { type: 'MAIL', label: raw.slice(5), detail: 'Direct Email' };
        }
        if (raw.toUpperCase().startsWith('MESSENGER:')) {
            const rest = raw.slice(10);
            const idx = rest.indexOf(':');
            if (idx > 0) {
                return { type: rest.slice(0, idx).toUpperCase(), label: rest.slice(idx + 1), detail: `Direct ${rest.slice(0, idx)}` };
            }
            return { type: 'MESSENGER', label: rest, detail: 'Direct Messenger' };
        }
        return { type: 'OTHER', label: raw, detail: raw };
    }

    NS.getExternalConfig = function () {
        return {
            ..._extState,
            destinations: { ...(_extState.destinations || {}) },
            default_destinations: [...(_extState.default_destinations || [])],
            default_mail_accounts: [...(_extState.default_mail_accounts || [])],
            event_templates: { ...(_extState.event_templates || {}) },
        };
    };

    NS.applyExternalConfig = function (extCfg) {
        if (extCfg && typeof extCfg === 'object') {
            _extState = {
                enabled: extCfg.enabled !== false,
                only_when_afk: Boolean(extCfg.only_when_afk),
                allow_critical_even_when_present: extCfg.allow_critical_even_when_present !== false,
                destinations: { ...(extCfg.destinations || {}) },
                default_destinations: Array.isArray(extCfg.default_destinations) ? [...extCfg.default_destinations] : [],
                default_mail_accounts: Array.isArray(extCfg.default_mail_accounts) ? [...extCfg.default_mail_accounts] : [],
                default_template_id: String(extCfg.default_template_id || ''),
                event_templates: { ...(extCfg.event_templates || {}) },
            };
        }
        renderExternalUi();
        if (!_optsLoaded && !_optsLoading) {
            NS.refreshExternalOptions();
        }
    };

    NS.refreshExternalOptions = async function () {
        if (_optsLoading) return;
        _optsLoading = true;
        try {
            const res = await fetch('/api/ext/companion/external/options');
            const data = await res.json();
            if (res.ok && data.ok) {
                _extOpts = data;
                _optsLoaded = true;
                renderExternalUi();
            }
        } catch (err) {
            console.debug('[Companion:External] options fetch skipped:', err);
        } finally {
            _optsLoading = false;
        }
    };

    function _renderActiveRulesTable() {
        const container = document.getElementById('cmp-ext-active-rules');
        const badge = document.getElementById('cmp-ext-rules-count');
        if (!container) return;
        const cfg = NS.getConfig && NS.getConfig();
        const catalog = (NS.getCatalog && NS.getCatalog()) || {};
        const rules = (cfg && cfg.rules) || {};
        const activeTopics = Object.entries(rules)
            .filter(([_, r]) => r && r.enabled && Array.isArray(r.channels) && r.channels.includes('notifications_ext'))
            .map(([t, r]) => ({ topic: t, rule: r, meta: catalog[t] || {} }))
            .sort((a, b) => a.topic.localeCompare(b.topic));

        if (badge) badge.textContent = String(activeTopics.length);
        if (!activeTopics.length) {
            container.innerHTML = '<div style="color:var(--muted); font-size:0.8rem;">No enabled rules currently have the <strong>External</strong> channel pill turned ON.</div>';
            return;
        }

        container.innerHTML = activeTopics.map(({ topic, rule, meta }) => {
            const lbl = (NS.pickLocalizedLabel ? NS.pickLocalizedLabel(meta, topic) : (meta.label_en || topic));
            const rp = rule.params || {};
            const destTxt = Array.isArray(rp.ext_destinations) && rp.ext_destinations.length
                ? rp.ext_destinations.join(', ')
                : 'Default destinations';
            const afkTag = rp.ext_only_when_afk === true
                ? '<span class="cmp-meta-pill" style="font-size:0.7rem;">AFK only</span>'
                : (rp.ext_only_when_afk === false ? '<span class="cmp-meta-pill" style="font-size:0.7rem;">Always</span>' : '');
            return `
            <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; padding:6px 10px; border-bottom:1px solid rgba(148,163,184,0.12); font-size:0.8rem;">
                <div style="min-width:0; flex:1;">
                    <strong style="color:var(--text);">${esc(lbl)}</strong>
                    <span style="color:var(--muted); font-size:0.73rem; margin-left:6px;">${esc(topic)}</span>
                </div>
                <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
                    ${afkTag}
                    <span style="font-size:0.73rem; color:var(--muted);">${esc(destTxt)}</span>
                    <button type="button" class="btn btn-sm btn-secondary" style="padding:2px 7px; font-size:0.72rem;" onclick="window.companionOpenEventEditor && window.companionOpenEventEditor('${esc(topic)}')" title="Edit rule">
                        <i class="fas fa-pen"></i>
                    </button>
                </div>
            </div>`;
        }).join('');
    }

    function renderExternalUi() {
        const destEntries = Object.entries(_extState.destinations || {});
        const tabBadge = document.getElementById('cmp-tab-badge-external');
        if (tabBadge) {
            tabBadge.textContent = String(destEntries.length);
            tabBadge.classList.toggle('is-zero', destEntries.length === 0);
        }

        const card = document.getElementById('cmp-ext-notif-section');
        if (!card) return;

        const enCb = document.getElementById('cmp-ext-enabled');
        const afkCb = document.getElementById('cmp-ext-only-afk');
        const critCb = document.getElementById('cmp-ext-allow-crit');
        if (enCb) enCb.checked = Boolean(_extState.enabled);
        if (afkCb) afkCb.checked = Boolean(_extState.only_when_afk);
        if (critCb) critCb.checked = Boolean(_extState.allow_critical_even_when_present);

        // Capability badges
        const badgeWrap = document.getElementById('cmp-ext-caps-badges');
        if (badgeWrap && _optsLoaded) {
            const pill = (lbl, ok, extra) =>
                `<span class="cmp-meta-pill ${ok ? '' : 'is-warn'}" style="font-size:0.72rem;" title="${esc(extra || '')}"><i class="fas ${ok ? 'fa-check-circle' : 'fa-circle-xmark'}"></i> ${esc(lbl)}</span>`;
            const qSize = Number(_extOpts.offline_queue_size || 0);
            badgeWrap.innerHTML = [
                pill('Mail', _extOpts.mail_installed, _extOpts.mail_installed ? 'Mail plugin installed' : 'Install Mail HPM plugin for email delivery'),
                pill('Messenger', _extOpts.messenger_installed, _extOpts.messenger_installed ? 'Messenger plugin installed' : 'Install Messenger HPM plugin for Telegram/WhatsApp'),
                pill(`Contacts (${(_extOpts.contacts || []).length})`, _extOpts.contacts_installed, 'Address Book bridge'),
                pill(`Templates (${(_extOpts.templates || []).length})`, _extOpts.templates_installed, _extOpts.templates_installed ? 'Templates library ready' : 'Optional Templates library not installed'),
                qSize > 0 ? `<span class="cmp-meta-pill is-warn" style="font-size:0.72rem;"><i class="fas fa-clock"></i> Queue: ${qSize}</span>` : '',
            ].join(' ');
        }

        // Destinations list
        const destList = document.getElementById('cmp-ext-dest-list');
        if (destList) {
            if (!destEntries.length) {
                destList.innerHTML = '<div style="color:var(--muted); font-size:0.8rem;">No external destinations configured yet. Add a Contact, Email, Telegram, or WhatsApp target below.</div>';
            } else {
                const defs = new Set(_extState.default_destinations || []);
                destList.innerHTML = destEntries.map(([name, uri]) => {
                    const isDef = defs.has(name);
                    const info = _describeDestinationUri(uri);
                    return `
                    <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; padding:8px 12px; border:1px solid var(--border); border-radius:8px; background:rgba(15,23,42,0.45);">
                        <label style="display:flex; align-items:center; gap:10px; margin:0; cursor:pointer; flex:1; min-width:0;">
                            <input type="checkbox" ${isDef ? 'checked' : ''} onchange="window.companionToggleDefaultExtDest('${esc(name)}', this.checked)" title="Use as default target when External is enabled">
                            <div style="min-width:0;">
                                <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
                                    <strong style="font-size:0.84rem; color:var(--text);">${esc(name)}</strong>
                                    <span class="cmp-meta-pill" style="font-size:0.68rem;">${esc(info.type)}</span>
                                    <span style="font-size:0.8rem; color:#e2e8f0;">${esc(info.label)}</span>
                                </div>
                                <div style="font-size:0.74rem; color:var(--muted); margin-top:2px;">${esc(info.detail)}</div>
                            </div>
                        </label>
                        <div style="display:flex; gap:6px; flex-shrink:0;">
                            <button type="button" class="btn btn-sm btn-secondary" style="padding:3px 8px;" onclick="window.companionTestExternalNotif('${esc(name)}')" title="Send a test alert to ${esc(name)}">
                                <i class="fas fa-paper-plane"></i>
                            </button>
                            <button type="button" class="btn btn-sm btn-danger" style="padding:3px 8px;" onclick="window.companionRemoveExtDest('${esc(name)}')" title="Remove destination">
                                <i class="fas fa-trash"></i>
                            </button>
                        </div>
                    </div>`;
                }).join('');
            }
        }

        // Contacts dropdown
        const cSel = document.getElementById('cmp-ext-contact-pick');
        if (cSel) {
            const cur = cSel.value;
            const contacts = _extOpts.contacts || [];
            cSel.innerHTML = `<option value="">${contacts.length ? 'Select Contact from Address Book...' : (_optsLoaded ? 'No contacts found in Address Book' : 'Loading contacts...')}</option>` +
                contacts.map((c) => {
                    const icon = c.is_emergency ? '🆘 ' : (c.is_favorite ? '⭐ ' : '');
                    const tags = _formatContactChannelTags(c.channels);
                    const disabled = c.has_reachable ? '' : ' style="color:#94a3b8;"';
                    return `<option value="${esc(c.id)}"${disabled}>${esc(icon + c.name + tags)}</option>`;
                }).join('');
            if (cur) cSel.value = cur;
            window.companionOnExtContactChange(cSel.value);
        }

        // Template dropdown
        const tSel = document.getElementById('cmp-ext-default-tpl');
        if (tSel) {
            const tpls = _extOpts.templates || [];
            tSel.innerHTML = '<option value="">None (plain message)</option>' +
                tpls.map((t) => `<option value="${esc(t.id)}">${esc(t.name)} (${esc(t.channel)})</option>`).join('');
            tSel.value = _extState.default_template_id || '';
        }
        const tHint = document.getElementById('cmp-ext-tpl-hint');
        if (tHint && _optsLoaded) {
            tHint.textContent = _extOpts.templates_installed
                ? `${(_extOpts.templates || []).length} template(s) available from Templates library.`
                : 'Optional Templates library not installed — messages will be sent as clean plain text.';
        }

        // Mail accounts picker
        const mWrap = document.getElementById('cmp-ext-mail-accounts');
        if (mWrap) {
            const accounts = _extOpts.mail_accounts || [];
            if (!_extOpts.mail_installed && !accounts.length) {
                mWrap.innerHTML = '<span style="color:var(--muted); font-size:0.78rem;">Mail plugin not installed — install it from Package Manager to enable email sending.</span>';
            } else if (!accounts.length) {
                mWrap.innerHTML = '<span style="color:var(--muted); font-size:0.78rem;">Uses Mail plugin default account.</span>';
            } else {
                const selected = new Set(_extState.default_mail_accounts || []);
                mWrap.innerHTML = accounts.map((a) => `
                    <label style="display:inline-flex; align-items:center; gap:5px; font-size:0.78rem; padding:3px 8px; border:1px solid var(--border); border-radius:6px; cursor:pointer;">
                        <input type="checkbox" ${selected.has(a.id) ? 'checked' : ''} onchange="window.companionToggleExtMailAccount('${esc(a.id)}', this.checked)">
                        <span>${esc(a.name || a.email || a.id)}</span>
                    </label>
                `).join('');
            }
        }

        // Test target selector
        const testSel = document.getElementById('cmp-ext-test-target');
        if (testSel) {
            const prev = testSel.value;
            testSel.innerHTML = '<option value="">All Default Destinations</option>' +
                destEntries.map(([name]) => `<option value="${esc(name)}">${esc(name)}</option>`).join('');
            if (prev && _extState.destinations[prev]) testSel.value = prev;
        }

        _renderActiveRulesTable();
    }

    function _syncAndSave() {
        const enCb = document.getElementById('cmp-ext-enabled');
        const afkCb = document.getElementById('cmp-ext-only-afk');
        const critCb = document.getElementById('cmp-ext-allow-crit');
        const tSel = document.getElementById('cmp-ext-default-tpl');
        if (enCb) _extState.enabled = Boolean(enCb.checked);
        if (afkCb) _extState.only_when_afk = Boolean(afkCb.checked);
        if (critCb) _extState.allow_critical_even_when_present = Boolean(critCb.checked);
        if (tSel) _extState.default_template_id = String(tSel.value || '');
        if (typeof window.companionSaveConfig === 'function') window.companionSaveConfig();
    }

    window.companionExtToggleChanged = _syncAndSave;

    window.companionOnExtKindChange = function (kind) {
        const valInput = document.getElementById('cmp-ext-new-value');
        const contactWrap = document.getElementById('cmp-ext-contact-wrap');
        const preview = document.getElementById('cmp-ext-contact-preview');
        if (kind === 'CONTACT') {
            if (valInput) valInput.style.display = 'none';
            if (contactWrap) contactWrap.style.display = 'flex';
            window.companionOnExtContactChange(document.getElementById('cmp-ext-contact-pick')?.value || '');
        } else {
            if (valInput) {
                valInput.style.display = 'block';
                valInput.placeholder = kind === 'MAIL'
                    ? 'user@example.com'
                    : (kind === 'MESSENGER_TG' ? '@username or chat_id' : '+393331234567 or group name');
            }
            if (contactWrap) contactWrap.style.display = 'none';
            if (preview) preview.textContent = '';
        }
    };

    window.companionOnExtContactChange = function (contactId) {
        const preview = document.getElementById('cmp-ext-contact-preview');
        const kind = document.getElementById('cmp-ext-new-kind')?.value || 'CONTACT';
        if (!preview || kind !== 'CONTACT') return;
        if (!contactId) {
            preview.textContent = '';
            return;
        }
        const c = (_extOpts.contacts || []).find((x) => x.id === contactId);
        preview.textContent = c ? _formatContactChannelsSummary(c.channels) : '';
    };

    window.companionAddExtDest = function () {
        const nameEl = document.getElementById('cmp-ext-new-name');
        const kindEl = document.getElementById('cmp-ext-new-kind');
        const valEl = document.getElementById('cmp-ext-new-value');
        const contactEl = document.getElementById('cmp-ext-contact-pick');
        const contactChEl = document.getElementById('cmp-ext-contact-channel');
        const kind = kindEl?.value || 'CONTACT';
        let rawName = (nameEl?.value || '').trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '_');
        let uri = '';

        if (kind === 'CONTACT') {
            const cid = (contactEl?.value || '').trim();
            if (!cid) { NS.showStatus('Select a contact from Address Book first.', true); return; }
            const ch = (contactChEl?.value || 'auto').trim().toLowerCase();
            uri = ch && ch !== 'auto' ? `CONTACT:${cid}:${ch}` : `CONTACT:${cid}`;
            if (!rawName) {
                const c = (_extOpts.contacts || []).find((x) => x.id === cid);
                if (c) rawName = c.name.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '') + (ch !== 'auto' ? `_${ch}` : '');
            }
        } else {
            const val = (valEl?.value || '').trim();
            if (!val) { NS.showStatus('Enter a destination address.', true); return; }
            if (kind === 'MAIL') uri = `MAIL:${val}`;
            else if (kind === 'MESSENGER_TG') uri = `MESSENGER:Telegram:${val}`;
            else if (kind === 'MESSENGER_WA') uri = `MESSENGER:WhatsApp:${val}`;
        }

        const key = rawName || `dest_${Object.keys(_extState.destinations || {}).length + 1}`;
        _extState.destinations[key] = uri;
        if (!_extState.default_destinations.includes(key)) _extState.default_destinations.push(key);
        if (nameEl) nameEl.value = '';
        if (valEl) valEl.value = '';
        renderExternalUi();
        _syncAndSave();
    };

    window.companionRemoveExtDest = function (name) {
        delete _extState.destinations[name];
        _extState.default_destinations = (_extState.default_destinations || []).filter((x) => x !== name);
        renderExternalUi();
        _syncAndSave();
    };

    window.companionToggleDefaultExtDest = function (name, checked) {
        const set = new Set(_extState.default_destinations || []);
        if (checked) set.add(name);
        else set.delete(name);
        _extState.default_destinations = Array.from(set);
        _syncAndSave();
    };

    window.companionToggleExtMailAccount = function (accId, checked) {
        const set = new Set(_extState.default_mail_accounts || []);
        if (checked) set.add(accId);
        else set.delete(accId);
        _extState.default_mail_accounts = Array.from(set);
        _syncAndSave();
    };

    window.companionTestExternalNotif = async function (singleDestName) {
        const resEl = document.getElementById('cmp-ext-test-result');
        const subj = document.getElementById('cmp-ext-test-subject')?.value || 'Hecos Proactive Companion Test';
        const msg = document.getElementById('cmp-ext-test-message')?.value || 'External notifications are properly connected!';
        const picked = singleDestName || document.getElementById('cmp-ext-test-target')?.value || '';
        const body = {
            subject: subj,
            message: msg,
            template_id: _extState.default_template_id || '',
        };
        if (picked) body.destinations = [picked];

        try {
            if (resEl) { resEl.style.color = 'var(--muted)'; resEl.textContent = 'Sending...'; }
            NS.showStatus('Sending external test notification...', false);
            const res = await fetch('/api/ext/companion/external/test', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body),
            });
            const data = await res.json();
            const details = (data.targets || []).map((t) => `${t.ok ? '✅' : '⚠️'} ${t.uri}${t.error ? ' (' + t.error + ')' : ''}`).join(' · ');
            if (res.ok && data.sent > 0) {
                const txt = `Sent ${data.sent} alert(s)${data.failed ? `, ${data.failed} failed` : ''}${details ? ' — ' + details : ''}`;
                if (resEl) { resEl.style.color = '#34d399'; resEl.textContent = txt; }
                NS.showStatus(`✓ Sent ${data.sent} external test alert(s).`, false);
            } else {
                const reason = details || data.skipped_reason || data.error || `failed=${data.failed || 0}`;
                if (resEl) { resEl.style.color = '#f87171'; resEl.textContent = `Not delivered: ${reason}`; }
                NS.showStatus(`External test warning: ${reason}`, true);
            }
        } catch (err) {
            if (resEl) { resEl.style.color = '#f87171'; resEl.textContent = String(err); }
            NS.showStatus('External test error: ' + err, true);
        }
    };
})();
