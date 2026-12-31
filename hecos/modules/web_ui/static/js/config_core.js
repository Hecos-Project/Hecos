/**
 * config_core.js — Entry Point / Orchestrator
 *
 * Declares all shared global state and wires up top-level event listeners.
 * All domain logic is delegated to sub-modules loaded before this file:
 *
 *   config_core_utils.js       → fetchWithTimeout, setSaveMsg, setSpanText, rebootSystem, escapeHtml
 *   config_core_init.js        → initAll, mergeRegistry, loadUIState, saveUIState
 *   config_core_navigation.js  → showTab, _loadPanel, setViewMode, toggleCategory, setCategoryFilter
 *   config_core_hub.js         → renderConfigHub, renderFilterTabs, injectIconsInPanel
 *   config_core_persistence.js → saveConfig
 *   config_core_status.js      → refreshStatus
 *
 * Load order in index.html must match the dependency chain above:
 *   ...sub-modules... → config_core.js (this file, last)
 */

// ── Shared Global State ────────────────────────────────────────────────────────
window.cfg         = window.cfg || {};
window.sysOptions  = window.sysOptions || {};
let audioDevices   = null;
let audioConfig    = null;
let mediaConfig    = null;
let isInitialLoading = false;

const I18N = window.I18N || {};
let configRegistry = {};
let uiState = {
    collapsedCategories: []
};

// View / navigation state (default: Wall View)
const _savedHubView = (() => {
    try { return localStorage.getItem('hecos-config-view'); } catch (_) { return null; }
})();
let viewMode = (_savedHubView === 'tabs' || _savedHubView === 'wall') ? _savedHubView : 'wall';
window.viewMode = viewMode;
const navType   = window.performance?.getEntriesByType("navigation")[0]?.type;
const isRefresh = navType === 'reload';
let rawHash = window.location.hash.substring(1);
if (rawHash && rawHash.startsWith('tab-')) rawHash = rawHash.slice(4);
// Direct URL hash (e.g. #packages from Sidebar / F1) always wins;
// Topbar "Hub" (/hecos/config/ui without hash) opens Central Hub cleanly instead of stale sessionStorage.
let activeTab = rawHash
    || (isRefresh ? (sessionStorage.getItem('hecos-config-tab') || 'welcome') : 'welcome');
const _savedCatFilter = sessionStorage.getItem('hecos-config-filter') || 'ALL';
window.activeCategoryFilter = (_savedCatFilter === 'ALL' || !_savedCatFilter)
    ? (_savedCatFilter || 'ALL')
    : ((typeof window.normalizeHubCategory === 'function') ? window.normalizeHubCategory(_savedCatFilter) : _savedCatFilter);
window.activeTypeFilter = sessionStorage.getItem('hecos-config-type-filter') || 'ALL';

// Lazy panel cache — shared with _loadPanel (config_core_navigation.js)
const _panelCache    = {};  // panelId → true
const _panelFetching = {};  // panelId → Promise (prevents duplicate fetches)
// Expose on window so progressive hydration can check cache state from navigation.js
window._panelCache    = _panelCache;
window._panelFetching = _panelFetching;
// NOTE: Do NOT add window._loadPanel here — _loadPanel is a top-level function
// declaration in config_core_navigation.js and is already on window. Creating
// a wrapper here would cause infinite recursion (wrapper calls itself).

// ── Global Exports ─────────────────────────────────────────────────────────────
// (sub-modules export their own functions; list remaining core ones here)
window.initAll            = initAll;
window.showTab            = showTab;
window.setViewMode        = setViewMode;
window.getViewMode        = () => window.viewMode || viewMode || 'wall';
window.renderConfigHub    = renderConfigHub;
window.renderFilterTabs   = renderFilterTabs;
window.setCategoryFilter  = setCategoryFilter;
window.toggleAllCategories = toggleAllCategories;
window.saveConfig         = saveConfig;
window.refreshStatus      = refreshStatus;
window.rebootSystem       = rebootSystem;

