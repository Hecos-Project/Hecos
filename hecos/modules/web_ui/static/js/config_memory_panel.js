// Config Memory Panel Logic (extracted from config_memory.html)
// ── RAG UI helpers ────────────────────────────────────────────────────────────

var allExpanded = false;
function toggleAllRagSources() {
  allExpanded = !allExpanded;
  const details = document.querySelectorAll('#rag-sources-list details');
  details.forEach(d => d.open = allExpanded);
  const btn = document.getElementById('btn-toggle-all-rag');
  if(btn) btn.innerHTML = allExpanded ? '<i class="fas fa-compress-alt"></i>' : '<i class="fas fa-expand-alt"></i>';
}

function loadRagStatus() {
  fetch('/api/rag/status?_=' + Date.now()).then(r => r.json()).then(data => {
    const badge = document.getElementById('rag-status-badge');
    const stats = document.getElementById('rag-stats-text');
    if (!badge) return;

    if (!data.ok) {
      badge.textContent = 'ERROR';
      badge.className = 'badge-pill badge-err';
      badge.style.background = '';
      if(stats) stats.textContent = 'Error: ' + (data.error || 'unknown');
      return;
    }

    const statusMap = {
      'ONLINE':   'badge-ok',
      'STANDBY':  'badge-neutral',
      'DEGRADED': 'badge-warn',
      'INDEXING': 'badge-accent'
    };
    badge.textContent = data.status || 'STANDBY';
    badge.className = 'badge-pill ' + (statusMap[data.status] || 'badge-neutral');
    badge.style.background = '';

    if (stats) {
      const topK = data.top_k !== undefined ? data.top_k : '5';
      const thr = data.threshold !== undefined ? data.threshold : '0.3';
      const chunks = data.total_chunks !== undefined ? data.total_chunks : '0';
      stats.innerHTML = `<strong>${chunks}</strong> chunks indexed | Model: <strong>${data.embedder || 'N/A'}</strong> | Top-K: <strong>${topK}</strong> | Threshold: <strong>${thr}</strong>`;
    }

    // Populate sources list
    loadRagSources();
  }).catch(e => {
    const badge = document.getElementById('rag-status-badge');
    if(badge) { badge.textContent = 'OFFLINE'; badge.className = 'badge-pill badge-err'; badge.style.background = ''; }
  });
}

function loadRagSources() {
  fetch('/api/rag/sources?_=' + Date.now()).then(r => r.json()).then(data => {
    const el = document.getElementById('rag-sources-list');
    if (!el) return;
    if (!data.ok || !data.sources || Object.keys(data.sources).length === 0) {
      el.innerHTML = '<span style="color:var(--muted)">No sources indexed yet.</span>';
      return;
    }
    let html = '';
    const grouped = {};
    for (const [src, meta] of Object.entries(data.sources)) {
      const ts = meta.ingested_at || '';
      let mKey = 'Unknown Date';
      if (ts.length >= 7) mKey = ts.substring(0, 7); // yyyy-mm
      if (!grouped[mKey]) grouped[mKey] = [];
      grouped[mKey].push({src, meta});
    }

    const sortedMonths = Object.keys(grouped).sort((a,b) => b.localeCompare(a));
    for (const month of sortedMonths) {
      let mLabel = month;
      if (month !== 'Unknown Date') {
         const d = new Date(month + "-01");
         if (!isNaN(d)) mLabel = d.toLocaleString('en-US', {month:'long', year:'numeric'}).toUpperCase();
      }
      
      const count = grouped[month].length;
      html += `<details style="margin-top:8px;">
                 <summary style="font-weight:700; color:var(--accent); font-size:10px; letter-spacing:0.5px; border-bottom:1px solid var(--border); padding:6px 0 4px 0; cursor:pointer; outline:none; user-select:none;">
                   ${mLabel} <span style="float:right; opacity:0.6; font-weight:normal;">[ ${count} ]</span>
                 </summary>
                 <div style="padding-left: 2px;">`;
      
      for (const item of grouped[month]) {
        const src = item.src;
        const chunks = item.meta.chunks || '?';
        const raw_ts = item.meta.ingested_at || '';
        let dayTime = raw_ts;
        if (raw_ts.includes(' ')) {
           const parts = raw_ts.split(' ');
           const dateParts = parts[0].split('-');
           const day = dateParts.length === 3 ? dateParts[2] : '';
           const timePart = parts[1].substring(0,5); 
           dayTime = `${day} ${mLabel.substring(0,3)} - ${timePart}`; 
        }

        html += `<div style="display:flex;justify-content:space-between;align-items:center;
                  padding:5px 0; border-bottom:1px solid rgba(255,255,255,0.05);">
          <div style="display:flex;flex-direction:column;flex:1;min-width:0;padding-right:8px;">
            <a href="#" onclick="ragViewSource('${src.replace(/'/g,"\\'")}', 'knowledge'); return false;" style="color:var(--accent); text-decoration:underline; overflow:hidden;text-overflow:ellipsis; white-space:nowrap; font-size:11px;"
                  title="Click to view contents of ${src}">${src}</a>
            <span style="color:var(--muted); font-size:9px;">${dayTime}</span>
          </div>
          <span style="color:var(--muted);white-space:nowrap;font-size:10px;">${chunks} chk</span>
          <button onclick="ragDeleteSource('${src.replace(/'/g,"\\'")}', 'knowledge')"
                  style="background:none;border:none;color:#e74c3c;cursor:pointer;font-size:12px;padding:0 4px 0 10px;"
                  title="Remove source">✕</button>
        </div>`;
      }
      html += `</div></details>`;
    }
    el.innerHTML = html;
  });
}

