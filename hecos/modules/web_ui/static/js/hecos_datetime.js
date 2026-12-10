/* hecos/modules/web_ui/static/js/hecos_datetime.js
 * Centralized Date & Time Formatting Engine for Hecos WebUI (Chat + Central Hub).
 *
 * Respects:
 *   1. User profile `preferred_language` (or <html lang="...">, never raw browser OS locale when Hecos lang is set)
 *   2. User profile `date_format`: 'auto' | 'dmy' | 'mdy' | 'ymd'
 *   3. User profile `time_format`: 'auto' | '24h' | '12h'
 *
 * Syncs across tabs via localStorage + BroadcastChannel('hecos_datetime_sync')
 * and fires `window` CustomEvent('hecos:datetime-changed') whenever preferences update.
 */
(function () {
    'use strict';
    if (window.HecosDateTime) return;

    const STORAGE_KEY = 'hecos_user_datetime_prefs_v1';
    const CHANNEL_NAME = 'hecos_datetime_sync';
    const VALID_DATE = new Set(['auto', 'dmy', 'mdy', 'ymd']);
    const VALID_TIME = new Set(['auto', '24h', '12h']);

    const LANG_LOCALE_MAP = {
        en: 'en-US',
        it: 'it-IT',
        es: 'es-ES',
        de: 'de-DE',
        fr: 'fr-FR',
        pt: 'pt-PT',
    };

    const RELATIVE_LABELS = {
        en: { today: 'Today', yesterday: 'Yesterday' },
        it: { today: 'Oggi', yesterday: 'Ieri' },
        es: { today: 'Hoy', yesterday: 'Ayer' },
        de: { today: 'Heute', yesterday: 'Gestern' },
        fr: { today: "Aujourd'hui", yesterday: 'Hier' },
        pt: { today: 'Hoje', yesterday: 'Ontem' },
    };

    function _pad2(n) {
        return n < 10 ? '0' + n : String(n);
    }

    function _normalizeLang(raw) {
        const s = String(raw || '').trim().toLowerCase().slice(0, 2);
        return LANG_LOCALE_MAP[s] ? s : 'en';
    }

    function _detectDocLang() {
        try {
            const docLang = document.documentElement && document.documentElement.lang;
            if (docLang) return _normalizeLang(docLang);
        } catch (_) {}
        return 'en';
    }

    function _normalizeDateFmt(val) {
        const v = String(val || 'auto').trim().toLowerCase();
        return VALID_DATE.has(v) ? v : 'auto';
    }

    function _normalizeTimeFmt(val) {
        const v = String(val || 'auto').trim().toLowerCase();
        return VALID_TIME.has(v) ? v : 'auto';
    }

    function _loadCachedPrefs() {
        const base = {
            language: _detectDocLang(),
            date_format: 'auto',
            time_format: 'auto',
        };
        try {
            const raw = localStorage.getItem(STORAGE_KEY);
            if (raw) {
                const parsed = JSON.parse(raw);
                if (parsed && typeof parsed === 'object') {
                    // Always prefer <html lang> if server rendered a different active language
                    base.date_format = _normalizeDateFmt(parsed.date_format);
                    base.time_format = _normalizeTimeFmt(parsed.time_format);
                    if (!document.documentElement.lang && parsed.language) {
                        base.language = _normalizeLang(parsed.language);
                    }
                }
            }
        } catch (_) {}
        return base;
    }

    let _prefs = _loadCachedPrefs();
    let _bc = null;

    function _saveCachedPrefs() {
        try {
            localStorage.setItem(STORAGE_KEY, JSON.stringify(_prefs));
        } catch (_) {}
    }

    function _emitChanged(broadcast) {
        const snapshot = getPrefs();
        try {
            window.dispatchEvent(new CustomEvent('hecos:datetime-changed', { detail: snapshot }));
        } catch (_) {}
        if (broadcast) {
            try {
                if (_bc) _bc.postMessage({ type: 'prefs_updated', prefs: snapshot });
            } catch (_) {}
        }
    }

    function _effectiveDateOrder(prefs) {
        if (prefs.date_format && prefs.date_format !== 'auto') return prefs.date_format;
        // 'auto' follows Hecos active language: EN -> US (mdy), European languages -> dmy
        return prefs.language === 'en' ? 'mdy' : 'dmy';
    }

    function _effectiveHour12(prefs) {
        if (prefs.time_format === '12h') return true;
        if (prefs.time_format === '24h') return false;
        // 'auto': 12-hour only for EN when date order is US/auto; 24-hour otherwise
        return prefs.language === 'en' && _effectiveDateOrder(prefs) === 'mdy';
    }

    function _resolveDisplayLocale(prefs) {
        if (prefs.language === 'en') {
            return _effectiveDateOrder(prefs) === 'dmy' ? 'en-GB' : 'en-US';
        }
        return LANG_LOCALE_MAP[prefs.language] || 'en-US';
    }

    function parseDate(input) {
        if (input instanceof Date) {
            return Number.isNaN(input.getTime()) ? null : input;
        }
        if (typeof input === 'number' && Number.isFinite(input)) {
            const d = new Date(input);
            return Number.isNaN(d.getTime()) ? null : d;
        }
        const str = String(input || '').trim();
        if (!str) return null;

        // Date-only 'YYYY-MM-DD' -> parse as local calendar date (avoid UTC midnight day-shift)
        const dateOnly = str.match(/^(\d{4})-(\d{2})-(\d{2})$/);
        if (dateOnly) {
            return new Date(Number(dateOnly[1]), Number(dateOnly[2]) - 1, Number(dateOnly[3]));
        }

        // SQLite 'YYYY-MM-DD HH:MM:SS' -> normalize space to 'T' for consistent local parsing
        const normalized = /^\d{4}-\d{2}-\d{2}\s\d{2}:\d{2}/.test(str) ? str.replace(' ', 'T') : str;
        const d = new Date(normalized);
        return Number.isNaN(d.getTime()) ? null : d;
    }

    function toLocalDateKey(input) {
        const d = parseDate(input);
        if (!d) return '';
        return `${d.getFullYear()}-${_pad2(d.getMonth() + 1)}-${_pad2(d.getDate())}`;
    }

    function getPrefs() {
        return {
            language: _prefs.language,
            date_format: _prefs.date_format,
            time_format: _prefs.time_format,
            locale: _resolveDisplayLocale(_prefs),
            date_order: _effectiveDateOrder(_prefs),
            hour12: _effectiveHour12(_prefs),
        };
    }

    function setPrefs(patch, opts) {
        if (!patch || typeof patch !== 'object') return getPrefs();
        const next = Object.assign({}, _prefs);
        if (patch.language || patch.preferred_language) {
            next.language = _normalizeLang(patch.language || patch.preferred_language);
        }
        if ('date_format' in patch) next.date_format = _normalizeDateFmt(patch.date_format);
        if ('time_format' in patch) next.time_format = _normalizeTimeFmt(patch.time_format);

        const changed = (
            next.language !== _prefs.language ||
            next.date_format !== _prefs.date_format ||
            next.time_format !== _prefs.time_format
        );
        _prefs = next;
        _saveCachedPrefs();
        if (changed || (opts && opts.forceEmit)) {
            _emitChanged(!(opts && opts.silentBroadcast));
        }
        return getPrefs();
    }

    function formatDate(input, opts) {
        const d = parseDate(input);
        if (!d) return String(input || '');

        const o = opts || {};
        const p = o._prefsOverride || _prefs;
        const order = _effectiveDateOrder(p);
        const locale = _resolveDisplayLocale(p);
        const style = o.style || 'short'; // 'short' | 'numeric'
        const includeWeekday = o.includeWeekday !== false;
        const includeYear = o.includeYear !== false;

        const yyyy = String(d.getFullYear());
        const mm = _pad2(d.getMonth() + 1);
        const dd = _pad2(d.getDate());

        if (style === 'numeric') {
            if (order === 'ymd') return includeYear ? `${yyyy}-${mm}-${dd}` : `${mm}-${dd}`;
            if (order === 'mdy') return includeYear ? `${mm}/${dd}/${yyyy}` : `${mm}/${dd}`;
            return includeYear ? `${dd}/${mm}/${yyyy}` : `${dd}/${mm}`;
        }

        if (order === 'ymd') {
            const iso = includeYear ? `${yyyy}-${mm}-${dd}` : `${mm}-${dd}`;
            if (!includeWeekday) return iso;
            try {
                const wd = new Intl.DateTimeFormat(locale, { weekday: 'short' }).format(d);
                return `${iso} (${wd})`;
            } catch (_) {
                return iso;
            }
        }

        try {
            const weekdayStr = includeWeekday
                ? new Intl.DateTimeFormat(locale, { weekday: 'short' }).format(d)
                : '';
            const monthStr = new Intl.DateTimeFormat(locale, { month: 'short' }).format(d);
            const dayNum = String(d.getDate());

            let core;
            if (order === 'mdy') {
                core = includeYear ? `${monthStr} ${dayNum}, ${yyyy}` : `${monthStr} ${dayNum}`;
            } else {
                core = includeYear ? `${dayNum} ${monthStr} ${yyyy}` : `${dayNum} ${monthStr}`;
            }
            return weekdayStr ? `${weekdayStr}, ${core}` : core;
        } catch (_) {
            return `${yyyy}-${mm}-${dd}`;
        }
    }

    function formatDayHeading(input, opts) {
        const d = parseDate(input);
        if (!d) return String(input || 'Unknown Date');

        const o = opts || {};
        const p = o._prefsOverride || _prefs;
        const dayKey = toLocalDateKey(d);
        const now = new Date();
        const todayKey = toLocalDateKey(now);
        const yest = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
        const yesterdayKey = toLocalDateKey(yest);

        const rel = RELATIVE_LABELS[p.language] || RELATIVE_LABELS.en;
        const todayLbl = (window.I18N && window.I18N.webui_date_today) || rel.today;
        const yestLbl = (window.I18N && window.I18N.webui_date_yesterday) || rel.yesterday;

        const includeDateWithRelative = Boolean(o.includeDateWithRelative);
        const datePart = formatDate(d, {
            style: o.style || 'short',
            includeWeekday: o.includeWeekday !== false,
            includeYear: o.includeYear !== false,
            _prefsOverride: p,
        });

        if (dayKey === todayKey) {
            return includeDateWithRelative ? `${todayLbl} · ${datePart}` : todayLbl;
        }
        if (dayKey === yesterdayKey) {
            return includeDateWithRelative ? `${yestLbl} · ${datePart}` : yestLbl;
        }
        return datePart;
    }

    function formatTime(input, opts) {
        const d = parseDate(input);
        if (!d) return '';
        const o = opts || {};
        const p = o._prefsOverride || _prefs;
        const includeSeconds = Boolean(o.includeSeconds);
        const hour12 = _effectiveHour12(p);
        const locale = _resolveDisplayLocale(p);

        try {
            const fmtOpts = {
                hour: hour12 ? 'numeric' : '2-digit',
                minute: '2-digit',
                hour12: hour12,
            };
            if (includeSeconds) fmtOpts.second = '2-digit';
            return new Intl.DateTimeFormat(locale, fmtOpts).format(d);
        } catch (_) {
            const hh = _pad2(d.getHours());
            const mm = _pad2(d.getMinutes());
            const ss = _pad2(d.getSeconds());
            return includeSeconds ? `${hh}:${mm}:${ss}` : `${hh}:${mm}`;
        }
    }

    function formatDateTime(input, opts) {
        const d = parseDate(input);
        if (!d) return String(input || '');
        const o = opts || {};
        return `${formatDate(d, o)} ${formatTime(d, o)}`;
    }

    function getPreviewText(dateFormat, timeFormat, lang) {
        const sample = new Date(2026, 11, 25, 14, 35, 0); // Dec 25, 2026 14:35 (unambiguous day > 12)
        const fakePrefs = {
            language: _normalizeLang(lang || _prefs.language),
            date_format: _normalizeDateFmt(dateFormat),
            time_format: _normalizeTimeFmt(timeFormat),
        };
        const dShort = formatDate(sample, { _prefsOverride: fakePrefs, includeWeekday: true, includeYear: true });
        const dNum = formatDate(sample, { _prefsOverride: fakePrefs, style: 'numeric', includeYear: true });
        const tStr = formatTime(sample, { _prefsOverride: fakePrefs, includeSeconds: false });
        return `${dShort}  (${dNum})  ·  ${tStr}`;
    }

    async function refreshFromServer() {
        try {
            const res = await fetch('/hecos/api/users/me/profile', { credentials: 'same-origin' });
            if (!res.ok) return getPrefs();
            const data = await res.json();
            if (data && data.ok && data.profile) {
                setPrefs(
                    {
                        language: data.profile.preferred_language || _detectDocLang(),
                        date_format: data.profile.date_format || 'auto',
                        time_format: data.profile.time_format || 'auto',
                    },
                    { silentBroadcast: true }
                );
            }
        } catch (_) {}
        return getPrefs();
    }

    // Cross-tab sync via BroadcastChannel & localStorage events
    try {
        if (typeof BroadcastChannel !== 'undefined') {
            _bc = new BroadcastChannel(CHANNEL_NAME);
            _bc.onmessage = (ev) => {
                if (ev && ev.data && ev.data.type === 'prefs_updated' && ev.data.prefs) {
                    setPrefs(ev.data.prefs, { silentBroadcast: true });
                }
            };
        }
    } catch (_) {}

    window.addEventListener('storage', (ev) => {
        if (ev.key === STORAGE_KEY && ev.newValue) {
            try {
                const parsed = JSON.parse(ev.newValue);
                if (parsed) setPrefs(parsed, { silentBroadcast: true });
            } catch (_) {}
        }
    });

    window.HecosDateTime = {
        getPrefs,
        setPrefs,
        refreshFromServer,
        parseDate,
        toLocalDateKey,
        formatDate,
        formatDayHeading,
        formatTime,
        formatDateTime,
        getPreviewText,
    };

    // Hydrate quietly from user profile once page settles
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => setTimeout(refreshFromServer, 120));
    } else {
        setTimeout(refreshFromServer, 120);
    }
})();
