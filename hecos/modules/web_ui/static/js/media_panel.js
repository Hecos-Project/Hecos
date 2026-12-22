/**
 * media_panel.js
 * ─────────────────────────────────────────────────────────────────────────────
 * Hecos Media Player — Config Panel Logic
 * Reads translations from window.mpT (set by config_media_player.html).
 * Supports audio & video playback, playlist editing (+File / +Folder),
 * native HecosFilePicker browsing, and Drag & Drop of files & folders.
 * ─────────────────────────────────────────────────────────────────────────────
 */

var mpT = window.mpT || {};
var mpLastQueueHash = "";
var _mpMediaExts = new Set([
    '.mp3', '.wav', '.ogg', '.oga', '.flac', '.aac', '.m4a', '.opus', '.wma',
    '.mp4', '.webm', '.ogv', '.mov', '.m4v', '.mkv', '.avi'
]);

function _mpEscHtml(s) {
    return String(s ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function _mpEscJs(s) {
    return String(s ?? '').replace(/\\/g, '\\\\').replace(/'/g, "\\'");
}

function _mpToast(msg, type) {
    if (typeof window.showToast === 'function') {
        window.showToast(msg, type || 'info');
    } else {
        console.log(`[MP] ${msg}`);
    }
}

function _mpGetPicker() {
    if (typeof HecosFilePicker !== 'undefined') return HecosFilePicker;
    try {
        if (window.parent && window.parent.HecosFilePicker) return window.parent.HecosFilePicker;
    } catch (_) {}
    return null;
}

function _mpDefaultStartPath() {
    const rootVal = (document.getElementById('mp-cfg-root') || {}).value;
    return (rootVal && rootVal.trim()) ? rootVal.trim() : 'C:\\';
}

(function initMPPanel() {
    populateMPSettings();
    mpLoadPlaylists();
    mpRefreshStatus();
    mpBindPanelDropzone();
    if (window._mpStatusPoll) clearInterval(window._mpStatusPoll);
    window._mpStatusPoll = setInterval(mpRefreshStatus, 5000);
})();

// ─────────────────────────────────────────────────────────────────────────────
// Playback Control
// ─────────────────────────────────────────────────────────────────────────────

function mpControl(action, extra) {
    const body = { action };
    if (extra) Object.assign(body, extra);
    return fetch('/api/media_player/control', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
    }).then(r => r.json()).then(d => {
        mpRefreshStatus();
        if (action === 'shuffle' || action === 'repeat' || action === 'play_playlist' || action === 'play') {
            setTimeout(() => { mpRefreshStatus(); mpRefreshQueue(); }, 250);
        }
        return d;
    }).catch(e => console.warn('[MP] control error', e));
}

function mpTogglePlay() { mpControl('pause'); }

function mpSeek(e) {
    const bar = e.currentTarget;
    const rect = bar.getBoundingClientRect();
    const percent = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const totalEl = document.getElementById('mp-time-total');
    const total = parseFloat((totalEl && totalEl.dataset.seconds) || 0);
    if (total > 0) mpControl('seek', { seconds: percent * total });
}

function mpSetVolume(vol) {
    const el = document.getElementById('mp-volume-val');
    if (el) el.textContent = vol;
    mpControl('volume', { volume: parseInt(vol, 10) });
}

// ─────────────────────────────────────────────────────────────────────────────
// Quick Open File / Folder (Play Immediately, Zero-Copy Local Paths)
// ─────────────────────────────────────────────────────────────────────────────

function mpOpenFileAndPlay() {
    const picker = _mpGetPicker();
    if (!picker) { alert(mpT.filePickerMissing || 'File picker not loaded.'); return; }
    picker.open({
        title: 'Select Audio or Video File',
        initialPath: _mpDefaultStartPath(),
        mode: 'file',
        onSelect: async (path) => {
            if (!path) return;
            const d = await mpControl('play', { path });
            if (d && d.ok) {
                _mpToast(`Playing: ${path.split(/[\\/]/).pop()}`, 'success');
            }
        }
    });
}

function mpOpenFolderAndPlay() {
    const picker = _mpGetPicker();
    if (!picker) { alert(mpT.filePickerMissing || 'File picker not loaded.'); return; }
    picker.open({
        title: 'Select Media Folder (Auto-creates Playlist)',
        initialPath: _mpDefaultStartPath(),
        mode: 'dir',
        onSelect: async (folderPath) => {
            if (!folderPath) return;
            const d = await mpControl('scan_folder', { path: folderPath, save_as: '', recursive: true });
            if (d && d.ok) {
                _mpToast(d.message || 'Folder loaded & playing', 'success');
                mpLoadPlaylists();
                mpRefreshStatus();
                mpRefreshQueue();
            } else {
                _mpToast((d && d.error) || 'No playable media found', 'error');
            }
        }
    });
}

// ─────────────────────────────────────────────────────────────────────────────
// Drag & Drop Helper (Supports Individual Files AND Recursive Folders)
// ─────────────────────────────────────────────────────────────────────────────

function _mpIsPlayableName(name) {
    const idx = name.lastIndexOf('.');
    if (idx < 0) return false;
    return _mpMediaExts.has(name.slice(idx).toLowerCase());
}

async function _mpReadAllDirEntries(dirReader) {
    const entries = [];
    while (true) {
        const batch = await new Promise((resolve) => {
            dirReader.readEntries(res => resolve(res || []), () => resolve([]));
        });
        if (!batch.length) break;
        entries.push(...batch);
    }
    return entries;
}

async function _mpCollectEntryFiles(entry, outFiles) {
    if (!entry) return;
    if (entry.isFile) {
        const file = await new Promise((resolve) => entry.file(f => resolve(f), () => resolve(null)));
        if (file && _mpIsPlayableName(file.name)) outFiles.push(file);
    } else if (entry.isDirectory) {
        const children = await _mpReadAllDirEntries(entry.createReader());
        for (const ch of children) {
            await _mpCollectEntryFiles(ch, outFiles);
        }
    }
}

async function _mpExtractDroppedMedia(dataTransfer) {
    const files = [];
    let folderName = '';
    const items = dataTransfer && dataTransfer.items ? Array.from(dataTransfer.items) : [];

    if (items.length && typeof items[0].webkitGetAsEntry === 'function') {
        const entries = items.map(it => it.webkitGetAsEntry()).filter(Boolean);
        for (const en of entries) {
            if (en.isDirectory && !folderName) folderName = en.name;
            await _mpCollectEntryFiles(en, files);
        }
    } else if (dataTransfer && dataTransfer.files) {
        for (const f of Array.from(dataTransfer.files)) {
            if (_mpIsPlayableName(f.name)) files.push(f);
        }
    }
    return { files, folderName };
}

async function mpHandleDropTransfer(dataTransfer, targetPlaylist, statusEl) {
    const origHtml = statusEl ? statusEl.innerHTML : '';
    if (statusEl) {
        statusEl.innerHTML = '<i class="fas fa-spinner fa-spin" style="color:var(--accent);"></i> <span>Scanning dropped files...</span>';
    }
    try {
        const { files, folderName } = await _mpExtractDroppedMedia(dataTransfer);
        if (!files.length) {
            _mpToast('No supported audio or video files found in drop.', 'warning');
            return;
        }
        const plName = targetPlaylist || folderName || '';
        if (statusEl) {
            statusEl.innerHTML = `<i class="fas fa-spinner fa-spin" style="color:var(--accent);"></i> <span>Loading ${files.length} media file(s)...</span>`;
        }

        const fd = new FormData();
        if (plName) fd.append('playlist_name', plName);
        fd.append('auto_play', targetPlaylist ? 'false' : 'true');
        files.forEach(f => fd.append('files', f, f.name));

        const r = await fetch('/api/media_player/drop_upload', { method: 'POST', body: fd });
        const d = await r.json();
        if (d.ok) {
            _mpToast(`Added ${d.added} track(s) to "${d.playlist}"`, 'success');
            await mpLoadPlaylists();
            mpRefreshStatus();
            mpRefreshQueue();
            if (targetPlaylist) {
                mpTogglePlaylistItems(targetPlaylist, true);
            }
        } else {
            _mpToast(d.error || 'Drop failed', 'error');
        }
    } catch (e) {
        console.error('[MP] drop error', e);
        _mpToast('Drop upload error', 'error');
    } finally {
        if (statusEl) statusEl.innerHTML = origHtml;
    }
}

function mpBindPanelDropzone() {
    const dz = document.getElementById('mp-panel-dropzone');
    if (!dz || dz.dataset.bound === '1') return;
    dz.dataset.bound = '1';

    ['dragenter', 'dragover'].forEach(ev => {
        dz.addEventListener(ev, (e) => {
            e.preventDefault();
            e.stopPropagation();
            dz.classList.add('is-dragover');
        });
    });
    ['dragleave', 'drop'].forEach(ev => {
        dz.addEventListener(ev, (e) => {
            e.preventDefault();
            e.stopPropagation();
            dz.classList.remove('is-dragover');
        });
    });
    dz.addEventListener('drop', (e) => {
        const statusEl = document.getElementById('mp-dropzone-status');
        mpHandleDropTransfer(e.dataTransfer, null, statusEl);
    });
}

// ─────────────────────────────────────────────────────────────────────────────
// Status Polling
// ─────────────────────────────────────────────────────────────────────────────

async function mpRefreshStatus() {
    try {
        const r = await fetch('/api/media_player/status');
        const d = await r.json();
        if (!d.ok) return;

        const trackEl = document.getElementById('mp-track-name');
        const plEl    = document.getElementById('mp-playlist-name');
        if (trackEl) trackEl.textContent = d.track ? d.track.split(/[\\/]/).pop() : '—';
        if (plEl)    plEl.textContent    = d.playlist || mpT.noPlaylist || '';

        const badge = document.getElementById('mp-status-badge');
        if (badge) {
            if      (d.playing) badge.textContent = mpT.playing || 'Playing';
            else if (d.track)   badge.textContent = mpT.paused  || 'Paused';
            else                badge.textContent = mpT.idle    || 'Idle';
            badge.style.background = d.playing ? 'var(--accent)' : 'var(--bg2)';
            badge.style.color      = d.playing ? 'black' : 'var(--muted)';
        }

        const playBtn = document.getElementById('mp-btn-play');
        if (playBtn) {
            playBtn.innerHTML = d.playing ? '<i class="fas fa-pause"></i>' : '<i class="fas fa-play"></i>';
        }

        const fill      = document.getElementById('mp-progress-fill');
        const timeCurr  = document.getElementById('mp-time-current');
        const timeTotal = document.getElementById('mp-time-total');
        if (fill && d.length > 0) {
            fill.style.width = ((d.position / d.length) * 100).toFixed(1) + '%';
            if (timeCurr)  timeCurr.textContent = formatTime(d.position);
            if (timeTotal) {
                timeTotal.textContent     = formatTime(d.length);
                timeTotal.dataset.seconds = d.length;
            }
        } else {
            if (fill)      fill.style.width = '0%';
            if (timeCurr)  timeCurr.textContent = '0:00';
            if (timeTotal) timeTotal.textContent = '0:00';
        }

        const volSlider = document.getElementById('mp-volume');
        const volVal    = document.getElementById('mp-volume-val');
        if (volSlider && d.volume >= 0 && !volSlider.matches(':active')) {
            volSlider.value = d.volume;
            if (volVal) volVal.textContent = d.volume;
        }

        const shBtn = document.getElementById('mp-btn-shuffle');
        const reBtn = document.getElementById('mp-btn-repeat');
        if (shBtn) { shBtn.style.opacity = d.shuffle ? '1' : '0.5'; shBtn.style.color = d.shuffle ? 'var(--accent)' : 'inherit'; }
        if (reBtn) { reBtn.style.opacity = d.repeat  ? '1' : '0.5'; reBtn.style.color = d.repeat  ? 'var(--accent)' : 'inherit'; }

        const qc = document.getElementById('mp-queue-container');
        if (qc && qc.style.display === 'block') {
            mpRefreshQueue();
        }
    } catch (e) { console.error('[MP] status error', e); }
}

// ─────────────────────────────────────────────────────────────────────────────
// Queue
// ─────────────────────────────────────────────────────────────────────────────

function mpToggleQueueView() {
    const qc  = document.getElementById('mp-queue-container');
    const btn = document.getElementById('mp-toggle-queue');
    if (!qc || !btn) return;
    if (qc.style.display === 'none') {
        qc.style.display = 'block';
        btn.textContent  = `${mpT.hideQueue || 'Hide Queue'} ▲`;
        mpRefreshQueue();
    } else {
        qc.style.display = 'none';
        btn.textContent  = `${mpT.showQueue || 'Show Queue'} ▼`;
    }
}

async function mpRefreshQueue() {
    try {
        const r = await fetch('/api/media_player/queue');
        const d = await r.json();
        if (!d.ok) return;

        const currentIdx = (typeof d.current === 'number') ? d.current : d.index;
        const hash = JSON.stringify(d.queue) + ':' + currentIdx;
        if (hash === mpLastQueueHash) return;
        mpLastQueueHash = hash;

        const countEl = document.getElementById('mp-queue-count');
        if (countEl) countEl.textContent = `${d.queue.length} ${mpT.tracks || 'Tracks'}`;
        const list = document.getElementById('mp-queue-list');
        if (!list) return;
        list.innerHTML = d.queue.map((item, i) => {
            const active = (i === currentIdx);
            const ico = item.type === 'video' ? '<i class="fas fa-film" style="opacity:.65; margin-right:5px;"></i>' : '<i class="fas fa-music" style="opacity:.5; margin-right:5px;"></i>';
            return `<div onclick="mpControl('play_at', {index:${i}})" style="padding:4px 8px; border-radius:4px; margin-bottom:2px; cursor:pointer; background:${active ? 'rgba(var(--accent-rgb),0.14)' : 'transparent'}; color:${active ? 'var(--accent)' : 'inherit'};">
                <span style="opacity:0.5; font-size:10px; min-width:18px; display:inline-block;">${i + 1}</span>
                ${ico}${_mpEscHtml(item.name)}
            </div>`;
        }).join('');
    } catch (e) {}
}

// ─────────────────────────────────────────────────────────────────────────────
// Playlists (with +File, +Folder, and per-row Drag & Drop)
// ─────────────────────────────────────────────────────────────────────────────

function _mpRowDomId(name) {
    return 'pl-items-' + encodeURIComponent(name).replace(/[^a-zA-Z0-9_-]/g, '_');
}

async function mpLoadPlaylists() {
    try {
        const r    = await fetch('/api/media_player/playlists');
        const d    = await r.json();
        const cont = document.getElementById('mp-playlists-list');
        if (!cont) return;
        if (!d.ok || !d.playlists || d.playlists.length === 0) {
            cont.innerHTML = `<span style="color:var(--muted); font-size:13px;">${_mpEscHtml(mpT.noPlaylists || 'No playlists available')}</span>`;
            return;
        }
        cont.innerHTML = d.playlists.map(pl => {
            const safeJs   = _mpEscJs(pl.name);
            const safeHtml = _mpEscHtml(pl.name);
            const itemsId  = _mpRowDomId(pl.name);
            const count    = pl.count !== undefined ? pl.count : (pl.items ? pl.items.length : 0);
            return `
            <div class="playlist-row" data-pl-name="${safeHtml}">
                <div class="playlist-header" onclick="mpTogglePlaylistItems('${safeJs}')">
                    <span style="font-size:15px;"><i class="fas fa-folder" style="color:var(--accent); opacity:0.85;"></i></span>
                    <span class="playlist-title">${safeHtml}</span>
                    <span class="playlist-meta">${count} ${_mpEscHtml(mpT.tracks || 'Tracks')}</span>
                    <button type="button" class="btn btn-secondary btn-xs" style="padding:3px 7px; font-size:11px;" onclick="event.stopPropagation(); mpAddFileToPlaylist('${safeJs}')" title="Add audio/video file to this playlist"><i class="fas fa-plus"></i> File</button>
                    <button type="button" class="btn btn-secondary btn-xs" style="padding:3px 7px; font-size:11px;" onclick="event.stopPropagation(); mpAddFolderToPlaylist('${safeJs}')" title="Add folder to this playlist"><i class="fas fa-folder-plus"></i> Folder</button>
                    <button type="button" class="btn btn-secondary btn-xs btn-circle" style="width:24px; height:24px; padding:0; border:none;" onclick="event.stopPropagation(); mpControl('play_playlist',{name:'${safeJs}'})" title="Play All"><i class="fas fa-play"></i></button>
                    <button type="button" class="btn btn-danger btn-xs btn-circle" style="width:24px; height:24px; padding:0; border:none;" onclick="event.stopPropagation(); mpDeletePlaylist('${safeJs}')" title="Delete playlist"><i class="fas fa-trash-alt"></i></button>
                </div>
                <div class="playlist-items" id="${itemsId}">
                    <div style="padding:10px; text-align:center; opacity:0.5; font-size:11px;">Loading tracks...</div>
                </div>
            </div>`;
        }).join('');

        // Enable drag & drop directly onto any playlist row to append files to it
        cont.querySelectorAll('.playlist-row').forEach(row => {
            const plName = row.dataset.plName;
            ['dragenter', 'dragover'].forEach(ev => {
                row.addEventListener(ev, (e) => { e.preventDefault(); e.stopPropagation(); row.classList.add('is-dragover'); });
            });
            ['dragleave', 'drop'].forEach(ev => {
                row.addEventListener(ev, (e) => { e.preventDefault(); e.stopPropagation(); row.classList.remove('is-dragover'); });
            });
            row.addEventListener('drop', (e) => {
                mpHandleDropTransfer(e.dataTransfer, plName, null);
            });
        });
    } catch (e) { console.error('[MP] load playlists error', e); }
}

async function mpTogglePlaylistItems(name, forceOpen = false) {
    const container = document.getElementById(_mpRowDomId(name));
    if (!container) return;
    if (!forceOpen && container.style.display === 'block') {
        container.style.display = 'none';
        return;
    }

    container.style.display = 'block';
    try {
        const r = await fetch(`/api/media_player/playlists/${encodeURIComponent(name)}`);
        const d = await r.json();
        if (!d.ok || !d.playlist) {
            container.innerHTML = `<div style="padding:10px; color:var(--red); font-size:11px;">Error loading playlist</div>`;
            return;
        }
        const items = d.playlist.items || [];
        if (items.length === 0) {
            container.innerHTML = `<div style="padding:10px; opacity:0.6; font-size:11px;">No tracks yet — click <strong>+ File</strong>, <strong>+ Folder</strong>, or drop media onto this playlist.</div>`;
            return;
        }
        const safeJs = _mpEscJs(name);
        container.innerHTML = `<div style="margin-top:8px;">${items.map((item, i) => {
            const ico = item.type === 'video' ? '<i class="fas fa-film" style="opacity:.6;"></i>' : '<i class="fas fa-music" style="opacity:.45;"></i>';
            return `
            <div class="track-row">
                <span style="opacity:0.4; font-size:10px; width:18px;">${i + 1}</span>
                <span style="font-size:11px;">${ico}</span>
                <span class="track-name" onclick="mpControl('play_playlist', {name:'${safeJs}', index:${i}})" title="${_mpEscHtml(item.name)}">${_mpEscHtml(item.name)}</span>
                <button type="button" class="btn btn-ghost btn-xs" onclick="mpRemoveTrackFromPlaylist('${safeJs}', ${i})" style="color:var(--red); opacity:0.7; padding:2px 4px;"><i class="fas fa-trash-alt"></i></button>
            </div>`;
        }).join('')}</div>`;
    } catch (e) {
        container.innerHTML = `<div style="padding:10px; color:var(--red); font-size:11px;">Fetch error</div>`;
    }
}

function mpAddFileToPlaylist(playlistName) {
    const picker = _mpGetPicker();
    if (!picker) { alert(mpT.filePickerMissing || 'File picker not loaded.'); return; }
    picker.open({
        title: `Add Audio/Video to "${playlistName}"`,
        initialPath: _mpDefaultStartPath(),
        mode: 'file',
        onSelect: async (filePath) => {
            if (!filePath) return;
            try {
                const r = await fetch(`/api/media_player/playlists/${encodeURIComponent(playlistName)}/add`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ path: filePath })
                });
                const d = await r.json();
                if (d.ok) {
                    _mpToast(`Added "${filePath.split(/[\\/]/).pop()}" to "${playlistName}"`, 'success');
                    await mpLoadPlaylists();
                    mpTogglePlaylistItems(playlistName, true);
                } else {
                    _mpToast(d.error || 'Error adding file', 'error');
                }
            } catch (e) { console.error('[MP] add file error', e); }
        }
    });
}