function ragIngestText() {
  const text  = document.getElementById('rag-ingest-text')?.value?.trim();
  const label = document.getElementById('rag-ingest-label')?.value?.trim() || 'user_note';
  if (!text) return;
  fetch('/api/rag/ingest', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({type:'text', content:text, source:label, namespace:'knowledge'})
  }).then(r => r.json()).then(d => {
    if (d.ok) {
      showToast(`Indexed ${d.chunks} chunk(s) as "${label}".`, 'success');
      document.getElementById('rag-ingest-text').value = '';
      setTimeout(() => { loadRagStatus(); }, 300);
    } else {
      showToast('Ingest error: ' + d.error, 'error');
    }
  });
}

function ragIngestFile() {
  const path = document.getElementById('rag-ingest-filepath')?.value?.trim();
  if (!path) return;
  fetch('/api/rag/ingest', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({type:'file', content:path, namespace:'documents'})
  }).then(r => r.json()).then(d => {
    if (d.ok) {
      showToast(`File indexed: ${d.chunks} chunk(s).`, 'success');
      document.getElementById('rag-ingest-filepath').value = '';
      setTimeout(() => { loadRagStatus(); }, 300);
    } else {
      showToast('File ingest error: ' + d.error, 'error');
    }
  });
}

var searchController = null;

function ragTestSearch() {
  const q = document.getElementById('rag-search-query')?.value?.trim();
  if (!q) return;
  const resEl = document.getElementById('rag-search-results');
  
  // Update UI state
  document.getElementById('rag-btn-search').style.display = 'none';
  document.getElementById('rag-btn-stop').style.display = 'block';
  
  resEl.style.display = 'block';
  resEl.innerHTML = '<span style="color:var(--muted)"><i class="fas fa-spinner fa-spin"></i> Searching...</span>';
  
  if (searchController) searchController.abort();
  searchController = new AbortController();
  
  fetch('/api/rag/search', {
    method:'POST',
    headers:{'Content-Type':'application/json'},
    body: JSON.stringify({query:q, top_k:5}),
    signal: searchController.signal
  }).then(r => r.json()).then(d => {
    resetSearchButtons();
    if (!d.ok || !d.results?.length) {
      resEl.innerHTML = '<span style="color:var(--muted)">No results found.</span>';
      return;
    }
    resEl.innerHTML = d.results.map((r,i) =>
      `<div style="padding:4px 0;border-bottom:1px solid var(--border);">
        <span style="color:var(--accent);font-weight:600;">[${i+1}]</span>
        <span style="color:var(--muted);font-size:10px;"> score:${r.score} src:${r.source||'—'}</span><br>
        <span>${r.text}</span>
       </div>`
    ).join('');
  }).catch(err => {
    resetSearchButtons();
    if (err.name === 'AbortError') {
      resEl.innerHTML = '<span style="color:var(--muted)">Search stopped by user.</span>';
    } else {
      resEl.innerHTML = `<span style="color:#e74c3c">Error: ${err.message}</span>`;
    }
  });
}

function ragStopSearch() {
  if (searchController) {
    searchController.abort();
    searchController = null;
  }
}

function resetSearchButtons() {
  document.getElementById('rag-btn-search').style.display = 'block';
  document.getElementById('rag-btn-stop').style.display = 'none';
}

function ragWipe() {
  if (!confirm('Wipe the entire RAG vector store? This cannot be undone.')) return;
  fetch('/api/rag/wipe', {method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({scope:'user'})})
    .then(r => r.json()).then(d => {
      if (d.ok) { showToast('Vector store wiped.', 'success'); loadRagStatus(); }
      else showToast('Wipe failed: ' + d.error, 'error');
    }).catch(err => showToast('Error: ' + err.message, 'error'));
}

