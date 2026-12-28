/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_external_helpers.js
 * Pure URI parsing and Contact channel formatting helpers for External Notifications.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    function esc(x) {
        return (NS.escHtml || ((v) => String(v ?? '')))(x);
    }

    function parseContactSpec(uri) {
        const parts = String(uri || '').split(':');
        if (parts.length >= 3 && ['auto', 'email', 'telegram', 'whatsapp', 'all'].includes(parts[2].toLowerCase())) {
            return { id: parts[1].trim(), channel: parts[2].trim().toLowerCase() };
        }
        return { id: (parts[1] || '').trim(), channel: 'auto' };
    }

    function formatContactChannelsBadgesHtml(ch, activeChannel) {
        if (!ch || typeof ch !== 'object') return '<span class="cmp-ext-tag is-warn"><i class="fas fa-circle-exclamation"></i> No reachable address</span>';
        const sel = String(activeChannel || 'auto').toLowerCase();
        const items = [];
        if (ch.email) items.push(`<span class="cmp-ext-tag is-mail" title="Email">${sel === 'email' ? '★ ' : ''}<i class="fas fa-envelope"></i> ${esc(ch.email)}</span>`);
        if (ch.telegram) items.push(`<span class="cmp-ext-tag is-telegram" title="Telegram">${sel === 'telegram' ? '★ ' : ''}<i class="fab fa-telegram"></i> ${esc(ch.telegram)}</span>`);
        if (ch.whatsapp) items.push(`<span class="cmp-ext-tag is-whatsapp" title="WhatsApp">${sel === 'whatsapp' ? '★ ' : ''}<i class="fab fa-whatsapp"></i> ${esc(ch.whatsapp)}</span>`);
        if (ch.phone) items.push(`<span class="cmp-ext-tag" title="Phone"><i class="fas fa-phone"></i> ${esc(ch.phone)}</span>`);
        return items.length
            ? items.join('')
            : '<span class="cmp-ext-tag is-warn"><i class="fas fa-circle-exclamation"></i> No email, phone, or Telegram saved</span>';
    }

    function formatContactChannelTags(ch) {
        if (!ch || typeof ch !== 'object') return '';
        const tags = [];
        if (ch.email) tags.push('Email');
        if (ch.telegram) tags.push('Telegram');
        if (ch.whatsapp) tags.push('WhatsApp');
        if (ch.phone) tags.push('Phone');
        return tags.length ? ` (${tags.join(', ')})` : ' (no address)';
    }

    function describeDestinationUri(uri, contacts, optsLoaded) {
        const raw = String(uri || '');
        if (raw.toUpperCase().startsWith('CONTACT:')) {
            const spec = parseContactSpec(raw);
            const contact = (contacts || []).find((c) => c.id === spec.id);
            if (!contact) {
                return {
                    kindClass: 'is-contact',
                    icon: 'fas fa-address-book',
                    tagLabel: `Contact · ${spec.channel}`,
                    label: raw,
                    detail: optsLoaded ? 'Contact not found in Address Book' : 'Loading contact...',
                    photoUrl: '',
                    warn: optsLoaded,
                };
            }
            const ch = contact.channels || {};
            let resolved = '';
            let kindClass = 'is-contact';
            let icon = 'fas fa-address-book';
            let warn = false;

            if (spec.channel === 'email') {
                resolved = ch.email || 'Missing email address';
                kindClass = 'is-mail';
                icon = 'fas fa-envelope';
                warn = !ch.email;
            } else if (spec.channel === 'telegram') {
                resolved = ch.telegram || (ch.phone ? `${ch.phone} (phone)` : 'Missing Telegram / phone');
                kindClass = 'is-telegram';
                icon = 'fab fa-telegram';
                warn = !(ch.telegram || ch.phone);
            } else if (spec.channel === 'whatsapp') {
                resolved = ch.whatsapp || (ch.phone ? `${ch.phone} (phone)` : 'Missing WhatsApp / phone');
                kindClass = 'is-whatsapp';
                icon = 'fab fa-whatsapp';
                warn = !(ch.whatsapp || ch.phone);
            } else if (spec.channel === 'all') {
                const list = [];
                if (ch.email) list.push(`Email: ${ch.email}`);
                if (ch.telegram) list.push(`TG: ${ch.telegram}`);
                if (ch.whatsapp) list.push(`WA: ${ch.whatsapp}`);
                else if (ch.phone && !ch.telegram) list.push(`WA: ${ch.phone}`);
                resolved = list.length ? list.join(' · ') : 'No reachable channel saved';
                warn = !list.length;
            } else if (ch.email) {
                resolved = `Auto → ${ch.email}`;
                kindClass = 'is-mail';
                icon = 'fas fa-envelope';
            } else if (ch.telegram) {
                resolved = `Auto → ${ch.telegram}`;
                kindClass = 'is-telegram';
                icon = 'fab fa-telegram';
            } else if (ch.whatsapp || ch.phone) {
                resolved = `Auto → ${ch.whatsapp || ch.phone}`;
                kindClass = 'is-whatsapp';
                icon = 'fab fa-whatsapp';
            } else {
                resolved = 'No reachable channel saved';
                warn = true;
            }

            return {
                kindClass,
                icon,
                tagLabel: `Contact · ${spec.channel}`,
                label: contact.name,
                detail: resolved,
                photoUrl: contact.photo_url || '',
                warn,
            };
        }
        if (raw.toUpperCase().startsWith('MAIL:')) {
            return {
                kindClass: 'is-mail',
                icon: 'fas fa-envelope',
                tagLabel: 'Email',
                label: raw.slice(5),
                detail: 'Direct SMTP recipient',
                photoUrl: '',
                warn: false,
            };
        }
        if (raw.toUpperCase().startsWith('MESSENGER:')) {
            const rest = raw.slice(10);
            const idx = rest.indexOf(':');
            if (idx > 0) {
                const plat = rest.slice(0, idx).toLowerCase();
                const isTg = plat.includes('telegram');
                return {
                    kindClass: isTg ? 'is-telegram' : 'is-whatsapp',
                    icon: isTg ? 'fab fa-telegram' : 'fab fa-whatsapp',
                    tagLabel: rest.slice(0, idx),
                    label: rest.slice(idx + 1),
                    detail: `Direct ${rest.slice(0, idx)} target`,
                    photoUrl: '',
                    warn: false,
                };
            }
            return {
                kindClass: 'is-telegram',
                icon: 'fas fa-paper-plane',
                tagLabel: 'Messenger',
                label: rest,
                detail: 'Direct Messenger target',
                photoUrl: '',
                warn: false,
            };
        }
        return {
            kindClass: 'is-contact',
            icon: 'fas fa-paper-plane',
            tagLabel: 'Other',
            label: raw,
            detail: raw,
            photoUrl: '',
            warn: false,
        };
    }

    NS.ExternalHelpers = {
        esc,
        parseContactSpec,
        formatContactChannelsBadgesHtml,
        formatContactChannelTags,
        describeDestinationUri,
    };
})();
