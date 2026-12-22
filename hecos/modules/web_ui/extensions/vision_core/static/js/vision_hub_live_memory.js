/* hecos/modules/web_ui/extensions/vision_core/static/js/vision_hub_live_memory.js
 * Modular UI section for Live Vision Conversational Spoken Memory & Editable Directives.
 * All prompt directives are ALWAYS visible to the user, locked read-only by default,
 * and editable only after toggling "Unlock Edit" (with one-click Reset to Default).
 */
(function () {
    'use strict';
    const VC = (window.HecosVisionCoreHub = window.HecosVisionCoreHub || {});

    const DEFAULT_SPOKEN_MEMORY_PROMPT =
        'These are the exact lines you ALREADY said out loud to the user.\n' +
        '1. NEVER repeat, echo, or paraphrase any of them, and NEVER reuse their opening words or sentence template ' +
        '(e.g. do NOT keep starting with \'Guarda come...\', \'Ecco...\', or repeating the same hand/sleeve/mouse detail).\n' +
        '2. If the scene is similar to before, advance the conversation naturally like a real person in character: ' +
        'react to the user\'s mood, intent, or gesture, ask a sharp/playful follow-up question, or bring a genuinely fresh angle.\n' +
        '3. If you genuinely have nothing new or interesting to add right now, set `should_comment` to false ' +
        'and `comment_text` to an empty string.';

    const DEFAULT_MODE_PROMPTS = {
        selective:
            'Set `should_comment` to true whenever there is something genuinely fresh, interesting, social, or actionable ' +
            'a real friend/companion in the room would naturally comment on now (e.g. holding up or using a new item, ' +
            'waving/gesturing, outfit or state-of-dress change -> appearance, starting a meal/snack -> eating, pet appearing, ' +
            'new person arriving -> person_entered, clear new activity, or safety alert).\n' +
            'Set `should_comment` to false if the scene is essentially a continuation of what was just observed.',
        continuous:
            'Act like a real attentive companion watching the webcam live. Re-inspect the ENTIRE frame fresh ' +
            '(do NOT blindly copy previous wording or obsess over the same static posture/mouse/sleeve details). ' +
            'Set `should_comment` to true whenever you can contribute a genuinely fresh, engaging comment, reaction to a gesture, ' +
            'held object, expression/mood shift, clothing/state-of-dress change (use category `appearance`), or new activity worth talking about. ' +
            'Set `should_comment` to false if nothing meaningfully new is happening beyond what you already said.',
        silent_context:
            'Set `should_comment` to false unless there is a critical safety alert (`category: alert`). ' +
            'Focus on producing an accurate `scene_summary` for live background context.',
    };

    let _customModeOverride = '';

    function _getActiveMode() {
        const el = document.getElementById('vc-live-commentary-mode');
        return (el && el.value) || 'selective';
    }

    function _save() {
        if (typeof window.vcSaveConfig === 'function') window.vcSaveConfig();
    }

    VC.renderSpokenMemorySection = function () {
        const tip = VC.tip || (() => '');
        return `
        <div class="vc-override-box" id="vc-live-spoken-memory-box" style="margin-top:14px; border-left-color:#38bdf8;">
            <div class="vc-override-header">
                <div class="vc-override-title">
                    <i class="fas fa-comments" style="color:#38bdf8;"></i>
                    <span>Conversational Spoken Memory &amp; Editable Directives</span>
                    ${tip('Keeps the exact last N lines Hecos ALREADY said out loud separate from visual scene descriptions so it never repeats itself and keeps advancing the conversation naturally.', 'Conversational Spoken Memory')}
                </div>
                <div class="vc-override-actions">
                    <button type="button" class="vc-reset-btn" onclick="window.vcClearLiveMemory()" title="Wipe short-term visual & spoken RAM memory without stopping Live Vision">
                        <i class="fas fa-broom"></i> Clear Memory
                    </button>
                    <label class="switch is-small" style="margin:0;" title="Include spoken-memory directive in Live Vision prompt">
                        <input type="checkbox" id="vc-live-spoken-prompt-en" checked onchange="window.vcSaveConfig()">
                        <span class="slider"></span>
                    </label>
                </div>
            </div>

            <div class="vc-grid-3" style="margin-top:8px;">
                <div class="field">
                    <label for="vc-live-spoken-win">Spoken Memory Window (0–12) ${tip('How many recent lines actually spoken/emitted are shown to the VLM as "already said" (0 disables conversational memory).', 'Spoken Memory Window')}</label>
                    <input type="number" id="vc-live-spoken-win" min="0" max="12" step="1" value="5" class="config-input" onchange="window.vcSaveConfig()">
                </div>
                <div class="field">
                    <label for="vc-live-repeat-penalty">VLM Repeat Penalty (0.8–1.6) ${tip('Optional Ollama repeat_penalty applied to Live Vision calls (1.0 = neutral/off; 1.1–1.2 discourages repeated words).', 'Repeat Penalty')}</label>
                    <input type="number" id="vc-live-repeat-penalty" min="0.8" max="1.6" step="0.02" value="1.0" class="config-input" onchange="window.vcSaveConfig()">
                </div>
                <div class="field" style="display:flex; flex-direction:column; justify-content:flex-end;">
                    <div id="vc-live-spoken-count" style="font-size:11.5px; color:var(--muted); padding:8px 10px; border-radius:8px; border:1px solid var(--border); background:rgba(0,0,0,0.18);">
                        Spoken lines in RAM: <strong>0</strong>
                    </div>
                </div>
            </div>

            <!-- Directive 1: Spoken Memory Anti-Repetition Directive (visible, locked until unlocked) -->
            <div class="field" style="margin-top:12px;">
                <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; margin-bottom:5px;">
                    <label for="vc-live-spoken-prompt" style="margin:0; font-size:12px; font-weight:600;">
                        <i class="fas fa-lock" id="vc-live-spoken-lock-ic" style="color:#94a3b8; margin-right:4px;"></i>
                        Spoken Memory Directive (Visible Prompt)
                    </label>
                    <div style="display:flex; align-items:center; gap:8px;">
                        <label style="display:inline-flex; align-items:center; gap:5px; font-size:11px; color:var(--muted); cursor:pointer;">
                            <input type="checkbox" id="vc-live-spoken-unlock" onchange="window.vcToggleLiveDirectiveLock('spoken', this.checked)">
                            <span>Unlock Edit</span>
                        </label>
                        <button type="button" class="vc-reset-btn" onclick="window.vcResetLiveDirective('spoken')">
                            <i class="fas fa-undo"></i> Reset Default
                        </button>
                    </div>
                </div>
                <textarea id="vc-live-spoken-prompt" rows="4" maxlength="1500" readonly class="vc-override-textarea" style="opacity:0.82; cursor:not-allowed;" onchange="window.vcSaveConfig()"></textarea>
            </div>

            <!-- Directive 2: Commentary Mode Rule Directive (visible, locked until unlocked) -->
            <div class="field" style="margin-top:10px;">
                <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; margin-bottom:5px;">
                    <label for="vc-live-mode-prompt" style="margin:0; font-size:12px; font-weight:600;">
                        <i class="fas fa-lock" id="vc-live-mode-lock-ic" style="color:#94a3b8; margin-right:4px;"></i>
                        Commentary Mode Directive (<span id="vc-live-mode-prompt-badge">default</span>)
                    </label>
                    <div style="display:flex; align-items:center; gap:8px;">
                        <label style="display:inline-flex; align-items:center; gap:5px; font-size:11px; color:var(--muted); cursor:pointer;">
                            <input type="checkbox" id="vc-live-mode-unlock" onchange="window.vcToggleLiveDirectiveLock('mode', this.checked)">
                            <span>Unlock Edit</span>
                        </label>
                        <button type="button" class="vc-reset-btn" onclick="window.vcResetLiveDirective('mode')">
                            <i class="fas fa-undo"></i> Reset Default
                        </button>
                    </div>
                </div>
                <textarea id="vc-live-mode-prompt" rows="3" maxlength="1500" readonly class="vc-override-textarea" style="opacity:0.82; cursor:not-allowed;" onchange="window.vcOnLiveModePromptInput(this.value)"></textarea>
                <div class="field-help">Both directives are shown verbatim as sent to the VLM. Enable <strong>Unlock Edit</strong> to customize them freely.</div>
            </div>
        </div>`;
    };

    VC.applySpokenMemoryToUI = function (liveCfg, liveStatus) {
        const setChk = (id, v) => { const el = document.getElementById(id); if (el) el.checked = Boolean(v); };
        const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v ?? ''; };
        const lv = liveCfg || {};
        setChk('vc-live-spoken-prompt-en', lv.spoken_memory_prompt_enabled !== false);
        setVal('vc-live-spoken-win', lv.spoken_memory_window ?? 5);
        setVal('vc-live-repeat-penalty', lv.vlm_repeat_penalty ?? 1.0);
        setVal('vc-live-spoken-prompt', String(lv.spoken_memory_prompt || '').trim() || DEFAULT_SPOKEN_MEMORY_PROMPT);

        _customModeOverride = String(lv.commentary_rule_prompt || '').trim();
        VC.syncModeDirectivePreview();

        const cntEl = document.getElementById('vc-live-spoken-count');
        if (cntEl) {
            const n = Number((liveStatus && liveStatus.recent_spoken_count) || 0);
            cntEl.innerHTML = `Spoken lines in RAM: <strong>${n}</strong>`;
        }
    };

    VC.syncModeDirectivePreview = function () {
        const ta = document.getElementById('vc-live-mode-prompt');
        const badge = document.getElementById('vc-live-mode-prompt-badge');
        if (!ta) return;
        const mode = _getActiveMode();
        if (_customModeOverride) {
            ta.value = _customModeOverride;
            if (badge) badge.textContent = 'custom override';
        } else {
            ta.value = DEFAULT_MODE_PROMPTS[mode] || DEFAULT_MODE_PROMPTS.selective;
            if (badge) badge.textContent = `default: ${mode}`;
        }
    };

    VC.collectSpokenMemoryPayload = function () {
        const winEl = document.getElementById('vc-live-spoken-win');
        const rpEl = document.getElementById('vc-live-repeat-penalty');
        const enEl = document.getElementById('vc-live-spoken-prompt-en');
        const spEl = document.getElementById('vc-live-spoken-prompt');
        const winVal = winEl && winEl.value !== '' ? Math.max(0, Math.min(12, Math.round(Number(winEl.value) || 0))) : 5;
        const rpVal = rpEl && rpEl.value !== '' ? Math.max(0.8, Math.min(1.6, Number(rpEl.value) || 1.0)) : 1.0;
        return {
            spoken_memory_window: winVal,
            spoken_memory_prompt_enabled: enEl ? enEl.checked : true,
            spoken_memory_prompt: String((spEl && spEl.value) || DEFAULT_SPOKEN_MEMORY_PROMPT).slice(0, 1500),
            commentary_rule_prompt: String(_customModeOverride || '').slice(0, 1500),
            vlm_repeat_penalty: rpVal,
        };
    };

    window.vcToggleLiveDirectiveLock = function (kind, unlocked) {
        const isSpoken = kind === 'spoken';
        const ta = document.getElementById(isSpoken ? 'vc-live-spoken-prompt' : 'vc-live-mode-prompt');
        const ic = document.getElementById(isSpoken ? 'vc-live-spoken-lock-ic' : 'vc-live-mode-lock-ic');
        if (ta) {
            ta.readOnly = !unlocked;
            ta.style.opacity = unlocked ? '1' : '0.82';
            ta.style.cursor = unlocked ? 'text' : 'not-allowed';
            ta.style.borderColor = unlocked ? 'var(--accent)' : '';
        }
        if (ic) {
            ic.className = unlocked ? 'fas fa-lock-open' : 'fas fa-lock';
            ic.style.color = unlocked ? '#34d399' : '#94a3b8';
        }
    };

    window.vcOnLiveModePromptInput = function (val) {
        const mode = _getActiveMode();
        const defTxt = DEFAULT_MODE_PROMPTS[mode] || DEFAULT_MODE_PROMPTS.selective;
        const clean = String(val || '').trim();
        _customModeOverride = (clean && clean !== defTxt.trim()) ? clean : '';
        const badge = document.getElementById('vc-live-mode-prompt-badge');
        if (badge) badge.textContent = _customModeOverride ? 'custom override' : `default: ${mode}`;
        _save();
    };

    window.vcResetLiveDirective = function (kind) {
        if (kind === 'spoken') {
            const ta = document.getElementById('vc-live-spoken-prompt');
            if (ta) ta.value = DEFAULT_SPOKEN_MEMORY_PROMPT;
        } else {
            _customModeOverride = '';
            VC.syncModeDirectivePreview();
        }
        _save();
        if (VC.toast) VC.toast('Directive restored to default.', false);
    };

    window.vcClearLiveMemory = async function () {
        try {
            const res = await fetch('/api/ext/vision_core/live/clear-memory', { method: 'POST' });
            const data = await res.json();
            if (res.ok && data.ok) {
                const cntEl = document.getElementById('vc-live-spoken-count');
                if (cntEl) cntEl.innerHTML = 'Spoken lines in RAM: <strong>0</strong>';
                if (VC.toast) VC.toast('Live Vision visual & spoken memory cleared.', false);
            } else if (VC.toast) {
                VC.toast('Clear failed: ' + (data.error || 'Unknown error'), true);
            }
        } catch (err) {
            if (VC.toast) VC.toast('Clear error: ' + err, true);
        }
    };
})();
