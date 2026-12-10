/**
 * MODULE: action_plans_chat/apc_widget_events.js
 * PURPOSE: Card interactive DOM event wiring, launching visual lock state,
 *          inline AI revision bar, step toggles, and action button handlers.
 */

(function () {
  const ns = (window._HecosActionPlanChat = window._HecosActionPlanChat || {});
  const H = ns._widgetHelpers;
  const L = ns._widgetLayout;
  const M = ns._widgetModal;
  const state = ns._widgetState;

  function applyLaunchingDom(active) {
    const root = L.getCardRoot();
    if (!root) return;
    const card = root.querySelector('#agent-plan-active-card');
    const approveBtn = root.querySelector('#ap-chat-approve-btn');
    const nextStepBtn = root.querySelector('#ap-chat-next-step-btn');
    const rejectBtn = root.querySelector('#ap-chat-reject-btn');
    const reviseToggle = root.querySelector('#ap-chat-revise-toggle-btn');
    const reviseSend = root.querySelector('#ap-chat-revise-send-btn');
    const coderGroup = root.querySelector('#ap-chat-coder-group');
    const coderSelect = root.querySelector('#ap-chat-coder-preset-select');
    const statusPill = root.querySelector('.agent-plan-status-pill');

    if (active) {
      if (card) card.classList.add('is-running');
      if (coderGroup) coderGroup.classList.add('is-locked');
      if (coderSelect) coderSelect.disabled = true;
      if (nextStepBtn) nextStepBtn.disabled = true;
      if (rejectBtn) rejectBtn.disabled = true;
      if (reviseToggle) reviseToggle.disabled = true;
      if (reviseSend) reviseSend.disabled = true;
      if (approveBtn) {
        approveBtn.disabled = true;
        approveBtn.classList.add('is-launching');
        const busyLbl = state.launchingMode === 'revise'
          ? H.esc(H.tr('ap_chat_btn_revising', 'Revising...'))
          : H.esc(H.tr('ap_chat_btn_starting', 'Starting...'));
        approveBtn.innerHTML = `<i class="fas fa-circle-notch fa-spin"></i> ${busyLbl}`;
      }
      if (statusPill) {
        const pillLbl = state.launchingMode === 'revise'
          ? H.esc(H.tr('ap_chat_btn_revising', 'Revising...'))
          : H.esc(H.statusLabel('running', state.lastPlan?.plan_mode));
        statusPill.innerHTML = `<i class="fas fa-circle-notch fa-spin" aria-hidden="true"></i> ${pillLbl}`;
      }
    }
  }

  function bindCardActions(mountRoot, slot, plan) {
    const exportBtn = mountRoot.querySelector('#ap-chat-export-btn');
    if (exportBtn) {
      exportBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        H.triggerPlanExport(plan, e);
      });
    }

    const importBtn = mountRoot.querySelector('#ap-chat-import-btn');
    if (importBtn) {
      importBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        if (state.lastHandlers?.onImport) {
          state.lastHandlers.onImport({});
        } else if (ns.api?.importPlanNativeDialog) {
          ns.api.importPlanNativeDialog({}).then((res) => {
            if (res && res.ok && !res.cancelled && res.plan) {
              ns.widget.renderPlanCard(res.plan, state.lastHandlers);
            }
          });
        }
      });
    }

    const floatBtn = mountRoot.querySelector('#ap-chat-float-btn');
    if (floatBtn && ns.detach) {
      floatBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        ns.detach.setFloating();
      });
    }

    const dockHeaderBtn = mountRoot.querySelector('#ap-chat-dock-btn');
    if (dockHeaderBtn && ns.detach) {
      dockHeaderBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        ns.detach.dockBack({ closePopout: false });
      });
    }

    const popoutHeaderBtn = mountRoot.querySelector('#ap-chat-popout-btn');
    if (popoutHeaderBtn && ns.detach) {
      popoutHeaderBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        const sid = ns.api ? ns.api.resolveSid() : (plan.source_id || '');
        ns.detach.openPopout(plan, sid, { asTab: Boolean(e.shiftKey) });
      });
    }

    const cardEl = mountRoot.querySelector('#agent-plan-active-card');
    const viewBtn = mountRoot.querySelector('#ap-chat-view-plan-btn');
    if (viewBtn) {
      viewBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        state.modalEditMode = false;
        M.openPlanModal(plan);
      });
    }

    const hdr = mountRoot.querySelector('#ap-chat-toggle-header');
    if (hdr) {
      hdr.addEventListener('click', (e) => {
        if (mountRoot.dataset && mountRoot.dataset.justDragged === '1') return;
        if (
          e.target.closest('#ap-chat-hide-btn') ||
          e.target.closest('#ap-chat-view-plan-btn') ||
          e.target.closest('.ap-header-size-controls') ||
          e.target.closest('.ap-icon-action-btn')
        ) return;
        state.collapsed = !state.collapsed;
        if (cardEl) cardEl.classList.toggle('is-collapsed', state.collapsed);
        const chev = mountRoot.querySelector('#ap-chat-chevron');
        if (chev) {
          chev.classList.toggle('fa-chevron-right', state.collapsed);
          chev.classList.toggle('fa-chevron-down', !state.collapsed);
        }
      });
    }

    const hideBtn = mountRoot.querySelector('#ap-chat-hide-btn');
    if (hideBtn) {
      hideBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        H.setPlanDismissed(plan.plan_id, true);
        L.disconnectStepsObserver();
        if (ns.detach && typeof ns.detach.removeFloatingHost === 'function') {
          ns.detach.removeFloatingHost();
        }
        slot.innerHTML = '';
      });
    }

    const collectSelectedSteps = () => {
      const cbs = Array.from(mountRoot.querySelectorAll('.ap-confirm-step-cb'));
      if (!cbs.length) return plan.steps;
      const checked = cbs
        .filter((cb) => cb.checked)
        .map((cb) => plan.steps[Number(cb.dataset.idx)])
        .filter(Boolean);
      return checked.length ? checked : plan.steps;
    };

    const coderSelect = mountRoot.querySelector('#ap-chat-coder-preset-select');
    if (coderSelect) {
      H.syncSelectVisualDisplay();
      coderSelect.addEventListener('change', async (e) => {
        e.stopPropagation();
        H.syncSelectVisualDisplay();
        const chosenPreset = coderSelect.value || '';
        if (state.lastHandlers?.onSelectPreset) {
          await state.lastHandlers.onSelectPreset(chosenPreset);
        }
      });
    }

    const reviseToggleBtn = mountRoot.querySelector('#ap-chat-revise-toggle-btn');
    if (reviseToggleBtn) {
      reviseToggleBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        state.reviseOpen = !state.reviseOpen;
        ns.widget.renderPlanCard(state.lastPlan, state.lastHandlers);
        if (state.reviseOpen) {
          const inp = document.getElementById('ap-chat-revise-input');
          if (inp) inp.focus();
        }
      });
    }

    const reviseCloseBtn = mountRoot.querySelector('#ap-chat-revise-close-btn');
    if (reviseCloseBtn) {
      reviseCloseBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        state.reviseOpen = false;
        ns.widget.renderPlanCard(state.lastPlan, state.lastHandlers);
      });
    }

    const reviseInput = mountRoot.querySelector('#ap-chat-revise-input');
    const reviseSendBtn = mountRoot.querySelector('#ap-chat-revise-send-btn');
    const triggerInlineRevise = () => {
      const fb = (reviseInput?.value || '').trim();
      if (!fb || !state.lastHandlers?.onRevise) return;
      state.reviseOpen = false;
      ns.widget.setLaunching(plan.plan_id, true, 'revise');
      state.lastHandlers.onRevise(plan, fb);
    };
    if (reviseSendBtn) {
      reviseSendBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        triggerInlineRevise();
      });
    }
    if (reviseInput) {
      reviseInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
          e.preventDefault();
          triggerInlineRevise();
        } else if (e.key === 'Escape') {
          e.preventDefault();
          state.reviseOpen = false;
          ns.widget.renderPlanCard(state.lastPlan, state.lastHandlers);
        }
      });
    }

    const approveBtn = mountRoot.querySelector('#ap-chat-approve-btn');
    if (approveBtn && state.lastHandlers?.onExecute) {
      approveBtn.addEventListener('click', () => {
        if (approveBtn.disabled) return;
        ns.widget.setLaunching(plan.plan_id, true, 'execute');
        const chosenPreset = coderSelect?.value || '';
        state.lastHandlers.onExecute(plan, collectSelectedSteps(), chosenPreset);
      });
    }

    const nextStepBtn = mountRoot.querySelector('#ap-chat-next-step-btn');
    if (nextStepBtn && state.lastHandlers?.onExecuteNextStep) {
      nextStepBtn.addEventListener('click', () => {
        if (nextStepBtn.disabled) return;
        ns.widget.setLaunching(plan.plan_id, true, 'execute');
        const chosenPreset = coderSelect?.value || '';
        state.lastHandlers.onExecuteNextStep(plan, collectSelectedSteps(), chosenPreset);
      });
    }

    mountRoot.querySelectorAll('.ap-step-toggle-btn, .ap-step-manual-done-btn').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const stepIdx = Number(btn.dataset.stepIndex || 0);
        if (!stepIdx) return;
        if (state.lastHandlers?.onToggleStep) {
          state.lastHandlers.onToggleStep(plan, stepIdx);
        } else if (ns.api?.togglePlanStep) {
          ns.api.togglePlanStep(plan.plan_id, stepIdx).then((res) => {
            if (res && res.ok && res.plan) ns.widget.renderPlanCard(res.plan, state.lastHandlers);
          });
        }
      });
    });

    const rejectBtn = mountRoot.querySelector('#ap-chat-reject-btn');
    if (rejectBtn && state.lastHandlers?.onReject) {
      rejectBtn.addEventListener('click', () => {
        if (rejectBtn.disabled) return;
        rejectBtn.disabled = true;
        state.lastHandlers.onReject(plan);
      });
    }
  }

  ns._widgetEvents = {
    applyLaunchingDom,
    bindCardActions,
  };
})();
