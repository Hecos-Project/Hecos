/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_telemetry_lan.js
 * Central Hub live telemetry header tiles, 15s background polling,
 * interactive Quick Test runner, and LAN ARP device discovery + 1-click Trust.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    let _telemetryTimer = null;
    let _lanDeviceCache = {};

    NS.renderTelemetry = function (status) {
        if (!status) return;
        const engEl = document.getElementById('cmp-stat-engine');
        const netEl = document.getElementById('cmp-stat-network');
        const wdEl = document.getElementById('cmp-stat-watchdog');
        const lockEl = document.getElementById('cmp-stat-cloud-lock');
        const quietEl = document.getElementById('cmp-stat-quiet');
        const quietTile = document.getElementById('cmp-stat-quiet-tile');
        const quietBadge = document.getElementById('cmp-quiet-live-badge');
        const delEl = document.getElementById('cmp-stat-delivered');
        const pauseLabel = document.getElementById('cmp-pause-label');

        if (engEl) {
            const label = !status.enabled ? 'OFF' : (status.session_paused ? 'PAUSED (DND)' : 'ACTIVE');
            engEl.textContent = label;
            engEl.className = 'cmp-stat-val ' + (!status.enabled ? 'is-err' : (status.session_paused ? 'is-warn' : 'is-ok'));
        }
        if (netEl) {
            netEl.textContent = status.network_offline ? 'OFFLINE' : 'ONLINE';
            netEl.className = 'cmp-stat-val ' + (status.network_offline ? 'is-err' : 'is-ok');
        }
        if (wdEl) {
            const wdObj = status.watchdog || {};
            const wdRunning = Boolean(wdObj.running);
            const wdAvail = wdObj.available !== false;
            if (!wdAvail) {
                wdEl.textContent = wdObj.dependency_reason === 'outdated' ? 'UPDATE SYS_NET' : 'MISSING SYS_NET';
                wdEl.className = 'cmp-stat-val is-err';
            } else {
                wdEl.textContent = wdRunning ? 'MONITORING' : 'STOPPED';
                wdEl.className = 'cmp-stat-val ' + (wdRunning ? 'is-ok' : 'is-warn');
            }
            const depBanner = document.getElementById('cmp-wd-dep-banner');
            const depTitle = document.getElementById('cmp-wd-dep-title');
            const depMsg = document.getElementById('cmp-wd-dep-msg');
            if (depBanner) {
                depBanner.style.display = wdAvail ? 'none' : 'block';
                if (!wdAvail && depTitle && depMsg) {
                    const isOutdated = wdObj.dependency_reason === 'outdated';
                    depTitle.textContent = isOutdated
                        ? 'Update required: Sys Net (>= 2.1.0)'
                        : 'Missing dependency: Sys Net (>= 2.1.0)';
                    depMsg.innerHTML = isOutdated
                        ? 'Installed <code>sys_net</code> is outdated (&lt; 2.1.0, missing watchdog). Update <strong>Sys Net</strong> in Package Manager to activate connectivity, IP, VPN, and LAN MAC alerts.'
                        : 'Network outage, public IP, VPN, and LAN MAC/ARP alerts require the <strong>Sys Net</strong> (<code>sys_net</code> &ge; 2.1.0) package to be installed.';
                }
            }
        }
        if (lockEl) {
            const locked = status.cloud_failover_locked !== false;
            lockEl.textContent = locked ? 'LOCKED (SAFE)' : 'OPT-IN UNLOCKED';
            lockEl.className = 'cmp-stat-val ' + (locked ? 'is-locked' : 'is-warn');
        }
        if (quietEl) {
            const qEnabled = status.quiet_hours_enabled !== false;
            const qActive = Boolean(status.quiet_hours_active);
            const qWinRaw = String(status.quiet_hours_window || '').trim();
            const qWinParen = qWinRaw ? ` (${qWinRaw})` : '';
            const qWinHtml = qWinRaw ? `<span class="cmp-stat-subwin">${NS.escHtml(qWinRaw)}</span>` : '';
            const qOv = status.quiet_hours_override;
            if (!qEnabled) {
                quietEl.innerHTML = `<span><i class="fas fa-bell"></i> ${qOv === 'off' ? 'TEMP OFF' : 'OFF'}</span>${qWinHtml}`;
                quietEl.className = 'cmp-stat-val is-split';
            } else if (qActive) {
                const lbl = qOv === 'on' ? 'MANUAL' : 'NIGHT';
                quietEl.innerHTML = `<span><i class="fas fa-moon"></i> ${lbl}</span>${qWinHtml}`;
                quietEl.className = 'cmp-stat-val is-night is-split';
            } else {
                quietEl.innerHTML = `<span><i class="fas fa-sun"></i> DAYTIME</span>${qWinHtml}`;
                quietEl.className = 'cmp-stat-val is-ok is-split';
            }
            if (quietTile) {
                quietTile.classList.toggle('is-night-active', Boolean(qEnabled && qActive));
                quietTile.title = qActive && qEnabled
                    ? `Night Mode / Quiet Hours active${qWinParen}${qOv === 'on' ? ' (Manual override)' : ''}`
                    : `Night Mode / Quiet Hours${qWinParen}: ${qEnabled ? 'Daytime (inactive)' : 'Disabled'}`;
            }
            if (quietBadge) {
                quietBadge.style.display = (qEnabled && qActive) ? 'inline-flex' : 'none';
                quietBadge.title = `Night Mode / Quiet Hours is active right now${qWinParen}: non-critical proactive messages are delivered as text without spoken TTS.`;
            }
            const nightBtn = document.getElementById('cmp-night-btn');
            const nightIcon = document.getElementById('cmp-night-icon');
            const nightLbl = document.getElementById('cmp-night-label');
            if (nightBtn && nightLbl) {
                const isNightNow = Boolean(qEnabled && qActive);
                if (nightIcon) nightIcon.className = isNightNow ? 'fas fa-sun' : 'fas fa-moon';
                nightLbl.textContent = isNightNow ? 'Disable Night' : 'Night Mode';
                nightBtn.title = isNightNow
                    ? `Night Mode ACTIVE${qWinParen} — Click to turn OFF temporarily · Right-click to reset Auto`
                    : `Night Mode INACTIVE${qWinParen} — Click to turn ON temporarily · Right-click to reset Auto`;
            }
        }
        if (delEl) delEl.textContent = String((status.stats && status.stats.delivered) ?? 0);
        if (pauseLabel) pauseLabel.textContent = status.session_paused ? 'Resume Session' : 'Pause Session (DND)';
    };

    window.companionRunQuickTest = async function (eventType, simulateOffline, btnEl) {
        const esc = NS.escHtml;
        const origHtml = btnEl ? btnEl.innerHTML : '';
        if (btnEl) {
            btnEl.disabled = true;
            btnEl.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Testing...';
        }
        const ruleCard = document.querySelector(`.cmp-rule-item[data-topic="${CSS.escape(eventType)}"]`);
        const inlineBox = ruleCard ? ruleCard.querySelector('.cmp-rule-test-result') : null;
        if (inlineBox) {
            inlineBox.style.display = 'block';
            inlineBox.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Generating announcement &amp; voice...';
        }
        NS.showStatus(`Running test '${eventType}'...`, false);
        try {
            const res = await fetch('/api/ext/companion/test', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    event_type: eventType,
                    simulate_offline: simulateOffline ? true : null,
                    ignore_rule_disabled: true,
                }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                if (data.status) NS.renderTelemetry(data.status);
                if (data.suppressed) {
                    const msg = `Test suppressed by policy: ${data.reason}`;
                    if (inlineBox) inlineBox.textContent = msg;
                    NS.showStatus(msg, true);
                    NS.showToast(msg, true);
                } else {
                    const ev = data.event || {};
                    const text = ev.text || 'Delivered';
                    const fo = ev.failover_mode || 'none';
                    const langTag = ev.language ? ev.language.toUpperCase() : '';
                    const styleTag = ev.style_used || '';
                    const preset = ev.preset_name ? `[${ev.preset_name}] ` : '';
                    const audioUrl = ev.audio_url || '';

                    if (audioUrl && ev.auto_play_browser !== false) {
                        window.companionPlayAudio(audioUrl);
                    }
                    if (inlineBox) {
                        const replayBtn = audioUrl
                            ? `<button type="button" class="cmp-btn-mini" style="margin-left:8px;" onclick="window.companionPlayAudio('${esc(audioUrl)}')"><i class="fas fa-volume-high"></i> Replay</button>`
                            : '';
                        const metaChips = [langTag, styleTag, fo !== 'none' ? `failover:${fo}` : ''].filter(Boolean).join(' · ');
                        inlineBox.innerHTML = `<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
                            <span><strong>${esc(preset)}</strong>${esc(text)} <em style="color:var(--muted);font-size:0.86em;">(${esc(metaChips)})</em></span>
                            ${replayBtn}
                        </div>`;
                    }
                    NS.showStatus(`✓ Delivered (${langTag} · ${styleTag}): ${preset}${text}`, false);
                    NS.showToast(`${preset}${text}`, false);
                }
                if (typeof window.companionRefreshJournal === 'function') window.companionRefreshJournal();
            } else {
                const errMsg = 'Test failed: ' + (data.error || 'Unknown error');
                if (inlineBox) inlineBox.textContent = errMsg;
                NS.showStatus(errMsg, true);
                NS.showToast(errMsg, true);
            }
        } catch (err) {
            const errMsg = 'Test error: ' + err;
            if (inlineBox) inlineBox.textContent = errMsg;
            NS.showStatus(errMsg, true);
            NS.showToast(errMsg, true);
        } finally {
            if (btnEl) {
                btnEl.disabled = false;
                btnEl.innerHTML = origHtml;
            }
        }
    };

    NS.refreshLanDevices = async function (opts) {
        const container = document.getElementById('cmp-lan-devices-list');
        if (!container) return;
        const esc = NS.escHtml;
        const forceRefresh = Boolean(opts && opts.refresh);
        if (forceRefresh) {
            container.innerHTML = '<div style="color:var(--muted); font-size:0.79rem;"><i class="fas fa-spinner fa-spin"></i> Probing LAN device names (UPnP/SSDP, DNS, NetBIOS)...</div>';
        }
        try {
            const url = forceRefresh ? '/api/ext/companion/lan/devices?refresh=1' : '/api/ext/companion/lan/devices';
            const res = await fetch(url);
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const data = await res.json();
            const devices = (data && data.ok && Array.isArray(data.devices)) ? data.devices : [];
            const trusted = new Set((data.trusted_macs || []).map((m) => String(m || '').toLowerCase().replace(/-/g, ':')));
            const devNames = (data && data.device_names && typeof data.device_names === 'object') ? data.device_names : {};
            const cfg = NS.getConfig && NS.getConfig();
            if (cfg && cfg.network_watchdog) {
                cfg.network_watchdog.device_names = { ...devNames };
            }
            _lanDeviceCache = {};
            if (!devices.length) {
                container.innerHTML = '<div style="color:var(--muted); font-size:0.79rem;">No LAN ARP devices discovered yet (watchdog scans periodically while active).</div>';
                return;
            }
            const srcLabels = { alias: 'Alias', ssdp: 'UPnP', ssdp_vendor: 'UPnP', dns: 'DNS', netbios: 'NetBIOS' };
            container.innerHTML = devices.slice(0, 24).map((d) => {
                const mac = String(d.mac || '').toLowerCase().replace(/-/g, ':');
                const ip = String(d.ip || '');
                const alias = String(d.alias || devNames[mac] || '');
                const displayName = String(alias || d.device_name || d.hostname || '').trim();
                _lanDeviceCache[mac] = displayName;
                const nameSrc = String(alias ? 'alias' : (d.name_source || ''));
                const isRandom = Boolean(d.is_random_mac);
                const isTrusted = trusted.has(mac) || Boolean(d.trusted);

                const srcBadge = nameSrc
                    ? `<span class="cmp-lan-badge is-src">${esc(srcLabels[nameSrc] || nameSrc)}</span>`
                    : '';
                const randBadge = isRandom
                    ? '<span class="cmp-lan-badge is-rand" title="Locally-administered (private/randomized) MAC address — typical on smartphones, tablets, and laptops.">Private MAC</span>'
                    : '';
                const primaryTitle = displayName
                    ? `<strong class="cmp-lan-dev-name">${esc(displayName)}</strong> ${srcBadge} ${randBadge}`
                    : `<strong class="cmp-lan-dev-name is-unnamed">${esc(ip || 'LAN Host')}</strong> ${randBadge}`;
                const subLine = displayName
                    ? `<span class="cmp-lan-dev-meta">${esc(ip || '?')} · <code>${esc(mac)}</code>${d.manufacturer && !alias ? ' · ' + esc(d.manufacturer) : ''}</span>`
                    : `<span class="cmp-lan-dev-meta"><code>${esc(mac)}</code> · <em style="opacity:0.75;">no hostname reported</em></span>`;

                const renameBtn = `<button type="button" class="btn btn-sm btn-secondary cmp-lan-btn" onclick="window.companionRenameLanDevice('${esc(mac)}')" title="Set friendly device name (e.g. TV Lab)">
                    <i class="fas fa-pen"></i>
                </button>`;
                const clearAliasBtn = alias
                    ? `<button type="button" class="btn btn-sm btn-secondary cmp-lan-btn" onclick="window.companionSaveLanDeviceName('${esc(mac)}', '')" title="Remove custom alias">
                        <i class="fas fa-xmark"></i>
                    </button>`
                    : '';
                const trustHtml = isTrusted
                    ? '<span class="cmp-ab-pill is-pub"><i class="fas fa-check" style="margin-right:3px;"></i>Trusted</span>'
                    : `<button type="button" class="btn btn-sm btn-secondary cmp-lan-btn" onclick="window.companionTrustLanMac('${esc(mac)}')">
                           <i class="fas fa-shield-check"></i> Trust
                       </button>`;
                return `<div class="cmp-lan-dev-row">
                    <div class="cmp-lan-dev-info">
                        <div class="cmp-lan-dev-title">${primaryTitle}</div>
                        ${subLine}
                    </div>
                    <div class="cmp-lan-dev-actions">
                        ${renameBtn}
                        ${clearAliasBtn}
                        ${trustHtml}
                    </div>
                </div>`;
            }).join('');
        } catch (_) {
            container.innerHTML = '<div style="color:var(--muted); font-size:0.79rem;">LAN ARP device table unavailable right now.</div>';
        }
    };

    window.companionSaveLanDeviceName = async function (mac, name) {
        if (!mac) return;
        try {
            const res = await fetch('/api/ext/companion/lan/rename', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ mac, name: String(name || '').trim() }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                const cfg = NS.getConfig && NS.getConfig();
                if (cfg && cfg.network_watchdog && data.device_names) {
                    cfg.network_watchdog.device_names = { ...data.device_names };
                }
                NS.showStatus(data.name ? `✓ Device ${mac} named "${data.name}".` : `✓ Removed custom name for ${mac}.`, false);
                NS.refreshLanDevices();
            } else {
                NS.showStatus('Rename failed: ' + (data.error || 'Unknown error'), true);
            }
        } catch (err) {
            NS.showStatus('Rename error: ' + err, true);
        }
    };

    window.companionRenameLanDevice = async function (mac) {
        if (!mac) return;
        const currentName = _lanDeviceCache[mac] || '';
        if (typeof NS.promptModal === 'function') {
            const result = await NS.promptModal({
                title: 'Name LAN Device',
                message: `Assign a friendly name for ${mac} (used in Proactive Companion alerts before IP & MAC).`,
                value: currentName || '',
                placeholder: 'e.g. TV Lab, Router, Phone',
                confirmLabel: 'Save Name',
                iconClass: 'fas fa-tag',
            });
            if (!result) return;
            await window.companionSaveLanDeviceName(mac, result.value);
        } else {
            const val = window.prompt(`Friendly name for ${mac}:`, currentName || '');
            if (val === null) return;
            await window.companionSaveLanDeviceName(mac, val);
        }
    };

    window.companionTrustLanMac = async function (mac) {
        if (!mac) return;
        try {
            const res = await fetch('/api/ext/companion/lan/trust', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ mac }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                const macsEl = document.getElementById('cmp-wd-macs');
                if (macsEl && Array.isArray(data.trusted_macs)) {
                    macsEl.value = data.trusted_macs.join('\n');
                }
                const cfg = NS.getConfig && NS.getConfig();
                if (cfg && cfg.network_watchdog && Array.isArray(data.trusted_macs)) {
                    cfg.network_watchdog.trusted_macs = data.trusted_macs;
                }
                NS.showStatus(`✓ Trusted LAN MAC ${mac}.`, false);
                NS.refreshLanDevices();
            } else {
                NS.showStatus('Trust MAC failed: ' + (data.error || 'Unknown error'), true);
            }
        } catch (err) {
            NS.showStatus('Trust MAC error: ' + err, true);
        }
    };

    NS.startLiveTelemetryPolling = function () {
        if (_telemetryTimer) clearInterval(_telemetryTimer);
        _telemetryTimer = setInterval(async () => {
            if (document.visibilityState !== 'visible') return;
            const tabEl = document.getElementById('tab-companion');
            if (!tabEl || !tabEl.classList.contains('active')) return;
            try {
                const res = await fetch('/api/ext/companion/status');
                const data = await res.json();
                if (res.ok && data.ok && data.status) {
                    NS.renderTelemetry(data.status);
                }
            } catch (_) {}
        }, 15000);
    };
})();