function mpAddFolderToPlaylist(playlistName) {
    const picker = _mpGetPicker();
    if (!picker) { alert(mpT.filePickerMissing || 'File picker not loaded.'); return; }
    picker.open({
        title: `Add Folder to "${playlistName}"`,
        initialPath: _mpDefaultStartPath(),
        mode: 'dir',
        onSelect: async (folderPath) => {
            if (!folderPath) return;
            try {
                const r = await fetch(`/api/media_player/playlists/${encodeURIComponent(playlistName)}/add_folder`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ path: folderPath, recursive: true })
                });
                const d = await r.json();
                if (d.ok) {
                    _mpToast(`Added ${d.added} track(s) to "${playlistName}"`, 'success');
                    await mpLoadPlaylists();
                    mpTogglePlaylistItems(playlistName, true);
                } else {
                    _mpToast(d.error || 'Error scanning folder', 'error');
                }
            } catch (e) { console.error('[MP] add folder error', e); }
        }
    });
}

async function mpRemoveTrackFromPlaylist(playlistName, index) {
    const trackLabel = `Track ${index + 1}`;
    const msg = (mpT.deleteTrack && mpT.deleteTrack.replace) ? mpT.deleteTrack.replace('{name}', trackLabel) : `Remove ${trackLabel}?`;
    if (!confirm(msg)) return;
    try {
        const r = await fetch(`/api/media_player/playlists/${encodeURIComponent(playlistName)}/items/${index}`, { method: 'DELETE' });
        const d = await r.json();
        if (d.ok) {
            await mpLoadPlaylists();
            mpTogglePlaylistItems(playlistName, true);
        }
    } catch (e) { console.error('[MP] remove track error', e); }
}