// ── Event Listeners ────────────────────────────────────────────────────────────

// ── Chat Interface Live Sync (Instant Broadcast to Open Chat Tabs) ────────────
function _updateWelcomeModeDesc(mode) {
    const descEl = document.getElementById('chatui-welcome-mode-desc');
    if (!descEl) return;
    const val = mode || (document.getElementById('chatui-welcome-mode') || {}).value || 'hybrid';
    if (val === 'classic') {
        descEl.innerHTML = '<strong>Classic Mode:</strong> Always shows the System Logo and the "Capability Chips" carousel without switching to the 3D Avatar card.';
    } else if (val === 'avatar') {
        descEl.innerHTML = '<strong>Avatar Mode:</strong> Skips the capability chips and displays only the 3D flipping Avatar card for the active Soul.';
    } else {
        descEl.innerHTML = '<strong>Hybrid Mode:</strong> Shows the "Capability Chips" on startup. When you click the chat area or text input, they fade out to reveal the 3D Avatar card.';
    }
}
window._updateWelcomeModeDesc = _updateWelcomeModeDesc;

function _updateCursorStylePreview(style) {
    const s = ['console', 'cli_squares', 'dots'].includes(style) ? style : 'console';
    for (const id of ['chatui-cursor-preview', 'agent-cursor-preview']) {
        const prevEl = document.getElementById(id);
        if (prevEl) prevEl.className = `hecos-cursor-prev prev-${s}`;
    }
}
window._updateCursorStylePreview = _updateCursorStylePreview;

function broadcastAgentConfig(agentCfg) {
    if (!agentCfg || typeof agentCfg !== 'object') return;
    const payload = { type: 'agent_config_updated', agent: agentCfg, ts: Date.now() };
    try {
        if (typeof BroadcastChannel !== 'undefined') {
            const ch = new BroadcastChannel('hecos_chat_ui');
            ch.postMessage(payload);
            ch.close();
        }
    } catch (_) {}
    try {
        localStorage.setItem('hecos_chat_ui_sync', JSON.stringify(payload));
    } catch (_) {}
}
window.broadcastAgentConfig = broadcastAgentConfig;

