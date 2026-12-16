/**
 * MODULE: chat_input_toolbar.js
 * PURPOSE: Logic for input toolbar (file upload, paste, drag-and-drop)
 * Loaded by chat.html.
 */

// ── Pending attachments ─────────────────────────────────────────
window.pendingAttachments = [];

// ── File Upload ─────────────────────────────────────────────────
function setupFileUploads() {
  const docInput = document.getElementById('file-upload-doc');
  const imgInput = document.getElementById('file-upload-img');
  if (docInput) docInput.addEventListener('change', (e) => handleFiles(e.target.files, 'doc'));
  if (imgInput) imgInput.addEventListener('change', (e) => handleFiles(e.target.files, 'img'));
}

function getFileType(file) {
  const ext = file.name.split('.').pop().toLowerCase();
  return ['png','jpg','jpeg','webp','gif'].includes(ext) ? 'img' : 'doc';
}

function handleFiles(files, type) {
  const arr = Array.from(files);
  if (!arr.length) return;
  arr.forEach(file => {
    const t = type || getFileType(file);
    const entry = { file, type: t, name: file.name, size: file.size };
    window.pendingAttachments.push(entry);
    addUploadChip(entry);
  });
  // Reset file inputs
  const d = document.getElementById('file-upload-doc');
  const i = document.getElementById('file-upload-img');
  if (d) d.value = '';
  if (i) i.value = '';
  if (window.showToast) showToast(`📎 ${arr.length} file(s) attached`);
  if (typeof window.updateSendBtnState === 'function') window.updateSendBtnState();
  focusChatInputSoon();
}

function focusChatInputSoon() {
  const doFocus = () => {
    try { window.focus(); } catch (_) {}
    const uInput = document.getElementById('user-input');
    if (uInput && typeof uInput.focus === 'function') {
      try { uInput.focus({ preventScroll: true }); } catch (_) { uInput.focus(); }
    }
  };
  requestAnimationFrame(doFocus);
  setTimeout(doFocus, 60);
}

function addUploadChip(entry) {
  const preview = document.getElementById('upload-preview');
  if (!preview) return;
  const chip = document.createElement('div');
  chip.className = 'upload-chip';
  chip.dataset.name = entry.name;
  
  const ext = entry.name.split('.').pop().toLowerCase();
  let previewHtml = '';
  
  if (['png', 'jpg', 'jpeg', 'webp', 'gif'].includes(ext)) {
    const url = URL.createObjectURL(entry.file);
    previewHtml = `<img src="${url}" alt="Preview" onload="URL.revokeObjectURL(this.src)">`;
  } else if (['html', 'htm'].includes(ext)) {
    const url = URL.createObjectURL(entry.file);
    // Scale down the iframe so the full page fits inside the small thumbnail
    previewHtml = `<iframe src="${url}" sandbox="allow-same-origin" style="width:800px;height:600px;transform:scale(0.22);transform-origin:top left;pointer-events:none;border:none;"></iframe>`;
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } else if (ext === 'pdf') {
    // PDF can't render in a sandboxed blob iframe — show a rich icon instead
    previewHtml = `<div style="display:flex;flex-direction:column;align-items:center;gap:4px;"><i class="fas fa-file-pdf" style="font-size:40px; color:#e74c3c;"></i><span style="font-size:10px;color:var(--muted);">PDF</span></div>`;
  } else {
    // Fallback for docs/txt etc
    previewHtml = `<div style="font-size:24px; color:var(--muted);"><i class="fas fa-file-alt"></i></div>`;
  }

  const safeName = CSS.escape(entry.name);
  chip.innerHTML = `
    <div class="upload-chip-preview">
      ${previewHtml}
    </div>
    <div class="upload-chip-info">
      <span title="${entry.name}">${entry.name}</span>
    </div>
    <div class="upload-chip-remove" title="Remove" onclick="removeAttachment('${safeName}', this.parentElement)">✕</div>
  `;
  preview.appendChild(chip);
}

window.removeAttachment = function(name, chipEl) {
  window.pendingAttachments = window.pendingAttachments.filter(a => a.name !== name);
  if (chipEl) chipEl.remove();
  if (typeof window.updateSendBtnState === 'function') window.updateSendBtnState();
};

