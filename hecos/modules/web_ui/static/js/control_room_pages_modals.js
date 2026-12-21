/**
 * Hecos Control Room — Page Create/Edit Modal & Widget Picker Modal
 * control_room_pages_modals.js
 */
(function (global) {
    'use strict';

    const API = {
        PAGES:       '/api/widgets/room/pages',
        PAGE:        (id) => `/api/widgets/room/pages/${encodeURIComponent(id)}`,
        REORDER:     '/api/widgets/room/pages/reorder',
        MOVE_WIDGET: (id) => `/api/widgets/room/pages/${encodeURIComponent(id)}/move_widget`,
    };

    const PAGE_ICONS = [
        'fa-layer-group', 'fa-th-large', 'fa-briefcase', 'fa-flask',
        'fa-microchip', 'fa-chart-line', 'fa-house', 'fa-robot',
        'fa-terminal', 'fa-calendar-alt', 'fa-check-double', 'fa-music',
        'fa-cloud-sun', 'fa-shield-halved', 'fa-bolt', 'fa-compass',
        'fa-satellite-dish', 'fa-brain', 'fa-wand-magic-sparkles', 'fa-gamepad',
        'fa-bell', 'fa-star', 'fa-folder-open', 'fa-sliders',
    ];

    let _activeModal = null;
    let _activeModalType = null; // 'page' | 'widgets'
    let _widgetFilterQuery = '';

    function tr(key, fallback) {
        if (typeof global.t === 'function') {
            const val = global.t(key);
            if (val && val !== key) return val;
        }
        return fallback;
    }

    function esc(str) {
        return String(str == null ? '' : str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function safeIcon(icon) {
        if (typeof icon === 'string' && /^fa-[a-z0-9-]+$/.test(icon.trim())) {
            return icon.trim();
        }
        return 'fa-layer-group';
    }

    function toast(msg, type = 'info') {
        if (typeof global.showToast === 'function') {
            global.showToast(msg, type);
        }
    }

    function notifyCrossTab(action, extra = {}) {
        if (global._roomGridSync && typeof global._roomGridSync.notifyPagesChanged === 'function') {
            global._roomGridSync.notifyPagesChanged(action, extra);
        } else {
            try { localStorage.setItem('hecos_room_sync', String(Date.now())); } catch (_) {}
        }
    }

    function hideTooltips() {
        if (global.HecosTooltip && typeof global.HecosTooltip.hide === 'function') {
            global.HecosTooltip.hide();
        }
    }

    function closeModal() {
        if (_activeModal) {
            if (_activeModal._escHandler) {
                document.removeEventListener('keydown', _activeModal._escHandler);
            }
            _activeModal.remove();
            _activeModal = null;
            _activeModalType = null;
        }
    }

    function _createModal(ctx, type, titleHtml, bodyHtml, footerHtml, extraClass = '') {
        closeModal();
        if (ctx && typeof ctx.closePopover === 'function') ctx.closePopover();

        const backdrop = document.createElement('div');
        backdrop.className = 'cr-modal-backdrop';
        backdrop.innerHTML = `
            <div class="cr-modal ${extraClass}" role="dialog" aria-modal="true">
                <div class="cr-modal-header">
                    <div class="cr-modal-title">${titleHtml}</div>
                    <button type="button" class="cr-modal-close" aria-label="Close"><i class="fas fa-times"></i></button>
                </div>
                <div class="cr-modal-body">${bodyHtml}</div>
                ${footerHtml ? `<div class="cr-modal-footer">${footerHtml}</div>` : ''}
            </div>
        `;

        backdrop.addEventListener('mousedown', (e) => {
            if (e.target === backdrop) closeModal();
        });
        const closeBtn = backdrop.querySelector('.cr-modal-close');
        if (closeBtn) closeBtn.addEventListener('click', closeModal);

        const escHandler = (e) => {
            if (e.key === 'Escape') {
                e.stopPropagation();
                closeModal();
            }
        };
        document.addEventListener('keydown', escHandler);
        backdrop._escHandler = escHandler;

        document.body.appendChild(backdrop);
        _activeModal = backdrop;
        _activeModalType = type;
        return backdrop;
    }

    // ── Create / Edit Page Modal ──────────────────────────────────────────────

    function openPageModal(ctx, page, opts = {}) {
        const pages = ctx.getPages();
        const isEdit = Boolean(page && page.id);
        let selectedIcon = safeIcon(isEdit ? page.icon : 'fa-layer-group');
        const initialName = isEdit ? page.name : '';
        const canDelete = isEdit && pages.length > 1;
        const pageIndex = isEdit ? pages.findIndex(p => p.id === page.id) : -1;

        const titleHtml = isEdit
            ? `<i class="fas fa-pen-to-square"></i><span>${esc(tr('room_page_edit', 'Edit Page'))}</span>`
            : `<i class="fas fa-plus-circle"></i><span>${esc(tr('room_page_new', 'New Page'))}</span>`;

        const iconsGridHtml = PAGE_ICONS.map(ic => `
            <button type="button"
                    class="cr-icon-option${ic === selectedIcon ? ' active' : ''}"
                    data-icon="${ic}"
                    title="${ic.replace('fa-', '')}">
                <i class="fas ${ic}"></i>
            </button>
        `).join('');

        const orderRowHtml = (isEdit && pages.length > 1) ? `
            <div class="cr-field">
                <label>${esc(tr('room_page_order', 'Page Position'))}</label>
                <div class="cr-order-bar">
                    <button type="button" class="cr-btn cr-btn-ghost" id="cr-order-left"
                            ${pageIndex <= 0 ? 'disabled' : ''}
                            title="${esc(tr('room_page_move_left', 'Move left'))}">
                        <i class="fas fa-arrow-left"></i>
                    </button>
                    <span class="cr-order-status" id="cr-order-status">${pageIndex + 1} / ${pages.length}</span>
                    <button type="button" class="cr-btn cr-btn-ghost" id="cr-order-right"
                            ${pageIndex >= pages.length - 1 ? 'disabled' : ''}
                            title="${esc(tr('room_page_move_right', 'Move right'))}">
                        <i class="fas fa-arrow-right"></i>
                    </button>
                </div>
            </div>
        ` : '';

        const bodyHtml = `
            <div class="cr-field">
                <label for="cr-page-name-input">${esc(tr('room_page_name', 'Page Name'))}</label>
                <input type="text" id="cr-page-name-input" class="cr-input" maxlength="32"
                       value="${esc(initialName)}"
                       placeholder="${esc(tr('room_page_name_placeholder', 'e.g. Productivity, System, Lab...'))}">
                ${!isEdit ? `<div style="margin-top:6px; font-size:11px; color:var(--muted);">${esc(tr('room_page_empty_create_hint', 'New pages start empty — add only the widgets you want with "+ Widget".'))}</div>` : ''}
            </div>
            <div class="cr-field">
                <label>${esc(tr('room_page_icon', 'Icon'))}</label>
                <div class="cr-icon-grid" id="cr-icon-grid">${iconsGridHtml}</div>
            </div>
            ${orderRowHtml}
            <div class="cr-delete-confirm" id="cr-delete-confirm" style="display:none;">
                <p><i class="fas fa-triangle-exclamation"></i> ${esc(tr('room_page_delete_confirm', "Delete this page? Installed widgets won't be uninstalled."))}</p>
                <div class="cr-delete-confirm-actions">
                    <button type="button" class="cr-btn cr-btn-ghost" id="cr-delete-abort">${esc(tr('room_page_cancel', 'Cancel'))}</button>
                    <button type="button" class="cr-btn cr-btn-danger" id="cr-delete-confirm-btn">${esc(tr('room_page_delete_confirm_btn', 'Confirm Delete'))}</button>
                </div>
            </div>
        `;

        const deleteBtnHtml = isEdit
            ? `<button type="button" class="cr-btn cr-btn-danger-ghost" id="cr-page-delete-btn"
                       ${canDelete ? '' : 'disabled'}
                       title="${esc(canDelete ? tr('room_page_delete', 'Delete') : tr('room_page_delete_last_hint', 'Cannot delete the last remaining page'))}">
                   <i class="fas fa-trash-alt"></i><span>${esc(tr('room_page_delete', 'Delete'))}</span>
               </button>`
            : '<span></span>';

        const footerHtml = `
            <div class="cr-modal-footer-left">${deleteBtnHtml}</div>
            <div class="cr-modal-footer-right">
                <button type="button" class="cr-btn cr-btn-ghost" id="cr-page-cancel-btn">${esc(tr('room_page_cancel', 'Cancel'))}</button>
                <button type="button" class="cr-btn cr-btn-primary" id="cr-page-submit-btn">
                    <i class="fas ${isEdit ? 'fa-check' : 'fa-plus'}"></i>
                    <span>${esc(isEdit ? tr('room_page_save', 'Save') : tr('room_page_create', 'Create'))}</span>
                </button>
            </div>
        `;

        const modal = _createModal(ctx, 'page', titleHtml, bodyHtml, footerHtml, 'cr-modal-page');
        const nameInput = modal.querySelector('#cr-page-name-input');
        const iconGrid = modal.querySelector('#cr-icon-grid');
        const submitBtn = modal.querySelector('#cr-page-submit-btn');
        const cancelBtn = modal.querySelector('#cr-page-cancel-btn');

        setTimeout(() => {
            if (nameInput) {
                nameInput.focus();
                if (isEdit) nameInput.select();
            }
        }, 20);

        iconGrid.addEventListener('click', (e) => {
            const btn = e.target.closest('.cr-icon-option');
            if (!btn) return;
            selectedIcon = btn.dataset.icon;
            iconGrid.querySelectorAll('.cr-icon-option').forEach(b => b.classList.toggle('active', b === btn));
        });

        cancelBtn.addEventListener('click', closeModal);

        const moveOrder = async (delta) => {
            const curPages = ctx.getPages();
            const curIdx = curPages.findIndex(p => p.id === page.id);
            const newIdx = curIdx + delta;
            if (curIdx < 0 || newIdx < 0 || newIdx >= curPages.length) return;
            const order = curPages.map(p => p.id);
            const [moved] = order.splice(curIdx, 1);
            order.splice(newIdx, 0, moved);

            try {
                const resp = await fetch(API.REORDER, {
                    method: 'PATCH',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ order }),
                });
                const data = await resp.json();
                if (data.ok && Array.isArray(data.pages)) {
                    ctx.syncFromServer(data.pages, ctx.getActivePageId(), ctx.getAvailableWidgets());
                    notifyCrossTab('reorder', { order });
                    const updatedPages = ctx.getPages();
                    const updatedIdx = updatedPages.findIndex(p => p.id === page.id);
                    const statusEl = modal.querySelector('#cr-order-status');
                    const leftBtn = modal.querySelector('#cr-order-left');
                    const rightBtn = modal.querySelector('#cr-order-right');
                    if (statusEl) statusEl.textContent = `${updatedIdx + 1} / ${updatedPages.length}`;
                    if (leftBtn) leftBtn.disabled = updatedIdx <= 0;
                    if (rightBtn) rightBtn.disabled = updatedIdx >= updatedPages.length - 1;
                }
            } catch (err) {
                console.warn('[RoomPages] Reorder error:', err);
            }
        };

        const orderLeftBtn = modal.querySelector('#cr-order-left');
        const orderRightBtn = modal.querySelector('#cr-order-right');
        if (orderLeftBtn) orderLeftBtn.addEventListener('click', () => moveOrder(-1));
        if (orderRightBtn) orderRightBtn.addEventListener('click', () => moveOrder(1));

        const delBtn = modal.querySelector('#cr-page-delete-btn');
        const delConfirmBox = modal.querySelector('#cr-delete-confirm');
        const delAbortBtn = modal.querySelector('#cr-delete-abort');
        const delConfirmBtn = modal.querySelector('#cr-delete-confirm-btn');

        if (delBtn && canDelete && delConfirmBox) {
            const showDeleteConfirm = () => {
                delConfirmBox.style.display = 'block';
                delBtn.style.visibility = 'hidden';
            };
            delBtn.addEventListener('click', showDeleteConfirm);
            if (opts && opts.confirmDelete) {
                showDeleteConfirm();
            }
            delAbortBtn.addEventListener('click', () => {
                delConfirmBox.style.display = 'none';
                delBtn.style.visibility = '';
            });
            delConfirmBtn.addEventListener('click', async () => {
                delConfirmBtn.disabled = true;
                try {
                    const resp = await fetch(API.PAGE(page.id), { method: 'DELETE' });
                    const data = await resp.json();
                    if (!data.ok) throw new Error(data.error || 'Delete failed');
                    const nextPageId = (page.id === ctx.getActivePageId()) ? data.fallback_page_id : ctx.getActivePageId();
                    closeModal();
                    ctx.syncFromServer(data.pages, nextPageId, ctx.getAvailableWidgets());
                    notifyCrossTab('delete', { pageId: page.id, fallbackPageId: nextPageId });
                    if (global.controlRoomGrid) {
                        global.controlRoomGrid.refresh({ force: true, pageId: nextPageId });
                    }
                    toast(`"${page.name}" eliminata`, 'info');
                } catch (err) {
                    delConfirmBtn.disabled = false;
                    toast(err.message || 'Errore eliminazione pagina', 'error');
                }
            });
        }

        const doSubmit = async () => {
            const trimmed = (nameInput.value || '').trim();
            if (!trimmed) {
                nameInput.classList.add('cr-input-error');
                nameInput.focus();
                return;
            }
            submitBtn.disabled = true;
            try {
                if (isEdit) {
                    const resp = await fetch(API.PAGE(page.id), {
                        method: 'PATCH',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ name: trimmed, icon: selectedIcon }),
                    });
                    const data = await resp.json();
                    if (!data.ok) throw new Error(data.error || 'Update failed');
                    closeModal();
                    ctx.syncFromServer(data.pages, ctx.getActivePageId(), ctx.getAvailableWidgets());
                    notifyCrossTab('update', { pageId: page.id });
                    if (global.controlRoomGrid) {
                        global.controlRoomGrid.refresh({ force: true, pageId: ctx.getActivePageId() });
                    }
                } else {
                    const resp = await fetch(API.PAGES, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ name: trimmed, icon: selectedIcon }),
                    });
                    const data = await resp.json();
                    if (!data.ok) throw new Error(data.error || 'Create failed');
                    const createdId = data.page ? data.page.id : ctx.getActivePageId();
                    closeModal();
                    ctx.syncFromServer(data.pages, createdId, ctx.getAvailableWidgets());
                    notifyCrossTab('create', { pageId: createdId });
                    if (global.controlRoomGrid) {
                        global.controlRoomGrid.refresh({ force: true, pageId: createdId });
                    }
                    toast(`Pagina "${trimmed}" creata`, 'success');
                }
            } catch (err) {
                submitBtn.disabled = false;
                toast(err.message || 'Errore salvataggio pagina', 'error');
            }
        };

        submitBtn.addEventListener('click', doSubmit);
        nameInput.addEventListener('input', () => nameInput.classList.remove('cr-input-error'));
        nameInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                doSubmit();
            }
        });
    }

    // ── Add / Remove Widgets Picker Modal ─────────────────────────────────────

    function openWidgetPickerModal(ctx) {
        const activePage = ctx.getActivePage();
        if (!activePage) return;
        _widgetFilterQuery = '';
        const availableWidgets = ctx.getAvailableWidgets();

        const titleHtml = `
            <i class="fas ${safeIcon(activePage.icon)}"></i>
            <span>${esc(tr('room_page_widgets_title', 'Widgets on page'))}: <strong>${esc(activePage.name)}</strong></span>
        `;

        const showSearch = availableWidgets.length > 5;
        const bodyHtml = `
            ${showSearch ? `
                <div class="cr-picker-search-wrap">
                    <i class="fas fa-search"></i>
                    <input type="text" id="cr-widget-search" class="cr-input"
                           placeholder="${esc(tr('room_page_widget_search', 'Filter widgets...'))}">
                </div>
            ` : ''}
            <div class="cr-widget-picker-list" id="cr-widget-picker-list"></div>
        `;

        const multiWidgets = (availableWidgets || []).filter(w => w && w.multi_instance);
        const primaryMulti = multiWidgets.find(w => !String(w.extension_id || '').includes('__')) || multiWidgets[0] || null;
        const multiBtnLabel = primaryMulti ? `${primaryMulti.slot_label || primaryMulti.display_name || 'Widget'} Tile` : '';
        const multiBtnIcon = (primaryMulti && primaryMulti.icon) ? primaryMulti.icon : 'fas fa-plus-square';
        const footerHtml = `
            <div class="cr-modal-footer-left" style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                <button type="button" class="cr-btn cr-btn-link" id="cr-open-hub-widgets">
                    <i class="fas fa-external-link-alt"></i>
                    <span>${esc(tr('room_page_manage_hub', 'Manage all widgets in Central Hub'))}</span>
                </button>
                ${primaryMulti ? `
                <button type="button" class="cr-btn" id="cr-add-multi-slot-btn" title="Add an extra independent ${esc(multiBtnLabel)} to this Control Room page">
                    <i class="${esc(multiBtnIcon)}"></i>
                    <span>+ ${esc(multiBtnLabel)}</span>
                </button>` : ''}
            </div>
            <div class="cr-modal-footer-right">
                <button type="button" class="cr-btn cr-btn-primary" id="cr-picker-done">${esc(tr('room_close', 'Close'))}</button>
            </div>
        `;

        const modal = _createModal(ctx, 'widgets', titleHtml, bodyHtml, footerHtml, 'cr-modal-widgets');

        const searchEl = modal.querySelector('#cr-widget-search');
        if (searchEl) {
            searchEl.addEventListener('input', () => {
                _widgetFilterQuery = (searchEl.value || '').trim().toLowerCase();
                renderWidgetPickerList(ctx);
            });
            setTimeout(() => searchEl.focus(), 20);
        }

        const doneBtn = modal.querySelector('#cr-picker-done');
        if (doneBtn) doneBtn.addEventListener('click', closeModal);

        const hubBtn = modal.querySelector('#cr-open-hub-widgets');
        if (hubBtn) {
            hubBtn.addEventListener('click', () => {
                closeModal();
                if (typeof global.hecosOpenConfig === 'function') {
                    global.hecosOpenConfig('#widgets');
                } else {
                    window.open('/hecos/config/ui#widgets', '_blank', 'noopener');
                }
            });
        }

        const multiSlotBtn = modal.querySelector('#cr-add-multi-slot-btn');
        if (multiSlotBtn && primaryMulti) {
            multiSlotBtn.addEventListener('click', async () => {
                const curPage = ctx.getActivePage();
                if (!curPage) return;
                multiSlotBtn.disabled = true;
                try {
                    const baseId = String(primaryMulti.extension_id).split('__')[0];
                    const slotPrefix = String(primaryMulti.slot_prefix || 'slot').replace(/[^a-z0-9_-]/gi, '') || 'slot';
                    const codePrefix = String(primaryMulti.slot_code_prefix || 'SLOT').toUpperCase();
                    const slotLabel = String(primaryMulti.slot_label || primaryMulti.display_name || 'Slot');
                    const isSlotForBase = (wid) => wid === baseId || String(wid).startsWith(`${baseId}__`);
                    const allSlotIds = new Set();
                    (ctx.getPages() || []).forEach(p => {
                        (p.widgets || []).forEach(w => {
                            if (isSlotForBase(w)) allSlotIds.add(w);
                        });
                    });
                    (ctx.getAvailableWidgets() || []).forEach(w => {
                        const eid = w && w.extension_id;
                        if (isSlotForBase(eid)) allSlotIds.add(eid);
                    });

                    const slotRx = new RegExp(`^${baseId}__${slotPrefix}[_-]?(\\d+)`, 'i');
                    let maxNum = 1;
                    allSlotIds.forEach(eid => {
                        if (eid === baseId) {
                            maxNum = Math.max(maxNum, 1);
                            return;
                        }
                        const m = String(eid).match(slotRx);
                        if (m) maxNum = Math.max(maxNum, parseInt(m[1], 10) || 1);
                    });

                    let nextNum = Math.max(2, maxNum + 1);
                    while (allSlotIds.has(`${baseId}__${slotPrefix}_${nextNum}`)) {
                        nextNum += 1;
                    }
                    const slotId = `${baseId}__${slotPrefix}_${nextNum}`;
                    const defaultSlotName = `${slotLabel} ${nextNum}`;

                    const resp = await fetch(`/api/widgets/${encodeURIComponent(slotId)}/room_visible`, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ visible: true, page_id: curPage.id }),
                    });
                    const data = await resp.json();
                    if (!data.ok) throw new Error(data.error || 'Failed adding tile');
                    await fetch(`/api/widgets/${encodeURIComponent(slotId)}/room_name`, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ display_name: defaultSlotName, cam_number: nextNum }),
                    }).catch(() => {});
                    closeModal();
                    if (global.controlRoomGrid) {
                        await global.controlRoomGrid.refresh({ force: true, pageId: curPage.id });
                    }
                    notifyCrossTab('update', { pageId: curPage.id });
                    toast(`Added ${codePrefix}-${String(nextNum).padStart(2, '0')} (${defaultSlotName}) — click its name at the top to rename anytime.`, 'success');
                } catch (err) {
                    toast(err.message || 'Errore aggiunta tile', 'error');
                    multiSlotBtn.disabled = false;
                }
            });
        }

        const listEl = modal.querySelector('#cr-widget-picker-list');
        if (listEl) {
            listEl.addEventListener('click', async (e) => {
                const row = e.target.closest('.cr-picker-row');
                if (!row || row.dataset.busy === '1') return;
                const wid = row.dataset.widgetId;
                const isOnPage = row.dataset.onPage === '1';
                const currentPage = ctx.getActivePage();
                if (!wid || !currentPage) return;

                row.dataset.busy = '1';
                row.classList.add('busy');

                try {
                    const payload = isOnPage ? { remove_widget: wid } : { add_widget: wid };
                    const resp = await fetch(API.PAGE(currentPage.id), {
                        method: 'PATCH',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify(payload),
                    });
                    const data = await resp.json();
                    if (!data.ok) throw new Error(data.error || 'Toggle failed');

                    ctx.syncFromServer(data.pages, currentPage.id, ctx.getAvailableWidgets());
                    notifyCrossTab('widgets', { pageId: currentPage.id, widgetId: wid });
                    if (global.controlRoomGrid) {
                        global.controlRoomGrid.refresh({ force: true, pageId: currentPage.id });
                    }
                } catch (err) {
                    toast(err.message || 'Errore aggiornamento widget', 'error');
                } finally {
                    row.dataset.busy = '0';
                    row.classList.remove('busy');
                }
            });
        }

        renderWidgetPickerList(ctx);
    }

    function renderWidgetPickerList(ctx) {
        if (!_activeModal || _activeModalType !== 'widgets') return;
        const listEl = _activeModal.querySelector('#cr-widget-picker-list');
        const activePage = ctx.getActivePage();
        if (!listEl || !activePage) return;

        const pages = ctx.getPages();
        const availableWidgets = ctx.getAvailableWidgets();
        const onPageSet = new Set(activePage.widgets || []);
        const pageNameById = new Map(pages.map(p => [p.id, p.name]));

        const filtered = availableWidgets.filter(w => {
            if (!_widgetFilterQuery) return true;
            const dName = tr(w.display_name, w.display_name).toLowerCase();
            const dDesc = tr(w.description, w.description).toLowerCase();
            return dName.includes(_widgetFilterQuery)
                || w.extension_id.toLowerCase().includes(_widgetFilterQuery)
                || dDesc.includes(_widgetFilterQuery);
        });

        if (!filtered.length) {
            listEl.innerHTML = `<div class="cr-picker-empty"><i class="fas fa-cubes"></i><span>Nessun widget disponibile</span></div>`;
            return;
        }

        const addedLbl = tr('room_page_widget_added', 'Added');
        const addLbl = tr('room_page_widget_add', 'Add');
        const sidebarLbl = tr('room_page_in_sidebar', 'In sidebar');

        listEl.innerHTML = filtered.map(w => {
            const onPage = onPageSet.has(w.extension_id);
            const displayName = tr(w.display_name, w.display_name || w.extension_id);
            const desc = tr(w.description, w.description || '');
            const otherPages = pages
                .filter(p => p.id !== activePage.id && Array.isArray(p.widgets) && p.widgets.includes(w.extension_id))
                .map(p => pageNameById.get(p.id))
                .filter(Boolean);

            const badges = [];
            if (w.visible && !onPage) {
                badges.push(`<span class="cr-picker-badge cr-picker-badge-muted"><i class="fas fa-columns"></i> ${esc(sidebarLbl)}</span>`);
            }
            otherPages.slice(0, 2).forEach(pn => {
                badges.push(`<span class="cr-picker-badge">${esc(pn)}</span>`);
            });
            if (otherPages.length > 2) {
                badges.push(`<span class="cr-picker-badge">+${otherPages.length - 2}</span>`);
            }

            return `
                <div class="cr-picker-row${onPage ? ' is-added' : ''}"
                     role="button" tabindex="0"
                     data-widget-id="${esc(w.extension_id)}"
                     data-on-page="${onPage ? '1' : '0'}">
                    <div class="cr-picker-info">
                        <div class="cr-picker-name-row">
                            <span class="cr-picker-name">${esc(displayName)}</span>
                            ${badges.join('')}
                        </div>
                        ${desc ? `<div class="cr-picker-desc">${esc(desc)}</div>` : ''}
                    </div>
                    <span class="cr-picker-toggle-pill${onPage ? ' active' : ''}">
                        <i class="fas ${onPage ? 'fa-check' : 'fa-plus'}"></i>
                        <span>${esc(onPage ? addedLbl : addLbl)}</span>
                    </span>
                </div>
            `;
        }).join('');
    }

    global._CRPagesModals = {
        API,
        PAGE_ICONS,
        tr,
        esc,
        safeIcon,
        toast,
        notifyCrossTab,
        hideTooltips,
        openPageModal,
        openWidgetPickerModal,
        renderWidgetPickerList,
        closeModal,
        hasOpenModal: () => Boolean(_activeModal),
        getActiveModalType: () => _activeModalType,
    };
})(window);
