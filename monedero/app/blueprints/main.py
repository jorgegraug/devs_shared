import os
import re
import secrets
import threading
from functools import wraps

import segno
from flask import Blueprint, abort, current_app, jsonify, render_template, request, send_file
from flask_login import current_user, login_required
from sqlalchemy import or_

from ..extensions import db
from ..models import PAYMENT_METHODS, Product, Setting, Transaction, User
from ..wallet import (WalletError, expire_due, make_qr_token, make_receive_token, read_qr_token, read_receive_token,
                      sell, topup, transfer)

bp = Blueprint("main", __name__)


def require(flag):
    def deco(view):
        @wraps(view)
        @login_required
        def wrapper(*args, **kwargs):
            if not getattr(current_user, flag):
                abort(403)
            return view(*args, **kwargs)
        return wrapper
    return deco


def tx_json(tx, viewer=None):
    data = {
        "id": tx.id, "kind": tx.kind, "kind_label": tx.kind_label, "amount": tx.amount,
        "balance_after": tx.balance_after, "concept": tx.concept or "", "annulled": tx.annulled,
        "date": tx.created_at.strftime("%d/%m/%Y %H:%M"),
        "counterpart": tx.counterpart.name if tx.counterpart else None,
    }
    if viewer is None or viewer.id != tx.user_id:
        data["user"] = tx.user.name
    return data


def error_json(err, status=400):
    return jsonify(ok=False, code=err.code, message=err.message, **err.extra), status


def pocket_json(p):
    return {"id": p.id, "name": p.name, "balance": p.balance, "paid": p.is_paid, "transferable": p.transferable,
            "expires": p.expires_at.strftime("%d/%m/%Y") if p.expires_at else None}


def svg_qr(data):
    return segno.make(data, error="m").svg_inline(scale=6, border=2, dark="#000000", light="#ffffff", omitsize=True)


# ---------------------------------------------------------------- páginas

@bp.route("/")
@login_required
def home():
    expire_due(current_user.id)
    recent = (Transaction.query.filter_by(user_id=current_user.id)
              .order_by(Transaction.id.desc()).limit(5).all())
    return render_template("app/home.html", recent=recent, qr_ttl=current_app.config["QR_TTL"],
                           pockets=current_user.live_pockets(), transfers=Setting.flag("transfers_enabled"))


@bp.route("/enviar")
@login_required
def transfer_page():
    if not Setting.flag("transfers_enabled"):
        abort(404)
    expire_due(current_user.id)
    pockets = [p for p in current_user.live_pockets(include_empty=True) if p.transferable and (p.balance or p.is_paid)]
    recent = (Transaction.query.filter(Transaction.user_id == current_user.id,
                                       Transaction.kind.in_(("traspaso_enviado", "traspaso_recibido")))
              .order_by(Transaction.id.desc()).limit(10).all())
    return render_template("app/transfer.html", pockets=pockets, recent=recent)


# ---------------------------------------------------------------- app para el móvil

_apk_lock = threading.Lock()


def apk_path():
    """Ruta de la APK de esta asociación; se genera (y se cachea) la primera vez o cuando cambia la marca."""
    from .. import APP_VERSION
    from ..android import apk_signature, build_apk
    from ..branding import ensure_icons, signature
    from PIL import Image

    s = Setting.all()
    if not s.get("install_id"):
        Setting.set("install_id", secrets.token_hex(8))
        db.session.commit()
        s = Setting.all()
    folder = os.path.join(current_app.instance_path, "android")
    icons = os.path.join(current_app.instance_path, "icons")
    sig = apk_signature(s, signature(s), APP_VERSION)
    path = os.path.join(folder, f"monedero-{sig}.apk")
    if os.path.exists(path):
        return path
    with _apk_lock:
        if os.path.exists(path):
            return path
        ensure_icons(icons, s, current_app.config["BRAND_DIR"])
        data = build_apk(
            install_id=s["install_id"], org_name=s["org_name"], label=s.get("org_short") or s["org_name"],
            url=s.get("base_url") or request.host_url, color=_brand_color(s), key_folder=folder,
            icon_192=Image.open(os.path.join(icons, "icon-192.png")),
            icon_maskable=Image.open(os.path.join(icons, "maskable-512.png")), version_name=APP_VERSION)
        os.makedirs(folder, exist_ok=True)
        for old in os.listdir(folder):  # versiones anteriores
            if old.startswith("monedero-") and old.endswith(".apk"):
                os.remove(os.path.join(folder, old))
        tmp = path + ".tmp"
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    return path


def _brand_color(s):
    from ..branding import palette
    return palette(s.get("brand_color"))["brand"]


def apk_filename():
    name = re.sub(r"[^a-z0-9]+", "-", (Setting.get("org_short") or Setting.get("org_name") or "").lower()).strip("-")
    return f"monedero-{name or 'app'}.apk"


@bp.route("/app")
def app_page():
    """Página pública con la descarga de la app Android y las instrucciones para iPhone."""
    return render_template("app/install.html", welcome=bool(request.args.get("bienvenida")),
                           apk_name=apk_filename())


@bp.route("/app/monedero.apk")
def apk():
    from ..android import ApkError
    try:
        path = apk_path()
    except ApkError as err:
        current_app.logger.error("No se pudo generar la APK: %s", err)
        abort(503)
    return send_file(path, mimetype="application/vnd.android.package-archive", as_attachment=True,
                     download_name=apk_filename(), max_age=0)


@bp.route("/movimientos")
@login_required
def history():
    page = request.args.get("page", 1, type=int)
    pagination = (Transaction.query.filter_by(user_id=current_user.id)
                  .order_by(Transaction.id.desc()).paginate(page=page, per_page=30, error_out=False))
    return render_template("app/history.html", pagination=pagination)


