/* ⚡ PRESET MANAGER: gp_tools_selector.js — Granular Tool Selector, Token Telemetry & Tree UI */

window.sfOnToolsToggle = function(isChecked) {
    const scopePanel = document.getElementById('sf-tools-scope-panel');
    if (scopePanel) scopePanel.classList.toggle('sf-tools-disabled', !isChecked);
    const isCustom = (window.sfState?.toolSelectionMode === 'custom');
    const slashOn = document.getElementById('sf-payload-slash')?.checked !== false;
    if (window.updateToolModeBadge) {
        window.updateToolModeBadge(isChecked ? (isCustom ? 'custom' : 'native') : (slashOn ? 'direct' : 'off'));
    }
    if (window.Presenter && typeof window.Presenter.notify === 'function') {
        if (isChecked) {
            window.Presenter.notify({
                type: 'action_confirm',
                title: 'Payload Control',
                text: isCustom
                    ? 'Granular Tool Selection: Only selected modules/tools are exposed to the LLM in this chat/preset.'
                    : 'Native Tool Calling Mode: Function schemas loaded into model payload.',
                duration: 4000
            });
        } else {
            window.Presenter.notify({
                type: 'action_confirm',
                title: 'Payload Control',
                text: slashOn
                    ? 'Direct Slash Mode: JSON tool schemas stripped for maximum speed. Lightweight /slash catalog stays active.'
                    : 'Pure Chat Mode: Both JSON tools and direct /slash commands are disabled.',
                duration: 4000
            });
        }
    }
};

window.sfOnSlashToggle = function(isChecked) {
    const toolsOn = document.getElementById('sf-payload-tools')?.checked !== false;
    if (window.Presenter && typeof window.Presenter.notify === 'function') {
        window.Presenter.notify({
            type: 'action_confirm',
            title: 'Direct Slash Commands',
            text: isChecked
                ? (toolsOn
                    ? 'Direct /slash command hints enabled alongside JSON tools.'
                    : 'Slash-Only Mode: Lightweight /slash catalog sent without heavy JSON schemas.')
                : (toolsOn
                    ? 'Direct /slash commands disabled (native JSON tools remain active).'
                    : 'Pure Chat Mode: Both JSON tools and direct /slash commands disabled.'),
            duration: 3500
        });
    }
};

window.sfExpandedToolModules = window.sfExpandedToolModules || new Set();

function _sfGetExpandedToolState() {
    const catalog = window.sfState?.toolsCatalog;
    const raw = Array.isArray(window.sfState?.selectedTools) ? window.sfState.selectedTools : [];
    const checkedNames = new Set();
    const knownTags = new Set((catalog?.modules || []).map(m => m.tag));
    const knownTools = new Set();
    const wildcardTags = new Set();
    const explicitNames = new Set();

    for (const mod of (catalog?.modules || [])) {
        for (const t of (mod.tools || [])) knownTools.add(t.name);
    }

    for (const item of raw) {
        const s = String(item || '').trim();
        if (!s) continue;
        if (s.endsWith('__*')) wildcardTags.add(s.slice(0, -3));
        else explicitNames.add(s);
    }

    const orphanSelectors = [];
    for (const tag of wildcardTags) {
        if (!knownTags.has(tag)) orphanSelectors.push(`${tag}__*`);
    }
    for (const name of explicitNames) {
        if (!knownTools.has(name)) orphanSelectors.push(name);
    }

    for (const mod of (catalog?.modules || [])) {
        const modWild = wildcardTags.has(mod.tag);
        for (const t of (mod.tools || [])) {
            if (modWild || explicitNames.has(t.name)) {
                checkedNames.add(t.name);
            }
        }
    }
    return { checkedNames, orphanSelectors };
}

function _sfCompressSelectedTools(checkedNames, orphanSelectors = []) {
    const catalog = window.sfState?.toolsCatalog;
    if (!catalog || !Array.isArray(catalog.modules)) {
        return Array.from(checkedNames);
    }
    const out = [];
    for (const mod of catalog.modules) {
        const tools = mod.tools || [];
        if (!tools.length) continue;
        const checkedInMod = tools.filter(t => checkedNames.has(t.name));
        if (checkedInMod.length === tools.length) {
            out.push(`${mod.tag}__*`);
        } else {
            for (const t of checkedInMod) out.push(t.name);
        }
    }
    // Preserve non-present selectors only if user didn't wipe everything with "None"
    if (orphanSelectors.length && out.length > 0) {
        for (const o of orphanSelectors) {
            if (!out.includes(o)) out.push(o);
        }
    }
    return out;
}

