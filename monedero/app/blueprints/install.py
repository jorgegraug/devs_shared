"""Asistente de instalación: se muestra al abrir la web por primera vez (cuando aún no hay usuarios).

Paso 1  código de instalación + comprobaciones del servidor
Paso 2  datos de la asociación (nombre, dominio, color, moneda)
Paso 3  cuenta de administración  -> se guarda todo de una vez
Paso 4  resumen, cartel con QR e instrucciones

El código de instalación está en instance/codigo_instalacion.txt (y en el registro del servidor): así solo quien
tiene acceso a los ficheros del hosting puede completar la instalación, aunque la web ya sea pública.
"""

import hmac
import os
import secrets
import sys
import time
from datetime import datetime
from urllib.parse import urlparse

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_user
from sqlalchemy import text

from ..branding import DEFAULT_COLOR, ImageError, normalize_color, save_image
from ..extensions import db
from ..models import Setting, User, now
from .auth import _blocked, _failures

bp = Blueprint("install", __name__, url_prefix="/instalar")

CODE_FILE = "codigo_instalacion.txt"


def is_installed():
    return db.session.query(User.id).first() is not None


def code_path(app=None):
    return os.path.join((app or current_app).instance_path, CODE_FILE)


def ensure_install_code(app):
    """Crea el código de instalación si la app aún no está instalada y lo escribe en el registro."""
    path = code_path(app)
    if not os.path.exists(path):
        code = "-".join(secrets.token_hex(2).upper() for _ in range(3))
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(code + "\n")
    with open(path, encoding="utf-8") as fh:
        code = fh.read().strip()
    app.logger.warning("Monedero sin instalar. Código de instalación: %s (también en %s)", code, path)
    print(f"\n  >>> Código de instalación del Monedero: {code}\n      (fichero {path})\n", file=sys.stderr)
    return code


def normalize_url(value):
    value = (value or "").strip().rstrip("/")
    if not value:
        return None
    if "://" not in value:
        value = "https://" + value
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or " " in value:
        return None
    path = parsed.path.rstrip("/")
    return f"{parsed.scheme}://{parsed.netloc.lower()}{path}"


def server_checks():
    checks = []
    py = sys.version_info
    checks.append(("Python 3.10 o superior", py >= (3, 10), f"Versión {py.major}.{py.minor}.{py.micro}"))
    try:
        test = os.path.join(current_app.instance_path, ".prueba")
        with open(test, "w") as fh:
            fh.write("ok")
        os.remove(test)
        checks.append(("Carpeta de datos con permiso de escritura", True, current_app.instance_path))
    except OSError as err:
        checks.append(("Carpeta de datos con permiso de escritura", False, str(err)))
    try:
        db.session.execute(text("SELECT 1"))
        engine = db.engine.url.get_backend_name()
        checks.append(("Base de datos", True, "SQLite (fichero local)" if engine == "sqlite" else engine))
    except Exception as err:  # noqa: BLE001
        checks.append(("Base de datos", False, str(err)[:200]))
    secure = request.is_secure
    checks.append(("Conexión segura (https)", secure if secure else None,
                   "Correcto" if secure else "Sin https la cámara y la instalación en móviles no funcionarán. "
                                             "Activa el certificado SSL del dominio (puedes seguir y hacerlo después)."))
    return checks


def _guard():
    if is_installed():
        return redirect(url_for("auth.login"))
    return None


@bp.route("/", methods=["GET", "POST"])
def start():
    if (resp := _guard()) is not None:
        return resp
    if request.method == "POST":
        key = f"instalar|{request.remote_addr}"
        if _blocked(key):
            flash("Demasiados intentos. Espera unos minutos.", "error")
            return render_template("install/step1.html", checks=server_checks(), step=1), 429
        with open(code_path(), encoding="utf-8") as fh:
            expected = fh.read().strip()
        given = request.form.get("code", "").strip().upper().replace(" ", "")
        if hmac.compare_digest(given, expected):
            session["install"] = {"code_ok": True}
            return redirect(url_for("install.organization"))
        _failures[key].append(time.time())
        flash("El código no es correcto. Búscalo en el fichero instance/codigo_instalacion.txt del servidor.", "error")
    return render_template("install/step1.html", checks=server_checks(), step=1)


