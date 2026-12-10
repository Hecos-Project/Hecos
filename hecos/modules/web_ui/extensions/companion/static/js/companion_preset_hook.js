/* hecos/modules/web_ui/extensions/companion/static/js/companion_preset_hook.js
 * Modular, non-invasive Global Preset Manager integration for Proactive Companion.
 * Injects a collapsible per-preset override section into #preset-manager-panel and
 * wraps sfCollectUIState / sfApplySoulToUI / sfApplySessionOverridesToUI / sfComputeDiff.
 */
(function () {
    'use strict';
    if (window._hecosCompanionPresetHookLoaded) return;
    window._hecosCompanionPresetHookLoaded = true;

    let _cachedPresets = null;
    let _cachedCompanionPresets = null;
    let _hubStatus = { enabled: true, session_paused: false, active_companion_preset: 'hecos_default' };

    async function loadPresetsAndStatus() {
        const sel = document.getElementById('sf-cmp-dedicated-preset');
        const rulesPresetSel = document.getElementById('sf-cmp-rules-preset');
        try {
            const res = await fetch('/api/ext/companion/config');
            const data = await res.json();
            if (res.ok && data.ok) {
                if (Array.isArray(data.presets)) _cachedPresets = data.presets;
                if (Array.isArray(data.companion_presets)) _cachedCompanionPresets = data.companion_presets;
                if (data.status) {
                    _hubStatus.enabled = Boolean(data.status.enabled);
                    _hubStatus.session_paused = Boolean(data.status.session_paused);
                    _hubStatus.active_companion_preset = data.status.active_companion_preset || 'hecos_default';
                    const dndCb = document.getElementById('sf-cmp-dnd-switch');
                    if (dndCb) dndCb.checked = _hubStatus.session_paused;
                }
            }
        } catch (_) {
            if (!_cachedPresets) _cachedPresets = [];
            if (!_cachedCompanionPresets) _cachedCompanionPresets = [];
        }
        if (rulesPresetSel) {
            const curVal = rulesPresetSel.value;
            rulesPresetSel.innerHTML = '<option value="">Inherit Central Hub Companion Preset</option>';
            (_cachedCompanionPresets || []).forEach((cp) => {
                const opt = document.createElement('option');
                opt.value = cp.id;
                const tag = cp.is_builtin ? '' : ' [Custom]';
                opt.textContent = `${cp.name}${tag} (${cp.rules_active}/${cp.rules_total} rules)`;
                rulesPresetSel.appendChild(opt);
            });
            if (curVal) rulesPresetSel.value = curVal;
        }
        if (sel) {
            const currentVal = sel.value;
            sel.innerHTML = '<option value="">Inherit Central Hub / Use This Preset</option>';
            (_cachedPresets || []).forEach((p) => {
                const opt = document.createElement('option');
                opt.value = p.id;
                opt.textContent = p.name + (p.backend_type ? ` (${p.backend_type})` : '');
                sel.appendChild(opt);
            });
            if (currentVal) sel.value = currentVal;
        }
        window.sfUpdateCompanionSummary();
    }

    function ensureCompanionSectionInPresetManager() {
        if (document.getElementById('sf-companion-section')) return;
        const body = document.querySelector('#preset-manager-panel .sf-body');
        if (!body) return;

        const sec = document.createElement('div');
        sec.id = 'sf-companion-section';
        sec.className = 'sf-section';
        sec.innerHTML = `
            <div class="sf-section-header" style="justify-content: space-between;">
                <span><i class="hecos-brand-glyph" aria-hidden="true" style="display:inline-block;width:1.12em;height:1.12em;vertical-align:-0.16em;margin-right:4px;background-color:currentColor;-webkit-mask:url('/assets/Hecos_Logo_SQR_NBG_LogoOnly.png') center/contain no-repeat;mask:url('/assets/Hecos_Logo_SQR_NBG_LogoOnly.png') center/contain no-repeat;"></i> PROACTIVE COMPANION</span>
                <div style="display: flex; gap: 8px; align-items: center;">
                    <span id="sf-companion-summary-pill" class="sf-inline-summary">Inherit Hub</span>
                    <button type="button" class="sf-drawer-toggle" id="sf-toggle-companion-btn"
                        onclick="window.sfToggleDrawer('sf-companion-drawer', this)" title="Configure Proactive Companion switches and preset overrides">
                        <i class="fas fa-sliders-h sf-drawer-icon"></i>
                        <span>Fine Tuning</span>
                        <i class="fas fa-chevron-right sf-drawer-chevron"></i>
                        <span id="sf-dot-companion" class="sf-mod-dot" style="display:none;"></span>
                    </button>
                </div>
            </div>
            <div id="sf-companion-drawer" class="sf-drawer" style="display: none;">
                <div style="display: flex; flex-direction: column; gap: 8px; margin-top: 8px;">
                    <!-- Primary Companion Switch (mirrors Function Calling Tools switch in PAYLOAD & TOOLS CONTROL) -->
                    <label class="sf-toggle-row">
                        <div class="sf-toggle-info">
                            <div class="sf-toggle-icon">
                                <i class="hecos-brand-glyph" aria-hidden="true" style="display:inline-block;width:1.15em;height:1.15em;background-color:currentColor;-webkit-mask:url('/assets/Hecos_Logo_SQR_NBG_LogoOnly.png') center/contain no-repeat;mask:url('/assets/Hecos_Logo_SQR_NBG_LogoOnly.png') center/contain no-repeat;"></i>
                            </div>
                            <div class="sf-toggle-text">
                                <span class="sf-toggle-title">
                                    Proactive Companion (Preset / Chat)
                                    <span class="sf-toggle-badge" id="sf-cmp-state-badge">Inherit Hub</span>
                                </span>
                                <span class="sf-toggle-desc">Enable or mute proactive announcements for this chat/preset (Global Built-in module ON/OFF remains in Module Manager).</span>
                            </div>
                        </div>
                        <div class="sf-switch">
                            <input type="checkbox" id="sf-cmp-active-switch" checked onchange="window.sfOnCompanionActiveSwitch(this.checked)">
                            <span class="sf-slider"></span>
                        </div>
                    </label>

                    <!-- Session DND Pause Switch (immediate live toggle) -->
                    <label class="sf-toggle-row">
                        <div class="sf-toggle-info">
                            <div class="sf-toggle-icon"><i class="fas fa-moon"></i></div>
                            <div class="sf-toggle-text">
                                <span class="sf-toggle-title">
                                    Session Do Not Disturb (DND)
                                    <span class="sf-toggle-badge" id="sf-cmp-dnd-badge">Live</span>
                                </span>
                                <span class="sf-toggle-desc">Temporarily pause spontaneous voice/toast alerts for this running session without changing the saved Preset.</span>
                            </div>
                        </div>
                        <div class="sf-switch">
                            <input type="checkbox" id="sf-cmp-dnd-switch" onchange="window.sfOnCompanionDndSwitch(this.checked)">
                            <span class="sf-slider"></span>
                        </div>
                    </label>
                </div>

                <div class="sf-controls-row" style="margin-top: 10px;">
                    <div class="sf-control-group" style="flex: 1;">
                        <label><i class="fas fa-layer-group" style="color:var(--accent);margin-right:4px;"></i>Companion Rules Preset (Events &amp; Care Pack)</label>
                        <select id="sf-cmp-rules-preset" class="form-control" onchange="window.sfUpdateCompanionSummary(); window.sfDirty()">
                            <option value="">Inherit Central Hub Companion Preset</option>
                        </select>
                    </div>
                </div>

                <div class="sf-controls-row" style="margin-top: 10px;">
                    <div class="sf-control-group" style="flex: 1;">
                        <label>Preset Override Policy</label>
                        <select id="sf-cmp-enabled" class="form-control" onchange="window.sfSyncCompanionSwitchFromSelect(); window.sfDirty()">
                            <option value="">Inherit Central Hub Switch</option>
                            <option value="true">Force Active (ON)</option>
                            <option value="false">Force Muted (OFF)</option>
                        </select>
                    </div>
                    <div class="sf-control-group" style="flex: 1;">
                        <label>Autonomy Profile Override</label>
                        <select id="sf-cmp-profile" class="form-control" onchange="window.sfUpdateCompanionSummary(); window.sfDirty()">
                            <option value="">Inherit Central Hub Profile</option>
                            <option value="hecos">Hecos Native (Balanced Companion)</option>
                            <option value="silent">Silent</option>
                            <option value="teletraan">Teletraan-1 (Sentinel)</option>
                            <option value="jarvis">J.A.R.V.I.S. (Operational)</option>
                            <option value="kitt">K.I.T.T. (Voice &amp; Defense)</option>
                            <option value="synergy">Synergy (Empathetic)</option>
                        </select>
                    </div>
                </div>
                <div class="sf-controls-row" style="margin-top: 10px;">
                    <div class="sf-control-group" style="flex: 1;">
                        <label>Dedicated Voice/Brain Preset Override</label>
                        <select id="sf-cmp-dedicated-preset" class="form-control" onchange="window.sfUpdateCompanionSummary(); window.sfDirty()">
                            <option value="">Inherit Central Hub / Use This Preset</option>
                        </select>
                    </div>
                    <div class="sf-control-group" style="flex: 1;">
                        <label>Address User As</label>
                        <input type="text" id="sf-cmp-address" class="form-control" placeholder="Inherit (e.g. Admin)" onchange="window.sfDirty()">
                    </div>
                </div>
                <div class="sf-controls-row" style="margin-top: 10px;">
                    <div class="sf-control-group" style="flex: 1;">
                        <label>Proactive Personality Directives (Optional)</label>
                        <textarea id="sf-cmp-instructions" class="form-control" rows="2" placeholder="Custom tone/instructions for spontaneous alerts when this preset is active..." onchange="window.sfDirty()"></textarea>
                    </div>
                </div>
            </div>
        `;
        // Insert directly after PAYLOAD & TOOLS CONTROL (right before QUICK TEST LAB) if present
        const labSec = body.querySelector('.sf-lab-section');
        if (labSec) body.insertBefore(sec, labSec);
        else body.appendChild(sec);
        loadPresetsAndStatus();
    }

    window.sfOnCompanionActiveSwitch = function (checked) {
        const sel = document.getElementById('sf-cmp-enabled');
        if (sel) sel.value = checked ? 'true' : 'false';
        window.sfUpdateCompanionSummary();
        if (typeof window.sfDirty === 'function') window.sfDirty();
    };

    window.sfSyncCompanionSwitchFromSelect = function () {
        const en = document.getElementById('sf-cmp-enabled')?.value || '';
        const sw = document.getElementById('sf-cmp-active-switch');
        if (sw) sw.checked = (en === 'false') ? false : Boolean(_hubStatus.enabled);
        window.sfUpdateCompanionSummary();
    };

    window.sfOnCompanionDndSwitch = async function (paused) {
        try {
            const res = await fetch('/api/ext/companion/toggle', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ session_paused: Boolean(paused) }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                _hubStatus.enabled = Boolean(data.enabled);
                _hubStatus.session_paused = Boolean(data.session_paused);
                window.sfUpdateCompanionSummary();
                if (typeof window.companionSyncTopbarPill === 'function') {
                    window.companionSyncTopbarPill({
                        enabled: _hubStatus.enabled,
                        session_paused: _hubStatus.session_paused,
                    });
                }
            }
        } catch (_) {}
    };

    window.sfUpdateCompanionSummary = function () {
        const en = document.getElementById('sf-cmp-enabled')?.value || '';
        const rulesPack = document.getElementById('sf-cmp-rules-preset')?.value || '';
        const prof = document.getElementById('sf-cmp-profile')?.value || '';
        const ded = document.getElementById('sf-cmp-dedicated-preset')?.value || '';
        const pill = document.getElementById('sf-companion-summary-pill');
        const badge = document.getElementById('sf-cmp-state-badge');
        const sw = document.getElementById('sf-cmp-active-switch');

        const packObj = (_cachedCompanionPresets || []).find((cp) => cp.id === rulesPack);
        const packShort = packObj ? packObj.name.split('(')[0].trim() : rulesPack;

        if (sw) sw.checked = (en === 'false') ? false : Boolean(en === 'true' || _hubStatus.enabled);
        if (badge) {
            badge.textContent = en === 'false' ? 'Forced OFF' : (en === 'true' ? 'Forced ON' : 'Inherit Hub');
        }

        if (pill) {
            if (en === 'false') {
                pill.textContent = 'Companion OFF';
            } else if (_hubStatus.session_paused) {
                pill.textContent = 'Companion DND';
            } else if (packShort) {
                pill.textContent = 'ON · ' + packShort;
            } else if (prof) {
                pill.textContent = 'ON · ' + prof.toUpperCase() + (ded ? ' + Preset' : '');
            } else if (ded) {
                pill.textContent = 'ON · Custom Preset';
            } else if (en === 'true') {
                pill.textContent = 'Companion ON';
            } else {
                pill.textContent = _hubStatus.enabled ? 'Companion ON · Hub' : 'Companion OFF · Hub';
            }
        }

        if (typeof window.companionSyncTopbarPill === 'function') {
            window.companionSyncTopbarPill({
                preset_override: en === '' ? null : (en === 'true'),
                session_paused: _hubStatus.session_paused,
            });
        }
    };

    function readCompanionFromUI() {
        ensureCompanionSectionInPresetManager();
        const enRaw = document.getElementById('sf-cmp-enabled')?.value || '';
        const packRaw = document.getElementById('sf-cmp-rules-preset')?.value || '';
        const profRaw = document.getElementById('sf-cmp-profile')?.value || '';
        const dedRaw = document.getElementById('sf-cmp-dedicated-preset')?.value || '';
        const addrRaw = (document.getElementById('sf-cmp-address')?.value || '').trim();
        const instRaw = (document.getElementById('sf-cmp-instructions')?.value || '').trim();
        return {
            proactive_enabled: enRaw === '' ? null : (enRaw === 'true'),
            companion_preset_id: packRaw === '' ? null : packRaw,
            autonomy_profile: profRaw === '' ? null : profRaw,
            dedicated_preset_id: dedRaw === '' ? null : dedRaw,
            address_user_as: addrRaw === '' ? null : addrRaw,
            proactive_instructions: instRaw === '' ? null : instRaw,
        };
    }

    function writeCompanionToUI(cmpObj) {
        ensureCompanionSectionInPresetManager();
        const c = cmpObj || {};
        const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v; };
        setVal('sf-cmp-enabled', c.proactive_enabled === true ? 'true' : (c.proactive_enabled === false ? 'false' : ''));
        setVal('sf-cmp-profile', c.autonomy_profile || '');
        loadPresetsAndStatus().then(() => {
            setVal('sf-cmp-rules-preset', c.companion_preset_id || '');
            setVal('sf-cmp-dedicated-preset', c.dedicated_preset_id || '');
            window.sfUpdateCompanionSummary();
        });
        setVal('sf-cmp-address', c.address_user_as || '');
        setVal('sf-cmp-instructions', c.proactive_instructions || '');
        window.sfUpdateCompanionSummary();
    }

    function installWrappers() {
        ensureCompanionSectionInPresetManager();

        if (typeof window.sfCollectUIState === 'function' && !window.sfCollectUIState._cmpWrapped) {
            const origCollect = window.sfCollectUIState;
            const wrappedCollect = function () {
                const state = origCollect.apply(this, arguments) || {};
                state.companion = readCompanionFromUI();
                return state;
            };
            wrappedCollect._cmpWrapped = true;
            window.sfCollectUIState = wrappedCollect;
        }

        if (typeof window.sfApplySoulToUI === 'function' && !window.sfApplySoulToUI._cmpWrapped) {
            const origApply = window.sfApplySoulToUI;
            const wrappedApply = async function (soul) {
                const res = await origApply.apply(this, arguments);
                writeCompanionToUI(soul?.companion || {});
                return res;
            };
            wrappedApply._cmpWrapped = true;
            window.sfApplySoulToUI = wrappedApply;
        }

        if (typeof window.sfApplySessionOverridesToUI === 'function' && !window.sfApplySessionOverridesToUI._cmpWrapped) {
            const origSession = window.sfApplySessionOverridesToUI;
            const wrappedSession = async function (sessionCfg) {
                const res = await origSession.apply(this, arguments);
                if (sessionCfg && sessionCfg.companion) {
                    writeCompanionToUI(sessionCfg.companion);
                }
                return res;
            };
            wrappedSession._cmpWrapped = true;
            window.sfApplySessionOverridesToUI = wrappedSession;
        }

        if (typeof window.sfComputeDiff === 'function' && !window.sfComputeDiff._cmpWrapped) {
            const origDiff = window.sfComputeDiff;
            const wrappedDiff = function () {
                const diff = origDiff.apply(this, arguments) || { total: 0 };
                const baseCmp = window.sfState?.baselineState?.companion || {};
                const currCmp = readCompanionFromUI();
                let changed = false;
                for (const k of ['proactive_enabled', 'companion_preset_id', 'autonomy_profile', 'dedicated_preset_id', 'address_user_as', 'proactive_instructions']) {
                    const a = currCmp[k] ?? null;
                    const b = baseCmp[k] ?? null;
                    if (a !== b) {
                        changed = true;
                        diff.total = (diff.total || 0) + 1;
                    }
                }
                diff.companion = changed;
                const dot = document.getElementById('sf-dot-companion');
                if (dot) dot.style.display = changed ? 'inline-block' : 'none';
                return diff;
            };
            wrappedDiff._cmpWrapped = true;
            window.sfComputeDiff = wrappedDiff;
        }
    }

    try {
        if (typeof BroadcastChannel !== 'undefined') {
            const ch = new BroadcastChannel('hecos_companion_sync');
            ch.onmessage = (ev) => {
                if (ev && ev.data && ev.data.type === 'companion_presets_changed') {
                    loadPresetsAndStatus();
                }
            };
        }
    } catch (_) {}

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => setTimeout(installWrappers, 100));
    } else {
        setTimeout(installWrappers, 100);
    }
})();