window.sfComputeToolsTelemetry = function() {
    const catalog = window.sfState?.toolsCatalog;
    const modules = catalog?.modules || [];
    const totalCount = catalog?.total_tools || 0;
    const totalTokens = catalog?.total_est_tokens || 0;
    const eagerTokens = modules
        .filter(m => !m.is_lazy || m.loaded_in_ram)
        .reduce((acc, m) => acc + (m.est_tokens || 0), 0);

    const { checkedNames, orphanSelectors } = _sfGetExpandedToolState();
    let selectedCount = 0;
    let selectedChars = 0;
    for (const mod of modules) {
        for (const t of (mod.tools || [])) {
            if (checkedNames.has(t.name)) {
                selectedCount++;
                selectedChars += (t.chars || 0);
            }
        }
    }
    const selectedTokens = selectedChars ? Math.max(1, Math.round(selectedChars / 4)) : 0;
    return { totalCount, totalTokens, eagerTokens, selectedCount, selectedTokens, orphanSelectors };
};

window.sfUpdateToolsLiveStats = function() {
    const statsEl = document.getElementById('sf-tools-live-stats');
    const orphanEl = document.getElementById('sf-tools-orphan-note');
    const t = window.sfComputeToolsTelemetry();
    const fmtTok = (n) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : `${n}`);
    if (statsEl) {
        statsEl.textContent = `${t.selectedCount} / ${t.totalCount} tools · ~${fmtTok(t.selectedTokens)} tok`;
    }
    if (orphanEl) {
        if (t.orphanSelectors.length > 0) {
            orphanEl.style.display = 'block';
            orphanEl.textContent = `Preset notice: ${t.orphanSelectors.length} selector(s) reference inactive or uninstalled modules (${t.orphanSelectors.slice(0, 3).join(', ')}) and will be safely ignored.`;
        } else {
            orphanEl.style.display = 'none';
            orphanEl.textContent = '';
        }
    }
};

window.sfRenderToolsTree = function() {
    const container = document.getElementById('sf-tools-tree');
    if (!container) return;

    const catalog = window.sfState?.toolsCatalog;
    if (!catalog || !Array.isArray(catalog.modules)) {
        container.innerHTML = '<div class="sf-tools-loading">Tools catalog not loaded yet. Click refresh.</div>';
        return;
    }

    const esc = window._sfEscHtml;
    const q = (document.getElementById('sf-tools-search')?.value || '').trim().toLowerCase();
    const { checkedNames } = _sfGetExpandedToolState();
    const htmlParts = [];

    for (const mod of catalog.modules) {
        const modTagLower = (mod.tag || '').toLowerCase();
        const modNameLower = (mod.name || '').toLowerCase();
        const modMatches = q && (modTagLower.includes(q) || modNameLower.includes(q));
        const allTools = mod.tools || [];
        const visibleTools = (!q || modMatches)
            ? allTools
            : allTools.filter(t =>
                (t.name || '').toLowerCase().includes(q) ||
                (t.method || '').toLowerCase().includes(q) ||
                (t.description || '').toLowerCase().includes(q)
            );

        if (q && visibleTools.length === 0) continue;

        const checkedCount = allTools.filter(t => checkedNames.has(t.name)).length;
        const allChecked = allTools.length > 0 && checkedCount === allTools.length;
        const isPartial = checkedCount > 0 && checkedCount < allTools.length;
        const isExpanded = Boolean(q) || window.sfExpandedToolModules.has(mod.tag);

        let badgeClass = 'ram';
        let badgeLabel = 'Core RAM';
        if (mod.source === 'builtin') {
            badgeClass = 'builtin';
            badgeLabel = 'Built-in';
        } else if (mod.is_lazy && !mod.loaded_in_ram) {
            badgeClass = 'lazy';
            badgeLabel = 'HPM Lazy';
        } else if (mod.source === 'hpm') {
            badgeClass = 'ram';
            badgeLabel = 'HPM RAM';
        }

        const modEsc = esc(mod.tag);
        htmlParts.push(`
            <div class="sf-tool-mod" data-tag="${modEsc}">
                <div class="sf-tool-mod-header" onclick="window.sfToggleToolModuleExpand('${modEsc}', event)">
                    <span class="sf-tool-mod-caret">${isExpanded ? '▾' : '▸'}</span>
                    <input type="checkbox"
                           class="sf-tool-mod-cb"
                           data-tag="${modEsc}"
                           data-indeterminate="${isPartial ? '1' : '0'}"
                           ${allChecked ? 'checked' : ''}
                           onclick="event.stopPropagation(); window.sfOnModuleToolToggle('${modEsc}', this.checked)">
                    <span class="sf-tool-mod-title">${esc(mod.name)}</span>
                    <span class="sf-tool-mod-tag">[${modEsc}]</span>
                    <span class="sf-tool-mod-badge ${badgeClass}">${badgeLabel}</span>
                    <span class="sf-tool-mod-meta">${checkedCount}/${allTools.length} · ~${mod.est_tokens || 0} tok</span>
                </div>
                <div class="sf-tool-mod-list" style="display: ${isExpanded ? 'flex' : 'none'};">
                    ${visibleTools.map(t => `
                        <label class="sf-tool-item">
                            <input type="checkbox"
                                   class="sf-tool-item-cb"
                                   data-tag="${modEsc}"
                                   data-tool="${esc(t.name)}"
                                   ${checkedNames.has(t.name) ? 'checked' : ''}
                                   onchange="window.sfOnSingleToolToggle('${esc(t.name)}', this.checked)">
                            <span class="sf-tool-item-main">
                                <span class="sf-tool-item-name">${esc(t.method || t.name)}</span>
                                <span class="sf-tool-item-desc" title="${esc(t.description)}">${esc(t.description)}</span>
                            </span>
                            <span class="sf-tool-item-tok">~${t.est_tokens || 1}t</span>
                        </label>
                    `).join('')}
                </div>
            </div>
        `);
    }

    container.innerHTML = htmlParts.length
        ? htmlParts.join('')
        : '<div class="sf-tools-empty">No modules or tools match your filter.</div>';

    container.querySelectorAll('.sf-tool-mod-cb[data-indeterminate="1"]').forEach(cb => {
        cb.indeterminate = true;
    });

    window.sfUpdateToolsLiveStats();
};

