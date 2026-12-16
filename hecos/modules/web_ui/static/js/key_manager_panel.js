// Key Manager Panel Logic (extracted from key_manager.html)
// ── Key Manager UI ──────────────────────────────────────────────
function kmStatusBadge(status) {
  const map = {
    valid:        ['km-badge-valid', '🟢 ' + (window.t ? window.t('webui_km_status_valid') : 'Valid')],
    unknown:      ['km-badge-unknown', '⚪ ' + (window.t ? window.t('webui_km_status_unknown') : 'Unknown')],
    rate_limited: ['km-badge-rate', '🟡 ' + (window.t ? window.t('webui_km_status_rate') : 'Rate Limited')],
    invalid:      ['km-badge-invalid', '🔴 ' + (window.t ? window.t('webui_km_status_invalid') : 'Invalid')],
  };
  const [cls, label] = map[status] || ['km-badge-unknown', '⚪ ?'];
  return `<span class="km-badge ${cls}">${label}</span>`;
}

function kmRender(data) {
  const container = document.getElementById('km-providers-container');
  if (!container) return;
  container.innerHTML = '';

  const providers = Object.keys(data);
  if (!providers.length) {
    container.innerHTML = `<div class="card" style="color:var(--muted);text-align:center;padding:20px;">${window.t ? window.t('webui_km_none') : 'No keys loaded.'}</div>`;
    return;
  }

  let totalAvail = 0, totalAll = 0;

  for (const provider of providers) {
    const keys = data[provider];
    totalAll += keys.length;
    totalAvail += keys.filter(k => k.available).length;

    const rows = keys.map((k, idx) => {
      const cooldownHtml = k.cooldown_remaining > 0
        ? `<span class="km-cooldown">⏱ cooldown: ${k.cooldown_remaining}s</span>` : '';
      const canReset = k.status !== 'valid' && k.status !== 'unknown';
      const canRemove = k.source === 'keys_yaml';
      return `
        <div class="km-key-row" data-provider="${provider}" data-idx="${idx}" id="km-key-${provider}-${idx}">
          ${kmStatusBadge(k.status)}
          <div class="km-key-info">
            <div class="km-key-masked">${k.value}</div>
            ${k.description ? `<div class="km-key-desc">${k.description}</div>` : ''}
            <div class="km-key-source" id="km-msg-${provider}-${idx}">${window.t ? window.t('webui_km_source') : 'source'}: ${k.source} ${cooldownHtml}</div>
          </div>
          <div class="km-actions">
            <button class="btn btn-secondary btn-km-sm" onclick="kmValidateKey('${provider}','${k.value}', ${idx})" title="${window.t ? window.t('webui_km_btn_validate') : 'Test Key'}"><i class="fas fa-vial"></i> ${window.t ? window.t('webui_km_btn_validate') : 'Test'}</button>
            ${canReset ? `<button class="btn btn-secondary btn-km-sm" onclick="kmResetKey('${provider}','${k.value}')">↺ Reset</button>` : ''}
            ${canRemove ? `<button class="btn btn-danger btn-km-sm" onclick="kmRemoveKey('${provider}','${k.value}')"><i class="fas fa-times"></i></button>` : ''}
          </div>
        </div>`;
    }).join('');

    const avail = keys.filter(k => k.available).length;
    const rateL = keys.filter(k => k.status === 'rate_limited').length;
    const inv   = keys.filter(k => k.status === 'invalid').length;

    const card = document.createElement('div');
    card.className = 'card km-provider-block';
    card.innerHTML = `
      <div class="card-title" style="text-transform:uppercase;font-size:13px;letter-spacing:.05em;">
        ${provider}
      </div>
      <div class="km-count-bar">
        <span class="km-count-item">${window.t ? window.t('webui_km_total') : 'Total'}: ${keys.length}</span>
        <span class="km-count-item" style="color:var(--green)">✓ ${avail} ${window.t ? window.t('webui_km_available') : 'available'}</span>
        ${rateL ? `<span class="km-count-item" style="color:var(--yellow)">⏱ ${rateL} ${window.t ? window.t('webui_km_cooldown') : 'in cooldown'}</span>` : ''}
        ${inv ? `<span class="km-count-item" style="color:var(--red)">✗ ${inv} ${window.t ? window.t('webui_km_status_invalid') : 'invalid'}</span>` : ''}
      </div>
      ${rows}
      <div style="margin-top:8px; display:flex; gap:8px;">
        <button class="btn btn-secondary btn-km-sm" onclick="kmValidateProvider('${provider}')"><i class="fas fa-vial"></i> ${window.t ? window.t('webui_km_btn_validate_prov') : 'Validate All'}</button>
        <button class="btn btn-secondary btn-km-sm" onclick="kmResetProvider('${provider}')">↺ ${window.t ? window.t('webui_km_btn_reset_prov') : 'Reset provider'}</button>
      </div>
    `;
    container.appendChild(card);
  }

  const gs = document.getElementById('km-global-status');
  gs.textContent = `${providers.length} provider · ${totalAvail}/${totalAll} chiavi disponibili`;
  gs.style.color = totalAvail === 0 ? 'var(--red)' : totalAvail < totalAll ? 'var(--yellow)' : 'var(--green)';
}

