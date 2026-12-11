import time
from collections import defaultdict
from urllib.parse import urlparse

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from sqlalchemy import func

from ..extensions import db
from ..invitations import TokenError, read_token, send_reset
from ..mailer import MailError
from ..models import User, now

bp = Blueprint("auth", __name__)

# Freno básico a la fuerza bruta: 8 intentos fallidos por usuario+IP bloquean 10 minutos.
_failures = defaultdict(list)
MAX_FAILURES, WINDOW = 8, 600


def _blocked(key):
    _failures[key] = [t for t in _failures[key] if time.time() - t < WINDOW]
    return len(_failures[key]) >= MAX_FAILURES


def _safe_next(target):
    if target and urlparse(target).netloc == "" and target.startswith("/") and not target.startswith("//"):
        return target
    return None


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.home"))
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        key = f"{username}|{request.remote_addr}"
        if _blocked(key):
            flash("Demasiados intentos fallidos. Espera unos minutos.", "error")
            return render_template("auth/login.html", username=username), 429
        user = find_user(username)
        if not user or not user.check_password(request.form.get("password", "")):
            _failures[key].append(time.time())
            flash("Usuario o contraseña incorrectos.", "error")
            return render_template("auth/login.html", username=username), 401
        if not user.active:
            flash("Tu usuario está desactivado. Habla con la organización.", "error")
            return render_template("auth/login.html", username=username), 403
        _failures.pop(key, None)
        user.last_login = now()
        db.session.commit()
        login_user(user, remember=True)
        return redirect(_safe_next(request.args.get("next")) or url_for("main.home"))
    return render_template("auth/login.html")


def find_user(login):
    """Por usuario o, si no, por email (si solo hay una cuenta con ese email)."""
    login = (login or "").strip().lower()
    if not login:
        return None
    user = User.query.filter_by(username=login).first()
    if user or "@" not in login:
        return user
    matches = User.query.filter(func.lower(User.email) == login).limit(2).all()
    return matches[0] if len(matches) == 1 else None


def _set_password_view(token, purpose):
    try:
        user = read_token(token, purpose)
    except TokenError as err:
        return render_template("auth/token_error.html", message=str(err)), 400
    if request.method == "POST":
        new = request.form.get("password", "")
        if len(new) < 8:
            flash("La contraseña debe tener al menos 8 caracteres.", "error")
        elif new != request.form.get("confirm", ""):
            flash("Las contraseñas no coinciden.", "error")
        else:
            user.set_password(new)
            user.activated_at = user.activated_at or now()
            user.last_login = now()
            db.session.commit()
            logout_user()
            login_user(user, remember=True)
            if purpose == "invitacion":
                return redirect(url_for("main.app_page", bienvenida=1))
            flash("Contraseña cambiada. Ya estás dentro.", "ok")
            return redirect(url_for("main.home"))
    return render_template("auth/set_password.html", user=user, purpose=purpose)


@bp.route("/activar/<token>", methods=["GET", "POST"])
def activate(token):
    return _set_password_view(token, "invitacion")


@bp.route("/restablecer/<token>", methods=["GET", "POST"])
def reset(token):
    return _set_password_view(token, "recuperar")


@bp.route("/recuperar", methods=["GET", "POST"])
def forgot():
    """Pide el enlace para restablecer la contraseña. Responde siempre igual (no revela si la cuenta existe)."""
    sent = False
    if request.method == "POST":
        key = f"recuperar|{request.remote_addr}"
        if _blocked(key):
            flash("Demasiadas peticiones. Espera unos minutos.", "error")
            return render_template("auth/forgot.html"), 429
        _failures[key].append(time.time())
        user = find_user(request.form.get("login", ""))
        if user and user.active and user.email:
            try:
                send_reset(user)
            except MailError:
                pass  # no se revela nada; el fallo queda en el registro del servidor
        sent = True
    return render_template("auth/forgot.html", sent=sent)


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    return redirect(url_for("auth.login"))


@bp.route("/cuenta", methods=["GET", "POST"])
@login_required
def account():
    if request.method == "POST":
        current = request.form.get("current", "")
        new = request.form.get("new", "")
        if not current_user.check_password(current):
            flash("La contraseña actual no es correcta.", "error")
        elif len(new) < 6:
            flash("La nueva contraseña debe tener al menos 6 caracteres.", "error")
        elif new != request.form.get("confirm", ""):
            flash("Las contraseñas no coinciden.", "error")
        else:
            current_user.set_password(new)
            db.session.commit()
            login_user(current_user._get_current_object(), remember=True)  # esta sesión sigue; las demás se cierran
            flash("Contraseña cambiada. Se han cerrado las sesiones abiertas en otros dispositivos.", "ok")
            return redirect(url_for("main.home"))
    return render_template("auth/account.html")
