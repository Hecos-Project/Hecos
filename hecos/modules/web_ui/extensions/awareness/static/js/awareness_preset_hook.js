/* hecos/modules/web_ui/extensions/awareness/static/js/awareness_preset_hook.js
 * Modular, non-invasive Global Preset Manager integration for Ecosystem Self-Awareness.
 * Injects an optional per-preset override section into #preset-manager-panel and wraps
 * sfCollectUIState / sfApplySoulToUI / sfApplySessionOverridesToUI / sfComputeDiff cleanly.
 */
(function() {
    if (window._hecosAwarenessPresetHookLoaded) return;
    window._hecosAwarenessPresetHookLoaded = true;

    function ensureAwarenessSectionInPresetManager() {
        if (document.getElementById('sf-awareness-section')) return;
        const body = document.querySelector('#preset-manager-panel .sf-body');
        if (!body) return;

        const sec = document.createElement('div');
        sec.id = 'sf-awareness-section';
        sec.className = 'sf-section';
        const tip = (title, text) => `<span class="tooltip-icon sf-help-tip" data-hecos-tip-title="${title}" data-hecos-tip="${text}" aria-label="${text}" onclick="event.preventDefault(); event.stopPropagation();">?</span>`;
        sec.innerHTML = `
            <div class="sf-section-header" style="justify-content: space-between;">
                <span><i class="fas fa-compass"></i> ECOSYSTEM &amp; STORE AWARENESS ${tip('Ecosystem & Store Awareness', 'Per-preset overrides for how Hecos discovers installed modules, disabled packages, and official Store capabilities when solving tasks.')}</span>
                <button type="button" class="sf-drawer-toggle" id="sf-toggle-awareness-btn"
                    onclick="window.sfToggleDrawer('sf-awareness-drawer', this)" title="Configure Repository & Package Self-Awareness for this Preset">
                    <i class="fas fa-box-open sf-drawer-icon"></i>
                    <span id="sf-awareness-summary-pill">Inherit Hub</span>
                    <i class="fas fa-chevron-right sf-drawer-chevron"></i>
                    <span id="sf-dot-awareness" class="sf-mod-dot" style="display:none;"></span>
                </button>
            </div>
            <div id="sf-awareness-drawer" class="sf-drawer" style="display: none;">
                <div class="sf-controls-row" style="margin-top: 10px;">
                    <div class="sf-control-group" style="flex: 1;">
                        <label>Ecosystem Awareness State ${tip('Ecosystem Awareness State', 'Inherit the global Central Hub setting, or force Ecosystem & Store Awareness ON/OFF specifically for this preset.')}</label>
                        <select id="sf-aw-enabled" class="form-control" onchange="window.sfUpdateAwarenessSummary(); window.sfDirty()">
                            <option value="">Inherit Central Hub Default</option>
                            <option value="true">Force Enabled (ON)</option>
                            <option value="false">Force Disabled (OFF)</option>
                        </select>
                    </div>
                    <div class="sf-control-group" style="flex: 1;">
                        <label>Package Acquisition Policy ${tip('Package Acquisition Policy', 'Controls what the AI can do when a task requires an uninstalled Store package: only suggest it, ask for approval, or auto-install trusted signed packages.')}</label>
                        <select id="sf-aw-acq-mode" class="form-control" onchange="window.sfUpdateAwarenessSummary(); window.sfDirty()">
                            <option value="">Inherit Central Hub Default</option>
                            <option value="suggest_only">Suggest Only</option>
                            <option value="ask_approval">Ask Confirmation</option>
                            <option value="auto_trusted_signed">Auto-Install Trusted &amp; Signed</option>
                        </select>
                    </div>
                </div>
                <div class="sf-controls-row" style="margin-top: 10px;">
                    <div class="sf-control-group" style="flex: 1;">
                        <label>Disabled Local Modules Policy ${tip('Disabled Local Modules Policy', 'Decides whether the AI can re-enable an already-installed but disabled local module when needed (Never, Ask Confirmation, or Auto-Enable).')}</label>
                        <select id="sf-aw-enable-disabled" class="form-control" onchange="window.sfUpdateAwarenessSummary(); window.sfDirty()">
                            <option value="">Inherit Central Hub Default</option>
                            <option value="never">Never Auto-Enable</option>
                            <option value="ask_approval">Ask Confirmation</option>
                            <option value="auto">Auto-Enable When Needed</option>
                        </select>
                    </div>
                </div>
            </div>
        `;
        const labSec = body.querySelector('.sf-lab-section');
        if (labSec) body.insertBefore(sec, labSec);
        else body.appendChild(sec);
    }

    window.sfUpdateAwarenessSummary = function() {
        const en = document.getElementById('sf-aw-enabled')?.value || '';
        const acq = document.getElementById('sf-aw-acq-mode')?.value || '';
        const pill = document.getElementById('sf-awareness-summary-pill');
        if (!pill) return;
        if (en === 'false') {
            pill.textContent = 'OFF';
        } else if (acq === 'auto_trusted_signed') {
            pill.textContent = 'Auto-Install';
        } else if (acq === 'ask_approval') {
            pill.textContent = 'Ask Confirm';
        } else if (acq === 'suggest_only') {
            pill.textContent = 'Suggest Only';
        } else if (en === 'true') {
            pill.textContent = 'ON (Hub Policy)';
        } else {
            pill.textContent = 'Inherit Hub';
        }
    };

    function readAwarenessFromUI() {
        ensureAwarenessSectionInPresetManager();
        const enRaw = document.getElementById('sf-aw-enabled')?.value || '';
        const acqRaw = document.getElementById('sf-aw-acq-mode')?.value || '';
        const disRaw = document.getElementById('sf-aw-enable-disabled')?.value || '';
        return {
            enabled: enRaw === '' ? null : (enRaw === 'true'),
            acquisition_mode: acqRaw === '' ? null : acqRaw,
            auto_enable_disabled_packages: disRaw === '' ? null : disRaw
        };
    }

    function writeAwarenessToUI(awObj) {
        ensureAwarenessSectionInPresetManager();
        const aw = awObj || {};
        const enEl = document.getElementById('sf-aw-enabled');
        const acqEl = document.getElementById('sf-aw-acq-mode');
        const disEl = document.getElementById('sf-aw-enable-disabled');
        if (enEl) enEl.value = (aw.enabled === true) ? 'true' : (aw.enabled === false ? 'false' : '');
        if (acqEl) acqEl.value = aw.acquisition_mode || '';
        if (disEl) disEl.value = aw.auto_enable_disabled_packages || '';
        window.sfUpdateAwarenessSummary();
    }

    function installWrappers() {
        ensureAwarenessSectionInPresetManager();

        if (typeof window.sfCollectUIState === 'function' && !window.sfCollectUIState._awWrapped) {
            const origCollect = window.sfCollectUIState;
            const wrappedCollect = function() {
                const state = origCollect.apply(this, arguments) || {};
                state.awareness = readAwarenessFromUI();
                return state;
            };
            wrappedCollect._awWrapped = true;
            window.sfCollectUIState = wrappedCollect;
        }

        if (typeof window.sfApplySoulToUI === 'function' && !window.sfApplySoulToUI._awWrapped) {
            const origApply = window.sfApplySoulToUI;
            const wrappedApply = async function(soul) {
                const res = await origApply.apply(this, arguments);
                writeAwarenessToUI(soul?.awareness || {});
                return res;
            };
            wrappedApply._awWrapped = true;
            window.sfApplySoulToUI = wrappedApply;
        }

        if (typeof window.sfApplySessionOverridesToUI === 'function' && !window.sfApplySessionOverridesToUI._awWrapped) {
            const origSession = window.sfApplySessionOverridesToUI;
            const wrappedSession = async function(sessionCfg) {
                const res = await origSession.apply(this, arguments);
                if (sessionCfg && sessionCfg.awareness) {
                    writeAwarenessToUI(sessionCfg.awareness);
                }
                return res;
            };
            wrappedSession._awWrapped = true;
            window.sfApplySessionOverridesToUI = wrappedSession;
        }

        if (typeof window.sfComputeDiff === 'function' && !window.sfComputeDiff._awWrapped) {
            const origDiff = window.sfComputeDiff;
            const wrappedDiff = function() {
                const diff = origDiff.apply(this, arguments) || { total: 0 };
                const baseAw = window.sfState?.baselineState?.awareness || {};
                const currAw = readAwarenessFromUI();
                let awChanged = false;
                for (const k of ['enabled', 'acquisition_mode', 'auto_enable_disabled_packages']) {
                    const a = currAw[k] ?? null;
                    const b = baseAw[k] ?? null;
                    if (a !== b) {
                        awChanged = true;
                        diff.total = (diff.total || 0) + 1;
                    }
                }
                diff.awareness = awChanged;
                const dot = document.getElementById('sf-dot-awareness');
                if (dot) dot.style.display = awChanged ? 'inline-block' : 'none';
                return diff;
            };
            wrappedDiff._awWrapped = true;
            window.sfComputeDiff = wrappedDiff;
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => setTimeout(installWrappers, 80));
    } else {
        setTimeout(installWrappers, 80);
    }
})();
