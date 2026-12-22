/**
 * Hecos Control Room - Actions Module (GridStack.js)
 * Handles widget operations: span toggle, remove from current page, height save/reset.
 * Resize is handled natively by GridStack.
 */
(function (global) {
    'use strict';

    const API = {
        SPAN:    (id) => `/api/widgets/${id}/room_span`,
        VISIBLE: (id) => `/api/widgets/${id}/room_visible`,
        HEIGHT:  (id) => `/api/widgets/${id}/room_height`,
        NAME:    (id) => `/api/widgets/${id}/room_name`,
    };

    const _getCtx = () => global.controlRoomGrid ? global.controlRoomGrid.getContext() : 'sidebar';
    const _getGrid = () => global._gsGrid || null;
    const _getActivePageId = () => global.controlRoomGrid ? global.controlRoomGrid.getActivePageId() : '';

    // ── Layout persistence (delegates to unified grid engine) ─────────────────
    const _persistLayout = () => {
        if (global.controlRoomGrid && typeof global.controlRoomGrid.persistLayout === 'function') {
            global.controlRoomGrid.persistLayout();
        }
    };

    // ── Span toggle ───────────────────────────────────────────────────────────
    global._roomGridToggleSpan = async function (id, btn) {
        const gsGrid = _getGrid();
        const card = document.querySelector(`.grid-stack-item[gs-id="${id}"], .grid-stack-item[data-id="${id}"]`);
        if (!gsGrid || !card) {
            console.warn(`[RoomGrid] ToggleSpan failed: card ${id} not found.`);
            return;
        }

        const node = card.gridstackNode;
        const newSpan = node && node.w === 2 ? 1 : 2;
        if (global.controlRoomGrid) global.controlRoomGrid.lockRefresh(2000);

        try {
            const resp = await fetch(`${API.SPAN(id)}?context=${_getCtx()}`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ span: newSpan })
            });
            if ((await resp.json()).ok) {
                const currentCols = gsGrid.getColumn();
                gsGrid.update(card, { w: (newSpan === 2 && currentCols > 1) ? 2 : 1 });
                if (global._roomGridSync) global._roomGridSync.notify(id, 'room_span', newSpan, _getCtx());
                if (btn) {
                    btn.innerHTML = newSpan === 2
                        ? '<i class="fas fa-compress-alt"></i> 2×'
                        : '<i class="fas fa-expand-alt"></i> 1×';
                    btn.classList.toggle('active', newSpan === 2);
                }
                _persistLayout();
            }
        } catch (err) { console.warn('[RoomGrid] span error:', err); }
    };

    // ── Remove widget from the ACTIVE page ────────────────────────────────────
    global._roomGridRemoveWidget = async function (id) {
        const gsGrid = _getGrid();
        const pageId = _getActivePageId();
        if (global.controlRoomGrid) global.controlRoomGrid.lockRefresh(1200);

        try {
            const resp = await fetch(`${API.VISIBLE(id)}?context=${_getCtx()}`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ visible: false, page_id: pageId })
            });
            const data = await resp.json();
            if (data.ok) {
                if (global._roomGridSync) {
                    global._roomGridSync.notify(id, 'room_visible', Boolean(data.room_visible), _getCtx());
                    if (typeof global._roomGridSync.notifyPagesChanged === 'function') {
                        global._roomGridSync.notifyPagesChanged('remove_widget', { pageId, widgetId: id });
                    }
                }
                const card = document.querySelector(`.grid-stack-item[gs-id="${id}"], .grid-stack-item[data-id="${id}"]`);
                if (card) {
                    const content = card.querySelector('.room-widget-card');
                    if (content) { content.style.opacity = '0'; content.style.transform = 'scale(0.92)'; }
                    setTimeout(() => {
                        if (gsGrid) gsGrid.removeWidget(card, false);
                        else card.remove();
                        if (global.controlRoomGrid) {
                            global.controlRoomGrid.refresh({ force: true, pageId });
                        }
                    }, 220);
                } else if (global.controlRoomGrid) {
                    global.controlRoomGrid.refresh({ force: true, pageId });
                }
            }
        } catch (err) { console.warn('[RoomGrid] remove error:', err); }
    };

    // ── Reset height (double-click on old resize handle, kept for compat) ─────
    global._roomGridResetHeight = async function (id) {
        const gsGrid = _getGrid();
        const card = document.querySelector(`.grid-stack-item[gs-id="${id}"], .grid-stack-item[data-id="${id}"]`);
        if (!gsGrid || !card) return;
        const defaultH = global._roomGridRender?.DEFAULT_H || 3;
        gsGrid.update(card, { h: defaultH });
        try {
            await fetch(`${API.HEIGHT(id)}?context=${_getCtx()}`, {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ height: null })
            });
            if (global._roomGridSync) global._roomGridSync.notify(id, 'room_height', null, _getCtx());
        } catch (err) { console.warn('[RoomGrid] reset height err:', err); }
    };

    global._saveHeight = async function (id, h) {
        const pxHeight = h * 110;
        try {
            const resp = await fetch(`${API.HEIGHT(id)}?context=${_getCtx()}`, {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ height: pxHeight })
            });
            if ((await resp.json()).ok) {
                setTimeout(() => {
                    if (global._roomGridSync) global._roomGridSync.notify(id, 'room_height', pxHeight, _getCtx());
                }, 400);
            }
        } catch (err) { console.warn('[RoomGrid] save height err:', err); }
    };

    // ── Compatibility: old _roomGridStartResize is no longer needed ───────────
    global._roomGridStartResize = function () {
        // No-op: GridStack handles resize natively
    };

    // ── Expand (Viewport Lightbox) & Native Fullscreen ───────────────────────
    function _ensureExpandBackdrop() {
        let bd = document.getElementById('room-expand-backdrop');
        if (!bd) {
            bd = document.createElement('div');
            bd.id = 'room-expand-backdrop';
            bd.className = 'room-expand-backdrop';
            bd.addEventListener('click', () => global._roomGridCollapseAll());
            document.body.appendChild(bd);
        }
        return bd;
    }

    function _syncExpandButtons() {
        document.querySelectorAll('.grid-stack-item').forEach((item) => {
            const isExp = item.classList.contains('is-widget-expanded');
            const btn = item.querySelector('.room-card-expand-btn');
            if (btn) {
                btn.classList.toggle('is-active', isExp);
                btn.title = isExp ? 'Restore widget size (ESC)' : 'Expand widget (ESC to exit)';
                btn.innerHTML = isExp ? '<i class="fas fa-compress"></i>' : '<i class="fas fa-expand"></i>';
            }
        });
    }

    global._roomGridCollapseAll = function () {
        document.querySelectorAll('.grid-stack-item.is-widget-expanded').forEach((el) => {
            el.classList.remove('is-widget-expanded');
            const card = el.querySelector('.room-widget-card');
            if (card) card.classList.remove('is-expanded');
        });
        const bd = document.getElementById('room-expand-backdrop');
        if (bd) bd.classList.remove('is-visible');
        document.body.classList.remove('room-has-expanded-widget');
        _syncExpandButtons();
    };

    function _findCardById(id) {
        const safeId = String(id || '').replace(/"/g, '\\"');
        return document.querySelector(`.grid-stack-item[gs-id="${safeId}"], .grid-stack-item[data-id="${safeId}"]`);
    }

    // ── Privacy Rolling Shutter (click anywhere on topbar except buttons) ─────
    const SHUTTER_LS_KEY = 'hecos_cr_shuttered_widgets';

    function _loadShutterMap() {
        try {
            const parsed = JSON.parse(localStorage.getItem(SHUTTER_LS_KEY) || '{}');
            return (parsed && typeof parsed === 'object') ? parsed : {};
        } catch (_) {
            return {};
        }
    }

    function _saveShutterMap(map) {
        try {
            localStorage.setItem(SHUTTER_LS_KEY, JSON.stringify(map || {}));
        } catch (_) {}
    }

    global._roomGridIsShuttered = function (id) {
        if (!id) return false;
        const map = _loadShutterMap();
        return Boolean(map[String(id)]);
    };

    global._roomGridToggleShutter = function (id, forceState) {
        const cardItem = _findCardById(id);
        if (!cardItem) return;
        const inner = cardItem.querySelector('.room-widget-card');
        if (!inner) return;
        const next = (typeof forceState === 'boolean')
            ? forceState
            : !inner.classList.contains('is-shuttered');
        inner.classList.toggle('is-shuttered', next);
        const map = _loadShutterMap();
        if (next) map[String(id)] = true;
        else delete map[String(id)];
        _saveShutterMap(map);
    };

    global._roomGridOnTopbarClick = function (ev, id) {
        if (!ev) return;
        const target = ev.target;
        // Ignore clicks on buttons, inputs, drag handles, or while in Edit mode
        if (target && target.closest('button, input, a, .room-card-chrome, .room-card-view-actions')) {
            return;
        }
        const grid = target && target.closest('.room-grid-editing');
        if (grid) return;
        const editingName = target && target.closest('.room-card-topbar-name[data-editing="1"]');
        if (editingName) return;
        global._roomGridToggleShutter(id);
    };

    global._roomGridToggleExpand = function (id) {
        const cardItem = _findCardById(id);
        if (!cardItem) return;
        const willExpand = !cardItem.classList.contains('is-widget-expanded');
        global._roomGridCollapseAll();
        if (willExpand) {
            const bd = _ensureExpandBackdrop();
            bd.classList.add('is-visible');
            cardItem.classList.add('is-widget-expanded');
            const inner = cardItem.querySelector('.room-widget-card');
            if (inner) inner.classList.add('is-expanded');
            document.body.classList.add('room-has-expanded-widget');
            _syncExpandButtons();
            const expandBtn = cardItem.querySelector('.room-card-expand-btn');
            if (expandBtn && typeof expandBtn.focus === 'function') {
                try { expandBtn.focus({ preventScroll: true }); } catch (_) {}
            }
        }
    };

    global._roomGridNativeFullscreen = async function (id) {
        const cardItem = _findCardById(id);
        if (!cardItem) return;
        const target = cardItem.querySelector('.room-widget-card') || cardItem;
        try {
            if (document.fullscreenElement === target) {
                await document.exitFullscreen();
                return;
            }
            if (cardItem.classList.contains('is-widget-expanded')) {
                global._roomGridCollapseAll();
            }
            if (typeof target.requestFullscreen === 'function') {
                await target.requestFullscreen();
            } else if (typeof target.webkitRequestFullscreen === 'function') {
                target.webkitRequestFullscreen();
            }
        } catch (err) {
            console.warn('[RoomGrid] Native fullscreen fallback to viewport expand:', err);
            global._roomGridToggleExpand(id);
        }
    };

    function _hasExpandedWidget() {
        return Boolean(
            document.body.classList.contains('room-has-expanded-widget') ||
            document.querySelector('.grid-stack-item.is-widget-expanded')
        );
    }

    if (!global._roomExpandEscBound) {
        global._roomExpandEscBound = true;
        // Use capture phase on window so ESC collapses expanded widget even when HKS intercepts document keydown
        global.addEventListener('keydown', (ev) => {
            if (ev.key === 'Escape' && _hasExpandedWidget()) {
                ev.preventDefault();
                ev.stopPropagation();
                if (typeof ev.stopImmediatePropagation === 'function') ev.stopImmediatePropagation();
                global._roomGridCollapseAll();
            }
        }, true);
        // Also collapse when ESC is pressed while keyboard focus is inside a widget iframe
        global.addEventListener('message', (ev) => {
            if (ev && ev.data && ev.data.type === 'hecos_widget_escape' && _hasExpandedWidget()) {
                global._roomGridCollapseAll();
            }
        });
    }

    global._roomGridRenameWidget = function (id, nameEl) {
        const card = _findCardById(id);
        const spanEl = nameEl || (card && card.querySelector('.room-card-topbar-name'));
        if (!spanEl || spanEl.dataset.editing === '1') return;
        spanEl.dataset.editing = '1';

        const prevName = spanEl.textContent.trim();
        const inp = document.createElement('input');
        inp.type = 'text';
        inp.value = prevName;
        inp.maxLength = 48;
        inp.className = 'room-card-rename-input';
        inp.style.cssText = 'width:130px;max-width:100%;height:20px;padding:1px 6px;font-size:11px;font-weight:600;border-radius:4px;border:1px solid rgba(56,189,248,0.65);background:#0f172a;color:#f1f5f9;outline:none;';

        let finished = false;
        const finish = async (commit) => {
            if (finished) return;
            finished = true;
            spanEl.dataset.editing = '0';
            const nextRaw = commit ? inp.value.trim() : prevName;
            spanEl.style.display = '';
            if (inp.parentNode) inp.parentNode.removeChild(inp);

            if (!commit || nextRaw === prevName) {
                spanEl.textContent = prevName;
                return;
            }
            if (global.controlRoomGrid) global.controlRoomGrid.lockRefresh(2000);
            try {
                const resp = await fetch(`${API.NAME(id)}?context=${_getCtx()}`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ display_name: nextRaw }),
                });
                const data = await resp.json();
                if (!resp.ok || !data.ok) throw new Error(data.error || 'Rename failed');
                const resolved = data.display_name || nextRaw || prevName;
                spanEl.textContent = resolved;
                if (data.cam_code && card) {
                    const pill = card.querySelector('.room-cam-id-pill');
                    if (pill) pill.textContent = data.cam_code;
                }
                if (card) {
                    const iframe = card.querySelector('iframe.room-widget-iframe');
                    if (iframe && iframe.contentWindow) {
                        iframe.contentWindow.postMessage({
                            type: 'hecos_widget_renamed',
                            display_name: resolved,
                            camCode: data.cam_code || '',
                            camNumber: data.cam_number || 0,
                        }, '*');
                    }
                }
                if (global._roomGridSync) {
                    global._roomGridSync.notify(id, 'room_name', resolved, _getCtx());
                }
            } catch (err) {
                spanEl.textContent = prevName;
                console.warn('[RoomGrid] rename error:', err);
            }
        };

        inp.addEventListener('click', (e) => e.stopPropagation());
        inp.addEventListener('keydown', (e) => {
            e.stopPropagation();
            if (e.key === 'Enter') { e.preventDefault(); finish(true); }
            else if (e.key === 'Escape') { e.preventDefault(); finish(false); }
        });
        inp.addEventListener('blur', () => finish(true));

        spanEl.style.display = 'none';
        spanEl.parentNode.insertBefore(inp, spanEl.nextSibling);
        setTimeout(() => { inp.focus(); inp.select(); }, 10);
    };

    global._persistLayout = _persistLayout;

})(window);
