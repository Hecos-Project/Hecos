/**
 * users_panel.js
 * ─────────────────────────────────────────────────────────────────────────────
 * Hecos Users — Config Panel Logic
 * Handles profile load/save, avatar upload, password change, and user registry
 * management (create, delete, list).
 * ─────────────────────────────────────────────────────────────────────────────
 */

let saveTimeout = null;

function debouncedSave() {
    clearTimeout(saveTimeout);
    saveTimeout = setTimeout(saveMyProfile, 800);
}

function _showSync() {
    const b = document.getElementById('sync-badge');
    if (!b) return;
    b.classList.add('visible');
    setTimeout(() => b.classList.remove('visible'), 2000);
}

function togglePass(id) {
    const el = document.getElementById(id);
    el.type = (el.type === 'password') ? 'text' : 'password';
}

// ─────────────────────────────────────────────────────────────────────────────
// Profile Load / Save
// ─────────────────────────────────────────────────────────────────────────────

async function loadMyProfile() {
    try {
        const r   = await fetch("/hecos/api/users/me/profile");
        const res = await r.json();
        if (res.ok && res.profile) {
            const p      = res.profile;
            const setVal = (id, val) => { const el = document.getElementById(id); if (el) el.value = val || ""; };

            // Identity
            setVal('my_display_name', p.display_name);
            setVal('my_language',     p.preferred_language || 'en');
            setVal('my_date_format',  p.date_format || 'auto');
            setVal('my_time_format',  p.time_format || 'auto');
            if (window.HecosDateTime) {
                window.HecosDateTime.setPrefs({
                    language: p.preferred_language || 'en',
                    date_format: p.date_format || 'auto',
                    time_format: p.time_format || 'auto',
                }, { silentBroadcast: true });
            }
            updateDateTimePreview();
            // Bio Metrics
            setVal('my_real_name',   p.real_name);
            setVal('my_age',         p.age);
            setVal('my_birthday',    p.birthday);
            setVal('my_height',      p.height);
            setVal('my_weight',      p.weight);
            setVal('my_gender',      p.gender);
            setVal('my_orientation', p.orientation);
            // Social
            setVal('my_family_parents',       p.family_parents);
            setVal('my_family_partner',       p.family_partner);
            setVal('my_family_siblings',      p.family_siblings);
            setVal('my_pets',                 p.pets);
            setVal('my_family_children',      p.family_children);
            setVal('my_family_grandchildren', p.family_grandchildren);
            // Career & Education
            setVal('my_title',         p.title);
            setVal('my_education',     p.education);
            setVal('my_job_main',      p.job_main);
            setVal('my_job_secondary', p.job_secondary);
            // Interests & Notes
            setVal('my_interests',   p.interests);
            setVal('my_bio_notes',   p.bio_notes);
            setVal('my_extra_notes', p.extra_notes);
            // Contact
            setVal('my_email',   p.email);
            setVal('my_phone',   p.phone);
            setVal('my_address', p.address);
            setVal('my_city',    p.city);

            if (p.avatar_path) {
                const img = document.getElementById('my_avatar_preview');
                img.src           = p.avatar_path + "?t=" + Date.now();
                img.style.display = "block";
                document.getElementById('my_avatar_placeholder').style.display = "none";
            }
        }
    } catch (e) { console.error("Load profile failed", e); }
}

function updateDateTimePreview() {
    const el = document.getElementById('my_datetime_preview');
    if (!el || !window.HecosDateTime) return;
    const lang = document.getElementById('my_language')?.value || 'en';
    const df   = document.getElementById('my_date_format')?.value || 'auto';
    const tf   = document.getElementById('my_time_format')?.value || 'auto';
    el.textContent = window.HecosDateTime.getPreviewText(df, tf, lang);
}

function onDateTimePrefChanged() {
    const lang = document.getElementById('my_language')?.value || 'en';
    const df   = document.getElementById('my_date_format')?.value || 'auto';
    const tf   = document.getElementById('my_time_format')?.value || 'auto';
    if (window.HecosDateTime) {
        window.HecosDateTime.setPrefs({ language: lang, date_format: df, time_format: tf });
    }
    updateDateTimePreview();
    saveMyProfile(false);
}

