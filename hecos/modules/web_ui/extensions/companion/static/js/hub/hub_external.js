/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_external.js
 * Dedicated External Notifications (`notifications_ext`) tab controller.
 * Coordinates state, readiness pills, Templates & Mail senders, active-rules
 * summary, and per-target test dispatch.
 * Helpers live in hub_external_helpers.js; Destinations CRUD in hub_external_destinations.js.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    function esc(x) { return (NS.ExternalHelpers ? NS.ExternalHelpers.esc : String)(x); }

    let _extState = {
        enabled: true,
        only_when_afk: false,
        allow_critical_even_when_present: true,
        destinations: {},
        default_destinations: [],
        default_mail_accounts: [],
        default_telegram_bot: '',
        destination_senders: {},
        default_template_id: '',
        event_templates: {},
        anti_spam: {
            enabled: true,
            min_severity_for_external: 'info',
            max_per_hour: 20,
            max_per_day: 80,
            min_interval_per_event_sec: 300,
            dedup_window_sec: 600,
            circuit_breaker_threshold: 3,
            circuit_breaker_cooldown_min: 60,
            allow_critical_bypass_hourly: true,
        },
    };
    let _extOpts = {
        mail_installed: false,
        messenger_installed: false,
        contacts_installed: false,
        templates_installed: false,
        mail_accounts: [],
        telegram_bots: [],
        contacts: [],
        templates: [],
        offline_queue_size: 0,
    };
    let _optsLoaded = false;
    let _optsLoading = false;

    NS.getExternalConfig = function () {
        return {
            ..._extState,
            destinations: { ...(_extState.destinations || {}) },
            default_destinations: [...(_extState.default_destinations || [])],
            default_mail_accounts: [...(_extState.default_mail_accounts || [])],
            destination_senders: { ...(_extState.destination_senders || {}) },
            event_templates: { ...(_extState.event_templates || {}) },
            anti_spam: NS.ExternalAntiSpam ? NS.ExternalAntiSpam.normalize(_extState.anti_spam) : { ...(_extState.anti_spam || {}) },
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
                default_telegram_bot: String(extCfg.default_telegram_bot || ''),
                destination_senders: { ...(extCfg.destination_senders || {}) },
                default_template_id: String(extCfg.default_template_id || ''),
                event_templates: { ...(extCfg.event_templates || {}) },
                anti_spam: NS.ExternalAntiSpam ? NS.ExternalAntiSpam.normalize(extCfg.anti_spam) : { ...(extCfg.anti_spam || {}) },
            };
        }
        renderExternalUi();
        if (!_optsLoaded && !_optsLoading) {
            NS.refreshExternalOptions();
        }
        if (NS.ExternalAntiSpam) NS.ExternalAntiSpam.refreshStatus();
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
        NS.refreshExternalOverview();
    };

    NS.refreshExternalOverview = async function () {
        const bodyEl = document.getElementById('cmp-ext-overview-body');
        if (!bodyEl) return;
        try {
            const res = await fetch('/api/ext/companion/external/overview');
            const d = await res.json();
            if (!res.ok || !d.ok) {
                bodyEl.textContent = d.error || 'Could not load overview.';
                return;
            }
            const pill = (txt, cls) => `<span class="cmp-ext-tag ${cls || ''}">${esc(txt)}</span>`;
            const pillGroup = (arr) => `<div class="cmp-ov-pill-group">${arr.join('')}</div>`;
            const senderRows = [];
            (d.mail_accounts || []).forEach((m) => {
                const flags = [];
                if (m.is_default_external) flags.push(pill('External Default', 'is-default'));
                if (m.is_active_mail) flags.push(pill('Mail Active', 'is-mail'));
                senderRows.push(`<tr><td>${pill('Mail', 'is-mail')}</td><td><strong>${esc(m.name)}</strong></td><td><code>${esc(m.email || '-')}</code></td><td>${pillGroup(flags.length ? flags : [pill('Ready', '')])}</td></tr>`);
            });
            if (!(d.mail_accounts || []).length) senderRows.push(`<tr><td>${pill('Mail', 'is-mail')}</td><td colspan="3" style="color:var(--muted);">No SMTP accounts configured</td></tr>`);
            (d.telegram_bots || []).forEach((b) => {
                const flags = [pill(b.enabled ? 'Enabled' : 'Disabled', b.enabled ? 'is-telegram' : 'is-warn')];
                if (b.is_primary) flags.push(pill('Primary', ''));
                if (b.is_default_external) flags.push(pill('External Default', 'is-default'));
                senderRows.push(`<tr><td>${pill('Telegram', 'is-telegram')}</td><td><strong>${esc(b.name)}</strong></td><td><code>${esc(b.default_chat_id || '-')}</code></td><td>${pillGroup(flags)}</td></tr>`);
            });
            const wa = d.whatsapp || {};
            senderRows.push(`<tr><td>${pill('WhatsApp', 'is-whatsapp')}</td><td><strong>WhatsApp</strong></td><td><code>${esc(wa.default_recipient || '-')}</code></td><td>${pillGroup([pill(wa.enabled ? 'Enabled' : 'Disabled', wa.enabled ? 'is-whatsapp' : 'is-warn')])}</td></tr>`);

            const destRows = (d.destinations || []).map((x) => {
                const ov = x.sender_override || {};
                const ovParts = [];
                if (ov.telegram_bot) ovParts.push(pill(`TG: ${ov.telegram_bot}`, 'is-telegram'));
                if (Array.isArray(ov.mail_accounts) && ov.mail_accounts.length) ovParts.push(pill(`Mail: ${ov.mail_accounts.join(', ')}`, 'is-mail'));
                const resTxt = (x.resolved_uris || []).map((u) => `<code>${esc(u)}</code>`).join(', ') || '<span style="color:#f59e0b;">unresolved</span>';
                return `<tr><td><code>${esc(x.alias)}</code></td><td>${esc(x.label || x.uri)}</td><td>${resTxt}</td><td>${x.is_default ? pill('Default', 'is-default') : '<span style="color:var(--muted);">—</span>'}</td><td>${ovParts.length ? pillGroup(ovParts) : '<span style="color:var(--muted);">Default</span>'}</td></tr>`;
            });
            const cs = d.contacts_summary || {};
            const ts = d.templates_summary || {};
            bodyEl.innerHTML = `
                <div class="cmp-ov-section-title">Senders</div>
                <div class="cmp-ov-table-wrap"><table class="cmp-ov-table"><thead><tr><th>Channel</th><th>Account / Bot</th><th>Address / Chat ID</th><th>Status</th></tr></thead><tbody>${senderRows.join('')}</tbody></table></div>
                <div class="cmp-ov-section-title">External Destinations</div>
                <div class="cmp-ov-table-wrap"><table class="cmp-ov-table"><thead><tr><th>Alias</th><th>Target</th><th>Resolved</th><th>Default</th><th>Sender Override</th></tr></thead><tbody>${destRows.join('') || '<tr><td colspan="5" style="color:var(--muted); text-align:center;">No destinations configured.</td></tr>'}</tbody></table></div>
                <div class="cmp-ov-footer">
                    <span>Contacts: <strong>${esc(cs.reachable ?? 0)}/${esc(cs.total ?? 0)}</strong> reachable (Email: ${esc(cs.with_email ?? 0)}, TG: ${esc(cs.with_telegram ?? 0)}, WA: ${esc(cs.with_whatsapp ?? 0)}, Phone: ${esc(cs.with_phone ?? 0)})</span>
                    <span>•</span>
                    <span>Templates: <strong>${esc(ts.total ?? 0)}</strong> (Default: <code>${esc(ts.default_template_name || 'None')}</code>)</span>
                    <span>•</span>
                    <span>Chat / CLI: <code>/messaging</code></span>
                </div>`;
        } catch (err) {
            bodyEl.textContent = String(err);
        }
    };

    function _renderCapabilityBadges() {
        const badgeWrap = document.getElementById('cmp-ext-caps-badges');
        if (!badgeWrap || !_optsLoaded) return;
        const pill = (lbl, ok, extra) =>
            `<span class="cmp-meta-pill ${ok ? '' : 'is-warn'}" style="font-size:0.72rem;" title="${esc(extra || '')}"><i class="fas ${ok ? 'fa-check-circle' : 'fa-circle-xmark'}"></i> ${esc(lbl)}</span>`;
        const qSize = Number(_extOpts.offline_queue_size || 0);
        const mailAccCount = (_extOpts.mail_accounts || []).length;
        const mailPill = !_extOpts.mail_installed
            ? pill('Mail', false, 'Install Mail HPM plugin for email delivery')
            : (mailAccCount > 0
                ? pill(`Mail (${mailAccCount})`, true, `${mailAccCount} Mail account(s) configured`)
                : `<span class="cmp-meta-pill is-warn" style="font-size:0.72rem;" title="Mail plugin is installed, but no SMTP account is configured yet. Click Open Mail to add one."><i class="fas fa-triangle-exclamation"></i> Mail (0 accounts)</span>`);
        badgeWrap.innerHTML = [
            mailPill,
            pill('Messenger', _extOpts.messenger_installed, _extOpts.messenger_installed ? 'Messenger plugin installed' : 'Install Messenger HPM plugin for Telegram/WhatsApp'),
            pill(`Contacts (${(_extOpts.contacts || []).length})`, _extOpts.contacts_installed, 'Address Book bridge'),
            pill(`Templates (${(_extOpts.templates || []).length})`, _extOpts.templates_installed, _extOpts.templates_installed ? 'Notification templates ready (email/telegram/whatsapp)' : 'Optional Templates library not installed'),
            qSize > 0 ? `<span class="cmp-meta-pill is-warn" style="font-size:0.72rem;"><i class="fas fa-clock"></i> Queue: ${qSize}</span>` : '',
        ].join(' ');
    }

    function _renderTemplatesAndMail() {
        const tgSel = document.getElementById('cmp-ext-default-tg-bot');
        if (tgSel) {
            const bots = _extOpts.telegram_bots || [];
            tgSel.innerHTML = '<option value="">Auto / Primary Bot (Messenger default)</option>' +
                bots.map((b) => `<option value="${esc(b.name)}">${esc(b.name)}${b.is_primary ? ' (primary)' : ''}${b.enabled ? '' : ' (disabled)'}</option>`).join('');
            tgSel.value = _extState.default_telegram_bot || '';
        }
        const tgHint = document.getElementById('cmp-ext-tg-hint');
        if (tgHint && _optsLoaded) {
            const n = (_extOpts.telegram_bots || []).length;
            tgHint.textContent = n > 0
                ? `${n} Telegram bot(s) found in Messenger. Override per destination above if needed.`
                : 'No Telegram bots configured in Messenger yet.';
        }

        const tSel = document.getElementById('cmp-ext-default-tpl');
        if (tSel) {
            const groups = {};
            (_extOpts.templates || []).forEach((t) => {
                const k = String(t.channel || 'all').toUpperCase();
                (groups[k] = groups[k] || []).push(t);
            });
            tSel.innerHTML = '<option value="">None (plain message)</option>' +
                Object.entries(groups)
                    .sort((a, b) => a[0].localeCompare(b[0]))
                    .map(([grp, items]) => `<optgroup label="${esc(grp)}">${items.map((t) => `<option value="${esc(t.id)}">${esc(t.name)}</option>`).join('')}</optgroup>`)
                    .join('');
            tSel.value = _extState.default_template_id || '';
        }
        const tHint = document.getElementById('cmp-ext-tpl-hint');
        if (tHint && _optsLoaded) {
            tHint.textContent = _extOpts.templates_installed
                ? `${(_extOpts.templates || []).length} notification template(s) ready (document/print layouts filtered out; templates apply only to matching channel).`
                : 'Optional Templates library not installed — messages will be sent as clean plain text.';
        }

        const mWrap = document.getElementById('cmp-ext-mail-accounts');
        if (!mWrap) return;
        const accounts = _extOpts.mail_accounts || [];
        if (!_extOpts.mail_installed && !accounts.length) {
            mWrap.innerHTML = '<span style="color:var(--muted); font-size:0.78rem;">Mail plugin not installed — install it from Package Manager to enable email sending.</span>';
        } else if (!accounts.length) {
            mWrap.innerHTML = '<span style="color:#f59e0b; font-size:0.78rem;"><i class="fas fa-triangle-exclamation"></i> Mail is installed, but no account is configured yet. Click <strong>Open Mail</strong> above to add SMTP credentials.</span>';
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
        if (!document.getElementById('cmp-ext-notif-section')) return;

        const enCb = document.getElementById('cmp-ext-enabled');
        const afkCb = document.getElementById('cmp-ext-only-afk');
        const critCb = document.getElementById('cmp-ext-allow-crit');
        if (enCb) enCb.checked = Boolean(_extState.enabled);
        if (afkCb) afkCb.checked = Boolean(_extState.only_when_afk);
        if (critCb) critCb.checked = Boolean(_extState.allow_critical_even_when_present);
        if (NS.ExternalAntiSpam) NS.ExternalAntiSpam.renderToDom(_extState.anti_spam);

        _renderCapabilityBadges();
        if (NS.ExternalDestinations) {
            NS.ExternalDestinations.renderDestinationsList(_extState, _extOpts, _optsLoaded);
            NS.ExternalDestinations.renderContactsPicker(_extOpts, _optsLoaded);
            if (NS.ExternalDestinations.renderSenderOverrideDropdowns) {
                NS.ExternalDestinations.renderSenderOverrideDropdowns(_extOpts);
            }
        }
        _renderTemplatesAndMail();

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
        const tgSel = document.getElementById('cmp-ext-default-tg-bot');
        if (enCb) _extState.enabled = Boolean(enCb.checked);
        if (afkCb) _extState.only_when_afk = Boolean(afkCb.checked);
        if (critCb) _extState.allow_critical_even_when_present = Boolean(critCb.checked);
        if (tSel) _extState.default_template_id = String(tSel.value || '');
        if (tgSel) _extState.default_telegram_bot = String(tgSel.value || '');
        if (NS.ExternalAntiSpam) _extState.anti_spam = NS.ExternalAntiSpam.readFromDom(_extState.anti_spam);
        if (typeof window.companionSaveConfig === 'function') window.companionSaveConfig();
        setTimeout(() => {
            if (NS.refreshExternalOverview) NS.refreshExternalOverview();
            if (NS.ExternalAntiSpam) NS.ExternalAntiSpam.refreshStatus();
        }, 350);
    }

    NS.ExternalState = {
        getState: () => _extState,
        getOptions: () => _extOpts,
        save: _syncAndSave,
        renderAndSave: () => { renderExternalUi(); _syncAndSave(); },
    };

    window.companionSwitchExtSubtab = function (pane) {
        const valid = new Set(['overview', 'destinations', 'rules', 'antispam', 'test']);
        const target = valid.has(pane) ? pane : 'overview';
        document.querySelectorAll('.cmp-ext-subtab-btn[data-ext-tab]').forEach((btn) => {
            const on = btn.dataset.extTab === target;
            btn.classList.toggle('is-active', on);
            btn.setAttribute('aria-selected', on ? 'true' : 'false');
        });
        document.querySelectorAll('.cmp-ext-subpane[data-ext-pane]').forEach((el) => {
            el.classList.toggle('is-active', el.dataset.extPane === target);
        });
        try { sessionStorage.setItem('cmp_ext_subtab', target); } catch (_) {}
        if (target === 'overview' && NS.refreshExternalOverview) {
            NS.refreshExternalOverview();
        } else if (target === 'antispam' && NS.ExternalAntiSpam) {
            NS.ExternalAntiSpam.refreshStatus();
        }
    };

    try {
        const _savedSub = sessionStorage.getItem('cmp_ext_subtab');
        if (_savedSub && document.querySelector('.cmp-ext-subtab-btn[data-ext-tab]')) {
            window.companionSwitchExtSubtab(_savedSub);
        }
    } catch (_) {}

    window.companionExtToggleChanged = _syncAndSave;

    window.companionToggleExtMailAccount = function (accId, checked) {
        const set = new Set(_extState.default_mail_accounts || []);
        if (checked) set.add(accId);
        else set.delete(accId);
        _extState.default_mail_accounts = Array.from(set);
        _syncAndSave();
    };

    window.companionTestExternalNotif = async function (singleDestName) {
        const resEl = document.getElementById('cmp-ext-test-result');
        const body = {
            subject: document.getElementById('cmp-ext-test-subject')?.value || 'Hecos Proactive Companion Test',
            message: document.getElementById('cmp-ext-test-message')?.value || 'External notifications are properly connected!',
            template_id: _extState.default_template_id || '',
        };
        const picked = singleDestName || document.getElementById('cmp-ext-test-target')?.value || '';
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
            const details = (data.targets || []).map((t) => `${t.ok ? '✅' : '⚠️'} ${t.uri}${t.sender && t.sender !== 'default' ? ' via ' + t.sender : ''}${t.error ? ' (' + t.error + ')' : ''}`).join(' · ');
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
