/* hecos/modules/web_ui/extensions/companion/static/js/hub/blocks/hub_blocks_editor.js
 * Recursive stacked/nested block editor for Proactive Companion backed directly
 * by Hecos Flows YAML `pipeline` (single engine, 1:1 round-trip).
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    function esc(x) {
        return (NS.escHtml ? NS.escHtml(x) : String(x ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'));
    }

    let _mode = 'simple'; // 'simple' | 'blocks'
    let _tree = [];
    let _rawYaml = '';
    let _hasUnsupported = false;
    let _flowId = '';
    let _showYaml = false;
    let _dirty = false;
    let _collapsed = new Set();

    function getByPath(pathStr) {
        if (!pathStr) return _tree;
        const parts = String(pathStr).split('.').filter(Boolean);
        let cur = _tree;
        for (const p of parts) {
            if (cur == null) return null;
            cur = /^\d+$/.test(p) ? cur[Number(p)] : cur[p];
        }
        return cur;
    }

    function splitParent(pathStr) {
        const parts = String(pathStr).split('.').filter(Boolean);
        const key = parts.pop();
        return { parent: getByPath(parts.join('.')), key };
    }

    function _renderList(list, listPath) {
        const A = NS.BlocksActions;
        if (!Array.isArray(list) || !list.length) {
            return '<div class="cmp-blk-empty">No steps in this branch yet.</div>';
        }
        return `<div class="cmp-blk-list">${list.map((b, idx) => _renderBlock(b, listPath ? `${listPath}.${idx}` : `${idx}`, idx, list.length)).join('')}</div>`;
    }

    function _renderContainerBody(b, bp) {
        const E = NS.BlocksExpr;
        const A = NS.BlocksActions;
        const kp = esc(bp);
        if (b.type === 'if_else') {
            const brs = Array.isArray(b.branches) ? b.branches : [];
            const brHtml = brs.map((br, bi) => {
                E.ensureConditionObj(br);
                const brLabel = bi === 0 ? 'IF' : `ELSE IF #${bi}`;
                return `<div class="cmp-blk-lane">
                    <div class="cmp-blk-lane-head">
                        <span class="cmp-blk-lane-label"><i class="fas fa-code-branch"></i> ${brLabel}</span>
                        <div style="display:flex; gap:5px; align-items:center;">
                            ${A.renderAddBlockSelect(`${bp}.branches.${bi}.steps`, true)}
                            ${brs.length > 1 ? `<button type="button" class="cmp-blk-icon-btn is-danger" title="Remove branch" onclick="window.cmpBlkRemoveIfBranch('${kp}', ${bi})"><i class="fas fa-times"></i></button>` : ''}
                        </div>
                    </div>
                    ${E.renderConditionHtml(br.condition, `${bp}.branches.${bi}`)}
                    ${_renderList(br.steps || [], `${bp}.branches.${bi}.steps`)}
                </div>`;
            }).join('');
            const elseSteps = Array.isArray(b.else_steps) ? b.else_steps : [];
            const hasElse = b._showElse || elseSteps.length > 0;
            const elseHtml = hasElse ? `<div class="cmp-blk-lane is-else">
                <div class="cmp-blk-lane-head">
                    <span class="cmp-blk-lane-label"><i class="fas fa-reply"></i> ELSE (Fallback)</span>
                    <div style="display:flex; gap:5px; align-items:center;">
                        ${A.renderAddBlockSelect(`${bp}.else_steps`, true)}
                        <button type="button" class="cmp-blk-icon-btn is-danger" title="Clear Else" onclick="window.cmpBlkClearElse('${kp}')"><i class="fas fa-times"></i></button>
                    </div>
                </div>
                ${_renderList(elseSteps, `${bp}.else_steps`)}
            </div>` : '';
            return `${brHtml}${elseHtml}
                <div class="cmp-blk-add-bar">
                    <button type="button" class="btn btn-sm btn-secondary" style="font-size:10.5px; padding:2px 8px;" onclick="window.cmpBlkAddIfBranch('${kp}')"><i class="fas fa-plus"></i> Else If</button>
                    ${!hasElse ? `<button type="button" class="btn btn-sm btn-secondary" style="font-size:10.5px; padding:2px 8px;" onclick="window.cmpBlkEnableElse('${kp}')"><i class="fas fa-plus"></i> Else</button>` : ''}
                </div>`;
        }
        if (b.type === 'switch') {
            const cases = Array.isArray(b.cases) ? b.cases : [];
            const casesHtml = cases.map((cs, ci) => `<div class="cmp-blk-lane is-case">
                <div class="cmp-blk-lane-head">
                    <div style="display:flex; align-items:center; gap:6px;">
                        <span class="cmp-blk-lane-label">CASE</span>
                        <input class="cmp-blk-input" style="width:140px; min-height:26px; padding:2px 7px;" value="${esc(cs.key || '')}" placeholder="match value"
                            oninput="window.cmpBlkSetField('${kp}.cases.${ci}', 'key', this.value)">
                    </div>
                    <div style="display:flex; gap:5px; align-items:center;">
                        ${A.renderAddBlockSelect(`${bp}.cases.${ci}.steps`, true)}
                        <button type="button" class="cmp-blk-icon-btn is-danger" onclick="window.cmpBlkRemoveCase('${kp}', ${ci})"><i class="fas fa-times"></i></button>
                    </div>
                </div>
                ${_renderList(cs.steps || [], `${bp}.cases.${ci}.steps`)}
            </div>`).join('');
            return `<div class="cmp-blk-field"><label>Expression to Match (Jinja2)</label>
                <input class="cmp-blk-input" style="font-family:var(--font-mono, monospace);" value="${esc(b.expression || '')}" placeholder="{{ label }}"
                    oninput="window.cmpBlkSetField('${kp}', 'expression', this.value)">
            </div>
            ${casesHtml}
            <div class="cmp-blk-lane is-else">
                <div class="cmp-blk-lane-head">
                    <span class="cmp-blk-lane-label">DEFAULT</span>
                    ${A.renderAddBlockSelect(`${bp}.default_steps`, true)}
                </div>
                ${_renderList(b.default_steps || [], `${bp}.default_steps`)}
            </div>
            <div class="cmp-blk-add-bar">
                <button type="button" class="btn btn-sm btn-secondary" style="font-size:10.5px; padding:2px 8px;" onclick="window.cmpBlkAddCase('${kp}')"><i class="fas fa-plus"></i> Add Case</button>
            </div>`;
        }
        if (b.type === 'loop') {
            return `<div class="cmp-blk-grid">
                <div class="cmp-blk-field"><label>Iterate Over (List var)</label><input class="cmp-blk-input" style="font-family:var(--font-mono, monospace);" value="${esc(b.over || '')}" placeholder="{{ items }}" oninput="window.cmpBlkSetField('${kp}', 'over', this.value)"></div>
                <div class="cmp-blk-field"><label>Item Variable Name</label><input class="cmp-blk-input" value="${esc(b.as_var || 'item')}" oninput="window.cmpBlkSetField('${kp}', 'as_var', this.value)"></div>
            </div>
            <div class="cmp-blk-lane is-loop">
                <div class="cmp-blk-lane-head">
                    <span class="cmp-blk-lane-label"><i class="fas fa-repeat"></i> Loop Body</span>
                    ${A.renderAddBlockSelect(`${bp}.steps`, true)}
                </div>
                ${_renderList(b.steps || [], `${bp}.steps`)}
            </div>`;
        }
        if (b.type === 'and_gate' || b.type === 'or_gate') {
            const conds = Array.isArray(b.conditions) ? b.conditions : [];
            const condsHtml = conds.map((c, ci) => {
                E.ensureConditionObj(c);
                return `<div style="display:flex; gap:5px; align-items:flex-start;">
                    <div style="flex:1;">${E.renderConditionHtml(c.condition, `${bp}.conditions.${ci}`)}</div>
                    ${conds.length > 1 ? `<button type="button" class="cmp-blk-icon-btn is-danger" onclick="window.cmpBlkRemoveGateCond('${kp}', ${ci})"><i class="fas fa-times"></i></button>` : ''}
                </div>`;
            }).join('');
            return `${condsHtml}
                <div class="cmp-blk-add-bar">
                    <button type="button" class="btn btn-sm btn-secondary" style="font-size:10.5px; padding:2px 8px;" onclick="window.cmpBlkAddGateCond('${kp}')"><i class="fas fa-plus"></i> Add ${b.type === 'and_gate' ? 'AND' : 'OR'} Condition</button>
                </div>
                <div class="cmp-blk-lane is-pass">
                    <div class="cmp-blk-lane-head"><span class="cmp-blk-lane-label">IF PASS</span>${A.renderAddBlockSelect(`${bp}.true_steps`, true)}</div>
                    ${_renderList(b.true_steps || [], `${bp}.true_steps`)}
                </div>
                <div class="cmp-blk-lane is-fail">
                    <div class="cmp-blk-lane-head"><span class="cmp-blk-lane-label">IF FAIL</span>${A.renderAddBlockSelect(`${bp}.false_steps`, true)}</div>
                    ${_renderList(b.false_steps || [], `${bp}.false_steps`)}
                </div>`;
        }
        return A.renderLeafFieldsHtml(b, bp);
    }

    function _renderBlock(b, bp, idx, total) {
        const A = NS.BlocksActions;
        const meta = A.BLOCK_META[b.type] || A.BLOCK_META.raw_node;
        const kp = esc(bp);
        const isCol = _collapsed.has(bp);
        const subHint = b.type === 'module_tool' && b.action ? esc(b.action)
            : (b.type === 'raw_node' && b.action ? esc(b.action)
            : (b.type === 'notify' && b.message ? esc(String(b.message).slice(0, 44))
            : (b.type === 'delay' ? `${esc(b.seconds ?? 5)}s` : '')));
        return `<div class="cmp-blk is-${esc(b.type)}">
            <div class="cmp-blk-head">
                <div class="cmp-blk-title">
                    <button type="button" class="cmp-blk-icon-btn" style="width:20px; height:20px;" title="Toggle collapse" onclick="window.cmpBlkToggleCollapse('${kp}')">
                        <i class="fas fa-chevron-${isCol ? 'right' : 'down'}"></i>
                    </button>
                    <span class="cmp-blk-kw"><i class="fas ${meta.icon}" style="margin-right:4px;"></i>${meta.kw}</span>
                    ${subHint ? `<span style="color:var(--muted); font-weight:500; font-size:11px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${subHint}</span>` : ''}
                </div>
                <div class="cmp-blk-actions">
                    <button type="button" class="cmp-blk-icon-btn" title="Move up" ${idx === 0 ? 'disabled' : ''} onclick="window.cmpBlkMove('${kp}', -1)"><i class="fas fa-arrow-up"></i></button>
                    <button type="button" class="cmp-blk-icon-btn" title="Move down" ${idx >= total - 1 ? 'disabled' : ''} onclick="window.cmpBlkMove('${kp}', 1)"><i class="fas fa-arrow-down"></i></button>
                    <button type="button" class="cmp-blk-icon-btn" title="Duplicate" onclick="window.cmpBlkDuplicate('${kp}')"><i class="fas fa-copy"></i></button>
                    <button type="button" class="cmp-blk-icon-btn is-danger" title="Delete block" onclick="window.cmpBlkDelete('${kp}')"><i class="fas fa-trash"></i></button>
                </div>
            </div>
            ${isCol ? '' : `<div class="cmp-blk-body">${_renderContainerBody(b, bp)}</div>`}
        </div>`;
    }

    function render() {
        const host = document.getElementById('cmp-ev-blocks-host');
        if (!host) return;
        const A = NS.BlocksActions;
        host.innerHTML = `
            <div class="cmp-blk-toolbar">
                <div class="cmp-blk-toolbar-left">
                    ${A.renderAddBlockSelect('', false)}
                    <span class="cmp-blk-badge"><i class="fas fa-diagram-project"></i> Flows Engine</span>
                    ${_flowId ? `<span style="font-size:10.5px; color:var(--muted);"><code>${esc(_flowId)}</code></span>` : ''}
                    ${_hasUnsupported ? `<span class="cmp-blk-badge is-warn" title="One or more nodes are preserved read-only; edit them in Flows"><i class="fas fa-triangle-exclamation"></i> Contains read-only advanced node</span>` : ''}
                </div>
                <div class="cmp-blk-toolbar-right">
                    <button type="button" class="btn btn-sm btn-secondary" style="font-size:10.5px; padding:3px 8px;" onclick="window.cmpBlkToggleYaml()">
                        <i class="fas fa-code"></i> ${_showYaml ? 'Hide YAML' : 'YAML'}
                    </button>
                </div>
            </div>
            ${_renderList(_tree, '')}
            ${_showYaml ? `<pre class="cmp-blk-yaml-preview">${esc(_rawYaml || '# Save the event to generate synced Flows YAML')}</pre>` : ''}`;
    }

    function applyModeUi() {
        const simpleWrap = document.getElementById('cmp-ev-do-simple-wrap');
        const blocksWrap = document.getElementById('cmp-ev-do-blocks-wrap');
        if (simpleWrap) simpleWrap.style.display = _mode === 'simple' ? '' : 'none';
        if (blocksWrap) blocksWrap.style.display = _mode === 'blocks' ? '' : 'none';
        document.querySelectorAll('.cmp-do-mode-btn[data-do-mode]').forEach((btn) => {
            btn.classList.toggle('is-active', btn.dataset.doMode === _mode);
        });
    }

    // ── Mutation handlers on window ──────────────────────────────────────────
    function markDirty() { _dirty = true; }
    window.cmpSetDoMode = function (mode) {
        _mode = mode === 'blocks' ? 'blocks' : 'simple';
        applyModeUi();
        if (_mode === 'blocks') render();
    };
    window.cmpBlkAdd = function (listPath, type) {
        const arr = getByPath(listPath);
        if (!Array.isArray(arr)) return;
        arr.push(NS.BlocksActions.createDefaultBlock(type));
        markDirty(); render();
    };
    window.cmpBlkDelete = function (bp) {
        const { parent, key } = splitParent(bp);
        if (!Array.isArray(parent)) return;
        parent.splice(Number(key), 1);
        markDirty(); render();
    };
    window.cmpBlkDuplicate = function (bp) {
        const { parent, key } = splitParent(bp);
        if (!Array.isArray(parent)) return;
        const copy = JSON.parse(JSON.stringify(parent[Number(key)]));
        delete copy.id;
        parent.splice(Number(key) + 1, 0, copy);
        markDirty(); render();
    };
    window.cmpBlkMove = function (bp, delta) {
        const { parent, key } = splitParent(bp);
        if (!Array.isArray(parent)) return;
        const i = Number(key), t = i + delta;
        if (t < 0 || t >= parent.length) return;
        const [item] = parent.splice(i, 1);
        parent.splice(t, 0, item);
        markDirty(); render();
    };
    window.cmpBlkToggleCollapse = function (bp) {
        if (_collapsed.has(bp)) _collapsed.delete(bp); else _collapsed.add(bp);
        render();
    };
    window.cmpBlkToggleYaml = function () { _showYaml = !_showYaml; render(); };
    window.cmpBlkSetField = function (bp, field, val) {
        const obj = getByPath(bp);
        if (!obj || typeof obj !== 'object') return;
        obj[field] = val;
        markDirty();
    };
    window.cmpBlkSetJson = function (bp, field, raw) {
        const obj = getByPath(bp);
        if (!obj || typeof obj !== 'object') return;
        try { obj[field] = JSON.parse(raw || '{}'); markDirty(); } catch (_) {}
    };
    window.cmpBlkToggleCh = function (bp, ch, checked) {
        const obj = getByPath(bp);
        if (!obj) return;
        const s = new Set(Array.isArray(obj.channels) ? obj.channels : []);
        if (checked) s.add(ch); else s.delete(ch);
        obj.channels = Array.from(s);
        markDirty();
    };
    window.cmpBlkAddIfBranch = function (bp) {
        const b = getByPath(bp);
        if (!b) return;
        b.branches = b.branches || [];
        b.branches.push({ label: 'ELSE IF', expr: '', condition: { mode: 'visual', logic: 'AND', conditions: [{ field: '', operator: 'contains', value: '' }] }, steps: [] });
        markDirty(); render();
    };
    window.cmpBlkRemoveIfBranch = function (bp, idx) {
        const b = getByPath(bp);
        if (!b || !Array.isArray(b.branches) || b.branches.length <= 1) return;
        b.branches.splice(idx, 1);
        markDirty(); render();
    };
    window.cmpBlkEnableElse = function (bp) {
        const b = getByPath(bp);
        if (!b) return;
        b._showElse = true; b.else_steps = b.else_steps || [];
        markDirty(); render();
    };
    window.cmpBlkClearElse = function (bp) {
        const b = getByPath(bp);
        if (!b) return;
        b._showElse = false; b.else_steps = [];
        markDirty(); render();
    };
    window.cmpBlkAddCase = function (bp) {
        const b = getByPath(bp);
        if (!b) return;
        b.cases = b.cases || [];
        b.cases.push({ key: `case_${b.cases.length + 1}`, steps: [] });
        markDirty(); render();
    };
    window.cmpBlkRemoveCase = function (bp, idx) {
        const b = getByPath(bp);
        if (!b || !Array.isArray(b.cases)) return;
        b.cases.splice(idx, 1);
        markDirty(); render();
    };
    window.cmpBlkAddGateCond = function (bp) {
        const b = getByPath(bp);
        if (!b) return;
        b.conditions = b.conditions || [];
        b.conditions.push({ expr: '', condition: { mode: 'visual', logic: 'AND', conditions: [{ field: '', operator: 'contains', value: '' }] } });
        markDirty(); render();
    };
    window.cmpBlkRemoveGateCond = function (bp, idx) {
        const b = getByPath(bp);
        if (!b || !Array.isArray(b.conditions) || b.conditions.length <= 1) return;
        b.conditions.splice(idx, 1);
        markDirty(); render();
    };
    // Condition box handlers
    window.cmpBlkCondLogic = function (kp, logic) {
        const t = getByPath(kp); if (!t) return;
        NS.BlocksExpr.ensureConditionObj(t).logic = logic === 'OR' ? 'OR' : 'AND';
        t.expr = NS.BlocksExpr.conditionToJinja(t.condition);
        markDirty();
    };
    window.cmpBlkCondAddRow = function (kp) {
        const t = getByPath(kp); if (!t) return;
        NS.BlocksExpr.ensureConditionObj(t).conditions.push({ field: '', operator: 'contains', value: '' });
        markDirty(); render();
    };
    window.cmpBlkCondRemoveRow = function (kp, ri) {
        const t = getByPath(kp); if (!t) return;
        NS.BlocksExpr.ensureConditionObj(t).conditions.splice(ri, 1);
        t.expr = NS.BlocksExpr.conditionToJinja(t.condition);
        markDirty(); render();
    };
    window.cmpBlkCondRowChange = function (kp, ri, field, val, rerender) {
        const t = getByPath(kp); if (!t) return;
        const c = NS.BlocksExpr.ensureConditionObj(t);
        if (c.conditions[ri]) c.conditions[ri][field] = val;
        t.expr = NS.BlocksExpr.conditionToJinja(c);
        markDirty();
        if (rerender) render();
    };
    window.cmpBlkCondToggleRaw = function (kp) {
        const t = getByPath(kp); if (!t) return;
        const c = NS.BlocksExpr.ensureConditionObj(t);
        if (c.mode === 'raw') {
            c.mode = 'visual';
        } else {
            c.expr = NS.BlocksExpr.conditionToJinja(c) || t.expr || '';
            c.mode = 'raw';
        }
        markDirty(); render();
    };
    window.cmpBlkCondRawInput = function (kp, val) {
        const t = getByPath(kp); if (!t) return;
        const c = NS.BlocksExpr.ensureConditionObj(t);
        c.expr = val; t.expr = val;
        markDirty();
    };

    // ── Public API for Event Editor lifecycle ────────────────────────────────
    NS.BlocksEditor = {
        getMode: () => _mode,
        isDirty: () => _dirty,
        getTree: () => JSON.parse(JSON.stringify(_tree)),
        reset() {
            _mode = 'simple'; _tree = []; _rawYaml = ''; _hasUnsupported = false; _flowId = ''; _showYaml = false; _dirty = false; _collapsed.clear();
            applyModeUi();
        },
        async loadForTopic(topic, autoOpenBlocks) {
            _collapsed.clear(); _showYaml = false; _dirty = false; _tree = []; _rawYaml = ''; _hasUnsupported = false; _flowId = '';
            _mode = autoOpenBlocks ? 'blocks' : 'simple';
            applyModeUi();
            if (!topic) { if (_mode === 'blocks') render(); return; }
            try {
                const res = await fetch(`/api/ext/companion/events/${encodeURIComponent(topic)}/pipeline`);
                const data = await res.json();
                if (res.ok && data.ok) {
                    _tree = Array.isArray(data.tree) ? data.tree : [];
                    _rawYaml = String(data.raw_yaml || '');
                    _hasUnsupported = Boolean(data.has_unsupported_nodes);
                    _flowId = String(data.flow_id || '');
                    if (autoOpenBlocks || data.is_complex) _mode = 'blocks';
                    applyModeUi();
                    render();
                }
            } catch (err) {
                console.debug('[Companion:Blocks] pipeline load skipped:', err);
            }
        },
        setLastSavedMeta(data) {
            if (!data) return;
            if (Array.isArray(data.tree)) _tree = data.tree;
            if (data.raw_yaml !== undefined) _rawYaml = String(data.raw_yaml || '');
            if (data.flow_id) _flowId = String(data.flow_id);
            _hasUnsupported = Boolean(data.has_unsupported_nodes);
            _dirty = false;
            render();
        },
    };
})();
