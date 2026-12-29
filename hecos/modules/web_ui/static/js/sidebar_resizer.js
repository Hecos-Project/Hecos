/**
 * Hecos Chat — Desktop Main Sidebar Resizer
 * Drag the right edge of #sidebar to resize (--sidebar-w), persisted in localStorage.
 * Double-click or press Home/Enter on the handle to reset to default width.
 */
(function () {
    'use strict';

    const STORAGE_KEY = 'hecos_sidebar_width';
    const DEFAULT_W = 300;
    const MIN_W = 240;
    const MAX_W = 540;
    const DESKTOP_BP = 768;

    function getMaxWidth() {
        return Math.max(MIN_W, Math.min(MAX_W, Math.floor(window.innerWidth * 0.48)));
    }

    function clampWidth(val) {
        const num = Math.round(Number(val));
        if (!Number.isFinite(num)) return DEFAULT_W;
        return Math.max(MIN_W, Math.min(getMaxWidth(), num));
    }

    function applyWidth(px, persist) {
        const clamped = clampWidth(px);
        document.documentElement.style.setProperty('--sidebar-w', clamped + 'px');
        if (persist) {
            try {
                localStorage.setItem(STORAGE_KEY, String(clamped));
            } catch (_) { /* ignore storage quota errors */ }
        }
        return clamped;
    }

    function restoreWidth() {
        if (window.innerWidth <= DESKTOP_BP) return;
        let saved = null;
        try {
            saved = localStorage.getItem(STORAGE_KEY);
        } catch (_) { /* ignore */ }
        if (saved !== null) {
            applyWidth(saved, false);
        }
    }

    function notifyControlRoomResize() {
        if (window._gsGrid && typeof window._gsGrid.onParentResize === 'function') {
            window._gsGrid.onParentResize();
        }
        if (window.controlRoomPages && typeof window.controlRoomPages.updateScrollArrows === 'function') {
            window.controlRoomPages.updateScrollArrows();
        }
    }

    function init() {
        restoreWidth();

        const resizer = document.getElementById('sidebar-main-resizer');
        const sidebar = document.getElementById('sidebar');
        if (!resizer || !sidebar) return;

        let dragging = false;
        let startX = 0;
        let startW = DEFAULT_W;

        function startDrag(clientX, pointerId) {
            if (window.innerWidth <= DESKTOP_BP || sidebar.classList.contains('collapsed')) return;
            dragging = true;
            startX = clientX;
            startW = sidebar.getBoundingClientRect().width || DEFAULT_W;
            sidebar.classList.add('is-resizing');
            resizer.classList.add('is-dragging');
            document.body.classList.add('is-sidebar-resizing');
            if (pointerId !== undefined && typeof resizer.setPointerCapture === 'function') {
                try { resizer.setPointerCapture(pointerId); } catch (_) { /* ignore */ }
            }
        }

        function moveDrag(clientX) {
            if (!dragging) return;
            const nextW = startW + (clientX - startX);
            const applied = applyWidth(nextW, false);
            resizer.setAttribute('aria-valuenow', String(applied));
            notifyControlRoomResize();
        }

        function endDrag(pointerId) {
            if (!dragging) return;
            dragging = false;
            sidebar.classList.remove('is-resizing');
            resizer.classList.remove('is-dragging');
            document.body.classList.remove('is-sidebar-resizing');
            if (pointerId !== undefined && typeof resizer.releasePointerCapture === 'function') {
                try { resizer.releasePointerCapture(pointerId); } catch (_) { /* ignore */ }
            }
            const finalW = applyWidth(sidebar.getBoundingClientRect().width || DEFAULT_W, true);
            resizer.setAttribute('aria-valuenow', String(finalW));
            notifyControlRoomResize();
        }

        if (window.PointerEvent) {
            resizer.addEventListener('pointerdown', (e) => {
                if (e.button !== 0 && e.pointerType === 'mouse') return;
                e.preventDefault();
                startDrag(e.clientX, e.pointerId);
            });
            resizer.addEventListener('pointermove', (e) => {
                if (!dragging) return;
                moveDrag(e.clientX);
            });
            resizer.addEventListener('pointerup', (e) => endDrag(e.pointerId));
            resizer.addEventListener('pointercancel', (e) => endDrag(e.pointerId));
        } else {
            resizer.addEventListener('mousedown', (e) => {
                if (e.button !== 0) return;
                e.preventDefault();
                startDrag(e.clientX);
                const onMove = (ev) => moveDrag(ev.clientX);
                const onUp = () => {
                    document.removeEventListener('mousemove', onMove);
                    document.removeEventListener('mouseup', onUp);
                    endDrag();
                };
                document.addEventListener('mousemove', onMove);
                document.addEventListener('mouseup', onUp);
            });
        }

        resizer.addEventListener('dblclick', (e) => {
            e.preventDefault();
            try { localStorage.removeItem(STORAGE_KEY); } catch (_) { /* ignore */ }
            const applied = applyWidth(DEFAULT_W, false);
            resizer.setAttribute('aria-valuenow', String(applied));
            notifyControlRoomResize();
        });

        resizer.addEventListener('keydown', (e) => {
            const step = e.shiftKey ? 32 : 12;
            const current = sidebar.getBoundingClientRect().width || DEFAULT_W;
            if (e.key === 'ArrowLeft') {
                e.preventDefault();
                resizer.setAttribute('aria-valuenow', String(applyWidth(current - step, true)));
                notifyControlRoomResize();
            } else if (e.key === 'ArrowRight') {
                e.preventDefault();
                resizer.setAttribute('aria-valuenow', String(applyWidth(current + step, true)));
                notifyControlRoomResize();
            } else if (e.key === 'Home' || e.key === 'Enter') {
                e.preventDefault();
                try { localStorage.removeItem(STORAGE_KEY); } catch (_) { /* ignore */ }
                resizer.setAttribute('aria-valuenow', String(applyWidth(DEFAULT_W, false)));
                notifyControlRoomResize();
            }
        });

        window.addEventListener('resize', () => {
            if (window.innerWidth <= DESKTOP_BP || sidebar.classList.contains('collapsed')) return;
            const current = parseInt(getComputedStyle(document.documentElement).getPropertyValue('--sidebar-w'), 10);
            if (Number.isFinite(current) && current > getMaxWidth()) {
                applyWidth(current, false);
            }
        });

        resizer.setAttribute('aria-valuemin', String(MIN_W));
        resizer.setAttribute('aria-valuemax', String(MAX_W));
        resizer.setAttribute('aria-valuenow', String(clampWidth(
            parseInt(getComputedStyle(document.documentElement).getPropertyValue('--sidebar-w'), 10) || DEFAULT_W
        )));
    }

    if (document.readyState === 'loading') {
        restoreWidth();
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
