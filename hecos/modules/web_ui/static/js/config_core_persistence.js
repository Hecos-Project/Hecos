/**
 * config_core_persistence.js
 * saveConfig — persists all config sections to the backend APIs.
 * Depends on: config_core_utils.js (setSaveMsg), config_mapper.js (buildPayload, buildAgentPayload)
 */

async function saveConfig(silent = false) {
  if (isInitialLoading) return;
  // Guard: buildPayload lives in config_mapper.js (Phase 2 script).
  // If mappers aren't loaded yet, silently skip — no data loss since no panel is open yet.
  if (typeof buildPayload !== 'function') return;
  if (!silent) setSaveMsg(I18N.msg_saving || 'Saving...', 'muted');
  try {
    const repoUiEl = document.getElementById('hpm-settings-repos-list') || document.getElementById('hpm-settings-repos-text');
    if (repoUiEl && typeof window.hpmSaveRepositoriesSettings === 'function') {
      try { await window.hpmSaveRepositoriesSettings(true); } catch (_) {}
    }

    const _sanitizeHpmRepos = (repos) => Array.isArray(repos)
      ? repos.map(r => (r && typeof r === 'object') ? { name: r.name || '', url: r.url || '' } : r)
      : repos;

    if (window.cfg) {
      if (window._hpmRepositories) {
        window.cfg.hpm = window.cfg.hpm || {};
        window.cfg.hpm.repositories = _sanitizeHpmRepos(window._hpmRepositories);
      }
      if (window._hpmActiveRepoUrl) {
        window.cfg.hpm = window.cfg.hpm || {};
        window.cfg.hpm.store_catalog_url = window._hpmActiveRepoUrl;
      }
      if (window._hpmRestartMode) {
        window.cfg.hpm = window.cfg.hpm || {};
        window.cfg.hpm.restart_mode = window._hpmRestartMode;
      }
      if (window.cfg.hpm) {
        delete window.cfg.hpm.github_token;
        delete window.cfg.hpm.repo_tokens;
        if (Array.isArray(window.cfg.hpm.repositories)) {
          window.cfg.hpm.repositories = _sanitizeHpmRepos(window.cfg.hpm.repositories);
        }
      }
    }

    const payload = buildPayload();
    if (payload.hpm) {
      delete payload.hpm.github_token;
      delete payload.hpm.repo_tokens;
      if (Array.isArray(payload.hpm.repositories)) {
        payload.hpm.repositories = _sanitizeHpmRepos(payload.hpm.repositories);
      }
    }
    payload._force_restart = !silent;

    const hasAudioLoaded = !!(window.audioConfig && typeof window.audioConfig === 'object' && Object.keys(window.audioConfig).length > 0);
    const audioPayload = (hasAudioLoaded && typeof buildAudioPayload === 'function') ? buildAudioPayload() : null;
    const mediaPayload = (typeof buildMediaPayload === 'function') ? buildMediaPayload() : {};

    const resCfg = await fetch('/hecos/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const data = await resCfg.json();

    let audData = { ok: true };
    if (audioPayload) {
      const resAud = await fetch('/api/audio/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(audioPayload)
      });
      audData = await resAud.json();
    }

    const resMed = await fetch('/hecos/api/config/media', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(mediaPayload)
    });
    const medData = await resMed.json();

    const agentPayload = (typeof buildAgentPayload === 'function') ? buildAgentPayload() : {};
    const resAgent = await fetch('/hecos/config/agent', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(agentPayload.agent || {})
    });
    const agentData = await resAgent.json();
    const visionPayload = (typeof buildVisionPayload === 'function') ? buildVisionPayload() : {};
    const resVision = await fetch('/hecos/config/vision', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(visionPayload.vision || {})
    });
    const visionData = await resVision.json();

    if (data.ok && audData.ok && medData.ok && agentData.ok && (visionData.ok !== false)) {
      window.cfg        = payload;
      if (audioPayload) {
          window.audioConfig = audioPayload;
          try { if (typeof audioConfig !== 'undefined') audioConfig = audioPayload; } catch (_) {}
      }
      // CRITICAL: update mediaConfig immediately so the next save cycle reads fresh data
      // and doesn't fall back to stale defaults for Image Gen fields.
      if (mediaPayload && typeof mediaPayload === 'object') {
          window.mediaConfig = mediaPayload;
      }
      if (window.cfg.agent) window.cfg.agent = agentPayload.agent;
      if (typeof window.broadcastAgentConfig === 'function' && agentPayload.agent) {
          window.broadcastAgentConfig(agentPayload.agent);
      }
      if (window.cfg.vision) window.cfg.vision = visionPayload.vision;

      if (typeof window.broadcastChatUiConfig === 'function' && payload?.plugins?.WEB_UI) {
          window.broadcastChatUiConfig({
              chatui_welcome_mode: payload.plugins.WEB_UI.chatui_welcome_mode,
              chatui_cursor_style: payload.plugins.WEB_UI.chatui_cursor_style,
              dcc_new_first: payload.plugins.WEB_UI.dcc_new_first,
              dcc_new_highlight_hours: payload.plugins.WEB_UI.dcc_new_highlight_hours,
              persisted: true
          });
      }

      if (!silent) {
          setSaveMsg(I18N.msg_saved || 'Saved', 'ok');

          if (typeof isRestartNeeded === 'function' && isRestartNeeded()) {
            const reboot = confirm("Hai modificato parametri critici (Porte/HTTPS). Vuoi riavviare Hecos ora per applicare i cambiamenti?\n\n(Altrimenti dovrai riavviare manualmente dopo il salvataggio)");
            if (reboot) {
              rebootSystem();
              return;
            }
          }
      } else {
          const syncedMsg = (I18N.webui_conf_msg_synced || '✓ Changes auto-saved').replace('✅ ', '✓ ');
          setSaveMsg(syncedMsg, 'ok');
          document.querySelectorAll('.save-reset').forEach(el => {
              if (el.type === 'checkbox') el.checked = false;
          });
          setTimeout(() => {
              const msgEl = document.getElementById('save-msg');
              if (msgEl && msgEl.textContent.includes('auto-saved')) {
                  setSaveMsg('', 'muted');
              }
          }, 3500);
      }
    } else {
      setSaveMsg('Error saving config.', 'err');
    }
  } catch (e) {
    setSaveMsg('Fetch error: ' + e, 'err');
  }
}

window.saveConfig = saveConfig;
