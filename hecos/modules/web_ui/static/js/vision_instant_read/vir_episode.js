/* hecos/modules/web_ui/static/js/vision_instant_read/vir_episode.js
 * Dual-function SNAP / F2 controller:
 *  - 1x click / 1x F2  -> normal Instant Optical Read (single frame, after 280ms window)
 *  - 2x click / 2x F2  -> toggle Episode / Watch Mode (track whole scene, deliver summary on stop)
 * Zero extra sidebar buttons or duplicate hotkeys.
 */
(function (global) {
    'use strict';
    const NS = (global.HecosInstantRead = global.HecosInstantRead || {});

    const DOUBLE_PRESS_MS = 320;
    const TOGGLE_DEBOUNCE_MS = 1600;
    const FRAMES_OPEN_KEY = 'hecos_episode_frames_open';
    let _tapTimer = null;
    let _watching = false;
    let _pollTimer = null;
    let _lastToggleTs = 0;
    let _applyingFramesState = false;

    function _injectEpisodeGalleryStyles() {
        if (document.getElementById('ep-frames-styles')) return;
        const st = document.createElement('style');
        st.id = 'ep-frames-styles';
        st.textContent = `
            .ep-frames-details {
                margin: 8px 0;
                border: 1px solid rgba(148, 163, 184, 0.25);
                border-radius: 8px;
                background: rgba(15, 23, 42, 0.45);
                overflow: hidden;
            }
            .ep-frames-summary {
                display: flex;
                align-items: center;
                gap: 8px;
                padding: 7px 10px;
                font-size: 12px;
                font-weight: 600;
                color: var(--text, #e2e8f0);
                cursor: pointer;
                user-select: none;
                list-style: none;
                transition: background 0.15s;
            }
            .ep-frames-summary::-webkit-details-marker { display: none; }
            .ep-frames-summary:hover { background: rgba(148, 163, 184, 0.12); }
            .ep-frames-chevron {
                display: inline-block;
                font-size: 12px;
                color: var(--accent, #60a5fa);
                transition: transform 0.16s ease;
            }
            .ep-frames-details[open] .ep-frames-chevron { transform: rotate(90deg); }
            .ep-frames-label { flex: 1; }
            .ep-frames-hint {
                font-size: 10.5px;
                font-weight: 400;
                color: var(--muted, #94a3b8);
            }
            .ep-frames-grid {
                display: grid;
                grid-template-columns: repeat(auto-fill, minmax(110px, 1fr));
                gap: 6px;
                padding: 8px;
                border-top: 1px solid rgba(148, 163, 184, 0.15);
                background: rgba(2, 6, 23, 0.35);
                max-height: 360px;
                overflow-y: auto;
            }
            .ep-frame-card {
                position: relative;
                aspect-ratio: 16 / 9;
                border-radius: 6px;
                overflow: hidden;
                border: 1px solid rgba(148, 163, 184, 0.22);
                background: #0b1120;
                cursor: pointer;
            }
            .ep-frame-card img,
            .ep-frame-card .chat-img-wrap,
            .ep-frame-card .chat-img-wrap img {
                width: 100% !important;
                height: 100% !important;
                max-width: none !important;
                max-height: none !important;
                margin: 0 !important;
                padding: 0 !important;
                border: none !important;
                border-radius: 0 !important;
                object-fit: cover;
                display: block;
            }
            .ep-frame-card .chat-img-overlay { display: none !important; }
            .ep-frame-time {
                position: absolute;
                right: 4px;
                bottom: 4px;
                padding: 1px 5px;
                border-radius: 4px;
                font-size: 10px;
                font-family: var(--font-mono, monospace);
                color: #f8fafc;
                background: rgba(2, 6, 23, 0.78);
                pointer-events: none;
            }
        `;
        document.head.appendChild(st);
    }

    function _getPreferredFramesOpen() {
        try {
            return localStorage.getItem(FRAMES_OPEN_KEY) === '1';
        } catch (_) {
            return false;
        }
    }

    function _applyFramesOpenState(root) {
        const scope = root && root.querySelectorAll ? root : document;
        const nodes = scope.querySelectorAll('details.ep-frames-details');
        if (!nodes.length) return;
        const wantOpen = _getPreferredFramesOpen();
        _applyingFramesState = true;
        try {
            nodes.forEach((el) => {
                if (el.open !== wantOpen) el.open = wantOpen;
            });
        } finally {
            setTimeout(() => { _applyingFramesState = false; }, 0);
        }
    }

    function _initFramesDrawerPersistence() {
        _injectEpisodeGalleryStyles();
        _applyFramesOpenState(document);

        // Save user choice whenever any episode frames drawer is opened or closed
        document.addEventListener('toggle', (ev) => {
            if (_applyingFramesState) return;
            const target = ev.target;
            if (!target || !target.matches || !target.matches('details.ep-frames-details')) return;
            try {
                localStorage.setItem(FRAMES_OPEN_KEY, target.open ? '1' : '0');
            } catch (_) {}
        }, true);

        // Automatically apply persisted state to newly appended SSE bubbles & loaded chat history
        if (typeof MutationObserver !== 'undefined') {
            const obs = new MutationObserver((mutations) => {
                for (const m of mutations) {
                    if (m.addedNodes && m.addedNodes.length) {
                        for (const node of m.addedNodes) {
                            if (node.nodeType !== 1) continue;
                            if (node.matches && node.matches('details.ep-frames-details')) {
                                _applyFramesOpenState(node.parentElement || document);
                            } else if (node.querySelector && node.querySelector('details.ep-frames-details')) {
                                _applyFramesOpenState(node);
                            }
                        }
                    }
                }
            });
            obs.observe(document.body || document.documentElement, { childList: true, subtree: true });
        }
    }

    function _updateWatchBtnUI(watching, elapsedSec, beatCount) {
        _watching = Boolean(watching);
        const btn = document.getElementById('vision-instant-btn');
        const icon = document.getElementById('vision-instant-icon');
        const lbl = document.getElementById('vision-instant-label');
        if (!btn) return;
        if (_watching) {
            btn.className = 'audio-toggle-btn on';
            btn.style.boxShadow = '0 0 10px rgba(245, 158, 11, 0.55)';
            btn.style.borderColor = '#f59e0b';
            if (icon) icon.className = 'fas fa-circle-dot fa-beat-fade';
            if (lbl) lbl.textContent = 'WATCH';
            const mm = String(Math.floor((elapsedSec || 0) / 60)).padStart(2, '0');
            const ss = String(Math.floor((elapsedSec || 0) % 60)).padStart(2, '0');
            btn.title = `WATCH MODE ACTIVE (${mm}:${ss} · ${beatCount || 0} beats) — 1× Snap · 2× Stop & Summarize [F2]`;
        } else {
            btn.style.boxShadow = '';
            btn.style.borderColor = '';
            btn.className = 'audio-toggle-btn off';
            if (icon) icon.className = 'fas fa-crosshairs';
            if (lbl) lbl.textContent = 'SNAP';
            btn.title = 'Instant Optical Read — 1× Snap · 2× Watch Mode (Follow Whole Scene) [F2]';
        }
    }

    function _renderSummaryInChat(formatted) {
        if (!formatted) return;
        try {
            if (typeof global.refreshCurrentChat === 'function') {
                global.refreshCurrentChat();
                return;
            }
            if (global.chatHistoryState && global.chatHistoryState.activeSessionId && typeof global.loadChatSession === 'function') {
                global.loadChatSession(global.chatHistoryState.activeSessionId);
            }
        } catch (_) {}
    }

    async function _syncEpisodeStatus() {
        try {
            const res = await fetch('/api/ext/vision_core/episodes/status', { cache: 'no-store' });
            if (!res.ok) return;
            const data = await res.json();
            const ep = data && data.active_episode;
            _updateWatchBtnUI(Boolean(data && data.watching), ep ? ep.elapsed_sec : 0, ep ? ep.beat_count : 0);
            if (!data.watching && _pollTimer) {
                clearInterval(_pollTimer);
                _pollTimer = null;
            }
        } catch (_) {}
    }

    function _ensurePoll() {
        if (_pollTimer) return;
        _pollTimer = setInterval(_syncEpisodeStatus, 3000);
    }

    NS.toggleWatchEpisode = async function (opts) {
        const now = Date.now();
        if (now - _lastToggleTs < TOGGLE_DEBOUNCE_MS) {
            return null;
        }
        _lastToggleTs = now;
        try {
            const body = {};
            if (opts && opts.topic) body.topic = String(opts.topic);
            if (opts && opts.camera_id) body.camera_id = String(opts.camera_id);

            const res = await fetch('/api/ext/vision_core/episodes/toggle', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body),
            });
            const data = await res.json().catch(() => ({ ok: false, error: 'Invalid response' }));
            if (!res.ok || !data.ok) {
                if (typeof global.showToast === 'function') {
                    global.showToast('⚠️ ' + (data.error || 'Watch Mode toggle failed'), 4200, 'warning');
                }
                return data;
            }

            if (data.action === 'started' || data.watching) {
                _updateWatchBtnUI(true, 0, 0);
                _ensurePoll();
                if (typeof global.showToast === 'function') {
                    global.showToast('👁️ Watch Mode ON — full-res frame-by-frame live tracking! 2× SNAP / 2× F2 to finish & summarize.', 4800, 'info');
                }
            } else {
                _updateWatchBtnUI(false, 0, 0);
                if (_pollTimer) { clearInterval(_pollTimer); _pollTimer = null; }
                const ep = data.episode || {};
                const preview = ep.summary ? `: ${ep.summary.slice(0, 140)}` : '';
                if (typeof global.showToast === 'function') {
                    global.showToast(`🎬 Episode closed (${ep.duration_str || '00:00'} · ${ep.beat_count || 0} beats)${preview}`, 6000, 'success');
                }
                // chat_background_append SSE already injects the bubble live; only fallback if no SSE handler exists
                if (!global.addBubble && (data.delivery_mode === 'chat_message' || data.delivery_mode === 'both')) {
                    _renderSummaryInChat(data.formatted_message || ep.summary);
                }
            }
            return data;
        } catch (err) {
            if (typeof global.showToast === 'function') {
                global.showToast('⚠️ Watch Mode error: ' + err, 4000, 'error');
            }
            return { ok: false, error: String(err) };
        }
    };

    NS.handleSnapPress = function (opts) {
        // Explicit programmatic call with forceSingle skips double-press wait
        if (opts && opts.forceSingle) {
            return NS.trigger(opts);
        }
        if (_tapTimer) {
            clearTimeout(_tapTimer);
            _tapTimer = null;
            return NS.toggleWatchEpisode(opts);
        }
        _tapTimer = setTimeout(() => {
            _tapTimer = null;
            NS.trigger(opts);
        }, DOUBLE_PRESS_MS);
        return null;
    };

    global.handleVisionSnapPress = NS.handleSnapPress;
    global.toggleVisionWatchEpisode = NS.toggleWatchEpisode;

    // Initial sync when page loads (in case an episode is already active)
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => {
            _initFramesDrawerPersistence();
            setTimeout(_syncEpisodeStatus, 900);
        });
    } else {
        _initFramesDrawerPersistence();
        setTimeout(_syncEpisodeStatus, 900);
    }
})(window);
