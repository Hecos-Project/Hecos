/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_journal.js
 * Live Proactive Event Journal grouped by day (only latest day expanded by default),
 * with Central Hub +/- accordions, refresh, and clear actions.
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    // Per-session user overrides: { 'YYYY-MM-DD': true | false }
    let _dayOpenOverrides = {};
    let _lastEntries = [];

    function pad2(n) {
        return n < 10 ? '0' + n : String(n);
    }

    function toLocalDateKey(d) {
        return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
    }

    function parseEntryDate(rawTs) {
        const str = String(rawTs || '').trim();
        if (!str) return { dayKey: 'unknown', timeStr: '', dateObj: null };

        const dt = window.HecosDateTime;
        const parsed = dt ? dt.parseDate(str) : new Date(str);
        if (parsed && !Number.isNaN(parsed.getTime())) {
            return {
                dayKey: dt ? dt.toLocalDateKey(parsed) : toLocalDateKey(parsed),
                timeStr: dt
                    ? dt.formatTime(parsed, { includeSeconds: true })
                    : `${pad2(parsed.getHours())}:${pad2(parsed.getMinutes())}:${pad2(parsed.getSeconds())}`,
                dateObj: parsed,
            };
        }

        const m = str.match(/^(\d{4}-\d{2}-\d{2})(?:[T\s](\d{2}:\d{2}(?::\d{2})?))?/);
        if (m) {
            return { dayKey: m[1], timeStr: m[2] || '', dateObj: null };
        }
        return { dayKey: 'unknown', timeStr: str, dateObj: null };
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

    function groupEntriesByDay(entries) {
        const byDay = new Map();
        (entries || []).forEach((entry) => {
            const info = parseEntryDate(entry.created_at);
            if (!byDay.has(info.dayKey)) {
                byDay.set(info.dayKey, {
                    dayKey: info.dayKey,
                    sampleDate: info.dateObj,
                    items: [],
                });
            }
            byDay.get(info.dayKey).items.push({ entry, timeStr: info.timeStr });
        });

        const groups = Array.from(byDay.values());
        groups.sort((a, b) => {
            if (a.dayKey === 'unknown') return 1;
            if (b.dayKey === 'unknown') return -1;
            return b.dayKey.localeCompare(a.dayKey);
        });
        return groups;
    }

    function applyDayGroupDOM(groupEl, isOpen) {
        if (!groupEl) return;
        groupEl.classList.toggle('is-collapsed', !isOpen);
        const btn = groupEl.querySelector('.cmp-journal-day-toggle');
        if (btn) {
            btn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
            btn.title = isOpen ? 'Collapse day (-)' : 'Expand day (+)';
            const icon = btn.querySelector('i');
            if (icon) icon.className = isOpen ? 'fas fa-minus-circle' : 'fas fa-plus-circle';
        }
    }

    function updateJournalSummaryBadge(totalEntries, totalDays) {
        const badge = document.getElementById('cmp-journal-count-badge');
        if (!badge) return;
        if (!totalEntries) {
            badge.textContent = '0 events';
            badge.classList.add('is-zero');
            return;
        }
        const evLabel = totalEntries === 1 ? '1 event' : `${totalEntries} events`;
        const dayLabel = totalDays === 1 ? '1 day' : `${totalDays} days`;
        badge.textContent = `${evLabel} · ${dayLabel}`;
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
            updateJournalSummaryBadge(0, 0);
            list.innerHTML = '<div style="color:var(--muted); font-size:0.84rem; padding:8px;">No proactive events recorded yet.</div>';
            return;
        }

        const groups = groupEntriesByDay(arr);
        updateJournalSummaryBadge(arr.length, groups.length);

        list.innerHTML = groups.map((grp, idx) => {
            // Default: ONLY the latest day (idx === 0) is open; older days start collapsed
            const isOpen = Object.prototype.hasOwnProperty.call(_dayOpenOverrides, grp.dayKey)
                ? Boolean(_dayOpenOverrides[grp.dayKey])
                : (idx === 0);
            const label = formatDayLabel(grp.dayKey, grp.sampleDate);
            const countText = grp.items.length === 1 ? '1 event' : `${grp.items.length} events`;
            const rowsHtml = grp.items.map(({ entry, timeStr }) => renderJournalRow(entry, timeStr)).join('');

            return `
            <div class="cmp-cat-group cmp-journal-day-group ${isOpen ? '' : 'is-collapsed'}" data-journal-day="${esc(grp.dayKey)}">
                <div class="cmp-cat-header cmp-journal-day-head" onclick="window.companionToggleJournalDay('${esc(grp.dayKey)}')">
                    <button type="button" class="switcher-btn cmp-cat-toggle-btn cmp-journal-day-toggle"
                        aria-expanded="${isOpen ? 'true' : 'false'}"
                        title="${isOpen ? 'Collapse day (-)' : 'Expand day (+)'}"
                        onclick="event.stopPropagation(); window.companionToggleJournalDay('${esc(grp.dayKey)}')">
                        <i class="fas ${isOpen ? 'fa-minus-circle' : 'fa-plus-circle'}"></i>
                    </button>
                    <span class="cmp-cat-label cmp-journal-day-label">
                        <i class="fas fa-calendar-day"></i> ${esc(label)}
                    </span>
                    <span class="cmp-cat-badge">${esc(countText)}</span>
                    <div class="cat-line"></div>
                </div>
                <div class="cmp-cat-body cmp-journal-day-body">
                    ${rowsHtml}
                </div>
            </div>`;
        }).join('');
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
        applyDayGroupDOM(groupEl, nextOpen);
    };

    window.companionToggleAllJournalDays = function (expand) {
        const groups = document.querySelectorAll('.cmp-journal-day-group[data-journal-day]');
        const flag = Boolean(expand);
        groups.forEach((el) => {
            const dk = el.getAttribute('data-journal-day');
            if (dk) _dayOpenOverrides[dk] = flag;
            applyDayGroupDOM(el, flag);
        });
    };

    window.companionRefreshJournal = async function () {
        try {
            const res = await fetch('/api/ext/companion/journal?limit=120');
            const data = await res.json();
            if (res.ok && data.ok) {
                NS.renderJournal(data.entries || []);
            }
        } catch (_) {}
    };

    window.companionClearJournal = async function () {
        try {
            const res = await fetch('/api/ext/companion/journal/clear', { method: 'POST' });
            if (res.ok) {
                _dayOpenOverrides = {};
                _lastEntries = [];
                NS.renderJournal([]);
                NS.showStatus('✓ Event journal cleared.', false);
            }
        } catch (_) {}
    };

    // Re-render live when user changes Date/Time notation in Profile Hub
    window.addEventListener('hecos:datetime-changed', function () {
        if (_lastEntries && _lastEntries.length) {
            NS.renderJournal(_lastEntries);
        }
    });
})();
