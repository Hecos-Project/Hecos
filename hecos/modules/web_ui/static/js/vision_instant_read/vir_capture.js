/* hecos/modules/web_ui/static/js/vision_instant_read/vir_capture.js
 * Modular RAM-only frame acquisition for Instant Optical Read:
 *  1. Active <video> in parent DOM (e.g. Live Vision silent browser relay)
 *  2. Active Control Room widget iframe (e.g. Webcam Feed) via postMessage
 *  3. Ephemeral getUserMedia single-frame grab-and-release
 *  4. Returns null if unavailable so backend FrameBroker handles USB / RTSP / Relay
 */
(function (global) {
    'use strict';
    const NS = (global.HecosInstantRead = global.HecosInstantRead || {});

    function _drawVideoToDataUrl(videoEl, maxPx, quality) {
        if (!videoEl || !videoEl.srcObject || videoEl.readyState < 2) return null;
        try {
            const vw = videoEl.videoWidth || 1280;
            const vh = videoEl.videoHeight || 720;
            const limit = (typeof maxPx === 'number' && maxPx > 0) ? maxPx : 1280;
            const scale = Math.min(1, limit / Math.max(vw, vh));
            const canvas = document.createElement('canvas');
            canvas.width = Math.max(160, Math.round(vw * scale));
            canvas.height = Math.max(120, Math.round(vh * scale));
            const ctx = canvas.getContext('2d');
            if (!ctx) return null;
            ctx.drawImage(videoEl, 0, 0, canvas.width, canvas.height);
            return canvas.toDataURL('image/jpeg', typeof quality === 'number' ? quality : 0.90);
        } catch (_) {
            return null;
        }
    }

    function _captureFromParentDom(maxPx) {
        const videos = Array.from(document.querySelectorAll('video'));
        for (const v of videos) {
            const url = _drawVideoToDataUrl(v, maxPx, 0.90);
            if (url) return url;
        }
        return null;
    }

    function _captureFromWidgetIframes(maxPx, timeoutMs) {
        return new Promise((resolve) => {
            const frames = Array.from(document.querySelectorAll('iframe.room-widget-iframe'));
            if (!frames.length) {
                resolve(null);
                return;
            }
            const reqId = 'vir_' + Math.random().toString(36).slice(2, 10);
            let done = false;

            const finish = (dataUrl) => {
                if (done) return;
                done = true;
                global.removeEventListener('message', onMsg);
                clearTimeout(timer);
                resolve(dataUrl || null);
            };

            const onMsg = (ev) => {
                const d = ev && ev.data;
                if (!d || d.type !== 'hecos_capture_frame_resp' || d.reqId !== reqId) return;
                if (d.dataUrl) finish(String(d.dataUrl));
            };

            global.addEventListener('message', onMsg);
            const timer = setTimeout(() => finish(null), timeoutMs || 350);

            frames.forEach((ifr) => {
                try {
                    if (ifr.contentWindow) {
                        ifr.contentWindow.postMessage({
                            type: 'hecos_capture_frame_req',
                            reqId,
                            maxPx: maxPx || 1280,
                        }, '*');
                    }
                } catch (_) {}
            });
        });
    }

    async function _captureEphemeralWebRTC(maxPx) {
        if (!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== 'function') {
            return null;
        }
        let stream = null;
        const vid = document.createElement('video');
        try {
            stream = await navigator.mediaDevices.getUserMedia({
                video: { width: { ideal: 1280 }, height: { ideal: 720 } },
                audio: false,
            });
            vid.muted = true;
            vid.playsInline = true;
            vid.srcObject = stream;
            await vid.play().catch(() => {});

            await new Promise((resolve) => {
                if (vid.readyState >= 2 && vid.videoWidth > 0) {
                    setTimeout(resolve, 90);
                    return;
                }
                const onLoaded = () => {
                    vid.removeEventListener('loadeddata', onLoaded);
                    setTimeout(resolve, 90);
                };
                vid.addEventListener('loadeddata', onLoaded);
                setTimeout(resolve, 750);
            });

            return _drawVideoToDataUrl(vid, maxPx, 0.90);
        } catch (_) {
            return null;
        } finally {
            try { vid.srcObject = null; } catch (_) {}
            if (stream) {
                try { stream.getTracks().forEach((t) => t.stop()); } catch (_) {}
            }
        }
    }

    NS.captureQuickFrame = async function (opts) {
        const maxPx = (opts && typeof opts.maxPx === 'number') ? opts.maxPx : 1280;
        const fromParent = _captureFromParentDom(maxPx);
        if (fromParent) return fromParent;

        const fromIframe = await _captureFromWidgetIframes(maxPx, 320);
        if (fromIframe) return fromIframe;

        // Try a brief WebRTC grab if camera is not exclusively locked by backend
        const fromCam = await _captureEphemeralWebRTC(maxPx);
        return fromCam || null;
    };
})(window);