function kmRefresh() {
  fetch('/api/keys/status')
    .then(r => r.json())
    .then(d => { if (d.ok) kmRender(d.data); else console.warn('[KM]', d.error); })
    .catch(e => console.error('[KM] refresh error:', e));
}

function kmReloadAll() {
  fetch('/api/keys/reload', {method: 'POST'})
    .then(r => r.json())
    .then(d => { if (d.ok) { kmRefresh(); } })
    .catch(e => console.error('[KM] reload error:', e));
}

function kmResetKey(provider, value) {
  fetch(`/api/keys/reset`, {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify({provider, value})
  }).then(r => r.json()).then(d => { if (d.ok) kmRefresh(); });
}

function kmValidateKey(provider, value, idx) {
  const row = document.getElementById(`km-key-${provider}-${idx}`);
  const msg = document.getElementById(`km-msg-${provider}-${idx}`);
  if (row) row.style.opacity = '0.5';
  if (msg) msg.textContent = '⏱ Validating...';

  fetch(`/api/keys/validate`, {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify({provider, value})
  }).then(r => r.json()).then(d => {
    if (d.ok) {
      if (msg) msg.textContent = d.result.message;
      kmRefresh();
    } else {
      if (msg) msg.textContent = '❌ Error: ' + d.error;
    }
    if (row) row.style.opacity = '1';
  });
}

function kmValidateProvider(provider) {
  fetch(`/api/keys/validate_provider`, {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify({provider})
  }).then(r => r.json()).then(d => { 
    if (d.ok) kmRefresh(); 
    else alert('Errore validazione: ' + d.error);
  });
}

function kmResetProvider(provider) {
  fetch(`/api/keys/reset_provider`, {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify({provider})
  }).then(r => r.json()).then(d => { if (d.ok) kmRefresh(); });
}

function kmRemoveKey(provider, value) {
  if (!confirm(`Rimuovere la chiave ${value} per "${provider}"?`)) return;
  fetch('/api/keys/remove', {
    method: 'DELETE',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify({provider, value})
  }).then(r => r.json()).then(d => {
    if (d.ok) kmRefresh();
    else alert('Errore: ' + (d.error || 'impossibile rimuovere chiave'));
  });
}

function kmAddKey() {
  const providerSel = document.getElementById('km-add-provider').value;
  const provider = providerSel === 'custom'
    ? document.getElementById('km-custom-provider-name').value.trim()
    : providerSel;
  const value = document.getElementById('km-add-value').value.trim();
  const desc  = document.getElementById('km-add-desc').value.trim();
  const toEnv = document.getElementById('km-add-to-env').checked;
  const fb    = document.getElementById('km-add-feedback');

  if (!provider) { fb.textContent = '⚠️ Specifica il nome del provider.'; fb.style.color='var(--red)'; return; }
  if (!value)    { fb.textContent = '⚠️ Inserisci il valore della chiave.'; fb.style.color='var(--red)'; return; }

  fetch('/api/keys/add', {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify({provider, value, description: desc, save_to_env: toEnv})
  }).then(r => r.json()).then(d => {
    if (d.ok) {
      fb.textContent = toEnv ? '✅ Chiave aggiunta al file .env' : '✅ Chiave aggiunta a keys.yaml';
      fb.style.color = 'var(--green)';
      document.getElementById('km-add-value').value = '';
      document.getElementById('km-add-desc').value  = '';
      setTimeout(kmRefresh, 400);
    } else {
      fb.textContent = '⚠️ ' + (d.error || 'Errore aggiunta chiave');
      fb.style.color = 'var(--red)';
    }
  });
}

