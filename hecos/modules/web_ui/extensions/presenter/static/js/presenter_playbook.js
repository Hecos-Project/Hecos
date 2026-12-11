/**
 * Hecos Presenter — Playbook Status, System Briefing & Shortcuts Module
 * Extracted from presenter.js for cleaner separation of concerns.
 */
(function() {
    'use strict';

    const STATE = window.HBSPresenterState;
    const UI = window.HBSPresenterUI;

    function _getRoleStr(val, fallback) {
        if (typeof val === 'string' && val.trim()) return val.trim();
        if (val && typeof val === 'object') {
            if (typeof val.role === 'string' && val.role.trim()) return val.role.trim();
            if (typeof val.name === 'string' && val.name.trim()) return val.name.trim();
        }
        return fallback;
    }

    async function runBriefing(notifyFn, onAfterItems) {
        if (window._briefingInProgress) return;
        if (STATE.mode !== 'notifications' && STATE.mode !== 'both') return;
        window._briefingInProgress = true;
        try {
            const res = await fetch('/api/ext/presenter/briefing');
            const data = await res.json();
            if (data.ok && data.items && data.items.length > 0) {
                let delay = 0;
                for (const item of data.items) {
                    setTimeout(() => {
                        notifyFn({
                            type: item.type || 'system_info',
                            text: item.text,
                            title: 'System Briefing',
                            duration: 0,
                            persist: false
                        });
                    }, delay);
                    delay += 600;
                }
                if (typeof onAfterItems === 'function') {
                    onAfterItems();
                }
            }
        } catch (e) {
            console.warn('[Presenter] Briefing fetch failed:', e);
        } finally {
            setTimeout(() => { window._briefingInProgress = false; }, 3000);
        }
    }

    async function updatePlaybookStatus(notify, notifyFn) {
        try {
            const emb = UI.getEmbedded();
            if (emb && (emb.classList.contains('netsearch-presenter-embedded') || emb.closest('.search-copilot') || (window.location && window.location.pathname.includes('/netsearch')))) {
                const pill = emb.querySelector('#hbs-presenter-playbook-pill');
                if (pill) pill.style.display = 'none';
                return;
            }
            const chatId = (window.chatHistoryState && window.chatHistoryState.activeSessionId) ||
                           localStorage.getItem('hecos_active_session_id') ||
                           (window.privacy_manager && typeof window.privacy_manager.get_session_id === 'function' ? window.privacy_manager.get_session_id() : 'default') ||
                           'default';
            const res = await fetch(`/api/ext/presenter/playbook_status?chat_id=${encodeURIComponent(chatId)}`);
            const data = await res.json();
            if (!data.ok) return;

            if (UI.renderPlaybookPill) {
                UI.renderPlaybookPill(data);
            }

            if (!notify) return;

            if (data.has_active && data.active_playbook) {
                const pb = data.active_playbook;
                const tabList = (pb.tabs || [])
                    .filter(t => t.enabled !== false)
                    .map(t => `${t.name} [${(t.target || 'presenter').toUpperCase()}]`)
                    .join('  •  ');

                notifyFn({
                    type: 'system_status',
                    text: `📖 Playbook active: <strong>${pb.name}</strong> (${pb.mode.toUpperCase()}) — ${pb.enabled_tabs}/${pb.total_tabs} tabs enabled`,
                    title: 'Presenter',
                    duration: 7000,
                    persist: true
                });

                const sim = data.simulation || {};
                const effUser = _getRoleStr(sim.user_role, _getRoleStr(pb.effective_user_role, _getRoleStr((pb.mission || {}).user_role, 'User')));
                const effChat = _getRoleStr(sim.chat_role, _getRoleStr(pb.effective_chat_role, _getRoleStr((pb.mission || {}).chat_role, 'Chat AI')));
                const isSwapped = !!sim.swapped;

                notifyFn({
                    type: 'system_info',
                    text: `🎭 Simulation Roles: <strong>You:</strong> ${effUser} • <strong>Chat AI:</strong> ${effChat}${isSwapped ? ' <em>(⇄ Swapped)</em>' : ''}`,
                    title: 'Presenter',
                    duration: 7000,
                    persist: true
                });
                if (tabList) {
                    notifyFn({
                        type: 'system_info',
                        text: `🎯 Playbook Targets: ${tabList}`,
                        title: 'Presenter',
                        duration: 7000,
                        persist: true
                    });
                }
            } else if (data.installed) {
                notifyFn({
                    type: 'system_info',
                    text: '📖 Playbooks inactive: all playbooks disabled.',
                    title: 'Presenter',
                    duration: 5000,
                    persist: true
                });
            }
        } catch (e) {
            console.debug('[Presenter] Playbook status check error:', e);
        }
    }

    function _prettyCombo(raw) {
        const map = {
            ctrl: 'Ctrl', shift: 'Shift', alt: 'Alt',
            meta: 'Cmd', cmd: 'Cmd', escape: 'Esc', esc: 'Esc',
            space: 'Space', enter: 'Enter', tab: 'Tab', home: 'Home'
        };
        return String(raw || '')
            .split('+')
            .map((part) => {
                const p = part.trim();
                const low = p.toLowerCase();
                if (map[low]) return map[low];
                if (/^f\d{1,2}$/i.test(p)) return p.toUpperCase();
                return p.length === 1 ? p.toUpperCase() : p;
            })
            .join('+');
    }

    function logShortcuts(notifyFn) {
        if (!window.HKS_ACTIONS || !window.HKS_BINDINGS) return;
        const _esc = (s) => String(s || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
        const items = [];
        for (const action of window.HKS_ACTIONS.getAll()) {
            const combo = window.HKS_BINDINGS.get(action.id);
            if (combo) {
                items.push(
                    `<span class="pf-shortcut-item"><kbd class="pf-kbd">${_esc(_prettyCombo(combo))}</kbd><span class="pf-shortcut-lbl">${_esc(action.label)}</span></span>`
                );
            }
        }
        if (items.length > 0) {
            notifyFn({
                type: 'tip',
                text: `<span class="pf-key">Shortcuts:</span><span class="pf-shortcuts-list">${items.join('')}</span>`,
                title: 'Presenter',
                duration: 0,
                persist: false
            });
        }
    }

    window.HBSPresenterPlaybook = {
        runBriefing,
        updatePlaybookStatus,
        logShortcuts,
    };
})();
