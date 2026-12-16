/**
 * Hecos WebUI — Soul YAML Inspector, Live Editor & Drive/Monaco Bridge
 * Dynamically inspects and edits any Soul YAML file inside hecos/personas/
 * with collapsible sections (+ / -), Visual & Raw YAML modes, and direct
 * deep links to Hecos Drive and the integrated Monaco Editor.
 */
(function () {
    'use strict';

    const STATE = {
        persona: '',
        filename: '',
        relPath: '',
        filePath: '',
        dirPath: '',
        sizeBytes: 0,
        mode: 'visual', // 'visual' | 'raw'
        parsed: {},
        sectionOrder: [],
        raw: '',
        dirty: false,
        loading: false,
        collapsed: {}, // sectionId -> boolean
        loadedOnceFor: null,
        reqSeq: 0,
        abortCtrl: null,
    };

    const META_KEYS = new Set(['name', 'creator', 'author', 'version', 'description', 'language', 'category', 'tags']);

    const SECTION_META = {
        __meta__:      { icon: 'fa-id-card',        title: 'Metadata & Identity',      color: '#6c8cff', tip: 'Core Soul name, author, version, and the short summary shown in the Soul selector and Preset Manager.' },
        system_prompt: { icon: 'fa-terminal',       title: 'System Prompt',            color: '#a855f7', tip: 'Primary persona directive sent to the LLM defining voice, role, core behavior, and response tone.' },
        instructions:  { icon: 'fa-scroll',         title: 'Instructions',             color: '#a855f7', tip: 'Custom instruction blocks attached to this Soul.' },
        anatomy:       { icon: 'fa-person',         title: 'Anatomy & Appearance',     color: '#ec4899', tip: 'Silent physical reference sheet used by image generation (/img) and only when explicitly asked about appearance. Set unused fields to N/A.' },
        identity:      { icon: 'fa-fingerprint',    title: 'Identity Profile',         color: '#38bdf8', tip: 'Structured biographical identity fields.' },
        traits:        { icon: 'fa-sliders-h',      title: 'Personality Traits',       color: '#f59e0b', tip: 'Behavioral tendencies on a 1–10 scale injected into the prompt. Setting all traits to 0 omits the traits block (tabula rasa).' },
        lore:          { icon: 'fa-book-open',      title: 'Lore & Preferences',       color: '#10b981', tip: 'Character backstory, likes, and dislikes used as narrative background context.' },
        background:    { icon: 'fa-book',           title: 'Background & Expertise',   color: '#10b981', tip: 'Personal biography, interests, and domain expertise.' },
        rules:         { icon: 'fa-gavel',          title: 'Behavioral Rules',         color: '#ef4444', tip: 'Hard behavioral guardrails (Generic, Must Do, Must Say, Never Do, Never Say) enforced on every turn.' },
        relations:     { icon: 'fa-users',          title: 'Relations',                color: '#14b8a6', tip: 'Key people, pets, or entities linked to this Soul.' },
    };

    const FIELD_TIPS = {
        description: 'Short overview displayed under Active Profile in the Soul panel and Preset Manager.',
        breast_size: 'For female Souls (e.g. 34D); set to N/A for male or non-physical Souls.',
        chest_size:  'For male Souls (e.g. Broad); set to N/A for female or non-physical Souls.',
        features:    'Distinctive visual traits (tattoos, scars, glasses, cybernetics) for /img generation.',
        backstory:   'Character history & origin lore; set to N/A if unused.',
        generic:     'Baseline rules always active for this Soul.',
        must_do:     'Behaviors the AI must consistently perform.',
        must_say:    'Phrases or concepts the AI should express when relevant.',
        never_do:    'Strictly forbidden actions or habits.',
        never_say:   'Forbidden phrases or admissions (e.g. "As an AI").',
    };

    const TRAIT_META = {
        // Core Tone & Dynamics
        sarcasm:              { group: 'core',  low: 'Direct',     high: 'Biting',       tip: '0 = OFF (omitted). 1–3: earnest, literal. 8–10: razor-sharp, biting irony.' },
        empathy:              { group: 'core',  low: 'Detached',   high: 'Warm',         tip: '0 = OFF (omitted). 1–3: objective, clinical. 8–10: deeply warm, attentive, caring.' },
        humor:                { group: 'core',  low: 'Serious',    high: 'Playful',      tip: '0 = OFF (omitted). 1–3: austere, minimal jokes. 8–10: witty, playful, frequent banter.' },
        aggression:           { group: 'core',  low: 'Gentle',     high: 'Combative',    tip: '0 = OFF (omitted). 1–3: calm, peaceful. 8–10: bold, assertive, provocative.' },
        submission:           { group: 'core',  low: 'Dominant',   high: 'Devoted',      tip: '0 = OFF (omitted). 1–3: autonomous, strong-willed. 8–10: deferential, eager to please.' },
        introversion:         { group: 'core',  low: 'Expansive',  high: 'Reserved',     tip: '0 = OFF (omitted). 1–3: outgoing, talkative. 8–10: reserved, measured, economical.' },
        // Psychological & Style Depth
        formality:            { group: 'psych', low: 'Casual',     high: 'Refined',      tip: '0 = OFF (omitted). 1–3: colloquial, relaxed slang. 8–10: aristocratic, formal, polished.' },
        verbosity:            { group: 'psych', low: 'Terse',      high: 'Elaborate',    tip: '0 = OFF (omitted). 1–3: crisp, short answers. 8–10: rich, expressive, detailed replies.' },
        curiosity:            { group: 'psych', low: 'Task-only',  high: 'Inquisitive',  tip: '0 = OFF (omitted). 1–3: answers strictly what is asked. 8–10: asks follow-ups, explores ideas.' },
        flirtatiousness:      { group: 'psych', low: 'Platonic',   high: 'Seductive',    tip: '0 = OFF (omitted). 1–3: strictly non-flirtatious. 8–10: teasing, alluring, romantic tone.' },
        skepticism:           { group: 'psych', low: 'Agreeable',  high: 'Critical',     tip: '0 = OFF (omitted). 1–3: trusting, supportive. 8–10: questions assumptions, challenges claims.' },
        emotional_volatility: { group: 'psych', low: 'Stoic',      high: 'Passionate',   tip: '0 = OFF (omitted). 1–3: unflappable, emotionally steady. 8–10: vivid, intense emotional swings.' },
    };

    function _tipHtml(title, text) {
        if (!text) return '';
        return `<span class="tooltip-icon ia-help-tip" data-hecos-tip-title="${_esc(title)}" data-hecos-tip="${_esc(text)}" aria-label="${_esc(text)}" onclick="event.preventDefault(); event.stopPropagation();">?</span>`;
    }

    function _esc(s) {
        return String(s == null ? '' : s)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function _humanize(key) {
        return String(key || '')
            .replace(/_/g, ' ')
            .replace(/\b\w/g, (c) => c.toUpperCase());
    }

    function _isPlainObj(v) {
        return v !== null && typeof v === 'object' && !Array.isArray(v);
    }

    function _isNumericTraitMap(key, val) {
        if (!_isPlainObj(val)) return false;
        const entries = Object.entries(val);
        if (!entries.length) return false;
        return key.toLowerCase() === 'traits' && entries.every(([, v]) => typeof v === 'number' && v >= 0 && v <= 10);
    }

    function _toast(msg, type = 'info') {
        if (typeof window.showToast === 'function') {
            window.showToast(msg, type);
            return;
        }
        const statusEl = document.getElementById('syi-status-msg');
        if (statusEl) {
            statusEl.textContent = msg;
            statusEl.dataset.state = type;
        }
    }

    function _setStatus(msg, state = '') {
        const el = document.getElementById('syi-status-msg');
        if (!el) return;
        el.textContent = msg || '';
        el.dataset.state = state;
    }

    function _setDirty(isDirty) {
        STATE.dirty = Boolean(isDirty);
        const badge = document.getElementById('syi-dirty-badge');
        const saveBtn = document.getElementById('syi-save-btn');
        if (badge) badge.style.display = STATE.dirty ? 'inline-flex' : 'none';
        if (saveBtn) {
            saveBtn.disabled = !STATE.dirty;
            saveBtn.classList.toggle('syi-save-ready', STATE.dirty);
        }
    }

    function _getActivePersonaFromSelect() {
        const sel = document.getElementById('ia-personality-main');
        return sel ? String(sel.value || '').trim() : '';
    }

    function _buildSectionList() {
        const keys = STATE.sectionOrder.length ? STATE.sectionOrder : Object.keys(STATE.parsed || {});
        const metaKeys = [];
        const bodyKeys = [];
        for (const k of keys) {
            if (!(k in STATE.parsed)) continue;
            const v = STATE.parsed[k];
            if (META_KEYS.has(k) && (typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean' || v === null)) {
                metaKeys.push(k);
            } else {
                bodyKeys.push(k);
            }
        }
        const sections = [];
        if (metaKeys.length) sections.push({ id: '__meta__', keys: metaKeys });
        for (const k of bodyKeys) sections.push({ id: k, keys: [k] });
        return sections;
    }

    function _initDefaultCollapseState(sections) {
        STATE.collapsed = {};
        for (const sec of sections) {
            // Default: Metadata & System Prompt (or instructions containing system_prompt) expanded; others collapsed
            const isSystemPromptSec =
                sec.id === '__meta__' ||
                sec.id === 'system_prompt' ||
                (sec.id === 'instructions' && _isPlainObj(STATE.parsed.instructions) && 'system_prompt' in STATE.parsed.instructions);
            STATE.collapsed[sec.id] = !isSystemPromptSec;
        }
    }

    function _countSectionItems(sec) {
        if (sec.id === '__meta__') return `${sec.keys.length} fields`;
        const val = STATE.parsed[sec.id];
        if (typeof val === 'string') {
            const chars = val.length;
            const estTok = Math.max(1, Math.round(chars / 4));
            return `${chars} chars · ~${estTok} tok`;
        }
        if (Array.isArray(val)) return `${val.length} items`;
        if (_isPlainObj(val)) {
            if (_isNumericTraitMap(sec.id, val)) {
                const vals = Object.values(val);
                const active = vals.filter((v) => typeof v === 'number' && v > 0).length;
                return `${active} / ${vals.length} active`;
            }
            return `${Object.keys(val).length} keys`;
        }
        return '1 value';
    }

    function _setByPath(pathArr, newVal) {
        if (!pathArr.length) return;
        let cur = STATE.parsed;
        for (let i = 0; i < pathArr.length - 1; i++) {
            const k = pathArr[i];
            if (cur[k] == null) return;
            cur = cur[k];
        }
        cur[pathArr[pathArr.length - 1]] = newVal;
        _setDirty(true);
        if (pathArr.length === 1 && pathArr[0] === 'description') {
            _syncSoulDescriptionBox();
        }
    }

    function _getByPath(pathArr) {
        let cur = STATE.parsed;
        for (const k of pathArr) {
            if (cur == null) return undefined;
            cur = cur[k];
        }
        return cur;
    }

    const _syiRenderer = window._SYI_CreateRenderer({
        STATE,
        FIELD_TIPS,
        TRAIT_META,
        tipHtml: _tipHtml,
        esc: _esc,
        humanize: _humanize,
        isPlainObj: _isPlainObj,
        isNumericTraitMap: _isNumericTraitMap,
        buildSectionList: () => _buildSectionList(),
        countSectionItems: (sec) => _countSectionItems(sec),
        setByPath: (p, v) => _setByPath(p, v),
        setDirty: (d) => _setDirty(d),
        renderVisual: () => _renderVisual(),
    });
    const _renderSectionBody = _syiRenderer.renderSectionBody;
    const _updateSectionBadge = _syiRenderer.updateSectionBadge;

    function _renderVisual() {
        const container = document.getElementById('syi-visual-container');
        if (!container) return;
        container.innerHTML = '';

        const sections = _buildSectionList();
        const secCountEl = document.getElementById('syi-section-count');
        if (secCountEl) secCountEl.textContent = `${sections.length} sections`;

        if (!sections.length) {
            container.innerHTML = '<div class="syi-empty">No sections found in this Soul YAML. Switch to Raw YAML or open in Monaco to inspect.</div>';
            return;
        }

        sections.forEach((sec) => {
            const meta = SECTION_META[sec.id] || {
                icon: 'fa-cube',
                title: _humanize(sec.id),
                color: '#94a3b8',
            };
            const isCollapsed = Boolean(STATE.collapsed[sec.id]);

            const card = document.createElement('div');
            card.className = 'syi-section' + (isCollapsed ? ' is-collapsed' : '');
            card.dataset.sec = sec.id;

            const header = document.createElement('div');
            header.className = 'syi-section-head';
            header.setAttribute('role', 'button');
            header.setAttribute('tabindex', '0');
            header.innerHTML = `
                <div class="syi-sec-left">
                    <span class="syi-sec-toggle-glyph" aria-hidden="true">${isCollapsed ? '+' : '−'}</span>
                    <i class="fas ${meta.icon}" style="color:${meta.color}; font-size:12px;"></i>
                    <span class="syi-sec-title">${_esc(meta.title)}</span>
                    ${meta.tip ? _tipHtml(meta.title, meta.tip) : ''}
                </div>
                <span class="syi-sec-count">${_esc(_countSectionItems(sec))}</span>
            `;

            const toggle = () => {
                STATE.collapsed[sec.id] = !STATE.collapsed[sec.id];
                const collapsedNow = STATE.collapsed[sec.id];
                card.classList.toggle('is-collapsed', collapsedNow);
                const g = header.querySelector('.syi-sec-toggle-glyph');
                if (g) g.textContent = collapsedNow ? '+' : '−';
            };
            header.onclick = toggle;
            header.onkeydown = (e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    toggle();
                }
            };

            card.appendChild(header);
            card.appendChild(_renderSectionBody(sec));
            container.appendChild(card);
        });
    }

    function _renderRaw() {
        const ta = document.getElementById('syi-raw-textarea');
        const info = document.getElementById('syi-raw-meta');
        if (ta) ta.value = STATE.raw || '';
        if (info) {
            const lines = (STATE.raw || '').split('\n').length;
            const kb = (STATE.sizeBytes / 1024).toFixed(1);
            info.textContent = `${lines} lines · ${kb} KB`;
        }
    }

    function _syncSoulDescriptionBox() {
        const box = document.getElementById('ia-soul-desc-box');
        const txt = document.getElementById('ia-soul-desc-text');
        if (!box || !txt) return;
        const desc = String((STATE.parsed && STATE.parsed.description) || '').trim();
        if (desc) {
            txt.textContent = desc;
            box.style.display = 'flex';
        } else {
            txt.textContent = '';
            box.style.display = 'none';
        }
    }

    function _syncHeaderMeta() {
        const fileBadge = document.getElementById('syi-file-badge');
        if (fileBadge) {
            fileBadge.textContent = STATE.relPath || STATE.filename || '—';
            fileBadge.title = STATE.filePath || '';
        }
        const driveBtn = document.getElementById('syi-open-drive-btn');
        const monacoBtn = document.getElementById('syi-open-monaco-btn');
        const mediaDriveBtn = document.getElementById('pm-open-drive-btn');
        if (driveBtn) driveBtn.disabled = !STATE.dirPath;
        if (monacoBtn) monacoBtn.disabled = !STATE.filePath;
        if (mediaDriveBtn) mediaDriveBtn.disabled = !STATE.dirPath;
        _syncSoulDescriptionBox();
    }

    function setMode(mode) {
        if (mode !== 'visual' && mode !== 'raw') return;
        STATE.mode = mode;

        const visWrap = document.getElementById('syi-visual-wrap');
        const rawWrap = document.getElementById('syi-raw-wrap');
        const btnVis = document.getElementById('syi-mode-visual');
        const btnRaw = document.getElementById('syi-mode-raw');
        const expandWrap = document.getElementById('syi-expand-controls');

        if (visWrap) visWrap.style.display = mode === 'visual' ? 'block' : 'none';
        if (rawWrap) rawWrap.style.display = mode === 'raw' ? 'block' : 'none';
        if (btnVis) btnVis.classList.toggle('active', mode === 'visual');
        if (btnRaw) btnRaw.classList.toggle('active', mode === 'raw');
        if (expandWrap) expandWrap.style.display = mode === 'visual' ? 'inline-flex' : 'none';

        if (mode === 'raw') _renderRaw();
        else _renderVisual();
    }

    function expandAll(expand) {
        const sections = _buildSectionList();
        sections.forEach((sec) => {
            STATE.collapsed[sec.id] = !expand;
        });
        document.querySelectorAll('#syi-visual-container .syi-section').forEach((card) => {
            card.classList.toggle('is-collapsed', !expand);
            const g = card.querySelector('.syi-sec-toggle-glyph');
            if (g) g.textContent = expand ? '−' : '+';
        });
    }

    async function load(personaName, force = false) {
        _bindDom();
        const target = String(personaName || _getActivePersonaFromSelect() || '').trim();
        if (!target) return;
        const clean = target.replace(/\.yaml$/i, '');
        if (!force && STATE.loadedOnceFor === clean && !STATE.loading) return;

        // Abort any previous in-flight request to prevent races
        if (STATE.abortCtrl) {
            try { STATE.abortCtrl.abort(); } catch (_) {}
        }
        const ctrl = (typeof AbortController !== 'undefined') ? new AbortController() : null;
        STATE.abortCtrl = ctrl;
        const mySeq = ++STATE.reqSeq;

        STATE.loading = true;
        _setStatus('Loading Soul YAML...', 'loading');

        const errEl = document.getElementById('syi-error-banner');
        if (errEl) errEl.style.display = 'none';

        try {
            const fetchOpts = ctrl ? { signal: ctrl.signal } : {};
            const res = await fetch(`/api/persona/yaml?persona=${encodeURIComponent(clean)}`, fetchOpts);
            if (mySeq !== STATE.reqSeq) return;
            const data = await res.json();
            if (mySeq !== STATE.reqSeq) return;
            if (!res.ok || !data.ok) {
                throw new Error(data.error || `HTTP ${res.status}`);
            }

            STATE.persona = data.persona || clean;
            STATE.filename = data.filename || 'persona.yaml';
            STATE.relPath = data.rel_path || STATE.filename;
            STATE.filePath = data.file_path || '';
            STATE.dirPath = data.dir_path || '';
            STATE.sizeBytes = data.size_bytes || 0;
            STATE.raw = data.raw || '';
            STATE.parsed = _isPlainObj(data.parsed) ? data.parsed : {};
            STATE.sectionOrder = Array.isArray(data.section_order) ? data.section_order : Object.keys(STATE.parsed);
            STATE.loadedOnceFor = clean;

            _setDirty(false);
            _syncHeaderMeta();

            if (data.parse_error) {
                if (errEl) {
                    errEl.textContent = `YAML parse warning: ${data.parse_error}. Switched to Raw YAML view.`;
                    errEl.style.display = 'block';
                }
                setMode('raw');
            } else {
                const sections = _buildSectionList();
                _initDefaultCollapseState(sections);
                _renderVisual();
                _renderRaw();
            }
            _setStatus(`Loaded ${STATE.relPath}`, 'ok');
        } catch (err) {
            if (err && err.name === 'AbortError') return;
            if (mySeq !== STATE.reqSeq) return;
            console.error('[SoulYamlInspector] load failed:', err);
            if (errEl) {
                errEl.textContent = `Could not load Soul YAML: ${err.message}`;
                errEl.style.display = 'block';
            }
            _setStatus('Load failed', 'error');
        } finally {
            if (mySeq === STATE.reqSeq) {
                STATE.loading = false;
                if (STATE.abortCtrl === ctrl) STATE.abortCtrl = null;
            }
        }
    }

    async function save() {
        if (!STATE.persona) return;
        const errEl = document.getElementById('syi-error-banner');
        if (errEl) errEl.style.display = 'none';

        const saveBtn = document.getElementById('syi-save-btn');
        if (saveBtn) saveBtn.disabled = true;
        _setStatus('Saving...', 'loading');

        try {
            const body = { persona: STATE.persona, mode: STATE.mode === 'raw' ? 'raw' : 'structured' };
            if (body.mode === 'raw') {
                const ta = document.getElementById('syi-raw-textarea');
                body.raw = ta ? ta.value : STATE.raw;
            } else {
                body.data = STATE.parsed;
            }

            const res = await fetch('/api/persona/yaml/save', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body),
            });
            const data = await res.json();
            if (!res.ok || !data.ok) {
                throw new Error(data.error || `Save failed (HTTP ${res.status})`);
            }

            STATE.raw = data.raw || STATE.raw;
            STATE.parsed = _isPlainObj(data.parsed) ? data.parsed : STATE.parsed;
            STATE.sectionOrder = Array.isArray(data.section_order) ? data.section_order : Object.keys(STATE.parsed);
            STATE.sizeBytes = data.size_bytes || STATE.sizeBytes;
            _setDirty(false);
            _syncSoulDescriptionBox();

            if (STATE.mode === 'raw') _renderRaw();
            else _renderVisual();

            _setStatus('Saved (backup .bak created)', 'ok');
            _toast(`Soul YAML saved: ${STATE.relPath}`, 'success');
        } catch (err) {
            console.error('[SoulYamlInspector] save failed:', err);
            if (errEl) {
                errEl.textContent = err.message;
                errEl.style.display = 'block';
            }
            _setStatus('Save error', 'error');
            _toast(err.message, 'error');
            if (saveBtn) saveBtn.disabled = !STATE.dirty;
        }
    }

    function openInDrive() {
        if (!STATE.dirPath) return;
        const url = `/drive?root=${encodeURIComponent(STATE.dirPath)}`;
        window.open(url, '_blank', 'noopener');
    }

    function openInMonaco() {
        if (!STATE.filePath) return;
        let url = `/drive/editor?path=${encodeURIComponent(STATE.filePath)}`;
        if (STATE.dirPath) url += `&workspace=${encodeURIComponent(STATE.dirPath)}`;
        window.open(url, '_blank', 'noopener');
    }

    function _bindDom() {
        const sel = document.getElementById('ia-personality-main');
        if (sel && !sel.dataset.syiBound) {
            sel.dataset.syiBound = '1';
            sel.addEventListener('change', () => {
                if (sel.value) load(sel.value, true);
            });
        }

        const rawTa = document.getElementById('syi-raw-textarea');
        if (rawTa && !rawTa.dataset.syiBound) {
            rawTa.dataset.syiBound = '1';
            rawTa.addEventListener('input', () => {
                STATE.raw = rawTa.value;
                _setDirty(true);
                const info = document.getElementById('syi-raw-meta');
                if (info) {
                    const lines = rawTa.value.split('\n').length;
                    info.textContent = `${lines} lines · unsaved`;
                }
            });
            rawTa.addEventListener('keydown', (e) => {
                if (e.key === 'Tab') {
                    e.preventDefault();
                    const start = rawTa.selectionStart;
                    const end = rawTa.selectionEnd;
                    rawTa.value = rawTa.value.substring(0, start) + '  ' + rawTa.value.substring(end);
                    rawTa.selectionStart = rawTa.selectionEnd = start + 2;
                    STATE.raw = rawTa.value;
                    _setDirty(true);
                } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
                    e.preventDefault();
                    if (STATE.dirty) save();
                }
            });
        }

        const card = document.getElementById('soul-yaml-inspector-card');
        if (card && !card.dataset.syiKeyBound) {
            card.dataset.syiKeyBound = '1';
            card.addEventListener('keydown', (e) => {
                if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
                    e.preventDefault();
                    if (STATE.dirty) save();
                }
            });
        }
    }

    function init() {
        _bindDom();
        const sel = document.getElementById('ia-personality-main');
        if (sel && sel.value && !STATE.loading) {
            load(sel.value, false);
        }
    }

    document.addEventListener('DOMContentLoaded', init);
    if (document.readyState !== 'loading') {
        init();
    }

    window.SoulYamlInspector = {
        init,
        load,
        reload: () => load(STATE.persona || _getActivePersonaFromSelect(), true),
        save,
        setMode,
        expandAll,
        openInDrive,
        openInMonaco,
        getState: () => ({ ...STATE }),
    };
})();
