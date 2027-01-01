/**
 * cd_floating.js — Docked width resize, Floating drag/resize + geometry persistence, and Pop-out window.
 */
window.HecosCopilotFloating = (function () {
  'use strict';

  const GEO_KEY = 'hecos_copilot_float_geo_v1';
  const WIDTH_KEY = 'hecos_copilot_dock_width_v1';
  const CHAT_H_KEY = 'hecos_copilot_chat_height_v1';

  function _getDock() { return document.getElementById('hecos-copilot-dock'); }

  function applyChatHeight() {
    const msgBox = document.getElementById('hcd-messages');
    if (!msgBox) return;
    const maxH = Math.max(160, window.innerHeight - 250);
    try {
      const h = parseInt(localStorage.getItem(CHAT_H_KEY) || '0', 10);
      if (h >= 110) {
        msgBox.style.height = `${Math.min(maxH, h)}px`;
        return;
      }
    } catch (_) {}
    msgBox.style.height = `${Math.min(maxH, 260)}px`;
  }

  function applyDockedWidth() {
    const dock = _getDock();
    if (!dock || dock.classList.contains('is-floating') || dock.classList.contains('is-popout')) return;
    try {
      const w = parseInt(localStorage.getItem(WIDTH_KEY) || '0', 10);
      if (w >= 310 && w <= 720) dock.style.width = `${w}px`;
    } catch (_) {}
  }

  function applyFloatingGeo(fallback) {
    const dock = _getDock();
    if (!dock || !dock.classList.contains('is-floating')) return;
    let geo = fallback || null;
    try {
      const raw = localStorage.getItem(GEO_KEY);
      if (raw) geo = JSON.parse(raw);
    } catch (_) {}
    if (!geo) return;
    const maxW = Math.max(320, window.innerWidth - 24);
    const maxH = Math.max(300, window.innerHeight - 64);
    const h = geo.height ? Math.max(300, Math.min(maxH, geo.height)) : Math.min(560, maxH);
    const w = geo.width ? Math.max(320, Math.min(maxW, geo.width)) : Math.min(410, maxW);
    dock.style.width = `${w}px`;
    dock.style.height = `${h}px`;
    if (typeof geo.left === 'number' && typeof geo.top === 'number') {
      const maxLeft = Math.max(8, window.innerWidth - w - 8);
      const maxTop = Math.max(8, window.innerHeight - h - 8);
      dock.style.left = `${Math.max(8, Math.min(maxLeft, geo.left))}px`;
      dock.style.top = `${Math.max(8, Math.min(maxTop, geo.top))}px`;
      dock.style.right = 'auto';
    }
  }

  function _saveFloatingGeo(dock) {
    const rect = dock.getBoundingClientRect();
    const geo = {
      width: Math.round(rect.width),
      height: Math.round(rect.height),
      left: Math.round(rect.left),
      top: Math.round(rect.top),
    };
    try { localStorage.setItem(GEO_KEY, JSON.stringify(geo)); } catch (_) {}
    return geo;
  }

  function setMode(mode, { persist = true, onModeChange } = {}) {
    const dock = _getDock();
    if (!dock || dock.classList.contains('is-popout')) return;
    const isFloat = (mode === 'floating');
    dock.classList.toggle('is-floating', isFloat);
    dock.classList.toggle('is-docked', !isFloat);
    const btn = document.getElementById('hcd-btn-mode');
    if (btn) {
      btn.innerHTML = isFloat
        ? '<i class="fas fa-compress"></i>'
        : '<i class="fas fa-up-right-and-down-left-from-center"></i>';
      btn.title = isFloat ? 'Re-dock Copilot to right edge' : 'Detach as floating window';
    }
    if (isFloat) {
      applyFloatingGeo();
    } else {
      dock.style.left = '';
      dock.style.top = '';
      dock.style.right = '';
      dock.style.height = '';
      applyDockedWidth();
    }
    if (persist && typeof onModeChange === 'function') onModeChange(isFloat ? 'floating' : 'docked');
  }

  function openPopout(contextId) {
    const url = `/copilot?context=${encodeURIComponent(contextId || 'general')}`;
    const win = window.open(url, 'hecos_copilot_popout', 'width=440,height=720,resizable=yes,scrollbars=yes');
    if (win) { try { win.focus(); } catch (_) {} }
  }

  function bindEvents({ onModeChange, onGeoChange, getContextId }) {
    const dock = _getDock();
    if (!dock) return;

    const modeBtn = document.getElementById('hcd-btn-mode');
    if (modeBtn && !modeBtn._hcdBound) {
      modeBtn._hcdBound = true;
      modeBtn.addEventListener('click', () => {
        const next = dock.classList.contains('is-floating') ? 'docked' : 'floating';
        setMode(next, { persist: true, onModeChange });
      });
    }

    const popBtn = document.getElementById('hcd-btn-popout');
    if (popBtn && !popBtn._hcdBound) {
      popBtn._hcdBound = true;
      popBtn.addEventListener('click', () => openPopout(getContextId ? getContextId() : 'general'));
    }

    // Docked left-edge resize
    const leftHandle = document.getElementById('hcd-resizer-left');
    if (leftHandle && !leftHandle._hcdBound) {
      leftHandle._hcdBound = true;
      leftHandle.addEventListener('mousedown', (e) => {
        if (!dock.classList.contains('is-docked')) return;
        e.preventDefault();
        const onMove = (ev) => {
          const w = Math.max(310, Math.min(720, window.innerWidth - ev.clientX));
          dock.style.width = `${w}px`;
          try { localStorage.setItem(WIDTH_KEY, String(Math.round(w))); } catch (_) {}
        };
        const onUp = () => {
          window.removeEventListener('mousemove', onMove);
          window.removeEventListener('mouseup', onUp);
        };
        window.addEventListener('mousemove', onMove);
        window.addEventListener('mouseup', onUp);
      });
    }

    // Floating header drag
    const dragHandle = document.getElementById('hcd-drag-handle');
    if (dragHandle && !dragHandle._hcdBound) {
      dragHandle._hcdBound = true;
      dragHandle.addEventListener('mousedown', (e) => {
        if (!dock.classList.contains('is-floating')) return;
        if (e.target.closest('button, select, input')) return;
        e.preventDefault();
        const rect = dock.getBoundingClientRect();
        const offX = e.clientX - rect.left;
        const offY = e.clientY - rect.top;
        dock.style.right = 'auto';
        const onMove = (ev) => {
          const left = Math.max(4, Math.min(window.innerWidth - 100, ev.clientX - offX));
          const top = Math.max(4, Math.min(window.innerHeight - 60, ev.clientY - offY));
          dock.style.left = `${left}px`;
          dock.style.top = `${top}px`;
        };
        const onUp = () => {
          window.removeEventListener('mousemove', onMove);
          window.removeEventListener('mouseup', onUp);
          const geo = _saveFloatingGeo(dock);
          if (typeof onGeoChange === 'function') onGeoChange(geo);
        };
        window.addEventListener('mousemove', onMove);
        window.addEventListener('mouseup', onUp);
      });
    }

    // Floating corner resize
    const corner = document.getElementById('hcd-resizer-corner');
    if (corner && !corner._hcdBound) {
      corner._hcdBound = true;
      corner.addEventListener('mousedown', (e) => {
        if (!dock.classList.contains('is-floating')) return;
        e.preventDefault();
        const rect = dock.getBoundingClientRect();
        const msgBox = document.getElementById('hcd-messages');
        const startMsgH = msgBox ? msgBox.getBoundingClientRect().height : 250;
        const startX = e.clientX;
        const startY = e.clientY;
        const onMove = (ev) => {
          dock.style.width = `${Math.max(320, Math.min(900, rect.width + (ev.clientX - startX)))}px`;
          const maxMsgH = Math.max(160, window.innerHeight - 250);
          if (msgBox) {
            const nextH = Math.max(110, Math.min(maxMsgH, startMsgH + (ev.clientY - startY)));
            msgBox.style.height = `${Math.round(nextH)}px`;
            try { localStorage.setItem(CHAT_H_KEY, String(Math.round(nextH))); } catch (_) {}
          }
        };
        const onUp = () => {
          window.removeEventListener('mousemove', onMove);
          window.removeEventListener('mouseup', onUp);
          const geo = _saveFloatingGeo(dock);
          if (typeof onGeoChange === 'function') onGeoChange(geo);
        };
        window.addEventListener('mousemove', onMove);
        window.addEventListener('mouseup', onUp);
      });
    }

    // Horizontal chat section splitter + bottom dock edge resizer
    [document.getElementById('hcd-chat-splitter'), document.getElementById('hcd-resizer-bottom')].forEach((handle) => {
      if (!handle || handle._hcdBound) return;
      handle._hcdBound = true;
      handle.addEventListener('mousedown', (e) => {
        e.preventDefault();
        const msgBox = document.getElementById('hcd-messages');
        if (!msgBox) return;
        const startY = e.clientY;
        const startH = msgBox.getBoundingClientRect().height;
        const maxH = Math.max(160, window.innerHeight - 250);
        const onMove = (ev) => {
          const nextH = Math.max(110, Math.min(maxH, startH + (ev.clientY - startY)));
          msgBox.style.height = `${Math.round(nextH)}px`;
          try { localStorage.setItem(CHAT_H_KEY, String(Math.round(nextH))); } catch (_) {}
        };
        const onUp = () => {
          window.removeEventListener('mousemove', onMove);
          window.removeEventListener('mouseup', onUp);
        };
        window.addEventListener('mousemove', onMove);
        window.addEventListener('mouseup', onUp);
      });
      handle.addEventListener('dblclick', () => {
        try { localStorage.removeItem(CHAT_H_KEY); } catch (_) {}
        applyChatHeight();
      });
    });
  }

  return { setMode, openPopout, applyDockedWidth, applyFloatingGeo, applyChatHeight, bindEvents };
})();
