/**
 * Hecos Control Room — Card Chrome Move/Copy Widget Popover
 * control_room_pages_popover.js
 */
(function (global) {
    'use strict';

    let _activePopover = null;
    let _activePopoverBtn = null;
    let _popoverCloseHandler = null;

    function closePopover() {
        if (_activePopover) {
            _activePopover.remove();
            _activePopover = null;
        }
        if (_activePopoverBtn) {
            _activePopoverBtn.classList.remove('active');
            _activePopoverBtn = null;
        }
        if (_popoverCloseHandler) {
            document.removeEventListener('mousedown', _popoverCloseHandler);
            _popoverCloseHandler = null;
        }
    }

    function openMoveWidgetMenu(ctx, event, extId, btnEl) {
        const UI = global._CRPagesModals;
        if (!UI) return;
        if (event) event.stopPropagation();
        UI.hideTooltips();

        if (_activePopover && _activePopoverBtn === btnEl) {
            closePopover();
            return;
        }
        closePopover();

        const currentPage = ctx.getActivePage();
        if (!currentPage) return;
        const pages = ctx.getPages();
        const otherPages = pages.filter(p => p.id !== currentPage.id);

        const pop = document.createElement('div');
        pop.className = 'cr-move-popover';

        if (!otherPages.length) {
            pop.innerHTML = `
                <div class="cr-move-popover-header">${UI.esc(UI.tr('room_page_move_widget', 'Move or copy to another page'))}</div>
                <div class="cr-move-popover-empty">${UI.esc(UI.tr('room_page_no_other_pages', 'Create another page to move this widget'))}</div>
                <button type="button" class="cr-move-create-btn">
                    <i class="fas fa-plus"></i><span>${UI.esc(UI.tr('room_page_new', 'New Page'))}</span>
                </button>
            `;
            pop.querySelector('.cr-move-create-btn').addEventListener('click', () => {
                closePopover();
                UI.openPageModal(ctx, null);
            });
        } else {
            const moveLbl = UI.tr('room_page_move_to', 'Move to');
            const copyLbl = UI.tr('room_page_copy_to', 'Also show on this page');
            const rowsHtml = otherPages.map(p => {
                const alreadyThere = Array.isArray(p.widgets) && p.widgets.includes(extId);
                return `
                    <div class="cr-move-row">
                        <button type="button" class="cr-move-target-btn" data-target-id="${UI.esc(p.id)}"
                                title="${UI.esc(`${moveLbl} ${p.name}`)}">
                            <i class="fas ${UI.safeIcon(p.icon)}"></i>
                            <span class="cr-move-target-name">${UI.esc(p.name)}</span>
                        </button>
                        <button type="button" class="cr-copy-target-btn${alreadyThere ? ' is-present' : ''}"
                                data-target-id="${UI.esc(p.id)}"
                                ${alreadyThere ? 'disabled' : ''}
                                title="${UI.esc(alreadyThere ? UI.tr('room_page_widget_added', 'Added') : copyLbl)}">
                            <i class="fas ${alreadyThere ? 'fa-check' : 'fa-copy'}"></i>
                        </button>
                    </div>
                `;
            }).join('');

            pop.innerHTML = `
                <div class="cr-move-popover-header">${UI.esc(moveLbl)}…</div>
                <div class="cr-move-list">${rowsHtml}</div>
            `;

            pop.addEventListener('click', async (e) => {
                const moveBtn = e.target.closest('.cr-move-target-btn');
                const copyBtn = e.target.closest('.cr-copy-target-btn');
                if (!moveBtn && !copyBtn) return;

                const isCopy = Boolean(copyBtn);
                const targetId = (moveBtn || copyBtn).dataset.targetId;
                const targetPage = pages.find(p => p.id === targetId);
                if (!targetId) return;

                try {
                    const resp = await fetch(UI.API.MOVE_WIDGET(currentPage.id), {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ ext_id: extId, target_page_id: targetId, copy: isCopy }),
                    });
                    const data = await resp.json();
                    if (!data.ok) throw new Error(data.error || 'Operation failed');

                    closePopover();
                    ctx.syncFromServer(data.pages, currentPage.id, ctx.getAvailableWidgets());
                    UI.notifyCrossTab('move_widget', { from: currentPage.id, to: targetId, extId, copy: isCopy });
                    if (global.controlRoomGrid) {
                        global.controlRoomGrid.refresh({ force: true, pageId: currentPage.id });
                    }
                    if (targetPage) {
                        UI.toast(
                            isCopy
                                ? `Widget aggiunto anche a "${targetPage.name}"`
                                : `Widget spostato in "${targetPage.name}"`,
                            'info'
                        );
                    }
                } catch (err) {
                    UI.toast(err.message || 'Errore spostamento widget', 'error');
                }
            });
        }

        document.body.appendChild(pop);
        _activePopover = pop;
        _activePopoverBtn = btnEl || null;
        if (btnEl) btnEl.classList.add('active');

        const rect = btnEl ? btnEl.getBoundingClientRect() : { bottom: 80, left: 80, right: 100 };
        const popW = pop.offsetWidth || 210;
        const popH = pop.offsetHeight || 140;
        const top = (rect.bottom + 6 + popH > window.innerHeight - 10)
            ? Math.max(10, rect.top - popH - 6)
            : (rect.bottom + 6);
        const left = Math.max(10, Math.min(window.innerWidth - popW - 10, rect.right - popW));
        pop.style.top = `${top}px`;
        pop.style.left = `${left}px`;

        _popoverCloseHandler = (ev) => {
            if (!pop.contains(ev.target) && ev.target !== btnEl && (!btnEl || !btnEl.contains(ev.target))) {
                closePopover();
            }
        };
        setTimeout(() => document.addEventListener('mousedown', _popoverCloseHandler), 10);
    }

    global._CRPagesPopover = {
        closePopover,
        openMoveWidgetMenu,
        hasOpenPopover: () => Boolean(_activePopover),
    };
})(window);