async function mpCreatePlaylist() {
    const nameEl = document.getElementById('mp-new-playlist');
    const name   = (nameEl && nameEl.value.trim()) || '';
    if (!name) return;
    await fetch('/api/media_player/playlists', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, items: [] })
    });
    if (nameEl) nameEl.value = '';
    await mpLoadPlaylists();
    mpTogglePlaylistItems(name, true);
}

async function mpDeletePlaylist(name) {
    const msg = (mpT.deleteConfirm && mpT.deleteConfirm.replace) ? mpT.deleteConfirm.replace('{name}', name) : `Delete "${name}"?`;
    if (!confirm(msg)) return;
    await fetch('/api/media_player/playlists/' + encodeURIComponent(name), { method: 'DELETE' });
    mpLoadPlaylists();
}

async function mpScanFolder() {
    const folder = (document.getElementById('mp-scan-folder')  || {}).value || '';
    const saveAs = (document.getElementById('mp-scan-save-as') || {}).value || '';
    if (!folder) return;
    try {
        const r = await fetch('/api/media_player/control', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'scan_folder', path: folder, save_as: saveAs, recursive: true })
        });
        const d = await r.json();
        if (d.ok) {
            _mpToast(d.message || 'Folder scanned', 'success');
            mpLoadPlaylists();
            mpRefreshStatus();
            mpRefreshQueue();
        } else {
            alert(`${mpT.scanError || 'Scan Error'}: ${d.error}`);
        }
    } catch (e) {}
}

