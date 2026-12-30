/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_rules_pagination.js
 * Unified pagination for Proactive Companion's Granular Event Rule Matrix:
 *   1. Category-level pagination (paginate the category tabs/accordions themselves)
 *   2. Per-category event pagination (paginate events inside each category)
 *   3. Shared global default page size (5 / 10 / 15 / 20 / 25, default 5)
 *   4. Keyboard ArrowLeft / ArrowRight navigation for both levels.
 * Matches Central Hub's native card pagination classes and UX.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    const CATS_KEY = '__categories__';
    const ALLOWED_SIZES = [5, 10, 15, 20, 25];
    const LS_DEF_SIZE = 'hecos_cmp_default_page_size';
    const LS_CAT_SIZES = 'hecos_cmp_cat_per_page';
    const LS_PAG_CATS = 'hecos_cmp_paginated_cats';
    const LS_CATS_PAG_ON = 'hecos_cmp_cats_list_paginated';
    const LS_CATS_PAGE_SIZE = 'hecos_cmp_cats_list_page_size';

    function _clampSize(rawVal) {
        const val = parseInt(rawVal, 10);
        if (ALLOWED_SIZES.includes(val)) return val;
        if (!val || val <= 5) return 5;
        if (val <= 10) return 10;
        if (val <= 15) return 15;
        if (val <= 20) return 20;
        return 25;
    }

    let _defaultSize = (() => {
        try { return _clampSize(localStorage.getItem(LS_DEF_SIZE)); } catch (_) { return 5; }
    })();

    let _catSizes = (() => {
        try {
            const parsed = JSON.parse(localStorage.getItem(LS_CAT_SIZES) || '{}');
            if (!parsed || typeof parsed !== 'object') return {};
            const clean = {};
            Object.entries(parsed).forEach(([k, v]) => { clean[k] = _clampSize(v); });
            return clean;
        } catch (_) { return {}; }
    })();

    let _paginatedCats = (() => {
        try {
            const arr = JSON.parse(localStorage.getItem(LS_PAG_CATS) || '[]');
            return new Set(Array.isArray(arr) ? arr : []);
        } catch (_) { return new Set(); }
    })();

    let _catsListPaginated = (() => {
        try { return localStorage.getItem(LS_CATS_PAG_ON) === 'true'; } catch (_) { return false; }
    })();

    let _catsListSizeOverride = (() => {
        try {
            const raw = localStorage.getItem(LS_CATS_PAGE_SIZE);
            return raw ? _clampSize(raw) : null;
        } catch (_) { return null; }
    })();

    let _catsListPage = 1;
    let _catsListTotalPages = 1;
    const _catPages = {};
    let _activeKbTarget = null; // CATS_KEY or catId

    function _persistPaginatedCats() {
        try { localStorage.setItem(LS_PAG_CATS, JSON.stringify(Array.from(_paginatedCats))); } catch (_) {}
    }

    function _persistCatSizes() {
        try { localStorage.setItem(LS_CAT_SIZES, JSON.stringify(_catSizes)); } catch (_) {}
    }

    function _persistCatsListState() {
        try {
            localStorage.setItem(LS_CATS_PAG_ON, _catsListPaginated ? 'true' : 'false');
            if (_catsListSizeOverride) {
                localStorage.setItem(LS_CATS_PAGE_SIZE, String(_catsListSizeOverride));
            } else {
                localStorage.removeItem(LS_CATS_PAGE_SIZE);
            }
        } catch (_) {}
    }

    function _esc(s) {
        return (NS.escHtml || ((v) => String(v ?? '')))(s);
    }

    function getDefaultPageSize() {
        return _defaultSize;
    }

    function getCatPageSize(catId) {
        if (catId && _catSizes[catId]) return _catSizes[catId];
        return _defaultSize;
    }

    function getCatsListPageSize() {
        return _catsListSizeOverride || _defaultSize;
    }

    function isPaginated(catId) {
        return _paginatedCats.has(catId);
    }

    function isCategoriesPaginated() {
        return _catsListPaginated;
    }

    function setActiveKeyboardTarget(targetId) {
        _activeKbTarget = targetId || null;
        _syncKbHighlight();
    }

    function _syncKbHighlight() {
        if (typeof document === 'undefined' || !document.querySelectorAll) return;
        document.querySelectorAll('.cmp-cat-pag-wrap.is-kb-target, .cmp-cats-pag-wrap.is-kb-target').forEach((el) => {
            el.classList.remove('is-kb-target');
        });
        if (!_activeKbTarget) return;
        if (_activeKbTarget === CATS_KEY) {
            const el = document.querySelector('.cmp-cats-pag-wrap');
            if (el) el.classList.add('is-kb-target');
        } else {
            const el = document.querySelector(`.cmp-cat-pag-wrap[data-pag-cat="${CSS.escape(_activeKbTarget)}"]`);
            if (el) el.classList.add('is-kb-target');
        }
    }

    function _buildPagePillsHtml(curPage, totalPages, onClickFnExpr) {
        if (totalPages <= 5) {
            let out = '';
            for (let i = 1; i <= totalPages; i++) {
                out += `<button type="button" class="cat-page-pill ${curPage === i ? 'active' : ''}" onclick="event.stopPropagation(); ${onClickFnExpr(i)}">${i}</button>`;
            }
            return out;
        }
        const pages = [1];
        if (curPage > 3) pages.push('...');
        for (let i = Math.max(2, curPage - 1); i <= Math.min(totalPages - 1, curPage + 1); i++) {
            pages.push(i);
        }
        if (curPage < totalPages - 2) pages.push('...');
        pages.push(totalPages);
        return pages.map((p) => {
            if (p === '...') return `<span class="cat-page-dots" style="font-size:10px;color:var(--muted);padding:0 2px;">…</span>`;
            return `<button type="button" class="cat-page-pill ${curPage === p ? 'active' : ''}" onclick="event.stopPropagation(); ${onClickFnExpr(p)}">${p}</button>`;
        }).join('');
    }

    function _buildFullBarHtml(opts) {
        const {
            wrapClass,
            dataAttr,
            prefixHtml,
            curPage,
            totalPages,
            pageSize,
            hasOverride,
            prevExpr,
            nextExpr,
            pageExprFn,
            showAllExpr,
            sizeExpr,
            showAllTitle,
            sizeTitle,
            isKbActive,
        } = opts;

        const pills = _buildPagePillsHtml(curPage, totalPages, pageExprFn);
        const prevDisabled = curPage <= 1;
        const nextDisabled = curPage >= totalPages;
        const activeArrowStyle = 'border-color:var(--accent,#6c8cff) !important; color:var(--accent,#6c8cff) !important; background:rgba(var(--accent-rgb,108,140,255),0.14) !important; box-shadow:0 0 8px rgba(var(--accent-rgb,108,140,255),0.25) !important; cursor:pointer !important;';
        const disabledArrowStyle = 'opacity:0.25 !important; cursor:not-allowed !important; border-color:rgba(255,255,255,0.1) !important; color:var(--muted,#6b7280) !important; background:transparent !important; box-shadow:none !important;';

        return `
            <div class="cat-pagination-wrap ${wrapClass}${isKbActive ? ' is-kb-target' : ''}" ${dataAttr} onclick="event.stopPropagation()">
                ${prefixHtml || ''}
                <button type="button" class="cat-page-arrow-btn prev"
                    style="width:30px; height:26px; border-radius:8px; border:1.5px solid; ${prevDisabled ? disabledArrowStyle : activeArrowStyle} display:inline-flex; align-items:center; justify-content:center;"
                    onclick="event.stopPropagation(); ${prevExpr}" ${prevDisabled ? 'disabled' : ''}
                    title="Previous page (Left Arrow ←)">
                    <i class="fas fa-chevron-left" style="font-size:12px; font-weight:900; color:inherit;"></i>
                </button>
                <div class="cat-page-pills-pill">${pills}</div>
                <button type="button" class="cat-page-arrow-btn next"
                    style="width:30px; height:26px; border-radius:8px; border:1.5px solid; ${nextDisabled ? disabledArrowStyle : activeArrowStyle} display:inline-flex; align-items:center; justify-content:center;"
                    onclick="event.stopPropagation(); ${nextExpr}" ${nextDisabled ? 'disabled' : ''}
                    title="Next page (Right Arrow →)">
                    <i class="fas fa-chevron-right" style="font-size:12px; font-weight:900; color:inherit;"></i>
                </button>
                <button type="button" class="cat-show-all-btn"
                    onclick="event.stopPropagation(); ${showAllExpr}"
                    title="${_esc(showAllTitle)}">
                    Show All
                </button>
                <select class="cat-page-size-select cmp-cat-page-size-select"
                    onchange="event.stopPropagation(); ${sizeExpr}"
                    title="${_esc(sizeTitle)}">
                    <option value="default" ${!hasOverride ? 'selected' : ''}>Default (${_defaultSize})</option>
                    ${ALLOWED_SIZES.map((sz) => `<option value="${sz}" ${hasOverride && pageSize === sz ? 'selected' : ''}>${sz} / page</option>`).join('')}
                </select>
            </div>`;
    }

    // ── Per-Category Event Pagination ─────────────────────────────────────────

    function getPageWindow(catId, totalItems) {
        const pageSize = getCatPageSize(catId);
        const safeTotal = Math.max(0, Number(totalItems) || 0);
        const totalPages = Math.max(1, Math.ceil(safeTotal / pageSize));
        const curPage = Math.max(1, Math.min(_catPages[catId] || 1, totalPages));
        _catPages[catId] = curPage;
        const isPag = _paginatedCats.has(catId);
        const pgStart = (curPage - 1) * pageSize;
        return { pageSize, totalPages, curPage, isPag, pgStart, pgEnd: pgStart + pageSize };
    }

    function renderControlsHtml(catId, totalItems) {
        const pw = getPageWindow(catId, totalItems);
        const needsPag = pw.isPag || totalItems > 5;
        if (!needsPag) return '';

        const cid = _esc(catId);
        if (!pw.isPag) {
            const pageWord = pw.totalPages === 1 ? 'page' : 'pages';
            const countInfo = pw.totalPages > 1 ? ` (${pw.totalPages} ${pageWord})` : '';
            return `
                <button type="button" class="cat-activate-pag-btn cmp-cat-pag-btn is-icon-only" data-pag-cat="${cid}"
                    onclick="event.stopPropagation(); window.cmpCatTogglePagination('${cid}')"
                    aria-label="Paginate this category${countInfo}"
                    title="Paginate this category${countInfo} — use ← / → keys once paginated">
                    <i class="fas fa-layer-group" style="font-size:10px;"></i>
                </button>`;
        }

        return _buildFullBarHtml({
            wrapClass: 'cmp-cat-pag-wrap',
            dataAttr: `data-pag-cat="${cid}"`,
            prefixHtml: '',
            curPage: pw.curPage,
            totalPages: pw.totalPages,
            pageSize: pw.pageSize,
            hasOverride: Boolean(_catSizes[catId]),
            prevExpr: `window.cmpCatPage('${cid}', -1)`,
            nextExpr: `window.cmpCatPage('${cid}', 1)`,
            pageExprFn: (p) => `window.cmpCatSetPage('${cid}', ${p})`,
            showAllExpr: `window.cmpCatTogglePagination('${cid}')`,
            sizeExpr: `window.cmpSetCatPageSize('${cid}', this.value);`,
            showAllTitle: 'Show all events in this category (disable pagination)',
            sizeTitle: 'Events per page',
            isKbActive: _activeKbTarget === catId,
        });
    }

    function applyCategoryPaginationDOM(catEl, matchedItems) {
        if (!catEl) return;
        const catId = catEl.getAttribute('data-cat-id') || '';
        const list = Array.isArray(matchedItems) ? matchedItems : [];
        const pw = getPageWindow(catId, list.length);
        catEl.dataset.curPage = String(pw.curPage);
        catEl.dataset.totalPages = String(pw.totalPages);

        const host = catEl.querySelector(`.cmp-cat-pag-host[data-cat-pag="${CSS.escape(catId)}"]`);
        if (host) {
            host.innerHTML = renderControlsHtml(catId, list.length);
        }

        list.forEach((item, idx) => {
            const visible = !pw.isPag || (idx >= pw.pgStart && idx < pw.pgEnd);
            item.style.display = visible ? '' : 'none';
        });
    }

    // ── Categories-Level (Tabs/Accordions) Pagination ─────────────────────────

    function getCategoriesPageWindow(totalCategories) {
        const pageSize = getCatsListPageSize();
        const safeTotal = Math.max(0, Number(totalCategories) || 0);
        const totalPages = Math.max(1, Math.ceil(safeTotal / pageSize));
        _catsListTotalPages = totalPages;
        _catsListPage = Math.max(1, Math.min(_catsListPage || 1, totalPages));
        const pgStart = (_catsListPage - 1) * pageSize;
        return {
            pageSize,
            totalPages,
            curPage: _catsListPage,
            isPag: _catsListPaginated,
            pgStart,
            pgEnd: pgStart + pageSize,
        };
    }

    function renderCategoriesControlsHtml(totalCategories) {
        const pw = getCategoriesPageWindow(totalCategories);
        const needsPag = pw.isPag || totalCategories > 5;
        if (!needsPag) return '';

        if (!pw.isPag) {
            const pageWord = pw.totalPages === 1 ? 'page' : 'pages';
            const countInfo = pw.totalPages > 1 ? ` (${pw.totalPages} ${pageWord})` : '';
            return `
                <button type="button" class="cat-activate-pag-btn cmp-cats-pag-btn"
                    onclick="event.stopPropagation(); window.cmpCatsTogglePagination()"
                    title="Paginate category tabs (use ← / → keys once paginated)">
                    <i class="fas fa-layer-group" style="font-size:9px;"></i> Paginate Tabs${countInfo}
                </button>`;
        }

        return _buildFullBarHtml({
            wrapClass: 'cmp-cats-pag-wrap',
            dataAttr: `data-pag-cats="1"`,
            prefixHtml: `<span class="cmp-cats-pag-lbl" title="Paginating category tabs (${totalCategories} visible categories) — use Left/Right Arrow keys">Tabs:</span>`,
            curPage: pw.curPage,
            totalPages: pw.totalPages,
            pageSize: pw.pageSize,
            hasOverride: Boolean(_catsListSizeOverride),
            prevExpr: `window.cmpCatsPage(-1)`,
            nextExpr: `window.cmpCatsPage(1)`,
            pageExprFn: (p) => `window.cmpCatsSetPage(${p})`,
            showAllExpr: `window.cmpCatsTogglePagination()`,
            sizeExpr: `window.cmpSetCatsPageSize(this.value);`,
            showAllTitle: 'Show all category tabs (disable category pagination)',
            sizeTitle: 'Categories per page',
            isKbActive: _activeKbTarget === CATS_KEY,
        });
    }

    function applyCategoriesListPaginationDOM(visibleCatEls) {
        const list = Array.isArray(visibleCatEls) ? visibleCatEls : [];
        const pw = getCategoriesPageWindow(list.length);

        const host = document.getElementById('cmp-cats-pag-host');
        if (host) {
            host.innerHTML = renderCategoriesControlsHtml(list.length);
        }

        list.forEach((catEl, idx) => {
            const inSlice = !pw.isPag || (idx >= pw.pgStart && idx < pw.pgEnd);
            catEl.style.display = inSlice ? '' : 'none';
        });

        _syncKbHighlight();
    }

    // ── Actions & Refresh ─────────────────────────────────────────────────────

    function _ensureCategoryExpanded(catId) {
        if (typeof NS.isCategoryOpen === 'function' && !NS.isCategoryOpen(catId) && typeof window.companionToggleRuleCategory === 'function') {
            window.companionToggleRuleCategory(catId);
        }
    }

    function _refreshDOM() {
        if (typeof NS.applyRulesFilterDOM === 'function') {
            NS.applyRulesFilterDOM();
        }
    }

    window.cmpCatTogglePagination = function (catId) {
        if (!catId) return;
        if (_paginatedCats.has(catId)) {
            _paginatedCats.delete(catId);
            if (_activeKbTarget === catId) {
                _activeKbTarget = _catsListPaginated ? CATS_KEY : null;
            }
        } else {
            _paginatedCats.add(catId);
            if (!_catPages[catId]) _catPages[catId] = 1;
            _activeKbTarget = catId;
            _ensureCategoryExpanded(catId);
        }
        _persistPaginatedCats();
        _refreshDOM();
    };

    window.cmpCatPage = function (catId, delta) {
        if (!catId) return;
        if (!_paginatedCats.has(catId)) {
            _paginatedCats.add(catId);
            _persistPaginatedCats();
        }
        _activeKbTarget = catId;
        _ensureCategoryExpanded(catId);
        const cur = _catPages[catId] || 1;
        const grp = document.querySelector(`.cmp-cat-group[data-cat-id="${CSS.escape(catId)}"]`);
        const maxP = grp ? (parseInt(grp.dataset.totalPages, 10) || 999) : 999;
        _catPages[catId] = Math.max(1, Math.min(maxP, cur + Number(delta || 0)));
        _refreshDOM();
    };

    window.cmpCatSetPage = function (catId, page) {
        if (!catId) return;
        if (!_paginatedCats.has(catId)) {
            _paginatedCats.add(catId);
            _persistPaginatedCats();
        }
        _activeKbTarget = catId;
        _ensureCategoryExpanded(catId);
        _catPages[catId] = Math.max(1, parseInt(page, 10) || 1);
        _refreshDOM();
    };

    window.cmpSetCatPageSize = function (catId, size) {
        if (!catId) return;
        if (size === 'default') {
            delete _catSizes[catId];
        } else {
            _catSizes[catId] = _clampSize(size);
        }
        _catPages[catId] = 1;
        _activeKbTarget = catId;
        _persistCatSizes();
        _refreshDOM();
    };

    window.cmpCatsTogglePagination = function () {
        _catsListPaginated = !_catsListPaginated;
        if (_catsListPaginated) {
            _catsListPage = 1;
            _activeKbTarget = CATS_KEY;
        } else if (_activeKbTarget === CATS_KEY) {
            _activeKbTarget = null;
        }
        _persistCatsListState();
        _refreshDOM();
    };

    window.cmpCatsPage = function (delta) {
        if (!_catsListPaginated) {
            _catsListPaginated = true;
            _persistCatsListState();
        }
        _activeKbTarget = CATS_KEY;
        _catsListPage = Math.max(1, Math.min(_catsListTotalPages || 1, (_catsListPage || 1) + Number(delta || 0)));
        _refreshDOM();
    };

    window.cmpCatsSetPage = function (page) {
        if (!_catsListPaginated) {
            _catsListPaginated = true;
            _persistCatsListState();
        }
        _activeKbTarget = CATS_KEY;
        _catsListPage = Math.max(1, Math.min(_catsListTotalPages || 1, parseInt(page, 10) || 1));
        _refreshDOM();
    };

    window.cmpSetCatsPageSize = function (size) {
        if (size === 'default') {
            _catsListSizeOverride = null;
        } else {
            _catsListSizeOverride = _clampSize(size);
        }
        _catsListPage = 1;
        _activeKbTarget = CATS_KEY;
        _persistCatsListState();
        _refreshDOM();
    };

    window.cmpSetDefaultPageSize = function (size) {
        _defaultSize = _clampSize(size);
        try { localStorage.setItem(LS_DEF_SIZE, String(_defaultSize)); } catch (_) {}
        const sel = document.getElementById('cmp-default-page-size-select');
        if (sel) sel.value = String(_defaultSize);
        _refreshDOM();
    };

    // ── Keyboard ArrowLeft / ArrowRight Navigation ────────────────────────────

    function _isEditableElement(el) {
        if (!el) return false;
        const tag = String(el.tagName || '').toUpperCase();
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return true;
        if (el.isContentEditable) return true;
        return false;
    }

    function _isCompanionEventsVisible() {
        const tab = document.getElementById('tab-companion');
        if (!tab || tab.offsetParent === null) return false;
        const pane = document.getElementById('cmp-tab-pane-events');
        if (!pane || !pane.classList.contains('is-active') || pane.offsetParent === null) return false;
        // Never hijack arrows when a modal/overlay is open
        const blocking = document.querySelector(
            '.hecos-modal-bg, .modal.open, #hdcs-overlay[style*="display: flex"], #hdcs-overlay.open, [role="dialog"]:not([aria-hidden="true"])'
        );
        if (blocking && blocking.offsetParent !== null) return false;
        return true;
    }

    function _isCatGroupPaginatedAndOpen(catId) {
        if (!catId || !_paginatedCats.has(catId)) return false;
        const grp = document.querySelector(`.cmp-cat-group[data-cat-id="${CSS.escape(catId)}"]`);
        if (!grp || grp.style.display === 'none' || grp.classList.contains('is-collapsed')) return false;
        return (parseInt(grp.dataset.totalPages, 10) || 1) > 1;
    }

    function _resolveKeyboardTarget() {
        // 1. Honor explicit active target if it is currently paginated & has >1 page
        if (_activeKbTarget === CATS_KEY && _catsListPaginated && _catsListTotalPages > 1) {
            return CATS_KEY;
        }
        if (_activeKbTarget && _activeKbTarget !== CATS_KEY && _isCatGroupPaginatedAndOpen(_activeKbTarget)) {
            return _activeKbTarget;
        }

        // 2. Otherwise prefer an open paginated category with >1 page
        const openPagCats = Array.from(document.querySelectorAll('.cmp-cat-group[data-cat-id]')).filter((grp) => {
            const cid = grp.getAttribute('data-cat-id');
            return cid && _paginatedCats.has(cid)
                && grp.style.display !== 'none'
                && !grp.classList.contains('is-collapsed')
                && (parseInt(grp.dataset.totalPages, 10) || 1) > 1;
        });
        if (openPagCats.length === 1) {
            return openPagCats[0].getAttribute('data-cat-id');
        }

        // 3. Otherwise paginate category tabs if active & >1 page
        if (_catsListPaginated && _catsListTotalPages > 1) {
            return CATS_KEY;
        }

        // 4. Fallback to first open paginated category
        if (openPagCats.length > 0) {
            return openPagCats[0].getAttribute('data-cat-id');
        }
        return null;
    }

    function _handleKeydown(e) {
        if (!e || (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight')) return;
        if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return;
        if (_isEditableElement(e.target) || _isEditableElement(document.activeElement)) return;
        if (!_isCompanionEventsVisible()) return;

        const target = _resolveKeyboardTarget();
        if (!target) return;

        const delta = e.key === 'ArrowRight' ? 1 : -1;
        e.preventDefault();
        if (target === CATS_KEY) {
            window.cmpCatsPage(delta);
        } else {
            window.cmpCatPage(target, delta);
        }
    }

    if (typeof document !== 'undefined' && !window._cmpRulesPagKbBound) {
        window._cmpRulesPagKbBound = true;
        document.addEventListener('keydown', _handleKeydown);
    }

    NS.RulesPagination = {
        CATS_KEY,
        ALLOWED_SIZES,
        getDefaultPageSize,
        getCatPageSize,
        getCatsListPageSize,
        isPaginated,
        isCategoriesPaginated,
        setActiveKeyboardTarget,
        getPageWindow,
        getCategoriesPageWindow,
        renderControlsHtml,
        renderCategoriesControlsHtml,
        applyCategoryPaginationDOM,
        applyCategoriesListPaginationDOM,
        _resolveKeyboardTarget,
        _handleKeydown,
    };
})();