function ragDeleteSource(source, namespace) {
  if (!confirm(`Remove source "${source}" from vector store?`)) return;
  fetch('/api/rag/delete_source', {method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({source, namespace})})
    .then(r => r.json()).then(d => {
      if (d.ok) { showToast('Source removed.', 'success'); loadRagStatus(); }
      else showToast('Error: ' + d.error, 'error');
    }).catch(err => showToast('Error: ' + err.message, 'error'));
}

function ragViewSource(source, namespace) {
  fetch(`/api/rag/source_chunks?source=${encodeURIComponent(source)}&namespace=${encodeURIComponent(namespace)}`)
    .then(r => r.json())
    .then(d => {
      if (!d.ok) {
        showToast('Error fetching chunks: ' + d.error, 'error');
        return;
      }
      if (!d.chunks || d.chunks.length === 0) {
        showToast('No contents found for this source.', 'warning');
        return;
      }
      
      const contentHtml = d.chunks.map((c, i) => `
        <div style="margin-bottom:10px; padding-bottom:10px; border-bottom:1px solid rgba(255,255,255,0.1);">
          <div style="font-size:10px; color:var(--accent); margin-bottom:4px;">Chunk ${i+1}</div>
          <div style="white-space:pre-wrap; font-size:12px; color:var(--text);">${c}</div>
        </div>
      `).join('');
      
      const modal = document.createElement('div');
      modal.style.position = 'fixed';
      modal.style.top = '50%';
      modal.style.left = '50%';
      modal.style.transform = 'translate(-50%, -50%)';
      modal.style.background = 'var(--surface-color, #1e1e1e)';
      modal.style.border = '1px solid var(--border)';
      modal.style.padding = '20px';
      modal.style.zIndex = '9999';
      modal.style.width = '600px';
      modal.style.maxWidth = '90vw';
      modal.style.maxHeight = '80vh';
      modal.style.overflowY = 'auto';
      modal.style.boxShadow = '0 10px 30px rgba(0,0,0,0.5)';
      modal.innerHTML = `
        <div style="display:flex; justify-content:space-between; margin-bottom:15px;">
          <h3 style="margin:0; color:var(--accent);">Source: ${source}</h3>
          <button onclick="this.parentElement.parentElement.remove()" style="background:none; border:none; color:var(--text); cursor:pointer; font-size:16px;">✕</button>
        </div>
        ${contentHtml}
      `;
      document.body.appendChild(modal);
    })
    .catch(err => showToast('Error: ' + err.message, 'error'));
}

// Auto-load RAG status when memory panel is activated
document.addEventListener('DOMContentLoaded', () => {
  setTimeout(loadRagStatus, 800);
});

// ── Chat History Backup / Restore ─────────────────────────────────────────────

async function backupChatHistory() {
  try {
    if (window.showToast) showToast('Preparing chat backup...', 'info');
    const res = await fetch('/api/chat/sessions/backup');
    if (!res.ok) throw new Error('Backup request failed');
    const data = await res.json();
    if (!data.ok) throw new Error(data.error || 'Backup failed');

    const filename = `hecos_chat_backup_${new Date().toISOString().split('T')[0]}.json`;
    const content  = JSON.stringify(data, null, 2);

    if (window.showSaveFilePicker) {
      try {
        const fh = await window.showSaveFilePicker({
          suggestedName: filename,
          types: [{ description: 'JSON', accept: { 'application/json': ['.json'] } }]
        });
        const w = await fh.createWritable();
        await w.write(content);
        await w.close();
      } catch(e) {
        if (e.name === 'AbortError') return;
        throw e;
      }
    } else {
      const blob = new Blob([content], { type: 'application/json' });
      const url  = URL.createObjectURL(blob);
      const a    = document.createElement('a');
      a.href = url; a.download = filename;
      document.body.appendChild(a); a.click();
      document.body.removeChild(a); URL.revokeObjectURL(url);
    }
    if (window.showToast) showToast(`Backup di ${data.session_count} sessioni completato`, 'success');
  } catch(err) {
    console.error('[MEMORY] Chat backup error:', err);
    if (window.showToast) showToast(err.message, 'error');
    else alert('Backup error: ' + err.message);
  }
}

