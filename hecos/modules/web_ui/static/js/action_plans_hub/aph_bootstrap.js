/**
 * MODULE: action_plans_hub/aph_bootstrap.js
 * PURPOSE: Event binding & refresh orchestrator for Central Hub -> SYSTEM -> Action Plans.
 */

(function () {
  const ns = (window._HecosActionPlansHub = window._HecosActionPlansHub || {});

  const SCOPE_META = {
    plans: {
      title: 'Action Plans',
      clearTitle: 'Clear Recent Action Plans',
      clearMsg: 'Permanently delete all recorded Action Plans (including media mirrors)?',
    },
    agent: {
      title: 'Agent Checkpoints',
      clearTitle: 'Clear Agent Checkpoints',
      clearMsg: 'Permanently delete all saved Agent Checkpoints (Chat Sessions)?',
    },
    flow: {
      title: 'Hecos Flows Checkpoints',
      clearTitle: 'Clear Flow Checkpoints',
      clearMsg: 'Permanently delete all saved Hecos Flows Checkpoints?',
    },
  };

  function _tr(key, fallbackEn) {
    const val = (window.I18N && window.I18N[key]) || (typeof window.t === 'function' ? window.t(key) : '');
    return (val && val !== key) ? val : fallbackEn;
  }

  function _toast(msg, isErr = false) {
    if (typeof window.showToast === 'function') window.showToast(msg, isErr);
  }

  function _tableHandlers() {
    return {
      onDeletePlan: async (planId) => {
        await ns.api.deletePlan(planId);
        _toast(_tr('ap_toast_plan_deleted', 'Plan deleted.'), false);
        await refresh();
      },
      onDeleteAgentCkpt: async (sid) => {
        await ns.api.purge({ type: 'agent', id: sid });
        _toast(_tr('ap_toast_session_ckpt_deleted', 'Session checkpoint deleted.'), false);
        await refresh();
      },
      onDeleteFlowCkpt: async (runId) => {
        await ns.api.purge({ type: 'flow', id: runId });
        _toast(_tr('ap_toast_flow_ckpt_deleted', 'Flow checkpoint deleted.'), false);
        await refresh();
      },
      onResumeFlow: async (flowId, runId) => {
        const res = await ns.api.resumeFlow(flowId, runId);
        _toast(`${_tr('ap_toast_flow_resumed', 'Flow resumed cleanly.')} (${flowId} · ${res.run_id})`, false);
        await refresh();
      },
    };
  }

  async function refresh() {
    if (!ns.api || !ns.render) return;
    try {
      const data = await ns.api.fetchAll();
      ns.render.populateConfig(data.config || {});
      ns.render.renderTables(data, _tableHandlers());
    } catch (err) {
      _toast(`Action Plans: ${err.message || err}`, true);
    }
  }

  async function save() {
    if (!ns.api || !ns.render) return;
    try {
      const payload = ns.render.readConfigFromForm();
      const res = await ns.api.saveConfig(payload);
      window.cfg = window.cfg || {};
      window.cfg.plugins = window.cfg.plugins || {};
      window.cfg.plugins.ACTION_PLANS = Object.assign({}, window.cfg.plugins.ACTION_PLANS || {}, res.config);
      _toast(_tr('ap_toast_cfg_saved', 'Action Plans & Checkpoints settings saved.'), false);
    } catch (err) {
      _toast(`${_tr('ap_toast_cfg_error', 'Error saving Action Plans settings:')} ${err.message || err}`, true);
    }
  }

  async function purgeExpired() {
    if (!ns.api || !ns.render) return;
    try {
      const cfg = ns.render.readConfigFromForm();
      const res = await ns.api.purge({ type: 'expired', retention_days: cfg.retention_days });
      const rem = res.removed || {};
      const tot = Number(rem.plans || 0) + Number(rem.agent_checkpoints || 0) + Number(rem.flow_checkpoints || 0);
      const tpl = _tr('ap_toast_purge_done', 'Cleanup completed (removed {count} items).');
      _toast(tpl.replace('{count}', String(tot)), false);
      await refresh();
    } catch (err) {
      _toast(`${_tr('ap_toast_purge_error', 'Cleanup error:')} ${err.message || err}`, true);
    }
  }

  async function setListRetention(scope, nextMode) {
    if (!ns.api || !ns.render) return;
    const mode = String(nextMode || '14_days').trim().toLowerCase();
    const prevMode = ns.render.getCurrentRetention(scope);
    const meta = SCOPE_META[scope] || SCOPE_META.plans;
    const label = ns.render.RETENTION_LABELS[mode] || mode;
    const wouldPrune = ns.render.countItemsToPrune(scope, mode);

    if (wouldPrune > 0) {
      const ok = await ns.render.confirmModal({
        title: `Change ${meta.title} Retention`,
        message: `Switching retention to "${label}" will prune ${wouldPrune} older record(s). Continue?`,
        confirmLabel: 'Apply & Prune',
        danger: mode === 'today_only',
        iconClass: 'fas fa-calendar-times',
      });
      if (!ok) {
        ns.render.setRetentionSelect(scope, prevMode);
        return;
      }
    }

    try {
      const data = await ns.api.setListRetention(scope, mode);
      ns.render.populateConfig(data.config || {});
      ns.render.renderTables(data, _tableHandlers());
      const pruneNote = data.purged > 0 ? ` (${data.purged} older items pruned)` : '';
      _toast(`✓ ${meta.title} retention set to ${label}${pruneNote}.`, false);
    } catch (err) {
      ns.render.setRetentionSelect(scope, prevMode);
      _toast(`Retention update failed: ${err.message || err}`, true);
    }
  }

  async function clearList(scope) {
    if (!ns.api || !ns.render) return;
    const meta = SCOPE_META[scope] || SCOPE_META.plans;
    const ok = await ns.render.confirmModal({
      title: meta.clearTitle,
      message: meta.clearMsg,
      confirmLabel: 'Clear Log',
      danger: true,
      iconClass: 'fas fa-trash-alt',
    });
    if (!ok) return;

    try {
      const data = await ns.api.clearList(scope);
      ns.render.resetOverrides(scope);
      ns.render.populateConfig(data.config || {});
      ns.render.renderTables(data, _tableHandlers());
      _toast(`✓ ${meta.title} cleared.`, false);
    } catch (err) {
      _toast(`Clear failed: ${err.message || err}`, true);
    }
  }

  function bindEvents() {
    const panel = document.getElementById('tab-action-plans');
    if (!panel || panel.dataset.apBound === 'true') return;
    panel.dataset.apBound = 'true';

    panel.querySelectorAll('input, select, textarea').forEach((el) => {
      if (el.dataset.apRetention) return; // per-list retention uses dedicated pruning endpoint
      el.addEventListener('change', () => { save(); });
    });

    panel.querySelectorAll('[data-ap-retention]').forEach((sel) => {
      sel.addEventListener('change', () => {
        setListRetention(sel.dataset.apRetention, sel.value);
      });
    });

    panel.querySelectorAll('[data-ap-toggle-all]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const expand = btn.dataset.apToggleAll === 'expand';
        ns.render.toggleAll(btn.dataset.apScope, expand);
      });
    });

    panel.querySelectorAll('[data-ap-refresh]').forEach((btn) => {
      btn.addEventListener('click', refresh);
    });

    panel.querySelectorAll('[data-ap-clear]').forEach((btn) => {
      btn.addEventListener('click', () => {
        clearList(btn.dataset.apClear);
      });
    });

    const tplBtn = document.getElementById('ap-directive-template-btn');
    if (tplBtn) {
      tplBtn.addEventListener('click', () => {
        const dirEl = document.getElementById('ap-planning-directive');
        if (dirEl) {
          dirEl.value =
            'For complex multi-step tasks (>= {min_steps} steps: software projects, refactors, audits, or workflows): ' +
            'create a concise checklist FIRST via `ACTION_PLANS__create_plan(title=..., steps=[...])`, ' +
            'update progress with `ACTION_PLANS__update_step(step_index=..., status=\'done\'|\'running\'|\'failed\', notes=...)`, ' +
            'and finalize with `ACTION_PLANS__complete_plan(...)`. Skip planning for simple chat, questions, or direct image requests.';
          save();
        }
      });
    }
    const clrBtn = document.getElementById('ap-directive-clear-btn');
    if (clrBtn) {
      clrBtn.addEventListener('click', () => {
        const dirEl = document.getElementById('ap-planning-directive');
        if (dirEl) {
          dirEl.value = '';
          save();
        }
      });
    }
    const saveDirBtn = document.getElementById('ap-directive-save-btn');
    if (saveDirBtn) saveDirBtn.addEventListener('click', () => { save(); });
    const refBtn = document.getElementById('ap-refresh-btn');
    if (refBtn) refBtn.addEventListener('click', refresh);
    const purgeBtn = document.getElementById('ap-purge-btn');
    if (purgeBtn) purgeBtn.addEventListener('click', purgeExpired);
    const openFolderBtn = document.getElementById('ap-open-folder-btn');
    if (openFolderBtn) {
      openFolderBtn.addEventListener('click', async () => {
        try {
          const res = await ns.api.openFolder();
          _toast(`${_tr('ap_toast_folder_opened', 'Opened plans folder:')} ${res.path || 'media/action_plans'}`, false);
        } catch (err) {
          _toast(`Action Plans: ${err.message || err}`, true);
        }
      });
    }
  }

  window.ActionPlansHub = {
    refresh,
    save,
    purgeExpired,
    setListRetention,
    clearList,
    bindEvents,
  };
  bindEvents();
  refresh();
})();