// ─────────────────────────────────────────────────────────────────────────────
// File Picker Helpers (fixed mode: 'dir' for HecosFilePicker)
// ─────────────────────────────────────────────────────────────────────────────

function mpBrowseRoot() {
    const current = (document.getElementById('mp-cfg-root') || {}).value || 'C:\\';
    const picker = _mpGetPicker();
    if (picker) {
        picker.open({
            title: mpT.pickerMediaRoot || 'Media Root Dir',
            initialPath: current,
            mode: 'dir',
            onSelect: (path) => { document.getElementById('mp-cfg-root').value = path; }
        });
    } else { alert(mpT.filePickerMissing || 'File picker not loaded.'); }
}

function mpBrowseScanFolder() {
    const current = (document.getElementById('mp-scan-folder') || {}).value || _mpDefaultStartPath();
    const picker = _mpGetPicker();
    if (picker) {
        picker.open({
            title: mpT.pickerScan || 'Scan for Playlists',
            initialPath: current,
            mode: 'dir',
            onSelect: (path) => { document.getElementById('mp-scan-folder').value = path; }
        });
    } else { alert(mpT.filePickerMissing || 'File picker not loaded.'); }
}

// ─────────────────────────────────────────────────────────────────────────────
// Config Payload (called by config_mapper.js and standalone Save button)
// ─────────────────────────────────────────────────────────────────────────────

