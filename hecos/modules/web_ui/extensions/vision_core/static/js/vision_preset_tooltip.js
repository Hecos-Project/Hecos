/* hecos/modules/web_ui/extensions/vision_core/static/js/vision_preset_tooltip.js
 * Modular rich tooltip & ON/OFF summary renderer for Visual Perception Presets.
 * Shared by both Central Hub (vision_hub_presets.js) and F3 Preset Manager (vision_preset_hook.js).
 */
(function () {
    'use strict';

    const TIER_META = {
        eco:      { label: 'ECO',      color: '#34d399', icon: 'fas fa-leaf' },
        balanced: { label: 'BALANCED', color: '#60a5fa', icon: 'fas fa-scale-balanced' },
        high:     { label: 'HIGH',     color: '#a78bfa', icon: 'fas fa-magnifying-glass-plus' },
        max:      { label: 'MAX 100%', color: '#fb923c', icon: 'fas fa-fire' },
        focus:    { label: 'FOCUS',    color: '#38bdf8', icon: 'fas fa-crosshairs' },
        security: { label: 'SECURITY', color: '#f87171', icon: 'fas fa-shield-halved' },
        custom:   { label: 'CUSTOM',   color: '#2dd4bf', icon: 'fas fa-sliders-h' },
    };

    const PROMPT_LABELS = {
        standard: 'Standard',
        full_scene_background: 'Full Room + BG',
        person_clothing: 'Person & Clothing',
        held_object: 'Held Object',
        ocr_screen: 'OCR / Screen',
        security_anomaly: 'Security Audit',
        custom: 'Custom',
    };

    const MODE_LABELS = {
        auto: 'Auto',
        local_ollama: 'Local Ollama',
        cloud: 'Cloud Opt-In',
        active_model: 'Active Model',
        disabled: 'OFF',
    };

    function _fmtRes(px) {
        const n = Number(px || 0);
        return n <= 0 ? 'Native' : `${n}px`;
    }

    function _fmtCtx(ctx) {
        const n = Number(ctx || 0);
        return n > 0 ? `ctx ${n}` : 'ctx inherit';
    }

    function _onOff(v) {
        return v ? 'ON' : 'OFF';
    }

    function _esc(str) {
        return String(str == null ? '' : str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function _buildSections(p) {
        if (!p) return [];
        const objCls = Array.isArray(p.object_det_classes) ? p.object_det_classes : [];
        const objScope = objCls.length ? `${objCls.length} classes` : 'All 80 COCO';
        const catTagsArr = Array.isArray(p.category_tags) ? p.category_tags : [];
        const catTotal = Number(p.category_rules_count || 0);
        const catEn = Number(p.category_rules_enabled_count || 0);
        const focusArr = Array.isArray(p.observation_focus) ? p.observation_focus : [];
        const focusLbl = catTotal > 0
            ? `cats ${catEn}/${catTotal}${catTagsArr.length ? ` · ${catTagsArr.length} tags` : ''}`
            : (focusArr.length ? `${focusArr.length} tags` : 'default');

        const brOn = p.bridge_enabled !== false && p.bridge_mode !== 'disabled';
        const liveOn = Boolean(p.live_enabled);
        const faceOn = p.face_enabled !== false;
        const hudOn = p.hud_enabled !== false;
        const irOn = p.instant_read_enabled !== false;

        const bridgeVal = brOn
            ? `ON · ${_fmtRes(p.max_resolution_px)} Q${p.jpeg_quality ?? 90} · ${MODE_LABELS[p.bridge_mode] || p.bridge_mode || 'Auto'} · ${_fmtCtx(p.bridge_num_ctx)}`
            : 'OFF';
        const groundVal = `Grounding ${_onOff(p.anti_hallucination !== false)} · Focus: ${PROMPT_LABELS[p.prompt_preset] || p.prompt_preset || 'Standard'}`;

        const liveVal = liveOn
            ? `ON · ${String(p.reactivity_profile || 'balanced').toUpperCase()} · ${p.commentary_mode || 'selective'} · ${_fmtRes(p.live_res_px)} Q${p.live_jpeg_q ?? 82} · ${_fmtCtx(p.live_num_ctx)} · T${p.live_temperature ?? 0.15} · rep${p.live_repeat_penalty ?? 1.0} · hist${p.history_window ?? 4} · spMem${p.spoken_memory_window ?? 5} · catCD ${_onOff(p.enforce_category_cooldowns !== false)} · 1-pass ${_onOff(p.single_pass)}${p.single_pass ? ` (persona ${_onOff(p.use_persona_in_single_pass !== false)})` : ''} · ${focusLbl}`
            : `OFF (${String(p.reactivity_profile || 'balanced').toUpperCase()} standby · ${_fmtRes(p.live_res_px)})`;

        const faceVal = faceOn
            ? `ON · Presence ${_onOff(p.presence_tracking !== false)} · Solo ${_onOff(p.solo_desk_mode)} · NativeCrop ${_onOff(p.align_crop_native !== false)} · Chat ${_onOff(p.inject_viewer !== false)}`
            : 'OFF';

        const hudParts = [
            `Face ${_onOff(p.face_reticles !== false)}`,
            `Phantoms ${_onOff(p.filtered_phantoms)}`,
            `Motion ${_onOff(p.motion_regions)}`,
            `Obj ${_onOff(p.object_reticles)}${p.object_reticles ? ` (${objScope})` : ''}`,
        ];
        const hudVal = hudOn ? hudParts.join(' · ') : 'OFF';

        const irVal = irOn
            ? `ON · ${_fmtRes(p.instant_read_res_px)} Q${p.instant_read_jpeg_q ?? 90} · ${p.instant_read_focus || 'auto'} · ${p.instant_read_delivery === 'proactive_companion' ? 'Companion' : 'Chat'}`
            : 'OFF';

        return [
            { key: 'bridge', icon: 'fas fa-brain', label: 'Engine / Bridge', active: brOn, value: bridgeVal },
            { key: 'ground', icon: 'fas fa-shield-alt', label: 'Grounding', active: p.anti_hallucination !== false, value: groundVal },
            { key: 'live',   icon: 'fas fa-eye', label: 'Live Vision', active: liveOn, value: liveVal },
            { key: 'face',   icon: 'fas fa-id-badge', label: 'Face Identity', active: faceOn, value: faceVal },
            { key: 'hud',    icon: 'fas fa-crosshairs', label: 'Optical HUD', active: hudOn, value: hudVal },
            { key: 'snap',   icon: 'fas fa-camera', label: 'Instant SNAP', active: irOn, value: irVal },
        ];
    }

    function buildRichTooltip(p, opts) {
        if (!p) return null;
        const tierKey = String(p.tier || (p.is_builtin ? 'balanced' : 'custom')).toLowerCase();
        const tm = TIER_META[tierKey] || TIER_META.custom;
        const iconCls = p.icon ? (p.icon.includes(' ') ? p.icon : `fas ${p.icon}`) : tm.icon;
        const isDef = Boolean(opts && opts.isDefault || p.is_default);
        const sections = _buildSections(p);

        return {
            title: `${p.name || p.id}${isDef ? ' ⭐' : ''}`,
            iconHtml: `<i class="${_esc(iconCls)}" style="color:${tm.color};margin-right:6px;"></i>`,
            badge: p.is_builtin ? tm.label : 'CUSTOM',
            badgeColor: tm.color,
            body: p.description || 'Custom Visual Perception preset.',
            metaRows: sections.map((s) => ({
                icon: s.icon,
                label: s.label,
                value: s.value,
            })),
            footerText: (opts && opts.footerText) || 'Preserves camera IDs & cloud privacy locks',
        };
    }

    function buildPlainTooltip(p, opts) {
        if (!p) return '';
        const isDef = Boolean(opts && opts.isDefault || p.is_default);
        const lines = [
            `${p.name || p.id}${isDef ? ' [Default]' : ''}`,
            p.description || '',
            ..._buildSections(p).map((s) => `• ${s.label}: ${s.value}`),
        ].filter(Boolean);
        return lines.join('\n');
    }

    function attachRichTip(el, p, opts) {
        if (!el || !p) return;
        const rich = buildRichTooltip(p, opts);
        if (window.HecosTooltip && typeof window.HecosTooltip.setRichTip === 'function' && rich) {
            window.HecosTooltip.setRichTip(el, rich);
        } else if (el) {
            el.setAttribute('title', buildPlainTooltip(p, opts));
        }
    }

    function renderActiveChips(containerEl, p) {
        if (!containerEl) return;
        if (!p) {
            containerEl.innerHTML = '';
            return;
        }
        const sections = _buildSections(p);
        containerEl.innerHTML = sections.map((s) => {
            let shortVal = s.active ? 'ON' : 'OFF';
            if (s.key === 'bridge' && s.active) shortVal = _fmtRes(p.max_resolution_px);
            if (s.key === 'ground') shortVal = s.active ? 'ON' : 'OFF';
            if (s.key === 'live' && s.active) shortVal = String(p.reactivity_profile || 'bal').toUpperCase();
            if (s.key === 'face' && s.active) shortVal = p.solo_desk_mode ? 'SOLO' : 'ON';
            if (s.key === 'hud' && s.active) {
                const count = [p.face_reticles !== false, p.filtered_phantoms, p.motion_regions, p.object_reticles].filter(Boolean).length;
                shortVal = `${count}/4`;
            }
            if (s.key === 'snap' && s.active) shortVal = _fmtRes(p.instant_read_res_px);
            return `<span class="vc-preset-chip ${s.active ? 'is-on' : 'is-off'}" data-vc-chip="${_esc(s.key)}">` +
                `<i class="${_esc(s.icon)}"></i>` +
                `<span class="vc-chip-lbl">${_esc(s.label)}</span>` +
                `<span class="vc-chip-val">${_esc(shortVal)}</span>` +
                `</span>`;
        }).join('');

        sections.forEach((s) => {
            const chip = containerEl.querySelector(`[data-vc-chip="${s.key}"]`);
            if (!chip) return;
            const rich = {
                title: s.label,
                iconHtml: `<i class="${_esc(s.icon)}" style="margin-right:6px;color:${s.active ? '#34d399' : '#94a3b8'};"></i>`,
                badge: s.active ? 'ACTIVE' : 'OFF',
                badgeColor: s.active ? '#34d399' : '#94a3b8',
                body: s.value,
            };
            if (window.HecosTooltip && typeof window.HecosTooltip.setRichTip === 'function') {
                window.HecosTooltip.setRichTip(chip, rich);
            } else {
                chip.setAttribute('title', `${s.label}: ${s.value}`);
            }
        });
    }

    function renderOverviewGrid(containerEl, presets, activeId, defaultId, onSelectFn) {
        if (!containerEl) return;
        const list = Array.isArray(presets) ? presets : [];
        if (!list.length) {
            containerEl.innerHTML = '';
            return;
        }
        containerEl.innerHTML = list.map((p) => {
            const tierKey = String(p.tier || (p.is_builtin ? 'balanced' : 'custom')).toLowerCase();
            const tm = TIER_META[tierKey] || TIER_META.custom;
            const iconCls = p.icon ? (p.icon.includes(' ') ? p.icon : `fas ${p.icon}`) : tm.icon;
            const isAct = p.id === activeId;
            const isDef = Boolean(p.is_default || p.id === defaultId);
            const liveTag = p.live_enabled ? `Live:${String(p.reactivity_profile || 'bal').toUpperCase()}` : 'Live:OFF';
            const objTag = p.object_reticles ? 'OBJ' : '';
            return `<button type="button" class="vc-preset-tile${isAct ? ' is-active' : ''}" data-preset-id="${_esc(p.id)}">` +
                `<i class="${_esc(iconCls)}" style="color:${tm.color};"></i>` +
                `<span class="vc-tile-name">${_esc(p.name)}${isDef ? ' ⭐' : ''}</span>` +
                `<span class="vc-tile-meta">${_esc(_fmtRes(p.max_resolution_px))} · ${_esc(liveTag)}${objTag ? ` · ${objTag}` : ''}</span>` +
                `</button>`;
        }).join('');

        list.forEach((p) => {
            const escId = (window.CSS && typeof window.CSS.escape === 'function') ? window.CSS.escape(p.id) : p.id;
            const btn = containerEl.querySelector(`[data-preset-id="${escId}"]`);
            if (!btn) return;
            const isDef = Boolean(p.is_default || p.id === defaultId);
            attachRichTip(btn, p, {
                isDefault: isDef,
                footerText: p.id === activeId ? 'Currently active preset' : 'Click to apply this preset',
            });
            if (typeof onSelectFn === 'function') {
                btn.addEventListener('click', () => onSelectFn(p.id));
            }
        });
    }

    window.HecosVisionPresetTip = {
        buildRichTooltip,
        buildPlainTooltip,
        attachRichTip,
        renderActiveChips,
        renderOverviewGrid,
    };
})();
