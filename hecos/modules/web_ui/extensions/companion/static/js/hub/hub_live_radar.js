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

    const catState = {}; // catId -> { firing, error, delivered, cooldown, enabled, total, latestHot, latestCd }
    let totEnabled = 0, totRules = 0, totFiring = 0, totCd = 0, totErr = 0;

    Object.keys(rules).forEach((topic) => {
      const r = rules[topic] || {};
      const catId = NS.resolveTopicCategory ? NS.resolveTopicCategory(topic, catalog) : 'other';
      if (!catState[catId]) catState[catId] = { firing: 0, error: 0, delivered: 0, cooldown: 0, enabled: 0, total: 0, latestHot: null, latestCd: null };
      catState[catId].total += 1;
      totRules += 1;
      if (r.enabled) { catState[catId].enabled += 1; totEnabled += 1; }

      const led = document.querySelector(`.cmp-live-led[data-live-led="${CSS.escape(topic)}"]`);
      const pill = document.querySelector(`.cmp-last-fired-pill[data-live-pill="${CSS.escape(topic)}"]`);
      const card = document.querySelector(`.cmp-rule-item[data-topic="${CSS.escape(topic)}"]`);
      const act = byTopic[topic] || null;
      const meta = catalog[topic] || {};
      const labelTxt = (act && act.label) || (NS.pickLocalizedLabel ? NS.pickLocalizedLabel(meta, topic) : (meta.label_en || topic));

      if (card) {
        card.classList.remove('is-live-glow', 'is-live-error');
      }

      const cdRem = act ? Number(act.cooldown_remaining_sec || 0) : 0;
      const inGlow = Boolean(act && act.in_afterglow);
      const st = act ? String(act.last_state || act.state || '') : '';

      if (inGlow && (st === 'firing' || st === 'running')) {
        totFiring += 1;
        catState[catId].firing += 1;
        if (!catState[catId].latestHot || (act.last_ts || 0) >= (catState[catId].latestHot.ts || 0)) {
          catState[catId].latestHot = { label: labelTxt, state: 'firing', text: 'LIVE', ts: act.last_ts || 0 };
        }
      } else if (inGlow && st === 'error') {
        totErr += 1;
        catState[catId].error += 1;
        catState[catId].latestHot = { label: labelTxt, state: 'error', text: 'ERROR', ts: act.last_ts || 0 };
      } else if (inGlow && (st === 'delivered' || st === 'done')) {
        totFiring += 1;
        catState[catId].delivered += 1;
        const durTxt = act.duration_ms ? `${act.duration_ms}ms` : 'sent';
        if (!catState[catId].latestHot || (act.last_ts || 0) >= (catState[catId].latestHot.ts || 0)) {
          catState[catId].latestHot = { label: labelTxt, state: 'delivered', text: durTxt, ts: act.last_ts || 0 };
        }
      } else if (cdRem > 0 && r.enabled) {
        totCd += 1;
        catState[catId].cooldown += 1;
        if (!catState[catId].latestCd || cdRem > (catState[catId].latestCd.cdRem || 0)) {
          catState[catId].latestCd = { label: labelTxt, state: 'cooldown', text: `CD ${cdRem}s`, cdRem };
        }
      }

      if (!led) return;
      led.className = 'cmp-live-led';

      if (inGlow && (st === 'firing' || st === 'running')) {
        led.classList.add('is-firing');
        led.title = `Firing right now (${act.count || 1}x)`;
        if (card) card.classList.add('is-live-glow');
      } else if (inGlow && st === 'error') {
        led.classList.add('is-error');
        led.title = `Error: ${act.reason || 'unknown'}`;
        if (card) card.classList.add('is-live-error');
      } else if (inGlow && (st === 'delivered' || st === 'done')) {
        led.classList.add('is-delivered');
        led.title = `Triggered ${_formatAgo(act.age_ms || 0)} (${act.count || 1}x) · Delivered`;
        if (card) card.classList.add('is-live-glow');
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
          const hitCnt = act.count || 1;
          pill.style.display = 'inline-flex';
          pill.classList.remove('is-error', 'is-cooldown');
          if (inGlow && (st === 'firing' || st === 'running')) {
            pill.textContent = `LIVE · ${hitCnt}×`;
            pill.title = `Firing right now — triggered ${hitCnt} time(s) this session.`;
          } else if (inGlow && st === 'error') {
            pill.classList.add('is-error');
            pill.textContent = `ERROR · ${hitCnt}×`;
            pill.title = `Last trigger failed (${act.reason || 'unknown error'}) — triggered ${hitCnt} time(s) this session.`;
          } else if (cdRem > 0) {
            pill.classList.add('is-cooldown');
            pill.textContent = `CD ${cdRem}s · ${hitCnt}×`;
            pill.title = `Cooldown active (anti-spam): ${cdRem}s remaining before this rule can fire again. Triggered ${hitCnt} time(s) this session.`;
          } else {
            const ago = _formatAgo(act.age_ms || 0);
            pill.textContent = `${ago} · ${hitCnt}×`;
            pill.title = `Last triggered ${ago} — triggered ${hitCnt} time(s) this session.`;
          }
        } else {
          pill.style.display = 'none';
          pill.title = '';
        }
      }
    });

    // Update category header LEDs + inline live ticker pills (between X/Y count and ON/OFF switch)
    Object.keys(catState).forEach((catId) => {
      const cs = catState[catId];
      const grpEl = document.querySelector(`.cmp-cat-group[data-cat-id="${CSS.escape(catId)}"]`);
      const hdrEl = grpEl ? grpEl.querySelector('.cmp-cat-header') : null;
      const cLed = document.querySelector(`.cmp-cat-live-led[data-cat-led="${CSS.escape(catId)}"]`);
      const ticker = document.querySelector(`.cmp-cat-live-ticker[data-cat-ticker="${CSS.escape(catId)}"]`);

      if (hdrEl) {
        hdrEl.classList.toggle('is-cat-glow', cs.firing > 0 || cs.delivered > 0);
        hdrEl.classList.toggle('is-cat-error', cs.error > 0);
      }
      if (cLed) {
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
      }
      if (ticker) {
        const show = cs.latestHot || null;
        if (show) {
          ticker.className = `cmp-cat-live-ticker is-visible is-${show.state}`;
          ticker.textContent = `● ${show.label} · ${show.text}`;
          ticker.title = `${show.label} (${show.text})`;
        } else {
          ticker.className = 'cmp-cat-live-ticker';
          ticker.textContent = '';
          ticker.title = '';
        }
      }
    });

    // Update single-line Live Summary Bar above the toolbar
    const bar = document.getElementById('cmp-live-summary-bar');
    const dot = document.getElementById('cmp-lsb-dot');
    const countsEl = document.getElementById('cmp-lsb-counts');
    const tEl = document.getElementById('cmp-lsb-ticker');
    if (bar && dot && countsEl && tEl) {
      bar.classList.toggle('is-firing', totFiring > 0);
      bar.classList.toggle('is-error', totErr > 0);
      dot.className = 'cmp-lsb-dot' + (totErr > 0 ? ' is-error' : (totFiring > 0 ? ' is-firing' : (totCd > 0 ? ' is-cooldown' : ' is-armed')));
      const parts = [`${totEnabled}/${totRules} armed`];
      if (totFiring > 0) parts.push(`${totFiring} active`);
      if (totCd > 0) parts.push(`${totCd} cd`);
      if (totErr > 0) parts.push(`${totErr} err`);
      countsEl.textContent = parts.join(' · ');
      countsEl.title = `${totEnabled} of ${totRules} rules armed · ${totFiring} firing now · ${totCd} in cooldown (CD = anti-spam wait) · ${totErr} error(s)`;

      const recent = Array.isArray(snap.recent) ? snap.recent : [];
      if (recent.length > 0) {
        const last = recent[0];
        const st = String(last.state || 'delivered').toUpperCase();
        const grp = last.group ? `${last.group} · ` : '';
        const dur = last.duration_ms ? ` (${last.duration_ms}ms)` : '';
        tEl.textContent = `● ${grp}${last.label || last.topic || last.flow_id} · ${st}${dur}`;
        tEl.title = `${last.topic || last.flow_id}${last.summary ? ' — ' + last.summary : ''}`;
      } else {
        tEl.textContent = 'All armed rules are listening in real time';
        tEl.title = '';
      }
    }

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