// ── Upload & extract context before sending ─────────────────────
async function uploadAndGetContext() {
  if (!window.pendingAttachments.length) return { context: '', images: [] };
  const formData = new FormData();
  window.pendingAttachments.forEach(a => formData.append('files', a.file));
  try {
    const r = await fetch('/api/upload', { method: 'POST', body: formData });
    const data = await r.json();
    if (data.ok) {
      window.pendingAttachments = [];
      document.getElementById('upload-preview').innerHTML = '';
      if (typeof window.updateSendBtnState === 'function') window.updateSendBtnState();
      
      let fileLinks = '';
      if (data.saved_files && data.saved_files.length > 0) {
        fileLinks = data.saved_files.map(f => `[${f.name}](file:///${f.path.replace(/\\/g, '/')})`).join('\n');
      }
      
      let ctx = '';
      if (fileLinks) ctx += '\n\n' + fileLinks;
      if (data.context) ctx += '\n\n[CONTESTO ALLEGATO]:\n' + data.context;
      
      return { context: ctx, images: data.images || [], saved_files: data.saved_files || [] };
    }
  } catch (e) {
    if (window.showToast) showToast('❌ Upload failed: ' + e.message);
  }
  return { context: '', images: [] };
}
window.getAttachmentContext = uploadAndGetContext;

// ── Paste Modal ─────────────────────────────────────────────────
window.openPasteModal = function() {
  const modal = document.getElementById('paste-modal');
  if (!modal) return;
  modal.classList.add('open');
  // Reset position (remove absolute positioning styles to let flexbox center it)
  const box = document.getElementById('paste-modal-box');
  if (box) { box.style.position = ''; box.style.top = ''; box.style.left = ''; box.style.margin = ''; }
  setTimeout(() => {
    const ta = document.getElementById('paste-modal-textarea');
    if (ta) ta.focus();
  }, 80);
};

window.closePasteModal = function() {
  const modal = document.getElementById('paste-modal');
  if (modal) modal.classList.remove('open');
};

window.confirmPaste = function() {
  const ta = document.getElementById('paste-modal-textarea');
  const userInput = document.getElementById('user-input');
  if (!ta || !userInput) return;
  const text = ta.value.trim();
  if (!text) return;
  const current = userInput.value.trim();
  userInput.value = current ? current + '\n\n' + text : text;
  if (typeof autoResize === 'function') autoResize(userInput);
  ta.value = '';
  closePasteModal();
  userInput.focus();
  if (window.showToast) showToast('✅ Text pasted into message');
};

// (Escape to close paste modal is handled globally by HKS in hks_actions.js)

// ── Modal Dragging ──────────────────────────────────────────────
function setupModalDrag() {
  const handle = document.getElementById('paste-modal-drag-handle');
  const box    = document.getElementById('paste-modal-box');
  if (!handle || !box) return;

  let isDragging = false, startX = 0, startY = 0, origLeft = 0, origTop = 0;

  handle.addEventListener('mousedown', (e) => {
    if (e.target.classList.contains('paste-modal-close') || e.target.tagName === 'BUTTON') return;
    isDragging = true;
    
    // Switch from flex centering to absolute positioning based on current rect
    const rect = box.getBoundingClientRect();
    box.style.position = 'fixed';
    box.style.margin = '0';
    box.style.left = rect.left + 'px';
    box.style.top  = rect.top  + 'px';
    
    origLeft = rect.left;
    origTop  = rect.top;
    startX   = e.clientX;
    startY   = e.clientY;
    e.preventDefault(); // Stop text selection while dragging
  });

  document.addEventListener('mousemove', (e) => {
    if (!isDragging) return;
    const dx = e.clientX - startX;
    const dy = e.clientY - startY;
    // Bound the box to the screen limits
    const newLeft = Math.max(0, Math.min(window.innerWidth - box.offsetWidth, origLeft + dx));
    const newTop = Math.max(0, Math.min(window.innerHeight - box.offsetHeight, origTop + dy));
    box.style.left = newLeft + 'px';
    box.style.top  = newTop + 'px';
  });

  document.addEventListener('mouseup', () => { isDragging = false; });
}

// ── Global Drag & Drop ──────────────────────────────────────────
function setupDragAndDrop() {
  const overlay = document.getElementById('drop-overlay');
  if (!overlay) return;

  let dragCounter = 0;

  document.addEventListener('dragenter', (e) => {
    if (e.dataTransfer && e.dataTransfer.types.includes('Files')) {
      dragCounter++;
      overlay.classList.add('active');
    }
  });

  document.addEventListener('dragleave', (e) => {
    dragCounter--;
    if (dragCounter <= 0) {
      dragCounter = 0;
      overlay.classList.remove('active');
    }
  });

  document.addEventListener('dragover', (e) => {
    e.preventDefault();
    e.dataTransfer.dropEffect = 'copy';
  });

  document.addEventListener('drop', (e) => {
    e.preventDefault();
    dragCounter = 0;
    overlay.classList.remove('active');
    const files = e.dataTransfer.files;
    if (files && files.length > 0) {
      handleFiles(files, null);
    }
  });
}

