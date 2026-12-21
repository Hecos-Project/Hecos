/**
 * config_core_hub_kb.js
 * Hub 2D Keyboard Navigation (Filters <-> Pagination <-> Cards/Tabs).
 */

if (!window.HUB_KB_STATE) {
    window.HUB_KB_STATE = {
        active: false,       // true ONLY when user explicitly clicked inside Hub navigation zones
        visible: false,      // true once user presses an arrow key (shows .hub-kb-focus ring)
        zone: null,          // 'filters' | 'pagination' | 'cards'
        filterCat: null,     // 'ALL' | catId
        catId: null,         // category ID for 'pagination' or 'cards'
        moduleId: null       // module ID for 'cards'
    };
}

function _getActiveHubContainer() {
    const wall = document.getElementById('config-wall');
    const tabs = document.getElementById('config-tabs-bar');
    if (typeof viewMode !== 'undefined' && viewMode === 'wall') return wall;
    if (wall && wall.offsetParent !== null) return wall;
    return tabs;
}

function _getHubFilterButtons() {
    const container = document.getElementById('config-filter-tabs');
    if (!container || container.offsetParent === null) return [];
    return Array.from(container.querySelectorAll('.filter-btn[data-filter-cat]'));
}

function _getHubCategoryGroups() {
    const hubEl = _getActiveHubContainer();
    if (!hubEl || hubEl.offsetParent === null) return [];
    return Array.from(hubEl.querySelectorAll('.category-group[data-cat-id]'));
}

function _hasGroupPagControls(group) {
    if (!group) return false;
    return !!group.querySelector('.cat-pagination-wrap, .cat-activate-pag-btn');
}

function _getHubGroupItems(group) {
    if (!group || group.classList.contains('collapsed')) return [];
    return Array.from(group.querySelectorAll('.module-card[data-mod-id], button.tab[data-mod-id]'))
        .filter(el => el.offsetParent !== null);
}

function _getHubVisualRows(items) {
    const rows = [];
    const ROW_TOLERANCE_PX = 18;
    items.forEach(el => {
        const rect = el.getBoundingClientRect();
        const centerY = rect.top + rect.height / 2;
        const centerX = rect.left + rect.width / 2;
        let row = rows.find(r => Math.abs(r.centerY - centerY) <= ROW_TOLERANCE_PX);
        if (!row) {
            row = { centerY, entries: [] };
            rows.push(row);
        }
        row.entries.push({ el, centerX, centerY, modId: el.dataset.modId });
    });
    rows.sort((a, b) => a.centerY - b.centerY);
    rows.forEach(r => r.entries.sort((a, b) => a.centerX - b.centerX));
    return rows;
}

function _pickClosestInRow(row, targetX) {
    let best = row.entries[0];
    let bestDist = Math.abs(best.centerX - targetX);
    for (let i = 1; i < row.entries.length; i++) {
        const d = Math.abs(row.entries[i].centerX - targetX);
        if (d < bestDist) {
            best = row.entries[i];
            bestDist = d;
        }
    }
    return best;
}

function _isAnyHubOverlayOpen() {
    if (document.getElementById('hwp-overlay')) return true;
    const overlaySelectors = [
        '#hdcs-overlay',
        '#zs-results',
        '#zs-settings-panel',
        '.hks-modal',
        '.hecos-gallery-overlay',
        '.modal.open',
        '[role="dialog"]'
    ];
    for (const sel of overlaySelectors) {
        const els = document.querySelectorAll(sel);
        for (const el of els) {
            if (!el || el.offsetParent === null) continue;
            const cs = window.getComputedStyle(el);
            if (cs.display !== 'none' && cs.visibility !== 'hidden') return true;
        }
    }
    return false;
}

window.hubClearKbFocus = function() {
    if (window.HUB_KB_STATE) {
        window.HUB_KB_STATE.active = false;
        window.HUB_KB_STATE.visible = false;
    }
    document.querySelectorAll('.hub-kb-focus').forEach(el => el.classList.remove('hub-kb-focus'));
};

