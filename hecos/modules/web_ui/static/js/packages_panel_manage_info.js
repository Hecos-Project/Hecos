/**
 * packages_panel_manage.js
 * ─────────────────────────────────────────────────────────────────────────────
 * Manage logic for Hecos Package Manager (Status, Uninstall)
 */

window.hpmVerifyPackage = async function (id, name) {
  try {
    const _ti = (en, it, es) => { const l = (document.documentElement.lang || 'en').toLowerCase(); if (l.startsWith('it')) return it; if (l.startsWith('es')) return es; return en; };
    const lblVerifying = _ti('Verifying...', 'Verifica in corso...', 'Verificando...');
    if (typeof window.hpmSetProgress === 'function') window.hpmSetProgress(true, lblVerifying, 100);

    const res = await fetch(`/api/packages/${id}/verify`);
    const data = await res.json();

    if (typeof window.hpmSetProgress === 'function') window.hpmSetProgress(false);

    if (data.ok) {
      const lblHint = _ti('Double click anywhere to close', 'Fai doppio clic per chiudere', 'Haz doble clic para cerrar');
      const hintHTML = `<div style="font-size:0.75em;color:var(--muted);margin-top:15px;opacity:0.6;font-weight:normal;">${lblHint}</div>`;

      let htmlContent = '';

      if (data.status === 'valid') {
        const title = _ti('Verification Passed', 'Verifica Superata', 'Verificación Superada');
        const msg = _ti(`All files for package <b>${name}</b> are intact.`, `Tutti i file del pacchetto <b>${name}</b> sono integri.`, `Todos los archivos del paquete <b>${name}</b> están intactos.`);
        htmlContent = `<div style="text-align:center; padding: 10px 0;">
          <i class="fas fa-check-circle" style="margin-right:6px; color:var(--accent); font-size:1.5em; margin-bottom:8px; display:block;"></i>
          <b style="font-size:1.1em; color:var(--text)">${title}</b>
          <div style="font-size:0.9em; color:var(--muted); margin-top:8px;">${msg}</div>
          ${hintHTML}
        </div>`;
      } else if (data.status === 'unverified') {
        const title = _ti('Cannot Verify', 'Impossibile Verificare', 'No se puede verificar');
        htmlContent = `<div style="text-align:center; padding: 10px 0;">
          <i class="fas fa-info-circle" style="margin-right:6px; color:#3b82f6; font-size:1.5em; margin-bottom:8px; display:block;"></i>
          <b style="font-size:1.1em; color:var(--text)">${title}</b>
          <div style="font-size:0.9em; color:var(--muted); margin-top:8px;">${data.message}</div>
          ${hintHTML}
        </div>`;
      } else {
        const title = _ti('Verification Failed', 'Verifica Fallita', 'Verificación Fallida');
        let msg = _ti(`Package <b>${name}</b> has missing or modified files:`, `Il pacchetto <b>${name}</b> ha file mancanti o modificati:`, `El paquete <b>${name}</b> tiene archivos faltantes o modificados:`);
        msg += `<div style="max-height:120px; overflow-y:auto; font-size:0.85em; text-align:left; background:rgba(0,0,0,0.2); padding:8px; border-radius:6px; margin-top:10px; border:1px solid rgba(255,255,255,0.05);">`;
        if (data.missing_files && data.missing_files.length) {
          msg += `<strong style="color:#ef4444;">Missing:</strong><br>${data.missing_files.join('<br>')}<br><br>`;
        }
        if (data.modified_files && data.modified_files.length) {
          msg += `<strong style="color:#f59e0b;">Modified:</strong><br>${data.modified_files.join('<br>')}`;
        }
        msg += `</div>`;

        htmlContent = `<div style="text-align:center; padding: 10px 0;">
          <i class="fas fa-exclamation-triangle" style="margin-right:6px; color:#ef4444; font-size:1.5em; margin-bottom:8px; display:block;"></i>
          <b style="font-size:1.1em; color:var(--text)">${title}</b>
          <div style="font-size:0.9em; color:var(--muted); margin-top:8px;">${msg}</div>
          ${hintHTML}
        </div>`;
      }

      if (typeof window.hpmSetProgress === 'function') {
        window.hpmSetProgress(true, htmlContent, 100);
        const container = document.getElementById('hpm-install-progress');
        if (container) {
          container.ondblclick = () => window.hpmSetProgress(false);
          container.style.cursor = 'default';
        }
      }
    } else {
      if (window.showToast) window.showToast(`Verify error: ${data.error}`, 'error');
    }
  } catch (err) {
    if (typeof window.hpmSetProgress === 'function') window.hpmSetProgress(false);
    if (window.showToast) window.showToast(`${err.message}`, 'error');
  }
};

