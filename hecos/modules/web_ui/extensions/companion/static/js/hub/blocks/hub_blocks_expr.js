/* hecos/modules/web_ui/extensions/companion/static/js/hub/blocks/hub_blocks_expr.js
 * Visual condition builder <-> Jinja2 expression helper for Logic & Blocks editor.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    function esc(x) {
        return (NS.escHtml ? NS.escHtml(x) : String(x ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'));
    }

    const OPS = [
        ['contains', 'contains'],
        ['not_contains', 'does not contain'],
        ['equals', 'equals'],
        ['not_equals', 'not equals'],
        ['starts_with', 'starts with'],
        ['ends_with', 'ends with'],
        ['gte', '>= (num)'],
        ['lte', '<= (num)'],
        ['gt', '> (num)'],
        ['lt', '< (num)'],
        ['is_empty', 'is empty'],
        ['not_empty', 'not empty'],
    ];

    function pyStr(v) {
        return "'" + String(v ?? '').replace(/\\/g, '\\\\').replace(/'/g, "\\'") + "'";
    }

    function rowToJinja(row) {
        const f = String(row.field || '').trim();
        const op = String(row.operator || 'contains').toLowerCase();
        const val = String(row.value ?? '').trim();
        if (!f || !/^[A-Za-z_][A-Za-z0-9_]*$/.test(f)) return '';
        if (op === 'is_empty') return `(${f} is none or (${f}|string|trim) == '')`;
        if (op === 'not_empty') return `(${f} is not none and (${f}|string|trim) != '')`;
        if (!val) return '';
        const numMap = { gte: '>=', lte: '<=', gt: '>', lt: '<' };
        if (numMap[op]) {
            const n = val.replace(',', '.');
            return `${f} ${numMap[op]} ${isNaN(Number(n)) ? pyStr(n) : n}`;
        }
        const terms = val.split(',').map((t) => t.trim()).filter(Boolean);
        if (!terms.length) return '';
        if (op === 'equals') return terms.length === 1 ? `(${f}|string|trim|lower == ${pyStr(terms[0].toLowerCase())})` : '(' + terms.map((t) => `(${f}|string|trim|lower == ${pyStr(t.toLowerCase())})`).join(' or ') + ')';
        if (op === 'not_equals') return terms.length === 1 ? `(${f}|string|trim|lower != ${pyStr(terms[0].toLowerCase())})` : '(' + terms.map((t) => `(${f}|string|trim|lower != ${pyStr(t.toLowerCase())})`).join(' and ') + ')';
        if (op === 'starts_with') return terms.length === 1 ? `(${f}|string|trim|lower).startswith(${pyStr(terms[0].toLowerCase())})` : '(' + terms.map((t) => `(${f}|string|trim|lower).startswith(${pyStr(t.toLowerCase())})`).join(' or ') + ')';
        if (op === 'ends_with') return terms.length === 1 ? `(${f}|string|trim|lower).endswith(${pyStr(terms[0].toLowerCase())})` : '(' + terms.map((t) => `(${f}|string|trim|lower).endswith(${pyStr(t.toLowerCase())})`).join(' or ') + ')';
        if (op === 'not_contains') return terms.length === 1 ? `(${pyStr(terms[0].toLowerCase())} not in (${f}|string|lower))` : '(' + terms.map((t) => `(${pyStr(t.toLowerCase())} not in (${f}|string|lower))`).join(' and ') + ')';
        return terms.length === 1 ? `(${pyStr(terms[0].toLowerCase())} in (${f}|string|lower))` : '(' + terms.map((t) => `(${pyStr(t.toLowerCase())} in (${f}|string|lower))`).join(' or ') + ')';
    }

    function conditionToJinja(cond) {
        if (!cond || typeof cond !== 'object') return '';
        if (cond.mode === 'raw') return String(cond.expr || '').trim();
        const rows = Array.isArray(cond.conditions) ? cond.conditions : [];
        const parts = rows.map(rowToJinja).filter(Boolean);
        if (!parts.length) return '';
        const logic = String(cond.logic || 'AND').toUpperCase() === 'OR' ? ' or ' : ' and ';
        return parts.length === 1 ? parts[0] : parts.join(logic);
    }

    function ensureConditionObj(target) {
        if (!target.condition || typeof target.condition !== 'object') {
            target.condition = { mode: target.expr ? 'raw' : 'visual', expr: target.expr || '', logic: 'AND', conditions: [] };
        }
        if (!Array.isArray(target.condition.conditions)) target.condition.conditions = [];
        return target.condition;
    }

    function renderConditionHtml(condObj, pathKey) {
        const c = condObj && typeof condObj === 'object' ? condObj : { mode: 'visual', logic: 'AND', conditions: [] };
        const isRaw = c.mode === 'raw';
        const kp = esc(pathKey);

        const modeBar = `
            <div style="display:flex; align-items:center; justify-content:space-between; gap:6px; flex-wrap:wrap;">
                <div style="display:inline-flex; align-items:center; gap:5px;">
                    ${!isRaw ? `
                        <select class="cmp-blk-select" style="width:auto; min-height:26px; padding:2px 6px; font-size:10.5px;"
                            onchange="window.cmpBlkCondLogic('${kp}', this.value)">
                            <option value="AND"${c.logic !== 'OR' ? ' selected' : ''}>ALL (AND)</option>
                            <option value="OR"${c.logic === 'OR' ? ' selected' : ''}>ANY (OR)</option>
                        </select>
                        <button type="button" class="btn btn-sm btn-secondary" style="font-size:10.5px; padding:2px 7px;"
                            onclick="window.cmpBlkCondAddRow('${kp}')">
                            <i class="fas fa-plus"></i> Rule
                        </button>
                    ` : '<span style="font-size:10.5px; color:#fcd34d;"><i class="fas fa-code"></i> Raw Jinja2 Expression</span>'}
                </div>
                <button type="button" class="btn btn-sm btn-secondary" style="font-size:10px; padding:2px 7px;"
                    onclick="window.cmpBlkCondToggleRaw('${kp}')">
                    ${isRaw ? 'Visual Builder' : 'Raw Jinja2'}
                </button>
            </div>`;

        if (isRaw) {
            return `<div class="cmp-blk-cond-box">${modeBar}
                <input type="text" class="cmp-blk-input" style="font-family:var(--font-mono, monospace);"
                    placeholder="e.g. cpu >= 85 and 'alert' in text|lower"
                    value="${esc(c.expr || '')}"
                    oninput="window.cmpBlkCondRawInput('${kp}', this.value)">
            </div>`;
        }

        const rows = Array.isArray(c.conditions) ? c.conditions : [];
        const rowsHtml = rows.length
            ? rows.map((r, ri) => {
                const opOpts = OPS.map(([v, lbl]) => `<option value="${v}"${(r.operator || 'contains') === v ? ' selected' : ''}>${esc(lbl)}</option>`).join('');
                const hideVal = r.operator === 'is_empty' || r.operator === 'not_empty';
                return `<div class="cmp-blk-cond-row">
                    <input type="text" class="cmp-blk-input" list="cmp-ev-payload-fields-dl" placeholder="field (e.g. text, cpu)"
                        value="${esc(r.field || '')}" oninput="window.cmpBlkCondRowChange('${kp}', ${ri}, 'field', this.value)">
                    <select class="cmp-blk-select" onchange="window.cmpBlkCondRowChange('${kp}', ${ri}, 'operator', this.value, true)">${opOpts}</select>
                    <input type="text" class="cmp-blk-input" placeholder="${hideVal ? '(no value)' : 'value (CSV ok)'}"
                        value="${esc(r.value ?? '')}" ${hideVal ? 'disabled style="opacity:0.4;"' : ''}
                        oninput="window.cmpBlkCondRowChange('${kp}', ${ri}, 'value', this.value)">
                    <button type="button" class="cmp-blk-icon-btn is-danger" title="Remove rule" onclick="window.cmpBlkCondRemoveRow('${kp}', ${ri})">
                        <i class="fas fa-times"></i>
                    </button>
                </div>`;
            }).join('')
            : '<div style="font-size:11px; color:var(--muted);">No rules yet — click <strong>+ Rule</strong> (empty evaluates as false).</div>';

        return `<div class="cmp-blk-cond-box">${modeBar}${rowsHtml}</div>`;
    }

    NS.BlocksExpr = {
        OPS,
        conditionToJinja,
        ensureConditionObj,
        renderConditionHtml,
    };
})();
