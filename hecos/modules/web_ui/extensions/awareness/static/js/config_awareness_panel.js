// Config Awareness Panel Logic (extracted from config_awareness.html)
(function() {
  var _awTrustedSet = new Set();
  var _awDefaults = {};

  function showAwStatus(text, isErr) {
    const el = document.getElementById('aw-save-status');
    if (!el) return;
    el.style.display = 'block';
    el.style.color = isErr ? '#ef4444' : 'var(--accent, #66fcf1)';
    el.textContent = text;
    clearTimeout(window._awStatusTimer);
    window._awStatusTimer = setTimeout(() => { el.style.display = 'none'; }, 3200);
  }

  window.awUpdateBoxStates = function() {
    const injectOn = document.getElementById('aw-inject-hint')?.checked !== false;
    const routingOn = document.getElementById('aw-routing-override-enabled')?.checked !== false;
    const rulesOn = injectOn && (document.getElementById('aw-prompt-rules-enabled')?.checked !== false);
    const masterGuardsOn = document.getElementById('aw-guards-master-enabled')?.checked !== false;

    const toggleDisabledClass = (boxId, active) => {
      const box = document.getElementById(boxId);
      if (box) box.classList.toggle('is-disabled', !active);
    };

    toggleDisabledClass('aw-box-routing', routingOn);
    toggleDisabledClass('aw-box-prompt-rules', rulesOn);
    toggleDisabledClass('aw-box-guard-install', masterGuardsOn && document.getElementById('aw-guard-fake-install-enabled')?.checked !== false);
    toggleDisabledClass('aw-box-guard-store', masterGuardsOn && document.getElementById('aw-guard-store-query-enabled')?.checked !== false);
  };

  function renderRepos(repos) {
    const wrap = document.getElementById('aw-repo-list');
    if (!wrap) return;
    if (!repos || !repos.length) {
      wrap.innerHTML = '<div style="font-size:0.86em; color:var(--muted);">No repositories configured.</div>';
      return;
    }
    wrap.innerHTML = repos.map((r) => {
      const safeName = String(r.name || '').replace(/"/g, '&quot;');
      const isTrusted = _awTrustedSet.has(r.name);
      const stateBadge = r.offline_cached
        ? `<span class="aw-badge aw-badge-warn">Offline Cache (${r.package_count || 0} pkgs)</span>`
        : `<span class="aw-badge aw-badge-ok">Online (${r.package_count || 0} pkgs)</span>`;
      return `
        <div class="aw-repo-item">
          <div style="min-width:0; flex:1;">
            <div style="font-weight:700; font-size:0.92em; display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
              <span>${r.name}</span>
              ${stateBadge}
            </div>
            <div style="font-size:0.78em; color:var(--muted); font-family:monospace; word-break:break-all; margin-top:3px;">${r.url}</div>
          </div>
          <div style="display:flex; align-items:center; gap:9px; white-space:nowrap;">
            <span style="font-size:0.83em; font-weight:600;">Trusted for Auto-Install</span>
            <label class="switch is-small" style="margin:0;">
              <input type="checkbox" class="aw-trust-checkbox" data-repo-name="${safeName}" ${isTrusted ? 'checked' : ''} onchange="window.awToggleTrustedRepo(this)">
              <span class="slider"></span>
            </label>
          </div>
        </div>
      `;
    }).join('');
  }

  window.awToggleTrustedRepo = function(cb) {
    const rName = cb.getAttribute('data-repo-name');
    if (!rName) return;
    if (cb.checked) _awTrustedSet.add(rName);
    else _awTrustedSet.delete(rName);
    window.awSaveConfig();
  };

  window.awResetDefault = function(section) {
    if (!_awDefaults) return;
    const map = {
      routing: ['aw-routing-override-prompt', 'aw-routing-override-enabled', 'routing_override_prompt'],
      prompt_rules: ['aw-prompt-rules-prompt', 'aw-prompt-rules-enabled', 'prompt_rules_directive'],
      guard_fake_install: ['aw-guard-fake-install-prompt', 'aw-guard-fake-install-enabled', 'guard_fake_install_prompt'],
      guard_store_query: ['aw-guard-store-query-prompt', 'aw-guard-store-query-enabled', 'guard_store_query_prompt'],
    };
    const entry = map[section];
    if (!entry) return;
    const [taId, cbId, defKey] = entry;
    if (_awDefaults[defKey] !== undefined) {
      const ta = document.getElementById(taId);
      const cb = document.getElementById(cbId);
      if (ta) ta.value = _awDefaults[defKey];
      if (cb) cb.checked = true;
      window.awUpdateBoxStates();
      window.awSaveConfig();
    }
  };

  window.awLoadPanel = async function() {
    try {
      const [cfgRes, ovRes] = await Promise.all([
        fetch('/api/ext/awareness/config', { cache: 'no-store' }),
        fetch('/api/ext/awareness/overview?network=0', { cache: 'no-store' })
      ]);
      const cfgData = await cfgRes.json();
      const ovData = await ovRes.json();

      if (cfgData.defaults) {
        _awDefaults = cfgData.defaults;
      }

      if (cfgData.ok && cfgData.config) {
        const c = cfgData.config;
        document.getElementById('aw-acquisition-mode').value = c.acquisition_mode || 'ask_approval';
        document.getElementById('aw-enable-disabled-mode').value = c.auto_enable_disabled_packages || 'ask_approval';
        document.getElementById('aw-ttl-minutes').value = c.catalog_sync_ttl_minutes || 60;
        document.getElementById('aw-inject-hint').checked = c.inject_prompt_hint !== false;
        document.getElementById('aw-enable-spotlight').checked = c.enable_store_spotlight !== false;
        document.getElementById('aw-boot-updates').checked = c.background_update_check_on_boot !== false;

        document.getElementById('aw-routing-override-enabled').checked = c.routing_override_enabled !== false;
        document.getElementById('aw-routing-override-prompt').value = c.routing_override_prompt ?? (_awDefaults.routing_override_prompt || '');
        document.getElementById('aw-prompt-rules-enabled').checked = c.prompt_rules_directive_enabled !== false;
        document.getElementById('aw-prompt-rules-prompt').value = c.prompt_rules_directive ?? (_awDefaults.prompt_rules_directive || '');

        document.getElementById('aw-guards-master-enabled').checked = c.anti_hallucination_guards_enabled !== false;
        document.getElementById('aw-guard-fake-install-enabled').checked = c.guard_fake_install_enabled !== false;
        document.getElementById('aw-guard-fake-install-prompt').value = c.guard_fake_install_prompt ?? (_awDefaults.guard_fake_install_prompt || '');
        document.getElementById('aw-guard-store-query-enabled').checked = c.guard_store_query_enabled !== false;
        document.getElementById('aw-guard-store-query-prompt').value = c.guard_store_query_prompt ?? (_awDefaults.guard_store_query_prompt || '');

        _awTrustedSet = new Set(Array.isArray(c.trusted_repositories) ? c.trusted_repositories : []);
        window.awUpdateBoxStates();
      }

      if (ovData.ok) {
        const counts = ovData.counts || {};
        document.getElementById('aw-stat-repos').textContent = counts.repositories ?? 0;
        document.getElementById('aw-stat-active').textContent = counts.installed_active ?? 0;
        document.getElementById('aw-stat-disabled').textContent = counts.installed_disabled ?? 0;
        document.getElementById('aw-stat-available').textContent = counts.available_uninstalled ?? 0;
        document.getElementById('aw-stat-updates').textContent = counts.updates_available ?? 0;
        renderRepos(ovData.repositories || []);
      }
    } catch (err) {
      showAwStatus('Failed loading Awareness settings: ' + err, true);
    }
  };

  window.awSaveConfig = async function() {
    const payload = {
      acquisition_mode: document.getElementById('aw-acquisition-mode').value,
      auto_enable_disabled_packages: document.getElementById('aw-enable-disabled-mode').value,
      catalog_sync_ttl_minutes: parseInt(document.getElementById('aw-ttl-minutes').value || '60', 10),
      inject_prompt_hint: document.getElementById('aw-inject-hint').checked,
      enable_store_spotlight: document.getElementById('aw-enable-spotlight').checked,
      background_update_check_on_boot: document.getElementById('aw-boot-updates').checked,
      trusted_repositories: Array.from(_awTrustedSet),
      routing_override_enabled: document.getElementById('aw-routing-override-enabled').checked,
      routing_override_prompt: document.getElementById('aw-routing-override-prompt').value,
      prompt_rules_directive_enabled: document.getElementById('aw-prompt-rules-enabled').checked,
      prompt_rules_directive: document.getElementById('aw-prompt-rules-prompt').value,
      anti_hallucination_guards_enabled: document.getElementById('aw-guards-master-enabled').checked,
      guard_fake_install_enabled: document.getElementById('aw-guard-fake-install-enabled').checked,
      guard_fake_install_prompt: document.getElementById('aw-guard-fake-install-prompt').value,
      guard_store_query_enabled: document.getElementById('aw-guard-store-query-enabled').checked,
      guard_store_query_prompt: document.getElementById('aw-guard-store-query-prompt').value
    };
    try {
      const res = await fetch('/api/ext/awareness/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (res.ok && data.ok) {
        showAwStatus('✓ Ecosystem Self-Awareness settings & guards saved.', false);
      } else {
        showAwStatus('Error: ' + (data.error || 'Save failed'), true);
      }
    } catch (err) {
      showAwStatus('Error saving config: ' + err, true);
    }
  };

  window.awSyncNow = async function(btn) {
    const origHtml = btn ? btn.innerHTML : '';
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Syncing...';
    }
    try {
      const res = await fetch('/api/ext/awareness/sync', { method: 'POST' });
      const data = await res.json();
      if (res.ok && data.ok) {
        const counts = data.counts || {};
        document.getElementById('aw-stat-repos').textContent = counts.repositories ?? 0;
        document.getElementById('aw-stat-active').textContent = counts.installed_active ?? 0;
        document.getElementById('aw-stat-disabled').textContent = counts.installed_disabled ?? 0;
        document.getElementById('aw-stat-available').textContent = counts.available_uninstalled ?? 0;
        document.getElementById('aw-stat-updates').textContent = counts.updates_available ?? 0;
        renderRepos(data.repositories || []);
        showAwStatus('✓ Synchronized all configured repositories.', false);
      } else {
        showAwStatus('Sync warning: ' + (data.error || 'Unknown error'), true);
      }
    } catch (err) {
      showAwStatus('Sync failed: ' + err, true);
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.innerHTML = origHtml;
      }
    }
  };

  window.awLoadPanel();
})();