// ── Init ────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  // CRITICAL: Move overlay elements to <body> root so they are NOT
  // trapped inside #input-bar's stacking context, which breaks fixed positioning.
  ['paste-modal', 'drop-overlay'].forEach(id => {
    const el = document.getElementById(id);
    if (el && el.parentElement !== document.body) {
      document.body.appendChild(el);
    }
  });

  setupFileUploads();
  setupModalDrag();
  setupDragAndDrop();

  const uInput = document.getElementById('user-input');
  if (uInput) {
    uInput.addEventListener('input', () => {
      if (typeof window.updateSendBtnState === 'function') window.updateSendBtnState();
    });
  }
  if (typeof window.updateSendBtnState === 'function') window.updateSendBtnState();

  // Allow pressing Enter right after attaching a file (even before clicking inside #user-input)
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' || e.shiftKey || e.ctrlKey || e.altKey || e.metaKey || e.isComposing) return;
    if (!window.pendingAttachments || window.pendingAttachments.length === 0 || window.isStreaming) return;

    const t = e.target;
    if (t) {
      if (t.id === 'user-input' || t.id === 'send-btn' || t.id === 'deposit-btn') return;
      if (t.closest && t.closest('#control-room-panel, #sidebar, .modal.open, #paste-modal.open, .upload-chip-remove, [role="dialog"]')) return;
      const tag = (t.tagName || '').toUpperCase();
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || t.isContentEditable) return;
    }
    if (document.querySelector('#paste-modal.open, .modal.open')) return;

    e.preventDefault();
    if (typeof window.sendMessage === 'function') window.sendMessage();
  });
});

// ── Send Button & Deposit Button State Sync ─────────────────────
window.updateSendBtnState = function() {
  const sendBtn = document.getElementById('send-btn');
  const depositBtn = document.getElementById('deposit-btn');
  const userInput = document.getElementById('user-input');
  if (!sendBtn) return;

  if (!sendBtn.getAttribute('data-default-title')) {
    sendBtn.setAttribute('data-default-title', sendBtn.title || 'Send');
  }

  const hasAttachments = window.pendingAttachments && window.pendingAttachments.length > 0;
  const hasText = userInput && userInput.value.trim().length > 0;

  // Main button ALWAYS sends to AI (with text, or immediately without text if attachments exist)
  sendBtn.innerHTML = '<i class="fas fa-paper-plane"></i>';
  sendBtn.classList.remove('btn-deposit-mode');
  if (hasAttachments && !hasText) {
    sendBtn.title = "Send attachment(s) to AI now without text (Enter)";
  } else {
    sendBtn.title = sendBtn.getAttribute('data-default-title') || 'Send';
  }

  // Separate Deposit button appears ONLY while attachments are queued
  if (depositBtn) {
    depositBtn.style.display = hasAttachments ? 'inline-flex' : 'none';
    depositBtn.title = "Deposit in chat without querying AI";
  }
};

