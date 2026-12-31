/**
 * hecos_auth_guard.js
 * Cross-tab Logout & Session Synchronization Guard for Hecos WebUI.
 * - Tracks app tabs opened from Central Hub so Logout can close them cleanly.
 * - Broadcasts logout instantaneously across all open tabs (BroadcastChannel + localStorage).
 * - Stops active webcam/audio streams, clears chat/sensitive DOM, attempts window.close(),
 *   and falls back to redirecting to /login?logged_out=1 so no authenticated tab stays open.
 * - Intercepts 401 Unauthorized API responses as an extra safety net.
 */
(function () {
    'use strict';

    if (window.__hecosAuthGuardLoaded) return;
    window.__hecosAuthGuardLoaded = true;

    const CHANNEL_NAME = 'hecos_auth_sync';
    const STORAGE_KEY = 'hecos_auth_logout_ts';
    const PAGE_LOADED_AT = Date.now();
    const IS_LOGIN_PAGE = window.location.pathname === '/login' || window.location.pathname.startsWith('/login/');

    window._hecosOpenedWindows = window._hecosOpenedWindows || new Map();

    let _bc = null;
    try {
        if (typeof BroadcastChannel !== 'undefined') {
            _bc = new BroadcastChannel(CHANNEL_NAME);
        }
    } catch (_) {}

    let _loggingOut = false;

    function stopActiveMediaAndAudio() {
        try {
            if (window.webcamFeed && typeof window.webcamFeed.stop === 'function') {
                window.webcamFeed.stop(true);
            }
        } catch (_) {}
        try {
            if (window.HecosAudioBus && typeof window.HecosAudioBus.stop === 'function') {
                window.HecosAudioBus.stop();
            }
        } catch (_) {}
        try {
            document.querySelectorAll('video').forEach((v) => {
                if (v.srcObject && typeof v.srcObject.getTracks === 'function') {
                    v.srcObject.getTracks().forEach((t) => { try { t.stop(); } catch (_) {} });
                    v.srcObject = null;
                }
            });
            document.querySelectorAll('audio').forEach((a) => {
                try { a.pause(); a.src = ''; } catch (_) {}
            });
        } catch (_) {}
    }

    function closeTrackedChildWindows() {
        try {
            const map = window._hecosOpenedWindows;
            if (map && typeof map.forEach === 'function') {
                map.forEach((win) => {
                    try {
                        if (win && !win.closed) win.close();
                    } catch (_) {}
                });
                map.clear();
            }
        } catch (_) {}
    }

    function broadcastLogout() {
        const ts = Date.now();
        closeTrackedChildWindows();
        try {
            localStorage.setItem(STORAGE_KEY, String(ts));
        } catch (_) {}
        try {
            if (_bc) _bc.postMessage({ type: 'logout', ts });
        } catch (_) {}
    }

    function handleRemoteLogout(opts) {
        if (IS_LOGIN_PAGE || _loggingOut) return;
        _loggingOut = true;
        const preserveNext = Boolean(opts && opts.preserveNext);
        const currentTarget = window.location.pathname + window.location.search + window.location.hash;
        const loginUrl = (preserveNext && currentTarget && !currentTarget.startsWith('/login'))
            ? '/login?next=' + encodeURIComponent(currentTarget)
            : '/login';

        stopActiveMediaAndAudio();
        if (!preserveNext) closeTrackedChildWindows();

        // Wipe visible sensitive UI immediately so chat/panel content disappears at once
        try {
            if (document.body) {
                document.body.innerHTML =
                    '<div style="position:fixed;inset:0;display:flex;align-items:center;justify-content:center;' +
                    'background:#0b0c10;color:#c5c6c7;font-family:Inter,system-ui,sans-serif;font-size:14px;">' +
                    (preserveNext ? 'Session expired — redirecting to login...' : 'Session closed — redirecting to login...') +
                    '</div>';
            }
        } catch (_) {}

        // Try closing the tab directly only on explicit logout (never close on restart/401)
        if (!preserveNext) {
            try { window.close(); } catch (_) {}
        }

        // Redirect to login (preserving ?next=... on session expiry)
        setTimeout(() => {
            try { window.location.replace(loginUrl); } catch (_) {}
        }, preserveNext ? 20 : 60);
    }

    function openAppTab(url, windowName) {
        try {
            const name = String(windowName || 'hecos_app_tab');
            const win = window.open(url, name);
            if (win) {
                window._hecosOpenedWindows.set(name, win);
                try { win.focus(); } catch (_) {}
                return false;
            }
        } catch (_) {}
        return true;
    }

    window.HecosAuthGuard = {
        openAppTab,
        broadcastLogout,
        handleRemoteLogout,
    };

    // On /login?logged_out=1, notify any remaining open tabs immediately
    if (IS_LOGIN_PAGE) {
        try {
            const params = new URLSearchParams(window.location.search);
            if (params.get('logged_out') === '1') {
                broadcastLogout();
                params.delete('logged_out');
                const qs = params.toString();
                const cleanUrl = window.location.pathname + (qs ? '?' + qs : '') + window.location.hash;
                window.history.replaceState({}, document.title, cleanUrl);
            }
        } catch (_) {}
        return;
    }

    // 1. Listen for cross-tab BroadcastChannel logout events
    if (_bc) {
        _bc.onmessage = (ev) => {
            const data = ev && ev.data;
            if (data && data.type === 'logout') {
                handleRemoteLogout();
            }
        };
    }

    // 2. Listen for cross-tab localStorage fallback events
    window.addEventListener('storage', (ev) => {
        if (ev.key === STORAGE_KEY && ev.newValue) {
            const ts = parseInt(ev.newValue, 10) || 0;
            if (ts >= PAGE_LOADED_AT - 500) {
                handleRemoteLogout();
            }
        }
    });

    // 3. Check on tab focus/visibility return (handles suspended background tabs)
    document.addEventListener('visibilitychange', () => {
        if (document.hidden) return;
        try {
            const ts = parseInt(localStorage.getItem(STORAGE_KEY) || '0', 10) || 0;
            if (ts > PAGE_LOADED_AT) {
                handleRemoteLogout();
            }
        } catch (_) {}
    });

    // 4. Intercept any click on /logout links to broadcast before navigation
    document.addEventListener('click', (ev) => {
        const link = ev.target && ev.target.closest ? ev.target.closest('a[href="/logout"], a[href^="/logout?"]') : null;
        if (link) {
            broadcastLogout();
        }
    }, true);

    // 5. Safety net: intercept 401 Unauthorized responses on same-origin API calls
    if (typeof window.fetch === 'function') {
        const _origFetch = window.fetch.bind(window);
        window.fetch = async function (...args) {
            const resp = await _origFetch(...args);
            try {
                const reqUrl = typeof args[0] === 'string' ? args[0] : (args[0] && args[0].url) || '';
                const sameOrigin = !reqUrl || reqUrl.startsWith('/') || reqUrl.startsWith(window.location.origin);
                if (sameOrigin && !reqUrl.includes('/face-login/')) {
                    if (resp.status === 401) {
                        handleRemoteLogout({ preserveNext: true });
                    } else if (resp.redirected && resp.url && new URL(resp.url, window.location.origin).pathname === '/login') {
                        handleRemoteLogout({ preserveNext: true });
                    }
                }
            } catch (_) {}
            return resp;
        };
    }
})();
