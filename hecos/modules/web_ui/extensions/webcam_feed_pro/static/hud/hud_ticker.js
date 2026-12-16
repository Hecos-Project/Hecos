/* webcam_feed/static/hud/hud_ticker.js
 * Renders the top phase sync badge, CPU motion gate bar, and rolling diagnostic
 * event console inside the Webcam Feed widget.
 */
(function () {
    'use strict';

    const PHASE_LABELS = {
        standby: 'OPTICAL STANDBY',
        motion_gate: 'MOTION TRIGGERED',
        capturing: 'CAPTURING FRAME',
        vlm_inspecting: 'ANALYZING SCENE...',
        detected: 'EVENT LOCKED',
        cooldown: 'COOLDOWN HOLD',
        paused_incognito: 'INCOGNITO PAUSED',
        shutter_closed: 'SHUTTER CLOSED',
    };

    const _history = [];

    function _esc(s) {
        return String(s ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;');
    }

    function _cleanField(val) {
        const s = String(val ?? '').trim();
        if (!s) return '';
        const low = s.toLowerCase();
        if (low === 'none' || low === 'n/a' || low === 'null') return '';
        return s;
    }

    function _updatePhaseBanner(snapshot, opts) {
        const pill = document.getElementById('wf-hud-phase-pill');
        const toast = document.getElementById('wf-hud-detect-toast');
        if (!pill) return;

        const phase = (snapshot && snapshot.pipeline_phase) || 'standby';
        const motion = (snapshot && snapshot.motion) || {};
        const pauseReason = (snapshot && snapshot.pause_reason) || motion.reason || '';
        const nextHb = (motion.next_heartbeat_sec !== undefined && motion.next_heartbeat_sec !== null)
            ? Math.max(0, Math.ceil(Number(motion.next_heartbeat_sec)))
            : null;
        let label = PHASE_LABELS[phase] || phase.toUpperCase();
        let phaseTip = 'Live Vision 2-stage pipeline status';

        if (snapshot && snapshot.shutter_open === false) {
            label = 'SHUTTER CLOSED';
            phaseTip = 'Optical Privacy Shutter is closed.';
        } else if (snapshot && snapshot.live_enabled === false) {
            label = snapshot.face_status === 'absent' ? 'FACE MONITOR ONLY' : 'LIVE VISION OFF';
            phaseTip = 'Continuous Live Vision watcher is OFF (Face Identity monitor only).';
        } else if (phase === 'standby' && pauseReason === 'system_busy') {
            label = 'PAUSED · TTS';
            phaseTip = 'Live Vision automatically pauses while Hecos Voice/LLM is speaking.';
        } else if (phase === 'standby' && nextHb !== null) {
            label = `STANDBY · ${nextHb}s`;
            phaseTip = `CPU Motion Gate watching quietly (auto-glance in ${nextHb}s or instantly on motion >= threshold).`;
        } else if (phase === 'cooldown' && nextHb !== null) {
            label = `COOLDOWN · ${nextHb}s`;
            phaseTip = `Waiting ${nextHb}s minimum VLM cadence interval before next visual inspection.`;
        }

        pill.className = `wf-hud-phase-pill phase-${phase}`;
        pill.setAttribute('data-hecos-tip', phaseTip);
        const txt = pill.querySelector('.wf-hud-phase-txt');
        if (txt) txt.textContent = label;

        if (toast) {
            const vlm = (snapshot && snapshot.vlm) || {};
            const showSync = !(opts && opts.showVlmSync === false);
            const ageSec = vlm.last_detect_ts ? (Date.now() / 1000 - vlm.last_detect_ts) : 999;
            const rawCat = _cleanField(vlm.category);
            const subj = _cleanField(vlm.subject);
            const act = _cleanField(vlm.action);
            const summary = _cleanField(vlm.summary);
            const change = _cleanField(vlm.notable_change);
            const isLocked = (vlm.status === 'detected');
            const hasContent = Boolean(rawCat || subj || act || summary || change);

            if (showSync && ageSec >= 0 && ageSec <= 18 && hasContent) {
                const catLabel = rawCat ? rawCat.toUpperCase() : (isLocked ? 'EVENT' : 'SCENE');
                const shortDesc = [subj, act].filter(Boolean).join(' · ') || change || summary;
                toast.textContent = `${catLabel}: ${shortDesc}`;
                toast.classList.toggle('is-observed', !isLocked);

                const fullBodyParts = [];
                if (summary) fullBodyParts.push(summary);
                if (change && change !== summary) fullBodyParts.push(`Change: ${change}`);
                const fullBody = fullBodyParts.join('\n\n') || shortDesc;

                const metaRows = [];
                if (subj) metaRows.push({ icon: 'fas fa-user-tag', label: 'Subject', value: subj });
                if (act) metaRows.push({ icon: 'fas fa-bolt', label: 'Action', value: act });
                if (vlm.gate_reason) metaRows.push({ icon: 'fas fa-filter', label: 'Gate', value: String(vlm.gate_reason) });
                if (vlm.mode_used) metaRows.push({ icon: 'fas fa-microchip', label: 'Engine', value: String(vlm.mode_used) });

                const plainTip = [
                    `[${catLabel}] ${isLocked ? 'Event Locked' : 'Scene Observation'}`,
                    fullBody,
                    subj ? `Subject: ${subj}` : '',
                    act ? `Action: ${act}` : '',
                    vlm.gate_reason ? `Gate: ${vlm.gate_reason}` : '',
                ].filter(Boolean).join('\n');

                if (window.HecosTooltip && typeof window.HecosTooltip.setRichTip === 'function') {
                    window.HecosTooltip.setRichTip(toast, {
                        title: isLocked ? 'Optical Event Locked' : 'Optical Scene Observation',
                        iconHtml: '<i class="fas fa-eye" style="margin-right:6px;color:#34d399;"></i>',
                        badge: catLabel,
                        badgeColor: isLocked ? '#34d399' : '#38bdf8',
                        body: fullBody,
                        metaRows: metaRows,
                        footerText: vlm.camera_name || vlm.camera_id || 'Live Vision',
                    });
                } else {
                    toast.title = plainTip;
                    toast.setAttribute('data-hecos-tip-title', `${isLocked ? 'Optical Event Locked' : 'Optical Scene'} · ${catLabel}`);
                    toast.setAttribute('data-hecos-tip', plainTip);
                }
                toast.classList.add('is-visible');
            } else {
                toast.classList.remove('is-visible', 'is-observed');
            }
        }
    }

    function _updateMotionBar(snapshot, opts) {
        const row = document.getElementById('wf-mon-motion-row');
        const fill = document.getElementById('wf-mon-motion-fill');
        const tick = document.getElementById('wf-mon-thresh-tick');
        const val = document.getElementById('wf-mon-motion-val');
        if (!row) return;

        const visible = Boolean(opts && opts.hudEnabled && opts.showMotion !== false);
        row.style.display = visible ? 'flex' : 'none';
        if (!visible) return;

        const m = (snapshot && snapshot.motion) || {};
        const score = Math.max(0, Number(m.score || 0));
        const thresh = Math.max(0.004, Number(m.threshold || 0.024));
        const scaleMax = Math.max(thresh * 2.5, 0.08);
        const pct = Math.min(100, Math.round((score / scaleMax) * 100));
        const threshPct = Math.min(96, Math.max(4, Math.round((thresh / scaleMax) * 100)));

        if (fill) {
            fill.style.width = `${pct}%`;
            fill.classList.toggle('is-hit', Boolean(m.hit || score >= thresh));
        }
        if (tick) tick.style.left = `${threshPct}%`;
        if (val) val.textContent = `${score.toFixed(3)}/${thresh.toFixed(3)}`;
    }

    function _renderLog(snapshot, opts) {
        const panel = document.getElementById('webcam-feed-telemetry-panel');
        const logBox = document.getElementById('webcam-feed-monitor-log');
        const logWrap = document.getElementById('wf-mon-log-wrap');
        if (!panel || !logBox) return;

        const hudEnabled = Boolean(opts && opts.hudEnabled);
        const showMotion = !(opts && opts.showMotion === false);
        const showLog = !(opts && opts.showLog === false);
        panel.classList.toggle('is-visible', hudEnabled && (showMotion || showLog));
        if (logWrap) logWrap.style.display = (hudEnabled && showLog) ? 'flex' : 'none';
        if (!hudEnabled || !showLog) return;

        const incoming = (snapshot && Array.isArray(snapshot.events)) ? snapshot.events : [];
        const maxLines = Math.max(80, Math.min(200, Number((opts && opts.maxLines) || 80)));
        incoming.forEach((ev) => {
            if (!ev || !ev.seq) return;
            if (_history.some((x) => x.seq === ev.seq)) return;
            _history.push(ev);
        });
        while (_history.length > maxLines) {
            _history.shift();
        }

        if (!_history.length) {
            logBox.innerHTML = '<div class="wf-mon-log-empty">Awaiting optical detection or motion telemetry...</div>';
            return;
        }

        logBox.innerHTML = _history.map((ev) => {
            const sev = _esc(ev.severity || 'info');
            const detail = ev.detail ? ` <span style="opacity:0.78;">— ${_esc(ev.detail)}</span>` : '';
            return `<div class="wf-mon-log-item sev-${sev}"><span class="wf-mon-ts">${_esc(ev.time_str || '')}</span><span class="wf-mon-tag">${_esc(ev.kind || 'SYS')}</span><span>${_esc(ev.title || '')}${detail}</span></div>`;
        }).join('');
        logBox.scrollTop = logBox.scrollHeight;
    }

    function updateTicker(snapshot, opts) {
        _updatePhaseBanner(snapshot, opts);
        _updateMotionBar(snapshot, opts);
        _renderLog(snapshot, opts);
    }

    function clearHistory() {
        _history.length = 0;
        const logBox = document.getElementById('webcam-feed-monitor-log');
        if (logBox) {
            logBox.innerHTML = '<div class="wf-mon-log-empty">Telemetry log cleared.</div>';
        }
        try {
            fetch('/api/ext/vision_core/monitor/clear', { method: 'POST' }).catch(() => {});
        } catch (_) {}
    }

    window.webcamFeedHudTicker = {
        update: updateTicker,
        clear: clearHistory,
    };
})();
