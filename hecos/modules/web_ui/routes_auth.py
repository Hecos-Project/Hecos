from flask import render_template, request, redirect, url_for, jsonify, flash, session, make_response
from flask_login import login_user, logout_user, login_required
from hecos.core.auth.auth_manager import auth_mgr

def _safe_next_url(raw: str | None) -> str:
    """Allow only safe relative same-origin redirect paths (prevents open redirects)."""
    candidate = str(raw or "").strip()
    if not candidate:
        return ""
    if not candidate.startswith("/") or candidate.startswith("//") or "\\" in candidate:
        return ""
    if candidate.startswith("/login") or candidate.startswith("/logout"):
        return ""
    return candidate


def init_auth_routes(app, cfg_mgr, logger):

    @app.route('/login', methods=['GET', 'POST'])
    def login_page():
        from flask_login import current_user
        next_url = _safe_next_url(request.form.get('next') or request.args.get('next'))
        if current_user.is_authenticated:
            return redirect(next_url or url_for('chat_ui'))

        error = None
        if request.method == 'POST':
            from hecos.modules.web_ui.security_guards import (
                check_login_rate_limit,
                clear_login_failures,
                get_client_ip,
                record_login_failure,
            )
            webui_cfg = (cfg_mgr.config or {}).get("plugins", {}).get("WEB_UI", {}) or {}
            client_ip = get_client_ip(request, webui_cfg)
            allowed, retry_s = check_login_rate_limit(client_ip, webui_cfg)
            if not allowed:
                from hecos.core.i18n.translator import t
                from hecos.core.system.version import PROJECT_CODENAME, VERSION
                logger.warning(f"[WebUI Auth] Rate-limited login attempt from '{client_ip}' ({retry_s}s left).")
                msg = t(
                    "auth_rate_limited",
                    default=f"Troppi tentativi falliti. Riprova tra {retry_s} secondi.",
                )
                return render_template(
                    'login.html',
                    error=msg,
                    next_url=next_url,
                    zconfig=cfg_mgr.config,
                    t=t,
                    core_version=VERSION,
                    core_codename=PROJECT_CODENAME,
                ), 429

            username = request.form.get('username', '').strip()
            password = request.form.get('password', '')
            remember = request.form.get('remember') == 'on'
            
            if auth_mgr.verify_password(username, password):
                user = auth_mgr.get_user_by_username(username)
                if user:
                    clear_login_failures(client_ip)
                    login_user(user, remember=remember)
                    logger.info(f"[WebUI Auth] User '{username}' logged in successfully. (Remember: {remember}, next={next_url or '/'})")
                    return redirect(next_url or url_for('chat_ui'))
            
            # Auth failed
            locked, lock_s = record_login_failure(client_ip, webui_cfg)
            logger.warning(f"[WebUI Auth] Failed login attempt for user '{username}' from '{client_ip}'.")
            try:
                from hecos.core.events import bus as event_bus
                event_bus.emit_async(
                    "sec.auth.login_failed",
                    {
                        "username": username or "unknown",
                        "client_ip": client_ip,
                        "locked": bool(locked),
                        "lock_seconds": int(lock_s or 0),
                    },
                    source="WEB_UI_AUTH",
                    severity="critical",
                    offline_safe=True,
                )
            except Exception:
                pass
            from hecos.core.i18n.translator import t
            if locked:
                error = f"Troppi tentativi falliti. Accesso bloccato per {lock_s} secondi."
            else:
                error = t("auth_invalid_credentials", default="Credenziali non valide. Riprova.")

        from hecos.core.i18n.translator import t
        from hecos.core.system.version import PROJECT_CODENAME, VERSION
        return render_template(
            'login.html',
            error=error,
            next_url=next_url,
            zconfig=cfg_mgr.config,
            t=t,
            core_version=VERSION,
            core_codename=PROJECT_CODENAME,
        )

    @app.route('/logout')
    @login_required
    def logout():
        logout_user()
        # Preserve Flask-Login's _remember='clear' marker so LoginManager deletes remember_token cookie
        remember_marker = session.get('_remember')
        session.clear()
        if remember_marker:
            session['_remember'] = remember_marker
        try:
            from hecos.core.vision_core.camera.browser_relay import get_browser_relay
            get_browser_relay().clear()
        except Exception:
            pass
        resp = make_response(redirect(url_for('login_page', logged_out='1')))
        cookie_name = app.config.get('REMEMBER_COOKIE_NAME', 'remember_token')
        cookie_path = app.config.get('REMEMBER_COOKIE_PATH', '/')
        resp.delete_cookie(cookie_name, path=cookie_path)
        resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        return resp
