/**
 * config_core_hub_pagination.js
 * Hub Category Pagination state persistence, dynamic stylesheet injection,
 * and pagination control bar rendering.
 */

const _ALLOWED_HUB_PAGE_SIZES = [5, 10, 15, 20, 25];

function _clampHubPageSize(rawVal) {
    const val = parseInt(rawVal, 10);
    if (_ALLOWED_HUB_PAGE_SIZES.includes(val)) return val;
    if (!val || val <= 5) return 5;
    if (val <= 10) return 10;
    if (val <= 15) return 15;
    if (val <= 20) return 20;
    return 25;
}

const _rawDefSize = localStorage.getItem('hub_default_page_size') || localStorage.getItem('hub_cat_page_size');
let _savedDefPageSize = parseInt(_rawDefSize, 10);
if (!_savedDefPageSize || !_ALLOWED_HUB_PAGE_SIZES.includes(_savedDefPageSize)) {
    _savedDefPageSize = _clampHubPageSize(_savedDefPageSize);
    try { localStorage.setItem('hub_default_page_size', _savedDefPageSize); } catch (e) {}
}
window.HUB_DEFAULT_PAGE_SIZE = _savedDefPageSize;
window.HUB_CAT_PAGE_SIZE = window.HUB_DEFAULT_PAGE_SIZE; // backward-compat

let _savedCatPerPage = {};
try {
    _savedCatPerPage = JSON.parse(localStorage.getItem('hub_cat_per_page') || '{}');
    let dirty = false;
    for (const [k, v] of Object.entries(_savedCatPerPage)) {
        if (!_ALLOWED_HUB_PAGE_SIZES.includes(v)) {
            _savedCatPerPage[k] = _clampHubPageSize(v);
            dirty = true;
        }
    }
    if (dirty) {
        localStorage.setItem('hub_cat_per_page', JSON.stringify(_savedCatPerPage));
    }
} catch (e) {}
window.HUB_CAT_PER_PAGE = _savedCatPerPage;

window.hubGetCatPageSize = function(catId) {
    if (window.HUB_CAT_PER_PAGE && window.HUB_CAT_PER_PAGE[catId]) {
        return window.HUB_CAT_PER_PAGE[catId];
    }
    return window.HUB_DEFAULT_PAGE_SIZE || 5;
};

window.hubSetDefaultPageSize = function(size) {
    size = parseInt(size, 10);
    if (isNaN(size) || size < 5) size = 5;
    if (size > 100) size = 100;
    window.HUB_DEFAULT_PAGE_SIZE = size;
    window.HUB_CAT_PAGE_SIZE = size;
    try { localStorage.setItem('hub_default_page_size', size); } catch (e) {}
    const sel = document.getElementById('hub-default-page-size-select');
    if (sel) sel.value = String(size);
    if (typeof window.renderConfigHub === 'function') window.renderConfigHub();
};

window.hubSetCatPageSize = function(catId, size) {
    if (size === 'default') {
        delete window.HUB_CAT_PER_PAGE[catId];
    } else {
        size = parseInt(size, 10);
        if (!isNaN(size) && size >= 5) {
            window.HUB_CAT_PER_PAGE[catId] = size;
        }
    }
    try { localStorage.setItem('hub_cat_per_page', JSON.stringify(window.HUB_CAT_PER_PAGE)); } catch (e) {}
    if (typeof window.renderConfigHub === 'function') window.renderConfigHub();
};

// Backward-compat bridge
window.hubSetPageSize = function(size) {
    window.hubSetDefaultPageSize(size);
};

if (!window.HUB_CAT_PAGES) window.HUB_CAT_PAGES = {};
window.HUB_LAST_ACTIVE_CAT = null;

let _savedPagCats = [];
try { _savedPagCats = JSON.parse(localStorage.getItem('hub_paginated_cats') || '[]'); } catch (e) {}
window.HUB_PAGINATED_CATS = new Set(_savedPagCats);

function _persistPaginatedCats() {
    try {
        localStorage.setItem('hub_paginated_cats', JSON.stringify(Array.from(window.HUB_PAGINATED_CATS)));
    } catch (e) {}
}

