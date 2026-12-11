"""Informe periódico por email y tareas programadas (caducidades + envío del informe).

Las tareas se ejecutan de tres formas, todas seguras frente a envíos duplicados:
  1. Solas, aprovechando las visitas a la web (cada 10 minutos como mucho, en segundo plano).
  2. Con un cron del hosting:  python scripts/tareas.py
  3. Llamando a la URL secreta /tareas/<token> (servicios de cron externos).
"""

import threading
from datetime import datetime, timedelta

from flask import g, render_template
from sqlalchemy import func, update

from . import mailer
from .extensions import db
from .mailer import MailError
from .models import PAYMENT_METHODS, Pocket, ReportLog, Setting, now
from .stats import compute

FREQUENCIES = {"diaria": "Diaria", "semanal": "Semanal", "mensual": "Mensual"}
WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
TICK_EVERY = timedelta(minutes=10)


# ---------------------------------------------------------------- calendario

def _month_shift(d, months):
    y, m = divmod(d.month - 1 + months, 12)
    return d.replace(year=d.year + y, month=m + 1)


def latest_slot(s=None, at=None):
    """Último momento programado <= ahora (o None si el informe no está bien configurado)."""
    s = s or Setting.all()
    at = at or now()
    hour = min(max(int(s.get("report_hour") or 8), 0), 23)
    freq = s.get("report_frequency")
    base = at.replace(hour=hour, minute=0, second=0, microsecond=0)
    if freq == "diaria":
        return base if base <= at else base - timedelta(days=1)
    if freq == "semanal":
        wd = int(s.get("report_weekday") or 0) % 7
        slot = base - timedelta(days=(at.weekday() - wd) % 7)
        return slot if slot <= at else slot - timedelta(days=7)
    if freq == "mensual":
        day = min(max(int(s.get("report_monthday") or 1), 1), 28)
        slot = base.replace(day=day)
        return slot if slot <= at else _month_shift(slot, -1)
    return None


def previous_slot(slot, freq):
    if freq == "diaria":
        return slot - timedelta(days=1)
    if freq == "semanal":
        return slot - timedelta(days=7)
    return _month_shift(slot, -1)


def next_slot(s=None):
    s = s or Setting.all()
    last = latest_slot(s)
    if not last:
        return None
    freq = s.get("report_frequency")
    if freq == "diaria":
        return last + timedelta(days=1)
    if freq == "semanal":
        return last + timedelta(days=7)
    return _month_shift(last, 1)


def describe_schedule(s=None):
    s = s or Setting.all()
    hour = f"a las {int(s.get('report_hour') or 8):02d}:00"
    freq = s.get("report_frequency")
    if freq == "diaria":
        return f"Cada día {hour}"
    if freq == "semanal":
        return f"Cada {WEEKDAYS[int(s.get('report_weekday') or 0) % 7]} {hour}"
    return f"El día {s.get('report_monthday') or 1} de cada mes {hour}"


def recipients(s=None):
    raw = (s or Setting.all()).get("report_recipients") or ""
    return [r.strip() for r in raw.replace(";", ",").replace("\n", ",").split(",") if "@" in r]


# ---------------------------------------------------------------- informe

def build_report(start, end):
    s = compute(start, end)
    price = Setting.coin_price()
    by_kind = dict(db.session.query(Pocket.kind, func.coalesce(func.sum(Pocket.balance), 0))
                   .filter(Pocket.expired.is_(False)).group_by(Pocket.kind).all())
    s.update({
        "start": start, "end": end,
        "price": price,
        "circ_paid": int(by_kind.get("pago") or 0),
        "circ_packages": int(by_kind.get("paquete") or 0),
        "consumed_value": price * s["sales_coins"],
        "pending_value": price * int(by_kind.get("pago") or 0),
        "last_day": end - timedelta(seconds=1),
        "product_rows": [(name, units, coins) for name, units, coins, _ in s["by_product"][:10]],
        "method_rows": [(PAYMENT_METHODS.get(m, m or "—"), n, coins, f"{money:.2f} €".replace(".", ","))
                        for m, n, coins, money in s["by_method"]],
    })
    return s


