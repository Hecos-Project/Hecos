/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_event_editor_sources.js
 * Dynamic Event Sources helper for the Proactive Event Editor:
 *   - Fetches /api/ext/companion/event-sources (modules, bus signals, metric specs)
 *   - Binds Module -> Signal via source_topic WITHOUT overwriting built-in Topic IDs
 *   - Updates <datalist> for Condition Filter Payload Field & clickable {var} chips
 *   - Renders dynamic params_schema & no-code metric_watch controls
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    let _cache = null;
    let _activeParamsSchema = [];

    const esc = (s) => (NS.escHtml ? NS.escHtml(s) : String(s ?? ''));

    const OP_LABELS = {
        gte: '>= (at or above)', lte: '<= (at or below)', gt: '> (above)', lt: '< (below)',
        stopped: 'Stopped / Not Running', running: 'Running / Started',
        down: 'Down / Unreachable', up: 'Up / Healthy',
    };

    async function ensureSourcesLoaded(force) {
        if (_cache && !force) return _cache;
        try {
            const res = await fetch('/api/ext/companion/event-sources', { cache: 'no-store' });
            if (res.ok) {
                const data = await res.json();
                if (data && data.ok) {
                    _cache = {
                        modules: Array.isArray(data.modules) ? data.modules : [],
                        sources: Array.isArray(data.sources) ? data.sources : [],
                        metric_specs: Array.isArray(data.metric_specs) ? data.metric_specs : [],
                    };
                }
            }
        } catch (_) {}
        return _cache || { modules: [], sources: [], metric_specs: [] };
    }

    function updateFilterDatalist(fields) {
        const dl = document.getElementById('cmp-ev-payload-fields-dl');
        if (!dl) return;
        const list = Array.from(new Set((Array.isArray(fields) ? fields : []).filter(Boolean)));
        dl.innerHTML = list.map((f) => `<option value="${esc(f)}">`).join('');
    }

    function renderPlaceholderChips(fields) {
        const row = document.getElementById('cmp-ev-row-placeholders');
        const wrap = document.getElementById('cmp-ev-placeholders-wrap');
        const rawList = Array.isArray(fields) ? fields.filter(Boolean) : [];
        const baseNotify = ['user', 'current_time', 'action_output', 'action_summary'];
        const full = Array.from(new Set([...baseNotify, ...rawList]));

        updateFilterDatalist(rawList);
        if (row && wrap) {
            wrap.innerHTML = full.map((f) =>
                `<button type="button" class="cmp-ch-pill" style="font-size:10.5px; padding:2px 7px; min-height:22px;"
                    onclick="window.companionInsertPlaceholder('{${esc(f)}}')" title="Click to insert {${esc(f)}} into Template">
                    <code>{${esc(f)}}</code>
                </button>`
            ).join('');
            row.style.display = '';
        }
        if (NS.EventEditorTargets && typeof NS.EventEditorTargets.renderExecPlaceholders === 'function') {
            NS.EventEditorTargets.renderExecPlaceholders(rawList);
        }
    }

    function populateBusDropdowns(selectedTopic) {
        const modSel = document.getElementById('cmp-ev-bus-module');
        const sigSel = document.getElementById('cmp-ev-bus-signal');
        if (!modSel || !sigSel || !_cache) return;

        const matchSrc = selectedTopic ? _cache.sources.find((s) => s.topic === selectedTopic) : null;
        const activeMod = matchSrc ? matchSrc.module : (modSel.value || '');

        modSel.innerHTML = '<option value="">All Modules</option>' + _cache.modules.map((m) =>
            `<option value="${esc(m.id)}"${m.id === activeMod ? ' selected' : ''}>${esc(m.label)}</option>`
        ).join('');

        populateSignalDropdown(activeMod, selectedTopic || '');
        if (matchSrc) renderPlaceholderChips(matchSrc.payload_fields || []);
    }

    function populateSignalDropdown(modId, selectedTopic) {
        const sigSel = document.getElementById('cmp-ev-bus-signal');
        if (!sigSel || !_cache) return;
        const list = modId ? _cache.sources.filter((s) => s.module === modId) : _cache.sources;
        sigSel.innerHTML = '<option value="">-- Choose signal --</option>' + list.map((s) => {
            const liveTag = s.observed_live ? ' [LIVE]' : '';
            const sel = s.topic === selectedTopic ? ' selected' : '';
            return `<option value="${esc(s.topic)}"${sel}>${esc(s.label)} (${esc(s.topic)})${liveTag}</option>`;
        }).join('');
    }

    function populateMetricSpecs(tCfg) {
        const sel = document.getElementById('cmp-ev-mw-metric');
        if (!sel || !_cache) return;
        const curMetric = (tCfg && tCfg.metric) || 'ram_pct';
        sel.innerHTML = _cache.metric_specs.map((sp) =>
            `<option value="${esc(sp.id)}"${sp.id === curMetric ? ' selected' : ''}>${esc(sp.label)}</option>`
        ).join('');
        syncMetricSpecUI(tCfg || {});
    }

    function syncMetricSpecUI(overrideCfg) {
        if (!_cache) return;
        const sel = document.getElementById('cmp-ev-mw-metric');
        const opSel = document.getElementById('cmp-ev-mw-op');
        const tgtWrap = document.getElementById('cmp-ev-mw-target-wrap');
        const tgtLbl = document.getElementById('cmp-ev-mw-target-lbl');
        const tgtInp = document.getElementById('cmp-ev-mw-target');
        const thWrap = document.getElementById('cmp-ev-mw-thresh-wrap');
        const thLbl = document.getElementById('cmp-ev-mw-thresh-lbl');
        const thInp = document.getElementById('cmp-ev-mw-threshold');
        const hitsInp = document.getElementById('cmp-ev-mw-hits');
        const pollInp = document.getElementById('cmp-ev-mw-poll');
        if (!sel || !opSel) return;

        const spec = _cache.metric_specs.find((s) => s.id === sel.value) || _cache.metric_specs[0];
        if (!spec) return;

        const ops = Array.isArray(spec.operators) ? spec.operators : ['gte'];
        const curOp = (overrideCfg && overrideCfg.operator) || spec.default_operator || ops[0];
        opSel.innerHTML = ops.map((op) =>
            `<option value="${esc(op)}"${op === curOp ? ' selected' : ''}>${esc(OP_LABELS[op] || op)}</option>`
        ).join('');

        if (tgtWrap) tgtWrap.style.display = spec.needs_target ? '' : 'none';
        if (tgtLbl) tgtLbl.textContent = spec.target_label || 'Target';
        if (tgtInp) {
            tgtInp.placeholder = spec.placeholder_target || '';
            if (overrideCfg && overrideCfg.target !== undefined) tgtInp.value = overrideCfg.target || '';
        }

        const isStateProbe = (spec.id === 'process_state' || spec.id === 'http_health');
        if (thWrap) thWrap.style.display = isStateProbe ? 'none' : '';
        if (thLbl) thLbl.textContent = spec.unit ? `Threshold (${spec.unit})` : 'Threshold';
        if (thInp) {
            if (overrideCfg && overrideCfg.threshold !== undefined) thInp.value = overrideCfg.threshold;
            else if (spec.default_threshold !== undefined) thInp.value = spec.default_threshold;
        }
        if (hitsInp && overrideCfg && overrideCfg.consecutive_hits !== undefined) hitsInp.value = overrideCfg.consecutive_hits;
        if (pollInp && overrideCfg && overrideCfg.poll_interval_sec !== undefined) pollInp.value = overrideCfg.poll_interval_sec;

        const tType = document.getElementById('cmp-ev-trigger-type')?.value;
        if (tType === 'metric_watch') {
            renderPlaceholderChips(spec.payload_fields || []);
        }
    }

    function renderParamsSchema(schema, currentParams) {
        _activeParamsSchema = Array.isArray(schema) ? schema : [];
        const row = document.getElementById('cmp-ev-row-params');
        const grid = document.getElementById('cmp-ev-params-grid');
        if (!row || !grid) return;
        if (!_activeParamsSchema.length) {
            grid.innerHTML = '';
            row.style.display = 'none';
            return;
        }
        const vals = (currentParams && typeof currentParams === 'object') ? currentParams : {};
        grid.innerHTML = _activeParamsSchema.map((p) => {
            const key = String(p.key || '');
            const id = `cmp-ev-param-${key}`;
            const val = vals[key] !== undefined ? vals[key] : (p.default !== undefined ? p.default : '');
            const hint = p.hint ? `<div style="font-size:10px; color:var(--muted); margin-top:2px;">${esc(p.hint)}</div>` : '';
            if (p.type === 'select' && Array.isArray(p.options)) {
                const opts = p.options.map((o) =>
                    `<option value="${esc(o.value)}"${String(o.value) === String(val) ? ' selected' : ''}>${esc(o.label)}</option>`
                ).join('');
                return `<div class="cmp-field" style="margin:0;"><label for="${esc(id)}">${esc(p.label || key)}</label><select id="${esc(id)}" data-ev-param="${esc(key)}">${opts}</select>${hint}</div>`;
            }
            if (p.type === 'checkbox') {
                return `<div class="cmp-field" style="margin:0; display:flex; align-items:center; gap:8px; padding-top:14px;">
                    <input type="checkbox" id="${esc(id)}" data-ev-param="${esc(key)}"${val ? ' checked' : ''}>
                    <label for="${esc(id)}" style="margin:0; cursor:pointer;">${esc(p.label || key)}</label>${hint}
                </div>`;
            }
            if (p.type === 'number') {
                const minA = p.min !== undefined ? ` min="${esc(p.min)}"` : '';
                const maxA = p.max !== undefined ? ` max="${esc(p.max)}"` : '';
                const stepA = p.step !== undefined ? ` step="${esc(p.step)}"` : '';
                return `<div class="cmp-field" style="margin:0;"><label for="${esc(id)}">${esc(p.label || key)}</label><input type="number" id="${esc(id)}" data-ev-param="${esc(key)}" value="${esc(val)}"${minA}${maxA}${stepA}>${hint}</div>`;
            }
            return `<div class="cmp-field" style="margin:0;"><label for="${esc(id)}">${esc(p.label || key)}</label><input type="text" id="${esc(id)}" data-ev-param="${esc(key)}" value="${esc(val)}" placeholder="${esc(p.placeholder || '')}">${hint}</div>`;
        }).join('');
        row.style.display = '';
    }

    function collectParamsValues() {
        const out = {};
        if (!_activeParamsSchema.length) return out;
        _activeParamsSchema.forEach((p) => {
            const el = document.querySelector(`[data-ev-param="${p.key}"]`);
            if (!el) return;
            if (p.type === 'checkbox') out[p.key] = Boolean(el.checked);
            else if (p.type === 'number') {
                const n = Number(el.value);
                if (Number.isFinite(n)) out[p.key] = n;
            } else out[p.key] = String(el.value || '').trim();
        });
        return out;
    }

    function collectMetricWatchConfig() {
        const metric = document.getElementById('cmp-ev-mw-metric')?.value || 'ram_pct';
        const operator = document.getElementById('cmp-ev-mw-op')?.value || 'gte';
        const target = (document.getElementById('cmp-ev-mw-target')?.value || '').trim();
        const rawTh = Number(document.getElementById('cmp-ev-mw-threshold')?.value);
        const hits = Math.max(1, Math.min(10, parseInt(document.getElementById('cmp-ev-mw-hits')?.value || '1', 10) || 1));
        const poll = Math.max(10, Math.min(3600, parseInt(document.getElementById('cmp-ev-mw-poll')?.value || '30', 10) || 30));
        return { metric, operator, target, threshold: Number.isFinite(rawTh) ? rawTh : 0, consecutive_hits: hits, poll_interval_sec: poll };
    }

    NS.EventEditorSources = {
        ensureSourcesLoaded, populateBusDropdowns, populateMetricSpecs, syncMetricSpecUI,
        renderParamsSchema, renderPlaceholderChips, collectParamsValues, collectMetricWatchConfig,
    };

    window.companionOnBusModuleChange = function (modId) {
        populateSignalDropdown(modId, '');
    };

    window.companionOnBusSignalChange = function (topic) {
        if (!topic || !_cache) return;
        const src = _cache.sources.find((s) => s.topic === topic);
        const topicEl = document.getElementById('cmp-ev-topic');
        const labelEl = document.getElementById('cmp-ev-label');
        const descEl = document.getElementById('cmp-ev-description');
        // FIX: On New Event, NEVER overwrite Topic ID with a built-in signal topic —
        // bind via trigger_config.source_topic and generate a unique custom.<slug> rule ID!
        if (topicEl && !topicEl.readOnly && topicEl.dataset.userEdited !== '1') {
            const slug = String(topic).toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 38);
            const cat = (src && src.module) ? String(src.module).toLowerCase() : 'custom';
            const catalog = (NS.getCatalog && NS.getCatalog()) || {};
            let cand = `custom.${slug}_rule`;
            let n = 2;
            while (catalog[cand]) { cand = `custom.${slug}_${n++}`; }
            if (!topicEl.value.trim()) topicEl.value = cand;
            if (cat && src) { /* preserve user category selection */ }
        }
        if (src) {
            if (labelEl && !labelEl.value.trim()) labelEl.value = `${src.label || topic} Rule`;
            if (descEl && !descEl.value.trim() && src.description) descEl.value = src.description;
            renderPlaceholderChips(src.payload_fields || []);
        }
    };

    window.companionOnMetricSpecChange = function () {
        syncMetricSpecUI({});
    };

    window.companionInsertPlaceholder = function (token) {
        const tplEl = document.getElementById('cmp-ev-template');
        if (!tplEl) return;
        const start = tplEl.selectionStart ?? tplEl.value.length;
        const end = tplEl.selectionEnd ?? tplEl.value.length;
        tplEl.value = tplEl.value.slice(0, start) + token + tplEl.value.slice(end);
        tplEl.focus();
        try { tplEl.setSelectionRange(start + token.length, start + token.length); } catch (_) {}
    };
})();