window.hubCatTogglePagination = function(catId) {
    window.HUB_LAST_ACTIVE_CAT = catId;
    if (window.HUB_PAGINATED_CATS.has(catId)) {
        window.HUB_PAGINATED_CATS.delete(catId);
    } else {
        window.HUB_PAGINATED_CATS.add(catId);
        if (!window.HUB_CAT_PAGES[catId]) window.HUB_CAT_PAGES[catId] = 1;
    }
    _persistPaginatedCats();
    if (typeof window.renderConfigHub === 'function') window.renderConfigHub();
};

window.hubCatPage = function(catId, delta) {
    window.HUB_LAST_ACTIVE_CAT = catId;
    if (!window.HUB_PAGINATED_CATS.has(catId)) {
        window.HUB_PAGINATED_CATS.add(catId);
        _persistPaginatedCats();
    }
    const cur = window.HUB_CAT_PAGES[catId] || 1;
    const grp = document.querySelector(`.category-group[data-cat-id="${catId}"]`);
    const maxP = grp ? (parseInt(grp.dataset.totalPages, 10) || 999) : 999;
    window.HUB_CAT_PAGES[catId] = Math.max(1, Math.min(maxP, cur + delta));
    if (typeof window.renderConfigHub === 'function') window.renderConfigHub();
};

window.hubCatSetPage = function(catId, page) {
    window.HUB_LAST_ACTIVE_CAT = catId;
    if (!window.HUB_PAGINATED_CATS.has(catId)) {
        window.HUB_PAGINATED_CATS.add(catId);
        _persistPaginatedCats();
    }
    window.HUB_CAT_PAGES[catId] = Math.max(1, parseInt(page, 10) || 1);
    if (typeof window.renderConfigHub === 'function') window.renderConfigHub();
};