function broadcastChatUiConfig(opts = {}) {
    const wui = (window.cfg && window.cfg.plugins && window.cfg.plugins.WEB_UI) ? window.cfg.plugins.WEB_UI : {};
    const modeEl = document.getElementById('chatui-welcome-mode');
    const cursorEl = document.getElementById('chatui-cursor-style') || document.getElementById('agent-cursor-style');
    const newFirstEl = document.getElementById('wui-dcc-new-first');
    const hoursEl = document.getElementById('wui-dcc-highlight-hours');
    const msgSaveEl = document.getElementById('wui-show-msg-save-btn');
    const tbServerEl = document.getElementById('wui-tb-pill-server');
    const tbBackendEl = document.getElementById('wui-tb-pill-backend');
    const tbToolsEl = document.getElementById('wui-tb-pill-tools');
    const tbCompanionEl = document.getElementById('wui-tb-pill-companion');
    const tbVisionEl = document.getElementById('wui-tb-pill-vision');
    const expFmtEl = document.getElementById('wui-export-default-format');
    const expQuickEl = document.getElementById('wui-export-quick-save');
    const expMetaEl = document.getElementById('wui-export-include-meta');
    const expTraceEl = document.getElementById('wui-export-include-trace');
    const expThinkEl = document.getElementById('wui-export-include-thinking');
    const expDirEl = document.getElementById('wui-export-default-dir');

    const welcomeMode = opts.chatui_welcome_mode ?? (modeEl ? modeEl.value : (wui.chatui_welcome_mode || 'hybrid'));
    const cursorStyle = opts.chatui_cursor_style ?? (cursorEl ? cursorEl.value : (wui.chatui_cursor_style || 'console'));
    const dccNewFirst = opts.dcc_new_first ?? (newFirstEl ? newFirstEl.checked : (wui.dcc_new_first ?? true));
    const dccHours = opts.dcc_new_highlight_hours ?? (hoursEl ? (parseInt(hoursEl.value, 10) || 72) : (parseInt(wui.dcc_new_highlight_hours, 10) || 72));
    const showMsgSaveBtn = opts.chatui_show_msg_save_btn ?? (msgSaveEl ? msgSaveEl.checked : (wui.chatui_show_msg_save_btn ?? true));
    const showTbServerPill = opts.chatui_show_topbar_server_pill ?? (tbServerEl ? tbServerEl.checked : (wui.chatui_show_topbar_server_pill ?? true));
    const showTbBackendPill = opts.chatui_show_topbar_backend_pill ?? (tbBackendEl ? tbBackendEl.checked : (wui.chatui_show_topbar_backend_pill ?? true));
    const showTbToolsPill = opts.chatui_show_topbar_tools_pill ?? (tbToolsEl ? tbToolsEl.checked : (wui.chatui_show_topbar_tools_pill ?? true));
    const showTbCompanionPill = opts.chatui_show_topbar_companion_pill ?? (tbCompanionEl ? tbCompanionEl.checked : (wui.chatui_show_topbar_companion_pill ?? true));
    const showTbVisionPill = opts.chatui_show_topbar_vision_pill ?? (tbVisionEl ? tbVisionEl.checked : (wui.chatui_show_topbar_vision_pill ?? true));
    const exportDefaultFormat = opts.chatui_export_default_format ?? (expFmtEl ? expFmtEl.value : (wui.chatui_export_default_format || 'md'));
    const exportQuickSave = opts.chatui_export_quick_save ?? (expQuickEl ? expQuickEl.checked : (wui.chatui_export_quick_save ?? false));
    const exportIncludeMeta = opts.chatui_export_include_meta ?? (expMetaEl ? expMetaEl.checked : (wui.chatui_export_include_meta ?? true));
    const exportIncludeTrace = opts.chatui_export_include_trace ?? (expTraceEl ? expTraceEl.checked : (wui.chatui_export_include_trace ?? true));
    const exportIncludeThinking = opts.chatui_export_include_thinking ?? (expThinkEl ? expThinkEl.checked : (wui.chatui_export_include_thinking ?? false));
    const exportDefaultDir = opts.chatui_export_default_dir ?? (expDirEl ? expDirEl.value.trim() : (wui.chatui_export_default_dir || ''));

    // Keep in-memory window.cfg immediately synchronized so Phase 2 populateUI won't revert it
    window.cfg = window.cfg || {};
    window.cfg.plugins = window.cfg.plugins || {};
    window.cfg.plugins.WEB_UI = Object.assign(window.cfg.plugins.WEB_UI || {}, {
        chatui_welcome_mode: welcomeMode,
        chatui_cursor_style: cursorStyle,
        dcc_new_first: dccNewFirst,
        dcc_new_highlight_hours: dccHours,
        chatui_show_msg_save_btn: showMsgSaveBtn,
        chatui_show_topbar_server_pill: showTbServerPill,
        chatui_show_topbar_backend_pill: showTbBackendPill,
        chatui_show_topbar_tools_pill: showTbToolsPill,
        chatui_show_topbar_companion_pill: showTbCompanionPill,
        chatui_show_topbar_vision_pill: showTbVisionPill,
        chatui_export_default_format: exportDefaultFormat,
        chatui_export_quick_save: exportQuickSave,
        chatui_export_include_meta: exportIncludeMeta,
        chatui_export_include_trace: exportIncludeTrace,
        chatui_export_include_thinking: exportIncludeThinking,
        chatui_export_default_dir: exportDefaultDir
    });

    const payload = {
        type: 'chat_ui_config_updated',
        chatui_welcome_mode: welcomeMode,
        chatui_cursor_style: cursorStyle,
        dcc_new_first: dccNewFirst,
        dcc_new_highlight_hours: dccHours,
        chatui_show_msg_save_btn: showMsgSaveBtn,
        chatui_show_topbar_server_pill: showTbServerPill,
        chatui_show_topbar_backend_pill: showTbBackendPill,
        chatui_show_topbar_tools_pill: showTbToolsPill,
        chatui_show_topbar_companion_pill: showTbCompanionPill,
        chatui_show_topbar_vision_pill: showTbVisionPill,
        chatui_export_default_format: exportDefaultFormat,
        chatui_export_quick_save: exportQuickSave,
        chatui_export_include_meta: exportIncludeMeta,
        chatui_export_include_trace: exportIncludeTrace,
        chatui_export_include_thinking: exportIncludeThinking,
        chatui_export_default_dir: exportDefaultDir,
        persisted: opts.persisted !== false,
        ts: Date.now()
    };

    try {
        if (typeof BroadcastChannel !== 'undefined') {
            const ch = new BroadcastChannel('hecos_chat_ui');
            ch.postMessage(payload);
            ch.close();
        }
    } catch (_) {}
    try {
        localStorage.setItem('hecos_chat_ui_sync', JSON.stringify(payload));
    } catch (_) {}

    return payload;
}
window.broadcastChatUiConfig = broadcastChatUiConfig;

