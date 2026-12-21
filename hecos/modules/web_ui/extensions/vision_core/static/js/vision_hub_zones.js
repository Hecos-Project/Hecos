/* hecos/modules/web_ui/extensions/vision_core/static/js/vision_hub_zones.js
 * Renders & manages False-Positive Masked Zones (created via Ctrl+Click / Ctrl+Drag on Webcam Feed).
 */
(function () {
    'use strict';
    const VC = (window.HecosVisionCoreHub = window.HecosVisionCoreHub || {});

    VC.renderIgnoredZonesList = function (zones) {
        const list = document.getElementById('vc-ignored-zones-list');
        const clearBtn = document.getElementById('vc-clear-ignored-zones-btn');
        if (!list) return;
        const arr = Array.isArray(zones) ? zones : [];
        if (clearBtn) clearBtn.style.display = arr.length ? '' : 'none';
        const esc = VC.escHtml;
        if (!arr.length) {
            list.innerHTML = '<div style="font-size:0.76rem; color:var(--muted);">No masked zones yet. Hold <code>Ctrl+Click</code> (or <code>Ctrl+Drag</code>) on any mirror or ghost reticle in the live Webcam Feed to ignore it.</div>';
            return;
        }
        list.innerHTML = arr.map((z) => {
            const b = Array.isArray(z.norm_bbox) ? z.norm_bbox.map((v) => Math.round(Number(v || 0) * 100) + '%').join(', ') : '';
            const scopes = [
                z.ignore_faces !== false ? 'Faces' : '',
                z.ignore_objects !== false ? 'Objects' : '',
                z.ignore_motion !== false ? 'Motion' : '',
            ].filter(Boolean).join(' · ') || 'None';
            return `
            <div class="vc-custom-cam-row">
                <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                    <strong style="color:#fca5a5;"><i class="fas fa-crosshairs"></i> ${esc(z.label || 'False Positive Zone')}</strong>
                    <span class="vc-badge vc-badge-warn">${esc(scopes)}</span>
                    <code style="color:var(--muted); font-size:0.73rem;">[${esc(b)}]</code>
                    ${z.camera_id ? `<span class="vc-badge vc-badge-info">${esc(z.camera_id)}</span>` : ''}
                </div>
                <button type="button" class="vc-btn-mini vc-btn-danger" onclick="window.vcRemoveIgnoredZone('${esc(z.id)}')" title="Remove this masked zone">
                    <i class="fas fa-trash"></i> Unmask
                </button>
            </div>`;
        }).join('');
    };

    window.vcRemoveIgnoredZone = async function (zoneId) {
        try {
            const res = await fetch(`/api/ext/vision_core/ignored-zones/${encodeURIComponent(zoneId)}`, { method: 'DELETE' });
            const data = await res.json();
            if (!res.ok || !data.ok) {
                VC.toast(data.error || 'Failed to remove masked zone', true);
                return;
            }
            const cfg = VC.getConfig();
            if (cfg) {
                cfg.camera_hub = cfg.camera_hub || {};
                cfg.camera_hub.ignored_zones = data.ignored_zones || [];
            }
            VC.renderIgnoredZonesList(data.ignored_zones || []);
            window.dispatchEvent(new CustomEvent('hecos:ignored-zones-updated', { detail: { ignored_zones: data.ignored_zones || [] } }));
            VC.toast('Masked zone removed');
        } catch (err) {
            VC.toast('Error removing masked zone: ' + err.message, true);
        }
    };

    window.vcClearIgnoredZones = async function () {
        if (typeof VC.confirm === 'function') {
            const yes = await VC.confirm('Clear all masked false-positive zones on the webcam feed?', {
                title: 'Clear Masked Zones',
                confirmText: 'Clear All',
                danger: true,
            });
            if (!yes) return;
        }
        try {
            const res = await fetch('/api/ext/vision_core/ignored-zones/clear', { method: 'POST' });
            const data = await res.json();
            if (!res.ok || !data.ok) {
                VC.toast(data.error || 'Failed to clear masked zones', true);
                return;
            }
            const cfg = VC.getConfig();
            if (cfg) {
                cfg.camera_hub = cfg.camera_hub || {};
                cfg.camera_hub.ignored_zones = [];
            }
            VC.renderIgnoredZonesList([]);
            window.dispatchEvent(new CustomEvent('hecos:ignored-zones-updated', { detail: { ignored_zones: [] } }));
            VC.toast('All masked zones cleared');
        } catch (err) {
            VC.toast('Error clearing masked zones: ' + err.message, true);
        }
    };

    window.addEventListener('hecos:ignored-zones-updated', (ev) => {
        const zones = ev?.detail?.ignored_zones;
        if (!Array.isArray(zones)) return;
        const cfg = VC.getConfig();
        if (cfg) {
            cfg.camera_hub = cfg.camera_hub || {};
            cfg.camera_hub.ignored_zones = zones;
        }
        VC.renderIgnoredZonesList(zones);
    });
})();
