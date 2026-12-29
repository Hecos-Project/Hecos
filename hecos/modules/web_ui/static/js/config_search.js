/**
 * Hecos Config Search Engine v0.2.0
 * Shows matching .card sections inline below the search bar.
 * Does NOT mangle existing panel structures.
 */
(function () {
    'use strict';

    // ── Settings ──────────────────────────────────────────────────────────────
    const SETTINGS_KEY = 'hecos-search-settings';
    const PRELOAD_KEY  = 'hecos-search-preload';
    const DEFAULTS = {
        case_sensitive:    false,
        highlight_results: true,
        highlight_color:   '#66fcf1',
        auto_navigate:     false,    // navigate on single match
        search_in_values:  false,
        debounce_ms:       280,
        preload_panels:    false     // OFF by default — protects slow machines
    };

    let S = loadSettings();
    let _debounce = null;
    let _refreshTimer = null;

    function loadSettings() {
        let parsed = {};
        try {
            const raw = localStorage.getItem(SETTINGS_KEY);
            parsed = raw ? JSON.parse(raw) : {};
            if (!parsed || typeof parsed !== 'object') parsed = {};
        } catch { parsed = {}; }

        const merged = Object.assign({}, DEFAULTS, parsed);
        // Keep unified source of truth with legacy 'hecos-search-preload' key
        const legacyPreload = localStorage.getItem(PRELOAD_KEY);
        if (typeof parsed.preload_panels !== 'boolean' && legacyPreload !== null) {
            merged.preload_panels = legacyPreload === '1';
        }
        // Normalize values
        const dbMs = parseInt(merged.debounce_ms, 10);
        merged.debounce_ms = Number.isFinite(dbMs) ? Math.min(2000, Math.max(50, dbMs)) : DEFAULTS.debounce_ms;
        if (!/^#[0-9a-f]{3,8}$/i.test(String(merged.highlight_color || ''))) {
            merged.highlight_color = DEFAULTS.highlight_color;
        }
        // Always mirror the preload flag back to PRELOAD_KEY
        try { localStorage.setItem(PRELOAD_KEY, merged.preload_panels ? '1' : '0'); } catch {}
        return merged;
    }

    function _normalizeSettings(raw) {
        const merged = Object.assign({}, DEFAULTS, (raw && typeof raw === 'object') ? raw : {});
        const dbMs = parseInt(merged.debounce_ms, 10);
        merged.debounce_ms = Number.isFinite(dbMs) ? Math.min(2000, Math.max(50, dbMs)) : DEFAULTS.debounce_ms;
        if (!/^#[0-9a-f]{3,8}$/i.test(String(merged.highlight_color || ''))) {
            merged.highlight_color = DEFAULTS.highlight_color;
        }
        return merged;
    }

    function _writeLocalSettings() {
        try {
            localStorage.setItem(SETTINGS_KEY, JSON.stringify(S));
            localStorage.setItem(PRELOAD_KEY, S.preload_panels ? '1' : '0');
        } catch {}
    }

    function _persistServerSettings() {
        try {
            fetch('/api/hecos/config/search_settings', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(S),
            }).catch(() => {});
        } catch {}
    }

    function saveSettings() {
        _writeLocalSettings();
        _persistServerSettings();
    }

    async function syncSettingsFromServer() {
        try {
            const res = await fetch('/api/hecos/config/search_settings', { cache: 'no-store' });
            if (!res.ok) return;
            const data = await res.json();
            if (!data || !data.ok || !data.settings) return;
            if (!data.exists) {
                // One-time migration: push existing localStorage settings up to server
                if (localStorage.getItem(SETTINGS_KEY) || localStorage.getItem(PRELOAD_KEY) === '1') {
                    _persistServerSettings();
                }
                return;
            }
            const prevPreload = !!S.preload_panels;
            S = _normalizeSettings(data.settings);
            _writeLocalSettings();
            const p = document.getElementById('zs-settings-panel');
            if (p && p.style.display !== 'none') {
                p.innerHTML = buildSettingsHTML();
            }
            if (S.preload_panels && (!prevPreload || !(window._hecosSearchIndex && window._hecosSearchIndex.done))) {
                if (typeof window._startProgressiveHydration === 'function') {
                    window._startProgressiveHydration(200);
                }
            }
        } catch {}
    }

    function isPreloadEnabled() {
        return !!S.preload_panels || localStorage.getItem(PRELOAD_KEY) === '1';
    }

    // ── Injection ─────────────────────────────────────────────────────────────
    function inject() {
        if (document.getElementById('hecos-search-bar')) return;
        const anchor = document.getElementById('hub-search-anchor') || document.getElementById('config-filter-tabs');
        if (!anchor) return;

        // --- SEARCH BAR ---
        const bar = document.createElement('div');
        bar.id = 'hecos-search-bar';
        bar.innerHTML = `
            <div style="display:flex;align-items:center;gap:8px;padding:0 0 14px;">
                <div id="zs-wrapper" style="display:flex;align-items:center;flex:1;background:var(--bg2,rgba(255,255,255,0.05));border:1px solid var(--border);border-radius:10px;overflow:hidden;transition:border-color .2s,box-shadow .2s;">
                    <span style="padding:0 10px 0 12px;font-size:13px;color:var(--muted);user-select:none;"><i class="fas fa-magnifying-glass"></i></span>
                    <input id="zs-input" type="text" placeholder="Search configuration... (Ctrl+F)" autocomplete="off"
                        style="flex:1;background:transparent;border:none;outline:none;color:var(--text);font-size:13px;padding:8px 4px;font-family:inherit;">
                    <button type="button" id="zs-clear" title="Clear (Esc)" style="display:none;background:none;border:none;cursor:pointer;padding:4px 10px;color:var(--muted);font-size:13px;"><i class="fas fa-xmark"></i></button>
                </div>
                <span id="zs-count" style="font-size:11px;color:var(--muted);min-width:70px;text-align:center;"></span>
                <!-- DEFAULT HUB PAGINATION CONTROLS (Between search bar & search settings) -->
                <div id="zs-hub-pagination-control" style="display:inline-flex;align-items:center;gap:6px;background:var(--bg2,rgba(255,255,255,0.05));border:1px solid var(--border);border-radius:8px;padding:4px 10px;height:36px;box-sizing:border-box;user-select:none;flex-shrink:0;">
                    <i class="fas fa-layer-group" style="font-size:11px;color:var(--accent);"></i>
                    <span style="font-size:11px;color:var(--muted);font-weight:600;white-space:nowrap;">Cards / page:</span>
                    <select id="hub-default-page-size-select" style="background:transparent;border:none;color:var(--text);font-size:11.5px;font-weight:700;cursor:pointer;outline:none;padding:0 2px;" onchange="window.hubSetDefaultPageSize ? window.hubSetDefaultPageSize(this.value) : (localStorage.setItem('hub_default_page_size', this.value));" title="Default cards per page">
                        <option value="5" style="background:var(--bg2,#141726);color:var(--text);">5</option>
                        <option value="10" style="background:var(--bg2,#141726);color:var(--text);">10</option>
                        <option value="15" style="background:var(--bg2,#141726);color:var(--text);">15</option>
                        <option value="20" style="background:var(--bg2,#141726);color:var(--text);">20</option>
                        <option value="25" style="background:var(--bg2,#141726);color:var(--text);">25</option>
                    </select>
                </div>
                <div style="position:relative;">
                    <button type="button" id="zs-settings-btn" title="Search Settings" style="background:var(--bg2,rgba(255,255,255,0.05));border:1px solid var(--border);border-radius:8px;padding:6px 10px;cursor:pointer;color:var(--muted);font-size:13px;height:36px;display:inline-flex;align-items:center;justify-content:center;"><i class="fas fa-sliders"></i></button>
                    <div id="zs-settings-panel" style="display:none;position:absolute;top:calc(100% + 6px);right:0;background:var(--bg2,#111);border:1px solid var(--border);border-radius:12px;padding:16px;z-index:9999;min-width:290px;box-shadow:0 8px 30px rgba(0,0,0,.5);">
                        ${buildSettingsHTML()}
                    </div>
                </div>
            </div>
            <!-- RESULTS PANE -->
            <div id="zs-results" style="display:none;flex-direction:column;gap:10px;margin-bottom:14px;max-height:60vh;overflow-y:auto;padding-right:4px;"></div>
        `;
        anchor.parentNode.insertBefore(bar, anchor);

        const defSel = document.getElementById('hub-default-page-size-select');
        if (defSel) {
            defSel.value = String(window.HUB_DEFAULT_PAGE_SIZE || localStorage.getItem('hub_default_page_size') || '5');
        }

        // Events
        const inp = document.getElementById('zs-input');
        inp.addEventListener('input', () => {
            if (typeof window._startProgressiveHydration === 'function') {
                window._startProgressiveHydration(0);
            }
            clearTimeout(_debounce);
            _debounce = setTimeout(() => runSearch(inp.value.trim()), S.debounce_ms);
            document.getElementById('zs-clear').style.display = inp.value ? 'block' : 'none';
            focusStyle(inp.value.length > 0);
        });
        inp.addEventListener('keydown', e => { if (e.key === 'Escape') clearSearch(); });
        document.getElementById('zs-clear').addEventListener('click', clearSearch);
        document.getElementById('zs-settings-btn').addEventListener('click', e => {
            e.stopPropagation();
            const p = document.getElementById('zs-settings-panel');
            if (!p) return;
            const open = p.style.display !== 'none';
            p.style.display = open ? 'none' : 'block';
            if (!open) p.innerHTML = buildSettingsHTML();
        });
        document.addEventListener('click', e => {
            if (!e.target.closest('#zs-settings-btn') && !e.target.closest('#zs-settings-panel')) {
                const p = document.getElementById('zs-settings-panel');
                if (p) p.style.display = 'none';
            }
        });
        document.addEventListener('keydown', e => {
            if ((e.ctrlKey || e.metaKey) && (e.key === 'f' || e.key === 'k')) {
                e.preventDefault();
                const i = document.getElementById('zs-input');
                if (i) { i.focus(); i.select(); }
            }
        });
    }

    function focusStyle(active) {
        const w = document.getElementById('zs-wrapper');
        if (!w) return;
        w.style.borderColor = active ? 'var(--accent,#66fcf1)' : 'var(--border)';
        w.style.boxShadow   = active ? '0 0 8px rgba(102,252,241,.2)' : 'none';
    }

    // ── Core Search ───────────────────────────────────────────────────────────
    function matchQ(text, q) {
        if (!q) return true;
        return S.case_sensitive ? text.includes(q) : text.toLowerCase().includes(q.toLowerCase());
    }

    function cardText(card) {
        const parts = [];
        if (card.dataset.search) parts.push(card.dataset.search);
        card.querySelectorAll('.card-title,.card-subtitle,label,.toggle-info,.muted,h3,h4').forEach(n => {
            const t = n.textContent.trim();
            if (t) parts.push(t);
        });
        if (S.search_in_values) {
            card.querySelectorAll('input,select,textarea').forEach(n => {
                if (n.placeholder) parts.push(n.placeholder);
                if (n.value && n.type !== 'password') parts.push(n.value);
            });
        }
        return parts.join(' ');
    }

    function resolvePanelMeta(panel) {
        const id = (panel.id || '').replace(/^tab-/, '');
        const hub = window.CONFIG_HUB;
        const t = (typeof window._hubT === 'function')
            ? window._hubT
            : (k, fb) => (window.I18N && window.I18N[k]) || (typeof window.t === 'function' && window.t(k) !== k ? window.t(k) : fb);

        const matches = (hub && Array.isArray(hub.modules))
            ? hub.modules.filter(m => m && m.id === id)
            : [];
        const mod = matches[0] || null;

        const btn = document.querySelector(`.tab[onclick*="'${id}'"]`);
        let label = btn ? btn.textContent.trim().replace(/\s+/g, ' ') : '';
        if (!label && mod) {
            label = mod.label ? t(mod.label, mod.name || id) : (mod.name || id);
        }
        if (!label) label = id;

        const rawCat = (mod && mod.cat) || '';
        const catId = (typeof window.normalizeHubCategory === 'function')
            ? window.normalizeHubCategory(rawCat, id, mod && mod.moduleType)
            : (rawCat || '');
        let catLabel = '';
        if (catId && hub && hub.categories && hub.categories[catId]) {
            const cData = hub.categories[catId];
            catLabel = t(cData.label, cData.fallback || catId);
        } else if (catId) {
            catLabel = catId;
        }

        let typeLabel = '';
        let typeColor = '';
        if (mod) {
            const typeKey = (typeof window._hubResolveModuleTechType === 'function')
                ? window._hubResolveModuleTechType(mod)
                : (mod.isCore ? 'core_module' : (mod.moduleType || (mod.isHpm ? 'plugin' : '')));
            const meta = typeKey && window.HPM_TYPE_META ? window.HPM_TYPE_META[typeKey] : null;
            if (meta) {
                typeLabel = t(meta.shortLabel || meta.label, meta.shortLabel || meta.label);
                typeColor = meta.color || '';
            }
        }

        const safeId = (window.CSS && typeof window.CSS.escape === 'function') ? window.CSS.escape(panel.id) : panel.id;
        const domCount = document.querySelectorAll(`#config-form .panel[id="${safeId}"]`).length;
        const isDuplicate = matches.length > 1 || domCount > 1;
        const isUnregistered = !mod;
        const fullPath = catLabel ? `${catLabel} / ${label}` : label;

        return {
            id,
            label,
            catId,
            catLabel,
            fullPath,
            typeLabel,
            typeColor,
            isDuplicate,
            dupCount: Math.max(matches.length, domCount),
            isUnregistered,
            searchKey: [catLabel, catId, label, id, typeLabel].filter(Boolean).join(' ')
        };
    }

    function findMatchingHubModules(q) {
        const hub = window.CONFIG_HUB;
        if (!hub || !Array.isArray(hub.modules)) return [];
        const t = (typeof window._hubT === 'function')
            ? window._hubT
            : (k, fb) => (window.I18N && window.I18N[k]) || (typeof window.t === 'function' && window.t(k) !== k ? window.t(k) : fb);

        const idCounts = {};
        hub.modules.forEach(m => {
            if (!m || !m.id) return;
            idCounts[m.id] = (idCounts[m.id] || 0) + 1;
        });

        const hits = [];
        hub.modules.forEach(m => {
            if (!m || !m.id) return;
            const modLabel = m.label ? t(m.label, m.name || m.id) : (m.name || m.id);
            const modDesc = m.descKey ? t(m.descKey, '') : (m.desc || '');
            const catId = (typeof window.normalizeHubCategory === 'function')
                ? window.normalizeHubCategory(m.cat, m.id, m.moduleType)
                : (m.cat || '');
            const cData = (hub.categories && catId && hub.categories[catId]) ? hub.categories[catId] : null;
            const catLabel = cData ? t(cData.label, cData.fallback || catId) : catId;

            const typeKey = (typeof window._hubResolveModuleTechType === 'function')
                ? window._hubResolveModuleTechType(m)
                : (m.isCore ? 'core_module' : (m.moduleType || (m.isHpm ? 'plugin' : '')));
            const meta = typeKey && window.HPM_TYPE_META ? window.HPM_TYPE_META[typeKey] : null;
            const typeLabel = meta ? t(meta.shortLabel || meta.label, meta.shortLabel || meta.label) : '';
            const typeColor = (meta && meta.color) || 'var(--muted)';

            const haystack = [modLabel, modDesc, catLabel, catId, m.id, m.pluginTag || '', typeLabel].join(' ');
            if (matchQ(haystack, q)) {
                hits.push({
                    id: m.id,
                    label: modLabel,
                    catLabel,
                    catId,
                    pluginTag: m.pluginTag || '',
                    typeLabel,
                    typeColor,
                    isDuplicate: idCounts[m.id] > 1,
                    dupCount: idCounts[m.id]
                });
            }
        });
        return hits;
    }

    function renderPathBadges(meta) {
        const parts = [];
        const catPart = meta.catLabel ? `<span style="color:var(--muted);">${escQ(meta.catLabel)}</span><span style="color:var(--muted);opacity:0.5;margin:0 4px;">/</span>` : '';
        const namePart = `<span style="color:var(--text);font-weight:700;">${escQ(meta.label)}</span>`;
        parts.push(
            `<button type="button" onclick="window.showTab && window.showTab('${escQ(meta.id)}')" title="Open ${escQ(meta.fullPath || meta.id)}" ` +
            `style="background:none;border:none;padding:0;cursor:pointer;font:inherit;text-transform:none;letter-spacing:0.02em;display:inline-flex;align-items:center;gap:4px;">` +
            `<i class="fas fa-folder-open" style="color:var(--accent);font-size:10px;"></i>${catPart}${namePart}</button>`
        );
        parts.push(`<code style="font-size:9.5px;color:var(--muted);background:rgba(255,255,255,0.05);border:1px solid var(--border);padding:0 5px;border-radius:4px;">#${escQ(meta.id)}</code>`);
        if (meta.typeLabel) {
            parts.push(`<span style="font-size:9.5px;font-weight:700;padding:0 6px;border-radius:999px;border:1px solid ${meta.typeColor || 'var(--border)'};color:${meta.typeColor || 'var(--muted)'};opacity:0.9;">${escQ(meta.typeLabel)}</span>`);
        }
        if (meta.isDuplicate) {
            parts.push(`<span style="font-size:9.5px;font-weight:700;padding:0 6px;border-radius:999px;background:rgba(248,113,113,0.16);border:1px solid rgba(248,113,113,0.45);color:var(--red,#f87171);"><i class="fas fa-triangle-exclamation" style="margin-right:3px;"></i>DUPLICATE ×${meta.dupCount}</span>`);
        }
        if (meta.isUnregistered) {
            parts.push(`<span style="font-size:9.5px;font-weight:700;padding:0 6px;border-radius:999px;background:rgba(251,191,36,0.14);border:1px solid rgba(251,191,36,0.4);color:var(--yellow,#fbbf24);">UNLISTED</span>`);
        }
        return `<div style="display:flex;align-items:center;flex-wrap:wrap;gap:6px;font-size:10.5px;margin-bottom:5px;">${parts.join('')}</div>`;
    }

    function runSearch(q) {
        const resultsEl = document.getElementById('zs-results');
        const countEl   = document.getElementById('zs-count');
        if (!q) { clearSearch(); return; }

        const hubHits = findMatchingHubModules(q);
        const matchingCards = [];

        document.querySelectorAll('#config-form .panel').forEach(panel => {
            const meta = resolvePanelMeta(panel);
            panel.querySelectorAll('.card').forEach(card => {
                const text = cardText(card) + ' ' + meta.searchKey;
                if (matchQ(text, q)) {
                    matchingCards.push({ card, meta });
                }
            });
        });

        // Highlight text nodes safely without breaking HTML attributes or tags
        function highlightTextNodes(rootEl, q) {
            if (!S.highlight_results || !q) return;
            const esc = q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
            const flags = S.case_sensitive ? 'g' : 'gi';
            const re = new RegExp(esc, flags);
            const walker = document.createTreeWalker(rootEl, NodeFilter.SHOW_TEXT, {
                acceptNode(node) {
                    const p = node.parentElement;
                    if (!p) return NodeFilter.FILTER_REJECT;
                    const tag = p.tagName;
                    if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'OPTION' || tag === 'TEXTAREA' || tag === 'MARK') {
                        return NodeFilter.FILTER_REJECT;
                    }
                    return re.test(node.nodeValue || '') ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP;
                }
            });
            const nodes = [];
            while (walker.nextNode()) nodes.push(walker.currentNode);
            nodes.forEach(node => {
                const text = node.nodeValue || '';
                re.lastIndex = 0;
                const frag = document.createDocumentFragment();
                let lastIdx = 0;
                let m;
                while ((m = re.exec(text)) !== null) {
                    if (m.index > lastIdx) frag.appendChild(document.createTextNode(text.slice(lastIdx, m.index)));
                    const mark = document.createElement('mark');
                    mark.style.cssText = `background:${S.highlight_color};color:#0b0c10;border-radius:3px;padding:0 2px;`;
                    mark.textContent = m[0];
                    frag.appendChild(mark);
                    lastIdx = m.index + m[0].length;
                    if (m[0].length === 0) break;
                }
                if (lastIdx < text.length) frag.appendChild(document.createTextNode(text.slice(lastIdx)));
                if (node.parentNode) node.parentNode.replaceChild(frag, node);
            });
        }

        function safeCardCloneHTML(card, q) {
            const clone = card.cloneNode(true);
            // Strip scripts/styles and duplicate IDs/names so search previews never hijack real form inputs
            clone.querySelectorAll('script, style').forEach(el => el.remove());
            clone.removeAttribute('id');
            clone.querySelectorAll('[id]').forEach(el => el.removeAttribute('id'));
            clone.querySelectorAll('[name]').forEach(el => el.removeAttribute('name'));
            clone.querySelectorAll('[for]').forEach(el => el.removeAttribute('for'));
            highlightTextNodes(clone, q);
            return clone.outerHTML;
        }

        const idxState = window._hecosSearchIndex || { running: false, done: false, loaded: 0, total: 0 };
        const preloadEnabled = isPreloadEnabled();

        // Build results
        if (matchingCards.length === 0 && hubHits.length === 0) {
            resultsEl.style.display = 'flex';
            if (idxState.running) {
                resultsEl.innerHTML = `
                <div style="padding:16px 12px; text-align:center; color:var(--muted); font-size:13px; line-height:1.6;">
                    <div style="font-size:20px; margin-bottom:8px; color:var(--accent);"><i class="fas fa-spinner fa-spin"></i></div>
                    <div style="color:var(--text); font-weight:600; margin-bottom:4px;">Indexing panels for search... (${idxState.loaded}/${idxState.total})</div>
                    <div style="font-size:12px;">Results will update automatically as panels finish loading.</div>
                </div>`;
                countEl.innerHTML = `<span style="color:var(--accent)">Indexing ${idxState.loaded}/${idxState.total}</span>`;
            } else if (!preloadEnabled) {
                resultsEl.innerHTML = `
                <div style="padding:16px 12px; text-align:center; color:var(--muted); font-size:13px; line-height:1.6;">
                    <div style="font-size:22px; margin-bottom:8px; color:var(--accent);"><i class="fas fa-magnifying-glass"></i></div>
                    <div style="color:var(--text); font-weight:600; margin-bottom:6px;">Global Search is not active</div>
                    <div style="font-size:12px;">Only panels you've already visited are being searched.<br>
                    To search across <strong style="color:var(--accent)">all settings</strong>, enable 
                    <strong style="color:var(--accent)">Preload all panels for search</strong> 
                    in <button type="button" onclick="event.stopPropagation(); window.HecosSearch && window.HecosSearch.openSettings();" 
                        style="background:none;border:none;color:var(--accent);cursor:pointer;font-size:12px;padding:0;text-decoration:underline;"><i class="fas fa-sliders"></i> Search Settings</button>.</div>
                </div>`;
                countEl.innerHTML = `<span style="color:var(--muted)">Partial index</span>`;
            } else {
                resultsEl.innerHTML = `<div style="padding:12px;text-align:center;color:var(--muted);font-size:13px;">No results for "<strong style='color:var(--text)'>${escQ(q)}</strong>"</div>`;
                countEl.innerHTML = `<span style="color:var(--red)">No results</span>`;
            }
        } else {
            resultsEl.style.display = 'flex';
            let html = '';

            // Matching Hub panels / cards with exact Category / Panel breadcrumb
            if (hubHits.length > 0) {
                const pills = hubHits.map(h => {
                    const dup = h.isDuplicate
                        ? ` <span style="color:var(--red,#f87171);font-weight:700;">×${h.dupCount}</span>`
                        : '';
                    const tagTxt = h.pluginTag ? ` · ${escQ(h.pluginTag)}` : '';
                    return `<button type="button" onclick="window.showTab && window.showTab('${escQ(h.id)}')" ` +
                        `style="display:inline-flex;align-items:center;gap:6px;padding:5px 10px;border-radius:8px;` +
                        `background:var(--bg2,rgba(255,255,255,0.04));border:1px solid ${h.isDuplicate ? 'rgba(248,113,113,0.55)' : 'var(--border)'};` +
                        `color:var(--text);font-size:11.5px;cursor:pointer;transition:border-color .15s;" ` +
                        `title="Open ${escQ(h.catLabel)} / ${escQ(h.label)} (#${escQ(h.id)}${tagTxt})">` +
                        `<span style="color:var(--muted);">${escQ(h.catLabel || '—')}</span>` +
                        `<span style="opacity:0.45;">/</span>` +
                        `<strong>${escQ(h.label)}</strong>` +
                        `<code style="font-size:9.5px;color:var(--muted);opacity:0.85;">#${escQ(h.id)}</code>` +
                        (h.typeLabel ? `<span style="font-size:9px;padding:0 5px;border-radius:999px;border:1px solid ${h.typeColor};color:${h.typeColor};">${escQ(h.typeLabel)}</span>` : '') +
                        dup +
                        `</button>`;
                }).join('');
                html += `
                <div style="padding:10px 12px;border-radius:10px;background:rgba(var(--accent-rgb,108,140,255),0.06);border:1px solid var(--border);">
                    <div style="font-size:10px;color:var(--muted);text-transform:uppercase;letter-spacing:.06em;margin-bottom:7px;font-weight:700;">
                        <i class="fas fa-sitemap" style="color:var(--accent);margin-right:5px;"></i>Panels (${hubHits.length})
                    </div>
                    <div style="display:flex;flex-wrap:wrap;gap:6px;">${pills}</div>
                </div>`;
            }

            if (matchingCards.length > 0) {
                html += matchingCards.map(({ card, meta }) => `
                    <div style="border-left:3px solid ${meta.isDuplicate ? 'var(--red,#f87171)' : 'var(--accent,#66fcf1)'};padding-left:10px;">
                        ${renderPathBadges(meta)}
                        ${safeCardCloneHTML(card, q)}
                    </div>`
                ).join('');
            } else if (idxState.running) {
                html += `<div style="font-size:11px;color:var(--accent);padding:4px 6px;"><i class="fas fa-spinner fa-spin" style="margin-right:5px;"></i>Indexing panels inside Hub (${idxState.loaded}/${idxState.total})... matching cards will appear here.</div>`;
            } else if (!preloadEnabled) {
                html += `<div style="font-size:11px;color:var(--muted);padding:4px 6px;"><i class="fas fa-info-circle" style="margin-right:4px;"></i>Panel index is partial — visit a panel or enable <button type="button" onclick="event.stopPropagation(); window.HecosSearch && window.HecosSearch.openSettings();" style="background:none;border:none;color:var(--accent);cursor:pointer;font-size:11px;padding:0;text-decoration:underline;">Preload all panels for search</button> in Search Settings to search inside cards too.</div>`;
            }

            resultsEl.innerHTML = html;

            const partsCount = [];
            if (hubHits.length) partsCount.push(`${hubHits.length} panel${hubHits.length > 1 ? 's' : ''}`);
            if (matchingCards.length) partsCount.push(`${matchingCards.length} card${matchingCards.length > 1 ? 's' : ''}`);
            if (idxState.running) partsCount.push(`${idxState.loaded}/${idxState.total}`);
            countEl.innerHTML = `<span style="color:var(--accent,#66fcf1)">${partsCount.join(' · ')}</span>`;

            // Auto-navigate: find the panel with the most matching cards
            if (S.auto_navigate && typeof window.showTab === 'function') {
                const tabCounts = {};
                matchingCards.forEach(({ card }) => {
                    const panel = card.closest('.panel');
                    if (panel) tabCounts[panel.id] = (tabCounts[panel.id] || 0) + 1;
                });
                const bestPanelId = Object.entries(tabCounts).sort((a, b) => b[1] - a[1])[0]?.[0];
                if (bestPanelId) window.showTab(bestPanelId.replace('tab-', ''));
                else if (hubHits.length === 1) window.showTab(hubHits[0].id);
            }
        }
    }

    function escQ(str) {
        return String(str).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
    }

    function clearSearch() {
        const inp = document.getElementById('zs-input');
        const clr = document.getElementById('zs-clear');
        const res = document.getElementById('zs-results');
        const cnt = document.getElementById('zs-count');
        if (inp) inp.value = '';
        if (clr) clr.style.display = 'none';
        if (res) { res.style.display = 'none'; res.innerHTML = ''; }
        if (cnt) cnt.innerHTML = '';
        focusStyle(false);
    }

    // ── Settings Panel ────────────────────────────────────────────────────────
    function buildSettingsHTML() {
        const idx = window._hecosSearchIndex || { running: false, done: false, loaded: 0, total: 0 };
        const statusTxt = idx.running
            ? `Indexing ${idx.loaded}/${idx.total}...`
            : (idx.done ? `Indexed (${idx.total} panels)` : (S.preload_panels ? 'Ready — starts automatically' : 'Off (saves CPU/RAM)'));
        const statusColor = idx.running ? 'var(--accent)' : (idx.done ? 'var(--green,#34d399)' : 'var(--muted)');
        return `
        <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:12px;">
            <span style="font-size:13px;font-weight:600;color:var(--accent,#66fcf1);"><i class="fas fa-sliders" style="margin-right:6px;"></i>Search Settings</span>
            <span id="zs-index-status" style="font-size:10px;color:${statusColor};font-family:var(--font-mono,monospace);">${statusTxt}</span>
        </div>
        <div style="display:flex;flex-direction:column;gap:12px;">
            ${sRow('Case Sensitive',             'zs-s-case',    S.case_sensitive)}
            ${sRow('Highlight Matches',          'zs-s-hl',      S.highlight_results)}
            ${sRow('Auto-Navigate (most hits)',  'zs-s-nav',     S.auto_navigate)}
            ${sRow('Search in Input Values',     'zs-s-vals',    S.search_in_values)}
            ${sRow('Preload all panels for search <span style="font-size:9px;color:var(--muted);">(may slow old PCs)</span>', 'zs-s-preload', S.preload_panels)}
            <div style="display:flex;align-items:center;gap:8px;">
                <span style="flex:1;font-size:12px;color:var(--muted);">Highlight Color</span>
                <input type="color" id="zs-s-color" value="${S.highlight_color}" style="width:36px;height:24px;border:none;background:none;cursor:pointer;padding:0;">
            </div>
            <div style="display:flex;align-items:center;gap:8px;">
                <span style="flex:1;font-size:12px;color:var(--muted);">Debounce (ms)</span>
                <input type="number" id="zs-s-debounce" value="${S.debounce_ms}" min="50" max="2000"
                    style="width:70px;background:var(--bg3,#222);border:1px solid var(--border);color:var(--text);border-radius:6px;padding:3px 6px;font-size:11px;">
            </div>
        </div>
        <div style="display:flex;gap:8px;margin-top:14px;">
            <button type="button" onclick="window.HecosSearch.save()" style="flex:1;padding:6px;background:var(--accent,#66fcf1);color:#0b0c10;border:none;border-radius:8px;font-size:12px;font-weight:600;cursor:pointer;">Save</button>
            <button type="button" onclick="window.HecosSearch.reset()" style="flex:1;padding:6px;background:rgba(255,50,50,.15);color:#ff5555;border:1px solid rgba(255,50,50,.3);border-radius:8px;font-size:12px;cursor:pointer;">Reset</button>
        </div>
        <div style="margin-top:8px;font-size:10px;color:var(--muted);text-align:center;">Shortcut: Ctrl+F / Ctrl+K · Changes save automatically</div>
        `;
    }

    // Renders a toggle row using simple inline HTML (no reliance on .switch/.slider classes)
    function sRow(label, id, val) {
        return `
        <div style="display:flex;align-items:center;gap:8px;">
            <span style="flex:1;font-size:12px;color:var(--muted);">${label}</span>
            <label style="position:relative;display:inline-block;width:38px;height:20px;cursor:pointer;">
                <input type="checkbox" id="${id}" ${val ? 'checked' : ''} style="opacity:0;width:0;height:0;position:absolute;">
                <span id="${id}-track" style="
                    position:absolute;inset:0;border-radius:20px;transition:.2s;cursor:pointer;
                    background:${val ? 'var(--accent,#66fcf1)' : 'rgba(255,255,255,0.15)'};
                "></span>
                <span id="${id}-thumb" style="
                    position:absolute;top:3px;left:${val ? '20px' : '3px'};width:14px;height:14px;
                    border-radius:50%;background:#fff;transition:.2s;
                "></span>
            </label>
        </div>`;
    }

    // ── Public API ─────────────────────────────────────────────────────────────
    function _syncFromPanelAndPersist(closePanel) {
        const g = id => document.getElementById(id);
        const prevPreload = !!S.preload_panels;
        if (g('zs-s-case'))    S.case_sensitive    = !!g('zs-s-case').checked;
        if (g('zs-s-hl'))      S.highlight_results = !!g('zs-s-hl').checked;
        if (g('zs-s-nav'))     S.auto_navigate     = !!g('zs-s-nav').checked;
        if (g('zs-s-vals'))    S.search_in_values  = !!g('zs-s-vals').checked;
        if (g('zs-s-preload')) S.preload_panels    = !!g('zs-s-preload').checked;
        if (g('zs-s-color') && /^#[0-9a-f]{3,8}$/i.test(g('zs-s-color').value)) {
            S.highlight_color = g('zs-s-color').value;
        }
        if (g('zs-s-debounce')) {
            const dbMs = parseInt(g('zs-s-debounce').value, 10);
            S.debounce_ms = Number.isFinite(dbMs) ? Math.min(2000, Math.max(50, dbMs)) : DEFAULTS.debounce_ms;
        }
        saveSettings();

        // Immediately start hydration when user enables preload (no reload required!)
        if (S.preload_panels && (!prevPreload || !(window._hecosSearchIndex && window._hecosSearchIndex.done))) {
            if (typeof window._startProgressiveHydration === 'function') {
                window._startProgressiveHydration(0);
            }
        }

        if (closePanel) {
            const p = g('zs-settings-panel');
            if (p) p.style.display = 'none';
        }
        const q = g('zs-input')?.value.trim();
        if (q) runSearch(q);
    }

    window.HecosSearch = {
        save: function() {
            _syncFromPanelAndPersist(true);
            if (typeof window.showToast === 'function') {
                window.showToast('Search settings saved.', 'success');
            }
        },
        reset: function() {
            S = Object.assign({}, DEFAULTS);
            saveSettings();
            const p = document.getElementById('zs-settings-panel');
            if (p) p.innerHTML = buildSettingsHTML();
            const q = document.getElementById('zs-input')?.value.trim();
            if (q) runSearch(q);
        },
        openSettings: function() {
            const p = document.getElementById('zs-settings-panel');
            if (!p) return;
            p.innerHTML = buildSettingsHTML();
            p.style.display = 'block';
        },
        onIndexProgress: function(idx) {
            const stEl = document.getElementById('zs-index-status');
            if (stEl) {
                stEl.textContent = idx.running
                    ? `Indexing ${idx.loaded}/${idx.total}...`
                    : (idx.done ? `Indexed (${idx.total} panels)` : (S.preload_panels ? 'Ready — starts automatically' : 'Off (saves CPU/RAM)'));
                stEl.style.color = idx.running ? 'var(--accent)' : (idx.done ? 'var(--green,#34d399)' : 'var(--muted)');
            }
            const q = document.getElementById('zs-input')?.value.trim();
            if (q) {
                clearTimeout(_refreshTimer);
                _refreshTimer = setTimeout(() => runSearch(q), 250);
            }
        },
        clear: clearSearch,
        run: query => { const i = document.getElementById('zs-input'); if (i) { i.value = query; focusStyle(true); } runSearch(query); }
    };

    // Reactive toggle knobs + instant auto-save so settings persist even without clicking Save
    document.addEventListener('change', e => {
        const id = e.target?.id;
        if (!id || !id.startsWith('zs-s-')) return;
        if (e.target.type === 'checkbox') {
            const val = e.target.checked;
            const track = document.getElementById(id + '-track');
            const thumb = document.getElementById(id + '-thumb');
            if (track) track.style.background = val ? 'var(--accent,#66fcf1)' : 'rgba(255,255,255,0.15)';
            if (thumb) thumb.style.left = val ? '20px' : '3px';
        }
        _syncFromPanelAndPersist(false);
    });

    // ── Boot ──────────────────────────────────────────────────────────────────
    function safeBootInject() {
        inject();
        setTimeout(inject, 100);
        setTimeout(inject, 500);
        syncSettingsFromServer();
    }
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', safeBootInject);
    } else {
        safeBootInject();
    }
})();
