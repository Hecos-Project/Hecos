// Config Shortcuts Panel Logic (extracted from config_shortcuts.html)
(function() {
    'use strict';

    let _currentFilter = 'all';

    const HKS_Panel = {

        // ── Init ──────────────────────────────────────────────────────────────

        init() {
            if (!window.HKS_BINDINGS || !window.HKS_ACTIONS) {
                // Retry after a short delay (scripts might still be loading)
                setTimeout(() => this.init(), 300);
                return;
            }
            this.renderQuickGrid();
            this.renderBindingsTable();
            this.renderPreferences();
            this.updateConflictBanner();
        },

        // ── Quick Reference Grid ──────────────────────────────────────────────

        renderQuickGrid() {
            const grid = document.getElementById('hks-quick-grid');
            if (!grid) return;

            const bindings = window.HKS_BINDINGS.getAll();
            const actions  = window.HKS_ACTIONS.getAll();

            // Show F-keys and key global shortcuts in quick reference grid
            const quickActions = actions.filter(a => {
                const combo = bindings[a.id];
                return combo && (combo.startsWith('f') || combo === '?' || combo === 'ctrl+,' || a.id === 'ui.chat_search' || a.id === 'sys.panic_stop');
            });

            if (quickActions.length === 0) {
                grid.innerHTML = '<div style="color:var(--muted);font-size:12px;padding:10px;grid-column:1/-1;">No shortcuts configured.</div>';
                return;
            }

            grid.innerHTML = quickActions.map(action => {
                const combo = bindings[action.id];
                const formatted = window.HKS_BINDINGS.formatCombo(combo);
                const keys = formatted.split('+').map(k => `<kbd>${k}</kbd>`).join('+');
                return `
                    <div class="hks-quick-chip" title="${action.description}">
                        <span class="hks-chip-label">
                            <i class="${action.icon}"></i>
                            ${action.label}
                        </span>
                        <span class="hks-chip-key">${keys}</span>
                    </div>
                `;
            }).join('');
        },

        // ── Bindings Table ────────────────────────────────────────────────────

        renderBindingsTable() {
            const tbody = document.getElementById('hks-bindings-tbody');
            if (!tbody) return;

            const bindings = window.HKS_BINDINGS.getAll();
            const actions  = window.HKS_ACTIONS.getAll();
            const cats     = window.HKS_ACTIONS.CATEGORIES;

            const filtered = _currentFilter === 'all'
                ? actions
                : actions.filter(a => a.category === _currentFilter);

            tbody.innerHTML = filtered.map(action => {
                const combo    = bindings[action.id];
                const formatted = combo ? window.HKS_BINDINGS.formatCombo(combo) : '—';
                const isDefault = combo === window.HKS_BINDINGS.getDefault(action.id);
                const catMeta  = cats[action.category] || { label: action.category, icon: 'fas fa-circle' };
                const catClass = `hks-cat-${action.category}`;

                // Build kbd display
                const kbdDisplay = combo
                    ? combo.split('+').map(k => `<kbd class="hks-key">${window.HKS_BINDINGS.formatCombo(k)}</kbd>`).join('<span class="hks-key-sep">+</span>')
                    : '<span style="color:var(--muted);font-size:11px;">Unbound</span>';

                return `
                    <tr data-action-id="${action.id}" data-category="${action.category}">
                        <td>
                            <div class="hks-action-cell">
                                <div class="hks-action-icon"><i class="${action.icon}"></i></div>
                                <div>
                                    <div class="hks-action-name">${action.label}</div>
                                    <div class="hks-action-desc">${action.description}</div>
                                </div>
                            </div>
                        </td>
                        <td>
                            <span class="hks-cat-badge ${catClass}">
                                <i class="${catMeta.icon}" style="font-size:9px;"></i>
                                ${catMeta.label}
                            </span>
                        </td>
                        <td>
                            <button class="hks-bind-btn"
                                id="hks-bind-${action.id.replace('.', '-')}"
                                onclick="HKS_Panel.startCapture('${action.id}', this)"
                                title="Click to reassign shortcut">
                                ${kbdDisplay}
                            </button>
                        </td>
                        <td>
                            <div class="hks-action-btns">
                                <button class="hks-btn-reset" title="Reset to default"
                                    onclick="HKS_Panel.resetOne('${action.id}')"
                                    ${isDefault ? 'style="opacity:0.3;pointer-events:none;"' : ''}>
                                    <i class="fas fa-undo"></i>
                                </button>
                                <button class="hks-btn-test" title="Test shortcut"
                                    onclick="HKS_Panel.testAction('${action.id}')">
                                    <i class="fas fa-play"></i>
                                </button>
                            </div>
                        </td>
                    </tr>
                `;
            }).join('');
        },

        // ── Key Capture ───────────────────────────────────────────────────────

        startCapture(actionId, btnEl) {
            if (!window.HKS_RECORDER) return;

            window.HKS_RECORDER.capture(
                btnEl,
                (combo) => {
                    // Try to set (check conflict)
                    const result = window.HKS_BINDINGS.set(actionId, combo);
                    if (!result.ok && result.conflict) {
                        // Ask user if they want to overwrite the conflict
                        const conflictAction = window.HKS_ACTIONS.find(result.conflict.conflictWith);
                        const conflictName   = conflictAction ? conflictAction.label : result.conflict.conflictWith;
                        if (confirm(`"${combo.toUpperCase()}" is already used by "${conflictName}".\nOverwrite it?`)) {
                            window.HKS_BINDINGS.forceSet(actionId, combo);
                            this._afterSave();
                        }
                    } else {
                        this._afterSave();
                    }
                },
                () => {
                    // Cancelled — re-render just that button
                    this.renderBindingsTable();
                }
            );
        },

        // ── Preferences ───────────────────────────────────────────────────────

        renderPreferences() {
            if (!window.HKS_BINDINGS) return;
            const prefs = window.HKS_BINDINGS.getPrefs();
            const toastEl    = document.getElementById('hks-pref-toast');
            const fkeysEl    = document.getElementById('hks-pref-fkeys');
            const tabcycleEl = document.getElementById('hks-pref-tabcycle');
            if (toastEl)    toastEl.checked    = prefs.toastEnabled    !== false;
            if (fkeysEl)    fkeysEl.checked    = prefs.fKeysEnabled    !== false;
            if (tabcycleEl) tabcycleEl.checked = prefs.tabCycleEnabled !== false;
        },

        setPreference(key, value) {
            if (!window.HKS_BINDINGS) return;
            window.HKS_BINDINGS.setPref(key, value);
            // Apply immediately
            if (key === 'toastEnabled' && window.UnifiedToast) {
                window.UnifiedToast.setEnabled(value);
            }
            if (key === 'fKeysEnabled' && window.HKS) {
                window.HKS.setEnabled(value);
            }
            this._showSavedMsg();
        },

        // ── Actions ───────────────────────────────────────────────────────────

        filterCategory(cat, btnEl) {
            _currentFilter = cat;
            // Update button styles
            document.querySelectorAll('.hks-filter-btn').forEach(b => {
                b.classList.remove('active');
                b.style.background    = 'transparent';
                b.style.borderColor   = 'rgba(255,255,255,0.1)';
                b.style.color         = 'var(--muted)';
            });
            if (btnEl) {
                btnEl.classList.add('active');
                btnEl.style.background  = 'rgba(var(--accent-rgb),0.12)';
                btnEl.style.borderColor = 'rgba(var(--accent-rgb),0.4)';
                btnEl.style.color       = 'var(--accent)';
            }
            this.renderBindingsTable();
        },

        resetOne(actionId) {
            if (!window.HKS_BINDINGS) return;
            window.HKS_BINDINGS.reset(actionId);
            this._afterSave();
        },

        confirmResetAll() {
            document.getElementById('hks-reset-modal').style.display = 'flex';
        },

        executeResetAll() {
            if (!window.HKS_BINDINGS) return;
            window.HKS_BINDINGS.resetAll();
            this._afterSave();
        },

        testAction(actionId) {
            if (!window.HKS) return;
            window.HKS.trigger(actionId);
        },

        // ── Conflict Banner ───────────────────────────────────────────────────

        updateConflictBanner() {
            const banner = document.getElementById('hks-conflict-banner');
            const text   = document.getElementById('hks-conflict-text');
            if (!banner || !window.HKS_BINDINGS) return;

            const conflicts = window.HKS_BINDINGS.getConflicts();
            if (conflicts.length === 0) {
                banner.style.display = 'none';
            } else {
                banner.style.display = 'flex';
                banner.classList.remove('hks-no-conflict');
                banner.classList.add('hks-conflict-warning');
                text.textContent = `${conflicts.length} conflict${conflicts.length > 1 ? 's' : ''} detected: ${conflicts.map(c => c.combo.toUpperCase()).join(', ')}`;
            }
        },

        // ── Helpers ───────────────────────────────────────────────────────────

        _afterSave() {
            if (window.HKS_BINDINGS) window.HKS_BINDINGS.triggerSync();
            this.renderQuickGrid();
            this.renderBindingsTable();
            this.updateConflictBanner();
            this._showSavedMsg();
        },

        _showSavedMsg() {
            const el = document.getElementById('hks-save-status');
            if (!el) return;
            el.style.opacity = '1';
            clearTimeout(el._timer);
            el._timer = setTimeout(() => { el.style.opacity = '0'; }, 2000);
        }
    };

    // Expose globally so onclick attrs work
    window.HKS_Panel = HKS_Panel;

    // Init when this panel HTML is loaded
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => HKS_Panel.init());
    } else {
        HKS_Panel.init();
    }

})();
