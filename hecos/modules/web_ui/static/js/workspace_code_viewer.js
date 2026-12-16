/**
 * MODULE: workspace_code_viewer.js
 * PURPOSE: Standalone window launcher, Monaco/Source viewer modals, and chat card action builders.
 */

(function () {
  const S = window._HecosWorkspaceShared;
  if (!S) return;

  const {
    RUNNABLE_EXTS,
    TESTABLE_EXTS,
    VIEWABLE_EXTS,
    EDITABLE_EXTS,
    state,
    escHtml,
    formatDuration,
    getBadgeStyle,
    renderUrlButtons,
    clearPoller,
    executeIntoSlot,
    stopManagedRun,
    stopProjectProcesses,
    stopAllWorkspaceProcesses,
    deleteWorkspaceProject,
    openWorkspaceCli,
    loadLogsIntoConsole,
  } = S;

  function _openStandaloneWorkspace() {
    if (S.hooks && S.hooks.closeModal) S.hooks.closeModal();
    if (state.standaloneWinRef && !state.standaloneWinRef.closed) {
      try { state.standaloneWinRef.focus(); } catch (e) {}
      return;
    }
    const win = window.open('/workspace', 'hecos_workspace_standalone');
    if (win) {
      state.standaloneWinRef = win;
      try { win.focus(); } catch (e) {}
    } else {
      window.location.href = '/workspace';
    }
  }

  function askAiToGenerateTests(filePath, triggerBtn = null) {
    if (!filePath) return;
    const fileName = (filePath || '').split(/[\\/]/).pop() || 'module';
    const prompt = `Create clean unittest unit tests for ${fileName} (path: ${filePath}) and verify they pass with EXECUTOR__run_project_test.`;
    S.sendPromptToCoder?.(prompt, { autoSend: true, triggerBtn });
  }

  function _inferWorkspaceRoot(filePath) {
    const norm = String(filePath || '').replace(/\\/g, '/');
    const marker = '/hecos/media/workspace/';
    const idx = norm.toLowerCase().indexOf(marker);
    if (idx !== -1) {
      const rest = norm.slice(idx + marker.length).replace(/^\/+/, '');
      const proj = rest.split('/')[0];
      if (proj) return norm.slice(0, idx + marker.length) + proj;
    }
    const lastSlash = norm.lastIndexOf('/');
    return lastSlash > 0 ? norm.slice(0, lastSlash) : '';
  }

  function openMonacoModal(filePath, explicitWorkspaceRoot = '') {
    if (!filePath) return;
    const normTarget = String(filePath || '').replace(/\\/g, '/').replace(/\/+$/, '');
    const fileName = normTarget.split('/').pop() || normTarget;
    const wsRoot = (explicitWorkspaceRoot || _inferWorkspaceRoot(filePath)).replace(/\\/g, '/').replace(/\/+$/, '');
    const isFolderMode = Boolean(explicitWorkspaceRoot && normTarget.toLowerCase() === wsRoot.toLowerCase());
    const fullUrl = isFolderMode
      ? `/drive/editor?workspace=${encodeURIComponent(wsRoot)}`
      : `/drive/editor?path=${encodeURIComponent(filePath)}${wsRoot ? `&workspace=${encodeURIComponent(wsRoot)}` : ''}`;
    const embedUrl = `${fullUrl}&embed=1`;
    const modalTitle = isFolderMode
      ? `Monaco Workspace Explorer — ${fileName}`
      : `Monaco Editor — ${fileName}`;

    let backdrop = document.getElementById('wr-monaco-backdrop');
    if (!backdrop) {
      backdrop = document.createElement('div');
      backdrop.id = 'wr-monaco-backdrop';
      backdrop.className = 'wr-modal-backdrop';
      backdrop.addEventListener('click', (e) => {
        if (e.target === backdrop) backdrop.classList.remove('open');
      });
      document.body.appendChild(backdrop);
    }

    backdrop.innerHTML = `
      <div class="wr-modal wr-monaco-modal" role="dialog" aria-label="Monaco Code Editor">
        <div class="wr-modal-header">
          <div class="wr-modal-title-wrap">
            <i class="fas fa-code" style="color:var(--accent);"></i>
            <div>
              <div class="wr-modal-title">${escHtml(modalTitle)}</div>
              <div class="wr-modal-sub">${escHtml(normTarget || filePath)}</div>
            </div>
          </div>
          <div class="wr-modal-header-actions">
            <a href="${fullUrl}" target="_blank" rel="noopener noreferrer" class="wr-btn wr-btn-view" id="wr-monaco-open-tab" title="Open Monaco Editor in new browser tab"><i class="fas fa-external-link-alt"></i> Open Tab</a>
            <button type="button" class="wr-btn wr-btn-close" id="wr-monaco-close"><i class="fas fa-times"></i></button>
          </div>
        </div>
        <div class="wr-monaco-frame-wrap">
          <iframe class="wr-monaco-frame" src="${embedUrl}" title="${escHtml(modalTitle)}"></iframe>
        </div>
      </div>
    `;
    backdrop.classList.add('open');
    backdrop.querySelector('#wr-monaco-close').onclick = closeMonacoModal;
    const monacoTabBtn = backdrop.querySelector('#wr-monaco-open-tab');
    if (monacoTabBtn) {
      monacoTabBtn.addEventListener('click', closeMonacoModal);
    }
  }

  function closeMonacoModal() {
    const backdrop = document.getElementById('wr-monaco-backdrop');
    if (!backdrop || !backdrop.classList.contains('open')) return false;
    backdrop.classList.remove('open');
    try {
      const wrModal = document.getElementById('wr-modal-backdrop');
      if (wrModal && wrModal.classList.contains('open')) {
        window.focus?.();
        wrModal.querySelector('#wr-modal-close')?.focus?.({ preventScroll: true });
      }
    } catch (e) {}
    return true;
  }

  function closeSourceModal() {
    const backdrop = document.getElementById('wr-source-backdrop');
    if (!backdrop || !backdrop.classList.contains('open')) return false;
    backdrop.classList.remove('open');
    return true;
  }

  function closeTopWorkspaceModal() {
    if (closeMonacoModal()) return true;
    if (closeSourceModal()) return true;
    const wrModal = document.getElementById('wr-modal-backdrop');
    if (wrModal && wrModal.classList.contains('open')) {
      if (S.hooks && S.hooks.closeModal) S.hooks.closeModal();
      return true;
    }
    return false;
  }

  async function viewSource(filePath) {
    if (!filePath) return;
    const fileName = filePath.split(/[\\/]/).pop() || filePath;
    const ext = (fileName.match(/\.([a-z0-9]+)$/i) || ['', ''])[1].toLowerCase();
    const apiUrl = `/api/local_file?path=${encodeURIComponent(filePath)}`;
    const editBtn = EDITABLE_EXTS.has(ext)
      ? `<button type="button" class="wr-btn wr-btn-edit" id="wr-src-edit"><i class="fas fa-code"></i> Edit in Monaco</button>`
      : '';

    let backdrop = document.getElementById('wr-source-backdrop');
    if (!backdrop) {
      backdrop = document.createElement('div');
      backdrop.id = 'wr-source-backdrop';
      backdrop.className = 'wr-modal-backdrop';
      backdrop.addEventListener('click', (e) => {
        if (e.target === backdrop) backdrop.classList.remove('open');
      });
      document.body.appendChild(backdrop);
    }

    backdrop.innerHTML = `
      <div class="wr-modal wr-source-modal" role="dialog" aria-label="Source Viewer">
        <div class="wr-modal-header">
          <div class="wr-modal-title-wrap">
            <i class="fas fa-file-code" style="color:var(--accent);"></i>
            <div>
              <div class="wr-modal-title">${escHtml(fileName)}</div>
              <div class="wr-modal-sub">${escHtml(filePath)}</div>
            </div>
          </div>
          <div class="wr-modal-header-actions">
            ${editBtn}
            <button type="button" class="wr-btn wr-btn-view" id="wr-src-copy"><i class="fas fa-copy"></i> Copy</button>
            <a href="${apiUrl}" download="${escHtml(fileName)}" class="wr-btn wr-btn-dl"><i class="fas fa-download"></i> Download</a>
            <button type="button" class="wr-btn wr-btn-close" id="wr-src-close"><i class="fas fa-times"></i></button>
          </div>
        </div>
        <div class="wr-source-body">
          <pre class="wr-source-pre" id="wr-src-content">Loading source file...</pre>
        </div>
      </div>
    `;
    backdrop.classList.add('open');

    backdrop.querySelector('#wr-src-close').onclick = () => backdrop.classList.remove('open');
    const editEl = backdrop.querySelector('#wr-src-edit');
    if (editEl) {
      editEl.onclick = () => {
        backdrop.classList.remove('open');
        openMonacoModal(filePath);
      };
    }
    try {
      const resp = await fetch(apiUrl);
      const text = await resp.text();
      const pre = backdrop.querySelector('#wr-src-content');
      pre.textContent = resp.ok ? text : `Failed to load file (HTTP ${resp.status}).`;
      backdrop.querySelector('#wr-src-copy').onclick = () => {
        navigator.clipboard?.writeText(pre.textContent || '');
        if (window.showToast) window.showToast(`Copied ${fileName}`);
      };
    } catch (err) {
      backdrop.querySelector('#wr-src-content').textContent = `Error reading file: ${err.message || err}`;
    }
  }

  function buildCardActionsHtml({ docPath, src, fileName, ext, isPreviewable, previewId, extraButtonsHtml = '' }) {
    const cleanExt = (ext || '').toLowerCase();
    const isRunnable = RUNNABLE_EXTS.has(cleanExt);
    const isTestable = TESTABLE_EXTS.has(cleanExt);
    const isViewable = VIEWABLE_EXTS.has(cleanExt);
    const isEditable = EDITABLE_EXTS.has(cleanExt);
    const escapedPath = escHtml(docPath);

    const parts = [];
    if (isRunnable) {
      parts.push(
        `<button type="button" class="wr-btn wr-btn-run wr-action-btn" data-wr-action="run" data-wr-path="${escapedPath}" title="Run script or app in Hecos workspace">` +
        `<i class="fas fa-play"></i> Run</button>`
      );
    }
    if (isTestable) {
      parts.push(
        `<button type="button" class="wr-btn wr-btn-test wr-action-btn" data-wr-action="test" data-wr-path="${escapedPath}" title="Run unit tests">` +
        `<i class="fas fa-vial"></i> Test</button>`
      );
    }
    if (isViewable) {
      parts.push(
        `<button type="button" class="wr-btn wr-btn-view wr-action-btn" data-wr-action="view" data-wr-path="${escapedPath}" title="Inspect file source">` +
        `<i class="fas fa-eye"></i> View</button>`
      );
    }
    if (isEditable) {
      parts.push(
        `<button type="button" class="wr-btn wr-btn-edit wr-action-btn" data-wr-action="edit" data-wr-path="${escapedPath}" title="Edit code in Monaco Editor">` +
        `<i class="fas fa-code"></i> Edit</button>`
      );
    }
    if (extraButtonsHtml) parts.push(extraButtonsHtml);
    parts.push(
      `<a href="${escHtml(src)}" target="_blank" download="${escHtml(fileName)}" class="wr-btn wr-btn-dl">` +
      `<i class="fas fa-download"></i> Download</a>`
    );
    if (isPreviewable && previewId) {
      parts.push(
        `<button type="button" class="chat-file-zoom-btn wr-btn wr-btn-view" data-preview-id="${escHtml(previewId)}" onclick="window.togglePdfPreviewZoom('${escHtml(previewId)}')" title="Expand preview in chat">` +
        `<i class="fas fa-expand-arrows-alt"></i> <span class="zoom-label">Zoom</span></button>`
      );
    }
    return parts.join('');
  }

  S.viewer = {
    openStandaloneWorkspace: _openStandaloneWorkspace,
    askAiToGenerateTests,
    openMonacoModal,
    closeMonacoModal,
    closeSourceModal,
    closeTopWorkspaceModal,
    viewSource,
    buildCardActionsHtml,
  };
})();
