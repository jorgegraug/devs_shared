import csv
import io
import os
import secrets
from datetime import datetime, timedelta
from functools import wraps

import segno
from flask import (Blueprint, Response, abort, current_app, flash, redirect, render_template, request, send_file,
                   session, url_for)
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import or_

from ..branding import (ICON_BACKGROUNDS, ICON_MODES, ImageError, delete_image, normalize_color, save_image)
from ..extensions import db
from .. import backups as bk
from .. import importer, invitations, mailer
from ..models import (KIND_LABELS, PAYMENT_METHODS, BackupLog, Package, Pocket, Product, ReportLog, Setting,
                      Transaction, User, now)
from ..reports import WEEKDAYS
from ..stats import PERIODS, compute, resolve_period
from ..wallet import (WalletError, adjust, annul, assign_package, assign_saved_package, expire_due, package_expiry,
                      topup)
from .install import normalize_url

bp = Blueprint("admin", __name__, url_prefix="/admin")


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapper


# ---------------------------------------------------------------- estadísticas

@bp.route("/")
@admin_required
def dashboard():
    period = request.args.get("periodo", "30d")
    desde, hasta = request.args.get("desde", ""), request.args.get("hasta", "")
    start, end = resolve_period(period, desde, hasta)
    expire_due()
    return render_template("admin/dashboard.html", s=compute(start, end), period=period, periods=PERIODS,
                           desde=desde, hasta=hasta, methods=PAYMENT_METHODS, backup_warning=bk.health())


# ---------------------------------------------------------------- usuarios

def _users_query(q, role):
    query = User.query
    if q:
        like = f"%{q}%"
        query = query.filter(or_(User.name.ilike(like), User.username.ilike(like), User.email.ilike(like),
                                 User.phone.ilike(like)))
    if role == "admin":
        query = query.filter(User.is_admin.is_(True))
    elif role == "recarga":
        query = query.filter(User.can_topup.is_(True))
    elif role == "venta":
        query = query.filter(User.can_sell.is_(True))
    elif role == "inactivos":
        query = query.filter(User.active.is_(False))
    elif role == "pendientes":
        query = query.filter(User.activated_at.is_(None), User.active.is_(True))
    return query


@bp.route("/usuarios")
@admin_required
def users():
    q = request.args.get("q", "").strip()
    role = request.args.get("rol", "")
    page = request.args.get("page", 1, type=int)
    pagination = _users_query(q, role).order_by(User.name).paginate(page=page, per_page=50, error_out=False)
    packages = Package.query.filter_by(active=True).order_by(Package.name).all()
    return render_template("admin/users.html", pagination=pagination, q=q, role=role, packages=packages)


def _package_from_form(form):
    """Paquete guardado (package_id) o personalizado (nombre, tokens, caducidad) desde un formulario."""
    if form.get("package_id") and form.get("package_id") != "custom":
        package = db.session.get(Package, form.get("package_id", type=int))
        if not package or not package.active:
            raise WalletError("Elige un paquete.")
        return package, None
    mode = form.get("expiry_mode", "none")
    on_date = None
    if mode == "date":
        try:
            on_date = datetime.strptime(form.get("expiry_date", ""), "%Y-%m-%d").date()
        except ValueError:
            raise WalletError("Indica la fecha de caducidad.")
    days = form.get("expiry_days", type=int) if mode == "days" else None
    if mode == "days" and not days:
        raise WalletError("Indica los días de validez.")
    custom = {"name": form.get("name", "").strip(), "tokens": form.get("tokens"),
              "expires_at": package_expiry(mode, days, on_date), "transferable": bool(form.get("transferable"))}
    return None, custom


def _assign(targets, form):
    package, custom = _package_from_form(form)
    if package:
        n = assign_saved_package(current_user, targets, package)
        return n, package.name, package.tokens
    n = assign_package(current_user, targets, custom["name"], custom["tokens"], custom["expires_at"],
                       custom["transferable"])
    return n, custom["name"], custom["tokens"]


@bp.route("/usuarios/asignar", methods=["POST"])
@admin_required
def users_assign():
    """Asigna un paquete a los usuarios marcados en la lista (o a todos los del filtro)."""
    f = request.form
    if f.get("scope") == "filtro":
        targets = _users_query(f.get("q", "").strip(), f.get("rol", "")).filter(User.active.is_(True)).all()
    else:
        ids = [int(i) for i in f.getlist("user_ids") if i.isdigit()]
        targets = User.query.filter(User.id.in_(ids)).all() if ids else []
    back = url_for("admin.users", q=f.get("q") or None, rol=f.get("rol") or None)
    if not targets:
        flash("Marca al menos un usuario.", "error")
        return redirect(back)
    try:
        n, name, tokens = _assign(targets, f)
        plural = "s" if n != 1 else ""
        flash(f"Paquete «{name}» ({tokens}) asignado a {n} usuario{plural}.", "ok")
    except WalletError as err:
        flash(err.message, "error")
    return redirect(back)


