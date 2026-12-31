/* hecos/modules/web_ui/extensions/vision_core/static/js/vision_face_login.js
 * Self-contained opt-in Face Unlock controller for /login.
 * Remains completely invisible unless Face Login is explicitly enabled AND
 * at least one enrolled user profile has can_face_login=True.
 */
(function () {
    'use strict';

    async function initFaceLogin() {
        try {
            const res = await fetch('/api/ext/vision_core/face-login/status');
            if (!res.ok) return;
            const st = await res.json();
            if (!st.ok || !st.available) return;
            mountFaceLoginWidget(Boolean(st.require_liveness));
        } catch (_) {}
    }

    function mountFaceLoginWidget(requireLiveness) {
        const container = document.querySelector('.login-container');
        const footer = container ? container.querySelector('.footer-text') : null;
        if (!container || document.getElementById('vc-face-login-wrap')) return;

        const wrap = document.createElement('div');
        wrap.id = 'vc-face-login-wrap';
        wrap.style.cssText = 'margin-top:14px; padding-top:14px; border-top:1px solid var(--glass-border, rgba(108,140,255,0.16)); display:flex; flex-direction:column; gap:10px;';
        wrap.innerHTML = `
            <button type="button" id="vc-face-login-btn"
                style="margin-top:0; background:rgba(var(--accent-rgb, 108,140,255),0.12); color:var(--accent, #6c8cff); border:1px solid rgba(var(--accent-rgb, 108,140,255),0.45); font-size:13px; padding:11px; border-radius:12px;">
                <i class="fas fa-face-smile"></i> Unlock with Face
            </button>
            <video id="vc-face-login-video" autoplay playsinline muted
                style="display:none; width:100%; max-height:180px; border-radius:10px; object-fit:cover; border:1px solid rgba(var(--accent-rgb, 108,140,255),0.35);"></video>
            <div id="vc-face-login-msg" style="display:none; font-size:12px; color:var(--muted, #8b95a8);"></div>
        `;
        if (footer) container.insertBefore(wrap, footer);
        else container.appendChild(wrap);

        const btn = document.getElementById('vc-face-login-btn');
        const vid = document.getElementById('vc-face-login-video');
        const msg = document.getElementById('vc-face-login-msg');

        const setMsg = (txt, err) => {
            msg.style.display = 'block';
            msg.style.color = err ? 'var(--red, #f87171)' : 'var(--accent, #6c8cff)';
            msg.textContent = txt;
        };

        const grabFrame = () => {
            const canvas = document.createElement('canvas');
            canvas.width = vid.videoWidth || 640;
            canvas.height = vid.videoHeight || 480;
            canvas.getContext('2d').drawImage(vid, 0, 0, canvas.width, canvas.height);
            return canvas.toDataURL('image/jpeg', 0.85);
        };

        btn.addEventListener('click', async () => {
            btn.disabled = true;
            let stream = null;
            try {
                const remember = Boolean(document.getElementById('remember')?.checked);
                let frames = null;

                if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
                    setMsg('Opening camera for biometric check...', false);
                    stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 } });
                    vid.srcObject = stream;
                    vid.style.display = 'block';
                    await new Promise((r) => setTimeout(r, 650));
                    const f1 = grabFrame();
                    if (requireLiveness) {
                        setMsg('Verifying liveness...', false);
                        await new Promise((r) => setTimeout(r, 420));
                        const f2 = grabFrame();
                        frames = [f1, f2];
                    } else {
                        frames = [f1];
                    }
                } else {
                    setMsg('Verifying via local PC camera...', false);
                }

                const authRes = await fetch('/api/ext/vision_core/face-login/authenticate', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ frames, remember }),
                });
                const authData = await authRes.json();
                if (authRes.ok && authData.ok) {
                    setMsg(`Welcome back, ${authData.display_name || authData.username}! Redirecting...`, false);
                    const params = new URLSearchParams(window.location.search);
                    const nextParam = String(params.get('next') || '').trim();
                    const safeNext = (nextParam.startsWith('/') && !nextParam.startsWith('//') && !nextParam.startsWith('/login') && !nextParam.startsWith('/logout'))
                        ? nextParam
                        : '';
                    window.location.href = safeNext || authData.redirect || '/chat';
                    return;
                }
                setMsg(authData.error || 'Face not recognized. Please use your password.', true);
            } catch (err) {
                setMsg('Face Login error: ' + (err.message || err), true);
            } finally {
                if (stream) stream.getTracks().forEach((t) => t.stop());
                vid.srcObject = null;
                vid.style.display = 'none';
                btn.disabled = false;
            }
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initFaceLogin);
    } else {
        initFaceLogin();
    }
})();
