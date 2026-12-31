/**
 * Hecos WebUI - System Configuration Logic
 * Handles logging, proxy testing, and system diagnostics.
 */

function populateSystemUI() {
    const c = window.cfg || {};
    const slg = c.logging || {};
    setVal('log-level', slg.level || 'INFO');
    setVal('log-type', slg.message_types || 'both');
    setVal('log-dest', slg.destination || 'console');
    setVal('log-retention', slg.retention || '3_months');
    setVal('log-max-file-mb', slg.max_file_mb ?? 10);
    setCheck('log-error-beeps', slg.ui_error_beeps ?? true);

    const sys = c.system || {};
    setCheck('sys-flask-debug', sys.flask_debug ?? false);
    setCheck('sys-check-local-backend', sys.check_local_backend_on_boot ?? false);
    setCheck('sys-sdk-enabled', sys.sdk_enabled === true);  // default OFF

    // Input History
    const ihist = c.input_history || {};
    setCheck('ihistory-enabled', ihist.enabled ?? true);
    setCheck('ihistory-persist', ihist.persist ?? true);
    setCheck('ihistory-deduplicate', ihist.deduplicate ?? true);
    setVal('ihistory-max-entries', ihist.max_entries ?? 5);
    
    // HTTPS and WebUI config
    const webUiPlug = (c.plugins || {}).WEB_UI || {};
    setCheck('webui-https-enabled', webUiPlug.https_enabled ?? false);
    setCheck('webui-single-window-mode', webUiPlug.single_window_mode ?? true);
    setCheck('webui-strict-internal-backup-auth', webUiPlug.strict_internal_backup_auth ?? true);
    setCheck('webui-require-auth-media', webUiPlug.require_auth_media_endpoints ?? true);
    setCheck('webui-login-rate-limit', webUiPlug.login_rate_limit_enabled ?? true);
    setCheck('webui-trust-proxy-headers', webUiPlug.trust_proxy_headers ?? false);

    // Dashboard config
    const dsb = (c.plugins || {}).DASHBOARD || {};
    setCheck('sys-console-telemetry', dsb.console_telemetry_enabled ?? true);
    setCheck('sys-track-cpu', dsb.console_telemetry_cpu ?? false);
    setCheck('sys-track-ram', dsb.console_telemetry_ram ?? false);
    setCheck('sys-track-vram', dsb.console_telemetry_vram ?? false);
    setCheck('wui-control-room-panel', webUiPlug.control_room_panel ?? true);
    setCheck('wui-control-room-home', webUiPlug.control_room_home ?? true);
    setVal('chatui-welcome-mode', webUiPlug.chatui_welcome_mode || 'hybrid');
    setVal('chatui-cursor-style', webUiPlug.chatui_cursor_style || 'console');
    if (typeof window._updateWelcomeModeDesc === 'function') {
        window._updateWelcomeModeDesc(webUiPlug.chatui_welcome_mode || 'hybrid');
    }
    if (typeof window._updateCursorStylePreview === 'function') {
        window._updateCursorStylePreview(webUiPlug.chatui_cursor_style || 'console');
    }
    setCheck('wui-dcc-new-first', webUiPlug.dcc_new_first ?? true);
    setVal('wui-dcc-highlight-hours', webUiPlug.dcc_new_highlight_hours || 72);
    setCheck('wui-show-msg-save-btn', webUiPlug.chatui_show_msg_save_btn ?? true);
    setCheck('wui-tb-pill-server', webUiPlug.chatui_show_topbar_server_pill ?? true);
    setCheck('wui-tb-pill-backend', webUiPlug.chatui_show_topbar_backend_pill ?? true);
    setCheck('wui-tb-pill-tools', webUiPlug.chatui_show_topbar_tools_pill ?? true);
    setCheck('wui-tb-pill-companion', webUiPlug.chatui_show_topbar_companion_pill ?? true);
    setCheck('wui-tb-pill-vision', webUiPlug.chatui_show_topbar_vision_pill ?? true);
    setVal('wui-export-default-format', webUiPlug.chatui_export_default_format || 'md');
    setCheck('wui-export-quick-save', webUiPlug.chatui_export_quick_save ?? false);
    setCheck('wui-export-include-meta', webUiPlug.chatui_export_include_meta ?? true);
    setCheck('wui-export-include-trace', webUiPlug.chatui_export_include_trace ?? true);
    setCheck('wui-export-include-thinking', webUiPlug.chatui_export_include_thinking ?? false);
    setVal('wui-export-default-dir', webUiPlug.chatui_export_default_dir || '');

    const sysNet = (c.plugins || {}).SYS_NET || {};
    setCheck('sys-proxy-enabled', sysNet.proxy_enabled ?? false);
    if (typeof restoreProxyFields === 'function') {
      restoreProxyFields(sysNet.proxy_url || '');
    } else {
      setVal('sys-proxy-url', sysNet.proxy_url || '');
    }

    const cog = c.cognition || {};
    setCheck('cog-memory-enabled', cog.memory_enabled ?? true);
    setCheck('cog-episodic', cog.episodic_memory ?? true);
    setCheck('cog-clear-restart', cog.clear_on_restart ?? false);
    setCheck('cog-include-thinking', cog.include_thinking_in_history ?? false);
    setCheck('cog-identity', cog.include_identity_context ?? true);
    setCheck('cog-awareness', cog.include_self_awareness ?? true);
    setVal('cog-max-history', cog.max_history_messages ?? 20);

    // RAG Vector Memory fields
    const rag = cog.rag || {};
    setCheck('cog-rag-enabled',      rag.enabled ?? false);
    setCheck('cog-rag-auto-ingest',  rag.auto_ingest_history ?? false);
    setVal('cog-rag-embedder-model', rag.embedder_model || 'all-MiniLM-L6-v2');
    setVal('cog-rag-top-k',          rag.top_k ?? 5);
    setVal('cog-rag-chunk-size',     rag.chunk_size ?? 512);
    setVal('cog-rag-threshold',      rag.similarity_threshold ?? 0.3);

    loadMemoryStatus();
    if (typeof loadRagStatus === 'function') loadRagStatus();
    
    // Auto-init one log window if it doesn't exist - SEQ AFTER REFRSH
    initLogsTab();
}

