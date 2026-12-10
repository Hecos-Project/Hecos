/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_rules.js
 * Categorized collapsible Event Rules Matrix renderer, live in-place UI sync,
 * search filtering, and per-rule controls.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    function renderBulkChannelPills(stats, catId) {
        const esc = NS.escHtml;
        const channels = NS.CHANNELS_ALL || [];
        const scopeArg = catId ? `'${esc(catId)}'` : 'null';

        const pillsHtml = channels.map((ch) => {
            const st = (stats.channels && stats.channels[ch.id]) || { count: 0, total: stats.total, state: 'none' };
            const cls = st.state === 'all' ? 'is-active' : (st.state === 'partial' ? 'is-partial' : '');
            const hint = st.state === 'all'
                ? `Disable ${ch.label} for ${catId ? 'this category' : 'all rules'}`
                : `Enable ${ch.label} for ${catId ? 'this category' : 'all rules'}`;
            return `<button type="button" class="cmp-ch-pill cmp-ch-bulk-pill ${cls}"
                aria-pressed="${st.state === 'all' ? 'true' : (st.state === 'partial' ? 'mixed' : 'false')}"
                data-bulk-scope="${catId ? esc(catId) : '__all__'}" data-bulk-ch="${ch.id}"
                title="${esc(hint)}"
                onclick="window.companionBulkToggleChannel('${ch.id}', ${scopeArg})">
                <i class="fas ${ch.icon}"></i>
                <span>${esc(ch.label)}</span>
                <span class="cmp-ch-count">${st.count}/${st.total}</span>
            </button>`;
        }).join('');

        return `${pillsHtml}
            <span class="cmp-bulk-sep" aria-hidden="true"></span>
            <button type="button" class="btn btn-sm btn-secondary cmp-bulk-mini" title="Enable all 5 channels"
                onclick="window.companionBulkSetAllChannels(true, ${scopeArg})">
                <i class="fas fa-check-double"></i> All
            </button>
            <button type="button" class="btn btn-sm btn-secondary cmp-bulk-mini" title="Disable all 5 channels"
                onclick="window.companionBulkSetAllChannels(false, ${scopeArg})">
                <i class="fas fa-ban"></i> None
            </button>`;
    }

    function renderGlobalToolbar(rules) {
        const toolbar = document.getElementById('cmp-rules-toolbar');
        if (!toolbar) return;
        const esc = NS.escHtml;
        const allTopics = Object.keys(rules || {});
        const stats = NS.computeScopeStats(rules, allTopics);
        const query = NS.getRulesFilter ? NS.getRulesFilter() : '';

        toolbar.innerHTML = `
            <div class="cmp-bulk-row">
                <div class="cmp-search-box">
                    <i class="fas fa-search cmp-search-ico"></i>
                    <input id="cmp-rules-search-input" type="search" value="${esc(query)}"
                        placeholder="Filter proactive triggers by name, topic, or category..."
                        oninput="window.companionFilterRules(this.value)">
                    <button type="button" id="cmp-rules-search-clear" class="cmp-search-clear"
                        style="display:${query ? 'inline-flex' : 'none'};"
                        title="Clear filter" onclick="window.companionClearRulesFilter()">
                        <i class="fas fa-times"></i>
                    </button>
                </div>

                <div class="cmp-bulk-switches-group">
                    <span class="cmp-bulk-lbl">Switches:</span>
                    <div class="global-controls cmp-inline-pill-group">
                        <button type="button" id="cmp-bulk-sw-all-on" class="switcher-btn cmp-sw-action ${stats.total > 0 && stats.enabledCount === stats.total ? 'is-on-active' : ''}"
                            onclick="window.companionBulkToggleAllRules(true)" title="Enable all proactive triggers">
                            <i class="fas fa-toggle-on"></i> All ON
                        </button>
                        <button type="button" id="cmp-bulk-sw-all-off" class="switcher-btn cmp-sw-action ${stats.total > 0 && stats.enabledCount === 0 ? 'is-off-active' : ''}"
                            onclick="window.companionBulkToggleAllRules(false)" title="Disable all proactive triggers">
                            <i class="fas fa-toggle-off"></i> All OFF
                        </button>
                    </div>
                </div>
            </div>

            <div class="cmp-bulk-row cmp-bulk-channels-row">
                <span class="cmp-bulk-lbl"><i class="fas fa-sliders"></i> Channels (All):</span>
                <div class="cmp-channels-row cmp-bulk-pills-wrap" data-bulk-container="__all__">
                    ${renderBulkChannelPills(stats, null)}
                </div>
            </div>
        `;
    }

    function formatTriggerMetaPill(meta) {
        if (!meta) return '';
        const tType = meta.trigger_type || 'bus_event';
        const tc = meta.trigger_config || {};
        if (tType === 'daily_time' && tc.time) {
            return `<span class="cmp-meta-pill" title="Daily scheduled time"><i class="fas fa-clock"></i> ${NS.escHtml(tc.time)}</span>`;
        }
        if (tType === 'interval' && tc.every_minutes) {
            return `<span class="cmp-meta-pill" title="Recurring interval"><i class="fas fa-repeat"></i> Every ${Number(tc.every_minutes)}m</span>`;
        }
        if (tType === 'inactivity' && tc.inactivity_minutes) {
            return `<span class="cmp-meta-pill" title="Daytime inactivity watch"><i class="fas fa-hourglass-half"></i> Idle ${Number(tc.inactivity_minutes)}m</span>`;
        }
        if (tType === 'manual') {
            return `<span class="cmp-meta-pill" title="Manual / On-demand trigger"><i class="fas fa-hand-pointer"></i> Manual</span>`;
        }
        return '';
    }

    function formatActionMetaPill(meta) {
        if (!meta || !meta.context_action || meta.context_action === 'none') return '';
        const map = {
            useful_contacts: { icon: 'fa-address-book', label: 'Address Book ICE' },
            contacts_birthdays: { icon: 'fa-cake-candles', label: 'Birthdays' },
            targeted_web_search: { icon: 'fa-globe', label: 'Web Search' },
            system_health: { icon: 'fa-heart-pulse', label: 'Health Check' },
            interactive_question: { icon: 'fa-comments', label: 'Interactive' },
        };
        const info = map[meta.context_action];
        if (!info) return '';
        return `<span class="cmp-meta-pill is-action" title="Smart context action: ${NS.escHtml(meta.context_action)}"><i class="fas ${info.icon}"></i> ${info.label}</span>`;
    }

    function renderRuleItem(topic, r, meta) {
        const esc = NS.escHtml;
        const channelsAll = NS.CHANNELS_ALL || [];
        const title = meta.label_en || topic;
        const sev = r.severity || 'info';
        const channels = Array.isArray(r.channels) ? r.channels : [];
        const rStyle = r.style_mode || '';
        const sourcePackId = meta && meta.source_pack_id ? String(meta.source_pack_id) : '';
        const isCustom = meta && meta.is_builtin === false && !sourcePackId;
        const trigPill = formatTriggerMetaPill(meta);
        const actPill = formatActionMetaPill(meta);
        const packBadge = sourcePackId
            ? `<span class="cmp-meta-pill is-pack" title="Provided by HPM Event Pack: ${esc(meta.source_pack_name || sourcePackId)}"><i class="fas fa-cube"></i> ${esc(sourcePackId)}</span>`
            : '';
        const customBadge = isCustom ? '<span class="cmp-meta-pill is-custom">Custom</span>' : '';
        const delBtnHtml = isCustom
            ? `<button type="button" class="btn btn-sm btn-danger" title="Delete custom event" onclick="window.companionDeleteCustomEvent('${esc(topic)}')"><i class="fas fa-trash"></i></button>`
            : '';
        const searchBlob = [title, meta.label_it || '', meta.label_es || '', meta.description || '', topic, meta.category || '', meta.context_action || '', meta.trigger_type || '', sourcePackId].join(' ').toLowerCase();

        const chHtml = channelsAll.map((ch) => {
            const active = channels.includes(ch.id);
            return `<button type="button" class="cmp-ch-pill ${active ? 'is-active' : ''}"
                aria-pressed="${active ? 'true' : 'false'}"
                data-rule-ch="${ch.id}"
                onclick="window.companionToggleRuleChannel('${esc(topic)}', '${ch.id}', this)">
                <i class="fas ${ch.icon}"></i> ${esc(ch.label)}
            </button>`;
        }).join('');

        return `
        <div class="cmp-rule-item" data-topic="${esc(topic)}" data-search="${esc(searchBlob)}">
            <div class="cmp-rule-top">
                <div class="cmp-rule-meta">
                    <label class="switch" style="transform:scale(0.85);">
                        <input type="checkbox" class="cmp-rule-enable-cb" ${r.enabled ? 'checked' : ''}
                            onchange="window.companionToggleRule('${esc(topic)}', this.checked)">
                        <span class="slider"></span>
                    </label>
                    <strong>${esc(title)}</strong>
                    <code style="font-size:0.74rem; color:var(--muted);">${esc(topic)}</code>
                    <span class="cmp-sev-badge cmp-sev-${esc(sev)}">${esc(sev)}</span>
                    ${packBadge}${customBadge}${trigPill}${actPill}
                </div>
                <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
                    <select class="cmp-btn-mini" style="padding:3px 7px;" title="Per-rule generation mode override"
                        onchange="window.companionUpdateRuleStyle('${esc(topic)}', this.value)">
                        <option value="" ${rStyle === '' ? 'selected' : ''}>Mode: Inherit</option>
                        <option value="creative_live" ${rStyle === 'creative_live' ? 'selected' : ''}>Creative Live</option>
                        <option value="persona_llm" ${rStyle === 'persona_llm' ? 'selected' : ''}>Guided LLM</option>
                        <option value="template_fast" ${rStyle === 'template_fast' ? 'selected' : ''}>Static Template</option>
                    </select>
                    <span style="font-size:0.75rem; color:var(--muted);">Cooldown: ${Number(r.cooldown_sec || 0)}s</span>
                    <button type="button" class="btn btn-sm btn-secondary" title="Edit trigger, action, and directive" onclick="window.companionOpenEventEditor('${esc(topic)}')">
                        <i class="fas fa-pen"></i>
                    </button>
                    <button type="button" class="btn btn-sm btn-secondary" onclick="window.companionRunQuickTest('${esc(topic)}', false, this)">
                        <i class="fas fa-play"></i> Test
                    </button>
                    ${delBtnHtml}
                </div>
            </div>
            <div class="cmp-channels-row">${chHtml}</div>
            <div class="cmp-field">
                <input type="text" value="${esc(r.fallback_template || '')}"
                    placeholder="Auto-translated to active Spoken Language (leave blank for dynamic i18n, or enter custom static override...)"
                    onchange="window.companionUpdateRuleTemplate('${esc(topic)}', this.value)">
            </div>
            <div class="cmp-rule-test-result" style="display:none; font-size:0.81rem; padding:8px 10px; border-radius:8px; background:rgba(0,210,190,0.08); border:1px solid rgba(0,210,190,0.28);"></div>
        </div>`;
    }

    function updateTotalHeaderBadge(rules) {
        const badge = document.getElementById('cmp-rules-active-badge');
        const tabBadge = document.getElementById('cmp-tab-badge-rules');
        const topics = Object.keys(rules || {});
        const enabled = topics.filter((t) => rules[t] && rules[t].enabled).length;
        if (badge) {
            badge.textContent = `${enabled} / ${topics.length} active`;
            badge.classList.toggle('is-zero', enabled === 0);
        }
        if (tabBadge) {
            tabBadge.textContent = `${enabled}/${topics.length}`;
            tabBadge.classList.toggle('is-zero', enabled === 0);
        }
    }

    NS.renderRules = function (rules, catalog, categoriesCatalog) {
        const container = document.getElementById('cmp-rules-list');
        if (!container) return;
        const esc = NS.escHtml;
        const topics = Object.keys(rules || {});
        updateTotalHeaderBadge(rules);
        renderGlobalToolbar(rules);

        if (!topics.length) {
            container.innerHTML = '<div style="color:var(--muted);font-size:0.84rem;">No rules configured.</div>';
            return;
        }

        const groups = NS.groupRulesByCategory(rules, catalog, categoriesCatalog);

        container.innerHTML = groups.map((grp) => {
            const isOpen = NS.isCategoryOpen(grp.id);
            const stats = NS.computeScopeStats(rules, grp.topics);
            const allOn = stats.total > 0 && stats.enabledCount === stats.total;
            const catTitle = grp.meta.label_en || grp.id;
            const catColor = grp.meta.color || 'var(--accent)';
            const catIcon = grp.meta.icon || 'fa-folder';

            const itemsHtml = grp.topics.map((topic) =>
                renderRuleItem(topic, rules[topic] || {}, (catalog && catalog[topic]) || {})
            ).join('');

            return `
            <div class="cmp-cat-group ${isOpen ? '' : 'is-collapsed'}" data-cat-id="${esc(grp.id)}">
                <div class="cmp-cat-header" onclick="window.companionToggleRuleCategory('${esc(grp.id)}')">
                    <button type="button" class="switcher-btn cmp-cat-toggle-btn"
                        aria-expanded="${isOpen ? 'true' : 'false'}"
                        title="${isOpen ? 'Collapse category (-)' : 'Expand category (+)'}"
                        onclick="event.stopPropagation(); window.companionToggleRuleCategory('${esc(grp.id)}')">
                        <i class="fas ${isOpen ? 'fa-minus-circle' : 'fa-plus-circle'}"></i>
                    </button>
                    <span class="cmp-cat-label" style="color:${esc(catColor)};">
                        <i class="fas ${esc(catIcon)}"></i> ${esc(catTitle)}
                    </span>
                    <span class="cmp-cat-badge ${stats.enabledCount === 0 ? 'is-zero' : ''}" data-cat-count="${esc(grp.id)}">
                        ${stats.enabledCount} / ${stats.total}
                    </span>
                    <div class="cat-line"></div>
                    <div class="cmp-cat-actions" onclick="event.stopPropagation()" title="Enable or disable all triggers in ${esc(catTitle)}">
                        <label class="switch" style="transform:scale(0.82);">
                            <input type="checkbox" class="cmp-cat-master-cb" data-cat-switch="${esc(grp.id)}"
                                ${allOn ? 'checked' : ''}
                                onchange="window.companionBulkToggleCategoryRules('${esc(grp.id)}', this.checked)">
                            <span class="slider"></span>
                        </label>
                    </div>
                </div>
                <div class="cmp-cat-body">
                    <div class="cmp-cat-bulk-bar">
                        <span class="cmp-bulk-lbl">Category channels:</span>
                        <div class="cmp-channels-row cmp-bulk-pills-wrap" data-bulk-container="${esc(grp.id)}">
                            ${renderBulkChannelPills(stats, grp.id)}
                        </div>
                    </div>
                    <div class="cmp-cat-items">${itemsHtml}</div>
                </div>
            </div>`;
        }).join('');

        // Set indeterminate visual state on partial category switches
        groups.forEach((grp) => {
            const stats = NS.computeScopeStats(rules, grp.topics);
            const cb = container.querySelector(`.cmp-cat-master-cb[data-cat-switch="${CSS.escape(grp.id)}"]`);
            if (cb) {
                cb.checked = stats.total > 0 && stats.enabledCount === stats.total;
                cb.indeterminate = stats.enabledCount > 0 && stats.enabledCount < stats.total;
            }
        });

        const activeQuery = NS.getRulesFilter ? NS.getRulesFilter() : '';
        if (activeQuery) NS.applyRulesFilterDOM(activeQuery);
    };

    NS.syncRulesUI = function () {
        const cfg = NS.getConfig && NS.getConfig();
        const rules = (cfg && cfg.rules) || {};
        const catalog = (NS.getCatalog && NS.getCatalog()) || {};
        const categories = (NS.getCategories && NS.getCategories()) || {};
        const allTopics = Object.keys(rules);
        const globalStats = NS.computeScopeStats(rules, allTopics);

        updateTotalHeaderBadge(rules);

        const swOnBtn = document.getElementById('cmp-bulk-sw-all-on');
        const swOffBtn = document.getElementById('cmp-bulk-sw-all-off');
        if (swOnBtn) swOnBtn.classList.toggle('is-on-active', globalStats.total > 0 && globalStats.enabledCount === globalStats.total);
        if (swOffBtn) swOffBtn.classList.toggle('is-off-active', globalStats.total > 0 && globalStats.enabledCount === 0);

        // Sync global bulk channel pills
        NS.CHANNELS_ALL.forEach((ch) => {
            const pill = document.querySelector(`.cmp-ch-bulk-pill[data-bulk-scope="__all__"][data-bulk-ch="${ch.id}"]`);
            const st = globalStats.channels[ch.id];
            if (pill && st) {
                pill.classList.toggle('is-active', st.state === 'all');
                pill.classList.toggle('is-partial', st.state === 'partial');
                pill.setAttribute('aria-pressed', st.state === 'all' ? 'true' : (st.state === 'partial' ? 'mixed' : 'false'));
                const cnt = pill.querySelector('.cmp-ch-count');
                if (cnt) cnt.textContent = `${st.count}/${st.total}`;
            }
        });

        // Sync each category header + category channel bar
        const groups = NS.groupRulesByCategory(rules, catalog, categories);
        groups.forEach((grp) => {
            const stats = NS.computeScopeStats(rules, grp.topics);
            const badge = document.querySelector(`.cmp-cat-badge[data-cat-count="${CSS.escape(grp.id)}"]`);
            if (badge) {
                badge.textContent = `${stats.enabledCount} / ${stats.total}`;
                badge.classList.toggle('is-zero', stats.enabledCount === 0);
            }
            const cb = document.querySelector(`.cmp-cat-master-cb[data-cat-switch="${CSS.escape(grp.id)}"]`);
            if (cb) {
                cb.checked = stats.total > 0 && stats.enabledCount === stats.total;
                cb.indeterminate = stats.enabledCount > 0 && stats.enabledCount < stats.total;
            }
            NS.CHANNELS_ALL.forEach((ch) => {
                const pill = document.querySelector(`.cmp-ch-bulk-pill[data-bulk-scope="${CSS.escape(grp.id)}"][data-bulk-ch="${ch.id}"]`);
                const st = stats.channels[ch.id];
                if (pill && st) {
                    pill.classList.toggle('is-active', st.state === 'all');
                    pill.classList.toggle('is-partial', st.state === 'partial');
                    pill.setAttribute('aria-pressed', st.state === 'all' ? 'true' : (st.state === 'partial' ? 'mixed' : 'false'));
                    const cnt = pill.querySelector('.cmp-ch-count');
                    if (cnt) cnt.textContent = `${st.count}/${st.total}`;
                }
            });
        });

        // Sync each rule card switch & channel pills in-place
        allTopics.forEach((topic) => {
            const r = rules[topic] || {};
            const card = document.querySelector(`.cmp-rule-item[data-topic="${CSS.escape(topic)}"]`);
            if (!card) return;
            const cb = card.querySelector('.cmp-rule-enable-cb');
            if (cb) cb.checked = Boolean(r.enabled);
            const chs = Array.isArray(r.channels) ? r.channels : [];
            card.querySelectorAll('.cmp-ch-pill[data-rule-ch]').forEach((el) => {
                const cid = el.getAttribute('data-rule-ch');
                const isOn = chs.includes(cid);
                el.classList.toggle('is-active', isOn);
                el.setAttribute('aria-pressed', isOn ? 'true' : 'false');
            });
        });
    };

    NS.applyRulesFilterDOM = function (query) {
        const q = String(query || '').trim().toLowerCase();
        const catEls = document.querySelectorAll('.cmp-cat-group[data-cat-id]');
        catEls.forEach((catEl) => {
            const catId = catEl.getAttribute('data-cat-id') || '';
            const items = catEl.querySelectorAll('.cmp-rule-item');
            let visibleCount = 0;
            items.forEach((item) => {
                const blob = item.getAttribute('data-search') || '';
                const matched = !q || blob.includes(q);
                item.style.display = matched ? '' : 'none';
                if (matched) visibleCount += 1;
            });
            catEl.style.display = (!q || visibleCount > 0) ? '' : 'none';
            const isOpen = q ? (visibleCount > 0) : NS.isCategoryOpen(catId);
            catEl.classList.toggle('is-collapsed', !isOpen);
            const btn = catEl.querySelector('.cmp-cat-toggle-btn');
            if (btn) {
                btn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
                const icon = btn.querySelector('i');
                if (icon) icon.className = isOpen ? 'fas fa-minus-circle' : 'fas fa-plus-circle';
            }
        });
    };

    window.companionToggleRule = function (topic, enabled) {
        const cfg = NS.getConfig && NS.getConfig();
        if (!cfg || !cfg.rules || !cfg.rules[topic]) return;
        cfg.rules[topic].enabled = Boolean(enabled);
        NS.syncRulesUI();
        window.companionSaveConfig();
    };

    window.companionToggleRuleChannel = function (topic, channelId, pillEl) {
        const cfg = NS.getConfig && NS.getConfig();
        if (!cfg || !cfg.rules || !cfg.rules[topic]) return;
        const list = Array.isArray(cfg.rules[topic].channels) ? [...cfg.rules[topic].channels] : [];
        const idx = list.indexOf(channelId);
        if (idx >= 0) {
            list.splice(idx, 1);
            if (pillEl) pillEl.classList.remove('is-active');
        } else {
            list.push(channelId);
            if (pillEl) pillEl.classList.add('is-active');
        }
        cfg.rules[topic].channels = list;
        NS.syncRulesUI();
        window.companionSaveConfig();
    };

    window.companionUpdateRuleStyle = function (topic, val) {
        const cfg = NS.getConfig && NS.getConfig();
        if (!cfg || !cfg.rules || !cfg.rules[topic]) return;
        cfg.rules[topic].style_mode = val ? String(val) : null;
        window.companionSaveConfig();
    };

    window.companionUpdateRuleTemplate = function (topic, val) {
        const cfg = NS.getConfig && NS.getConfig();
        if (!cfg || !cfg.rules || !cfg.rules[topic]) return;
        cfg.rules[topic].fallback_template = String(val || '').trim();
        window.companionSaveConfig();
    };
})();
