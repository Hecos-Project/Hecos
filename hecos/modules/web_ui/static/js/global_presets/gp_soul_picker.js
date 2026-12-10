/* ⚡ PRESET MANAGER: gp_soul_picker.js — Global Preset Searchable Picker, Stats & Hover Card */

function _sfFormatPresetDate(rawIso, mode = 'date') {
    const clean = String(rawIso || '').trim();
    if (!clean) return mode === 'last_short' ? 'Never' : '—';
    const norm = clean.includes('T') ? clean : clean.replace(' ', 'T');
    const dt = new Date(norm);
    if (Number.isNaN(dt.getTime())) {
        return mode === 'full' ? clean.replace('T', ' ').slice(0, 16) : clean.slice(0, 10);
    }
    const pad = (n) => String(n).padStart(2, '0');
    const yyyy = dt.getFullYear();
    const yy = String(yyyy).slice(-2);
    const mm = pad(dt.getMonth() + 1);
    const dd = pad(dt.getDate());
    const hh = pad(dt.getHours());
    const min = pad(dt.getMinutes());
    if (mode === 'full') return `${yyyy}-${mm}-${dd} ${hh}:${min}`;
    if (mode === 'last_short') return `${dd}/${mm} ${hh}:${min}`;
    return `${dd}/${mm}/${yy}`;
}

function _sfGetSoulStats(s) {
    const createdAt = s?.meta?.created_at || '';
    const chatCount = Math.max(0, Number(s?.usage?.chat_count ?? s?.meta?.chat_count ?? 0) || 0);
    const messageCount = Math.max(0, Number(s?.usage?.message_count ?? s?.usage?.use_count ?? s?.meta?.use_count ?? 0) || 0);
    const lastUsedAt = s?.usage?.last_used_at || s?.meta?.last_used_at || '';
    const hasUsage = chatCount > 0 || messageCount > 0;
    const chatWord = chatCount === 1 ? 'chat' : 'chats';
    const msgWord = messageCount === 1 ? 'message' : 'messages';
    return {
        createdAt,
        createdCompact: _sfFormatPresetDate(createdAt, 'date'),
        createdFull: createdAt ? _sfFormatPresetDate(createdAt, 'full') : 'Unknown',
        chatCount,
        messageCount,
        useCount: messageCount,
        hasUsage,
        usageCompactHtml: `<i class="far fa-comment"></i> ${chatCount} · <i class="far fa-paper-plane"></i> ${messageCount}`,
        usageTooltip: `${chatCount} ${chatWord} · ${messageCount} ${msgWord}`,
        lastUsedAt,
        lastCompact: (hasUsage && lastUsedAt) ? _sfFormatPresetDate(lastUsedAt, 'last_short') : 'Never',
        lastFull: (hasUsage && lastUsedAt) ? _sfFormatPresetDate(lastUsedAt, 'full') : 'Never used',
    };
}

function _sfBuildPresetRichTip(s, st, isGlobalDef) {
    const sid = s?.meta?.id || '';
    const name = s?.meta?.name || sid;
    const metaRows = [];
    if (s?.model?.model_name) {
        metaRows.push({ icon: 'fas fa-microchip', label: 'Model', value: s.model.model_name });
    }
    if (s?.model?.backend_type || s?.model?.model_name) {
        const bMeta = window._sfResolveBackendMeta(s?.model?.backend_type, s?.model?.model_name, s?.model);
        metaRows.push({ icon: bMeta.iconClass, label: 'Backend', value: bMeta.label });
    }
    if (s?.persona?.soul_file) {
        metaRows.push({ icon: 'fas fa-masks-theater', label: 'Soul', value: String(s.persona.soul_file).replace(/\.yaml$/i, '') });
    }
    if (s?.voice?.tts_engine) {
        metaRows.push({ icon: 'fas fa-microphone-lines', label: 'Voice', value: s.voice.tts_engine });
    }
    metaRows.push({ icon: 'far fa-calendar', label: 'Created', value: st.createdFull });
    metaRows.push({ icon: 'far fa-comment', label: 'Usage', value: st.usageTooltip });
    metaRows.push({ icon: 'far fa-clock', label: 'Last used', value: st.lastFull });
    return {
        title: name,
        iconHtml: '<i class="fas fa-bolt"></i>',
        badge: isGlobalDef ? 'Default' : (sid || 'Preset'),
        body: s?.meta?.description || '',
        metaRows
    };
}