async function saveMyProfile(isLangChange = false) {
    const get = id => { const el = document.getElementById(id); return el ? el.value : ""; };
    const data = {
        display_name:           get('my_display_name'),
        preferred_language:     get('my_language'),
        date_format:            get('my_date_format') || 'auto',
        time_format:            get('my_time_format') || 'auto',
        real_name:              get('my_real_name'),
        age:                    get('my_age'),
        birthday:               get('my_birthday'),
        height:                 get('my_height'),
        weight:                 get('my_weight'),
        gender:                 get('my_gender'),
        orientation:            get('my_orientation'),
        family_parents:         get('my_family_parents'),
        family_partner:         get('my_family_partner'),
        family_siblings:        get('my_family_siblings'),
        pets:                   get('my_pets'),
        family_children:        get('my_family_children'),
        family_grandchildren:   get('my_family_grandchildren'),
        title:                  get('my_title'),
        education:              get('my_education'),
        job_main:               get('my_job_main'),
        job_secondary:          get('my_job_secondary'),
        interests:              get('my_interests'),
        bio_notes:              get('my_bio_notes'),
        extra_notes:            get('my_extra_notes'),
        email:                  get('my_email'),
        phone:                  get('my_phone'),
        address:                get('my_address'),
        city:                   get('my_city'),
    };
    try {
        const r   = await fetch("/hecos/api/users/me/profile", {
            method:  "PUT",
            headers: { "Content-Type": "application/json" },
            body:    JSON.stringify(data),
        });
        const res = await r.json();
        if (res.ok) {
            if (window.HecosDateTime) {
                window.HecosDateTime.setPrefs({
                    language: data.preferred_language || 'en',
                    date_format: data.date_format || 'auto',
                    time_format: data.time_format || 'auto',
                });
            }
            updateDateTimePreview();
            if (isLangChange) {
                _showSync();
                setTimeout(() => window.location.reload(), 1000);
            } else {
                _showSync();
            }
        }
    } catch (e) { console.error("Save profile failed", e); }
}

// ─────────────────────────────────────────────────────────────────────────────
// Avatar Upload
// ─────────────────────────────────────────────────────────────────────────────

async function uploadMyAvatar() {
    const file = document.getElementById('my_avatar_file').files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    try {
        const r   = await fetch("/hecos/api/users/me/avatar", { method: "POST", body: fd });
        const res = await r.json();
        if (res.ok) {
            const img           = document.getElementById('my_avatar_preview');
            img.src             = res.avatar_path + "?t=" + Date.now();
            img.style.display   = "block";
            document.getElementById('my_avatar_placeholder').style.display = "none";
            _showSync();
            if (typeof umLoadMedia === 'function') umLoadMedia();
        } else {
            alert(res.error || "Upload failed");
        }
    } catch (e) { console.error("Avatar upload failed", e); }
}

// ─────────────────────────────────────────────────────────────────────────────
// Password Change
// ─────────────────────────────────────────────────────────────────────────────

async function changeMyPassword() {
    const oldP = document.getElementById('sec_current_pass').value;
    const newP = document.getElementById('sec_new_pass').value;
    const stat = document.getElementById('sec-status');

    const showStatus = (msg, ok) => {
        stat.textContent        = msg;
        stat.style.background   = ok ? 'rgba(33,186,13,0.1)' : 'rgba(186,33,13,0.1)';
        stat.style.color        = ok ? '#21ba0d' : '#ff4444';
        stat.style.display      = 'block';
    };

    if (!oldP || !newP) {
        showStatus('Auth required', false);
        return;
    }
    try {
        const r   = await fetch("/hecos/api/users/me/password", {
            method:  "PUT",
            headers: { "Content-Type": "application/json" },
            body:    JSON.stringify({ password: newP, current_password: oldP }),
        });
        const res = await r.json();
        showStatus(res.ok ? 'Key Updated' : 'Failed', res.ok);
        if (res.ok) {
            document.getElementById('sec_new_pass').value     = '';
            document.getElementById('sec_current_pass').value = '';
        }
        setTimeout(() => stat.style.display = 'none', 4000);
    } catch (e) { showStatus('Error', false); }
}

// ─────────────────────────────────────────────────────────────────────────────
// User Registry (Admin)
// ─────────────────────────────────────────────────────────────────────────────

