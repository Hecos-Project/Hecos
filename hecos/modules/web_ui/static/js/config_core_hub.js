/**
 * config_core_hub.js
 * CONFIG HUB ENGINE — renders the filter category bar, tab bar, and wall view.
 * Sub-modules: config_core_hub_meta.js, config_core_hub_pagination.js,
 *              config_core_hub_kb.js, config_core_hub_tooltips.js
 */

function renderFilterTabs() {
    const container = document.getElementById('config-filter-tabs');
    const hub       = window.CONFIG_HUB;
    if (!container || !hub) return;

    const t = window._hubT;
    const activeType = window.activeTypeFilter || 'ALL';
    const activeCat  = (!window.activeCategoryFilter || window.activeCategoryFilter === 'ALL')
        ? 'ALL'
        : ((typeof window.normalizeHubCategory === 'function') ? window.normalizeHubCategory(window.activeCategoryFilter) : window.activeCategoryFilter);
    window.activeCategoryFilter = activeCat;

    // Localize static rail chrome
    const catHeading  = document.getElementById('hub-rail-cat-heading');
    const typeHeading = document.getElementById('hub-rail-type-heading');
    const typeReset   = document.getElementById('hub-rail-type-reset');
    const collapseBtn = document.getElementById('hub-rail-collapse-btn');
    const centerWrap  = document.getElementById('hub-control-center');
    const isRailCollapsed = !!(centerWrap && centerWrap.classList.contains('rail-collapsed'));

    if (catHeading)  catHeading.textContent  = t('hub_rail_categories', 'Categories');
    if (typeHeading) typeHeading.textContent = t('hub_rail_tech_type', 'Technical Type');
    if (typeReset) {
        typeReset.textContent = t('hub_rail_reset', 'Reset');
        typeReset.style.display = (activeType !== 'ALL') ? 'inline-block' : 'none';
    }
    if (collapseBtn) {
        collapseBtn.title = isRailCollapsed
            ? t('hub_rail_expand', 'Expand sidebar')
            : t('hub_rail_collapse', 'Collapse sidebar');
        collapseBtn.innerHTML = `<i class="fas ${isRailCollapsed ? 'fa-angles-right' : 'fa-angles-left'}"></i>`;
    }

    const allVisible = window._hubGetVisibleModules(hub);
    const totalCounts = {};
    allVisible.forEach(m => { totalCounts[m.cat] = (totalCounts[m.cat] || 0) + 1; });

    const typeFiltered = (activeType === 'ALL')
        ? allVisible
        : allVisible.filter(m => window._hubResolveModuleTechType(m) === activeType);

    const counts = { ALL: typeFiltered.length };
    typeFiltered.forEach(m => { counts[m.cat] = (counts[m.cat] || 0) + 1; });

    const { newCats: _ftNewCats } = window.hpmGetNewCategories(allVisible);
    const inStandalonePm = !!(centerWrap && centerWrap.classList.contains('hub-standalone-manager'));

    const railPmBtn = document.getElementById('hub-rail-packages-btn');
    const railPmLbl = document.getElementById('hub-rail-packages-label');
    if (railPmLbl) railPmLbl.textContent = t('hub_mod_hpm_settings', 'Module Manager');
    if (railPmBtn) {
        railPmBtn.classList.toggle('active', inStandalonePm);
        railPmBtn.title = `${t('hub_mod_hpm_settings', 'Module Manager')} [F1]`;
    }

    const allCatsLabel = t('hub_rail_all_categories', 'All Categories');
    let html = `
        <button type="button" class="filter-btn ${(!inStandalonePm && activeCat === 'ALL') ? 'active' : ''}" data-filter-cat="ALL" onclick="setCategoryFilter('ALL')" title="${allCatsLabel} (${counts.ALL})">
            <span class="filter-btn-left"><i class="fas fa-layer-group"></i><span class="filter-btn-label">${allCatsLabel}</span></span>
            <span class="btn-badge">${counts.ALL}</span>
        </button>
    `;

    let nonEmptyCatCount = 0;
    Object.keys(hub.categories).forEach(catId => {
        if (!totalCounts[catId]) return;
        nonEmptyCatCount++;
        const cat         = hub.categories[catId];
        const activeClass = (!inStandalonePm && activeCat === catId) ? 'active' : '';
        const count       = counts[catId] || 0;
        const dimStyle    = (count === 0 && activeClass === '') ? ' style="opacity:0.48;"' : '';
        const _ftCatIsNew = _ftNewCats.has(catId);
        const catTitle    = t(cat.label, cat.fallback || catId);
        html += `
            <button type="button" class="filter-btn ${activeClass}" data-filter-cat="${catId}" onclick="setCategoryFilter('${catId}')" title="${catTitle} (${count})"${dimStyle}>
                <span class="filter-btn-left">${cat.icon}<span class="filter-btn-label">${catTitle}</span></span>
                <span class="btn-badge${_ftCatIsNew ? ' badge-new' : ''}">${count}</span>
            </button>
        `;
    });

    container.innerHTML = html;

    const catCountEl = document.getElementById('hub-rail-cat-count');
    if (catCountEl) catCountEl.textContent = String(nonEmptyCatCount);

    // Populate Technical Type Filter Chips inside the Rail
    const typeContainer = document.getElementById('config-type-filters');
    if (typeContainer && window.HPM_TYPE_META) {
        const presentTypes = new Map();
        allVisible.forEach(m => {
            const k = window._hubResolveModuleTechType(m);
            presentTypes.set(k, (presentTypes.get(k) || 0) + 1);
        });
        const sortedTypes = Array.from(presentTypes.keys()).sort((a, b) => {
            const oa = (window.HPM_TYPE_META[a] && window.HPM_TYPE_META[a].order) || 99;
            const ob = (window.HPM_TYPE_META[b] && window.HPM_TYPE_META[b].order) || 99;
            return oa - ob;
        });

        const allLabel = t('hub_filter_all', 'All');
        let tHtml = `<button type="button" class="type-filter-chip ${activeType === 'ALL' ? 'active' : ''}" onclick="setTypeFilter('ALL')">${allLabel}</button>`;
        sortedTypes.forEach(tKey => {
            const meta = window.HPM_TYPE_META[tKey] || window.HPM_TYPE_META.other;
            const shortLbl = meta.shortLabel || meta.label || tKey;
            const lbl = t(shortLbl, shortLbl);
            tHtml += `<button type="button" class="type-filter-chip ${activeType === tKey ? 'active' : ''}" onclick="setTypeFilter('${tKey}')" title="${t(meta.label || lbl, meta.label || lbl)} (${presentTypes.get(tKey)})">
                <i class="fas ${meta.icon}" style="color:${meta.color};font-size:10px;"></i>
                <span>${lbl}</span>
            </button>`;
        });
        typeContainer.innerHTML = tHtml;
    }
}

