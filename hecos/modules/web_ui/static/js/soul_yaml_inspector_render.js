/**
 * Hecos WebUI — Soul YAML Inspector Field & Section DOM Renderers
 * Extracted from soul_yaml_inspector.js.
 */
window._SYI_CreateRenderer = function (ctx) {
    'use strict';

    const {
        STATE,
        FIELD_TIPS,
        TRAIT_META,
        tipHtml: _tipHtml,
        esc: _esc,
        humanize: _humanize,
        isPlainObj: _isPlainObj,
        isNumericTraitMap: _isNumericTraitMap,
        buildSectionList: _buildSectionList,
        countSectionItems: _countSectionItems,
        setByPath: _setByPath,
        setDirty: _setDirty,
        renderVisual: _renderVisual,
    } = ctx;

    function _renderListEditor(arr, pathArr) {
        const wrap = document.createElement('div');
        wrap.className = 'syi-list-editor';

        const listBox = document.createElement('div');
        listBox.className = 'syi-list-rows';

        const renderRows = () => {
            listBox.innerHTML = '';
            if (!arr.length) {
                const empty = document.createElement('div');
                empty.className = 'syi-empty-inline';
                empty.textContent = 'No items yet.';
                listBox.appendChild(empty);
                return;
            }
            arr.forEach((item, idx) => {
                if (_isPlainObj(item)) {
                    const objCard = document.createElement('div');
                    objCard.className = 'syi-nested-card';

                    const objHead = document.createElement('div');
                    objHead.className = 'syi-nested-card-head';
                    objHead.innerHTML = `<span>#${idx + 1}</span>`;
                    const delBtn = document.createElement('button');
                    delBtn.type = 'button';
                    delBtn.className = 'syi-icon-btn danger';
                    delBtn.title = 'Remove entry';
                    delBtn.innerHTML = '<i class="fas fa-times"></i>';
                    delBtn.onclick = () => {
                        arr.splice(idx, 1);
                        _setDirty(true);
                        renderRows();
                        _updateSectionBadge(pathArr[0]);
                    };
                    objHead.appendChild(delBtn);
                    objCard.appendChild(objHead);

                    const grid = document.createElement('div');
                    grid.className = 'syi-kv-grid';
                    Object.keys(item).forEach((subK) => {
                        grid.appendChild(_renderScalarField(subK, item[subK], [...pathArr, idx, subK]));
                    });
                    objCard.appendChild(grid);
                    listBox.appendChild(objCard);
                } else {
                    const row = document.createElement('div');
                    row.className = 'syi-list-row';
                    const inp = document.createElement('input');
                    inp.type = 'text';
                    inp.className = 'config-input syi-input';
                    inp.value = item == null ? '' : String(item);
                    inp.oninput = () => {
                        arr[idx] = inp.value;
                        _setDirty(true);
                    };
                    const delBtn = document.createElement('button');
                    delBtn.type = 'button';
                    delBtn.className = 'syi-icon-btn danger';
                    delBtn.title = 'Remove item';
                    delBtn.innerHTML = '<i class="fas fa-times"></i>';
                    delBtn.onclick = () => {
                        arr.splice(idx, 1);
                        _setDirty(true);
                        renderRows();
                        _updateSectionBadge(pathArr[0]);
                    };
                    row.appendChild(inp);
                    row.appendChild(delBtn);
                    listBox.appendChild(row);
                }
            });
        };

        renderRows();
        wrap.appendChild(listBox);

        const addBtn = document.createElement('button');
        addBtn.type = 'button';
        addBtn.className = 'btn btn-secondary syi-add-btn';
        addBtn.innerHTML = '<i class="fas fa-plus"></i> Add item';
        addBtn.onclick = () => {
            if (arr.length && _isPlainObj(arr[0])) {
                const clone = {};
                Object.keys(arr[0]).forEach((k) => { clone[k] = ''; });
                arr.push(clone);
            } else {
                arr.push('');
            }
            _setDirty(true);
            renderRows();
            _updateSectionBadge(pathArr[0]);
            const inputs = listBox.querySelectorAll('input');
            if (inputs.length) inputs[inputs.length - 1].focus();
        };
        wrap.appendChild(addBtn);

        return wrap;
    }

    function _renderScalarField(key, val, pathArr, fullWidth = false) {
        const field = document.createElement('div');
        field.className = 'syi-field' + (fullWidth ? ' syi-field-full' : '');

        const lbl = document.createElement('label');
        lbl.className = 'syi-field-label';
        const humanLabel = _humanize(key);
        const fTip = FIELD_TIPS[String(key || '').toLowerCase()];
        lbl.innerHTML = `<span style="display:inline-flex; align-items:center;">${_esc(humanLabel)}${fTip ? _tipHtml(humanLabel, fTip) : ''}</span>`;
        field.appendChild(lbl);

        if (typeof val === 'boolean') {
            const sw = document.createElement('label');
            sw.className = 'switch is-small';
            const cb = document.createElement('input');
            cb.type = 'checkbox';
            cb.checked = val;
            cb.onchange = () => _setByPath(pathArr, cb.checked);
            const slider = document.createElement('span');
            slider.className = 'slider';
            sw.appendChild(cb);
            sw.appendChild(slider);
            field.appendChild(sw);
        } else if (typeof val === 'number') {
            const inp = document.createElement('input');
            inp.type = 'number';
            inp.step = Number.isInteger(val) ? '1' : 'any';
            inp.className = 'config-input syi-input';
            inp.value = String(val);
            inp.oninput = () => {
                const n = Number(inp.value);
                _setByPath(pathArr, inp.value === '' || Number.isNaN(n) ? inp.value : n);
            };
            field.appendChild(inp);
        } else {
            const strVal = val == null ? '' : String(val);
            const isLong =
                strVal.includes('\n') ||
                strVal.length > 90 ||
                /prompt|backstory|biography|description|instructions/i.test(key);
            if (isLong) {
                field.classList.add('syi-field-full');
                const ta = document.createElement('textarea');
                ta.className = 'config-input syi-textarea';
                const lineCount = strVal.split('\n').length;
                ta.rows = Math.min(18, Math.max(3, lineCount + 1));
                ta.value = strVal;
                ta.oninput = () => {
                    _setByPath(pathArr, ta.value);
                    _updateSectionBadge(pathArr[0]);
                };
                field.appendChild(ta);
            } else {
                const inp = document.createElement('input');
                inp.type = 'text';
                inp.className = 'config-input syi-input';
                inp.value = strVal;
                inp.oninput = () => _setByPath(pathArr, inp.value);
                field.appendChild(inp);
            }
        }
        return field;
    }

    function _renderTraitSliders(obj, sectionKey) {
        const container = document.createElement('div');
        container.className = 'syi-traits-wrap';

        // Top utility bar (0 = OFF explanation + quick actions)
        const bar = document.createElement('div');
        bar.className = 'syi-traits-bar';
        bar.innerHTML = `<span class="syi-traits-hint"><i class="fas fa-power-off" style="color:var(--accent); margin-right:5px;"></i>Set any trait to <strong>0 (OFF)</strong> — or click its badge — to omit it completely from the LLM prompt.</span>`;
        const actions = document.createElement('div');
        actions.className = 'syi-btn-group';

        const btnNeutral = document.createElement('button');
        btnNeutral.type = 'button';
        btnNeutral.className = 'btn btn-secondary syi-btn-xs';
        btnNeutral.textContent = 'Neutral (5)';
        btnNeutral.title = 'Set all traits to neutral (5/10)';
        btnNeutral.onclick = () => {
            Object.keys(obj).forEach((k) => { obj[k] = 5; });
            _setDirty(true);
            _renderVisual();
        };

        const btnAllOff = document.createElement('button');
        btnAllOff.type = 'button';
        btnAllOff.className = 'btn btn-secondary syi-btn-xs';
        btnAllOff.textContent = 'All OFF (0)';
        btnAllOff.title = 'Turn all traits OFF (0 — omitted from prompt)';
        btnAllOff.onclick = () => {
            Object.keys(obj).forEach((k) => { obj[k] = 0; });
            _setDirty(true);
            _renderVisual();
        };

        actions.appendChild(btnNeutral);
        actions.appendChild(btnAllOff);
        bar.appendChild(actions);
        container.appendChild(bar);

        // Partition into Core Tone & Dynamics, Psychological & Style Depth, and Custom
        const keys = Object.keys(obj);
        const coreKeys = keys.filter((k) => (TRAIT_META[k.toLowerCase()] || {}).group === 'core');
        const psychKeys = keys.filter((k) => (TRAIT_META[k.toLowerCase()] || {}).group === 'psych');
        const customKeys = keys.filter((k) => !TRAIT_META[k.toLowerCase()]);

        const groups = [];
        if (coreKeys.length) groups.push({ title: 'Core Tone & Dynamics', icon: 'fa-sliders-h', color: '#f59e0b', keys: coreKeys });
        if (psychKeys.length) groups.push({ title: 'Psychological & Style Depth', icon: 'fa-brain', color: '#a855f7', keys: psychKeys });
        if (customKeys.length) groups.push({ title: 'Custom Traits', icon: 'fa-sparkles', color: '#38bdf8', keys: customKeys });

        groups.forEach((grp) => {
            const grpWrap = document.createElement('div');
            grpWrap.className = 'syi-trait-group';

            const grpHead = document.createElement('div');
            grpHead.className = 'syi-trait-group-title';
            grpHead.innerHTML = `<i class="fas ${grp.icon}" style="color:${grp.color}; font-size:11px;"></i> <span>${_esc(grp.title)}</span>`;
            grpWrap.appendChild(grpHead);

            const grid = document.createElement('div');
            grid.className = 'syi-traits-grid';

            grp.keys.forEach((traitKey) => {
                const tMeta = TRAIT_META[traitKey.toLowerCase()] || null;
                const human = _humanize(traitKey);
                let lastNonZero = obj[traitKey] > 0 ? obj[traitKey] : 5;

                const row = document.createElement('div');
                row.className = 'syi-trait-item' + (Number(obj[traitKey]) <= 0 ? ' is-off' : '');

                const top = document.createElement('div');
                top.className = 'syi-trait-top';

                const nameEl = document.createElement('span');
                nameEl.className = 'syi-trait-name';
                nameEl.innerHTML = `${_esc(human)}${tMeta ? _tipHtml(human, tMeta.tip) : ''}`;

                const valBtn = document.createElement('button');
                valBtn.type = 'button';
                valBtn.className = 'syi-trait-val-btn' + (Number(obj[traitKey]) <= 0 ? ' is-off' : '');
                valBtn.title = 'Click to toggle OFF (0) / ON';

                const slider = document.createElement('input');
                slider.type = 'range';
                slider.min = '0';
                slider.max = '10';
                slider.step = '1';
                slider.value = String(obj[traitKey]);

                const syncVisual = (n) => {
                    const isOff = n <= 0;
                    if (!isOff) lastNonZero = n;
                    row.classList.toggle('is-off', isOff);
                    valBtn.classList.toggle('is-off', isOff);
                    valBtn.textContent = isOff ? 'OFF' : `${n} / 10`;
                    slider.value = String(n);
                };

                syncVisual(Number(obj[traitKey]) || 0);

                valBtn.onclick = () => {
                    const next = Number(obj[traitKey]) > 0 ? 0 : (lastNonZero || 5);
                    obj[traitKey] = next;
                    syncVisual(next);
                    _setDirty(true);
                    _updateSectionBadge(sectionKey);
                };

                slider.oninput = () => {
                    const n = Number(slider.value);
                    obj[traitKey] = n;
                    syncVisual(n);
                    _setDirty(true);
                    _updateSectionBadge(sectionKey);
                };

                top.appendChild(nameEl);
                top.appendChild(valBtn);
                row.appendChild(top);
                row.appendChild(slider);

                if (tMeta) {
                    const poles = document.createElement('div');
                    poles.className = 'syi-trait-poles';
                    poles.innerHTML = `<span>${_esc(tMeta.low)}</span><span>${_esc(tMeta.high)}</span>`;
                    row.appendChild(poles);
                }

                grid.appendChild(row);
            });

            grpWrap.appendChild(grid);
            container.appendChild(grpWrap);
        });

        return container;
    }

    function _renderSectionBody(sec) {
        const body = document.createElement('div');
        body.className = 'syi-section-body';

        if (sec.id === '__meta__') {
            const grid = document.createElement('div');
            grid.className = 'syi-kv-grid';
            sec.keys.forEach((k) => {
                grid.appendChild(_renderScalarField(k, STATE.parsed[k], [k], k === 'description'));
            });
            body.appendChild(grid);
            return body;
        }

        const key = sec.id;
        const val = STATE.parsed[key];

        if (typeof val === 'string' || typeof val === 'number' || typeof val === 'boolean' || val === null) {
            body.appendChild(_renderScalarField(key, val, [key], true));
            return body;
        }

        if (Array.isArray(val)) {
            body.appendChild(_renderListEditor(val, [key]));
            return body;
        }

        if (_isNumericTraitMap(key, val)) {
            body.appendChild(_renderTraitSliders(val, key));
            return body;
        }

        if (_isPlainObj(val)) {
            const scalarKeys = [];
            const complexKeys = [];
            Object.keys(val).forEach((subK) => {
                const sv = val[subK];
                if (Array.isArray(sv) || _isPlainObj(sv)) complexKeys.push(subK);
                else scalarKeys.push(subK);
            });

            if (scalarKeys.length) {
                const grid = document.createElement('div');
                grid.className = 'syi-kv-grid';
                scalarKeys.forEach((subK) => {
                    grid.appendChild(_renderScalarField(subK, val[subK], [key, subK]));
                });
                body.appendChild(grid);
            }

            complexKeys.forEach((subK) => {
                const sv = val[subK];
                const subWrap = document.createElement('div');
                subWrap.className = 'syi-subblock';
                const subTitle = document.createElement('div');
                subTitle.className = 'syi-subblock-title';
                const subHuman = _humanize(subK);
                const subTip = FIELD_TIPS[String(subK || '').toLowerCase()];
                subTitle.innerHTML = `${_esc(subHuman)}${subTip ? _tipHtml(subHuman, subTip) : ''}`;
                subWrap.appendChild(subTitle);

                if (Array.isArray(sv)) {
                    subWrap.appendChild(_renderListEditor(sv, [key, subK]));
                } else if (_isPlainObj(sv)) {
                    const innerGrid = document.createElement('div');
                    innerGrid.className = 'syi-kv-grid';
                    Object.keys(sv).forEach((k3) => {
                        innerGrid.appendChild(_renderScalarField(k3, sv[k3], [key, subK, k3]));
                    });
                    subWrap.appendChild(innerGrid);
                }
                body.appendChild(subWrap);
            });
            return body;
        }

        return body;
    }

    function _updateSectionBadge(sectionId) {
        const badge = document.querySelector(`.syi-section[data-sec="${CSS.escape(sectionId)}"] .syi-sec-count`);
        if (!badge) return;
        const sec = _buildSectionList().find((s) => s.id === sectionId);
        if (sec) badge.textContent = _countSectionItems(sec);
    }

    return {
        renderSectionBody: _renderSectionBody,
        updateSectionBadge: _updateSectionBadge,
    };
};