// Self-contained dynamic stylesheet injection for pagination & keyboard focus ring
(function ensureHubPaginationStyles() {
    if (document.getElementById('hub-cat-pagination-dyn-css')) return;
    const st = document.createElement('style');
    st.id = 'hub-cat-pagination-dyn-css';
    st.textContent = `
        .btn-badge.badge-new, .cat-badge.badge-new {
            background: var(--accent, #6c8cff) !important;
            color: #ffffff !important;
            border-color: var(--accent, #6c8cff) !important;
            font-weight: 800 !important;
            box-shadow: 0 0 8px rgba(var(--accent-rgb, 108, 140, 255), 0.6) !important;
            animation: hubBadgeNewPulse 2s ease-in-out infinite !important;
        }
        @keyframes hubBadgeNewPulse {
            0%, 100% {
                box-shadow: 0 0 0 0 rgba(var(--accent-rgb, 108, 140, 255), 0.7), 0 0 8px rgba(var(--accent-rgb, 108, 140, 255), 0.4);
                transform: scale(1);
            }
            50% {
                box-shadow: 0 0 0 3px rgba(var(--accent-rgb, 108, 140, 255), 0), 0 0 12px rgba(var(--accent-rgb, 108, 140, 255), 0.85);
                transform: scale(1.1);
            }
        }
        .cat-pagination-wrap {
            display: inline-flex !important;
            align-items: center !important;
            gap: 8px !important;
            margin-left: 12px !important;
            user-select: none !important;
            z-index: 2 !important;
            flex-shrink: 0 !important;
        }
        .cat-page-arrow-btn {
            width: 32px !important;
            height: 28px !important;
            min-width: 32px !important;
            border-radius: 8px !important;
            border: 1.5px solid var(--accent, #6c8cff) !important;
            background: rgba(var(--accent-rgb, 108, 140, 255), 0.14) !important;
            color: var(--accent, #6c8cff) !important;
            font-size: 13px !important;
            font-weight: 900 !important;
            cursor: pointer !important;
            display: inline-flex !important;
            align-items: center !important;
            justify-content: center !important;
            transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1) !important;
            box-shadow: 0 0 8px rgba(var(--accent-rgb, 108, 140, 255), 0.25) !important;
            flex-shrink: 0 !important;
            padding: 0 !important;
            outline: none !important;
        }
        .cat-page-arrow-btn i {
            color: var(--accent, #6c8cff) !important;
            font-size: 13px !important;
            font-weight: 900 !important;
            transition: color 0.2s ease !important;
        }
        .cat-page-arrow-btn:hover:not(:disabled) {
            background: var(--accent, #6c8cff) !important;
            color: #ffffff !important;
            border-color: var(--accent, #6c8cff) !important;
            box-shadow: 0 0 14px rgba(var(--accent-rgb, 108, 140, 255), 0.6) !important;
            transform: scale(1.08) !important;
        }
        .cat-page-arrow-btn:hover:not(:disabled) i {
            color: #ffffff !important;
        }
        .cat-page-arrow-btn:active:not(:disabled) {
            transform: scale(0.95) !important;
        }
        .cat-page-arrow-btn:disabled {
            opacity: 0.22 !important;
            cursor: not-allowed !important;
            border-color: rgba(255, 255, 255, 0.1) !important;
            color: var(--muted, #6b7280) !important;
            box-shadow: none !important;
            background: transparent !important;
            pointer-events: none !important;
        }
        .cat-page-arrow-btn:disabled i {
            color: var(--muted, #6b7280) !important;
        }
        .cat-page-pills-pill {
            display: inline-flex !important;
            align-items: center !important;
            gap: 3px !important;
            background: var(--bg3, #1c2033) !important;
            padding: 2px 6px !important;
            border-radius: 14px !important;
            border: 1px solid var(--border, #252b46) !important;
            height: 28px !important;
            box-sizing: border-box !important;
        }
        .cat-page-pill {
            background: transparent !important;
            border: 1px solid transparent !important;
            color: var(--muted, #6b7280) !important;
            font-size: 11px !important;
            font-weight: 700 !important;
            min-width: 20px !important;
            height: 20px !important;
            border-radius: 10px !important;
            cursor: pointer !important;
            display: inline-flex !important;
            align-items: center !important;
            justify-content: center !important;
            padding: 0 5px !important;
            transition: all 0.15s ease !important;
        }
        .cat-page-pill:hover:not(.active) {
            color: var(--text, #e2e8f0) !important;
            background: rgba(255, 255, 255, 0.08) !important;
        }
        .cat-page-pill.active {
            background: var(--accent, #6c8cff) !important;
            color: #ffffff !important;
            border-color: var(--accent, #6c8cff) !important;
            box-shadow: 0 0 8px rgba(var(--accent-rgb, 108, 140, 255), 0.45) !important;
        }
        .cat-show-all-btn {
            background: transparent !important;
            border: 1.5px solid rgba(var(--accent-rgb, 108, 140, 255), 0.45) !important;
            color: var(--accent, #6c8cff) !important;
            font-size: 10px !important;
            font-weight: 700 !important;
            text-transform: uppercase !important;
            letter-spacing: 0.5px !important;
            padding: 0 10px !important;
            border-radius: 8px !important;
            cursor: pointer !important;
            transition: all 0.2s ease !important;
            white-space: nowrap !important;
            height: 28px !important;
            display: inline-flex !important;
            align-items: center !important;
        }
        .cat-show-all-btn:hover {
            background: rgba(var(--accent-rgb, 108, 140, 255), 0.2) !important;
            border-color: var(--accent, #6c8cff) !important;
            color: #ffffff !important;
            box-shadow: 0 0 10px rgba(var(--accent-rgb, 108, 140, 255), 0.4) !important;
        }
        .cat-page-size-select {
            background: var(--bg2, #141726) !important;
            border: 1px solid var(--border, #252b46) !important;
            color: var(--muted, #6b7280) !important;
            font-size: 10.5px !important;
            font-weight: 700 !important;
            padding: 0 6px !important;
            border-radius: 8px !important;
            height: 28px !important;
            cursor: pointer !important;
            outline: none !important;
            transition: all 0.2s ease !important;
        }
        .cat-page-size-select:hover {
            border-color: var(--accent, #6c8cff) !important;
            color: var(--text, #e2e8f0) !important;
        }
        .cat-activate-pag-btn {
            display: inline-flex !important;
            align-items: center !important;
            gap: 5px !important;
            margin-left: 10px !important;
            padding: 3px 9px !important;
            background: rgba(var(--accent-rgb, 108, 140, 255), 0.08) !important;
            border: 1px dashed rgba(var(--accent-rgb, 108, 140, 255), 0.4) !important;
            border-radius: 8px !important;
            color: var(--accent, #6c8cff) !important;
            font-size: 10px !important;
            font-weight: 700 !important;
            letter-spacing: 0.3px !important;
            cursor: pointer !important;
            transition: all 0.2s ease !important;
            user-select: none !important;
            height: 24px !important;
        }
        .cat-activate-pag-btn:hover {
            background: rgba(var(--accent-rgb, 108, 140, 255), 0.18) !important;
            border-style: solid !important;
            border-color: var(--accent, #6c8cff) !important;
            box-shadow: 0 0 8px rgba(var(--accent-rgb, 108, 140, 255), 0.35) !important;
        }
        /* ── Hub 2D Keyboard Focus Ring (.hub-kb-focus) ── */
        .filter-btn.hub-kb-focus {
            outline: 2px solid var(--accent, #6c8cff) !important;
            outline-offset: 2px !important;
            box-shadow: 0 0 0 4px rgba(var(--accent-rgb, 108, 140, 255), 0.25), 0 0 14px rgba(var(--accent-rgb, 108, 140, 255), 0.5) !important;
            color: var(--text, #e2e8f0) !important;
            transform: translateY(-1px) !important;
            position: relative !important;
            z-index: 5 !important;
        }
        .cat-pagination-wrap.hub-kb-focus,
        .cat-activate-pag-btn.hub-kb-focus,
        .category-header.hub-kb-focus {
            outline: 2px solid var(--accent, #6c8cff) !important;
            outline-offset: 2px !important;
            border-radius: 10px !important;
            box-shadow: 0 0 0 3px rgba(var(--accent-rgb, 108, 140, 255), 0.25), 0 0 12px rgba(var(--accent-rgb, 108, 140, 255), 0.45) !important;
        }
        .module-card.hub-kb-focus,
        button.tab.hub-kb-focus {
            outline: 2px solid var(--accent, #6c8cff) !important;
            outline-offset: 2px !important;
            border-color: var(--accent, #6c8cff) !important;
            background: var(--bg3, #1c2033) !important;
            color: var(--text, #e2e8f0) !important;
            box-shadow: 0 0 0 4px rgba(var(--accent-rgb, 108, 140, 255), 0.25), 0 6px 18px rgba(var(--accent-rgb, 108, 140, 255), 0.35) !important;
            transform: translateY(-3px) !important;
            z-index: 5 !important;
        }
    `;
    if (document.head) document.head.appendChild(st);
})();

