/**
 * Hecos Control Room — Multi-Page Manager (Home Assistant-style Views)
 * control_room_pages.js
 *
 * Shared identically by Module A (Chat Control Room, 1-col & 2-col)
 * and Module B (Standalone /home Control Room).
 * Delegates modals to `control_room_pages_modals.js` and move/copy popover
 * to `control_room_pages_popover.js`.
 */
(function (global) {
    'use strict';

    const STORAGE_ACTIVE_PAGE = 'hecos_room_active_page';

    let _pages = [];
    let _activePageId = '';
    try { _activePageId = localStorage.getItem(STORAGE_ACTIVE_PAGE) || ''; } catch (_) {}
    let _availableWidgets = [];
    let _initialized = false;
    let _firstRender = true;
    let _editingMode = false;

    let _barEl = null;
    let _trackEl = null;
    let _leftBtn = null;
    let _rightBtn = null;
    let _addWidgetBtn = null;
    let _addPageBtn = null;
    let _resizeObserver = null;

    function _modals() { return global._CRPagesModals; }
    function _popover() { return global._CRPagesPopover; }

    function _tr(key, fallback) {
        const m = _modals();
        if (m) return m.tr(key, fallback);
        if (typeof global.t === 'function') {
            const val = global.t(key);
            if (val && val !== key) return val;
        }
        return fallback;
    }

    function _esc(str) {
        const m = _modals();
        if (m) return m.esc(str);
        return String(str == null ? '' : str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function _safeIcon(icon) {
        const m = _modals();
        if (m) return m.safeIcon(icon);
        return (typeof icon === 'string' && /^fa-[a-z0-9-]+$/.test(icon.trim())) ? icon.trim() : 'fa-layer-group';
    }

    function _hideTooltips() {
        const m = _modals();
        if (m) { m.hideTooltips(); return; }
        if (global.HecosTooltip && typeof global.HecosTooltip.hide === 'function') {
            global.HecosTooltip.hide();
        }
    }

    function _getActivePage() {
        return _pages.find(p => p.id === _activePageId) || _pages[0] || null;
    }

    function _buildCtx() {
        return {
            getPages: () => _pages,
            getActivePageId: () => _activePageId,
            getActivePage: _getActivePage,
            getAvailableWidgets: () => _availableWidgets,
            syncFromServer,
            closePopover,
        };
    }

    // ── DOM Binding & Init ────────────────────────────────────────────────────

    function init() {
        _barEl = document.getElementById('room-pages-bar');
        _trackEl = document.getElementById('cr-pages-track');
        _leftBtn = document.getElementById('cr-pages-scroll-left');
        _rightBtn = document.getElementById('cr-pages-scroll-right');
        _addWidgetBtn = document.getElementById('cr-pages-add-widget');
        _addPageBtn = document.getElementById('cr-pages-add');

        if (!_barEl || !_trackEl) return false;
        if (_barEl.dataset.crPagesBound === '1') {
            _initialized = true;
            return true;
        }
        _barEl.dataset.crPagesBound = '1';
        _initialized = true;

        if (_leftBtn) {
            _leftBtn.addEventListener('click', () => {
                _trackEl.scrollBy({ left: -160, behavior: 'smooth' });
            });
        }
        if (_rightBtn) {
            _rightBtn.addEventListener('click', () => {
                _trackEl.scrollBy({ left: 160, behavior: 'smooth' });
            });
        }

        _trackEl.addEventListener('wheel', (e) => {
            if (_trackEl.scrollWidth > _trackEl.clientWidth + 2) {
                const delta = Math.abs(e.deltaY) >= Math.abs(e.deltaX) ? e.deltaY : e.deltaX;
                if (delta !== 0) {
                    e.preventDefault();
                    _trackEl.scrollLeft += delta * 0.9;
                }
            }
        }, { passive: false });

        _trackEl.addEventListener('scroll', updateScrollArrows, { passive: true });

        _trackEl.addEventListener('click', (e) => {
            const deleteTrigger = e.target.closest('.cr-page-delete-trigger');
            if (deleteTrigger) {
                e.stopPropagation();
                _hideTooltips();
                const pid = deleteTrigger.dataset.pageId;
                const page = _pages.find(p => p.id === pid);
                if (page) openPageModal(page, { confirmDelete: true });
                return;
            }
            const editTrigger = e.target.closest('.cr-page-edit-trigger');
            if (editTrigger) {
                e.stopPropagation();
                _hideTooltips();
                const pid = editTrigger.dataset.pageId;
                const page = _pages.find(p => p.id === pid);
                if (page) openPageModal(page);
                return;
            }
            const tab = e.target.closest('.cr-page-tab');
            if (tab) {
                const pid = tab.dataset.pageId;
                if (pid) selectPage(pid);
            }
        });

        _trackEl.addEventListener('dblclick', (e) => {
            const tab = e.target.closest('.cr-page-tab');
            if (!tab) return;
            const page = _pages.find(p => p.id === tab.dataset.pageId);
            if (page) {
                e.preventDefault();
                _hideTooltips();
                openPageModal(page);
            }
        });
        _trackEl.addEventListener('contextmenu', (e) => {
            const tab = e.target.closest('.cr-page-tab');
            if (!tab) return;
            const page = _pages.find(p => p.id === tab.dataset.pageId);
            if (page) {
                e.preventDefault();
                _hideTooltips();
                openPageModal(page);
            }
        });

        if (!global._crPagesGlobalKeyBound) {
            global._crPagesGlobalKeyBound = true;
            document.addEventListener('keydown', (e) => {
                if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
                if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
                if (!_isControlRoomKeyContext()) return;

                const activeInBar = Boolean(_barEl && document.activeElement && _barEl.contains(document.activeElement));
                e.preventDefault();
                e.stopImmediatePropagation();
                stepPage(e.key === 'ArrowRight' ? 1 : -1, activeInBar);
            }, { capture: true });
        }

        if (_addPageBtn) {
            _addPageBtn.addEventListener('click', () => {
                _hideTooltips();
                openPageModal(null);
            });
        }
        if (_addWidgetBtn) {
            _addWidgetBtn.addEventListener('click', () => {
                _hideTooltips();
                openWidgetPickerModal();
            });
        }

        if (typeof ResizeObserver !== 'undefined') {
            _resizeObserver = new ResizeObserver(() => {
                updateScrollArrows();
            });
            _resizeObserver.observe(_barEl);
            _resizeObserver.observe(_trackEl);
        }
        window.addEventListener('resize', updateScrollArrows);

        return true;
    }

    // ── Sync & Rendering ──────────────────────────────────────────────────────

    function syncFromServer(pages, activePageId, availableWidgets) {
        if (!_initialized) init();

        _pages = Array.isArray(pages) ? pages : [];
        if (activePageId) {
            _activePageId = activePageId;
            try { localStorage.setItem(STORAGE_ACTIVE_PAGE, _activePageId); } catch (_) {}
        } else if (_pages.length && !_pages.some(p => p.id === _activePageId)) {
            _activePageId = _pages[0].id;
            try { localStorage.setItem(STORAGE_ACTIVE_PAGE, _activePageId); } catch (_) {}
        }

        if (Array.isArray(availableWidgets)) {
            _availableWidgets = availableWidgets;
        }

        const cfg = global.cfg || (global.parent && global.parent.cfg);
        if (cfg) {
            if (!cfg.widgets) cfg.widgets = {};
            cfg.widgets.room_pages = _pages.map(p => ({
                id: p.id, name: p.name, icon: p.icon, widgets: p.widgets || []
            }));
        }

        renderBar();

        const m = _modals();
        if (m && m.hasOpenModal() && m.getActiveModalType() === 'widgets') {
            m.renderWidgetPickerList(_buildCtx());
        }
    }

    function renderBar() {
        if (!_trackEl) return;

        const editTitle = _tr('room_page_edit', 'Edit Page');
        const deleteTitle = _tr('room_page_delete', 'Delete Page');
        const canDeletePages = _pages.length > 1;
        const html = _pages.map(p => {
            const isActive = p.id === _activePageId;
            const icon = _safeIcon(p.icon);
            const count = typeof p.count === 'number' ? p.count : (p.widgets ? p.widgets.length : 0);
            const tabTitle = `${p.name} (${count})`;
            const editHtml = isActive
                ? `<span class="cr-page-edit-trigger" role="button" tabindex="-1" data-page-id="${_esc(p.id)}" title="${_esc(editTitle)}" aria-label="${_esc(editTitle)}"><i class="fas fa-pen"></i></span>`
                : '';
            const deleteHtml = canDeletePages
                ? `<span class="cr-page-delete-trigger" role="button" tabindex="-1" data-page-id="${_esc(p.id)}" title="${_esc(deleteTitle)}" aria-label="${_esc(deleteTitle)}"><i class="fas fa-times"></i></span>`
                : '';
            return `
                <button type="button"
                        class="cr-page-tab${isActive ? ' active' : ''}"
                        role="tab"
                        aria-selected="${isActive ? 'true' : 'false'}"
                        data-page-id="${_esc(p.id)}"
                        title="${_esc(tabTitle)}">
                    <i class="fas ${icon} cr-page-icon" aria-hidden="true"></i>
                    <span class="cr-page-name">${_esc(p.name)}</span>
                    <span class="cr-page-count">${count}</span>
                    ${editHtml}
                    ${deleteHtml}
                </button>
            `;
        }).join('');

        _trackEl.innerHTML = html;

        requestAnimationFrame(() => {
            const activeTab = _trackEl.querySelector('.cr-page-tab.active');
            if (activeTab) {
                activeTab.scrollIntoView({
                    behavior: _firstRender ? 'auto' : 'smooth',
                    inline: 'nearest',
                    block: 'nearest',
                });
            }
            _firstRender = false;
            updateScrollArrows();
        });
    }

    function updateScrollArrows() {
        if (!_barEl || !_trackEl) return;
        const maxScroll = _trackEl.scrollWidth - _trackEl.clientWidth;
        const hasOverflow = maxScroll > 4;
        _barEl.classList.toggle('has-overflow', hasOverflow);
        if (_leftBtn) {
            _leftBtn.disabled = !hasOverflow || _trackEl.scrollLeft <= 2;
        }
        if (_rightBtn) {
            _rightBtn.disabled = !hasOverflow || _trackEl.scrollLeft >= maxScroll - 2;
        }
    }

    function setEditMode(editing) {
        _editingMode = !!editing;
        if (_barEl) {
            _barEl.classList.toggle('cr-pages-editing', _editingMode);
        }
        if (!_editingMode) {
            closePopover();
        }
    }

    function getActivePageId() {
        return _activePageId || (_pages[0] ? _pages[0].id : '');
    }

    function getActivePage() {
        return _getActivePage();
    }

    function getPages() {
        return _pages.slice();
    }

    function _isControlRoomKeyContext() {
        if (!_pages || _pages.length <= 1) return false;
        const m = _modals();
        const p = _popover();
        if ((m && m.hasOpenModal()) || (p && p.hasOpenPopover())) return false;

        if (document.querySelector(
            '#preset-manager-panel.open, #soul-forge-panel.open, #session-overrides-panel.open, ' +
            '#hks-modal.open, .modal.open, .hfp-overlay.open, .hwp-overlay.open, ' +
            '.cr-modal-backdrop, .cr-move-popover, .room-card-aes-popover'
        )) {
            return false;
        }

        const active = document.activeElement;
        if (active && active !== document.body && active !== document.documentElement) {
            const tag = (active.tagName || '').toUpperCase();
            if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || active.isContentEditable) {
                return false;
            }
        }

        if (document.getElementById('home-grid')) {
            return true;
        }

        const panel = document.getElementById('control-room-panel');
        if (!panel || !panel.classList.contains('open')) return false;

        if (active && (panel.contains(active) || active.id === 'sidebar-expand-btn')) {
            return true;
        }

        const welcomeEl = document.getElementById('welcome');
        const welcomeVisible = !!(
            welcomeEl &&
            welcomeEl.style.display !== 'none' &&
            (!global.getComputedStyle || global.getComputedStyle(welcomeEl).display !== 'none')
        );
        if (welcomeVisible && active && welcomeEl.contains(active)) {
            return false;
        }

        return true;
    }

    function stepPage(delta, focusTab = false) {
        if (!_pages || _pages.length <= 1) return false;
        const idx = _pages.findIndex(p => p.id === _activePageId);
        const baseIdx = idx >= 0 ? idx : 0;
        const nextIdx = (baseIdx + delta + _pages.length) % _pages.length;
        const nextId = _pages[nextIdx].id;
        selectPage(nextId);
        if (focusTab && _trackEl) {
            const nextTab = _trackEl.querySelector(`.cr-page-tab[data-page-id="${CSS.escape(nextId)}"]`);
            if (nextTab) nextTab.focus({ preventScroll: true });
        }
        return true;
    }

    function selectPage(pageId) {
        if (!pageId || pageId === _activePageId) return;
        if (_pages.length && !_pages.some(p => p.id === pageId)) return;

        closePopover();
        if (global.controlRoomGrid && typeof global.controlRoomGrid.cancelPendingSave === 'function') {
            global.controlRoomGrid.cancelPendingSave();
        }
        _activePageId = pageId;
        try { localStorage.setItem(STORAGE_ACTIVE_PAGE, _activePageId); } catch (_) {}
        renderBar();

        if (global.controlRoomGrid && typeof global.controlRoomGrid.refresh === 'function') {
            global.controlRoomGrid.refresh({ force: true, pageId: _activePageId });
        }
    }

    // ── Delegated Modals & Popover ────────────────────────────────────────────

    function closeModal() {
        const m = _modals();
        if (m) m.closeModal();
    }

    function openPageModal(page, opts) {
        const m = _modals();
        if (m) m.openPageModal(_buildCtx(), page, opts);
    }

    function openWidgetPickerModal() {
        const m = _modals();
        if (m) m.openWidgetPickerModal(_buildCtx());
    }

    function closePopover() {
        const p = _popover();
        if (p) p.closePopover();
    }

    function openMoveWidgetMenu(event, extId, btnEl) {
        const p = _popover();
        if (p) p.openMoveWidgetMenu(_buildCtx(), event, extId, btnEl);
    }

    global._roomGridOpenPageMenu = openMoveWidgetMenu;

    global.controlRoomPages = {
        init,
        syncFromServer,
        renderBar,
        updateScrollArrows,
        setEditMode,
        getActivePageId,
        getActivePage,
        getPages,
        selectPage,
        stepPage,
        openPageModal,
        openWidgetPickerModal,
        openMoveWidgetMenu,
        closeModal,
        closePopover,
    };
})(window);
