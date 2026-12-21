/* ⚡ PRESET MANAGER: gp_model_picker.js — Model Searchable Picker, Metadata Pills & Hover Card */

window._SF_CAP_META = {
    thinking: {
        iconClass: 'fas fa-brain',
        iconHtml: '<i class="fas fa-brain"></i>',
        label: 'Thinking',
        title: 'Thinking / Reasoning',
        desc: 'Supports internal <think> reasoning chains (controllable via Enable Thinking toggle).'
    },
    tools: {
        iconClass: 'fas fa-wrench',
        iconHtml: '<i class="fas fa-wrench"></i>',
        label: 'Tools',
        title: 'Tools / Function Calling',
        desc: 'Supports structured tool calling, web search, memory & Hecos module actions.'
    },
    vision: {
        iconClass: 'fas fa-eye',
        iconHtml: '<i class="fas fa-eye"></i>',
        label: 'Vision',
        title: 'Vision / Multimodal',
        desc: 'Includes vision projector / multimodal weights for analyzing images and screenshots.'
    }
};

function _sfFormatSizeBytes(bytes) {
    if (!bytes || bytes <= 0) return '';
    if (bytes >= 1024 * 1024 * 1024) {
        return (bytes / (1024 * 1024 * 1024)).toFixed(1) + ' GB';
    }
    return Math.round(bytes / (1024 * 1024)) + ' MB';
}

window._sfFindSelectedModel = function(modelId) {
    const all = window.sfState?.allModels || [];
    if (!modelId) return null;
    const bType = document.getElementById('sf-backend-select')?.value;
    return (
        all.find(m => m.id === modelId && (!bType || (bType === 'cloud' ? m.type === 'cloud' : m.provider === bType))) ||
        all.find(m => m.id === modelId) ||
        null
    );
};

window._sfResolveBackendMeta = function(backendType, modelName, modelObj) {
    const matched = (modelName && modelName !== 'System Default') ? window._sfFindSelectedModel(modelName) : null;
    const effType = modelObj?.type || backendType || matched?.type || '';
    const effMode = modelObj?.backend_mode || (matched?.type === 'cloud' || matched?.type === 'local' ? matched.type : '');
    const effProv = modelObj?.provider || matched?.provider || '';
    if (window.HecosTooltip && typeof window.HecosTooltip.formatBackendMeta === 'function') {
        return window.HecosTooltip.formatBackendMeta(effType, modelName, effMode, effProv);
    }
    return {
        label: effType || 'Unknown',
        iconClass: effType === 'cloud' ? 'fas fa-cloud' : 'fas fa-desktop',
    };
};

window._sfBuildModelDisplay = function(m) {
    const esc = window._sfEscHtml;
    const capMetaMap = window._SF_CAP_META;
    const providerIconClass = (m.type === 'cloud') ? 'fas fa-cloud' : (m.type === 'local' ? 'fas fa-desktop' : 'fas fa-microchip');
    const providerIconHtml = `<i class="${providerIconClass} sf-mp-prov-icon"></i>`;
    const specParts = [];
    if (m.parameter_size) {
        let p = m.parameter_size;
        if (m.quantization_level) p += ' ' + m.quantization_level;
        specParts.push(p);
    } else if (m.quantization_level) {
        specParts.push(m.quantization_level);
    }
    const sizeHuman = _sfFormatSizeBytes(m.size_bytes);
    if (sizeHuman) specParts.push(sizeHuman.replace(' ', ''));

    const sizeTag = specParts.length ? ` [${specParts.join(' | ')}]` : '';
    const caps = Array.isArray(m.capabilities) ? m.capabilities : [];
    const capIconsHtml = caps.map(c => {
        const meta = capMetaMap[c];
        return meta ? `<span class="sf-mp-cap-badge" title="${esc(meta.title + ' — ' + meta.desc)}">${meta.iconHtml}</span>` : '';
    }).filter(Boolean).join('');
    const descs = caps.map(c => capMetaMap[c]?.title || c).filter(Boolean);

    const bMeta = window._sfResolveBackendMeta(m.type, m.name || m.id, m);
    const metaRows = [
        { icon: bMeta.iconClass, label: 'Backend', value: bMeta.label },
    ];
    if (m.family) metaRows.push({ icon: 'fas fa-diagram-project', label: 'Family', value: m.family });
    if (m.parameter_size || m.quantization_level) {
        metaRows.push({ icon: 'fas fa-layer-group', label: 'Specs', value: [m.parameter_size, m.quantization_level].filter(Boolean).join(' · ') });
    }
    if (sizeHuman) metaRows.push({ icon: 'fas fa-hard-drive', label: 'Disk', value: sizeHuman });
    if (m.context_length > 0) {
        const kCtx = m.context_length >= 1024 ? `${Math.round(m.context_length / 1024)}k` : `${m.context_length}`;
        metaRows.push({ icon: 'fas fa-arrows-left-right', label: 'Context', value: `${kCtx} tokens` });
    }
    if (descs.length) metaRows.push({ icon: 'fas fa-wrench', label: 'Capabilities', value: descs.join(', ') });

    const richTip = {
        title: m.name,
        iconHtml: `<i class="${providerIconClass}"></i>`,
        badge: m.type === 'cloud' ? 'Cloud' : 'Local',
        body: m.description || '',
        metaRows
    };

    return {
        providerIconClass,
        providerIconHtml,
        sizeTag,
        specCompact: specParts.join(' · '),
        sizeHuman,
        caps,
        capIconsHtml,
        descs,
        richTip,
        optionLabel: m.name + sizeTag
    };
};

