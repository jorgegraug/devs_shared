import os

from flask import Flask, abort, jsonify, redirect, render_template, request, send_from_directory, url_for
from flask.sessions import SecureCookieSessionInterface
from flask_login import current_user
from werkzeug.middleware.proxy_fix import ProxyFix

from .config import Config
from .extensions import csrf, db, login_manager

# Versión de la caché del service worker: súbela al cambiar CSS/JS para que los móviles descarguen lo nuevo.
APP_VERSION = "1.4.0"


class SessionInterface(SecureCookieSessionInterface):
    """La cookie de sesión se marca como segura automáticamente cuando la web va por https."""

    def get_cookie_secure(self, app):
        return app.config["SESSION_COOKIE_SECURE"] or request.is_secure


def create_app(config_object=None, instance_path=None):
    app = Flask(__name__, instance_path=instance_path, instance_relative_config=True)
    app.config.from_object(config_object or Config)
    os.makedirs(app.instance_path, exist_ok=True)
    app.session_interface = SessionInterface()
    if app.config.get("PROXY_COUNT"):
        n = app.config["PROXY_COUNT"]
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=n, x_proto=n, x_host=n)

    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)

    from .models import Setting, User, session_stamp

    @login_manager.user_loader
    def load_user(user_id):
        # "id:huella": si la contraseña ha cambiado o el usuario está desactivado, la sesión deja de valer
        uid, _, stamp = str(user_id).partition(":")
        if not uid.isdigit():
            return None
        user = db.session.get(User, int(uid))
        if not user or not user.active or stamp != session_stamp(user.password_hash):
            return None
        return user

    @login_manager.unauthorized_handler
    def unauthorized():
        if request.path.startswith("/api/"):
            return jsonify(ok=False, code="sesion", message="Tu sesión ha caducado. Vuelve a entrar."), 401
        return redirect(url_for("auth.login", next=request.full_path if request.method == "GET" else None))

    from .blueprints import admin, auth, install, main

    app.register_blueprint(install.bp)
    app.register_blueprint(auth.bp)
    app.register_blueprint(main.bp)
    app.register_blueprint(admin.bp)

    from .migrations import migrate

    with app.app_context():
        migrate(app)
        if not app.config.get("TESTING") and not install.is_installed():
            install.ensure_install_code(app)

    from .branding import ensure_icons, palette, signature

    icons_dir = os.path.join(app.instance_path, "icons")
    brand_dir = os.path.join(app.instance_path, "branding")
    app.config["BRAND_DIR"] = brand_dir

    def icon_url(filename):
        return url_for("icon", filename=filename, v=signature(Setting.all()))

    def logo_url(external=False):
        """URL del logo subido, o None si no hay. external=True la da completa (para el email)."""
        s = Setting.all()
        if not s.get("logo_version") or not os.path.exists(os.path.join(brand_dir, "logo.png")):
            return None
        # ruta fija (sin url_for): el email se genera también fuera de una petición web
        path = f"/marca/logo.png?v={s['logo_version']}"
        return (s.get("base_url") or "").rstrip("/") + path if external else path

    @app.context_processor
    def inject_globals():
        s = Setting.all()
        return {
            "org_name": s["org_name"],
            "org_short": s["org_short"] or s["org_name"],
            "coin_name": s["coin_name"],
            "base_url": s["base_url"],
            "brand": palette(s["brand_color"]),
            "icon_url": icon_url,
            "logo_url": logo_url,
            "setting_flag": Setting.flag,
            "app_version": APP_VERSION,
        }

    @app.before_request
    def require_setup():
        # Mientras no exista ningún usuario, todo lleva al asistente de instalación.
        if app.config.get("TESTING") or request.endpoint in ("static", "manifest", "service_worker", "icon", "tasks",
                                                              "brand_image"):
            return None
        if request.endpoint and request.endpoint.startswith("install."):
            return None
        if not install.is_installed():
            return redirect(url_for("install.start"))
        return None

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        if request.path.startswith("/api/") or (current_user.is_authenticated and resp.mimetype == "text/html"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # Tareas programadas (caducidades e informe por email) aprovechando las visitas.
    @app.teardown_request
    def background_tasks(exc):
        if exc is not None or app.config.get("TESTING") or app.config.get("DISABLE_AUTO_TASKS"):
            return
        if request.endpoint in (None, "static", "icon", "service_worker", "tasks", "brand_image"):
            return
        try:
            from .reports import maybe_run_in_background
            if install.is_installed():
                maybe_run_in_background(app)
        except Exception:  # noqa: BLE001 - nunca debe afectar a la respuesta
            db.session.rollback()
            app.logger.exception("No se pudieron lanzar las tareas programadas")

    @app.route("/tareas/<token>")
    def tasks(token):
        """Para un cron externo: ejecuta caducidades e informe si toca."""
        import hmac
        from .reports import run_tasks
        expected = Setting.get("cron_token") or ""
        if not expected or not hmac.compare_digest(token, expected):
            abort(404)
        return jsonify(ok=True, **run_tasks())

    # Iconos de la app con la inicial y el color de la asociación (se generan en instance/icons).
    @app.route("/icons/<filename>")
    def icon(filename):
        from .branding import ICONS
        if filename not in ICONS:
            abort(404)
        ensure_icons(icons_dir, Setting.all(), brand_dir)
        return send_from_directory(icons_dir, filename, mimetype="image/png", max_age=60 * 60 * 24 * 30)

    @app.route("/marca/<kind>.png")
    def brand_image(kind):
        """Logo (y la imagen de icono propia, para la vista previa) subidos en Ajustes."""
        if kind not in ("logo", "icon") or not os.path.exists(os.path.join(brand_dir, f"{kind}.png")):
            abort(404)
        return send_from_directory(brand_dir, f"{kind}.png", mimetype="image/png", max_age=60 * 60 * 24 * 30)

    # PWA: el manifiesto y el service worker se sirven desde la raíz para que su ámbito sea toda la app.
    @app.route("/manifest.webmanifest")
    def manifest():
        s = Setting.all()
        color = palette(s["brand_color"])["brand"]
        data = {
            "name": f"Monedero · {s['org_name']}",
            "short_name": (s["org_short"] or s["org_name"])[:24],
            "description": f"Monedero virtual de {s['org_name']}",
            "id": "/",
            "start_url": "/?source=pwa",
            "scope": "/",
            "display": "standalone",
            "orientation": "portrait",
            "background_color": color,
            "theme_color": color,
            "lang": "es",
            "icons": [
                {"src": icon_url("icon-192.png"), "sizes": "192x192", "type": "image/png"},
                {"src": icon_url("icon-512.png"), "sizes": "512x512", "type": "image/png"},
                {"src": icon_url("maskable-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
            ],
        }
        resp = jsonify(data)
        resp.mimetype = "application/manifest+json"
        return resp

    @app.route("/sw.js")
    def service_worker():
        resp = send_from_directory(app.static_folder, "sw.js", mimetype="application/javascript", max_age=0)
        resp.headers["Service-Worker-Allowed"] = "/"
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.errorhandler(403)
    def forbidden(_):
        if request.path.startswith("/api/"):
            return jsonify(ok=False, code="permiso", message="No tienes permiso para esta operación."), 403
        return render_template("errors/error.html", code=403, message="No tienes permiso para acceder a esta página."), 403

    @app.errorhandler(404)
    def not_found(_):
        return render_template("errors/error.html", code=404, message="La página que buscas no existe."), 404

    from flask_wtf.csrf import CSRFError

    @app.errorhandler(CSRFError)
    def csrf_error(_):
        if request.path.startswith("/api/"):
            return jsonify(ok=False, code="csrf", message="La página ha caducado. Recárgala e inténtalo de nuevo."), 400
        return render_template("errors/error.html", code=400,
                               message="El formulario ha caducado. Vuelve atrás, recarga la página e inténtalo de nuevo."), 400

    from .cli import register_cli

    register_cli(app)
    return app
