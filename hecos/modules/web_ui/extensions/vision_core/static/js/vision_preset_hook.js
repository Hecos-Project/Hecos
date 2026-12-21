/* hecos/modules/web_ui/extensions/vision_core/static/js/vision_preset_hook.js
 * Modular Global Preset Manager (F3) integration for Visual Perception (Vision AI).
 * Injects a collapsible VISUAL PERCEPTION section right after VOICE & TTS (before PAYLOAD)
 * and wraps sfCollectUIState / sfApplySoulToUI / sfApplySessionOverridesToUI / sfComputeDiff.
 */
(function () {
    'use strict';
    if (window._hecosVisionPresetHookLoaded) return;
    window._hecosVisionPresetHookLoaded = true;

    let _cachedVisionPresets = null;
    let _activeHubPreset = 'balanced_companion';

    async function loadVisionPresetsForF3() {
        const sel = document.getElementById('sf-vis-preset-select');
        try {
            const res = await fetch('/api/ext/vision_core/presets');
            const data = await res.json();
            if (res.ok && data.ok && Array.isArray(data.presets)) {
                _cachedVisionPresets = data.presets;
                _activeHubPreset = data.active_vision_preset || _activeHubPreset;
            }
        } catch (_) {
            if (!_cachedVisionPresets) _cachedVisionPresets = [];
        }
        if (sel) {
            const curVal = sel.value;
            sel.innerHTML = '<option value="">Inherit Central Hub Vision Preset</option>';
            const customs = (_cachedVisionPresets || []).filter((p) => !p.is_builtin);
            const builtins = (_cachedVisionPresets || []).filter((p) => p.is_builtin);
            const appendGroup = (label, list) => {
                if (!list.length) return;
                const grp = document.createElement('optgroup');
                grp.label = label;
                list.forEach((p) => {
                    const opt = document.createElement('option');
                    opt.value = p.id;
                    const resLbl = Number(p.max_resolution_px) === 0 ? 'Native' : `${p.max_resolution_px}px`;
                    opt.textContent = `${p.name} [${resLbl}${p.live_enabled ? ' · Live' : ''}]`;
                    if (window.HecosVisionPresetTip) {
                        opt.title = window.HecosVisionPresetTip.buildPlainTooltip(p);
                    } else if (p.description) {
                        opt.title = `${p.name}\n${p.description}`;
                    }
                    grp.appendChild(opt);
                });
                sel.appendChild(grp);
            };
            appendGroup('👤 Custom Vision Presets', customs);
            appendGroup('⚡ Built-in Vision Presets', builtins);
            if (curVal) sel.value = curVal;
            if (window.HecosVisionPresetTip) {
                const chosen = (_cachedVisionPresets || []).find((p) => p.id === sel.value);
                if (chosen) {
                    window.HecosVisionPresetTip.attachRichTip(sel, chosen);
                } else if (window.HecosTooltip) {
                    window.HecosTooltip.setRichTip(sel, null);
                }
            }
        }
        window.sfUpdateVisionSummary();
    }

    function ensureVisionSectionInPresetManager() {
        if (document.getElementById('sf-vision-section')) return;
        const body = document.querySelector('#preset-manager-panel .sf-body');
        if (!body) return;

        const sec = document.createElement('div');
        sec.id = 'sf-vision-section';
        sec.className = 'sf-section sf-vision-section';
        const tip = (title, text) => `<span class="tooltip-icon sf-help-tip" data-hecos-tip-title="${title}" data-hecos-tip="${text}" aria-label="${text}" onclick="event.preventDefault(); event.stopPropagation();">?</span>`;
        sec.innerHTML = `
            <div class="sf-section-header" style="justify-content: space-between;">
                <span><i class="fas fa-eye"></i> VISUAL PERCEPTION (VISION AI) ${tip('Visual Perception (Vision AI)', 'Bind a Visual Perception Preset (e.g. Max Power Local 100%, Full Room Background, Eco CPU, Solo Home Desk) or specific visual overrides to this Global Preset.')}</span>
                <div style="display: flex; gap: 8px; align-items: center;">
                    <span id="sf-vision-summary-pill" class="sf-inline-summary">Inherit Hub</span>
                    <button type="button" class="sf-drawer-toggle" id="sf-toggle-vision-btn"
                        onclick="window.sfToggleDrawer('sf-vision-drawer', this)" title="Configure Visual Perception Preset & overrides for this Global Preset">
                        <i class="fas fa-sliders-h sf-drawer-icon"></i>
                        <span>Fine Tuning</span>
                        <i class="fas fa-chevron-right sf-drawer-chevron"></i>
                        <span id="sf-dot-vision" class="sf-mod-dot" style="display:none;"></span>
                    </button>
                </div>
            </div>
            <div id="sf-vision-drawer" class="sf-drawer" style="display: none;">
                <div class="sf-controls-row" style="margin-top: 10px;">
                    <div class="sf-control-group" style="flex: 1;">
                        <label><i class="fas fa-layer-group" style="color:var(--accent);margin-right:4px;"></i>Vision Preset Pack ${tip('Vision Preset Pack', 'Select which Visual Perception Preset applies automatically when this Global Preset is activated (preserves camera hardware and cloud privacy locks).')}</label>
                        <select id="sf-vis-preset-select" class="form-control" onchange="window.sfUpdateVisionSummary(); window.sfDirty()">
                            <option value="">Inherit Central Hub Vision Preset</option>
                        </select>
                    </div>
                </div>
                <div class="sf-controls-row" style="margin-top: 10px;">
                    <div class="sf-control-group" style="flex: 1;">
                        <label>Vision Master Policy ${tip('Vision Master Policy', 'Inherit Hub switch, force Visual Perception ON, or disable Visual Perception for text-only Global Presets.')}</label>
                        <select id="sf-vis-enabled" class="form-control" onchange="window.sfUpdateVisionSummary(); window.sfDirty()">
                            <option value="">Inherit Central Hub Switch</option>
                            <option value="true">Active for This Preset (ON)</option>
                            <option value="false">Disabled for This Preset (OFF)</option>
                        </select>
                    </div>
                    <div class="sf-control-group" style="flex: 1;">
                        <label>Vision Bridge Mode ${tip('Vision Bridge Mode', 'Override how text-only chat models analyze attached images (Cloud remains locked unless unlocked in Hub).')}</label>
                        <select id="sf-vis-bridge-mode" class="form-control" onchange="window.sfUpdateVisionSummary(); window.sfDirty()">
                            <option value="">Inherit Preset / Hub Mode</option>
                            <option value="active_model">Use Active Chat Model</option>
                            <option value="local_ollama">Local Offline Only (Ollama)</option>
                            <option value="auto">Auto (Local First)</option>
                            <option value="disabled">Disabled</option>
                        </select>
                    </div>
                </div>
                <div class="sf-controls-row" style="margin-top: 10px;">
                    <div class="sf-control-group" style="flex: 1;">
                        <label>Inspection Prompt Focus ${tip('Inspection Prompt Focus', 'Choose whether the Vision inspector prioritizes Standard detail, Full Room + Background, Main Subject/Clothing, Held Object, OCR text, or Security.')}</label>
                        <select id="sf-vis-prompt-preset" class="form-control" onchange="window.sfUpdateVisionSummary(); window.sfDirty()">
                            <option value="">Inherit Preset Focus</option>
                            <option value="standard">Standard Objective Detail</option>
                            <option value="full_scene_background">Full Scene + Background &amp; Room</option>
                            <option value="person_clothing">Main Subject / Person &amp; Clothing</option>
                            <option value="held_object">Held Object / Foreground</option>
                            <option value="ocr_screen">OCR Text, Labels &amp; Screen</option>
                            <option value="security_anomaly">Security &amp; Room Audit</option>
                        </select>
                    </div>
                    <div class="sf-control-group" style="flex: 1;">
                        <label>Anti-Hallucination Grounding ${tip('Anti-Hallucination Grounding', 'Strict Visual Grounding directive preventing models from inventing unseen clothing, facial hair, text, or props.')}</label>
                        <select id="sf-vis-anti-hallucination" class="form-control" onchange="window.sfUpdateVisionSummary(); window.sfDirty()">
                            <option value="">Inherit Preset Guard</option>
                            <option value="true">Strict Grounding ON</option>
                            <option value="false">Guard OFF</option>
                        </select>
                    </div>
                </div>
                <div class="sf-controls-row" style="margin-top: 10px;">
                    <div class="sf-control-group" style="flex: 1;">
                        <label>Continuous Live Vision ${tip('Continuous Live Vision', 'Override whether Eyes Always Open watcher runs automatically with this Global Preset (requires Optical Shutter OPEN).')}</label>
                        <select id="sf-vis-live-enabled" class="form-control" onchange="window.sfUpdateVisionSummary(); window.sfDirty()">
                            <option value="">Inherit Preset / Hub</option>
                            <option value="true">Eyes Always Open (ON)</option>
                            <option value="false">Live Vision Paused (OFF)</option>
                        </select>
                    </div>
                    <div class="sf-control-group" style="flex: 1;">
                        <label>Live Vision Speed ${tip('Live Vision Speed', 'Reactivity cadence override: Quiet, Balanced, or Live Real-Time.')}</label>
                        <select id="sf-vis-live-profile" class="form-control" onchange="window.sfUpdateVisionSummary(); window.sfDirty()">
                            <option value="">Inherit Preset Speed</option>
                            <option value="quiet">Quiet (Minimal)</option>
                            <option value="balanced">Balanced</option>
                            <option value="live">Live (Fast Real-Time)</option>
                        </select>
                    </div>
                </div>
            </div>
        `;

        // Place right after VOICE & TTS (directly before PAYLOAD & TOOLS CONTROL)
        const payloadSec = body.querySelector('.sf-payload-section');
        if (payloadSec) body.insertBefore(sec, payloadSec);
        else {
            const labSec = body.querySelector('.sf-lab-section');
            if (labSec) body.insertBefore(sec, labSec);
            else body.appendChild(sec);
        }
        loadVisionPresetsForF3();
    }

    window.sfUpdateVisionSummary = function () {
        const pill = document.getElementById('sf-vision-summary-pill');
        if (!pill) return;
        const en = document.getElementById('sf-vis-enabled')?.value || '';
        const pid = document.getElementById('sf-vis-preset-select')?.value || '';
        const focus = document.getElementById('sf-vis-prompt-preset')?.value || '';
        const liveProf = document.getElementById('sf-vis-live-profile')?.value || '';
        const pObj = (_cachedVisionPresets || []).find((p) => p.id === pid);
        const pShort = pObj ? pObj.name.split('(')[0].trim() : pid;

        if (en === 'false') {
            pill.textContent = 'Vision OFF';
        } else if (pShort) {
            pill.textContent = liveProf ? `${pShort} · ${liveProf.toUpperCase()}` : pShort;
        } else if (focus || liveProf || en === 'true') {
            pill.textContent = [en === 'true' ? 'ON' : 'Hub', focus || null, liveProf ? liveProf.toUpperCase() : null]
                .filter(Boolean).join(' · ');
        } else {
            pill.textContent = 'Inherit Hub';
        }

        const sel = document.getElementById('sf-vis-preset-select');
        if (window.HecosVisionPresetTip) {
            if (pObj) {
                if (sel) window.HecosVisionPresetTip.attachRichTip(sel, pObj);
                window.HecosVisionPresetTip.attachRichTip(pill, pObj);
            } else if (window.HecosTooltip && typeof window.HecosTooltip.setRichTip === 'function') {
                if (sel) window.HecosTooltip.setRichTip(sel, null);
                window.HecosTooltip.setRichTip(pill, null);
            }
        }
    };

    function readVisionFromUI() {
        ensureVisionSectionInPresetManager();
        const val = (id) => document.getElementById(id)?.value || '';
        const enRaw = val('sf-vis-enabled');
        const ahRaw = val('sf-vis-anti-hallucination');
        const lvRaw = val('sf-vis-live-enabled');
        return {
            vision_preset_id: val('sf-vis-preset-select') || null,
            vision_enabled: enRaw === '' ? null : (enRaw === 'true'),
            bridge_mode: val('sf-vis-bridge-mode') || null,
            inspection_prompt_preset: val('sf-vis-prompt-preset') || null,
            anti_hallucination_guard_enabled: ahRaw === '' ? null : (ahRaw === 'true'),
            live_vision_enabled: lvRaw === '' ? null : (lvRaw === 'true'),
            live_reactivity_profile: val('sf-vis-live-profile') || null,
        };
    }

    function writeVisionToUI(visObj) {
        ensureVisionSectionInPresetManager();
        const v = visObj || {};
        const setVal = (id, x) => { const el = document.getElementById(id); if (el) el.value = x; };
        setVal('sf-vis-enabled', v.vision_enabled === true ? 'true' : (v.vision_enabled === false ? 'false' : ''));
        setVal('sf-vis-bridge-mode', v.bridge_mode || '');
        setVal('sf-vis-prompt-preset', v.inspection_prompt_preset || '');
        setVal('sf-vis-anti-hallucination', v.anti_hallucination_guard_enabled === true ? 'true' : (v.anti_hallucination_guard_enabled === false ? 'false' : ''));
        setVal('sf-vis-live-enabled', v.live_vision_enabled === true ? 'true' : (v.live_vision_enabled === false ? 'false' : ''));
        setVal('sf-vis-live-profile', v.live_reactivity_profile || '');
        loadVisionPresetsForF3().then(() => {
            setVal('sf-vis-preset-select', v.vision_preset_id || '');
            window.sfUpdateVisionSummary();
        });
        window.sfUpdateVisionSummary();
    }

    const VISION_KEYS = [
        'vision_preset_id',
        'vision_enabled',
        'bridge_mode',
        'inspection_prompt_preset',
        'anti_hallucination_guard_enabled',
        'live_vision_enabled',
        'live_reactivity_profile',
    ];

    function installWrappers() {
        ensureVisionSectionInPresetManager();

        if (typeof window.sfCollectUIState === 'function' && !window.sfCollectUIState._visWrapped) {
            const origCollect = window.sfCollectUIState;
            const wrappedCollect = function () {
                const state = origCollect.apply(this, arguments) || {};
                state.vision = readVisionFromUI();
                return state;
            };
            wrappedCollect._visWrapped = true;
            window.sfCollectUIState = wrappedCollect;
        }

        if (typeof window.sfApplySoulToUI === 'function' && !window.sfApplySoulToUI._visWrapped) {
            const origApply = window.sfApplySoulToUI;
            const wrappedApply = async function (soul) {
                const res = await origApply.apply(this, arguments);
                writeVisionToUI(soul?.vision || {});
                return res;
            };
            wrappedApply._visWrapped = true;
            window.sfApplySoulToUI = wrappedApply;
        }

        if (typeof window.sfApplySessionOverridesToUI === 'function' && !window.sfApplySessionOverridesToUI._visWrapped) {
            const origSession = window.sfApplySessionOverridesToUI;
            const wrappedSession = async function (sessionCfg) {
                const res = await origSession.apply(this, arguments);
                if (sessionCfg && sessionCfg.vision) {
                    writeVisionToUI(sessionCfg.vision);
                }
                return res;
            };
            wrappedSession._visWrapped = true;
            window.sfApplySessionOverridesToUI = wrappedSession;
        }

        if (typeof window.sfComputeDiff === 'function' && !window.sfComputeDiff._visWrapped) {
            const origDiff = window.sfComputeDiff;
            const wrappedDiff = function () {
                const diff = origDiff.apply(this, arguments) || { total: 0 };
                const baseVis = window.sfState?.baselineState?.vision || {};
                const currVis = readVisionFromUI();
                let changed = false;
                for (const k of VISION_KEYS) {
                    const a = currVis[k] ?? null;
                    const b = baseVis[k] ?? null;
                    if (a !== b) {
                        changed = true;
                        diff.total = (diff.total || 0) + 1;
                    }
                }
                diff.vision = changed;
                const dot = document.getElementById('sf-dot-vision');
                if (dot) dot.style.display = changed ? 'inline-block' : 'none';
                return diff;
            };
            wrappedDiff._visWrapped = true;
            window.sfComputeDiff = wrappedDiff;
        }
    }

    try {
        if (typeof BroadcastChannel !== 'undefined') {
            const ch = new BroadcastChannel('hecos_vision_sync');
            ch.onmessage = (ev) => {
                if (ev && ev.data && ev.data.type === 'vision_presets_changed') {
                    loadVisionPresetsForF3();
                }
            };
        }
    } catch (_) {}
    window.addEventListener('hecos:vision_presets_changed', () => loadVisionPresetsForF3());

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => setTimeout(installWrappers, 100));
    } else {
        setTimeout(installWrappers, 100);
    }
})();
