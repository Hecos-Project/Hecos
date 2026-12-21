/**
 * MODULE: action_plans_chat/apc_widget.js
 * PURPOSE: Render live collapsible Action Plan checklist card in #agent-plan-slot,
 *          coordinating layout/resize, modal blueprint viewer, and DOM actions.
 */

(function () {
  const ns = (window._HecosActionPlanChat = window._HecosActionPlanChat || {});
  const H = ns._widgetHelpers;
  const L = ns._widgetLayout;
  const M = ns._widgetModal;
  const E = ns._widgetEvents;
  const state = ns._widgetState;

  function setLaunching(planId, active, mode = 'execute') {
    state.launchingPlanId = active ? String(planId || state.lastPlan?.plan_id || '') : '';
    state.launchingMode = active ? String(mode || 'execute') : 'execute';
    if (active) {
      E.applyLaunchingDom(true);
    }
  }

  function _buildStepsHtml(plan, isConfirm) {
    const stepToggleTitle = H.esc(H.tr('ap_chat_step_toggle_title', 'Click to mark step done or pending manually'));
    return plan.steps.map((s, idx) => {
      const stepNum = Number(s.index || idx + 1);
      const isStepDone = String(s.status || '').toLowerCase() === 'done';
      const checkControl = isConfirm
        ? `<input type="checkbox" class="ap-confirm-step-cb" data-idx="${idx}" checked style="margin-top:2px;accent-color:var(--accent);">`
        : `<button type="button" class="ap-step-toggle-btn" data-step-index="${stepNum}" title="${stepToggleTitle}">${H.stepIcon(s.status)}</button>`;
      const manualDoneBtn = isConfirm
        ? `<button type="button" class="ap-step-manual-done-btn${isStepDone ? ' is-done' : ''}" data-step-index="${stepNum}" title="${stepToggleTitle}" aria-label="${stepToggleTitle}">${isStepDone ? '✓' : '○'}</button>`
        : '';
      const note = s.notes ? `<span style="color:var(--muted);margin-left:6px;">— ${H.esc(s.notes)}</span>` : '';
      const filesChips = (Array.isArray(s.files) && s.files.length)
        ? `<div class="ap-step-files">${s.files.slice(0, 5).map(H.renderFileChip).join('')}</div>`
        : '';
      const detailLine = s.details
        ? `<div class="ap-step-details" title="${H.esc(s.details)}">${H.esc(s.details)}</div>`
        : '';
      return `
        <div class="agent-plan-step st-${H.esc(s.status || 'pending')}">
          <span style="min-width:18px;text-align:center;">${checkControl}</span>
          <div class="ap-step-body">
            <div><strong>${stepNum}.</strong> ${H.esc(s.title)}${note}</div>
            ${filesChips}
            ${detailLine}
          </div>
          ${manualDoneBtn}
        </div>
      `;
    }).join('');
  }

  function _buildCardMarkup(plan, ctx) {
    const {
      detachMode,
      isConfirm,
      isLaunching,
      canRevise,
      showActions,
      doneCount,
      pct,
      pillHtml,
      revBadgeHtml,
      busyLbl,
    } = ctx;

    const cardCls = [
      'agent-plan-card',
      isConfirm ? 'is-confirm' : '',
      ctx.isRunningActive ? 'is-running' : '',
      ctx.isCompleted ? 'is-completed' : '',
      ctx.isFailed ? 'is-failed' : '',
      detachMode === 'floating' ? 'is-floating-card' : '',
      state.collapsed ? 'is-collapsed' : '',
    ].filter(Boolean).join(' ');

    const stepsHtml = _buildStepsHtml(plan, isConfirm);
    const actionLbl = isConfirm
      ? H.esc(H.tr('ap_chat_btn_execute', 'Execute Plan'))
      : H.esc(H.tr('ap_chat_btn_continue', 'Continue Plan'));
    const nextStepLbl = H.esc(H.tr('ap_chat_btn_next_step', 'Next Step'));
    const nextStepTitle = H.esc(H.tr('ap_chat_btn_next_step_title', 'Execute only the next pending step and pause for review'));
    const approveBtnInner = isLaunching
      ? `<i class="fas fa-circle-notch fa-spin"></i> ${busyLbl}`
      : `<i class="fas fa-play"></i> ${actionLbl}`;
    const runCoderTitle = H.esc(H.tr('ap_chat_lbl_run_with_coder', 'Run with Preset'));
    const viewPlanLbl = H.esc(H.tr('ap_chat_btn_view_plan', 'View Plan'));
    const reviseLbl = H.esc(H.tr('ap_chat_btn_revise', 'Revise'));
    const sendRevLbl = H.esc(H.tr('ap_chat_btn_send_revision', 'Send Revision'));
    const revisePlaceholder = H.esc(H.tr('ap_chat_revise_placeholder', 'Ask Architect to revise this plan (e.g. add auth, switch DB, change UI)...'));
    const cancelLbl = H.esc(H.tr('ap_chat_btn_cancel', 'Cancel'));
    const hideTitle = H.esc(H.tr('ap_chat_btn_hide', 'Hide'));
    const saveUiLbl = H.esc(H.tr('ap_chat_save_ui', 'Save UI'));
    const saveUiTitle = H.esc(H.tr('ap_chat_save_ui_title', 'Remember plan panel height and visible rows across sessions'));
    const maxRowsLbl = H.esc(H.tr('ap_chat_max_rows', 'Rows:'));
    const adaptLbl = H.esc(H.tr('ap_chat_btn_adapt', 'Adapt'));
    const adaptTitle = H.esc(H.tr('ap_chat_btn_adapt_title', 'Adapt plan height to the configured number of step rows'));
    const resizeTitle = H.esc(H.tr('ap_chat_resize_title', 'Drag to resize plan height · Double-click to fit all steps'));
    const floatTitle = H.esc(H.tr('ap_chat_btn_float_title', 'Detach plan into a draggable floating window inside chat'));
    const popoutTitle = H.esc(H.tr('ap_chat_btn_popout_title', 'Open plan in a separate window (Shift+Click for new tab)'));
    const dockTitle = H.esc(H.tr('ap_chat_btn_dock_title', 'Return plan window back into chat'));
    const coderPresetOptions = H.buildCoderPresetOptionsHtml();
    const appliedHeight = L.clampHeightPx(state.sessionHeightPx);
    const stepsCls = appliedHeight ? 'agent-plan-steps is-sized' : 'agent-plan-steps';
    const stepsStyleAttr = appliedHeight ? ` style="height:${appliedHeight}px;"` : '';

    const exportTitle = H.esc(H.tr('ap_chat_btn_export_title', 'Export / Save plan to disk (.md default, .html report, .yaml, or .json via native OS dialog · Shift+Click for HTML)'));
    const importTitle = H.esc(H.tr('ap_chat_btn_import_title', 'Import a saved Action Plan (.md, .html, .yaml, .yml, or .json via native OS dialog)'));
    const ioButtonsHtml = `
      <button type="button" class="ap-icon-action-btn" id="ap-chat-export-btn" title="${exportTitle}" aria-label="${exportTitle}">
        <i class="fas fa-file-export"></i>
      </button>
      <button type="button" class="ap-icon-action-btn" id="ap-chat-import-btn" title="${importTitle}" aria-label="${importTitle}">
        <i class="fas fa-file-import"></i>
      </button>
    `;

    const detachButtonsHtml = ns.detach ? `
      ${detachMode === 'floating' ? `
        <button type="button" class="ap-icon-action-btn is-dock" id="ap-chat-dock-btn" title="${dockTitle}" aria-label="${dockTitle}">
          <i class="fas fa-compress"></i>
        </button>` : `
        <button type="button" class="ap-icon-action-btn" id="ap-chat-float-btn" title="${floatTitle}" aria-label="${floatTitle}">
          <i class="fas fa-up-down-left-right"></i>
        </button>`}
      <button type="button" class="ap-icon-action-btn" id="ap-chat-popout-btn" title="${popoutTitle}" aria-label="${popoutTitle}">
        <i class="fas fa-up-right-from-square"></i>
      </button>
    ` : '';

    const reviseBarHtml = (state.reviseOpen && canRevise) ? `
      <div class="agent-plan-revise-bar" id="ap-chat-revise-bar">
        <input type="text" id="ap-chat-revise-input" class="ap-revise-input" placeholder="${revisePlaceholder}" />
        <button type="button" class="agent-plan-btn-revise" id="ap-chat-revise-send-btn">
          <i class="fas fa-paper-plane"></i> ${sendRevLbl}
        </button>
        <button type="button" class="ap-revise-close-btn" id="ap-chat-revise-close-btn" title="Close">
          <i class="fas fa-times"></i>
        </button>
      </div>
    ` : '';

    const actionsHtml = showActions ? `
      <div class="agent-plan-actions">
        <button type="button" class="agent-plan-btn-approve${isLaunching ? ' is-launching' : ''}" id="ap-chat-approve-btn" title="Execute or continue the active plan using the selected model/preset"${isLaunching ? ' disabled' : ''}>
          ${approveBtnInner}
        </button>
        <button type="button" class="agent-plan-btn-next-step" id="ap-chat-next-step-btn" title="${nextStepTitle}"${isLaunching ? ' disabled' : ''}>
          <i class="fas fa-forward-step"></i> ${nextStepLbl}
        </button>
        <div class="agent-plan-coder-group${isLaunching ? ' is-locked' : ''}" id="ap-chat-coder-group" title="Select which Global Preset executes this Action Plan">
          <label for="ap-chat-coder-preset-select" class="agent-plan-coder-label" title="${runCoderTitle} — Select which Global Preset will execute this Action Plan">
            <i class="fas fa-sliders"></i> ${runCoderTitle}
          </label>
          <div class="agent-plan-coder-select-wrap" id="ap-chat-coder-select-wrap" title="">
            <span class="agent-plan-coder-display" id="ap-chat-coder-display"></span>
            <i class="fas fa-chevron-down agent-plan-coder-caret" aria-hidden="true"></i>
            <select id="ap-chat-coder-preset-select" class="agent-plan-coder-select" aria-label="${runCoderTitle}" title=""${isLaunching ? ' disabled' : ''}>
              ${coderPresetOptions}
            </select>
          </div>
        </div>
        ${canRevise ? `
          <button type="button" class="agent-plan-btn-revise${state.reviseOpen ? ' is-active' : ''}" id="ap-chat-revise-toggle-btn" title="Request Architect changes to this plan before executing"${isLaunching ? ' disabled' : ''}>
            <i class="fas fa-pen-to-square"></i> ${reviseLbl}
          </button>` : ''}
        <button type="button" class="agent-plan-btn-reject" id="ap-chat-reject-btn"${isLaunching ? ' disabled' : ''}>
          <i class="fas fa-times"></i> ${cancelLbl}
        </button>
      </div>
    ` : '';

    const cornerResizeHtml = detachMode === 'floating'
      ? `<span class="ap-float-corner-resize" id="ap-float-corner-resize" title="${resizeTitle}" aria-hidden="true"></span>`
      : '';

    return `
      <div class="${cardCls}" id="agent-plan-active-card" data-plan-id="${H.esc(plan.plan_id)}">
        <div class="agent-plan-header" id="ap-chat-toggle-header" title="${detachMode === 'floating' ? 'Drag to move · Click to collapse or expand' : 'Click to collapse or expand plan details'}">
          <div class="agent-plan-title-row">
            <span class="agent-plan-status-pill">${pillHtml}</span>
            ${revBadgeHtml}
            <span>${H.esc(plan.title)}</span>
            <span style="font-size:11px;color:var(--muted);">(${doneCount}/${plan.steps.length} · ${pct}%)</span>
          </div>
          <div class="ap-header-right-controls">
            <div class="ap-header-size-controls">
              <label class="ap-ctrl-label" title="${saveUiTitle}">
                <input type="checkbox" id="ap-chat-remember-size"${state.uiState.save ? ' checked' : ''}> ${saveUiLbl}
              </label>
              <div class="ap-max-rows-box">
                <span>${maxRowsLbl}</span>
                <input type="number" id="ap-chat-max-rows" class="ap-dark-input" min="1" max="50" value="${L.clampRows(state.uiState.rows)}" aria-label="${maxRowsLbl}" title="${adaptTitle}">
                <button type="button" id="ap-chat-adapt-btn" title="${adaptTitle}">${adaptLbl}</button>
              </div>
            </div>
            <button type="button" class="agent-plan-btn-view" id="ap-chat-view-plan-btn" title="Open full Implementation Plan blueprint (Markdown)">
              <i class="fas fa-file-lines"></i> ${viewPlanLbl}
            </button>
            ${ioButtonsHtml}
            ${detachButtonsHtml}
            <i id="ap-chat-chevron" class="fas fa-chevron-${state.collapsed ? 'right' : 'down'}" style="font-size:11px;color:var(--muted);"></i>
            ${!isConfirm ? `<button type="button" id="ap-chat-hide-btn" title="${hideTitle}" style="background:none;border:none;color:var(--muted);cursor:pointer;font-size:12px;"><i class="fas fa-times"></i></button>` : ''}
          </div>
        </div>
        <div class="agent-plan-progress-bar"><div class="agent-plan-progress-fill" style="width:${pct}%"></div></div>
        <div class="${stepsCls}"${stepsStyleAttr}>${stepsHtml}</div>
        ${reviseBarHtml}
        ${actionsHtml}
        <div class="ap-resize-handle" id="ap-chat-resize-handle" role="separator" aria-orientation="horizontal" title="${resizeTitle}">
          <span class="ap-resize-grip" aria-hidden="true"></span>
        </div>
        ${cornerResizeHtml}
      </div>
    `;
  }

  function renderPlanCard(plan, handlers) {
    const slot = document.getElementById('agent-plan-slot');
    if (!slot) return;
    L.disconnectStepsObserver();
    if (!plan || !Array.isArray(plan.steps) || !plan.steps.length) {
      state.lastPlan = null;
      state.prevPlanStatus = '';
      state.lastHandlers = null;
      state.launchingPlanId = '';
      state.reviseOpen = false;
      if (state.modalOpen) M.closePlanModal();
      if (ns.detach && typeof ns.detach.removeFloatingHost === 'function') {
        ns.detach.removeFloatingHost();
      }
      slot.innerHTML = '';
      return;
    }

    const wasEmpty = !state.lastPlan;
    const prevPlanId = state.lastPlan?.plan_id || '';
    const prevStatus = state.prevPlanStatus;
    state.lastPlan = plan;
    state.lastHandlers = handlers || state.lastHandlers;
    if (prevPlanId && prevPlanId !== plan.plan_id) {
      state.reviseOpen = false;
    }
    if (wasEmpty) {
      state.uiState = L.loadUiState();
      if (state.uiState.save && state.uiState.height >= L.MIN_STEPS_HEIGHT) {
        state.sessionHeightPx = state.uiState.height;
      }
    }

    const detachMode = L.getDetachMode();
    const st = String(plan.status || 'running').toLowerCase();
    const isConfirm = st === 'awaiting_approval' || st === 'draft';
    const isCompleted = st === 'completed';
    const isFailed = st === 'failed';
    if (prevPlanId !== plan.plan_id) {
      // Collapse already-completed plans into a compact header bar by default so they remain accessible
      state.collapsed = isCompleted;
    } else if (isCompleted && prevStatus !== 'completed') {
      state.collapsed = true;
    }
    state.prevPlanStatus = st;
    const isLaunching = Boolean(state.launchingPlanId && state.launchingPlanId === plan.plan_id);
    const streamingNow = H.isChatStreamingNow();
    const isRunningActive = isLaunching || (st === 'running' && streamingNow);
    const doneCount = plan.steps.filter((s) => s.status === 'done' || s.status === 'skipped').length;
    const pct = Math.round((doneCount / plan.steps.length) * 100);
    const isResumable = isLaunching || ((st === 'interrupted' || st === 'paused' || (st === 'running' && !streamingNow)) && doneCount < plan.steps.length);
    const showActions = isConfirm || isResumable;
    const canRevise = !isLaunching && (isConfirm || st === 'interrupted' || st === 'paused');
    const rev = Number(plan.revision || 1);
    const hasBlueprint = Boolean(String(plan.plan_markdown || '').trim() || String(plan.goal || '').trim());

    const busyLbl = state.launchingMode === 'revise'
      ? H.esc(H.tr('ap_chat_btn_revising', 'Revising...'))
      : H.esc(H.tr('ap_chat_btn_starting', 'Starting...'));
    const pillHtml = isRunningActive
      ? `<i class="fas fa-circle-notch fa-spin" aria-hidden="true"></i> ${state.launchingMode === 'revise' ? busyLbl : H.esc(H.statusLabel('running', plan.plan_mode))}`
      : H.esc(H.statusLabel(st, plan.plan_mode));
    const revBadgeHtml = (rev > 1 || hasBlueprint)
      ? `<span class="ap-rev-pill" id="ap-chat-rev-badge" title="Implementation Plan revision v${rev}">v${rev}</span>`
      : '';

    let mountRoot = slot;
    if (detachMode === 'popout' || detachMode === 'floating') {
      L.renderDetachedMiniBar(slot, plan, {
        mode: detachMode,
        pillHtml,
        revBadgeHtml,
        doneCount,
        totalSteps: plan.steps.length,
        pct,
        isConfirm,
        isRunningActive,
        isCompleted,
        isFailed,
      });
      if (detachMode === 'popout') {
        if (ns.detach && typeof ns.detach.removeFloatingHost === 'function') {
          ns.detach.removeFloatingHost();
        }
        if (state.modalOpen && !state.modalEditMode) {
          M.openPlanModal(plan);
        }
        return;
      }
      mountRoot = ns.detach.ensureFloatingHost();
    } else if (ns.detach && typeof ns.detach.removeFloatingHost === 'function') {
      ns.detach.removeFloatingHost();
    }

    mountRoot.innerHTML = _buildCardMarkup(plan, {
      detachMode,
      isConfirm,
      isCompleted,
      isFailed,
      isLaunching,
      isRunningActive,
      canRevise,
      showActions,
      doneCount,
      pct,
      pillHtml,
      revBadgeHtml,
      busyLbl,
    });

    L.bindLayoutControls(mountRoot, detachMode);
    E.bindCardActions(mountRoot, slot, plan);

    if (state.modalOpen && !state.modalEditMode) {
      M.openPlanModal(plan);
    }
  }

  function rerenderCurrent() {
    if (state.lastPlan) {
      renderPlanCard(state.lastPlan, state.lastHandlers);
    }
  }

  function getStateSnapshot() {
    return {
      plan: state.lastPlan,
      launchingPlanId: state.launchingPlanId,
      launchingMode: state.launchingMode,
    };
  }

  ns.widget = {
    renderPlanCard,
    rerenderCurrent,
    getStateSnapshot,
    syncPresetOptions: H.syncPresetOptions,
    setLaunching,
    openPlanModal: M.openPlanModal,
    closePlanModal: M.closePlanModal,
    adaptHeight: L.adaptStepsHeight,
    fitAllSteps: L.fitAllSteps,
    isPlanDismissed: H.isPlanDismissed,
    setPlanDismissed: H.setPlanDismissed,
  };
})();