// Universal auto-save on change (selects, checkboxes, inputs, textareas)
document.addEventListener('change', (e) => {
  if (e.target.closest('.no-autosave') || e.target.closest('#tab-logs')) return;
  const tag  = e.target.tagName;
  const type = e.target.type;
  if (tag === 'SELECT' || tag === 'TEXTAREA' || type === 'checkbox' || (tag === 'INPUT' && type !== 'file')) {

    // Sync data-plugin toggle state across any duplicate checkboxes
    if (e.target.dataset.plugin) {
        const pluginTag = e.target.dataset.plugin;
        document.querySelectorAll(`[data-plugin="${pluginTag}"]`).forEach(cb => {
            if (cb !== e.target) cb.checked = e.target.checked;
        });
        if (typeof syncPluginStateToMemory === 'function') {
            syncPluginStateToMemory(pluginTag, e.target.checked);
        }
    }



    // Avatar preview on persona change
    if (e.target.id === 'ia-personality-main') {
        if (typeof loadPersonaAvatar === 'function') loadPersonaAvatar(e.target.value);
    }

    // Auto-stop voice if toggle is turned off
    if (e.target.id === 'sys-voice-status' && !e.target.checked) {
       if (typeof stopVoice === 'function') stopVoice();
    }

    // Instant live sync for Chat Interface settings (Welcome Mode, DCC & Export defaults)
    const chatUiControlIds = new Set([
        'chatui-welcome-mode',
        'chatui-cursor-style',
        'agent-cursor-style',
        'wui-dcc-new-first',
        'wui-dcc-highlight-hours',
        'wui-show-msg-save-btn',
        'wui-tb-pill-server',
        'wui-tb-pill-backend',
        'wui-tb-pill-tools',
        'wui-tb-pill-companion',
        'wui-tb-pill-vision',
        'wui-export-default-format',
        'wui-export-quick-save',
        'wui-export-include-meta',
        'wui-export-include-trace',
        'wui-export-include-thinking',
        'wui-export-default-dir'
    ]);
    if (chatUiControlIds.has(e.target.id)) {
        if (e.target.id === 'chatui-welcome-mode') {
            _updateWelcomeModeDesc(e.target.value);
        } else if (e.target.id === 'chatui-cursor-style' || e.target.id === 'agent-cursor-style') {
            const val = e.target.value;
            const otherId = e.target.id === 'chatui-cursor-style' ? 'agent-cursor-style' : 'chatui-cursor-style';
            const otherEl = document.getElementById(otherId);
            if (otherEl) otherEl.value = val;
            _updateCursorStylePreview(val);
        }
        const snap = broadcastChatUiConfig({ persisted: false });
        // If Phase 2 mappers aren't loaded yet, persist directly so the edit is never silently dropped
        if (typeof buildPayload !== 'function') {
            fetch('/hecos/config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    plugins: {
                        WEB_UI: {
                            chatui_welcome_mode: snap.chatui_welcome_mode,
                            chatui_cursor_style: snap.chatui_cursor_style,
                            dcc_new_first: snap.dcc_new_first,
                            dcc_new_highlight_hours: snap.dcc_new_highlight_hours,
                            chatui_show_msg_save_btn: snap.chatui_show_msg_save_btn,
                            chatui_show_topbar_server_pill: snap.chatui_show_topbar_server_pill,
                            chatui_show_topbar_backend_pill: snap.chatui_show_topbar_backend_pill,
                            chatui_show_topbar_tools_pill: snap.chatui_show_topbar_tools_pill,
                            chatui_show_topbar_companion_pill: snap.chatui_show_topbar_companion_pill,
                            chatui_show_topbar_vision_pill: snap.chatui_show_topbar_vision_pill,
                            chatui_export_default_format: snap.chatui_export_default_format,
                            chatui_export_quick_save: snap.chatui_export_quick_save,
                            chatui_export_include_meta: snap.chatui_export_include_meta,
                            chatui_export_include_trace: snap.chatui_export_include_trace,
                            chatui_export_include_thinking: snap.chatui_export_include_thinking,
                            chatui_export_default_dir: snap.chatui_export_default_dir
                        }
                    }
                })
            }).then(r => r.json()).then(d => {
                if (d && d.ok) {
                    broadcastChatUiConfig({ persisted: true });
                    if (typeof setSaveMsg === 'function') {
                        const syncedMsg = (I18N.webui_conf_msg_synced || '✓ Changes auto-saved').replace('✅ ', '✓ ');
                        setSaveMsg(syncedMsg, 'ok');
                    }
                }
            }).catch(() => {});
            return;
        }
    }

    saveConfig(true);
  }
});

