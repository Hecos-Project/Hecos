/**
 * MODULE: action_plans_chat/apc_widget_layout.js
 * PURPOSE: Sizing persistence, step height adaptation, drag-to-resize handle,
 *          ResizeObserver sync, and detached mini-bar rendering.
 */

(function () {
  const ns = (window._HecosActionPlanChat = window._HecosActionPlanChat || {});
  const H = ns._widgetHelpers;
  const state = ns._widgetState;

  const UI_STATE_KEY = 'hecos_action_plan_ui_state';
  const MIN_STEPS_HEIGHT = 48;
  const DEFAULT_ROWS = 5;

  function clampRows(val) {
    const n = parseInt(val, 10);
    if (!Number.isFinite(n)) return DEFAULT_ROWS;
    return Math.max(1, Math.min(50, n));
  }

  function maxStepsHeightPx() {
    const vh = Number(window.innerHeight) || 900;
    return Math.max(260, Math.round(vh * 0.70));
  }

  function clampHeightPx(px) {
    const n = Math.round(Number(px) || 0);
    if (!Number.isFinite(n) || n <= 0) return 0;
    return Math.max(MIN_STEPS_HEIGHT, Math.min(maxStepsHeightPx(), n));
  }

  function loadUiState() {
    let raw = {};
    try {
      raw = JSON.parse(localStorage.getItem(UI_STATE_KEY) || '{}') || {};
    } catch (_) {
      raw = {};
    }
    const save = Boolean(raw.save);
    const rows = clampRows(raw.rows !== undefined ? raw.rows : DEFAULT_ROWS);
    const height = save ? clampHeightPx(raw.height) : 0;
    return { save, rows, height };
  }

  state.uiState = state.uiState || loadUiState();
  state.sessionHeightPx = state.uiState.save ? state.uiState.height : 0;

  function getDetachMode() {
    return (ns.detach && typeof ns.detach.getMode === 'function') ? ns.detach.getMode() : 'docked';
  }

  function getCardRoot() {
    if (getDetachMode() === 'floating') {
      const host = document.getElementById('ap-floating-host');
      if (host) return host;
    }
    return document.getElementById('agent-plan-slot');
  }

  function saveUiState() {
    let prev = {};
    try {
      prev = JSON.parse(localStorage.getItem(UI_STATE_KEY) || '{}') || {};
    } catch (_) {
      prev = {};
    }
    const payload = {
      save: Boolean(state.uiState.save),
      rows: clampRows(state.uiState.rows),
      height: state.uiState.save ? clampHeightPx(state.sessionHeightPx) : 0,
    };
    if (payload.save && prev.floatRect && typeof prev.floatRect === 'object') {
      payload.floatRect = prev.floatRect;
    }
    state.uiState = payload;
    try {
      localStorage.setItem(UI_STATE_KEY, JSON.stringify(payload));
    } catch (_) {
      // Ignore storage quota / privacy mode errors
    }
    if (payload.save && ns.detach && typeof ns.detach.saveCurrentFloatRect === 'function') {
      ns.detach.saveCurrentFloatRect();
    }
  }

  function disconnectStepsObserver() {
    if (state.stepsResizeObserver) {
      try { state.stepsResizeObserver.disconnect(); } catch (_) {}
      state.stepsResizeObserver = null;
    }
  }

  function applyStepsHeightPx(px, persist = true) {
    const root = getCardRoot();
    const stepsEl = root ? root.querySelector('.agent-plan-steps') : null;
    const clamped = clampHeightPx(px);
    if (!clamped) return 0;
    state.sessionHeightPx = clamped;
    if (stepsEl) {
      stepsEl.classList.add('is-sized');
      stepsEl.style.height = `${clamped}px`;
    }
    if (persist) saveUiState();
    return clamped;
  }

  function ensureExpanded() {
    if (!state.collapsed) return;
    state.collapsed = false;
    const root = getCardRoot();
    if (!root) return;
    const card = root.querySelector('#agent-plan-active-card');
    if (card) card.classList.remove('is-collapsed');
    const chev = root.querySelector('#ap-chat-chevron');
    if (chev) {
      chev.classList.remove('fa-chevron-right');
      chev.classList.add('fa-chevron-down');
    }
  }

  function adaptStepsHeight(explicitRows) {
    const root = getCardRoot();
    if (!root) return 0;
    ensureExpanded();
    const stepsEl = root.querySelector('.agent-plan-steps');
    const rowsInput = root.querySelector('#ap-chat-max-rows');
    const targetRows = clampRows(
      explicitRows !== undefined
        ? explicitRows
        : (rowsInput ? rowsInput.value : state.uiState.rows)
    );
    state.uiState.rows = targetRows;
    if (rowsInput && String(rowsInput.value) !== String(targetRows)) {
      rowsInput.value = String(targetRows);
    }

    let targetPx = 0;
    if (stepsEl) {
      const stepEls = Array.from(stepsEl.querySelectorAll('.agent-plan-step'));
      const count = Math.min(targetRows, stepEls.length);
      if (count > 0) {
        let sum = 0;
        for (let i = 0; i < count; i++) {
          sum += stepEls[i].offsetHeight || 0;
        }
        if (sum > 0) {
          // 4px flex gap between items + 10px breathing room/padding
          targetPx = sum + Math.max(0, count - 1) * 4 + 10;
        }
      }
    }
    if (!targetPx) {
      targetPx = targetRows * 34 + 10;
    }
    return applyStepsHeightPx(targetPx, true);
  }

  function fitAllSteps() {
    const root = getCardRoot();
    if (!root) return 0;
    ensureExpanded();
    const stepsEl = root.querySelector('.agent-plan-steps');
    if (!stepsEl) return 0;
    const stepCount = stepsEl.querySelectorAll('.agent-plan-step').length;
    if (!stepCount) return 0;
    let sum = 0;
    stepsEl.querySelectorAll('.agent-plan-step').forEach((el) => {
      sum += el.offsetHeight || 0;
    });
    const targetPx = sum > 0 ? (sum + Math.max(0, stepCount - 1) * 4 + 10) : (stepCount * 34 + 10);
    return applyStepsHeightPx(targetPx, true);
  }

  function renderDetachedMiniBar(slot, plan, opts) {
    const {
      mode,
      pillHtml,
      revBadgeHtml,
      doneCount,
      totalSteps,
      pct,
      isConfirm,
      isRunningActive,
      isCompleted,
      isFailed,
    } = opts;

    const modeBadgeLbl = mode === 'popout'
      ? H.esc(H.tr('ap_chat_detached_popout', 'External Window'))
      : H.esc(H.tr('ap_chat_detached_floating', 'Floating'));
    const modeIcon = mode === 'popout' ? 'fa-up-right-from-square' : 'fa-up-down-left-right';
    const focusLbl = H.esc(H.tr('ap_chat_btn_focus', 'Focus'));
    const focusTitle = H.esc(H.tr('ap_chat_btn_focus_title', 'Bring detached plan window to front'));
    const dockLbl = H.esc(H.tr('ap_chat_btn_dock', 'Dock'));
    const dockTitle = H.esc(H.tr('ap_chat_btn_dock_title', 'Return plan window back into chat'));
    const popoutLbl = H.esc(H.tr('ap_chat_btn_popout', 'Pop-out'));
    const popoutTitle = H.esc(H.tr('ap_chat_btn_popout_title', 'Open plan in a separate window (Shift+Click for new tab)'));

    const barCls = [
      'ap-detached-bar',
      isConfirm ? 'is-confirm' : '',
      isRunningActive ? 'is-running' : '',
      isCompleted ? 'is-completed' : '',
      isFailed ? 'is-failed' : '',
      mode === 'popout' ? 'is-popout' : 'is-floating',
    ].filter(Boolean).join(' ');

    slot.innerHTML = `
      <div class="${barCls}" id="ap-chat-detached-bar" data-plan-id="${H.esc(plan.plan_id)}" data-detach-mode="${H.esc(mode)}">
        <div class="ap-detached-left">
          <span class="agent-plan-status-pill">${pillHtml}</span>
          ${revBadgeHtml}
          <span class="ap-detached-title" title="${H.esc(plan.title)}">${H.esc(plan.title)}</span>
          <span class="ap-detached-meta">(${doneCount}/${totalSteps} · ${pct}%)</span>
          <div class="ap-detached-progress" aria-hidden="true">
            <div class="ap-detached-progress-fill" style="width:${pct}%"></div>
          </div>
          <span class="ap-detached-mode-badge">
            <i class="fas ${modeIcon}" aria-hidden="true"></i> ${modeBadgeLbl}
          </span>
        </div>
        <div class="ap-detached-actions">
          <button type="button" class="ap-detached-btn" id="ap-detached-focus-btn" title="${focusTitle}">
            <i class="fas fa-arrow-up-right-from-square"></i> ${focusLbl}
          </button>
          ${mode === 'floating' ? `
            <button type="button" class="ap-detached-btn" id="ap-detached-popout-btn" title="${popoutTitle}">
              <i class="fas fa-up-right-from-square"></i> ${popoutLbl}
            </button>` : ''}
          <button type="button" class="ap-detached-btn is-primary" id="ap-detached-dock-btn" title="${dockTitle}">
            <i class="fas fa-compress"></i> ${dockLbl}
          </button>
        </div>
      </div>
    `;

    const focusBtn = slot.querySelector('#ap-detached-focus-btn');
    if (focusBtn && ns.detach) {
      focusBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        ns.detach.focusDetached();
      });
    }

    const popoutBtn = slot.querySelector('#ap-detached-popout-btn');
    if (popoutBtn && ns.detach) {
      popoutBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        const sid = ns.api ? ns.api.resolveSid() : (plan.source_id || '');
        ns.detach.openPopout(plan, sid, { asTab: Boolean(e.shiftKey) });
      });
    }

    const dockBtn = slot.querySelector('#ap-detached-dock-btn');
    if (dockBtn && ns.detach) {
      dockBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        ns.detach.dockBack({ closePopout: true });
      });
    }
  }

  function bindLayoutControls(mountRoot, detachMode) {
    const sizeControls = mountRoot.querySelector('.ap-header-size-controls');
    if (sizeControls) {
      sizeControls.addEventListener('click', (e) => e.stopPropagation());
    }

    const rememberCb = mountRoot.querySelector('#ap-chat-remember-size');
    if (rememberCb) {
      rememberCb.addEventListener('change', (e) => {
        e.stopPropagation();
        state.uiState.save = Boolean(rememberCb.checked);
        if (state.uiState.save && !state.sessionHeightPx) {
          const stepsElNow = mountRoot.querySelector('.agent-plan-steps');
          const curH = stepsElNow ? Math.round(stepsElNow.getBoundingClientRect().height || stepsElNow.offsetHeight || 0) : 0;
          if (curH >= MIN_STEPS_HEIGHT) {
            state.sessionHeightPx = clampHeightPx(curH);
          }
        }
        saveUiState();
      });
    }

    const rowsInput = mountRoot.querySelector('#ap-chat-max-rows');
    if (rowsInput) {
      rowsInput.addEventListener('change', (e) => {
        e.stopPropagation();
        adaptStepsHeight(rowsInput.value);
      });
      rowsInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
          e.preventDefault();
          e.stopPropagation();
          adaptStepsHeight(rowsInput.value);
        }
      });
    }

    const adaptBtn = mountRoot.querySelector('#ap-chat-adapt-btn');
    if (adaptBtn) {
      adaptBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        adaptStepsHeight(rowsInput ? rowsInput.value : state.uiState.rows);
      });
    }

    const cardEl = mountRoot.querySelector('#agent-plan-active-card');
    const stepsEl = mountRoot.querySelector('.agent-plan-steps');
    const resizeHandle = mountRoot.querySelector('#ap-chat-resize-handle');
    if (resizeHandle && stepsEl) {
      resizeHandle.addEventListener('pointerdown', (e) => {
        if (e.button !== undefined && e.button !== 0) return;
        e.preventDefault();
        e.stopPropagation();
        ensureExpanded();
        const startY = e.clientY;
        const startH = Math.round(stepsEl.getBoundingClientRect().height || stepsEl.offsetHeight || 140);
        state.isDraggingResize = true;
        if (cardEl) cardEl.classList.add('is-resizing');
        resizeHandle.classList.add('is-active');
        const prevUserSelect = document.body.style.userSelect;
        const prevCursor = document.body.style.cursor;
        document.body.style.userSelect = 'none';
        document.body.style.cursor = 'ns-resize';

        const onMove = (ev) => {
          const deltaY = ev.clientY - startY;
          const nextH = clampHeightPx(startH + deltaY) || MIN_STEPS_HEIGHT;
          state.sessionHeightPx = nextH;
          stepsEl.classList.add('is-sized');
          stepsEl.style.height = `${nextH}px`;
        };
        const onUp = () => {
          state.isDraggingResize = false;
          document.removeEventListener('pointermove', onMove);
          document.removeEventListener('pointerup', onUp);
          document.removeEventListener('pointercancel', onUp);
          if (cardEl) cardEl.classList.remove('is-resizing');
          resizeHandle.classList.remove('is-active');
          document.body.style.userSelect = prevUserSelect;
          document.body.style.cursor = prevCursor;
          saveUiState();
        };
        document.addEventListener('pointermove', onMove);
        document.addEventListener('pointerup', onUp);
        document.addEventListener('pointercancel', onUp);
      });

      resizeHandle.addEventListener('dblclick', (e) => {
        e.preventDefault();
        e.stopPropagation();
        fitAllSteps();
      });
    }

    if (detachMode === 'floating' && ns.detach && cardEl) {
      ns.detach.attachFloatingInteractions(mountRoot, cardEl, stepsEl, (nextH, persist) => {
        applyStepsHeightPx(nextH, persist);
      });
    }

    if (stepsEl && typeof ResizeObserver !== 'undefined') {
      state.stepsResizeObserver = new ResizeObserver(() => {
        if (state.isDraggingResize || state.collapsed) return;
        const inlineH = parseFloat(stepsEl.style.height);
        if (!Number.isFinite(inlineH) || inlineH < MIN_STEPS_HEIGHT) return;
        const clamped = clampHeightPx(inlineH);
        if (clamped && clamped !== state.sessionHeightPx) {
          state.sessionHeightPx = clamped;
          stepsEl.classList.add('is-sized');
          saveUiState();
        }
      });
      state.stepsResizeObserver.observe(stepsEl);
    }
  }

  ns._widgetLayout = {
    MIN_STEPS_HEIGHT,
    clampRows,
    clampHeightPx,
    loadUiState,
    saveUiState,
    getDetachMode,
    getCardRoot,
    disconnectStepsObserver,
    applyStepsHeightPx,
    ensureExpanded,
    adaptStepsHeight,
    fitAllSteps,
    renderDetachedMiniBar,
    bindLayoutControls,
  };
})();
