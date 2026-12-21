from flask import render_template, request, redirect, url_for, jsonify, flash, session, make_response
from flask_login import login_user, logout_user, login_required
from hecos.core.auth.auth_manager import auth_mgr

def init_auth_routes(app, cfg_mgr, logger):

    @app.route('/login', methods=['GET', 'POST'])
    def login_page():
        from flask_login import current_user
        if current_user.is_authenticated:
            return redirect(url_for('chat_ui'))

        error = None
        if request.method == 'POST':
            username = request.form.get('username', '').strip()
            password = request.form.get('password', '')
            remember = request.form.get('remember') == 'on'
            
            if auth_mgr.verify_password(username, password):
                user = auth_mgr.get_user_by_username(username)
                if user:
                    login_user(user, remember=remember)
                    logger.info(f"[WebUI Auth] User '{username}' logged in successfully. (Remember: {remember})")
                    return redirect(url_for('chat_ui'))
            
            # Auth failed
            logger.warning(f"[WebUI Auth] Failed login attempt for user '{username}'.")
            from hecos.core.i18n.translator import t
            error = t("auth_invalid_credentials", default="Credenziali non valide. Riprova.")

        from hecos.core.i18n.translator import t
        from hecos.core.system.version import PROJECT_CODENAME, VERSION
        return render_template(
            'login.html',
            error=error,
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
