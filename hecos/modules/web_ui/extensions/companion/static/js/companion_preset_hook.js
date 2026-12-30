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
                const tag = cp.is_builtin ? 'Built-in' : 'Custom';
                opt.textContent = cp.name;
                opt.title = `${cp.name} [${tag} · ${cp.rules_active}/${cp.rules_total} rules]${cp.description ? '\n' + cp.description : ''}`;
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
        const tip = (title, text) => `<span class="tooltip-icon sf-help-tip" data-hecos-tip-title="${title}" data-hecos-tip="${text}" aria-label="${text}" onclick="event.preventDefault(); event.stopPropagation();">?</span>`;
        sec.innerHTML = `
            <div class="sf-section-header" style="justify-content: space-between;">
                <span><i class="hecos-brand-glyph" aria-hidden="true" style="margin-right:4px;"></i> PROACTIVE COMPANION ${tip('Proactive Companion', 'Per-preset overrides for spontaneous voice/chat alerts, Companion Rules Preset, severity filters, and live Do Not Disturb mode.')}</span>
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
                    <!-- Session DND Pause Switch (immediate live toggle) -->
                    <label class="sf-toggle-row">
                        <div class="sf-toggle-info">
                            <div class="sf-toggle-icon"><i class="fas fa-moon"></i></div>
                            <div class="sf-toggle-text">
                                <span class="sf-toggle-title">
                                    Session Do Not Disturb (DND)
                                    ${tip('Session Do Not Disturb', 'Immediately pauses spontaneous announcements for the current running session only — does not mark the preset as modified.')}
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
                        <label><i class="fas fa-layer-group" style="color:var(--accent);margin-right:4px;"></i>Companion Rules Preset (Events &amp; Care Pack) ${tip('Companion Rules Preset', 'Choose which proactive event rules pack (e.g. Default, Care, Focus, All Modules) is active when using this Global Preset.')}</label>
                        <select id="sf-cmp-rules-preset" class="form-control" onchange="window.sfUpdateCompanionSummary(); window.sfDirty()">
                            <option value="">Inherit Central Hub Companion Preset</option>
                        </select>
                    </div>
                </div>

                <div class="sf-controls-row" style="margin-top: 10px;">
                    <div class="sf-control-group" style="flex: 1;">
                        <label>Preset Override Policy ${tip('Preset Override Policy', 'Select Inherit to follow the Central Hub state, Force Active to enable Companion when this preset is active (requires Built-in module ON), or Force Muted to silence Companion for this preset.')}</label>
                        <select id="sf-cmp-enabled" class="form-control" onchange="window.sfSyncCompanionSwitchFromSelect(); window.sfDirty()">
                            <option value="">Inherit Central Hub Switch</option>
                            <option value="true">Active for This Preset (ON)</option>
                            <option value="false">Muted for This Preset (OFF)</option>
                        </select>
                    </div>
                    <div class="sf-control-group" style="flex: 1;">
                        <label>Minimum Event Severity ${tip('Minimum Event Severity', 'Filter out low-priority Info notifications so only Important warnings or Critical emergencies interrupt this preset.')}</label>
                        <select id="sf-cmp-min-severity" class="form-control" onchange="window.sfUpdateCompanionSummary(); window.sfDirty()">
                            <option value="">Inherit Central Hub Severity</option>
                            <option value="info">All Events (Info, Important &amp; Critical)</option>
                            <option value="important">Important &amp; Critical Only</option>
                            <option value="critical">Critical Emergencies Only</option>
                        </select>
                    </div>
                </div>
                <div class="sf-controls-row" style="margin-top: 10px;">
                    <div class="sf-control-group" style="flex: 1;">
                        <label>Dedicated Voice/Brain Preset Override ${tip('Dedicated Voice/Brain Preset', 'Optionally delegate proactive speech and phrasing to a different Global Preset (e.g. a faster local model/voice) while keeping this preset for main chat.')}</label>
                        <select id="sf-cmp-dedicated-preset" class="form-control" onchange="window.sfUpdateCompanionSummary(); window.sfDirty()">
                            <option value="">Inherit Central Hub / Use This Preset</option>
                        </select>
                    </div>
                    <div class="sf-control-group" style="flex: 1;">
                        <label>Address User As ${tip('Address User As', 'Custom name or nickname Companion uses when addressing you during proactive alerts for this preset.')}</label>
                        <input type="text" id="sf-cmp-address" class="form-control" placeholder="Inherit (e.g. Admin)" onchange="window.sfDirty()">
                    </div>
                </div>
                <div class="sf-controls-row" style="margin-top: 10px;">
                    <div class="sf-control-group" style="flex: 1;">
                        <label>Proactive Soul Directives (Optional) ${tip('Proactive Soul Directives', 'Optional tone or style instructions applied specifically to proactive alerts generated while this Global Preset is active.')}</label>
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

    window.sfSyncCompanionSwitchFromSelect = function () {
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
        const minSev = document.getElementById('sf-cmp-min-severity')?.value || '';
        const ded = document.getElementById('sf-cmp-dedicated-preset')?.value || '';
        const pill = document.getElementById('sf-companion-summary-pill');

        const packObj = (_cachedCompanionPresets || []).find((cp) => cp.id === rulesPack);
        const packShort = packObj ? packObj.name.split('(')[0].trim() : rulesPack;

        if (pill) {
            if (en === 'false') {
                pill.textContent = 'Companion OFF';
            } else if (_hubStatus.session_paused) {
                pill.textContent = 'Companion DND';
            } else if (packShort) {
                pill.textContent = 'ON · ' + packShort;
            } else if (minSev) {
                const sevTag = minSev === 'critical' ? 'Critical Only' : (minSev === 'important' ? 'Important+' : 'All');
                pill.textContent = 'ON · ' + sevTag + (ded ? ' + Preset' : '');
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
        const sevRaw = document.getElementById('sf-cmp-min-severity')?.value || '';
        const dedRaw = document.getElementById('sf-cmp-dedicated-preset')?.value || '';
        const addrRaw = (document.getElementById('sf-cmp-address')?.value || '').trim();
        const instRaw = (document.getElementById('sf-cmp-instructions')?.value || '').trim();
        return {
            proactive_enabled: enRaw === '' ? null : (enRaw === 'true'),
            companion_preset_id: packRaw === '' ? null : packRaw,
            min_severity: sevRaw === '' ? null : sevRaw,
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
        setVal('sf-cmp-min-severity', c.min_severity || '');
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
                for (const k of ['proactive_enabled', 'companion_preset_id', 'min_severity', 'dedicated_preset_id', 'address_user_as', 'proactive_instructions']) {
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