function _getCategoryPageWindow(catId, totalItems) {
    const pageSize   = window.hubGetCatPageSize(catId);
    const totalPages = Math.ceil(totalItems / pageSize);
    const curPage    = Math.max(1, Math.min(window.HUB_CAT_PAGES[catId] || 1, totalPages || 1));
    const isPag      = window.HUB_PAGINATED_CATS.has(catId);
    const pgStart    = (curPage - 1) * pageSize;
    return { pageSize, totalPages, curPage, isPag, pgStart, pgEnd: pgStart + pageSize };
}

function _renderHubCategoryBody(filteredModules, hub, catCounts, newPanels, newCats, isWall) {
    const t = window._hubT;
    let outHtml = '';
    let currentCat = null;
    let currentCatTitle = '';
    const idxMap = {};

    filteredModules.forEach(m => {
        if (m.cat !== currentCat) {
            if (currentCat !== null) outHtml += `</div></div>`;
            currentCat = m.cat;
            const catData   = hub.categories[currentCat] || { label: currentCat, fallback: currentCat, icon: '<i class="fas fa-folder-open"></i>' };
            currentCatTitle = t(catData.label, catData.fallback || currentCat);
            const isCollapsed = uiState.collapsedCategories.includes(currentCat);
            const catHasNew   = newCats.has(currentCat);
            const catTotal    = catCounts[currentCat] || 0;
            const pw          = _getCategoryPageWindow(currentCat, catTotal);
            window.HUB_CAT_PAGES[currentCat] = pw.curPage;
            const needsPag = pw.isPag || catTotal > 5;
            const pagHtml  = needsPag ? window.renderHubCatPagination(currentCat, pw.curPage, pw.totalPages, pw.isPag) : '';
            outHtml += `
                <div class="category-group ${isCollapsed ? 'collapsed' : ''}" data-cat-id="${currentCat}" data-cur-page="${pw.curPage}" data-total-pages="${pw.totalPages}">
                    <div class="category-header" onclick="toggleCategory('${currentCat}')">
                        <span class="cat-toggle">${isCollapsed ? '⊕' : '⊖'}</span>
                        <span class="cat-label">${catData.icon} ${currentCatTitle}</span>
                        <span class="cat-badge${catHasNew ? ' badge-new' : ''}">${catTotal}</span>
                        ${pagHtml}
                        <div class="cat-line"></div>
                    </div>
                    <div class="category-content${isWall ? '' : ' tabs'}">
            `;
        }

        idxMap[currentCat] = (idxMap[currentCat] === undefined) ? 0 : idxMap[currentCat] + 1;
        const mIdx = idxMap[currentCat];
        const pw   = _getCategoryPageWindow(currentCat, catCounts[currentCat] || 0);
        const visible = !pw.isPag || (mIdx >= pw.pgStart && mIdx < pw.pgEnd);
        if (!visible) return;

        const activeClass = (activeTab === m.id) ? 'active' : '';
        const primaryClass = (m.id === 'chat_ui' || m.id === 'companion') ? ' is-primary-card' : '';
        const icon        = window.getIconForModule(m.id, m.label, m.icon);
        const isNew       = newPanels.includes(m.id);
        const typeBadge   = window.hpmGetModuleTypeBadge(m, !isWall);

        if (isWall) {
            const badgeHtml = isNew ? `<div class="new-badge" style="position:absolute; top:8px; right:8px; background:var(--accent); color:white; font-size:9px; padding:2px 6px; border-radius:10px; font-weight:800; animation:hpmPulse 2s infinite; box-shadow:0 0 5px var(--accent);">NEW</div>` : '';
            outHtml += `
                <div class="module-card ${activeClass}${primaryClass}" data-mod-id="${m.id}" data-mod-cat="${currentCat}" onclick="showTab('${m.id}')" style="position:relative;">
                    ${badgeHtml}
                    ${typeBadge}
                    <div class="m-icon">${icon}</div>
                    <div class="m-label">${t(m.label, m.label)}</div>
                    <div class="m-cat">${currentCatTitle}</div>
                </div>
            `;
        } else {
            const badgeHtml = isNew ? `<span class="new-badge" style="margin-left:6px; background:var(--accent); color:white; font-size:9px; padding:2px 5px; border-radius:10px; font-weight:800; animation:hpmPulse 2s infinite;">NEW</span>` : '';
            outHtml += `<button type="button" class="tab ${activeClass}${primaryClass}" data-mod-id="${m.id}" data-mod-cat="${currentCat}" onclick="showTab('${m.id}')">${icon} ${t(m.label, m.label)} ${typeBadge} ${badgeHtml}</button>`;
        }
    });

    if (filteredModules.length > 0) outHtml += `</div></div>`;
    return outHtml;
}

