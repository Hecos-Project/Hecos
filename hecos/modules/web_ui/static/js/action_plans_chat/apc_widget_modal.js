/**
 * MODULE: action_plans_chat/apc_widget_modal.js
 * PURPOSE: Full Blueprint Preview / Edit / AI Revise / Execute modal overlay.
 */

(function () {
  const ns = (window._HecosActionPlanChat = window._HecosActionPlanChat || {});
  const H = ns._widgetHelpers;
  const state = ns._widgetState;

  function closePlanModal() {
    state.modalOpen = false;
    state.modalEditMode = false;
    const modal = document.getElementById('ap-blueprint-modal');
    if (modal) modal.remove();
  }

  function _ensureEscListener() {
    if (state.escBound) return;
    state.escBound = true;
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && state.modalOpen) {
        closePlanModal();
      }
    });
  }

  function openPlanModal(plan) {
    const target = plan || state.lastPlan;
    if (!target) return;
    _ensureEscListener();
    state.modalOpen = true;

    let overlay = document.getElementById('ap-blueprint-modal');
    if (!overlay) {
      overlay = document.createElement('div');
      overlay.id = 'ap-blueprint-modal';
      overlay.className = 'ap-modal-overlay';
      document.body.appendChild(overlay);
    }

    const st = String(target.status || 'running').toLowerCase();
    const rev = Number(target.revision || 1);
    const steps = Array.isArray(target.steps) ? target.steps : [];
    const doneCount = steps.filter((s) => s.status === 'done' || s.status === 'skipped').length;
    const pct = steps.length ? Math.round((doneCount / steps.length) * 100) : 0;
    const canModify = ['awaiting_approval', 'draft', 'interrupted', 'paused'].includes(st);
    const canExecute = canModify || (st === 'running' && !H.isChatStreamingNow() && doneCount < steps.length);
    const rawMd = H.buildBlueprintMarkdown(target);

    const previewLbl = H.esc(H.tr('ap_chat_modal_preview', 'Preview'));
    const editLbl = H.esc(H.tr('ap_chat_modal_edit', 'Edit Markdown'));
    const saveLbl = H.esc(H.tr('ap_chat_modal_save', 'Save Changes'));
    const reviseAiLbl = H.esc(H.tr('ap_chat_modal_revise_ai', 'Revise with AI'));
    const revisePlaceholder = H.esc(H.tr('ap_chat_revise_placeholder', 'Ask Architect to revise this plan (e.g. add auth, switch DB, change UI)...'));
    const execLbl = (st === 'awaiting_approval' || st === 'draft')
      ? H.esc(H.tr('ap_chat_btn_execute', 'Execute Plan'))
      : H.esc(H.tr('ap_chat_btn_continue', 'Continue Plan'));

    const historyItems = Array.isArray(target.revision_history) && target.revision_history.length
      ? `<div class="ap-modal-rev-history">
           <strong>Revisions:</strong>
           ${target.revision_history.slice(-4).map((h) => `<span class="ap-modal-rev-chip" title="${H.esc(h.note || '')}">v${Number(h.revision || 1)}: ${H.esc((h.note || '').slice(0, 60))}</span>`).join('')}
         </div>`
      : '';

    const bodyHtml = state.modalEditMode
      ? `<div class="ap-modal-edit-wrap">
           <textarea id="ap-modal-md-editor" class="ap-modal-md-editor" spellcheck="false">${H.esc(rawMd)}</textarea>
           <div class="ap-modal-edit-bar">
             <button type="button" class="agent-plan-btn-approve" id="ap-modal-save-md-btn">
               <i class="fas fa-save"></i> ${saveLbl}
             </button>
             <button type="button" class="agent-plan-btn-secondary" id="ap-modal-cancel-edit-btn">
               ${previewLbl}
             </button>
           </div>
         </div>`
      : `<div class="ap-modal-markdown" id="ap-modal-md-preview">${H.renderMarkdownSafe(rawMd)}</div>`;

    const footerHtml = (canModify || canExecute)
      ? `<div class="ap-modal-footer">
           ${canModify ? `
             <div class="ap-modal-revise-row">
               <input type="text" id="ap-modal-revise-input" class="ap-revise-input" placeholder="${revisePlaceholder}" />
               <button type="button" class="agent-plan-btn-revise" id="ap-modal-revise-send-btn">
                 <i class="fas fa-pen-to-square"></i> ${reviseAiLbl}
               </button>
             </div>` : ''}
           ${canExecute ? `
             <button type="button" class="agent-plan-btn-approve" id="ap-modal-execute-btn">
               <i class="fas fa-play"></i> ${execLbl}
             </button>` : ''}
         </div>`
      : '';

    overlay.innerHTML = `
      <div class="ap-modal-dialog" role="dialog" aria-modal="true" aria-label="${H.esc(target.title || 'Implementation Plan')}">
        <div class="ap-modal-header">
          <div class="ap-modal-title-group">
            <span class="agent-plan-status-pill">${H.esc(H.statusLabel(st, target.plan_mode))}</span>
            <span class="ap-rev-pill">v${rev}</span>
            <h3 class="ap-modal-title">${H.esc(target.title || 'Implementation Plan')}</h3>
            <span class="ap-modal-meta">(${doneCount}/${steps.length} · ${pct}%)</span>
          </div>
          <div class="ap-modal-header-actions">
            <button type="button" class="agent-plan-btn-secondary" id="ap-modal-export-btn" title="${H.esc(H.tr('ap_chat_btn_export_title', 'Export / Save plan to disk (.md default, .html report, .yaml, or .json via native OS dialog · Shift+Click for HTML)'))}">
              <i class="fas fa-file-export"></i> ${H.esc(H.tr('ap_chat_btn_export', 'Export'))}
            </button>
            ${canModify ? `
              <button type="button" class="agent-plan-btn-secondary" id="ap-modal-toggle-edit-btn">
                <i class="fas ${state.modalEditMode ? 'fa-eye' : 'fa-code'}"></i> ${state.modalEditMode ? previewLbl : editLbl}
              </button>` : ''}
            <button type="button" class="ap-modal-close-btn" id="ap-modal-close-btn" title="Close (Esc)">
              <i class="fas fa-times"></i>
            </button>
          </div>
        </div>
        ${historyItems}
        <div class="ap-modal-body">${bodyHtml}</div>
        ${footerHtml}
      </div>
    `;

    const mdPreviewEl = overlay.querySelector('#ap-modal-md-preview');
    if (mdPreviewEl && window.HecosMermaid && typeof window.HecosMermaid.renderInContainer === 'function') {
      window.HecosMermaid.renderInContainer(mdPreviewEl, { streaming: false });
    }

    overlay.onclick = (e) => {
      if (e.target === overlay) closePlanModal();
    };

    const closeBtn = overlay.querySelector('#ap-modal-close-btn');
    if (closeBtn) closeBtn.addEventListener('click', closePlanModal);

    const modalExportBtn = overlay.querySelector('#ap-modal-export-btn');
    if (modalExportBtn) {
      modalExportBtn.addEventListener('click', (e) => {
        H.triggerPlanExport(state.lastPlan || target, e);
      });
    }

    const toggleEditBtn = overlay.querySelector('#ap-modal-toggle-edit-btn');
    if (toggleEditBtn) {
      toggleEditBtn.addEventListener('click', () => {
        state.modalEditMode = !state.modalEditMode;
        openPlanModal(state.lastPlan || target);
      });
    }

    const cancelEditBtn = overlay.querySelector('#ap-modal-cancel-edit-btn');
    if (cancelEditBtn) {
      cancelEditBtn.addEventListener('click', () => {
        state.modalEditMode = false;
        openPlanModal(state.lastPlan || target);
      });
    }

    const saveMdBtn = overlay.querySelector('#ap-modal-save-md-btn');
    if (saveMdBtn && state.lastHandlers?.onSaveManualRevision) {
      saveMdBtn.addEventListener('click', async () => {
        const editor = overlay.querySelector('#ap-modal-md-editor');
        const newMd = editor ? editor.value : rawMd;
        saveMdBtn.disabled = true;
        const updated = await state.lastHandlers.onSaveManualRevision(state.lastPlan || target, {
          plan_markdown: newMd,
          revision_note: 'Manual blueprint edit in Plan Viewer',
        });
        state.modalEditMode = false;
        openPlanModal(updated || state.lastPlan || target);
      });
    }

    const modalRevInput = overlay.querySelector('#ap-modal-revise-input');
    const modalRevBtn = overlay.querySelector('#ap-modal-revise-send-btn');
    const submitModalRevise = () => {
      const fb = (modalRevInput?.value || '').trim();
      if (!fb || !state.lastHandlers?.onRevise) return;
      closePlanModal();
      ns.widget.setLaunching(target.plan_id, true, 'revise');
      state.lastHandlers.onRevise(state.lastPlan || target, fb);
    };
    if (modalRevBtn) modalRevBtn.addEventListener('click', submitModalRevise);
    if (modalRevInput) {
      modalRevInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
          e.preventDefault();
          submitModalRevise();
        }
      });
    }

    const modalExecBtn = overlay.querySelector('#ap-modal-execute-btn');
    if (modalExecBtn && state.lastHandlers?.onExecute) {
      modalExecBtn.addEventListener('click', () => {
        const activePlan = state.lastPlan || target;
        const coderSel = document.getElementById('ap-chat-coder-preset-select');
        const chosenPreset = coderSel?.value || '';
        closePlanModal();
        ns.widget.setLaunching(activePlan.plan_id, true, 'execute');
        state.lastHandlers.onExecute(activePlan, activePlan.steps || [], chosenPreset);
      });
    }
  }

  ns._widgetModal = {
    openPlanModal,
    closePlanModal,
  };
})();
