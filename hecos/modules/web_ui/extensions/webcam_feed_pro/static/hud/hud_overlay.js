/* webcam_feed/static/hud/hud_overlay.js
 * Precision vector reticle & VLM synchronization overlay renderer for #webcam-feed-stage.
 * Maps Vision Core normalized face bounding boxes onto live HTML5 <video> geometry
 * across FIT (contain), FILL (cover), horizontal mirror, zoom, and pan transforms.
 */
(function () {
    'use strict';

    const COLOR_MAP = {
        recognized: '#34d399',
        inconclusive: '#fbbf24',
        unknown: '#f87171',
        ghost: '#94a3b8',
        phantom: '#fb923c',
        motion: '#38bdf8',
        object: '#a78bfa',
        ignored: '#f87171',
    };

    function _unmapPoint(sx, sy, rect) {
        const cx = rect.sw / 2;
        const cy = rect.sh / 2;
        let dx = (sx - rect.panX - cx) / Math.max(0.01, rect.zoom);
        let dy = (sy - rect.panY - cy) / Math.max(0.01, rect.zoom);
        if (rect.mirror) dx = -dx;
        const px = cx + dx;
        const py = cy + dy;
        return [
            (px - rect.baseX) / Math.max(1, rect.drawW),
            (py - rect.baseY) / Math.max(1, rect.drawH),
        ];
    }

    function _mediaDims(el) {
        if (!el) return { w: 0, h: 0 };
        const w = el.videoWidth || el.naturalWidth || 0;
        const h = el.videoHeight || el.naturalHeight || 0;
        return { w, h };
    }

    function _getActiveMediaEl() {
        const mjpeg = document.getElementById('webcam-feed-mjpeg');
        if (mjpeg && mjpeg.style.display !== 'none' && (mjpeg.naturalWidth || 0) > 0) return mjpeg;
        return document.getElementById('webcam-feed-video');
    }

    function clientPointToNorm(clientX, clientY, stage, video, wfState) {
        const media = video || _getActiveMediaEl();
        const dims = _mediaDims(media);
        if (!stage || !dims.w) return null;
        const bounds = stage.getBoundingClientRect();
        const sx = clientX - bounds.left;
        const sy = clientY - bounds.top;
        const rect = _computeVideoBoxRect(stage, media, wfState);
        const [nx, ny] = _unmapPoint(sx, sy, rect);
        return {
            nx,
            ny,
            sx,
            sy,
            inFrame: nx >= -0.02 && nx <= 1.02 && ny >= -0.02 && ny <= 1.02,
            rect,
        };
    }

    function clientRectToNormBox(x1, y1, x2, y2, stage, video, wfState) {
        const p1 = clientPointToNorm(x1, y1, stage, video, wfState);
        const p2 = clientPointToNorm(x2, y2, stage, video, wfState);
        if (!p1 || !p2) return null;
        const cx1 = Math.max(0, Math.min(1, p1.nx));
        const cy1 = Math.max(0, Math.min(1, p1.ny));
        const cx2 = Math.max(0, Math.min(1, p2.nx));
        const cy2 = Math.max(0, Math.min(1, p2.ny));
        const x = Math.min(cx1, cx2);
        const y = Math.min(cy1, cy2);
        const w = Math.max(0.04, Math.min(1 - x, Math.abs(cx2 - cx1)));
        const h = Math.max(0.04, Math.min(1 - y, Math.abs(cy2 - cy1)));
        return [
            Math.round(x * 10000) / 10000,
            Math.round(y * 10000) / 10000,
            Math.round(w * 10000) / 10000,
            Math.round(h * 10000) / 10000,
        ];
    }

    function _pointInBox(nx, ny, nb, pad = 0.0) {
        if (!Array.isArray(nb) || nb.length < 4) return false;
        const [x, y, w, h] = nb;
        return nx >= (x - pad) && nx <= (x + w + pad) && ny >= (y - pad) && ny <= (y + h + pad);
    }

    function _padNormBox(nb, padX = 0.02, padY = 0.02) {
        const x = Math.max(0, Number(nb[0] || 0) - padX);
        const y = Math.max(0, Number(nb[1] || 0) - padY);
        const x2 = Math.min(1, Number(nb[0] || 0) + Number(nb[2] || 0.1) + padX);
        const y2 = Math.min(1, Number(nb[1] || 0) + Number(nb[3] || 0.1) + padY);
        return [
            Math.round(x * 10000) / 10000,
            Math.round(y * 10000) / 10000,
            Math.round(Math.max(0.04, x2 - x) * 10000) / 10000,
            Math.round(Math.max(0.04, y2 - y) * 10000) / 10000,
        ];
    }

    function hitTestTargets(nx, ny, snapshot, opts) {
        const snap = snapshot || {};
        const zones = Array.isArray(snap.ignored_zones) ? snap.ignored_zones : [];
        for (const z of zones) {
            if (_pointInBox(nx, ny, z.norm_bbox, 0.015)) {
                return { type: 'ignored_zone', item: z };
            }
        }
        const faces = Array.isArray(snap.faces) ? snap.faces : [];
        for (const f of faces) {
            if (f.status !== 'recognized' && _pointInBox(nx, ny, f.norm_bbox, 0.025)) {
                const st = String(f.status || 'unknown');
                const label = st === 'ghost' ? 'Ghost Face Zone' : 'False Face Zone';
                return { type: 'reticle', kind: 'face', norm_bbox: _padNormBox(f.norm_bbox), label };
            }
        }
        if (opts && opts.showFilteredPhantoms) {
            const phantoms = Array.isArray(snap.phantom_faces) ? snap.phantom_faces : [];
            for (const ph of phantoms) {
                if (_pointInBox(nx, ny, ph.norm_bbox, 0.025)) {
                    return { type: 'reticle', kind: 'phantom', norm_bbox: _padNormBox(ph.norm_bbox), label: 'Phantom Face Zone' };
                }
            }
        }
        if (opts && opts.showObjectReticles) {
            const objs = Array.isArray(snap.objects) ? snap.objects : [];
            for (const obj of objs) {
                if (_pointInBox(nx, ny, obj.norm_bbox, 0.02)) {
                    const lbl = String(obj.label || 'Object').toUpperCase();
                    return { type: 'reticle', kind: 'object', norm_bbox: _padNormBox(obj.norm_bbox, 0.015, 0.015), label: `False ${lbl} Zone` };
                }
            }
        }
        if (opts && opts.showMotionRegions) {
            const regions = Array.isArray(snap.motion_regions) ? snap.motion_regions : [];
            for (const m of regions) {
                if (_pointInBox(nx, ny, m.norm_bbox, 0.02)) {
                    return { type: 'reticle', kind: 'motion', norm_bbox: _padNormBox(m.norm_bbox, 0.015, 0.015), label: 'False Motion Zone' };
                }
            }
        }
        for (const f of faces) {
            if (_pointInBox(nx, ny, f.norm_bbox, 0.02)) {
                return { type: 'reticle', kind: 'face', norm_bbox: _padNormBox(f.norm_bbox), label: 'Masked Face Zone' };
            }
        }
        return null;
    }

    function _computeVideoBoxRect(stage, video, wfState) {
        const sw = stage.clientWidth || 1;
        const sh = stage.clientHeight || 1;
        const dims = _mediaDims(video);
        const vw = dims.w || sw;
        const vh = dims.h || sh;
        const fitMode = (wfState && wfState.fitMode) || 'contain';

        const videoRatio = vw / Math.max(1, vh);
        const stageRatio = sw / Math.max(1, sh);
        let drawW = sw;
        let drawH = sh;

        if (fitMode === 'cover') {
            if (videoRatio > stageRatio) {
                drawH = sh;
                drawW = sh * videoRatio;
            } else {
                drawW = sw;
                drawH = sw / Math.max(0.01, videoRatio);
            }
        } else {
            if (videoRatio > stageRatio) {
                drawW = sw;
                drawH = sw / Math.max(0.01, videoRatio);
            } else {
                drawH = sh;
                drawW = sh * videoRatio;
            }
        }

        const baseX = (sw - drawW) / 2;
        const baseY = (sh - drawH) / 2;
        const zoom = Number((wfState && wfState.zoom) || 1.0);
        const panX = Number((wfState && wfState.panX) || 0.0);
        const panY = Number((wfState && wfState.panY) || 0.0);
        const mirror = Boolean(wfState ? wfState.mirror : true);

        return { sw, sh, drawW, drawH, baseX, baseY, zoom, panX, panY, mirror };
    }

    function _mapPoint(nx, ny, rect) {
        let px = rect.baseX + nx * rect.drawW;
        let py = rect.baseY + ny * rect.drawH;
        const cx = rect.sw / 2;
        const cy = rect.sh / 2;
        let dx = px - cx;
        let dy = py - cy;
        if (rect.mirror) dx = -dx;
        return [cx + dx * rect.zoom + rect.panX, cy + dy * rect.zoom + rect.panY];
    }

    function _drawCornerBrackets(ctx, x, y, w, h, color, dashed = false) {
        const arm = Math.max(8, Math.min(18, Math.min(w, h) * 0.24));
        ctx.save();
        ctx.strokeStyle = color;
        ctx.lineWidth = dashed ? 1.5 : 2;
        if (dashed) ctx.setLineDash([4, 3]);
        ctx.shadowColor = color;
        ctx.shadowBlur = dashed ? 4 : 8;

        ctx.beginPath();
        // Top-left
        ctx.moveTo(x, y + arm); ctx.lineTo(x, y); ctx.lineTo(x + arm, y);
        // Top-right
        ctx.moveTo(x + w - arm, y); ctx.lineTo(x + w, y); ctx.lineTo(x + w, y + arm);
        // Bottom-right
        ctx.moveTo(x + w, y + h - arm); ctx.lineTo(x + w, y + h); ctx.lineTo(x + w - arm, y + h);
        // Bottom-left
        ctx.moveTo(x + arm, y + h); ctx.lineTo(x, y + h); ctx.lineTo(x, y + h - arm);
        ctx.stroke();
        ctx.restore();
    }

    function _drawTag(ctx, sw, bx, by, bh, color, tag, below = false) {
        ctx.font = '700 10px "JetBrains Mono", monospace';
        const padX = 5;
        const tw = ctx.measureText(tag).width + padX * 2;
        const lx = Math.max(2, Math.min(sw - tw - 2, bx));
        const ly = below
            ? (by + bh + 4)
            : (by > 18 ? (by - 16) : (by + bh + 4));
        ctx.fillStyle = 'rgba(10, 15, 28, 0.84)';
        ctx.fillRect(lx, ly, tw, 14);
        ctx.strokeStyle = color;
        ctx.lineWidth = 1;
        ctx.strokeRect(lx, ly, tw, 14);
        ctx.fillStyle = color;
        ctx.fillText(tag, lx + padX, ly + 10.5);
    }

    function renderOverlay(snapshot, opts) {
        const stage = document.getElementById('webcam-feed-stage');
        const canvas = document.getElementById('webcam-feed-hud-canvas');
        const video = _getActiveMediaEl();
        if (!stage || !canvas) return;

        const hudEnabled = Boolean(opts && opts.hudEnabled);
        stage.classList.toggle('wf-hud-active', hudEnabled);
        if (!hudEnabled) {
            stage.classList.remove('wf-sync-inspecting', 'wf-sync-detected', 'wf-sync-alert');
            const ctx = canvas.getContext('2d');
            if (ctx) ctx.clearRect(0, 0, canvas.width, canvas.height);
            return;
        }

        const sw = stage.clientWidth || 1;
        const sh = stage.clientHeight || 1;
        const dpr = Math.min(2, window.devicePixelRatio || 1);
        const cw = Math.max(1, Math.round(sw * dpr));
        const ch = Math.max(1, Math.round(sh * dpr));
        if (canvas.width !== cw || canvas.height !== ch) {
            canvas.width = cw;
            canvas.height = ch;
        }
        const ctx = canvas.getContext('2d');
        if (!ctx) return;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, sw, sh);

        // Draw subtle optical calibration crosshairs in corners
        ctx.strokeStyle = 'rgba(56, 189, 248, 0.25)';
        ctx.lineWidth = 1;
        const cx = sw / 2;
        const cy = sh / 2;
        ctx.beginPath();
        ctx.moveTo(cx - 8, cy); ctx.lineTo(cx - 2, cy);
        ctx.moveTo(cx + 2, cy); ctx.lineTo(cx + 8, cy);
        ctx.moveTo(cx, cy - 8); ctx.lineTo(cx, cy - 2);
        ctx.moveTo(cx, cy + 2); ctx.lineTo(cx, cy + 8);
        ctx.stroke();

        // Sync pulse classes on stage
        const phase = (snapshot && snapshot.pipeline_phase) || 'standby';
        const showSync = !(opts && opts.showVlmSync === false);
        const faceStatus = (snapshot && snapshot.face_status) || 'absent';
        stage.classList.toggle('wf-sync-inspecting', showSync && phase === 'vlm_inspecting');
        stage.classList.toggle('wf-sync-detected', showSync && phase === 'detected');
        stage.classList.toggle('wf-sync-alert', showSync && faceStatus === 'unknown');

        // Draw Multi-Target Tracking Reticles (Motion Regions, Filtered Phantoms, Objects, Faces)
        const showReticles = !(opts && opts.showReticles === false);
        const showPhantoms = Boolean(opts && opts.showFilteredPhantoms);
        const showMotionRegions = Boolean(opts && opts.showMotionRegions);
        const showObjects = Boolean(opts && opts.showObjectReticles);

        const faces = (snapshot && Array.isArray(snapshot.faces)) ? snapshot.faces : [];
        const phantoms = (snapshot && Array.isArray(snapshot.phantom_faces)) ? snapshot.phantom_faces : [];
        const motionRegions = (snapshot && Array.isArray(snapshot.motion_regions)) ? snapshot.motion_regions : [];
        const objects = (snapshot && Array.isArray(snapshot.objects)) ? snapshot.objects : [];
        const ignoredZones = (snapshot && Array.isArray(snapshot.ignored_zones)) ? snapshot.ignored_zones : [];
        const draftIgnoreBox = (opts && Array.isArray(opts.draftIgnoreBox)) ? opts.draftIgnoreBox : null;

        if (!_mediaDims(video).w) return;
        const anyLayer =
            ignoredZones.length ||
            draftIgnoreBox ||
            (showReticles && faces.length) ||
            (showPhantoms && phantoms.length) ||
            (showMotionRegions && motionRegions.length) ||
            (showObjects && objects.length);
        if (!anyLayer) return;

        const rect = _computeVideoBoxRect(stage, video, opts && opts.wfState);

        function _normToBox(nb) {
            if (!nb || nb.length < 4) return null;
            const [x1, y1] = _mapPoint(nb[0], nb[1], rect);
            const [x2, y2] = _mapPoint(nb[0] + nb[2], nb[1] + nb[3], rect);
            return [
                Math.min(x1, x2),
                Math.min(y1, y2),
                Math.max(12, Math.abs(x2 - x1)),
                Math.max(12, Math.abs(y2 - y1)),
            ];
        }

        // 0. Masked False-Positive Zones (translucent red dashed shield)
        if (ignoredZones.length) {
            ignoredZones.forEach((z) => {
                const box = _normToBox(z.norm_bbox);
                if (!box) return;
                const [bx, by, bw, bh] = box;
                ctx.save();
                ctx.fillStyle = 'rgba(239, 68, 68, 0.14)';
                ctx.fillRect(bx, by, bw, bh);
                ctx.strokeStyle = 'rgba(248, 113, 113, 0.72)';
                ctx.lineWidth = 1.5;
                ctx.setLineDash([5, 4]);
                ctx.strokeRect(bx, by, bw, bh);
                // Subtle diagonal X lines inside the masked zone
                ctx.strokeStyle = 'rgba(248, 113, 113, 0.28)';
                ctx.lineWidth = 1;
                ctx.beginPath();
                ctx.moveTo(bx, by); ctx.lineTo(bx + bw, by + bh);
                ctx.moveTo(bx + bw, by); ctx.lineTo(bx, by + bh);
                ctx.stroke();
                ctx.restore();
                const zLabel = String(z.label || 'MASKED').toUpperCase();
                _drawTag(ctx, sw, bx, by, bh, COLOR_MAP.ignored, `MASKED · ${zLabel}`);
            });
        }

        // 0b. Active Ctrl+Drag mask selection preview
        if (draftIgnoreBox) {
            const box = _normToBox(draftIgnoreBox);
            if (box) {
                const [bx, by, bw, bh] = box;
                ctx.save();
                ctx.fillStyle = 'rgba(248, 113, 113, 0.24)';
                ctx.fillRect(bx, by, bw, bh);
                ctx.strokeStyle = '#fca5a5';
                ctx.lineWidth = 2;
                ctx.setLineDash([4, 3]);
                ctx.strokeRect(bx, by, bw, bh);
                ctx.restore();
                _drawTag(ctx, sw, bx, by, bh, '#fca5a5', 'RELEASE TO MASK ZONE');
            }
        }

        // 1. CPU Motion Regions (dashed cyan)
        if (showMotionRegions) {
            motionRegions.forEach((m) => {
                const box = _normToBox(m.norm_bbox);
                if (!box) return;
                const [bx, by, bw, bh] = box;
                _drawCornerBrackets(ctx, bx, by, bw, bh, COLOR_MAP.motion, true);
                _drawTag(ctx, sw, bx, by, bh, COLOR_MAP.motion, `MOTION · ${Number(m.area_pct || 0).toFixed(0)}%`);
            });
        }

        // 2. Filtered Ghost / Phantom Debug Reticles (dashed orange)
        if (showPhantoms) {
            phantoms.forEach((ph) => {
                const box = _normToBox(ph.norm_bbox);
                if (!box) return;
                const [bx, by, bw, bh] = box;
                _drawCornerBrackets(ctx, bx, by, bw, bh, COLOR_MAP.phantom, true);
                const rsn = ph.reason === 'ignored_zone' ? 'MASKED' : (ph.reason === 'geometry_guard' ? 'GEOM' : 'BG');
                _drawTag(ctx, sw, bx, by, bh, COLOR_MAP.phantom, `PHANTOM (${rsn}) · ${Number(ph.det_score || 0).toFixed(2)}`, true);
            });
        }

        // 3. Local Multi-Object Tracking (YOLOv8n ONNX)
        if (showObjects) {
            objects.forEach((obj) => {
                const box = _normToBox(obj.norm_bbox);
                if (!box) return;
                const [bx, by, bw, bh] = box;
                const lbl = String(obj.label || 'object').toUpperCase();
                const col = (lbl === 'PERSON') ? '#2dd4bf' : COLOR_MAP.object;
                _drawCornerBrackets(ctx, bx, by, bw, bh, col, false);
                _drawTag(ctx, sw, bx, by, bh, col, `${lbl} · ${Number(obj.confidence || 0).toFixed(2)}`);
            });
        }

        // 4. Primary & Secondary Face Identity Reticles
        if (showReticles) {
            faces.forEach((f) => {
                const box = _normToBox(f.norm_bbox);
                if (!box) return;
                const [bx, by, bw, bh] = box;
                const st = String(f.status || 'unknown');
                const color = COLOR_MAP[st] || '#38bdf8';
                _drawCornerBrackets(ctx, bx, by, bw, bh, color, st === 'ghost');

                const name = st === 'ghost'
                    ? 'STATIC GHOST'
                    : (st === 'inconclusive' ? 'VERIFYING...' : String(f.label || 'UNKNOWN').toUpperCase());
                const sim = Number(f.confidence || 0).toFixed(2);
                const tag = st === 'recognized' ? `${name} · ${sim}` : `${name} (${Number(f.det_score || 0).toFixed(2)})`;
                _drawTag(ctx, sw, bx, by, bh, color, tag);
            });
        }
    }

    window.webcamFeedHudOverlay = {
        render: renderOverlay,
        clientPointToNorm,
        clientRectToNormBox,
        hitTestTargets,
    };
})();