window.injectIconsInPanel = function(specificId = null) {
    const hub = window.CONFIG_HUB;
    if (!hub) return;
    const modulesToProcess = specificId
        ? hub.modules.filter(m => m.id === specificId)
        : hub.modules;

    setTimeout(() => {
        modulesToProcess.forEach(m => {
            const panel = document.getElementById('tab-' + (specificId || m.id));
            if (!panel) return;
            const titles = panel.querySelectorAll('.card-title, .panel-title, .section-title');
            titles.forEach(title => {
                if (title.getAttribute('data-icon-injected')) return;
                if (title.querySelector('i[class*="fa-"], svg')) {
                    title.setAttribute('data-icon-injected', 'true');
                    return;
                }
                const icon = window.getIconForModule(m.id, m.label, m.icon);
                let cleanText = title.innerHTML.trim();

                cleanText = cleanText.replace(/^<i[^>]*><\/i>\s*/i, '');
                cleanText = cleanText.replace(/^[ \u00a9\u00ae\u2000-\u3300\ud83c\ud83d\ud83e\ud83f][\ufe00-\ufe0f]?\s*/u, '');
                cleanText = cleanText.replace(/^(✅|❌|⚠️|🧠|☁️|🛣️|🤖|🌉|🔊|⚙️|🧩|🛡️|🔒|⏳|💾|↺|📊|🎨|🔍|🛠️|📁|📝|🖼️|🌐|📷|🏠|❓|ℹ️|⚡)\s*/u, '');
                if (!cleanText || cleanText.length < 2) {
                    cleanText = window.t ? window.t(m.label) : m.label;
                }

                title.innerHTML = `${icon} ${cleanText}`;
                title.setAttribute('data-icon-injected', 'true');
            });
        });
    }, 200);
};