window.sfUpdateSoulHoverCard = function(s) {
    const card = document.getElementById('sf-soul-hover-card');
    if (!card) return;
    if (!s) {
        card.style.display = 'block';
        card.innerHTML = `
            <div class="sf-mhc-title">
                <span class="sf-mhc-title-main"><i class="fas fa-sliders sf-gp-icon-muted"></i><span>Base Configuration (No Preset)</span></span>
                <span class="sf-mhc-subtag">System Fallback</span>
            </div>
            <div class="sf-mhc-specs">Uses Hecos system defaults without applying a Global Preset overlay.</div>
        `;
        return;
    }

    const esc = window._sfEscHtml;
    const st = _sfGetSoulStats(s);
    const sid = s.meta?.id || '';
    const isGlobalDef = sid && window.sfState?.globalDefaultSoulId === sid;
    const badgeBits = [];
    if (s.model?.model_name) badgeBits.push(`<span class="sf-mib-pill"><i class="fas fa-microchip"></i> ${esc(s.model.model_name)}</span>`);
    if (s.persona?.soul_file) badgeBits.push(`<span class="sf-mib-pill"><i class="fas fa-masks-theater"></i> ${esc(String(s.persona.soul_file).replace(/\.yaml$/i, ''))}</span>`);
    if (s.voice?.tts_engine) badgeBits.push(`<span class="sf-mib-pill"><i class="fas fa-microphone-lines"></i> ${esc(s.voice.tts_engine)}</span>`);
    if (s.inference?.preset_name) badgeBits.push(`<span class="sf-mib-pill"><i class="fas fa-gauge-high"></i> ${esc(s.inference.preset_name)}</span>`);

    const rightTagHtml = isGlobalDef
        ? '<span class="sf-gp-default-tag"><i class="fas fa-star"></i> Global Default</span>'
        : `<span class="sf-mhc-subtag">${esc(sid)}</span>`;
    const descHtml = s.meta?.description
        ? `<div class="sf-mhc-specs" style="margin-top:4px;margin-bottom:0;color:var(--text);opacity:0.85;">${esc(s.meta.description)}</div>`
        : '';

    card.innerHTML = `
        <div class="sf-mhc-title">
            <span class="sf-mhc-title-main"><i class="fas fa-bolt sf-gp-icon"></i><span>${esc(s.meta?.name || sid)}</span></span>
            ${rightTagHtml}
        </div>
        <div class="sf-mhc-specs">Created: ${esc(st.createdFull)} · Chats: ${st.chatCount} · Messages: ${st.messageCount} · Last used: ${esc(st.lastFull)}</div>
        ${badgeBits.length ? `<div class="sf-mhc-caps">${badgeBits.join('')}</div>` : ''}
        ${descHtml}
    `;
    card.style.display = 'block';
};

