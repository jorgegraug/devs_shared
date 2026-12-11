"""Envío de correo (SMTP configurado en Administración → Informes): informes, invitaciones y copias de seguridad."""

import smtplib
import ssl
from contextlib import contextmanager
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from .models import Setting


class MailError(Exception):
    pass


def configured():
    s = Setting.all()
    return bool((s.get("smtp_host") or "").strip()) and "@" in (s.get("smtp_from") or s.get("smtp_user") or "")


def _sender():
    s = Setting.all()
    sender = (s.get("smtp_from") or s.get("smtp_user") or "").strip()
    if "@" not in sender:
        raise MailError("Indica una dirección de remitente válida en Administración → Informes.")
    return sender


def build_message(to, subject, html, text, attachments=(), reply_to=None):
    """attachments: [(nombre, bytes, tipo MIME)]."""
    s = Setting.all()
    sender = _sender()
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((f"Monedero {s.get('org_name')}", sender))
    msg["To"] = ", ".join(to) if isinstance(to, (list, tuple)) else to
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1])
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    for name, data, mime in attachments:
        maintype, subtype = (mime or "application/octet-stream").split("/", 1)
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    return msg


@contextmanager
def connection():
    """Conexión SMTP abierta (para enviar varios correos seguidos con una sola conexión)."""
    s = Setting.all()
    host = (s.get("smtp_host") or "").strip()
    if not host:
        raise MailError("Falta configurar el servidor de correo (SMTP) en Administración → Informes.")
    port = int(s.get("smtp_port") or 587)
    security = s.get("smtp_security") or "starttls"
    context = ssl.create_default_context()
    try:
        if security == "ssl":
            server = smtplib.SMTP_SSL(host, port, timeout=30, context=context)
        else:
            server = smtplib.SMTP(host, port, timeout=30)
        with server:
            if security == "starttls":
                server.starttls(context=context)
            if s.get("smtp_user"):
                server.login(s["smtp_user"], s.get("smtp_password") or "")
            yield server
    except (smtplib.SMTPException, OSError) as err:
        raise MailError(f"No se pudo enviar el correo: {err}") from err


def send(to, subject, html, text, attachments=()):
    if not to:
        raise MailError("No hay destinatarios configurados.")
    msg = build_message(to, subject, html, text, attachments)
    with connection() as server:
        try:
            server.send_message(msg)
        except (smtplib.SMTPException, OSError) as err:
            raise MailError(f"No se pudo enviar el correo: {err}") from err
