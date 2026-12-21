/**
 * Hecos Presenter — Subbar Playbook Pill & Simulation Controls
 * presenter_ui_playbook_pill.js
 */
(function () {
    'use strict';

    function _escapeHtml(str) {
        if (window.HBSPresenterFeedUI && typeof window.HBSPresenterFeedUI.escapeHtml === 'function') {
            return window.HBSPresenterFeedUI.escapeHtml(str);
        }
        return String(str || '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    function _extractRoleName(val, fallback) {
        if (typeof val === 'string' && val.trim()) return val.trim();
        if (val && typeof val === 'object') {
            if (typeof val.role === 'string' && val.role.trim()) return val.role.trim();
            if (typeof val.name === 'string' && val.name.trim()) return val.name.trim();
        }
        return fallback;
    }

    async function simAction(action, e) {
        if (e) {
            e.preventDefault();
            e.stopPropagation();
        }
        try {
            const chatId = (window.chatHistoryState && window.chatHistoryState.activeSessionId) ||
                localStorage.getItem('hecos_active_session_id') ||
                window.currentSessionId ||
                window.selectedSessionId ||
                (window.privacy_manager && typeof window.privacy_manager.get_session_id === 'function' ? window.privacy_manager.get_session_id() : 'default') ||
                'default';

            const res = await fetch(`/api/ext/presenter/simulation/${action}`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ chat_id: chatId })
            });
            const data = await res.json();
            if (data.ok) {
                if (window.Presenter && typeof window.Presenter.updatePlaybookStatus === 'function') {
                    window.Presenter.updatePlaybookStatus(true);
                }
            } else {
                alert(`Simulation action failed: ${data.error || 'Unknown error'}`);
            }
        } catch (err) {
            console.error(`[Simulation] ${action} failed:`, err);
        }
    }

    function renderPlaybookPill(status) {
        const emb = document.getElementById('hbs-presenter-embedded');
        if (!emb) return;
        if (emb.classList.contains('netsearch-presenter-embedded') || emb.closest('.search-copilot') || (window.location && window.location.pathname.includes('/netsearch'))) {
            const existing = emb.querySelector('#hbs-presenter-playbook-pill');
            if (existing) existing.style.display = 'none';
            return;
        }
        const pill = emb.querySelector('#hbs-presenter-playbook-pill');
        if (!pill) return;

        if (!status || !status.installed) {
            pill.style.display = 'none';
            return;
        }

        pill.style.display = 'inline-flex';

        if (status.has_active && status.active_playbook) {
            const pb = status.active_playbook;
            const sim = status.simulation || { status: 'idle', turn_count: 0, swapped: false, violations: [] };
            const m = pb.mission || {};
            const iconClass = pb.icon || 'fa-book-open';
            const modeLabel = pb.mode ? pb.mode.charAt(0).toUpperCase() + pb.mode.slice(1) : 'Training';
            const simStatus = sim.status || 'idle';
            const isRunning = simStatus === 'running';
            const isPaused = simStatus === 'paused';
            const isSwapped = !!sim.swapped;

            const rawUser = _extractRoleName(m.user_role, 'User');
            const rawChat = _extractRoleName(m.chat_role, 'Interlocutor');
            const effUser = _extractRoleName(sim.user_role, isSwapped ? rawChat : rawUser);
            const effChat = _extractRoleName(sim.chat_role, isSwapped ? rawUser : rawChat);

            const swapTitle = isSwapped
                ? `⇄ Swap Roles (ACTIVE) — Roles are inverted: You play [${effUser}], AI plays [${effChat}] (Click to restore original roles)`
                : `⇄ Swap Roles — Current: You play [${effUser}], AI plays [${effChat}] (Click to invert roles)`;

            let dotStyle = 'background:#64748b;';
            let simBadge = `<span style="font-size:9px; color:#94a3b8; background:rgba(148,163,184,0.15); padding:2px 8px; border-radius:20px; border:1px solid rgba(148,163,184,0.25);">IDLE</span>`;
            let simButtons = `
                <button class="pb-sim-btn pb-sim-btn-play" onclick="window.HBSPresenterUI.simAction('start', event)" title="Start Live Simulation (Activate Mission, Roles &amp; Rules)">
                    <i class="fas fa-play" style="font-size:8px;"></i> Start
                </button>
                <button class="pb-sim-btn pb-sim-btn-swap ${isSwapped ? 'swapped' : ''}" onclick="window.HBSPresenterUI.simAction('swap', event)" title="${_escapeHtml(swapTitle)}">
                    <i class="fas fa-exchange-alt"></i> ${isSwapped ? 'Swapped' : 'Swap'}
                </button>
            `;

            if (isRunning) {
                dotStyle = 'background:#10b981; box-shadow:0 0 7px #10b981;';
                simBadge = `<span style="font-size:9px; font-weight:700; color:#10b981; background:rgba(16,185,129,0.15); padding:2px 8px; border-radius:20px; border:1px solid rgba(16,185,129,0.3);">RUNNING (T${sim.turn_count || 0})</span>`;
                simButtons = `
                    <button class="pb-sim-btn pb-sim-btn-pause" onclick="window.HBSPresenterUI.simAction('pause', event)" title="Pause Simulation">
                        <i class="fas fa-pause"></i>
                    </button>
                    <button class="pb-sim-btn pb-sim-btn-stop" onclick="window.HBSPresenterUI.simAction('stop', event)" title="Stop Simulation (Return to Normal Chat)">
                        <i class="fas fa-stop"></i>
                    </button>
                    <button class="pb-sim-btn pb-sim-btn-swap ${isSwapped ? 'swapped' : ''}" onclick="window.HBSPresenterUI.simAction('swap', event)" title="${_escapeHtml(swapTitle)}">
                        <i class="fas fa-exchange-alt"></i> ${isSwapped ? 'Swapped' : 'Swap'}
                    </button>
                `;
            } else if (isPaused) {
                dotStyle = 'background:#f59e0b; box-shadow:0 0 7px #f59e0b;';
                simBadge = `<span style="font-size:9px; font-weight:700; color:#fbbf24; background:rgba(245,158,11,0.15); padding:2px 8px; border-radius:20px; border:1px solid rgba(245,158,11,0.3);">PAUSED</span>`;
                simButtons = `
                    <button class="pb-sim-btn pb-sim-btn-play" onclick="window.HBSPresenterUI.simAction('start', event)" title="Resume Simulation">
                        <i class="fas fa-play"></i>
                    </button>
                    <button class="pb-sim-btn pb-sim-btn-stop" onclick="window.HBSPresenterUI.simAction('stop', event)" title="Stop Simulation">
                        <i class="fas fa-stop"></i>
                    </button>
                    <button class="pb-sim-btn pb-sim-btn-swap ${isSwapped ? 'swapped' : ''}" onclick="window.HBSPresenterUI.simAction('swap', event)" title="${_escapeHtml(swapTitle)}">
                        <i class="fas fa-exchange-alt"></i> ${isSwapped ? 'Swapped' : 'Swap'}
                    </button>
                `;
            }

            const tabLines = (pb.tabs || []).map((t, idx) => {
                const tgt = (t.target || 'presenter').toUpperCase();
                const mark = t.enabled !== false ? '✓' : '✗';
                return `  ${idx + 1}. [${mark}] ${t.name || 'Tab'} (${tgt})`;
            }).join('\n');

            pill.classList.remove('inactive');
            pill.title = `Active Playbook: ${pb.name} (${modeLabel} Mode)\n` +
                `Simulation: ${simStatus.toUpperCase()}` + (isSwapped ? ' [Roles Swapped]' : '') + `\n` +
                `Assigned Roles:\n  • You (User): ${effUser}\n  • Chat (AI): ${effChat}\n` +
                `Active Tabs: ${pb.enabled_tabs}/${pb.total_tabs} injected into prompts\n\n` +
                `Tabs & Target Breakdown:\n${tabLines}\n\n` +
                `Click name to open Playbooks Hub`;

            pill.innerHTML = `
                <div class="dot-active" style="${dotStyle}" title="Simulation ${simStatus}"></div>
                <i class="fas ${_escapeHtml(iconClass)}" style="color:#60a5fa; font-size:10px;"></i>
                <span class="pb-name-click" style="font-weight:600; color:#fff; overflow:hidden; text-overflow:ellipsis; max-width:110px; cursor:pointer;" title="Open Playbooks Studio">${_escapeHtml(pb.name)}</span>
                ${simBadge}
                <div class="pb-sim-actions" style="display:inline-flex; align-items:center; gap:4px; margin-left:4px;">
                    ${simButtons}
                </div>
            `;
            pill.onclick = (e) => {
                if (e.target.closest('.pb-sim-btn')) return;
                e.stopPropagation();
                window.open('/hecos/config/ui#playbooks', '_blank');
            };
        } else {
            pill.classList.add('inactive');
            pill.title = `Playbooks Engine installed (${status.total_installed || 0} available), but none currently active.\nClick to configure.`;
            pill.innerHTML = `
                <div class="dot-inactive" title="Inactive"></div>
                <i class="fas fa-book-open" style="color:var(--muted); font-size:10px;"></i>
                <span style="color:var(--muted); font-size:10.5px; font-weight:500;">Playbook: Off</span>
            `;
            pill.onclick = (e) => {
                e.stopPropagation();
                window.open('/hecos/config/ui#playbooks', '_blank');
            };
        }
    }

    window.HBSPresenterPlaybookPill = {
        simAction,
        renderPlaybookPill,
    };
})();
