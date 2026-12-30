/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_rules.js
 * Categorized collapsible Event Rules Matrix renderer, live in-place UI sync,
 * search filtering, and per-rule controls.
 * Pill/badge formatters live in hub_rules_pills.js (NS.RulesPills).
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    function styleLabel(mode) {
        return NS.RulesPills ? NS.RulesPills.styleLabel(mode) : 'Creative Live';
    }

    function getGlobalStyle() {
        const cfg = NS.getConfig && NS.getConfig();
        return (cfg && cfg.default_style_mode)
            || (document.getElementById('cmp-style-mode')?.value)
            || 'creative_live';
    }

    function getCategoryStyle(catId) {
        const cfg = NS.getConfig && NS.getConfig();
        return (cfg && cfg.category_styles && catId && cfg.category_styles[catId]) || '';
    }

    function resolveInheritedStyle(catId) {
        return getCategoryStyle(catId) || getGlobalStyle();
    }

    function pickLocalizedDescription(meta) {
        if (!meta || typeof meta !== 'object') return '';
        const lang = NS.getUiLang ? NS.getUiLang() : 'en';
        if (lang === 'it' && meta.description_it) return String(meta.description_it);
        if (lang === 'es' && meta.description_es) return String(meta.description_es);
        return String(meta.description || meta.description_it || meta.description_es || '').trim();
    }

    function renderBulkChannelPills(stats, catId) {
        const esc = NS.escHtml;
        const channels = NS.CHANNELS_ALL || [];
        const scopeArg = catId ? `'${esc(catId)}'` : 'null';

        const pillsHtml = channels.map((ch) => {
            const st = (stats.channels && stats.channels[ch.id]) || { count: 0, total: stats.total, state: 'none' };
            const cls = st.state === 'all' ? 'is-active' : (st.state === 'partial' ? 'is-partial' : '');
            const actionTxt = st.state === 'all'
                ? `Disable ${ch.label} for ${catId ? 'this category' : 'all rules'}`
                : `Enable ${ch.label} for ${catId ? 'this category' : 'all rules'}`;
            const hint = ch.desc ? `${actionTxt}\n${ch.desc}` : actionTxt;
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
            <button type="button" class="btn btn-sm btn-secondary cmp-bulk-mini" title="Enable all ${channels.length} channels"
                onclick="window.companionBulkSetAllChannels(true, ${scopeArg})">
                <i class="fas fa-check-double"></i> All
            </button>
            <button type="button" class="btn btn-sm btn-secondary cmp-bulk-mini" title="Disable all ${channels.length} channels"
                onclick="window.companionBulkSetAllChannels(false, ${scopeArg})">
                <i class="fas fa-ban"></i> None
            </button>`;
    }

    const _ST_FILTER_KEY = 'hecos_cmp_rules_status_filter';
    const _SRC_FILTER_KEY = 'hecos_cmp_rules_source_filter';
    const _CAT_FILTER_KEY = 'hecos_cmp_rules_cat_filter';
    let _statusFilter = (() => { try { const v = localStorage.getItem(_ST_FILTER_KEY); return (v === 'active' || v === 'disabled') ? v : 'all'; } catch (_) { return 'all'; } })();
    let _sourceFilter = (() => { try { return localStorage.getItem(_SRC_FILTER_KEY) || ''; } catch (_) { return ''; } })();
    let _catFilter = (() => { try { return localStorage.getItem(_CAT_FILTER_KEY) || ''; } catch (_) { return ''; } })();

    function _saveFilters() {
        try {
            localStorage.setItem(_ST_FILTER_KEY, _statusFilter);
            localStorage.setItem(_SRC_FILTER_KEY, _sourceFilter);
            localStorage.setItem(_CAT_FILTER_KEY, _catFilter);
        } catch (_) {}
    }

    function _renderStatusFilterRow(stats, groups) {
        const esc = NS.escHtml;
        const activeCnt = Number(stats?.enabledCount || 0);
        const totalCnt = Number(stats?.total || 0);
        const disabledCnt = Math.max(0, totalCnt - activeCnt);
        const q = (NS.getRulesFilter ? NS.getRulesFilter() : '') || '';
        const grpList = Array.isArray(groups) ? groups : [];
        if (_catFilter && grpList.length && !grpList.some((g) => g.id === _catFilter)) {
            _catFilter = '';
            _saveFilters();
        }
        const hasAny = Boolean(q.trim() || _statusFilter !== 'all' || _sourceFilter || _catFilter);
        const catOptions = grpList.map((grp) => {
            const catTitle = (NS.pickLocalizedLabel ? NS.pickLocalizedLabel(grp.meta, grp.id) : (grp.meta.label_en || grp.id));
            return `<option value="${esc(grp.id)}" ${_catFilter === grp.id ? 'selected' : ''}>${esc(catTitle)} (${grp.topics.length})</option>`;
        }).join('');
        const defPageSize = (NS.RulesPagination && typeof NS.RulesPagination.getDefaultPageSize === 'function')
            ? NS.RulesPagination.getDefaultPageSize()
            : 5;
        const pageSizeOpts = [5, 10, 15, 20, 25].map((sz) =>
            `<option value="${sz}" ${defPageSize === sz ? 'selected' : ''}>${sz}</option>`
        ).join('');
        return `
            <div class="cmp-bulk-row cmp-bulk-filters-row" style="gap:8px; flex-wrap:wrap; align-items:center;">
                <span class="cmp-bulk-lbl"><i class="fas fa-filter"></i> Filter:</span>
                <div style="display:flex; gap:5px; flex-wrap:wrap; align-items:center;" id="cmp-rules-status-chips">
                    <button type="button" class="type-filter-chip ${_statusFilter === 'all' ? 'active' : ''}" data-cmp-st="all" onclick="window.companionSetRulesStatusFilter('all')">All (<span id="cmp-st-cnt-all">${totalCnt}</span>)</button>
                    <button type="button" class="type-filter-chip ${_statusFilter === 'active' ? 'active' : ''}" data-cmp-st="active" onclick="window.companionSetRulesStatusFilter('active')"><i class="fas fa-circle" style="font-size:6px;color:#22c55e;"></i> Active (<span id="cmp-st-cnt-active">${activeCnt}</span>)</button>
                    <button type="button" class="type-filter-chip ${_statusFilter === 'disabled' ? 'active' : ''}" data-cmp-st="disabled" onclick="window.companionSetRulesStatusFilter('disabled')"><i class="fas fa-circle" style="font-size:6px;color:#64748b;"></i> Disabled (<span id="cmp-st-cnt-disabled">${disabledCnt}</span>)</button>
                </div>
                <select id="cmp-rules-cat-filter" class="cmp-btn-mini" style="padding:4px 8px;" title="Filter rules by category" onchange="window.companionSetRulesCategoryFilter(this.value)">
                    <option value="" ${_catFilter === '' ? 'selected' : ''}>All Categories</option>
                    ${catOptions}
                </select>
                <select id="cmp-rules-source-filter" class="cmp-btn-mini" style="padding:4px 8px;" title="Filter rules by source / origin" onchange="window.companionSetRulesSourceFilter(this.value)">
                    <option value="" ${_sourceFilter === '' ? 'selected' : ''}>All Sources</option>
                    <option value="core" ${_sourceFilter === 'core' ? 'selected' : ''}>Core Built-in</option>
                    <option value="pack" ${_sourceFilter === 'pack' ? 'selected' : ''}>Flow Packs</option>
                    <option value="custom" ${_sourceFilter === 'custom' ? 'selected' : ''}>Custom / Flows</option>
                </select>
                <div class="cmp-default-page-size-wrap" title="Default items per page for both category tabs and events inside categories">
                    <i class="fas fa-layer-group" style="font-size:11px;color:var(--accent);"></i>
                    <span class="cmp-dps-lbl">Per page:</span>
                    <select id="cmp-default-page-size-select" class="cmp-dps-select" onchange="window.cmpSetDefaultPageSize && window.cmpSetDefaultPageSize(this.value)">
                        ${pageSizeOpts}
                    </select>
                </div>
                <span id="cmp-cats-pag-host" class="cmp-cats-pag-host"></span>
                <button type="button" id="cmp-rules-reset-filters" class="btn btn-sm btn-secondary" style="margin-left:auto; padding:3px 9px; font-size:11px; display:${hasAny ? 'inline-flex' : 'none'};" onclick="window.companionResetRulesFilters()">
                    <i class="fas fa-rotate-left"></i> Reset Filters
                </button>
            </div>
        `;
    }

    function renderGlobalToolbar(rules, groups) {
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
                    <input id="cmp-rules-search-input" name="cmp_rules_filter_no_autofill"
                        type="search" value="${esc(query)}"
                        autocomplete="new-password" spellcheck="false"
                        autocapitalize="off" autocorrect="off"
                        data-lpignore="true" data-1p-ignore="true" data-form-type="other"
                        readonly
                        onfocus="this.removeAttribute('readonly');"
                        onblur="this.setAttribute('readonly', 'readonly');"
                        placeholder="Filter proactive triggers by name, description, topic, or category..."
                        oninput="window.companionFilterRules(this.value)">
                    <button type="button" id="cmp-rules-search-clear" class="cmp-search-clear"
                        style="display:${query ? 'inline-flex' : 'none'};"
                        title="Clear filter" onclick="window.companionClearRulesFilter()">
                        <i class="fas fa-times"></i>
                    </button>
                </div>

                <div class="cmp-toolbar-style-wrap">
                    <span class="cmp-bulk-lbl" title="Default generation mode inherited by every section and rule set to Inherit"><i class="fas fa-wand-magic-sparkles"></i> Global Style:</span>
                    <select id="cmp-toolbar-global-style" class="cmp-btn-mini" onchange="window.companionUpdateGlobalStyle(this.value)">
                        <option value="creative_live" ${getGlobalStyle() === 'creative_live' ? 'selected' : ''}>Creative Live</option>
                        <option value="persona_llm" ${getGlobalStyle() === 'persona_llm' ? 'selected' : ''}>Guided LLM</option>
                        <option value="template_fast" ${getGlobalStyle() === 'template_fast' ? 'selected' : ''}>Static Template</option>
                    </select>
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
            ${_renderStatusFilterRow(stats, groups)}
        `;
    }

    function renderRuleItem(topic, r, meta, catId) {
        const esc = NS.escHtml;
        const pills = NS.RulesPills;
        const title = (NS.pickLocalizedLabel ? NS.pickLocalizedLabel(meta, topic) : (meta.label_en || topic));
        const descText = pickLocalizedDescription(meta);
        const effCat = catId || (meta && meta.category) || 'other';
        const inheritedStyle = resolveInheritedStyle(effCat);
        const sev = r.severity || 'info';
        const rStyle = r.style_mode || '';
        const sourcePackId = meta && meta.source_pack_id ? String(meta.source_pack_id) : '';
        const isCustom = meta && meta.is_builtin === false && !sourcePackId;
        const sourceKind = sourcePackId ? 'pack' : (isCustom ? 'custom' : 'core');
        const badgesHtml = pills ? pills.buildRuleBadgesHtml(topic, r, meta) : '';
        const chHtml = pills ? pills.buildChannelPillsHtml(topic, r.channels) : '';
        const delBtnHtml = isCustom
            ? `<button type="button" class="btn btn-sm btn-danger" title="Delete custom event" onclick="window.companionDeleteCustomEvent('${esc(topic)}')"><i class="fas fa-trash"></i></button>`
            : '';
        const searchBlob = [title, meta.label_en || '', meta.label_it || '', meta.label_es || '', meta.description || '', topic, meta.category || '', meta.context_action || '', meta.trigger_type || '', sourcePackId].join(' ').toLowerCase();

        const customTplChip = (r.fallback_template && String(r.fallback_template).trim())
            ? `<div class="cmp-rule-tpl-chip" title="Custom static fallback override (edit via pencil icon)">
                   <i class="fas fa-quote-left"></i> <span>${esc(r.fallback_template)}</span>
               </div>`
            : '';

        return `
        <div class="cmp-rule-item" data-topic="${esc(topic)}" data-search="${esc(searchBlob)}" data-source="${sourceKind}" data-enabled="${r.enabled ? 'true' : 'false'}">
            <div class="cmp-rule-top">
                <div class="cmp-rule-meta">
                    <label class="switch" style="transform:scale(0.85);">
                        <input type="checkbox" class="cmp-rule-enable-cb" ${r.enabled ? 'checked' : ''}
                            onchange="window.companionToggleRule('${esc(topic)}', this.checked)">
                        <span class="slider"></span>
                    </label>
                    <span class="cmp-live-led ${r.enabled ? 'is-armed' : ''}" data-live-led="${esc(topic)}" title="${r.enabled ? 'Armed — waiting for trigger' : 'Disabled (Off)'}"></span>
                    <strong>${esc(title)}</strong>
                    <code style="font-size:0.74rem; color:var(--muted);">${esc(topic)}</code>
                    <span class="cmp-sev-badge cmp-sev-${esc(sev)}">${esc(sev)}</span>
                    <span class="cmp-last-fired-pill" data-live-pill="${esc(topic)}" style="display:none;"></span>
                    ${badgesHtml}
                </div>
                <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
                    <select class="cmp-btn-mini cmp-rule-style-select" data-rule-style-cat="${esc(effCat)}" style="padding:3px 7px;" title="Per-rule generation mode override (inherits from Section Style or Global Style)"
                        onchange="window.companionUpdateRuleStyle('${esc(topic)}', this.value)">
                        <option value="" ${rStyle === '' ? 'selected' : ''}>Inherit (${esc(styleLabel(inheritedStyle))})</option>
                        <option value="creative_live" ${rStyle === 'creative_live' ? 'selected' : ''}>Creative Live</option>
                        <option value="persona_llm" ${rStyle === 'persona_llm' ? 'selected' : ''}>Guided LLM</option>
                        <option value="template_fast" ${rStyle === 'template_fast' ? 'selected' : ''}>Static Template</option>
                    </select>
                    <span style="font-size:0.75rem; color:var(--muted);">Cooldown: ${Number(r.cooldown_sec || 0)}s</span>
                    <button type="button" class="btn btn-sm btn-secondary" title="Edit trigger, action, channels, directive &amp; template" onclick="window.companionOpenEventEditor('${esc(topic)}')">
                        <i class="fas fa-pen"></i>
                    </button>
                    <button type="button" class="btn btn-sm btn-secondary" title="Open &amp; edit as a visual node graph in Hecos Flows" onclick="window.companionOpenEventInFlows('${esc(topic)}')">
                        <i class="fas fa-diagram-project"></i>
                    </button>
                    <button type="button" class="btn btn-sm btn-secondary" title="Duplicate event into an editable custom copy" onclick="window.companionOpenEventEditor('${esc(topic)}', { duplicate: true })">
                        <i class="fas fa-copy"></i>
                    </button>
                    <button type="button" class="btn btn-sm btn-secondary" title="Export event as Flows-compatible YAML" onclick="window.companionExportEvent('${esc(topic)}')">
                        <i class="fas fa-download"></i>
                    </button>
                    <button type="button" class="btn btn-sm btn-secondary" onclick="window.companionRunQuickTest('${esc(topic)}', false, this)">
                        <i class="fas fa-play"></i> Test
                    </button>
                    ${delBtnHtml}
                </div>
            </div>
            ${descText ? `<div class="cmp-rule-desc">${esc(descText)}</div>` : ''}
            <div class="cmp-channels-row">${chHtml}</div>
            ${customTplChip}
            <div class="cmp-rule-test-result" style="display:none; font-size:0.81rem; padding:8px 10px; border-radius:8px; background:rgba(0,210,190,0.08); border:1px solid rgba(0,210,190,0.28);"></div>
        </div>`;
    }

    function updateTotalHeaderBadge(rules) {
        const tabBadge = document.getElementById('cmp-tab-badge-rules');
        const topics = Object.keys(rules || {});
        const enabled = topics.filter((t) => rules[t] && rules[t].enabled).length;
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
        const groups = topics.length ? NS.groupRulesByCategory(rules, catalog, categoriesCatalog) : [];
        updateTotalHeaderBadge(rules);
        renderGlobalToolbar(rules, groups);

        if (!topics.length) {
            container.innerHTML = '<div style="color:var(--muted);font-size:0.84rem;">No rules configured.</div>';
            return;
        }

        container.innerHTML = groups.map((grp) => {
            const isOpen = NS.isCategoryOpen(grp.id);
            const stats = NS.computeScopeStats(rules, grp.topics);
            const allOn = stats.total > 0 && stats.enabledCount === stats.total;
            const catTitle = (NS.pickLocalizedLabel ? NS.pickLocalizedLabel(grp.meta, grp.id) : (grp.meta.label_en || grp.id));
            const catColor = grp.meta.color || 'var(--accent)';
            const catIcon = grp.meta.icon || 'fa-folder';

            const globalStyle = getGlobalStyle();
            const catStyle = getCategoryStyle(grp.id);
            const catSummaryHtml = (NS.RulesPills && typeof NS.RulesPills.buildCategorySummaryHtml === 'function')
                ? NS.RulesPills.buildCategorySummaryHtml(grp.topics, rules, catalog)
                : '';
            const pagHtml = (NS.RulesPagination && typeof NS.RulesPagination.renderControlsHtml === 'function')
                ? NS.RulesPagination.renderControlsHtml(grp.id, grp.topics.length)
                : '';
            const itemsHtml = grp.topics.map((topic) =>
                renderRuleItem(topic, rules[topic] || {}, (catalog && catalog[topic]) || {}, grp.id)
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
                    <span class="cmp-cat-live-led ${allOn ? 'is-armed' : (stats.enabledCount > 0 ? 'is-partial' : '')}" data-cat-led="${esc(grp.id)}" title="${stats.enabledCount}/${stats.total} armed"></span>
                    <span class="cmp-cat-label" style="color:${esc(catColor)};">
                        <i class="fas ${esc(catIcon)}"></i> ${esc(catTitle)}
                    </span>
                    <span class="cmp-cat-badge ${stats.enabledCount === 0 ? 'is-zero' : ''}" data-cat-count="${esc(grp.id)}">
                        ${stats.enabledCount} / ${stats.total}
                    </span>
                    <span class="cmp-cat-summary" data-cat-summary="${esc(grp.id)}">${catSummaryHtml}</span>
                    <span class="cmp-cat-pag-host" data-cat-pag="${esc(grp.id)}" onclick="event.stopPropagation()">${pagHtml}</span>
                    <span class="cmp-cat-live-ticker" data-cat-ticker="${esc(grp.id)}" aria-live="polite"></span>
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
                        <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                            <span class="cmp-bulk-lbl">Category channels:</span>
                            <div class="cmp-channels-row cmp-bulk-pills-wrap" data-bulk-container="${esc(grp.id)}">
                                ${renderBulkChannelPills(stats, grp.id)}
                            </div>
                        </div>
                        <div class="cmp-cat-style-wrap">
                            <span class="cmp-bulk-lbl" title="Default announcement style for every rule in ${esc(catTitle)} set to Inherit">Section Style:</span>
                            <select class="cmp-btn-mini cmp-cat-style-select" data-cat-style="${esc(grp.id)}"
                                onchange="window.companionUpdateCategoryStyle('${esc(grp.id)}', this.value)">
                                <option value="" ${catStyle === '' ? 'selected' : ''}>Inherit (${esc(styleLabel(globalStyle))})</option>
                                <option value="creative_live" ${catStyle === 'creative_live' ? 'selected' : ''}>Creative Live</option>
                                <option value="persona_llm" ${catStyle === 'persona_llm' ? 'selected' : ''}>Guided LLM</option>
                                <option value="template_fast" ${catStyle === 'template_fast' ? 'selected' : ''}>Static Template</option>
                            </select>
                        </div>
                    </div>
                    <div class="cmp-cat-items">${itemsHtml}</div>
                </div>
            </div>`;
        }).join('');

        groups.forEach((grp) => {
            const stats = NS.computeScopeStats(rules, grp.topics);
            const cb = container.querySelector(`.cmp-cat-master-cb[data-cat-switch="${CSS.escape(grp.id)}"]`);
            if (cb) {
                cb.checked = stats.total > 0 && stats.enabledCount === stats.total;
                cb.indeterminate = stats.enabledCount > 0 && stats.enabledCount < stats.total;
            }
        });

        const activeQuery = NS.getRulesFilter ? NS.getRulesFilter() : '';
        NS.applyRulesFilterDOM(activeQuery);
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

        const groups = NS.groupRulesByCategory(rules, catalog, categories);
        groups.forEach((grp) => {
            const stats = NS.computeScopeStats(rules, grp.topics);
            const badge = document.querySelector(`.cmp-cat-badge[data-cat-count="${CSS.escape(grp.id)}"]`);
            if (badge) {
                badge.textContent = `${stats.enabledCount} / ${stats.total}`;
                badge.classList.toggle('is-zero', stats.enabledCount === 0);
            }
            const summaryHost = document.querySelector(`.cmp-cat-summary[data-cat-summary="${CSS.escape(grp.id)}"]`);
            if (summaryHost && NS.RulesPills && typeof NS.RulesPills.buildCategorySummaryHtml === 'function') {
                summaryHost.innerHTML = NS.RulesPills.buildCategorySummaryHtml(grp.topics, rules, catalog);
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

        const gStyle = getGlobalStyle();
        const gSel = document.getElementById('cmp-toolbar-global-style');
        if (gSel && gSel.value !== gStyle) gSel.value = gStyle;
        const tSel = document.getElementById('cmp-style-mode');
        if (tSel && tSel.value !== gStyle) tSel.value = gStyle;

        document.querySelectorAll('.cmp-cat-style-select[data-cat-style]').forEach((sel) => {
            const cid = sel.getAttribute('data-cat-style');
            const inheritOpt = sel.querySelector('option[value=""]');
            if (inheritOpt) inheritOpt.textContent = `Inherit (${styleLabel(gStyle)})`;
            sel.value = getCategoryStyle(cid);
        });

        allTopics.forEach((topic) => {
            const r = rules[topic] || {};
            const card = document.querySelector(`.cmp-rule-item[data-topic="${CSS.escape(topic)}"]`);
            if (!card) return;
            const cb = card.querySelector('.cmp-rule-enable-cb');
            if (cb) cb.checked = Boolean(r.enabled);
            card.setAttribute('data-enabled', r.enabled ? 'true' : 'false');
            card.querySelectorAll('.cmp-meta-pill.is-loop').forEach((lp) => {
                lp.classList.toggle('is-armed', Boolean(r.enabled));
                lp.classList.toggle('is-off', !r.enabled);
            });
            const rSel = card.querySelector('.cmp-rule-style-select');
            if (rSel) {
                const effCat = rSel.getAttribute('data-rule-style-cat') || 'other';
                const inhOpt = rSel.querySelector('option[value=""]');
                if (inhOpt) inhOpt.textContent = `Inherit (${styleLabel(resolveInheritedStyle(effCat))})`;
                rSel.value = r.style_mode || '';
            }
            const chs = Array.isArray(r.channels) ? r.channels : [];
            card.querySelectorAll('.cmp-ch-pill[data-rule-ch]').forEach((el) => {
                const cid = el.getAttribute('data-rule-ch');
                const isOn = chs.includes(cid);
                el.classList.toggle('is-active', isOn);
                el.setAttribute('aria-pressed', isOn ? 'true' : 'false');
            });
        });
        const qCur = (NS.getRulesFilter ? NS.getRulesFilter() : '') || '';
        NS.applyRulesFilterDOM(qCur);
    };

    NS.applyRulesFilterDOM = function (query) {
        const q = String(query !== undefined ? query : (NS.getRulesFilter ? NS.getRulesFilter() : '')).trim().toLowerCase();
        const hasAnyFilter = Boolean(q || _statusFilter !== 'all' || _sourceFilter || _catFilter);
        const catEls = document.querySelectorAll('.cmp-cat-group[data-cat-id]');
        const visibleCatEls = [];
        let baseTotal = 0, baseActive = 0, baseDisabled = 0;

        catEls.forEach((catEl) => {
            const catId = catEl.getAttribute('data-cat-id') || '';
            const matchCat = !_catFilter || catId === _catFilter;
            const items = catEl.querySelectorAll('.cmp-rule-item');
            const matchedItems = [];
            items.forEach((item) => {
                const blob = item.getAttribute('data-search') || '';
                const src = item.getAttribute('data-source') || 'core';
                const isEn = item.getAttribute('data-enabled') === 'true';
                const matchText = !q || blob.includes(q);
                const matchSrc = !_sourceFilter || src === _sourceFilter;
                if (matchCat && matchText && matchSrc) {
                    baseTotal += 1;
                    if (isEn) baseActive += 1; else baseDisabled += 1;
                }
                const matchSt = _statusFilter === 'all' || (_statusFilter === 'active' ? isEn : !isEn);
                const matched = matchCat && matchText && matchSrc && matchSt;
                if (matched) {
                    matchedItems.push(item);
                } else {
                    item.style.display = 'none';
                }
            });

            const visibleCount = matchedItems.length;
            const catVisible = (!hasAnyFilter || visibleCount > 0);
            catEl.style.display = catVisible ? '' : 'none';
            if (catVisible) visibleCatEls.push(catEl);

            if (NS.RulesPagination && typeof NS.RulesPagination.applyCategoryPaginationDOM === 'function') {
                NS.RulesPagination.applyCategoryPaginationDOM(catEl, matchedItems);
            } else {
                matchedItems.forEach((item) => { item.style.display = ''; });
            }

            const isOpen = hasAnyFilter ? (visibleCount > 0) : NS.isCategoryOpen(catId);
            catEl.classList.toggle('is-collapsed', !isOpen);
            const btn = catEl.querySelector('.cmp-cat-toggle-btn');
            if (btn) {
                btn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
                const icon = btn.querySelector('i');
                if (icon) icon.className = isOpen ? 'fas fa-minus-circle' : 'fas fa-plus-circle';
            }
        });

        if (NS.RulesPagination && typeof NS.RulesPagination.applyCategoriesListPaginationDOM === 'function') {
            NS.RulesPagination.applyCategoriesListPaginationDOM(visibleCatEls);
        }

        const cAll = document.getElementById('cmp-st-cnt-all');
        const cAct = document.getElementById('cmp-st-cnt-active');
        const cDis = document.getElementById('cmp-st-cnt-disabled');
        if (cAll) cAll.textContent = String(baseTotal);
        if (cAct) cAct.textContent = String(baseActive);
        if (cDis) cDis.textContent = String(baseDisabled);

        document.querySelectorAll('#cmp-rules-status-chips [data-cmp-st]').forEach((b) => {
            b.classList.toggle('active', b.getAttribute('data-cmp-st') === _statusFilter);
        });
        const catSel = document.getElementById('cmp-rules-cat-filter');
        if (catSel) catSel.value = _catFilter;
        const srcSel = document.getElementById('cmp-rules-source-filter');
        if (srcSel) srcSel.value = _sourceFilter;
        const resetBtn = document.getElementById('cmp-rules-reset-filters');
        if (resetBtn) resetBtn.style.display = hasAnyFilter ? 'inline-flex' : 'none';
    };

    window.companionSetRulesStatusFilter = function (st) {
        _statusFilter = (st === 'active' || st === 'disabled') ? st : 'all';
        _saveFilters();
        NS.applyRulesFilterDOM();
    };

    window.companionSetRulesCategoryFilter = function (catId) {
        _catFilter = String(catId || '');
        _saveFilters();
        NS.applyRulesFilterDOM();
    };

    window.companionSetRulesSourceFilter = function (src) {
        _sourceFilter = String(src || '');
        _saveFilters();
        NS.applyRulesFilterDOM();
    };

    window.companionResetRulesFilters = function () {
        _statusFilter = 'all';
        _sourceFilter = '';
        _catFilter = '';
        _saveFilters();
        if (typeof window.companionClearRulesFilter === 'function') {
            window.companionClearRulesFilter();
        }
        NS.applyRulesFilterDOM('');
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

    window.companionToggleRule = function (topic, enabled) {
        const cfg = NS.getConfig && NS.getConfig();
        if (!cfg || !cfg.rules || !cfg.rules[topic]) return;
        cfg.rules[topic].enabled = Boolean(enabled);
        NS.syncRulesUI();
        _broadcastCmpRulesChanged();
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

    window.companionUpdateGlobalStyle = function (val) {
        const nextStyle = String(val || 'creative_live').trim() || 'creative_live';
        const cfg = NS.getConfig && NS.getConfig();
        if (cfg) cfg.default_style_mode = nextStyle;
        const tabSel = document.getElementById('cmp-style-mode');
        if (tabSel) tabSel.value = nextStyle;
        const barSel = document.getElementById('cmp-toolbar-global-style');
        if (barSel) barSel.value = nextStyle;
        NS.syncRulesUI();
        window.companionSaveConfig();
    };

    window.companionUpdateCategoryStyle = function (catId, val) {
        const cfg = NS.getConfig && NS.getConfig();
        if (!cfg) return;
        cfg.category_styles = cfg.category_styles || {};
        if (val) {
            cfg.category_styles[catId] = String(val);
        } else {
            delete cfg.category_styles[catId];
        }
        NS.syncRulesUI();
        window.companionSaveConfig();
    };

    window.companionUpdateRuleStyle = function (topic, val) {
        const cfg = NS.getConfig && NS.getConfig();
        if (!cfg || !cfg.rules || !cfg.rules[topic]) return;
        cfg.rules[topic].style_mode = val ? String(val) : null;
        NS.syncRulesUI();
        window.companionSaveConfig();
    };

    window.companionUpdateRuleTemplate = function (topic, val) {
        const cfg = NS.getConfig && NS.getConfig();
        if (!cfg || !cfg.rules || !cfg.rules[topic]) return;
        cfg.rules[topic].fallback_template = String(val || '').trim();
        window.companionSaveConfig();
    };
})();
