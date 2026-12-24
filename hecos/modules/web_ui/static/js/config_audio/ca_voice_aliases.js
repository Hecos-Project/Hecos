/**
 * Hecos WebUI - Instant Zero-LLM Voice Aliases UI
 * Renders editable trigger -> instant reply / direct command rows under Perception & Wake Word.
 */
(function () {
    'use strict';

    const _esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

    let _aliases = [];
    let _sounds = [];
    let _presetChoices = [];
    let _voicePreset = 'active';
    let _enabled = true;
    let _loaded = false;

    function _updateCountPill() {
        const pill = document.getElementById('va-count-pill');
        const activeCount = _aliases.filter((a) => a && a.enabled).length;
        if (pill) {
            pill.textContent = `${activeCount}/${_aliases.length} active`;
            pill.className = (activeCount > 0 && _enabled) ? 'badge-pill badge-ok' : 'badge-pill badge-neutral';
        }
        const tabBadge = document.getElementById('stt-tab-badge-aliases');
        if (tabBadge) {
            tabBadge.textContent = String(_enabled ? activeCount : 0);
            tabBadge.classList.toggle('is-zero', !_enabled || activeCount === 0);
        }
    }

    function _soundOptionsHtml(selected) {
        const opts = ['<option value="">No chime</option>'];
        for (const s of _sounds) {
            const sel = s === selected ? ' selected' : '';
            opts.push(`<option value="${_esc(s)}"${sel}>${_esc(s)}</option>`);
        }
        return opts.join('');
    }

    // Exact match to Proactive Companion Events Rule Matrix channels, labels, and icons
    const CHANNELS_META = [
        { key: 'voice_tts', label: 'Voice TTS', icon: 'fa-volume-high', tip: 'Speak reply via active TTS engine (requires Voice F6 ON).' },
        { key: 'webui_toast', label: 'Toast', icon: 'fa-bell', tip: 'Show a WebUI toast banner immediately.' },
        { key: 'webui_chat', label: 'Chat', icon: 'fa-comment-dots', tip: 'Append an instant reply bubble to the active chat.' },
        { key: 'presenter_feed', label: 'Presenter', icon: 'fa-chalkboard-user', tip: 'Mirror this trigger into the Presenter live feed.' },
        { key: 'os_tray', label: 'OS Tray', icon: 'fa-desktop', tip: 'Forward to OS Tray notification listeners (Proactive Outbox).' },
    ];

    function _getRowChannels(a) {
        if (Array.isArray(a.channels)) return a.channels.slice();
        const ch = [];
        if (a.speak !== false) ch.push('voice_tts');
        ch.push('webui_toast');
        if (a.show_chat) ch.push('webui_chat');
        return ch;
    }

    function _renderList() {
        const list = document.getElementById('va-list');
        const chk = document.getElementById('va-enabled');
        if (chk) chk.checked = Boolean(_enabled);
        _updateCountPill();
        if (!list) return;

        if (!_aliases.length) {
            list.innerHTML = '<div style="color:var(--muted); font-size:12px; padding:8px; border:1px dashed var(--border); border-radius:8px;">No voice aliases configured. Click <strong>Add Alias</strong> or <strong>Defaults</strong> to create one.</div>';
            return;
        }

        list.innerHTML = _aliases.map((a, idx) => {
            const isCmd = a.action_type === 'command';
            const valPh = isCmd ? 'Direct command (e.g. /stop, /snap)' : 'Instant reply (e.g. Operational.)';
            const disCls = a.enabled ? '' : ' is-disabled';
            const chSet = new Set(_getRowChannels(a));
            const chHtml = CHANNELS_META.filter((m) => !isCmd || (m.key === 'webui_toast' || m.key === 'presenter_feed')).map((m) => {
                const active = chSet.has(m.key);
                return `<button type="button" class="va-ch-pill${active ? ' is-active' : ''}" aria-pressed="${active ? 'true' : 'false'}"
                        title="${_esc(m.tip)}" onclick="window.vaToggleChannel(${idx}, '${m.key}', ${active ? 'false' : 'true'})">
                    <i class="fas ${m.icon}"></i><span>${_esc(m.label)}</span>
                </button>`;
            }).join('');
            return `<div class="va-row${disCls}" data-va-idx="${idx}">
                <div class="va-row-top">
                    <input type="checkbox" ${a.enabled ? 'checked' : ''} title="Enable or disable this alias"
                           onchange="window.vaUpdateField(${idx}, 'enabled', this.checked)">
                    <input type="text" class="va-field-trig" value="${_esc(a.triggers)}"
                           placeholder="Triggers CSV (e.g. hecos check, haicos rispondi)"
                           title="Comma-separated spoken phrases that trigger this alias immediately."
                           onchange="window.vaUpdateField(${idx}, 'triggers', this.value)">
                    <select class="va-field-type" title="Instant Reply speaks/shows text with zero LLM. Direct Command runs a slash command immediately."
                            onchange="window.vaUpdateField(${idx}, 'action_type', this.value, true)">
                        <option value="reply"${!isCmd ? ' selected' : ''}>Instant Reply</option>
                        <option value="command"${isCmd ? ' selected' : ''}>Direct Command</option>
                    </select>
                    <input type="text" class="va-field-val" value="${_esc(a.value)}"
                           placeholder="${_esc(valPh)}"
                           title="${isCmd ? 'Command forwarded directly to Hecos without calling the LLM.' : 'Short reply delivered to the selected Proactive channels immediately.'}"
                           onchange="window.vaUpdateField(${idx}, 'value', this.value)">
                    <select class="va-field-sound" title="Optional confirmation chime WAV from hecos/assets/sounds."
                            onchange="window.vaUpdateField(${idx}, 'sound', this.value)">
                        ${_soundOptionsHtml(a.sound || '')}
                    </select>
                    <div class="va-actions">
                        <button type="button" class="btn btn-secondary btn-sm" style="padding:4px 8px;"
                                onclick="window.vaTestRow(${idx})" title="Test this alias right now">
                            <i class="fas fa-play"></i>
                        </button>
                        <button type="button" class="btn btn-danger btn-sm" style="padding:4px 8px;"
                                onclick="window.vaDeleteRow(${idx})" title="Delete this alias">
                            <i class="fas fa-trash"></i>
                        </button>
                    </div>
                </div>
                <div class="va-channels-row" title="Output channels (same style &amp; behavior as Proactive Companion Events Rule Matrix)">
                    <span class="va-channels-lbl">Channels:</span>
                    ${chHtml}
                </div>
            </div>`;
        }).join('');
    }

    function _renderPresetDropdown() {
        const sel = document.getElementById('va-voice-preset');
        if (!sel) return;
        const opts = _presetChoices.length
            ? _presetChoices
            : [
                { id: 'active', label: 'Follow Active Global Preset (Default)' },
                { id: 'system', label: 'System Default (audio.yaml / Piper)' },
            ];
        const sig = opts.map((o) => `${o.id}:${o.label}`).join('|');
        if (sel.dataset.optsSig !== sig) {
            sel.innerHTML = opts.map((o) => `<option value="${_esc(o.id)}">${_esc(o.label)}</option>`).join('');
            sel.dataset.optsSig = sig;
        }
        sel.value = _voicePreset || 'active';
        if (sel.value !== (_voicePreset || 'active')) sel.value = 'active';
    }

    function _applyStatus(status) {
        if (!status || !status.ok) return;
        if (Array.isArray(status.available_alias_sounds)) _sounds = status.available_alias_sounds;
        if (Array.isArray(status.voice_preset_choices)) _presetChoices = status.voice_preset_choices;
        if (typeof status.voice_alias_preset === 'string' && status.voice_alias_preset) {
            _voicePreset = status.voice_alias_preset;
        }
        _renderPresetDropdown();
        if (typeof status.voice_aliases_enabled === 'boolean') _enabled = status.voice_aliases_enabled;
        if (Array.isArray(status.voice_aliases)) {
            // Avoid wiping unsaved typing while user is focused inside an alias input
            const active = document.activeElement;
            const editingInside = active && active.closest && active.closest('#voice-aliases-card');
            if (!editingInside || !_loaded) {
                _aliases = status.voice_aliases.map((x) => ({ ...x }));
                _loaded = true;
                _renderList();
            } else {
                _updateCountPill();
            }
        }
    }

    async function vaSaveAll(extraPayload) {
        const chk = document.getElementById('va-enabled');
        if (chk) _enabled = Boolean(chk.checked);
        const vpSel = document.getElementById('va-voice-preset');
        if (vpSel && vpSel.value) _voicePreset = vpSel.value;
        const body = {
            voice_aliases_enabled: _enabled,
            voice_alias_preset: _voicePreset || 'active',
            voice_aliases: _aliases,
            ...(extraPayload || {}),
        };
        try {
            const res = await fetch('/api/audio/perception/aliases/save', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body),
            });
            const data = await res.json();
            if (data && data.ok && data.status) {
                _loaded = false;
                _applyStatus(data.status);
            }
        } catch (_) {}
    }

    function vaUpdateField(idx, field, val, rerender) {
        if (!_aliases[idx]) return;
        _aliases[idx][field] = val;
        if (rerender) _renderList();
        else _updateCountPill();
        vaSaveAll();
    }

    function vaToggleChannel(idx, chKey, checked) {
        if (!_aliases[idx]) return;
        const set = new Set(_getRowChannels(_aliases[idx]));
        if (checked) set.add(chKey);
        else set.delete(chKey);
        _aliases[idx].channels = Array.from(set);
        _aliases[idx].speak = set.has('voice_tts');
        _aliases[idx].show_chat = set.has('webui_chat');
        _renderList();
        vaSaveAll();
    }

    function vaAddRow() {
        _aliases.push({
            id: 'alias_' + Math.random().toString(36).slice(2, 8),
            enabled: true,
            triggers: '',
            action_type: 'reply',
            value: '',
            channels: ['voice_tts', 'webui_toast'],
            speak: true,
            show_chat: false,
            sound: _sounds[0] || '',
        });
        _renderList();
        const inputs = document.querySelectorAll(`#voice-aliases-card [data-va-idx="${_aliases.length - 1}"] .va-field-trig`);
        if (inputs.length) inputs[0].focus();
    }

    function vaDeleteRow(idx) {
        _aliases.splice(idx, 1);
        _renderList();
        vaSaveAll();
    }

    async function vaResetDefaults() {
        await vaSaveAll({ reset_defaults: true });
        if (typeof window.showToast === 'function') {
            window.showToast('Default voice aliases restored.', 2400, 'info');
        }
    }

    async function vaTestRow(idx) {
        const alias = _aliases[idx];
        if (!alias || !String(alias.value || '').trim()) {
            if (typeof window.showToast === 'function') window.showToast('Enter a reply or command first.', 2400, 'warning');
            return;
        }
        try {
            const res = await fetch('/api/audio/perception/aliases/test', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ alias, voice_preset: _voicePreset || 'active' }),
            });
            const data = await res.json();
            if (data && data.ok && typeof window.showToast === 'function') {
                const msg = data.action_type === 'command'
                    ? `Triggered command: ${data.command}`
                    : `Alias reply: ${data.reply}`;
                window.showToast(msg, 2400, 'info');
            }
        } catch (_) {}
    }

    async function vaRefresh() {
        try {
            const res = await fetch('/api/audio/perception/status?include_journal=0', { cache: 'no-store' });
            if (res.ok) _applyStatus(await res.json());
        } catch (_) {}
    }

    window.vaApplyStatus = _applyStatus;
    window.vaSaveAll = vaSaveAll;
    window.vaUpdateField = vaUpdateField;
    window.vaToggleChannel = vaToggleChannel;
    window.vaAddRow = vaAddRow;
    window.vaDeleteRow = vaDeleteRow;
    window.vaResetDefaults = vaResetDefaults;
    window.vaTestRow = vaTestRow;
    window.vaRefresh = vaRefresh;
    // Synced automatically by ca_ambient_perception.js -> window.vaApplyStatus(data) (no duplicate startup fetch!)
})();
