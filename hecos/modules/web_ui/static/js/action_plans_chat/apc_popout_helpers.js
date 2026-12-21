/**
 * MODULE: action_plans_chat/apc_popout_helpers.js
 * PURPOSE: Pure formatting, Markdown/blueprint rendering, preset grouping, toast,
 *          and theme-sync helpers for the Pop-out Action Plan Viewer.
 */
window._ApcPopoutHelpers = (function () {
  let _toastTimer = null;

  function _tr(key, fallbackEn) {
    const val = (window.I18N && window.I18N[key]) || '';
    return (val && val !== key) ? val : fallbackEn;
  }

  function _esc(s) {
    return String(s ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function _showBannerToast(msg) {
    let el = document.getElementById('ap-viewer-toast');
    if (!el) {
      el = document.createElement('div');
      el.id = 'ap-viewer-toast';
      el.className = 'ap-viewer-toast';
      document.body.appendChild(el);
    }
    el.textContent = String(msg || '');
    el.classList.add('is-visible');
    clearTimeout(_toastTimer);
    _toastTimer = setTimeout(() => el.classList.remove('is-visible'), 2600);
  }

  function _stepIcon(st) {
    if (st === 'done') return '<span style="color:var(--state-ok);">✓</span>';
    if (st === 'running') return '<i class="fas fa-circle-notch fa-spin" style="color:var(--state-active);"></i>';
    if (st === 'failed') return '<span style="color:var(--state-err);">✗</span>';
    if (st === 'skipped') return '<span style="color:var(--muted);">−</span>';
    return '<span style="color:var(--muted);opacity:0.75;">○</span>';
  }

  function _statusLabel(st, planMode) {
    const low = String(st || '').toLowerCase();
    if (low === 'awaiting_approval' && String(planMode || '').toLowerCase() === 'plan_only') {
      return _tr('ap_chat_st_ready', 'Plan Ready');
    }
    const map = {
      awaiting_approval: _tr('ap_chat_st_awaiting', 'Awaiting Approval'),
      running: _tr('ap_chat_st_running', 'Active Plan'),
      completed: _tr('ap_chat_st_completed', 'Completed'),
      interrupted: _tr('ap_chat_st_interrupted', 'Interrupted'),
      paused: _tr('ap_chat_st_paused', 'Paused'),
      failed: _tr('ap_chat_st_failed', 'Failed'),
      cancelled: _tr('ap_chat_st_cancelled', 'Cancelled'),
    };
    return map[low] || st || _tr('ap_chat_st_default', 'Plan');
  }

  function _renderFileChip(rawFile) {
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
      badge = `<span class="ap-file-tag">${_esc(tag)}</span>`;
    }
    return `<span class="ap-file-chip ${kindCls}" title="${_esc(clean)}">${badge}${_esc(pathText)}</span>`;
  }

  function _buildBlueprintMarkdown(plan) {
    if (!plan) return '';
    const existingMd = String(plan.plan_markdown || '').trim();
    if (existingMd) return existingMd;

    const parts = [`# ${plan.title || 'Implementation Plan'}`];
    if (plan.goal) parts.push(`## Goal\n\n${plan.goal}`);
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

  function _colorizePlanBadges(html) {
    return String(html || '')
      .replace(/\[NEW\]/g, '<span class="ap-md-badge ap-md-new">NEW</span>')
      .replace(/\[MODIFY\]/g, '<span class="ap-md-badge ap-md-modify">MODIFY</span>')
      .replace(/\[DELETE\]/g, '<span class="ap-md-badge ap-md-delete">DELETE</span>')
      .replace(/\[RENAME\]/g, '<span class="ap-md-badge ap-md-info">RENAME</span>')
      .replace(/\[TEST\]/g, '<span class="ap-md-badge ap-md-test">TEST</span>');
  }

  function _renderMarkdownSafe(md) {
    const src = String(md || '');
    if (typeof window.renderMarkdown === 'function') {
      return window.renderMarkdown(src);
    }
    let html = '';
    if (window.marked && typeof window.marked.parse === 'function') {
      html = window.marked.parse(src);
    } else {
      html = `<pre style="white-space:pre-wrap;margin:0;">${_esc(src)}</pre>`;
    }
    return _colorizePlanBadges(html);
  }

  function _shortModelName(rawModel) {
    const clean = String(rawModel || '').trim();
    return clean ? clean.split('/').pop() : '';
  }

  function _buildPresetOptionsHtml(presets, selectedPresetId, activeSoulId) {
    const planningSouls = [];
    const coderSouls = [];
    const otherSouls = [];
    for (const p of presets) {
      const id = String(p?.id || '').trim();
      if (!id) continue;
      const name = String(p?.name || id).trim();
      const rawModel = String(p?.model_name || '').trim();
      const shortModel = _shortModelName(rawModel);
      const tags = Array.isArray(p?.tags) ? p.tags : [];
      const icon = String(p?.icon || '').trim();
      const isCoder = id.toLowerCase().includes('coder') || tags.includes('coding') || tags.includes('coder');
      const isPlanning = !isCoder && (
        id.toLowerCase().includes('plan') ||
        id.toLowerCase().includes('storyboard') ||
        tags.includes('planning') ||
        tags.includes('storyboard') ||
        tags.includes('image_gen')
      );
      const entry = { id, name, rawModel, shortModel, icon };
      if (isPlanning) planningSouls.push(entry);
      else if (isCoder) coderSouls.push(entry);
      else otherSouls.push(entry);
    }
    const allIds = new Set([
      ...planningSouls.map((p) => p.id),
      ...coderSouls.map((c) => c.id),
      ...otherSouls.map((o) => o.id),
    ]);
    const effectiveSelected = (selectedPresetId && allIds.has(selectedPresetId))
      ? selectedPresetId
      : ((activeSoulId && allIds.has(activeSoulId)) ? activeSoulId : '');

    const renderOpt = (item, fallbackPrefix = '') => {
      const pfx = item.icon ? `${item.icon} ` : fallbackPrefix;
      const disp = `${pfx}${item.name}${item.shortModel ? ` (${item.shortModel})` : ''}`;
      return `<option value="${_esc(item.id)}"${item.id === effectiveSelected ? ' selected' : ''}>${_esc(disp)}</option>`;
    };

    let html = `<option value=""${!effectiveSelected ? ' selected' : ''}>⚡ Current Chat Model</option>`;
    if (planningSouls.length) {
      html += `<optgroup label="Planning &amp; Creative Presets">${planningSouls.map((p) => renderOpt(p, '🗺️ ')).join('')}</optgroup>`;
    }
    if (coderSouls.length) {
      html += `<optgroup label="Coder Presets">${coderSouls.map((c) => renderOpt(c, '💻 ')).join('')}</optgroup>`;
    }
    if (otherSouls.length) {
      html += `<optgroup label="Other Presets">${otherSouls.map((o) => renderOpt(o, '')).join('')}</optgroup>`;
    }
    return html;
  }

  function _syncViewerTheme() {
    if (!document.body) return;
    document.body.classList.remove(
      'theme-cyberpunk', 'theme-turquoise', 'theme-pirate', 'theme-elegant',
      'theme-light', 'theme-rose', 'theme-solarpunk', 'theme-corporate', 'theme-native'
    );
    try {
      const autoTheme = localStorage.getItem('hecos-ui-auto-theme') === 'true';
      const theme = autoTheme ? 'native' : (localStorage.getItem('hecos-ui-theme') || 'cyberpunk');
      if (theme && theme !== 'default') {
        document.body.classList.add('theme-' + theme);
      }
    } catch (_) {
      document.body.classList.add('theme-cyberpunk');
    }
  }


  function _buildEmptyViewerHtml({ syncedWithChat, syncLbl, importTitle, importLbl, dockTitle, dockLbl }) {
    return `
        <header class="ap-viewer-topbar">
          <div class="ap-viewer-brand">
            <img src="/assets/Hecos_Logo_SQR_NBG_LogoOnly.png" alt="Hecos" class="ap-viewer-logo" onerror="this.style.display='none'">
            <strong>Action Plan Viewer</strong>
            <span class="ap-viewer-sync-pill ${syncedWithChat ? 'is-synced' : ''}">
              <span class="ap-viewer-sync-dot"></span> ${syncLbl}
            </span>
          </div>
          <div class="ap-viewer-top-actions">
            <button type="button" class="ap-detached-btn" id="ap-viewer-import-btn" title="${importTitle}">
              <i class="fas fa-file-import"></i> ${importLbl}
            </button>
            <button type="button" class="ap-detached-btn is-primary" id="ap-viewer-dock-btn" title="${dockTitle}">
              <i class="fas fa-compress"></i> ${dockLbl}
            </button>
          </div>
        </header>
        <div class="ap-viewer-empty">
          <i class="fas fa-clipboard-list" style="font-size:28px;opacity:0.45;"></i>
          <p>${_esc(_tr('ap_viewer_empty', 'No active Action Plan for this session.'))}</p>
        </div>
      `;
  }

  function _buildStepsHtml(steps, { isConfirm, checkedIdxSet, stepToggleTitle }) {
    return steps.map((s, idx) => {
      const stepNum = Number(s.index || idx + 1);
      const isStepDone = String(s.status || '').toLowerCase() === 'done';
      const checked = !checkedIdxSet || checkedIdxSet.has(idx);
      const checkControl = isConfirm
        ? `<input type="checkbox" class="ap-confirm-step-cb" data-idx="${idx}"${checked ? ' checked' : ''} style="margin-top:2px;accent-color:var(--accent);">`
        : `<button type="button" class="ap-step-toggle-btn" data-step-index="${stepNum}" title="${stepToggleTitle}">${_stepIcon(s.status)}</button>`;
      const manualDoneBtn = isConfirm
        ? `<button type="button" class="ap-step-manual-done-btn${isStepDone ? ' is-done' : ''}" data-step-index="${stepNum}" title="${stepToggleTitle}" aria-label="${stepToggleTitle}">${isStepDone ? '✓' : '○'}</button>`
        : '';
      const note = s.notes ? `<span style="color:var(--muted);margin-left:6px;">— ${_esc(s.notes)}</span>` : '';
      const filesChips = (Array.isArray(s.files) && s.files.length)
        ? `<div class="ap-step-files">${s.files.slice(0, 6).map(_renderFileChip).join('')}</div>`
        : '';
      const detailLine = s.details
        ? `<div class="ap-step-details" title="${_esc(s.details)}">${_esc(s.details)}</div>`
        : '';
      return `
        <div class="agent-plan-step st-${_esc(s.status || 'pending')}">
          <span style="min-width:18px;text-align:center;">${checkControl}</span>
          <div class="ap-step-body">
            <div><strong>${stepNum}.</strong> ${_esc(s.title)}${note}</div>
            ${filesChips}
            ${detailLine}
          </div>
          ${manualDoneBtn}
        </div>
      `;
    }).join('');
  }

  return {
    buildEmptyViewerHtml: _buildEmptyViewerHtml,
    buildStepsHtml: _buildStepsHtml,
    tr: _tr,
    esc: _esc,
    showBannerToast: _showBannerToast,
    stepIcon: _stepIcon,
    statusLabel: _statusLabel,
    renderFileChip: _renderFileChip,
    buildBlueprintMarkdown: _buildBlueprintMarkdown,
    colorizePlanBadges: _colorizePlanBadges,
    renderMarkdownSafe: _renderMarkdownSafe,
    shortModelName: _shortModelName,
    buildPresetOptionsHtml: _buildPresetOptionsHtml,
    syncViewerTheme: _syncViewerTheme,
  };
})();
