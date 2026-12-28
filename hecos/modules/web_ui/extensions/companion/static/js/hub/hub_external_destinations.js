/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_external_destinations.js
 * Named Destinations cards, segmented destination type picker, per-destination
 * Sender override (Telegram Bot / Mail Account), Edit & Move Up/Down handlers.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    function H() { return NS.ExternalHelpers; }
    function esc(x) { return H().esc(x); }

    function _formatSenderBadge(name, extState, extOpts) {
        const ov = (extState.destination_senders || {})[name] || {};
        const parts = [];
        if (ov.telegram_bot) {
            parts.push(`<span class="cmp-ext-tag is-telegram" title="Telegram sender bot override"><i class="fas fa-robot"></i> from ${esc(ov.telegram_bot)}</span>`);
        }
        if (Array.isArray(ov.mail_accounts) && ov.mail_accounts.length) {
            const labels = ov.mail_accounts.map((id) => {
                const m = (extOpts.mail_accounts || []).find((a) => a.id === id);
                return m ? (m.name || m.email || id) : id;
            });
            parts.push(`<span class="cmp-ext-tag is-mail" title="Mail sender account override"><i class="fas fa-at"></i> from ${esc(labels.join(', '))}</span>`);
        }
        return parts.join('');
    }

    function renderSenderOverrideDropdowns(extOpts) {
        const tgSel = document.getElementById('cmp-ext-dest-tg-bot');
        if (tgSel) {
            const prev = tgSel.value;
            const bots = extOpts.telegram_bots || [];
            tgSel.innerHTML = '<option value="">Use Default Telegram Bot</option>' +
                bots.map((b) => `<option value="${esc(b.name)}">${esc(b.name)}${b.is_primary ? ' (primary)' : ''}${b.enabled ? '' : ' (disabled)'}</option>`).join('');
            tgSel.value = prev;
        }
        const mSel = document.getElementById('cmp-ext-dest-mail-acc');
        if (mSel) {
            const prev = mSel.value;
            const accs = extOpts.mail_accounts || [];
            mSel.innerHTML = '<option value="">Use Default Mail Account(s)</option>' +
                accs.map((a) => `<option value="${esc(a.id)}">${esc(a.name || a.email || a.id)}${a.email ? ' (' + esc(a.email) + ')' : ''}</option>`).join('');
            mSel.value = prev;
        }
    }

    function renderDestinationsList(extState, extOpts, optsLoaded) {
        const destList = document.getElementById('cmp-ext-dest-list');
        if (!destList) return;
        const entries = Object.entries(extState.destinations || {});
        if (!entries.length) {
            destList.innerHTML = '<div class="cmp-ext-empty"><i class="fas fa-inbox" style="margin-right:6px;"></i>No external destinations configured yet. Use <strong>Add Destination</strong> below to link a Contact, Email, Telegram, or WhatsApp target.</div>';
            return;
        }
        const defs = new Set(extState.default_destinations || []);
        destList.innerHTML = entries.map(([name, uri], idx) => {
            const isDef = defs.has(name);
            const info = H().describeDestinationUri(uri, extOpts.contacts, optsLoaded);
            const avatarHtml = info.photoUrl
                ? `<img class="cmp-ext-avatar" src="${esc(info.photoUrl)}" alt="${esc(info.label)}" onerror="this.style.display='none'; if(this.nextElementSibling) this.nextElementSibling.style.display='inline-flex';"><span class="cmp-ext-icon-badge ${esc(info.kindClass)}" style="display:none;"><i class="${esc(info.icon)}"></i></span>`
                : `<span class="cmp-ext-icon-badge ${esc(info.kindClass)}"><i class="${esc(info.icon)}"></i></span>`;
            const defaultBadge = isDef ? '<span class="cmp-ext-tag is-default"><i class="fas fa-check"></i> Default</span>' : '';
            const warnBadge = info.warn ? '<span class="cmp-ext-tag is-warn"><i class="fas fa-triangle-exclamation"></i> Check target</span>' : '';
            const senderBadges = _formatSenderBadge(name, extState, extOpts);
            const upDisabled = idx === 0 ? 'disabled' : '';
            const dnDisabled = idx === entries.length - 1 ? 'disabled' : '';
            return `
            <div class="cmp-ext-dest-row ${isDef ? 'is-default' : ''}">
                <label class="cmp-ext-dest-check" title="Include in default targets when External is enabled">
                    <input type="checkbox" ${isDef ? 'checked' : ''} onchange="window.companionToggleDefaultExtDest('${esc(name)}', this.checked)">
                </label>
                ${avatarHtml}
                <div class="cmp-ext-dest-info">
                    <div class="cmp-ext-dest-title">
                        <span class="cmp-ext-dest-alias">${esc(name)}</span>
                        <span class="cmp-ext-tag ${esc(info.kindClass)}">${esc(info.tagLabel)}</span>
                        ${defaultBadge}
                        ${senderBadges}
                        ${warnBadge}
                    </div>
                    <div class="cmp-ext-dest-sub">
                        <strong style="color:#e2e8f0; font-weight:600;">${esc(info.label)}</strong>
                        <span style="opacity:0.45;">•</span>
                        <span>${esc(info.detail)}</span>
                    </div>
                </div>
                <div class="cmp-ext-dest-actions">
                    <button type="button" class="btn btn-sm btn-secondary" style="padding:5px 7px;" ${upDisabled} onclick="window.companionMoveExtDest('${esc(name)}', -1)" title="Move up">
                        <i class="fas fa-arrow-up"></i>
                    </button>
                    <button type="button" class="btn btn-sm btn-secondary" style="padding:5px 7px;" ${dnDisabled} onclick="window.companionMoveExtDest('${esc(name)}', 1)" title="Move down">
                        <i class="fas fa-arrow-down"></i>
                    </button>
                    <button type="button" class="btn btn-sm btn-secondary" style="padding:5px 8px;" onclick="window.companionEditExtDest('${esc(name)}')" title="Edit destination or sender">
                        <i class="fas fa-pen"></i>
                    </button>
                    <button type="button" class="btn btn-sm btn-secondary" style="padding:5px 9px;" onclick="window.companionTestExternalNotif('${esc(name)}')" title="Send test alert to ${esc(name)}">
                        <i class="fas fa-paper-plane"></i>
                    </button>
                    <button type="button" class="btn btn-sm btn-danger" style="padding:5px 9px;" onclick="window.companionRemoveExtDest('${esc(name)}')" title="Remove destination">
                        <i class="fas fa-trash"></i>
                    </button>
                </div>
            </div>`;
        }).join('');
    }

    function renderContactsPicker(extOpts, optsLoaded) {
        const cSel = document.getElementById('cmp-ext-contact-pick');
        if (!cSel) return;
        const cur = cSel.value;
        const contacts = extOpts.contacts || [];
        cSel.innerHTML = `<option value="">${contacts.length ? 'Select Contact...' : (optsLoaded ? 'No contacts in Address Book' : 'Loading contacts...')}</option>` +
            contacts.map((c) => {
                const icon = c.is_emergency ? '🆘 ' : (c.is_favorite ? '⭐ ' : '');
                const tags = H().formatContactChannelTags(c.channels);
                const styleAttr = c.has_reachable ? '' : ' style="color:#94a3b8;"';
                return `<option value="${esc(c.id)}"${styleAttr}>${esc(icon + c.name + tags)}</option>`;
            }).join('');
        if (cur) cSel.value = cur;
        window.companionOnExtContactChange(cSel.value);
    }

    window.companionOnExtKindChange = function (kind) {
        const normKind = String(kind || 'CONTACT').toUpperCase();
        const hiddenKind = document.getElementById('cmp-ext-new-kind');
        if (hiddenKind) hiddenKind.value = normKind;
        document.querySelectorAll('.cmp-ext-kind-btn[data-ext-kind]').forEach((btn) => {
            btn.classList.toggle('is-active', btn.dataset.extKind === normKind);
        });

        const grid = document.getElementById('cmp-ext-form-grid');
        const contactField = document.getElementById('cmp-ext-contact-field');
        const channelField = document.getElementById('cmp-ext-channel-field');
        const directField = document.getElementById('cmp-ext-direct-field');
        const directLabel = document.getElementById('cmp-ext-direct-label');
        const valInput = document.getElementById('cmp-ext-new-value');
        const preview = document.getElementById('cmp-ext-contact-preview');
        const tgWrap = document.getElementById('cmp-ext-dest-tg-sender-wrap');
        const mailWrap = document.getElementById('cmp-ext-dest-mail-sender-wrap');

        if (tgWrap) tgWrap.style.display = (normKind === 'CONTACT' || normKind === 'MESSENGER_TG') ? 'flex' : 'none';
        if (mailWrap) mailWrap.style.display = (normKind === 'CONTACT' || normKind === 'MAIL') ? 'flex' : 'none';

        if (normKind === 'CONTACT') {
            if (grid) grid.classList.remove('is-direct');
            if (contactField) contactField.style.display = 'flex';
            if (channelField) channelField.style.display = 'flex';
            if (directField) directField.style.display = 'none';
            window.companionOnExtContactChange(document.getElementById('cmp-ext-contact-pick')?.value || '');
        } else {
            if (grid) grid.classList.add('is-direct');
            if (contactField) contactField.style.display = 'none';
            if (channelField) channelField.style.display = 'none';
            if (directField) directField.style.display = 'flex';
            if (directLabel) {
                directLabel.textContent = normKind === 'MAIL'
                    ? 'Email Address'
                    : (normKind === 'MESSENGER_TG' ? 'Telegram @username or Chat ID' : 'WhatsApp Phone or Group Name');
            }
            if (valInput) {
                valInput.placeholder = normKind === 'MAIL'
                    ? 'user@example.com'
                    : (normKind === 'MESSENGER_TG' ? '@username or 1292135505' : '+393331234567 or group name');
            }
            if (preview) { preview.style.display = 'none'; preview.innerHTML = ''; }
        }
    };

    window.companionOnExtContactChange = function (contactId) {
        const preview = document.getElementById('cmp-ext-contact-preview');
        const kind = (document.getElementById('cmp-ext-new-kind')?.value || 'CONTACT').toUpperCase();
        if (!preview || kind !== 'CONTACT') return;
        if (!contactId) { preview.style.display = 'none'; preview.innerHTML = ''; return; }
        const opts = NS.ExternalState ? NS.ExternalState.getOptions() : { contacts: [] };
        const c = (opts.contacts || []).find((x) => x.id === contactId);
        if (!c) { preview.style.display = 'none'; return; }
        const selCh = document.getElementById('cmp-ext-contact-channel')?.value || 'auto';
        preview.innerHTML = `<span style="font-weight:600; color:#cbd5e1; margin-right:2px;"><i class="fas fa-link"></i> Available channels for ${esc(c.name)}:</span>` +
            H().formatContactChannelsBadgesHtml(c.channels, selCh);
        preview.style.display = 'flex';
    };

    function _resetForm() {
        const editAlias = document.getElementById('cmp-ext-edit-alias');
        const nameEl = document.getElementById('cmp-ext-new-name');
        const valEl = document.getElementById('cmp-ext-new-value');
        const tgSel = document.getElementById('cmp-ext-dest-tg-bot');
        const mSel = document.getElementById('cmp-ext-dest-mail-acc');
        const titleEl = document.getElementById('cmp-ext-form-title');
        const saveBtn = document.getElementById('cmp-ext-save-btn');
        const cancelBtn = document.getElementById('cmp-ext-cancel-edit-btn');
        if (editAlias) editAlias.value = '';
        if (nameEl) nameEl.value = '';
        if (valEl) valEl.value = '';
        if (tgSel) tgSel.value = '';
        if (mSel) mSel.value = '';
        if (titleEl) titleEl.innerHTML = '<i class="fas fa-plus-circle" style="color:#38bdf8;"></i> Add Destination';
        if (saveBtn) saveBtn.innerHTML = '<i class="fas fa-plus"></i> Add';
        if (cancelBtn) cancelBtn.style.display = 'none';
    }

    window.companionCancelEditExtDest = _resetForm;

    window.companionEditExtDest = function (alias) {
        if (!NS.ExternalState) return;
        const st = NS.ExternalState.getState();
        const uri = (st.destinations || {})[alias];
        if (!uri) return;
        const ov = (st.destination_senders || {})[alias] || {};

        document.getElementById('cmp-ext-edit-alias').value = alias;
        document.getElementById('cmp-ext-new-name').value = alias;
        document.getElementById('cmp-ext-form-title').innerHTML = `<i class="fas fa-pen" style="color:#fbbf24;"></i> Editing: ${esc(alias)}`;
        document.getElementById('cmp-ext-save-btn').innerHTML = '<i class="fas fa-save"></i> Save';
        document.getElementById('cmp-ext-cancel-edit-btn').style.display = 'inline-flex';

        if (uri.toUpperCase().startsWith('CONTACT:')) {
            const spec = H().parseContactSpec(uri);
            window.companionOnExtKindChange('CONTACT');
            document.getElementById('cmp-ext-contact-pick').value = spec.id;
            document.getElementById('cmp-ext-contact-channel').value = spec.channel;
            window.companionOnExtContactChange(spec.id);
        } else if (uri.toUpperCase().startsWith('MAIL:')) {
            window.companionOnExtKindChange('MAIL');
            document.getElementById('cmp-ext-new-value').value = uri.slice(5);
        } else if (uri.toUpperCase().startsWith('MESSENGER:')) {
            const rest = uri.slice(10);
            const idx = rest.indexOf(':');
            const plat = idx > 0 ? rest.slice(0, idx).toLowerCase() : 'telegram';
            const addr = idx > 0 ? rest.slice(idx + 1) : rest;
            window.companionOnExtKindChange(plat.includes('whatsapp') ? 'MESSENGER_WA' : 'MESSENGER_TG');
            document.getElementById('cmp-ext-new-value').value = addr;
        }
        const tgSel = document.getElementById('cmp-ext-dest-tg-bot');
        const mSel = document.getElementById('cmp-ext-dest-mail-acc');
        if (tgSel) tgSel.value = ov.telegram_bot || '';
        if (mSel) mSel.value = (Array.isArray(ov.mail_accounts) && ov.mail_accounts[0]) || '';
        document.getElementById('cmp-ext-add-box')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    };

    window.companionAddExtDest = function () {
        if (!NS.ExternalState) return;
        const st = NS.ExternalState.getState();
        const opts = NS.ExternalState.getOptions();
        const oldAlias = (document.getElementById('cmp-ext-edit-alias')?.value || '').trim();
        const nameEl = document.getElementById('cmp-ext-new-name');
        const kind = (document.getElementById('cmp-ext-new-kind')?.value || 'CONTACT').toUpperCase();
        const valEl = document.getElementById('cmp-ext-new-value');
        const contactEl = document.getElementById('cmp-ext-contact-pick');
        const contactChEl = document.getElementById('cmp-ext-contact-channel');
        const tgBotVal = (document.getElementById('cmp-ext-dest-tg-bot')?.value || '').trim();
        const mailAccVal = (document.getElementById('cmp-ext-dest-mail-acc')?.value || '').trim();

        let rawName = (nameEl?.value || '').trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '_');
        let uri = '';
        if (kind === 'CONTACT') {
            const cid = (contactEl?.value || '').trim();
            if (!cid) { NS.showStatus('Select a contact from Address Book first.', true); return; }
            const ch = (contactChEl?.value || 'auto').trim().toLowerCase();
            uri = ch && ch !== 'auto' ? `CONTACT:${cid}:${ch}` : `CONTACT:${cid}`;
            if (!rawName) {
                const c = (opts.contacts || []).find((x) => x.id === cid);
                if (c) rawName = c.name.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '') + (ch !== 'auto' ? `_${ch}` : '');
            }
        } else {
            const val = (valEl?.value || '').trim();
            if (!val) { NS.showStatus('Enter a destination address.', true); return; }
            if (kind === 'MAIL') uri = `MAIL:${val}`;
            else if (kind === 'MESSENGER_TG') uri = `MESSENGER:Telegram:${val}`;
            else if (kind === 'MESSENGER_WA') uri = `MESSENGER:WhatsApp:${val}`;
        }

        const key = rawName || oldAlias || `dest_${Object.keys(st.destinations || {}).length + 1}`;
        st.destination_senders = st.destination_senders || {};

        if (oldAlias && oldAlias !== key) {
            const rebuilt = {};
            Object.entries(st.destinations || {}).forEach(([k, v]) => {
                rebuilt[k === oldAlias ? key : k] = k === oldAlias ? uri : v;
            });
            st.destinations = rebuilt;
            st.default_destinations = (st.default_destinations || []).map((x) => (x === oldAlias ? key : x));
            delete st.destination_senders[oldAlias];
        } else {
            st.destinations[key] = uri;
            if (!oldAlias && !st.default_destinations.includes(key)) st.default_destinations.push(key);
        }

        const senderEntry = {};
        if (tgBotVal) senderEntry.telegram_bot = tgBotVal;
        if (mailAccVal) senderEntry.mail_accounts = [mailAccVal];
        if (Object.keys(senderEntry).length) st.destination_senders[key] = senderEntry;
        else delete st.destination_senders[key];

        _resetForm();
        NS.ExternalState.renderAndSave();
        NS.showStatus(`✓ ${oldAlias ? 'Updated' : 'Added'} destination '${key}'.`, false);
    };

    window.companionMoveExtDest = function (name, delta) {
        if (!NS.ExternalState) return;
        const st = NS.ExternalState.getState();
        const entries = Object.entries(st.destinations || {});
        const idx = entries.findIndex(([k]) => k === name);
        const targetIdx = idx + delta;
        if (idx < 0 || targetIdx < 0 || targetIdx >= entries.length) return;
        const [item] = entries.splice(idx, 1);
        entries.splice(targetIdx, 0, item);
        st.destinations = Object.fromEntries(entries);
        NS.ExternalState.renderAndSave();
    };

    window.companionRemoveExtDest = function (name) {
        if (!NS.ExternalState) return;
        const st = NS.ExternalState.getState();
        delete st.destinations[name];
        if (st.destination_senders) delete st.destination_senders[name];
        st.default_destinations = (st.default_destinations || []).filter((x) => x !== name);
        if ((document.getElementById('cmp-ext-edit-alias')?.value || '') === name) _resetForm();
        NS.ExternalState.renderAndSave();
    };

    window.companionToggleDefaultExtDest = function (name, checked) {
        if (!NS.ExternalState) return;
        const st = NS.ExternalState.getState();
        const set = new Set(st.default_destinations || []);
        if (checked) set.add(name);
        else set.delete(name);
        st.default_destinations = Array.from(set);
        NS.ExternalState.save();
    };

    NS.ExternalDestinations = {
        renderDestinationsList,
        renderContactsPicker,
        renderSenderOverrideDropdowns,
    };
})();
