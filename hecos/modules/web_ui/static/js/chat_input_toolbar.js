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
  // trapped inside #input-bar's stacking context (backdrop-filter breaks fixed positioning).
  ['paste-modal', 'drop-overlay', 'tb-menu-attach', 'tb-menu-more'].forEach(id => {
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

// ── Dynamic Document Reader Toolbar Button Sync (inside ⋯ More popover) ──
window.syncDocumentReaderToolbarBtn = function(enabled) {
  const slot = document.getElementById('tb-more-reader-slot') || document.getElementById('input-toolbar');
  if (!slot) return;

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
    btn.type = 'button';
    btn.id = 'btn-toolbar-reader';
    btn.className = 'tb-pop-item';
    btn.setAttribute('role', 'menuitem');
    btn.title = 'Open Document Reader (Markdown, PDF, DOCX, Code & Floating Player)';
    btn.setAttribute(
      'onclick',
      'window.closeToolbarMenus && window.closeToolbarMenus(); if(window.docReaderOpenFilePicker) window.docReaderOpenFilePicker(); else if(window.DocReader) window.DocReader.open();'
    );
    const readerLbl = (window.I18N && window.I18N.webui_chat_tb_reader) || 'Reader';
    btn.innerHTML = `<i class="fas fa-book-reader" style="color:#a78bfa;"></i><span>${readerLbl}</span>`;
    slot.appendChild(btn);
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

// ── Toolbar Popovers (+ Attach / ⋯ More) & Extensible Plugin Registry ──
(function initToolbarMenus() {
  const MENU_IDS = { attach: 'tb-menu-attach', more: 'tb-menu-more' };
  const TRIGGER_IDS = { attach: 'btn-toolbar-attach', more: 'btn-toolbar-more' };
  let _openKey = null;

  function _tbTr(key, fallback, vars) {
    let text = (window.I18N && window.I18N[key] && window.I18N[key] !== key)
      ? window.I18N[key]
      : fallback;
    if (vars) {
      Object.entries(vars).forEach(([k, v]) => {
        text = text.replace(new RegExp(`\\{${k}\\}`, 'g'), String(v));
      });
    }
    return text;
  }

  window.closeToolbarMenus = function () {
    Object.values(MENU_IDS).forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.classList.remove('is-open');
    });
    Object.values(TRIGGER_IDS).forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.classList.remove('tb-menu-open');
    });
    _openKey = null;
  };

  window.toggleToolbarMenu = function (key, anchorEl, event) {
    if (event) {
      event.preventDefault();
      event.stopPropagation();
    }
    const menuId = MENU_IDS[key];
    const menu = menuId ? document.getElementById(menuId) : null;
    if (!menu) return;

    if (_openKey === key && menu.classList.contains('is-open')) {
      window.closeToolbarMenus();
      return;
    }

    if (window.HecosTooltip && typeof window.HecosTooltip.hide === 'function') {
      window.HecosTooltip.hide(true);
    }
    window.closeToolbarMenus();

    // Ensure popover lives on <body> so #input-bar's backdrop-filter never
    // creates a fixed-position containing block that pushes the menu off-screen.
    if (menu.parentElement !== document.body) {
      document.body.appendChild(menu);
    }

    menu.classList.add('is-open');
    if (anchorEl) anchorEl.classList.add('tb-menu-open');
    _openKey = key;

    const r = anchorEl ? anchorEl.getBoundingClientRect() : { left: 16, top: window.innerHeight - 80, bottom: window.innerHeight - 50 };
    const mr = menu.getBoundingClientRect();
    let left = r.left;
    if (left + mr.width > window.innerWidth - 8) left = window.innerWidth - mr.width - 8;
    let top = r.top - mr.height - 6;
    if (top < 8) top = r.bottom + 6;
    if (top + mr.height > window.innerHeight - 8) top = Math.max(8, window.innerHeight - mr.height - 8);
    menu.style.left = `${Math.round(Math.max(8, left))}px`;
    menu.style.top = `${Math.round(Math.max(8, top))}px`;
  };

  document.addEventListener('click', (e) => {
    if (!_openKey) return;
    if (!e.target.closest?.('.tb-pop-menu') && !e.target.closest?.('#btn-toolbar-attach, #btn-toolbar-more')) {
      window.closeToolbarMenus();
    }
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && _openKey) window.closeToolbarMenus();
  });
  window.addEventListener('resize', () => {
    if (_openKey) window.closeToolbarMenus();
  });

  // Extensible plugin registry so future HPM modules can add items to "⋯ More"
  window.HecosToolbarRegistry = window.HecosToolbarRegistry || {
    items: [],
    registerMoreItem(item) {
      if (!item || !item.id || !item.label) return;
      if (this.items.some((x) => x.id === item.id)) return;
      this.items.push(item);
      this.renderMoreItems();
    },
    renderMoreItems() {
      const slot = document.getElementById('tb-more-plugins-slot');
      if (!slot) return;
      if (!this.items.length) {
        slot.innerHTML = '';
        return;
      }
      slot.innerHTML = '<div class="tb-pop-sep"></div>';
      this.items.forEach((it) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'tb-pop-item';
        btn.setAttribute('role', 'menuitem');
        btn.id = `tb-more-item-${it.id}`;
        if (it.title) btn.title = it.title;
        const ic = document.createElement('i');
        ic.className = it.icon || 'fas fa-puzzle-piece';
        if (it.color) ic.style.color = it.color;
        const lbl = document.createElement('span');
        lbl.textContent = it.label;
        btn.appendChild(ic);
        btn.appendChild(lbl);
        btn.addEventListener('click', (ev) => {
          window.closeToolbarMenus();
          if (typeof it.onClick === 'function') it.onClick(ev);
        });
        slot.appendChild(btn);
      });
    }
  };

  // ── Proactive messages visibility toggle (persisted per browser) ──
  const PRO_KEY = 'hecos_hide_proactive_msgs';
  let _hideProactive = false;
  try { _hideProactive = localStorage.getItem(PRO_KEY) === '1'; } catch (_) {}

  window.applyProactiveVisibility = function () {
    const chatArea = document.getElementById('chat-area');
    const btn = document.getElementById('btn-toolbar-proactive');
    if (chatArea) {
      chatArea.classList.toggle('hide-proactive', _hideProactive);
    }
    const count = chatArea
      ? chatArea.querySelectorAll('.msg.is-proactive, .msg.cmp-proactive-msg').length
      : 0;
    const badge = document.getElementById('btn-toolbar-proactive-count');
    if (badge) {
      if (count > 0) {
        badge.textContent = count > 99 ? '99+' : String(count);
        badge.style.display = 'inline-block';
      } else {
        badge.style.display = 'none';
      }
    }
    if (btn) {
      btn.classList.toggle('proactive-active', !_hideProactive);
      btn.setAttribute('aria-pressed', _hideProactive ? 'false' : 'true');
      const tip = _hideProactive
        ? _tbTr('webui_chat_tb_proactive_hidden_tip', 'Proactive Messages: Hidden ({count}) — Click to show', { count })
        : _tbTr('webui_chat_tb_proactive_shown_tip', 'Proactive Messages: Shown ({count}) — Click to hide', { count });
      btn.title = tip;
      btn.setAttribute('aria-label', tip);
    }
  };

  window.updateProactiveToolbarBadge = function () {
    window.applyProactiveVisibility();
  };

  window.toggleProactiveMessages = function () {
    _hideProactive = !_hideProactive;
    try { localStorage.setItem(PRO_KEY, _hideProactive ? '1' : '0'); } catch (_) {}
    window.applyProactiveVisibility();
    if (typeof window.showToast === 'function') {
      const msg = _hideProactive
        ? _tbTr('webui_chat_tb_proactive_toast_off', 'Proactive messages hidden (still saved in DB)')
        : _tbTr('webui_chat_tb_proactive_toast_on', 'Proactive messages visible');
      window.showToast(msg);
    }
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => {
      window.applyProactiveVisibility();
      window.HecosToolbarRegistry.renderMoreItems();
    });
  } else {
    window.applyProactiveVisibility();
    window.HecosToolbarRegistry.renderMoreItems();
  }
})();

// ── Plan First Mode (icon-only button; status communicated via tooltip & glow) ──
window.hecosPlanFirstMode = false;

window.setPlanFirstMode = function(enabled, silent) {
  window.hecosPlanFirstMode = !!enabled;
  const btn = document.getElementById('btn-toolbar-plan');
  const input = document.getElementById('user-input');
  if (btn) {
    btn.classList.toggle('plan-first-active', window.hecosPlanFirstMode);
    btn.setAttribute('aria-pressed', window.hecosPlanFirstMode ? 'true' : 'false');
    const i18n = window.I18N || {};
    const tip = window.hecosPlanFirstMode
      ? (i18n.webui_chat_tb_plan_on_tip || 'Plan First: ON — Click to disable')
      : (i18n.webui_chat_tb_plan_off_tip || 'Plan First Mode — Design an Action Plan before executing');
    btn.title = tip;
    btn.setAttribute('aria-label', tip);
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
