/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_external_antispam.js
 * Modular UI controller for External Notifications Outbound Anti-Spam,
 * Rate-Limit, Deduplication & SMTP/API Circuit-Breaker settings & live status.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    const DEFAULTS = {
        enabled: true,
        min_severity_for_external: 'info',
        max_per_hour: 20,
        max_per_day: 80,
        min_interval_per_event_sec: 300,
        dedup_window_sec: 600,
        circuit_breaker_threshold: 3,
        circuit_breaker_cooldown_min: 60,
        allow_critical_bypass_hourly: true,
    };

    function esc(x) {
        return (NS.ExternalHelpers ? NS.ExternalHelpers.esc : String)(x);
    }

    function normalize(raw) {
        const src = (raw && typeof raw === 'object') ? raw : {};
        return {
            enabled: src.enabled !== false,
            min_severity_for_external: ['info', 'important', 'critical'].includes(String(src.min_severity_for_external || '').toLowerCase())
                ? String(src.min_severity_for_external).toLowerCase()
                : 'info',
            max_per_hour: Number.isFinite(Number(src.max_per_hour)) ? Math.max(0, Math.min(1000, Math.floor(Number(src.max_per_hour)))) : DEFAULTS.max_per_hour,
            max_per_day: Number.isFinite(Number(src.max_per_day)) ? Math.max(0, Math.min(5000, Math.floor(Number(src.max_per_day)))) : DEFAULTS.max_per_day,
            min_interval_per_event_sec: Number.isFinite(Number(src.min_interval_per_event_sec)) ? Math.max(0, Math.min(86400, Math.floor(Number(src.min_interval_per_event_sec)))) : DEFAULTS.min_interval_per_event_sec,
            dedup_window_sec: Number.isFinite(Number(src.dedup_window_sec)) ? Math.max(0, Math.min(86400, Math.floor(Number(src.dedup_window_sec)))) : DEFAULTS.dedup_window_sec,
            circuit_breaker_threshold: Number.isFinite(Number(src.circuit_breaker_threshold)) ? Math.max(0, Math.min(50, Math.floor(Number(src.circuit_breaker_threshold)))) : DEFAULTS.circuit_breaker_threshold,
            circuit_breaker_cooldown_min: Number.isFinite(Number(src.circuit_breaker_cooldown_min)) ? Math.max(1, Math.min(1440, Math.floor(Number(src.circuit_breaker_cooldown_min)))) : DEFAULTS.circuit_breaker_cooldown_min,
            allow_critical_bypass_hourly: src.allow_critical_bypass_hourly !== false,
        };
    }

    function renderToDom(antiCfg) {
        const c = normalize(antiCfg);
        const setChk = (id, v) => { const el = document.getElementById(id); if (el) el.checked = Boolean(v); };
        const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = String(v); };
        setChk('cmp-ext-as-enabled', c.enabled);
        setVal('cmp-ext-as-min-sev', c.min_severity_for_external);
        setVal('cmp-ext-as-max-hour', c.max_per_hour);
        setVal('cmp-ext-as-max-day', c.max_per_day);
        setVal('cmp-ext-as-ev-cd', c.min_interval_per_event_sec);
        setVal('cmp-ext-as-dedup', c.dedup_window_sec);
        setVal('cmp-ext-as-cb-thresh', c.circuit_breaker_threshold);
        setVal('cmp-ext-as-cb-cd', c.circuit_breaker_cooldown_min);
        setChk('cmp-ext-as-crit-bypass', c.allow_critical_bypass_hourly);

        const body = document.getElementById('cmp-ext-as-fields');
        if (body) body.style.opacity = c.enabled ? '1' : '0.55';
    }

    function readFromDom(fallbackCfg) {
        const base = normalize(fallbackCfg);
        const chk = (id, def) => { const el = document.getElementById(id); return el ? Boolean(el.checked) : def; };
        const num = (id, def) => { const el = document.getElementById(id); return el ? Number(el.value) : def; };
        const val = (id, def) => { const el = document.getElementById(id); return el ? el.value : def; };
        return normalize({
            enabled: chk('cmp-ext-as-enabled', base.enabled),
            min_severity_for_external: val('cmp-ext-as-min-sev', base.min_severity_for_external),
            max_per_hour: num('cmp-ext-as-max-hour', base.max_per_hour),
            max_per_day: num('cmp-ext-as-max-day', base.max_per_day),
            min_interval_per_event_sec: num('cmp-ext-as-ev-cd', base.min_interval_per_event_sec),
            dedup_window_sec: num('cmp-ext-as-dedup', base.dedup_window_sec),
            circuit_breaker_threshold: num('cmp-ext-as-cb-thresh', base.circuit_breaker_threshold),
            circuit_breaker_cooldown_min: num('cmp-ext-as-cb-cd', base.circuit_breaker_cooldown_min),
            allow_critical_bypass_hourly: chk('cmp-ext-as-crit-bypass', base.allow_critical_bypass_hourly),
        });
    }

    function renderLiveStatus(data) {
        const host = document.getElementById('cmp-ext-as-status-pills');
        if (!host) return;
        const chs = (data && data.channels) || {};
        const pills = [];
        Object.entries(chs).forEach(([ch, st]) => {
            const hrMax = st.max_per_hour > 0 ? st.max_per_hour : '∞';
            const dayMax = st.max_per_day > 0 ? st.max_per_day : '∞';
            const warnDay = st.max_per_day > 0 && st.sent_last_day >= st.max_per_day;
            const cls = st.circuit_open || warnDay ? 'is-warn' : '';
            const stateTxt = st.circuit_open
                ? ` · PAUSED ${Math.max(1, Math.ceil(st.circuit_remaining_sec / 60))}m`
                : '';
            const supTxt = st.suppressed_total > 0 ? ` · Blocked: ${st.suppressed_total}` : '';
            const tip = st.last_trip_reason
                ? `Circuit breaker open: ${st.last_trip_reason}`
                : `${ch}: ${st.sent_last_hour}/${hrMax} last hour, ${st.sent_last_day}/${dayMax} last 24h`;
            pills.push(`<span class="cmp-meta-pill ${cls}" style="font-size:0.72rem;" title="${esc(tip)}"><i class="fas ${st.circuit_open ? 'fa-ban' : 'fa-shield-halved'}"></i> ${esc(ch)}: ${st.sent_last_hour}/${hrMax} hr · ${st.sent_last_day}/${dayMax} day${esc(supTxt)}${esc(stateTxt)}</span>`);
        });
        host.innerHTML = pills.join(' ') || '<span style="font-size:0.74rem; color:var(--muted);">No external traffic yet.</span>';

        const tabBadge = document.getElementById('cmp-ext-as-tab-badge');
        if (tabBadge) {
            let totalSup = 0;
            let anyOpen = false;
            Object.values(chs).forEach((st) => {
                totalSup += Number(st.suppressed_total || 0);
                if (st.circuit_open) anyOpen = true;
            });
            if (anyOpen) {
                tabBadge.textContent = 'PAUSED';
                tabBadge.style.display = 'inline-flex';
                tabBadge.classList.remove('is-zero');
            } else if (totalSup > 0) {
                tabBadge.textContent = String(totalSup);
                tabBadge.style.display = 'inline-flex';
                tabBadge.classList.remove('is-zero');
            } else {
                tabBadge.style.display = 'none';
                tabBadge.classList.add('is-zero');
            }
        }
    }

    async function refreshStatus() {
        try {
            const res = await fetch('/api/ext/companion/external/antispam/status', { cache: 'no-store' });
            const data = await res.json();
            if (res.ok && data.ok) renderLiveStatus(data);
        } catch (_) {}
    }

    async function resetGuard(channel) {
        try {
            const res = await fetch('/api/ext/companion/external/antispam/reset', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(channel ? { channel } : {}),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                renderLiveStatus(data);
                if (typeof NS.showStatus === 'function') NS.showStatus('✓ Anti-spam counters and circuit breakers reset.', false);
            }
        } catch (err) {
            if (typeof NS.showStatus === 'function') NS.showStatus('Reset failed: ' + err, true);
        }
    }

    NS.ExternalAntiSpam = {
        DEFAULTS,
        normalize,
        renderToDom,
        readFromDom,
        refreshStatus,
        resetGuard,
    };

    window.companionResetExternalAntiSpam = () => resetGuard('');
    window.companionRefreshExternalAntiSpam = refreshStatus;
})();
