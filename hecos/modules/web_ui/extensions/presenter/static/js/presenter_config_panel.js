// Config Presenter Panel Logic (extracted from config_presenter.html)
  var presenterConfig = {};

  async function loadPresenterConfig() {
    try {
      const res = await fetch('/api/ext/presenter/config');
      const data = await res.json();
      if (data.ok) {
        presenterConfig = data.config || {};
        const setChecked = (id, val) => {
          const el = document.getElementById(id);
          if (el) el.checked = !!val;
        };
        const setValue = (id, val) => {
          const el = document.getElementById(id);
          if (el && val !== undefined) el.value = val;
        };

        setChecked('presenter-notifications-enabled', presenterConfig.notifications_enabled !== false);
        setChecked('presenter-search-notifications-enabled', presenterConfig.search_notifications_enabled !== false);
        setValue('presenter-display-mode', presenterConfig.panel_default || 'embedded');
        setValue('presenter-feed-style', presenterConfig.feed_style || 'console');
        setValue('presenter-token-style', presenterConfig.token_style || 'terminal');
        setChecked('presenter-live-commentary', presenterConfig.live_commentary !== false);
        setChecked('presenter-commentary-on-messages', presenterConfig.commentary_on_messages === true);
        setChecked('presenter-commentary-on-search', presenterConfig.commentary_on_search === true);
        setChecked('presenter-allow-commands', presenterConfig.allow_commands === true);
        setChecked('presenter-briefing-on-new-chat', presenterConfig.briefing_on_new_chat !== false);
        setChecked('presenter-install-guides', presenterConfig.install_guide_announcements !== false);
        setChecked('presenter-tip-of-day', presenterConfig.tip_of_day_enabled !== false);
        setValue('presenter-tip-interval', String(presenterConfig.tip_of_day_interval_hours || 24));
        syncQuickModeDropdown();

        // Load Global Presets
        const sRes = await fetch('/api/souls');
        if (sRes.ok) {
          const sData = await sRes.json();
          const select = document.getElementById('presenter-preset-id');
          if (select) {
            select.innerHTML = '<option value="">Use Global Defaults</option>';
            if (sData.souls && Array.isArray(sData.souls)) {
              sData.souls.forEach(soul => {
                const opt = document.createElement('option');
                opt.value = soul.meta.id;
                opt.innerText = soul.meta.name || soul.meta.id;
                select.appendChild(opt);
              });
            }
            if (presenterConfig.voice && presenterConfig.voice.preset_id) {
              select.value = presenterConfig.voice.preset_id;
            }
          }
        }
      }
    } catch (e) {
      console.error("[Presenter] Failed to load config", e);
    }
  }

  function syncQuickModeDropdown() {
    const sel = document.getElementById('presenter-chat-mode');
    if (!sel) return;
    const n = document.getElementById('presenter-notifications-enabled')?.checked === true;
    const c = document.getElementById('presenter-commentary-on-messages')?.checked === true;
    if (!n && !c) sel.value = 'off';
    else if (n && c) sel.value = 'both';
    else if (n) sel.value = 'notifications';
    else sel.value = 'comments';
  }

  function applyPresenterQuickMode(mode) {
    const setEl = (id, val) => { const el = document.getElementById(id); if (el) el.checked = !!val; };
    if (mode === 'off') {
      setEl('presenter-notifications-enabled', false);
      setEl('presenter-commentary-on-messages', false);
    } else if (mode === 'notifications') {
      setEl('presenter-notifications-enabled', true);
      setEl('presenter-commentary-on-messages', false);
    } else if (mode === 'comments') {
      setEl('presenter-notifications-enabled', false);
      setEl('presenter-commentary-on-messages', true);
      setEl('presenter-live-commentary', true);
    } else if (mode === 'both') {
      setEl('presenter-notifications-enabled', true);
      setEl('presenter-commentary-on-messages', true);
      setEl('presenter-live-commentary', true);
    }
    savePresenterConfig();
  }

  async function savePresenterConfig() {
    const isChecked = (id, defVal = true) => {
      const el = document.getElementById(id);
      return el ? el.checked : defVal;
    };
    delete presenterConfig.enabled;
    presenterConfig.notifications_enabled = isChecked('presenter-notifications-enabled', true);
    presenterConfig.search_notifications_enabled = isChecked('presenter-search-notifications-enabled', true);
    presenterConfig.panel_default = document.getElementById('presenter-display-mode')?.value || 'embedded';
    presenterConfig.feed_style = document.getElementById('presenter-feed-style')?.value || 'console';
    presenterConfig.token_style = document.getElementById('presenter-token-style')?.value || 'terminal';
    presenterConfig.live_commentary = isChecked('presenter-live-commentary', true);
    presenterConfig.commentary_on_messages = isChecked('presenter-commentary-on-messages', false);
    presenterConfig.commentary_on_search = isChecked('presenter-commentary-on-search', false);
    presenterConfig.allow_commands = isChecked('presenter-allow-commands', false);
    presenterConfig.briefing_on_new_chat = isChecked('presenter-briefing-on-new-chat', true);
    presenterConfig.install_guide_announcements = isChecked('presenter-install-guides', true);
    presenterConfig.tip_of_day_enabled = isChecked('presenter-tip-of-day', true);
    presenterConfig.tip_of_day_interval_hours = parseInt(document.getElementById('presenter-tip-interval')?.value || '24', 10) || 24;
    delete presenterConfig.chat_mode;
    delete presenterConfig.search_mode;
    syncQuickModeDropdown();

    if (!presenterConfig.voice) presenterConfig.voice = {};
    const presetSelect = document.getElementById('presenter-preset-id');
    if (presetSelect) {
      presenterConfig.voice.preset_id = presetSelect.value;
    }

    try {
      const res = await fetch('/api/ext/presenter/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(presenterConfig)
      });
      const data = await res.json();
      if (data.ok) {
        if (typeof setSaveMsg === 'function') {
            const syncedMsg = (window.I18N && window.I18N.webui_conf_msg_synced) ? window.I18N.webui_conf_msg_synced.replace('✅ ', '✓ ') : '✓ Changes auto-saved';
            setSaveMsg(syncedMsg, 'ok');
            setTimeout(() => {
                const msgEl = document.getElementById('save-msg');
                if (msgEl && msgEl.textContent.includes('auto-saved')) {
                    setSaveMsg('', 'muted');
                }
            }, 3500);
        }

        if (window.Presenter) {
           window.Presenter.setDisplayMode(presenterConfig.panel_default);
           if (typeof window.Presenter.setFeedStyle === 'function') {
               window.Presenter.setFeedStyle(presenterConfig.feed_style, { syncBackend: false });
           }
           if (typeof window.Presenter.setTokenStyle === 'function') {
               window.Presenter.setTokenStyle(presenterConfig.token_style, { syncBackend: false });
           }
        }
      } else {
        if (typeof setSaveMsg === 'function') {
            setSaveMsg('Error saving config: ' + data.error, 'err');
        }
      }
    } catch (e) {
      console.error("[Presenter] Failed to save config", e);
    }
  }

  // Instant search filter for notification types
  function filterPresenterNotificationTypes(query) {
    const q = (query || '').toLowerCase().trim();
    const items = document.querySelectorAll('.presenter-type-item');
    const groups = document.querySelectorAll('.presenter-type-group');
    let visibleCount = 0;

    items.forEach(item => {
      const kw = (item.getAttribute('data-keywords') || '') + ' ' + item.textContent.toLowerCase();
      const match = !q || kw.includes(q);
      item.style.display = match ? 'flex' : 'none';
      if (match) visibleCount++;
    });

    groups.forEach(group => {
      const hasVisible = Array.from(group.querySelectorAll('.presenter-type-item')).some(el => el.style.display !== 'none');
      group.style.display = hasVisible ? 'block' : 'none';
    });

    const countEl = document.getElementById('presenter-types-count');
    if (countEl) {
      countEl.textContent = q ? `${visibleCount} of 19` : '19 types';
    }
  }

  async function triggerPresenterTipNow() {
    try {
      const res = await fetch('/api/ext/presenter/tip-of-day', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ check_due: false })
      });
      const data = await res.json();
      if (data.ok && data.emitted && data.tip) {
        if (typeof window.showToast === 'function') {
          window.showToast(`💡 ${data.tip.module_name}: ${data.tip.text}`, 'info');
        }
      } else if (typeof window.showToast === 'function') {
        window.showToast('No tips available from installed modules yet.', 'warning');
      }
    } catch (e) {
      console.error("[Presenter] Tip of the Day trigger failed", e);
    }
  }

  // Export globally for tab activation handlers
  window.loadPresenterConfig = loadPresenterConfig;
  window.savePresenterConfig = savePresenterConfig;
  window.applyPresenterQuickMode = applyPresenterQuickMode;
  window.filterPresenterNotificationTypes = filterPresenterNotificationTypes;
  window.triggerPresenterTipNow = triggerPresenterTipNow;

  // Hook into the tab display event to load data
  const tabPres = document.getElementById('tab-presenter');
  if (tabPres) {
    tabPres.addEventListener('tab-active', () => {
      loadPresenterConfig();
    });
  }

  // Immediate and delayed execution to ensure controls populate on fragment injection
  loadPresenterConfig();
  setTimeout(loadPresenterConfig, 150);
  setTimeout(loadPresenterConfig, 600);