window.renderHubCatPagination = function(catId, page, totalPages, isPaginated) {
    const t = window._hubT;
    const defaultSize = window.HUB_DEFAULT_PAGE_SIZE || 5;
    const hasOverride = !!(window.HUB_CAT_PER_PAGE && window.HUB_CAT_PER_PAGE[catId]);
    const catPageSize = window.hubGetCatPageSize(catId);
    const pageLabel   = t('hub_page', 'page');
    const safeTotalPages = Math.max(1, totalPages || 1);

    if (!isPaginated) {
        const pageWord = safeTotalPages === 1 ? t('hub_page', 'page') : t('hub_pages', 'pages');
        const countInfo = safeTotalPages > 1 ? ` (${safeTotalPages} ${pageWord})` : '';
        return `
            <button type="button" class="cat-activate-pag-btn" data-pag-cat="${catId}" onclick="event.stopPropagation(); hubCatTogglePagination('${catId}')" title="${t('hub_paginate_cat_tip', 'Paginate this category')}">
                <i class="fas fa-layer-group" style="font-size:9px;"></i> ${t('hub_paginate', 'Paginate')}${countInfo}
            </button>
        `;
    }

    let pills = '';
    if (safeTotalPages <= 5) {
        for (let i = 1; i <= safeTotalPages; i++) {
            pills += `<button type="button" class="cat-page-pill ${page === i ? 'active' : ''}" onclick="event.stopPropagation(); hubCatSetPage('${catId}', ${i})">${i}</button>`;
        }
    } else {
        const pages = [1];
        if (page > 3) pages.push('...');
        for (let i = Math.max(2, page - 1); i <= Math.min(safeTotalPages - 1, page + 1); i++) {
            pages.push(i);
        }
        if (page < safeTotalPages - 2) pages.push('...');
        pages.push(safeTotalPages);

        pills = pages.map(p => {
            if (p === '...') return `<span class="cat-page-dots" style="font-size:10px;color:var(--muted);padding:0 2px;">…</span>`;
            return `<button type="button" class="cat-page-pill ${page === p ? 'active' : ''}" onclick="event.stopPropagation(); hubCatSetPage('${catId}', ${p})">${p}</button>`;
        }).join('');
    }

    const prevDisabled = page <= 1;
    const nextDisabled = page >= safeTotalPages;
    const activeArrowStyle = 'border-color:var(--accent,#6c8cff) !important; color:var(--accent,#6c8cff) !important; background:rgba(var(--accent-rgb,108,140,255),0.14) !important; box-shadow:0 0 8px rgba(var(--accent-rgb,108,140,255),0.25) !important; cursor:pointer !important;';
    const disabledArrowStyle = 'opacity:0.25 !important; cursor:not-allowed !important; border-color:rgba(255,255,255,0.1) !important; color:var(--muted,#6b7280) !important; background:transparent !important; box-shadow:none !important;';

    return `
        <div class="cat-pagination-wrap" data-pag-cat="${catId}" onclick="event.stopPropagation()">
            <button type="button" class="cat-page-arrow-btn prev" style="width:32px; height:28px; border-radius:8px; border:1.5px solid; ${prevDisabled ? disabledArrowStyle : activeArrowStyle} display:inline-flex; align-items:center; justify-content:center;" onclick="event.stopPropagation(); hubCatPage('${catId}', -1)" ${prevDisabled ? 'disabled' : ''} title="${t('hub_prev_page', 'Previous page (Left Arrow)')}">
                <i class="fas fa-chevron-left" style="font-size:13px; font-weight:900; color:inherit;"></i>
            </button>
            <div class="cat-page-pills-pill">
                ${pills}
            </div>
            <button type="button" class="cat-page-arrow-btn next" style="width:32px; height:28px; border-radius:8px; border:1.5px solid; ${nextDisabled ? disabledArrowStyle : activeArrowStyle} display:inline-flex; align-items:center; justify-content:center;" onclick="event.stopPropagation(); hubCatPage('${catId}', 1)" ${nextDisabled ? 'disabled' : ''} title="${t('hub_next_page', 'Next page (Right Arrow)')}">
                <i class="fas fa-chevron-right" style="font-size:13px; font-weight:900; color:inherit;"></i>
            </button>
            <button type="button" class="cat-show-all-btn" onclick="event.stopPropagation(); hubCatTogglePagination('${catId}')" title="${t('hub_show_all_tip', 'Show all cards (disable pagination)')}">
                ${t('hub_show_all', 'Show All')}
            </button>
            <select class="cat-page-size-select" onchange="event.stopPropagation(); hubSetCatPageSize('${catId}', this.value);" title="${t('hub_cards_per_page', 'Cards per page')}">
                <option value="default" ${!hasOverride ? 'selected' : ''}>Default (${defaultSize})</option>
                <option value="5" ${hasOverride && catPageSize === 5 ? 'selected' : ''}>5 / ${pageLabel}</option>
                <option value="10" ${hasOverride && catPageSize === 10 ? 'selected' : ''}>10 / ${pageLabel}</option>
                <option value="15" ${hasOverride && catPageSize === 15 ? 'selected' : ''}>15 / ${pageLabel}</option>
                <option value="20" ${hasOverride && catPageSize === 20 ? 'selected' : ''}>20 / ${pageLabel}</option>
                <option value="25" ${hasOverride && catPageSize === 25 ? 'selected' : ''}>25 / ${pageLabel}</option>
            </select>
        </div>
    `;
};