async function loadUsersData() {
    const container = document.getElementById("users-table-container");
    try {
        const r   = await fetch("/hecos/api/users");
        const res = await r.json();
        if (res.ok) {
            if (!res.users.length) {
                container.innerHTML = `<p style="color:var(--muted);font-size:11px;padding:20px;text-align:center;">Empty Registry.</p>`;
                return;
            }
            let html = `<table style="width:100%; border-collapse:collapse; text-align:left; font-size:10px;">
                <thead style="background:rgba(255,255,255,0.03); color:var(--accent);"><tr>
                    <th style="padding:8px;">User</th>
                    <th style="padding:8px;">Role</th>
                    <th style="padding:8px; text-align:right;">Actions</th>
                </tr></thead><tbody>`;
            res.users.forEach(u => {
                const isSelf  = u.username === "admin";
                const delBtn  = isSelf
                    ? `<i style="font-size:9px;color:var(--muted);">admin</i>`
                    : `<button class="btn btn-danger" style="padding:2px 4px; font-size:8px;" onclick="deleteUser('${u.username}')">X</button>`;
                html += `<tr style="border-bottom:1px solid rgba(255,255,255,0.05);">
                    <td style="padding:8px; font-weight:600;">${u.username}</td>
                    <td style="padding:8px; color:var(--muted);">${u.role}</td>
                    <td style="padding:8px; text-align:right; display:flex; gap:4px; justify-content:flex-end;">
                        <button class="btn btn-secondary" style="padding:2px 4px; font-size:8px;" onclick="usersExportSingle('${u.username}')" title="Export Profile">
                            <i class="fas fa-file-export"></i>
                        </button>
                        ${delBtn}
                    </td>
                </tr>`;
            });
            html += `</tbody></table>`;
            container.innerHTML = html;
        }
    } catch (e) { container.innerHTML = `<p style="color:var(--red); padding:10px;">Error</p>`; }
}

async function createUser() {
    const u = document.getElementById("new_user_name").value;
    const p = document.getElementById("new_user_pass").value;
    const r = document.getElementById("new_user_role").value;
    if (!u || !p) return;
    try {
        const resp = await fetch("/hecos/api/users", {
            method:  "POST",
            headers: { "Content-Type": "application/json" },
            body:    JSON.stringify({ username: u, password: p, role: r }),
        });
        const res = await resp.json();
        if (res.ok) {
            document.getElementById("new_user_name").value = "";
            document.getElementById("new_user_pass").value = "";
            loadUsersData();
            _showSync();
        } else { alert(res.error); }
    } catch (e) {}
}

async function deleteUser(username) {
    if (!confirm(`Delete ${username}?`)) return;
    try {
        const r   = await fetch(`/hecos/api/users/${username}`, { method: "DELETE" });
        const res = await r.json();
        if (res.ok) { loadUsersData(); _showSync(); }
    } catch (e) {}
}

// ─────────────────────────────────────────────────────────────────────────────
// Bootstrap
// ─────────────────────────────────────────────────────────────────────────────
loadMyProfile();
loadUsersData();

// ─────────────────────────────────────────────────────────────────────────────
// Backup / Restore / Export
// ─────────────────────────────────────────────────────────────────────────────

async function _usersDownloadJson(filename, content) {
    if (window.showSaveFilePicker) {
        try {
            const fh = await window.showSaveFilePicker({
                suggestedName: filename,
                types: [{ description: 'JSON', accept: { 'application/json': ['.json'] } }]
            });
            const w = await fh.createWritable();
            await w.write(content);
            await w.close();
            return;
        } catch(e) {
            if (e.name === 'AbortError') return;
        }
    }
    const blob = new Blob([content], { type: 'application/json' });
    const url  = URL.createObjectURL(blob);
    const a    = document.createElement('a');
    a.href = url; a.download = filename;
    document.body.appendChild(a); a.click();
    document.body.removeChild(a); URL.revokeObjectURL(url);
}

/** Backup all users (admin only) */
async function usersBackup() {
    try {
        if (window.showToast) showToast('Preparing users backup...', 'info');
        const res  = await fetch('/hecos/api/users/backup');
        const data = await res.json();
        if (!data.ok) throw new Error(data.error || 'Backup failed');

        const payload  = {
            type:        'hecos_users_backup',
            exported_at: new Date().toISOString(),
            users:       data.users
        };
        const filename = `hecos_users_backup_${new Date().toISOString().split('T')[0]}.json`;
        await _usersDownloadJson(filename, JSON.stringify(payload, null, 2));
        if (window.showToast) showToast(`Backup of ${data.count} users completed`, 'success');
    } catch(err) {
        console.error('[USERS] Backup error:', err);
        if (window.showToast) showToast(err.message, 'error');
        else alert('Backup error: ' + err.message);
    }
}