window.sfUpdateModelHoverCard = function(m) {
    const card = document.getElementById('sf-model-hover-card');
    if (!card) return;
    if (!m) {
        card.style.display = 'none';
        return;
    }
    const esc = window._sfEscHtml;
    const d = window._sfBuildModelDisplay(m);
    const providerLabel = m.type === 'cloud'
        ? `Cloud (${m.provider || 'api'})`
        : `Local (${m.provider || 'ollama'})`;

    const specBits = [];
    if (m.family) specBits.push(`Family: ${m.family}`);
    if (m.parameter_size) specBits.push(`Params: ${m.parameter_size}`);
    if (m.quantization_level) specBits.push(`Quant: ${m.quantization_level}`);
    if (d.sizeHuman) specBits.push(`Disk: ${d.sizeHuman}`);
    if (m.context_length > 0) specBits.push(`Ctx: ${Math.round(m.context_length / 1024)}k`);
    if (m.has_projector) specBits.push('Projector: Multimodal');

    const capBadges = d.caps.map(c => {
        const meta = window._SF_CAP_META[c] || { iconHtml: '<i class="fas fa-circle-dot"></i>', title: c, desc: '' };
        return `<span class="sf-mib-pill cap-${esc(c)}" title="${esc(meta.desc)}">${meta.iconHtml} ${esc(meta.title)}</span>`;
    }).join('');

    card.innerHTML = `
        <div class="sf-mhc-title">
            <span class="sf-mhc-title-main">${d.providerIconHtml}<span>${esc(m.name)}</span></span>
            <span class="sf-mhc-subtag">${esc(providerLabel)}</span>
        </div>
        ${specBits.length ? `<div class="sf-mhc-specs">${esc(specBits.join(' · '))}</div>` : ''}
        ${capBadges ? `<div class="sf-mhc-caps">${capBadges}</div>` : `<div class="sf-mhc-specs">Standard text generation model</div>`}
    `;
    card.style.display = 'block';
};