window.sfRenderSoulPickerList = function(filterText = '') {
    const listEl = document.getElementById('sf-soul-picker-list');
    if (!listEl) return;

    const esc = window._sfEscHtml;
    const souls = window.sfState.sortedSouls || window.sfState.souls || [];
    const curVal = document.getElementById('sf-active-soul-select')?.value || '';
    const q = (filterText || '').trim().toLowerCase();

    const visible = q
        ? souls.filter(s => {
            const m = s.meta || {};
            const hay = [
                m.name, m.id, m.description,
                Array.isArray(m.tags) ? m.tags.join(' ') : '',
                s.persona?.soul_file,
                s.model?.model_name,
            ].filter(Boolean).join(' ').toLowerCase();
            return hay.includes(q);
        })
        : souls;

    const totalSouls = souls.length;
    const totalWord = totalSouls === 1 ? 'preset' : 'presets';
    const searchCountEl = document.getElementById('sf-soul-search-count');
    if (searchCountEl) {
        searchCountEl.textContent = q ? `${visible.length} / ${totalSouls}` : `${totalSouls} ${totalWord}`;
        searchCountEl.title = q
            ? `Showing ${visible.length} of ${totalSouls} Global Presets`
            : `Total saved Global Presets: ${totalSouls}`;
    }
    const totalBadge = document.getElementById('sf-preset-total-badge');
    if (totalBadge) {
        totalBadge.textContent = `${totalSouls} ${totalWord}`;
        totalBadge.title = `Total saved Global Presets: ${totalSouls}`;
    }

    listEl.innerHTML = '';

    // Always include Base Configuration option when not filtered out or matching "base" / "default"
    if (!q || 'base configuration default no preset'.includes(q)) {
        const baseItem = document.createElement('div');
        baseItem.className = 'sf-mp-item' + (curVal === '' ? ' selected' : '');
        baseItem.setAttribute('role', 'option');
        baseItem.setAttribute('aria-selected', curVal === '' ? 'true' : 'false');
        baseItem.dataset.soulId = '';
        baseItem._sfSoulObj = null;
        baseItem.innerHTML = `
            <div class="sf-mp-item-left">
                <i class="fas fa-sliders sf-gp-icon-muted"></i>
                <span class="sf-mp-item-name">-- Base Configuration (No Preset) --</span>
            </div>
            <div class="sf-mp-item-right">
                <span class="sf-mp-spec-tag sf-sp-stat-pill">System fallback</span>
            </div>
        `;
        baseItem.addEventListener('mouseenter', () => {
            listEl.querySelectorAll('.sf-mp-item.sf-mp-hovered').forEach(el => el.classList.remove('sf-mp-hovered'));
            baseItem.classList.add('sf-mp-hovered');
            window.sfUpdateSoulHoverCard(null);
        });
        baseItem.addEventListener('click', (e) => {
            e.stopPropagation();
            const sel = document.getElementById('sf-active-soul-select');
            if (sel) sel.value = '';
            window.sfCloseSoulPicker();
            if (window.sfSyncSoulPickerUI) window.sfSyncSoulPickerUI();
            if (window.sfSelectSessionSoul) window.sfSelectSessionSoul('');
            document.getElementById('sf-soul-picker-btn')?.focus({ preventScroll: true });
        });
        listEl.appendChild(baseItem);
    }

    if (!visible.length && q) {
        const emptyEl = document.createElement('div');
        emptyEl.style.cssText = 'padding:10px; font-size:11.5px; color:var(--text-muted); text-align:center;';
        emptyEl.textContent = 'No presets match filter';
        listEl.appendChild(emptyEl);
        window.sfUpdateSoulHoverCard(null);
        return;
    }

    visible.forEach(s => {
        const sid = s.meta?.id || '';
        const st = _sfGetSoulStats(s);
        const isGlobalDef = sid && window.sfState?.globalDefaultSoulId === sid;
        const name = s.meta?.name || sid;

        const item = document.createElement('div');
        item.className = 'sf-mp-item' + (sid === curVal ? ' selected' : '');
        item.setAttribute('role', 'option');
        item.setAttribute('aria-selected', sid === curVal ? 'true' : 'false');
        item.dataset.soulId = sid;
        item._sfSoulObj = s;
        if (window.HecosTooltip && typeof window.HecosTooltip.setRichTip === 'function') {
            window.HecosTooltip.setRichTip(item, _sfBuildPresetRichTip(s, st, isGlobalDef));
        }

        item.innerHTML = `
            <div class="sf-mp-item-left">
                <i class="fas fa-bolt sf-gp-icon"></i>
                <span class="sf-mp-item-name">${esc(name)}${isGlobalDef ? ' <i class="fas fa-star sf-gp-star" title="Global Default"></i>' : ''}</span>
            </div>
            <div class="sf-mp-item-right">
                <span class="sf-mp-spec-tag sf-sp-stat-pill" title="Created: ${esc(st.createdFull)}"><i class="far fa-calendar"></i> ${esc(st.createdCompact)}</span>
                <span class="sf-mp-spec-tag sf-sp-stat-pill${st.hasUsage ? ' uses-hot' : ''}" title="Used in ${esc(st.usageTooltip)}">${st.usageCompactHtml}</span>
                <span class="sf-mp-spec-tag sf-sp-stat-pill" title="Last used: ${esc(st.lastFull)}"><i class="far fa-clock"></i> ${esc(st.lastCompact)}</span>
            </div>
        `;

        item.addEventListener('mouseenter', () => {
            listEl.querySelectorAll('.sf-mp-item.sf-mp-hovered').forEach(el => el.classList.remove('sf-mp-hovered'));
            item.classList.add('sf-mp-hovered');
            window.sfUpdateSoulHoverCard(s);
        });

        item.addEventListener('click', (e) => {
            e.stopPropagation();
            const sel = document.getElementById('sf-active-soul-select');
            if (sel) sel.value = sid;
            window.sfCloseSoulPicker();
            if (window.sfSyncSoulPickerUI) window.sfSyncSoulPickerUI();
            if (window.sfSelectSessionSoul) window.sfSelectSessionSoul(sid);
            document.getElementById('sf-soul-picker-btn')?.focus({ preventScroll: true });
        });

        listEl.appendChild(item);
    });

    const initialItem = listEl.querySelector('.sf-mp-item.selected') || listEl.querySelector('.sf-mp-item');
    if (initialItem) {
        initialItem.classList.add('sf-mp-hovered');
        if (typeof initialItem.scrollIntoView === 'function') {
            initialItem.scrollIntoView({ block: 'nearest' });
        }
        window.sfUpdateSoulHoverCard(initialItem._sfSoulObj || null);
    } else {
        window.sfUpdateSoulHoverCard(null);
    }
};