/** Export a single user's profile */
async function usersExportSingle(username) {
    try {
        const res  = await fetch(`/hecos/api/users/${username}/export`);
        const data = await res.json();
        if (!data.ok) throw new Error(data.error || 'Export failed');

        const payload  = {
            type:        'hecos_users_backup',
            exported_at: new Date().toISOString(),
            users:       [data.user]
        };
        const safeUser = (username || 'user').replace(/[^a-z0-9_]/gi, '_');
        const filename = `hecos_user_${safeUser}.json`;
        await _usersDownloadJson(filename, JSON.stringify(payload, null, 2));
        if (window.showToast) showToast(`Profile of ${username} exported`, 'success');
    } catch(err) {
        console.error('[USERS] Export error:', err);
        if (window.showToast) showToast(err.message, 'error');
        else alert('Export error: ' + err.message);
    }
}

/** Export MY own profile (works for any role) */
async function usersExportMe() {
    return usersExportSingle('me');
}

/** Restore users from a backup JSON file */
async function usersRestoreFile(event) {
    const file = event.target.files[0];
    if (!file) return;
    event.target.value = '';

    // merge = update existing profiles only (safe)
    // replace = also create missing users with temp password
    let mode = 'merge';
    const msg = 'Restore Users\n\nOK = Merge (update existing profiles, skip unknown users)\nCancel = Replace (also create missing users with temp password \'hecos\')';
    if (!confirm(msg)) {
        mode = 'replace';
        if (!confirm('⚠️ New users will be created with temporary password "hecos". Continue?')) return;
    }

    try {
        const text    = await file.text();
        const payload = JSON.parse(text);
        const users   = payload.users || payload;
        if (!Array.isArray(users)) throw new Error('Invalid file: users list missing.');

        if (window.showToast) showToast(`Restoring ${users.length} users...`, 'info');

        const res = await fetch('/hecos/api/users/restore', {
            method:  'POST',
            headers: { 'Content-Type': 'application/json' },
            body:    JSON.stringify({ users, mode })
        });
        const result = await res.json();
        if (!result.ok) throw new Error(result.error || 'Restore failed');

        const msg2 = `Restored ${result.imported} profiles` + (result.skipped ? ` (${result.skipped} skipped)` : '');
        if (window.showToast) showToast(msg2, 'success');
        loadUsersData();
        loadMyProfile();
    } catch(err) {
        console.error('[USERS] Restore error:', err);
        if (window.showToast) showToast(err.message, 'error');
        else alert('Error: ' + err.message);
    }
}

// ─────────────────────────────────────────────────────────────────────────────
// User Media Library
// ─────────────────────────────────────────────────────────────────────────────

let umMediaItems = [];
let umSelectedFiles = new Set();
let umActiveFilter = 'all';
let umContextMenuTarget = null;

// Initialization when script loads
setTimeout(() => {
    umLoadMedia();
}, 500);

document.querySelectorAll('.um-filter').forEach(f => {
  f.addEventListener('click', () => {
    document.querySelectorAll('.um-filter').forEach(el => el.classList.remove('active'));
    f.classList.add('active');
    umActiveFilter = f.dataset.type;
    umRenderGrid();
  });
});

document.addEventListener('click', (e) => {
  const cm = document.getElementById('um-context-menu');
  if (cm && !e.target.closest('#um-context-menu')) {
    cm.style.display = 'none';
  }
});

async function umLoadMedia() {
  try {
    const res = await fetch(`/hecos/api/users/me/media`);
    const data = await res.json();
    if (data.ok) {
      umMediaItems = data.media || [];
      umSelectedFiles.clear();
      umUpdateSelectionUI();
      umRenderGrid();
    }
  } catch (e) {
    console.error('Failed to load user media', e);
  }
}