def _state():
    state = session.get("install") or {}
    return state if state.get("code_ok") else None


@bp.route("/asociacion", methods=["GET", "POST"])
def organization():
    if (resp := _guard()) is not None:
        return resp
    state = _state()
    if state is None:
        return redirect(url_for("install.start"))
    data = state.get("org") or {
        "org_name": "", "org_short": "", "base_url": request.host_url.rstrip("/"),
        "brand_color": DEFAULT_COLOR, "coin_name": "monedas", "coin_price": "1,00",
    }
    if request.method == "POST":
        f = request.form
        data = {k: f.get(k, "").strip() for k in ("org_name", "org_short", "base_url", "brand_color",
                                                   "coin_name", "coin_price")}
        errors = []
        if not data["org_name"]:
            errors.append("Indica el nombre de la asociación.")
        url = normalize_url(data["base_url"])
        if not url:
            errors.append("La dirección web no es válida. Ejemplo: https://monedero.miasociacion.org")
        else:
            data["base_url"] = url
        data["brand_color"] = normalize_color(data["brand_color"]) or DEFAULT_COLOR
        try:
            price = float(data["coin_price"].replace(",", ".") or 0)
            if price < 0:
                raise ValueError
        except ValueError:
            errors.append("El precio por moneda no es válido.")
        data["coin_name"] = data["coin_name"] or "monedas"
        data["org_short"] = data["org_short"] or data["org_name"][:24]
        data["logo_version"] = (state.get("org") or {}).get("logo_version", "")
        logo = request.files.get("logo")
        if logo and logo.filename:
            try:
                data["logo_version"] = save_image(logo, current_app.config["BRAND_DIR"], "logo")
            except ImageError as err:
                errors.append(str(err))
        data["logo_as_icon"] = bool(f.get("logo_as_icon")) and bool(data["logo_version"])
        for e in errors:
            flash(e, "error")
        state["org"] = data
        session["install"] = state
        if not errors:
            return redirect(url_for("install.admin"))
    host_differs = urlparse(data.get("base_url") or "").netloc not in ("", request.host)
    return render_template("install/step2.html", data=data, step=2, host_differs=host_differs)


@bp.route("/administrador", methods=["GET", "POST"])
def admin():
    if (resp := _guard()) is not None:
        return resp
    state = _state()
    if state is None or not state.get("org"):
        return redirect(url_for("install.start"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        email = request.form.get("email", "").strip() or None
        if not name or not username or " " in username:
            flash("Indica tu nombre y un usuario sin espacios.", "error")
        elif len(password) < 8:
            flash("La contraseña debe tener al menos 8 caracteres.", "error")
        elif password != request.form.get("confirm", ""):
            flash("Las contraseñas no coinciden.", "error")
        elif is_installed():  # otra persona ha terminado a la vez
            return redirect(url_for("auth.login"))
        else:
            org = state["org"]
            for key in ("org_name", "org_short", "base_url", "brand_color", "coin_name"):
                Setting.set(key, org[key])
            Setting.set("coin_price", f"{float(org['coin_price'].replace(',', '.') or 0):.2f}")
            if org.get("logo_version"):
                Setting.set("logo_version", org["logo_version"])
                if org.get("logo_as_icon"):
                    Setting.set("icon_mode", "logo")
            Setting.set("installed_at", datetime.now().isoformat(timespec="seconds"))
            user = User(name=name, username=username, email=email, is_admin=True, can_topup=True, can_sell=True,
                        activated_at=now())
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            try:
                os.remove(code_path())
            except OSError:
                pass
            session.pop("install", None)
            login_user(user, remember=True)
            return redirect(url_for("install.done"))
    return render_template("install/step3.html", step=3)


@bp.route("/listo")
def done():
    if not current_user.is_authenticated or not current_user.is_admin:
        return redirect(url_for("auth.login"))
    return render_template("install/step4.html", step=4, secure=request.is_secure,
                           base_url=Setting.get("base_url"),
                           host_differs=urlparse(Setting.get("base_url") or "").netloc not in ("", request.host))
