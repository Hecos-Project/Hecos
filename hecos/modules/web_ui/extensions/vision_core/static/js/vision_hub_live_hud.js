/* hecos/modules/web_ui/extensions/vision_core/static/js/vision_hub_live_hud.js
 * Isolated Optical Telemetry HUD & Motion/Tripwire sensitivity presets section
 * rendered inside Multimodal Perception (#tab-vision) -> Continuous Live Vision.
 */
(function () {
    'use strict';
    const VC = (window.HecosVisionCoreHub = window.HecosVisionCoreHub || {});

    const MOTION_PRESETS = {
        ultra:     { thr: 0.008, cd: 5,  poll: 0.20, px: 18, area: 0.8, hits: 1, label: 'Ultra Sensitive' },
        balanced:  { thr: 0.020, cd: 10, poll: 0.30, px: 32, area: 2.0, hits: 2, label: 'Balanced' },
        low_noise: { thr: 0.035, cd: 15, poll: 0.40, px: 45, area: 3.5, hits: 3, label: 'Low Noise' },
        strict:    { thr: 0.060, cd: 20, poll: 0.50, px: 60, area: 6.0, hits: 4, label: 'Strict Guard' },
    };

    window.vcSyncMotionPresetHighlight = function () {
        const g = (id) => Number(document.getElementById(id)?.value);
        const cur = {
            thr: g('vc-hud-motion-ev-thr'),
            cd: g('vc-hud-motion-ev-cd'),
            poll: g('vc-hud-tw-poll'),
            px: g('vc-hud-motion-px-diff'),
            area: g('vc-hud-motion-min-area'),
            hits: g('vc-hud-tw-confirm'),
        };
        document.querySelectorAll('#vc-motion-presets-row [data-vc-mpreset]').forEach((btn) => {
            const p = MOTION_PRESETS[btn.getAttribute('data-vc-mpreset')];
            const match = Boolean(
                p
                && Math.abs(cur.thr - p.thr) < 0.0005
                && Math.abs(cur.px - p.px) < 0.5
                && Math.abs(cur.area - p.area) < 0.05
                && Math.abs(cur.hits - p.hits) < 0.5
            );
            btn.classList.toggle('active', match);
        });
    };

    window.vcApplyMotionPreset = function (key) {
        const p = MOTION_PRESETS[key];
        if (!p) return;
        const set = (id, v) => { const el = document.getElementById(id); if (el) el.value = String(v); };
        set('vc-hud-motion-ev-thr', p.thr.toFixed(3));
        set('vc-hud-motion-ev-cd', p.cd);
        set('vc-hud-tw-poll', p.poll.toFixed(2));
        set('vc-hud-motion-px-diff', p.px);
        set('vc-hud-motion-min-area', p.area.toFixed(1));
        set('vc-hud-tw-confirm', p.hits);
        window.vcSyncMotionPresetHighlight();
        if (typeof window.vcSaveConfig === 'function') window.vcSaveConfig();
        if (typeof window.showToast === 'function') {
            window.showToast(`Motion & Tripwire preset applied: ${p.label}`, 'success');
        }
    };

    VC.renderOpticalHudSection = function () {
        const tip = VC.tip || (() => '');
        return `
                <!-- Optical Telemetry HUD (Webcam Feed Monitor Configuration) -->
                <details style="margin-top:12px;border:1px solid rgba(56,189,248,0.22);border-radius:8px;padding:10px 12px;background:rgba(15,23,42,0.38);">
                    <summary style="cursor:pointer;font-size:12px;font-weight:600;color:#e2e8f0;user-select:none;">
                        <i class="fas fa-crosshairs" style="margin-right:6px;color:#38bdf8;"></i>Optical Telemetry HUD (Webcam Feed Monitor)
                    </summary>
                    <div class="vc-grid-2" style="margin-top:10px;">
                        <div class="toggle-row">
                            <div class="toggle-info">
                                Enable Optical Telemetry HUD
                                ${tip('Turns the Webcam Feed widget into a synchronized optical monitor showing live detection state, VLM frame-capture lock pulse, face tracking brackets, and scrolling event logs.', 'Optical Telemetry HUD')}
                                <div class="toggle-sub">Master toggle for live monitor overlays in the Webcam Feed widget.</div>
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-hud-enabled" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>
                        <div class="toggle-row">
                            <div class="toggle-info">
                                Face Tracking Reticles
                                ${tip('Draws precision corner brackets, recognized name, and similarity confidence directly over detected faces on the Webcam Feed.', 'Face Tracking Reticles')}
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-hud-reticles" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>
                        <div class="toggle-row">
                            <div class="toggle-info">
                                CPU Motion Gate Meter
                                ${tip('Shows real-time normalized CPU motion level against the active threshold bar so you know what triggers VLM inspection.', 'CPU Motion Gate Meter')}
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-hud-motion" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>
                        <div class="toggle-row">
                            <div class="toggle-info">
                                VLM Capture &amp; Lock Sync Pulse
                                ${tip('Highlights the feed frame in cyan the exact instant a VLM frame is captured and in emerald when an object/gesture/event is confirmed.', 'VLM Sync Pulse')}
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-hud-sync" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>
                        <div class="toggle-row">
                            <div class="toggle-info">
                                Scrolling Event Ticker Log
                                ${tip('Displays the live optical event console inside Webcam Feed (face locks, motion spikes, VLM captures, and detected objects/actions).', 'Event Ticker Log')}
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-hud-log" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>
                        <div class="field">
                            <label for="vc-hud-max-lines">Max Log Lines (4–200)</label>
                            <input type="number" id="vc-hud-max-lines" min="4" max="200" step="1" value="80" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                    </div>

                    <div class="vc-grid-2" style="margin-top:10px; padding-top:10px; border-top:1px solid rgba(255,255,255,0.08);">
                        <div class="toggle-row">
                            <div class="toggle-info">
                                Show Filtered Phantoms (Ghost Debug)
                                ${tip('Draws dashed orange debug reticles over suppressed background shadows or false secondary detections so you can locate and cover them physically.', 'Filtered Phantom Debug Reticles')}
                                <div class="toggle-sub">Reveals exactly where false background faces occur on the video feed.</div>
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-hud-phantoms" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>
                        <div class="toggle-row">
                            <div class="toggle-info">
                                CPU Motion Regions Overlay
                                ${tip('Draws real-time dashed cyan bounding boxes around active movement contours (zero extra VRAM/models).', 'CPU Motion Regions')}
                                <div class="toggle-sub">Highlights live moving areas (~1 ms CPU).</div>
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-hud-motion-regions" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>
                        <div class="toggle-row" style="grid-column: 1 / -1;">
                            <div class="toggle-info" style="display:flex; flex-direction:column; gap:4px;">
                                <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                                    <span>Multi-Object Tracking (YOLOv8n ONNX · CPU)</span>
                                    <span class="vc-lock-status-pill is-inactive" id="vc-obj-model-pill">NOT INSTALLED</span>
                                    ${tip('Runs a local 12 MB YOLOv8n COCO detector on CPU to draw labeled multi-target reticles across people, cups, bottles, phones, pets, laptops, chairs, etc.', 'Local Multi-Object Tracking')}
                                    <button type="button" class="vc-reset-btn" id="vc-obj-dl-btn" onclick="window.vcDownloadObjectModel && window.vcDownloadObjectModel()">
                                        <i class="fas fa-download"></i> Download YOLOv8n (12.2 MB)
                                    </button>
                                </div>
                                <div class="toggle-sub">100% local &amp; offline CPU detector (80 COCO classes). Independent from Face Identity and Motion Regions.</div>
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-hud-objects" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>
                    </div>

                    <div class="vc-grid-3" style="margin-top:10px;">
                        <div class="field">
                            <label for="vc-hud-obj-conf">Object Min Confidence ${tip('Minimum YOLOv8n confidence score (0.15-0.90) to draw an object reticle (default: 0.42).', 'Object Confidence')}</label>
                            <input type="number" id="vc-hud-obj-conf" min="0.15" max="0.90" step="0.02" value="0.42" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-hud-obj-interval">Object Scan Interval (sec) ${tip('Seconds between CPU multi-object passes (0.2-10s; default: 1.2s).', 'Object Scan Interval')}</label>
                            <input type="number" id="vc-hud-obj-interval" min="0.2" max="10" step="0.2" value="1.2" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-hud-obj-classes">Object Class Filter (Blank = All 80) ${tip('Comma-separated COCO labels to highlight, e.g. person, cup, bottle, cell phone, cat, dog, laptop. Leave blank to track all 80 classes.', 'Object Class Filter')}</label>
                            <input type="text" id="vc-hud-obj-classes" class="config-input" placeholder="All 80 (or: person, cup, cell phone, cat)" onchange="window.vcSaveConfig()">
                        </div>
                    </div>

                    <div class="vc-grid-2" style="margin-top:10px; padding-top:10px; border-top:1px dashed var(--border);">
                        <div class="toggle-row">
                            <div class="toggle-info">
                                Motion Event Bus Trigger (<code>vision.motion.detected</code>)
                                ${tip('Zero-VRAM CPU motion trigger exposed to Proactive Companion and Flows using the threshold & cooldown below.', 'Motion Event Trigger')}
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-hud-motion-ev-enabled" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>
                        <div class="toggle-row">
                            <div class="toggle-info">
                                Anti-Tamper Lens Occlusion (<code>vision.camera.occluded</code>)
                                ${tip('Detects if a cloth, hand, or tape covers the camera lens (low brightness/contrast sustained longer than hold time).', 'Lens Occlusion')}
                            </div>
                            <label class="switch">
                                <input type="checkbox" id="vc-hud-occ-enabled" onchange="window.vcSaveConfig()">
                                <span class="slider"></span>
                            </label>
                        </div>
                    </div>

                    <div style="margin-top:8px; display:flex; align-items:center; gap:6px; flex-wrap:wrap;" id="vc-motion-presets-row">
                        <span style="font-size:11px; font-weight:700; color:var(--muted); text-transform:uppercase; letter-spacing:0.4px; margin-right:2px;">
                            <i class="fas fa-sliders" style="color:var(--accent);"></i> Presets:
                        </span>
                        <button type="button" class="type-filter-chip" data-vc-mpreset="ultra" onclick="window.vcApplyMotionPreset('ultra')" title="Ultra Sensitive — threshold 0.008, diff 18, area 0.8%, 1 hit (great for testing)">Ultra Sensitive</button>
                        <button type="button" class="type-filter-chip" data-vc-mpreset="balanced" onclick="window.vcApplyMotionPreset('balanced')" title="Balanced (Default) — threshold 0.020, diff 32, area 2.0%, 2 hits">Balanced</button>
                        <button type="button" class="type-filter-chip" data-vc-mpreset="low_noise" onclick="window.vcApplyMotionPreset('low_noise')" title="Low Noise — threshold 0.035, diff 45, area 3.5%, 3 hits (dark curtains / blinking lights)">Low Noise</button>
                        <button type="button" class="type-filter-chip" data-vc-mpreset="strict" onclick="window.vcApplyMotionPreset('strict')" title="Strict Guard — threshold 0.060, diff 60, area 6.0%, 4 hits (only large real motion)">Strict Guard</button>
                    </div>

                    <div class="vc-grid-3" style="margin-top:8px;">
                        <div class="field">
                            <label for="vc-hud-motion-ev-thr">Motion Threshold ${tip('Normalized frame-diff threshold (0.002-0.500; default: 0.020).', 'Motion Threshold')}</label>
                            <input type="number" id="vc-hud-motion-ev-thr" min="0.002" max="0.500" step="0.002" value="0.020" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-hud-motion-ev-cd">Motion Cooldown (sec) ${tip('Seconds between consecutive vision.motion.detected events (0.5-300s).', 'Motion Cooldown')}</label>
                            <input type="number" id="vc-hud-motion-ev-cd" min="0.5" max="300" step="0.5" value="10" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-hud-tw-poll">Tripwire / Tamper Poll (sec) ${tip('Fast CPU scan interval (0.10-5.0s) when motion tripwire or occlusion guard is active.', 'Fast CPU Poll')}</label>
                            <input type="number" id="vc-hud-tw-poll" min="0.10" max="5.0" step="0.05" value="0.30" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                    </div>

                    <div class="vc-grid-3" style="margin-top:8px;">
                        <div class="field">
                            <label for="vc-hud-motion-px-diff">Pixel Diff Threshold ${tip('Minimum brightness change per pixel (5-120; default 32). Raise to suppress dark-curtain noise & blinking lights.', 'Pixel Diff')}</label>
                            <input type="number" id="vc-hud-motion-px-diff" min="5" max="120" step="1" value="32" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-hud-motion-min-area">Min Motion Area (%) ${tip('Minimum contour area as % of frame (0.2-25.0; default 2.0%). Ignores tiny speckles and reflections.', 'Min Area %')}</label>
                            <input type="number" id="vc-hud-motion-min-area" min="0.2" max="25.0" step="0.2" value="2.0" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-hud-tw-confirm">Tripwire Confirm Frames ${tip('Consecutive motion ticks required before firing (1 = instant, 2-6 = ignores single-frame flashes).', 'Debounce Hits')}</label>
                            <input type="number" id="vc-hud-tw-confirm" min="1" max="6" step="1" value="2" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                    </div>

                    <div class="vc-grid-3" style="margin-top:8px;">
                        <div class="field">
                            <label for="vc-hud-occ-luma">Occlusion Max Luma ${tip('Mean grayscale luminance (0-255) below which a darkened frame counts as covered.', 'Occlusion Max Luma')}</label>
                            <input type="number" id="vc-hud-occ-luma" min="0" max="255" step="1" value="28" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-hud-occ-std">Occlusion Max Contrast (Std) ${tip('Grayscale standard deviation (0-100) below which a flat/uniform frame counts as blocked.', 'Occlusion Max Std')}</label>
                            <input type="number" id="vc-hud-occ-std" min="0" max="100" step="1" value="12" class="config-input" onchange="window.vcSaveConfig()">
                        </div>
                        <div class="field">
                            <label for="vc-hud-occ-hold">Hold (s) / Cooldown (s) ${tip('Minimum seconds covered before firing (left) and cooldown between alerts (right).', 'Occlusion Timing')}</label>
                            <div style="display:flex; gap:6px;">
                                <input type="number" id="vc-hud-occ-hold" min="0.2" max="30" step="0.1" value="1.5" class="config-input" title="Hold time (sec)" onchange="window.vcSaveConfig()">
                                <input type="number" id="vc-hud-occ-cd" min="1" max="600" step="1" value="30" class="config-input" title="Cooldown (sec)" onchange="window.vcSaveConfig()">
                            </div>
                        </div>
                    </div>
                </details>`;
    };
})();
