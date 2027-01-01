/**
 * cd_presets.js — Global Preset loader, metadata chips, popover, and per-context persistence.
 */
window.HecosCopilotPresets = (function () {
  'use strict';

  const esc = (s) => (window.HecosCopilotMarkdown ? window.HecosCopilotMarkdown.escapeHtml(s) : String(s || ''));
  let presetsMap = {};
  let presetsList = [];
  let activeGlobalId = '';
  let loaded = false;

  function _getSelect() { return document.getElementById('hcd-preset-select'); }

  async function loadPresets() {
    try {
      const res = await fetch('/api/copilot/presets', { cache: 'no-store' });
      if (!res.ok) return presetsList;
      const data = await res.json();
      presetsList = Array.isArray(data.presets) ? data.presets : [];
      activeGlobalId = String(data.active_global_id || '');
      presetsMap = {};
      presetsList.forEach((p) => { presetsMap[p.id] = p; });
      loaded = true;
      _populateSelect();
    } catch (_) {}
    return presetsList;
  }

  function _populateSelect(selectedId) {
    const sel = _getSelect();
    if (!sel) return;
    const target = selectedId || sel.value || 'default';
    const opts = ['<option value="default">Inherit System Active Global Preset</option>'];
    presetsList.forEach((p) => {
      const m = (p.model && p.model.model_name) ? ` — ${p.model.model_name}` : '';
      const defTag = p.is_active_global ? ' [Global]' : '';
      opts.push(`<option value="${esc(p.id)}">${esc(p.name || p.id)}${defTag}${esc(m)}</option>`);
    });
    sel.innerHTML = opts.join('');
    const valid = target === 'default' || Array.from(sel.options).some((o) => o.value === target);
    sel.value = valid ? target : 'default';
    renderMetadata(getPreset(sel.value));
  }

  function getPreset(presetId) {
    if (!presetId || presetId === 'default') {
      return presetsMap[activeGlobalId] || presetsList[0] || null;
    }
    return presetsMap[presetId] || presetsMap[activeGlobalId] || null;
  }

  function setSelectedPreset(presetId) {
    const sel = _getSelect();
    const id = String(presetId || 'default');
    if (sel) {
      if (loaded) _populateSelect(id);
      else sel.value = id;
    }
    renderMetadata(getPreset(id));
  }

  function getSelectedPresetId() {
    const sel = _getSelect();
    return (sel && sel.value) || 'default';
  }

  function getAvatarHtml(preset) {
    const p = preset || getPreset(getSelectedPresetId());
    const url = esc((p && p.avatar_url) || '/assets/Hecos_Logo_SQR_NBG_LogoOnly.png');
    const name = esc((p && (p.soul_name || p.name)) || 'Hecos AI');
    if (p && p.avatar_type === 'video') {
      return `<video src="${url}" autoplay loop muted playsinline title="${name}"></video>`;
    }
    return `<img src="${url}" alt="${name}" title="${name}" onerror="this.src='/assets/Hecos_Logo_SQR_NBG_LogoOnly.png';">`;
  }

  function renderMetadata(preset) {
    const summaryEl = document.getElementById('hcd-preset-summary');
    const popEl = document.getElementById('hcd-preset-popover');
    const titleEl = document.getElementById('hcd-chat-title-text');
    if (titleEl) {
      const charName = preset ? (preset.soul_name || preset.name || 'Hecos Copilot') : 'Hecos Copilot';
      titleEl.textContent = `Ask ${charName}`;
    }
    if (!preset) {
      if (summaryEl) summaryEl.innerHTML = '';
      if (popEl) popEl.innerHTML = '';
      return;
    }
    const m = preset.model || {};
    const v = preset.voice || {};
    const inf = preset.inference || {};
    const temp = inf.temperature !== null && inf.temperature !== undefined ? inf.temperature : 'Def';
    if (summaryEl) {
      summaryEl.innerHTML = `
        <span class="hcd-chip-meta" title="Model: ${esc(m.model_name || 'Default')} (${esc(m.backend_type || 'auto')})">
          <i class="fas fa-microchip"></i> ${esc(m.model_name || 'Default')}
        </span>
        <span class="hcd-chip-meta" title="Temperature">
          <i class="fas fa-temperature-half"></i> ${esc(temp)}
        </span>
        <span class="hcd-chip-meta" title="Voice: ${esc(v.tts_engine || 'piper')} / ${esc(v.tts_voice || 'Default')}">
          <i class="fas fa-volume-low"></i> ${esc(v.tts_engine || 'piper')}
        </span>
      `;
    }
    if (popEl) {
      popEl.innerHTML = `
        <div><strong>Preset:</strong> ${esc(preset.name || preset.id)}${preset.is_active_global ? ' (Global)' : ''}</div>
        <div><strong>Model:</strong> ${esc(m.model_name || 'Default')} (${esc(m.backend_type || 'auto')})</div>
        <div><strong>Soul:</strong> ${esc(preset.soul_file || preset.soul_name || 'Default')}</div>
        <div><strong>Temp / Ctx:</strong> ${esc(temp)} / ${esc(inf.num_ctx ?? 'Default')}</div>
        <div><strong>Voice:</strong> ${esc(v.tts_engine || 'piper')} · ${esc(v.tts_voice || 'Default')}</div>
      `;
    }
  }

  function bindEvents(onPresetChange) {
    const sel = _getSelect();
    if (sel && !sel._hcdBound) {
      sel._hcdBound = true;
      sel.addEventListener('change', () => {
        const val = sel.value || 'default';
        renderMetadata(getPreset(val));
        if (typeof onPresetChange === 'function') onPresetChange(val, getPreset(val));
      });
    }
    const infoBtn = document.getElementById('hcd-preset-info-btn');
    const popEl = document.getElementById('hcd-preset-popover');
    if (infoBtn && popEl && !infoBtn._hcdBound) {
      infoBtn._hcdBound = true;
      infoBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        popEl.style.display = (popEl.style.display === 'none' || !popEl.style.display) ? 'block' : 'none';
      });
    }
  }

  return {
    loadPresets,
    getPreset,
    setSelectedPreset,
    getSelectedPresetId,
    getAvatarHtml,
    renderMetadata,
    bindEvents,
  };
})();