window.sfFilterSoulPicker = function(val) {
    window.sfRenderSoulPickerList(val);
};

window.sfToggleSoulPicker = function(force) {
    const menu = document.getElementById('sf-soul-picker-menu');
    const btn = document.getElementById('sf-soul-picker-btn');
    if (!menu || !btn) return;
    const isOpen = menu.style.display !== 'none';
    const open = force !== undefined ? force : !isOpen;
    if (open) {
        if (window.sfCloseModelPicker) window.sfCloseModelPicker();
        const searchEl = document.getElementById('sf-soul-search');
        if (searchEl) searchEl.value = '';
        window.sfRenderSoulPickerList('');
        menu.style.display = 'block';
        btn.setAttribute('aria-expanded', 'true');
        if (searchEl) setTimeout(() => searchEl.focus(), 20);
    } else {
        menu.style.display = 'none';
        btn.setAttribute('aria-expanded', 'false');
    }
};

window.sfCloseSoulPicker = function() {
    window.sfToggleSoulPicker(false);
};

window.sfSyncSoulPickerUI = function() {
    const esc = window._sfEscHtml;
    const sel = document.getElementById('sf-active-soul-select');
    const labelEl = document.getElementById('sf-soul-picker-label');
    const metaEl = document.getElementById('sf-soul-picker-meta');
    const souls = window.sfState.souls || [];
    const totalSouls = souls.length;
    const totalWord = totalSouls === 1 ? 'preset' : 'presets';
    const totalBadge = document.getElementById('sf-preset-total-badge');
    if (totalBadge) {
        totalBadge.textContent = `${totalSouls} ${totalWord}`;
        totalBadge.title = `Total saved Global Presets: ${totalSouls}`;
    }
    const searchCountEl = document.getElementById('sf-soul-search-count');
    if (searchCountEl) {
        searchCountEl.textContent = `${totalSouls} ${totalWord}`;
        searchCountEl.title = `Total saved Global Presets: ${totalSouls}`;
    }
    if (!sel || !labelEl) return;

    const val = sel.value || '';
    if (!val) {
        labelEl.innerHTML = '<i class="fas fa-sliders sf-gp-icon-muted"></i><span>-- Base Configuration (No Preset) --</span>';
        if (window.HecosTooltip && typeof window.HecosTooltip.setRichTip === 'function') {
            window.HecosTooltip.setRichTip(labelEl, null);
        }
        labelEl.title = 'System Base Configuration (No Preset)';
        if (metaEl) metaEl.innerHTML = '';
        return;
    }

    const s = souls.find(item => item.meta?.id === val);
    if (s) {
        const st = _sfGetSoulStats(s);
        const name = s.meta?.name || val;
        const isGlobalDef = val && window.sfState?.globalDefaultSoulId === val;
        labelEl.innerHTML = `<i class="fas fa-bolt sf-gp-icon"></i><span>${esc(name)}</span>`;
        if (window.HecosTooltip && typeof window.HecosTooltip.setRichTip === 'function') {
            window.HecosTooltip.setRichTip(labelEl, _sfBuildPresetRichTip(s, st, isGlobalDef));
        }
        if (metaEl) {
            metaEl.innerHTML =
                `<span class="sf-mp-spec-tag sf-sp-stat-pill" title="Created: ${esc(st.createdFull)}"><i class="far fa-calendar"></i> ${esc(st.createdCompact)}</span>` +
                `<span class="sf-mp-spec-tag sf-sp-stat-pill${st.hasUsage ? ' uses-hot' : ''}" title="Used in ${esc(st.usageTooltip)}">${st.usageCompactHtml}</span>`;
        }
    } else {
        const optTxt = sel.options[sel.selectedIndex]?.textContent || val;
        labelEl.textContent = optTxt;
        if (window.HecosTooltip && typeof window.HecosTooltip.setRichTip === 'function') {
            window.HecosTooltip.setRichTip(labelEl, null);
        }
        labelEl.title = optTxt;
        if (metaEl) metaEl.innerHTML = '';
    }
};