@bp.route("/usuarios/<int:user_id>/paquete", methods=["POST"])
@admin_required
def user_assign(user_id):
    user = db.get_or_404(User, user_id)
    try:
        _assign([user], request.form)
        flash("Paquete asignado.", "ok")
    except WalletError as err:
        flash(err.message, "error")
    return redirect(url_for("admin.user_detail", user_id=user.id))


def _fill_user(user, form, creating):
    name = form.get("name", "").strip()
    username = form.get("username", "").strip().lower()
    password = form.get("password", "")
    if not name or not username:
        return "El nombre y el usuario son obligatorios."
    if " " in username:
        return "El usuario no puede contener espacios."
    other = User.query.filter(User.username == username, User.id != (user.id or 0)).first()
    if other:
        return f"El usuario «{username}» ya existe."
    invite = creating and bool(form.get("invite"))
    email = form.get("email", "").strip()
    if invite and not importer.EMAIL_RE.match(email.lower()):
        return "Para enviar la invitación hace falta un email válido."
    if creating and not invite and len(password) < 6:
        return "La contraseña debe tener al menos 6 caracteres (o marca «Enviar invitación por correo»)."
    if password and len(password) < 6:
        return "La contraseña debe tener al menos 6 caracteres."
    user.name, user.username = name, username
    user.email = form.get("email", "").strip() or None
    user.phone = form.get("phone", "").strip() or None
    user.can_topup = bool(form.get("can_topup"))
    user.can_sell = bool(form.get("can_sell"))
    if user.id != current_user.id:  # nadie se quita a sí mismo el acceso de administrador
        user.is_admin = bool(form.get("is_admin"))
        user.active = bool(form.get("active"))
    if password:
        user.set_password(password)
    return None


@bp.route("/usuarios/nuevo", methods=["GET", "POST"])
@admin_required
def user_new():
    user = User(active=True)
    if request.method == "POST":
        error = _fill_user(user, request.form, creating=True)
        invite = bool(request.form.get("invite"))
        if error:
            flash(error, "error")
        else:
            if invite:
                invitations.new_random_password(user)
                invitations.queue(user)
            else:
                user.activated_at = now()
            db.session.add(user)
            db.session.commit()
            if invite:
                invitations.kick()
            initial = request.form.get("initial", "").strip()
            if initial and initial != "0":
                try:
                    topup(current_user, user, initial, money=request.form.get("initial_money") or None,
                          payment_method=request.form.get("payment_method") or "efectivo", concept="Saldo inicial")
                except WalletError as err:
                    flash(f"Usuario creado, pero no se pudo cargar el saldo inicial: {err.message}", "error")
            flash(f"Usuario «{user.name}» dado de alta." + (" Se le está enviando la invitación por correo."
                                                             if invite else ""), "ok")
            if invite and not mailer.configured():
                flash("El correo no está configurado: la invitación no saldrá hasta que lo configures en "
                      "Informes → Servidor de correo. Mientras, puedes copiar el enlace desde la ficha.", "error")
            return redirect(url_for("admin.user_detail", user_id=user.id))
    return render_template("admin/user_form.html", user=user, creating=True, methods=PAYMENT_METHODS,
                           suggested_password=secrets.token_urlsafe(6), coin_price=str(Setting.coin_price()),
                           mail_ok=mailer.configured())


@bp.route("/usuarios/<int:user_id>/invitar", methods=["POST"])
@admin_required
def user_invite(user_id):
    """(Re)envía la invitación o, si ya activó su cuenta, un enlace para cambiar la contraseña."""
    user = db.get_or_404(User, user_id)
    if not user.email:
        flash("El usuario no tiene email: añádelo en «Editar».", "error")
    elif user.activated_at:
        try:
            invitations.send_reset(user)
            flash(f"Enlace para cambiar la contraseña enviado a {user.email}.", "ok")
        except mailer.MailError as err:
            flash(str(err), "error")
    else:
        invitations.queue(user)
        db.session.commit()
        invitations.kick()
        flash(f"Invitación en cola de envío a {user.email}.", "ok")
    return redirect(url_for("admin.user_detail", user_id=user.id))


