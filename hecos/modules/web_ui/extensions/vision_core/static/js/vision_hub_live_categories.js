/* hecos/modules/web_ui/extensions/vision_core/static/js/vision_hub_live_categories.js
 * Modular UI editor for Live Vision Per-Category Rules, Priorities (P1–P10),
 * Custom Directives, Reusable Tags, Cooldowns, and Global-Cooldown Bypass.
 * Works seamlessly with built-in categories and unlimited user-created custom categories.
 */
(function () {
    'use strict';
    const VC = (window.HecosVisionCoreHub = window.HecosVisionCoreHub || {});

    const DEFAULT_BUILTIN_RULES = [
        { id: 'alert',           label: 'Safety Alert',        enabled: true, priority: 10, cooldown_sec: 30,   bypass_global_cooldown: true,  is_builtin: true, tags: ['safety'],            directive: 'Smoke, spills, hazards, falls, or unexpected safety issues in frame.' },
        { id: 'person_entered',  label: 'Person Entered',      enabled: true, priority: 8,  cooldown_sec: 300,  bypass_global_cooldown: false, is_builtin: true, tags: ['people', 'safety'],  directive: 'Someone new entering, approaching, or leaving the camera view.' },
        { id: 'object_shown',    label: 'Object Shown',        enabled: true, priority: 7,  cooldown_sec: 60,   bypass_global_cooldown: false, is_builtin: true, tags: ['objects'],           directive: 'Objects intentionally picked up, held toward the camera, or placed prominently in view.' },
        { id: 'gesture',         label: 'Gesture',             enabled: true, priority: 6,  cooldown_sec: 60,   bypass_global_cooldown: false, is_builtin: true, tags: ['people', 'gestures'],directive: 'Clear hand gestures (waving, thumbs up, peace sign, pointing, signaling).' },
        { id: 'appearance',      label: 'Appearance / Attire', enabled: true, priority: 6,  cooldown_sec: 180,  bypass_global_cooldown: false, is_builtin: true, tags: ['people', 'appearance'], directive: 'Visible clothing, outfit changes, accessories, posture, or state of dress stated directly and factually.' },
        { id: 'pet',             label: 'Pet',                 enabled: true, priority: 5,  cooldown_sec: 600,  bypass_global_cooldown: false, is_builtin: true, tags: ['pets'],              directive: 'Pets appearing, moving, sleeping, or interacting in the frame.' },
        { id: 'eating',          label: 'Eating',              enabled: true, priority: 5,  cooldown_sec: 2700, bypass_global_cooldown: false, is_builtin: true, tags: ['activity'],          directive: 'Starting or having a meal or snack.' },
        { id: 'drinking',        label: 'Drinking',            enabled: true, priority: 4,  cooldown_sec: 1800, bypass_global_cooldown: false, is_builtin: true, tags: ['activity'],          directive: 'Drinking water, coffee, tea, or another beverage.' },
        { id: 'activity_change', label: 'Activity Change',     enabled: true, priority: 4,  cooldown_sec: 420,  bypass_global_cooldown: false, is_builtin: true, tags: ['activity'],          directive: 'Noticeable shift in what the person is doing (working, stretching, standing up, resting).' },
        { id: 'environment',     label: 'Environment',         enabled: true, priority: 2,  cooldown_sec: 900,  bypass_global_cooldown: false, is_builtin: true, tags: ['environment'],       directive: 'General lighting, room, or background changes when nothing more specific applies.' },
    ];
    const BUILTIN_MAP = Object.fromEntries(DEFAULT_BUILTIN_RULES.map((r) => [r.id, r]));

    let _rulesState = DEFAULT_BUILTIN_RULES.map((r) => ({ ...r, tags: [...r.tags] }));

    function _esc(s) {
        return (VC.escHtml ? VC.escHtml(s) : String(s ?? '')
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'));
    }

    function _slugify(raw) {
        return String(raw || '').trim().toLowerCase().replace(/[^a-z0-9_]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 40);
    }

    function _slugTag(raw) {
        return (VC.slugLiveTag ? VC.slugLiveTag(raw) : String(raw || '').trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '_').replace(/^[_-]+|[_-]+$/g, '').slice(0, 32));
    }

    function _normTags(arr) {
        if (!Array.isArray(arr)) return [];
        const seen = new Set();
        const out = [];
        arr.forEach((raw) => {
            const s = _slugTag(raw);
            if (s && !seen.has(s)) {
                seen.add(s);
                out.push(s);
            }
        });
        return out;
    }

    function _prioColor(p) {
        const n = Number(p || 5);
        if (n >= 9) return '#f87171';
        if (n >= 7) return '#fb923c';
        if (n >= 5) return '#60a5fa';
        return '#94a3b8';
    }

    function _sortRules(list) {
        list.sort((a, b) => (Number(b.priority || 5) - Number(a.priority || 5)) || String(a.id).localeCompare(String(b.id)));
        return list;
    }

    function _save() {
        if (typeof window.vcSaveConfig === 'function') window.vcSaveConfig();
    }

    VC.stripTagFromAllCategories = function (tagSlug) {
        _rulesState.forEach((r) => {
            if (Array.isArray(r.tags)) {
                r.tags = r.tags.filter((t) => t !== tagSlug);
            }
        });
    };

    VC.toggleCategoriesByTag = function (tagSlug) {
        const members = _rulesState.filter((r) => Array.isArray(r.tags) && r.tags.includes(tagSlug));
        if (!members.length) {
            if (VC.toast) VC.toast(`No categories assigned to tag "${tagSlug}" yet.`, true);
            return;
        }
        const allOn = members.every((r) => r.enabled !== false);
        members.forEach((r) => { r.enabled = !allOn; });
        VC.renderCategoryRulesRows();
        _save();
    };

    VC.setCategoriesEnabledByFilter = function (enabled, tagFilter) {
        const target = tagFilter
            ? _rulesState.filter((r) => Array.isArray(r.tags) && r.tags.includes(tagFilter))
            : _rulesState;
        target.forEach((r) => { r.enabled = Boolean(enabled); });
        VC.renderCategoryRulesRows();
        _save();
    };

    VC.renderCategoryRulesSection = function () {
        const tip = VC.tip || (() => '');
        return `
        <div class="field" style="margin-top:12px; padding-top:12px; border-top:1px solid rgba(255,255,255,0.08);">
            <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; margin-bottom:8px;">
                <label style="font-size:12.5px; font-weight:700; color:var(--text); display:flex; align-items:center; gap:6px; margin:0;">
                    <i class="fas fa-layer-group" style="color:var(--accent);"></i>
                    Category Rules, Priorities &amp; Custom Directives
                    ${tip('Customize what Live Vision looks for in each category, its tags, how strongly it prioritizes it (P1–P10 — highest wins when multiple things appear in the same frame), its cooldown, and whether it bypasses global cooldown.', 'Category Rules & Directives')}
                </label>
                <span id="vc-cat-rules-count" style="font-size:11px; color:var(--muted);">10 categories</span>
            </div>

            <!-- Add Custom Category Form -->
            <div style="display:grid; grid-template-columns: 1.05fr 68px 74px 0.9fr 1.2fr auto; gap:6px; align-items:center; padding:8px; border-radius:8px; background:rgba(0,0,0,0.22); border:1px dashed var(--border); margin-bottom:10px;">
                <input type="text" id="vc-new-cat-name" class="config-input" placeholder="Category (e.g. Vehicles, Affection)" style="font-size:11.5px; padding:6px 8px;">
                <input type="number" id="vc-new-cat-prio" min="1" max="10" step="1" value="8" class="config-input" title="Priority (1=lowest, 10=highest)" style="font-size:11.5px; padding:6px 6px;">
                <input type="number" id="vc-new-cat-cd" min="0" max="7200" step="5" value="30" class="config-input" title="Base cooldown in seconds" style="font-size:11.5px; padding:6px 6px;">
                <input type="text" id="vc-new-cat-tags" class="config-input" placeholder="Tags (e.g. driving, outdoor)" style="font-size:11.5px; padding:6px 8px;" title="Comma-separated tags">
                <input type="text" id="vc-new-cat-dir" class="config-input" placeholder="Directive for VLM (what to detect & how to react)..." maxlength="600" style="font-size:11.5px; padding:6px 8px;">
                <button type="button" class="btn btn-primary btn-sm" onclick="window.vcAddLiveCategory()" style="white-space:nowrap; padding:6px 10px; font-size:11.5px;">
                    <i class="fas fa-plus"></i> Add
                </button>
            </div>

            <div id="vc-live-cat-rules-list" style="display:flex; flex-direction:column; gap:7px;"></div>
            <div class="field-help" style="margin-top:6px;">
                Click any tag pill inside a category row to attach/detach it. When two or more enabled categories appear in the same frame, the VLM reacts to the <strong>highest <code>P#</code> priority</strong> first.
            </div>
        </div>`;
    };

    VC.renderCategoryRulesRows = function () {
        const host = document.getElementById('vc-live-cat-rules-list');
        const countEl = document.getElementById('vc-cat-rules-count');
        _sortRules(_rulesState);

        if (typeof VC.renderLiveTagsBar === 'function') {
            VC.renderLiveTagsBar(_rulesState);
        }
        if (!host) return;

        const filterTag = (typeof VC.getActiveLiveTagFilter === 'function') ? VC.getActiveLiveTagFilter() : '';
        const visibleRules = filterTag
            ? _rulesState.filter((r) => Array.isArray(r.tags) && r.tags.includes(filterTag))
            : _rulesState;

        if (countEl) {
            const activeN = _rulesState.filter((r) => r.enabled !== false).length;
            countEl.textContent = filterTag
                ? `${visibleRules.length} in "${filterTag}" · ${activeN}/${_rulesState.length} total active`
                : `${activeN}/${_rulesState.length} active`;
        }

        if (!visibleRules.length) {
            host.innerHTML = `<div style="padding:12px; border-radius:8px; border:1px dashed var(--border); text-align:center; font-size:11.5px; color:var(--muted);">No categories carry the tag <strong>${_esc(filterTag)}</strong> yet. Add a new category above with tag <code>${_esc(filterTag)}</code> or assign it on any category under <strong>All</strong>.</div>`;
            return;
        }

        const allTags = (typeof VC.getAllLiveTags === 'function') ? VC.getAllLiveTags() : [];

        host.innerHTML = visibleRules.map((r) => {
            const idEsc = _esc(r.id);
            const pCol = _prioColor(r.priority);
            const rTags = Array.isArray(r.tags) ? r.tags : [];
            const badge = r.is_builtin
                ? `<span style="font-size:9.5px; padding:1px 5px; border-radius:4px; background:rgba(96,165,250,0.14); color:#60a5fa; border:1px solid rgba(96,165,250,0.28);">built-in</span>`
                : `<span style="font-size:9.5px; padding:1px 5px; border-radius:4px; background:rgba(52,211,153,0.14); color:#34d399; border:1px solid rgba(52,211,153,0.3);">custom</span>`;
            const actBtn = r.is_builtin
                ? `<button type="button" class="vc-reset-btn" title="Reset built-in default" onclick="window.vcResetLiveCategory('${idEsc}')" style="padding:4px 7px;"><i class="fas fa-undo"></i></button>`
                : `<button type="button" class="vc-reset-btn" title="Delete custom category" onclick="window.vcRemoveLiveCategory('${idEsc}')" style="padding:4px 7px; color:#f87171; border-color:rgba(248,113,113,0.35);"><i class="fas fa-trash"></i></button>`;

            const tagChips = allTags.map((t) => {
                const assigned = rTags.includes(t);
                const tEsc = _esc(t);
                return `<button type="button" onclick="window.vcToggleCategoryTag('${idEsc}', '${tEsc}')" title="${assigned ? 'Remove' : 'Assign'} tag '${tEsc}'" style="padding:1px 6px; border-radius:999px; font-size:10px; cursor:pointer; border:1px solid ${assigned ? '#38bdf8' : 'rgba(148,163,184,0.25)'}; background:${assigned ? 'rgba(56,189,248,0.18)' : 'transparent'}; color:${assigned ? '#e0f2fe' : '#94a3b8'};">#${tEsc}</button>`;
            }).join('');

            return `
            <div class="vc-cat-rule-row" data-cat-id="${idEsc}" style="padding:8px 10px; border-radius:8px; border:1px solid var(--border); background:${r.enabled ? 'rgba(15,23,42,0.45)' : 'rgba(15,23,42,0.18)'}; opacity:${r.enabled ? '1' : '0.62'}; display:flex; flex-direction:column; gap:6px;">
                <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                    <label class="switch" style="transform:scale(0.82); margin:0;" title="Enable/Disable category">
                        <input type="checkbox" ${r.enabled ? 'checked' : ''} onchange="window.vcUpdateLiveCategory('${idEsc}', 'enabled', this.checked)">
                        <span class="slider"></span>
                    </label>
                    <input type="text" class="config-input" value="${_esc(r.label)}" maxlength="60" style="width:155px; font-size:12px; font-weight:600; padding:3px 7px;" onchange="window.vcUpdateLiveCategory('${idEsc}', 'label', this.value)" title="Display label">
                    <code style="font-size:10.5px; color:var(--muted);">${idEsc}</code>
                    ${badge}
                    <div style="margin-left:auto; display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
                        <label style="font-size:10.5px; color:${pCol}; font-weight:700; display:inline-flex; align-items:center; gap:3px;" title="Priority (1=lowest, 10=highest)">
                            P<input type="number" min="1" max="10" step="1" value="${Number(r.priority || 5)}" class="config-input" style="width:46px; font-size:11px; padding:2px 5px; color:${pCol}; font-weight:700;" onchange="window.vcUpdateLiveCategory('${idEsc}', 'priority', Number(this.value))">
                        </label>
                        <label style="font-size:10.5px; color:var(--muted); display:inline-flex; align-items:center; gap:3px;" title="Base cooldown in seconds">
                            CD<input type="number" min="0" max="7200" step="5" value="${Number(r.cooldown_sec ?? 120)}" class="config-input" style="width:62px; font-size:11px; padding:2px 5px;" onchange="window.vcUpdateLiveCategory('${idEsc}', 'cooldown_sec', Number(this.value))">s
                        </label>
                        <label style="font-size:10.5px; color:var(--muted); display:inline-flex; align-items:center; gap:3px; cursor:pointer;" title="Bypass global min_comment_interval_sec cooldown for this category">
                            <input type="checkbox" ${r.bypass_global_cooldown ? 'checked' : ''} onchange="window.vcUpdateLiveCategory('${idEsc}', 'bypass_global_cooldown', this.checked)">
                            <span>⚡ Bypass</span>
                        </label>
                        ${actBtn}
                    </div>
                </div>
                <textarea rows="1" maxlength="600" class="config-input" placeholder="Custom directive for the VLM when observing this category (e.g. Pay extra attention and react first)..." style="width:100%; font-size:11.5px; padding:5px 8px; resize:vertical; line-height:1.35;" onchange="window.vcUpdateLiveCategory('${idEsc}', 'directive', this.value)">${_esc(r.directive || '')}</textarea>
                ${allTags.length ? `<div style="display:flex; flex-wrap:wrap; align-items:center; gap:4px;"><span style="font-size:10px; color:var(--muted); margin-right:2px;">Tags:</span>${tagChips}</div>` : ''}
            </div>`;
        }).join('');
    };

    VC.applyCategoryRulesToUI = function (liveCfg, liveStatus) {
        const fromStatus = liveStatus && Array.isArray(liveStatus.category_rules) ? liveStatus.category_rules : null;
        if (fromStatus && fromStatus.length) {
            _rulesState = fromStatus.map((r) => ({ ...r, tags: _normTags(r.tags) }));
        } else {
            const cds = (liveCfg && liveCfg.category_cooldowns) || {};
            const customs = Array.isArray(liveCfg && liveCfg.custom_categories) ? liveCfg.custom_categories : [];
            const rawRules = (liveCfg && liveCfg.category_rules) || {};
            const map = {};
            DEFAULT_BUILTIN_RULES.forEach((b) => {
                map[b.id] = {
                    ...b,
                    tags: [...b.tags],
                    cooldown_sec: cds[b.id] !== undefined ? Number(cds[b.id]) : b.cooldown_sec,
                };
            });
            customs.forEach((raw) => {
                const slug = _slugify(raw);
                if (!slug || slug === 'none' || map[slug]) return;
                map[slug] = {
                    id: slug,
                    label: slug.split('_').map((p) => p ? p[0].toUpperCase() + p.slice(1) : '').join(' '),
                    enabled: true,
                    priority: 5,
                    cooldown_sec: cds[slug] !== undefined ? Number(cds[slug]) : 120,
                    bypass_global_cooldown: false,
                    directive: '',
                    tags: [],
                    is_builtin: false,
                };
            });
            Object.entries(rawRules).forEach(([rawKey, obj]) => {
                const slug = _slugify(rawKey);
                if (!slug || slug === 'none' || !obj) return;
                const prev = map[slug] || {
                    id: slug,
                    label: slug,
                    enabled: true,
                    priority: 5,
                    cooldown_sec: 120,
                    bypass_global_cooldown: false,
                    directive: '',
                    tags: [],
                    is_builtin: Boolean(BUILTIN_MAP[slug]),
                };
                map[slug] = {
                    ...prev,
                    ...obj,
                    id: slug,
                    tags: Array.isArray(obj.tags) ? _normTags(obj.tags) : prev.tags,
                    is_builtin: Boolean(BUILTIN_MAP[slug]),
                };
            });
            _rulesState = Object.values(map);
        }
        const statusTags = liveStatus && Array.isArray(liveStatus.category_tags) ? liveStatus.category_tags : null;
        const cfgTags = (liveCfg && Array.isArray(liveCfg.category_tags)) ? liveCfg.category_tags : [];
        if (typeof VC.setLiveTagsState === 'function') {
            VC.setLiveTagsState(statusTags && statusTags.length ? statusTags : cfgTags, _rulesState);
        }
        VC.renderCategoryRulesRows();
    };

    VC.collectCategoryRulesPayload = function () {
        const category_rules = {};
        const category_cooldowns = {};
        const custom_categories = [];
        _rulesState.forEach((r) => {
            const slug = _slugify(r.id);
            if (!slug || slug === 'none') return;
            const prio = Math.max(1, Math.min(10, Math.round(Number(r.priority) || 5)));
            const cd = Math.max(0, Math.min(7200, Math.round(Number(r.cooldown_sec ?? 120) || 0)));
            const tags = _normTags(r.tags);
            category_rules[slug] = {
                label: String(r.label || slug).trim().slice(0, 60) || slug,
                enabled: r.enabled !== false,
                priority: prio,
                cooldown_sec: cd,
                bypass_global_cooldown: Boolean(r.bypass_global_cooldown),
                directive: String(r.directive || '').trim().slice(0, 600),
                tags,
            };
            category_cooldowns[slug] = cd;
            if (!BUILTIN_MAP[slug]) custom_categories.push(slug);
        });
        const category_tags = (typeof VC.getAllLiveTags === 'function') ? VC.getAllLiveTags() : [];
        return { category_rules, category_cooldowns, custom_categories, category_tags };
    };

    window.vcAddLiveCategory = function () {
        const nameEl = document.getElementById('vc-new-cat-name');
        const prioEl = document.getElementById('vc-new-cat-prio');
        const cdEl = document.getElementById('vc-new-cat-cd');
        const tagsEl = document.getElementById('vc-new-cat-tags');
        const dirEl = document.getElementById('vc-new-cat-dir');
        const rawName = String(nameEl?.value || '').trim();
        const slug = _slugify(rawName);
        if (!slug || slug === 'none') {
            if (VC.toast) VC.toast('Enter a valid category name.', true);
            return;
        }
        const activeFilter = (typeof VC.getActiveLiveTagFilter === 'function') ? VC.getActiveLiveTagFilter() : '';
        const parsedTags = _normTags(String(tagsEl?.value || '').split(','));
        if (activeFilter && !parsedTags.includes(activeFilter)) parsedTags.push(activeFilter);
        if (typeof VC.ensureTagsInPool === 'function') VC.ensureTagsInPool(parsedTags);

        const existing = _rulesState.find((r) => r.id === slug);
        const prio = Math.max(1, Math.min(10, Math.round(Number(prioEl?.value || 8) || 8)));
        const cd = Math.max(0, Math.min(7200, Math.round(Number(cdEl?.value || 30) || 0)));
        const directive = String(dirEl?.value || '').trim().slice(0, 600);
        if (existing) {
            existing.label = rawName.slice(0, 60);
            existing.priority = prio;
            existing.cooldown_sec = cd;
            existing.directive = directive || existing.directive;
            existing.tags = parsedTags.length ? parsedTags : existing.tags;
            existing.enabled = true;
        } else {
            _rulesState.push({
                id: slug,
                label: rawName.slice(0, 60),
                enabled: true,
                priority: prio,
                cooldown_sec: cd,
                bypass_global_cooldown: prio >= 9,
                directive,
                tags: parsedTags,
                is_builtin: Boolean(BUILTIN_MAP[slug]),
            });
        }
        if (nameEl) nameEl.value = '';
        if (tagsEl) tagsEl.value = '';
        if (dirEl) dirEl.value = '';
        VC.renderCategoryRulesRows();
        _save();
        if (VC.toast) VC.toast(`Category "${rawName}" saved.`, false);
    };

    window.vcUpdateLiveCategory = function (slug, field, value) {
        const item = _rulesState.find((r) => r.id === slug);
        if (!item) return;
        if (field === 'priority') item.priority = Math.max(1, Math.min(10, Math.round(Number(value) || 5)));
        else if (field === 'cooldown_sec') item.cooldown_sec = Math.max(0, Math.min(7200, Math.round(Number(value) || 0)));
        else if (field === 'enabled') item.enabled = Boolean(value);
        else if (field === 'bypass_global_cooldown') item.bypass_global_cooldown = Boolean(value);
        else if (field === 'label') item.label = String(value || slug).trim().slice(0, 60) || slug;
        else if (field === 'directive') item.directive = String(value || '').trim().slice(0, 600);
        if (field === 'priority' || field === 'enabled') VC.renderCategoryRulesRows();
        _save();
    };

    window.vcToggleCategoryTag = function (slug, tagSlug) {
        const item = _rulesState.find((r) => r.id === slug);
        const t = _slugTag(tagSlug);
        if (!item || !t) return;
        const curr = Array.isArray(item.tags) ? [...item.tags] : [];
        const idx = curr.indexOf(t);
        if (idx >= 0) curr.splice(idx, 1);
        else curr.push(t);
        item.tags = curr;
        VC.renderCategoryRulesRows();
        _save();
    };

    window.vcRemoveLiveCategory = function (slug) {
        _rulesState = _rulesState.filter((r) => r.id !== slug || r.is_builtin);
        VC.renderCategoryRulesRows();
        _save();
    };

    window.vcResetLiveCategory = function (slug) {
        const base = BUILTIN_MAP[slug];
        if (!base) return;
        const idx = _rulesState.findIndex((r) => r.id === slug);
        if (idx >= 0) _rulesState[idx] = { ...base, tags: [...base.tags] };
        if (typeof VC.ensureTagsInPool === 'function') VC.ensureTagsInPool(base.tags);
        VC.renderCategoryRulesRows();
        _save();
    };
})();