async function initLogsTab() {
    await refreshLogFiles();
    if (activeLogWindows.length === 0) {
        addLogWindow('LIVE', 'BOTH');
    }
}

function buildSystemPayload() {
    const slg = window.cfg.logging || {};
    const sys = window.cfg.system || {};
    const sln = window.cfg.language || 'en';
    const cog = window.cfg.cognition || {};
    const ihist = window.cfg.input_history || {};

    const wui = window.cfg.plugins?.WEB_UI || {};

    return {
        logging: {
            level: getV('log-level', slg.level || 'INFO'),
            destination: getV('log-dest', slg.destination || 'console'),
            message_types: getV('log-type', slg.message_types || 'both'),
            retention: getV('log-retention', slg.retention || '3_months'),
            max_file_mb: Math.max(1, Math.min(200, parseInt(getV('log-max-file-mb', slg.max_file_mb ?? 10), 10) || 10)),
            ui_error_beeps: getC('log-error-beeps', slg.ui_error_beeps ?? true)
        },
        system: {
            flask_debug: getC('sys-flask-debug', sys.flask_debug ?? false),
            check_local_backend_on_boot: getC('sys-check-local-backend', sys.check_local_backend_on_boot ?? false),
            sdk_enabled: getC('sys-sdk-enabled', sys.sdk_enabled === true)
        },
        language: sln,
        cognition: {
            memory_enabled:          getC('cog-memory-enabled', cog.memory_enabled ?? true),
            episodic_memory:         getC('cog-episodic', cog.episodic_memory ?? true),
            clear_on_restart:        getC('cog-clear-restart', cog.clear_on_restart ?? false),
            include_thinking_in_history: getC('cog-include-thinking', cog.include_thinking_in_history ?? false),
            include_identity_context:getC('cog-identity', cog.include_identity_context ?? true),
            include_self_awareness:  getC('cog-awareness', cog.include_self_awareness ?? true),
            max_history_messages:    parseInt(getV('cog-max-history', cog.max_history_messages)) || 20,
            rag: {
                enabled:              getC('cog-rag-enabled', (cog.rag||{}).enabled ?? false),
                auto_ingest_history:  getC('cog-rag-auto-ingest', (cog.rag||{}).auto_ingest_history ?? false),
                embedder:             'sentence_transformers',
                embedder_model:       getV('cog-rag-embedder-model', (cog.rag||{}).embedder_model || 'all-MiniLM-L6-v2'),
                top_k:                parseInt(getV('cog-rag-top-k', (cog.rag||{}).top_k)) || 5,
                chunk_size:           parseInt(getV('cog-rag-chunk-size', (cog.rag||{}).chunk_size)) || 512,
                chunk_overlap:        (cog.rag||{}).chunk_overlap ?? 64,
                similarity_threshold: parseFloat(getV('cog-rag-threshold', (cog.rag||{}).similarity_threshold)) || 0.3,
                persist_path:         (cog.rag||{}).persist_path || 'memory/vector_store'
            }
        },
        input_history: {
            enabled: getC('ihistory-enabled', ihist.enabled ?? true),
            persist: getC('ihistory-persist', ihist.persist ?? true),
            deduplicate: getC('ihistory-deduplicate', ihist.deduplicate ?? true),
            max_entries: parseInt(getV('ihistory-max-entries', ihist.max_entries)) || 5,
            scope: "per_user"
        },
        plugins: {
            DASHBOARD: {
                console_telemetry_enabled: getC('sys-console-telemetry', (window.cfg.plugins?.DASHBOARD?.console_telemetry_enabled ?? true)),
                console_telemetry_cpu: getC('sys-track-cpu', (window.cfg.plugins?.DASHBOARD?.console_telemetry_cpu ?? false)),
                console_telemetry_ram: getC('sys-track-ram', (window.cfg.plugins?.DASHBOARD?.console_telemetry_ram ?? false)),
                console_telemetry_vram: getC('sys-track-vram', (window.cfg.plugins?.DASHBOARD?.console_telemetry_vram ?? false))
            },

            WEB_UI: {
                https_enabled: getC('webui-https-enabled', wui.https_enabled ?? false),
                single_window_mode: getC('webui-single-window-mode', wui.single_window_mode ?? true),
                strict_internal_backup_auth: getC('webui-strict-internal-backup-auth', wui.strict_internal_backup_auth ?? true),
                require_auth_media_endpoints: getC('webui-require-auth-media', wui.require_auth_media_endpoints ?? true),
                login_rate_limit_enabled: getC('webui-login-rate-limit', wui.login_rate_limit_enabled ?? true),
                trust_proxy_headers: getC('webui-trust-proxy-headers', wui.trust_proxy_headers ?? false),
                control_room_panel: getC('wui-control-room-panel', wui.control_room_panel ?? true),
                control_room_home: getC('wui-control-room-home', wui.control_room_home ?? true),
                chatui_welcome_mode: getV('chatui-welcome-mode', wui.chatui_welcome_mode || 'hybrid'),
                chatui_cursor_style: getV('chatui-cursor-style', getV('agent-cursor-style', wui.chatui_cursor_style || 'console')),
                dcc_new_first: getC('wui-dcc-new-first', wui.dcc_new_first ?? true),
                dcc_new_highlight_hours: parseInt(getV('wui-dcc-highlight-hours', wui.dcc_new_highlight_hours || 72)),
                chatui_show_msg_save_btn: getC('wui-show-msg-save-btn', wui.chatui_show_msg_save_btn ?? true),
                chatui_show_topbar_server_pill: getC('wui-tb-pill-server', wui.chatui_show_topbar_server_pill ?? true),
                chatui_show_topbar_backend_pill: getC('wui-tb-pill-backend', wui.chatui_show_topbar_backend_pill ?? true),
                chatui_show_topbar_tools_pill: getC('wui-tb-pill-tools', wui.chatui_show_topbar_tools_pill ?? true),
                chatui_show_topbar_companion_pill: getC('wui-tb-pill-companion', wui.chatui_show_topbar_companion_pill ?? true),
                chatui_show_topbar_vision_pill: getC('wui-tb-pill-vision', wui.chatui_show_topbar_vision_pill ?? true),
                chatui_export_default_format: getV('wui-export-default-format', wui.chatui_export_default_format || 'md'),
                chatui_export_quick_save: getC('wui-export-quick-save', wui.chatui_export_quick_save ?? false),
                chatui_export_include_meta: getC('wui-export-include-meta', wui.chatui_export_include_meta ?? true),
                chatui_export_include_trace: getC('wui-export-include-trace', wui.chatui_export_include_trace ?? true),
                chatui_export_include_thinking: getC('wui-export-include-thinking', wui.chatui_export_include_thinking ?? false),
                chatui_export_default_dir: getV('wui-export-default-dir', wui.chatui_export_default_dir || '')
            }
        }
    };
}