@bp.route("/usuarios/<int:user_id>/enlace", methods=["POST"])
@admin_required
def user_link(user_id):
    """Muestra el enlace de activación para enviarlo por otro medio (WhatsApp, en mano...)."""
    user = db.get_or_404(User, user_id)
    purpose = "recuperar" if user.activated_at else "invitacion"
    session["access_link"] = {"user": user.id, "url": invitations.links(user, purpose)["action"], "purpose": purpose}
    return redirect(url_for("admin.user_detail", user_id=user.id))


@bp.route("/usuarios/invitar-pendientes", methods=["POST"])
@admin_required
def invite_pending():
    users = User.query.filter(User.activated_at.is_(None), User.active.is_(True), User.email.isnot(None),
                              User.invite_status.in_(("error", None))).all()
    for u in users:
        invitations.queue(u)
    db.session.commit()
    invitations.kick()
    flash(f"{len(users)} invitaciones en cola de envío.", "ok")
    return redirect(url_for("admin.users", rol="pendientes"))


# ---------------------------------------------------------------- importar

@bp.route("/usuarios/plantilla.csv")
@admin_required
def import_template():
    data = "\ufeffNombre;Apellidos;Email;Teléfono\nAna;García López;ana@ejemplo.org;600111222\n"
    return Response(data, mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=plantilla-usuarios.csv"})


@bp.route("/usuarios/importar", methods=["GET", "POST"])
@admin_required
def import_users():
    if request.method == "POST":
        upload = request.files.get("file")
        if not upload or not upload.filename:
            flash("Elige un fichero CSV o Excel.", "error")
            return redirect(url_for("admin.import_users"))
        try:
            rows = importer.parse(upload.filename, upload.read())
        except importer.ImportError_ as err:
            flash(str(err), "error")
            return redirect(url_for("admin.import_users"))
        token = importer.save_preview(current_app.instance_path, rows)
        return redirect(url_for("admin.import_preview", token=token))
    return render_template("admin/import.html")


@bp.route("/usuarios/importar/<token>", methods=["GET", "POST"])
@admin_required
def import_preview(token):
    rows = importer.load_preview(current_app.instance_path, token)
    if rows is None:
        flash("La vista previa ha caducado. Vuelve a subir el fichero.", "error")
        return redirect(url_for("admin.import_users"))
    packages = Package.query.filter_by(active=True).order_by(Package.name).all()
    if request.method == "GET":
        counts = {k: sum(1 for r in rows if r["status"] == k) for k in ("nueva", "existe", "error")}
        return render_template("admin/import_preview.html", rows=rows, counts=counts, token=token,
                               packages=packages, mail_ok=mailer.configured())

    f = request.form
    new_rows = [r for r in rows if r["status"] == "nueva"]
    already = importer.emails_taken([r["email"] for r in new_rows])
    taken_names = {u for (u,) in User.query.with_entities(User.username)}
    invite = bool(f.get("invite"))
    created = []
    for r in new_rows:
        if r["email"] in already:
            continue
        username, k = r["username"], 2
        while username in taken_names:
            username = f"{r['username']}{k}"
            k += 1
        taken_names.add(username)
        user = User(name=r["name"], username=username, email=r["email"], phone=r["phone"] or None, active=True,
                    can_sell=bool(f.get("can_sell")), can_topup=bool(f.get("can_topup")))
        invitations.new_random_password(user)
        if invite:
            invitations.queue(user)
        db.session.add(user)
        created.append(user)
    db.session.commit()
    msg = f"{len(created)} personas dadas de alta."
    if created and f.get("package_id"):
        try:
            n, name, tokens = _assign(created, f)
            msg += f" Paquete «{name}» ({tokens}) asignado."
        except WalletError as err:
            flash(f"No se pudo asignar el paquete: {err.message}", "error")
    importer.drop_preview(current_app.instance_path, token)
    if invite and created:
        invitations.kick()
        msg += " Se están enviando las invitaciones por correo."
    flash(msg, "ok")
    return redirect(url_for("admin.users", rol="pendientes"))


@bp.route("/usuarios/<int:user_id>")
@admin_required
def user_detail(user_id):
    user = db.get_or_404(User, user_id)
    expire_due(user.id)
    page = request.args.get("page", 1, type=int)
    pagination = (Transaction.query.filter_by(user_id=user.id).order_by(Transaction.id.desc())
                  .paginate(page=page, per_page=30, error_out=False))
    link = session.pop("access_link", None)
    if link and link.get("user") != user.id:
        link = None
    pockets = user.live_pockets(include_empty=True)
    old_pockets = user.pockets.filter(Pocket.expired.is_(True)).order_by(Pocket.expires_at.desc()).limit(10).all()
    packages = Package.query.filter_by(active=True).order_by(Package.name).all()
    return render_template("admin/user_detail.html", user=user, pagination=pagination, methods=PAYMENT_METHODS,
                           coin_price=str(Setting.coin_price()), pockets=pockets, old_pockets=old_pockets,
                           packages=packages, access_link=link, mail_ok=mailer.configured())


@bp.route("/usuarios/<int:user_id>/editar", methods=["GET", "POST"])
@admin_required
def user_edit(user_id):
    user = db.get_or_404(User, user_id)
    if request.method == "POST":
        error = _fill_user(user, request.form, creating=False)
        if error:
            db.session.rollback()
            flash(error, "error")
        else:
            db.session.commit()
            if user.id == current_user.id and request.form.get("password"):
                login_user(user, remember=True)  # quien cambia su propia contraseña sigue dentro
            flash("Cambios guardados.", "ok")
            return redirect(url_for("admin.user_detail", user_id=user.id))
    return render_template("admin/user_form.html", user=user, creating=False)


@bp.route("/usuarios/<int:user_id>/recargar", methods=["POST"])
@admin_required
def user_topup(user_id):
    user = db.get_or_404(User, user_id)
    method = request.form.get("payment_method", "efectivo")
    try:
        if method not in PAYMENT_METHODS:
            raise WalletError("Forma de pago no válida.")
        tx = topup(current_user, user, request.form.get("coins"), money=request.form.get("money"),
                   payment_method=method, concept=request.form.get("concept"))
        flash(f"Recarga de {tx.amount} registrada. Saldo: {tx.balance_after}.", "ok")
    except WalletError as err:
        flash(err.message, "error")
    return redirect(url_for("admin.user_detail", user_id=user.id))


@bp.route("/usuarios/<int:user_id>/ajustar", methods=["POST"])
@admin_required
def user_adjust(user_id):
    user = db.get_or_404(User, user_id)
    try:
        tx = adjust(current_user, user, request.form.get("delta"), request.form.get("concept"),
                    pocket_id=request.form.get("pocket_id", type=int))
        flash(f"Ajuste registrado. Saldo: {tx.balance_after}.", "ok")
    except WalletError as err:
        flash(err.message, "error")
    return redirect(url_for("admin.user_detail", user_id=user.id))


# ---------------------------------------------------------------- movimientos

def _tx_query():
    query = Transaction.query
    a = request.args
    if a.get("tipo") in KIND_LABELS:
        query = query.filter(Transaction.kind == a["tipo"])
    if a.get("usuario", type=int):
        query = query.filter(or_(Transaction.user_id == a.get("usuario", type=int),
                                 Transaction.operator_id == a.get("usuario", type=int)))
    for field, op in (("desde", "ge"), ("hasta", "lt")):
        if a.get(field):
            try:
                d = datetime.strptime(a[field], "%Y-%m-%d")
            except ValueError:
                continue
            if op == "ge":
                query = query.filter(Transaction.created_at >= d)
            else:
                query = query.filter(Transaction.created_at < d + timedelta(days=1))
    if a.get("q"):
        like = f"%{a['q'].strip()}%"
        query = query.join(User, User.id == Transaction.user_id).filter(
            or_(User.name.ilike(like), User.username.ilike(like), Transaction.concept.ilike(like)))
    return query.order_by(Transaction.id.desc())


@bp.route("/movimientos")
@admin_required
def transactions():
    page = request.args.get("page", 1, type=int)
    pagination = _tx_query().paginate(page=page, per_page=50, error_out=False)
    staff = User.query.filter(or_(User.can_sell.is_(True), User.can_topup.is_(True), User.is_admin.is_(True))) \
        .order_by(User.name).all()
    return render_template("admin/transactions.html", pagination=pagination, kinds=KIND_LABELS, staff=staff)


@bp.route("/movimientos.csv")
@admin_required
def transactions_csv():
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["id", "fecha", "tipo", "usuario", "monedas", "saldo_despues", "unidades", "concepto", "detalle",
                "operador", "forma_pago", "euros", "anulado", "anula_a"])
    for t in _tx_query().all():
        w.writerow([t.id, t.created_at.strftime("%Y-%m-%d %H:%M:%S"), t.kind_label, t.user.name, t.amount,
                    t.balance_after, t.units, t.concept or "",
                    " | ".join(f"{i.quantity}x {i.name} @{i.unit_price}" for i in t.items),
                    t.operator.name if t.operator else "", t.payment_label,
                    str(t.money).replace(".", ",") if t.money is not None else "", "sí" if t.annulled else "",
                    t.ref_id or ""])
    data = "﻿" + buf.getvalue()  # BOM para que Excel abra bien las tildes
    return Response(data, mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=movimientos-{datetime.now():%Y%m%d}.csv"})


@bp.route("/movimientos/<int:tx_id>/anular", methods=["POST"])
@admin_required
def transaction_annul(tx_id):
    tx = db.get_or_404(Transaction, tx_id)
    try:
        annul(current_user, tx, request.form.get("reason", ""))
        flash(f"Movimiento #{tx_id} anulado.", "ok")
    except WalletError as err:
        flash(err.message, "error")
    return redirect(request.form.get("back") or url_for("admin.transactions"))


# ---------------------------------------------------------------- paquetes

@bp.route("/paquetes", methods=["GET", "POST"])
@admin_required
def packages():
    if request.method == "POST":
        f = request.form
        pid = f.get("id", type=int)
        package = db.session.get(Package, pid) if pid else Package()
        name = f.get("name", "").strip()
        tokens = f.get("tokens", type=int)
        mode = f.get("expiry_mode", "none")
        error = None
        days, on_date = None, None
        if not name or not tokens or tokens < 1:
            error = "Indica el nombre y un número de tokens mayor que cero."
        elif mode == "days":
            days = f.get("expiry_days", type=int)
            if not days or days < 1:
                error = "Indica cuántos días dura el paquete."
        elif mode == "date":
            try:
                on_date = datetime.strptime(f.get("expiry_date", ""), "%Y-%m-%d").date()
            except ValueError:
                error = "Indica la fecha de caducidad."
        else:
            mode = "none"
        if error:
            flash(error, "error")
            return redirect(url_for("admin.packages", editar=pid) if pid else url_for("admin.packages"))
        package.name, package.tokens, package.expiry_mode = name, tokens, mode
        package.expiry_days, package.expiry_date = days, on_date
        package.description = f.get("description", "").strip() or None
        package.transferable = bool(f.get("transferable"))
        package.active = bool(f.get("active")) if pid else True
        db.session.add(package)
        db.session.commit()
        flash("Paquete guardado.", "ok")
        return redirect(url_for("admin.packages"))
    items = Package.query.order_by(Package.active.desc(), Package.name).all()
    edit = db.session.get(Package, request.args.get("editar", type=int)) if request.args.get("editar") else None
    return render_template("admin/packages.html", packages=items, edit=edit)


# ---------------------------------------------------------------- informes por email

@bp.route("/informes", methods=["GET", "POST"])
@admin_required
def reports():
    from .. import reports as rp
    if request.method == "POST":
        f = request.form
        freq = f.get("report_frequency")
        if freq not in rp.FREQUENCIES:
            freq = "semanal"
        to = rp.recipients({"report_recipients": f.get("report_recipients", "")})
        security = f.get("smtp_security")
        Setting.set("report_enabled", "1" if f.get("report_enabled") else "0")
        Setting.set("report_frequency", freq)
        Setting.set("report_weekday", str(min(max(f.get("report_weekday", 0, type=int), 0), 6)))
        Setting.set("report_monthday", str(min(max(f.get("report_monthday", 1, type=int), 1), 28)))
        Setting.set("report_hour", str(min(max(f.get("report_hour", 8, type=int), 0), 23)))
        Setting.set("report_recipients", ", ".join(to))
        Setting.set("smtp_host", f.get("smtp_host", "").strip())
        Setting.set("smtp_port", str(f.get("smtp_port", 587, type=int)))
        Setting.set("smtp_security", security if security in ("starttls", "ssl", "none") else "starttls")
        Setting.set("smtp_user", f.get("smtp_user", "").strip())
        Setting.set("smtp_from", f.get("smtp_from", "").strip())
        if f.get("smtp_password"):
            Setting.set("smtp_password", f.get("smtp_password"))
        if f.get("smtp_password_clear"):
            Setting.set("smtp_password", "")
        db.session.commit()
        rp.reset_schedule()
        db.session.commit()
        if Setting.flag("report_enabled") and not to:
            flash("El informe está activado pero no hay destinatarios válidos.", "error")
        else:
            flash("Configuración del informe guardada.", "ok")
        return redirect(url_for("admin.reports"))
    s = Setting.all()
    logs = ReportLog.query.order_by(ReportLog.id.desc()).limit(20).all()
    start, end = rp.current_period()
    return render_template("admin/reports.html", s=s, logs=logs, frequencies=rp.FREQUENCIES, weekdays=rp.WEEKDAYS,
                           schedule=rp.describe_schedule(s), next_slot=rp.next_slot(s), recipients=rp.recipients(s),
                           period_start=start, period_end=end - timedelta(days=1),
                           cron_url=(s["base_url"] or request.host_url.rstrip("/"))
                           + url_for("tasks", token=s["cron_token"] or "-"))


def _report_period():
    from .. import reports as rp
    try:
        start = datetime.strptime(request.values.get("desde", ""), "%Y-%m-%d")
        end = datetime.strptime(request.values.get("hasta", ""), "%Y-%m-%d") + timedelta(days=1)
        if end <= start:
            raise ValueError
        return start, end
    except ValueError:
        return rp.current_period()


@bp.route("/informes/vista-previa")
@admin_required
def report_preview():
    from .. import reports as rp
    start, end = _report_period()
    expire_due()
    html, _ = rp.render_report(rp.build_report(start, end))
    return html


@bp.route("/informes/enviar", methods=["POST"])
@admin_required
def report_send():
    from .. import reports as rp
    start, end = _report_period()
    to = rp.recipients()
    if request.form.get("solo_yo"):
        to = [current_user.email] if current_user.email else []
        if not to:
            flash("Tu usuario no tiene email. Añádelo en Usuarios → tu ficha → Editar.", "error")
            return redirect(url_for("admin.reports"))
    expire_due()
    log = rp.send_report(start, end, trigger="manual", to=to)
    if log.ok:
        flash(f"Informe enviado a {log.recipients}.", "ok")
    else:
        flash(log.error, "error")
    return redirect(url_for("admin.reports"))


# ---------------------------------------------------------------- copias de seguridad

@bp.route("/copias", methods=["GET", "POST"])
@admin_required
def backups():
    if request.method == "POST":
        f = request.form
        freq = f.get("backup_frequency") if f.get("backup_frequency") in bk.FREQUENCIES else "diaria"
        Setting.set("backup_enabled", "1" if f.get("backup_enabled") else "0")
        Setting.set("backup_frequency", freq)
        Setting.set("backup_hour", str(min(max(f.get("backup_hour", 3, type=int), 0), 23)))
        Setting.set("backup_weekday", str(min(max(f.get("backup_weekday", 0, type=int), 0), 6)))
        Setting.set("backup_keep_days", str(min(max(f.get("backup_keep_days", 14, type=int), 1), 365)))
        Setting.set("backup_alert", "1" if f.get("backup_alert") else "0")
        offsite = f.get("backup_offsite_email", "").strip()
        if offsite and not importer.EMAIL_RE.match(offsite.lower()):
            flash("El email para la copia externa no es válido.", "error")
            return redirect(url_for("admin.backups"))
        Setting.set("backup_offsite_email", offsite)
        pwd = f.get("backup_password", "")
        if pwd:
            if len(pwd) < 12:
                flash("La contraseña de las copias debe tener al menos 12 caracteres.", "error")
                return redirect(url_for("admin.backups"))
            if pwd != f.get("backup_password2", ""):
                flash("Las contraseñas de las copias no coinciden.", "error")
                return redirect(url_for("admin.backups"))
            Setting.set("backup_password", pwd)
        db.session.commit()
        bk.reset_schedule()
        db.session.commit()
        if offsite and not Setting.get("backup_password"):
            flash("Para enviar copias fuera del servidor hace falta una contraseña de cifrado.", "error")
        flash("Configuración de las copias guardada.", "ok")
        return redirect(url_for("admin.backups"))
    s = Setting.all()
    files = bk.list_backups()
    logs = BackupLog.query.order_by(BackupLog.id.desc()).limit(15).all()
    return render_template("admin/backups.html", s=s, files=files, logs=logs, frequencies=bk.FREQUENCIES,
                           weekdays=WEEKDAYS,
                           schedule=bk.describe_schedule(s), next_slot=bk.next_slot(s), warning=bk.health(),
                           folder=bk.backup_dir(), last_ok=bk.last_success(), mail_ok=mailer.configured())


@bp.route("/copias/ahora", methods=["POST"])
@admin_required
def backup_now():
    log = bk.create_backup(trigger="manual", offsite=bool(request.form.get("offsite")))
    if log.ok:
        flash(f"Copia hecha y verificada: {log.filename} ({log.size // 1024} KB)."
              + (f" Copia externa: {log.offsite}." if log.offsite else ""), "ok")
    else:
        flash(f"La copia ha fallado: {log.error}", "error")
    return redirect(url_for("admin.backups"))


def _backup_file(name):
    match = next((b for b in bk.list_backups() if b["name"] == name), None)
    if not match:
        abort(404)
    return match


@bp.route("/copias/descargar/<name>")
@admin_required
def backup_download(name):
    b = _backup_file(name)
    return send_file(b["path"], mimetype="application/zip", as_attachment=True, download_name=b["name"])


@bp.route("/copias/verificar/<name>", methods=["POST"])
@admin_required
def backup_verify(name):
    b = _backup_file(name)
    try:
        with open(b["path"], "rb") as fh:
            manifest = bk.verify_zip(fh.read())
        counts = manifest.get("counts", {})
        flash(f"{name}: correcta. {counts.get('users', '?')} usuarios, {counts.get('transactions', '?')} movimientos.",
              "ok")
    except bk.BackupError as err:
        flash(f"{name}: {err}", "error")
    return redirect(url_for("admin.backups"))


@bp.route("/copias/restaurar", methods=["POST"])
@admin_required
def backup_restore():
    f = request.form
    if f.get("confirm", "").strip().upper() != "RESTAURAR":
        flash("Para restaurar escribe RESTAURAR en la casilla de confirmación.", "error")
        return redirect(url_for("admin.backups") + "#restaurar")
    if not current_user.check_password(f.get("admin_password", "")):
        flash("Tu contraseña de administrador no es correcta.", "error")
        return redirect(url_for("admin.backups") + "#restaurar")
    upload = request.files.get("file")
    if upload and upload.filename:
        blob, source = upload.read(), upload.filename
    elif f.get("name"):
        b = _backup_file(f["name"])
        with open(b["path"], "rb") as fh:
            blob, source = fh.read(), b["name"]
    else:
        flash("Elige una copia del listado o sube un fichero.", "error")
        return redirect(url_for("admin.backups") + "#restaurar")
    app = current_app._get_current_object()
    try:
        manifest, restart = bk.restore(app, blob, f.get("password") or Setting.get("backup_password"))
    except bk.BackupError as err:
        flash(f"No se ha restaurado nada: {err}", "error")
        return redirect(url_for("admin.backups") + "#restaurar")
    logout_user()  # los datos han cambiado (también los usuarios): se vuelve a entrar
    db.session.add(BackupLog(trigger="restaurada", filename=source[:255], ok=True))
    db.session.commit()
    flash(f"Copia restaurada ({source}, del {manifest.get('created', '')[:16].replace('T', ' ')}). "
          "Se guardó antes una copia del estado anterior.", "ok")
    if restart:
        flash("La copia traía otra clave secreta: la aplicación se reiniciará y habrá que volver a entrar.", "error")
    return redirect(url_for("auth.login"))


# ---------------------------------------------------------------- app Android

@bp.route("/app-android/regenerar", methods=["POST"])
@admin_required
def apk_rebuild():
    from .main import apk_path
    folder = os.path.join(current_app.instance_path, "android")
    for f in os.listdir(folder) if os.path.isdir(folder) else []:
        if f.endswith(".apk"):
            os.remove(os.path.join(folder, f))
    try:
        apk_path()
        flash("App Android generada de nuevo.", "ok")
    except Exception as err:  # noqa: BLE001
        flash(f"No se pudo generar la app: {err}", "error")
    return redirect(url_for("admin.settings") + "#android")


# ---------------------------------------------------------------- productos

@bp.route("/productos", methods=["GET", "POST"])
@admin_required
def products():
    if request.method == "POST":
        pid = request.form.get("id", type=int)
        product = db.session.get(Product, pid) if pid else Product()
        name = request.form.get("name", "").strip()
        price = request.form.get("price", type=int)
        if not name or not price or price < 1:
            flash("Indica el nombre y un precio en monedas mayor que cero.", "error")
        else:
            product.name, product.price = name, price
            product.position = request.form.get("position", type=int) or 0
            product.active = bool(request.form.get("active")) if pid else True
            db.session.add(product)
            db.session.commit()
            flash("Producto guardado.", "ok")
        return redirect(url_for("admin.products"))
    items = Product.query.order_by(Product.active.desc(), Product.position, Product.name).all()
    return render_template("admin/products.html", products=items)


# ---------------------------------------------------------------- ajustes

@bp.route("/ajustes", methods=["GET", "POST"])
@admin_required
def settings():
    if request.method == "POST":
        f = request.form
        org = f.get("org_name", "").strip()
        coin = f.get("coin_name", "").strip()
        price = f.get("coin_price", "").replace(",", ".").strip()
        url = normalize_url(f.get("base_url", ""))
        try:
            if float(price) < 0:
                raise ValueError
        except ValueError:
            flash("El precio por moneda no es válido.", "error")
            return redirect(url_for("admin.settings"))
        if not url:
            flash("La dirección web no es válida. Ejemplo: https://monedero.miasociacion.org", "error")
            return redirect(url_for("admin.settings"))
        Setting.set("org_name", org or Setting.DEFAULTS["org_name"])
        Setting.set("org_short", f.get("org_short", "").strip()[:24])
        Setting.set("base_url", url)
        Setting.set("brand_color", normalize_color(f.get("brand_color")) or Setting.DEFAULTS["brand_color"])
        Setting.set("coin_name", coin or Setting.DEFAULTS["coin_name"])
        Setting.set("coin_price", f"{float(price):.2f}")
        Setting.set("transfers_enabled", "1" if f.get("transfers_enabled") else "0")
        db.session.commit()
        flash("Ajustes guardados. Los móviles que ya tengan la app instalada verán el nuevo icono al reinstalarla.", "ok")
        return redirect(url_for("admin.settings"))
    s = Setting.all()
    from ..android import certificate_fingerprint, package_name
    folder = os.path.join(current_app.instance_path, "android")
    apk_files = sorted(f for f in os.listdir(folder) if f.endswith(".apk")) if os.path.isdir(folder) else []
    return render_template("admin/settings.html", s=s, brand_color=s["brand_color"], icon_modes=ICON_MODES,
                           icon_backgrounds=ICON_BACKGROUNDS, apk_ready=bool(apk_files),
                           apk_package=package_name(s["install_id"]) if s.get("install_id") else "",
                           apk_fingerprint=certificate_fingerprint(folder))


@bp.route("/ajustes/marca", methods=["POST"])
@admin_required
def branding():
    """Logo e icono de la app: subir, quitar y elegir de dónde sale el icono."""
    f, files = request.form, request.files
    folder = current_app.config["BRAND_DIR"]
    try:
        if f.get("logo_remove"):
            delete_image(folder, "logo")
            Setting.set("logo_version", "")
        elif files.get("logo") and files["logo"].filename:
            Setting.set("logo_version", save_image(files["logo"], folder, "logo"))
        if f.get("icon_remove"):
            delete_image(folder, "icon")
            Setting.set("icon_version", "")
        elif files.get("icon") and files["icon"].filename:
            Setting.set("icon_version", save_image(files["icon"], folder, "icon"))
    except ImageError as err:
        db.session.rollback()
        flash(str(err), "error")
        return redirect(url_for("admin.settings") + "#marca")
    mode = f.get("icon_mode") if f.get("icon_mode") in ICON_MODES else "initials"
    if mode == "logo" and not Setting.get("logo_version"):
        flash("Para usar el logo como icono, primero sube un logo. Se mantienen las iniciales.", "error")
        mode = "initials"
    if mode == "image" and not Setting.get("icon_version"):
        flash("Para usar una imagen propia como icono, sube la imagen. Se mantienen las iniciales.", "error")
        mode = "initials"
    Setting.set("icon_mode", mode)
    Setting.set("icon_bg", f.get("icon_bg") if f.get("icon_bg") in ICON_BACKGROUNDS else "brand")
    db.session.commit()
    flash("Logo e icono guardados. En los móviles con la app ya instalada, el icono nuevo aparece al reinstalarla.",
          "ok")
    return redirect(url_for("admin.settings") + "#marca")


@bp.route("/cartel")
@admin_required
def poster():
    """Cartel imprimible con el QR de la dirección de la app e instrucciones para instalarla."""
    url = Setting.get("base_url") or request.host_url.rstrip("/")
    svg = segno.make(url, error="q").svg_inline(scale=10, border=2, dark="#000000", light="#ffffff", omitsize=True)
    return render_template("admin/poster.html", url=url, qr_svg=svg)