window.hpmInjectTab = function (installResult) {
  if (!installResult.config_panel) return;
  const { tab_id, tab_label, tab_icon } = installResult.config_panel;
  if (!tab_id) return;
  if (document.querySelector(`[data-panel="${tab_id}"]`)) return;
  const nav = document.querySelector('#config-sidebar-nav, .config-nav, .sidebar-nav');
  if (!nav) return;
  const li = document.createElement('li');
  li.setAttribute('data-panel', tab_id);
  li.className = 'nav-item hpm-injected';
  li.innerHTML = `
    <button class="nav-btn" onclick="showTab('${tab_id}')">
      <i class="fas ${tab_icon || 'fa-cube'}" style="margin-right:6px;"></i>
      ${window._hesc(tab_label || tab_id)}
    </button>`;
  nav.appendChild(li);
};

window.hpmRemoveTab = function (pkg_id) {
  document.querySelectorAll(`.hpm-injected[data-panel="${pkg_id}"]`).forEach(el => el.remove());
};

function _hpmEscSafe(str) {
  if (typeof window._hesc === 'function') return window._hesc(str);
  return String(str ?? '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;')
    .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function _ensureHpmInfoModal() {
  let modal = document.getElementById('hpm-info-modal');
  if (!modal) {
    modal = document.createElement('div');
    modal.id = 'hpm-info-modal';
    modal.className = 'modal-bg';
    modal.style.cssText = 'display:none;position:fixed;inset:0;width:100%;height:100%;background:rgba(0,0,0,0.78);z-index:10050;align-items:center;justify-content:center;padding:16px;box-sizing:border-box;';
    modal.innerHTML = `
      <div class="modal-content" style="background:var(--bg2, #1a1d27);border:1px solid var(--border-color, rgba(255,255,255,0.12));border-radius:14px;padding:22px;max-width:860px;width:100%;text-align:left;box-shadow:0 18px 48px rgba(0,0,0,0.6);display:flex;flex-direction:column;max-height:88vh;">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;border-bottom:1px solid var(--border-color, rgba(255,255,255,0.08));padding-bottom:12px;">
          <h2 id="hpm-info-modal-title" style="margin:0;font-size:1.25em;color:var(--text,#f1f5f9);display:flex;align-items:center;gap:8px;"></h2>
          <button type="button" class="btn btn-secondary" style="padding:4px 10px;font-size:13px;" onclick="document.getElementById('hpm-info-modal').style.display='none'" title="Close">&times;</button>
        </div>
        <div id="hpm-info-modal-text" style="margin:14px 0;color:var(--text,#e2e8f0);font-size:14px;overflow-y:auto;padding-right:6px;flex:1;"></div>
        <div class="modal-actions" style="display:flex;justify-content:flex-end;gap:8px;padding-top:10px;border-top:1px solid var(--border-color, rgba(255,255,255,0.08));">
          <button type="button" class="btn btn-secondary" onclick="document.getElementById('hpm-info-modal').style.display='none'">Close</button>
        </div>
      </div>
    `;
    modal.addEventListener('click', (ev) => {
      if (ev.target === modal) modal.style.display = 'none';
    });
    document.body.appendChild(modal);
  }
  return modal;
}

function _renderQuickReferenceBox(guide) {
  if (!guide) return '';
  const shortcuts = Array.isArray(guide.shortcuts) ? guide.shortcuts : [];
  const voices = Array.isArray(guide.voice_examples) ? guide.voice_examples : [];
  const tips = Array.isArray(guide.tips) ? guide.tips : [];
  if (!shortcuts.length && !voices.length && !tips.length) return '';

  let html = `
    <div style="margin-bottom:16px;padding:14px 16px;border-radius:10px;background:linear-gradient(135deg, rgba(16,185,129,0.09), rgba(59,130,246,0.07));border:1px solid rgba(16,185,129,0.28);">
      <div style="font-weight:700;font-size:12.5px;text-transform:uppercase;letter-spacing:.6px;color:#34d399;margin-bottom:10px;display:flex;align-items:center;gap:7px;">
        <i class="fas fa-compass"></i> Quick Reference
      </div>`;

  if (shortcuts.length) {
    html += `<div style="margin-bottom:10px;"><div style="font-size:12px;font-weight:700;color:var(--text);margin-bottom:5px;"><i class="fas fa-keyboard" style="color:#a78bfa;margin-right:6px;"></i>Shortcuts</div><ul style="margin:0;padding-left:18px;font-size:12.5px;color:var(--text);">`;
    shortcuts.forEach(s => { html += `<li style="margin-bottom:3px;">${_hpmEscSafe(s)}</li>`; });
    html += `</ul></div>`;
  }
  if (voices.length) {
    html += `<div style="margin-bottom:10px;"><div style="font-size:12px;font-weight:700;color:var(--text);margin-bottom:5px;"><i class="fas fa-microphone" style="color:#60a5fa;margin-right:6px;"></i>Voice &amp; Chat Examples</div><div style="display:flex;flex-wrap:wrap;gap:6px;">`;
    voices.forEach(v => { html += `<span style="background:rgba(59,130,246,0.14);border:1px solid rgba(59,130,246,0.3);color:#93c5fd;padding:3px 9px;border-radius:999px;font-size:12px;">&ldquo;${_hpmEscSafe(v)}&rdquo;</span>`; });
    html += `</div></div>`;
  }
  if (tips.length) {
    html += `<div><div style="font-size:12px;font-weight:700;color:var(--text);margin-bottom:5px;"><i class="fas fa-lightbulb" style="color:#fbbf24;margin-right:6px;"></i>Usage Highlights</div><ul style="margin:0;padding-left:18px;font-size:12.5px;color:var(--muted);">`;
    tips.forEach(t => { html += `<li style="margin-bottom:3px;">${_hpmEscSafe(t)}</li>`; });
    html += `</ul></div>`;
  }
  html += `</div>`;
  return html;
}

window.hpmShowDocs = async function (pkg_id, pkg_name) {
  try {
    const res = await fetch(`/api/packages/${encodeURIComponent(pkg_id)}/readme`);
    const data = await res.json();
    const modal = _ensureHpmInfoModal();
    const contentBox = modal.querySelector('.modal-content');
    if (contentBox) contentBox.style.maxWidth = '900px';

    let html = '';
    if (!data.ok) {
      html = `
        <div style="text-align:center;padding:40px 20px;background:var(--bg-card,#1e1e1e);border-radius:8px;border:1px dashed var(--border-color,#444);margin-top:10px;">
            <i class="fas fa-file-alt" style="font-size:42px;color:var(--muted,#888);margin-bottom:14px;"></i>
            <h3 style="margin:0 0 8px 0;color:var(--text,#fff);">No Documentation Available</h3>
            <p style="margin:0;color:var(--muted,#888);">This module does not include documentation yet.</p>
        </div>
      `;
    } else {
      let mdHtml = '';
      if (data.content) {
        try {
          if (typeof marked !== 'undefined') mdHtml = marked.parse(data.content);
          else if (window.marked && typeof window.marked.parse === 'function') mdHtml = window.marked.parse(data.content);
          else mdHtml = `<pre style="white-space:pre-wrap;font-family:monospace;font-size:13px;">${_hpmEscSafe(data.content)}</pre>`;
        } catch (e) {
          mdHtml = `<pre style="white-space:pre-wrap;font-family:monospace;font-size:13px;">${_hpmEscSafe(data.content)}</pre>`;
        }
      }

      const hasHtml = Boolean(data.has_html_guide && data.html_guide_url);
      const quickRefHtml = _renderQuickReferenceBox(data.guide);
      const canListen = Boolean(data.readme_path && window.DocReader && typeof window.DocReader.open === 'function');

      let toolbar = `<div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:12px;">`;
      toolbar += `<div style="display:flex;gap:6px;align-items:center;">`;
      if (hasHtml) {
        toolbar += `
          <button type="button" id="hpm-doc-tab-html" class="btn btn-primary" style="padding:5px 12px;font-size:12px;"
            onclick="document.getElementById('hpm-doc-pane-html').style.display='block';document.getElementById('hpm-doc-pane-md').style.display='none';this.className='btn btn-primary';document.getElementById('hpm-doc-tab-md').className='btn btn-secondary';">
            <i class="fas fa-book-open" style="margin-right:5px;"></i>Specialist Guide
          </button>
          <button type="button" id="hpm-doc-tab-md" class="btn btn-secondary" style="padding:5px 12px;font-size:12px;"
            onclick="document.getElementById('hpm-doc-pane-html').style.display='none';document.getElementById('hpm-doc-pane-md').style.display='block';this.className='btn btn-primary';document.getElementById('hpm-doc-tab-html').className='btn btn-secondary';">
            <i class="fas fa-file-lines" style="margin-right:5px;"></i>README
          </button>`;
      }
      toolbar += `</div><div style="display:flex;gap:6px;align-items:center;">`;
      if (canListen) {
        const safePath = _hpmEscSafe(data.readme_path).replace(/'/g, "\\'");
        toolbar += `
          <button type="button" class="btn btn-secondary" style="padding:5px 11px;font-size:12px;border-color:rgba(139,92,246,0.45);color:#c4b5fd;"
            onclick="document.getElementById('hpm-info-modal').style.display='none';window.DocReader.open('${safePath}');">
            <i class="fas fa-volume-up" style="margin-right:5px;"></i>Listen in Reader
          </button>`;
      }
      if (hasHtml) {
        toolbar += `
          <a href="${_hpmEscSafe(data.html_guide_url)}" target="_blank" rel="noopener" class="btn btn-secondary" style="padding:5px 11px;font-size:12px;text-decoration:none;">
            <i class="fas fa-arrow-up-right-from-square" style="margin-right:5px;"></i>Open Full Tab
          </a>`;
      }
      toolbar += `</div></div>`;

      html = toolbar;
      if (hasHtml) {
        html += `
          <div id="hpm-doc-pane-html" style="display:block;">
            <iframe src="${_hpmEscSafe(data.html_guide_url)}" style="width:100%;height:66vh;border:1px solid var(--border-color,rgba(255,255,255,0.1));border-radius:10px;background:#0d1018;" title="Documentation"></iframe>
          </div>
          <div id="hpm-doc-pane-md" style="display:none;text-align:left;font-size:14px;line-height:1.65;max-height:66vh;overflow-y:auto;padding-right:8px;" class="markdown-body">
            ${quickRefHtml}${mdHtml}
          </div>`;
      } else {
        html += `
          <div style="text-align:left;font-size:14px;line-height:1.65;max-height:68vh;overflow-y:auto;padding-right:8px;" class="markdown-body">
            ${quickRefHtml}${mdHtml}
          </div>`;
      }
    }

    const textEl = document.getElementById('hpm-info-modal-text');
    const titleEl = document.getElementById('hpm-info-modal-title');
    if (modal && textEl) {
      const displayName = (data && data.ok && data.name) ? data.name : (pkg_name || pkg_id);
      const verBadge = (data && data.ok && data.version) ? ` <span style="font-size:0.72em;opacity:0.65;font-weight:500;">v${_hpmEscSafe(data.version)}</span>` : '';
      if (titleEl) titleEl.innerHTML = `<i class="fas fa-book" style="color:#10b981;margin-right:8px;"></i>Documentation: ${_hpmEscSafe(displayName)}${verBadge}`;
      textEl.innerHTML = html;
      modal.style.display = 'flex';
    }
  } catch (err) {
    console.error(err);
    if (window.showToast) window.showToast('Network error while fetching documentation.', 'error');
  }
};

window.hpmOpenModuleGuide = function (pkg_id, pkg_name) {
  return window.hpmShowDocs(pkg_id, pkg_name);
};

window.hpmShowCapabilities = async function (pkg_id, pkg_name) {
  try {
    const res = await fetch(`/api/packages/${encodeURIComponent(pkg_id)}/capabilities`);
    const data = await res.json();
    if (!data.ok) {
      if (window.showToast) window.showToast('Error: ' + data.error, 'error');
      return;
    }
    const c = data.card;
    const modal = _ensureHpmInfoModal();
    const contentBox = modal.querySelector('.modal-content');
    if (contentBox) contentBox.style.maxWidth = '620px';

    // Format card as HTML
    let html = `
      <div style="text-align:left; font-size:13px; line-height:1.5;">
        <div style="margin-bottom:10px;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;">
          <div>
            <span style="display:inline-flex; align-items:center; padding:2px 8px; background:var(--bg3, #2a2a35); border-radius:20px; font-weight:bold; font-size:11px; margin-right:6px; border:1px solid rgba(255,255,255,0.12); line-height:1.2;">${_hpmEscSafe((c.type || '').toUpperCase())}</span>
            <span style="font-size:16px; font-weight:bold; color:var(--text);">${_hpmEscSafe(c.name)} <span style="opacity:0.5;font-weight:normal;font-size:12px;">v${_hpmEscSafe(c.version)}</span></span>
          </div>
          <button type="button" class="btn btn-secondary" style="padding:4px 10px;font-size:12px;border-color:rgba(16,185,129,0.4);color:#34d399;"
            onclick="window.hpmShowDocs('${_hpmEscSafe(c.id)}','${_hpmEscSafe(c.name).replace(/'/g, "\\'")}')">
            <i class="fas fa-book" style="margin-right:5px;"></i>Read Docs
          </button>
        </div>
        <p style="color:var(--muted); margin-bottom:15px; font-size:14px;">${_hpmEscSafe(c.description)}</p>
        ${_renderQuickReferenceBox({ shortcuts: c.shortcuts, voice_examples: c.voice_examples, tips: c.tips })}
        
        <table style="width:100%; border-collapse:collapse; margin-bottom:15px;">
          <tr style="border-bottom:1px solid var(--border-color);">
            <td style="padding:6px 0; color:var(--muted); width:40%;">Author</td>
            <td style="padding:6px 0; font-weight:500;">${_hpmEscSafe(c.author || 'Unknown')}</td>
          </tr>
          <tr style="border-bottom:1px solid var(--border-color);">
            <td style="padding:6px 0; color:var(--muted);">Has Widget</td>
            <td style="padding:6px 0;">${c.has_widget ? '<span style="color:#10b981;">Yes</span>' : 'No'}</td>
          </tr>
          <tr style="border-bottom:1px solid var(--border-color);">
            <td style="padding:6px 0; color:var(--muted);">Config Panel</td>
            <td style="padding:6px 0;">${c.has_config_panel ? '<span style="color:#10b981;">Yes</span>' : 'No'}</td>
          </tr>
          <tr style="border-bottom:1px solid var(--border-color);">
            <td style="padding:6px 0; color:var(--muted);">API Routes</td>
            <td style="padding:6px 0;">${c.has_api_routes ? '<span style="color:#10b981;">Yes</span>' : 'No'}</td>
          </tr>
          <tr style="border-bottom:1px solid var(--border-color);">
            <td style="padding:6px 0; color:var(--muted);">System Calls</td>
            <td style="padding:6px 0;">${c.has_system_calls ? '<span style="color:#10b981;">Yes</span>' : 'No'}</td>
          </tr>
        </table>
    `;

    if (c.llm_tools && c.llm_tools.length > 0) {
      html += `
        <div style="margin-bottom:10px;">
          <div style="font-weight:bold; margin-bottom:4px;">LLM Tools:</div>
          <div style="display:flex; flex-wrap:wrap; gap:5px;">
            ${c.llm_tools.map(t => `<span style="background:rgba(59,130,246,0.15); color:#3b82f6; padding:2px 8px; border-radius:20px; font-size:11px; border:1px solid rgba(59,130,246,0.3); font-weight:600;">${_hpmEscSafe(t)}</span>`).join('')}
          </div>
        </div>
      `;
    }

    if (c.slash_commands && c.slash_commands.length > 0) {
      html += `
        <div style="margin-bottom:10px;">
          <div style="font-weight:bold; margin-bottom:4px;">Slash Commands:</div>
          <div style="display:flex; flex-wrap:wrap; gap:5px;">
            ${c.slash_commands.map(cmd => `<span style="background:rgba(236,72,153,0.15); color:#ec4899; padding:2px 8px; border-radius:20px; font-size:11px; border:1px solid rgba(236,72,153,0.3); font-weight:600;">${_hpmEscSafe(cmd)}</span>`).join('')}
          </div>
        </div>
      `;
    }

    if (c.dependencies && c.dependencies.length > 0) {
      html += `
        <div style="margin-bottom:10px;">
          <div style="font-weight:bold; margin-bottom:4px; color:#60a5fa;">Dependencies (Hecos):</div>
          <div style="display:flex; flex-wrap:wrap; gap:5px;">
            ${c.dependencies.map(d => `<span style="background:rgba(59,130,246,0.15); color:#60a5fa; padding:2px 8px; border-radius:20px; font-size:11px; border:1px solid rgba(59,130,246,0.3); font-weight:600;">${_hpmEscSafe(d)}</span>`).join('')}
          </div>
        </div>
      `;
    }

    if (c.pip_requirements && c.pip_requirements.length > 0) {
      html += `
        <div style="margin-bottom:10px;">
          <div style="font-weight:bold; margin-bottom:4px; color:#fbbf24;">Dependencies (PIP):</div>
          <div style="display:flex; flex-wrap:wrap; gap:5px;">
            ${c.pip_requirements.map(p => {
        let clean = p.split('==')[0].split('>=')[0];
        return `<span style="background:rgba(245,158,11,0.15); color:#fbbf24; padding:2px 8px; border-radius:20px; font-size:11px; border:1px solid rgba(245,158,11,0.3); font-weight:600;">${_hpmEscSafe(clean)}</span>`;
      }).join('')}
          </div>
        </div>
      `;
    }

    if (c.syscall_notes || c.notes) {
      html += `<div style="margin-top:15px; padding:10px; background:var(--bg2); border-radius:6px; border:1px solid var(--border-color);">`;
      if (c.syscall_notes) html += `<div style="margin-bottom:6px;"><strong>Syscalls:</strong> <span style="color:var(--muted);">${_hpmEscSafe(c.syscall_notes)}</span></div>`;
      if (c.notes) html += `<div><strong>Notes:</strong> <span style="color:var(--muted);">${_hpmEscSafe(c.notes)}</span></div>`;
      html += `</div>`;
    }

    html += `</div>`;

    const textEl = document.getElementById('hpm-info-modal-text');
    const titleEl = document.getElementById('hpm-info-modal-title');
    if (modal && textEl) {
      if (titleEl) titleEl.innerHTML = `<i class="fas fa-info-circle" style="color:#3b82f6; margin-right:8px;"></i>Module Capabilities`;
      textEl.innerHTML = html;
      modal.style.display = 'flex';
    } else {
      alert(`Capabilities for ${c.name}:\n\nType: ${c.type}\nTools: ${c.llm_tools.join(', ')}\nCommands: ${c.slash_commands.join(', ')}`);
    }

  } catch (err) {
    if (window.showToast) window.showToast('Network error: ' + err.message, 'error');
  }
};

window.hpmHotReloadModule = async function (pkg_id, name) {

  const _ti = (en, it, es) => { const l = (document.documentElement.lang || 'en').toLowerCase(); if (l.startsWith('it')) return it; if (l.startsWith('es')) return es; return en; };
  if (typeof window.hpmSetProgress === 'function') {
    window.hpmSetProgress(true, `<i class="fas fa-sync fa-spin" style="margin-right:6px; color:#3b82f6;"></i> ${_ti('Reloading module...', 'Ricaricamento modulo...', 'Recargando módulo...')}`, 50);
  }

  try {
    const resp = await fetch(`/api/packages/${pkg_id}/hot_reload_module`, { method: 'POST' });
    const data = await resp.json();
    if (typeof window.hpmSetProgress === 'function') window.hpmSetProgress(false);

    if (data.ok) {
      if (window.showToast) window.showToast(`Module ${name} hot-reloaded!`, 'success');
    } else {
      if (window.showToast) window.showToast(`Reload failed: ${data.error}`, 'error');
    }
  } catch (err) {
    if (typeof window.hpmSetProgress === 'function') window.hpmSetProgress(false);
    if (window.showToast) window.showToast(`Network error: ${err.message}`, 'error');
  }
};