function renderConfigHub(mode = 'tabs') {
    const hub      = window.CONFIG_HUB;
    const tabsBar  = document.getElementById('config-tabs-bar');
    const wallArea = document.getElementById('config-wall');
    if (!tabsBar || !wallArea || !hub) return;

    const t = window._hubT;

    if (window.activeCategoryFilter === 'ALL') {
        wallArea.classList.add('is-all-mode');
        tabsBar.classList.add('is-all-mode');
    } else {
        wallArea.classList.remove('is-all-mode');
        tabsBar.classList.remove('is-all-mode');
    }

    const visibleModules = window._hubGetVisibleModules(hub);

    const normActiveCat = (!window.activeCategoryFilter || window.activeCategoryFilter === 'ALL')
        ? 'ALL'
        : ((typeof window.normalizeHubCategory === 'function') ? window.normalizeHubCategory(window.activeCategoryFilter) : window.activeCategoryFilter);
    window.activeCategoryFilter = normActiveCat;
    const activeType = window.activeTypeFilter || 'ALL';

    const filteredModules = visibleModules.filter(m => {
        const catOk  = (normActiveCat === 'ALL') || (m.cat === normActiveCat);
        const typeOk = (activeType === 'ALL') || (window._hubResolveModuleTechType(m) === activeType);
        return catOk && typeOk;
    });

    filteredModules.sort((a, b) => {
        const catA = hub.categories[a.cat] || { order: 99 };
        const catB = hub.categories[b.cat] || { order: 99 };
        if (catA.order !== catB.order) return catA.order - catB.order;
        const lblA = t(a.label, a.label);
        const lblB = t(b.label, b.label);
        return String(lblA).localeCompare(String(lblB));
    });

    window.injectIconsInPanel();

    const catCounts = {};
    filteredModules.forEach(m => { catCounts[m.cat] = (catCounts[m.cat] || 0) + 1; });

    const { newPanels, newCats } = window.hpmGetNewCategories(filteredModules);

    const emptyFilterHtml = (visibleModules.length > 0 && filteredModules.length === 0)
        ? `<div class="card" style="text-align:center; padding:32px 20px; color:var(--muted);">
               <div style="font-size:22px; color:var(--accent); margin-bottom:10px;"><i class="fas fa-filter-circle-xmark"></i></div>
               <div style="font-size:13px; margin-bottom:12px;">${t('hub_empty_filtered', 'No modules match the active filters.')}</div>
               <button type="button" class="btn btn-sm btn-secondary" onclick="setCategoryFilter('ALL'); setTypeFilter('ALL');">${t('hub_rail_reset', 'Reset')}</button>
           </div>`
        : '';

    tabsBar.innerHTML  = filteredModules.length > 0 ? _renderHubCategoryBody(filteredModules, hub, catCounts, newPanels, newCats, false) : emptyFilterHtml;
    wallArea.innerHTML = filteredModules.length > 0 ? _renderHubCategoryBody(filteredModules, hub, catCounts, newPanels, newCats, true) : emptyFilterHtml;

    renderFilterTabs();

    const defSel = document.getElementById('hub-default-page-size-select');
    if (defSel && window.HUB_DEFAULT_PAGE_SIZE) {
        defSel.value = String(window.HUB_DEFAULT_PAGE_SIZE);
    }
    if (typeof window.syncHubKbFocus === 'function') {
        window.syncHubKbFocus(false);
    }
    if (typeof window.initHubModuleTooltips === 'function') {
        window.initHubModuleTooltips();
    }
    if (window.HubPanelNav && typeof window.HubPanelNav.refresh === 'function') {
        window.HubPanelNav.refresh();
    }
}

window.renderConfigHub  = renderConfigHub;
window.renderFilterTabs = renderFilterTabs;