async function loadMemoryStatus() {
  try {
    const r = await fetch('/api/memory/status');
    const d = await r.json();
    const el = document.getElementById('mem-status-text');
    if (!el) return;
    if (d.ok) {
      const cog = d.cognition || {};
      el.innerHTML = `💬 Messages stored: <strong>${d.total_messages}</strong><br>` +
        `Memory: <strong>${cog.memory_enabled ? 'ON ✅' : 'OFF ❌'}</strong> | ` +
        `Episodic: <strong>${cog.episodic_memory ? 'ON ✅' : 'OFF ❌'}</strong> | ` +
        `Max context: <strong>${cog.max_history_messages}</strong> msgs`;
    } else {
      el.textContent = 'Error: ' + d.error;
    }
  } catch(e) {
    const el = document.getElementById('mem-status-text');
    if (el) el.textContent = 'Error: ' + e.message;
  }
}

async function clearMemoryHistory() {
  const range = document.getElementById('clear-range').value;
  const label = range === 'all' ? 'ALL history' : `history older than ${range} day(s)`;
  
  const msgHtml = `Warning: You are about to delete <b>${label}</b>.<br><br>This cannot be undone. Continue?`;
  
  window.showMemoryConfirm(msgHtml, async () => {
    try {
      const r = await fetch('/api/memory/clear', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ days: range })
      });
      const d = await r.json();
      if (d.ok) { 
        if (window.showToast) window.showToast(d.message, 'success');
        else alert('✅ ' + d.message); 
        loadMemoryStatus(); 
      }
      else {
        if (window.showToast) window.showToast(d.error, 'error');
        else alert('❌ Error: ' + d.error);
      }
    } catch(e) { 
      if (window.showToast) window.showToast(e.message, 'error');
      else alert('❌ Error: ' + e.message); 
    }
  });
}

