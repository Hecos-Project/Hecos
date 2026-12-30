/* hecos/modules/web_ui/extensions/companion/static/js/hub/blocks/hub_blocks_actions.js
 * Block catalog metadata, default factories, and inline field editors for
 * Phase 1 + Phase 2 action blocks (Notify, Slash, Tool, Shell, Delay, Set Var,
 * Template, AI Prompt, HTTP Request, Sub-Flow, Abort, Read-only Raw Node).
 */
(function () {
    'use strict';
    const NS = (window.HecosCompanionHub = window.HecosCompanionHub || {});

    function esc(x) {
        return (NS.escHtml ? NS.escHtml(x) : String(x ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'));
    }

    const BLOCK_CATALOG = [
        { group: 'Logic & Flow Control', items: [
            { type: 'if_else', label: 'IF / ELSE IF / ELSE', icon: 'fa-code-branch' },
            { type: 'switch', label: 'Switch / Cases', icon: 'fa-signs-post' },
            { type: 'loop', label: 'Loop (For Each)', icon: 'fa-repeat' },
            { type: 'and_gate', label: 'AND Gate', icon: 'fa-lock' },
            { type: 'or_gate', label: 'OR Gate', icon: 'fa-lock-open' },
            { type: 'delay', label: 'Delay (Wait Sec)', icon: 'fa-clock' },
            { type: 'abort', label: 'Abort Flow', icon: 'fa-ban' },
        ]},
        { group: 'Actions, Data & AI', items: [
            { type: 'notify', label: 'Notify Companion', icon: 'fa-bell' },
            { type: 'ai_prompt', label: 'AI Prompt', icon: 'fa-brain' },
            { type: 'http_request', label: 'HTTP Request', icon: 'fa-globe' },
            { type: 'slash_cmd', label: 'Slash Command', icon: 'fa-terminal' },
            { type: 'module_tool', label: 'Module Tool', icon: 'fa-toolbox' },
            { type: 'shell_cmd', label: 'Shell Command', icon: 'fa-square-terminal' },
            { type: 'set_variable', label: 'Set Variable', icon: 'fa-thumbtack' },
            { type: 'template', label: 'Template Render', icon: 'fa-file-code' },
            { type: 'run_flow', label: 'Run Sub-Flow', icon: 'fa-diagram-project' },
        ]},
    ];

    const BLOCK_META = {
        if_else:      { kw: 'IF / ELSE',   icon: 'fa-code-branch' },
        switch:       { kw: 'SWITCH',      icon: 'fa-signs-post' },
        loop:         { kw: 'LOOP',        icon: 'fa-repeat' },
        and_gate:     { kw: 'AND GATE',    icon: 'fa-lock' },
        or_gate:      { kw: 'OR GATE',     icon: 'fa-lock-open' },
        notify:       { kw: 'NOTIFY',      icon: 'fa-bell' },
        slash_cmd:    { kw: 'SLASH CMD',   icon: 'fa-terminal' },
        module_tool:  { kw: 'TOOL',        icon: 'fa-toolbox' },
        shell_cmd:    { kw: 'SHELL',       icon: 'fa-terminal' },
        delay:        { kw: 'DELAY',       icon: 'fa-clock' },
        set_variable: { kw: 'SET VAR',     icon: 'fa-thumbtack' },
        template:     { kw: 'TEMPLATE',    icon: 'fa-file-code' },
        ai_prompt:    { kw: 'AI PROMPT',   icon: 'fa-brain' },
        http_request: { kw: 'HTTP',        icon: 'fa-globe' },
        run_flow:     { kw: 'SUB-FLOW',    icon: 'fa-diagram-project' },
        abort:        { kw: 'ABORT',       icon: 'fa-ban' },
        raw_node:     { kw: 'ADVANCED',    icon: 'fa-puzzle-piece' },
    };

    function createDefaultBlock(type) {
        switch (type) {
            case 'if_else':
                return { type: 'if_else', branches: [{ label: 'IF', expr: '', condition: { mode: 'visual', logic: 'AND', conditions: [{ field: '', operator: 'contains', value: '' }] }, steps: [] }], else_steps: [] };
            case 'switch':
                return { type: 'switch', expression: '{{ label }}', cases: [{ key: 'value_1', steps: [] }], default_steps: [] };
            case 'loop':
                return { type: 'loop', over: '{{ items }}', as_var: 'item', steps: [] };
            case 'and_gate':
            case 'or_gate':
                return { type, conditions: [{ expr: '', condition: { mode: 'visual', logic: 'AND', conditions: [{ field: '', operator: 'contains', value: '' }] } }], true_steps: [], false_steps: [] };
            case 'notify':
                return { type: 'notify', message: '', channels: ['voice_tts', 'webui_chat'], severity: 'info', precision_mode: '', topic: '' };
            case 'slash_cmd':
                return { type: 'slash_cmd', command: '', output_as: 'action_output' };
            case 'module_tool':
                return { type: 'module_tool', action: '', params: {}, output_as: 'action_output' };
            case 'shell_cmd':
                return { type: 'shell_cmd', command: '', cwd: '', timeout_sec: 30, show_output_in_chat: true, output_as: 'action_output' };
            case 'delay':
                return { type: 'delay', seconds: 5 };
            case 'set_variable':
                return { type: 'set_variable', name: 'my_var', value: '' };
            case 'template':
                return { type: 'template', template: '', output_as: 'template_result' };
            case 'ai_prompt':
                return { type: 'ai_prompt', prompt: '', global_preset: '', save_to_chat: true, timeout_seconds: 0, on_timeout_continue: false, output_as: 'ai_response' };
            case 'http_request':
                return { type: 'http_request', method: 'GET', url: '', headers: {}, body: '', output_as: 'http_response' };
            case 'run_flow':
                return { type: 'run_flow', flow_id: '', wait: true, pass_context: true, output_as: '' };
            case 'abort':
                return { type: 'abort', reason: 'Stopped by logic rule' };
            default:
                return { type: 'notify', message: '', channels: ['webui_chat'], severity: 'info' };
        }
    }

    function renderAddBlockSelect(pathKey, compact) {
        const kp = esc(pathKey);
        const optGroups = BLOCK_CATALOG.map((g) =>
            `<optgroup label="${esc(g.group)}">${g.items.map((it) => `<option value="${it.type}">+ ${esc(it.label)}</option>`).join('')}</optgroup>`
        ).join('');
        return `<select class="cmp-blk-select" style="width:auto; min-height:${compact ? '26px' : '30px'}; padding:${compact ? '2px 7px' : '4px 8px'}; font-size:${compact ? '10.5px' : '11.5px'};"
            onchange="if(this.value){ window.cmpBlkAdd('${kp}', this.value); this.value=''; }">
            <option value="">${compact ? '+ Add Step...' : '+ Add Block...'}</option>
            ${optGroups}
        </select>`;
    }

    const ALL_CH = ['voice_tts', 'webui_toast', 'webui_chat', 'presenter_feed', 'os_tray', 'sound_cue', 'notifications_ext'];
    const CH_LABELS = { voice_tts: 'Voice', webui_toast: 'Toast', webui_chat: 'Chat', presenter_feed: 'Presenter', os_tray: 'Tray', sound_cue: 'Sound', notifications_ext: 'External' };

    function renderLeafFieldsHtml(b, pathKey) {
        const kp = esc(pathKey);
        switch (b.type) {
            case 'notify': {
                const chSet = new Set(Array.isArray(b.channels) ? b.channels : ['voice_tts', 'webui_chat']);
                const chHtml = ALL_CH.map((c) => `
                    <label style="display:inline-flex; align-items:center; gap:4px; font-size:10.5px; cursor:pointer; padding:2px 6px; border:1px solid rgba(255,255,255,0.12); border-radius:999px;">
                        <input type="checkbox" ${chSet.has(c) ? 'checked' : ''} onchange="window.cmpBlkToggleCh('${kp}', '${c}', this.checked)">
                        ${CH_LABELS[c]}
                    </label>`).join('');
                return `
                    <div class="cmp-blk-grid">
                        <div class="cmp-blk-field"><label>Severity</label>
                            <select class="cmp-blk-select" onchange="window.cmpBlkSetField('${kp}', 'severity', this.value)">
                                ${['info', 'important', 'critical'].map((s) => `<option value="${s}"${(b.severity || 'info') === s ? ' selected' : ''}>${s}</option>`).join('')}
                            </select>
                        </div>
                        <div class="cmp-blk-field"><label>Precision Mode</label>
                            <select class="cmp-blk-select" onchange="window.cmpBlkSetField('${kp}', 'precision_mode', this.value)">
                                <option value="">Auto</option>
                                ${['operational', 'balanced', 'conversational'].map((m) => `<option value="${m}"${b.precision_mode === m ? ' selected' : ''}>${m}</option>`).join('')}
                            </select>
                        </div>
                    </div>
                    <div class="cmp-blk-field"><label>Message (supports {{ var }})</label>
                        <textarea class="cmp-blk-textarea" rows="2" placeholder="Alert message..." oninput="window.cmpBlkSetField('${kp}', 'message', this.value)">${esc(b.message || '')}</textarea>
                    </div>
                    <div style="display:flex; gap:5px; flex-wrap:wrap;">${chHtml}</div>`;
            }
            case 'slash_cmd':
                return `<div class="cmp-blk-grid">
                    <div class="cmp-blk-field"><label>Slash Command</label><input class="cmp-blk-input" value="${esc(b.command || '')}" placeholder="/img {{ text }}" oninput="window.cmpBlkSetField('${kp}', 'command', this.value)"></div>
                    <div class="cmp-blk-field"><label>Output Var (optional)</label><input class="cmp-blk-input" value="${esc(b.output_as || '')}" placeholder="action_output" oninput="window.cmpBlkSetField('${kp}', 'output_as', this.value)"></div>
                </div>`;
            case 'shell_cmd':
                return `<div class="cmp-blk-grid">
                    <div class="cmp-blk-field" style="grid-column:1 / -1;"><label>Shell Command</label><input class="cmp-blk-input" style="font-family:var(--font-mono, monospace);" value="${esc(b.command || '')}" oninput="window.cmpBlkSetField('${kp}', 'command', this.value)"></div>
                    <div class="cmp-blk-field"><label>Working Dir</label><input class="cmp-blk-input" value="${esc(b.cwd || '')}" oninput="window.cmpBlkSetField('${kp}', 'cwd', this.value)"></div>
                    <div class="cmp-blk-field"><label>Timeout (sec)</label><input type="number" class="cmp-blk-input" min="5" max="180" value="${esc(b.timeout_sec ?? 30)}" oninput="window.cmpBlkSetField('${kp}', 'timeout_sec', Number(this.value) || 30)"></div>
                </div>`;
            case 'module_tool':
                return `<div class="cmp-blk-grid">
                    <div class="cmp-blk-field"><label>Action (MODULE__method)</label><input class="cmp-blk-input" value="${esc(b.action || '')}" placeholder="WEATHER_PRO__get_forecast" oninput="window.cmpBlkSetField('${kp}', 'action', this.value)"></div>
                    <div class="cmp-blk-field"><label>Output Var</label><input class="cmp-blk-input" value="${esc(b.output_as || '')}" placeholder="action_output" oninput="window.cmpBlkSetField('${kp}', 'output_as', this.value)"></div>
                    <div class="cmp-blk-field" style="grid-column:1 / -1;"><label>Params (JSON)</label>
                        <textarea class="cmp-blk-textarea" rows="2" onchange="window.cmpBlkSetJson('${kp}', 'params', this.value)">${esc(JSON.stringify(b.params || {}, null, 2))}</textarea>
                    </div>
                </div>`;
            case 'delay':
                return `<div class="cmp-blk-field" style="max-width:180px;"><label>Wait Seconds</label><input type="number" class="cmp-blk-input" min="0.5" step="0.5" value="${esc(b.seconds ?? 5)}" oninput="window.cmpBlkSetField('${kp}', 'seconds', Number(this.value) || 1)"></div>`;
            case 'set_variable':
                return `<div class="cmp-blk-grid">
                    <div class="cmp-blk-field"><label>Variable Name</label><input class="cmp-blk-input" value="${esc(b.name || '')}" placeholder="score" oninput="window.cmpBlkSetField('${kp}', 'name', this.value)"></div>
                    <div class="cmp-blk-field"><label>Value / Jinja2</label><input class="cmp-blk-input" value="${esc(b.value ?? '')}" placeholder="{{ text }}" oninput="window.cmpBlkSetField('${kp}', 'value', this.value)"></div>
                </div>`;
            case 'template':
                return `<div class="cmp-blk-grid">
                    <div class="cmp-blk-field"><label>Output Var</label><input class="cmp-blk-input" value="${esc(b.output_as || 'template_result')}" oninput="window.cmpBlkSetField('${kp}', 'output_as', this.value)"></div>
                    <div class="cmp-blk-field" style="grid-column:1 / -1;"><label>Jinja2 Template</label>
                        <textarea class="cmp-blk-textarea" rows="2" oninput="window.cmpBlkSetField('${kp}', 'template', this.value)">${esc(b.template || '')}</textarea>
                    </div>
                </div>`;
            case 'ai_prompt':
                return `<div class="cmp-blk-field"><label>AI Prompt (supports {{ var }})</label>
                    <textarea class="cmp-blk-textarea" rows="2" placeholder="Summarize {{ text }} concisely..." oninput="window.cmpBlkSetField('${kp}', 'prompt', this.value)">${esc(b.prompt || '')}</textarea>
                </div>
                <div class="cmp-blk-grid-3">
                    <div class="cmp-blk-field"><label>Output Var</label><input class="cmp-blk-input" value="${esc(b.output_as || 'ai_response')}" oninput="window.cmpBlkSetField('${kp}', 'output_as', this.value)"></div>
                    <div class="cmp-blk-field"><label>Timeout (s, 0=∞)</label><input type="number" class="cmp-blk-input" min="0" value="${esc(b.timeout_seconds ?? 0)}" oninput="window.cmpBlkSetField('${kp}', 'timeout_seconds', Number(this.value) || 0)"></div>
                    <label style="display:inline-flex; align-items:center; gap:5px; font-size:11px; padding-bottom:6px; cursor:pointer;">
                        <input type="checkbox" ${b.save_to_chat !== false ? 'checked' : ''} onchange="window.cmpBlkSetField('${kp}', 'save_to_chat', this.checked)"> Save to Chat
                    </label>
                </div>`;
            case 'http_request':
                return `<div class="cmp-blk-grid-3">
                    <div class="cmp-blk-field"><label>Output Var</label><input class="cmp-blk-input" value="${esc(b.output_as || 'http_response')}" oninput="window.cmpBlkSetField('${kp}', 'output_as', this.value)"></div>
                    <div class="cmp-blk-field"><label>Method</label>
                        <select class="cmp-blk-select" onchange="window.cmpBlkSetField('${kp}', 'method', this.value)">
                            ${['GET', 'POST', 'PUT', 'PATCH', 'DELETE'].map((m) => `<option value="${m}"${(b.method || 'GET').toUpperCase() === m ? ' selected' : ''}>${m}</option>`).join('')}
                        </select>
                    </div>
                    <div class="cmp-blk-field"><label>URL</label><input class="cmp-blk-input" value="${esc(b.url || '')}" placeholder="https://..." oninput="window.cmpBlkSetField('${kp}', 'url', this.value)"></div>
                </div>
                <div class="cmp-blk-grid">
                    <div class="cmp-blk-field"><label>Headers (JSON)</label><textarea class="cmp-blk-textarea" rows="2" onchange="window.cmpBlkSetJson('${kp}', 'headers', this.value)">${esc(JSON.stringify(b.headers || {}, null, 2))}</textarea></div>
                    <div class="cmp-blk-field"><label>Body (JSON / text)</label><textarea class="cmp-blk-textarea" rows="2" oninput="window.cmpBlkSetField('${kp}', 'body', this.value)">${esc(typeof b.body === 'object' ? JSON.stringify(b.body, null, 2) : (b.body || ''))}</textarea></div>
                </div>`;
            case 'run_flow':
                return `<div class="cmp-blk-grid">
                    <div class="cmp-blk-field"><label>Target Flow ID</label><input class="cmp-blk-input" value="${esc(b.flow_id || '')}" placeholder="other_flow_id" oninput="window.cmpBlkSetField('${kp}', 'flow_id', this.value)"></div>
                    <div style="display:flex; gap:10px; align-items:end; padding-bottom:6px; font-size:11px;">
                        <label style="display:inline-flex; gap:4px; cursor:pointer;"><input type="checkbox" ${b.wait !== false ? 'checked' : ''} onchange="window.cmpBlkSetField('${kp}', 'wait', this.checked)"> Wait</label>
                        <label style="display:inline-flex; gap:4px; cursor:pointer;"><input type="checkbox" ${b.pass_context !== false ? 'checked' : ''} onchange="window.cmpBlkSetField('${kp}', 'pass_context', this.checked)"> Pass Context</label>
                    </div>
                </div>`;
            case 'abort':
                return `<div class="cmp-blk-field"><label>Abort Reason</label><input class="cmp-blk-input" value="${esc(b.reason || '')}" oninput="window.cmpBlkSetField('${kp}', 'reason', this.value)"></div>`;
            case 'raw_node':
                return `<div style="font-size:11.5px; color:#fcd34d;">
                    <i class="fas fa-shield-halved"></i> Preserved read-only block (<code>${esc(b.action || 'unknown')}</code>${b.reason ? ' · ' + esc(b.reason) : ''}).
                    It will stay intact on save. Click <strong>Open in Flows</strong> to edit this node visually.
                </div>`;
            default:
                return `<div style="font-size:11px; color:var(--muted);">Unsupported block type: ${esc(b.type)}</div>`;
        }
    }

    NS.BlocksActions = {
        BLOCK_CATALOG,
        BLOCK_META,
        createDefaultBlock,
        renderAddBlockSelect,
        renderLeafFieldsHtml,
    };
})();
