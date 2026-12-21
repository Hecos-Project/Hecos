/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_preset_io.js
 * Privacy-sanitized Companion Preset Pack .json Export and Import.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    window.companionExportPresetPack = async function () {
        const stripCb = document.getElementById('cmp-export-strip-phones');
        const stripPhones = stripCb ? stripCb.checked : true;
        try {
            if (typeof window.companionSaveConfig === 'function') {
                await window.companionSaveConfig({ silent: true });
            }
            const url = `/api/ext/companion/presets/__current__/export?strip_phones=${stripPhones ? '1' : '0'}`;
            const res = await fetch(url);
            const data = await res.json();
            if (!res.ok || !data.ok || !data.pack) {
                NS.showStatus('Export failed: ' + (data.error || 'Unknown error'), true);
                return;
            }
            const blob = new Blob([JSON.stringify(data.pack, null, 2)], { type: 'application/json' });
            const a = document.createElement('a');
            a.href = URL.createObjectURL(blob);
            a.download = data.filename || 'hecos_companion_pack.json';
            document.body.appendChild(a);
            a.click();
            setTimeout(() => {
                URL.revokeObjectURL(a.href);
                a.remove();
            }, 250);
            NS.showStatus(`✓ Exported ${data.filename} (${stripPhones ? 'personal phone numbers sanitized' : 'full contacts included'}).`, false);
        } catch (err) {
            NS.showStatus('Export error: ' + err, true);
        }
    };

    window.companionTriggerImportPack = function () {
        const input = document.getElementById('cmp-import-pack-input');
        if (input) {
            input.value = '';
            input.click();
        }
    };

    window.companionHandleImportPackFile = async function (fileInput) {
        const file = fileInput && fileInput.files && fileInput.files[0];
        if (!file) return;
        try {
            const rawText = await file.text();
            const parsed = JSON.parse(rawText);
            const res = await fetch('/api/ext/companion/presets/import', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ pack: parsed, overwrite: false, apply_now: true }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                if (typeof NS.applyFullServerPayload === 'function') {
                    NS.applyFullServerPayload(data);
                }
                const nm = (data.imported_preset && data.imported_preset.name) || file.name;
                if (data.requires_dependencies && data.dependency_report) {
                    NS._renderDependencyBanner({
                        requires_dependencies: true,
                        preset_id: data.imported_preset.id,
                        preset_name: nm,
                        dependency_report: data.dependency_report,
                    });
                    NS.showStatus(`Imported '${nm}' — install missing HPM packages to activate.`, true);
                } else {
                    NS._renderDependencyBanner(
                        data.dependency_report ? { preset_id: data.imported_preset.id, dependency_report: data.dependency_report } : null
                    );
                    NS.showStatus(`✓ Imported & activated Companion Pack: ${nm}`, false);
                    NS.showToast(`Imported pack: ${nm}`, false);
                }
                if (typeof NS._notifyPresetManagerSync === 'function') {
                    NS._notifyPresetManagerSync();
                }
            } else {
                NS.showStatus('Import rejected: ' + (data.error || 'Invalid pack format'), true);
            }
        } catch (err) {
            NS.showStatus('Import failed: ' + err, true);
        }
    };
})();