window.sfSyncToolsSelectorUI = function() {
    const mode = (window.sfState?.toolSelectionMode === 'custom') ? 'custom' : 'all';
    const btnAll = document.getElementById('sf-tools-mode-all');
    const btnCustom = document.getElementById('sf-tools-mode-custom');
    const customBody = document.getElementById('sf-tools-custom-body');

    if (btnAll) btnAll.classList.toggle('active', mode === 'all');
    if (btnCustom) btnCustom.classList.toggle('active', mode === 'custom');
    if (customBody) customBody.style.display = (mode === 'custom') ? 'block' : 'none';

    if (mode === 'custom') {
        if (!window.sfState.toolsCatalog && window.sfRefreshToolsCatalog) {
            window.sfRefreshToolsCatalog(false);
        } else {
            window.sfRenderToolsTree();
        }
    }
};

window.sfSetToolSelectionMode = function(mode) {
    window.sfState.toolSelectionMode = (mode === 'custom') ? 'custom' : 'all';
    window.sfSyncToolsSelectorUI();
    window.sfRefreshUIVisibilityAndSummaries();
    window.sfDirty();
};

window.sfFilterToolsTree = function() {
    window.sfRenderToolsTree();
};

window.sfToggleToolModuleExpand = function(tag, ev) {
    if (ev && ev.target && ev.target.tagName === 'INPUT') return;
    if (window.sfExpandedToolModules.has(tag)) window.sfExpandedToolModules.delete(tag);
    else window.sfExpandedToolModules.add(tag);
    window.sfRenderToolsTree();
};

window.sfOnModuleToolToggle = function(tag, checked) {
    const mod = (window.sfState?.toolsCatalog?.modules || []).find(m => m.tag === tag);
    if (!mod) return;
    const { checkedNames, orphanSelectors } = _sfGetExpandedToolState();
    for (const t of (mod.tools || [])) {
        if (checked) checkedNames.add(t.name);
        else checkedNames.delete(t.name);
    }
    window.sfState.selectedTools = _sfCompressSelectedTools(checkedNames, orphanSelectors);
    window.sfRenderToolsTree();
    window.sfRefreshUIVisibilityAndSummaries();
    window.sfDirty();
};

window.sfOnSingleToolToggle = function(toolName, checked) {
    const { checkedNames, orphanSelectors } = _sfGetExpandedToolState();
    if (checked) checkedNames.add(toolName);
    else checkedNames.delete(toolName);
    window.sfState.selectedTools = _sfCompressSelectedTools(checkedNames, orphanSelectors);
    window.sfRenderToolsTree();
    window.sfRefreshUIVisibilityAndSummaries();
    window.sfDirty();
};

window.sfSelectAllTools = function(selectAll) {
    if (!selectAll) {
        window.sfState.selectedTools = [];
    } else {
        const mods = window.sfState?.toolsCatalog?.modules || [];
        window.sfState.selectedTools = mods.map(m => `${m.tag}__*`);
    }
    window.sfRenderToolsTree();
    window.sfRefreshUIVisibilityAndSummaries();
    window.sfDirty();
};

window.sfRefreshToolsCatalog = async function(manualClick = false) {
    const btn = document.getElementById('sf-tools-refresh-btn');
    if (btn && manualClick) btn.classList.add('fa-spin');
    try {
        const res = await fetch('/api/tools/catalog', { cache: 'no-store' });
        const data = await res.json();
        if (data && data.ok) {
            window.sfState.toolsCatalog = data;
            if (window.sfState.toolSelectionMode === 'custom') {
                window.sfRenderToolsTree();
            }
            window.sfRefreshUIVisibilityAndSummaries();
        }
    } catch (e) {
        console.warn('sfRefreshToolsCatalog error:', e);
    } finally {
        if (btn && manualClick) btn.classList.remove('fa-spin');
    }
};
