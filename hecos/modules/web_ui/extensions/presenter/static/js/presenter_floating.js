/**
 * Hecos Presenter — Floating Window Geometry & Drag/Resize Interactions
 * Extracted from presenter_detach.js.
 */
window._HBSPresenterCreateFloating = function (ctx) {
    'use strict';

    const FLOAT_RECT_KEY = 'hecos_presenter_float_rect';
    const POPOUT_RECT_KEY = 'hecos_presenter_popout_rect';
    const MIN_W = 360;
    const MIN_H = 180;
    const DEFAULT_FLOAT_W = 580;
    const DEFAULT_FLOAT_H = 300;
    const DEFAULT_POPOUT_W = 680;
    const DEFAULT_POPOUT_H = 440;

    let _anchorNode = null;
    let _floatRect = null;
    let _interactionsBound = false;
    const isPopoutWindow = ctx.isPopoutWindow;

    function _readJson(key) {
        try {
            return JSON.parse(localStorage.getItem(key) || 'null');
        } catch (_) {
            return null;
        }
    }

    function _writeJson(key, val) {
        try {
            localStorage.setItem(key, JSON.stringify(val));
        } catch (_) {}
    }

    function _finiteOr(val, fallback) {
        if (val === null || val === undefined || val === '') return fallback;
        const n = Number(val);
        return Number.isFinite(n) ? n : fallback;
    }

    function _clampFloatRect(rect) {
        const vw = Math.max(320, Number(window.innerWidth) || 1280);
        const vh = Math.max(240, Number(window.innerHeight) || 800);
        const maxW = Math.max(MIN_W, Math.min(1100, vw - 24));
        const maxH = Math.max(MIN_H, Math.min(820, vh - 24));
        const w = Math.max(MIN_W, Math.min(maxW, Math.round(_finiteOr(rect && rect.w, DEFAULT_FLOAT_W))));
        const h = Math.max(MIN_H, Math.min(maxH, Math.round(_finiteOr(rect && rect.h, DEFAULT_FLOAT_H))));
        const defaultX = Math.max(12, vw - w - 24);
        const defaultY = 64;
        const rawX = _finiteOr(rect && rect.x, defaultX);
        const rawY = _finiteOr(rect && rect.y, defaultY);
        const x = Math.max(8, Math.min(vw - Math.min(w, 180) - 8, Math.round(rawX)));
        const y = Math.max(8, Math.min(vh - 64, Math.round(rawY)));
        return { x, y, w, h };
    }

    function _resolveFloatRect() {
        if (_floatRect) {
            _floatRect = _clampFloatRect(_floatRect);
            return _floatRect;
        }
        const saved = _readJson(FLOAT_RECT_KEY);
        _floatRect = _clampFloatRect(saved);
        return _floatRect;
    }

    function _saveFloatRect(rect) {
        if (!rect) return;
        _floatRect = _clampFloatRect(rect);
        _writeJson(FLOAT_RECT_KEY, _floatRect);
    }

    function _savePopoutWindowGeometry() {
        if (!isPopoutWindow()) return;
        try {
            const w = Math.max(MIN_W, Math.round(window.outerWidth || window.innerWidth || DEFAULT_POPOUT_W));
            const h = Math.max(MIN_H, Math.round(window.outerHeight || window.innerHeight || DEFAULT_POPOUT_H));
            const x = Number.isFinite(window.screenX) ? Math.round(window.screenX) : 80;
            const y = Number.isFinite(window.screenY) ? Math.round(window.screenY) : 80;
            _writeJson(POPOUT_RECT_KEY, { x, y, w, h });
        } catch (_) {}
    }

    function _ensureAnchor(emb) {
        if (_anchorNode && _anchorNode.parentNode) return _anchorNode;
        if (!emb || !emb.parentNode) return null;
        if (emb.parentNode === document.body && emb.classList.contains('hbs-presenter-floating')) {
            return _anchorNode;
        }
        const marker = document.createComment('hbs-presenter-dock-anchor');
        emb.parentNode.insertBefore(marker, emb);
        _anchorNode = marker;
        return _anchorNode;
    }

    function _updateToolbarIndicator(mode) {
        const btn = document.getElementById('btn-toolbar-presenter');
        if (!btn) return;
        btn.classList.toggle('presenter-in-window', mode === 'popout');
        btn.classList.toggle('presenter-floating', mode === 'floating');
        if (mode === 'popout') {
            btn.title = 'Presenter open in separate window — click to focus';
        } else if (mode === 'floating') {
            btn.title = 'Presenter in floating window — click to show/hide';
        } else {
            btn.title = 'Show/Hide Chat Presenter';
        }
    }

    function _applyFloatingGeometry(emb, rect) {
        if (!emb || !rect) return;
        emb.style.left = rect.x + 'px';
        emb.style.top = rect.y + 'px';
        emb.style.width = rect.w + 'px';
        emb.style.height = emb.classList.contains('collapsed') ? 'auto' : (rect.h + 'px');
    }

    function _clearFloatingGeometry(emb) {
        if (!emb) return;
        emb.style.left = '';
        emb.style.top = '';
        emb.style.width = '';
        emb.style.height = '';
        const bodyEl = emb.querySelector('.hbs-presenter-body');
        if (bodyEl) {
            bodyEl.style.maxHeight = '';
        }
    }

    function _moveBackToAnchor(emb) {
        if (!emb) return;
        if (_anchorNode && _anchorNode.parentNode) {
            if (emb.parentNode !== _anchorNode.parentNode || emb.previousSibling !== _anchorNode) {
                _anchorNode.parentNode.insertBefore(emb, _anchorNode.nextSibling);
            }
        }
    }

    function _bindFloatingInteractions(emb) {
        if (!emb || _interactionsBound || isPopoutWindow()) return;
        _interactionsBound = true;

        // Drag from header when in floating mode
        emb.addEventListener('pointerdown', (e) => {
            if (!emb.classList.contains('hbs-presenter-floating')) return;
            if (e.button !== undefined && e.button !== 0) return;
            const header = e.target.closest('.hbs-presenter-header');
            if (!header) return;
            if (
                e.target.closest('button') ||
                e.target.closest('input') ||
                e.target.closest('select') ||
                e.target.closest('label') ||
                e.target.closest('a') ||
                e.target.closest('#hbs-presenter-mode-seg') ||
                e.target.closest('#hbs-presenter-style-seg') ||
                e.target.closest('.hbs-presenter-playbook-pill')
            ) {
                return;
            }

            e.preventDefault();
            const startX = e.clientX;
            const startY = e.clientY;
            const rect = emb.getBoundingClientRect();
            const origX = rect.left;
            const origY = rect.top;
            const origW = rect.width;
            const origH = _resolveFloatRect().h;
            let moved = false;

            emb.classList.add('is-dragging');
            const prevSelect = document.body.style.userSelect;
            const prevCursor = document.body.style.cursor;
            document.body.style.userSelect = 'none';
            document.body.style.cursor = 'grabbing';

            const onMove = (ev) => {
                const dx = ev.clientX - startX;
                const dy = ev.clientY - startY;
                if (!moved && (Math.abs(dx) > 4 || Math.abs(dy) > 4)) {
                    moved = true;
                }
                const next = _clampFloatRect({
                    x: origX + dx,
                    y: origY + dy,
                    w: origW,
                    h: origH,
                });
                _floatRect = next;
                emb.style.left = next.x + 'px';
                emb.style.top = next.y + 'px';
            };

            const onUp = () => {
                document.removeEventListener('pointermove', onMove);
                document.removeEventListener('pointerup', onUp);
                document.removeEventListener('pointercancel', onUp);
                emb.classList.remove('is-dragging');
                document.body.style.userSelect = prevSelect;
                document.body.style.cursor = prevCursor;
                if (moved) {
                    emb.dataset.justDragged = '1';
                    setTimeout(() => { delete emb.dataset.justDragged; }, 140);
                    _saveFloatRect(_floatRect);
                }
            };

            document.addEventListener('pointermove', onMove);
            document.addEventListener('pointerup', onUp);
            document.addEventListener('pointercancel', onUp);
        });

        // Corner resize handle when in floating mode
        emb.addEventListener('pointerdown', (e) => {
            if (!emb.classList.contains('hbs-presenter-floating')) return;
            if (!e.target.closest('#hbs-presenter-resize-handle')) return;
            if (e.button !== undefined && e.button !== 0) return;

            e.preventDefault();
            e.stopPropagation();

            const startX = e.clientX;
            const startY = e.clientY;
            const rect = emb.getBoundingClientRect();
            const startW = Math.round(rect.width);
            const startH = Math.round(rect.height);

            emb.classList.add('is-resizing');
            const prevSelect = document.body.style.userSelect;
            const prevCursor = document.body.style.cursor;
            document.body.style.userSelect = 'none';
            document.body.style.cursor = 'nwse-resize';

            const onMove = (ev) => {
                const next = _clampFloatRect({
                    x: rect.left,
                    y: rect.top,
                    w: startW + (ev.clientX - startX),
                    h: startH + (ev.clientY - startY),
                });
                _floatRect = next;
                emb.classList.remove('collapsed');
                _applyFloatingGeometry(emb, next);
            };

            const onUp = () => {
                document.removeEventListener('pointermove', onMove);
                document.removeEventListener('pointerup', onUp);
                document.removeEventListener('pointercancel', onUp);
                emb.classList.remove('is-resizing');
                document.body.style.userSelect = prevSelect;
                document.body.style.cursor = prevCursor;
                _saveFloatRect(_floatRect);
            };

            document.addEventListener('pointermove', onMove);
            document.addEventListener('pointerup', onUp);
            document.addEventListener('pointercancel', onUp);
        });
    }

    return {
        readJson: _readJson,
        writeJson: _writeJson,
        finiteOr: _finiteOr,
        clampFloatRect: _clampFloatRect,
        resolveFloatRect: _resolveFloatRect,
        saveFloatRect: _saveFloatRect,
        setFloatRect: (r) => { _floatRect = r; },
        savePopoutWindowGeometry: _savePopoutWindowGeometry,
        ensureAnchor: _ensureAnchor,
        updateToolbarIndicator: _updateToolbarIndicator,
        applyFloatingGeometry: _applyFloatingGeometry,
        clearFloatingGeometry: _clearFloatingGeometry,
        moveBackToAnchor: _moveBackToAnchor,
        bindFloatingInteractions: _bindFloatingInteractions,
    };
};
