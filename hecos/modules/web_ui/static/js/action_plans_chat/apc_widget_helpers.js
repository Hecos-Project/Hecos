/**
 * MODULE: action_plans_chat/apc_widget_helpers.js
 * PURPOSE: Shared state, escaping/i18n helpers, preset selector rendering,
 *          markdown/blueprint formatting, and session dismissal persistence.
 */

(function () {
  const ns = (window._HecosActionPlanChat = window._HecosActionPlanChat || {});
  const DISMISSED_PLANS_KEY = 'hecos_ap_dismissed_ids';

  ns._widgetState = ns._widgetState || {
    collapsed: false,
    lastPlan: null,
    prevPlanStatus: '',
    lastHandlers: null,
    launchingPlanId: '',
    launchingMode: 'execute',
    reviseOpen: false,
    modalOpen: false,
    modalEditMode: false,
    escBound: false,
    stepsResizeObserver: null,
    isDraggingResize: false,
    uiState: null,
    sessionHeightPx: 0,
  };

  function _readDismissedIds() {
    try {
      const raw = JSON.parse(sessionStorage.getItem(DISMISSED_PLANS_KEY) || '[]');
      return Array.isArray(raw) ? raw.map((x) => String(x)) : [];
    } catch (_) {
      return [];
    }
  }

  function isPlanDismissed(planId) {
    const clean = String(planId || '').trim();
    return Boolean(clean && _readDismissedIds().includes(clean));
  }

  function setPlanDismissed(planId, dismissed = true) {
    const clean = String(planId || '').trim();
    if (!clean) return;
    let cur = _readDismissedIds();
    if (dismissed) {
      if (!cur.includes(clean)) cur.push(clean);
      cur = cur.slice(-30);
    } else {
      cur = cur.filter((id) => id !== clean);
    }
    try {
      sessionStorage.setItem(DISMISSED_PLANS_KEY, JSON.stringify(cur));
    } catch (_) {}
  }

  function tr(key, fallbackEn) {
    const val = (window.I18N && window.I18N[key]) || (typeof window.t === 'function' ? window.t(key) : '');
    return (val && val !== key) ? val : fallbackEn;
  }

  function esc(s) {
    return String(s ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function stepIcon(st) {
    if (st === 'done') return '<span style="color:var(--state-ok);">✓</span>';
    if (st === 'running') return '<i class="fas fa-circle-notch fa-spin" style="color:var(--state-active);"></i>';
    if (st === 'failed') return '<span style="color:var(--state-err);">✗</span>';
    if (st === 'skipped') return '<span style="color:var(--muted);">−</span>';
    return '<span style="color:var(--muted);opacity:0.75;">○</span>';
  }

  function statusLabel(st, planMode) {
    const low = String(st || '').toLowerCase();
    if (low === 'awaiting_approval' && String(planMode || '').toLowerCase() === 'plan_only') {
      return tr('ap_chat_st_ready', 'Plan Ready');
    }
    const map = {
      awaiting_approval: tr('ap_chat_st_awaiting', 'Awaiting Approval'),
      running: tr('ap_chat_st_running', 'Active Plan'),
      completed: tr('ap_chat_st_completed', 'Completed'),
      interrupted: tr('ap_chat_st_interrupted', 'Interrupted'),
      paused: tr('ap_chat_st_paused', 'Paused'),
      failed: tr('ap_chat_st_failed', 'Failed'),
      cancelled: tr('ap_chat_st_cancelled', 'Cancelled'),
    };
    return map[low] || st || tr('ap_chat_st_default', 'Plan');
  }

  function shortModelName(rawModel) {
    const clean = String(rawModel || '').trim();
    if (!clean) return '';
    return clean.split('/').pop();
  }

  function buildCoderPresetOptionsHtml() {
    const allSouls = Array.isArray(window.sfState?.souls) ? window.sfState.souls : [];
    const planningSouls = [];
    const coderSouls = [];
    const otherSouls = [];

    for (const s of allSouls) {
      const id = String(s?.meta?.id || '').trim();
      if (!id) continue;
      const name = String(s?.meta?.name || id).trim();
      const rawModel = String(s?.model?.model_name || '').trim();
      const shortModel = shortModelName(rawModel);
      const tags = Array.isArray(s?.meta?.tags) ? s.meta.tags.map((t) => String(t).toLowerCase()) : [];
      const icon = String(s?.meta?.icon || '').trim();
      const isCoder = id.toLowerCase().includes('coder') || tags.includes('coding') || tags.includes('coder');
      const isPlanning = !isCoder && (
        id.toLowerCase().includes('plan') ||
        id.toLowerCase().includes('storyboard') ||
        tags.includes('planning') ||
        tags.includes('storyboard') ||
        tags.includes('image_gen')
      );
      const entry = { id, name, rawModel, shortModel, icon };
      if (isPlanning) {
        planningSouls.push(entry);
      } else if (isCoder) {
        coderSouls.push(entry);
      } else {
        otherSouls.push(entry);
      }
    }

    if (planningSouls.length === 0 && coderSouls.length === 0 && otherSouls.length === 0) {
      coderSouls.push({ id: 'hecos_coder', name: 'Hecos Coder', rawModel: '', shortModel: '', icon: '💻' });
    }

    const activeId = String(window.sfState?.activeSoulId || '').trim();
    const allIds = new Set([
      ...planningSouls.map((p) => p.id),
      ...coderSouls.map((c) => c.id),
      ...otherSouls.map((o) => o.id),
    ]);
    const selectedId = (activeId && allIds.has(activeId)) ? activeId : '';

    const fmtLabel = (item, prefix = '') =>
      `${prefix}${item.name}${item.shortModel ? ` (${item.shortModel})` : ''}`;

    const fmtFullTitle = (item, prefix = '') =>
      `${prefix}${item.name}${item.rawModel ? ` — ${item.rawModel}` : ''}`;

    const renderOpt = (item, fallbackPrefix = '') => {
      const pfx = item.icon ? `${item.icon} ` : fallbackPrefix;
      const disp = fmtLabel(item, pfx);
      const tip = fmtFullTitle(item, pfx);
      return `<option value="${esc(item.id)}" data-display-label="${esc(disp)}" data-full-title="${esc(tip)}" title="${esc(tip)}"${item.id === selectedId ? ' selected' : ''}>${esc(disp)}</option>`;
    };

    const defaultDisp = '⚡ Current Chat Model';
    const defaultTip = '⚡ Current Chat Model — Use the active chat preset/model';
    const defaultOpt = `<option value="" data-display-label="${esc(defaultDisp)}" data-full-title="${esc(defaultTip)}" title="${esc(defaultTip)}"${!selectedId ? ' selected' : ''}>${esc(defaultDisp)}</option>`;

    let groupsHtml = '';
    if (planningSouls.length > 0) {
      groupsHtml += `<optgroup label="Planning &amp; Creative Presets">${planningSouls.map((p) => renderOpt(p, '🗺️ ')).join('')}</optgroup>`;
    }
    if (coderSouls.length > 0) {
      groupsHtml += `<optgroup label="Coder Presets">${coderSouls.map((c) => renderOpt(c, '💻 ')).join('')}</optgroup>`;
    }
    if (otherSouls.length > 0) {
      groupsHtml += `<optgroup label="Other Presets">${otherSouls.map((o) => renderOpt(o, '')).join('')}</optgroup>`;
    }

    return defaultOpt + groupsHtml;
  }

  function syncSelectVisualDisplay() {
    const sel = document.getElementById('ap-chat-coder-preset-select');
    const disp = document.getElementById('ap-chat-coder-display');
    const wrap = document.getElementById('ap-chat-coder-select-wrap');
    if (!sel) return;
    const opt = sel.options[sel.selectedIndex] || null;
    const displayTxt = opt ? (opt.dataset?.displayLabel || opt.textContent || '').trim() : '⚡ Current Chat Model';
    const tooltipTxt = opt ? (opt.dataset?.fullTitle || opt.title || displayTxt).trim() : displayTxt;
    if (disp) disp.textContent = displayTxt;
    sel.title = tooltipTxt;
    if (wrap) wrap.title = tooltipTxt;
  }

  function syncPresetOptions() {
    const sel = document.getElementById('ap-chat-coder-preset-select');
    if (!sel) return;
    sel.innerHTML = buildCoderPresetOptionsHtml();
    syncSelectVisualDisplay();
  }

  function isChatStreamingNow() {
    if (window.isStreaming) return true;
    const sid = window.chatHistoryState?.activeSessionId || '';
    if (sid && window.HecosChatStatus?.isSessionStreaming?.(sid)) return true;
    return false;
  }

  function renderFileChip(rawFile) {
    const clean = String(rawFile || '').trim();
    if (!clean) return '';
    let kindCls = 'ap-file-neutral';
    let badge = '';
    let pathText = clean;
    const m = clean.match(/^\[(NEW|MODIFY|DELETE|RENAME|TEST)\]\s*(.*)$/i);
    if (m) {
      const tag = m[1].toUpperCase();
      pathText = m[2] || clean;
      if (tag === 'NEW') kindCls = 'ap-file-new';
      else if (tag === 'MODIFY') kindCls = 'ap-file-modify';
      else if (tag === 'DELETE') kindCls = 'ap-file-delete';
      else kindCls = 'ap-file-info';
      badge = `<span class="ap-file-tag">${esc(tag)}</span>`;
    }
    return `<span class="ap-file-chip ${kindCls}" title="${esc(clean)}">${badge}${esc(pathText)}</span>`;
  }

  function buildBlueprintMarkdown(plan) {
    if (!plan) return '';
    const existingMd = String(plan.plan_markdown || '').trim();
    if (existingMd) return existingMd;

    const parts = [`# ${plan.title || 'Implementation Plan'}`];
    if (plan.goal) {
      parts.push(`## Goal\n\n${plan.goal}`);
    }
    if (Array.isArray(plan.steps) && plan.steps.length) {
      const stepBlocks = ['## Proposed Changes & Steps'];
      plan.steps.forEach((s, idx) => {
        const lines = [`### ${Number(s.index || idx + 1)}. ${s.title || ''}`];
        if (Array.isArray(s.files) && s.files.length) {
          lines.push(`- **Files:** ${s.files.map((f) => '`' + f + '`').join(', ')}`);
        }
        if (s.details) lines.push(`- **Details:** ${s.details}`);
        if (s.notes) lines.push(`- **Notes:** *${s.notes}*`);
        stepBlocks.push(lines.join('\n'));
      });
      parts.push(stepBlocks.join('\n\n'));
    }
    if (plan.verification_plan) {
      parts.push(`## Verification Plan\n\n${plan.verification_plan}`);
    }
    return parts.join('\n\n');
  }

  function colorizePlanBadges(html) {
    return String(html || '')
      .replace(/\[NEW\]/g, '<span class="ap-md-badge ap-md-new">NEW</span>')
      .replace(/\[MODIFY\]/g, '<span class="ap-md-badge ap-md-modify">MODIFY</span>')
      .replace(/\[DELETE\]/g, '<span class="ap-md-badge ap-md-delete">DELETE</span>')
      .replace(/\[RENAME\]/g, '<span class="ap-md-badge ap-md-info">RENAME</span>')
      .replace(/\[TEST\]/g, '<span class="ap-md-badge ap-md-test">TEST</span>');
  }

  function renderMarkdownSafe(md) {
    const src = String(md || '');
    if (typeof window.renderMarkdown === 'function') {
      return window.renderMarkdown(src);
    }
    let html = '';
    if (window.marked && typeof window.marked.parse === 'function') {
      html = window.marked.parse(src);
    } else {
      html = `<pre style="white-space:pre-wrap;margin:0;">${esc(src)}</pre>`;
    }
    return colorizePlanBadges(html);
  }

  function triggerPlanExport(plan, evt) {
    const fmt = evt && evt.shiftKey ? 'html' : 'md';
    const handlers = ns._widgetState?.lastHandlers;
    if (handlers?.onExport) {
      handlers.onExport(plan, { format: fmt });
    } else if (ns.api?.exportPlanNativeDialog) {
      ns.api.exportPlanNativeDialog(plan, { format: fmt });
    }
  }

  ns._widgetHelpers = {
    isPlanDismissed,
    setPlanDismissed,
    tr,
    esc,
    stepIcon,
    statusLabel,
    buildCoderPresetOptionsHtml,
    syncSelectVisualDisplay,
    syncPresetOptions,
    isChatStreamingNow,
    renderFileChip,
    buildBlueprintMarkdown,
    colorizePlanBadges,
    renderMarkdownSafe,
    triggerPlanExport,
  };
})();