async function refreshModels(triggerBtn) {
  const btn = (triggerBtn && triggerBtn.nodeType === 1 && triggerBtn.tagName === 'BUTTON') ? triggerBtn : null;
  const oldHtml = btn ? btn.innerHTML : '';
  if (btn) { btn.textContent = '...'; btn.disabled = true; }
  try {
    const res  = await fetch('/api/models/refresh', {method:'POST'});
    const data = await res.json();

    if (data.ok) {
      const ollamaModels = data.ollama_models || [];

      // Pre-populate sysOptions BEFORE initAll runs, so populateBackendUI()
      // (called by populateUI inside initAll) sees the correct model list.
      window.sysOptions = window.sysOptions || {};
      window.sysOptions.ollama_models = ollamaModels;
      if (window.cfg && window.cfg.backend && window.cfg.backend.ollama) {
        const avail = {};
        ollamaModels.forEach((m, i) => { avail[String(i + 1)] = m; });
        window.cfg.backend.ollama.available_models = avail;
      }
      if (typeof window.invalidateRichModelsCache === 'function') {
        window.invalidateRichModelsCache();
      }
      if (data.cloud_models) {
        window.sysOptions.cloud_models = data.cloud_models;
        window.sysOptions.all_cloud = Object.values(data.cloud_models).flat();
      }

      // Show feedback
      if (ollamaModels.length > 0) {
        if (window.showToast) window.showToast(`✅ ${ollamaModels.length} models loaded`, 'success');
      } else {
        if (window.showToast) window.showToast('⚠️ No Ollama models found. Is Ollama running?', 'warning');
      }

      // Now run initAll — populateBackendUI will use the sysOptions we just set
      if (typeof initAll === 'function') await initAll();

    } else {
      if (window.showToast) window.showToast('Refresh failed', 'error');
    }
  } catch(e) {
    alert("Refresh failed: " + e);
  } finally {
    if (btn) { btn.innerHTML = oldHtml; btn.disabled = false; }
  }
}


