/* ⚡ PRESET MANAGER: gp_picker_nav.js — Keyboard Stepping & Accessible Picker Navigation */

function _sfComputeCyclicIndex(len, curIdx, step) {
    if (step === 'first') return 0;
    if (step === 'last') return len - 1;
    return (curIdx + step + len) % len;
}

window.sfStepSoul = function(step) {
    const sel = document.getElementById('sf-active-soul-select');
    if (!sel || !sel.options || sel.options.length <= 1) return false;

    const curIdx = Math.max(0, sel.selectedIndex);
    const nextIdx = _sfComputeCyclicIndex(sel.options.length, curIdx, step);
    if (nextIdx === curIdx) return false;

    const nextVal = sel.options[nextIdx].value;
    sel.value = nextVal;
    if (window.sfState) window.sfState.activeSoulId = nextVal || null;
    if (window.sfSyncSoulPickerUI) window.sfSyncSoulPickerUI();

    clearTimeout(window._sfStepSoulTimer);
    window._sfStepSoulTimer = setTimeout(() => {
        if (window.sfSelectSessionSoul) window.sfSelectSessionSoul(nextVal);
    }, 180);
    return true;
};

window.sfStepModel = function(step) {
    const mSel = document.getElementById('sf-model-select');
    if (!mSel || !mSel.options || mSel.options.length <= 1) return false;

    const curIdx = Math.max(0, mSel.selectedIndex);
    const nextIdx = _sfComputeCyclicIndex(mSel.options.length, curIdx, step);
    if (nextIdx === curIdx) return false;

    mSel.value = mSel.options[nextIdx].value;
    if (window.sfSyncModelUI) window.sfSyncModelUI();
    if (window.sfDirty) window.sfDirty();
    return true;
};

function _sfMovePickerHighlight(listEl, delta, onHighlight) {
    if (!listEl) return;
    const items = Array.from(listEl.querySelectorAll('.sf-mp-item'));
    if (!items.length) return;

    let curIdx = items.findIndex(el => el.classList.contains('sf-mp-hovered'));
    if (curIdx === -1) curIdx = items.findIndex(el => el.classList.contains('selected'));

    let nextIdx;
    if (delta === 'first') {
        nextIdx = 0;
    } else if (delta === 'last') {
        nextIdx = items.length - 1;
    } else if (curIdx === -1) {
        nextIdx = delta > 0 ? 0 : items.length - 1;
    } else {
        nextIdx = (curIdx + delta + items.length) % items.length;
    }

    items.forEach(el => el.classList.remove('sf-mp-hovered'));
    const target = items[nextIdx];
    target.classList.add('sf-mp-hovered');
    if (typeof target.scrollIntoView === 'function') {
        target.scrollIntoView({ block: 'nearest' });
    }
    if (typeof onHighlight === 'function') onHighlight(target);
}

function _sfIsPresetManagerOpen() {
    const panel = document.getElementById('preset-manager-panel') || document.getElementById('soul-forge-panel');
    if (!panel || !panel.classList.contains('open')) return false;
    if (panel.style.display === 'none') return false;
    // Yield if a confirm/prompt modal is open on top
    const confirmModal = document.getElementById('hecos-confirm-modal');
    const promptModal = document.getElementById('hecos-prompt-modal');
    if (confirmModal && confirmModal.style.display !== 'none' && confirmModal.style.display !== '') return false;
    if (promptModal && promptModal.style.display !== 'none' && promptModal.style.display !== '') return false;
    return true;
}

