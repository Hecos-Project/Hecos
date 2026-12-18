/**
 * Hecos Control Room Grid Engine — Entry Point (GridStack.js)
 * Unified multi-page engine shared by Module A (Chat) and Module B (Standalone).
 */
(function (global) {
    'use strict';

    const API = {
        ROOM:    '/api/widgets/room',
        LAYOUT:  '/api/widgets/room/layout',
        HEIGHT:  (id) => `/api/widgets/${id}/room_height`,
    };

    let _grid    = null;
    let _gsGrid  = null;
    let _editing = false;
    let _editBtn = null;
    let _saveTimer = null;
    let _refreshDelayTimer = null;
    let _ignoringRefreshesUntil = 0; // Lock to prevent race conditions during save
    let _isRendering = false;        // Guard so programmatic renders never trigger persistLayout
    let _lastRenderedPageId = null;
    let _refreshSeq = 0;             // Monotonic counter to drop stale in-flight fetches
    let _context = 'sidebar';
    let _scrollRestoring = false;
    let _scrollSaveTimer = null;
    let _scrollRestoreTimers = [];
    let _scrollListenersBound = false;
    const _restoredPages = new Set();
    const _userInteractedPages = new Set();

    function _scrollKey(pageId) {
        return `hecos_cr_scroll:${_context}:${pageId || 'main'}`;
    }

    function _isSidebarPanelOpen() {
        if (_context !== 'sidebar') return true;
        const panel = document.getElementById('control-room-panel');
        return Boolean(panel && panel.classList.contains('open') && _grid && _grid.offsetWidth >= 50);
    }

    function _readSavedScroll(pageId) {
        try {
            const raw = localStorage.getItem(_scrollKey(pageId));
            if (!raw) return null;
            const parsed = JSON.parse(raw);
            if (!parsed || typeof parsed !== 'object') return null;
            return {
                gridTop: Math.max(0, Number(parsed.gridTop) || 0),
                winTop: Math.max(0, Number(parsed.winTop) || 0),
            };
        } catch (_) {
            return null;
        }
    }

    function _readCurrentScroll() {
        return {
            gridTop: _grid ? Math.max(0, Math.round(_grid.scrollTop || 0)) : 0,
            winTop: (_context === 'standalone')
                ? Math.max(0, Math.round(window.scrollY || (document.scrollingElement && document.scrollingElement.scrollTop) || 0))
                : 0,
        };
    }

    function _canWriteScroll(pageId) {
        const pid = pageId || _lastRenderedPageId;
        if (!pid || _isRendering || _scrollRestoring) return false;
        if (!_restoredPages.has(pid)) return false;
        if (!_grid || !_gsGrid || _gsGrid.getGridItems().length === 0) return false;
        if (!_isSidebarPanelOpen()) return false;
        return true;
    }

    function _writeSavedScroll(pageId) {
        const pid = pageId || _lastRenderedPageId;
        if (!_canWriteScroll(pid)) return;
        try {
            const pos = _readCurrentScroll();
            localStorage.setItem(_scrollKey(pid), JSON.stringify({
                gridTop: pos.gridTop,
                winTop: pos.winTop,
                ts: Date.now(),
            }));
        } catch (_) {}
    }

    function _clearScrollRestoreTimers() {
        while (_scrollRestoreTimers.length) {
            clearTimeout(_scrollRestoreTimers.pop());
        }
    }

    function _applyScrollPos(pos) {
        if (!pos) return;
        _scrollRestoring = true;
        try {
            if (_grid && typeof pos.gridTop === 'number') {
                _grid.scrollTop = pos.gridTop;
            }
            if (_context === 'standalone' && typeof pos.winTop === 'number') {
                try {
                    window.scrollTo({ top: pos.winTop, left: window.scrollX || 0, behavior: 'instant' });
                } catch (_) {
                    window.scrollTo(window.scrollX || 0, pos.winTop);
                }
            }
        } finally {
            requestAnimationFrame(() => { _scrollRestoring = false; });
        }
    }

    function _scheduleScrollRestore(pageId, overridePos = null) {
        const pid = pageId || _lastRenderedPageId || 'main';
        _clearScrollRestoreTimers();
        const target = overridePos || _readSavedScroll(pid);
        if (!target || ((target.gridTop || 0) <= 0 && (target.winTop || 0) <= 0)) {
            _restoredPages.add(pid);
            return;
        }
        _userInteractedPages.delete(pid);
        const runRestore = () => {
            if (_lastRenderedPageId !== pid) return;
            if (!overridePos && _userInteractedPages.has(pid)) return;
            if (!_isSidebarPanelOpen()) return;
            _applyScrollPos(target);
            _restoredPages.add(pid);
        };
        requestAnimationFrame(runRestore);
        if (!overridePos) {
            [120, 320, 650].forEach((ms) => {
                _scrollRestoreTimers.push(setTimeout(runRestore, ms));
            });
        }
    }

    function _bindScrollPersistence() {
        if (_scrollListenersBound || !_grid) return;
        _scrollListenersBound = true;

        const markUserScroll = () => {
            if (_lastRenderedPageId) {
                _userInteractedPages.add(_lastRenderedPageId);
                _restoredPages.add(_lastRenderedPageId);
            }
            _clearScrollRestoreTimers();
        };

        const onScroll = () => {
            if (_isRendering || _scrollRestoring) return;
            clearTimeout(_scrollSaveTimer);
            _scrollSaveTimer = setTimeout(() => _writeSavedScroll(), 90);
        };

        _grid.addEventListener('scroll', onScroll, { passive: true });
        _grid.addEventListener('wheel', markUserScroll, { passive: true });
        _grid.addEventListener('touchstart', markUserScroll, { passive: true });
        _grid.addEventListener('pointerdown', markUserScroll, { passive: true });

        if (_context === 'standalone') {
            if ('scrollRestoration' in history) {
                try { history.scrollRestoration = 'manual'; } catch (_) {}
            }
            window.addEventListener('scroll', onScroll, { passive: true });
            window.addEventListener('wheel', markUserScroll, { passive: true });
            window.addEventListener('touchstart', markUserScroll, { passive: true });
            window.addEventListener('pointerdown', markUserScroll, { passive: true });
        }

        const flushNow = () => {
            clearTimeout(_scrollSaveTimer);
            _writeSavedScroll();
        };
        window.addEventListener('pagehide', flushNow);
        window.addEventListener('beforeunload', flushNow);
    }

    // ─── Cross-tab sync (runs immediately on load) ────────────────────────────
    if (global._roomGridSync) {
        global._roomGridSync.init();
    }

    function _getActivePageId() {
        if (global.controlRoomPages && typeof global.controlRoomPages.getActivePageId === 'function') {
            return global.controlRoomPages.getActivePageId();
        }
        return localStorage.getItem('hecos_room_active_page') || '';
    }

    /**
     * Standalone column count matched to Chat Control Room's 25vw column width:
     *   Chat 2x = 50vw / 2 = 25vw per column
     *   Chat 1x = 25vw / 1 = 25vw per column
     *   Standalone desktop = 100vw / 4 = 25vw per column (identical width!)
     */
    function _getStandaloneCols() {
        const w = window.innerWidth || 1440;
        if (w <= 600) return 1;
        if (w <= 900) return 2;
        if (w <= 1200) return 3;
        return 4;
    }

    const controlRoomGrid = {

        async init(gridEl, editBtn) {
            _grid    = gridEl;
            _editBtn = editBtn || null;
            _context = (_grid && _grid.id === 'home-grid') ? 'standalone' : 'sidebar';
            _bindScrollPersistence();

            if (global.controlRoomPages && typeof global.controlRoomPages.init === 'function') {
                global.controlRoomPages.init();
            }

            // Core GridStack initialization logic (extracted for reuse by ResizeObserver)
            const doInitGS = () => {
                if (_gsGrid) return;
                const panel = document.getElementById('control-room-panel');
                const colCount = (_context === 'standalone')
                    ? _getStandaloneCols()
                    : (panel && panel.classList.contains('mode-1col') ? 1 : 2);
                _grid.setAttribute('gs-column', colCount);

                _gsGrid = GridStack.init({
                    column: colCount,
                    columnOpts: { breakpoints: [] }, // Responsive handled explicitly for crisp parity
                    cellHeight: 110,
                    margin: 10,
                    handle: '.room-card-drag-handle',
                    resizable: { handles: 's' },
                    draggable: { scroll: true },
                    animate: true,
                    disableResize: true,
                    disableDrag: true,
                }, _grid);

                console.log(`[RoomGrid] GridStack initialized. Width: ${_grid.offsetWidth}px Context: ${_context} Cols: ${colCount}`);
                global._gsGrid = _gsGrid;

                // Keep Standalone responsive columns synced on viewport resize
                if (_context === 'standalone') {
                    let _winResizeTimer = null;
                    window.addEventListener('resize', () => {
                        clearTimeout(_winResizeTimer);
                        _winResizeTimer = setTimeout(() => {
                            if (!_gsGrid || !_grid) return;
                            const targetCols = _getStandaloneCols();
                            if (_gsGrid.getColumn() !== targetCols) {
                                _isRendering = true;
                                try {
                                    _grid.setAttribute('gs-column', targetCols);
                                    _gsGrid.column(targetCols, 'moveScale');
                                    _gsGrid.compact();
                                } finally {
                                    setTimeout(() => { _isRendering = false; }, 120);
                                }
                            } else if (typeof _gsGrid.onParentResize === 'function') {
                                _gsGrid.onParentResize();
                            }
                        }, 140);
                    });
                }

                _gsGrid.on('change', () => {
                    if (_isRendering || !_editing) return;
                    _ignoringRefreshesUntil = Date.now() + 1500;
                    this.persistLayout();
                });

                _gsGrid.on('resizestop', (event, el) => {
                    if (_isRendering) return;
                    _ignoringRefreshesUntil = Date.now() + 2500;
                    const id = el.getAttribute('gs-id') || el.dataset.id;
                    const node = el.gridstackNode;
                    if (id && node && global._saveHeight) {
                        global._saveHeight(id, node.h);
                    }
                });

                this.refresh({ force: true });
            };

            // If the sidebar panel is closed (width < 50px), use ResizeObserver instead
            // of a setTimeout busy-wait loop to avoid continuous forced browser reflows.
            if (_context === 'sidebar' && _grid.offsetWidth < 50) {
                let _roFallback;
                const ro = new ResizeObserver((entries) => {
                    for (const entry of entries) {
                        if (entry.contentRect.width >= 50) {
                            ro.disconnect();
                            clearTimeout(_roFallback);
                            doInitGS();
                        }
                    }
                });
                ro.observe(_grid);
                _roFallback = setTimeout(() => { ro.disconnect(); doInitGS(); }, 30000);
            } else {
                doInitGS();
            }

            if (_editBtn) {
                _editBtn.addEventListener('click', () => this.toggleEditMode());
            }
            const autoFitBtn = document.getElementById(_context === 'standalone' ? 'home-autofit-btn' : 'room-autofit-btn');
            if (autoFitBtn && !autoFitBtn.dataset.boundAutoFit) {
                autoFitBtn.dataset.boundAutoFit = '1';
                autoFitBtn.addEventListener('click', () => this.autoFitHeights(autoFitBtn));
            }
        },

        getContext() { return _context; },

        getActivePageId() { return _getActivePageId(); },

        debouncedRefresh() {
            if (_refreshDelayTimer) clearTimeout(_refreshDelayTimer);
            _refreshDelayTimer = setTimeout(() => { this.refresh(); }, 300);
        },

        async refresh(opts = {}) {
            if (!_grid || !_gsGrid) return;
            const force = Boolean(opts && opts.force);
            if (!force && Date.now() < _ignoringRefreshesUntil) {
                console.log('[RoomGrid] Refresh skipped (lock active)');
                return;
            }
            if (force && _refreshDelayTimer) {
                clearTimeout(_refreshDelayTimer);
                _refreshDelayTimer = null;
            }
            const seq = ++_refreshSeq;
            const reqPageId = (opts && opts.pageId) ? opts.pageId : _getActivePageId();
            const qs = new URLSearchParams({
                t: String(Date.now()),
                context: _context,
            });
            if (reqPageId) qs.set('page_id', reqPageId);

            try {
                const resp = await fetch(`${API.ROOM}?${qs.toString()}`);
                const data = await resp.json();
                if (seq !== _refreshSeq) return; // Stale response superseded by newer switch/refresh
                if (!data.ok) throw new Error(data.error || 'API error');

                if (global.controlRoomPages && Array.isArray(data.pages)) {
                    global.controlRoomPages.syncFromServer(
                        data.pages,
                        data.active_page_id,
                        data.available_widgets
                    );
                }

                const resolvedPageId = data.active_page_id || reqPageId || 'main';
                const activePageObj = Array.isArray(data.pages)
                    ? data.pages.find(p => p.id === resolvedPageId)
                    : null;
                const pageSwitched = (_lastRenderedPageId !== null && _lastRenderedPageId !== resolvedPageId);
                if (pageSwitched) {
                    this.cancelPendingSave();
                }
                if (pageSwitched && _restoredPages.has(_lastRenderedPageId)) {
                    _writeSavedScroll(_lastRenderedPageId);
                }
                const alreadyRestoredPage = _restoredPages.has(resolvedPageId);
                const preRenderPos = (alreadyRestoredPage && !pageSwitched) ? _readCurrentScroll() : null;
                _lastRenderedPageId = resolvedPageId;

                const widgets = Array.isArray(data.widgets) ? data.widgets : [];
                console.log(`[RoomGrid] [${_context}] Page="${resolvedPageId}" Widgets:`, widgets.length);

                _isRendering = true;
                try {
                    if (widgets.length === 0) {
                        if (global._roomGridRender && typeof global._roomGridRender.clear === 'function') {
                            global._roomGridRender.clear(_grid, _gsGrid);
                        } else {
                            _gsGrid.removeAll(true, false);
                        }
                        if (global._roomGridRender) {
                            global._roomGridRender.showEmpty(_grid, activePageObj);
                        }
                        _restoredPages.add(resolvedPageId);
                    } else {
                        if (global._roomGridRender) {
                            global._roomGridRender.hideEmpty(_grid);
                            global._roomGridRender.render(_grid, widgets, _gsGrid, {
                                resetLayout: pageSwitched,
                            });
                        }
                        _scheduleScrollRestore(resolvedPageId, preRenderPos);
                    }
                    // Preserve edit mode drag/resize capabilities after page switches
                    _gsGrid.enableMove(_editing);
                    _gsGrid.enableResize(_editing);
                } finally {
                    // Release render guard after GridStack's synchronous/microtask change hooks settle
                    setTimeout(() => { _isRendering = false; }, 120);
                }
            } catch (err) {
                _isRendering = false;
                console.error('[RoomGrid] Refresh error:', err);
            }
        },

        toggleEditMode() {
            _editing = !_editing;
            if (_gsGrid) {
                _gsGrid.enableMove(_editing);
                _gsGrid.enableResize(_editing);
            }
            if (_grid) {
                _grid.classList.toggle('room-grid-editing', _editing);
            }
            if (global.controlRoomPages && typeof global.controlRoomPages.setEditMode === 'function') {
                global.controlRoomPages.setEditMode(_editing);
            }
            if (_editBtn) {
                const isHomeBtn = _editBtn.id === 'home-edit-btn';
                _editBtn.innerHTML = _editing
                    ? (isHomeBtn ? '<i class="fas fa-check"></i><span class="cr-btn-lbl">Done</span>' : '<i class="fas fa-check"></i>')
                    : (isHomeBtn ? '<i class="fas fa-pen-to-square"></i><span class="cr-btn-lbl">Edit</span>' : '<i class="fas fa-pen-to-square"></i>');
                _editBtn.title = _editing ? 'Save layout' : 'Edit layout';
                _editBtn.classList.toggle('active', _editing);
            }
            if (!_editing) this.persistLayout();
        },

        isEditing() { return _editing; },

        /**
         * Automatically adjust row heights (`h`) — expanding overflowing widgets
         * and shrinking oversized widgets (e.g. Webcam Feed after manual edits or
         * collapsed sections) — so cards fit their actual content without blank gaps.
         */
        async autoFitHeights(btnEl) {
            if (!_gsGrid || !_grid) return;
            const CELL_H = 110;
            const MIN_ROWS = 1;
            const MAX_ROWS = 16;
            const items = _gsGrid.getGridItems().slice();
            if (items.length === 0) return;

            this.lockRefresh(4500);
            const btn = btnEl || document.getElementById(_context === 'standalone' ? 'home-autofit-btn' : 'room-autofit-btn');
            const origHtml = btn ? btn.innerHTML : '';
            if (btn) btn.disabled = true;

            const updates = [];
            try {
                for (const item of items) {
                    const id = item.getAttribute('gs-id') || item.dataset.id;
                    const node = item.gridstackNode;
                    const iframe = item.querySelector('iframe.room-widget-iframe');
                    if (!id || !node || !iframe) continue;

                    if (iframe.loading === 'lazy') iframe.loading = 'eager';
                    let doc = null;
                    try {
                        doc = iframe.contentDocument || (iframe.contentWindow && iframe.contentWindow.document);
                    } catch (_) {
                        doc = null;
                    }
                    if (!doc) continue;

                    const wrapper = doc.getElementById('main-wrapper') || doc.body;
                    if (!wrapper) continue;

                    const curRows = Math.max(1, Number(node.h) || 3);
                    const curFrameH = iframe.clientHeight || wrapper.clientHeight || (curRows * CELL_H - 52);
                    const overhead = Math.max(12, (curRows * CELL_H) - curFrameH);

                    // Probe natural content height by temporarily releasing 100%-stretch styles
                    let naturalH = 0;
                    let probeStyle = null;
                    try {
                        const win = iframe.contentWindow;
                        if (win && typeof win.hecosGetAutoFitHeight === 'function') {
                            naturalH = Number(win.hecosGetAutoFitHeight()) || 0;
                        }
                        if (!naturalH) {
                            probeStyle = doc.getElementById('cr-autofit-probe-style');
                            if (!probeStyle && doc.head) {
                                probeStyle = doc.createElement('style');
                                probeStyle.id = 'cr-autofit-probe-style';
                                probeStyle.textContent = [
                                    'html, body { height: auto !important; min-height: 0 !important; overflow: visible !important; }',
                                    '#main-wrapper { height: auto !important; min-height: 0 !important; overflow: visible !important; }',
                                    '#main-wrapper > *, .sidebar-card { height: auto !important; min-height: 0 !important; }'
                                ].join('\n');
                                doc.head.appendChild(probeStyle);
                            }
                            void wrapper.offsetHeight;
                            const firstChild = wrapper.firstElementChild;
                            const childH = firstChild ? Math.ceil(firstChild.getBoundingClientRect().height || 0) : 0;
                            const wrapRectH = Math.ceil(wrapper.getBoundingClientRect().height || 0);
                            const wrapScrollH = wrapper.scrollHeight || 0;
                            naturalH = Math.max(childH, wrapRectH, wrapScrollH);
                        }
                    } finally {
                        if (probeStyle && probeStyle.parentNode) {
                            probeStyle.parentNode.removeChild(probeStyle);
                        }
                    }

                    if (naturalH > 0) {
                        const targetRows = Math.max(
                            MIN_ROWS,
                            Math.min(MAX_ROWS, Math.ceil((naturalH + overhead + 2) / CELL_H))
                        );
                        if (targetRows !== curRows) {
                            updates.push({ item, id, h: targetRows });
                        }
                    }
                }

                if (updates.length > 0) {
                    _isRendering = true;
                    try {
                        _gsGrid.batchUpdate(true);
                        updates.forEach(({ item, h }) => {
                            _gsGrid.update(item, { h });
                        });
                        _gsGrid.compact();
                    } finally {
                        _gsGrid.batchUpdate(false);
                        setTimeout(() => { _isRendering = false; }, 160);
                    }

                    // Persist heights sequentially to avoid config_manager write races
                    if (typeof global._saveHeight === 'function') {
                        for (const { id, h } of updates) {
                            await global._saveHeight(id, h);
                        }
                    }
                    setTimeout(() => this.persistLayout(), 200);
                }

                if (btn) {
                    btn.classList.add('active');
                    btn.innerHTML = _context === 'standalone'
                        ? `<i class="fas fa-check"></i><span>${updates.length > 0 ? `Fitted (${updates.length})` : 'All Fit'}</span>`
                        : '<i class="fas fa-check"></i>';
                    setTimeout(() => {
                        btn.classList.remove('active');
                        btn.innerHTML = origHtml;
                    }, 1500);
                }
            } finally {
                if (btn) btn.disabled = false;
            }
        },

        /**
         * Block automatic refreshes for `ms` milliseconds.
         * Call before any aesthetic save to prevent SSE-triggered re-renders
         * from overwriting live UI changes.
         */
        lockRefresh(ms = 5000) {
            _ignoringRefreshesUntil = Date.now() + ms;
            console.log(`[RoomGrid] Refresh locked for ${ms}ms`);
        },

        flushSavedScroll() {
            clearTimeout(_scrollSaveTimer);
            _writeSavedScroll();
        },

        restoreSavedScroll() {
            if (!_lastRenderedPageId) return;
            _scheduleScrollRestore(_lastRenderedPageId);
        },

        cancelPendingSave() {
            if (_saveTimer) {
                clearTimeout(_saveTimer);
                _saveTimer = null;
            }
        },

        persistLayout(explicitPageId = null) {
            if (!_gsGrid || _isRendering) return;
            const targetPageId = explicitPageId || _lastRenderedPageId || _getActivePageId();
            clearTimeout(_saveTimer);
            _saveTimer = setTimeout(async () => {
                _saveTimer = null;
                if (!_gsGrid || _isRendering) return;
                const pageId = targetPageId || _getActivePageId();
                if (_lastRenderedPageId && pageId !== _lastRenderedPageId) return;
                // Sort visually top-to-bottom, left-to-right using GridStack coordinates
                const sortedItems = _gsGrid.getGridItems().slice().sort((a, b) => {
                    const na = a.gridstackNode || { y: 0, x: 0 };
                    const nb = b.gridstackNode || { y: 0, x: 0 };
                    return (na.y - nb.y) || (na.x - nb.x);
                });
                const layout = sortedItems.map(el => el.getAttribute('gs-id') || el.dataset.id).filter(Boolean);
                try {
                    const resp = await fetch(`${API.LAYOUT}?context=${_context}`, {
                        method: 'PATCH',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ layout, page_id: pageId })
                    });
                    if (resp.ok) {
                        console.log(`[RoomGrid] [${_context}] Layout saved for page "${pageId}":`, layout);
                        if (global._roomGridSync && typeof global._roomGridSync.notifyPagesChanged === 'function') {
                            global._roomGridSync.notifyPagesChanged('layout', { pageId, layout });
                        }
                    }
                } catch (err) { console.warn('[RoomGrid] Layout save failed:', err); }
            }, 400);
        }
    };

    global.controlRoomGrid = controlRoomGrid;

})(window);