// Backend type card visibility switcher (event delegation — works with lazy-loaded panels)
function _applyBackendCardVisibility(type) {
  const v = type || (document.getElementById('backend-type') || {}).value || 'ollama';
  const cardCloud    = document.getElementById('card-cloud-settings');
  const cardOllama   = document.getElementById('card-ollama');
  const cardKobold   = document.getElementById('card-kobold');
  const cardLlamaCpp = document.getElementById('card-llama-cpp');
  if (cardCloud)    cardCloud.style.display    = (v === 'cloud' || v === 'hybrid') ? '' : 'none';
  if (cardOllama)   cardOllama.style.display   = (v === 'ollama' || v === 'hybrid') ? '' : 'none';
  if (cardKobold)   cardKobold.style.display   = (v === 'kobold') ? '' : 'none';
  if (cardLlamaCpp) cardLlamaCpp.style.display = (v === 'llama_cpp') ? '' : 'none';
}
window._applyBackendCardVisibility = _applyBackendCardVisibility;

document.addEventListener('change', (e) => {
  if (e.target.id === 'backend-type') {
    _applyBackendCardVisibility(e.target.value);
  }
});

// Deep-linking via URL hash changes (e.g. from dashboard widgets)
window.addEventListener('hashchange', () => {
    let tab = window.location.hash.substring(1);
    if (tab && tab.startsWith('tab-')) tab = tab.slice(4);
    if (tab && typeof showTab === 'function') showTab(tab);
});

// Start background panel hydration so the search engine can index all panels.
// Delayed to 8 seconds so the UI fully renders before any prefetching begins.
// Hydration is also gated by the 'hecos-search-preload' localStorage toggle (default: OFF).
if (document.readyState === 'complete') {
    window._startProgressiveHydration(8000);
} else {
    window.addEventListener('load', () => window._startProgressiveHydration(8000));
}