window.sfRenderModelPickerList = function(filterText = '') {
    const listEl = document.getElementById('sf-model-picker-list');
    if (!listEl) return;
    const esc = window._sfEscHtml;
    const filtered = window.sfState.filteredModels || [];
    const curVal = document.getElementById('sf-model-select')?.value || '';
    const q = (filterText || '').trim().toLowerCase();

    const visible = q
        ? filtered.filter(m =>
            (m.name || '').toLowerCase().includes(q) ||
            (m.family || '').toLowerCase().includes(q) ||
            (m.capabilities || []).some(c => c.toLowerCase().includes(q))
        )
        : filtered;

    listEl.innerHTML = '';
    if (!visible.length) {
        listEl.innerHTML = `<div style="padding:10px; font-size:11.5px; color:var(--text-muted); text-align:center;">No models match filter</div>`;
        window.sfUpdateModelHoverCard(null);
        return;
    }

    visible.forEach(m => {
        const d = window._sfBuildModelDisplay(m);
        const item = document.createElement('div');
        item.className = 'sf-mp-item' + (m.id === curVal ? ' selected' : '');
        item.setAttribute('role', 'option');
        item.setAttribute('aria-selected', m.id === curVal ? 'true' : 'false');
        item.dataset.modelId = m.id;
        item._sfModelObj = m;
        if (window.HecosTooltip && typeof window.HecosTooltip.setRichTip === 'function') {
            window.HecosTooltip.setRichTip(item, d.richTip);
        }

        item.innerHTML = `
            <div class="sf-mp-item-left">
                ${d.providerIconHtml}
                <span class="sf-mp-item-name">${esc(m.name)}</span>
            </div>
            <div class="sf-mp-item-right">
                ${d.specCompact ? `<span class="sf-mp-spec-tag">${esc(d.specCompact)}</span>` : ''}
                ${d.capIconsHtml ? `<span class="sf-mp-cap-icons">${d.capIconsHtml}</span>` : ''}
            </div>
        `;

        item.addEventListener('mouseenter', () => {
            listEl.querySelectorAll('.sf-mp-item.sf-mp-hovered').forEach(el => el.classList.remove('sf-mp-hovered'));
            item.classList.add('sf-mp-hovered');
            window.sfUpdateModelHoverCard(m);
        });

        item.addEventListener('click', (e) => {
            e.stopPropagation();
            const mSel = document.getElementById('sf-model-select');
            if (mSel) {
                mSel.value = m.id;
            }
            window.sfCloseModelPicker();
            if (window.sfSyncModelUI) window.sfSyncModelUI();
            if (window.sfDirty) window.sfDirty();
            document.getElementById('sf-model-picker-btn')?.focus({ preventScroll: true });
        });

        listEl.appendChild(item);
    });

    const initialItem = listEl.querySelector('.sf-mp-item.selected') || listEl.querySelector('.sf-mp-item');
    if (initialItem) {
        initialItem.classList.add('sf-mp-hovered');
        if (typeof initialItem.scrollIntoView === 'function') {
            initialItem.scrollIntoView({ block: 'nearest' });
        }
        window.sfUpdateModelHoverCard(initialItem._sfModelObj || null);
    } else {
        window.sfUpdateModelHoverCard(null);
    }
};

window.sfFilterModelPicker = function(val) {
    window.sfRenderModelPickerList(val);
};

window.sfToggleModelPicker = function(force) {
    const menu = document.getElementById('sf-model-picker-menu');
    const btn = document.getElementById('sf-model-picker-btn');
    if (!menu || !btn) return;
    const isOpen = menu.style.display !== 'none';
    const open = force !== undefined ? force : !isOpen;
    if (open) {
        if (window.sfCloseSoulPicker) window.sfCloseSoulPicker();
        const searchEl = document.getElementById('sf-model-search');
        if (searchEl) searchEl.value = '';
        window.sfRenderModelPickerList('');
        menu.style.display = 'block';
        btn.setAttribute('aria-expanded', 'true');
        if (searchEl) setTimeout(() => searchEl.focus(), 20);
    } else {
        menu.style.display = 'none';
        btn.setAttribute('aria-expanded', 'false');
    }
};

window.sfCloseModelPicker = function() {
    window.sfToggleModelPicker(false);
};