// ── Open Centralized Media Folder ──────────────────────────────
window.openMediaFolder = async function(btnEl) {
  const btn = btnEl || document.getElementById('btn-open-media-folder') || (window.event && window.event.currentTarget);
  const icon = btn ? btn.querySelector('i') : null;
  const oldIconClass = icon ? icon.className : '';
  if (icon) icon.className = 'fas fa-spinner fa-spin';

  const startTime = performance.now();
  console.group('%c[Hecos Media Debug] 📂 Open Media Folder Request', 'background: #0284c7; color: white; padding: 4px 8px; border-radius: 4px; font-weight: bold; font-size: 13px;');
  console.log('%c⏰ Timestamp:%c ' + new Date().toISOString(), 'font-weight: bold; color: #38bdf8;', 'color: #aaa;');
  console.log('%c🎯 Button:%c', 'font-weight: bold; color: #38bdf8;', '', btn);

  const endpoints = [
    { url: '/hecos/api/media/open-folder', label: '1. Primary Endpoint (/hecos/api/media/open-folder)' },
    { url: '/api/open_media_folder', label: '2. Fallback Endpoint (/api/open_media_folder)' },
    { url: '/api/system/explorer/open-folder', label: '3. Explorer Endpoint (/api/system/explorer/open-folder)' }
  ];

  let success = false;
  let finalResult = null;

  for (const ep of endpoints) {
    console.log(`%c👉 Calling ${ep.label}...`, 'font-weight: bold; color: #cbd5e1;');
    try {
      const t0 = performance.now();
      const res = await fetch(ep.url, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ target: 'media' })
      });
      const elapsed = Math.round(performance.now() - t0);
      const data = await res.json().catch(() => ({}));

      console.log(`  └─> HTTP Status: %c${res.status} ${res.statusText}%c (${elapsed}ms)`, res.ok ? 'color: #22c55e; font-weight: bold;' : 'color: #ef4444; font-weight: bold;', '');
      console.log('  └─> Response Data:', data);

      if (res.ok && data && data.ok) {
        success = true;
        finalResult = data;
        console.log(`%c  ✔ SUCCESS with ${ep.label}!`, 'color: #22c55e; font-weight: bold;');
        if (data.details) {
          console.table([data.details]);
        }
        break;
      } else {
        console.warn(`  ✖ Failed with ${ep.label}:`, data ? (data.error || data.message || 'Response ok: false') : 'No response');
      }
    } catch (netErr) {
      console.error(`  ✖ Network error on ${ep.label}:`, netErr);
    }
  }

  const totalTime = Math.round(performance.now() - startTime);
  if (success) {
    console.log(`%c[Hecos Media Debug] Operation completed successfully in ${totalTime}ms`, 'color: #22c55e; font-weight: bold;');
    if (window.showToast) window.showToast('📂 Media folder opened');
  } else {
    console.error(`%c[Hecos Media Debug] All endpoints failed (${totalTime}ms)`, 'color: #ef4444; font-weight: bold;');
    const msg = (finalResult && (finalResult.error || finalResult.message)) || 'Unable to open Media folder';
    if (window.showToast) window.showToast('⚠️ ' + msg, 'error');
  }
  console.groupEnd();

  if (icon) icon.className = oldIconClass;
};

// ── Dynamic Document Reader Toolbar Button Sync ─────────────────
window.syncDocumentReaderToolbarBtn = function(enabled) {
  const toolbar = document.getElementById('input-toolbar');
  if (!toolbar) return;

  const existing = document.getElementById('btn-toolbar-reader');
  if (!enabled) {
    if (existing) existing.remove();
    if (window.DocReader) {
      try {
        if (typeof window.DocReader.stop === 'function') window.DocReader.stop();
        if (typeof window.DocReader.close === 'function') window.DocReader.close();
      } catch (_) {}
    }
    return;
  }

  if (!existing) {
    const btn = document.createElement('button');
    btn.id = 'btn-toolbar-reader';
    btn.className = 'toolbar-btn';
    btn.title = 'Open and read document directly with Document Reader';
    btn.setAttribute(
      'onclick',
      'if(window.docReaderOpenFilePicker) window.docReaderOpenFilePicker(); else if(window.DocReader) window.DocReader.open();'
    );
    btn.innerHTML = '<span class="tb-icon" style="color: #a78bfa;"><i class="fas fa-book-reader"></i></span> Reader';

    const mediaBtn = document.getElementById('btn-open-media-folder');
    if (mediaBtn && mediaBtn.parentElement === toolbar) {
      toolbar.insertBefore(btn, mediaBtn);
    } else {
      const spacer = Array.from(toolbar.children).find(
        el => el.tagName === 'DIV' && el.style && el.style.flex === '1'
      );
      if (spacer) toolbar.insertBefore(btn, spacer);
      else toolbar.appendChild(btn);
    }
  }

  // Lazy-load the Document Reader chat integration if installed live without page refresh
  if (
    typeof window.docReaderOpenFilePicker !== 'function' &&
    !document.querySelector('script[src*="document_reader_chat.js"]')
  ) {
    const s = document.createElement('script');
    s.src = '/hpm_plugin/document_reader/web/static/js/document_reader_chat.js?t=' + Date.now();
    document.body.appendChild(s);
  }
};

// ── Plan First Mode & Open Media Folder (extracted from chat_input_toolbar.html) ──
window.hecosPlanFirstMode = false;

