/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_journal.js
 * Live Proactive Event Journal grouped hierarchically by Month -> Day
 * (only latest month & latest day expanded by default), with Central Hub +/- accordions,
 * configurable retention (today_only | 1_month | 3_months | 5_months | forever),
 * refresh, and Hecos-modal clear actions.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    // Per-session user overrides: { 'YYYY-MM': true | false }, { 'YYYY-MM-DD': true | false }
    let _monthOpenOverrides = {};
    let _dayOpenOverrides = {};
    let _lastEntries = [];
    let _currentRetention = '3_months';

    const RETENTION_LABELS = {
        today_only: 'Today Only',
        '1_month': '1 Month',
        '3_months': '3 Months',
        '6_months': '6 Months',
        forever: 'Forever',
    };

    function pad2(n) {
        return n < 10 ? '0' + n : String(n);
    }

    function toLocalDateKey(d) {
        return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
    }

    function parseEntryDate(rawTs) {
        const str = String(rawTs || '').trim();
        if (!str) return { monthKey: 'unknown', dayKey: 'unknown', timeStr: '', dateObj: null };

        const dt = window.HecosDateTime;
        const parsed = dt ? dt.parseDate(str) : new Date(str);
        if (parsed && !Number.isNaN(parsed.getTime())) {
            const dKey = dt ? dt.toLocalDateKey(parsed) : toLocalDateKey(parsed);
            return {
                monthKey: dKey.slice(0, 7),
                dayKey: dKey,
                timeStr: dt
                    ? dt.formatTime(parsed, { includeSeconds: true })
                    : `${pad2(parsed.getHours())}:${pad2(parsed.getMinutes())}:${pad2(parsed.getSeconds())}`,
                dateObj: parsed,
            };
        }

        const m = str.match(/^(\d{4}-\d{2}-\d{2})(?:[T\s](\d{2}:\d{2}(?::\d{2})?))?/);
        if (m) {
            return { monthKey: m[1].slice(0, 7), dayKey: m[1], timeStr: m[2] || '', dateObj: null };
        }
        return { monthKey: 'unknown', dayKey: 'unknown', timeStr: str, dateObj: null };
    }

    function formatMonthLabel(monthKey, sampleDate) {
        if (!monthKey || monthKey === 'unknown') return 'Unknown Month';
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

    function formatDayLabel(dayKey, sampleDate) {
        if (!dayKey || dayKey === 'unknown') return 'Unknown Date';

        if (window.HecosDateTime) {
            return window.HecosDateTime.formatDayHeading(sampleDate || dayKey, {
                includeDateWithRelative: true,
                includeWeekday: true,
                includeYear: true,
            });
        }

        const now = new Date();
        const todayKey = toLocalDateKey(now);
        const yest = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
        const yesterdayKey = toLocalDateKey(yest);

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

    function groupEntriesByMonthAndDay(entries) {
        const byMonth = new Map();
        (entries || []).forEach((entry) => {
            const info = parseEntryDate(entry.created_at);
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
            mBucket.byDay.get(info.dayKey).items.push({ entry, timeStr: info.timeStr });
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

    function applyAccordionDOM(groupEl, toggleSelector, isOpen, unitLabel) {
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

    function updateJournalSummaryBadge(totalEntries, totalDays, totalMonths) {
        const badge = document.getElementById('cmp-journal-count-badge');
        const tabBadge = document.getElementById('cmp-tab-badge-journal');
        if (tabBadge) {
            tabBadge.textContent = String(totalEntries || 0);
            tabBadge.classList.toggle('is-zero', !totalEntries);
        }
        if (!badge) return;
        if (!totalEntries) {
            badge.textContent = '0 events';
            badge.classList.add('is-zero');
            return;
        }
        const evLabel = totalEntries === 1 ? '1 event' : `${totalEntries} events`;
        const dayLabel = totalDays === 1 ? '1 day' : `${totalDays} days`;
        const monthPart = totalMonths > 1 ? ` · ${totalMonths} months` : '';
        badge.textContent = `${evLabel} · ${dayLabel}${monthPart}`;
        badge.classList.remove('is-zero');
    }

    function renderJournalRow(e, timeStr) {
        const esc = NS.escHtml;
        const sev = e.severity || 'info';
        const statusColor = e.status === 'delivered'
            ? 'var(--green, #34d399)'
            : (e.status === 'suppressed' ? 'var(--yellow, #fbbf24)' : 'var(--accent, #6c8cff)');
        const foNote = e.failover_mode && e.failover_mode !== 'none' ? ` · Failover: ${esc(e.failover_mode)}` : '';
        const presetNote = e.preset_used ? ` · Preset: ${esc(e.preset_used)}` : '';
        const timeDisplay = timeStr || (e.created_at || '');
        return `
        <div class="cmp-journal-row">
            <div class="cmp-journal-head">
                <span>
                    <span class="cmp-sev-badge cmp-sev-${esc(sev)}">${esc(sev)}</span>
                    <strong style="margin-left:6px; color:var(--text);">${esc(e.event_type)}</strong>
                    <span style="color:${statusColor}; margin-left:6px; font-weight:600;">[${esc(e.status)}]</span>
                    ${presetNote}${foNote}
                </span>
                <span title="${esc(e.created_at || '')}">${esc(timeDisplay)}</span>
            </div>
            <div style="color:var(--text);">${esc(e.delivered_text || (e.reason ? 'Suppressed: ' + e.reason : '—'))}</div>
        </div>`;
    }

    NS.renderJournal = function (entries) {
        const list = document.getElementById('cmp-journal-list');
        if (!list) return;
        const esc = NS.escHtml;
        const arr = Array.isArray(entries) ? entries : [];
        _lastEntries = arr;

        if (!arr.length) {
            updateJournalSummaryBadge(0, 0, 0);
            list.innerHTML = '<div style="color:var(--muted); font-size:0.84rem; padding:8px;">No proactive events recorded yet for the active retention window.</div>';
            return;
        }

        const months = groupEntriesByMonthAndDay(arr);
        const totalDays = months.reduce((acc, m) => acc + m.days.length, 0);
        updateJournalSummaryBadge(arr.length, totalDays, months.length);

        list.innerHTML = months.map((mGrp, mIdx) => {
            const monthOpen = Object.prototype.hasOwnProperty.call(_monthOpenOverrides, mGrp.monthKey)
                ? Boolean(_monthOpenOverrides[mGrp.monthKey])
                : (mIdx === 0);
            const mLabel = formatMonthLabel(mGrp.monthKey, mGrp.sampleDate);
            const mCountTxt = `${mGrp.totalCount === 1 ? '1 event' : mGrp.totalCount + ' events'} · ${mGrp.days.length === 1 ? '1 day' : mGrp.days.length + ' days'}`;

            const daysHtml = mGrp.days.map((dGrp, dIdx) => {
                const dayOpen = Object.prototype.hasOwnProperty.call(_dayOpenOverrides, dGrp.dayKey)
                    ? Boolean(_dayOpenOverrides[dGrp.dayKey])
                    : (mIdx === 0 && dIdx === 0);
                const dLabel = formatDayLabel(dGrp.dayKey, dGrp.sampleDate);
                const dCountTxt = dGrp.items.length === 1 ? '1 event' : `${dGrp.items.length} events`;
                const rowsHtml = dGrp.items.map(({ entry, timeStr }) => renderJournalRow(entry, timeStr)).join('');

                return `
                <div class="cmp-cat-group cmp-journal-day-group ${dayOpen ? '' : 'is-collapsed'}" data-journal-day="${esc(dGrp.dayKey)}">
                    <div class="cmp-cat-header cmp-journal-day-head" onclick="window.companionToggleJournalDay('${esc(dGrp.dayKey)}')">
                        <button type="button" class="switcher-btn cmp-cat-toggle-btn cmp-journal-day-toggle"
                            aria-expanded="${dayOpen ? 'true' : 'false'}"
                            title="${dayOpen ? 'Collapse day (-)' : 'Expand day (+)'}"
                            onclick="event.stopPropagation(); window.companionToggleJournalDay('${esc(dGrp.dayKey)}')">
                            <i class="fas ${dayOpen ? 'fa-minus-circle' : 'fa-plus-circle'}"></i>
                        </button>
                        <span class="cmp-cat-label cmp-journal-day-label">
                            <i class="fas fa-calendar-day"></i> ${esc(dLabel)}
                        </span>
                        <span class="cmp-cat-badge">${esc(dCountTxt)}</span>
                        <div class="cat-line"></div>
                    </div>
                    <div class="cmp-cat-body cmp-journal-day-body">
                        ${rowsHtml}
                    </div>
                </div>`;
            }).join('');

            return `
            <div class="cmp-journal-month-group ${monthOpen ? '' : 'is-collapsed'}" data-journal-month="${esc(mGrp.monthKey)}">
                <div class="cmp-cat-header cmp-journal-month-head" onclick="window.companionToggleJournalMonth('${esc(mGrp.monthKey)}')">
                    <button type="button" class="switcher-btn cmp-cat-toggle-btn cmp-journal-month-toggle"
                        aria-expanded="${monthOpen ? 'true' : 'false'}"
                        title="${monthOpen ? 'Collapse month (-)' : 'Expand month (+)'}"
                        onclick="event.stopPropagation(); window.companionToggleJournalMonth('${esc(mGrp.monthKey)}')">
                        <i class="fas ${monthOpen ? 'fa-minus-circle' : 'fa-plus-circle'}"></i>
                    </button>
                    <span class="cmp-cat-label cmp-journal-month-label">
                        <i class="fas fa-calendar-alt" style="color:var(--accent);"></i> ${esc(mLabel)}
                    </span>
                    <span class="cmp-cat-badge">${esc(mCountTxt)}</span>
                    <div class="cat-line"></div>
                </div>
                <div class="cmp-journal-month-body">
                    ${daysHtml}
                </div>
            </div>`;
        }).join('');
    };

    window.companionToggleJournalMonth = function (monthKey) {
        const key = String(monthKey || '');
        if (!key) return;
        const escKey = (typeof CSS !== 'undefined' && typeof CSS.escape === 'function')
            ? CSS.escape(key)
            : key.replace(/["\\]/g, '\\$&');
        const groupEl = document.querySelector(`.cmp-journal-month-group[data-journal-month="${escKey}"]`);
        if (!groupEl) return;
        const nextOpen = groupEl.classList.contains('is-collapsed');
        _monthOpenOverrides[key] = nextOpen;
        applyAccordionDOM(groupEl, '.cmp-journal-month-toggle', nextOpen, 'month');
    };

    window.companionToggleJournalDay = function (dayKey) {
        const key = String(dayKey || '');
        if (!key) return;
        const escKey = (typeof CSS !== 'undefined' && typeof CSS.escape === 'function')
            ? CSS.escape(key)
            : key.replace(/["\\]/g, '\\$&');
        const groupEl = document.querySelector(`.cmp-journal-day-group[data-journal-day="${escKey}"]`);
        if (!groupEl) return;
        const nextOpen = groupEl.classList.contains('is-collapsed');
        _dayOpenOverrides[key] = nextOpen;
        applyAccordionDOM(groupEl, '.cmp-journal-day-toggle', nextOpen, 'day');
    };

    window.companionToggleAllJournalDays = function (expand) {
        const flag = Boolean(expand);
        document.querySelectorAll('.cmp-journal-month-group[data-journal-month]').forEach((el) => {
            const mk = el.getAttribute('data-journal-month');
            if (mk) _monthOpenOverrides[mk] = flag;
            applyAccordionDOM(el, '.cmp-journal-month-toggle', flag, 'month');
        });
        document.querySelectorAll('.cmp-journal-day-group[data-journal-day]').forEach((el) => {
            const dk = el.getAttribute('data-journal-day');
            if (dk) _dayOpenOverrides[dk] = flag;
            applyAccordionDOM(el, '.cmp-journal-day-toggle', flag, 'day');
        });
    };

    let _filterTimer = null;

    function _readJournalFilters() {
        const val = (id) => String((document.getElementById(id) || {}).value || '').trim();
        return {
            from: val('cmp-journal-from'),
            to: val('cmp-journal-to'),
            severity: val('cmp-journal-sev'),
            status: val('cmp-journal-status'),
            q: val('cmp-journal-q'),
        };
    }

    function _buildFilterQueryString(extra) {
        const f = _readJournalFilters();
        const params = new URLSearchParams();
        if (f.from) params.set('from', f.from);
        if (f.to) params.set('to', f.to);
        if (f.severity) params.set('severity', f.severity);
        if (f.status) params.set('status', f.status);
        if (f.q) params.set('q', f.q);
        if (extra) {
            Object.entries(extra).forEach(([k, v]) => {
                if (v !== undefined && v !== null && v !== '') params.set(k, String(v));
            });
        }
        return params.toString();
    }

    window.companionDebouncedFilterJournal = function () {
        if (_filterTimer) clearTimeout(_filterTimer);
        _filterTimer = setTimeout(() => {
            _filterTimer = null;
            window.companionRefreshJournal();
        }, 220);
    };

    window.companionResetJournalFilters = function () {
        ['cmp-journal-from', 'cmp-journal-to', 'cmp-journal-sev', 'cmp-journal-status', 'cmp-journal-q'].forEach((id) => {
            const el = document.getElementById(id);
            if (el) el.value = '';
        });
        window.companionRefreshJournal();
    };

    window.companionExportJournal = function (format) {
        const fmt = ['html', 'csv', 'json'].includes(String(format || '').toLowerCase())
            ? String(format).toLowerCase()
            : 'html';
        const qs = _buildFilterQueryString({ format: fmt });
        const url = `/api/ext/companion/journal/export?${qs}`;
        if (fmt === 'html') {
            window.open(url, '_blank', 'noopener,noreferrer');
        } else {
            const a = document.createElement('a');
            a.href = url;
            a.download = '';
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
        }
    };

    window.companionRefreshJournal = async function () {
        try {
            const f = _readJournalFilters();
            const hasFilter = Boolean(f.from || f.to || f.severity || f.status || f.q);
            const url = hasFilter
                ? `/api/ext/companion/journal/query?${_buildFilterQueryString({ limit: 2000 })}`
                : '/api/ext/companion/journal?limit=2000';
            const res = await fetch(url);
            const data = await res.json();
            if (res.ok && data.ok) {
                if (data.retention) {
                    _currentRetention = data.retention;
                    const sel = document.getElementById('cmp-journal-retention');
                    if (sel) sel.value = data.retention;
                }
                NS.renderJournal(data.entries || []);
            }
        } catch (_) {}
    };

    function _computeCutoffForRetention(mode) {
        if (mode === 'forever') return null;
        const now = new Date();
        if (mode === 'today_only') return toLocalDateKey(now);
        const days = mode === '1_month' ? 30 : (mode === '6_months' ? 180 : 90);
        const cutoffDt = new Date(now.getFullYear(), now.getMonth(), now.getDate() - days);
        return toLocalDateKey(cutoffDt);
    }

    window.companionSetJournalRetention = async function (nextRetention) {
        const mode = String(nextRetention || '3_months').trim().toLowerCase();
        const sel = document.getElementById('cmp-journal-retention');
        const cutoff = _computeCutoffForRetention(mode);
        const wouldPrune = cutoff
            ? (_lastEntries || []).filter((e) => {
                const dk = parseEntryDate(e.created_at).dayKey;
                return dk && dk !== 'unknown' && dk < cutoff;
            }).length
            : 0;

        if (wouldPrune > 0 && typeof NS.confirmModal === 'function') {
            const ok = await NS.confirmModal({
                title: 'Change Journal Retention',
                message: `Switching retention to "${RETENTION_LABELS[mode] || mode}" will prune ${wouldPrune} older event record(s). Continue?`,
                confirmLabel: 'Apply & Prune',
                danger: mode === 'today_only',
                iconClass: 'fas fa-calendar-times',
            });
            if (!ok) {
                if (sel) sel.value = _currentRetention;
                return;
            }
        }

        try {
            const res = await fetch('/api/ext/companion/journal/retention', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ retention: mode }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                _currentRetention = data.retention || mode;
                if (sel) sel.value = _currentRetention;
                NS.renderJournal(data.entries || []);
                const pruneNote = data.purged > 0 ? ` (${data.purged} older events pruned)` : '';
                NS.showStatus(`✓ Journal retention set to ${RETENTION_LABELS[_currentRetention] || _currentRetention}${pruneNote}.`, false);
            } else {
                if (sel) sel.value = _currentRetention;
                NS.showStatus('Retention error: ' + (data.error || 'Unknown error'), true);
            }
        } catch (err) {
            if (sel) sel.value = _currentRetention;
            NS.showStatus('Retention update failed: ' + err, true);
        }
    };

    window.companionClearJournal = async function () {
        if (typeof NS.confirmModal === 'function') {
            const ok = await NS.confirmModal({
                title: 'Clear Live Event Journal',
                message: 'Permanently delete all recorded proactive events from the journal?',
                confirmLabel: 'Clear Log',
                danger: true,
                iconClass: 'fas fa-trash-alt',
            });
            if (!ok) return;
        }
        try {
            const res = await fetch('/api/ext/companion/journal/clear', { method: 'POST' });
            if (res.ok) {
                _monthOpenOverrides = {};
                _dayOpenOverrides = {};
                _lastEntries = [];
                NS.renderJournal([]);
                NS.showStatus('✓ Event journal cleared.', false);
            }
        } catch (_) {}
    };

    // Re-render live when user changes Date/Time notation in Profile Hub
    window.addEventListener('hecos:datetime-changed', function () {
        if (_lastEntries.length) {
            NS.renderJournal(_lastEntries);
        }
    });
})();