// Handle custom provider select
document.getElementById('km-add-provider')?.addEventListener('change', function() {
  document.getElementById('km-custom-provider-field').style.display =
    this.value === 'custom' ? '' : 'none';
});

// Auto-load on tab activation
(function() {
  const panel = document.getElementById('tab-keymanager');
  if (!panel) return;
  const observer = new MutationObserver(() => {
    if (panel.classList.contains('active') || panel.style.display !== 'none') {
      kmRefresh();
    }
  });
  observer.observe(panel, {attributes: true, attributeFilter: ['class', 'style']});
  // Also load immediately if panel is already visible
  if (panel.classList.contains('active')) kmRefresh();
})();
// ── Advanced Settings ──────────────────────────────────────────────
function kmToggleAdvanced() {
  const body  = document.getElementById('km-advanced-body');
  const arrow = document.getElementById('km-adv-arrow');
  const open  = body.style.display !== 'none';
  body.style.display  = open ? 'none' : '';
  arrow.style.transform = open ? '' : 'rotate(180deg)';
  if (!open) kmLoadAdvanced();
}

function kmLoadAdvanced() {
  fetch('/hecos/api/keymanager/settings')
    .then(r => r.json())
    .then(d => {
      if (d.ok && d.settings) {
        const s = d.settings;
        const el = (id) => document.getElementById(id);
        if (s.cloud_timeout   !== undefined) el('km-cloud-timeout').value = s.cloud_timeout;
        if (s.cooldown        !== undefined) el('km-cooldown').value       = s.cooldown;
        if (s.max_retries     !== undefined) el('km-max-retries').value    = s.max_retries;
        if (s.webui_timeout   !== undefined) el('km-webui-timeout').value  = s.webui_timeout;
      }
    })
    .catch(() => {});
}

function kmSaveAdvanced() {
  const payload = {
    cloud_timeout : parseInt(document.getElementById('km-cloud-timeout').value, 10) || 30,
    cooldown      : parseInt(document.getElementById('km-cooldown').value, 10)      || 60,
    max_retries   : parseInt(document.getElementById('km-max-retries').value, 10)   || 5,
    webui_timeout : parseInt(document.getElementById('km-webui-timeout').value, 10) || 900
  };
  const fb = document.getElementById('km-adv-feedback');
  fetch('/hecos/api/keymanager/settings', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload)
  }).then(r => r.json()).then(d => {
    if (d.ok) {
      fb.textContent = window.hecos_t ? window.hecos_t('webui_km_adv_save_ok') : '✅ Salvate! Le modifiche avranno effetto dalla prossima richiesta.';
      fb.style.color = 'var(--green)';
    } else {
      fb.textContent = (window.hecos_t ? window.hecos_t('webui_km_adv_err_save') : '⚠️ Errore salvataggio') + ' ' + (d.error || '');
      fb.style.color = 'var(--red)';
    }
    setTimeout(() => { fb.textContent = ''; }, 4000);
  }).catch(err => {
    fb.textContent = (window.hecos_t ? window.hecos_t('webui_km_adv_err_net') : '⚠️ Errore di rete: ') + err;
    fb.style.color = 'var(--red)';
  });
}

function kmResetAdvanced() {
  document.getElementById('km-cloud-timeout').value = 30;
  document.getElementById('km-cooldown').value      = 60;
  document.getElementById('km-max-retries').value   = 5;
  document.getElementById('km-webui-timeout').value = 900;
  kmSaveAdvanced();
}
