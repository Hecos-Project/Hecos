/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_rules_bulk.js
 * Scalable category grouping, persisted accordion (+/-) state, search filter,
 * and bulk switch / channel actions (global and per-category) for Proactive Rules.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    const STORAGE_KEY_OPEN = 'hecos_cmp_rules_open_cats_v1';

    NS.CHANNELS_ALL = [
        { id: 'voice_tts', label: 'Voice TTS', icon: 'fa-volume-high', desc: 'Speak the alert aloud via TTS (respects Quiet Hours and global voice toggle).' },
        { id: 'webui_toast', label: 'Toast', icon: 'fa-bell', desc: 'Show a temporary popup toast notification in the WebUI.' },
        { id: 'webui_chat', label: 'Chat', icon: 'fa-comment-dots', desc: 'Post the alert message into the active chat conversation.' },
        { id: 'presenter_feed', label: 'Presenter', icon: 'fa-chalkboard-user', desc: 'Mirror the alert to the Presenter live activity feed.' },
        { id: 'os_tray', label: 'OS Tray', icon: 'fa-desktop', desc: 'Send a native desktop tray notification (when Hecos Tray is running).' },
        { id: 'sound_cue', label: 'Sound', icon: 'fa-music', desc: 'Play a configurable alert sound from hecos/assets/sounds/ (Event -> Category -> Severity -> Global Default).' },
        { id: 'notifications_ext', label: 'External', icon: 'fa-paper-plane', desc: 'External delivery via Mail, Telegram, WhatsApp, or Address Book Contacts (with optional Templates and AFK-only filter). Configure targets in Guards & ICE -> External Notifications.' },
    ];

    NS.DEFAULT_CATEGORIES = {
        companion: { order: 1, icon: 'fa-heart-pulse', color: '#14b8a6', label_en: 'Companion & Wellbeing', label_it: 'Companion & Benessere' },
        care: { order: 2, icon: 'fa-hand-holding-heart', color: '#f472b6', label_en: 'Care & Senior Assistance', label_it: 'Assistenza & Terza Età' },
        routine: { order: 3, icon: 'fa-calendar-check', color: '#38bdf8', label_en: 'Daily Routine & Smart Lookup', label_it: 'Routine Quotidiana & Ricerche' },
        network: { order: 4, icon: 'fa-wifi', color: '#60a5fa', label_en: 'Network & Connectivity', label_it: 'Rete & Connettività' },
        security: { order: 5, icon: 'fa-shield-halved', color: '#f87171', label_en: 'Security & Defense', label_it: 'Sicurezza & Difesa' },
        system: { order: 6, icon: 'fa-microchip', color: '#f59e0b', label_en: 'System & Hardware', label_it: 'Sistema & Hardware' },
        ecosystem: { order: 7, icon: 'fa-cubes', color: '#a78bfa', label_en: 'HPM & Ecosystem', label_it: 'HPM & Ecosistema' },
        flows: { order: 10, icon: 'fa-diagram-project', color: '#38bdf8', label_en: 'Flows & Automations', label_it: 'Flows & Automazioni' },
        backup: { order: 11, icon: 'fa-box-archive', color: '#fbbf24', label_en: 'Backups & Recovery', label_it: 'Backup & Ripristino' },
        messaging: { order: 12, icon: 'fa-comments', color: '#34d399', label_en: 'Messaging (Telegram / WhatsApp)', label_it: 'Messaggistica (Telegram / WhatsApp)' },
        other: { order: 99, icon: 'fa-shapes', color: '#94a3b8', label_en: 'Custom & Other Triggers', label_it: 'Trigger Personalizzati & Altro' },
    };

    let _openCats = loadOpenCategories();
    let _filterQuery = '';

    function loadOpenCategories() {
        try {
            const raw = localStorage.getItem(STORAGE_KEY_OPEN);
            if (!raw) return new Set();
            const parsed = JSON.parse(raw);
            if (Array.isArray(parsed)) return new Set(parsed.map(String));
        } catch (_) {}
        return new Set();
    }

    function saveOpenCategories() {
        try {
            localStorage.setItem(STORAGE_KEY_OPEN, JSON.stringify(Array.from(_openCats)));
        } catch (_) {}
    }

    NS.isCategoryOpen = function (catId) {
        if (_filterQuery) return true;
        return _openCats.has(String(catId));
    };

    NS.getRulesFilter = function () {
        return _filterQuery;
    };

    NS.resolveTopicCategory = function (topic, catalog) {
        const meta = (catalog && catalog[topic]) || {};
        if (meta.category) return String(meta.category);
        const t = String(topic || '').toLowerCase();
        if (t.startsWith('companion.')) return 'companion';
        if (t.startsWith('care.')) return 'care';
        if (t.startsWith('routine.')) return 'routine';
        if (t.startsWith('sec.')) return 'security';
        if (t.startsWith('net.')) return 'network';
        if (t.startsWith('sys.')) return 'system';
        if (t.startsWith('hpm.')) return 'ecosystem';
        return 'other';
    };

    NS.getCategoryMeta = function (catId, categoriesCatalog) {
        const merged = Object.assign({}, NS.DEFAULT_CATEGORIES, categoriesCatalog || {});
        return merged[catId] || {
            order: 50,
            icon: 'fa-folder',
            color: '#38bdf8',
            label_en: String(catId || 'Other').replace(/[_-]+/g, ' '),
        };
    };

    NS.groupRulesByCategory = function (rules, catalog, categoriesCatalog) {
        const groups = {};
        Object.keys(rules || {}).forEach((topic) => {
            const catId = NS.resolveTopicCategory(topic, catalog);
            if (!groups[catId]) {
                groups[catId] = {
                    id: catId,
                    meta: NS.getCategoryMeta(catId, categoriesCatalog),
                    topics: [],
                };
            }
            groups[catId].topics.push(topic);
        });
        return Object.values(groups).sort((a, b) => {
            const oa = Number(a.meta.order ?? 50);
            const ob = Number(b.meta.order ?? 50);
            if (oa !== ob) return oa - ob;
            return String(a.meta.label_en || a.id).localeCompare(String(b.meta.label_en || b.id));
        });
    };

    NS.computeScopeStats = function (rules, topics) {
        const list = Array.isArray(topics) ? topics : Object.keys(rules || {});
        const total = list.length;
        let enabledCount = 0;
        const chCounts = {};
        NS.CHANNELS_ALL.forEach((ch) => { chCounts[ch.id] = 0; });

        list.forEach((topic) => {
            const r = (rules && rules[topic]) || {};
            if (r.enabled) enabledCount += 1;
            const chs = Array.isArray(r.channels) ? r.channels : [];
            NS.CHANNELS_ALL.forEach((ch) => {
                if (chs.includes(ch.id)) chCounts[ch.id] += 1;
            });
        });

        const channels = {};
        NS.CHANNELS_ALL.forEach((ch) => {
            const count = chCounts[ch.id] || 0;
            const state = total > 0 && count === total ? 'all' : (count > 0 ? 'partial' : 'none');
            channels[ch.id] = { count, total, state };
        });

        return { total, enabledCount, channels };
    };

    function getScopedTopics(catId) {
        const cfg = NS.getConfig && NS.getConfig();
        const rules = (cfg && cfg.rules) || {};
        const allTopics = Object.keys(rules);
        if (!catId) return allTopics;
        const catalog = (NS.getCatalog && NS.getCatalog()) || {};
        return allTopics.filter((t) => NS.resolveTopicCategory(t, catalog) === catId);
    }

    function applyCategoryDOMToggle(catEl, isOpen) {
        if (!catEl) return;
        catEl.classList.toggle('is-collapsed', !isOpen);
        const btn = catEl.querySelector('.cmp-cat-toggle-btn');
        if (btn) {
            btn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
            btn.title = isOpen ? 'Collapse category (-)' : 'Expand category (+)';
            const icon = btn.querySelector('i');
            if (icon) icon.className = isOpen ? 'fas fa-minus-circle' : 'fas fa-plus-circle';
        }
    }

    window.companionToggleRuleCategory = function (catId) {
        const key = String(catId || '');
        if (!key) return;
        const nextOpen = !_openCats.has(key);
        if (nextOpen) _openCats.add(key);
        else _openCats.delete(key);
        saveOpenCategories();

        const catEl = document.querySelector(`.cmp-cat-group[data-cat-id="${CSS.escape(key)}"]`);
        applyCategoryDOMToggle(catEl, nextOpen);
        if (NS.RulesPagination && typeof NS.RulesPagination.setActiveKeyboardTarget === 'function') {
            if (nextOpen && NS.RulesPagination.isPaginated(key)) {
                NS.RulesPagination.setActiveKeyboardTarget(key);
            } else if (!nextOpen) {
                NS.RulesPagination.setActiveKeyboardTarget(NS.RulesPagination.isCategoriesPaginated() ? NS.RulesPagination.CATS_KEY : null);
            }
        }
    };

    window.companionToggleAllCategories = function (expand) {
        const groups = document.querySelectorAll('.cmp-cat-group[data-cat-id]');
        if (expand) {
            groups.forEach((el) => {
                const cid = el.getAttribute('data-cat-id');
                if (cid) _openCats.add(cid);
                applyCategoryDOMToggle(el, true);
            });
        } else {
            _openCats.clear();
            groups.forEach((el) => applyCategoryDOMToggle(el, false));
        }
        saveOpenCategories();
    };

    window.companionFilterRules = function (rawQuery) {
        _filterQuery = String(rawQuery || '').trim().toLowerCase();
        const clearBtn = document.getElementById('cmp-rules-search-clear');
        if (clearBtn) clearBtn.style.display = _filterQuery ? 'inline-flex' : 'none';
        if (typeof NS.applyRulesFilterDOM === 'function') {
            NS.applyRulesFilterDOM(_filterQuery);
        }
    };

    window.companionClearRulesFilter = function () {
        const inp = document.getElementById('cmp-rules-search-input');
        if (inp) inp.value = '';
        window.companionFilterRules('');
    };

    function _broadcastCmpRulesChanged() {
        try {
            if (typeof BroadcastChannel !== 'undefined') {
                const ch = new BroadcastChannel('hecos_companion_sync');
                ch.postMessage({ type: 'rules_changed', source: 'companion', ts: Date.now() });
                ch.close();
            }
        } catch (_) {}
    }

    window.companionBulkToggleAllRules = function (enabled) {
        const cfg = NS.getConfig && NS.getConfig();
        if (!cfg || !cfg.rules) return;
        const flag = Boolean(enabled);
        Object.keys(cfg.rules).forEach((topic) => {
            cfg.rules[topic].enabled = flag;
        });
        if (typeof NS.syncRulesUI === 'function') NS.syncRulesUI();
        _broadcastCmpRulesChanged();
        window.companionSaveConfig();
    };

    window.companionBulkToggleCategoryRules = function (catId, enabled) {
        const cfg = NS.getConfig && NS.getConfig();
        if (!cfg || !cfg.rules) return;
        const flag = Boolean(enabled);
        getScopedTopics(catId).forEach((topic) => {
            if (cfg.rules[topic]) cfg.rules[topic].enabled = flag;
        });
        if (typeof NS.syncRulesUI === 'function') NS.syncRulesUI();
        _broadcastCmpRulesChanged();
        window.companionSaveConfig();
    };

    window.companionBulkToggleChannel = function (channelId, catId) {
        const cfg = NS.getConfig && NS.getConfig();
        if (!cfg || !cfg.rules) return;
        const topics = getScopedTopics(catId || null);
        if (!topics.length) return;

        const stats = NS.computeScopeStats(cfg.rules, topics);
        const turnOn = !(stats.channels[channelId] && stats.channels[channelId].state === 'all');

        topics.forEach((topic) => {
            const r = cfg.rules[topic];
            if (!r) return;
            const list = Array.isArray(r.channels) ? [...r.channels] : [];
            const idx = list.indexOf(channelId);
            if (turnOn && idx < 0) list.push(channelId);
            if (!turnOn && idx >= 0) list.splice(idx, 1);
            r.channels = list;
        });

        if (typeof NS.syncRulesUI === 'function') NS.syncRulesUI();
        window.companionSaveConfig();
    };

    window.companionBulkSetAllChannels = function (enableAll, catId) {
        const cfg = NS.getConfig && NS.getConfig();
        if (!cfg || !cfg.rules) return;
        const topics = getScopedTopics(catId || null);
        if (!topics.length) return;

        const nextChannels = enableAll ? NS.CHANNELS_ALL.map((c) => c.id) : [];
        topics.forEach((topic) => {
            if (cfg.rules[topic]) cfg.rules[topic].channels = [...nextChannels];
        });

        if (typeof NS.syncRulesUI === 'function') NS.syncRulesUI();
        window.companionSaveConfig();
    };
})();
