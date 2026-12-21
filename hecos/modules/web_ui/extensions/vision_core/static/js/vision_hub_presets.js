/* hecos/modules/web_ui/extensions/vision_core/static/js/vision_hub_presets.js
 * Visual Perception Presets Toolbar (Apply, New, Update, Rename, Duplicate, Reset, Default, Delete),
 * dirty-state tracking across all 4 tabs, and BroadcastChannel sync with F3 Preset Manager.
 */
(function () {
    'use strict';
    const VC = (window.HecosVisionCoreHub = window.HecosVisionCoreHub || {});

    let _visionPresets = [];
    let _defaultPresetId = 'balanced_companion';
    let _loadedPresetId = '';
    let _loadedSnapshot = null;

    let _syncCh = null;
    try {
        if (typeof BroadcastChannel !== 'undefined') {
            _syncCh = new BroadcastChannel('hecos_vision_sync');
        }
    } catch (_) {}

    function _notifyPresetManagerSync() {
        try {
            if (_syncCh) _syncCh.postMessage({ type: 'vision_presets_changed' });
            window.dispatchEvent(new CustomEvent('hecos:vision_presets_changed'));
        } catch (_) {}
    }

    function _buildComparableSnapshot(cfg) {
        if (!cfg || typeof cfg !== 'object') return null;
        const br = cfg.bridge || {};
        const fi = cfg.face_identity || {};
        const lv = cfg.live_vision || {};
        const hud = cfg.optical_hud || {};
        const ir = cfg.instant_read || {};
        return JSON.stringify({
            max_resolution_px: Number(cfg.max_resolution_px ?? 0),
            jpeg_quality: Number(cfg.jpeg_quality ?? 90),
            timeout_seconds: Number(cfg.timeout_seconds ?? 5),
            anti_hallucination_guard_enabled: cfg.anti_hallucination_guard_enabled !== false,
            anti_hallucination_prompt: String(cfg.anti_hallucination_prompt || ''),
            bridge: {
                enabled: br.enabled !== false,
                mode: String(br.mode || 'auto'),
                local_num_ctx: Number(br.local_num_ctx ?? 0),
                inspection_prompt_preset: String(br.inspection_prompt_preset || 'standard'),
                inspection_prompt: String(br.inspection_prompt || ''),
            },
            face_identity: {
                enabled: Boolean(fi.enabled),
                presence_tracking_enabled: Boolean(fi.presence_tracking_enabled),
                poll_interval_sec: Number(fi.poll_interval_sec ?? 8),
                similarity_threshold: Number(fi.similarity_threshold ?? 0.35),
                continuity_threshold_delta: Number(fi.continuity_threshold_delta ?? 0.10),
                static_ghost_filter_enabled: fi.static_ghost_filter_enabled !== false,
                static_ghost_min_motion: Number(fi.static_ghost_min_motion ?? 0.02),
                solo_home_desk_mode: Boolean(fi.solo_home_desk_mode),
                align_crop_on_native: fi.align_crop_on_native !== false,
                inject_viewer_in_chat: fi.inject_viewer_in_chat !== false,
                auto_identify_on_chat_turn: Boolean(fi.auto_identify_on_chat_turn),
            },
            live_vision: {
                enabled: Boolean(lv.enabled),
                reactivity_profile: String(lv.reactivity_profile || 'balanced'),
                poll_interval_sec: Number(lv.poll_interval_sec ?? 0),
                motion_threshold: Number(lv.motion_threshold ?? 0),
                min_vlm_interval_sec: Number(lv.min_vlm_interval_sec ?? 0),
                heartbeat_vlm_sec: Number(lv.heartbeat_vlm_sec ?? 45),
                vlm_max_resolution_px: Number(lv.vlm_max_resolution_px ?? 640),
                vlm_jpeg_quality: Number(lv.vlm_jpeg_quality ?? 82),
                vlm_num_predict: Number(lv.vlm_num_predict ?? 240),
                vlm_num_ctx: Number(lv.vlm_num_ctx ?? 0),
                vlm_temperature: Number(lv.vlm_temperature ?? 0.15),
                vlm_repeat_penalty: Number(lv.vlm_repeat_penalty ?? 1.0),
                history_window: Number(lv.history_window ?? 4),
                spoken_memory_window: Number(lv.spoken_memory_window ?? 5),
                spoken_memory_prompt_enabled: lv.spoken_memory_prompt_enabled !== false,
                spoken_memory_prompt: String(lv.spoken_memory_prompt || ''),
                commentary_rule_prompt: String(lv.commentary_rule_prompt || ''),
                enforce_category_cooldowns: lv.enforce_category_cooldowns !== false,
                use_persona_in_single_pass: lv.use_persona_in_single_pass !== false,
                ignore_stale_relay_frames: lv.ignore_stale_relay_frames !== false,
                custom_categories: Array.isArray(lv.custom_categories) ? lv.custom_categories : [],
                category_tags: Array.isArray(lv.category_tags) ? lv.category_tags : [],
                category_rules: (lv.category_rules && typeof lv.category_rules === 'object') ? lv.category_rules : {},
                commentary_mode: String(lv.commentary_mode || 'selective'),
                single_pass_commentary: Boolean(lv.single_pass_commentary),
                observation_focus: Array.isArray(lv.observation_focus) ? lv.observation_focus : [],
                custom_focus_prompt: String(lv.custom_focus_prompt || ''),
                duplicate_window_sec: Number(lv.duplicate_window_sec ?? 60),
                pause_when_commentary_active: lv.pause_when_commentary_active !== false,
                emit_severity: String(lv.emit_severity || 'auto'),
                inject_scene_in_chat: lv.inject_scene_in_chat !== false,
                pause_when_llm_busy: lv.pause_when_llm_busy !== false,
            },
            optical_hud: {
                enabled: hud.enabled !== false,
                show_face_reticles: hud.show_face_reticles !== false,
                show_filtered_phantoms: Boolean(hud.show_filtered_phantoms),
                show_motion_regions: Boolean(hud.show_motion_regions),
                show_object_reticles: Boolean(hud.show_object_reticles),
                object_det_confidence: Number(hud.object_det_confidence ?? 0.42),
                object_det_interval_sec: Number(hud.object_det_interval_sec ?? 1.2),
                object_det_classes: Array.isArray(hud.object_det_classes) ? hud.object_det_classes : [],
            },
            instant_read: {
                enabled: ir.enabled !== false,
                delivery_mode: String(ir.delivery_mode || 'chat_message'),
                focus_mode: String(ir.focus_mode || 'auto'),
                vlm_max_resolution_px: Number(ir.vlm_max_resolution_px ?? 0),
                vlm_jpeg_quality: Number(ir.vlm_jpeg_quality ?? 90),
            },
        });
    }

    function _suggestCopyName(sourceName) {
        const clean = String(sourceName || 'Vision Preset').trim() || 'Vision Preset';
        const existingLower = new Set(_visionPresets.map((p) => String(p.name || '').trim().toLowerCase()));
        let cand = `${clean} (Copy)`;
        if (!existingLower.has(cand.toLowerCase())) return cand;
        let idx = 2;
        while (existingLower.has(`${clean} (Copy ${idx})`.toLowerCase())) idx++;
        return `${clean} (Copy ${idx})`;
    }

    function _collectMergedVisionConfig() {
        const base = (typeof VC.collectPayload === 'function') ? VC.collectPayload() : {};
        if (typeof window.buildVisionPayload === 'function') {
            const tab1 = (window.buildVisionPayload() || {}).vision || {};
            return { ...tab1, ...base };
        }
        return base;
    }

    async function _persistCurrentUiBeforePresetSave() {
        const payload = _collectMergedVisionConfig();
        try {
            await fetch('/api/ext/vision_core/config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            });
        } catch (_) {}
    }

    async function _postPresetMutation(url, { method = 'POST', body = {}, resetDirty = true, errPrefix = 'Preset error', onSuccess }) {
        try {
            const opts = { method };
            if (method !== 'DELETE') {
                opts.headers = { 'Content-Type': 'application/json' };
                opts.body = JSON.stringify(body);
            }
            const res = await fetch(url, opts);
            const data = await res.json();
            if (res.ok && data.ok) {
                if (typeof VC.applyFullServerPayload === 'function') {
                    VC.applyFullServerPayload(data, { resetDirty });
                }
                if (onSuccess) onSuccess(data);
                _notifyPresetManagerSync();
            } else {
                VC.toast(`${errPrefix}: ${data.error || 'Unknown error'}`, true);
            }
        } catch (err) {
            VC.toast(`${errPrefix}: ${err}`, true);
        }
    }

    VC.updatePresetDirtyState = function (cfgOverride) {
        const dirtyBadge = document.getElementById('vc-preset-dirty-badge');
        const cfg = cfgOverride || _collectMergedVisionConfig();
        if (!dirtyBadge) return;
        if (!_loadedSnapshot || !cfg) {
            dirtyBadge.style.display = 'none';
            return;
        }
        const curr = _buildComparableSnapshot(cfg);
        dirtyBadge.style.display = (curr && curr !== _loadedSnapshot) ? 'inline-flex' : 'none';
    };

    VC.getVisionPresets = () => _visionPresets;

    VC.renderPresetsBar = function (presetsList, activeId, opts) {
        _visionPresets = Array.isArray(presetsList) ? presetsList : [];
        if (opts && opts.defaultId) _defaultPresetId = opts.defaultId;
        const sel = document.getElementById('vc-active-preset-select');
        const descEl = document.getElementById('vc-preset-desc');
        const typeBadge = document.getElementById('vc-preset-type-badge');
        const countBadge = document.getElementById('vc-preset-count-badge');
        const renameBtn = document.getElementById('vc-preset-rename-btn');
        const delBtn = document.getElementById('vc-preset-delete-btn');
        const defBtn = document.getElementById('vc-preset-default-btn');
        if (!sel) return;

        sel.innerHTML = '';
        const customGroup = document.createElement('optgroup');
        customGroup.label = '👤 My Custom Vision Presets';
        const builtinGroup = document.createElement('optgroup');
        builtinGroup.label = '⚡ Built-in Vision Presets';

        let customCount = 0;
        let builtinCount = 0;
        _visionPresets.forEach((p) => {
            const opt = document.createElement('option');
            opt.value = p.id;
            const isDef = Boolean(p.is_default || p.id === _defaultPresetId);
            const starTag = isDef ? ' ⭐ [Default]' : '';
            const resLbl = Number(p.max_resolution_px) === 0 ? 'Native' : `${p.max_resolution_px}px`;
            const liveLbl = p.live_enabled ? `Live:${String(p.reactivity_profile || 'bal').toUpperCase()}` : 'Live:OFF';
            opt.textContent = `${p.name} [${resLbl} · ${liveLbl}]${starTag}`;
            if (window.HecosVisionPresetTip) {
                opt.title = window.HecosVisionPresetTip.buildPlainTooltip(p, { isDefault: isDef });
            } else if (p.description) {
                opt.title = `${p.name}\n${p.description}`;
            }
            if (p.is_builtin) {
                builtinCount++;
                builtinGroup.appendChild(opt);
            } else {
                customCount++;
                customGroup.appendChild(opt);
            }
        });

        if (customCount > 0) sel.appendChild(customGroup);
        if (builtinCount > 0) sel.appendChild(builtinGroup);

        const currentId = activeId || (_visionPresets[0] && _visionPresets[0].id) || 'balanced_companion';
        sel.value = currentId;

        const activeObj = _visionPresets.find((p) => p.id === sel.value) || _visionPresets[0] || null;
        const isBuiltin = Boolean(activeObj && activeObj.is_builtin);
        const isDefActive = Boolean(activeObj && (activeObj.is_default || activeObj.id === _defaultPresetId));

        if (typeBadge) {
            if (!activeObj) {
                typeBadge.className = 'vc-preset-pill is-neutral';
                typeBadge.textContent = 'No Preset';
            } else if (isBuiltin) {
                typeBadge.className = 'vc-preset-pill is-builtin';
                typeBadge.textContent = 'Built-in';
            } else {
                typeBadge.className = 'vc-preset-pill is-custom';
                typeBadge.textContent = 'Custom';
            }
        }
        if (countBadge) countBadge.textContent = `${_visionPresets.length} presets`;
        if (descEl) {
            descEl.textContent = (activeObj && activeObj.description)
                ? activeObj.description
                : 'Select a Visual Perception Preset or save your own configuration with New / Duplicate / Update.';
        }
        if (window.HecosVisionPresetTip && activeObj) {
            const tipOpts = { isDefault: isDefActive };
            window.HecosVisionPresetTip.attachRichTip(sel, activeObj, tipOpts);
            window.HecosVisionPresetTip.attachRichTip(document.getElementById('vc-preset-active-tip'), activeObj, tipOpts);
            window.HecosVisionPresetTip.attachRichTip(descEl, activeObj, tipOpts);
            window.HecosVisionPresetTip.renderActiveChips(document.getElementById('vc-preset-chips'), activeObj);
            window.HecosVisionPresetTip.renderOverviewGrid(
                document.getElementById('vc-preset-overview-grid'),
                _visionPresets,
                sel.value,
                _defaultPresetId,
                (pid) => window.visionApplyPreset && window.visionApplyPreset(pid)
            );
        }
        if (renameBtn) {
            renameBtn.classList.toggle('vc-btn-muted', isBuiltin || !activeObj);
            renameBtn.title = isBuiltin ? 'Built-in presets cannot be renamed (use Duplicate)' : 'Rename selected custom preset';
        }
        if (delBtn) {
            delBtn.classList.toggle('vc-btn-muted', isBuiltin || !activeObj);
            delBtn.title = isBuiltin ? 'Built-in presets cannot be deleted (use Reset)' : 'Delete selected custom preset';
        }
        if (defBtn) {
            defBtn.classList.toggle('is-active', isDefActive);
            defBtn.innerHTML = isDefActive
                ? '<i class="fas fa-star"></i> Default'
                : '<i class="far fa-star"></i> Default';
        }

        const cfg = (opts && opts.config) || (VC.getConfig && VC.getConfig());
        if (!opts || opts.resetDirty !== false || _loadedPresetId !== sel.value) {
            _loadedPresetId = sel.value;
            _loadedSnapshot = _buildComparableSnapshot(cfg);
        }
        VC.updatePresetDirtyState(cfg);
    };

    window.visionApplyPreset = async function (presetId) {
        const pid = String(presetId || document.getElementById('vc-active-preset-select')?.value || '').trim();
        if (!pid) return;
        await _postPresetMutation('/api/ext/vision_core/presets/apply', {
            body: { preset_id: pid },
            errPrefix: 'Apply preset error',
            onSuccess: (data) => {
                const nm = (data.applied_preset && data.applied_preset.name) || pid;
                VC.toast(`✓ Vision Preset applied: ${nm}`, false);
            },
        });
    };

    window.visionNewPreset = async function () {
        const sel = document.getElementById('vc-active-preset-select');
        const activeObj = _visionPresets.find((p) => p.id === (sel && sel.value));
        const modalRes = await VC.prompt({
            title: 'New Visual Perception Preset',
            message: 'Save all current Vision settings (Engine, Grounding, Live Vision, HUD, Face Identity) as a custom preset:',
            value: activeObj ? _suggestCopyName(activeObj.name) : 'My Custom Vision',
            placeholder: 'e.g. Ultra Desk Night Mode',
            showDescription: true,
            descriptionValue: activeObj ? (activeObj.description || '') : '',
            confirmText: 'Create Preset',
            iconClass: 'fas fa-plus-circle',
        });
        if (!modalRes || !modalRes.value) return;

        await _persistCurrentUiBeforePresetSave();
        await _postPresetMutation('/api/ext/vision_core/presets/new', {
            body: { name: modalRes.value, description: modalRes.description || '' },
            errPrefix: 'Create preset error',
            onSuccess: (data) => {
                const nm = (data.saved_preset && data.saved_preset.name) || modalRes.value;
                VC.toast(`✓ Created Vision Preset: ${nm}`, false);
            },
        });
    };

    window.visionUpdatePreset = async function () {
        const sel = document.getElementById('vc-active-preset-select');
        const activeId = (sel && sel.value) || 'balanced_companion';
        const activeObj = _visionPresets.find((p) => p.id === activeId);

        if (!activeObj || activeObj.is_builtin) {
            const modalRes = await VC.prompt({
                title: 'Save As New Custom Vision Preset',
                message: `Built-in preset "${activeObj ? activeObj.name : activeId}" is protected.\nEnter a name to save your current edits as a new custom preset:`,
                value: _suggestCopyName(activeObj ? activeObj.name : activeId),
                showDescription: true,
                descriptionValue: activeObj ? (activeObj.description || '') : '',
                confirmText: 'Save New',
                iconClass: 'fas fa-save',
            });
            if (!modalRes || !modalRes.value) return;
            await _persistCurrentUiBeforePresetSave();
            await _postPresetMutation('/api/ext/vision_core/presets/new', {
                body: { name: modalRes.value, description: modalRes.description || '' },
                errPrefix: 'Save preset error',
                onSuccess: (d) => VC.toast(`✓ Saved new Vision Preset: ${(d.saved_preset && d.saved_preset.name) || modalRes.value}`, false),
            });
            return;
        }

        await _persistCurrentUiBeforePresetSave();
        await _postPresetMutation('/api/ext/vision_core/presets/save', {
            body: { id: activeId, name: activeObj.name, description: activeObj.description || '' },
            errPrefix: 'Update preset error',
            onSuccess: () => {
                const btn = document.getElementById('vc-preset-update-btn');
                if (btn) {
                    const orig = btn.innerHTML;
                    btn.innerHTML = '<i class="fas fa-check"></i> Saved!';
                    setTimeout(() => { btn.innerHTML = orig; }, 1400);
                }
                VC.toast(`✓ Updated Vision Preset: ${activeObj.name}`, false);
            },
        });
    };

    window.visionRenamePreset = async function () {
        const sel = document.getElementById('vc-active-preset-select');
        const activeId = (sel && sel.value) || '';
        const activeObj = _visionPresets.find((p) => p.id === activeId);
        if (!activeObj) return;
        if (activeObj.is_builtin) {
            VC.toast('Built-in presets cannot be renamed. Use Duplicate to make an editable copy.', true);
            return;
        }
        const modalRes = await VC.prompt({
            title: 'Rename Custom Vision Preset',
            message: `Rename "${activeObj.name}" to:`,
            value: activeObj.name,
            confirmText: 'Rename',
            iconClass: 'fas fa-edit',
        });
        if (!modalRes || !modalRes.value || modalRes.value === activeObj.name) return;

        await _postPresetMutation('/api/ext/vision_core/presets/rename', {
            body: { old_id: activeId, new_name: modalRes.value.trim() },
            errPrefix: 'Rename failed',
            onSuccess: (d) => VC.toast(`✓ Renamed preset to "${(d.renamed_preset && d.renamed_preset.name) || modalRes.value}"`, false),
        });
    };

    window.visionDuplicatePreset = async function () {
        const sel = document.getElementById('vc-active-preset-select');
        const activeId = (sel && sel.value) || 'balanced_companion';
        const activeObj = _visionPresets.find((p) => p.id === activeId);
        const modalRes = await VC.prompt({
            title: 'Duplicate Vision Preset',
            message: `Duplicate "${activeObj ? activeObj.name : activeId}" into a new editable custom preset:`,
            value: _suggestCopyName(activeObj ? activeObj.name : activeId),
            confirmText: 'Duplicate',
            iconClass: 'fas fa-copy',
        });
        if (!modalRes || !modalRes.value) return;

        await _postPresetMutation('/api/ext/vision_core/presets/duplicate', {
            body: { source_id: activeId, new_name: modalRes.value.trim() },
            errPrefix: 'Duplicate failed',
            onSuccess: (d) => VC.toast(`✓ Duplicated Vision Preset: ${(d.duplicated_preset && d.duplicated_preset.name) || modalRes.value}`, false),
        });
    };

    window.visionResetPreset = async function () {
        const sel = document.getElementById('vc-active-preset-select');
        const activeId = (sel && sel.value) || 'balanced_companion';
        const activeObj = _visionPresets.find((p) => p.id === activeId);
        const label = activeObj ? activeObj.name : activeId;
        const ok = await VC.confirm({
            title: (activeObj && activeObj.is_builtin) ? 'Reset Built-in Preset' : 'Reload Saved Preset',
            message: (activeObj && activeObj.is_builtin)
                ? `Restore built-in preset "${label}" to factory defaults and discard unsaved edits?`
                : `Reload saved parameters of "${label}" and discard unsaved edits?`,
            confirmText: 'Reset',
            danger: Boolean(activeObj && activeObj.is_builtin),
        });
        if (!ok) return;

        await _postPresetMutation(`/api/ext/vision_core/presets/${encodeURIComponent(activeId)}/reset`, {
            errPrefix: 'Reset preset error',
            onSuccess: () => VC.toast(`✓ Vision Preset "${label}" restored.`, false),
        });
    };

    window.visionToggleDefaultPreset = async function () {
        const sel = document.getElementById('vc-active-preset-select');
        const activeId = (sel && sel.value) || 'balanced_companion';
        await _postPresetMutation(`/api/ext/vision_core/presets/${encodeURIComponent(activeId)}/default`, {
            resetDirty: false,
            errPrefix: 'Default toggle failed',
            onSuccess: (d) => VC.toast(`⭐ Default Vision Preset: ${d.default_vision_preset || activeId}`, false),
        });
    };

    window.visionDeletePreset = async function () {
        const sel = document.getElementById('vc-active-preset-select');
        const activeId = (sel && sel.value) || '';
        const activeObj = _visionPresets.find((p) => p.id === activeId);
        if (!activeId || !activeObj) return;
        if (activeObj.is_builtin) {
            VC.toast('Built-in presets cannot be deleted (use Reset to restore defaults).', true);
            return;
        }
        const ok = await VC.confirm({
            title: 'Delete Custom Vision Preset',
            message: `Permanently delete "${activeObj.name}"?`,
            confirmText: 'Delete',
            danger: true,
        });
        if (!ok) return;

        await _postPresetMutation(`/api/ext/vision_core/presets/${encodeURIComponent(activeId)}`, {
            method: 'DELETE',
            errPrefix: 'Delete preset error',
            onSuccess: () => VC.toast('✓ Custom Vision Preset deleted.', false),
        });
    };

    window.visionExportPresetPack = async function () {
        try {
            await _persistCurrentUiBeforePresetSave();
            const res = await fetch('/api/ext/vision_core/presets/__current__/export');
            const data = await res.json();
            if (!res.ok || !data.ok || !data.pack) {
                VC.toast('Export failed: ' + (data.error || 'Unknown error'), true);
                return;
            }
            const blob = new Blob([JSON.stringify(data.pack, null, 2)], { type: 'application/json' });
            const a = document.createElement('a');
            a.href = URL.createObjectURL(blob);
            a.download = data.filename || 'hecos_vision_pack.json';
            document.body.appendChild(a);
            a.click();
            setTimeout(() => {
                URL.revokeObjectURL(a.href);
                a.remove();
            }, 250);
            VC.toast(`✓ Exported ${data.filename} (privacy & hardware sanitized).`, false);
        } catch (err) {
            VC.toast('Export error: ' + err, true);
        }
    };

    window.visionTriggerImportPack = function () {
        const input = document.getElementById('vc-import-pack-input');
        if (input) {
            input.value = '';
            input.click();
        }
    };

    window.visionHandleImportPackFile = async function (fileInput) {
        const file = fileInput && fileInput.files && fileInput.files[0];
        if (!file) return;
        try {
            const rawText = await file.text();
            const parsed = JSON.parse(rawText);
            await _postPresetMutation('/api/ext/vision_core/presets/import', {
                body: { pack: parsed, overwrite: false, apply_now: true },
                errPrefix: 'Import rejected',
                onSuccess: (data) => {
                    const nm = (data.imported_preset && data.imported_preset.name) || file.name;
                    VC.toast(`✓ Imported & activated Vision Pack: ${nm}`, false);
                },
            });
        } catch (err) {
            VC.toast('Import failed: ' + err, true);
        }
    };
})();
