/* hecos/modules/web_ui/extensions/vision_core/static/js/vision_hub_live_tags.js
 * Modular Focus Tags & Category Groups toolbar for Continuous Live Vision.
 * Directly linked to Category Rules (single source of truth):
 * - Create/delete custom tags (e.g. driving, outdoor, vehicles, office, kitchen).
 * - Filter Category Rules by tag.
 * - Toggle all categories in a tag ON/OFF with one click.
 * - Select All / Deselect All visible categories.
 */
(function () {
    'use strict';
    const VC = (window.HecosVisionCoreHub = window.HecosVisionCoreHub || {});

    const DEFAULT_TAGS = ['activity', 'appearance', 'environment', 'gestures', 'objects', 'people', 'pets', 'safety'];

    let _tagPool = [...DEFAULT_TAGS];
    let _activeFilter = ''; // '' = All Categories

    function _esc(s) {
        return (VC.escHtml ? VC.escHtml(s) : String(s ?? '')
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'));
    }

    function _slugTag(raw) {
        return String(raw || '').trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '_').replace(/^[_-]+|[_-]+$/g, '').slice(0, 32);
    }

    function _save() {
        if (typeof window.vcSaveConfig === 'function') window.vcSaveConfig();
    }

    VC.slugLiveTag = _slugTag;
    VC.getActiveLiveTagFilter = () => _activeFilter;

    VC.setLiveTagsState = function (rawTags, rulesList) {
        const seen = new Set();
        const out = [];
        const add = (t) => {
            const slug = _slugTag(t);
            if (slug && !seen.has(slug)) {
                seen.add(slug);
                out.push(slug);
            }
        };
        if (Array.isArray(rawTags)) rawTags.forEach(add);
        if (Array.isArray(rulesList)) {
            rulesList.forEach((r) => {
                if (Array.isArray(r.tags)) r.tags.forEach(add);
            });
        }
        out.sort();
        _tagPool = out;
        if (_activeFilter && !seen.has(_activeFilter)) _activeFilter = '';
    };

    VC.getAllLiveTags = function () {
        return [..._tagPool];
    };

    VC.ensureTagsInPool = function (tagsArr) {
        if (!Array.isArray(tagsArr)) return;
        let changed = false;
        tagsArr.forEach((t) => {
            const slug = _slugTag(t);
            if (slug && !_tagPool.includes(slug)) {
                _tagPool.push(slug);
                changed = true;
            }
        });
        if (changed) _tagPool.sort();
    };

    VC.renderLiveTagsSection = function () {
        const tip = VC.tip || (() => '');
        return `
        <div class="field" id="vc-live-tags-section" style="margin-top:12px; padding:10px 12px; border-radius:10px; border:1px solid var(--border); background:rgba(15,23,42,0.34);">
            <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; margin-bottom:8px;">
                <label style="font-size:12.5px; font-weight:700; color:var(--text); display:flex; align-items:center; gap:6px; margin:0;">
                    <i class="fas fa-tags" style="color:#38bdf8;"></i>
                    Focus Tags &amp; Groups (Unified with Category Rules)
                    ${tip('Organize categories into reusable tags (e.g. people, objects, safety, driving, outdoor). Click a tag name to filter the list below, click its power dot to toggle all categories inside that tag ON/OFF, or create new tags anytime.', 'Focus Tags & Groups')}
                </label>
                <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
                    <button type="button" class="vc-reset-btn" onclick="window.vcBulkSetLiveCategories(true)" title="Enable all categories in the current tag view (or all if All is selected)">
                        <i class="fas fa-check-double"></i> Select All
                    </button>
                    <button type="button" class="vc-reset-btn" onclick="window.vcBulkSetLiveCategories(false)" title="Disable all categories in the current tag view (no hidden fallback re-enables them)">
                        <i class="fas fa-ban"></i> Deselect All
                    </button>
                </div>
            </div>

            <div id="vc-live-tags-bar" style="display:flex; flex-wrap:wrap; gap:6px; align-items:center;"></div>

            <div style="display:flex; gap:6px; align-items:center; margin-top:8px; flex-wrap:wrap;">
                <input type="text" id="vc-new-tag-name" class="config-input" placeholder="Add new tag (e.g. driving, outdoor, vehicles, work)" maxlength="32" style="max-width:300px; font-size:11.5px; padding:5px 8px;" onkeydown="if(event.key==='Enter'){event.preventDefault();window.vcAddLiveTag();}">
                <button type="button" class="btn btn-secondary btn-sm" onclick="window.vcAddLiveTag()" style="font-size:11.5px; padding:5px 10px;">
                    <i class="fas fa-plus"></i> Add Tag
                </button>
                <span id="vc-live-tag-filter-hint" style="font-size:11px; color:var(--muted); margin-left:4px;">Showing all categories</span>
            </div>
        </div>`;
    };

    VC.renderLiveTagsBar = function (rulesList) {
        const bar = document.getElementById('vc-live-tags-bar');
        const hint = document.getElementById('vc-live-tag-filter-hint');
        if (!bar) return;
        const rules = Array.isArray(rulesList) ? rulesList : [];
        const totalActive = rules.filter((r) => r.enabled !== false).length;

        const allBtnStyle = !_activeFilter
            ? 'border-color:#38bdf8; background:rgba(56,189,248,0.18); color:#e0f2fe;'
            : 'border-color:var(--border); background:rgba(0,0,0,0.22); color:var(--text);';

        let html = `
            <button type="button" onclick="window.vcFilterLiveByTag('')" style="display:inline-flex; align-items:center; gap:5px; padding:4px 9px; border-radius:999px; border:1px solid; font-size:11.5px; font-weight:600; cursor:pointer; ${allBtnStyle}">
                <span>All</span>
                <span style="font-size:10px; opacity:0.8;">${totalActive}/${rules.length}</span>
            </button>`;

        _tagPool.forEach((tag) => {
            const members = rules.filter((r) => Array.isArray(r.tags) && r.tags.includes(tag));
            const activeCount = members.filter((r) => r.enabled !== false).length;
            const anyOn = members.length > 0 && activeCount > 0;
            const allOn = members.length > 0 && activeCount === members.length;
            const isSel = _activeFilter === tag;
            const borderCol = isSel ? '#38bdf8' : (allOn ? 'rgba(52,211,153,0.45)' : 'var(--border)');
            const bgCol = isSel ? 'rgba(56,189,248,0.18)' : (anyOn ? 'rgba(52,211,153,0.08)' : 'rgba(0,0,0,0.22)');
            const dotCol = allOn ? '#34d399' : (anyOn ? '#fbbf24' : '#64748b');
            const tEsc = _esc(tag);
            html += `
            <span style="display:inline-flex; align-items:center; gap:4px; padding:3px 7px 3px 5px; border-radius:999px; border:1px solid ${borderCol}; background:${bgCol}; font-size:11.5px;">
                <button type="button" title="Toggle all categories tagged '${tEsc}' ${allOn ? 'OFF' : 'ON'}" onclick="window.vcToggleLiveTagGroup('${tEsc}')" style="background:none; border:none; padding:0 2px; cursor:pointer; display:inline-flex; align-items:center;">
                    <i class="fas fa-circle" style="font-size:8px; color:${dotCol};"></i>
                </button>
                <button type="button" title="Filter categories by '${tEsc}'" onclick="window.vcFilterLiveByTag('${tEsc}')" style="background:none; border:none; padding:0; color:var(--text); font-size:11.5px; cursor:pointer; font-weight:${isSel ? '700' : '500'};">
                    ${tEsc}
                </button>
                <span style="font-size:10px; color:var(--muted);">${activeCount}/${members.length}</span>
                <button type="button" title="Delete tag '${tEsc}'" onclick="window.vcRemoveLiveTag('${tEsc}')" style="background:none; border:none; padding:0 2px; color:#94a3b8; font-size:10px; cursor:pointer; line-height:1;">
                    &times;
                </button>
            </span>`;
        });

        bar.innerHTML = html;
        if (hint) {
            hint.textContent = _activeFilter
                ? `Filtered by tag "${_activeFilter}" — Select/Deselect All affects only this group.`
                : (totalActive === 0
                    ? 'All categories DISABLED — Live Vision will emit nothing until at least one is enabled.'
                    : `Showing all ${rules.length} categories (${totalActive} active).`);
        }
    };

    window.vcFilterLiveByTag = function (tag) {
        _activeFilter = _activeFilter === tag ? '' : String(tag || '');
        if (typeof VC.renderCategoryRulesRows === 'function') VC.renderCategoryRulesRows();
    };

    window.vcAddLiveTag = function () {
        const inp = document.getElementById('vc-new-tag-name');
        const slug = _slugTag(inp && inp.value);
        if (!slug) {
            if (VC.toast) VC.toast('Enter a valid tag name (letters, numbers, _, -).', true);
            return;
        }
        if (!_tagPool.includes(slug)) {
            _tagPool.push(slug);
            _tagPool.sort();
        }
        if (inp) inp.value = '';
        if (typeof VC.renderCategoryRulesRows === 'function') VC.renderCategoryRulesRows();
        _save();
        if (VC.toast) VC.toast(`Tag "${slug}" added. Click it on any category row to assign.`, false);
    };

    window.vcRemoveLiveTag = function (tag) {
        const slug = _slugTag(tag);
        if (!slug) return;
        _tagPool = _tagPool.filter((t) => t !== slug);
        if (_activeFilter === slug) _activeFilter = '';
        if (typeof VC.stripTagFromAllCategories === 'function') VC.stripTagFromAllCategories(slug);
        if (typeof VC.renderCategoryRulesRows === 'function') VC.renderCategoryRulesRows();
        _save();
    };

    window.vcToggleLiveTagGroup = function (tag) {
        const slug = _slugTag(tag);
        if (!slug) return;
        if (typeof VC.toggleCategoriesByTag === 'function') VC.toggleCategoriesByTag(slug);
    };

    window.vcBulkSetLiveCategories = function (enabled) {
        if (typeof VC.setCategoriesEnabledByFilter === 'function') {
            VC.setCategoriesEnabledByFilter(Boolean(enabled), _activeFilter);
        }
    };
})();
