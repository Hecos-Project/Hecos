/**
 * HecosWheelPicker — Universal Hecos Date / Time / DateTime Picker
 * Zero-dependency tumbler component with keyboard navigation (← → ↑ ↓, Enter, Esc),
 * compact responsive sizing, parent-window breakout for widget iframes,
 * and automatic declarative binding via `data-hecos-picker="date|time|datetime"`.
 *
 * Declarative usage:
 *   <input type="text" readonly data-hecos-picker="date" data-hwp-clear="1" data-hwp-min-year="2020" placeholder="YYYY-MM-DD">
 *   <input type="text" readonly data-hecos-picker="time" value="09:00">
 *   <input type="text" readonly data-hecos-picker="datetime">
 *
 * Imperative usage:
 *   HecosWheelPicker.open({
 *     mode: 'date' | 'time' | 'datetime',
 *     initial: '2026-12-29' | '09:30' | '2026-12-29T09:30:00' | Date,
 *     minYear: 1920,
 *     maxYear: 2035,
 *     allowClear: true,
 *     onConfirm: (value, meta) => {},   // meta = { date, time, datetime }
 *     onClear: () => {},
 *     onCancel: () => {}
 *   });
 */
(function (global) {
  'use strict';

  const ITEM_H = 34; // px height of each wheel row (compact for widgets & modals)
  const MAX_COL_WIDTH_DATE = { year: 60, month: 56, day: 42, hour: 44, minute: 44 };

  function _pad(n) { return String(n).padStart(2, '0'); }

  function _parseInitial(raw, mode) {
    const now = new Date();
    if (!raw) return now;
    if (raw instanceof Date && !Number.isNaN(raw.getTime())) return raw;
    const s = String(raw).trim();
    if (!s) return now;

    // HH:MM or HH:MM:SS
    const tm = s.match(/^(\d{1,2}):(\d{2})(?::(\d{2}))?$/);
    if (tm && (mode === 'time' || mode === 'datetime')) {
      const d = new Date(now.getTime());
      d.setHours(Math.min(23, parseInt(tm[1], 10)), Math.min(59, parseInt(tm[2], 10)), 0, 0);
      return d;
    }

    // YYYY-MM-DD (avoid UTC shift)
    const dm = s.match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if (dm) {
      return new Date(parseInt(dm[1], 10), parseInt(dm[2], 10) - 1, parseInt(dm[3], 10), now.getHours(), now.getMinutes(), 0, 0);
    }

    const parsed = new Date(s);
    return Number.isNaN(parsed.getTime()) ? now : parsed;
  }

  function _daysInMonth(year, month) {
    return new Date(year, month, 0).getDate();
  }

  function _generateDays(year, month) {
    const days = _daysInMonth(year, month);
    return Array.from({ length: days }, (_, i) => ({ label: _pad(i + 1), value: _pad(i + 1) }));
  }

  function _buildColumn(id, items, selectedIndex) {
    const col = document.createElement('div');
    col.className = 'hwp-col';
    col.dataset.id = id;
    if (MAX_COL_WIDTH_DATE[id]) {
      col.style.setProperty('--hwp-col-w', MAX_COL_WIDTH_DATE[id] + 'px');
    }

    const track = document.createElement('div');
    track.className = 'hwp-track';

    items.forEach((item) => {
      const el = document.createElement('div');
      el.className = 'hwp-item';
      el.textContent = item.label;
      el.dataset.value = item.value;
      track.appendChild(el);
    });

    col.appendChild(track);

    const safeIdx = Math.max(0, Math.min(items.length - 1, selectedIndex));
    requestAnimationFrame(() => {
      track.scrollTop = safeIdx * ITEM_H;
      _markSelectedItem(track, safeIdx);
    });

    return { col, track };
  }

  function _markSelectedItem(track, activeIdx) {
    const items = track.querySelectorAll('.hwp-item');
    items.forEach((el, i) => el.classList.toggle('is-selected', i === activeIdx));
  }

  function _readSelectedIndex(track) {
    const items = track.querySelectorAll('.hwp-item');
    if (!items.length) return 0;
    const idx = Math.round(track.scrollTop / ITEM_H);
    return Math.max(0, Math.min(items.length - 1, idx));
  }

  function _readSelected(track) {
    const items = track.querySelectorAll('.hwp-item');
    if (!items.length) return null;
    const idx = _readSelectedIndex(track);
    return items[idx]?.dataset.value || null;
  }

  function _resolveHostWindow(opts) {
    if (opts && opts.insideFrame) return global;
    try {
      if (
        global.parent &&
        global.parent !== global &&
        global.parent.location.origin === global.location.origin &&
        global.parent.HecosWheelPicker &&
        typeof global.parent.HecosWheelPicker.open === 'function'
      ) {
        return global.parent;
      }
    } catch (_) { /* cross-origin iframe fallback */ }
    return global;
  }

  function open(opts = {}) {
    // Break out of small Control Room widget iframes (e.g. Reminder) into parent viewport
    const host = _resolveHostWindow(opts);
    if (host !== global) {
      return host.HecosWheelPicker.open(Object.assign({}, opts, { insideFrame: true }));
    }

    const mode = (opts.mode === 'date' || opts.mode === 'time' || opts.mode === 'datetime')
      ? opts.mode
      : 'datetime';
    const onConfirm = typeof opts.onConfirm === 'function' ? opts.onConfirm : () => {};
    const onCancel = typeof opts.onCancel === 'function' ? opts.onCancel : () => {};
    const onClear = typeof opts.onClear === 'function' ? opts.onClear : null;
    const allowClear = Boolean(opts.allowClear || onClear);

    const today = new Date();
    const curYear = today.getFullYear();
    const initDate = _parseInitial(opts.initial, mode);

    const minYearRaw = opts.minYear === 'current' ? curYear : parseInt(opts.minYear, 10);
    const maxYearRaw = opts.maxYear === 'current' ? curYear : parseInt(opts.maxYear, 10);
    const defaultMin = mode === 'date' ? curYear - 6 : curYear;
    const defaultMax = curYear + 5;
    let minYear = Number.isFinite(minYearRaw) ? minYearRaw : defaultMin;
    let maxYear = Number.isFinite(maxYearRaw) ? maxYearRaw : defaultMax;
    if (initDate.getFullYear() < minYear) minYear = initDate.getFullYear();
    if (initDate.getFullYear() > maxYear) maxYear = initDate.getFullYear();
    if (minYear > maxYear) maxYear = minYear;

    // Destroy any existing picker
    const existing = document.getElementById('hwp-overlay');
    if (existing) existing.remove();

    const titleMap = {
      time: { icon: 'fas fa-clock', text: opts.title || 'Select Time' },
      date: { icon: 'fas fa-calendar-days', text: opts.title || 'Select Date' },
      datetime: { icon: 'fas fa-calendar-days', text: opts.title || 'Select Date & Time' },
    };
    const tInfo = titleMap[mode];
    const quickLabel = mode === 'time' ? 'Now' : (mode === 'date' ? 'Today' : 'Now');

    const overlay = document.createElement('div');
    overlay.id = 'hwp-overlay';
    overlay.innerHTML = `
      <div id="hwp-modal" class="hwp-mode-${mode}" role="dialog" aria-modal="true" aria-label="${tInfo.text}">
        <div id="hwp-header">
          <span id="hwp-title"><i class="${tInfo.icon}"></i> ${tInfo.text}</span>
          <button type="button" id="hwp-close" aria-label="Close"><i class="fas fa-xmark"></i></button>
        </div>
        <div id="hwp-wheels-wrap">
          <div id="hwp-wheels"></div>
          <div id="hwp-highlight"></div>
        </div>
        <div id="hwp-hints">← → column · ↑ ↓ change · Enter confirm · Esc cancel</div>
        <div id="hwp-footer">
          <div class="hwp-footer-left">
            <button type="button" id="hwp-quick" class="hwp-btn-ghost">${quickLabel}</button>
            ${allowClear ? '<button type="button" id="hwp-clear" class="hwp-btn-ghost hwp-btn-danger">Clear</button>' : ''}
          </div>
          <div class="hwp-footer-right">
            <button type="button" id="hwp-cancel">Cancel</button>
            <button type="button" id="hwp-confirm"><i class="fas fa-check"></i> Confirm</button>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(overlay);

    const wheelsEl = overlay.querySelector('#hwp-wheels');
    const state = {
      year: initDate.getFullYear(),
      month: initDate.getMonth() + 1,
      day: initDate.getDate(),
      hour: initDate.getHours(),
      minute: initDate.getMinutes(),
    };

    const tracks = {};
    const colKeys = [];
    let activeColIdx = 0;

    function _setActiveCol(idx) {
      if (idx < 0) idx = 0;
      if (idx >= colKeys.length) idx = colKeys.length - 1;
      activeColIdx = idx;
      wheelsEl.querySelectorAll('.hwp-col').forEach((c) => c.classList.remove('hwp-col-active'));
      const activeDiv = wheelsEl.querySelector(`.hwp-col[data-id="${colKeys[activeColIdx]}"]`);
      if (activeDiv) activeDiv.classList.add('hwp-col-active');
    }

    function _syncDayColumn(targetYear, targetMonth, preferredDay) {
      const dayTrack = tracks.day;
      if (!dayTrack) return;
      const newDays = _generateDays(targetYear, targetMonth);
      const clampedDay = Math.max(1, Math.min(newDays.length, parseInt(preferredDay, 10) || 1));
      dayTrack.innerHTML = '';
      newDays.forEach((d) => {
        const el = document.createElement('div');
        el.className = 'hwp-item';
        el.textContent = d.label;
        el.dataset.value = d.value;
        dayTrack.appendChild(el);
      });
      state.day = clampedDay;
      dayTrack.scrollTop = (clampedDay - 1) * ITEM_H;
      _markSelectedItem(dayTrack, clampedDay - 1);
    }

    function _build() {
      wheelsEl.innerHTML = '';
      colKeys.length = 0;

      if (mode === 'date' || mode === 'datetime') {
        const years = [];
        for (let y = minYear; y <= maxYear; y++) {
          years.push({ label: String(y), value: String(y) });
        }
        const yIdx = Math.max(0, years.findIndex((y) => parseInt(y.value, 10) === state.year));
        const { col: yCol, track: yTrk } = _buildColumn('year', years, yIdx);
        wheelsEl.appendChild(yCol);
        tracks.year = yTrk;
        colKeys.push('year');

        const loc = opts.locale || document.documentElement.lang || 'en';
        let months = [];
        try {
          const fmt = new Intl.DateTimeFormat(loc, { month: 'short' });
          for (let i = 0; i < 12; i++) {
            const n = fmt.format(new Date(2000, i, 1)) || _pad(i + 1);
            months.push({ label: n.charAt(0).toUpperCase() + n.slice(1).replace(/\.$/, ''), value: _pad(i + 1) });
          }
        } catch (_) {
          months = Array.from({ length: 12 }, (_, i) => ({ label: _pad(i + 1), value: _pad(i + 1) }));
        }
        const { col: mCol, track: mTrk } = _buildColumn('month', months, state.month - 1);
        wheelsEl.appendChild(mCol);
        tracks.month = mTrk;
        colKeys.push('month');

        const days = _generateDays(state.year, state.month);
        const { col: dCol, track: dTrk } = _buildColumn('day', days, Math.min(days.length - 1, state.day - 1));
        wheelsEl.appendChild(dCol);
        tracks.day = dTrk;
        colKeys.push('day');
      }

      if (mode === 'datetime') {
        const sep = document.createElement('div');
        sep.className = 'hwp-sep';
        sep.textContent = '·';
        wheelsEl.appendChild(sep);
      }

      if (mode === 'time' || mode === 'datetime') {
        const hours = Array.from({ length: 24 }, (_, i) => ({ label: _pad(i), value: _pad(i) }));
        const { col: hCol, track: hTrk } = _buildColumn('hour', hours, state.hour);
        wheelsEl.appendChild(hCol);
        tracks.hour = hTrk;
        colKeys.push('hour');

        const colon = document.createElement('div');
        colon.className = 'hwp-sep';
        colon.textContent = ':';
        wheelsEl.appendChild(colon);

        const minutes = Array.from({ length: 60 }, (_, i) => ({ label: _pad(i), value: _pad(i) }));
        const { col: minCol, track: minTrk } = _buildColumn('minute', minutes, state.minute);
        wheelsEl.appendChild(minCol);
        tracks.minute = minTrk;
        colKeys.push('minute');
      }

      Object.entries(tracks).forEach(([key, trk]) => {
        let timer;
        let wasActive = false;
        trk.parentElement.addEventListener('mousedown', () => {
          const targetColIdx = colKeys.indexOf(key);
          wasActive = (activeColIdx === targetColIdx);
          _setActiveCol(targetColIdx);
        });

        trk.addEventListener('click', (e) => {
          const itemEl = e.target.closest('.hwp-item');
          if (!itemEl) return;
          const items = Array.from(trk.querySelectorAll('.hwp-item'));
          const idx = items.indexOf(itemEl);
          if (idx > -1) {
            if (!wasActive) {
              _setActiveCol(colKeys.indexOf(key));
            }
            trk.scrollTo({ top: idx * ITEM_H, behavior: 'smooth' });
          }
        });

        trk.addEventListener('scroll', () => {
          const curIdx = _readSelectedIndex(trk);
          _markSelectedItem(trk, curIdx);
          clearTimeout(timer);
          timer = setTimeout(() => {
            const val = _readSelected(trk);
            if (val !== null) state[key] = parseInt(val, 10);
            if ((key === 'month' || key === 'year') && tracks.day) {
              const curDay = _readSelected(tracks.day) || state.day;
              _syncDayColumn(state.year, state.month, curDay);
            }
          }, 90);
        });
      });
    }

    _build();
    _setActiveCol(0);

    function _stepActiveColumn(deltaSteps) {
      const key = colKeys[activeColIdx];
      const trk = tracks[key];
      if (!trk) return;
      const items = trk.querySelectorAll('.hwp-item');
      if (!items.length) return;
      const nextIdx = Math.max(0, Math.min(items.length - 1, _readSelectedIndex(trk) + deltaSteps));
      trk.scrollTop = nextIdx * ITEM_H;
      _markSelectedItem(trk, nextIdx);
      const val = items[nextIdx]?.dataset.value;
      if (val !== null) state[key] = parseInt(val, 10);
      if ((key === 'month' || key === 'year') && tracks.day) {
        const curDay = _readSelected(tracks.day) || state.day;
        _syncDayColumn(state.year, state.month, curDay);
      }
    }

    function _jumpToDate(d) {
      state.year = Math.max(minYear, Math.min(maxYear, d.getFullYear()));
      state.month = d.getMonth() + 1;
      state.day = d.getDate();
      state.hour = d.getHours();
      state.minute = d.getMinutes();
      if (tracks.year) {
        const yIdx = Math.max(0, state.year - minYear);
        tracks.year.scrollTop = yIdx * ITEM_H;
        _markSelectedItem(tracks.year, yIdx);
      }
      if (tracks.month) {
        tracks.month.scrollTop = (state.month - 1) * ITEM_H;
        _markSelectedItem(tracks.month, state.month - 1);
      }
      if (tracks.day) {
        _syncDayColumn(state.year, state.month, state.day);
      }
      if (tracks.hour) {
        tracks.hour.scrollTop = state.hour * ITEM_H;
        _markSelectedItem(tracks.hour, state.hour);
      }
      if (tracks.minute) {
        tracks.minute.scrollTop = state.minute * ITEM_H;
        _markSelectedItem(tracks.minute, state.minute);
      }
    }

    function _cleanup() {
      overlay.remove();
      document.removeEventListener('keydown', _handleKeydown, true);
    }

    function _handleKeydown(e) {
      if (e.key === 'ArrowLeft') {
        e.preventDefault(); e.stopPropagation();
        _setActiveCol(activeColIdx - 1);
      } else if (e.key === 'ArrowRight') {
        e.preventDefault(); e.stopPropagation();
        _setActiveCol(activeColIdx + 1);
      } else if (e.key === 'ArrowUp') {
        e.preventDefault(); e.stopPropagation();
        _stepActiveColumn(-1);
      } else if (e.key === 'ArrowDown') {
        e.preventDefault(); e.stopPropagation();
        _stepActiveColumn(1);
      } else if (e.key === 'PageUp') {
        e.preventDefault(); e.stopPropagation();
        _stepActiveColumn(-5);
      } else if (e.key === 'PageDown') {
        e.preventDefault(); e.stopPropagation();
        _stepActiveColumn(5);
      } else if (e.key === 'Enter') {
        e.preventDefault(); e.stopPropagation();
        overlay.querySelector('#hwp-confirm').click();
      } else if (e.key === 'Escape') {
        e.preventDefault(); e.stopPropagation();
        _cleanup();
        onCancel();
      }
    }
    document.addEventListener('keydown', _handleKeydown, true);

    overlay.querySelector('#hwp-confirm').addEventListener('click', () => {
      const vals = {};
      Object.entries(tracks).forEach(([key, trk]) => { vals[key] = _readSelected(trk); });
      const cur = new Date();
      const y = vals.year || String(cur.getFullYear());
      const m = vals.month || _pad(cur.getMonth() + 1);
      const d = vals.day || _pad(cur.getDate());
      const h = vals.hour || _pad(cur.getHours());
      const mn = vals.minute || _pad(cur.getMinutes());
      const dateStr = `${y}-${m}-${d}`;
      const timeStr = `${h}:${mn}`;
      const iso = `${dateStr}T${timeStr}:00`;
      const primary = mode === 'date' ? dateStr : iso;
      _cleanup();
      onConfirm(primary, { date: dateStr, time: timeStr, datetime: iso, mode });
    });

    const quickBtn = overlay.querySelector('#hwp-quick');
    if (quickBtn) quickBtn.addEventListener('click', () => _jumpToDate(new Date()));

    const clearBtn = overlay.querySelector('#hwp-clear');
    if (clearBtn) {
      clearBtn.addEventListener('click', () => {
        _cleanup();
        if (onClear) onClear();
        else onConfirm('', { date: '', time: '', datetime: '', mode, cleared: true });
      });
    }

    const _close = () => { _cleanup(); onCancel(); };
    overlay.querySelector('#hwp-cancel').addEventListener('click', _close);
    overlay.querySelector('#hwp-close').addEventListener('click', _close);
    overlay.addEventListener('click', (e) => { if (e.target === overlay) _close(); });
  }

  function _openForInput(input) {
    if (!input || input.disabled) return;
    const mode = (input.dataset.hecosPicker || 'datetime').toLowerCase();
    const allowClear = input.dataset.hwpClear === '1' || input.dataset.hwpClear === 'true';
    const minYear = input.dataset.hwpMinYear || undefined;
    const maxYear = input.dataset.hwpMaxYear || undefined;
    const title = input.dataset.hwpTitle || undefined;

    open({
      mode,
      title,
      initial: input.value || undefined,
      minYear,
      maxYear,
      allowClear,
      onConfirm: (val, meta) => {
        let next = val || '';
        if (mode === 'time') next = (meta && meta.time) || '';
        else if (mode === 'date') next = (meta && meta.date) || '';
        input.value = next;
        input.dispatchEvent(new Event('input', { bubbles: true }));
        input.dispatchEvent(new Event('change', { bubbles: true }));
      },
      onClear: () => {
        input.value = '';
        input.dispatchEvent(new Event('input', { bubbles: true }));
        input.dispatchEvent(new Event('change', { bubbles: true }));
      },
    });
  }

  function enhance(root) {
    const scope = root && root.querySelectorAll ? root : document;
    scope.querySelectorAll('input[data-hecos-picker]').forEach((el) => {
      if (el.getAttribute('type') !== 'text') el.setAttribute('type', 'text');
      if (!el.hasAttribute('readonly')) el.setAttribute('readonly', 'readonly');
    });
  }

  // Global delegated binding — works automatically on dynamic modals, lazy panels & future modules!
  if (!global.__hwpDelegatedBound) {
    global.__hwpDelegatedBound = true;
    document.addEventListener('click', (e) => {
      const inp = e.target && e.target.closest ? e.target.closest('input[data-hecos-picker]') : null;
      if (!inp) return;
      e.preventDefault();
      _openForInput(inp);
    });
    document.addEventListener('keydown', (e) => {
      const inp = e.target && e.target.closest ? e.target.closest('input[data-hecos-picker]') : null;
      if (!inp) return;
      if (e.key === 'Enter' || e.key === ' ' || e.key === 'ArrowDown') {
        e.preventDefault();
        _openForInput(inp);
      } else if ((e.key === 'Backspace' || e.key === 'Delete') && (inp.dataset.hwpClear === '1' || inp.dataset.hwpClear === 'true')) {
        e.preventDefault();
        inp.value = '';
        inp.dispatchEvent(new Event('change', { bubbles: true }));
      }
    });
  }

  global.HecosWheelPicker = { open, enhance, openForInput: _openForInput };
})(window);
