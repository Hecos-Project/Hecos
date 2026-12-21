/* hecos/modules/web_ui/extensions/vision_core/static/js/vision_hub_instant_read.js
 * Renders & manages Instant Optical Read settings inside Multimodal Perception (#tab-vision).
 * Connects cleanly to HKS Keyboard Shortcuts (`vision.instant_read`, default F2).
 */
(function () {
    'use strict';
    const VC = (window.HecosVisionCoreHub = window.HecosVisionCoreHub || {});

    VC.renderInstantReadCard = function () {
        const tip = VC.tip || (() => '');
        return `
        <div class="card" id="vc-instant-read-card">
            <div class="card-header">
                <div class="card-title-group">
                    <div class="card-title" style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                        <i class="fas fa-crosshairs"></i><span>Instant Optical Read</span>
                        <span class="vc-lock-status-pill is-active" id="vc-ir-shortcut-pill" title="Customize in Keyboard Shortcuts tab">
                            <i class="fas fa-keyboard"></i> HOTKEY: F2
                        </span>
                        ${tip('Press the configured shortcut (default F2) or the sidebar SNAP button anytime to immediately stop ongoing responses, grab one RAM-only frame, and inspect visible text or objects. Voice playback follows the global AUDIO & VISION Voice Output toggle.', 'Instant Optical Read')}
                    </div>
                    <div class="card-desc">
                        Urgent on-demand optical reading: interrupts active playback, inspects the current camera view
                        using your privacy-locked Vision model, and outputs the result immediately (voice controlled by the global sidebar Voice Output toggle).
                    </div>
                </div>
                <button type="button" class="btn btn-secondary" onclick="window.triggerInstantVisionRead && window.triggerInstantVisionRead()" title="Test Instant Optical Read now">
                    <i class="fas fa-bolt"></i> Test Snap
                </button>
            </div>

            <div class="field-group">
                <div class="toggle-row">
                    <div class="toggle-info">
                        <strong>Enable Instant Optical Read</strong>
                        ${tip('Allows the quick-action sidebar SNAP button and HKS hotkey to trigger an immediate visual read.', 'Enable Instant Optical Read')}
                        <div class="toggle-sub">Uses Local Ollama Vision by default; respects the 2-Step Camera Cloud Lock and RAM-only privacy rules.</div>
                    </div>
                    <label class="switch">
                        <input type="checkbox" id="vc-ir-enabled" checked onchange="window.vcSaveConfig()">
                        <span class="slider"></span>
                    </label>
                </div>

                <div class="vc-grid-3" style="margin-top:14px;">
                    <div class="field">
                        <label for="vc-ir-delivery">Chat Delivery Mode ${tip('Chat Turn routes the snapshot directly into your live Chat pipeline (uses Active Global Preset, Soul, Memory, Viewer Identity, Payload & Tools). Proactive Companion uses a 2-stage Soul reaction bubble.', 'Delivery Mode')}</label>
                        <select id="vc-ir-delivery" class="config-input" onchange="window.vcSaveConfig()">
                            <option value="chat_message" selected>Chat Turn (Full Persona, Memory &amp; Tools)</option>
                            <option value="proactive_companion">Proactive Companion Bubble (2-Stage Soul)</option>
                        </select>
                    </div>
                    <div class="field">
                        <label for="vc-ir-focus">Reading Priority Mode ${tip('Auto reads text/labels first when visible or describes the foreground object. OCR Focus strictly prioritizes reading text/numbers verbatim.', 'Reading Focus Mode')}</label>
                        <select id="vc-ir-focus" class="config-input" onchange="window.vcSaveConfig()">
                            <option value="auto" selected>Auto Smart (Text + Object)</option>
                            <option value="ocr_text">OCR Text Focus (Labels &amp; Screens)</option>
                            <option value="object_detail">Object Detail Focus</option>
                        </select>
                    </div>
                    <div class="field">
                        <label for="vc-ir-max-res">Capture Resolution ${tip('Higher resolution preserves small printed text on labels or screens. 0 = Native camera resolution.', 'Instant Read Resolution')}</label>
                        <select id="vc-ir-max-res" class="config-input" onchange="window.vcSaveConfig()">
                            <option value="0">Native / Maximum (No Downscale)</option>
                            <option value="960">960 px (Fast)</option>
                            <option value="1280" selected>1280 px (Crisp Text — Default)</option>
                            <option value="1920">1920 px (Full HD Detail)</option>
                        </select>
                    </div>
                </div>

                <div class="vc-grid-3" style="margin-top:10px;">
                    <div class="toggle-row">
                        <div class="toggle-info">
                            Preempt / Stop Active Speech &amp; LLM
                            ${tip('Immediately interrupts any playing TTS audio or running chat reply so the optical readout plays without overlap.', 'Preempt Active Outputs')}
                        </div>
                        <label class="switch">
                            <input type="checkbox" id="vc-ir-interrupt" checked onchange="window.vcSaveConfig()">
                            <span class="slider"></span>
                        </label>
                    </div>
                    <div class="toggle-row">
                        <div class="toggle-info">
                            Post Readout Bubble to Chat
                            ${tip('Saves what was read into the active chat session with full Model/Vision metadata.', 'Post to Chat')}
                        </div>
                        <label class="switch">
                            <input type="checkbox" id="vc-ir-post-chat" checked onchange="window.vcSaveConfig()">
                            <span class="slider"></span>
                        </label>
                    </div>
                    <div class="field">
                        <label for="vc-ir-jpeg-q">JPEG Quality (40-100)</label>
                        <input type="number" id="vc-ir-jpeg-q" min="40" max="100" step="1" value="90" class="config-input" onchange="window.vcSaveConfig()">
                    </div>
                </div>

                <div class="field" style="margin-top:10px;">
                    <label for="vc-ir-custom-prompt">Optional Extra Instruction ${tip('Optional hint appended to every Instant Optical Read prompt (e.g. Always mention prices or expiration dates if visible).', 'Custom Instruction')}</label>
                    <input type="text" id="vc-ir-custom-prompt" maxlength="1200" class="config-input" placeholder="e.g. Mention ingredients or expiry dates if readable..." onchange="window.vcSaveConfig()">
                </div>
            </div>
        </div>`;
    };

    VC.collectInstantReadPayload = function () {
        const getChk = (id, fb = false) => { const el = document.getElementById(id); return el ? el.checked : fb; };
        const getVal = (id, fb = '') => { const el = document.getElementById(id); return el ? el.value : fb; };
        const maxResRaw = getVal('vc-ir-max-res', '1280');
        const maxResVal = Number.isFinite(Number(maxResRaw)) ? Math.max(0, Math.min(4096, Number(maxResRaw))) : 1280;
        return {
            enabled: getChk('vc-ir-enabled', true),
            delivery_mode: getVal('vc-ir-delivery', 'chat_message') || 'chat_message',
            focus_mode: getVal('vc-ir-focus', 'auto') || 'auto',
            vlm_max_resolution_px: maxResVal,
            vlm_jpeg_quality: Math.max(40, Math.min(100, Number(getVal('vc-ir-jpeg-q', '90')) || 90)),
            interrupt_active_speech: getChk('vc-ir-interrupt', true),
            post_to_chat: getChk('vc-ir-post-chat', true),
            custom_prompt: String(getVal('vc-ir-custom-prompt', '') || '').trim(),
        };
    };

    VC.applyInstantReadToUI = function (cfg) {
        const setChk = (id, v) => { const el = document.getElementById(id); if (el) el.checked = Boolean(v); };
        const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v ?? ''; };
        const ir = (cfg && cfg.instant_read) || {};
        setChk('vc-ir-enabled', ir.enabled !== false);
        setVal('vc-ir-delivery', ir.delivery_mode || 'chat_message');
        setVal('vc-ir-focus', ir.focus_mode || 'auto');
        setVal('vc-ir-max-res', String(ir.vlm_max_resolution_px ?? 1280));
        setVal('vc-ir-jpeg-q', ir.vlm_jpeg_quality ?? 90);
        setChk('vc-ir-interrupt', ir.interrupt_active_speech !== false);
        setChk('vc-ir-post-chat', ir.post_to_chat !== false);
        setVal('vc-ir-custom-prompt', ir.custom_prompt || '');

        const pill = document.getElementById('vc-ir-shortcut-pill');
        if (pill && window.HKS_BINDINGS) {
            const combo = window.HKS_BINDINGS.get('vision.instant_read');
            const label = combo ? window.HKS_BINDINGS.formatCombo(combo) : 'UNBOUND';
            pill.innerHTML = `<i class="fas fa-keyboard"></i> HOTKEY: ${label}`;
        }
    };
})();
