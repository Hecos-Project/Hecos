/* hks_system_actions.js — System UI, Escape Priority & Focus Actions for HKS */
(function () {
    'use strict';

    window._HKS_SYSTEM_ACTIONS = [
        // ── SYSTEM UI ─────────────────────────────────────────────────────────

        {
            id: 'ui.fullscreen',
            label: 'Toggle Fullscreen',
            icon: 'fas fa-expand',
            category: 'system',
            description: 'Toggle browser fullscreen mode',
            contexts: ['global', 'chat', 'hub', 'home'],
            handler: function() {
                if (!document.fullscreenElement) {
                    document.documentElement.requestFullscreen().catch(err => {
                        console.warn('[HKS] Fullscreen error:', err);
                    });
                } else {
                    document.exitFullscreen().catch(err => {
                        console.warn('[HKS] Exit fullscreen error:', err);
                    });
                }
            }
        },

        {
            id: 'ui.open_hdcs',
            label: 'Command Palette (HDCS)',
            icon: 'fas fa-terminal',
            category: 'system',
            description: 'Open the universal command palette',
            contexts: ['global', 'chat', 'hub', 'home'],
            handler: () => {
                if (window.HecosCmd && typeof window.HecosCmd.toggle === 'function') {
                    window.HecosCmd.toggle();
                } else if (window.HecosCmd && typeof window.HecosCmd.open === 'function') {
                    window.HecosCmd.open();
                }
            }
        },

        {
            id: 'sys.reboot',
            label: 'Reboot System',
            description: 'Reboot Hecos (shows animated overlay while restarting)',
            icon: 'fas fa-power-off',
            category: 'system',
            contexts: ['global', 'chat', 'hub', 'home'],
            handler: () => {
                if (typeof window._hpmDoRestart === 'function') {
                    // Use the full Hecos restart overlay (shows spinner, polls until server is back)
                    window._hpmDoRestart();
                } else {
                    // Fallback: just fire the API if _hpmDoRestart isn't loaded yet
                    fetch('/api/system/reboot', { method: 'POST' }).catch(() => {});
                }
            }
        },

        {
            id: 'sys.panic_stop',
            label: 'Panic Stop / Freeze All',
            description: 'Cut ALL audio (TTS, alarms, SFX), kill active Flows & freeze automations (double-press Esc; press again to resume)',
            icon: 'fas fa-hand',
            category: 'system',
            contexts: ['global', 'chat', 'hub', 'home'],
            handler: async () => {
                if (typeof window.qcTogglePanic === 'function') {
                    window.qcTogglePanic();
                    return;
                }
                try {
                    const sRes = await fetch('/api/system/panic_status', { cache: 'no-store' });
                    const sData = sRes.ok ? await sRes.json() : {};
                    const isFrozen = Boolean(sData && sData.frozen);
                    const url = isFrozen ? '/api/system/panic_resume' : '/api/system/panic_stop';
                    const res = await fetch(url, { method: 'POST' });
                    const data = res.ok ? await res.json() : {};
                    if (!isFrozen && typeof window.companionStopSound === 'function') {
                        window.companionStopSound(true);
                    }
                    if (typeof window.showToast === 'function' && data.ok) {
                        window.showToast(
                            data.frozen
                                ? `PANIC STOP: all audio silenced, ${data.aborted_count || 0} flow(s) killed, automations FROZEN.`
                                : 'Automation Freeze released — Flows & Companion resumed.',
                            data.frozen ? 'warning' : 'success'
                        );
                    }
                } catch (err) {
                    console.warn('[HKS] Panic stop fallback error:', err);
                }
            }
        },


        {
            id: 'ui.show_cheatsheet',
            label: 'Show Shortcuts Cheatsheet',
            icon: 'fas fa-question-circle',
            category: 'system',
            description: 'Display the keyboard shortcuts HUD overlay',
            contexts: ['global', 'chat', 'hub', 'home'],
            handler: function() {
                if (window.HKS_OVERLAY && typeof window.HKS_OVERLAY.toggle === 'function') {
                    window.HKS_OVERLAY.toggle();
                }
            }
        },

        {
            id: 'ui.close_modal',
            label: 'Close Panel / Modal / Stop',
            icon: 'fas fa-times',
            category: 'system',
            description: 'Close active panels/modals, or stop TTS/generation sequentially',
            contexts: ['global', 'chat', 'hub', 'home'],
            handler: function() {
                // ── PRIORITY 1: HKS Overlay (Cheatsheet) ─────────────────────
                if (window.HKS_OVERLAY && window.HKS_OVERLAY.isVisible()) {
                    window.HKS_OVERLAY.hide();
                    return;
                }

                // ── PRIORITY 2: HDCS Spotlight (Command Palette) ─────────────
                if (window.HecosCmd && typeof window.HecosCmd.close === 'function') {
                    const overlay = document.getElementById('hdcs-overlay');
                    if (overlay && overlay.style.display !== 'none') {
                        window.HecosCmd.close();
                        return;
                    }
                }

                // ── PRIORITY 2.2: Chat Search Modal ─────────────────────────
                if (window.HecosChatSearch && typeof window.HecosChatSearch.isOpen === 'function' && window.HecosChatSearch.isOpen()) {
                    window.HecosChatSearch.close();
                    return;
                }

                // ── PRIORITY 2.3: Expanded Control Room Widget Lightbox ─────
                if (
                    document.body.classList.contains('room-has-expanded-widget') &&
                    typeof window._roomGridCollapseAll === 'function'
                ) {
                    window._roomGridCollapseAll();
                    return;
                }

                // ── PRIORITY 2.5: Coding Workspace Modals (Monaco / Source / Runner) ─
                // Handled BEFORE voice/generation stops so Esc closes only the coding modal
                // without interrupting active TTS playback or background Hecos processing.
                if (window._HecosWorkspaceShared && typeof window._HecosWorkspaceShared.closeTopWorkspaceModal === 'function') {
                    if (window._HecosWorkspaceShared.closeTopWorkspaceModal()) {
                        return;
                    }
                } else {
                    const wrMonaco = document.getElementById('wr-monaco-backdrop');
                    if (wrMonaco && wrMonaco.classList.contains('open')) {
                        wrMonaco.classList.remove('open');
                        return;
                    }
                    const wrSource = document.getElementById('wr-source-backdrop');
                    if (wrSource && wrSource.classList.contains('open')) {
                        wrSource.classList.remove('open');
                        return;
                    }
                    const wrModal = document.getElementById('wr-modal-backdrop');
                    if (wrModal && wrModal.classList.contains('open')) {
                        if (window.WorkspaceRunner && typeof window.WorkspaceRunner.closeModal === 'function') {
                            window.WorkspaceRunner.closeModal();
                        } else {
                            wrModal.classList.remove('open');
                        }
                        return;
                    }
                }

                // ── PRIORITY 3: Paste Modal ──────────────────────────────────
                const pasteModal = document.getElementById('paste-modal');
                if (pasteModal && pasteModal.classList.contains('open')) {
                    if (window.closePasteModal) window.closePasteModal();
                    return;
                }

                // ── PRIORITY 4: Document Reader (Voice & Fullscreen Reader) ───
                if (window.DocReader) {
                    // 1. If actively speaking / reading aloud, stop the voice first
                    if (typeof window.DocReader.isReading === 'function' && window.DocReader.isReading()) {
                        window.DocReader.stop();
                        if (window.showToast) window.showToast('🔇 Document Reader voice stopped', 'info');
                        return;
                    }
                    // 2. If the Document Reader overlay is open (and not reading), close it
                    const docReaderOverlay = document.getElementById('docreader-overlay');
                    if (docReaderOverlay && docReaderOverlay.classList.contains('active')) {
                        if (typeof window.DocReader.close === 'function') {
                            window.DocReader.close();
                            return;
                        }
                    }
                }

                // ── PRIORITY 5: Doc Preview ──────────────────────────────────
                const docModal = document.getElementById('doc-preview-modal');
                if (docModal && docModal.classList.contains('active')) {
                    if (window.closeDocPreview) window.closeDocPreview();
                    return;
                }

                // ── PRIORITY 6: Chat PDF/HTML Preview Zoom ────────────────────
                const expandedPreview = document.querySelector('.chat-pdf-preview.expanded, .chat-html-preview.expanded');
                if (expandedPreview) {
                    if (typeof window.togglePdfPreviewZoom === 'function') {
                        window.togglePdfPreviewZoom(expandedPreview.id);
                        return;
                    }
                }

                // ── PRIORITY 7: Chat Image Lightbox ──────────────────────────
                const lightbox = document.getElementById('img-lightbox');
                if (lightbox && lightbox.classList.contains('open')) {
                    lightbox.classList.remove('open');
                    return;
                }

                // ── PRIORITY 8: Chat Image Gallery ───────────────────────────
                const gallery = document.getElementById('hg-gallery-modal');
                if (gallery && gallery.classList.contains('open')) {
                    gallery.classList.remove('open');
                    const vid = document.getElementById('hg-gallery-vid');
                    if (vid) vid.pause();
                    return;
                }

                // ── PRIORITY 9: Quick Config / Preset Manager & Generic Panels ───
                const sfPanel = document.getElementById('preset-manager-panel') || document.getElementById('soul-forge-panel');
                if (sfPanel && sfPanel.classList.contains('open')) {
                    const soulMenu = document.getElementById('sf-soul-picker-menu');
                    if (soulMenu && soulMenu.style.display !== 'none') {
                        if (window.sfCloseSoulPicker) window.sfCloseSoulPicker();
                        return;
                    }
                    const modelMenu = document.getElementById('sf-model-picker-menu');
                    if (modelMenu && modelMenu.style.display !== 'none') {
                        if (window.sfCloseModelPicker) window.sfCloseModelPicker();
                        return;
                    }
                    if (window.sfTogglePanel) window.sfTogglePanel(false);
                    return;
                }

                const closeBtns = document.querySelectorAll(
                    '.modal.active .btn-close, .overlay.active .close-btn, ' +
                    '.panel.open .close-btn'
                );
                
                for (let i = 0; i < closeBtns.length; i++) {
                    const btn = closeBtns[i];
                    const rect = btn.getBoundingClientRect();
                    if (rect.width > 0 && rect.height > 0) {
                        btn.click();
                        return;
                    }
                }
                
                // ── PRIORITY 10: Stop active generation (and any companion/TTS chime) together ──
                const hasActiveGeneration = Boolean(
                    window.isStreaming ||
                    window._liveBackendAiBubble ||
                    (typeof window.hasActiveChatStreams === 'function' && window.hasActiveChatStreams()) ||
                    (window.HecosChatStatus && typeof window.HecosChatStatus.hasActiveStream === 'function' && window.HecosChatStatus.hasActiveStream())
                );
                if (hasActiveGeneration) {
                    if (window.DocReader && typeof window.DocReader.isReading === 'function' && window.DocReader.isReading()) {
                        window.DocReader.stop();
                    }
                    if (typeof window.stopTTS === 'function') {
                        window.stopTTS();
                    }
                    if (typeof window.abortWebAudioTranscription === 'function') {
                        window.abortWebAudioTranscription('user_esc');
                    }
                    if (typeof window.stopGeneration === 'function' && window.stopGeneration()) {
                        if (window.showToast) window.showToast('⛔ Generation stopped', 'info');
                        return;
                    }
                }

                // ── PRIORITY 10.2: Stop TTS Audio (when no generation is active) ───
                if (window.DocReader && typeof window.DocReader.isReading === 'function' && window.DocReader.isReading()) {
                    window.DocReader.stop();
                    if (window.showToast) window.showToast('🔇 Document Reader voice stopped', 'info');
                    return;
                }

                if (typeof window.stopTTS === 'function') {
                    if (window.stopTTS()) {
                        if (window.showToast) window.showToast('🔇 TTS stopped', 'info');
                        return;
                    }
                }

                // ── PRIORITY 10.5: Stop active voice recording / STT transcription ──
                if (typeof window.abortWebAudioTranscription === 'function' && window.abortWebAudioTranscription('user_esc')) {
                    if (window.showToast) window.showToast('⛔ Voice transcription cancelled', 'info');
                    return;
                }

                // ── PRIORITY 11: Stop LLM Generation (fallback) ──────────────────
                if (typeof window.stopGeneration === 'function') {
                    if (window.stopGeneration()) {
                        if (window.showToast) window.showToast('⛔ Generation stopped', 'info');
                        return;
                    }
                }

                // LAST RESORT: Dispatch generic Escape event if nothing was handled
                document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
            }
        },

        // ── FOCUS CYCLING ─────────────────────────────────────────────────────

        {
            id: 'focus.next',
            label: 'Focus Next Area (Tab cycle)',
            icon: 'fas fa-arrow-right',
            category: 'navigation',
            description: 'Move focus to the next main UI area',
            contexts: ['global', 'chat', 'hub', 'home'],
            handler: function() {
                if (window.HKS) window.HKS.cycleFocus(false);
            }
        },

        {
            id: 'focus.prev',
            label: 'Focus Previous Area (Tab cycle)',
            icon: 'fas fa-arrow-left',
            category: 'navigation',
            description: 'Move focus to the previous main UI area',
            contexts: ['global', 'chat', 'hub', 'home'],
            handler: function() {
                if (window.HKS) window.HKS.cycleFocus(true);
            }
        }
    ];
})();