function _sfHandleOpenMenuKey(e, cfg) {
    const listEl = document.getElementById(cfg.listId);
    const searchEl = document.getElementById(cfg.searchId);

    if (e.key === 'Escape') {
        e.preventDefault();
        e.stopImmediatePropagation();
        cfg.closeFn();
        document.getElementById(cfg.btnId)?.focus({ preventScroll: true });
        return true;
    }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        e.stopPropagation();
        _sfMovePickerHighlight(listEl, e.key === 'ArrowDown' ? 1 : -1, (item) => {
            cfg.updateHoverFn(item[cfg.objProp] || null);
        });
        return true;
    }
    if ((e.key === 'Home' || e.key === 'End') && (!searchEl || !searchEl.value)) {
        e.preventDefault();
        e.stopPropagation();
        _sfMovePickerHighlight(listEl, e.key === 'Home' ? 'first' : 'last', (item) => {
            cfg.updateHoverFn(item[cfg.objProp] || null);
        });
        return true;
    }
    if (e.key === 'Enter') {
        const target = listEl?.querySelector('.sf-mp-item.sf-mp-hovered')
            || listEl?.querySelector('.sf-mp-item.selected')
            || listEl?.querySelector('.sf-mp-item');
        if (target) {
            e.preventDefault();
            e.stopImmediatePropagation();
            target.click();
        }
        return true;
    }
    return false;
}

function _sfHandleClosedButtonKey(e, toggleFn, stepFn) {
    if (e.altKey && e.key === 'ArrowDown') {
        e.preventDefault();
        toggleFn(true);
        return;
    }
    if (e.ctrlKey || e.altKey || e.metaKey) return;

    const stepMap = {
        ArrowLeft: -1,
        ArrowUp: -1,
        ArrowRight: 1,
        ArrowDown: 1,
        Home: 'first',
        End: 'last'
    };
    if (e.key in stepMap) {
        e.preventDefault();
        stepFn(stepMap[e.key]);
    }
}

if (!window._sfModelPickerEventsBound) {
    window._sfModelPickerEventsBound = true;
    document.addEventListener('click', (e) => {
        const picker = document.getElementById('sf-model-picker');
        if (picker && !picker.contains(e.target)) {
            if (window.sfCloseModelPicker) window.sfCloseModelPicker();
        }
        const soulPicker = document.getElementById('sf-soul-picker');
        if (soulPicker && !soulPicker.contains(e.target)) {
            if (window.sfCloseSoulPicker) window.sfCloseSoulPicker();
        }
    });

    // Capture-phase keydown handler so open picker menus handle Escape/Arrows before HKS
    document.addEventListener('keydown', (e) => {
        if (!_sfIsPresetManagerOpen()) return;

        const soulMenu = document.getElementById('sf-soul-picker-menu');
        const modelMenu = document.getElementById('sf-model-picker-menu');
        const soulOpen = !!(soulMenu && soulMenu.style.display !== 'none');
        const modelOpen = !!(modelMenu && modelMenu.style.display !== 'none');
        const active = document.activeElement;

        if (soulOpen) {
            _sfHandleOpenMenuKey(e, {
                listId: 'sf-soul-picker-list',
                searchId: 'sf-soul-search',
                btnId: 'sf-soul-picker-btn',
                closeFn: () => window.sfCloseSoulPicker(),
                updateHoverFn: (obj) => window.sfUpdateSoulHoverCard(obj),
                objProp: '_sfSoulObj'
            });
            return;
        }

        if (modelOpen) {
            _sfHandleOpenMenuKey(e, {
                listId: 'sf-model-picker-list',
                searchId: 'sf-model-search',
                btnId: 'sf-model-picker-btn',
                closeFn: () => window.sfCloseModelPicker(),
                updateHoverFn: (obj) => window.sfUpdateModelHoverCard(obj),
                objProp: '_sfModelObj'
            });
            return;
        }

        if (active && active.id === 'sf-model-picker-btn') {
            _sfHandleClosedButtonKey(e, window.sfToggleModelPicker, window.sfStepModel);
            return;
        }

        if (active && active.id === 'sf-soul-picker-btn') {
            _sfHandleClosedButtonKey(e, window.sfToggleSoulPicker, window.sfStepSoul);
            return;
        }

        // Panel-wide Left / Right Global Preset switching (when not editing text/select/slider)
        if ((e.key === 'ArrowLeft' || e.key === 'ArrowRight') && !e.ctrlKey && !e.altKey && !e.metaKey && !e.shiftKey) {
            if (active && active !== document.body && active !== document.documentElement) {
                const tag = (active.tagName || '').toUpperCase();
                if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || active.isContentEditable) {
                    return;
                }
            }
            e.preventDefault();
            window.sfStepSoul(e.key === 'ArrowRight' ? 1 : -1);
        }
    }, { capture: true });
}