function populateMPSettings() {
    const _mc = (typeof window !== 'undefined' && window.mediaConfig) ? window.mediaConfig : (typeof mediaConfig !== 'undefined' ? mediaConfig : null);
    const mp  = (_mc && _mc.media_player) ? _mc.media_player : {};
    const setV = (id, val) => { const e = document.getElementById(id); if (e) e.value   = val; };
    const setC = (id, val) => { const e = document.getElementById(id); if (e) e.checked = !!val; };
    setV('mp-cfg-volume',          mp.default_volume ?? 80);
    setV('mp-cfg-backend',         mp.preferred_backend || 'auto');
    setV('mp-cfg-root',            mp.media_root_dir || '');
    setV('mp-cfg-autoload',        mp.autoload_playlist || '');
    setV('mp-cfg-thumb',           mp.drive_thumb_size || 'medium');
    setC('mp-cfg-autoadvance',     mp.auto_advance !== false);
    setC('mp-cfg-shuffle',         mp.shuffle_default ?? false);
    setC('mp-cfg-repeat',          mp.repeat_queue ?? false);
    setC('mp-cfg-autoplay-video',  mp.autoplay_video ?? false);
    setC('mp-cfg-autoplay-audio',  mp.autoplay_audio ?? false);
    setC('mp-cfg-filmstrip',       mp.show_filmstrip !== false);
}

