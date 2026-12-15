/**
 * hks_actions.js — Hecos Keyboard Shortcuts Action Registry
 * ─────────────────────────────────────────────────────────────────────────────
 * Defines all available actions that can be bound to keyboard shortcuts.
 * Each action has a unique ID, metadata (label, icon, category), and a handler.
 *
 * This module registers all handlers with the HKS core engine and exposes
 * the action catalog via window.HKS_ACTIONS for the control panel UI.
 *
 * Dependencies: hks_core.js (must be loaded first)
 * ─────────────────────────────────────────────────────────────────────────────
 */

(function () {
    'use strict';

    // ── Action Catalog ────────────────────────────────────────────────────────
    // Each action: { id, label, icon, category, description, contexts, handler }

    const ACTIONS = [

        // ── NAVIGATION ────────────────────────────────────────────────────────

        {
            id: 'nav.chat',
            label: 'Open Chat',
            icon: 'fas fa-comment-dots',
            category: 'navigation',
            description: 'Navigate to the Chat interface',
            contexts: ['global', 'hub', 'home'],
            handler: function() {
                window.open('/chat', '_blank', 'noopener');
            }
        },

        {
            id: 'nav.home',
            label: 'Open Control Room',
            icon: 'fas fa-th-large',
            category: 'navigation',
            description: 'Navigate to the Control Room dashboard',
            contexts: ['global', 'chat', 'hub'],
            handler: function() {
                window.open('/', '_blank', 'noopener');
            }
        },

        {
            id: 'chat.toggle_thinking',
            label: 'Toggle AI Thinking Box',
            description: 'Open or close all AI reasoning blocks',
            icon: 'fas fa-lightbulb',
            category: 'chat',
            contexts: ['chat'],
            handler: () => {
                // Find all think buttons and click the first one we find to trigger the global sync logic
                const thinkBtns = document.querySelectorAll('.think-btn');
                if (thinkBtns.length > 0) {
                    thinkBtns[0].click();
                } else {
                    // Fallback if no buttons exist but we want to toggle the default state for future messages
                    const isDefaultCollapsed = window.HecosReasoningCollapsed !== undefined ? window.HecosReasoningCollapsed : true;
                    const isExpandedState = window._sessionThinkExpanded !== undefined ? window._sessionThinkExpanded : !isDefaultCollapsed;
                    window._sessionThinkExpanded = !isExpandedState;
                    if (window.showToast) window.showToast(window._sessionThinkExpanded ? '💡 AI Thinking: Auto-Expand' : '💡 AI Thinking: Auto-Collapse');
                }
            }
        },

        {
            id: 'vision.instant_read',
            label: 'Instant Optical Read',
            icon: 'fas fa-crosshairs',
            category: 'chat',
            description: 'Stop active responses, capture a camera frame, and inspect visible text or objects immediately',
            contexts: ['global', 'chat', 'hub', 'home'],
            handler: function () {
                if (typeof window.triggerInstantVisionRead === 'function') {
                    window.triggerInstantVisionRead();
                } else {
                    fetch('/api/ext/vision_core/instant-read', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }).catch(() => {});
                }
            }
        },

        {
            id: 'vision.toggle_live',
            label: 'Toggle Continuous Live Vision',
            icon: 'fas fa-eye',
            category: 'chat',
            description: 'Turn Continuous Live Vision Watcher ON or OFF',
            contexts: ['global', 'chat', 'hub', 'home'],
            handler: function () {
                if (typeof window.toggleLiveVision === 'function') {
                    window.toggleLiveVision();
                } else {
                    fetch('/api/ext/vision_core/live/toggle', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ open_shutter: true }),
                    }).then(r => r.json()).then((data) => {
                        if (typeof window.showToast === 'function' && data && data.ok) {
                            window.showToast(data.enabled ? '👁️ Continuous Live Vision ON' : '👁️ Continuous Live Vision OFF', 3000, data.enabled ? 'success' : 'info');
                        }
                    }).catch(() => {});
                }
            }
        },

        {
            id: 'ui.global_defaults',
            label: 'Preset Manager',
            description: 'Open or close the unified Preset Manager panel',
            icon: 'fas fa-sliders-h',
            category: 'chat',
            contexts: ['global', 'chat', 'hub', 'home'],
            handler: () => {
                if (window.sfTogglePanel) {
                    window.sfTogglePanel();
                } else {
                    console.log("Preset Manager panel not available in this context.");
                }
            }
        },

        {
            id: 'nav.voice',
            label: 'Open Voice Settings',
            description: 'Navigate to Voice Engine Settings',
            icon: 'fas fa-volume-up',
            category: 'navigation',
            contexts: ['global', 'chat', 'hub', 'home'],
            handler: () => {
                if (typeof window.showTab === 'function') {
                    window.showTab('voice');
                } else if (typeof window.hecosOpenConfig === 'function') {
                    window.hecosOpenConfig('#voice');
                } else {
                    window.open('/hecos/config/ui#voice', '_blank', 'noopener');
                }
            }
        },

        {
            id: 'nav.packages',
            label: 'Module Manager',
            icon: 'fas fa-cube',
            category: 'navigation',
            description: 'Open the Hecos Package Manager directly',
            contexts: ['global', 'chat', 'hub', 'home'],
            handler: function() {
                const ctx = window.HKS ? window.HKS.getContext() : 'global';
                if (ctx === 'hub' || typeof window.showTab === 'function') {
                    window.showTab('packages');
                } else if (typeof window.hecosOpenConfig === 'function') {
                    window.hecosOpenConfig('#packages');
                } else {
                    window.open('/hecos/config/ui#packages', '_blank', 'noopener');
                }
            }
        },

        {
            id: 'nav.drive',
            label: 'Open Drive',
            icon: 'fas fa-hdd',
            category: 'navigation',
            description: 'Open Hecos Drive (if installed)',
            contexts: ['global', 'chat', 'hub', 'home'],
            handler: function() {
                window.open('/drive', '_blank', 'noopener');
            }
        },

        {
            id: 'nav.flows',
            label: 'Open Flows',
            icon: 'fas fa-project-diagram',
            category: 'navigation',
            description: 'Open Hecos Flows (if installed)',
            contexts: ['global', 'chat', 'hub', 'home'],
            handler: function() {
                window.open('/flows', '_blank', 'noopener');
            }
        },

        {
            id: 'nav.shortcuts',
            label: 'Keyboard Shortcuts Panel',
            icon: 'fas fa-keyboard',
            category: 'navigation',
            description: 'Open the Keyboard Shortcuts control panel',
            contexts: ['global', 'chat', 'hub', 'home'],
            handler: function() {
                const ctx = window.HKS ? window.HKS.getContext() : 'global';
                if (ctx === 'hub' || typeof window.showTab === 'function') {
                    window.showTab('shortcuts');
                } else if (typeof window.hecosOpenConfig === 'function') {
                    window.hecosOpenConfig('#shortcuts');
                } else {
                    window.open('/hecos/config/ui#shortcuts', '_blank', 'noopener');
                }
            }
        },

        // ── CHAT UI ───────────────────────────────────────────────────────────

        {
            id: 'ui.toggle_room',
            label: 'Toggle Room Panel',
            icon: 'fas fa-sidebar',
            category: 'chat',
            description: 'Show/hide the detachable Control Room panel in Chat',
            contexts: ['chat'],
            handler: function() {
                // Try control_room.js API first
                if (typeof window.controlRoom !== 'undefined' && typeof window.controlRoom.toggle === 'function') {
                    window.controlRoom.toggle();
                    return;
                }
                // Fallback: click the room toggle button
                const btn = document.getElementById('room-toggle-btn') ||
                            document.querySelector('[data-action="toggle-room"]') ||
                            document.querySelector('.room-toggle-btn');
                if (btn) btn.click();
            }
        },

        {
            id: 'ui.toggle_sidebar',
            label: 'Toggle Chat Sidebar',
            icon: 'fas fa-bars',
            category: 'chat',
            description: 'Show/hide the chat history sidebar',
            contexts: ['chat'],
            handler: function() {
                const sidebar = document.getElementById('sidebar');
                if (!sidebar) return;
                sidebar.classList.toggle('open');
                // Also handle mobile overlay
                const overlay = document.getElementById('mobile-overlay');
                if (overlay) overlay.classList.toggle('active', sidebar.classList.contains('open'));
            }
        },

        {
            id: 'ui.toggle_mic',
            label: 'Toggle Microphone',
            description: 'Turn the microphone on or off (WebRTC/Chat)',
            icon: 'fas fa-microphone',
            category: 'chat',
            contexts: ['chat'],
            handler: () => {
                const btn = document.getElementById('mic-btn') || document.querySelector('.mic-btn');
                if (btn) btn.click();
                else console.log('[HKS] Mic toggle requested, but button not found.');
            }
        },

        {
            id: 'ui.toggle_voice',
            label: 'Toggle Voice Output',
            description: 'Turn TTS voice output on or off',
            icon: 'fas fa-volume-up',
            category: 'chat',
            contexts: ['chat'],
            handler: () => {
                const btn = document.getElementById('voice-output-btn');
                if (btn) btn.click();
            }
        },

        {
            id: 'ui.toggle_ptt',
            label: 'Toggle Push To Talk Mode',
            description: 'Enable or disable PTT mode',
            icon: 'fas fa-headset',
            category: 'chat',
            contexts: ['chat'],
            handler: () => {
                const btn = document.getElementById('ptt-mode-btn');
                if (btn) btn.click();
            }
        },

        {
            id: 'ui.ptt_trigger',
            label: 'Push To Talk (Hold)',
            description: 'Hold Ctrl+Shift to talk (while PTT is enabled)',
            icon: 'fas fa-walkie-talkie',
            category: 'chat',
            contexts: ['chat'],
            handler: () => {
                // Handled implicitly via keydown/keyup events in chat.js
                // This entry is mostly to show it in the Cheatsheet HUD
                console.log('[HKS] PTT key combo pressed.');
            }
        },

        {
            id: 'ui.new_chat',
            label: 'New Conversation',
            icon: 'fas fa-plus',
            category: 'chat',
            description: 'Start a fresh conversation',
            contexts: ['chat'],
            handler: function() {
                if (typeof window.newChat === 'function') {
                    window.newChat();
                    return;
                }
                const btn = document.getElementById('new-chat-btn') ||
                            document.querySelector('[data-action="new-chat"]') ||
                            document.querySelector('.new-chat-btn');
                if (btn) btn.click();
            }
        },

        {
            id: 'ui.chat_search',
            label: 'Search Conversations',
            icon: 'fas fa-search',
            category: 'chat',
            description: 'Open or close the conversation search modal',
            contexts: ['chat'],
            handler: function() {
                if (window.HecosChatSearch && typeof window.HecosChatSearch.toggle === 'function') {
                    window.HecosChatSearch.toggle();
                    return;
                }
                const btn = document.getElementById('cs-sidebar-search-btn');
                if (btn) btn.click();
            }
        },

        {
            id: 'ui.focus_input',
            label: 'Focus Chat Input',
            icon: 'fas fa-keyboard',
            category: 'chat',
            description: 'Move keyboard focus to the chat input field',
            contexts: ['chat'],
            handler: function() {
                const input = document.getElementById('user-input') ||
                              document.querySelector('textarea.chat-input') ||
                              document.querySelector('#chat-input');
                if (input) {
                    input.focus();
                    input.setSelectionRange(input.value.length, input.value.length);
                }
            }
        },

        {
            id: 'ui.toggle_history',
            label: 'Toggle History Panel',
            icon: 'fas fa-history',
            category: 'chat',
            description: 'Show/hide the chat history panel',
            contexts: ['chat'],
            handler: function() {
                const panel = document.getElementById('chat-history-panel') ||
                              document.querySelector('.chat-history-panel');
                if (panel) {
                    panel.classList.toggle('open');
                    panel.classList.toggle('visible');
                } else {
                    // Try history toggle button
                    const btn = document.getElementById('history-panel-toggle') ||
                                document.querySelector('[data-action="toggle-history"]');
                    if (btn) btn.click();
                }
            }
        },

        {
            id: 'ui.copy_last',
            label: 'Copy Last AI Response',
            icon: 'fas fa-copy',
            category: 'chat',
            description: 'Copy the most recent AI response to clipboard',
            contexts: ['chat'],
            handler: function() {
                // Find the last AI bubble
                const aiMessages = document.querySelectorAll('.message-bubble.ai, .bubble-ai, [data-role="ai"]');
                if (aiMessages.length === 0) return;
                const last = aiMessages[aiMessages.length - 1];
                const text = last.innerText || last.textContent || '';
                if (text) {
                    navigator.clipboard.writeText(text.trim()).then(() => {
                        if (typeof window.showToast === 'function') {
                            window.showToast('Last response copied!', 'success');
                        }
                    }).catch(() => {
                        if (typeof window.showToast === 'function') {
                            window.showToast('Could not copy', 'error');
                        }
                    });
                }
            }
        },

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
                
                // ── PRIORITY 10: Stop TTS Audio (if playing) ──────────────────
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

                // ── PRIORITY 11: Stop LLM Generation (if active) ─────────────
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

    // ── Registration ──────────────────────────────────────────────────────────

    function _registerAll() {
        if (!window.HKS) {
            console.error('[HKS Actions] HKS core not loaded! Cannot register actions.');
            return;
        }
        ACTIONS.forEach(action => {
            window.HKS.register(action.id, action.handler, { contexts: action.contexts });
        });
        console.log(`[HKS Actions] Registered ${ACTIONS.length} actions.`);
    }

    // ── Public API ────────────────────────────────────────────────────────────

    window.HKS_ACTIONS = {
        /**
         * Get all available actions as an array (for the UI).
         */
        getAll() { return ACTIONS; },

        /**
         * Get actions grouped by category.
         */
        getByCategory() {
            const groups = {};
            ACTIONS.forEach(a => {
                if (!groups[a.category]) groups[a.category] = [];
                groups[a.category].push(a);
            });
            return groups;
        },

        /**
         * Find action by ID.
         */
        find(id) { return ACTIONS.find(a => a.id === id) || null; },

        /**
         * Category display names and order.
         */
        CATEGORIES: {
            navigation: { order: 1, label: 'Navigation', icon: 'fas fa-compass' },
            chat:       { order: 2, label: 'Chat & Voice', icon: 'fas fa-comments' },
            system:     { order: 3, label: 'System',     icon: 'fas fa-cogs' }
        }
    };

    // Register after core is ready
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', _registerAll);
    } else {
        _registerAll();
    }

})();