def render_report(data):
    html = render_template("email/report.html", r=data)
    text = render_template("email/report.txt", r=data)
    return html, text


def period_label(start, end):
    last_day = (end - timedelta(seconds=1)).date()
    if start.date() == last_day:
        return start.strftime("%d/%m/%Y")
    return f"{start.strftime('%d/%m/%Y')} – {last_day.strftime('%d/%m/%Y')}"


# ---------------------------------------------------------------- correo

def send_mail(to, subject, html, text):
    mailer.send(to, subject, html, text)


def send_report(start, end, trigger="manual", to=None):
    """Construye y envía el informe del periodo. Devuelve el ReportLog."""
    to = to or recipients()
    data = build_report(start, end)
    html, text = render_report(data)
    subject = f"Informe del monedero · {Setting.get('org_name')} · {period_label(start, end)}"
    log = ReportLog(period_start=start, period_end=end, recipients=", ".join(to)[:500], trigger=trigger)
    try:
        send_mail(to, subject, html, text)
        log.ok = True
    except MailError as err:
        log.error = str(err)[:500]
    db.session.add(log)
    db.session.commit()
    return log


# ---------------------------------------------------------------- tareas programadas

def _claim(key, old, new):
    """Marca atómica: solo un proceso consigue pasar `key` de old a new (evita envíos duplicados)."""
    if db.session.get(Setting, key) is None:
        Setting.set(key, old)
        db.session.commit()
    res = db.session.execute(update(Setting).where(Setting.key == key, Setting.value == old).values(value=new))
    db.session.commit()
    g.pop("_settings", None)  # que la siguiente lectura vea el valor nuevo
    return res.rowcount == 1


def run_tasks():
    """Caducidades, invitaciones pendientes, copia de seguridad e informe si tocan. Devuelve un resumen."""
    from . import backups, invitations
    from .wallet import expire_due

    done = {"expired": expire_due(), "report": None}
    sent, failed = invitations.process_queue()
    done["invitations"] = {"enviadas": sent, "errores": failed}
    done["backup"] = backups.run_scheduled()
    s = Setting.all()
    if s.get("report_enabled") != "1" or not recipients(s):
        return done
    slot = latest_slot(s)
    if not slot:
        return done
    last = s.get("report_last_slot") or ""
    if last >= slot.isoformat():
        return done
    if not _claim("report_last_slot", last, slot.isoformat()):
        return done  # otro proceso se ha adelantado
    log = send_report(previous_slot(slot, s.get("report_frequency")), slot, trigger="programado")
    done["report"] = "enviado" if log.ok else f"error: {log.error}"
    return done


def maybe_run_in_background(app):
    """Lanza las tareas en segundo plano si hace más de 10 minutos que no se ejecutan."""
    last = Setting.get("tasks_last_run") or ""
    stamp = now()
    if last and last > (stamp - TICK_EVERY).isoformat():
        return
    if not _claim("tasks_last_run", last, stamp.isoformat(timespec="seconds")):
        return

    def work():
        with app.app_context():
            try:
                run_tasks()
            except Exception:  # noqa: BLE001 - nunca debe tumbar la web
                app.logger.exception("Error en las tareas programadas")
                db.session.rollback()
    threading.Thread(target=work, daemon=True, name="monedero-tareas").start()


def reset_schedule():
    """Al cambiar la programación, el primer envío será en el próximo momento programado (no inmediato)."""
    slot = latest_slot()
    Setting.set("report_last_slot", slot.isoformat() if slot else "")


def current_period():
    """Periodo del último informe programado (o los últimos 7 días si no hay programación)."""
    s = Setting.all()
    slot = latest_slot(s)
    if slot:
        return previous_slot(slot, s.get("report_frequency")), slot
    end = datetime.combine(now().date(), datetime.min.time())
    return end - timedelta(days=7), end