function buildMPPayload() {
    const get = id => { const el = document.getElementById(id); return el ? el.value : null; };
    const ck  = id => { const el = document.getElementById(id); return el ? el.checked : false; };
    return {
        default_volume:    parseInt(get('mp-cfg-volume'), 10) || 80,
        preferred_backend: get('mp-cfg-backend')              || 'auto',
        media_root_dir:    get('mp-cfg-root')                 || '',
        autoload_playlist: get('mp-cfg-autoload')             || '',
        drive_thumb_size:  get('mp-cfg-thumb')                || 'medium',
        auto_advance:      ck('mp-cfg-autoadvance'),
        shuffle_default:   ck('mp-cfg-shuffle'),
        repeat_queue:      ck('mp-cfg-repeat'),
        autoplay_video:    ck('mp-cfg-autoplay-video'),
        autoplay_audio:    ck('mp-cfg-autoplay-audio'),
        show_filmstrip:    ck('mp-cfg-filmstrip'),
    };
}
window.buildMPPayload = buildMPPayload;

// ─────────────────────────────────────────────────────────────────────────────
// Utility
// ─────────────────────────────────────────────────────────────────────────────

function formatTime(s) {
    if (!s || isNaN(s)) return "0:00";
    const m  = Math.floor(s / 60);
    const rs = Math.floor(s % 60);
    return `${m}:${rs < 10 ? '0' : ''}${rs}`;
}
