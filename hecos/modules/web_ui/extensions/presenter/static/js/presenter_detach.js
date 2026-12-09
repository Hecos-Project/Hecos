/**
 * Hecos Presenter — Window Extraction & Detach Controller
 * ─────────────────────────────────────────────────────────────────────
 * Supports mutually-exclusive display locations for the Chat Presenter:
 *   - 'docked'   : Embedded inside the Chat layout (#main)
 *   - 'floating' : Draggable & resizable floating window over the viewport
 *   - 'popout'   : Standalone external browser window (/presenter-window),
 *                  movable anywhere across monitors; hides embedded Chat UI.
 *
 * Synchronizes state, mode, session switches, frontend notifications, and
 * dock/undock transitions via BroadcastChannel('hecos_presenter_sync')
 * plus localStorage heartbeat fallback.
 */
(function () {
    'use strict';

    const CHANNEL_NAME = 'hecos_presenter_sync';
    const FLOAT_RECT_KEY = 'hecos_presenter_float_rect';
    const POPOUT_RECT_KEY = 'hecos_presenter_popout_rect';
    const DETACH_MODE_KEY = 'hecos_presenter_detach_mode';
    const POPOUT_ALIVE_KEY = 'hecos_presenter_popout_alive';

    const MIN_W = 360;
    const MIN_H = 180;
    const DEFAULT_FLOAT_W = 580;
    const DEFAULT_FLOAT_H = 300;
    const DEFAULT_POPOUT_W = 680;
    const DEFAULT_POPOUT_H = 440;
    const HEARTBEAT_INTERVAL_MS = 1400;
    const HEARTBEAT_TIMEOUT_MS = 4800;

    let _channel = null;
    let _popoutWin = null;
    let _watchTimer = null;
    let _hbTimer = null;
    let _lastPopoutHeartbeat = 0;
    let _anchorNode = null;
    let _floatRect = null;
    let _interactionsBound = false;
    let _closedNotified = false;
    let _callbacks = {};
    let _initialized = false;

    function isPopoutWindow() {
        return Boolean(window.HECOS_PRESENTER_WINDOW);
    }

    function isNetSearchContext() {
        const emb = document.getElementById('hbs-presenter-embedded');
        return Boolean(
            (window.location && window.location.pathname.includes('/netsearch')) ||
            (emb && (emb.classList.contains('netsearch-presenter-embedded') || emb.closest('.search-copilot')))
        );
    }

    function _getState() {
        return window.HBSPresenterState || {};
    }

    function _post(msg) {
        if (!_channel) return;
        try {
            _channel.postMessage(msg);
        } catch (_) {}
    }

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

    function _stopWatch() {
        if (_watchTimer) {
            clearInterval(_watchTimer);
            _watchTimer = null;
        }
    }

    function _startPopoutWatch() {
        _stopWatch();
        _watchTimer = setInterval(() => {
            const st = _getState();
            if (st.detachMode !== 'popout') {
                _stopWatch();
                return;
            }
            if (_popoutWin && _popoutWin.closed) {
                _popoutWin = null;
                try { localStorage.removeItem(POPOUT_ALIVE_KEY); } catch (_) {}
                dockBack({ closePopout: false, restoreVisible: true });
                return;
            }
            const lsAlive = Number(localStorage.getItem(POPOUT_ALIVE_KEY) || 0);
            const newest = Math.max(_lastPopoutHeartbeat || 0, lsAlive || 0);
            if (!_popoutWin && newest > 0 && (Date.now() - newest) > HEARTBEAT_TIMEOUT_MS) {
                _lastPopoutHeartbeat = 0;
                try { localStorage.removeItem(POPOUT_ALIVE_KEY); } catch (_) {}
                dockBack({ closePopout: false, restoreVisible: true });
            }
        }, 700);
    }

    function _applyDetachMode(nextMode, opts = {}) {
        if (isPopoutWindow() || isNetSearchContext()) return;
        const valid = ['docked', 'floating', 'popout'].includes(nextMode) ? nextMode : 'docked';
        const st = _getState();
        const emb = document.getElementById('hbs-presenter-embedded');
        if (!emb) {
            st.detachMode = valid;
            return;
        }

        _ensureAnchor(emb);
        _bindFloatingInteractions(emb);

        const prevMode = st.detachMode || 'docked';
        st.detachMode = valid;

        if (valid === 'docked') {
            _stopWatch();
            _moveBackToAnchor(emb);
            emb.classList.remove('hbs-presenter-floating', 'hbs-presenter-popout-hidden', 'is-dragging', 'is-resizing');
            _clearFloatingGeometry(emb);
            if (opts.restoreVisible !== false && st.presenterEnabled !== false) {
                emb.classList.add('active');
                localStorage.setItem('hecos_presenter_active', 'true');
            }
            try { localStorage.setItem(DETACH_MODE_KEY, 'docked'); } catch (_) {}
        } else if (valid === 'floating') {
            _stopWatch();
            if (emb.parentNode !== document.body) {
                document.body.appendChild(emb);
            }
            emb.classList.remove('hbs-presenter-popout-hidden', 'collapsed');
            emb.classList.add('active', 'hbs-presenter-floating');
            const rect = _resolveFloatRect();
            _applyFloatingGeometry(emb, rect);
            if (window.HBSPresenterUI && typeof window.HBSPresenterUI.updateCollapseUI === 'function') {
                window.HBSPresenterUI.updateCollapseUI(false);
            }
            localStorage.setItem('hecos_presenter_active', 'true');
            try { localStorage.setItem(DETACH_MODE_KEY, 'floating'); } catch (_) {}
        } else if (valid === 'popout') {
            _moveBackToAnchor(emb);
            emb.classList.remove('hbs-presenter-floating', 'active', 'is-dragging', 'is-resizing');
            _clearFloatingGeometry(emb);
            emb.classList.add('hbs-presenter-popout-hidden');
            const ov = document.getElementById('hbs-presenter-overlay');
            if (ov) ov.classList.remove('active');
            _startPopoutWatch();
        }

        _updateToolbarIndicator(valid);

        if (window.HBSPresenterUI && typeof window.HBSPresenterUI.updateDetachUI === 'function') {
            window.HBSPresenterUI.updateDetachUI(valid);
        }

        if (prevMode !== valid && typeof _callbacks.onDetachModeChanged === 'function') {
            _callbacks.onDetachModeChanged(valid, prevMode);
        }
    }

    function setFloating() {
        if (isPopoutWindow() || isNetSearchContext()) return;
        const st = _getState();
        if (st.presenterEnabled === false) return;
        if (st.detachMode === 'popout') {
            _post({ type: 'dock_close' });
            if (_popoutWin && !_popoutWin.closed) {
                try { _popoutWin.close(); } catch (_) {}
            }
            _popoutWin = null;
            try { localStorage.removeItem(POPOUT_ALIVE_KEY); } catch (_) {}
        }
        _applyDetachMode('floating');
    }

    function openPopout() {
        if (isPopoutWindow() || isNetSearchContext()) return false;
        const st = _getState();
        if (st.presenterEnabled === false) return false;

        if (_popoutWin && !_popoutWin.closed) {
            try { _popoutWin.focus(); } catch (_) {}
            _applyDetachMode('popout');
            pushSnapshotToPopout();
            return true;
        }

        const sid = st.currentSessionId || localStorage.getItem('hecos_active_session_id') || '';
        const qs = new URLSearchParams();
        if (sid) qs.set('chat_id', sid);
        const url = '/presenter-window' + (qs.toString() ? '?' + qs.toString() : '');

        const saved = _readJson(POPOUT_RECT_KEY);
        const availW = Number(window.screen && window.screen.availWidth) || 1280;
        const availH = Number(window.screen && window.screen.availHeight) || 860;
        const w = Math.max(MIN_W, Math.min(availW - 40, Math.round(_finiteOr(saved && saved.w, DEFAULT_POPOUT_W))));
        const h = Math.max(MIN_H, Math.min(availH - 60, Math.round(_finiteOr(saved && saved.h, DEFAULT_POPOUT_H))));
        const left = Math.round(_finiteOr(saved && saved.x, Math.max(40, Math.round((availW - w) / 2))));
        const top = Math.round(_finiteOr(saved && saved.y, Math.max(40, Math.round((availH - h) / 2))));

        let win = null;
        try {
            win = window.open(
                url,
                'HecosPresenterWindow',
                `width=${w},height=${h},left=${left},top=${top},resizable=yes,scrollbars=no`
            );
        } catch (_) {
            win = null;
        }

        if (!win) {
            // Browser blocked popup — gracefully fall back to in-page draggable floating window
            setFloating();
            if (typeof window.showToast === 'function') {
                window.showToast('Popup blocked by browser — Presenter opened as a draggable floating window.');
            }
            return false;
        }

        _popoutWin = win;
        _lastPopoutHeartbeat = Date.now();
        try { localStorage.setItem(POPOUT_ALIVE_KEY, String(_lastPopoutHeartbeat)); } catch (_) {}
        _applyDetachMode('popout');
        try { win.focus(); } catch (_) {}
        setTimeout(pushSnapshotToPopout, 300);
        setTimeout(pushSnapshotToPopout, 900);
        return true;
    }

    function focusPopoutOrDock() {
        if (isPopoutWindow()) return;
        if (_popoutWin && !_popoutWin.closed) {
            try { _popoutWin.focus(); } catch (_) {}
            _post({ type: 'focus_popout' });
            return true;
        }
        const lsAlive = Number(localStorage.getItem(POPOUT_ALIVE_KEY) || 0);
        if (lsAlive && (Date.now() - lsAlive) < HEARTBEAT_TIMEOUT_MS) {
            _post({ type: 'focus_popout' });
            return true;
        }
        dockBack({ closePopout: false, restoreVisible: true });
        return false;
    }

    function closePopoutIfOpen() {
        if (isPopoutWindow()) {
            _closedNotified = true;
            _savePopoutWindowGeometry();
            try { localStorage.removeItem(POPOUT_ALIVE_KEY); } catch (_) {}
            try { window.close(); } catch (_) {}
            return;
        }
        _stopWatch();
        _post({ type: 'dock_close' });
        if (_popoutWin && !_popoutWin.closed) {
            try { _popoutWin.close(); } catch (_) {}
        }
        _popoutWin = null;
        _lastPopoutHeartbeat = 0;
        try { localStorage.removeItem(POPOUT_ALIVE_KEY); } catch (_) {}
        const st = _getState();
        st.detachMode = 'docked';
        const emb = document.getElementById('hbs-presenter-embedded');
        if (emb) {
            _moveBackToAnchor(emb);
            emb.classList.remove('hbs-presenter-floating', 'hbs-presenter-popout-hidden', 'active', 'is-dragging', 'is-resizing');
            _clearFloatingGeometry(emb);
        }
        _updateToolbarIndicator('docked');
    }

    function dockBack(opts = {}) {
        if (isPopoutWindow()) {
            _notifyPopoutClosing(true);
            try { window.close(); } catch (_) {}
            return;
        }
        const st = _getState();
        const closePopout = opts.closePopout !== false;
        if (st.detachMode === 'popout' && closePopout) {
            _post({ type: 'dock_close' });
            if (_popoutWin && !_popoutWin.closed) {
                try { _popoutWin.close(); } catch (_) {}
            }
        }
        _popoutWin = null;
        _lastPopoutHeartbeat = 0;
        try { localStorage.removeItem(POPOUT_ALIVE_KEY); } catch (_) {}
        _applyDetachMode('docked', opts);
    }

    function pushSnapshotToPopout() {
        if (isPopoutWindow() || typeof _callbacks.onRequestSnapshot !== 'function') return;
        const snap = _callbacks.onRequestSnapshot();
        if (!snap) return;
        _post({
            type: 'chat_sync_snapshot',
            ...snap,
            ts: Date.now(),
        });
    }

    function forwardFrontendNotify(opts, sessionId) {
        if (isPopoutWindow()) return;
        _post({
            type: 'frontend_notify',
            opts,
            sessionId: sessionId || (_getState().currentSessionId || null),
            ts: Date.now(),
        });
    }

    function broadcastSessionChanged(sessionId, isNewSession) {
        if (isPopoutWindow()) return;
        _post({
            type: 'session_changed',
            sessionId,
            isNewSession: Boolean(isNewSession),
            ts: Date.now(),
        });
    }

    function broadcastModeChanged(context, mode, config) {
        _post({
            type: 'mode_changed',
            fromPopout: isPopoutWindow(),
            context,
            mode,
            config: config || null,
            ts: Date.now(),
        });
    }

    function broadcastStyleChanged(feedStyle) {
        _post({
            type: 'style_changed',
            fromPopout: isPopoutWindow(),
            feedStyle,
            ts: Date.now(),
        });
    }

    function broadcastCleared(sessionId) {
        _post({
            type: 'feed_cleared',
            fromPopout: isPopoutWindow(),
            sessionId: sessionId || null,
            ts: Date.now(),
        });
    }

    function broadcastPlaybookChanged() {
        _post({
            type: 'playbook_changed',
            fromPopout: isPopoutWindow(),
            ts: Date.now(),
        });
    }

    function _notifyPopoutClosing(wantDock) {
        if (!isPopoutWindow() || _closedNotified) return;
        _closedNotified = true;
        _savePopoutWindowGeometry();
        try { localStorage.removeItem(POPOUT_ALIVE_KEY); } catch (_) {}
        const snap = typeof _callbacks.onRequestSnapshot === 'function' ? _callbacks.onRequestSnapshot() : {};
        _post({
            type: 'popout_closed',
            wantDock: Boolean(wantDock),
            ...snap,
            ts: Date.now(),
        });
    }

    function _handleChannelMessage(ev) {
        const msg = ev && ev.data;
        if (!msg || typeof msg !== 'object') return;

        if (isPopoutWindow()) {
            switch (msg.type) {
                case 'chat_ping_popout': {
                    _post({
                        type: 'popout_hello',
                        sessionId: _getState().currentSessionId || '',
                        ts: Date.now(),
                    });
                    break;
                }
                case 'chat_sync_snapshot': {
                    if (typeof _callbacks.onReceiveSnapshot === 'function') {
                        _callbacks.onReceiveSnapshot(msg);
                    }
                    break;
                }
                case 'frontend_notify': {
                    if (typeof _callbacks.onFrontendNotify === 'function' && msg.opts) {
                        _callbacks.onFrontendNotify(msg.opts, msg.sessionId);
                    }
                    break;
                }
                case 'session_changed': {
                    if (typeof _callbacks.onSessionChanged === 'function' && msg.sessionId) {
                        _callbacks.onSessionChanged(msg.sessionId, Boolean(msg.isNewSession));
                    }
                    break;
                }
                case 'mode_changed': {
                    if (!msg.fromPopout && typeof _callbacks.onModeSynced === 'function') {
                        _callbacks.onModeSynced(msg.context, msg.mode, msg.config);
                    }
                    break;
                }
                case 'style_changed': {
                    if (!msg.fromPopout && typeof _callbacks.onStyleSynced === 'function' && msg.feedStyle) {
                        _callbacks.onStyleSynced(msg.feedStyle);
                    }
                    break;
                }
                case 'feed_cleared': {
                    if (!msg.fromPopout && typeof _callbacks.onRemoteClear === 'function') {
                        _callbacks.onRemoteClear(msg.sessionId);
                    }
                    break;
                }
                case 'playbook_changed': {
                    if (!msg.fromPopout && typeof _callbacks.onPlaybookChanged === 'function') {
                        _callbacks.onPlaybookChanged();
                    }
                    break;
                }
                case 'focus_popout': {
                    try { window.focus(); } catch (_) {}
                    break;
                }
                case 'dock_close': {
                    _closedNotified = true; // Chat initiated the dock; avoid redundant message
                    _savePopoutWindowGeometry();
                    try { localStorage.removeItem(POPOUT_ALIVE_KEY); } catch (_) {}
                    try { window.close(); } catch (_) {}
                    break;
                }
                case 'module_enabled_changed': {
                    if (msg.enabled === false) {
                        _closedNotified = true;
                        _savePopoutWindowGeometry();
                        try { localStorage.removeItem(POPOUT_ALIVE_KEY); } catch (_) {}
                        if (typeof _callbacks.onModuleEnabledChanged === 'function') {
                            _callbacks.onModuleEnabledChanged(false);
                        }
                        try { window.close(); } catch (_) {}
                    } else if (typeof _callbacks.onModuleEnabledChanged === 'function') {
                        _callbacks.onModuleEnabledChanged(true);
                    }
                    break;
                }
                default:
                    break;
            }
            return;
        }

        if (msg.type === 'module_enabled_changed') {
            if (typeof _callbacks.onModuleEnabledChanged === 'function') {
                _callbacks.onModuleEnabledChanged(Boolean(msg.enabled));
            }
            return;
        }

        // Chat side handlers
        if (isNetSearchContext()) return;
        switch (msg.type) {
            case 'popout_hello':
            case 'popout_heartbeat': {
                if (_getState().presenterEnabled === false) {
                    _post({ type: 'dock_close' });
                    break;
                }
                _lastPopoutHeartbeat = Date.now();
                if (_getState().detachMode !== 'popout') {
                    _applyDetachMode('popout');
                }
                if (msg.type === 'popout_hello') {
                    pushSnapshotToPopout();
                }
                break;
            }
            case 'popout_closed': {
                _popoutWin = null;
                _lastPopoutHeartbeat = 0;
                try { localStorage.removeItem(POPOUT_ALIVE_KEY); } catch (_) {}
                if (typeof _callbacks.onReceiveSnapshot === 'function' && msg.html !== undefined) {
                    _callbacks.onReceiveSnapshot(msg, { fromPopoutClose: true });
                }
                if (_getState().detachMode === 'popout' && _getState().presenterEnabled !== false) {
                    _applyDetachMode('docked', { restoreVisible: true });
                }
                break;
            }
            case 'mode_changed': {
                if (msg.fromPopout && typeof _callbacks.onModeSynced === 'function') {
                    _callbacks.onModeSynced(msg.context, msg.mode, msg.config);
                }
                break;
            }
            case 'style_changed': {
                if (msg.fromPopout && typeof _callbacks.onStyleSynced === 'function' && msg.feedStyle) {
                    _callbacks.onStyleSynced(msg.feedStyle);
                }
                break;
            }
            case 'feed_cleared': {
                if (msg.fromPopout && typeof _callbacks.onRemoteClear === 'function') {
                    _callbacks.onRemoteClear(msg.sessionId);
                }
                break;
            }
            case 'playbook_changed': {
                if (msg.fromPopout && typeof _callbacks.onPlaybookChanged === 'function') {
                    _callbacks.onPlaybookChanged();
                }
                break;
            }
            default:
                break;
        }
    }

    function init(callbacks) {
        _callbacks = { ..._callbacks, ...(callbacks || {}) };
        if (_initialized) return;
        _initialized = true;

        if (typeof BroadcastChannel !== 'undefined') {
            try {
                _channel = new BroadcastChannel(CHANNEL_NAME);
                _channel.addEventListener('message', _handleChannelMessage);
            } catch (_) {
                _channel = null;
            }
        }

        window.addEventListener('storage', (e) => {
            if (e.key !== 'hecos_presenter_module_enabled_event' || !e.newValue) return;
            try {
                const payload = JSON.parse(e.newValue);
                if (payload && payload.type === 'module_enabled_changed') {
                    _handleChannelMessage({ data: payload });
                }
            } catch (_) {}
        });

        if (isPopoutWindow()) {
            _getState().detachMode = 'popout';
            const beat = () => {
                const now = Date.now();
                try { localStorage.setItem(POPOUT_ALIVE_KEY, String(now)); } catch (_) {}
                _post({ type: 'popout_heartbeat', ts: now });
            };
            beat();
            _post({
                type: 'popout_hello',
                sessionId: window.HECOS_PRESENTER_WINDOW_CHAT_ID || localStorage.getItem('hecos_active_session_id') || '',
                ts: Date.now(),
            });
            _hbTimer = setInterval(beat, HEARTBEAT_INTERVAL_MS);

            window.addEventListener('resize', _savePopoutWindowGeometry);
            window.addEventListener('pagehide', () => _notifyPopoutClosing(true));
            window.addEventListener('beforeunload', () => _notifyPopoutClosing(true));
            return;
        }

        if (isNetSearchContext()) {
            _getState().detachMode = 'docked';
            return;
        }

        // Chat side startup: check if a pop-out window is already open (e.g. after Chat page reload)
        const emb = document.getElementById('hbs-presenter-embedded');
        if (emb) {
            _ensureAnchor(emb);
            _bindFloatingInteractions(emb);
        }

        const lsAlive = Number(localStorage.getItem(POPOUT_ALIVE_KEY) || 0);
        const popoutLooksAlive = lsAlive > 0 && (Date.now() - lsAlive) < HEARTBEAT_TIMEOUT_MS;
        const isModDisabled = _getState().presenterEnabled === false || (emb && emb.dataset.moduleEnabled === '0');
        if (isModDisabled) {
            _getState().detachMode = 'docked';
            _updateToolbarIndicator('docked');
        } else if (popoutLooksAlive) {
            _lastPopoutHeartbeat = lsAlive;
            _applyDetachMode('popout');
        } else {
            const savedDetach = localStorage.getItem(DETACH_MODE_KEY);
            if (savedDetach === 'floating') {
                _applyDetachMode('floating');
            } else {
                _getState().detachMode = 'docked';
                _updateToolbarIndicator('docked');
            }
        }

        // Ping any open pop-out window immediately so mutual exclusion kicks in even across tabs
        _post({ type: 'chat_ping_popout', ts: Date.now() });

        window.addEventListener('resize', () => {
            if (_getState().detachMode !== 'floating') return;
            const e = document.getElementById('hbs-presenter-embedded');
            if (!e) return;
            const clamped = _clampFloatRect(_resolveFloatRect());
            _floatRect = clamped;
            _applyFloatingGeometry(e, clamped);
        });
    }

    function getMode() {
        if (isPopoutWindow()) return 'popout';
        return _getState().detachMode || 'docked';
    }

    function syncCollapsedInFloating(isCollapsed) {
        const emb = document.getElementById('hbs-presenter-embedded');
        if (!emb || !emb.classList.contains('hbs-presenter-floating')) return;
        const rect = _resolveFloatRect();
        emb.style.height = isCollapsed ? 'auto' : (rect.h + 'px');
    }

    window.HBSPresenterDetach = {
        init,
        isPopoutWindow,
        isNetSearchContext,
        getMode,
        setFloating,
        openPopout,
        dockBack,
        closePopoutIfOpen,
        focusPopoutOrDock,
        pushSnapshotToPopout,
        forwardFrontendNotify,
        broadcastSessionChanged,
        broadcastModeChanged,
        broadcastStyleChanged,
        broadcastCleared,
        broadcastPlaybookChanged,
        syncCollapsedInFloating,
    };
})();
