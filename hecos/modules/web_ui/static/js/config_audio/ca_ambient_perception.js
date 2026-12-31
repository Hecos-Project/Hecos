/**
 * Hecos WebUI - Shared Audio Perception Core UI Logic
 * Manages continuous listening mode, Wake Words ON/OFF, Echo Guard, Silero VAD status,
 * and the persistent Month -> Day Live Perception Journal (matching Proactive Event Journal).
 */
(function () {
    'use strict';

    const _esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    const _setVal = (id, v) => { const el = document.getElementById(id); if (el && v !== undefined && v !== null) el.value = String(v); };
    const _getVal = (id, fb) => { const el = document.getElementById(id); return el ? el.value : fb; };
    const _setChk = (id, v) => { const el = document.getElementById(id); if (el) el.checked = Boolean(v); };
    const _getChk = (id, fb) => { const el = document.getElementById(id); return el ? Boolean(el.checked) : Boolean(fb); };
    const _pad2 = (n) => (n < 10 ? '0' + n : String(n));
    const _toLocalDateKey = (d) => `${d.getFullYear()}-${_pad2(d.getMonth() + 1)}-${_pad2(d.getDate())}`;

    const RETENTION_LABELS = {
        today_only: 'Today Only',
        '1_day': '1 Day',
        '1_month': '1 Month',
        '3_months': '3 Months',
        '6_months': '6 Months',
        forever: 'Forever',
    };

    let _monthOpenOverrides = {};
    let _dayOpenOverrides = {};
    let _lastEntries = [];
    let _currentRetention = '1_day';
    let _lastRenderSig = '';
    let _pollTimer = null;
    let _inFlight = false;
    let _pendingWakeSound = 'ptt_beep';

    function _syncWakeSoundOptions(sounds, preferredValue) {
        const sel = document.getElementById('ap-wake-sound');
        if (!sel) return;
        const list = Array.isArray(sounds) ? sounds : [];
        const sig = list.join('|');
        const curVal = (preferredValue !== undefined && preferredValue !== null && preferredValue !== '')
            ? String(preferredValue)
            : (sel.value || _pendingWakeSound || 'ptt_beep');
        if (sel.dataset.soundsSig !== sig) {
            const opts = ['<option value="ptt_beep">PTT / Mic Beep (Ctrl+Shift)</option>'];
            list.forEach((name) => {
                opts.push(`<option value="${_esc(name)}">${_esc(name)}</option>`);
            });
            sel.innerHTML = opts.join('');
            sel.dataset.soundsSig = sig;
        }
        const exists = Array.from(sel.options).some((o) => o.value === curVal);
        sel.value = exists ? curVal : 'ptt_beep';
    }

    function apPreviewWakeSound() {
        const sel = document.getElementById('ap-wake-sound');
        const snd = (sel && sel.value) || 'ptt_beep';
        if (snd === 'ptt_beep') {
            if (typeof window._webptt_beep === 'function') {
                window._webptt_beep(880, 0.1);
            } else {
                try {
                    const Ctx = window.AudioContext || window.webkitAudioContext;
                    if (!Ctx) return;
                    const ctx = new Ctx();
                    const osc = ctx.createOscillator();
                    const gain = ctx.createGain();
                    osc.connect(gain);
                    gain.connect(ctx.destination);
                    osc.type = 'sine';
                    osc.frequency.setValueAtTime(880, ctx.currentTime);
                    gain.gain.setValueAtTime(0, ctx.currentTime);
                    gain.gain.linearRampToValueAtTime(0.08, ctx.currentTime + 0.01);
                    gain.gain.linearRampToValueAtTime(0, ctx.currentTime + 0.1);
                    osc.start();
                    osc.stop(ctx.currentTime + 0.12);
                } catch (_) {}
            }
            return;
        }
        try {
            const audio = new Audio(`/api/audio/sources/chime/${encodeURIComponent(snd)}`);
            audio.volume = 0.7;
            audio.play().catch(() => {});
        } catch (_) {}
    }

    function _parseEntryDate(rawTs) {
        const str = String(rawTs || '').trim();
        if (!str) return { monthKey: 'unknown', dayKey: 'unknown', timeStr: '', dateObj: null };
        const dt = window.HecosDateTime;
        const parsed = dt ? dt.parseDate(str) : new Date(str);
        if (parsed && !Number.isNaN(parsed.getTime())) {
            const dKey = dt ? dt.toLocalDateKey(parsed) : _toLocalDateKey(parsed);
            return {
                monthKey: dKey.slice(0, 7),
                dayKey: dKey,
                timeStr: dt
                    ? dt.formatTime(parsed, { includeSeconds: true })
                    : `${_pad2(parsed.getHours())}:${_pad2(parsed.getMinutes())}:${_pad2(parsed.getSeconds())}`,
                dateObj: parsed,
            };
        }
        const m = str.match(/^(\d{4}-\d{2}-\d{2})(?:[T\s](\d{2}:\d{2}(?::\d{2})?))?/);
        if (m) return { monthKey: m[1].slice(0, 7), dayKey: m[1], timeStr: m[2] || '', dateObj: null };
        return { monthKey: 'unknown', dayKey: 'unknown', timeStr: str, dateObj: null };
    }

    function _formatMonthLabel(monthKey, sampleDate) {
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

    function _formatDayLabel(dayKey, sampleDate) {
        if (!dayKey || dayKey === 'unknown') return 'Unknown Date';
        if (window.HecosDateTime && typeof window.HecosDateTime.formatDayHeading === 'function') {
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
                pretty = dObj.toLocaleDateString(fallbackLocale, { weekday: 'short', day: '2-digit', month: 'short', year: 'numeric' });
            } catch (_) {}
        }
        if (dayKey === todayKey) return `Today · ${pretty}`;
        if (dayKey === yesterdayKey) return `Yesterday · ${pretty}`;
        return pretty;
    }

    function _groupEntriesByMonthAndDay(entries) {
        const byMonth = new Map();
        (entries || []).forEach((entry) => {
            const info = _parseEntryDate(entry.created_at || entry.time_str);
            if (!byMonth.has(info.monthKey)) {
                byMonth.set(info.monthKey, { monthKey: info.monthKey, sampleDate: info.dateObj, byDay: new Map(), totalCount: 0 });
            }
            const mBucket = byMonth.get(info.monthKey);
            mBucket.totalCount += 1;
            if (!mBucket.byDay.has(info.dayKey)) {
                mBucket.byDay.set(info.dayKey, { dayKey: info.dayKey, sampleDate: info.dateObj, items: [] });
            }
            mBucket.byDay.get(info.dayKey).items.push({ entry, timeStr: info.timeStr || entry.time_str || '' });
        });
        const months = Array.from(byMonth.values()).map((mb) => {
            const days = Array.from(mb.byDay.values()).sort((a, b) => (a.dayKey === 'unknown' ? 1 : (b.dayKey === 'unknown' ? -1 : b.dayKey.localeCompare(a.dayKey))));
            return { monthKey: mb.monthKey, sampleDate: mb.sampleDate, totalCount: mb.totalCount, days };
        });
        months.sort((a, b) => (a.monthKey === 'unknown' ? 1 : (b.monthKey === 'unknown' ? -1 : b.monthKey.localeCompare(a.monthKey))));
        return months;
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

    function _updateSummaryBadge(totalEntries, totalDays, totalMonths) {
        const badge = document.getElementById('ap-journal-count-badge');
        const tabBadge = document.getElementById('stt-tab-badge-journal');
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
        const evLbl = totalEntries === 1 ? '1 event' : `${totalEntries} events`;
        const dayLbl = totalDays === 1 ? '1 day' : `${totalDays} days`;
        const monthPart = totalMonths > 1 ? ` · ${totalMonths} months` : '';
        badge.textContent = `${evLbl} · ${dayLbl}${monthPart}`;
        badge.classList.remove('is-zero');
    }

    function _renderJournalRow(r, timeStr) {
        const dec = String(r.decision || 'ignore');
        const vadTxt = (r.vad_prob !== null && r.vad_prob !== undefined) ? `vad:${Number(r.vad_prob).toFixed(2)}` : 'dsp';
        const txt = r.transcript ? `"${_esc(r.transcript)}"` : `(${_esc(r.acoustic_kind)})`;
        const pttBadge = r.is_ptt ? ' · <strong>PTT</strong>' : '';
        const srcBadge = (r.source_id && r.source_id !== 'local:default')
            ? ` · <span style="color:#38bdf8;">${_esc(r.source_label || r.source_id)}</span>`
            : '';
        return `<div class="ap-j-row">
            <div class="ap-j-row-head">
                <span>
                    <span class="ap-j-dec ap-j-dec-${_esc(dec)}">${_esc(dec)}</span>
                    <strong style="margin-left:6px; color:#a78bfa;">${_esc(r.acoustic_kind)}</strong>
                    <span style="margin-left:4px;">· ${vadTxt}${pttBadge}${srcBadge}</span>
                    ${r.reason ? `<span style="margin-left:6px; opacity:0.85;">· ${_esc(r.reason)}</span>` : ''}
                </span>
                <span title="${_esc(r.created_at || '')}">${_esc(timeStr)}</span>
            </div>
            <div style="color:var(--text); word-break:break-word;">${txt}</div>
        </div>`;
    }

    function _renderJournal(entries, force) {
        const listEl = document.getElementById('ap-log-list');
        if (!listEl) return;
        const arr = Array.isArray(entries) ? entries : [];
        const sig = `${arr.length}|${arr[0] ? (arr[0].event_id || arr[0].created_at || '') : ''}|${_currentRetention}`;
        if (!force && sig === _lastRenderSig) return;
        _lastRenderSig = sig;
        _lastEntries = arr;

        if (!arr.length) {
            _updateSummaryBadge(0, 0, 0);
            listEl.innerHTML = '<div style="color:var(--muted); font-size:0.82rem; padding:8px;">No ambient audio events recorded yet for the active retention window.</div>';
            return;
        }

        const months = _groupEntriesByMonthAndDay(arr);
        const totalDays = months.reduce((acc, m) => acc + m.days.length, 0);
        _updateSummaryBadge(arr.length, totalDays, months.length);

        listEl.innerHTML = months.map((mGrp, mIdx) => {
            const monthOpen = Object.prototype.hasOwnProperty.call(_monthOpenOverrides, mGrp.monthKey)
                ? Boolean(_monthOpenOverrides[mGrp.monthKey])
                : (mIdx === 0);
            const mLabel = _formatMonthLabel(mGrp.monthKey, mGrp.sampleDate);
            const mCountTxt = `${mGrp.totalCount === 1 ? '1 event' : mGrp.totalCount + ' events'} · ${mGrp.days.length === 1 ? '1 day' : mGrp.days.length + ' days'}`;

            const daysHtml = mGrp.days.map((dGrp, dIdx) => {
                const dayOpen = Object.prototype.hasOwnProperty.call(_dayOpenOverrides, dGrp.dayKey)
                    ? Boolean(_dayOpenOverrides[dGrp.dayKey])
                    : (mIdx === 0 && dIdx === 0);
                const dLabel = _formatDayLabel(dGrp.dayKey, dGrp.sampleDate);
                const dCountTxt = dGrp.items.length === 1 ? '1 event' : `${dGrp.items.length} events`;
                const rowsHtml = dGrp.items.map(({ entry, timeStr }) => _renderJournalRow(entry, timeStr)).join('');

                return `<div class="ap-j-day-group ${dayOpen ? '' : 'is-collapsed'}" data-ap-day="${_esc(dGrp.dayKey)}">
                    <div class="ap-j-head-bar" onclick="window.apToggleJournalDay('${_esc(dGrp.dayKey)}')">
                        <button type="button" class="ap-j-toggle-btn ap-j-day-toggle" aria-expanded="${dayOpen ? 'true' : 'false'}"
                            title="${dayOpen ? 'Collapse day (-)' : 'Expand day (+)'}"
                            onclick="event.stopPropagation(); window.apToggleJournalDay('${_esc(dGrp.dayKey)}')">
                            <i class="fas ${dayOpen ? 'fa-minus-circle' : 'fa-plus-circle'}"></i>
                        </button>
                        <span class="ap-j-day-label"><i class="fas fa-calendar-day"></i> ${_esc(dLabel)}</span>
                        <span class="ap-j-badge">${_esc(dCountTxt)}</span>
                        <div class="ap-j-line"></div>
                    </div>
                    <div class="ap-j-day-body">${rowsHtml}</div>
                </div>`;
            }).join('');

            return `<div class="ap-j-month-group ${monthOpen ? '' : 'is-collapsed'}" data-ap-month="${_esc(mGrp.monthKey)}">
                <div class="ap-j-head-bar" onclick="window.apToggleJournalMonth('${_esc(mGrp.monthKey)}')">
                    <button type="button" class="ap-j-toggle-btn ap-j-month-toggle" aria-expanded="${monthOpen ? 'true' : 'false'}"
                        title="${monthOpen ? 'Collapse month (-)' : 'Expand month (+)'}"
                        onclick="event.stopPropagation(); window.apToggleJournalMonth('${_esc(mGrp.monthKey)}')">
                        <i class="fas ${monthOpen ? 'fa-minus-circle' : 'fa-plus-circle'}"></i>
                    </button>
                    <span class="ap-j-month-label"><i class="fas fa-calendar-alt" style="color:var(--accent);"></i> ${_esc(mLabel)}</span>
                    <span class="ap-j-badge">${_esc(mCountTxt)}</span>
                    <div class="ap-j-line"></div>
                </div>
                <div class="ap-j-month-body">${daysHtml}</div>
            </div>`;
        }).join('');
    }

    function apToggleJournalMonth(monthKey) {
        const key = String(monthKey || '');
        if (!key) return;
        const escKey = (typeof CSS !== 'undefined' && CSS.escape) ? CSS.escape(key) : key.replace(/["\\]/g, '\\$&');
        const groupEl = document.querySelector(`.ap-j-month-group[data-ap-month="${escKey}"]`);
        if (!groupEl) return;
        const nextOpen = groupEl.classList.contains('is-collapsed');
        _monthOpenOverrides[key] = nextOpen;
        _applyAccordionDOM(groupEl, '.ap-j-month-toggle', nextOpen, 'month');
    }

    function apToggleJournalDay(dayKey) {
        const key = String(dayKey || '');
        if (!key) return;
        const escKey = (typeof CSS !== 'undefined' && CSS.escape) ? CSS.escape(key) : key.replace(/["\\]/g, '\\$&');
        const groupEl = document.querySelector(`.ap-j-day-group[data-ap-day="${escKey}"]`);
        if (!groupEl) return;
        const nextOpen = groupEl.classList.contains('is-collapsed');
        _dayOpenOverrides[key] = nextOpen;
        _applyAccordionDOM(groupEl, '.ap-j-day-toggle', nextOpen, 'day');
    }

    function apToggleAllJournalDays(expand) {
        const flag = Boolean(expand);
        document.querySelectorAll('.ap-j-month-group[data-ap-month]').forEach((el) => {
            const mk = el.getAttribute('data-ap-month');
            if (mk) _monthOpenOverrides[mk] = flag;
            _applyAccordionDOM(el, '.ap-j-month-toggle', flag, 'month');
        });
        document.querySelectorAll('.ap-j-day-group[data-ap-day]').forEach((el) => {
            const dk = el.getAttribute('data-ap-day');
            if (dk) _dayOpenOverrides[dk] = flag;
            _applyAccordionDOM(el, '.ap-j-day-toggle', flag, 'day');
        });
    }

    function _computeCutoffForRetention(mode) {
        if (mode === 'forever') return null;
        const now = new Date();
        if (mode === 'today_only') return _toLocalDateKey(now);
        const days = mode === '1_day' ? 1 : (mode === '1_month' ? 30 : (mode === '6_months' ? 180 : 90));
        return _toLocalDateKey(new Date(now.getFullYear(), now.getMonth(), now.getDate() - days));
    }

    async function apSetJournalRetention(nextRetention) {
        const mode = String(nextRetention || '1_day').trim().toLowerCase();
        const sel = document.getElementById('ap-journal-retention');
        const cutoff = _computeCutoffForRetention(mode);
        const wouldPrune = cutoff
            ? _lastEntries.filter((e) => {
                const dk = _parseEntryDate(e.created_at).dayKey;
                return dk && dk !== 'unknown' && dk < cutoff;
            }).length
            : 0;

        if (wouldPrune > 0 && !window.confirm(`Switching retention to "${RETENTION_LABELS[mode] || mode}" will prune ${wouldPrune} older audio event(s). Continue?`)) {
            if (sel) sel.value = _currentRetention;
            return;
        }
        try {
            const res = await fetch('/api/audio/perception/journal/retention', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ retention: mode }),
            });
            const data = await res.json();
            if (res.ok && data.ok) {
                _currentRetention = data.retention || mode;
                if (sel) sel.value = _currentRetention;
                _lastRenderSig = '';
                if (data.status) _renderStatus(data.status, true);
                if (typeof window.showToast === 'function') {
                    const pruneNote = data.purged > 0 ? ` (${data.purged} older pruned)` : '';
                    window.showToast(`Perception journal retention: ${RETENTION_LABELS[_currentRetention] || _currentRetention}${pruneNote}`, 3000, 'info');
                }
            } else if (sel) {
                sel.value = _currentRetention;
            }
        } catch (_) {
            if (sel) sel.value = _currentRetention;
        }
    }

    async function apClearJournal() {
        if (!window.confirm('Permanently delete all recorded audio perception logs from the journal?')) return;
        try {
            const res = await fetch('/api/audio/perception/journal/clear', { method: 'POST' });
            const data = await res.json();
            if (res.ok && data.ok) {
                _monthOpenOverrides = {};
                _dayOpenOverrides = {};
                _lastRenderSig = '';
                if (data.status) _renderStatus(data.status, true);
                if (typeof window.showToast === 'function') {
                    window.showToast('Audio perception journal cleared.', 2400, 'info');
                }
            }
        } catch (_) {}
    }

    function populateAmbientPerceptionUI(a) {
        const ap = (a && a.ambient_perception) || {};
        _setChk('ap-enabled', ap.enabled !== false);
        _setVal('ap-mode', ap.mode || 'ai_discretion');
        _setVal('ap-echo-mode', ap.echo_mode || 'smart_barge_in');
        _setChk('ap-share-vision', ap.share_with_vision !== false);
        _setChk('ap-debug-log', ap.debug_log_enabled !== false);
        _setVal('ap-vad-threshold', ap.silero_vad_threshold ?? 0.45);
        _setChk('ap-wake-enabled', ap.wake_words_enabled !== false);
        _setVal('ap-wake-words', ap.wake_words ?? '');
        _setChk('ap-wake-sound-enabled', ap.wake_word_sound_enabled !== false);
        _pendingWakeSound = String(ap.wake_word_sound || 'ptt_beep').trim() || 'ptt_beep';
        _syncWakeSoundOptions([], _pendingWakeSound);
        apSyncWakeState();
        _setVal('ap-alert-keywords', ap.alert_keywords ?? '');
        _setChk('ap-stt-corrections-enabled', ap.stt_corrections_enabled !== false);
        _setVal('ap-stt-corrections', ap.stt_corrections ?? '');
        _setVal('ap-cross-dedup-sec', ap.cross_source_dedup_sec ?? 2.5);
        _setVal('ap-context-win', ap.context_window_sec ?? 45);
        _setChk('ap-sound-event-enabled', Boolean(ap.sound_event_enabled));
        _setVal('ap-sound-rms', ap.sound_event_rms_threshold ?? 0.020);
        _setVal('ap-sound-cooldown', ap.sound_event_cooldown_sec ?? 10);
        _setVal('ap-sound-kinds', ap.sound_event_kinds ?? 'loud_impulse,soft_sigh,speech');
        _setVal('ap-clip-duration', ap.audio_clip_default_duration_sec ?? 15);
        _setVal('ap-clip-dir', ap.audio_clip_output_dir ?? '');
        _setVal('ap-merge-win', ap.merge_window_sec ?? 1.8);
        _setVal('ap-min-words', ap.min_words_smart ?? 3);
        _currentRetention = ap.journal_retention || '1_day';
        _setVal('ap-journal-retention', _currentRetention);
        _restoreMonitorHeight();
        refreshAudioPerceptionStatus(true);
    }

    function collectAmbientPerceptionPayload(fallbackCfg) {
        const f = (fallbackCfg && fallbackCfg.ambient_perception) || {};
        return {
            enabled: _getChk('ap-enabled', f.enabled !== false),
            mode: _getVal('ap-mode', f.mode || 'ai_discretion') || 'ai_discretion',
            echo_mode: _getVal('ap-echo-mode', f.echo_mode || 'smart_barge_in') || 'smart_barge_in',
            share_with_vision: _getChk('ap-share-vision', f.share_with_vision !== false),
            context_window_sec: Math.max(15, Math.min(180, parseInt(_getVal('ap-context-win', f.context_window_sec ?? 45), 10) || 45)),
            merge_window_sec: Math.max(0.5, Math.min(5.0, parseFloat(_getVal('ap-merge-win', f.merge_window_sec ?? 1.8)) || 1.8)),
            min_words_smart: Math.max(1, Math.min(10, parseInt(_getVal('ap-min-words', f.min_words_smart ?? 3), 10) || 3)),
            wake_words_enabled: _getChk('ap-wake-enabled', f.wake_words_enabled !== false),
            wake_words: String(_getVal('ap-wake-words', f.wake_words ?? '') || '').trim(),
            wake_word_sound_enabled: _getChk('ap-wake-sound-enabled', f.wake_word_sound_enabled !== false),
            wake_word_sound: String(_getVal('ap-wake-sound', f.wake_word_sound || 'ptt_beep') || 'ptt_beep').trim() || 'ptt_beep',
            alert_keywords: String(_getVal('ap-alert-keywords', f.alert_keywords ?? '') || '').trim(),
            stt_corrections_enabled: _getChk('ap-stt-corrections-enabled', f.stt_corrections_enabled !== false),
            stt_corrections: String(_getVal('ap-stt-corrections', f.stt_corrections ?? '') || '').trim(),
            cross_source_dedup_sec: Math.max(0, Math.min(10, parseFloat(_getVal('ap-cross-dedup-sec', f.cross_source_dedup_sec ?? 2.5)) || 0)),
            journal_retention: String(_getVal('ap-journal-retention', f.journal_retention || _currentRetention || '1_day') || '1_day'),
            silero_vad_enabled: f.silero_vad_enabled !== false,
            silero_vad_auto_download: f.silero_vad_auto_download !== false,
            silero_vad_threshold: Math.max(0.2, Math.min(0.85, parseFloat(_getVal('ap-vad-threshold', f.silero_vad_threshold ?? 0.45)) || 0.45)),
            filter_whisper_hallucinations: f.filter_whisper_hallucinations !== false,
            debug_log_enabled: _getChk('ap-debug-log', f.debug_log_enabled !== false),
            sound_event_enabled: _getChk('ap-sound-event-enabled', Boolean(f.sound_event_enabled)),
            sound_event_rms_threshold: Math.max(0.002, Math.min(0.500, parseFloat(_getVal('ap-sound-rms', f.sound_event_rms_threshold ?? 0.020)) || 0.020)),
            sound_event_cooldown_sec: Math.max(0.5, Math.min(300, parseFloat(_getVal('ap-sound-cooldown', f.sound_event_cooldown_sec ?? 10)) || 10)),
            sound_event_kinds: String(_getVal('ap-sound-kinds', f.sound_event_kinds ?? 'loud_impulse,soft_sigh,speech') ?? '').trim(),
            audio_clip_default_duration_sec: Math.max(2, Math.min(600, parseInt(_getVal('ap-clip-duration', f.audio_clip_default_duration_sec ?? 15), 10) || 15)),
            audio_clip_output_dir: String(_getVal('ap-clip-dir', f.audio_clip_output_dir ?? '') ?? '').trim(),
        };
    }

    function _renderStatus(data, forceJournal) {
        if (!data || !data.ok) return;
        const vad = data.vad || {};
        const pill = document.getElementById('ap-vad-pill');
        const info = document.getElementById('ap-vad-info');
        const dlBtn = document.getElementById('ap-vad-dl-btn');
        const statsEl = document.getElementById('ap-stats-pill');
        const wakeEffEl = document.getElementById('ap-wake-effective');
        const alertEffEl = document.getElementById('ap-alert-effective');
        const backendAlertEl = document.getElementById('ap-backend-alert');

        if (data.journal_retention) {
            _currentRetention = data.journal_retention;
            const retSel = document.getElementById('ap-journal-retention');
            if (retSel && document.activeElement !== retSel) retSel.value = _currentRetention;
        }
        if (backendAlertEl) {
            if (data.backend_error) {
                backendAlertEl.style.display = 'block';
                backendAlertEl.innerHTML = `<i class="fas fa-exclamation-triangle" style="margin-right:6px;"></i><strong>AI backend offline / unreachable:</strong> ${_esc(data.backend_error)} — start Ollama (or switch to <em>Smart Filter</em>).`;
            } else {
                backendAlertEl.style.display = 'none';
            }
        }
        if (wakeEffEl) {
            if (data.wake_words_enabled === false) {
                wakeEffEl.textContent = 'Active: disabled (wake words turned OFF)';
            } else if (Array.isArray(data.effective_wake_words)) {
                wakeEffEl.textContent = `Active: ${data.effective_wake_words.join(', ')}`;
            }
        }
        if (Array.isArray(data.available_alias_sounds)) {
            const sel = document.getElementById('ap-wake-sound');
            const pref = (sel && document.activeElement === sel)
                ? sel.value
                : (_pendingWakeSound || data.wake_word_sound || 'ptt_beep');
            _syncWakeSoundOptions(data.available_alias_sounds, pref);
            if (data.wake_word_sound) _pendingWakeSound = String(data.wake_word_sound);
        }
        if (alertEffEl && Array.isArray(data.effective_alert_keywords)) {
            alertEffEl.textContent = `Active (${String(data.system_lang || 'en').toUpperCase()}): ${data.effective_alert_keywords.join(', ')}`;
        }
        if (pill) {
            if (vad.downloading) {
                pill.className = 'badge-pill badge-accent';
                pill.textContent = `Silero VAD: Downloading ${vad.progress_pct || 0}%`;
            } else if (vad.ready && vad.onnxruntime_available) {
                pill.className = 'badge-pill badge-ok';
                pill.textContent = 'Silero VAD: Ready (ONNX CPU)';
            } else if (vad.fallback_active) {
                pill.className = 'badge-pill badge-warn';
                pill.textContent = `DSP Fallback (${vad.fallback_reason || 'missing'})`;
            } else {
                pill.className = 'badge-pill badge-neutral';
                pill.textContent = 'Silero VAD: Not Downloaded';
            }
        }
        if (info) {
            if (vad.error) {
                info.innerHTML = `<span style="color:#f87171;">Error: ${_esc(vad.error)}</span> — using CPU DSP fallback cleanly.`;
            } else if (vad.ready) {
                info.textContent = `Model ready (${vad.approx_mb} MB) · ${vad.loaded ? 'Loaded in CPU RAM' : 'Loads on first audio capture'}`;
            } else if (vad.downloading) {
                info.textContent = `Downloading Silero VAD ONNX (${vad.progress_pct || 0}%)...`;
            } else {
                info.textContent = `Missing (${vad.approx_mb} MB). Auto-downloads when continuous listening starts, or click Download VAD.`;
            }
        }
        if (dlBtn) {
            dlBtn.disabled = Boolean(vad.downloading || vad.ready);
            dlBtn.innerHTML = vad.ready
                ? '<i class="fas fa-check"></i> VAD Installed'
                : (vad.downloading ? '<i class="fas fa-spinner fa-spin"></i> Downloading...' : '<i class="fas fa-download"></i> Download VAD (2.2 MB)');
        }
        if (statsEl && data.stats) {
            const s = data.stats;
            statsEl.textContent = `${s.total || 0} heard · ${s.voice_alias || 0} alias · ${s.chat_reply || 0} chat · ${s.proactive_react || 0} react · ${s.context_only || 0} ctx · ${s.ignored || 0} ignored`;
        }
        if (Array.isArray(data.recent_events)) {
            _renderJournal(data.recent_events, Boolean(forceJournal));
        } else if (typeof data.journal_total === 'number') {
            const jTabBadge = document.getElementById('stt-tab-badge-journal');
            if (jTabBadge) {
                jTabBadge.textContent = String(data.journal_total);
                jTabBadge.classList.toggle('is-zero', data.journal_total === 0);
            }
        }
        if (typeof window.vaApplyStatus === 'function') window.vaApplyStatus(data);
    }

    function _isJournalTabVisible() {
        const jCard = document.getElementById('perception-journal-card');
        return Boolean(!document.hidden && jCard && jCard.offsetParent !== null);
    }

    async function refreshAudioPerceptionStatus(force) {
        if (_inFlight && !force) return;
        _inFlight = true;
        try {
            const needJournal = Boolean(force || _isJournalTabVisible());
            const url = needJournal
                ? '/api/audio/perception/status?include_journal=1&limit=300'
                : '/api/audio/perception/status?include_journal=0';
            const res = await fetch(url, { cache: 'no-store' });
            if (!res.ok) return;
            const data = await res.json();
            _renderStatus(data, Boolean(force));
        } catch (_) {}
        finally {
            _inFlight = false;
        }
    }

    function _isMonitorVisible() {
        if (document.hidden) return false;
        const jCard = document.getElementById('perception-journal-card');
        const pCard = document.getElementById('ambient-perception-card');
        return Boolean((jCard && jCard.offsetParent !== null) || (pCard && pCard.offsetParent !== null));
    }

    const STT_SUBTAB_KEY = 'hecos_voice_stt_subtab';
    const VALID_STT_SUBTABS = ['engine', 'sources', 'perception', 'aliases', 'journal'];

    function switchListeningSubTab(tab) {
        const target = VALID_STT_SUBTABS.includes(tab) ? tab : 'engine';
        VALID_STT_SUBTABS.forEach((t) => {
            const btn = document.getElementById(`stt-tab-btn-${t}`);
            const pane = document.getElementById(`stt-tab-pane-${t}`);
            const active = (t === target);
            if (btn) {
                btn.classList.toggle('is-active', active);
                btn.setAttribute('aria-selected', active ? 'true' : 'false');
            }
            if (pane) pane.classList.toggle('is-active', active);
        });
        try { localStorage.setItem(STT_SUBTAB_KEY, target); } catch (_) {}
        if (target === 'journal' || target === 'perception' || target === 'aliases') refreshAudioPerceptionStatus(target === 'journal');
        if (target === 'sources' && typeof window.asRefreshSources === 'function') window.asRefreshSources();
    }

    function _restoreListeningSubTab() {
        let saved = 'engine';
        try {
            const raw = localStorage.getItem(STT_SUBTAB_KEY);
            if (VALID_STT_SUBTABS.includes(raw)) saved = raw;
        } catch (_) {}
        switchListeningSubTab(saved);
    }

    function _startAutoPoll() {
        if (_pollTimer) return;
        _pollTimer = setInterval(() => {
            if (_isMonitorVisible()) refreshAudioPerceptionStatus(false);
        }, 3000);
    }

    function _stopAutoPoll() {
        if (_pollTimer) { clearInterval(_pollTimer); _pollTimer = null; }
    }

    async function apDownloadVad() {
        try {
            const res = await fetch('/api/audio/perception/vad-download', { method: 'POST' });
            const data = await res.json();
            if (typeof window.showToast === 'function') {
                window.showToast(data.already_ready ? 'Silero VAD ONNX is already installed.' : 'Downloading Silero VAD ONNX (~2.2 MB)...', 3200, 'info');
            }
            refreshAudioPerceptionStatus(true);
            _startAutoPoll();
        } catch (_) {}
    }

    async function apClearContext() {
        try {
            const res = await fetch('/api/audio/perception/clear', { method: 'POST' });
            const data = await res.json();
            if (data && data.status) _renderStatus(data.status, false);
            if (typeof window.showToast === 'function') {
                window.showToast('Ambient audio RAM buffer cleared.', 2200, 'info');
            }
        } catch (_) {}
    }

    const HEIGHT_KEY = 'hecos_ap_log_height_px';

    function _restoreMonitorHeight() {
        const listEl = document.getElementById('ap-log-list');
        if (!listEl) return;
        try {
            const saved = parseInt(localStorage.getItem(HEIGHT_KEY) || '0', 10);
            if (saved >= 110 && saved <= 760) listEl.style.height = saved + 'px';
        } catch (_) {}
        if (!listEl._resizeBound && typeof ResizeObserver !== 'undefined') {
            listEl._resizeBound = true;
            new ResizeObserver(() => {
                const h = Math.round(listEl.getBoundingClientRect().height);
                if (h >= 110 && h <= 760) {
                    try { localStorage.setItem(HEIGHT_KEY, String(h)); } catch (_) {}
                }
            }).observe(listEl);
        }
    }

    function apSyncWakeState() {
        const en = _getChk('ap-wake-enabled', true);
        const inp = document.getElementById('ap-wake-words');
        const eff = document.getElementById('ap-wake-effective');
        const sndChk = document.getElementById('ap-wake-sound-enabled');
        const sndSel = document.getElementById('ap-wake-sound');
        const sndBtn = document.getElementById('ap-wake-sound-preview');
        const sndOn = en && _getChk('ap-wake-sound-enabled', true);
        if (inp) {
            inp.disabled = !en;
            inp.style.opacity = en ? '1' : '0.45';
        }
        if (sndChk) {
            sndChk.disabled = !en;
            if (sndChk.parentElement) sndChk.parentElement.style.opacity = en ? '1' : '0.45';
        }
        if (sndSel) {
            sndSel.disabled = !sndOn;
            sndSel.style.opacity = sndOn ? '1' : '0.45';
        }
        if (sndBtn) {
            sndBtn.disabled = !en;
            sndBtn.style.opacity = en ? '1' : '0.45';
        }
        if (eff && !en) eff.textContent = 'Active: disabled (wake words turned OFF)';
    }

    document.addEventListener('visibilitychange', () => {
        if (!document.hidden && _isMonitorVisible()) refreshAudioPerceptionStatus(false);
    });
    window.addEventListener('hecos:datetime-changed', () => {
        if (_lastEntries.length) _renderJournal(_lastEntries, true);
    });
    window.addEventListener('pagehide', _stopAutoPoll);
    window.addEventListener('beforeunload', _stopAutoPoll);
    _restoreMonitorHeight();
    _restoreListeningSubTab();
    _startAutoPoll();

    window.switchListeningSubTab = switchListeningSubTab;
    window.populateAmbientPerceptionUI = populateAmbientPerceptionUI;
    window.collectAmbientPerceptionPayload = collectAmbientPerceptionPayload;
    window.refreshAudioPerceptionStatus = refreshAudioPerceptionStatus;
    window.apDownloadVad = apDownloadVad;
    window.apClearContext = apClearContext;
    window.apClearJournal = apClearJournal;
    window.apSetJournalRetention = apSetJournalRetention;
    window.apToggleJournalMonth = apToggleJournalMonth;
    window.apToggleJournalDay = apToggleJournalDay;
    window.apToggleAllJournalDays = apToggleAllJournalDays;
    window.apSyncWakeState = apSyncWakeState;
    window.apPreviewWakeSound = apPreviewWakeSound;
})();