function escapeHtml(text) {
  const map = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' };
  return (text || '').replace(/[&<>"']/g, m => map[m]);
}

window.clearInputHistory = async function() {
  if (!confirm("Are you sure you want to clear your input history?")) return;
  
  // Clear WebUI storage
  localStorage.removeItem('hecos_ih');
  sessionStorage.removeItem('hecos_ih');
  if (window._ihIndex !== undefined) window._ihIndex = -1;
  
  // Also clear CLI history via an API (TODO if we add a dedicated endpoint, else just silently ignore)
  // For now we don't have the API, but we'll try to call a new lightweight one that we'll add
  try {
    const r = await fetch('/hecos/config/clear-cli-history', {method: 'POST'});
    if (r.ok) {
        showSaveMsg("History cleared successfully.", "success");
    } else {
        showSaveMsg("Browser history cleared. (CLI sync failed)", "warning");
    }
  } catch(e) {
    showSaveMsg("Browser history cleared.", "success");
  }
};

// Exports for Global Scope
window.populateSystemUI = populateSystemUI;
window.buildSystemPayload = buildSystemPayload;
window.loadMemoryStatus = loadMemoryStatus;
window.showMemoryConfirm = function(msgHtml, onConfirm) {
  const modal = document.getElementById('memory-confirm-modal');
  const textEl = document.getElementById('memory-confirm-modal-text');
  const yesBtn = document.getElementById('memory-confirm-modal-yes');
  if (modal && textEl && yesBtn) {
    textEl.innerHTML = msgHtml;
    modal.style.display = 'flex';
    yesBtn.onclick = function() {
      modal.style.display = 'none';
      onConfirm();
    };
  } else {
    // Fallback if modal HTML isn't added
    const plainMsg = msgHtml.replace(/<[^>]+>/g, '').replace(/&#39;/g, "'").replace(/&quot;/g, '"');
    if (confirm(plainMsg)) onConfirm();
  }
};

window.clearMemoryHistory = clearMemoryHistory;
window.refreshModels = refreshModels;
// RAG functions (defined in config_memory.html script block)
if (typeof loadRagStatus    !== 'undefined') window.loadRagStatus    = loadRagStatus;
if (typeof ragIngestText    !== 'undefined') window.ragIngestText    = ragIngestText;
if (typeof ragIngestFile    !== 'undefined') window.ragIngestFile    = ragIngestFile;
if (typeof ragTestSearch    !== 'undefined') window.ragTestSearch    = ragTestSearch;
if (typeof ragWipe          !== 'undefined') window.ragWipe          = ragWipe;
if (typeof ragDeleteSource  !== 'undefined') window.ragDeleteSource  = ragDeleteSource;

// Safely bridge Log Engine functions if they exist
if (typeof startLogStream !== 'undefined') window.startLogStream = startLogStream;
if (typeof addLogWindow !== 'undefined') window.addLogWindow = addLogWindow;
if (typeof removeLogWindow !== 'undefined') window.removeLogWindow = removeLogWindow;
if (typeof updateWindowSource !== 'undefined') window.updateWindowSource = updateWindowSource;
if (typeof updateWindowLevel !== 'undefined') window.updateWindowLevel = updateWindowLevel;
if (typeof updateLogGridLayout !== 'undefined') window.updateLogGridLayout = updateLogGridLayout;
if (typeof clearWindow !== 'undefined') window.clearWindow = clearWindow;
if (typeof clearAllLogWindows !== 'undefined') window.clearAllLogWindows = clearAllLogWindows;
if (typeof refreshLogFiles !== 'undefined') window.refreshLogFiles = refreshLogFiles;

window.rotateAndPruneLogsNow = async function () {
  const btn = document.getElementById('btn-rotate-logs-now');
  const st = document.getElementById('log-rotate-status');
  const retention = (document.getElementById('log-retention') || {}).value || '3_months';
  const maxMb = parseInt((document.getElementById('log-max-file-mb') || {}).value || '10', 10) || 10;
  if (btn) btn.disabled = true;
  if (st) st.textContent = 'Rotating...';
  try {
    const res = await fetch('/api/logs/rotate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ retention, max_file_mb: maxMb, force: true }),
    });
    const data = await res.json();
    if (res.ok && data.ok) {
      const msg = `Rotated ${data.rotated_count || 0} file(s), pruned ${data.pruned_count || 0} old archive(s) (${data.freed_mb || 0} MB freed).`;
      if (st) st.textContent = msg;
      if (typeof window.showToast === 'function') window.showToast(msg, 'success');
      if (typeof window.refreshLogFiles === 'function') window.refreshLogFiles();
    } else {
      const err = (data && data.error) || 'Rotation failed';
      if (st) st.textContent = err;
      if (typeof window.showToast === 'function') window.showToast(err, 'error');
    }
  } catch (err) {
    if (st) st.textContent = String(err);
  } finally {
    if (btn) btn.disabled = false;
  }
};