window.sfSyncModelUI = function() {
    const mSel = document.getElementById('sf-model-select');
    const labelEl = document.getElementById('sf-model-picker-label');
    const metaEl = document.getElementById('sf-model-picker-meta');
    const infoBar = document.getElementById('sf-model-info-bar');
    if (!mSel) return;

    const esc = window._sfEscHtml;
    const val = mSel.value;
    const m = window._sfFindSelectedModel(val);

    if (labelEl && metaEl) {
        if (m) {
            const d = window._sfBuildModelDisplay(m);
            labelEl.innerHTML = `${d.providerIconHtml}<span>${esc(m.name)}</span>`;
            if (window.HecosTooltip && typeof window.HecosTooltip.setRichTip === 'function') {
                window.HecosTooltip.setRichTip(labelEl, d.richTip);
            }
            const metaBadges = [];
            if (d.specCompact) metaBadges.push(`<span class="sf-mp-spec-tag">${esc(d.specCompact)}</span>`);
            if (d.capIconsHtml) metaBadges.push(`<span class="sf-mp-cap-icons">${d.capIconsHtml}</span>`);
            metaEl.innerHTML = metaBadges.join('');
        } else {
            const fallbackTxt = mSel.options[mSel.selectedIndex]?.textContent || val || '(Select model)';
            labelEl.textContent = fallbackTxt;
            if (window.HecosTooltip && typeof window.HecosTooltip.setRichTip === 'function') {
                window.HecosTooltip.setRichTip(labelEl, null);
            }
            labelEl.title = fallbackTxt;
            metaEl.innerHTML = '';
        }
    }

    if (infoBar) {
        if (!m) {
            infoBar.style.display = 'none';
            infoBar.innerHTML = '';
        } else {
            const d = window._sfBuildModelDisplay(m);
            const pills = [];

            const provTip = m.type === 'local'
                ? `Local offline model executed via ${m.provider || 'ollama'} on your hardware.`
                : `Cloud API model via ${m.provider || 'cloud'}.`;
            const provName = m.type === 'local'
                ? `Local (${m.provider === 'llama_cpp' ? 'GGUF' : (m.provider || 'Ollama')})`
                : `Cloud (${m.provider || 'API'})`;
            pills.push(`<span class="sf-mib-pill" title="${esc(provTip)}">${d.providerIconHtml} ${esc(provName)}</span>`);

            if (m.parameter_size || m.quantization_level) {
                const pqText = [m.parameter_size, m.quantization_level].filter(Boolean).join(' · ');
                const pqTip = `Architecture spec: ${m.parameter_size || 'unknown'} parameters` +
                    (m.quantization_level ? `, ${m.quantization_level} quantization` : '') +
                    (m.family ? ` (${m.family} family)` : '') + '.';
                pills.push(`<span class="sf-mib-pill spec-param" title="${esc(pqTip)}"><i class="fas fa-layer-group"></i> ${esc(pqText)}</span>`);
            }

            if (d.sizeHuman) {
                const diskTip = `Disk footprint: ${d.sizeHuman} (${(m.size_bytes / (1024 * 1024)).toFixed(0)} MB on disk).`;
                pills.push(`<span class="sf-mib-pill spec-disk" title="${esc(diskTip)}"><i class="fas fa-hard-drive"></i> ${esc(d.sizeHuman)}</span>`);
            }

            if (m.family) {
                const famTip = `Model architecture family: ${m.family}.`;
                pills.push(`<span class="sf-mib-pill" title="${esc(famTip)}"><i class="fas fa-diagram-project"></i> ${esc(m.family)}</span>`);
            }

            if (m.context_length > 0) {
                const kCtx = m.context_length >= 1024 ? `${Math.round(m.context_length / 1024)}k` : `${m.context_length}`;
                const ctxTip = `Native maximum context window reported by Ollama: ${m.context_length} tokens.`;
                pills.push(`<span class="sf-mib-pill" title="${esc(ctxTip)}"><i class="fas fa-arrows-left-right"></i> ${esc(kCtx)} ctx</span>`);
            }

            d.caps.forEach(c => {
                const meta = window._SF_CAP_META[c] || { iconHtml: '<i class="fas fa-circle-dot"></i>', label: c, title: c, desc: '' };
                const tip = `${meta.title}: ${meta.desc}`;
                pills.push(`<span class="sf-mib-pill cap-${esc(c)}" title="${esc(tip)}">${meta.iconHtml} ${esc(meta.label)}</span>`);
            });

            const descLine = m.description
                ? `<div class="sf-mib-desc">${esc(m.description)}</div>`
                : '';

            infoBar.innerHTML = `<div class="sf-mib-pills">${pills.join('')}</div>${descLine}`;
            infoBar.style.display = 'flex';
        }
    }
};