window.syncHubKbFocus = function(scrollToTarget = false) {
    document.querySelectorAll('.hub-kb-focus').forEach(el => el.classList.remove('hub-kb-focus'));
    const st = window.HUB_KB_STATE;
    if (!st || !st.active || !st.visible) return;

    let targetEl = null;

    if (st.zone === 'filters') {
        const fc = st.filterCat || window.activeCategoryFilter || 'ALL';
        targetEl = document.querySelector(`#config-filter-tabs .filter-btn[data-filter-cat="${fc}"]`)
                || document.querySelector('#config-filter-tabs .filter-btn[data-filter-cat]');
    } else {
        const hubContainer = _getActiveHubContainer();
        if (hubContainer) {
            if (st.zone === 'pagination' && st.catId) {
                const grp = hubContainer.querySelector(`.category-group[data-cat-id="${st.catId}"]`);
                if (grp) {
                    targetEl = grp.querySelector('.cat-pagination-wrap, .cat-activate-pag-btn')
                            || grp.querySelector('.category-header');
                }
            } else if (st.zone === 'cards') {
                if (st.moduleId) {
                    targetEl = hubContainer.querySelector(
                        `.module-card[data-mod-id="${st.moduleId}"], button.tab[data-mod-id="${st.moduleId}"]`
                    );
                }
                if (!targetEl && st.catId) {
                    const grp = hubContainer.querySelector(`.category-group[data-cat-id="${st.catId}"]`);
                    const items = _getHubGroupItems(grp);
                    if (items.length > 0) {
                        targetEl = items[0];
                        st.moduleId = targetEl.dataset.modId;
                    }
                }
            }
        }
    }

    if (targetEl) {
        targetEl.classList.add('hub-kb-focus');
        if (scrollToTarget) {
            targetEl.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'nearest' });
        }
    }
};

function _enterHubGroupFromTop(group, preferredX = null) {
    const st = window.HUB_KB_STATE;
    const cid = group.dataset.catId;
    window.HUB_LAST_ACTIVE_CAT = cid;

    if (_hasGroupPagControls(group) || group.classList.contains('collapsed')) {
        st.zone = 'pagination';
        st.catId = cid;
        st.moduleId = null;
        return;
    }

    const items = _getHubGroupItems(group);
    if (items.length > 0) {
        st.zone = 'cards';
        st.catId = cid;
        if (preferredX !== null) {
            const rows = _getHubVisualRows(items);
            st.moduleId = _pickClosestInRow(rows[0], preferredX).modId;
        } else {
            st.moduleId = items[0].dataset.modId;
        }
    } else {
        st.zone = 'pagination';
        st.catId = cid;
        st.moduleId = null;
    }
}

function _enterHubGroupFromBottom(group, preferredX = null) {
    const st = window.HUB_KB_STATE;
    const cid = group.dataset.catId;
    window.HUB_LAST_ACTIVE_CAT = cid;

    const items = _getHubGroupItems(group);
    if (items.length > 0) {
        const rows = _getHubVisualRows(items);
        const lastRow = rows[rows.length - 1];
        st.zone = 'cards';
        st.catId = cid;
        st.moduleId = (preferredX !== null)
            ? _pickClosestInRow(lastRow, preferredX).modId
            : lastRow.entries[0].modId;
    } else {
        st.zone = 'pagination';
        st.catId = cid;
        st.moduleId = null;
    }
}