@bp.route("/vender")
@require("can_sell")
def sell_page():
    products = Product.query.filter_by(active=True).order_by(Product.position, Product.name).all()
    today = (Transaction.query.filter(Transaction.operator_id == current_user.id, Transaction.kind == "venta")
             .order_by(Transaction.id.desc()).limit(10).all())
    return render_template("app/sell.html", products=products, recent=today)


@bp.route("/recargar")
@require("can_topup")
def topup_page():
    recent = (Transaction.query.filter(Transaction.operator_id == current_user.id, Transaction.kind == "recarga")
              .order_by(Transaction.id.desc()).limit(10).all())
    return render_template("app/topup.html", methods=PAYMENT_METHODS, coin_price=str(Setting.coin_price()),
                           recent=recent)


# ---------------------------------------------------------------- API del monedero

@bp.route("/api/qr")
@login_required
def api_qr():
    token = make_qr_token(current_user)
    return jsonify(ok=True, token=token, svg=svg_qr(token), ttl=current_app.config["QR_TTL"],
                   balance=current_user.balance)


@bp.route("/api/qr-recibir")
@login_required
def api_receive_qr():
    """QR para que otro usuario me envíe tokens. No sirve para cobrarme."""
    return jsonify(ok=True, svg=svg_qr(make_receive_token(current_user)), username=current_user.username)


@bp.route("/api/estado")
@login_required
def api_state():
    if expire_due(current_user.id):
        db.session.refresh(current_user)
    last = Transaction.query.filter_by(user_id=current_user.id).order_by(Transaction.id.desc()).first()
    return jsonify(ok=True, balance=current_user.balance, last=tx_json(last, current_user) if last else None,
                   pockets=[pocket_json(p) for p in current_user.live_pockets()])


@bp.route("/api/destinatario", methods=["POST"])
@login_required
def api_recipient():
    """Identifica a quién se envían tokens: por su QR (de recibir o de pago, sin gastarlo) o por su usuario exacto."""
    data = request.get_json(silent=True) or {}
    try:
        if data.get("token"):
            user = read_receive_token(data["token"])
        else:
            username = (data.get("username") or "").strip().lstrip("@").lower()
            user = User.query.filter_by(username=username, active=True).first() if username else None
            if not user:
                raise WalletError("No existe ningún usuario con ese nombre de usuario.", "no_encontrado")
        if user.id == current_user.id:
            raise WalletError("No puedes enviarte tokens a ti mismo.", "mismo_usuario")
    except WalletError as err:
        return error_json(err)
    return jsonify(ok=True, user={"id": user.id, "name": user.name, "username": user.username})


@bp.route("/api/traspaso", methods=["POST"])
@login_required
def api_transfer():
    data = request.get_json(silent=True) or {}
    try:
        recipient = db.session.get(User, int(data.get("recipient_id") or 0))
        tx = transfer(current_user, recipient, data.get("amount"), pocket_id=data.get("pocket_id"),
                      concept=data.get("concept"))
    except WalletError as err:
        return error_json(err)
    return jsonify(ok=True, recipient=tx.counterpart.name, amount=-tx.amount, balance=tx.balance_after)


@bp.route("/api/venta", methods=["POST"])
@require("can_sell")
def api_sell():
    data = request.get_json(silent=True) or {}
    try:
        tx = sell(current_user, data.get("token"), items=data.get("items"),
                  free_amount=data.get("free_amount"), concept=data.get("concept"))
    except WalletError as err:
        return error_json(err, 409 if err.code == "sin_saldo" else 400)
    return jsonify(ok=True, buyer=tx.user.name, total=-tx.amount, units=tx.units, balance=tx.balance_after, id=tx.id)


@bp.route("/api/identificar", methods=["POST"])
@require("can_topup")
def api_identify():
    """Lee el QR del cliente sin gastarlo, para que el recargador vea a quién va a recargar."""
    data = request.get_json(silent=True) or {}
    try:
        user, _ = read_qr_token(data.get("token"))
    except WalletError as err:
        return error_json(err)
    return jsonify(ok=True, user={"id": user.id, "name": user.name, "username": user.username, "balance": user.balance})


@bp.route("/api/usuarios")
@require("can_topup")
def api_users():
    """Búsqueda manual para recargar a quien no tiene el móvil a mano."""
    q = request.args.get("q", "").strip()
    if len(q) < 2:
        return jsonify(ok=True, users=[])
    like = f"%{q}%"
    users = (User.query.filter(User.active.is_(True), or_(User.name.ilike(like), User.username.ilike(like),
                                                           User.email.ilike(like), User.phone.ilike(like)))
             .order_by(User.name).limit(15).all())
    return jsonify(ok=True, users=[{"id": u.id, "name": u.name, "username": u.username, "balance": u.balance}
                                   for u in users])


@bp.route("/api/recarga", methods=["POST"])
@require("can_topup")
def api_topup():
    data = request.get_json(silent=True) or {}
    method = data.get("payment_method") or "efectivo"
    if method not in PAYMENT_METHODS:
        return jsonify(ok=False, code="dato_invalido", message="Forma de pago no válida."), 400
    try:
        nonce = None
        if data.get("token"):
            user, nonce = read_qr_token(data["token"])
        else:
            user = db.session.get(User, int(data.get("user_id") or 0))
            if not user:
                raise WalletError("Usuario no encontrado.", "dato_invalido")
        tx = topup(current_user, user, data.get("coins"), money=data.get("money"), payment_method=method,
                   concept=data.get("concept"), nonce=nonce)
    except WalletError as err:
        return error_json(err)
    return jsonify(ok=True, user=tx.user.name, coins=tx.amount, balance=tx.balance_after, id=tx.id)
