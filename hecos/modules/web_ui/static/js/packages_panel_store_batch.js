/**
 * packages_panel_store_batch.js
 * ─────────────────────────────────────────────────────────────────────────────
 * Multi-select & sequential batch installation queue for the Hecos Store.
 */

window._hpmStoreSelectionMode = false;
window._hpmStoreSelectedIds = new Set();
window._hpmStoreInstallQueue = [];
window._hpmStoreInstallRunning = false;
window._hpmStoreAutoRebootTimer = null;

function _hpmStoreTr(en, it, es) {
  const l = (document.documentElement.lang || localStorage.getItem('hecos_language') || 'en').toLowerCase();
  if (l.startsWith('it')) return it;
  if (l.startsWith('es')) return es || en;
  return en;
}

function _hpmStoreEsc(s) {
  return String(s || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

window.hpmStoreIsSelectable = function (pkg) {
  return !!(pkg && (!pkg.installed || pkg.update_available));
};

window.hpmStoreResetSelection = function () {
  window._hpmStoreSelectionMode = false;
  window._hpmStoreSelectedIds.clear();

  const toolbar = document.getElementById('hpm-store-selection-toolbar');
  if (toolbar) toolbar.style.display = 'none';

  const selectBtn = document.getElementById('hpm-store-btn-select-mode');
  if (selectBtn) {
    selectBtn.style.background = '';
    selectBtn.style.color = '';
  }

  const chkAll = document.getElementById('hpm-store-select-all');
  if (chkAll) chkAll.checked = false;

  window.hpmStoreUpdateSelectionUI();
};

window.hpmStoreToggleSelectionMode = function () {
  if (window._hpmStoreInstallRunning) return;
  window._hpmStoreSelectionMode = !window._hpmStoreSelectionMode;
  window._hpmStoreSelectedIds.clear();

  const toolbar = document.getElementById('hpm-store-selection-toolbar');
  const selectBtn = document.getElementById('hpm-store-btn-select-mode');
  if (toolbar) toolbar.style.display = window._hpmStoreSelectionMode ? 'flex' : 'none';
  if (selectBtn) {
    selectBtn.style.background = window._hpmStoreSelectionMode ? 'var(--accent)' : '';
    selectBtn.style.color = window._hpmStoreSelectionMode ? '#fff' : '';
  }

  const chkAll = document.getElementById('hpm-store-select-all');
  if (chkAll) chkAll.checked = false;

  window.hpmStoreUpdateSelectionUI();
  if (typeof window._hpmStoreApplyFilters === 'function') {
    window._hpmStoreApplyFilters();
  }
};

window.hpmStoreToggleSelectAll = function () {
  const chkAll = document.getElementById('hpm-store-select-all');
  const isChecked = chkAll ? chkAll.checked : false;
  const visible = window.HPM_STORE_STATE?.filtered || [];

  visible.forEach(pkg => {
    if (!window.hpmStoreIsSelectable(pkg)) return;
    if (isChecked) {
      window._hpmStoreSelectedIds.add(pkg.id);
    } else {
      window._hpmStoreSelectedIds.delete(pkg.id);
    }
  });

  window.hpmStoreUpdateSelectionUI();
  if (typeof window._hpmStoreApplyFilters === 'function') {
    window._hpmStoreApplyFilters();
  }
};

window.hpmStoreTogglePackageSelection = function (pkgId) {
  const pkgs = window.HPM_STORE_STATE?.catalog?.packages || [];
  const pkg = pkgs.find(p => p.id === pkgId);
  if (!pkg || !window.hpmStoreIsSelectable(pkg)) return;

  if (window._hpmStoreSelectedIds.has(pkgId)) {
    window._hpmStoreSelectedIds.delete(pkgId);
  } else {
    window._hpmStoreSelectedIds.add(pkgId);
  }

  _hpmStoreSyncCardSelectionDom(pkgId, window._hpmStoreSelectedIds.has(pkgId));
  window.hpmStoreUpdateSelectionUI();
};

function _hpmStoreSyncCardSelectionDom(pkgId, selected) {
  const cards = document.querySelectorAll('.hpm-store-card[data-store-pkg-id]');
  for (const card of cards) {
    if (card.dataset.storePkgId !== pkgId) continue;
    if (selected) {
      card.dataset.selected = '1';
    } else {
      delete card.dataset.selected;
    }
    card.style.borderColor = selected ? 'var(--accent)' : 'var(--border-color)';
    card.style.boxShadow = selected
      ? '0 0 0 1px var(--accent), 0 4px 18px rgba(102,252,241,0.16)'
      : 'none';
    const chk = card.querySelector('.hpm-store-card-checkbox');
    if (chk) chk.checked = selected;
  }
}

window.hpmStoreUpdateSelectionUI = function () {
  const catalogPkgs = window.HPM_STORE_STATE?.catalog?.packages || [];
  const catalogById = new Map(catalogPkgs.map(p => [p.id, p]));

  // Prune IDs no longer selectable (e.g. installed or repo switched)
  for (const id of Array.from(window._hpmStoreSelectedIds)) {
    const p = catalogById.get(id);
    if (!p || !window.hpmStoreIsSelectable(p)) {
      window._hpmStoreSelectedIds.delete(id);
    }
  }

  const count = window._hpmStoreSelectedIds.size;
  const countEl = document.getElementById('hpm-store-selected-count');
  const btnInstall = document.getElementById('hpm-store-btn-install-selected');
  const lblSelectAll = document.getElementById('lbl-hpm-store-select-all');
  const btnCancel = document.getElementById('btn-hpm-store-cancel-sel');
  const btnMode = document.getElementById('hpm-store-btn-select-mode');

  if (lblSelectAll) lblSelectAll.textContent = _hpmStoreTr('Select all', 'Seleziona tutti', 'Seleccionar todo');
  if (btnCancel) btnCancel.textContent = _hpmStoreTr('Cancel', 'Annulla', 'Cancelar');
  if (btnMode) btnMode.title = _hpmStoreTr('Select multiple', 'Seleziona multipli', 'Seleccionar múltiples');
  if (countEl) countEl.textContent = String(count);

  let hasUpdate = false;
  let hasNew = false;
  for (const id of window._hpmStoreSelectedIds) {
    const p = catalogById.get(id);
    if (p?.update_available) hasUpdate = true;
    else hasNew = true;
  }
  const verb = (hasUpdate && !hasNew)
    ? _hpmStoreTr('Update', 'Aggiorna', 'Actualizar')
    : (hasUpdate && hasNew)
      ? _hpmStoreTr('Install / Update', 'Installa / Aggiorna', 'Instalar / Actualizar')
      : _hpmStoreTr('Install', 'Installa', 'Instalar');
  const iconCls = (hasUpdate && !hasNew) ? 'fa-arrow-up' : 'fa-download';

  if (btnInstall) {
    if (count > 0 && !window._hpmStoreInstallRunning) {
      btnInstall.style.opacity = '1';
      btnInstall.style.pointerEvents = 'auto';
      btnInstall.innerHTML = `<i class="fas ${iconCls}" style="margin-right:6px;"></i> ${verb} (${count})`;
    } else {
      btnInstall.style.opacity = '0.5';
      btnInstall.style.pointerEvents = 'none';
      btnInstall.innerHTML = `<i class="fas ${iconCls}" style="margin-right:6px;"></i> ${verb}`;
    }
  }

  const chkAll = document.getElementById('hpm-store-select-all');
  if (chkAll) {
    const visibleSelectable = (window.HPM_STORE_STATE?.filtered || []).filter(window.hpmStoreIsSelectable);
    chkAll.checked = visibleSelectable.length > 0 &&
      visibleSelectable.every(p => window._hpmStoreSelectedIds.has(p.id));
  }
};

function _hpmStoreResolveOrderAndMissingDeps(selectedIds, catalogPkgs) {
  const byId = new Map(catalogPkgs.map(p => [p.id, p]));
  const ordered = [];
  const seen = new Set();
  const visiting = new Set();
  const missingCatalogDeps = [];
  const missingSeen = new Set();
  const unknownDeps = [];

  function visit(pkgId, asMissingDep = false) {
    if (seen.has(pkgId) || visiting.has(pkgId)) return;
    const pkg = byId.get(pkgId);
    if (!pkg) {
      if (asMissingDep && !unknownDeps.includes(pkgId)) unknownDeps.push(pkgId);
      return;
    }

    visiting.add(pkgId);
    for (const depId of (pkg.dependencies || [])) {
      const depPkg = byId.get(depId);
      if (selectedIds.has(depId)) {
        visit(depId, false);
      } else if (depPkg && !depPkg.installed) {
        if (!missingSeen.has(depId)) {
          missingSeen.add(depId);
          missingCatalogDeps.push(depPkg);
        }
        visit(depId, true);
      } else if (!depPkg) {
        if (!unknownDeps.includes(depId)) unknownDeps.push(depId);
      }
    }
    visiting.delete(pkgId);
    seen.add(pkgId);
    ordered.push({ pkg, isAutoDep: asMissingDep });
  }

  for (const id of selectedIds) {
    visit(id, false);
  }

  return { ordered, missingCatalogDeps, unknownDeps };
}

window.hpmStoreCancelAutoReboot = function () {
  if (window._hpmStoreAutoRebootTimer) {
    clearInterval(window._hpmStoreAutoRebootTimer);
    window._hpmStoreAutoRebootTimer = null;
  }
  const banner = document.getElementById('hpm-store-auto-reboot-banner');
  if (banner) {
    banner.innerHTML = `<span style="color:var(--muted);font-size:0.88em;"><i class="fas fa-pause-circle" style="margin-right:6px;color:#f59e0b;"></i>${_hpmStoreTr('Automatic restart canceled — use the yellow Restart button when ready.', 'Riavvio automatico annullato — usa i pulsanti gialli di riavvio quando vuoi.', 'Reinicio automático cancelado.')}</span>`;
  }
};

window.hpmStoreCancelQueueItem = function (queueId) {
  const item = window._hpmStoreInstallQueue.find(i => i.queueId === queueId);
  if (item && item.status === 'pending') {
    item.status = 'canceled';
    _hpmStoreRenderBatchQueue();
  }
};

window.hpmStoreInstallSelected = async function () {
  if (window._hpmStoreInstallRunning) return;
  const catalogPkgs = window.HPM_STORE_STATE?.catalog?.packages || [];
  if (window._hpmStoreSelectedIds.size === 0) return;

  const { ordered, missingCatalogDeps } = _hpmStoreResolveOrderAndMissingDeps(
    window._hpmStoreSelectedIds,
    catalogPkgs
  );

  if (ordered.length === 0) return;

  if (missingCatalogDeps.length > 0) {
    _hpmStoreShowBatchDepsPrompt(ordered, missingCatalogDeps);
    return;
  }

  await _hpmStoreStartBatchQueue(
    ordered.map(entry => entry.pkg),
    false
  );
};

function _hpmStoreResetModalForBatch(wider = true) {
  const modal = document.getElementById('hpm-store-progress-modal');
  const card = document.getElementById('hpm-store-progress-card');
  const bar = document.getElementById('hpm-store-progress-bar');
  const msg = document.getElementById('hpm-store-progress-msg');
  const logEl = document.getElementById('hpm-store-progress-log');
  const queueEl = document.getElementById('hpm-store-progress-queue');
  const title = document.getElementById('hpm-store-progress-title');
  const icon = document.getElementById('hpm-store-progress-icon');
  const hint = document.getElementById('hpm-store-progress-hint');
  if (!modal) return null;

  modal.style.display = 'flex';
  modal.ondblclick = null;
  if (card) card.style.maxWidth = wider ? '540px' : '460px';
  if (bar) { bar.style.width = '0%'; bar.style.background = ''; }
  if (logEl) { logEl.textContent = ''; logEl.style.display = 'none'; }
  if (queueEl) { queueEl.innerHTML = ''; queueEl.style.display = 'none'; }
  if (hint) hint.style.display = 'none';
  return { modal, card, bar, msg, logEl, queueEl, title, icon, hint };
}

function _hpmStoreShowBatchDepsPrompt(orderedEntries, missingCatalogDeps) {
  const ui = _hpmStoreResetModalForBatch(true);
  if (!ui) return;

  const { modal, bar, msg, title, icon } = ui;
  bar.style.width = '100%';
  bar.style.background = '#f59e0b';
  icon.innerHTML = '<i class="fas fa-exclamation-triangle" style="color:#f59e0b;"></i>';
  title.textContent = _hpmStoreTr('Missing Dependencies', 'Dipendenze Mancanti', 'Dependencias Faltantes');

  const selectedPkgsOnly = orderedEntries.filter(e => !e.isAutoDep).map(e => e.pkg);
  const allOrderedPkgs = orderedEntries.map(e => e.pkg);
  const depNames = missingCatalogDeps.map(d => _hpmStoreEsc(d.name || d.id)).join(', ');

  msg.innerHTML = `
    <div style="font-size:1.05em;margin-bottom:10px;color:var(--text);">
      ${_hpmStoreTr(
        'Some selected modules require uninstalled dependencies available in the Store:',
        'Alcuni moduli selezionati richiedono dipendenze non ancora installate disponibili nello Store:',
        'Algunos módulos seleccionados requieren dependencias disponibles en el Store:'
      )}
    </div>
    <div style="font-size:0.95em;color:var(--muted);margin-bottom:18px;">
      <i class="fas fa-box-open" style="margin-right:6px;"></i><b style="color:var(--text);">${depNames}</b>
    </div>
    <div style="display:flex;gap:8px;justify-content:center;flex-wrap:wrap;">
      <button id="hpm-store-batch-dep-all"
              style="background:linear-gradient(135deg,var(--accent),var(--accent2,#7c3aed));color:#fff;border:none;padding:9px 14px;border-radius:8px;font-weight:700;cursor:pointer;flex:1;min-width:140px;">
        <i class="fas fa-download" style="margin-right:6px;"></i>${_hpmStoreTr(`Install All (+${missingCatalogDeps.length})`, `Installa Tutto (+${missingCatalogDeps.length})`, `Instalar Todo (+${missingCatalogDeps.length})`)}
      </button>
      <button id="hpm-store-batch-dep-only"
              style="background:rgba(255,255,255,0.06);color:var(--text);border:1px solid rgba(255,255,255,0.14);padding:9px 14px;border-radius:8px;font-weight:600;cursor:pointer;flex:1;min-width:140px;">
        ${_hpmStoreTr('Install Selected Only', 'Installa Solo Selezionati', 'Solo Seleccionados')}
      </button>
      <button id="hpm-store-batch-dep-cancel"
              style="background:transparent;color:var(--muted);border:1px solid var(--border-color);padding:9px 14px;border-radius:8px;font-weight:600;cursor:pointer;">
        ${_hpmStoreTr('Cancel', 'Annulla', 'Cancelar')}
      </button>
    </div>`;

  document.getElementById('hpm-store-batch-dep-all')?.addEventListener('click', () => {
    _hpmStoreStartBatchQueue(allOrderedPkgs, false);
  });
  document.getElementById('hpm-store-batch-dep-only')?.addEventListener('click', () => {
    _hpmStoreStartBatchQueue(selectedPkgsOnly, true);
  });
  document.getElementById('hpm-store-batch-dep-cancel')?.addEventListener('click', () => {
    modal.style.display = 'none';
    modal.ondblclick = function () { this.style.display = 'none'; };
  });
}

async function _hpmStoreStartBatchQueue(packages, skipDepCheck) {
  window.hpmStoreCancelAutoReboot();
  if (!packages || packages.length === 0) return;

  const ui = _hpmStoreResetModalForBatch(true);
  if (!ui) return;

  const allowUnsigned = document.getElementById('hpm-allow-unsigned')?.checked || false;
  window._hpmStoreInstallQueue = packages.map(pkg => ({
    queueId: Math.random().toString(36).slice(2, 10),
    pkg,
    status: 'pending', // pending | installing | done | failed | canceled
    allowUnsigned,
    skipDepCheck: !!skipDepCheck,
    percent: 0,
    progressMsg: '',
    pipLogMsg: '',
    result: null,
  }));

  window._hpmStoreInstallRunning = true;
  window._isHpmInstalling = true;
  window.hpmStoreUpdateSelectionUI();
  _hpmStoreRenderBatchQueue();

  await _hpmStoreProcessQueue();
}

function _hpmStoreRenderBatchQueue() {
  const queueEl = document.getElementById('hpm-store-progress-queue');
  const bar = document.getElementById('hpm-store-progress-bar');
  const title = document.getElementById('hpm-store-progress-title');
  const msg = document.getElementById('hpm-store-progress-msg');
  const icon = document.getElementById('hpm-store-progress-icon');
  if (!queueEl) return;

  const queue = window._hpmStoreInstallQueue;
  const total = queue.length;
  let completed = 0;
  let activePercent = 0;
  let activeItem = null;

  const rowsHtml = queue.map(item => {
    let badge = '';
    let action = '';
    if (item.status === 'pending') {
      badge = `<span style="display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border-radius:12px;background:rgba(255,255,255,0.05);color:var(--muted);font-size:11px;font-weight:600;"><i class="far fa-clock"></i> ${_hpmStoreTr('Waiting…', 'In attesa…', 'Esperando…')}</span>`;
      action = `<button type="button" onclick="window.hpmStoreCancelQueueItem('${item.queueId}')" style="background:none;border:none;color:#ef4444;cursor:pointer;padding:0 4px;" title="${_hpmStoreTr('Cancel', 'Annulla', 'Cancelar')}"><i class="fas fa-times"></i></button>`;
    } else if (item.status === 'installing') {
      activeItem = item;
      activePercent = item.percent || 0;
      const stepTxt = _hpmStoreEsc(item.progressMsg || _hpmStoreTr('Installing…', 'Installazione…', 'Instalando…'));
      badge = `<span style="display:inline-flex;align-items:center;gap:6px;padding:3px 9px;border-radius:12px;background:rgba(99,102,241,0.18);border:1px solid rgba(99,102,241,0.3);color:var(--accent);font-size:11px;font-weight:600;max-width:220px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;"><i class="fas fa-spinner fa-spin"></i> <span id="hpm-store-q-step-${item.queueId}">${stepTxt}</span></span>`;
    } else if (item.status === 'done') {
      completed++;
      const lbl = item.result?.is_update
        ? _hpmStoreTr('Updated', 'Aggiornato', 'Actualizado')
        : _hpmStoreTr('Installed', 'Installato', 'Instalado');
      badge = `<span style="display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border-radius:12px;background:rgba(16,185,129,0.16);border:1px solid rgba(16,185,129,0.32);color:#10b981;font-size:11px;font-weight:600;"><i class="fas fa-check"></i> ${lbl}</span>`;
    } else if (item.status === 'failed') {
      completed++;
      const errTxt = _hpmStoreEsc(item.result?.message || item.result?.error || 'Error');
      badge = `<span style="display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border-radius:12px;background:rgba(239,68,68,0.15);border:1px solid rgba(239,68,68,0.3);color:#ef4444;font-size:11px;font-weight:600;" title="${errTxt}"><i class="fas fa-times"></i> ${_hpmStoreTr('Error', 'Errore', 'Error')}</span>`;
    } else if (item.status === 'canceled') {
      completed++;
      badge = `<span style="display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border-radius:12px;background:rgba(255,255,255,0.05);color:var(--muted);font-size:11px;font-weight:600;"><i class="fas fa-ban"></i> ${_hpmStoreTr('Canceled', 'Annullato', 'Cancelado')}</span>`;
    }

    const logRow = item.status === 'installing'
      ? `<div id="hpm-store-q-log-${item.queueId}" class="hp-log-line" style="${item.pipLogMsg ? 'display:block;' : 'display:none;'} margin-top:6px;font-size:11px;text-align:left;">${_hpmStoreEsc(item.pipLogMsg)}</div>`
      : '';
    const errDetail = (item.status === 'failed' && item.result?.message)
      ? `<div style="font-size:11px;color:#ef4444;margin-top:4px;text-align:left;word-break:break-word;">${_hpmStoreEsc(item.result.message)}</div>`
      : '';
    const pathDetail = (item.status === 'done' && item.result?.install_path)
      ? `<div style="font-size:11px;font-family:monospace;color:var(--accent);opacity:0.85;margin-top:4px;text-align:left;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${_hpmStoreEsc(item.result.install_path)}">${_hpmStoreEsc(item.result.install_path)}</div>`
      : '';

    const isCurrent = item.status === 'installing';
    const verLabel = item.pkg.update_available
      ? `v${_hpmStoreEsc(item.pkg.installed_version || '?')} → v${_hpmStoreEsc(item.pkg.version)}`
      : `v${_hpmStoreEsc(item.pkg.version || '')}`;

    return `
      <div style="margin-bottom:8px;padding:8px 10px;border-radius:8px;${isCurrent ? 'background:rgba(99,102,241,0.09);border:1px solid rgba(99,102,241,0.3);' : 'background:rgba(255,255,255,0.02);border:1px solid rgba(255,255,255,0.06);'}">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <div style="min-width:0;text-align:left;flex:1;">
            <div style="color:var(--text);font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:12.5px;" title="${_hpmStoreEsc(item.pkg.name)}">
              <i class="fas fa-cube" style="color:var(--accent);margin-right:6px;"></i>${_hpmStoreEsc(item.pkg.name)}
            </div>
            <div style="font-size:10.5px;color:var(--muted);margin-left:20px;">${verLabel}</div>
          </div>
          <div style="display:flex;align-items:center;gap:6px;flex-shrink:0;">
            ${badge}
            ${action}
          </div>
        </div>
        ${logRow}${errDetail}${pathDetail}
      </div>`;
  }).join('');

  queueEl.style.display = 'block';
  queueEl.innerHTML = `
    <div style="text-align:left;font-weight:700;color:var(--text);margin-bottom:6px;font-size:0.9em;display:flex;justify-content:space-between;align-items:center;">
      <span><i class="fas fa-layer-group" style="color:var(--accent);margin-right:6px;"></i>${_hpmStoreTr('Installation Queue', 'Coda di installazione', 'Cola de instalación')}</span>
      <span style="font-size:0.85em;color:var(--muted);font-weight:normal;">(${completed}/${total})</span>
    </div>
    <div style="max-height:250px;overflow-y:auto;padding-right:2px;">${rowsHtml}</div>`;

  const overallPct = total > 0 ? Math.min(100, Math.round(((completed + (activePercent / 100)) / total) * 100)) : 0;
  if (bar) bar.style.width = `${overallPct}%`;
  if (window._hpmStoreInstallRunning && title) {
    const curName = activeItem ? (activeItem.pkg.name || activeItem.pkg.id) : '';
    title.textContent = curName
      ? `${_hpmStoreTr('Installing', 'Installazione', 'Instalando')} ${curName}… (${completed + 1}/${total})`
      : `${_hpmStoreTr('Preparing queue…', 'Preparazione coda…', 'Preparando cola…')}`;
  }
  if (window._hpmStoreInstallRunning && icon) {
    icon.innerHTML = '<i class="fas fa-spinner fa-spin" style="color:var(--accent);"></i>';
  }
  if (window._hpmStoreInstallRunning && msg && activeItem?.progressMsg) {
    msg.textContent = activeItem.progressMsg;
  }
}

async function _hpmStoreProcessQueue() {
  try {
    while (true) {
      const item = window._hpmStoreInstallQueue.find(i => i.status === 'pending');
      if (!item) break;

      item.status = 'installing';
      item.percent = 5;
      item.progressMsg = _hpmStoreTr('Connecting to store…', 'Connessione allo store…', 'Conectando al store…');
      _hpmStoreRenderBatchQueue();

      const res = await window._hpmStoreStreamInstallRequest(item.pkg, {
        allowUnsigned: item.allowUnsigned,
        skipDepCheck: item.skipDepCheck,
        onEvent: (event, payload) => _hpmStoreHandleQueueItemEvent(item, event, payload),
      });

      if (item.status === 'installing') {
        if (res.ok && res.donePayload) {
          item.status = 'done';
          item.percent = 100;
          item.result = res.donePayload;
        } else {
          item.status = 'failed';
          item.result = res.errorPayload || { message: res.error || 'Installation failed.' };
        }
      }

      _hpmStoreRenderBatchQueue();
    }
  } catch (e) {
    console.error('[HPM:StoreBatch] Queue processing error:', e);
  } finally {
    window._hpmStoreInstallRunning = false;
    window._isHpmInstalling = false;
    _hpmStoreShowBatchSummary();
  }
}

function _hpmStoreHandleQueueItemEvent(item, event, payload) {
  const bar = document.getElementById('hpm-store-progress-bar');
  const msg = document.getElementById('hpm-store-progress-msg');
  const logEl = document.getElementById('hpm-store-progress-log');

  if (event === 'progress') {
    if (payload.step === 'pip_log') {
      item.pipLogMsg = payload.message || '';
      const qLogEl = document.getElementById(`hpm-store-q-log-${item.queueId}`);
      if (qLogEl) {
        qLogEl.textContent = item.pipLogMsg;
        qLogEl.style.display = item.pipLogMsg ? 'block' : 'none';
      }
      if (logEl) {
        logEl.textContent = item.pipLogMsg;
        logEl.style.display = item.pipLogMsg ? 'block' : 'none';
      }
      return;
    }

    item.progressMsg = payload.message || '';
    item.pipLogMsg = '';
    if (payload.percent != null && !isNaN(payload.percent)) {
      item.percent = Math.min(100, Math.max(5, Math.round(payload.percent)));
    } else {
      item.percent = payload.step === 'download' ? 25 : 75;
    }

    const qStepEl = document.getElementById(`hpm-store-q-step-${item.queueId}`);
    if (qStepEl && item.progressMsg) qStepEl.textContent = item.progressMsg;
    const qLogEl = document.getElementById(`hpm-store-q-log-${item.queueId}`);
    if (qLogEl) { qLogEl.textContent = ''; qLogEl.style.display = 'none'; }

    if (msg && item.progressMsg) msg.textContent = item.progressMsg;
    if (logEl) { logEl.textContent = ''; logEl.style.display = 'none'; }

    const queue = window._hpmStoreInstallQueue;
    const doneCnt = queue.filter(i => i.status === 'done' || i.status === 'failed' || i.status === 'canceled').length;
    const overallPct = queue.length > 0 ? Math.min(100, Math.round(((doneCnt + (item.percent / 100)) / queue.length) * 100)) : 0;
    if (bar) bar.style.width = `${overallPct}%`;
  } else if (event === 'done') {
    item.status = 'done';
    item.percent = 100;
    item.result = payload;
  } else if (event === 'error') {
    item.status = 'failed';
    item.result = payload;
  }
}

function _hpmStoreShowBatchSummary() {
  const modal = document.getElementById('hpm-store-progress-modal');
  const bar = document.getElementById('hpm-store-progress-bar');
  const msg = document.getElementById('hpm-store-progress-msg');
  const logEl = document.getElementById('hpm-store-progress-log');
  const title = document.getElementById('hpm-store-progress-title');
  const icon = document.getElementById('hpm-store-progress-icon');
  const hint = document.getElementById('hpm-store-progress-hint');

  const queue = window._hpmStoreInstallQueue;
  const succeeded = queue.filter(i => i.status === 'done').length;
  const failed = queue.filter(i => i.status === 'failed').length;
  const canceled = queue.filter(i => i.status === 'canceled').length;

  let needsRestartPkg = null;
  let newPanels = [];
  let newPanelsTs = {};
  try { newPanels = JSON.parse(localStorage.getItem('hpm_new_panels') || '[]'); } catch (_) {}
  try { newPanelsTs = JSON.parse(localStorage.getItem('hpm_new_panels_ts') || '{}'); } catch (_) {}

  queue.forEach(item => {
    if (item.status !== 'done' || !item.result) return;
    const r = item.result;
    if (r.requires_restart && !needsRestartPkg) {
      needsRestartPkg = r.name || r.id || item.pkg.name;
    }
    if (r.config_panel) {
      const tabId = (typeof r.config_panel === 'object' ? r.config_panel.tab_id : r.config_panel) || r.id || item.pkg.id;
      const pkgId = r.id || item.pkg.id || '';
      const now = Date.now();
      for (const key of [tabId, pkgId]) {
        if (key) {
          if (!newPanels.includes(key)) newPanels.push(key);
          newPanelsTs[key] = now;
        }
      }
    }
  });

  try {
    localStorage.setItem('hpm_new_panels', JSON.stringify(newPanels));
    localStorage.setItem('hpm_new_panels_ts', JSON.stringify(newPanelsTs));
  } catch (_) {}

  if (succeeded > 0) {
    let sound = 'success.mp3';
    try { sound = localStorage.getItem('hpm_install_sound') || 'success.mp3'; } catch (_) {}
    if (sound !== 'none') {
      const audioSrc = sound.startsWith('custom|')
        ? '/api/local_file?path=' + encodeURIComponent(sound.substring(7))
        : `/static/sounds/${sound}`;
      try { new Audio(audioSrc).play().catch(() => {}); } catch (_) {}
    }
  }

  _hpmStoreRenderBatchQueue();

  const allClean = failed === 0 && canceled === 0;
  const mainColor = allClean ? 'var(--accent, #6366f1)' : (succeeded > 0 ? '#f59e0b' : '#ef4444');
  const mainIcon = allClean ? 'fa-check-circle' : (succeeded > 0 ? 'fa-exclamation-circle' : 'fa-times-circle');
  const summaryTitle = allClean
    ? _hpmStoreTr('Batch completed successfully!', 'Operazione completata!', '¡Completado con éxito!')
    : (succeeded > 0
      ? _hpmStoreTr('Completed with some issues', 'Completato con alcuni problemi', 'Completado con problemas')
      : _hpmStoreTr('Batch installation failed', 'Installazione batch fallita', 'Instalación por lotes fallida'));

  if (bar) { bar.style.width = '100%'; bar.style.background = mainColor; }
  if (icon) icon.innerHTML = `<i class="fas ${mainIcon}" style="color:${mainColor};"></i>`;
  if (title) title.textContent = summaryTitle;
  if (logEl) { logEl.textContent = ''; logEl.style.display = 'none'; }

  const restartMode = (typeof window.hpmGetRestartMode === 'function')
    ? window.hpmGetRestartMode()
    : (window._hpmRestartMode || window.cfg?.hpm?.restart_mode || 'manual');
  const willAutoReboot = !!(needsRestartPkg && succeeded > 0 && restartMode === 'auto_batch');

  if (msg) {
    const statsParts = [
      `${succeeded} ${_hpmStoreTr('installed', 'installati', 'instalados')}`,
      failed ? `<span style="color:#ef4444;">${failed} ${_hpmStoreTr('failed', 'falliti', 'fallidos')}</span>` : '',
      canceled ? `${canceled} ${_hpmStoreTr('canceled', 'annullati', 'cancelados')}` : '',
    ].filter(Boolean).join(' · ');

    const rebootHtml = willAutoReboot ? `
      <div id="hpm-store-auto-reboot-banner" style="margin-top:12px;padding:10px 12px;border-radius:10px;background:rgba(245,158,11,0.12);border:1px solid rgba(245,158,11,0.38);text-align:center;">
        <div style="font-size:0.95em;font-weight:600;color:#fbbf24;margin-bottom:8px;">
          <i class="fas fa-sync-alt fa-spin" style="margin-right:6px;"></i>
          ${_hpmStoreTr('Restarting Hecos in', 'Riavvio automatico di Hecos tra', 'Reiniciando Hecos en')} <span id="hpm-store-auto-reboot-sec">5</span>s…
        </div>
        <div style="display:flex;gap:8px;justify-content:center;flex-wrap:wrap;">
          <button type="button" id="hpm-store-auto-reboot-now" class="btn btn-sm" style="background:linear-gradient(135deg,#f59e0b,#d97706);color:#fff;border:none;font-weight:700;cursor:pointer;padding:6px 12px;border-radius:7px;">
            <i class="fas fa-power-off" style="margin-right:5px;"></i>${_hpmStoreTr('Restart now', 'Riavvia ora', 'Reiniciar ahora')}
          </button>
          <button type="button" id="hpm-store-auto-reboot-cancel" class="btn btn-sm btn-secondary" style="cursor:pointer;padding:6px 12px;border-radius:7px;">
            ${_hpmStoreTr('Cancel', 'Annulla', 'Cancelar')}
          </button>
        </div>
      </div>` : '';

    msg.innerHTML = `<div style="font-size:0.95em;color:var(--text);">${statsParts}</div>${rebootHtml}`;
  }

  if (hint) hint.style.display = 'block';
  if (modal) {
    modal.ondblclick = () => {
      window.hpmStoreCancelAutoReboot();
      modal.style.display = 'none';
      window._hpmStoreInstallQueue = [];
    };
  }

  window.hpmStoreResetSelection();
  if (typeof window.hpmStoreLoad === 'function') window.hpmStoreLoad();
  if (typeof window.hpmLoadPackages === 'function') window.hpmLoadPackages(true);
  if (typeof window.hpmRefreshConfigHub === 'function') window.hpmRefreshConfigHub();
  if (typeof window.loadWidgetsPanel === 'function') window.loadWidgetsPanel();

  if (needsRestartPkg && typeof window.hpmSignalRestartPending === 'function') {
    window.hpmSignalRestartPending();
  }

  if (willAutoReboot) {
    const triggerCleanReboot = () => {
      window.hpmStoreCancelAutoReboot();
      if (typeof window._hpmDoRestart === 'function') {
        window._hpmDoRestart();
      } else if (typeof window.rebootSystem === 'function') {
        window.rebootSystem();
      }
    };
    document.getElementById('hpm-store-auto-reboot-now')?.addEventListener('click', triggerCleanReboot);
    document.getElementById('hpm-store-auto-reboot-cancel')?.addEventListener('click', () => window.hpmStoreCancelAutoReboot());

    let remaining = 5;
    window._hpmStoreAutoRebootTimer = setInterval(() => {
      remaining -= 1;
      const secEl = document.getElementById('hpm-store-auto-reboot-sec');
      if (secEl) secEl.textContent = String(Math.max(0, remaining));
      if (remaining <= 0) triggerCleanReboot();
    }, 1000);
  }
}
