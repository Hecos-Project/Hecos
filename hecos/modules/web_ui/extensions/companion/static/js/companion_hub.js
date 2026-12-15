/* hecos/modules/web_ui/extensions/companion/static/js/companion_hub.js
 * Thin compatibility shim: the Central Hub logic is modularly split under static/js/hub/.
 */
(function () {
    'use strict';
    if (typeof window.companionLoadPanel === 'function') return;
    const files = [
        '/ext/companion/static/js/hub/hub_utils.js',
        '/ext/companion/static/js/hub/hub_rules_bulk.js',
        '/ext/companion/static/js/hub/hub_rules.js',
        '/ext/companion/static/js/hub/hub_preset_deps.js',
        '/ext/companion/static/js/hub/hub_preset_bridge.js',
        '/ext/companion/static/js/hub/hub_preset_io.js',
        '/ext/companion/static/js/hub/hub_presets.js',
        '/ext/companion/static/js/hub/hub_event_editor_ui.js',
        '/ext/companion/static/js/hub/hub_event_editor.js',
        '/ext/companion/static/js/hub/hub_journal.js',
        '/ext/companion/static/js/hub/hub_telemetry_lan.js',
        '/ext/companion/static/js/hub/hub_core.js',
    ];
    let chain = Promise.resolve();
    files.forEach((src) => {
        chain = chain.then(() => new Promise((resolve) => {
            const s = document.createElement('script');
            s.src = src;
            s.onload = resolve;
            s.onerror = resolve;
            document.head.appendChild(s);
        }));
    });
})();
