/* webcam_feed/static/js/wf_capture.js
 * Vision Core frame relay, JPEG snapshot capture, PiP preview, and chat delivery.
 */
(function () {
    'use strict';

    window.WebcamFeedCaptureMixin = {
        captureFrameB64 () {
            const el = this._getActiveVisualEl ? this._getActiveVisualEl() : this.$('webcam-feed-video');
            if (!this.isLive || !el) return null;
            const isVideo = (el.tagName === 'VIDEO');
            if (isVideo && (!el.srcObject || el.readyState < 2)) return null;
            const vw = isVideo ? (el.videoWidth || 640) : (el.naturalWidth || 640);
            const vh = isVideo ? (el.videoHeight || 480) : (el.naturalHeight || 480);
            if (!vw || !vh) return null;

            const canvas = document.createElement('canvas');
            const prefs = this._capturePrefs || { mode: 'auto_max', width: 3840, height: 2160, quality: 0.90 };
            const capLong = (prefs.mode === 'auto_max') ? 0 : Math.max(prefs.width || 0, prefs.height || 0);
            const scale = capLong > 0 ? Math.min(1, capLong / Math.max(vw, vh)) : 1;
            canvas.width = Math.max(160, Math.round(vw * scale));
            canvas.height = Math.max(120, Math.round(vh * scale));
            canvas.getContext('2d').drawImage(el, 0, 0, canvas.width, canvas.height);
            return canvas.toDataURL('image/jpeg', prefs.quality || 0.90);
        },

        _startVisionRelay () {
            this._stopVisionRelay();
            if (this.activeVisionCamId) return; // Server already owns vcam:* frames natively
            let firstUploaded = false;
            const push = async () => {
                if (!this.isLive || !this.shareVision || this.activeVisionCamId) return false;
                const b64 = this.captureFrameB64();
                if (!b64) return false;
                try {
                    const res = await fetch('/api/ext/vision_core/frame-relay', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ image_b64: b64, source_label: 'Webcam Feed Widget' }),
                    });
                    if (res.ok) firstUploaded = true;
                    return res.ok;
                } catch (_) {
                    return false;
                }
            };
            let warmupTries = 0;
            const warmup = async () => {
                if (!this.isLive || !this.shareVision || this.activeVisionCamId || firstUploaded || warmupTries >= 10) return;
                warmupTries += 1;
                const ok = await push();
                if (!ok) setTimeout(warmup, 250);
            };
            setTimeout(warmup, 120);
            const video = this.$('webcam-feed-video');
            if (video) {
                video.addEventListener('loadeddata', () => { if (!firstUploaded) push(); }, { once: true });
                video.addEventListener('playing', () => { if (!firstUploaded) push(); }, { once: true });
            }
            if (!this._visHandler) {
                this._visHandler = () => {
                    if (!document.hidden && this.isLive && this.shareVision) push();
                };
                document.addEventListener('visibilitychange', this._visHandler);
            }
            this._relayTimer = setInterval(push, 2200);
        },

        _stopVisionRelay () {
            if (this._relayTimer) { clearInterval(this._relayTimer); this._relayTimer = null; }
        },

        _getChatWindow () {
            if (typeof window.handleFiles === 'function') return window;
            try {
                if (window.parent && window.parent !== window && typeof window.parent.handleFiles === 'function') return window.parent;
                if (window.top && window.top !== window && typeof window.top.handleFiles === 'function') return window.top;
                if (window.opener && !window.opener.closed && typeof window.opener.handleFiles === 'function') return window.opener;
            } catch (_) {}
            return null;
        },

        _notify (msg, level = 'info') {
            const chatWin = this._getChatWindow();
            if (chatWin && typeof chatWin.showToast === 'function') {
                chatWin.showToast(msg, 3500, level);
                return;
            }
            try {
                if (window.parent && window.parent !== window && typeof window.parent.showToast === 'function') {
                    window.parent.showToast(msg, 3500, level);
                    return;
                }
                if (window.top && window.top !== window && typeof window.top.showToast === 'function') {
                    window.top.showToast(msg, 3500, level);
                    return;
                }
            } catch (_) {}
            if (typeof window.showToast === 'function') {
                window.showToast(msg, 3500, level);
                return;
            }
            const host = this.$('webcam-feed-widget');
            if (!host) return;
            let bar = this.$('webcam-feed-inline-toast');
            if (!bar) {
                bar = document.createElement('div');
                bar.id = 'webcam-feed-inline-toast';
                bar.style.cssText = 'position:fixed;left:10px;right:10px;bottom:10px;z-index:9999;padding:6px 10px;border-radius:6px;font-size:11px;font-weight:600;background:rgba(15,23,42,0.95);border:1px solid rgba(56,189,248,0.55);color:#e2e8f0;pointer-events:none;box-shadow:0 6px 18px rgba(0,0,0,0.45);';
                host.appendChild(bar);
            }
            bar.style.borderColor = level === 'error' ? 'rgba(248,113,113,0.85)' : (level === 'warning' ? 'rgba(251,191,36,0.85)' : 'rgba(56,189,248,0.65)');
            bar.textContent = String(msg || '');
            bar.style.display = 'block';
            clearTimeout(this._inlineToastTimer);
            this._inlineToastTimer = setTimeout(() => { if (bar) bar.style.display = 'none'; }, 3500);
        },

        _dataUrlToBlob (dataUrl) {
            const parts = String(dataUrl || '').split(',');
            const mimeMatch = parts[0].match(/:(.*?);/);
            const mime = mimeMatch ? mimeMatch[1] : 'image/jpeg';
            const bin = atob(parts[1] || '');
            const arr = new Uint8Array(bin.length);
            for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
            return new Blob([arr], { type: mime });
        },

        _updateCaptureUI () {
            const btnSnap = this.$('webcam-feed-snap-btn');
            const snapLbl = this.$('webcam-feed-snap-label');
            const btnSend = this.$('webcam-feed-send-btn');
            const pip = this.$('webcam-feed-snap-pip');
            const img = this.$('webcam-feed-snap-img');

            if (btnSnap) btnSnap.disabled = !this.isLive || this._sending;
            if (snapLbl) snapLbl.textContent = this._snapshot ? 'Retake' : 'Take Photo';
            if (btnSend) btnSend.disabled = !this._snapshot || this._sending;
            if (pip && img) {
                if (this._snapshot && this._snapshot.dataUrl) {
                    img.src = this._snapshot.dataUrl;
                    pip.classList.add('is-visible');
                } else {
                    img.removeAttribute('src');
                    pip.classList.remove('is-visible');
                }
            }
        },

        _triggerShutterFlash () {
            const flash = this.$('webcam-feed-flash');
            if (!flash) return;
            flash.classList.remove('is-flashing');
            void flash.offsetWidth;
            flash.classList.add('is-flashing');
        },

        _setSendButtonFeedback (state) {
            const btn = this.$('webcam-feed-send-btn');
            const lbl = this.$('webcam-feed-send-label');
            const ico = btn ? btn.querySelector('i') : null;
            if (this._sentResetTimer) {
                clearTimeout(this._sentResetTimer);
                this._sentResetTimer = null;
            }
            if (!btn || !lbl || !ico) return;
            btn.classList.remove('is-sent');
            if (state === 'sending') {
                ico.className = 'fas fa-spinner fa-spin';
                lbl.textContent = 'Sending...';
            } else if (state === 'sent') {
                btn.classList.add('is-sent');
                ico.className = 'fas fa-check';
                lbl.textContent = 'Sent';
                this._sentResetTimer = setTimeout(() => {
                    this._sentResetTimer = null;
                    this._setSendButtonFeedback('idle');
                }, 1400);
            } else {
                ico.className = 'fas fa-paper-plane';
                lbl.textContent = 'Send to Chat';
            }
        },

        takeSnapshot () {
            const el = this._getActiveVisualEl ? this._getActiveVisualEl() : this.$('webcam-feed-video');
            const isVideo = el && el.tagName === 'VIDEO';
            if (!this.isLive || !el || (isVideo && (!el.srcObject || el.readyState < 2))) {
                this._notify('Start the camera before taking a photo.', 'warning');
                return null;
            }
            const vw = isVideo ? (el.videoWidth || 1280) : (el.naturalWidth || 1280);
            const vh = isVideo ? (el.videoHeight || 720) : (el.naturalHeight || 720);
            if (!vw || !vh) return null;

            const scale = Math.min(1, 1600 / Math.max(vw, vh));
            const canvas = document.createElement('canvas');
            canvas.width = Math.max(160, Math.round(vw * scale));
            canvas.height = Math.max(120, Math.round(vh * scale));
            canvas.getContext('2d').drawImage(el, 0, 0, canvas.width, canvas.height);

            const dataUrl = canvas.toDataURL('image/jpeg', 0.92);
            const blob = this._dataUrlToBlob(dataUrl);
            const now = new Date();
            const pad = (n) => String(n).padStart(2, '0');
            const stamp = `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}_${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}`;
            const filename = `webcam_${stamp}.jpg`;

            this._triggerShutterFlash();
            this._snapshot = { dataUrl, blob, filename, width: canvas.width, height: canvas.height };
            this._setSendButtonFeedback('idle');
            this._updateCaptureUI();
            this._notify(`Photo captured (${canvas.width}x${canvas.height})`, 'info');
            return this._snapshot;
        },

        clearSnapshot (ev) {
            if (ev) {
                ev.stopPropagation();
                ev.preventDefault();
            }
            this._snapshot = null;
            this._setSendButtonFeedback('idle');
            this._updateCaptureUI();
        },

        previewSnapshot () {
            if (!this._snapshot || !this._snapshot.dataUrl) return;
            const chatWin = this._getChatWindow();
            if (chatWin && typeof chatWin.openLightbox === 'function') {
                chatWin.openLightbox(this._snapshot.dataUrl);
            } else if (typeof window.openLightbox === 'function') {
                window.openLightbox(this._snapshot.dataUrl);
            }
        },

        async sendSnapshotToChat () {
            if (!this._snapshot || this._sending) return;
            const snap = this._snapshot;
            this._sending = true;
            this._setSendButtonFeedback('sending');
            this._updateCaptureUI();

            try {
                const chatWin = this._getChatWindow();
                const FileCtor = (chatWin && chatWin.File) ? chatWin.File : File;
                const file = new FileCtor([snap.blob], snap.filename, { type: snap.blob.type || 'image/jpeg' });

                if (chatWin && typeof chatWin.handleFiles === 'function') {
                    chatWin.handleFiles([file], 'img');
                    this._snapshot = null;
                    this._setSendButtonFeedback('sent');

                    try { if (document.activeElement && typeof document.activeElement.blur === 'function') document.activeElement.blur(); } catch (_) {}
                    const focusParentInput = () => {
                        try { if (typeof chatWin.focus === 'function') chatWin.focus(); } catch (_) {}
                        const uInput = chatWin.document && chatWin.document.getElementById('user-input');
                        if (uInput && typeof uInput.focus === 'function') {
                            try { uInput.focus({ preventScroll: true }); } catch (_) { try { uInput.focus(); } catch (_) {} }
                        }
                    };
                    focusParentInput();
                    setTimeout(focusParentInput, 70);
                    this._notify('Snapshot attached to chat input — add text, press Enter to send, or x to cancel.', 'info');
                    return;
                }

                const fd = new FormData();
                fd.append('files', file);
                const upRes = await fetch('/api/upload', { method: 'POST', body: fd });
                const upData = await upRes.json();
                if (!upRes.ok || !upData.ok) {
                    throw new Error((upData && upData.error) || 'Upload failed');
                }
                const saved = (upData.saved_files && upData.saved_files[0]) || null;
                const imgUrl = (saved && saved.url) ? saved.url : `/api/images/${encodeURIComponent(snap.filename)}`;
                const activeSid = localStorage.getItem('hecos_active_session_id') || '';

                const depRes = await fetch('/api/chat/deposit', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        message: `![${snap.filename}](${imgUrl})`,
                        session_id: activeSid || undefined,
                    }),
                });
                const depData = await depRes.json();
                if (!depRes.ok || !depData.ok) {
                    throw new Error((depData && depData.error) || 'Chat deposit failed');
                }
                if (depData.session_id) {
                    localStorage.setItem('hecos_active_session_id', depData.session_id);
                }
                this._snapshot = null;
                this._setSendButtonFeedback('sent');
                this._notify('Photo sent to active chat.', 'success');
            } catch (err) {
                console.error('[Webcam Feed] Send snapshot error:', err);
                this._setSendButtonFeedback('idle');
                this._notify('Failed to send photo to chat: ' + (err && err.message ? err.message : err), 'error');
            } finally {
                this._sending = false;
                this._updateCaptureUI();
            }
        },
    };
})();
