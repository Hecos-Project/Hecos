/* hdcs_panel.js — Direct Commands (HDCS) Control Panel Controller */
(function () {
    'use strict';

    const PAGE_STEP = 50;
    const state = {
        commands: [],
        stats: null,
        config: {
            save_to_memory: true,
            disabled_commands: [],
            custom_aliases: {},
        },
        query: '',
        category: 'ALL',
        onlyDisabled: false,
        visibleLimit: PAGE_STEP,
        loading: false,
    };

    function _esc(str) {
        return String(str ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function _toast(msg, isErr) {
        if (typeof window.showToast === 'function') {
            window.showToast(msg, isErr ? 'error' : 'success');
        } else if (typeof window.setSaveMsg === 'function') {
            window.setSaveMsg(msg, isErr ? 'err' : 'ok');
        }
    }

    function _setStatus(msg, isErr) {
        const el = document.getElementById('hdcs-save-status');
        if (!el) return;
        el.textContent = msg || '';
        el.style.color = isErr ? 'var(--red, #ef4444)' : 'var(--green, #10b981)';
        if (msg) {
            setTimeout(() => {
                if (el.textContent === msg) el.textContent = '';
            }, 3000);
        }
    }

    function _syncHotkeyBadge() {
        const el = document.getElementById('hdcs-hotkey-label');
        if (!el) return;
        try {
            const raw = window.HKS_Bindings && typeof window.HKS_Bindings.get === 'function'
                ? window.HKS_Bindings.get('ui.open_hdcs')
                : 'ctrl+space';
            if (raw) {
                el.textContent = String(raw).split('+').map(p => p.charAt(0).toUpperCase() + p.slice(1)).join('+');
            }
        } catch (_) {
            el.textContent = 'Ctrl+Space';
        }
    }

    function _renderStats() {
        const row = document.getElementById('hdcs-stats-row');
        if (!row) return;
        const st = state.stats || {
            total: state.commands.length,
            enabled: state.commands.filter(c => !c.disabled).length,
            disabled: state.commands.filter(c => c.disabled).length,
            aliases: 0,
            custom_aliases: Object.keys(state.config.custom_aliases || {}).length,
        };
        row.innerHTML = `
            <span class="hdcs-pill is-accent"><i class="fas fa-terminal"></i> ${st.total} Total</span>
            <span class="hdcs-pill is-ok"><i class="fas fa-check-circle"></i> ${st.enabled} Active</span>
            ${st.disabled > 0 ? `<span class="hdcs-pill is-warn"><i class="fas fa-pause-circle"></i> ${st.disabled} Disabled</span>` : `<span class="hdcs-pill"><i class="fas fa-pause-circle"></i> 0 Disabled</span>`}
            <span class="hdcs-pill"><i class="fas fa-tags"></i> ${st.aliases} Aliases</span>
            <span class="hdcs-pill"><i class="fas fa-link"></i> ${st.custom_aliases} Custom</span>
        `;
    }

    function _renderDatalist() {
        const dl = document.getElementById('hdcs-cmd-datalist');
        if (!dl) return;
        dl.innerHTML = state.commands.slice(0, 500).map(c => {
            const primary = (c.aliases && c.aliases[0]) ? c.aliases[0] : `/${c.id}`;
            return `<option value="${_esc(c.id)}">${_esc(primary)} — ${_esc((c.description || '').slice(0, 60))}</option>`;
        }).join('');
    }

    function _renderAliases() {
        const box = document.getElementById('hdcs-alias-list');
        if (!box) return;
        const entries = Object.entries(state.config.custom_aliases || {}).sort((a, b) => a[0].localeCompare(b[0]));
        if (!entries.length) {
            box.innerHTML = '<span style="font-size:12px; color:var(--muted);">No custom aliases configured yet.</span>';
            return;
        }
        box.innerHTML = entries.map(([alias, target]) => `
            <span class="hdcs-alias-chip">
                <code>${_esc(alias)}</code>
                <i class="fas fa-arrow-right" style="font-size:10px; color:var(--muted);"></i>
                <span>${_esc(target)}</span>
                <button type="button" class="hdcs-alias-del" title="Remove alias ${_esc(alias)}" onclick="HDCS_Panel.removeAlias('${_esc(alias)}')">
                    <i class="fas fa-times"></i>
                </button>
            </span>
        `).join('');
    }

    function _renderCategories() {
        const bar = document.getElementById('hdcs-cat-bar');
        if (!bar) return;
        const counts = {};
        state.commands.forEach(c => {
            const cat = c.category || 'CORE';
            counts[cat] = (counts[cat] || 0) + 1;
        });
        const sorted = Object.keys(counts).sort((a, b) => counts[b] - counts[a]);
        const allBtn = `<button type="button" class="hdcs-cat-btn ${state.category === 'ALL' ? 'active' : ''}" onclick="HDCS_Panel.setCategory('ALL')">ALL (${state.commands.length})</button>`;
        bar.innerHTML = allBtn + sorted.map(cat =>
            `<button type="button" class="hdcs-cat-btn ${state.category === cat ? 'active' : ''}" onclick="HDCS_Panel.setCategory('${_esc(cat)}')">${_esc(cat)} (${counts[cat]})</button>`
        ).join('');
    }

    function _filteredCommands() {
        const q = state.query.trim().toLowerCase().replace(/^\//, '');
        return state.commands.filter(c => {
            if (state.category !== 'ALL' && (c.category || 'CORE') !== state.category) return false;
            if (state.onlyDisabled && !c.disabled) return false;
            if (!q) return true;
            const hay = [
                c.id || '',
                (c.aliases || []).join(' '),
                c.description || '',
                c.usage || '',
                c.plugin_tag || '',
                c.category || '',
            ].join(' ').toLowerCase();
            return hay.includes(q);
        });
    }

    function _renderIcon(icon) {
        if (window.HecosCmd && typeof window.HecosCmd.renderIcon === 'function') {
            return window.HecosCmd.renderIcon(icon);
        }
        const raw = String(icon || '').trim();
        if (/^<i\s+class="((?:fa[srbl]|fa)\s+fa-[a-z0-9-]+(?:\s+fa-[a-z0-9-]+)*)"\s*(?:aria-hidden="true")?><\/i>$/i.test(raw)) {
            return raw.replace(/\bfa-bolt\b/g, 'fa-terminal');
        }
        return '<i class="fas fa-terminal" aria-hidden="true"></i>';
    }

    function _renderRecents() {
        const wrap = document.getElementById('hdcs-recent-bar');
        const listEl = document.getElementById('hdcs-recent-list');
        if (!wrap || !listEl) return;
        let recents = [];
        try {
            if (window.HecosCmd && typeof window.HecosCmd.getHistory === 'function') {
                recents = window.HecosCmd.getHistory();
            } else {
                const raw = JSON.parse(localStorage.getItem('hecos_hdcs_recent_commands') || '[]');
                recents = Array.isArray(raw) ? raw : [];
            }
        } catch (_) {}
        if (!recents.length) {
            wrap.style.display = 'none';
            return;
        }
        wrap.style.display = 'flex';
        listEl.innerHTML = recents.slice(0, 8).map(it => {
            const cmd = String((it && it.cmd) || '').trim();
            if (!cmd) return '';
            const cnt = (it && it.count > 1) ? ` <span style="opacity:.6;">×${it.count}</span>` : '';
            return `<button type="button" class="hdcs-cat-btn" style="font-family:'JetBrains Mono',monospace;font-size:11px;" data-recent-cmd="${_esc(cmd)}" onclick="HDCS_Panel.openTester(this.dataset.recentCmd)" title="Load into quick tester">${_esc(cmd)}${cnt}</button>`;
        }).join('');
    }

    function _renderCommands() {
        const list = document.getElementById('hdcs-cmd-list');
        const cnt = document.getElementById('hdcs-filtered-count');
        const moreWrap = document.getElementById('hdcs-more-wrap');
        const moreBtn = document.getElementById('hdcs-more-btn');
        if (!list) return;

        const filtered = _filteredCommands();
        if (cnt) {
            cnt.textContent = `Showing ${Math.min(filtered.length, state.visibleLimit)} of ${filtered.length}`;
        }

        if (!filtered.length) {
            list.innerHTML = '<div class="hdcs-empty">No commands match the current filters.</div>';
            if (moreWrap) moreWrap.style.display = 'none';
            return;
        }

        const slice = filtered.slice(0, state.visibleLimit);
        list.innerHTML = slice.map(c => {
            const aliases = Array.isArray(c.aliases) && c.aliases.length ? c.aliases : [`/${c.id}`];
            const primary = aliases[0];
            const customSet = new Set(c.custom_aliases || []);
            const extraAliases = aliases.slice(1).map(a =>
                `<span class="hdcs-pill${customSet.has(a) ? ' is-accent' : ''}" style="padding:1px 6px; font-size:10.5px;">${_esc(a)}</span>`
            ).join('');
            const authBadge = c.requires_auth === 'admin'
                ? '<span class="hdcs-pill is-warn" style="padding:1px 6px; font-size:10px;"><i class="fas fa-shield-halved"></i> admin</span>'
                : '';
            const pluginBadge = c.plugin_tag
                ? `<span class="hdcs-pill" style="padding:1px 6px; font-size:10px;">${_esc(c.plugin_tag)}</span>`
                : '';
            const catBadge = `<span class="hdcs-pill" style="padding:1px 6px; font-size:10px;">${_esc(c.category || 'CORE')}</span>`;
            const sampleCmd = c.example || c.usage || primary;

            return `
            <div class="hdcs-cmd-row${c.disabled ? ' is-disabled' : ''}" data-cmd-id="${_esc(c.id)}">
                <div class="hdcs-cmd-main">
                    <span class="hdcs-cmd-icon">${_renderIcon(c.icon)}</span>
                    <div class="hdcs-cmd-info">
                        <div class="hdcs-cmd-head">
                            <span class="hdcs-cmd-primary">${_esc(primary)}</span>
                            ${extraAliases}
                            ${catBadge}
                            ${pluginBadge}
                            ${authBadge}
                            ${c.disabled ? '<span class="hdcs-pill is-warn" style="padding:1px 6px; font-size:10px;">DISABLED</span>' : ''}
                        </div>
                        <div class="hdcs-cmd-desc">${_esc(c.description || 'No description provided.')}</div>
                        <div class="hdcs-cmd-meta">
                            ${c.usage ? `<span>Usage: <code>${_esc(c.usage)}</code></span>` : ''}
                            ${c.example ? `<span>Example: <code>${_esc(c.example)}</code></span>` : ''}
                        </div>
                    </div>
                </div>
                <div class="hdcs-cmd-actions">
                    <button type="button" class="hdcs-mini-btn" title="Copy primary command" onclick="HDCS_Panel.copyText('${_esc(primary)}')">
                        <i class="fas fa-copy"></i>
                    </button>
                    <button type="button" class="hdcs-mini-btn" title="Load into quick tester" onclick="HDCS_Panel.openTester('${_esc(sampleCmd)}')">
                        <i class="fas fa-play"></i>
                    </button>
                    <label class="switch" title="${c.disabled ? 'Enable command' : 'Disable command'}" style="margin:0;">
                        <input type="checkbox" ${c.disabled ? '' : 'checked'} onchange="HDCS_Panel.toggleCommand('${_esc(c.id)}', this.checked)">
                        <span class="slider"></span>
                    </label>
                </div>
            </div>`;
        }).join('');

        if (moreWrap && moreBtn) {
            const remaining = filtered.length - slice.length;
            if (remaining > 0) {
                moreWrap.style.display = 'flex';
                moreBtn.textContent = `Show ${Math.min(PAGE_STEP, remaining)} more (${remaining} remaining)`;
            } else {
                moreWrap.style.display = 'none';
            }
        }
    }

    async function loadAll() {
        if (state.loading) return;
        state.loading = true;
        try {
            const [cfgRes, listRes] = await Promise.all([
                fetch('/api/commands/config'),
                fetch('/api/commands/list?include_disabled=1'),
            ]);
            const cfgData = await cfgRes.json();
            const listData = await listRes.json();
            if (cfgData.ok && cfgData.config) {
                state.config = Object.assign(
                    { save_to_memory: true, disabled_commands: [], custom_aliases: {} },
                    cfgData.config
                );
            }
            if (listData.ok && Array.isArray(listData.commands)) {
                state.commands = listData.commands;
            }
            state.stats = listData.stats || cfgData.stats || null;

            const memEl = document.getElementById('hdcs-save-to-memory');
            if (memEl) memEl.checked = state.config.save_to_memory !== false;

            _syncHotkeyBadge();
            _renderStats();
            _renderDatalist();
            _renderAliases();
            _renderCategories();
            _renderRecents();
            _renderCommands();
        } catch (err) {
            console.error('[HDCS_Panel] Failed to load:', err);
            const list = document.getElementById('hdcs-cmd-list');
            if (list) list.innerHTML = `<div class="hdcs-empty" style="color:var(--red,#ef4444);">Failed to load HDCS commands: ${_esc(err.message || err)}</div>`;
        } finally {
            state.loading = false;
        }
    }

    async function persistConfig(patch, statusMsg) {
        try {
            const res = await fetch('/api/commands/config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(patch),
            });
            const data = await res.json();
            if (!res.ok || !data.ok) {
                _setStatus(data.error || 'Save failed', true);
                _toast(data.error || 'Failed to save HDCS config', true);
                return false;
            }
            state.config = data.config || state.config;
            state.stats = data.stats || state.stats;
            _setStatus(statusMsg || 'Saved');
            await loadAll();
            return true;
        } catch (err) {
            _setStatus('Save error', true);
            _toast('HDCS save error: ' + err, true);
            return false;
        }
    }

    const HDCS_Panel = {
        init: () => loadAll(),
        onSearch: (val) => {
            state.query = String(val || '');
            state.visibleLimit = PAGE_STEP;
            _renderCommands();
        },
        setCategory: (cat) => {
            state.category = cat || 'ALL';
            state.visibleLimit = PAGE_STEP;
            _renderCategories();
            _renderRecents();
            _renderCommands();
        },
        onToggleDisabledOnly: (checked) => {
            state.onlyDisabled = Boolean(checked);
            state.visibleLimit = PAGE_STEP;
            _renderCommands();
        },
        showMore: () => {
            state.visibleLimit += PAGE_STEP;
            _renderCommands();
        },
        saveSettings: async () => {
            const memEl = document.getElementById('hdcs-save-to-memory');
            await persistConfig({ save_to_memory: Boolean(memEl ? memEl.checked : true) }, 'Settings saved');
        },
        toggleCommand: async (cmdId, enabled) => {
            const set = new Set(state.config.disabled_commands || []);
            if (enabled) set.delete(cmdId);
            else set.add(cmdId);
            await persistConfig({ disabled_commands: Array.from(set) }, enabled ? `Enabled /${cmdId}` : `Disabled /${cmdId}`);
        },
        addAlias: async () => {
            const aliasEl = document.getElementById('hdcs-alias-input');
            const targetEl = document.getElementById('hdcs-alias-target');
            let alias = (aliasEl?.value || '').trim().toLowerCase();
            const target = (targetEl?.value || '').trim();
            if (!alias || !target) {
                _toast('Enter both an alias and a target command.', true);
                return;
            }
            if (!alias.startsWith('/')) alias = '/' + alias;
            if (alias.includes(' ')) {
                _toast('Custom alias cannot contain spaces.', true);
                return;
            }
            const nextAliases = Object.assign({}, state.config.custom_aliases || {});
            nextAliases[alias] = target;
            const ok = await persistConfig({ custom_aliases: nextAliases }, `Added ${alias}`);
            if (ok && aliasEl && targetEl) {
                aliasEl.value = '';
                targetEl.value = '';
            }
        },
        removeAlias: async (alias) => {
            const nextAliases = Object.assign({}, state.config.custom_aliases || {});
            delete nextAliases[alias];
            await persistConfig({ custom_aliases: nextAliases }, `Removed ${alias}`);
        },
        reloadRegistry: async () => {
            const btn = document.getElementById('hdcs-reload-btn');
            if (btn) btn.disabled = true;
            try {
                const res = await fetch('/api/commands/reload', { method: 'POST' });
                const data = await res.json();
                if (res.ok && data.ok) {
                    _toast(`Reloaded ${data.stats?.total ?? 0} commands`);
                    await loadAll();
                } else {
                    _toast(data.error || 'Reload failed', true);
                }
            } catch (err) {
                _toast('Reload error: ' + err, true);
            } finally {
                if (btn) btn.disabled = false;
            }
        },
        copyText: async (text) => {
            try {
                await navigator.clipboard.writeText(text);
                _toast(`Copied ${text}`);
            } catch (_) {
                _toast('Copy failed', true);
            }
        },
        openTester: (cmd) => {
            const box = document.getElementById('hdcs-test-box');
            const inp = document.getElementById('hdcs-test-input');
            if (box) box.style.display = 'block';
            if (inp) {
                inp.value = cmd || '/help';
                inp.focus();
            }
        },
        closeTester: () => {
            const box = document.getElementById('hdcs-test-box');
            if (box) box.style.display = 'none';
        },
        runTestCommand: async () => {
            const inp = document.getElementById('hdcs-test-input');
            const out = document.getElementById('hdcs-test-output');
            const btn = document.getElementById('hdcs-test-run-btn');
            const raw = (inp?.value || '').trim();
            if (!raw) return;
            if (btn) btn.disabled = true;
            if (out) {
                out.style.display = 'block';
                out.textContent = 'Running...';
                out.style.borderColor = 'var(--border)';
            }
            try {
                if (window.HecosCmd && typeof window.HecosCmd.recordHistory === 'function') {
                    window.HecosCmd.recordHistory(raw);
                    _renderRecents();
                }
                const res = await fetch('/api/commands/run', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ cmd: raw, context: 'hub' }),
                });
                const data = await res.json();
                if (out) {
                    out.textContent = data.output || data.error || JSON.stringify(data, null, 2);
                    out.style.borderColor = data.ok ? 'rgba(16,185,129,0.5)' : 'rgba(239,68,68,0.5)';
                }
            } catch (err) {
                if (out) {
                    out.textContent = 'Error: ' + (err.message || err);
                    out.style.borderColor = 'rgba(239,68,68,0.5)';
                }
            } finally {
                if (btn) btn.disabled = false;
            }
        },
        clearRecents: () => {
            try {
                if (window.HecosCmd && typeof window.HecosCmd.clearHistory === 'function') {
                    window.HecosCmd.clearHistory();
                } else {
                    localStorage.removeItem('hecos_hdcs_recent_commands');
                }
            } catch (_) {}
            _renderRecents();
        },
        openShortcuts: () => {
            if (typeof window.showTab === 'function') window.showTab('shortcuts');
        },
    };

    window.HDCS_Panel = HDCS_Panel;
    if (document.getElementById('tab-hdcs')) {
        loadAll();
    }
})();
