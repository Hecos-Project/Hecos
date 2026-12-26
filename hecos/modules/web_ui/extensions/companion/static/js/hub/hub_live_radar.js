/* hecos/modules/web_ui/extensions/companion/static/js/hub/hub_live_radar.js
 * Wires live activity LEDs & "last fired" pills inside Proactive Companion's
 * Event Rules Matrix and listens for cross-tab Flows <-> Companion toggles.
 */
(function () {
  'use strict';
  const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

  let _pollTimer = null;

  function _formatAgo(ms) {
    const s = Math.max(0, Math.floor(ms / 1000));
    if (s < 5) return 'now';
    if (s < 60) return `${s}s ago`;
    const m = Math.floor(s / 60);
    if (m < 60) return `${m}m ago`;
    return `${Math.floor(m / 60)}h ago`;
  }

  function applyActivityToRulesMatrix(snap) {
    if (!snap || typeof snap !== 'object') return;
    const byTopic = snap.by_topic || {};
    const cfg = NS.getConfig && NS.getConfig();
    const rules = (cfg && cfg.rules) || {};
    const catalog = (NS.getCatalog && NS.getCatalog()) || {};
    const categories = (NS.getCategories && NS.getCategories()) || {};

    const catState = {}; // catId -> { firing, error, enabled, total }

    Object.keys(rules).forEach((topic) => {
      const r = rules[topic] || {};
      const catId = NS.resolveTopicCategory ? NS.resolveTopicCategory(topic, catalog) : 'other';
      if (!catState[catId]) catState[catId] = { firing: 0, error: 0, delivered: 0, enabled: 0, total: 0 };
      catState[catId].total += 1;
      if (r.enabled) catState[catId].enabled += 1;

      const led = document.querySelector(`.cmp-live-led[data-live-led="${CSS.escape(topic)}"]`);
      const pill = document.querySelector(`.cmp-last-fired-pill[data-live-pill="${CSS.escape(topic)}"]`);
      const card = document.querySelector(`.cmp-rule-item[data-topic="${CSS.escape(topic)}"]`);
      const act = byTopic[topic] || null;

      if (card) {
        card.classList.remove('is-live-glow', 'is-live-error');
      }
      if (!led) return;

      led.className = 'cmp-live-led';
      const cdRem = act ? Number(act.cooldown_remaining_sec || 0) : 0;
      const inGlow = Boolean(act && act.in_afterglow);
      const st = act ? String(act.last_state || act.state || '') : '';

      if (inGlow && (st === 'firing' || st === 'running')) {
        led.classList.add('is-firing');
        led.title = `Firing right now (${act.count || 1}x)`;
        if (card) card.classList.add('is-live-glow');
        catState[catId].firing += 1;
      } else if (inGlow && st === 'error') {
        led.classList.add('is-error');
        led.title = `Error: ${act.reason || 'unknown'}`;
        if (card) card.classList.add('is-live-error');
        catState[catId].error += 1;
      } else if (inGlow && (st === 'delivered' || st === 'done')) {
        led.classList.add('is-delivered');
        led.title = `Triggered ${_formatAgo(act.age_ms || 0)} (${act.count || 1}x) · Delivered`;
        if (card) card.classList.add('is-live-glow');
        catState[catId].delivered += 1;
      } else if (inGlow && st === 'suppressed') {
        led.classList.add('is-suppressed');
        led.title = `Suppressed (${act.reason || 'policy'})`;
      } else if (!r.enabled) {
        led.title = 'Disabled (Off)';
      } else if (cdRem > 0) {
        led.classList.add('is-cooldown');
        led.title = `Armed · Cooldown ${cdRem}s remaining`;
      } else {
        led.classList.add('is-armed');
        led.title = act
          ? `Armed · Last: ${_formatAgo(act.age_ms || 0)} (${act.count || 1}x · ${st})`
          : 'Armed — waiting for trigger';
      }

      if (pill) {
        if (act) {
          pill.style.display = 'inline-flex';
          pill.classList.remove('is-error', 'is-cooldown');
          if (inGlow && (st === 'firing' || st === 'running')) {
            pill.textContent = `LIVE · ${act.count || 1}×`;
          } else if (inGlow && st === 'error') {
            pill.classList.add('is-error');
            pill.textContent = `ERROR · ${act.count || 1}×`;
          } else if (cdRem > 0) {
            pill.classList.add('is-cooldown');
            pill.textContent = `CD ${cdRem}s · ${act.count || 1}×`;
          } else {
            pill.textContent = `${_formatAgo(act.age_ms || 0)} · ${act.count || 1}×`;
          }
        } else {
          pill.style.display = 'none';
        }
      }
    });

    // Update category header LEDs
    Object.keys(catState).forEach((catId) => {
      const cs = catState[catId];
      const cLed = document.querySelector(`.cmp-cat-live-led[data-cat-led="${CSS.escape(catId)}"]`);
      if (!cLed) return;
      cLed.className = 'cmp-cat-live-led';
      if (cs.error > 0) {
        cLed.classList.add('is-error');
        cLed.title = `${cs.error} error(s) in category`;
      } else if (cs.firing > 0) {
        cLed.classList.add('is-firing');
        cLed.title = `${cs.firing} rule(s) firing now`;
      } else if (cs.delivered > 0) {
        cLed.classList.add('is-delivered');
        cLed.title = `${cs.delivered} rule(s) just triggered`;
      } else if (cs.total > 0 && cs.enabled === cs.total) {
        cLed.classList.add('is-armed');
        cLed.title = `${cs.enabled}/${cs.total} armed`;
      } else if (cs.enabled > 0) {
        cLed.classList.add('is-partial');
        cLed.title = `${cs.enabled}/${cs.total} armed`;
      } else {
        cLed.title = `0/${cs.total} armed`;
      }
    });

    if (window.HecosLiveRadar && typeof window.HecosLiveRadar.update === 'function') {
      window.HecosLiveRadar.update(snap);
    }
  }

  async function refreshActivity() {
    if (!document.getElementById('tab-companion')) return;
    try {
      const res = await fetch('/api/ext/companion/activity', { cache: 'no-store' });
      if (!res.ok) return;
      const d = await res.json();
      if (d && d.ok) applyActivityToRulesMatrix(d);
    } catch (_) {}
  }

  function bindCrossTabSync() {
    if (window._cmpFlowsCrossSyncBound) return;
    window._cmpFlowsCrossSyncBound = true;
    try {
      if (typeof BroadcastChannel !== 'undefined') {
        const ch = new BroadcastChannel('hecos_companion_sync');
        ch.onmessage = (ev) => {
          if (ev && ev.data && ev.data.type === 'rules_changed' && ev.data.source === 'flows') {
            if (typeof window.companionLoadConfig === 'function') window.companionLoadConfig();
          }
        };
      }
    } catch (_) {}
  }

  function bindSSE() {
    window._hecosSSEHandlers = window._hecosSSEHandlers || {};
    const prev = window._hecosSSEHandlers['companion_activity'];
    window._hecosSSEHandlers['companion_activity'] = function (ev) {
      if (typeof prev === 'function') {
        try { prev(ev); } catch (_) {}
      }
      setTimeout(refreshActivity, 80);
    };
  }

  NS.refreshLiveActivity = refreshActivity;

  function boot() {
    bindCrossTabSync();
    bindSSE();
    refreshActivity();
    if (!_pollTimer) {
      _pollTimer = setInterval(() => {
        const tab = document.getElementById('tab-companion');
        if (tab && (tab.classList.contains('active') || tab.style.display !== 'none')) {
          refreshActivity();
        }
      }, 3000);
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
