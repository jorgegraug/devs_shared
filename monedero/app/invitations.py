"""Invitaciones por correo para crear la contraseña, y enlaces para restablecerla.

- El enlace lleva un token firmado con la huella de la contraseña actual: en cuanto el usuario la crea o la cambia,
  el enlace deja de valer (un solo uso). Caduca a los 14 días (invitación) o a las 2 horas (restablecer).
- Los envíos van a una cola (User.invite_status = «pendiente») que se procesa en segundo plano con una sola
  conexión SMTP; lo que quede pendiente lo recogen las tareas programadas. Importar 300 personas no bloquea el panel.
"""

import secrets
import threading
from datetime import timedelta

from flask import current_app, has_request_context, render_template, request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import update

from . import mailer
from .extensions import db
from .models import User, now, session_stamp

INVITE_TTL = 14 * 24 * 3600
RESET_TTL = 2 * 3600
BATCH = 100
_lock = threading.Lock()


class TokenError(Exception):
    pass


def _serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="monedero-acceso")


def make_token(user, purpose="invitacion"):
    return _serializer().dumps({"u": user.id, "s": session_stamp(user.password_hash), "p": purpose})


def read_token(token, purpose):
    ttl = INVITE_TTL if purpose == "invitacion" else RESET_TTL
    try:
        data = _serializer().loads(token, max_age=ttl)
    except SignatureExpired:
        raise TokenError("El enlace ha caducado. Pide uno nuevo a la organización o usa «¿Has olvidado tu contraseña?».")
    except BadSignature:
        raise TokenError("El enlace no es válido.")
    if data.get("p") != purpose:
        raise TokenError("El enlace no es válido.")
    user = db.session.get(User, int(data["u"]))
    if not user or not user.active:
        raise TokenError("Este usuario no existe o está desactivado.")
    if data.get("s") != session_stamp(user.password_hash):
        raise TokenError("Este enlace ya se ha usado. Si no recuerdas tu contraseña, usa «¿Has olvidado tu contraseña?».")
    return user


def base_url():
    from .models import Setting
    url = (Setting.get("base_url") or "").rstrip("/")
    if not url and has_request_context():
        url = request.host_url.rstrip("/")
    return url


def links(user, purpose="invitacion"):
    base = base_url()
    path = "activar" if purpose == "invitacion" else "restablecer"
    return {"action": f"{base}/{path}/{make_token(user, purpose)}", "base": base,
            "apk": f"{base}/app/monedero.apk", "app": f"{base}/app"}


def message_for(user, purpose="invitacion"):
    from .models import Setting
    ctx = {"user": user, "links": links(user, purpose), "org": Setting.get("org_name"),
           "coin": Setting.get("coin_name"), "purpose": purpose}
    if purpose == "invitacion":
        subject = f"Tu monedero de {ctx['org']}: crea tu contraseña"
        html, txt = render_template("email/invitacion.html", **ctx), render_template("email/invitacion.txt", **ctx)
    else:
        subject = f"Restablecer tu contraseña del monedero · {ctx['org']}"
        html, txt = render_template("email/recuperar.html", **ctx), render_template("email/recuperar.txt", **ctx)
    return mailer.build_message([user.email], subject, html, txt)


def new_random_password(user):
    """Contraseña aleatoria que nadie conoce: el usuario creará la suya con el enlace."""
    user.set_password(secrets.token_urlsafe(32))
    user.activated_at = None


def queue(user):
    user.invite_status = "pendiente"
    user.invite_error = None


def process_queue(limit=BATCH):
    """Envía las invitaciones pendientes. Devuelve (enviadas, con error)."""
    # envíos que se quedaron a medias (proceso interrumpido) vuelven a la cola
    db.session.execute(update(User).where(User.invite_status == "enviando",
                                          User.invited_at < now() - timedelta(minutes=30))
                       .values(invite_status="pendiente"))
    db.session.commit()
    ids = [u.id for u in User.query.filter_by(invite_status="pendiente").order_by(User.id).limit(limit).all()]
    if not ids:
        return 0, 0
    claimed = []
    for uid in ids:
        res = db.session.execute(update(User).where(User.id == uid, User.invite_status == "pendiente")
                                 .values(invite_status="enviando", invited_at=now()))
        db.session.commit()
        if res.rowcount == 1:
            claimed.append(uid)
    sent = failed = 0
    if not mailer.configured():
        _fail(claimed, "Falta configurar el correo (Administración → Informes → Servidor de correo).")
        return 0, len(claimed)
    try:
        with mailer.connection() as server:
            for uid in claimed:
                user = db.session.get(User, uid)
                if not user.email:
                    _fail([uid], "El usuario no tiene email.")
                    failed += 1
                    continue
                try:
                    server.send_message(message_for(user))
                    user.invite_status, user.invite_error, user.invited_at = "enviada", None, now()
                    sent += 1
                except Exception as err:  # noqa: BLE001 - un destinatario rechazado no para los demás
                    user.invite_status, user.invite_error = "error", str(err)[:255]
                    failed += 1
                db.session.commit()
    except mailer.MailError as err:
        rest = [uid for uid in claimed if db.session.get(User, uid).invite_status == "enviando"]
        _fail(rest, str(err))
        failed += len(rest)
    return sent, failed


def _fail(ids, message):
    for uid in ids:
        db.session.execute(update(User).where(User.id == uid).values(invite_status="error",
                                                                     invite_error=message[:255]))
    db.session.commit()


def kick(app=None):
    """Procesa la cola en segundo plano, sin hacer esperar a quien ha pulsado el botón."""
    app = app or current_app._get_current_object()
    if app.config.get("TESTING") and not app.config.get("INVITES_SYNC"):
        return
    if app.config.get("INVITES_SYNC"):
        process_queue()
        return

    def work():
        if not _lock.acquire(blocking=False):
            return
        try:
            with app.app_context():
                while process_queue() != (0, 0):
                    pass
        except Exception:  # noqa: BLE001
            app.logger.exception("Error enviando invitaciones")
        finally:
            _lock.release()
    threading.Thread(target=work, daemon=True, name="monedero-invitaciones").start()


def send_reset(user):
    """Correo para restablecer la contraseña (síncrono: es uno solo)."""
    msg = message_for(user, "recuperar")
    with mailer.connection() as server:
        server.send_message(msg)
