/**
 * MODULE: action_plans_hub/aph_render.js
 * PURPOSE: Renders configuration controls and Month -> Day grouped lists for
 * Recent Action Plans, Agent Checkpoints (Chat Sessions), and Hecos Flows Checkpoints
 * in Central Hub -> SYSTEM (mirrors Companion Live Proactive Event Journal).
 */

(function () {
  const ns = (window._HecosActionPlansHub = window._HecosActionPlansHub || {});

  const RETENTION_LABELS = {
    today_only: 'Today Only',
    '7_days': '7 Days',
    '14_days': '14 Days',
    '1_month': '1 Month',
    '3_months': '3 Months',
    '6_months': '6 Months',
    forever: 'Forever',
  };

  const _openOverrides = {
    plans: { months: {}, days: {} },
    agent: { months: {}, days: {} },
    flow: { months: {}, days: {} },
  };

  let _lastData = null;
  let _lastHandlers = null;
  const _currentRetentions = {
    plans: '14_days',
    agent: '14_days',
    flow: '14_days',
  };

  function _tr(key, fallbackEn) {
    const val = (window.I18N && window.I18N[key]) || (typeof window.t === 'function' ? window.t(key) : '');
    return (val && val !== key) ? val : fallbackEn;
  }

  function _esc(s) {
    return String(s ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function _pad2(n) {
    return n < 10 ? '0' + n : String(n);
  }

  function _toLocalDateKey(d) {
    return `${d.getFullYear()}-${_pad2(d.getMonth() + 1)}-${_pad2(d.getDate())}`;
  }

  function _parseTimestamp(rawTs) {
    if (rawTs === null || rawTs === undefined || rawTs === '') {
      return { monthKey: 'unknown', dayKey: 'unknown', timeStr: '', dateObj: null };
    }
    let parsed = null;
    const num = Number(rawTs);
    if (Number.isFinite(num) && num > 0) {
      // Action Plans / Checkpoints persist UNIX epoch seconds
      parsed = new Date(num > 1e12 ? num : num * 1000);
    } else {
      const dt = window.HecosDateTime;
      parsed = dt ? dt.parseDate(String(rawTs)) : new Date(String(rawTs));
    }
    if (parsed && !Number.isNaN(parsed.getTime())) {
      const dt = window.HecosDateTime;
      const dKey = dt ? dt.toLocalDateKey(parsed) : _toLocalDateKey(parsed);
      const timeStr = dt
        ? dt.formatTime(parsed, { includeSeconds: true })
        : `${_pad2(parsed.getHours())}:${_pad2(parsed.getMinutes())}:${_pad2(parsed.getSeconds())}`;
      return {
        monthKey: dKey.slice(0, 7),
        dayKey: dKey,
        timeStr,
        dateObj: parsed,
      };
    }
    return { monthKey: 'unknown', dayKey: 'unknown', timeStr: '—', dateObj: null };
  }

  function _formatMonthLabel(monthKey, sampleDate) {
    if (!monthKey || monthKey === 'unknown') return _tr('ap_unknown_month', 'Unknown Month');
    let dObj = sampleDate;
    if (!dObj) {
      const parts = monthKey.split('-').map(Number);
      if (parts.length === 2 && parts.every((v) => !Number.isNaN(v))) {
        dObj = new Date(parts[0], parts[1] - 1, 1);
      }
    }
    if (dObj && !Number.isNaN(dObj.getTime())) {
      try {
        const locale = (window.HecosDateTime && typeof window.HecosDateTime.getLocale === 'function')
          ? window.HecosDateTime.getLocale()
          : ((document.documentElement && document.documentElement.lang) || 'en-US');
        const formatted = dObj.toLocaleDateString(locale, { month: 'long', year: 'numeric' });
        return formatted.charAt(0).toUpperCase() + formatted.slice(1);
      } catch (_) {}
    }
    return monthKey;
  }

  function _formatDayLabel(dayKey, sampleDate) {
    if (!dayKey || dayKey === 'unknown') return _tr('ap_unknown_date', 'Unknown Date');
    if (window.HecosDateTime) {
      return window.HecosDateTime.formatDayHeading(sampleDate || dayKey, {
        includeDateWithRelative: true,
        includeWeekday: true,
        includeYear: true,
      });
    }
    const now = new Date();
    const todayKey = _toLocalDateKey(now);
    const yest = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
    const yesterdayKey = _toLocalDateKey(yest);

    let dObj = sampleDate;
    if (!dObj) {
      const parts = dayKey.split('-').map(Number);
      if (parts.length === 3 && parts.every((v) => !Number.isNaN(v))) {
        dObj = new Date(parts[0], parts[1] - 1, parts[2]);
      }
    }
    const fallbackLocale = (document.documentElement && document.documentElement.lang) || 'en-US';
    let pretty = dayKey;
    if (dObj && !Number.isNaN(dObj.getTime())) {
      try {
        pretty = dObj.toLocaleDateString(fallbackLocale, {
          weekday: 'short',
          day: '2-digit',
          month: 'short',
          year: 'numeric',
        });
      } catch (_) {
        pretty = dayKey;
      }
    }
    if (dayKey === todayKey) return `Today · ${pretty}`;
    if (dayKey === yesterdayKey) return `Yesterday · ${pretty}`;
    return pretty;
  }

  function _groupByMonthAndDay(items, getTs) {
    const byMonth = new Map();
    (items || []).forEach((item) => {
      const rawTs = getTs(item);
      const info = _parseTimestamp(rawTs);
      if (!byMonth.has(info.monthKey)) {
        byMonth.set(info.monthKey, {
          monthKey: info.monthKey,
          sampleDate: info.dateObj,
          byDay: new Map(),
          totalCount: 0,
        });
      }
      const mBucket = byMonth.get(info.monthKey);
      mBucket.totalCount += 1;
      if (!mBucket.byDay.has(info.dayKey)) {
        mBucket.byDay.set(info.dayKey, {
          dayKey: info.dayKey,
          sampleDate: info.dateObj,
          items: [],
        });
      }
      mBucket.byDay.get(info.dayKey).items.push({ item, info });
    });

    const months = Array.from(byMonth.values()).map((mb) => {
      const days = Array.from(mb.byDay.values());
      days.sort((a, b) => {
        if (a.dayKey === 'unknown') return 1;
        if (b.dayKey === 'unknown') return -1;
        return b.dayKey.localeCompare(a.dayKey);
      });
      return {
        monthKey: mb.monthKey,
        sampleDate: mb.sampleDate,
        totalCount: mb.totalCount,
        days,
      };
    });

    months.sort((a, b) => {
      if (a.monthKey === 'unknown') return 1;
      if (b.monthKey === 'unknown') return -1;
      return b.monthKey.localeCompare(a.monthKey);
    });
    return months;
  }

  function _unitTxt(count, singular, plural) {
    return count === 1 ? `1 ${singular}` : `${count} ${plural}`;
  }

  function _updateSummaryBadge(badgeId, totalItems, totalDays, totalMonths, singular, plural) {
    const badge = document.getElementById(badgeId);
    if (!badge) return;
    if (!totalItems) {
      badge.textContent = `0 ${plural}`;
      badge.classList.add('is-zero');
      return;
    }
    const itemLabel = _unitTxt(totalItems, singular, plural);
    const dayLabel = _unitTxt(totalDays, 'day', 'days');
    const monthPart = totalMonths > 1 ? ` · ${totalMonths} months` : '';
    badge.textContent = `${itemLabel} · ${dayLabel}${monthPart}`;
    badge.classList.remove('is-zero');
  }

  function _applyAccordionDOM(groupEl, toggleSelector, isOpen, unitLabel) {
    if (!groupEl) return;
    groupEl.classList.toggle('is-collapsed', !isOpen);
    const btn = groupEl.querySelector(toggleSelector);
    if (btn) {
      btn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
      btn.title = isOpen ? `Collapse ${unitLabel} (-)` : `Expand ${unitLabel} (+)`;
      const icon = btn.querySelector('i');
      if (icon) icon.className = isOpen ? 'fas fa-minus-circle' : 'fas fa-plus-circle';
    }
  }

  function _badge(status) {
    const st = String(status || '').toLowerCase();
    const map = {
      completed: { fg: 'var(--state-ok)', bg: 'rgba(var(--state-ok-rgb), 0.14)', bd: 'rgba(var(--state-ok-rgb), 0.42)' },
      done: { fg: 'var(--state-ok)', bg: 'rgba(var(--state-ok-rgb), 0.14)', bd: 'rgba(var(--state-ok-rgb), 0.42)' },
      running: { fg: 'var(--state-active)', bg: 'rgba(var(--state-active-rgb), 0.14)', bd: 'rgba(var(--state-active-rgb), 0.42)' },
      awaiting_approval: { fg: 'var(--state-warn)', bg: 'rgba(var(--state-warn-rgb), 0.14)', bd: 'rgba(var(--state-warn-rgb), 0.42)' },
      interrupted: { fg: 'var(--state-warn)', bg: 'rgba(var(--state-warn-rgb), 0.14)', bd: 'rgba(var(--state-warn-rgb), 0.42)' },
      paused: { fg: 'var(--state-warn)', bg: 'rgba(var(--state-warn-rgb), 0.14)', bd: 'rgba(var(--state-warn-rgb), 0.42)' },
      failed: { fg: 'var(--state-err)', bg: 'rgba(var(--state-err-rgb), 0.14)', bd: 'rgba(var(--state-err-rgb), 0.42)' },
    };
    const tok = map[st] || { fg: 'var(--muted)', bg: 'rgba(var(--border-rgb), 0.45)', bd: 'var(--border)' };
    return `<span style="display:inline-block;padding:2px 8px;border-radius:999px;font-size:10.5px;font-weight:700;background:${tok.bg};border:1px solid ${tok.bd};color:${tok.fg};text-transform:uppercase;letter-spacing:0.04em;">${_esc(st)}</span>`;
  }

  function _renderGroupedList({
    scope,
    container,
    badgeId,
    items,
    emptyText,
    singular,
    plural,
    getTs,
    renderRow,
  }) {
    if (!container) return;
    const arr = Array.isArray(items) ? items : [];
    const scopeState = _openOverrides[scope] || (_openOverrides[scope] = { months: {}, days: {} });

    if (!arr.length) {
      _updateSummaryBadge(badgeId, 0, 0, 0, singular, plural);
      container.innerHTML = `<div style="font-size:12px;color:var(--muted);padding:6px 4px;">${_esc(emptyText)}</div>`;
      return;
    }

    const months = _groupByMonthAndDay(arr, getTs);
    const totalDays = months.reduce((acc, m) => acc + m.days.length, 0);
    _updateSummaryBadge(badgeId, arr.length, totalDays, months.length, singular, plural);

    container.innerHTML = months.map((mGrp, mIdx) => {
      const monthOpen = Object.prototype.hasOwnProperty.call(scopeState.months, mGrp.monthKey)
        ? Boolean(scopeState.months[mGrp.monthKey])
        : (mIdx === 0);
      const mLabel = _formatMonthLabel(mGrp.monthKey, mGrp.sampleDate);
      const mCountTxt = `${_unitTxt(mGrp.totalCount, singular, plural)} · ${_unitTxt(mGrp.days.length, 'day', 'days')}`;

      const daysHtml = mGrp.days.map((dGrp, dIdx) => {
        const dayOpen = Object.prototype.hasOwnProperty.call(scopeState.days, dGrp.dayKey)
          ? Boolean(scopeState.days[dGrp.dayKey])
          : (mIdx === 0 && dIdx === 0);
        const dLabel = _formatDayLabel(dGrp.dayKey, dGrp.sampleDate);
        const dCountTxt = _unitTxt(dGrp.items.length, singular, plural);
        const rowsHtml = dGrp.items.map(({ item, info }) => renderRow(item, info)).join('');

        return `
        <div class="ap-cat-group ap-day-group ${dayOpen ? '' : 'is-collapsed'}" data-ap-scope="${_esc(scope)}" data-ap-day="${_esc(dGrp.dayKey)}">
          <div class="ap-cat-header ap-day-head" data-ap-day-toggle-hdr="${_esc(dGrp.dayKey)}">
            <button type="button" class="switcher-btn ap-cat-toggle-btn ap-day-toggle"
              aria-expanded="${dayOpen ? 'true' : 'false'}"
              title="${dayOpen ? 'Collapse day (-)' : 'Expand day (+)'}">
              <i class="fas ${dayOpen ? 'fa-minus-circle' : 'fa-plus-circle'}"></i>
            </button>
            <span class="ap-cat-label ap-day-label">
              <i class="fas fa-calendar-day"></i> ${_esc(dLabel)}
            </span>
            <span class="ap-cat-badge">${_esc(dCountTxt)}</span>
            <div class="cat-line"></div>
          </div>
          <div class="ap-day-body">
            ${rowsHtml}
          </div>
        </div>`;
      }).join('');

      return `
      <div class="ap-month-group ${monthOpen ? '' : 'is-collapsed'}" data-ap-scope="${_esc(scope)}" data-ap-month="${_esc(mGrp.monthKey)}">
        <div class="ap-cat-header ap-month-head" data-ap-month-toggle-hdr="${_esc(mGrp.monthKey)}">
          <button type="button" class="switcher-btn ap-cat-toggle-btn ap-month-toggle"
            aria-expanded="${monthOpen ? 'true' : 'false'}"
            title="${monthOpen ? 'Collapse month (-)' : 'Expand month (+)'}">
            <i class="fas ${monthOpen ? 'fa-minus-circle' : 'fa-plus-circle'}"></i>
          </button>
          <span class="ap-cat-label ap-month-label">
            <i class="fas fa-calendar-alt" style="color:var(--accent);"></i> ${_esc(mLabel)}
          </span>
          <span class="ap-cat-badge">${_esc(mCountTxt)}</span>
          <div class="cat-line"></div>
        </div>
        <div class="ap-month-body">
          ${daysHtml}
        </div>
      </div>`;
    }).join('');

    // Wire month & day accordions inside this container
    container.querySelectorAll('[data-ap-month-toggle-hdr]').forEach((hdr) => {
      hdr.addEventListener('click', (e) => {
        if (e.target && e.target.closest('button.ap-month-toggle')) {
          e.stopPropagation();
        }
        toggleMonth(scope, hdr.getAttribute('data-ap-month-toggle-hdr'));
      });
    });
    container.querySelectorAll('[data-ap-day-toggle-hdr]').forEach((hdr) => {
      hdr.addEventListener('click', (e) => {
        if (e.target && e.target.closest('button.ap-day-toggle')) {
          e.stopPropagation();
        }
        toggleDay(scope, hdr.getAttribute('data-ap-day-toggle-hdr'));
      });
    });
  }

  function _cssEsc(val) {
    const s = String(val || '');
    return (typeof CSS !== 'undefined' && typeof CSS.escape === 'function')
      ? CSS.escape(s)
      : s.replace(/["\\]/g, '\\$&');
  }

  function toggleMonth(scope, monthKey) {
    const key = String(monthKey || '');
    if (!key) return;
    const groupEl = document.querySelector(`.ap-month-group[data-ap-scope="${_cssEsc(scope)}"][data-ap-month="${_cssEsc(key)}"]`);
    if (!groupEl) return;
    const nextOpen = groupEl.classList.contains('is-collapsed');
    _openOverrides[scope] = _openOverrides[scope] || { months: {}, days: {} };
    _openOverrides[scope].months[key] = nextOpen;
    _applyAccordionDOM(groupEl, '.ap-month-toggle', nextOpen, 'month');
  }

  function toggleDay(scope, dayKey) {
    const key = String(dayKey || '');
    if (!key) return;
    const groupEl = document.querySelector(`.ap-day-group[data-ap-scope="${_cssEsc(scope)}"][data-ap-day="${_cssEsc(key)}"]`);
    if (!groupEl) return;
    const nextOpen = groupEl.classList.contains('is-collapsed');
    _openOverrides[scope] = _openOverrides[scope] || { months: {}, days: {} };
    _openOverrides[scope].days[key] = nextOpen;
    _applyAccordionDOM(groupEl, '.ap-day-toggle', nextOpen, 'day');
  }

  function toggleAll(scope, expand) {
    const flag = Boolean(expand);
    const scopeSel = _cssEsc(scope);
    _openOverrides[scope] = _openOverrides[scope] || { months: {}, days: {} };
    document.querySelectorAll(`.ap-month-group[data-ap-scope="${scopeSel}"][data-ap-month]`).forEach((el) => {
      const mk = el.getAttribute('data-ap-month');
      if (mk) _openOverrides[scope].months[mk] = flag;
      _applyAccordionDOM(el, '.ap-month-toggle', flag, 'month');
    });
    document.querySelectorAll(`.ap-day-group[data-ap-scope="${scopeSel}"][data-ap-day]`).forEach((el) => {
      const dk = el.getAttribute('data-ap-day');
      if (dk) _openOverrides[scope].days[dk] = flag;
      _applyAccordionDOM(el, '.ap-day-toggle', flag, 'day');
    });
  }

  function resetOverrides(scope) {
    if (scope && _openOverrides[scope]) {
      _openOverrides[scope] = { months: {}, days: {} };
    }
  }

  function _computeCutoffForRetention(mode) {
    if (mode === 'forever') return null;
    const now = new Date();
    if (mode === 'today_only') return _toLocalDateKey(now);
    const daysMap = {
      '7_days': 7,
      '14_days': 14,
      '1_month': 30,
      '3_months': 90,
      '6_months': 180,
    };
    const days = daysMap[mode] || 14;
    const cutoffDt = new Date(now.getFullYear(), now.getMonth(), now.getDate() - days);
    return _toLocalDateKey(cutoffDt);
  }

  function countItemsToPrune(scope, retentionMode) {
    const cutoff = _computeCutoffForRetention(retentionMode);
    if (!cutoff || !_lastData) return 0;
    const list = scope === 'plans'
      ? (_lastData.plans || [])
      : (scope === 'agent' ? (_lastData.agent_checkpoints || []) : (_lastData.flow_checkpoints || []));
    return list.filter((item) => {
      const rawTs = item.updated_at || item.created_at;
      const dk = _parseTimestamp(rawTs).dayKey;
      return dk && dk !== 'unknown' && dk < cutoff;
    }).length;
  }

  function getCurrentRetention(scope) {
    return _currentRetentions[scope] || '14_days';
  }

  function setRetentionSelect(scope, mode) {
    const clean = VALID_RETENTION_SET.has(mode) ? mode : '14_days';
    _currentRetentions[scope] = clean;
    const idMap = { plans: 'ap-plans-retention', agent: 'ap-agent-retention', flow: 'ap-flow-retention' };
    const sel = document.getElementById(idMap[scope]);
    if (sel) sel.value = clean;
  }

  const VALID_RETENTION_SET = new Set(Object.keys(RETENTION_LABELS));

  function populateConfig(cfg) {
    const c = cfg || {};
    const setCk = (id, val) => { const el = document.getElementById(id); if (el) el.checked = !!val; };
    const setVal = (id, val) => { const el = document.getElementById(id); if (el) el.value = val; };

    setVal('ap-plan-mode', c.plan_mode || 'manual');
    setVal('ap-min-steps', c.auto_plan_min_steps_hint ?? 3);
    setVal('ap-planning-directive', c.planning_directive || '');
    setCk('ap-expose-presets', c.expose_tools_in_custom_presets !== false);
    setVal('ap-approval-timeout', c.approval_timeout_seconds ?? 300);

    setCk('ap-ckpt-enabled', c.checkpoint_enabled !== false);
    setCk('ap-resume-banner', c.resume_banner_enabled !== false);
    setVal('ap-resume-extra-steps', c.resume_extra_steps ?? 10);
    setVal('ap-retention-days', c.retention_days ?? 14);
    setCk('ap-flows-ckpt', c.flows_checkpoint_enabled !== false);

    setRetentionSelect('plans', c.plans_retention || '14_days');
    setRetentionSelect('agent', c.agent_retention || '14_days');
    setRetentionSelect('flow', c.flows_retention || '14_days');
  }

  function readConfigFromForm() {
    const getCk = (id, defVal) => {
      const el = document.getElementById(id);
      return el ? !!el.checked : defVal;
    };
    const getNum = (id, defVal) => {
      const el = document.getElementById(id);
      const n = el ? parseInt(el.value, 10) : NaN;
      return Number.isFinite(n) ? n : defVal;
    };
    const modeEl = document.getElementById('ap-plan-mode');
    const dirEl = document.getElementById('ap-planning-directive');
    return {
      plan_mode: modeEl ? modeEl.value : 'manual',
      auto_plan_min_steps_hint: getNum('ap-min-steps', 3),
      planning_directive: dirEl ? String(dirEl.value || '').trim() : '',
      expose_tools_in_custom_presets: getCk('ap-expose-presets', true),
      approval_timeout_seconds: getNum('ap-approval-timeout', 300),
      checkpoint_enabled: getCk('ap-ckpt-enabled', true),
      resume_banner_enabled: getCk('ap-resume-banner', true),
      resume_extra_steps: getNum('ap-resume-extra-steps', 10),
      retention_days: getNum('ap-retention-days', 14),
      flows_checkpoint_enabled: getCk('ap-flows-ckpt', true),
    };
  }

  function renderTables(data, handlers) {
    _lastData = data || {};
    _lastHandlers = handlers || _lastHandlers;
    const h = _lastHandlers || {};

    const plansEl = document.getElementById('ap-plans-list');
    const agentEl = document.getElementById('ap-agent-ckpts-list');
    const flowEl = document.getElementById('ap-flow-ckpts-list');
    const stepsUnit = _tr('ap_unit_steps', 'steps');
    const nodesUnit = _tr('ap_unit_nodes', 'nodes');

    if (plansEl) {
      const delTitle = _tr('ap_btn_delete_plan', 'Delete plan');
      const viewTitle = _tr('ap_btn_view_plan', 'Open in Plan Viewer');
      const expTitle = _tr('ap_btn_export_plan', 'Download Markdown (.md)');
      _renderGroupedList({
        scope: 'plans',
        container: plansEl,
        badgeId: 'ap-plans-count-badge',
        items: _lastData.plans || [],
        emptyText: _tr('ap_empty_plans', 'No Action Plans recorded.'),
        singular: 'plan',
        plural: 'plans',
        getTs: (p) => p.updated_at || p.created_at,
        renderRow: (p, info) => {
          const steps = p.steps || [];
          const done = steps.filter((s) => s.status === 'done' || s.status === 'skipped').length;
          const pidEsc = _esc(p.plan_id);
          const sidEsc = _esc(p.source_id || '');
          const viewerHref = `/action-plan-viewer?plan_id=${encodeURIComponent(p.plan_id || '')}&sid=${encodeURIComponent(p.source_id || '')}`;
          const exportHref = `/api/action-plans/${encodeURIComponent(p.plan_id || '')}/export?format=md`;
          const mediaTag = p.media_file ? ` · <code>media/action_plans/${_esc(p.media_file)}</code>` : '';
          return `
            <div class="ap-entry-row">
              <div style="min-width:0;flex:1;">
                <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                  ${_badge(p.status)}
                  <strong style="font-size:13px;">${_esc(p.title)}</strong>
                  <span style="font-size:11px;color:var(--muted);">${done}/${steps.length} ${_esc(stepsUnit)} · ${_esc(p.scope || 'agent')}</span>
                </div>
                <div style="font-size:11px;color:var(--muted);margin-top:3px;word-break:break-word;">ID: ${pidEsc} · ${_esc(info.timeStr || '—')}${mediaTag}</div>
              </div>
              <div style="display:flex;gap:6px;flex-shrink:0;">
                <a href="${viewerHref}" target="_blank" rel="noopener" class="btn btn-xs btn-outline" data-ap-view-plan="${pidEsc}" data-ap-view-sid="${sidEsc}" title="${_esc(viewTitle)}"><i class="fas fa-up-right-from-square"></i></a>
                <a href="${exportHref}" class="btn btn-xs btn-outline" title="${_esc(expTitle)}"><i class="fas fa-file-export"></i></a>
                <button type="button" class="btn btn-xs btn-outline" data-ap-del-plan="${pidEsc}" title="${_esc(delTitle)}"><i class="fas fa-trash"></i></button>
              </div>
            </div>`;
        },
      });
      plansEl.querySelectorAll('[data-ap-del-plan]').forEach((btn) => {
        btn.addEventListener('click', () => h.onDeletePlan && h.onDeletePlan(btn.dataset.apDelPlan));
      });
    }

    if (agentEl) {
      const delTitle = _tr('ap_btn_delete_ckpt', 'Delete checkpoint');
      _renderGroupedList({
        scope: 'agent',
        container: agentEl,
        badgeId: 'ap-agent-count-badge',
        items: _lastData.agent_checkpoints || [],
        emptyText: _tr('ap_empty_agent_ckpts', 'No Agent Checkpoints saved.'),
        singular: 'session',
        plural: 'sessions',
        getTs: (c) => c.updated_at || c.created_at,
        renderRow: (c, info) => `
          <div class="ap-entry-row">
            <div style="min-width:0;flex:1;">
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                ${_badge(c.status)}
                <span style="font-size:12.5px;font-weight:600;">${_esc(_tr('ar_unit_iteration', 'Iteration'))} ${Number(c.iteration || 0)}/${Number(c.max_iterations || 25)}</span>
                ${c.model_label ? `<span style="font-size:11px;color:var(--muted);">· ${_esc(c.model_label)}</span>` : ''}
                ${c.reason ? `<span style="font-size:11px;color:var(--muted);">· ${_esc(c.reason)}</span>` : ''}
              </div>
              <div style="font-size:11.5px;color:var(--muted);margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${_esc(c.user_preview || c.session_id)}</div>
              <div style="font-size:10.5px;color:var(--muted);margin-top:2px;">Session: ${_esc(c.session_id)} · ${_esc(info.timeStr || '—')}</div>
            </div>
            <button type="button" class="btn btn-xs btn-outline" data-ap-del-agent="${_esc(c.session_id)}" title="${_esc(delTitle)}"><i class="fas fa-trash"></i></button>
          </div>`,
      });
      agentEl.querySelectorAll('[data-ap-del-agent]').forEach((btn) => {
        btn.addEventListener('click', () => h.onDeleteAgentCkpt && h.onDeleteAgentCkpt(btn.dataset.apDelAgent));
      });
    }

    if (flowEl) {
      const resumeLbl = _tr('ap_btn_resume', 'Resume');
      const delTitle = _tr('ap_btn_delete_ckpt', 'Delete checkpoint');
      _renderGroupedList({
        scope: 'flow',
        container: flowEl,
        badgeId: 'ap-flow-count-badge',
        items: _lastData.flow_checkpoints || [],
        emptyText: _tr('ap_empty_flow_ckpts', 'No Flow Checkpoints saved.'),
        singular: 'run',
        plural: 'runs',
        getTs: (f) => f.updated_at || f.created_at,
        renderRow: (f, info) => {
          const resumable = f.status === 'running' || f.status === 'interrupted';
          return `
            <div class="ap-entry-row">
              <div style="min-width:0;flex:1;">
                <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                  ${_badge(f.status)}
                  <strong style="font-size:12.5px;">${_esc(f.flow_name || f.flow_id)}</strong>
                  <span style="font-size:11px;color:var(--muted);">${Number(f.completed_count || 0)}/${Number(f.total_steps || 0)} ${_esc(nodesUnit)}</span>
                </div>
                <div style="font-size:11px;color:var(--muted);margin-top:3px;">Run: ${_esc(f.run_id)} · ${_esc(info.timeStr || '—')}${f.error_msg ? ` · ${_esc(f.error_msg)}` : ''}</div>
              </div>
              <div style="display:flex;gap:6px;">
                ${resumable ? `<button type="button" class="btn btn-xs btn-primary" data-ap-resume-flow="${_esc(f.flow_id)}" data-ap-resume-run="${_esc(f.run_id)}"><i class="fas fa-play"></i> ${_esc(resumeLbl)}</button>` : ''}
                <button type="button" class="btn btn-xs btn-outline" data-ap-del-flow="${_esc(f.run_id)}" title="${_esc(delTitle)}"><i class="fas fa-trash"></i></button>
              </div>
            </div>`;
        },
      });
      flowEl.querySelectorAll('[data-ap-resume-flow]').forEach((btn) => {
        btn.addEventListener('click', () => h.onResumeFlow && h.onResumeFlow(btn.dataset.apResumeFlow, btn.dataset.apResumeRun));
      });
      flowEl.querySelectorAll('[data-ap-del-flow]').forEach((btn) => {
        btn.addEventListener('click', () => h.onDeleteFlowCkpt && h.onDeleteFlowCkpt(btn.dataset.apDelFlow));
      });
    }
  }

  function confirmModal(opts) {
    const cfg = opts && typeof opts === 'object' ? opts : { message: String(opts || '') };
    const title = cfg.title || 'Confirm Action';
    const message = cfg.message || 'Are you sure?';
    const confirmLabel = cfg.confirmLabel || 'Confirm';
    const cancelLabel = cfg.cancelLabel || 'Cancel';
    const isDanger = Boolean(cfg.danger);
    const iconClass = cfg.iconClass || (isDanger ? 'fas fa-exclamation-triangle' : 'fas fa-question-circle');
    const iconColor = isDanger ? '#ef4444' : '#f59e0b';

    return new Promise((resolve) => {
      const modalId = 'ap-native-confirm-modal';
      let overlay = document.getElementById(modalId);
      if (!overlay) {
        overlay = document.createElement('div');
        overlay.id = modalId;
        overlay.className = 'ap-dialog-overlay';
        overlay.innerHTML = `
          <div class="ap-dialog-card" role="dialog" aria-modal="true">
            <div class="ap-dialog-hero-icon" id="${modalId}-icon-wrap"></div>
            <h3 class="ap-dialog-title" id="${modalId}-title"></h3>
            <div class="ap-dialog-message" id="${modalId}-msg"></div>
            <div class="ap-dialog-actions">
              <button type="button" class="btn btn-secondary" id="${modalId}-cancel" style="flex:1;"></button>
              <button type="button" class="btn" id="${modalId}-ok" style="flex:1;"></button>
            </div>
          </div>`;
        document.body.appendChild(overlay);
      }

      document.getElementById(`${modalId}-icon-wrap`).innerHTML = `<i class="${_esc(iconClass)}" style="color:${iconColor};"></i>`;
      document.getElementById(`${modalId}-title`).textContent = title;
      document.getElementById(`${modalId}-msg`).textContent = message;
      const cancelBtn = document.getElementById(`${modalId}-cancel`);
      const okBtn = document.getElementById(`${modalId}-ok`);
      cancelBtn.textContent = cancelLabel;
      okBtn.textContent = confirmLabel;
      okBtn.className = isDanger ? 'btn btn-danger' : 'btn btn-primary';

      let settled = false;
      const close = (result) => {
        if (settled) return;
        settled = true;
        overlay.style.display = 'none';
        document.removeEventListener('keydown', onKey);
        resolve(Boolean(result));
      };
      const onKey = (e) => {
        if (e.key === 'Escape') {
          e.preventDefault();
          close(false);
        } else if (e.key === 'Enter') {
          e.preventDefault();
          close(true);
        }
      };
      cancelBtn.onclick = () => close(false);
      okBtn.onclick = () => close(true);
      overlay.onclick = (e) => { if (e.target === overlay) close(false); };
      document.addEventListener('keydown', onKey);

      overlay.style.display = 'flex';
      setTimeout(() => okBtn.focus(), 40);
    });
  }

  // Re-render live when user changes Date/Time notation in Profile Hub
  if (!window._apDateTimeListenerBound) {
    window._apDateTimeListenerBound = true;
    window.addEventListener('hecos:datetime-changed', () => {
      if (_lastData) {
        renderTables(_lastData, _lastHandlers);
      }
    });
  }

  ns.render = {
    RETENTION_LABELS,
    populateConfig,
    readConfigFromForm,
    renderTables,
    toggleMonth,
    toggleDay,
    toggleAll,
    resetOverrides,
    countItemsToPrune,
    getCurrentRetention,
    setRetentionSelect,
    confirmModal,
  };
})();
