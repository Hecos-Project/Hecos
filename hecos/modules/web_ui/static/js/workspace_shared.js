/**
 * MODULE: workspace_shared.js
 * PURPOSE: Shared Workspace Runner constants, cross-tab event bus, prompt helpers, and formatters.
 */

(function () {
  const RUNNABLE_EXTS = new Set(['py', 'bat', 'cmd', 'sh']);
  const TESTABLE_EXTS = new Set(['py']);
  const VIEWABLE_EXTS = new Set([
    'py', 'js', 'mjs', 'cjs', 'ts', 'jsx', 'tsx', 'css', 'scss', 'html', 'htm',
    'json', 'yaml', 'yml', 'toml', 'sh', 'bat', 'cmd', 'ps1',
    'sql', 'txt', 'md', 'csv', 'log', 'ini', 'cfg', 'conf', 'xml', 'env',
  ]);
  const EDITABLE_EXTS = new Set([
    'py', 'js', 'mjs', 'cjs', 'ts', 'tsx', 'jsx', 'json', 'yaml', 'yml', 'toml',
    'html', 'htm', 'css', 'scss', 'sh', 'bat', 'cmd', 'ps1',
    'md', 'txt', 'ini', 'cfg', 'conf', 'log', 'sql', 'xml', 'csv', 'env',
  ]);

  const _activePollers = new Map(); // key -> intervalId
  const _WS_BUS_CHANNEL = 'hecos_workspace_bus';
  const _WS_BUS_STORAGE_KEY = 'hecos_workspace_bus_event';
  const _wsTabId = 'wr_' + Math.random().toString(36).slice(2) + '_' + Date.now().toString(36);
  const _seenBusMsgs = new Set();
  let _wsSeq = 0;
  let _wsChannel = null;

  function _wrTr(key, fallbackEn) {
    const val = (window.I18N && window.I18N[key]) || (typeof window.t === 'function' ? window.t(key) : '');
    return (val && val !== key) ? val : fallbackEn;
  }

  const state = {
    isStandaloneMounted: false,
    workspaceRootDir: 'C:/Hecos/hecos/media/workspace',
    standaloneWinRef: null,
  };

  const hooks = {
    closeModal: () => {},
    refreshModal: () => {},
    updateTopbarBadge: () => {},
  };

  function registerUiHooks(partial) {
    Object.assign(hooks, partial || {});
  }

  function _deliverPromptInCurrentTab(prompt, autoSend) {
    const input = document.getElementById('user-input');
    if (!input) return false;
    input.value = prompt;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    hooks.closeModal?.();
    input.focus();
    if (autoSend !== false && typeof window.sendMessage === 'function') {
      window.sendMessage();
    }
    return true;
  }

  function _handleWorkspaceBusMessage(msg) {
    if (!msg || typeof msg !== 'object' || msg.tabId === _wsTabId) return;
    const msgKey = `${msg.tabId || ''}:${msg.seq || ''}`;
    if (msgKey !== ':') {
      if (_seenBusMsgs.has(msgKey)) return;
      _seenBusMsgs.add(msgKey);
      if (_seenBusMsgs.size > 40) {
        const first = _seenBusMsgs.values().next().value;
        _seenBusMsgs.delete(first);
      }
    }
    if (msg.type === 'wr_standalone_opened' && !state.isStandaloneMounted) {
      hooks.closeModal();
    } else if (msg.type === 'wr_runs_changed') {
      hooks.updateTopbarBadge();
    } else if (msg.type === 'wr_files_changed') {
      hooks.onFilesChanged?.(msg);
      hooks.updateTopbarBadge();
    } else if (msg.type === 'wr_coding_visibility') {
      hooks.setCodingVisibility?.(Boolean(msg.enabled));
    } else if (msg.type === 'wr_send_to_chat' && msg.prompt) {
      _deliverPromptInCurrentTab(msg.prompt, msg.autoSend !== false);
    }
  }

  try {
    if (typeof BroadcastChannel !== 'undefined') {
      _wsChannel = new BroadcastChannel(_WS_BUS_CHANNEL);
      _wsChannel.onmessage = (ev) => _handleWorkspaceBusMessage(ev && ev.data);
    }
  } catch (e) {}

  window.addEventListener('storage', (ev) => {
    if (ev.key !== _WS_BUS_STORAGE_KEY || !ev.newValue) return;
    try {
      _handleWorkspaceBusMessage(JSON.parse(ev.newValue));
    } catch (e) {}
  });

  function emitWorkspaceBusEvent(type, extra = {}) {
    const msg = { ...extra, type, tabId: _wsTabId, seq: ++_wsSeq, ts: Date.now() };
    try {
      if (_wsChannel) _wsChannel.postMessage(msg);
    } catch (e) {}
    try {
      localStorage.setItem(_WS_BUS_STORAGE_KEY, JSON.stringify(msg));
    } catch (e) {}
  }

  let _filesNotifyTimer = null;
  function notifyFilesChanged(source = 'ui') {
    if (_filesNotifyTimer) clearTimeout(_filesNotifyTimer);
    _filesNotifyTimer = setTimeout(() => {
      _filesNotifyTimer = null;
      emitWorkspaceBusEvent('wr_files_changed', { source });
      hooks.onFilesChanged?.({ source });
    }, 220);
  }

  function sendPromptToCoder(prompt, { autoSend = true, triggerBtn = null } = {}) {
    const clean = String(prompt || '').trim();
    if (!clean) return false;
    if (_deliverPromptInCurrentTab(clean, autoSend)) {
      return true;
    }
    // Standalone /workspace tab: bridge prompt back to the active Chat tab and copy to clipboard.
    emitWorkspaceBusEvent('wr_send_to_chat', { prompt: clean, autoSend });
    try { navigator.clipboard?.writeText(clean); } catch (e) {}
    try {
      if (window.opener && !window.opener.closed) window.opener.focus();
    } catch (e) {}
    if (triggerBtn) {
      const origHtml = triggerBtn.innerHTML;
      triggerBtn.innerHTML = `<i class="fas fa-check"></i> ${escHtml(_wrTr('wr_sent_to_chat', 'Sent to Chat'))}`;
      setTimeout(() => {
        if (document.body.contains(triggerBtn)) triggerBtn.innerHTML = origHtml;
      }, 2200);
    }
    window.showToast?.(_wrTr('wr_toast_debug_sent', 'Diagnostics sent to Coder Chat and copied to clipboard.'), 'info');
    return true;
  }

  function buildFixWithCoderPrompt(runState, rawOutput) {
    const rs = runState || {};
    const targetPath = rs.path || '';
    const projectName = targetPath.split(/[\\/]/).filter(Boolean).pop() || 'project';
    const probe = rs.http_probe;
    const diags = Array.isArray(rs.web_diagnostics) ? rs.web_diagnostics : [];

    const diagLines = [];
    if (rs.command) diagLines.push(`- Command: \`${rs.command}\``);
    if (rs.status) {
      const exitStr = (rs.exit_code !== undefined && rs.exit_code !== null) ? ` (exit=${rs.exit_code})` : '';
      diagLines.push(`- Status: ${rs.status}${exitStr}`);
    }
    if (probe && probe.ok === false) {
      diagLines.push(`- Health-check failed: ${probe.url || ''} -> ${probe.summary || probe.error || 'HTTP Error'}`);
    }
    if (diags.length) {
      diagLines.push(`- Web diagnostics: ${diags.join(' | ')}`);
    }

    const cleanOut = String(rawOutput || rs.output || rs.error || '').trim();
    const tailLines = cleanOut ? cleanOut.split(/\r?\n/).slice(-45).join('\n').slice(-2200) : '';
    const logBlock = tailLines ? `\nOutput/log excerpt:\n\`\`\`\n${tailLines}\n\`\`\`\n` : '';

    return (
      `I ran/tested \`${projectName}\` (path: \`${targetPath}\`) and hit an error:\n\n` +
      `Diagnostics:\n${diagLines.join('\n')}\n` +
      logBlock +
      `\nFix the real issue on disk:\n` +
      `1. Use \`EXECUTOR__read_file\` on the relevant files to inspect the root cause (or missing files).\n` +
      `2. Apply the fix with \`EXECUTOR__patch_file\` / \`EXECUTOR__write_file\` (one concise file per turn).\n` +
      `3. Verify by running \`EXECUTOR__run_project_test\` (if tests exist) and starting/probing the app with \`EXECUTOR__start_app\` and \`EXECUTOR__probe_url\`.`
    );
  }

  function askAiToFixRun(slot, fallbackPath, triggerBtn) {
    const rs = (slot && slot._wrLastRunState) ? slot._wrLastRunState : { path: fallbackPath || '' };
    const effective = { ...rs, path: rs.path || fallbackPath || '' };
    if (!effective.path) return false;
    const prompt = buildFixWithCoderPrompt(effective, slot ? slot._wrRawOutput : '');
    return sendPromptToCoder(prompt, { autoSend: true, triggerBtn });
  }

  function escHtml(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function formatDuration(ms) {
    const n = Number(ms || 0);
    if (n < 1000) return `${n}ms`;
    return `${(n / 1000).toFixed(1)}s`;
  }

  function formatBytes(bytes) {
    const n = Number(bytes || 0);
    if (!n || n <= 0) return '';
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  }

  function getBadgeStyle(status) {
    switch ((status || '').toLowerCase()) {
      case 'running':
        return { label: 'RUNNING', cls: 'wr-pill-running' };
      case 'passed':
        return { label: 'TESTS PASSED', cls: 'wr-pill-ok' };
      case 'failed':
        return { label: 'TESTS FAILED', cls: 'wr-pill-err' };
      case 'no_tests':
        return { label: 'NO TESTS', cls: 'wr-pill-warn' };
      case 'stopped':
        return { label: 'STOPPED', cls: 'wr-pill-muted' };
      case 'timeout':
        return { label: 'TIMEOUT', cls: 'wr-pill-err' };
      case 'exited':
        return { label: 'EXITED', cls: 'wr-pill-ok' };
      default:
        return { label: (status || 'DONE').toUpperCase(), cls: 'wr-pill-muted' };
    }
  }

  function renderUrlButtons(urls) {
    if (!Array.isArray(urls) || !urls.length) return '';
    return urls.map((u) => `
      <a href="${escHtml(u)}" target="_blank" rel="noopener noreferrer" class="wr-btn wr-btn-url" title="Open local web app in browser">
        <i class="fas fa-external-link-alt"></i> Open App
      </a>
    `).join('');
  }

  function clearPoller(key) {
    if (_activePollers.has(key)) {
      clearInterval(_activePollers.get(key));
      _activePollers.delete(key);
    }
  }

  window._HecosWorkspaceShared = {
    RUNNABLE_EXTS, TESTABLE_EXTS, VIEWABLE_EXTS, EDITABLE_EXTS,
    _activePollers, _wrTr, state, hooks, registerUiHooks,
    emitWorkspaceBusEvent, notifyFilesChanged, sendPromptToCoder,
    buildFixWithCoderPrompt, askAiToFixRun, escHtml,
    formatDuration, formatBytes, getBadgeStyle, renderUrlButtons, clearPoller,
  };
})();
