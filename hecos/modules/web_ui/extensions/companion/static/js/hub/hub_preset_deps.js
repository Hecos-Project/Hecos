/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_preset_deps.js
 * Preset dependency banners, installed Event Packs chips, and HPM package installation flows.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    NS._notifyPresetManagerSync = function () {
        try {
            if (typeof BroadcastChannel !== 'undefined') {
                const ch = new BroadcastChannel('hecos_companion_sync');
                ch.postMessage({ type: 'companion_presets_changed', ts: Date.now() });
                ch.close();
            }
        } catch (_) {}
    };

    NS._renderDependencyBanner = function (opts) {
        const banner = document.getElementById('cmp-preset-dep-banner');
        if (!banner) return;
        const esc = NS.escHtml;
        if (!opts) {
            banner.style.display = 'none';
            banner.innerHTML = '';
            return;
        }
        const rep = opts.dependency_report || {};
        const presetId = opts.preset_id || '';
        const presetName = opts.preset_name || rep.preset_name || presetId;

        if (opts.requires_dependencies) {
            const missingAll = []
                .concat((rep.missing_flow_packs || rep.missing_event_packs || []).map((x) => ({ ...x, labelKind: 'Flow Pack' })))
                .concat((rep.missing_plugins || []).map((x) => ({ ...x, labelKind: 'Plugin' })));
            const itemsHtml = missingAll.map((m) =>
                `<span class="cmp-dep-chip"><i class="fas fa-cube"></i> ${esc(m.labelKind)}: <strong>${esc(m.name || m.id)}</strong>${m.version ? ` v${esc(m.version)}` : ''}</span>`
            ).join('');
            const canAuto = missingAll.length > 0 && missingAll.every((m) => m.installable_from_store);
            const missingTopics = (rep.missing_topics || []).length
                ? `<div style="font-size:0.78rem; color:var(--muted); margin-top:4px;">Missing event topics: <code>${rep.missing_topics.map(esc).join(', ')}</code></div>`
                : '';

            banner.className = 'cmp-preset-dep-banner is-missing';
            banner.style.display = 'flex';
            banner.innerHTML = `
                <div class="cmp-dep-info">
                    <strong><i class="fas fa-puzzle-piece"></i> Preset "${esc(presetName)}" requires missing HPM modules</strong>
                    <div class="cmp-dep-chips">${itemsHtml}</div>
                    ${missingTopics}
                </div>
                <div class="cmp-dep-actions">
                    ${canAuto ? `<button type="button" class="btn btn-sm btn-primary" onclick="window.companionInstallPresetDeps('${esc(presetId)}', this)">
                        <i class="fas fa-download"></i> Install Missing Packs &amp; Apply
                    </button>` : ''}
                    <button type="button" class="btn btn-sm btn-secondary" onclick="window.companionApplyPreset('${esc(presetId)}', true)">
                        Apply Anyway
                    </button>
                    <button type="button" class="btn btn-sm btn-secondary" onclick="window.companionDismissDepBanner()">
                        Cancel
                    </button>
                </div>`;
            return;
        }

        const em = rep.emergency_suggestion;
        if (em && em.needs_prompt) {
            const libInstalled = Boolean(em.library_installed);
            const libName = em.library_name || 'Emergency Numbers Pack';
            const subtitle = libInstalled
                ? `Your Address Book has no Public Emergency Pack yet. Load <strong>${esc(em.flag)} ${esc(em.label)}</strong>?`
                : `Your Address Book has no Public Emergency Pack yet. Install the <strong>${esc(libName)}</strong> library from Store and load <strong>${esc(em.recommended_code)}</strong> numbers (or install manually in <em>Module Manager &rarr; Store</em> / add custom numbers in Address Book).`;
            const primaryBtn = libInstalled
                ? `<button type="button" class="btn btn-sm btn-primary" onclick="window.companionAcceptSuggestedEmergency('${esc(em.recommended_code)}')">
                        <i class="fas fa-kit-medical"></i> Load ${esc(em.recommended_code)} Pack
                   </button>`
                : (em.library_in_store
                    ? `<button type="button" class="btn btn-sm btn-primary" onclick="window.companionInstallEmergencyLibAndSeed('${esc(em.recommended_code)}', this)">
                            <i class="fas fa-download"></i> Install Library &amp; Load ${esc(em.recommended_code)}
                       </button>`
                    : `<button type="button" class="btn btn-sm btn-primary" onclick="window.companionOpenAddressBook('public')">
                            <i class="fas fa-address-book"></i> Open Address Book
                       </button>`);
            banner.className = 'cmp-preset-dep-banner is-suggestion';
            banner.style.display = 'flex';
            banner.innerHTML = `
                <div class="cmp-dep-info">
                    <strong><i class="fas fa-kit-medical" style="color:var(--red,#ef4444);"></i> Regional Emergency Numbers Recommended</strong>
                    <div style="font-size:0.81rem; color:var(--muted); margin-top:2px;">
                        ${subtitle}
                    </div>
                </div>
                <div class="cmp-dep-actions">
                    ${primaryBtn}
                    <button type="button" class="btn btn-sm btn-secondary" onclick="window.companionDismissDepBanner()">
                        Later
                    </button>
                </div>`;
            return;
        }

        banner.style.display = 'none';
        banner.innerHTML = '';
    };

    NS.renderInstalledEventPacks = function (packs, flowsSummary) {
        const row = document.getElementById('cmp-installed-epacks-row');
        if (!row) return;
        const arr = Array.isArray(packs) ? packs : [];
        const summ = (flowsSummary && typeof flowsSummary === 'object') ? flowsSummary : null;
        const packsCount = summ ? Number(summ.packs_count ?? arr.length) : arr.length;
        const studioTotal = summ ? Number(summ.studio_flows_total || 0) : 0;
        const studioPure = summ ? Number(summ.studio_pure_flows || 0) : 0;

        // Compute exact Core / Pack / Custom breakdown matching the rules matrix
        const cfg = NS.getConfig && NS.getConfig();
        const rules = (cfg && cfg.rules) || {};
        const catalog = (NS.getCatalog && NS.getCatalog()) || {};
        const ruleTopics = Object.keys(rules);

        let cmpRulesTotal = summ && summ.companion_rules_total !== undefined
            ? Number(summ.companion_rules_total)
            : ruleTopics.length;
        let cmpRulesEnabled = summ && summ.companion_rules_enabled !== undefined
            ? Number(summ.companion_rules_enabled)
            : ruleTopics.filter((t) => rules[t] && rules[t].enabled).length;

        let coreCount = 0;
        let packCount = 0;
        let customCount = 0;
        if (summ && summ.companion_core_count !== undefined) {
            coreCount = Number(summ.companion_core_count || 0);
            packCount = Number(summ.companion_pack_count || 0);
            customCount = Number(summ.companion_custom_count || 0);
        } else if (ruleTopics.length > 0) {
            ruleTopics.forEach((t) => {
                const meta = catalog[t] || {};
                if (meta.source_pack_id) packCount += 1;
                else if (meta.is_builtin === false) customCount += 1;
                else coreCount += 1;
            });
        } else {
            packCount = arr.reduce((acc, p) => acc + Number(p.companion_flows_count ?? p.events_count ?? p.flows_count ?? 0), 0);
        }

        if (!packsCount && !studioTotal && !cmpRulesTotal) {
            row.style.display = 'none';
            row.innerHTML = '';
            return;
        }

        const breakdownParts = [];
        if (coreCount > 0) breakdownParts.push(`${coreCount} Core`);
        if (packCount > 0) {
            breakdownParts.push(packsCount > 0
                ? `${packCount} from ${packsCount} Pack${packsCount === 1 ? '' : 's'}`
                : `${packCount} Pack`);
        }
        if (customCount > 0) breakdownParts.push(`${customCount} Custom`);
        const breakdownHtml = breakdownParts.length
            ? `<span class="cmp-epacks-breakdown">(${breakdownParts.join(' &middot; ')})</span>`
            : '';

        const cmpGroupHtml = cmpRulesTotal > 0
            ? `<span class="cmp-epacks-group">
                   <span class="cmp-scope-stat-pill is-companion" id="cmp-scope-stat-companion"
                         title="${cmpRulesTotal} total rules in Proactive Companion (${cmpRulesEnabled} armed / ${Math.max(0, cmpRulesTotal - cmpRulesEnabled)} disabled)">
                       <i class="fas fa-brain"></i> <strong>${cmpRulesTotal}</strong> Companion
                   </span>
                   ${breakdownHtml}
               </span>`
            : '';

        const pureGroupHtml = studioTotal > 0
            ? `<span class="cmp-epacks-group">
                   <span class="cmp-scope-stat-pill is-pure" id="cmp-scope-stat-pure"
                         title="${studioPure} Pure / Stealth flows running only in Hecos Flows (${studioTotal} total flows)">
                       <i class="fas fa-diagram-project"></i> <strong>${studioPure}</strong> Pure Flows
                   </span>
               </span>`
            : '';

        row.style.display = 'flex';
        row.innerHTML = `
            <div class="cmp-epacks-left">
                ${cmpGroupHtml}
                ${pureGroupHtml}
            </div>
            <div class="cmp-epacks-actions">
                <a href="/flows" target="_blank" class="btn btn-sm btn-secondary cmp-epacks-link-btn"
                   title="Open visual node editor (/flows)">
                    <i class="fas fa-external-link-alt"></i> Visual Editor
                </a>
            </div>`;
    };

    window.companionDismissDepBanner = function () {
        NS._renderDependencyBanner(null);
        const sel = document.getElementById('cmp-active-preset-select');
        const cfg = NS.getConfig && NS.getConfig();
        if (sel && cfg && cfg.active_companion_preset) {
            sel.value = cfg.active_companion_preset;
        }
    };

    window.companionAcceptSuggestedEmergency = async function (code) {
        await window.companionSeedEmergencyPackFromHub(code);
        NS._renderDependencyBanner(null);
    };

    window.companionInstallEmergencyLibAndSeed = async function (code, btnEl) {
        const origHtml = btnEl ? btnEl.innerHTML : '';
        if (btnEl) {
            btnEl.disabled = true;
            btnEl.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Installing Library...';
        }
        try {
            NS.showStatus('Installing Emergency Numbers Pack HPM library from Store...', false);
            const res = await fetch('/api/contacts/emergency-packs/install-library', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({}),
            });
            const data = await res.json();
            if (!res.ok || !data.ok) {
                throw new Error(data.error || 'Library install failed');
            }
            if (code) {
                await window.companionSeedEmergencyPackFromHub(code);
            } else {
                await NS.refreshAddressBookEmergencyBridge();
            }
            NS._renderDependencyBanner(null);
        } catch (err) {
            NS.showStatus('Emergency Library install failed: ' + err.message, true);
            if (btnEl) {
                btnEl.disabled = false;
                btnEl.innerHTML = origHtml;
            }
        }
    };

    window.companionInstallEmergencyLibraryFromHub = async function (btnEl) {
        await window.companionInstallEmergencyLibAndSeed('', btnEl);
    };

    window.companionInstallPresetDeps = async function (presetId, btnEl) {
        const origHtml = btnEl ? btnEl.innerHTML : '';
        if (btnEl) {
            btnEl.disabled = true;
            btnEl.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Installing...';
        }
        NS.showStatus(`Installing required HPM packages for '${presetId}'...`, false);
        try {
            const res = await fetch('/api/ext/companion/presets/install-deps', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ preset_id: presetId, apply_after: true }),
            });
            const data = await res.json();
            if (!res.ok || !data.ok) {
                throw new Error(data.error || 'Dependency installation failed');
            }
            if (typeof NS.applyFullServerPayload === 'function') {
                NS.applyFullServerPayload(data);
            }
            const installedList = (data.installed || []).join(', ');
            NS.showStatus(`✓ Installed [${installedList}] & activated preset!`, false);
            NS.showToast(`Flow Pack installed: ${installedList}`, false);
            NS._renderDependencyBanner(data.dependency_report ? { preset_id: presetId, dependency_report: data.dependency_report } : null);
            NS._notifyPresetManagerSync();
        } catch (err) {
            NS.showStatus('Install failed: ' + err.message, true);
            if (btnEl) {
                btnEl.disabled = false;
                btnEl.innerHTML = origHtml;
            }
        }
    };
})();