if (!window._hubKeyNavAttached) {
    window._hubKeyNavAttached = true;

    document.addEventListener('mouseover', (e) => {
        const group = e.target.closest?.('.category-group[data-cat-id]');
        if (group && group.dataset.catId) {
            window.HUB_LAST_ACTIVE_CAT = group.dataset.catId;
        }
    });

    document.addEventListener('mousedown', (e) => {
        const t = e.target;
        if (!t || typeof t.closest !== 'function') return;

        if (t.closest('select, input, textarea, [contenteditable="true"]')) {
            window.hubClearKbFocus();
            return;
        }

        const filterBtn = t.closest('#config-filter-tabs .filter-btn[data-filter-cat]');
        if (filterBtn) {
            const fc = filterBtn.dataset.filterCat;
            window.HUB_KB_STATE = {
                active: true,
                visible: false,
                zone: 'filters',
                filterCat: fc,
                catId: fc !== 'ALL' ? fc : null,
                moduleId: null
            };
            document.querySelectorAll('.hub-kb-focus').forEach(el => el.classList.remove('hub-kb-focus'));
            return;
        }

        const pagOrHdr = t.closest(
            '#config-tabs-bar .cat-pagination-wrap, #config-tabs-bar .cat-activate-pag-btn, #config-tabs-bar .category-header, ' +
            '#config-wall .cat-pagination-wrap, #config-wall .cat-activate-pag-btn, #config-wall .category-header'
        );
        if (pagOrHdr) {
            const grp = pagOrHdr.closest('.category-group[data-cat-id]');
            const cid = grp ? grp.dataset.catId : null;
            if (cid) {
                window.HUB_LAST_ACTIVE_CAT = cid;
                window.HUB_KB_STATE = {
                    active: true,
                    visible: false,
                    zone: 'pagination',
                    filterCat: window.activeCategoryFilter || 'ALL',
                    catId: cid,
                    moduleId: null
                };
                document.querySelectorAll('.hub-kb-focus').forEach(el => el.classList.remove('hub-kb-focus'));
                return;
            }
        }

        const cardOrTab = t.closest('#config-wall .module-card[data-mod-id], #config-tabs-bar button.tab[data-mod-id]');
        if (cardOrTab) {
            const modId = cardOrTab.dataset.modId;
            const cid = cardOrTab.dataset.modCat || cardOrTab.closest('.category-group[data-cat-id]')?.dataset.catId || null;
            if (cid) window.HUB_LAST_ACTIVE_CAT = cid;
            window.HUB_KB_STATE = {
                active: true,
                visible: false,
                zone: 'cards',
                filterCat: window.activeCategoryFilter || 'ALL',
                catId: cid,
                moduleId: modId
            };
            document.querySelectorAll('.hub-kb-focus').forEach(el => el.classList.remove('hub-kb-focus'));
            return;
        }

        window.hubClearKbFocus();
    }, true);

    document.addEventListener('focusin', (e) => {
        const t = e.target;
        if (!t || typeof t.closest !== 'function') return;
        const tag = (t.tagName || '').toUpperCase();
        if (['INPUT', 'TEXTAREA', 'SELECT'].includes(tag) || t.isContentEditable) {
            window.hubClearKbFocus();
            return;
        }
        if (t.closest('#panel-container, #hecos-search-bar, header, .save-bar')) {
            window.hubClearKbFocus();
        }
    });

    document.addEventListener('keydown', (e) => {
        const st = window.HUB_KB_STATE;
        if (!st || !st.active) return;

        const navKeys = ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Enter', ' ', 'Escape'];
        if (!navKeys.includes(e.key)) return;
        if (e.ctrlKey || e.altKey || e.metaKey || e.shiftKey) return;

        const activeEl = document.activeElement;
        const tag = ((activeEl && activeEl.tagName) || '').toUpperCase();
        if (['INPUT', 'TEXTAREA', 'SELECT'].includes(tag) || activeEl?.isContentEditable) {
            window.hubClearKbFocus();
            return;
        }
        if (activeEl && activeEl.closest?.('#panel-container, #hecos-search-bar, header, .save-bar')) {
            window.hubClearKbFocus();
            return;
        }
        if (_isAnyHubOverlayOpen()) return;

        if (e.key === 'Escape') {
            if (st.visible) {
                e.preventDefault();
                e.stopPropagation();
            }
            window.hubClearKbFocus();
            return;
        }

        if (e.key === 'Enter' || e.key === ' ') {
            if (!st.visible) return;
            e.preventDefault();
            e.stopPropagation();

            if (st.zone === 'cards' && st.moduleId) {
                if (typeof window.showTab === 'function') window.showTab(st.moduleId);
            } else if (st.zone === 'pagination' && st.catId) {
                const hubEl = _getActiveHubContainer();
                const grp = hubEl ? hubEl.querySelector(`.category-group[data-cat-id="${st.catId}"]`) : null;
                if (grp && _hasGroupPagControls(grp)) {
                    window.hubCatTogglePagination(st.catId);
                } else if (grp && typeof window.toggleCategory === 'function') {
                    window.toggleCategory(st.catId);
                }
                window.syncHubKbFocus(true);
            } else if (st.zone === 'filters') {
                const fc = st.filterCat || window.activeCategoryFilter || 'ALL';
                if (typeof window.setCategoryFilter === 'function') window.setCategoryFilter(fc);
                window.syncHubKbFocus(true);
            }
            return;
        }

        e.preventDefault();
        e.stopPropagation();
        if (activeEl && activeEl !== document.body && typeof activeEl.blur === 'function') {
            activeEl.blur();
        }

        if (st.zone === 'filters') {
            const btns = _getHubFilterButtons();
            if (btns.length === 0) return;
            const filterContainer = document.getElementById('config-filter-tabs');
            const isVerticalRail = !!(filterContainer && window.getComputedStyle(filterContainer).flexDirection === 'column');
            const curFilter = st.filterCat || window.activeCategoryFilter || 'ALL';
            let idx = btns.findIndex(b => b.dataset.filterCat === curFilter);
            if (idx === -1) idx = 0;

            const prevKey  = isVerticalRail ? 'ArrowUp'    : 'ArrowLeft';
            const nextKey  = isVerticalRail ? 'ArrowDown'  : 'ArrowRight';
            const enterKey = isVerticalRail ? 'ArrowRight' : 'ArrowDown';

            if (e.key === prevKey || e.key === nextKey) {
                const delta = (e.key === nextKey) ? 1 : -1;
                const nextIdx = (idx + delta + btns.length) % btns.length;
                const nextCat = btns[nextIdx].dataset.filterCat;
                st.visible = true;
                st.filterCat = nextCat;
                st.catId = (nextCat !== 'ALL') ? nextCat : null;
                st.moduleId = null;
                if (typeof window.setCategoryFilter === 'function') {
                    window.setCategoryFilter(nextCat);
                }
                window.syncHubKbFocus(true);
            } else if (e.key === enterKey) {
                if (!window.activeCategoryFilter && typeof window.setCategoryFilter === 'function') {
                    window.setCategoryFilter(curFilter);
                }
                const groups = _getHubCategoryGroups();
                if (groups.length > 0) {
                    st.visible = true;
                    _enterHubGroupFromTop(groups[0]);
                    window.syncHubKbFocus(true);
                }
            } else {
                st.visible = true;
                window.syncHubKbFocus(true);
            }
            return;
        }

        if (st.zone === 'pagination') {
            const groups = _getHubCategoryGroups();
            if (groups.length === 0) {
                st.zone = 'filters';
                st.visible = true;
                window.syncHubKbFocus(true);
                return;
            }
            let gIdx = groups.findIndex(g => g.dataset.catId === st.catId);
            if (gIdx === -1) {
                gIdx = 0;
                st.catId = groups[0].dataset.catId;
            }
            const group = groups[gIdx];
            st.visible = true;

            if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
                const delta = (e.key === 'ArrowRight') ? 1 : -1;
                if (_hasGroupPagControls(group)) {
                    if (!window.HUB_PAGINATED_CATS.has(st.catId)) {
                        window.hubCatTogglePagination(st.catId);
                    } else {
                        window.hubCatPage(st.catId, delta);
                    }
                }
                window.syncHubKbFocus(true);
            } else if (e.key === 'ArrowDown') {
                const items = _getHubGroupItems(group);
                if (items.length > 0) {
                    st.zone = 'cards';
                    st.moduleId = items[0].dataset.modId;
                } else if (gIdx + 1 < groups.length) {
                    _enterHubGroupFromTop(groups[gIdx + 1]);
                }
                window.syncHubKbFocus(true);
            } else if (e.key === 'ArrowUp') {
                if (gIdx > 0) {
                    _enterHubGroupFromBottom(groups[gIdx - 1]);
                } else {
                    st.zone = 'filters';
                    st.filterCat = window.activeCategoryFilter || 'ALL';
                    st.moduleId = null;
                }
                window.syncHubKbFocus(true);
            }
            return;
        }

        if (st.zone === 'cards') {
            const groups = _getHubCategoryGroups();
            if (groups.length === 0) {
                st.zone = 'filters';
                st.visible = true;
                window.syncHubKbFocus(true);
                return;
            }
            let gIdx = groups.findIndex(g => g.dataset.catId === st.catId);
            if (gIdx === -1 && st.moduleId) {
                gIdx = groups.findIndex(g => !!g.querySelector(`[data-mod-id="${st.moduleId}"]`));
            }
            if (gIdx === -1) gIdx = 0;

            const group = groups[gIdx];
            st.catId = group.dataset.catId;
            window.HUB_LAST_ACTIVE_CAT = st.catId;

            const items = _getHubGroupItems(group);
            if (items.length === 0) {
                st.zone = 'pagination';
                st.moduleId = null;
                st.visible = true;
                window.syncHubKbFocus(true);
                return;
            }

            let itemIdx = items.findIndex(el => el.dataset.modId === st.moduleId);
            if (itemIdx === -1) itemIdx = 0;
            st.visible = true;

            if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
                const delta = (e.key === 'ArrowRight') ? 1 : -1;
                const nextIdx = itemIdx + delta;

                if (nextIdx >= 0 && nextIdx < items.length) {
                    st.moduleId = items[nextIdx].dataset.modId;
                    window.syncHubKbFocus(true);
                } else if (window.HUB_PAGINATED_CATS.has(st.catId)) {
                    const curPage = parseInt(group.dataset.curPage, 10) || (window.HUB_CAT_PAGES[st.catId] || 1);
                    const totalPages = parseInt(group.dataset.totalPages, 10) || 1;
                    if (delta > 0 && curPage < totalPages) {
                        window.HUB_CAT_PAGES[st.catId] = curPage + 1;
                        st.moduleId = null;
                        window.renderConfigHub(typeof window.viewMode === 'string' ? window.viewMode : (typeof viewMode !== 'undefined' ? viewMode : 'wall'));
                        const newHub = _getActiveHubContainer();
                        const newGrp = newHub ? newHub.querySelector(`.category-group[data-cat-id="${st.catId}"]`) : null;
                        const newItems = _getHubGroupItems(newGrp);
                        if (newItems.length > 0) st.moduleId = newItems[0].dataset.modId;
                        window.syncHubKbFocus(true);
                    } else if (delta < 0 && curPage > 1) {
                        window.HUB_CAT_PAGES[st.catId] = curPage - 1;
                        st.moduleId = null;
                        window.renderConfigHub(typeof window.viewMode === 'string' ? window.viewMode : (typeof viewMode !== 'undefined' ? viewMode : 'wall'));
                        const newHub = _getActiveHubContainer();
                        const newGrp = newHub ? newHub.querySelector(`.category-group[data-cat-id="${st.catId}"]`) : null;
                        const newItems = _getHubGroupItems(newGrp);
                        if (newItems.length > 0) st.moduleId = newItems[newItems.length - 1].dataset.modId;
                        window.syncHubKbFocus(true);
                    } else if (delta < 0) {
                        st.zone = 'filters';
                        st.filterCat = window.activeCategoryFilter || 'ALL';
                        st.moduleId = null;
                        window.syncHubKbFocus(true);
                    } else {
                        window.syncHubKbFocus(true);
                    }
                } else if (delta < 0) {
                    st.zone = 'filters';
                    st.filterCat = window.activeCategoryFilter || 'ALL';
                    st.moduleId = null;
                    window.syncHubKbFocus(true);
                } else {
                    window.syncHubKbFocus(true);
                }
            } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                const rows = _getHubVisualRows(items);
                let rIdx = 0;
                let curEntry = rows[0].entries[0];
                for (let r = 0; r < rows.length; r++) {
                    const found = rows[r].entries.find(en => en.modId === st.moduleId);
                    if (found) {
                        rIdx = r;
                        curEntry = found;
                        break;
                    }
                }

                if (e.key === 'ArrowDown') {
                    if (rIdx + 1 < rows.length) {
                        st.moduleId = _pickClosestInRow(rows[rIdx + 1], curEntry.centerX).modId;
                    } else if (gIdx + 1 < groups.length) {
                        _enterHubGroupFromTop(groups[gIdx + 1], curEntry.centerX);
                    }
                } else {
                    if (rIdx - 1 >= 0) {
                        st.moduleId = _pickClosestInRow(rows[rIdx - 1], curEntry.centerX).modId;
                    } else if (_hasGroupPagControls(group)) {
                        st.zone = 'pagination';
                        st.moduleId = null;
                    } else if (gIdx > 0) {
                        _enterHubGroupFromBottom(groups[gIdx - 1], curEntry.centerX);
                    } else {
                        st.zone = 'filters';
                        st.filterCat = window.activeCategoryFilter || 'ALL';
                        st.moduleId = null;
                    }
                }
                window.syncHubKbFocus(true);
            }
        }
    });
}
