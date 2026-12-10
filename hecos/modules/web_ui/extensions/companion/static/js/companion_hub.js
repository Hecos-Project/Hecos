/* hecos/modules/web_ui/extensions/companion/static/js/companion_hub.js
 * Thin compatibility shim: the Central Hub logic is modularly split under static/js/hub/
 * (hub_utils.js, hub_rules.js, hub_journal.js, hub_core.js).
 */
(function () {
    'use strict';
    if (typeof window.companionLoadPanel === 'function') return;
    const files = [
        '/ext/companion/static/js/hub/hub_utils.js',
        '/ext/companion/static/js/hub/hub_rules_bulk.js',
        '/ext/companion/static/js/hub/hub_rules.js',
        '/ext/companion/static/js/hub/hub_journal.js',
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
