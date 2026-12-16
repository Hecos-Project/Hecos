// Vision Hub Tabs & Prompt Presets (extracted from config_vision.html)
(function () {
    const TAB_KEY = 'hecos_vision_active_tab_v1';
    const VALID_TABS = new Set(['bridge', 'cameras', 'live', 'identity']);
    window.visionSwitchTab = function (tabId) {
        const key = VALID_TABS.has(String(tabId)) ? String(tabId) : 'bridge';
        document.querySelectorAll('.vc-tab-btn[data-vc-tab]').forEach((btn) => {
            const active = btn.dataset.vcTab === key;
            btn.classList.toggle('is-active', active);
            btn.setAttribute('aria-selected', active ? 'true' : 'false');
        });
        document.querySelectorAll('.vc-tab-pane[data-vc-pane]').forEach((pane) => {
            pane.classList.toggle('is-active', pane.dataset.vcPane === key);
        });
        try { localStorage.setItem(TAB_KEY, key); } catch (_) { }
    };
    const initTabs = () => {
        let initial = 'bridge';
        try {
            const saved = localStorage.getItem(TAB_KEY);
            if (saved && VALID_TABS.has(saved)) initial = saved;
        } catch (_) { }
        window.visionSwitchTab(initial);
    };
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initTabs);
    } else {
        initTabs();
    }
})();

window._VISION_PROMPT_PRESETS = {
    standard: "Describe in detail and objectively the visual elements of the image: subjects, actions, visible text, colors, setting, and notable details.",
    full_scene_background: "Describe thoroughly and objectively BOTH the foreground subject(s) and the full surrounding environment/background: people (posture, clothing, expression, accessories), furniture, objects on tables/desks, walls, lighting, doors/windows, and spatial layout of the room.",
    person_clothing: "Focus objectively on the person(s) visible in frame: approximate age/appearance, hair/glasses/facial features, exact clothing items and colors, hand positions, gaze direction, and posture, plus brief room context behind them.",
    held_object: "Focus closely on the item, tool, package, food/drink, or device held or placed in the foreground: shape, material, colors, labels, logos, indicator lights, and current state or quantity.",
    ocr_screen: "Transcribe accurately any legible text, labels, numbers, codes, receipts, documents, UI elements, or screen content visible in the image verbatim, then briefly note where each text appears.",
    security_anomaly: "Audit the scene objectively for presence, movement, entryways, unfamiliar objects, or potential anomalies: note how many people are visible, their positions relative to doors/windows/desks, and any unusual state."
};
window._VISION_ANTI_HALLUCINATION_DEFAULT =
    "STRICT VISUAL GROUNDING & ANTI-HALLUCINATION RULES:\n" +
    "1. Describe ONLY objects, people, clothing, facial features (such as glasses or facial hair), text, and background details that are clearly and unambiguously visible in the frame.\n" +
    "2. Do NOT invent, guess, extrapolate, or assume unseen details, text, brand names, actions, or props from persona lore or prior turns.\n" +
    "3. If a detail is dark, blurry, cropped, occluded, or too small to read reliably, explicitly state that it is unclear or not visible rather than filling in the gap.";

window._onVisionPromptPresetChange = function (presetKey) {
    const ta = document.getElementById('vision-inspection-prompt');
    if (!ta || !presetKey || presetKey === 'custom') return;
    const tpl = window._VISION_PROMPT_PRESETS[presetKey];
    if (tpl) ta.value = tpl;
};
window._markVisionPromptCustom = function () {
    const sel = document.getElementById('vision-inspection-preset');
    const ta = document.getElementById('vision-inspection-prompt');
    if (!sel || !ta) return;
    const val = (ta.value || '').trim();
    const matchKey = Object.keys(window._VISION_PROMPT_PRESETS).find(
        (k) => (window._VISION_PROMPT_PRESETS[k] || '').trim() === val
    );
    sel.value = matchKey || 'custom';
};
window._resetVisionInspectionPrompt = function () {
    const sel = document.getElementById('vision-inspection-preset');
    const ta = document.getElementById('vision-inspection-prompt');
    if (!ta) return;
    const key = (sel && sel.value && sel.value !== 'custom') ? sel.value : 'standard';
    if (sel) sel.value = key;
    ta.value = window._VISION_PROMPT_PRESETS[key] || window._VISION_PROMPT_PRESETS.standard;
};
window._resetVisionAntiHallucination = function () {
    const chk = document.getElementById('vision-anti-hallucination-enabled');
    const ta = document.getElementById('vision-anti-hallucination-prompt');
    if (chk) chk.checked = true;
    if (ta) ta.value = window._VISION_ANTI_HALLUCINATION_DEFAULT;
};
