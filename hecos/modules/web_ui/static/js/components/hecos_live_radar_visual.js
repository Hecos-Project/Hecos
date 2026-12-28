/* hecos/modules/web_ui/static/js/components/hecos_live_radar_visual.js
 * Plug-in visualizers for Hecos Live Radar:
 *   1. 'lamp'   -> Galaxy Express 999 / Matsumoto recessed glass bulb matrix
 *   2. 'brain'  -> Neural Synapse Canvas (HECOS CORE + radial cortex + pulses)
 *   3. 'bridge' -> Modern Star Trek Bridge rack + live oscilloscope
 *
 * Designed to mount into any container (inline floating panel OR pop-out window)
 * and consume real Hecos topology (/api/flows/list) + LiveActivityTracker snapshots.
 */
(function () {
  'use strict';
  if (window.HecosLiveRadarVisual) return;

  const GROUP_COLORS = {
    audio: '#22d3ee',
    vision: '#a78bfa',
    security: '#f87171',
    network: '#60a5fa',
    system: '#fbbf24',
    care: '#f472b6',
    routine: '#34d399',
    assistant: '#2dd4bf',
    ecosystem: '#818cf8',
    flows: '#fb923c',
  };

  function _esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function _classifyGroup(node) {
    const g = String(node.group || '').toLowerCase();
    const t = String(node.topic || '').toLowerCase();
    if (g.includes('audio') || t.startsWith('audio.')) return { id: 'audio', name: 'AUDIO', color: GROUP_COLORS.audio };
    if (g.includes('vision') || t.startsWith('vision.')) return { id: 'vision', name: 'VISION', color: GROUP_COLORS.vision };
    if (g.includes('security') || t.startsWith('sec.')) return { id: 'security', name: 'SECURITY', color: GROUP_COLORS.security };
    if (g.includes('network') || t.startsWith('net.')) return { id: 'network', name: 'NETWORK', color: GROUP_COLORS.network };
    if (g.includes('system') || t.startsWith('sys.')) return { id: 'system', name: 'SYSTEM', color: GROUP_COLORS.system };
    if (g.includes('care') || g.includes('senior') || t.startsWith('care.')) return { id: 'care', name: 'CARE', color: GROUP_COLORS.care };
    if (g.includes('routine') || g.includes('hospitality') || t.startsWith('routine.')) return { id: 'routine', name: 'ROUTINE', color: GROUP_COLORS.routine };
    if (g.includes('assistant') || t.startsWith('companion.')) return { id: 'assistant', name: 'ASSISTANT', color: GROUP_COLORS.assistant };
    if (g.includes('ecosystem') || t.startsWith('hpm.')) return { id: 'ecosystem', name: 'ECOSYSTEM', color: GROUP_COLORS.ecosystem };
    return { id: 'flows', name: 'FLOWS', color: GROUP_COLORS.flows };
  }

  function _shortLabel(text) {
    const clean = String(text || '').replace(/[^a-zA-Z0-9 ]+/g, ' ').trim();
    if (!clean) return 'NODE';
    const parts = clean.split(/\s+/);
    if (parts.length === 1) return parts[0].slice(0, 7).toUpperCase();
    return (parts[0].slice(0, 4) + '.' + parts[1].slice(0, 3)).toUpperCase();
  }

  let _catalogNodes = [];
  let _catalogLoaded = false;
  let _catalogLoading = false;

  async function _ensureCatalog() {
    if (_catalogLoaded || _catalogLoading) return _catalogNodes;
    _catalogLoading = true;
    try {
      const res = await fetch('/api/flows/list', { cache: 'no-store' });
      if (res.ok) {
        const d = await res.json();
        if (d && d.ok && Array.isArray(d.flows)) {
          _catalogNodes = d.flows.map(f => {
            const grp = _classifyGroup(f);
            return {
              id: f.id,
              flow_id: f.id,
              topic: f.topic || '',
              trigger_topic: f.trigger_topic || '',
              name: f.name || f.id,
              short: _shortLabel(f.name || f.id),
              groupId: grp.id,
              groupName: grp.name,
              color: grp.color,
              enabled: f.enabled !== false,
              isCore: Boolean(f.is_core_builtin),
            };
          });
          _catalogLoaded = true;
        }
      }
    } catch (_) {
    } finally {
      _catalogLoading = false;
    }
    return _catalogNodes;
  }

  function _resolveNodeState(node, snap) {
    const byFlow = (snap && snap.by_flow) || {};
    const byTopic = (snap && snap.by_topic) || {};
    const af = node.flow_id ? byFlow[node.flow_id] : null;
    const at = node.topic ? byTopic[node.topic] : null;
    const act = (at && (!af || (at.last_ts || 0) >= (af.last_ts || 0))) ? at : af;

    if (!act) return { state: node.enabled ? 'armed' : 'off', count: 0, cdRem: 0, act: null };
    const st = String(act.last_state || act.state || '');
    const inGlow = Boolean(act.in_afterglow);
    const cdRem = Number(act.cooldown_remaining_sec || 0);
    if (inGlow && st === 'error') return { state: 'error', count: act.count || 1, cdRem, act };
    if (inGlow && (st === 'firing' || st === 'running' || st === 'delivered' || st === 'done')) {
      return { state: 'firing', count: act.count || 1, cdRem, act };
    }
    if (!node.enabled) return { state: 'off', count: act.count || 0, cdRem, act };
    if (cdRem > 0) return { state: 'cooldown', count: act.count || 0, cdRem, act };
    return { state: 'armed', count: act.count || 0, cdRem, act };
  }

  function _mergeDynamicNodes(snap) {
    const map = new Map();
    _catalogNodes.forEach(n => map.set(n.flow_id || n.topic || n.id, n));
    // Include any runtime-only event emitted that isn't yet in catalog
    const items = (snap && snap.items) || {};
    Object.values(items).forEach(it => {
      const k = it.flow_id || it.topic || it.key;
      if (!k) return;
      const already = map.has(k) || Array.from(map.values()).some(n => (it.topic && n.topic === it.topic) || (it.flow_id && n.flow_id === it.flow_id));
      if (!already) {
        const grp = _classifyGroup({ group: it.group, topic: it.topic });
        map.set(k, {
          id: k,
          flow_id: it.flow_id || '',
          topic: it.topic || '',
          trigger_topic: '',
          name: it.label || it.topic || it.flow_id || k,
          short: _shortLabel(it.label || it.topic || it.flow_id || k),
          groupId: grp.id,
          groupName: grp.name,
          color: grp.color,
          enabled: true,
          isCore: it.kind === 'companion',
        });
      }
    });
    return Array.from(map.values());
  }

  function createInstance(doc, stageEl, footerEl, onNodeClick) {
    let _mode = 'feed';
    let _snap = { items: {}, by_topic: {}, by_flow: {}, active: [], recent: [] };
    let _nodes = [];
    let _rafId = null;
    let _pulses = [];
    let _seenSeq = new Set();
    let _scopeHistory = new Array(84).fill(0.06);
    let _energy = 0;
    let _hovered = null;
    let _selectedInfo = 'Click any lamp or neuron to inspect / trigger';
    let _lastStructureHash = '';

    function _updateFooterStats(counts) {
      if (!footerEl) return;
      footerEl.innerHTML = `
        <span style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1;">${_esc(_selectedInfo)}</span>
        <span class="hlr-vis-legend">
          <span><i class="hlr-leg-dot" style="background:#22c55e;"></i>${counts.armed} armed</span>
          <span><i class="hlr-leg-dot" style="background:#38bdf8;box-shadow:0 0 6px #0ea5e9;"></i>${counts.firing} firing</span>
          <span><i class="hlr-leg-dot" style="background:#fbbf24;"></i>${counts.cooldown} cd</span>
          <span><i class="hlr-leg-dot" style="background:#64748b;"></i>${counts.off} off</span>
        </span>
      `;
    }

    function _groupNodes(nodes) {
      const order = ['audio', 'vision', 'security', 'network', 'system', 'care', 'routine', 'assistant', 'ecosystem', 'flows'];
      const map = {};
      nodes.forEach(n => {
        if (!map[n.groupId]) map[n.groupId] = { id: n.groupId, name: n.groupName, color: n.color, items: [] };
        map[n.groupId].items.push(n);
      });
      return order.filter(k => map[k]).map(k => map[k]);
    }

    function _triggerPulsesFromRecent() {
      const rec = (_snap && _snap.recent) || [];
      rec.slice(0, 12).forEach(ev => {
        const key = ev.id || `${ev.seq}_${ev.ts}`;
        if (_seenSeq.has(key)) return;
        _seenSeq.add(key);
        if (_seenSeq.size > 200) {
          const first = _seenSeq.values().next().value;
          _seenSeq.delete(first);
        }
        const match = _nodes.find(n => (ev.flow_id && n.flow_id === ev.flow_id) || (ev.topic && n.topic === ev.topic));
        if (match && (ev.state === 'firing' || ev.state === 'running' || ev.state === 'delivered' || ev.state === 'done')) {
          _energy = Math.min(1, _energy + 0.55);
          _pulses.push({ nodeId: match.id, toId: '__CORE__', t: 0, speed: 0.032, color: match.color });
          if (match.trigger_topic) {
            const src = _nodes.find(x => x.topic === match.trigger_topic);
            if (src) _pulses.push({ nodeId: src.id, toId: match.id, t: -0.1, speed: 0.025, color: src.color });
          }
        }
      });
    }

    function _handleClick(node) {
      const st = _resolveNodeState(node, _snap);
      _selectedInfo = `[${node.groupName}] ${node.name} (${node.topic || node.flow_id}) · ${st.state.toUpperCase()} · ${st.count}×`;
      if (window.HecosLiveRadarSFX) window.HecosLiveRadarSFX.play('click');
      if (typeof onNodeClick === 'function') onNodeClick(node, st);
      // Local visual spark on click
      _energy = Math.min(1, _energy + 0.4);
      _pulses.push({ nodeId: node.id, toId: '__CORE__', t: 0, speed: 0.035, color: node.color });
    }

    function _renderLamp() {
      const groups = _groupNodes(_nodes);
      const hash = 'lamp:' + groups.map(g => g.id + ':' + g.items.length).join('|');
      if (_lastStructureHash !== hash || !stageEl.querySelector('.hlr-lamp-grid')) {
        _lastStructureHash = hash;
        stageEl.classList.remove('is-brain');
        stageEl.innerHTML = `<div class="hlr-vis-inner hlr-lamp-grid">${groups.map(g => `
          <div class="hlr-lamp-group">
            <div class="hlr-lamp-group-head" style="color:${g.color};">
              <span>${_esc(g.name)}</span>
              <span style="color:#64748b;" data-lg-cnt="${g.id}">0/${g.items.length}</span>
            </div>
            ${g.items.map(n => `
              <div class="hlr-lamp-tile" data-vis-id="${_esc(n.id)}" style="--glow-col:${n.color};" title="${_esc(n.name)} (${_esc(n.topic || n.flow_id)})">
                <span class="hlr-lamp-bulb"></span>
                <div class="hlr-lamp-meta">
                  <div class="hlr-lamp-name">${_esc(n.name)}</div>
                  <div class="hlr-lamp-id">${_esc(n.topic || n.flow_id)}</div>
                </div>
                <span class="hlr-lamp-cnt" data-vis-cnt="${_esc(n.id)}">·</span>
              </div>
            `).join('')}
          </div>
        `).join('')}</div>`;
        stageEl.querySelectorAll('.hlr-lamp-tile').forEach(el => {
          el.addEventListener('click', () => {
            const n = _nodes.find(x => x.id === el.dataset.visId);
            if (n) _handleClick(n);
          });
        });
      }

      const counts = { armed: 0, firing: 0, cooldown: 0, off: 0 };
      const gCounts = {};
      _nodes.forEach(n => {
        const st = _resolveNodeState(n, _snap);
        if (st.state === 'firing' || st.state === 'error') counts.firing += 1;
        else if (st.state === 'cooldown') counts.cooldown += 1;
        else if (st.state === 'off') counts.off += 1;
        else counts.armed += 1;

        if (!gCounts[n.groupId]) gCounts[n.groupId] = { on: 0, total: 0 };
        gCounts[n.groupId].total += 1;
        if (st.state !== 'off') gCounts[n.groupId].on += 1;

        const el = stageEl.querySelector(`.hlr-lamp-tile[data-vis-id="${CSS.escape(n.id)}"]`);
        if (el) {
          el.classList.remove('is-armed', 'is-firing', 'is-cooldown', 'is-error', 'is-off');
          el.classList.add('is-' + st.state);
        }
        const cEl = stageEl.querySelector(`[data-vis-cnt="${CSS.escape(n.id)}"]`);
        if (cEl) cEl.textContent = st.count > 0 ? `${st.count}×` : (st.cdRem > 0 ? `${st.cdRem}s` : '·');
      });
      Object.keys(gCounts).forEach(gid => {
        const gc = stageEl.querySelector(`[data-lg-cnt="${gid}"]`);
        if (gc) gc.textContent = `${gCounts[gid].on}/${gCounts[gid].total}`;
      });
      _updateFooterStats(counts);
    }

    function _renderBridge() {
      const groups = _groupNodes(_nodes);
      const hash = 'bridge:' + groups.map(g => g.id + ':' + g.items.length).join('|');
      if (_lastStructureHash !== hash || !stageEl.querySelector('.hlr-bridge-grid')) {
        _lastStructureHash = hash;
        stageEl.classList.remove('is-brain');
        stageEl.innerHTML = `<div class="hlr-vis-inner">
          <div class="hlr-scope-box"><canvas class="hlr-scope-canvas"></canvas></div>
          <div class="hlr-bridge-grid">${groups.map(g => `
            <div class="hlr-bridge-col">
              <div class="hlr-bridge-bar" style="background:${g.color};box-shadow:0 0 10px ${g.color}88;"></div>
              <div class="hlr-bridge-head" style="color:${g.color};">
                <span>${_esc(g.name)}</span><span style="color:#64748b;">${g.items.length}CH</span>
              </div>
              <div class="hlr-bridge-keys">
                ${g.items.map(n => `
                  <div class="hlr-bridge-key" data-vis-id="${_esc(n.id)}" style="--glow-col:${n.color};" title="${_esc(n.name)} (${_esc(n.topic || n.flow_id)})">
                    <span class="hlr-bkey-lbl">${_esc(n.short)}</span>
                    <span class="hlr-bkey-st" data-bkey-st="${_esc(n.id)}">ARM</span>
                    <span class="hlr-bkey-bar"><span></span></span>
                  </div>
                `).join('')}
              </div>
            </div>
          `).join('')}</div>
        </div>`;
        stageEl.querySelectorAll('.hlr-bridge-key').forEach(el => {
          el.addEventListener('click', () => {
            const n = _nodes.find(x => x.id === el.dataset.visId);
            if (n) _handleClick(n);
          });
        });
      }

      const counts = { armed: 0, firing: 0, cooldown: 0, off: 0 };
      _nodes.forEach(n => {
        const st = _resolveNodeState(n, _snap);
        if (st.state === 'firing' || st.state === 'error') counts.firing += 1;
        else if (st.state === 'cooldown') counts.cooldown += 1;
        else if (st.state === 'off') counts.off += 1;
        else counts.armed += 1;

        const el = stageEl.querySelector(`.hlr-bridge-key[data-vis-id="${CSS.escape(n.id)}"]`);
        if (el) {
          el.classList.remove('is-armed', 'is-firing', 'is-cooldown', 'is-error', 'is-off');
          el.classList.add('is-' + st.state);
        }
        const stEl = stageEl.querySelector(`[data-bkey-st="${CSS.escape(n.id)}"]`);
        if (stEl) {
          stEl.textContent = st.state === 'firing' ? 'LIVE' : (st.state === 'error' ? 'ERR' : (st.state === 'cooldown' ? `${st.cdRem}S` : (st.state === 'off' ? 'OFF' : 'ARM')));
        }
      });
      _updateFooterStats(counts);
    }

    function _ensureBrainCanvas() {
      if (_lastStructureHash === 'brain' && stageEl.querySelector('.hlr-brain-canvas')) return;
      _lastStructureHash = 'brain';
      stageEl.classList.add('is-brain');
      stageEl.innerHTML = `<canvas class="hlr-brain-canvas"></canvas>`;
      const cv = stageEl.querySelector('.hlr-brain-canvas');
      cv.addEventListener('mousemove', e => {
        const rect = cv.getBoundingClientRect();
        const mx = e.clientX - rect.left, my = e.clientY - rect.top;
        _hovered = _nodes.find(n => Math.hypot((n._bx || 0) - mx, (n._by || 0) - my) < 14) || null;
        cv.style.cursor = _hovered ? 'pointer' : 'default';
        if (_hovered) {
          const st = _resolveNodeState(_hovered, _snap);
          _selectedInfo = `[${_hovered.groupName}] ${_hovered.name} (${_hovered.topic || _hovered.flow_id}) · ${st.state.toUpperCase()} · ${st.count}×`;
        }
      });
      cv.addEventListener('click', () => {
        if (_hovered) _handleClick(_hovered);
      });
    }

    function _drawBrainFrame() {
      const cv = stageEl.querySelector('.hlr-brain-canvas');
      if (!cv) return;
      const rect = stageEl.getBoundingClientRect();
      const w = Math.max(260, Math.round(rect.width || 600));
      const h = Math.max(220, Math.round(rect.height || 360));
      const dpr = (doc.defaultView && doc.defaultView.devicePixelRatio) || 1;
      if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {
        cv.width = Math.round(w * dpr);
        cv.height = Math.round(h * dpr);
      }
      const ctx = cv.getContext('2d');
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);

      const cx = w / 2, cy = h / 2;
      const groups = _groupNodes(_nodes);
      const maxR = Math.min(w * 0.43, h * 0.41);
      const innerR = maxR * 0.62;

      groups.forEach((g, gi) => {
        const baseA = (gi / Math.max(1, groups.length)) * Math.PI * 2 - Math.PI / 2;
        const sector = (Math.PI * 2) / Math.max(1, groups.length) * 0.82;
        g.items.forEach((n, ni) => {
          const frac = g.items.length > 1 ? (ni / (g.items.length - 1)) - 0.5 : 0;
          const ring = (ni % 2 === 0) ? maxR : innerR;
          const a = baseA + frac * sector;
          n._bx = cx + Math.cos(a) * ring;
          n._by = cy + Math.sin(a) * ring;
        });
      });

      // Ambient cortical glow
      const glow = ctx.createRadialGradient(cx, cy, 8, cx, cy, Math.max(80, Math.min(w, h) * 0.5));
      glow.addColorStop(0, `rgba(34,211,238,${0.12 + _energy * 0.2})`);
      glow.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = glow;
      ctx.fillRect(0, 0, w, h);

      const counts = { armed: 0, firing: 0, cooldown: 0, off: 0 };
      const byId = {};
      _nodes.forEach(n => { byId[n.id] = n; });

      // Radial dendrites
      _nodes.forEach(n => {
        const st = _resolveNodeState(n, _snap);
        n._st = st;
        if (st.state === 'firing' || st.state === 'error') counts.firing += 1;
        else if (st.state === 'cooldown') counts.cooldown += 1;
        else if (st.state === 'off') counts.off += 1;
        else counts.armed += 1;

        ctx.beginPath();
        ctx.moveTo(n._bx, n._by);
        ctx.lineTo(cx, cy);
        ctx.strokeStyle = st.state === 'firing' ? n.color : (st.state === 'error' ? '#ef4444' : 'rgba(148,163,184,0.12)');
        ctx.lineWidth = st.state === 'firing' ? 1.8 : 0.7;
        ctx.stroke();

        if (n.trigger_topic) {
          const src = _nodes.find(x => x.topic === n.trigger_topic);
          if (src && src !== n) {
            ctx.beginPath();
            ctx.moveTo(src._bx, src._by);
            const mx = (src._bx + n._bx) / 2, my = (src._by + n._by) / 2;
            ctx.quadraticCurveTo(mx * 0.72 + cx * 0.28, my * 0.72 + cy * 0.28, n._bx, n._by);
            ctx.strokeStyle = st.state === 'firing' ? n.color : 'rgba(56,189,248,0.16)';
            ctx.lineWidth = st.state === 'firing' ? 1.6 : 0.8;
            ctx.stroke();
          }
        }
      });

      // Travelling light impulses
      _pulses = _pulses.filter(p => p.t <= 1);
      _pulses.forEach(p => {
        p.t += p.speed;
        if (p.t < 0) return;
        const na = byId[p.nodeId];
        const nb = p.toId === '__CORE__' ? { _bx: cx, _by: cy } : byId[p.toId];
        if (!na || !nb) return;
        const px = na._bx + (nb._bx - na._bx) * p.t;
        const py = na._by + (nb._by - na._by) * p.t;
        ctx.beginPath();
        ctx.arc(px, py, 3.8, 0, Math.PI * 2);
        ctx.fillStyle = '#fff';
        ctx.shadowColor = p.color;
        ctx.shadowBlur = 14;
        ctx.fill();
        ctx.shadowBlur = 0;
      });

      // Central Core Hub
      const coreR = 20 + _energy * 7;
      ctx.beginPath();
      ctx.arc(cx, cy, coreR, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(14,165,233,0.22)';
      ctx.strokeStyle = '#22d3ee';
      ctx.lineWidth = 2;
      ctx.shadowColor = '#22d3ee';
      ctx.shadowBlur = 18 + _energy * 18;
      ctx.fill();
      ctx.stroke();
      ctx.shadowBlur = 0;
      ctx.fillStyle = '#e0f2fe';
      ctx.font = 'bold 9px monospace';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText('HECOS', cx, cy - 4);
      ctx.fillText('CORE', cx, cy + 6);

      // Neurons
      const showAllLabels = w >= 560 && h >= 320;
      _nodes.forEach(n => {
        const st = n._st.state;
        const isHov = _hovered === n;
        const r = st === 'firing' ? 9 : (isHov ? 8.5 : (st === 'error' ? 8.5 : 5.5));
        ctx.beginPath();
        ctx.arc(n._bx, n._by, r, 0, Math.PI * 2);
        if (st === 'firing') { ctx.fillStyle = n.color; ctx.shadowColor = n.color; ctx.shadowBlur = 18; }
        else if (st === 'error') { ctx.fillStyle = '#ef4444'; ctx.shadowColor = '#ef4444'; ctx.shadowBlur = 16; }
        else if (st === 'cooldown') { ctx.fillStyle = '#fbbf24'; ctx.shadowColor = '#f59e0b'; ctx.shadowBlur = 9; }
        else if (st === 'off') { ctx.fillStyle = '#334155'; ctx.shadowBlur = 0; }
        else { ctx.fillStyle = n.color; ctx.shadowColor = n.color; ctx.shadowBlur = isHov ? 12 : 4; }
        ctx.fill();
        ctx.shadowBlur = 0;
        if (st === 'firing') {
          ctx.beginPath();
          ctx.arc(n._bx, n._by, r + 4, 0, Math.PI * 2);
          ctx.strokeStyle = '#fbbf24';
          ctx.lineWidth = 2.4;
          ctx.shadowColor = '#fbbf24';
          ctx.shadowBlur = 12;
          ctx.stroke();
          ctx.shadowBlur = 0;
        } else if (st === 'error') {
          ctx.beginPath();
          ctx.arc(n._bx, n._by, r + 4, 0, Math.PI * 2);
          ctx.strokeStyle = '#ef4444';
          ctx.lineWidth = 2.4;
          ctx.stroke();
        }

        if (!isHov && (showAllLabels || st === 'firing' || st === 'error')) {
          const isHot = st === 'firing' || st === 'error';
          ctx.font = isHot ? 'bold 11px monospace' : '10px monospace';
          const tw = ctx.measureText(n.short).width;
          const lx = Math.max(tw / 2 + 6, Math.min(w - tw / 2 - 6, n._bx));
          const ly = Math.max(12, n._by - r - 11);
          // Subtle dark backing pill so labels stay sharp above dendrites
          ctx.fillStyle = isHot ? 'rgba(7,12,24,0.92)' : 'rgba(7,12,24,0.68)';
          ctx.fillRect(lx - tw / 2 - 4, ly - 7, tw + 8, 14);
          ctx.fillStyle = isHot ? '#ffffff' : (st === 'off' ? '#64748b' : '#e2e8f0');
          ctx.textAlign = 'center';
          ctx.textBaseline = 'middle';
          ctx.fillText(n.short, lx, ly);
        }
      });

      // Hovered neuron floating tooltip card (drawn LAST, well ABOVE cursor/hand!)
      if (_hovered && _hovered._st) {
        const n = _hovered;
        const st = n._st;
        const titleTxt = n.name || n.short;
        const subTxt = `${n.groupName} · ${n.topic || n.flow_id} · ${st.state.toUpperCase()} · ${st.count}×`;
        ctx.font = 'bold 12px Inter, system-ui, sans-serif';
        const w1 = ctx.measureText(titleTxt).width;
        ctx.font = '10.5px monospace';
        const w2 = ctx.measureText(subTxt).width;
        const padX = 10, boxW = Math.min(w - 16, Math.max(w1, w2) + padX * 2);
        const boxH = 42;
        const bx = Math.max(8, Math.min(w - boxW - 8, n._bx - boxW / 2));
        // Always place ABOVE the neuron & cursor hand (fallback below only if literally glued to top edge)
        let by = n._by - 24 - boxH;
        if (by < 6) by = n._by + 26;

        ctx.save();
        ctx.fillStyle = 'rgba(8, 13, 26, 0.96)';
        ctx.strokeStyle = n.color || '#22d3ee';
        ctx.lineWidth = 1.4;
        ctx.shadowColor = n.color || '#22d3ee';
        ctx.shadowBlur = 14;
        ctx.beginPath();
        if (typeof ctx.roundRect === 'function') ctx.roundRect(bx, by, boxW, boxH, 8);
        else ctx.rect(bx, by, boxW, boxH);
        ctx.fill();
        ctx.stroke();
        ctx.restore();

        ctx.textAlign = 'left';
        ctx.textBaseline = 'top';
        ctx.font = 'bold 12px Inter, system-ui, sans-serif';
        ctx.fillStyle = '#f8fafc';
        ctx.fillText(titleTxt, bx + padX, by + 7, boxW - padX * 2);
        ctx.font = '10.5px monospace';
        ctx.fillStyle = n.color || '#67e8f9';
        ctx.fillText(subTxt, bx + padX, by + 24, boxW - padX * 2);
      }

      _updateFooterStats(counts);
    }

    function _drawScopeFrame() {
      const cv = stageEl.querySelector('.hlr-scope-canvas');
      if (!cv) return;
      const rect = cv.getBoundingClientRect();
      const w = Math.max(240, Math.round(rect.width || 400));
      const h = 62;
      const dpr = (doc.defaultView && doc.defaultView.devicePixelRatio) || 1;
      if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {
        cv.width = Math.round(w * dpr);
        cv.height = Math.round(h * dpr);
      }
      const ctx = cv.getContext('2d');
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      const activeN = (_snap && _snap.active_count) || 0;
      const target = Math.min(0.96, 0.08 + _energy * 0.65 + activeN * 0.09);
      _scopeHistory.shift();
      _scopeHistory.push(Math.max(0.03, target + (Math.random() - 0.5) * 0.06));

      ctx.clearRect(0, 0, w, h);
      ctx.strokeStyle = 'rgba(56,189,248,0.14)';
      ctx.beginPath();
      ctx.moveTo(0, h / 2);
      ctx.lineTo(w, h / 2);
      ctx.stroke();

      ctx.beginPath();
      const phase = performance.now() * 0.012;
      _scopeHistory.forEach((v, i) => {
        const x = (i / (_scopeHistory.length - 1)) * w;
        const y = h / 2 + Math.sin(i * 0.85 + phase) * v * (h * 0.42);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.strokeStyle = activeN > 0 ? '#22d3ee' : '#38bdf8';
      ctx.lineWidth = 2;
      ctx.shadowColor = '#22d3ee';
      ctx.shadowBlur = activeN > 0 ? 14 : 6;
      ctx.stroke();
      ctx.shadowBlur = 0;
    }

    function _stopLoop() {
      if (_rafId !== null) {
        (doc.defaultView || window).cancelAnimationFrame(_rafId);
        _rafId = null;
      }
    }

    function _startLoop() {
      if (_rafId !== null) return;
      const win = doc.defaultView || window;
      const tick = () => {
        if (_mode !== 'brain' && _mode !== 'bridge') {
          _rafId = null;
          return;
        }
        _energy = Math.max(0, _energy * 0.965);
        if (_mode === 'brain') _drawBrainFrame();
        else if (_mode === 'bridge') _drawScopeFrame();
        _rafId = win.requestAnimationFrame(tick);
      };
      _rafId = win.requestAnimationFrame(tick);
    }

    return {
      async setMode(mode) {
        _mode = mode || 'feed';
        if (_mode === 'feed') {
          _stopLoop();
          stageEl.classList.add('is-hidden');
          if (footerEl) footerEl.classList.add('is-hidden');
          return;
        }
        stageEl.classList.remove('is-hidden');
        if (footerEl) footerEl.classList.remove('is-hidden');
        await _ensureCatalog();
        _nodes = _mergeDynamicNodes(_snap);
        if (_mode === 'lamp') { _stopLoop(); _renderLamp(); }
        else if (_mode === 'bridge') { _renderBridge(); _startLoop(); }
        else if (_mode === 'brain') { _ensureBrainCanvas(); _startLoop(); }
      },
      update(snap) {
        if (snap && typeof snap === 'object') _snap = snap;
        if (_mode === 'feed') return;
        _nodes = _mergeDynamicNodes(_snap);
        _triggerPulsesFromRecent();
        if (_mode === 'lamp') _renderLamp();
        else if (_mode === 'bridge') _renderBridge();
      },
      reloadCatalog: async () => {
        _catalogLoaded = false;
        await _ensureCatalog();
        _nodes = _mergeDynamicNodes(_snap);
        if (_mode === 'lamp') _renderLamp();
        else if (_mode === 'bridge') _renderBridge();
      },
      destroy() { _stopLoop(); },
    };
  }

  window.HecosLiveRadarVisual = {
    createInstance,
    refreshCatalog: async () => { _catalogLoaded = false; await _ensureCatalog(); },
  };
})();