async function restoreChatHistory(event) {
  const file = event.target.files[0];
  if (!file) return;
  event.target.value = '';

  let mode = 'duplicate';
  const msg = 'Ripristino Cronologia Chat\n\nOK = Aggiungi copie (sicuro)\nAnnulla = Sostituisci tutto (cancella le sessioni esistenti)';
  if (!confirm(msg)) {
    mode = 'replace';
    if (!confirm('⚠️ Attenzione: TUTTE le sessioni esistenti verranno cancellate. Continuare?')) return;
  }

  try {
    const text    = await file.text();
    const payload = JSON.parse(text);
    const sessions = payload.sessions || payload.chat?.sessions || [];
    if (!Array.isArray(sessions)) throw new Error('File non valido: sessioni mancanti.');

    if (window.showToast) showToast(`Ripristino di ${sessions.length} sessioni...`, 'info');

    const res = await fetch('/api/chat/sessions/restore', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sessions, mode })
    });
    const result = await res.json();
    if (!result.ok) throw new Error(result.error || 'Restore failed');

    if (window.showToast) showToast(`Ripristinate ${result.restored_sessions} sessioni (${result.restored_messages} messaggi)`, 'success');
    loadMemoryStatus();
  } catch(err) {
    console.error('[MEMORY] Chat restore error:', err);
    if (window.showToast) showToast(err.message, 'error');
    else alert('Errore: ' + err.message);
  }
}
// ── RAG Sources Backup / Restore ─────────────────────────────────────────────

async function ragBackupSources() {
  try {
    if (window.showToast) showToast('Esportazione knowledge base RAG...', 'info');

    // Use the NEW full backup endpoint — includes actual text chunks
    const res = await fetch('/api/rag/backup');
    if (!res.ok) throw new Error('Backup request failed');
    const data = await res.json();
    if (!data.ok) throw new Error(data.error || 'Backup failed');

    const payload = {
      type: 'hecos_rag_backup_full',
      exported_at: data.exported_at || new Date().toISOString(),
      source_count: data.source_count,
      sources: data.sources   // array: [{source, namespace, user_id, meta, chunks:[...testi...]}]
    };

    const filename = `hecos_rag_backup_${new Date().toISOString().split('T')[0]}.json`;
    const content  = JSON.stringify(payload, null, 2);

    if (window.showSaveFilePicker) {
      try {
        const fh = await window.showSaveFilePicker({
          suggestedName: filename,
          types: [{ description: 'JSON Backup RAG', accept: { 'application/json': ['.json'] } }]
        });
        const w = await fh.createWritable();
        await w.write(content);
        await w.close();
      } catch(e) {
        if (e.name === 'AbortError') return;
        throw e;
      }
    } else {
      const blob = new Blob([content], { type: 'application/json' });
      const url  = URL.createObjectURL(blob);
      const a    = document.createElement('a');
      a.href = url; a.download = filename;
      document.body.appendChild(a); a.click();
      document.body.removeChild(a); URL.revokeObjectURL(url);
    }
    if (window.showToast) showToast(`Backup RAG completato (${data.source_count} fonti con testi)`, 'success');
  } catch(err) {
    console.error('[RAG] Backup error:', err);
    if (window.showToast) showToast(err.message, 'error');
    else alert('Errore backup RAG: ' + err.message);
  }
}

async function ragRestoreSources(event) {
  const file = event.target.files[0];
  if (!file) return;
  event.target.value = '';

  try {
    const text    = await file.text();
    const payload = JSON.parse(text);

    // Support both old (object) and new (array) format
    let sourcesArray = [];
    if (Array.isArray(payload.sources)) {
      // New full format: [{source, namespace, user_id, chunks:[...]}]
      sourcesArray = payload.sources.filter(s => s.chunks && s.chunks.length > 0);
    } else if (payload.sources && typeof payload.sources === 'object') {
      // Old metadata-only format — no chunks to restore
      if (window.showToast) showToast('Questo backup contiene solo metadati, non i testi. Esegui un nuovo backup per ottenere la versione completa.', 'warning');
      return;
    }

    if (sourcesArray.length === 0) {
      if (window.showToast) showToast('Nessuna fonte con testo trovata nel backup.', 'warning');
      return;
    }

    const sourceNames = sourcesArray.map(s => s.source);
    const listHtml = sourceNames.map(s => `\u2022 ${s}`).join('\n');
    if (!confirm(
      `Trovate ${sourcesArray.length} fonti nel backup:\n\n${listHtml}\n\nProcedere con il ripristino automatico nel RAG?`
    )) return;

    if (window.showToast) showToast(`Ripristino di ${sourcesArray.length} fonti in corso...`, 'info');

    const res = await fetch('/api/rag/restore', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sources: sourcesArray })
    });
    const result = await res.json();
    if (!result.ok) throw new Error(result.error || 'Restore failed');

    if (window.showToast) showToast(
      `Ripristinate ${result.restored_sources} fonti${result.skipped > 0 ? ` (${result.skipped} saltate)` : ''}`,
      result.skipped > 0 ? 'warning' : 'success'
    );
    // Refresh RAG status to show the newly restored sources
    setTimeout(loadRagStatus, 800);

  } catch(err) {
    console.error('[RAG] Restore error:', err);
    if (window.showToast) showToast(err.message, 'error');
    else alert('Errore restore RAG: ' + err.message);
  }
}