function umRenderGrid() {
  const grid = document.getElementById('um-dropzone');
  if (!grid) return;
  grid.innerHTML = '';
  
  if (umMediaItems.length === 0) {
    grid.innerHTML = '<div style="grid-column: 1/-1; text-align: center; color: var(--muted); padding: 20px; font-size: 12px;">No media files found.<br>Drag and drop files here to upload.</div>';
    return;
  }
  
  const filtered = umActiveFilter === 'all' 
    ? umMediaItems 
    : umMediaItems.filter(i => i.type === umActiveFilter);
    
  if (filtered.length === 0) {
    grid.innerHTML = '<div style="grid-column: 1/-1; text-align: center; color: var(--muted); padding: 20px; font-size: 12px;">No files match the filter.</div>';
    return;
  }
  
  filtered.forEach((item) => {
    const el = document.createElement('div');
    el.className = 'pm-item' + (umSelectedFiles.has(item.name) ? ' selected' : '') + (item.is_avatar ? ' is-avatar' : '');
    el.dataset.name = item.name;
    
    let thumbHtml = '';
    if (item.type === 'image') {
      thumbHtml = `<img src="${item.url}" class="pm-item-thumb" loading="lazy">`;
    } else if (item.type === 'video') {
      thumbHtml = `
        <video class="pm-item-thumb" muted preload="metadata">
          <source src="${item.url}#t=0.1" type="video/mp4">
        </video>
        <div class="pm-item-icon" style="position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);font-size:24px;color:rgba(255,255,255,0.7);"><i class="fas fa-play-circle"></i></div>
      `;
    } else if (item.type === 'audio') {
      thumbHtml = `<div class="pm-item-icon" style="position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);font-size:24px;color:var(--accent);"><i class="fas fa-music"></i></div>`;
    } else {
      thumbHtml = `<div class="pm-item-icon" style="position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);font-size:24px;color:rgba(255,255,255,0.7);"><i class="fas fa-file"></i></div>`;
    }
    
    el.innerHTML = `
      ${thumbHtml}
      <div class="pm-item-type">${item.type}</div>
      ${item.is_avatar ? '<div class="pm-item-avatar-badge">AVATAR</div>' : ''}
      <div class="pm-item-name" style="position:absolute;bottom:0;left:0;right:0;background:rgba(0,0,0,0.6);color:white;font-size:9px;padding:2px 4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="${item.name}">${item.name}</div>
    `;
    
    el.addEventListener('click', (e) => {
      if (e.ctrlKey || e.metaKey) {
        umToggleSelection(item.name);
      } else if (e.shiftKey) {
        umToggleSelection(item.name);
      } else {
        if (umSelectedFiles.size === 1 && umSelectedFiles.has(item.name)) {
          umToggleSelection(item.name);
        } else {
          umSelectedFiles.clear();
          umSelectedFiles.add(item.name);
          umUpdateSelectionUI();
          umRenderGrid();
        }
      }
    });
    
    el.addEventListener('dblclick', () => {
      umViewItem(item);
    });
    
    el.addEventListener('contextmenu', (e) => {
      e.preventDefault();
      umContextMenuTarget = item;
      
      const setAvBtn = document.getElementById('um-cm-set-avatar');
      if (item.type === 'image' || item.type === 'video') {
        setAvBtn.style.display = 'flex';
      } else {
        setAvBtn.style.display = 'none';
      }
      
      const menu = document.getElementById('um-context-menu');
      menu.style.display = 'block';
      
      let x = e.clientX;
      let y = e.clientY;
      if (x + menu.offsetWidth > window.innerWidth) x = window.innerWidth - menu.offsetWidth;
      if (y + menu.offsetHeight > window.innerHeight) y = window.innerHeight - menu.offsetHeight;
      menu.style.left = x + 'px';
      menu.style.top = y + 'px';
    });
    
    grid.appendChild(el);
  });
}

function umToggleSelection(name) {
  if (umSelectedFiles.has(name)) umSelectedFiles.delete(name);
  else umSelectedFiles.add(name);
  umUpdateSelectionUI();
  umRenderGrid();
}

function umClearSelection() {
  umSelectedFiles.clear();
  umUpdateSelectionUI();
  umRenderGrid();
}

function umUpdateSelectionUI() {
  const bulk = document.getElementById('um-bulk-actions');
  const count = document.getElementById('um-selected-count');
  if (umSelectedFiles.size > 0) {
    bulk.style.display = 'flex';
    count.textContent = umSelectedFiles.size;
  } else {
    bulk.style.display = 'none';
  }
}

