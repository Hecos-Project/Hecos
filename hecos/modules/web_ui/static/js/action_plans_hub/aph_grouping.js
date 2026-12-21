/**
 * MODULE: action_plans_hub/aph_grouping.js
 * PURPOSE: Month -> Day calendar grouping, accordion toggles, labels, and retention cutoffs.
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

  let ns._lastRenderData = null;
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
    if (!cutoff || !ns._lastRenderData) return 0;
    const list = scope === 'plans'
      ? (ns._lastRenderData.plans || [])
      : (scope === 'agent' ? (ns._lastRenderData.agent_checkpoints || []) : (ns._lastRenderData.flow_checkpoints || []));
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

  ns._grouping = {
    RETENTION_LABELS, VALID_RETENTION_SET, _openOverrides, _currentRetentions,
    _tr, _esc, _groupByMonthAndDay, _updateSummaryBadge, _applyAccordionDOM, _badge,
    toggleMonth, toggleDay, toggleAll, resetOverrides,
    countItemsToPrune, getCurrentRetention, setRetentionSelect,
  };
})();
