/* hecos/modules/web_ui/extensions/companion/static/js/companion_chat_hook.js
 * Chat UI orchestrator for Proactive Companion:
 *   1. Topbar status pill & BroadcastChannel/storage sync with Module Manager.
 *   2. Immediate SSE subscription (`companion_event`, `companion_status_updated`).
 *   3. Event deduplication, startup check-in, and dispatch to chat_bubbles / chat_audio.
 */
(function () {
    'use strict';
    if (window._hecosCompanionChatHookLoaded) return;
    window._hecosCompanionChatHookLoaded = true;

    const NS = (window.HecosCompanionChat = window.HecosCompanionChat || {});
    const MAX_DEDUP_IDS = 80;

    let _pillState = { enabled: true, session_paused: false, preset_override: null, quiet_hours_active: false, quiet_hours_window: '', quiet_hours_override: null };
    const _seenRenderIds = [];
    const _playedAudioIds = [];
    const _deferredEvents = [];
    let _deferredFlushTimer = null;
    const MAX_DEFERRED_EVENTS = 12;

    function _isUserBusyWithMic() {
        return Boolean(
            window.isBackendPTTActive
            || window.isWebAudioRecording
            || window.isTouchHold
            || window._webptt_transcribeAbortController
        );
    }

    function _flushDeferredEvents() {
        if (_deferredFlushTimer !== null) {
            clearTimeout(_deferredFlushTimer);
            _deferredFlushTimer = null;
        }
        if (!_deferredEvents.length) return;
        if (_isUserBusyWithMic()) {
            _deferredFlushTimer = setTimeout(_flushDeferredEvents, 700);
            return;
        }
        const batch = _deferredEvents.splice(0, _deferredEvents.length);
        for (const item of batch) {
            handleCompanionEvent(item.d, Object.assign({}, item.opts, { _fromDeferred: true }));
        }
    }

    NS.flushDeferredEvents = function (delayMs) {
        if (!_deferredEvents.length) return;
        if (_deferredFlushTimer !== null) clearTimeout(_deferredFlushTimer);
        _deferredFlushTimer = setTimeout(_flushDeferredEvents, Math.max(0, Number(delayMs ?? 600)));
    };

    function _rememberId(arr, key) {
        if (!key) return false;
        if (arr.includes(key)) return true;
        arr.push(key);
        if (arr.length > MAX_DEDUP_IDS) arr.shift();
        return false;
    }

    function _buildEventDedupKey(d) {
        if (d && d.event_id) return String(d.event_id);
        const topic = (d && d.event_type) ? String(d.event_type) : 'companion';
        const ts = (d && d.ts) ? String(d.ts) : '';
        const snip = (d && d.text) ? String(d.text).slice(0, 64) : '';
        return `${topic}|${ts}|${snip}`;
    }

    function updatePillUI() {
        const pill = document.getElementById('tb-companion-pill');
        if (!pill) return;
        const lbl = pill.querySelector('.cmp-pill-lbl');
        pill.classList.remove('tool-mode-native', 'tool-mode-direct', 'tool-mode-disabled', 'is-paused', 'is-off');
        if (!_pillState.enabled) {
            pill.style.display = 'none';
            return;
        }
        pill.style.display = 'inline-flex';
        if (_pillState.preset_override === false) {
            pill.classList.add('tool-mode-disabled', 'is-off');
            if (lbl) lbl.textContent = 'Companion: OFF';
            pill.title = 'Proactive Companion muted for this preset/chat — open Preset Manager to configure';
        } else if (_pillState.session_paused) {
            pill.classList.add('tool-mode-direct', 'is-paused');
            if (lbl) lbl.textContent = 'Companion: DND';
            pill.title = 'Proactive Companion paused (DND) — open Preset Manager to configure';
        } else {
            pill.classList.add('tool-mode-native');
            const winTxt = _pillState.quiet_hours_window ? ` (${_pillState.quiet_hours_window})` : '';
            if (lbl) {
                lbl.innerHTML = _pillState.quiet_hours_active
                    ? 'Companion: ON <i class="fas fa-moon cmp-pill-moon" aria-hidden="true"></i>'
                    : 'Companion: ON';
            }
            if (_pillState.quiet_hours_active) {
                const ovTag = _pillState.quiet_hours_override === 'on' ? ' (Manual Override)' : '';
                pill.title = `Proactive Companion active · Night / Quiet Mode${winTxt}${ovTag} is muting non-critical voice`;
            } else if (_pillState.quiet_hours_override === 'off') {
                pill.title = 'Proactive Companion active · Night Mode temporarily OFF for this session';
            } else {
                pill.title = 'Proactive Companion active — open Preset Manager to configure';
            }
        }
    }

    window.companionSyncTopbarPill = function (patch) {
        if (!patch || typeof patch !== 'object') return;
        if (typeof patch.enabled === 'boolean') _pillState.enabled = patch.enabled;
        if (typeof patch.session_paused === 'boolean') _pillState.session_paused = patch.session_paused;
        if (typeof patch.quiet_hours_active === 'boolean') _pillState.quiet_hours_active = patch.quiet_hours_active;
        if (typeof patch.quiet_hours_window === 'string') _pillState.quiet_hours_window = patch.quiet_hours_window;
        if ('quiet_hours_override' in patch) _pillState.quiet_hours_override = patch.quiet_hours_override;
        if ('preset_override' in patch) _pillState.preset_override = patch.preset_override;
        updatePillUI();
    };

    function injectTopbarPill() {
        if (document.getElementById('tb-companion-pill')) return;
        const anchor = document.getElementById('tb-tool-mode-chip') || document.getElementById('model-badge');
        if (!anchor || !anchor.parentNode) return;

        if (typeof NS.ensureCssLoaded === 'function') NS.ensureCssLoaded();
        const pill = document.createElement('div');
        pill.id = 'tb-companion-pill';
        pill.className = 'tool-mode-chip cmp-topbar-pill tool-mode-native';
        pill.setAttribute('role', 'status');
        pill.setAttribute('aria-live', 'polite');
        pill.innerHTML = '<i class="hecos-brand-glyph" aria-hidden="true"></i> <span class="cmp-pill-lbl">Companion: ON</span>';

        anchor.parentNode.insertBefore(pill, anchor.nextSibling);
        fetchInitialStatus();
    }

    async function fetchInitialStatus() {
        try {
            const res = await fetch('/api/ext/companion/status');
            const data = await res.json();
            if (res.ok && data.ok && data.status) {
                _pillState.enabled = Boolean(data.status.enabled);
                _pillState.session_paused = Boolean(data.status.session_paused);
                _pillState.quiet_hours_active = Boolean(data.status.quiet_hours_active);
                _pillState.quiet_hours_window = String(data.status.quiet_hours_window || '');
                _pillState.quiet_hours_override = data.status.quiet_hours_override || null;
                updatePillUI();
            }
        } catch (_) {}
    }

    let _sidebarSyncTimer = null;

    function _syncSidebarForProactiveEvent(d) {
        if (!d || typeof d !== 'object') return;
        const st = window.chatHistoryState;
        const targetSid = String(d.session_id || (st && st.activeSessionId) || '').trim();
        if (!targetSid || !st || !Array.isArray(st.sessions)) return;

        const sess = st.sessions.find((s) => s && s.id === targetSid);
        if (sess) {
            sess.proactive_message_count = Number(sess.proactive_message_count || 0) + 1;
            sess.message_count = Number(sess.message_count || 0) + 1;
            if (d.ts) sess.updated_at = String(d.ts);
            if (targetSid === st.activeSessionId) {
                st.chatModeHasMessages = true;
            }
            if (typeof window.renderSessionList === 'function') {
                window.renderSessionList();
            }
            return;
        }
        // Session not yet in local sidebar list (e.g. created on backend): debounced reload
        if (_sidebarSyncTimer) clearTimeout(_sidebarSyncTimer);
        _sidebarSyncTimer = setTimeout(() => {
            _sidebarSyncTimer = null;
            if (typeof window.loadChatSessions === 'function') {
                window.loadChatSessions();
            }
        }, 600);
    }

    function handleCompanionEvent(d, opts) {
        if (!d || typeof d !== 'object') return;
        const fromStartupHttp = Boolean(opts && opts.fromStartupHttp);
        const fromDeferred = Boolean(opts && opts._fromDeferred);
        const isStartup = d.event_type === 'companion.system.startup';

        // Never interrupt active PTT (Ctrl+Shift), Web chat mic hold, or ongoing STT transcription!
        // Buffer the entire proactive event (bubble + toast + audio) until the user finishes speaking.
        if (!fromDeferred && !isStartup && !d.is_interactive_test && _isUserBusyWithMic()) {
            if (_deferredEvents.length >= MAX_DEFERRED_EVENTS) _deferredEvents.shift();
            _deferredEvents.push({ d, opts: opts || {} });
            // Safety polling fallback in case a release event is missed
            if (_deferredFlushTimer === null) {
                _deferredFlushTimer = setTimeout(_flushDeferredEvents, 1200);
            }
            return;
        }

        const dedupKey = _buildEventDedupKey(d);
        const alreadyRendered = _rememberId(_seenRenderIds, dedupKey);

        const channels = Array.isArray(d.channels) ? d.channels : [];
        const wantsChat = d.show_in_chat === true || channels.includes('webui_chat');
        const wantsToast = d.show_toast === true || channels.includes('webui_toast');
        const allowAudioHere = fromStartupHttp || isStartup || !d.is_interactive_test;
        const globalTtsEnabled = window.currentTTSOn !== false;
        const allowForcedVoice = d.force_speak === true;
        const canAutoplay = Boolean((globalTtsEnabled || allowForcedVoice) && d.audio_url && d.auto_play_browser !== false && allowAudioHere);

        if (!alreadyRendered && d.text) {
            if (wantsChat && typeof NS.renderCompanionChatBubble === 'function') {
                const autoplayForBubble = Boolean(canAutoplay && !_rememberId(_playedAudioIds, dedupKey));
                NS.renderCompanionChatBubble(d, 0, { autoplayAudio: autoplayForBubble });
                _syncSidebarForProactiveEvent(d);
            }
            if (wantsToast && typeof NS.showCompanionToast === 'function') {
                const prefix = d.preset_name ? `[${d.preset_name}] ` : '[Companion] ';
                NS.showCompanionToast(prefix + d.text, d.severity || 'info');
            }
        }

        if ((!wantsChat || !d.text) && canAutoplay && typeof NS.playCompanionAudio === 'function') {
            if (!_rememberId(_playedAudioIds, dedupKey)) {
                NS.playCompanionAudio(d.audio_url, {
                    sessionId: d.session_id || (window.chatHistoryState && window.chatHistoryState.activeSessionId) || '',
                    personaName: d.persona_name || '',
                });
            }
        }
    }

    function bindSSEHandlers() {
        window._hecosSSEHandlers = window._hecosSSEHandlers || {};

        window._hecosSSEHandlers['companion_status_updated'] = function (ev) {
            const d = (ev && ev.data) || ev || {};
            if (typeof d.enabled === 'boolean') _pillState.enabled = d.enabled;
            if (typeof d.session_paused === 'boolean') _pillState.session_paused = d.session_paused;
            if (typeof d.quiet_hours_active === 'boolean') _pillState.quiet_hours_active = d.quiet_hours_active;
            if (typeof d.quiet_hours_window === 'string') _pillState.quiet_hours_window = d.quiet_hours_window;
            if ('quiet_hours_override' in d) _pillState.quiet_hours_override = d.quiet_hours_override;
            updatePillUI();
        };

        window._hecosSSEHandlers['companion_event'] = function (ev) {
            const d = (ev && ev.data) || ev || {};
            handleCompanionEvent(d, { fromStartupHttp: false });
        };
    }

    async function requestStartupCheckinOnce() {
        try {
            const res = await fetch('/api/ext/companion/startup-checkin', { method: 'POST' });
            const data = await res.json();
            if (res.ok && data.ok && data.delivered && data.event) {
                handleCompanionEvent(data.event, { fromStartupHttp: true });
            }
        } catch (_) {}
    }

    function bindModuleManagerSync() {
        try {
            if (typeof BroadcastChannel !== 'undefined') {
                const ch = new BroadcastChannel('hecos_companion_sync');
                ch.onmessage = (ev) => {
                    if (ev && ev.data && ev.data.type === 'module_enabled_changed') {
                        _pillState.enabled = Boolean(ev.data.enabled);
                        updatePillUI();
                    }
                };
            }
        } catch (_) {}
        window.addEventListener('storage', (ev) => {
            if (ev.key === 'hecos_companion_module_enabled_event' && ev.newValue) {
                try {
                    const parsed = JSON.parse(ev.newValue);
                    _pillState.enabled = Boolean(parsed.enabled);
                    updatePillUI();
                } catch (_) {}
            }
        });
    }

    bindSSEHandlers();

    function boot() {
        if (typeof NS.bindAudioBusOnce === 'function') NS.bindAudioBusOnce();
        bindModuleManagerSync();
        injectTopbarPill();
        if (typeof window.renderHistoryMessages === 'function' && !window._cmpWrappedRenderHistory) {
            window._cmpWrappedRenderHistory = true;
            const _origRenderHistory = window.renderHistoryMessages;
            window.renderHistoryMessages = function () {
                const res = _origRenderHistory.apply(this, arguments);
                try {
                    if (typeof NS.decorateRestoredProactiveBubbles === 'function') {
                        NS.decorateRestoredProactiveBubbles();
                    }
                } catch (_) {}
                return res;
            };
        }
        if (typeof NS.decorateRestoredProactiveBubbles === 'function') {
            NS.decorateRestoredProactiveBubbles();
            setTimeout(NS.decorateRestoredProactiveBubbles, 900);
        }
        setTimeout(requestStartupCheckinOnce, 1400);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => setTimeout(boot, 80));
    } else {
        setTimeout(boot, 80);
    }
})();