async function umUploadFiles(files) {
  if (!files || files.length === 0) return;
  const formData = new FormData();
  for (let i = 0; i < files.length; i++) {
    formData.append('file', files[i]);
  }
  try {
    const res = await fetch('/hecos/api/users/me/media/upload', {
      method: 'POST',
      body: formData
    });
    const data = await res.json();
    if (data.ok) {
      if (window.showToast) window.showToast(`Uploaded ${data.uploaded.length} files.`, 'success');
      umLoadMedia();
    } else {
      if (window.showToast) window.showToast(data.error || 'Upload failed', 'error');
    }
  } catch (err) {
    console.error('Upload failed', err);
    if (window.showToast) window.showToast('Upload failed', 'error');
  }
}

async function umDeleteSelected() {
  if (umSelectedFiles.size === 0) return;
  if (!confirm(`Delete ${umSelectedFiles.size} selected items?`)) return;
  
  try {
    const res = await fetch('/hecos/api/users/me/media/delete', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ filenames: Array.from(umSelectedFiles) })
    });
    const data = await res.json();
    if (data.ok) {
      if (window.showToast) window.showToast(`Deleted ${data.deleted_count} items.`, 'success');
      umSelectedFiles.clear();
      umLoadMedia();
    } else {
      if (window.showToast) window.showToast(data.error || 'Delete failed', 'error');
    }
  } catch (err) {
    console.error('Delete failed', err);
  }
}

async function umOpenFolder() {
  try {
    const res = await fetch('/hecos/api/users/me/media/open-folder', { method: 'POST' });
    const data = await res.json();
    if (!data.ok) {
      if (window.showToast) window.showToast(data.error || 'Failed to open folder', 'error');
    }
  } catch (err) {
    console.error('Open folder failed', err);
  }
}

function umViewItem(item) {
  if (window.HecosGallery) {
    const allGalleryItems = umMediaItems.filter(i => i.type === 'image' || i.type === 'video');
    let idx = allGalleryItems.findIndex(i => i.name === item.name);
    if (idx < 0) idx = 0; // fallback if it's audio or something
    
    window.HecosGallery.open(allGalleryItems, idx, {
      title: '<i class="fas fa-photo-video"></i> User Media'
    });
  } else {
    window.open(item.url, '_blank');
  }
}

// Context Menu Actions
setTimeout(() => {
    const umCmView = document.getElementById('um-cm-view');
    if (umCmView) {
        umCmView.addEventListener('click', () => {
          document.getElementById('um-context-menu').style.display = 'none';
          if (umContextMenuTarget) umViewItem(umContextMenuTarget);
        });
    }

    const umCmSetAv = document.getElementById('um-cm-set-avatar');
    if (umCmSetAv) {
        umCmSetAv.addEventListener('click', async () => {
          document.getElementById('um-context-menu').style.display = 'none';
          if (!umContextMenuTarget) return;
          try {
            const res = await fetch('/hecos/api/users/me/media/set-avatar', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ filename: umContextMenuTarget.name })
            });
            const data = await res.json();
            if (data.ok) {
              if (window.showToast) window.showToast('Avatar updated!', 'success');
              umLoadMedia();
              loadMyProfile(); // Reload main avatar view
            } else {
              if (window.showToast) window.showToast(data.error || 'Failed to set avatar', 'error');
            }
          } catch (err) {
            console.error('Set avatar failed', err);
          }
        });
    }

    const umCmRen = document.getElementById('um-cm-rename');
    if (umCmRen) {
        umCmRen.addEventListener('click', async () => {
          document.getElementById('um-context-menu').style.display = 'none';
          if (!umContextMenuTarget) return;
          
          const newName = prompt("New name for " + umContextMenuTarget.name + ":", umContextMenuTarget.name);
          if (!newName || newName === umContextMenuTarget.name) return;
          
          try {
            const res = await fetch('/hecos/api/users/me/media/rename', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ old_name: umContextMenuTarget.name, new_name: newName })
            });
            const data = await res.json();
            if (data.ok) {
              if (window.showToast) window.showToast('File renamed.', 'success');
              umLoadMedia();
            } else {
              if (window.showToast) window.showToast(data.error || 'Rename failed', 'error');
            }
          } catch (err) {
            console.error('Rename failed', err);
          }
        });
    }

    const umCmDel = document.getElementById('um-cm-delete');
    if (umCmDel) {
        umCmDel.addEventListener('click', () => {
          document.getElementById('um-context-menu').style.display = 'none';
          if (!umContextMenuTarget) return;
          umSelectedFiles.clear();
          umSelectedFiles.add(umContextMenuTarget.name);
          umDeleteSelected();
        });
    }
}, 500);
