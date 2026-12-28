/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_rules_pills.js
 * Pure badge/pill formatters and style label helpers for the Event Rules Matrix.
 * Displays unified `execution_action` / `execution_mode` badges (no legacy context_action pills).
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    const STYLE_LABELS = {
        creative_live: 'Creative Live',
        persona_llm: 'Guided LLM',
        template_fast: 'Static Template',
    };

    function styleLabel(mode) {
        return STYLE_LABELS[String(mode || '').trim()] || 'Creative Live';
    }

    function esc(x) {
        return (NS.escHtml || ((v) => String(v)))(x);
    }

    function formatTriggerMetaPill(meta) {
        if (!meta) return '';
        const tType = meta.trigger_type || 'bus_event';
        const tc = meta.trigger_config || {};
        if (tType === 'daily_time' && tc.time) {
            const daysTxt = Array.isArray(tc.days) && tc.days.length && tc.days.length < 7 ? ` · ${tc.days.join(',')}` : '';
            return `<span class="cmp-meta-pill" title="Daily scheduled time"><i class="fas fa-clock"></i> ${esc(tc.time + daysTxt)}</span>`;
        }
        if (tType === 'interval' && tc.every_minutes) {
            return `<span class="cmp-meta-pill" title="Recurring interval"><i class="fas fa-repeat"></i> Every ${Number(tc.every_minutes)}m</span>`;
        }
        if (tType === 'inactivity' && tc.inactivity_minutes) {
            return `<span class="cmp-meta-pill" title="Daytime inactivity watch"><i class="fas fa-hourglass-half"></i> Idle ${Number(tc.inactivity_minutes)}m</span>`;
        }
        if (tType === 'metric_watch' && tc.metric) {
            const tgt = tc.target ? ` ${tc.target}` : '';
            const opMap = { gte: '≥', lte: '≤', gt: '>', lt: '<', stopped: 'stopped', running: 'running', down: 'down', up: 'up' };
            const opTxt = opMap[tc.operator] || tc.operator || '';
            const cond = (tc.metric === 'process_state' || tc.metric === 'http_health')
                ? `${tc.target || tc.metric} ${opTxt}`
                : `${tc.metric}${tgt} ${opTxt} ${tc.threshold ?? ''}`;
            return `<span class="cmp-meta-pill is-action" title="Custom no-code metric sensor"><i class="fas fa-gauge-high"></i> ${esc(cond)}</span>`;
        }
        if (tType === 'bus_event' && tc.source_topic) {
            return `<span class="cmp-meta-pill" title="Listening to Event Bus topic"><i class="fas fa-plug"></i> ${esc(tc.source_topic)}</span>`;
        }
        if (tType === 'manual') {
            return `<span class="cmp-meta-pill" title="Manual / On-demand trigger"><i class="fas fa-hand-pointer"></i> Manual</span>`;
        }
        return '';
    }

    function formatThresholdMetaPill(topic, rule) {
        const p = (rule && rule.params) || {};
        if (topic === 'sys.storage.disk_low' && (p.min_free_gb !== undefined || p.min_free_pct !== undefined)) {
            const joiner = p.match_mode === 'either' ? 'OR' : 'AND';
            const drv = (p.drives && p.drives !== 'all') ? ` · ${p.drives}` : '';
            return `<span class="cmp-meta-pill" title="Active low disk threshold"><i class="fas fa-hard-drive"></i> &lt;${p.min_free_gb ?? 8}GB ${joiner} &lt;${p.min_free_pct ?? 10}%${esc(drv)}</span>`;
        }
        if (topic === 'sys.gpu.vram_critical' && p.max_vram_pct !== undefined) {
            return `<span class="cmp-meta-pill" title="Active VRAM threshold"><i class="fas fa-microchip"></i> &ge;${p.max_vram_pct}%</span>`;
        }
        if (topic === 'sys.thermal.high' && p.max_temp_c !== undefined) {
            return `<span class="cmp-meta-pill" title="Active temperature threshold"><i class="fas fa-temperature-high"></i> &ge;${p.max_temp_c}&deg;C</span>`;
        }
        if (topic === 'companion.afk.welcome_back' && p.max_items_in_summary !== undefined) {
            return `<span class="cmp-meta-pill" title="Max missed events listed in briefing"><i class="fas fa-list-ul"></i> Top ${p.max_items_in_summary}</span>`;
        }
        if (rule && rule.precision_mode) {
            return `<span class="cmp-meta-pill" title="Precision register override (keeps active Soul)"><i class="fas fa-crosshairs"></i> ${esc(rule.precision_mode)}</span>`;
        }
        return '';
    }

    function formatCondExecPills(rule, meta) {
        const parts = [];
        const mf = (rule && rule.match_filter && rule.match_filter.field) ? rule.match_filter : (meta && meta.match_filter);
        if (mf && mf.field && mf.value !== undefined && String(mf.value).trim() !== '') {
            parts.push(`<span class="cmp-meta-pill" title="Payload condition filter"><i class="fas fa-filter"></i> ${esc(`${mf.field} ${mf.operator || 'contains'} ${mf.value}`)}</span>`);
        }
        const ex = (rule && rule.execution_action) || (meta && meta.execution_action) || 'none';
        if (ex && ex !== 'none') {
            const ep = (rule && rule.execution_params && Object.keys(rule.execution_params).length) ? rule.execution_params : ((meta && meta.execution_params) || {});
            const mode = (rule && rule.execution_mode) || (meta && meta.execution_mode) || 'after_append';
            let lbl = ex;
            if (ex === 'run_module_tool' && ep.module && ep.method) lbl = `${ep.module}.${ep.method}`;
            else if (ex === 'run_slash_command' && ep.command) lbl = String(ep.command).split(/\s+/)[0];
            else if (ex === 'run_shell_command') lbl = 'shell';
            else if (ex === 'trigger_flow' && ep.flow_id) lbl = `flow:${ep.flow_id}`;
            const modeIcon = mode === 'silent_only' ? 'fa-volume-xmark' : (mode === 'before_context' ? 'fa-arrow-left' : 'fa-play-circle');
            const modeHint = mode === 'silent_only' ? 'Silent Only' : (mode === 'before_context' ? 'Before (Context)' : 'After & Append');
            parts.push(`<span class="cmp-meta-pill is-action" title="Action (${esc(modeHint)}): ${esc(lbl)}"><i class="fas ${modeIcon}"></i> ${esc(lbl)}</span>`);
        }
        return parts.join('');
    }

    function formatWatchdogWarningPill(topic, ruleEnabled) {
        if (!ruleEnabled) return '';
        const cfg = NS.getConfig && NS.getConfig();
        const wd = (cfg && cfg.network_watchdog) || {};
        if (!topic.startsWith('net.')) return '';
        if (wd.enabled === false) {
            return '<span class="cmp-meta-pill is-warn" title="Sys Net Watchdog is disabled in Guards, Net & ICE tab."><i class="fas fa-triangle-exclamation"></i> Watchdog OFF</span>';
        }
        if (topic === 'net.lan.unknown_device' && wd.arp_scan_enabled === false) {
            return '<span class="cmp-meta-pill is-warn" title="LAN ARP Intrusion Guard is disabled."><i class="fas fa-triangle-exclamation"></i> ARP Guard OFF</span>';
        }
        if (topic === 'net.vpn_or_proxy.dropped' && wd.check_proxy_vpn === false) {
            return '<span class="cmp-meta-pill is-warn" title="Proxy / VPN Monitoring is disabled."><i class="fas fa-triangle-exclamation"></i> Proxy Check OFF</span>';
        }
        if (topic === 'net.ip.changed' && wd.check_public_ip === false) {
            return '<span class="cmp-meta-pill is-warn" title="Public IP Monitoring is disabled."><i class="fas fa-triangle-exclamation"></i> IP Watch OFF</span>';
        }
        return '';
    }

    function buildRuleBadgesHtml(topic, rule, meta) {
        const sourcePackId = meta && meta.source_pack_id ? String(meta.source_pack_id) : '';
        const isCustom = meta && meta.is_builtin === false && !sourcePackId;
        const isEditedBuiltin = Boolean(meta && meta.is_builtin && meta.is_overridden_builtin);
        const packBadge = sourcePackId
            ? `<span class="cmp-meta-pill is-pack" title="Provided by HPM Flow Pack: ${esc(meta.source_pack_name || sourcePackId)}"><i class="fas fa-diagram-project"></i> ${esc(sourcePackId)}</span>`
            : '';
        const customBadge = isCustom
            ? '<span class="cmp-meta-pill is-custom">Custom</span>'
            : (isEditedBuiltin ? '<span class="cmp-meta-pill is-custom" title="Customized built-in event (click Edit to reset to built-in)">Edited</span>' : '');
        const tc = (meta && meta.trigger_config) || {};
        const flowBadge = tc.flow_graph_mode === 'advanced'
            ? `<span class="cmp-meta-pill is-pack" title="Advanced multi-node Flow graph (edit in Flows)"><i class="fas fa-diagram-project"></i> Flow Graph</span>`
            : (tc.linked_flow_id ? `<span class="cmp-meta-pill" title="Synced with Hecos Flow: ${esc(tc.linked_flow_id)}"><i class="fas fa-diagram-project"></i> Synced</span>` : '');
        return [
            packBadge,
            customBadge,
            flowBadge,
            formatTriggerMetaPill(meta),
            formatThresholdMetaPill(topic, rule),
            formatCondExecPills(rule, meta),
            formatWatchdogWarningPill(topic, Boolean(rule && rule.enabled)),
        ].join('');
    }

    function buildChannelPillsHtml(topic, channels) {
        const channelsAll = NS.CHANNELS_ALL || [];
        const activeList = Array.isArray(channels) ? channels : [];
        return channelsAll.map((ch) => {
            const active = activeList.includes(ch.id);
            const tip = ch.desc ? `${ch.label} — ${ch.desc}` : ch.label;
            return `<button type="button" class="cmp-ch-pill ${active ? 'is-active' : ''}"
                aria-pressed="${active ? 'true' : 'false'}"
                data-rule-ch="${ch.id}"
                title="${esc(tip)}"
                onclick="window.companionToggleRuleChannel('${esc(topic)}', '${ch.id}', this)">
                <i class="fas ${ch.icon}"></i> ${esc(ch.label)}
            </button>`;
        }).join('');
    }

    NS.RulesPills = {
        STYLE_LABELS, styleLabel, formatTriggerMetaPill, formatThresholdMetaPill,
        formatCondExecPills, formatWatchdogWarningPill, buildRuleBadgesHtml, buildChannelPillsHtml,
    };
})();
