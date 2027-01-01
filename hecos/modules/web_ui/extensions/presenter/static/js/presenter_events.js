/**
 * Hecos Presenter — SSE Handlers, Snapshot Handoff, Config Sync & Bus Bindings
 * Extracted from presenter.js for cleaner separation of transport/sync logic.
 */
(function() {
    'use strict';

    const STATE = window.HBSPresenterState;
    const UI = window.HBSPresenterUI;

    function _bufferBackgroundSessionEvent(evSessionId, eventType, text) {
        if (!(STATE.sessionFeeds && STATE.sessionFeeds[evSessionId] && text)) return;
        try {
            const effType = eventType === 'presenter_feed' ? 'system_info' : eventType;
            const timeStr = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
            const lineEl = typeof UI.buildFeedLine === 'function'
                ? UI.buildFeedLine(effType, text, null, timeStr)
                : null;
            const lineHtml = lineEl
                ? lineEl.outerHTML
                : `<div class="hbs-presenter-line" data-log-type="${effType}"><span class="pf-row-time">[${timeStr}]</span> ${UI.formatMessage(effType, text, null)}</div>`;
            STATE.sessionFeeds[evSessionId].html = (STATE.sessionFeeds[evSessionId].html || '') + lineHtml;
            if (Array.isArray(STATE.sessionFeeds[evSessionId].history)) {
                STATE.sessionFeeds[evSessionId].history.push({
                    timestamp: new Date().toISOString(),
                    type: eventType,
                    text: text,
                    title: 'Presenter'
                });
            }
        } catch (e) {}
    }

    function applyServerConfig(cfg, opts = {}) {
        const presenter = opts.presenter || window.Presenter;
        if (!cfg || !presenter) return;
        const isNetSearch = Boolean(opts.isNetSearch);
        const isPopoutWin = Boolean(opts.isPopoutWin);

        const resolvedMode = STATE.resolveModeFromConfig(cfg, isNetSearch);
        STATE.mode = resolvedMode;
        STATE.contextActive = resolvedMode !== 'off';
        if (resolvedMode !== 'off') STATE.lastActiveMode = resolvedMode;

        presenter.setEnabled(cfg.enabled !== false);
        if (opts.applyDisplayMode && !isNetSearch && !isPopoutWin) {
            presenter.setDisplayMode(cfg.panel_default);
        }
        if (cfg.feed_style === 'console' || cfg.feed_style === 'cards') {
            STATE.feedStyle = cfg.feed_style;
            try { localStorage.setItem('hecos_presenter_feed_style', cfg.feed_style); } catch (_) {}
            if (UI && typeof UI.updateFeedStyleUI === 'function') UI.updateFeedStyleUI(cfg.feed_style);
        }
        if (cfg.token_style === 'terminal' || cfg.token_style === 'subtle' || cfg.token_style === 'chips') {
            STATE.tokenStyle = cfg.token_style;
            try { localStorage.setItem('hecos_presenter_token_style', cfg.token_style); } catch (_) {}
            if (UI && typeof UI.updateTokenStyleUI === 'function') UI.updateTokenStyleUI(cfg.token_style);
        }
        if (!isPopoutWin && cfg.ui && typeof cfg.ui === 'object' && typeof presenter.applySavedUIHeight === 'function') {
            let localState = {};
            try { localState = JSON.parse(localStorage.getItem('hecos_presenter_ui_state') || '{}') || {}; } catch (_) {}
            const srvSave = Boolean(cfg.ui.save_ui);
            const srvLines = Math.max(1, Math.min(500, parseInt(cfg.ui.max_lines, 10) || 4));
            const srvH = parseInt(cfg.ui.height_px, 10);
            const validSrvH = (Number.isFinite(srvH) && srvH >= 44) ? srvH : 0;

            if (srvSave || validSrvH > 0 || srvLines !== 4) {
                const mergedUi = {
                    save: srvSave,
                    lines: srvLines,
                    height: srvSave ? (validSrvH || 0) : '',
                };
                try { localStorage.setItem('hecos_presenter_ui_state', JSON.stringify(mergedUi)); } catch (_) {}
                presenter.applySavedUIHeight(mergedUi);
            } else {
                // Keep/enforce local lines height so Presenter never expands to 50vh height:auto
                presenter.applySavedUIHeight();
                if (localState.save && typeof presenter.saveUIState === 'function' && opts.applyDisplayMode) {
                    // One-time migration of existing localStorage Save UI preference to server
                    presenter.saveUIState({ immediate: true });
                }
            }
        }
        if (UI && typeof UI.updateModeUI === 'function') {
            UI.updateModeUI(resolvedMode);
        }
        if (opts.loadFeedIfUnbooted && opts.targetSid && !STATE.appBooted && cfg.enabled !== false) {
            presenter.loadSessionFeed(opts.targetSid, false);
            STATE.appBooted = true;
        }
        if (opts.renderDisabled && cfg.enabled === false) {
            UI.renderDisabledState();
        }
        if (UI && typeof UI.applyFilters === 'function') {
            UI.applyFilters();
        }
    }

    function captureSnapshot() {
        const emb = UI.getEmbedded();
        const msgEl = emb ? emb.querySelector('.hbs-presenter-body') : null;
        return {
            sessionId: STATE.currentSessionId || localStorage.getItem('hecos_active_session_id') || 'global',
            mode: STATE.mode,
            enabled: STATE.presenterEnabled,
            html: msgEl ? msgEl.innerHTML : '',
            history: [...STATE.feedHistory],
        };
    }

    function applySnapshot(snap, opts = {}, isPopoutWindowFn, saveFeedFn) {
        if (!snap) return;
        const isPopout = typeof isPopoutWindowFn === 'function' ? isPopoutWindowFn() : Boolean(window.HECOS_PRESENTER_WINDOW);
        if (snap.mode) {
            STATE.mode = snap.mode;
            STATE.contextActive = snap.mode !== 'off';
            if (UI && typeof UI.updateModeUI === 'function') UI.updateModeUI(snap.mode);
        }
        if (snap.sessionId) {
            STATE.currentSessionId = snap.sessionId;
            STATE.sessionBooted = STATE.sessionBooted || {};
            STATE.sessionBooted[snap.sessionId] = true;
        }
        const emb = UI.getEmbedded();
        const msgEl = emb ? emb.querySelector('.hbs-presenter-body') : null;
        const isV2Html = typeof snap.html === 'string' && (snap.html.includes('pf-row-main') || !snap.html.includes('hbs-presenter-line'));
        if (msgEl && isV2Html && snap.html.trim().length > 0) {
            const curLines = msgEl.querySelectorAll('.hbs-presenter-line').length;
            const shouldAdopt = opts.fromPopoutClose ||
                curLines === 0 ||
                (isPopout && !STATE._popoutSnapshotApplied);
            if (shouldAdopt) {
                if (isPopout) STATE._popoutSnapshotApplied = true;
                msgEl.innerHTML = snap.html;
                STATE.feedHistory = Array.isArray(snap.history) ? [...snap.history] : [];
                msgEl.scrollTop = msgEl.scrollHeight;
                if (window.HBSPresenterStats && typeof window.HBSPresenterStats.syncFromDOM === 'function') {
                    window.HBSPresenterStats.syncFromDOM();
                }
                if (typeof saveFeedFn === 'function') saveFeedFn();
            }
        }
        if (UI && typeof UI.applyFilters === 'function') UI.applyFilters();
    }

    function registerSSEHandlers(ctx) {
        window._hecosSSEHandlers = window._hecosSSEHandlers || {};

        window._hecosSSEHandlers['presenter_feed'] = function(ev) {
            const text = ev.text || (ev.data && ev.data.text);
            const eventType = ev.event_name || ev.type || 'system_info';
            const evSessionId = ev.session_id || null;
            const entryId = ev.entry_id || (ev.data && ev.data.entry_id) || null;

            if (ctx.isNetSearch()) {
                const isSearch = eventType.startsWith('search_') || (text && text.includes('[NetSearch]'));
                if (!isSearch) return;
            }

            if (eventType === 'new_chat') {
                const sid = evSessionId || localStorage.getItem('hecos_active_session_id');
                if (sid && !(STATE.sessionBooted && STATE.sessionBooted[sid])) {
                    ctx.presenter.loadSessionFeed(sid, true);
                }
                if (!text) return;
            }

            const activeSid = STATE.currentSessionId || localStorage.getItem('hecos_active_session_id');
            if (evSessionId && activeSid && evSessionId !== 'global' && evSessionId !== activeSid) {
                _bufferBackgroundSessionEvent(evSessionId, eventType, text);
                return;
            }

            if (text) {
                ctx.notify({
                    type: eventType === 'presenter_feed' ? 'system_info' : eventType,
                    text: text,
                    title: 'Presenter',
                    duration: 8000,
                    persist: false,
                    fromSSE: true,
                    entryId: entryId,
                    timestamp: ev.timestamp || undefined
                });
            }
        };

        window._hecosSSEHandlers['presenter_config_updated'] = function(ev) {
            const cfg = ev && (ev.config || (ev.data && ev.data.config));
            if (!cfg) return;
            applyServerConfig(cfg, {
                presenter: ctx.presenter,
                isNetSearch: ctx.isNetSearch(),
                isPopoutWin: ctx.isPopoutWindow(),
            });
        };
    }

    function initDetachBindings(ctx) {
        if (!window.HBSPresenterDetach) return;
        window.HBSPresenterDetach.init({
            onRequestSnapshot: captureSnapshot,
            onReceiveSnapshot: (snap, snapOpts) => applySnapshot(snap, snapOpts, ctx.isPopoutWindow, ctx.saveFeed),
            onFrontendNotify: function(opts, sessionId) {
                if (sessionId && STATE.currentSessionId && sessionId !== 'global' && sessionId !== STATE.currentSessionId) {
                    return;
                }
                ctx.notify({ ...opts, fromSync: true });
            },
            onSessionChanged: function(sessionId, isNewSession) {
                if (UI && UI.loadSessionFeed) {
                    UI.loadSessionFeed(sessionId, isNewSession);
                }
            },
            onModeSynced: function(context, mode) {
                const myCtx = ctx.isNetSearchVal ? 'netsearch' : 'chat';
                if (context && context !== myCtx) return;
                ctx.presenter.setMode(mode, { syncBackend: false, broadcast: false });
            },
            onStyleSynced: function(feedStyle) {
                ctx.presenter.setFeedStyle(feedStyle, { syncBackend: false, broadcast: false });
            },
            onTokenStyleSynced: function(tokenStyle) {
                if (typeof ctx.presenter.setTokenStyle === 'function') {
                    ctx.presenter.setTokenStyle(tokenStyle, { syncBackend: false, broadcast: false });
                }
            },
            onRemoteClear: function() {
                ctx.presenter.clear({ skipBroadcast: true });
            },
            onPlaybookChanged: function() {
                ctx.updatePlaybookStatus(true);
            },
            onModuleEnabledChanged: function(enabled) {
                ctx.presenter.setEnabled(enabled);
                if (enabled && !ctx.isPopoutVal) {
                    fetch('/api/ext/presenter/config')
                        .then(res => res.json())
                        .then(d => {
                            if (d && d.ok && d.config) {
                                applyServerConfig(d.config, {
                                    presenter: ctx.presenter,
                                    isNetSearch: ctx.isNetSearchVal,
                                    isPopoutWin: ctx.isPopoutVal,
                                    applyDisplayMode: true,
                                    loadFeedIfUnbooted: true,
                                    targetSid: ctx.targetSid,
                                });
                            }
                        })
                        .catch(() => {});
                }
            },
        });
    }

    function bindWindowAndBusListeners(ctx) {
        window.addEventListener('storage', (e) => {
            if (e.key === 'hecos_playbook_last_update') {
                ctx.updatePlaybookStatus(true);
            }
        });

        window.addEventListener('hecos:playbook:change', () => {
            ctx.updatePlaybookStatus(true);
            if (window.HBSPresenterDetach) window.HBSPresenterDetach.broadcastPlaybookChanged();
        });

        window.addEventListener('focus', () => {
            ctx.updatePlaybookStatus(false);
        });

        if (ctx.isPopoutVal) return;

        const attachBus = (bus) => {
            bus.addEventListener('hecos:system:toast', (e) => {
                if (e.detail && e.detail.message) {
                    ctx.notify({
                        type: 'system_info',
                        text: e.detail.message,
                        title: 'Presenter',
                        duration: 0,
                        persist: true
                    });
                }
            });
        };

        const existingBus = window.hecos && window.hecos.core && window.hecos.core.events && window.hecos.core.events.bus;
        if (existingBus) {
            attachBus(existingBus);
        } else {
            const _busInterval = setInterval(() => {
                const bus = window.hecos && window.hecos.core && window.hecos.core.events && window.hecos.core.events.bus;
                if (bus) {
                    clearInterval(_busInterval);
                    attachBus(bus);
                }
            }, 500);
        }
    }

    window.HBSPresenterEvents = {
        applyServerConfig,
        captureSnapshot,
        applySnapshot,
        registerSSEHandlers,
        initDetachBindings,
        bindWindowAndBusListeners,
    };
})();
