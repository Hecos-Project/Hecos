/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_event_editor_targets.js
 * Dynamic execution target pickers for the Proactive Event Editor:
 *   1. Module -> Direct Slash Command (from CommandRegistry)
 *   2. Module -> Tool (from registry.json, excluding internal slash_* wrappers)
 *   3. Flow selector (from workspace/flows when Hecos Flows is installed)
 * Uses the selected trigger's real payload_fields for clickable {var} chips.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    let _cache = null;
    const esc = (s) => (NS.escHtml ? NS.escHtml(s) : String(s ?? ''));

    async function ensureTargetsLoaded(force) {
        if (_cache && !force) return _cache;
        try {
            const res = await fetch('/api/ext/companion/execution-targets', { cache: 'no-store' });
            if (res.ok) {
                const data = await res.json();
                if (data && data.ok) {
                    _cache = {
                        command_modules: Array.isArray(data.command_modules) ? data.command_modules : [],
                        commands: Array.isArray(data.commands) ? data.commands : [],
                        tool_modules: Array.isArray(data.tool_modules) ? data.tool_modules : [],
                        tools: Array.isArray(data.tools) ? data.tools : [],
                        flows_installed: Boolean(data.flows_installed),
                        flows: Array.isArray(data.flows) ? data.flows : [],
                    };
                }
            }
        } catch (_) {}
        return _cache || { command_modules: [], commands: [], tool_modules: [], tools: [], flows_installed: false, flows: [] };
    }

    function _splitCommand(rawCmd) {
        const txt = String(rawCmd || '').trim();
        if (!txt) return { alias: '', args: '' };
        const m = txt.match(/^(\/\S+)(?:\s+([\s\S]*))?$/);
        if (!m) return { alias: '', args: txt };
        return { alias: m[1].toLowerCase(), args: (m[2] || '').trim() };
    }

    function _populateCommandList(modId, selectedAlias) {
        const sel = document.getElementById('cmp-ev-exec-cmd-pick');
        if (!sel || !_cache) return;
        const list = modId ? _cache.commands.filter((c) => c.module === modId) : _cache.commands;
        sel.innerHTML = '<option value="">-- Choose command --</option>' + list.map((c) => {
            const active = selectedAlias && c.alias.toLowerCase() === selectedAlias.toLowerCase() ? ' selected' : '';
            const shortDesc = c.description ? ` — ${c.description.slice(0, 58)}` : '';
            return `<option value="${esc(c.alias)}"${active}>${esc(c.alias)}${esc(shortDesc)}</option>`;
        }).join('');
        _updateCmdHint();
    }

    function _updateCmdHint() {
        const pick = document.getElementById('cmp-ev-exec-cmd-pick')?.value || '';
        const args = (document.getElementById('cmp-ev-exec-cmd-args')?.value || '').trim();
        const hint = document.getElementById('cmp-ev-exec-cmd-hint');
        const hidden = document.getElementById('cmp-ev-exec-cmd');
        if (hidden && pick) hidden.value = args ? `${pick} ${args}` : pick;
        if (!hint) return;
        const meta = _cache && pick ? _cache.commands.find((c) => c.alias.toLowerCase() === pick.toLowerCase()) : null;
        if (!meta) { hint.innerHTML = ''; return; }
        const assembled = args ? `${meta.alias} ${args}` : meta.alias;
        hint.innerHTML = `<span><strong>Usage:</strong> <code>${esc(meta.usage)}</code>` +
            (meta.example ? ` · <strong>Ex:</strong> <code>${esc(meta.example)}</code>` : '') +
            `</span><br><span><strong>Preview:</strong> <code>${esc(assembled)}</code></span>`;
    }

    function _populateToolList(modId, selectedMethod) {
        const sel = document.getElementById('cmp-ev-exec-tool-pick');
        if (!sel || !_cache) return;
        const list = modId ? _cache.tools.filter((t) => t.module === modId) : _cache.tools;
        sel.innerHTML = '<option value="">-- Choose tool --</option>' + list.map((t) => {
            const active = selectedMethod && t.method === selectedMethod ? ' selected' : '';
            const shortDesc = t.description ? ` — ${t.description.slice(0, 56)}` : '';
            return `<option value="${esc(t.method)}" data-mod="${esc(t.module)}"${active}>${esc(t.method)}${esc(shortDesc)}</option>`;
        }).join('');
        _updateToolHint(false);
    }

    function _updateToolHint(fillSample) {
        const mod = document.getElementById('cmp-ev-exec-tool-mod')?.value || '';
        const method = document.getElementById('cmp-ev-exec-tool-pick')?.value || '';
        const hint = document.getElementById('cmp-ev-exec-tool-hint');
        const argsEl = document.getElementById('cmp-ev-exec-tool-args');
        if (!hint) return;
        const meta = _cache && method
            ? _cache.tools.find((t) => (!mod || t.module === mod) && t.method === method)
            : null;
        if (!meta) { hint.innerHTML = ''; return; }
        if (mod !== meta.module) {
            const modSel = document.getElementById('cmp-ev-exec-tool-mod');
            if (modSel) modSel.value = meta.module;
        }
        const paramsTxt = meta.params.length ? meta.params.join(', ') : 'none';
        hint.innerHTML = `<strong>${esc(meta.full_name)}</strong>: ${esc(meta.description || '')}<br><strong>Params:</strong> <code>${esc(paramsTxt)}</code>`;
        if (fillSample && argsEl) {
            const sample = (meta.sample && Object.keys(meta.sample).length) ? meta.sample : {};
            argsEl.value = JSON.stringify(sample, null, 2);
        }
    }

    function populatePickers(execParams) {
        if (!_cache) return;
        const p = execParams || {};

        const cmdModSel = document.getElementById('cmp-ev-exec-cmd-mod');
        const cmdArgsEl = document.getElementById('cmp-ev-exec-cmd-args');
        const cmdHidden = document.getElementById('cmp-ev-exec-cmd');
        if (cmdModSel) {
            const { alias, args } = _splitCommand(p.command || (cmdHidden && cmdHidden.value) || '');
            const matched = alias ? _cache.commands.find((c) => c.alias.toLowerCase() === alias) : null;
            const curMod = matched ? matched.module : '';
            cmdModSel.innerHTML = '<option value="">All Modules</option>' + _cache.command_modules.map((m) =>
                `<option value="${esc(m.id)}"${m.id === curMod ? ' selected' : ''}>${esc(m.label)}</option>`
            ).join('');
            if (cmdArgsEl && args !== undefined) cmdArgsEl.value = args;
            _populateCommandList(curMod, matched ? matched.alias : alias);
        }

        const toolModSel = document.getElementById('cmp-ev-exec-tool-mod');
        const toolArgsEl = document.getElementById('cmp-ev-exec-tool-args');
        if (toolModSel) {
            const curMod = String(p.module || '').toUpperCase();
            toolModSel.innerHTML = '<option value="">All Modules</option>' + _cache.tool_modules.map((m) =>
                `<option value="${esc(m.id)}"${m.id === curMod ? ' selected' : ''}>${esc(m.label)}</option>`
            ).join('');
            _populateToolList(curMod, p.method || '');
            if (toolArgsEl && p.args !== undefined) {
                toolArgsEl.value = typeof p.args === 'string' ? p.args : JSON.stringify(p.args || {}, null, 2);
            }
        }

        const flowSel = document.getElementById('cmp-ev-exec-flow-pick');
        const flowInp = document.getElementById('cmp-ev-exec-flow');
        if (flowSel) {
            const curFlow = String(p.flow_id || (flowInp && flowInp.value) || '');
            if (_cache.flows_installed && _cache.flows.length) {
                flowSel.innerHTML = '<option value="">-- Choose Flow --</option>' + _cache.flows.map((fl) =>
                    `<option value="${esc(fl.id)}"${fl.id === curFlow ? ' selected' : ''}>${esc(fl.name)} (${esc(fl.id)})</option>`
                ).join('');
                flowSel.style.display = '';
            } else {
                flowSel.style.display = 'none';
            }
        }
    }

    function insertIntoTarget(token, targetId) {
        const el = document.getElementById(targetId);
        if (!el) return;
        const start = el.selectionStart ?? el.value.length;
        const end = el.selectionEnd ?? el.value.length;
        el.value = el.value.slice(0, start) + token + el.value.slice(end);
        el.focus();
        try { el.setSelectionRange(start + token.length, start + token.length); } catch (_) {}
        if (targetId === 'cmp-ev-exec-cmd-args') _updateCmdHint();
    }

    function renderExecPlaceholders(fields) {
        const triggerFields = Array.isArray(fields) ? fields.filter(Boolean) : [];
        const baseVars = ['user', 'user_city', 'today', 'current_time'];
        const uniq = Array.from(new Set([...triggerFields, ...baseVars])).slice(0, 14);
        const renderInto = (wrapId, targetId) => {
            const wrap = document.getElementById(wrapId);
            if (!wrap) return;
            wrap.innerHTML = uniq.map((f) =>
                `<button type="button" class="cmp-ch-pill" style="font-size:10px; padding:1px 6px; min-height:20px;"
                    onclick="window.companionInsertExecPlaceholder('{${esc(f)}}', '${targetId}')"><code>{${esc(f)}}</code></button>`
            ).join('');
        };
        renderInto('cmp-ev-exec-cmd-chips', 'cmp-ev-exec-cmd-args');
        renderInto('cmp-ev-exec-tool-chips', 'cmp-ev-exec-tool-args');
        renderInto('cmp-ev-exec-shell-chips', 'cmp-ev-exec-shell-cmd');
    }

    NS.EventEditorTargets = {
        ensureTargetsLoaded, populatePickers, renderExecPlaceholders, updateCmdHint: _updateCmdHint,
    };

    window.companionOnExecCmdModChange = (modId) => _populateCommandList(modId, '');
    window.companionOnExecCmdPickChange = () => _updateCmdHint();
    window.companionOnExecCmdArgsInput = () => _updateCmdHint();
    window.companionOnExecToolModChange = (modId) => _populateToolList(modId, '');
    window.companionOnExecToolPickChange = () => _updateToolHint(true);
    window.companionOnExecFlowPickChange = (flowId) => {
        const inp = document.getElementById('cmp-ev-exec-flow');
        if (inp && flowId) inp.value = flowId;
    };
    window.companionInsertExecPlaceholder = insertIntoTarget;
})();