window.setPlanFirstMode = function(enabled, silent) {
  window.hecosPlanFirstMode = !!enabled;
  const btn = document.getElementById('btn-toolbar-plan');
  const lbl = document.getElementById('btn-toolbar-plan-label');
  const input = document.getElementById('user-input');
  if (btn) {
    btn.classList.toggle('plan-first-active', window.hecosPlanFirstMode);
    btn.setAttribute('aria-pressed', window.hecosPlanFirstMode ? 'true' : 'false');
  }
  if (lbl) {
    lbl.textContent = window.hecosPlanFirstMode ? 'Plan First: ON' : 'Plan First';
  }
  if (input) {
    if (window.hecosPlanFirstMode) {
      if (!input.dataset.origPlaceholder) input.dataset.origPlaceholder = input.placeholder || '';
      input.placeholder = '📋 Plan First: describe the plan to design (project, storyboard, travel itinerary, workflow) before executing...';
    } else if (input.dataset.origPlaceholder !== undefined) {
      input.placeholder = input.dataset.origPlaceholder;
    }
  }
  if (!silent && typeof window.showToast === 'function') {
    window.showToast(
      window.hecosPlanFirstMode
        ? '📋 Plan First Mode ON — Messages will design/revise a structured Action Plan first (until toggled OFF or Execute Plan)'
        : '📋 Plan First Mode OFF'
    );
  }
};

window.togglePlanFirstMode = function() {
  window.setPlanFirstMode(!window.hecosPlanFirstMode, false);
};

window.openMediaFolder = async function(btnEl) {
  const btn = btnEl || document.getElementById('btn-open-media-folder') || (window.event && window.event.currentTarget);
  const icon = btn ? btn.querySelector('i') : null;
  const oldIconClass = icon ? icon.className : '';
  if (icon) icon.className = 'fas fa-spinner fa-spin';

  const startTime = performance.now();
  console.group('%c[Hecos Media Debug] 📂 Open Media Folder Request', 'background: #0284c7; color: white; padding: 4px 8px; border-radius: 4px; font-weight: bold; font-size: 13px;');
  console.log('%c⏰ Timestamp:%c ' + new Date().toISOString(), 'font-weight: bold; color: #38bdf8;', 'color: #aaa;');
  console.log('%c🎯 Button:%c', 'font-weight: bold; color: #38bdf8;', '', btn);

  const endpoints = [
    { url: '/hecos/api/media/open-folder', label: '1. Primary Endpoint (/hecos/api/media/open-folder)' },
    { url: '/api/open_media_folder', label: '2. Fallback Endpoint (/api/open_media_folder)' },
    { url: '/api/system/explorer/open-folder', label: '3. Explorer Endpoint (/api/system/explorer/open-folder)' }
  ];

  let success = false;
  let finalResult = null;

  for (const ep of endpoints) {
    console.log(`%c👉 Calling ${ep.label}...`, 'font-weight: bold; color: #cbd5e1;');
    try {
      const t0 = performance.now();
      const res = await fetch(ep.url, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ target: 'media' })
      });
      const elapsed = Math.round(performance.now() - t0);
      const data = await res.json().catch(() => ({}));

      console.log(`  └─> HTTP Status: %c${res.status} ${res.statusText}%c (${elapsed}ms)`, res.ok ? 'color: #22c55e; font-weight: bold;' : 'color: #ef4444; font-weight: bold;', '');
      console.log('  └─> Response Data:', data);

      if (res.ok && data && data.ok) {
        success = true;
        finalResult = data;
        console.log(`%c  ✔ SUCCESS with ${ep.label}!`, 'color: #22c55e; font-weight: bold;');
        if (data.details) {
          console.table([data.details]);
        }
        break;
      } else {
        console.warn(`  ✖ Failed with ${ep.label}:`, data ? (data.error || data.message || 'Response ok: false') : 'No response');
      }
    } catch (netErr) {
      console.error(`  ✖ Network error on ${ep.label}:`, netErr);
    }
  }

  const totalTime = Math.round(performance.now() - startTime);
  if (success) {
    console.log(`%c[Hecos Media Debug] Operation completed successfully in ${totalTime}ms`, 'color: #22c55e; font-weight: bold;');
    if (window.showToast) window.showToast('📂 Media folder opened');
  } else {
    console.error(`%c[Hecos Media Debug] All endpoints failed (${totalTime}ms)`, 'color: #ef4444; font-weight: bold;');
    const msg = (finalResult && (finalResult.error || finalResult.message)) || 'Unable to open Media folder';
    if (window.showToast) window.showToast('⚠️ ' + msg, 'error');
  }
  console.groupEnd();

  if (icon) icon.className = oldIconClass;
};
