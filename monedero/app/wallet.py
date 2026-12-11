"""Operaciones del monedero: QR, ventas, recargas, paquetes, traspasos, caducidades, ajustes y anulaciones.

Cada usuario tiene varios contenedores (Pocket): «Saldo» (lo pagado, nunca caduca) y los paquetes asignados (pueden
caducar). User.balance es siempre la suma de sus contenedores vigentes.

Todas las variaciones de saldo se hacen con UPDATE condicionales (balance = balance - x WHERE balance >= x), de modo
que dos operaciones simultáneas nunca pueden dejar un contenedor ni un monedero en negativo: si chocan, se deshace
todo y se reintenta.
"""

import secrets
from datetime import datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from flask import current_app
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .extensions import db
from .models import (ANULACION, AJUSTE, ASIGNACION, CADUCIDAD, PAID_POCKET_NAME, POCKET_PAGO, POCKET_PAQUETE,
                     RECARGA, TRASPASO_IN, TRASPASO_OUT, VENTA, Pocket, PocketMove, Product, SaleItem,
                     Setting, Transaction, User, now)

QR_PREFIX = "MON1:"       # QR de pago (caduca en minutos, un solo uso)
RECEIVE_PREFIX = "MONR1:"  # QR para recibir traspasos (no sirve para cobrar)
RECEIVE_TTL = 30 * 24 * 3600
MAX_AMOUNT = 100000
RETRIES = 3


class WalletError(Exception):
    """Error de negocio con un mensaje apto para mostrar al usuario."""

    def __init__(self, message, code="error", **extra):
        super().__init__(message)
        self.message = message
        self.code = code
        self.extra = extra


class _Conflict(Exception):
    """Otra operación ha cambiado un saldo a la vez: se deshace y se reintenta."""


# ---------------------------------------------------------------- QR

def _serializer(salt):
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=salt)


def make_qr_token(user):
    """Token firmado, de un solo uso y con caducidad, que autoriza a cobrar del monedero."""
    return QR_PREFIX + _serializer("monedero-qr").dumps({"u": user.id, "n": secrets.token_urlsafe(12)})


def make_receive_token(user):
    """Token para que otro usuario identifique a quién envía tokens. No permite cobrar."""
    return RECEIVE_PREFIX + _serializer("monedero-recibir").dumps({"u": user.id})


def read_qr_token(token):
    """QR de pago -> (usuario, nonce) o WalletError."""
    token = (token or "").strip()
    if token.startswith(RECEIVE_PREFIX):
        raise WalletError("Este es un QR para recibir traspasos, no para pagar. Pide el código de pago.", "qr_invalido")
    if not token.startswith(QR_PREFIX):
        raise WalletError("Este código QR no es de un monedero.", "qr_invalido")
    try:
        data = _serializer("monedero-qr").loads(token[len(QR_PREFIX):], max_age=current_app.config["QR_TTL"])
    except SignatureExpired:
        raise WalletError("El QR ha caducado. Pide al cliente que lo actualice.", "qr_caducado")
    except BadSignature:
        raise WalletError("Código QR no válido.", "qr_invalido")
    user = db.session.get(User, int(data["u"]))
    if not user or not user.active:
        raise WalletError("Este monedero no existe o está desactivado.", "usuario_inactivo")
    if Transaction.query.filter_by(qr_nonce=data["n"]).first():
        raise WalletError("Este QR ya se ha utilizado. Pide al cliente que lo actualice.", "qr_usado")
    return user, data["n"]


def read_receive_token(token):
    token = (token or "").strip()
    if token.startswith(QR_PREFIX):
        # También vale el QR de pago para identificar a alguien (sin gastarlo)
        user, _ = read_qr_token(token)
        return user
    if not token.startswith(RECEIVE_PREFIX):
        raise WalletError("Este código QR no es de un monedero.", "qr_invalido")
    try:
        data = _serializer("monedero-recibir").loads(token[len(RECEIVE_PREFIX):], max_age=RECEIVE_TTL)
    except (SignatureExpired, BadSignature):
        raise WalletError("Código QR no válido o caducado.", "qr_invalido")
    user = db.session.get(User, int(data["u"]))
    if not user or not user.active:
        raise WalletError("Este monedero no existe o está desactivado.", "usuario_inactivo")
    return user


# ---------------------------------------------------------------- utilidades

def parse_int(value, field="importe", minimum=1):
    try:
        n = int(str(value).strip())
    except (TypeError, ValueError):
        raise WalletError(f"El {field} debe ser un número entero.", "dato_invalido")
    if n < minimum or n > MAX_AMOUNT:
        raise WalletError(f"El {field} debe estar entre {minimum} y {MAX_AMOUNT}.", "dato_invalido")
    return n


def parse_money(value):
    if value in (None, ""):
        return None
    try:
        d = Decimal(str(value).replace(",", ".")).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise WalletError("El importe cobrado no es válido.", "dato_invalido")
    if d < 0:
        raise WalletError("El importe cobrado no puede ser negativo.", "dato_invalido")
    return d


def _balance(user_id):
    return db.session.query(User.balance).filter(User.id == user_id).scalar()


def _record(tx):
    """Inserta el movimiento; si el QR ya se ha usado (carrera entre dos lectores) deshace todo."""
    db.session.add(tx)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        raise WalletError("Este QR ya se ha utilizado. Pide al cliente que lo actualice.", "qr_usado")


def _retrying(fn):
    """Ejecuta fn() reintentando si otra operación ha cambiado los saldos a la vez."""
    for attempt in range(RETRIES):
        try:
            return fn()
        except _Conflict:
            db.session.rollback()
            if attempt == RETRIES - 1:
                raise WalletError("El monedero estaba ocupado con otra operación. Inténtalo de nuevo.", "conflicto")


# ---------------------------------------------------------------- contenedores

def paid_pocket(user_id):
    """Contenedor «Saldo» (lo pagado) del usuario; se crea la primera vez."""
    pocket = Pocket.query.filter_by(user_id=user_id, slot=POCKET_PAGO).first()
    if pocket:
        return pocket
    pocket = Pocket(user_id=user_id, kind=POCKET_PAGO, slot=POCKET_PAGO, name=PAID_POCKET_NAME, transferable=True)
    db.session.add(pocket)
    db.session.flush()
    return pocket


def package_pocket(user_id, name, expires_at, transferable, package_id=None):
    """Contenedor de paquete: se reutiliza si ya hay uno vigente igual (mismo paquete y caducidad)."""
    pocket = Pocket.query.filter_by(user_id=user_id, kind=POCKET_PAQUETE, package_id=package_id, name=name,
                                    expires_at=expires_at, transferable=transferable, expired=False).first()
    if not pocket:
        pocket = Pocket(user_id=user_id, kind=POCKET_PAQUETE, name=name, package_id=package_id,
                        expires_at=expires_at, transferable=transferable)
        db.session.add(pocket)
        db.session.flush()
    return pocket


def _credit(tx_moves, user_id, pocket_id, amount):
    db.session.execute(update(Pocket).where(Pocket.id == pocket_id).values(balance=Pocket.balance + amount))
    db.session.execute(update(User).where(User.id == user_id).values(balance=User.balance + amount))
    tx_moves.append(PocketMove(pocket_id=pocket_id, amount=amount))


def _live_pockets(user_id, only_transferable=False, pocket_id=None):
    """(id, saldo) de los contenedores vigentes con saldo, en orden de gasto. Lectura directa, sin caché."""
    q = select(Pocket.id, Pocket.balance, Pocket.kind, Pocket.expires_at).where(
        Pocket.user_id == user_id, Pocket.expired.is_(False), Pocket.balance > 0,
        (Pocket.expires_at.is_(None)) | (Pocket.expires_at > now()))
    if only_transferable:
        q = q.where(Pocket.transferable.is_(True))
    if pocket_id:
        q = q.where(Pocket.id == pocket_id)
    rows = db.session.execute(q).all()

    def order(r):
        if r.expires_at:
            return (0, r.expires_at, r.id)
        return (1 if r.kind != POCKET_PAGO else 2, datetime.max, r.id)
    return sorted(rows, key=order)


def _debit(user_id, total, rows):
    """Resta `total` de los contenedores `rows` (en ese orden). Devuelve los PocketMove o None si no alcanza."""
    if sum(r.balance for r in rows) < total:
        return None
    moves, remaining = [], total
    for r in rows:
        if remaining == 0:
            break
        take = min(r.balance, remaining)
        res = db.session.execute(update(Pocket).where(Pocket.id == r.id, Pocket.balance >= take)
                                 .values(balance=Pocket.balance - take))
        if res.rowcount != 1:
            raise _Conflict()
        moves.append(PocketMove(pocket_id=r.id, amount=-take))
        remaining -= take
    res = db.session.execute(update(User).where(User.id == user_id, User.balance >= total)
                             .values(balance=User.balance - total))
    if res.rowcount != 1:
        raise _Conflict()
    return moves


# ---------------------------------------------------------------- caducidad

def expire_due(user_id=None, commit=True):
    """Da de baja los contenedores caducados: su saldo restante se descuenta y queda registrado. Devuelve cuántos."""
    q = Pocket.query.filter(Pocket.expired.is_(False), Pocket.expires_at.isnot(None), Pocket.expires_at <= now())
    if user_id:
        q = q.filter(Pocket.user_id == user_id)
    count = 0
    for pocket in q.all():
        amount = db.session.query(Pocket.balance).filter(Pocket.id == pocket.id).scalar()
        res = db.session.execute(update(Pocket).where(Pocket.id == pocket.id, Pocket.balance == amount,
                                                      Pocket.expired.is_(False))
                                 .values(balance=0, expired=True))
        if res.rowcount != 1:
            continue
        if amount:
            db.session.execute(update(User).where(User.id == pocket.user_id).values(balance=User.balance - amount))
            tx = Transaction(kind=CADUCIDAD, user_id=pocket.user_id, amount=-amount,
                             balance_after=_balance(pocket.user_id),
                             concept=f"Caducidad de «{pocket.name}» ({pocket.expires_at.strftime('%d/%m/%Y')})")
            tx.moves = [PocketMove(pocket_id=pocket.id, amount=-amount)]
            db.session.add(tx)
        count += 1
    if count:
        db.session.flush()
        if commit:
            db.session.commit()
    return count


# ---------------------------------------------------------------- venta

def build_sale_lines(items, free_amount):
    """items = [{"product_id": 1, "quantity": 2}, ...]; free_amount = importe libre en monedas (opcional)."""
    lines = []
    for item in items or []:
        qty = parse_int(item.get("quantity"), "número de unidades")
        product = db.session.get(Product, int(item.get("product_id") or 0))
        if not product or not product.active:
            raise WalletError("Uno de los productos ya no está disponible.", "dato_invalido")
        lines.append({"product_id": product.id, "name": product.name, "unit_price": product.price, "quantity": qty})
    if free_amount not in (None, "", 0, "0"):
        lines.append({"product_id": None, "name": "Importe libre", "unit_price": parse_int(free_amount), "quantity": 1})
    if not lines:
        raise WalletError("Indica el importe de la venta.", "dato_invalido")
    total = sum(line["unit_price"] * line["quantity"] for line in lines)
    if total < 1 or total > MAX_AMOUNT:
        raise WalletError("El total de la venta no es válido.", "dato_invalido")
    return lines, total


def sell(seller, token, items=None, free_amount=None, concept=None):
    lines, total = build_sale_lines(items, free_amount)
    buyer, nonce = read_qr_token(token)
    if buyer.id == seller.id:
        raise WalletError("No puedes cobrarte a ti mismo.", "mismo_usuario")
    buyer_id, buyer_name = buyer.id, buyer.name
    concept = (concept or "").strip()[:255] or ", ".join(
        f"{line['quantity']}× {line['name']}" if line["product_id"] else line["name"] for line in lines)[:255]

    def run():
        expire_due(buyer_id, commit=False)
        moves = _debit(buyer_id, total, _live_pockets(buyer_id))
        if moves is None:
            db.session.commit()  # no se ha descontado nada; se guardan las caducidades procesadas
            balance = _balance(buyer_id)
            raise WalletError(f"{buyer_name} no puede comprar: no tiene monedas suficientes en el monedero.",
                              "sin_saldo", buyer=buyer_name, balance=balance, total=total)
        tx = Transaction(kind=VENTA, user_id=buyer_id, operator_id=seller.id, amount=-total,
                         balance_after=_balance(buyer_id), units=sum(line["quantity"] for line in lines),
                         qr_nonce=nonce, concept=concept)
        tx.items = [SaleItem(**line) for line in lines]
        tx.moves = moves
        _record(tx)
        db.session.commit()
        return tx
    return _retrying(run)


# ---------------------------------------------------------------- recarga (pagada: va a «Saldo», no caduca)

def topup(operator, user, coins, money=None, payment_method="efectivo", concept=None, nonce=None):
    coins = parse_int(coins, "número de monedas")
    if user.id == operator.id and not operator.is_admin:
        raise WalletError("No puedes recargar tu propio monedero.", "mismo_usuario")
    if not user.active:
        raise WalletError("Este monedero está desactivado.", "usuario_inactivo")
    pocket = paid_pocket(user.id)
    moves = []
    _credit(moves, user.id, pocket.id, coins)
    tx = Transaction(kind=RECARGA, user_id=user.id, operator_id=operator.id, amount=coins,
                     balance_after=_balance(user.id), money=parse_money(money), payment_method=payment_method,
                     qr_nonce=nonce, concept=(concept or "").strip()[:255] or None)
    tx.moves = moves
    _record(tx)
    db.session.commit()
    return tx


# ---------------------------------------------------------------- paquetes

def package_expiry(mode, days=None, on_date=None, start=None):
    """Fecha y hora de caducidad (final del día) según el modo del paquete."""
    start = start or now()
    if mode == "days" and days:
        return datetime.combine((start + timedelta(days=int(days))).date(), time(23, 59, 59))
    if mode == "date" and on_date:
        return datetime.combine(on_date, time(23, 59, 59))
    return None


def assign_package(operator, users, name, tokens, expires_at=None, transferable=False, package_id=None,
                   concept=None):
    """Asigna (regala) tokens a varios usuarios, cada uno en su contenedor del paquete. Devuelve nº de usuarios."""
    tokens = parse_int(tokens, "número de tokens")
    name = (name or "").strip()[:120]
    if not name:
        raise WalletError("Indica el nombre del paquete.", "dato_invalido")
    if expires_at and expires_at <= now():
        raise WalletError("La fecha de caducidad ya ha pasado.", "dato_invalido")
    users = [u for u in users if u.active]
    if not users:
        raise WalletError("No hay usuarios activos seleccionados.", "dato_invalido")
    for user in users:
        pocket = package_pocket(user.id, name, expires_at, transferable, package_id)
        moves = []
        _credit(moves, user.id, pocket.id, tokens)
        label = concept or (name + (f" · caduca el {expires_at.strftime('%d/%m/%Y')}" if expires_at else ""))
        tx = Transaction(kind=ASIGNACION, user_id=user.id, operator_id=operator.id, amount=tokens,
                         balance_after=_balance(user.id), concept=label[:255])
        tx.moves = moves
        db.session.add(tx)
    db.session.commit()
    return len(users)


def assign_saved_package(operator, users, package):
    if not package or not package.active:
        raise WalletError("El paquete no existe o está desactivado.", "dato_invalido")
    expires = package_expiry(package.expiry_mode, package.expiry_days, package.expiry_date)
    return assign_package(operator, users, package.name, package.tokens, expires, package.transferable, package.id)


# ---------------------------------------------------------------- traspasos entre usuarios

def transfer(sender, recipient, amount, pocket_id=None, concept=None):
    """Envía tokens de un contenedor del remitente (por defecto, «Saldo») a un contenedor equivalente del receptor."""
    if not Setting.flag("transfers_enabled"):
        raise WalletError("Los traspasos entre usuarios están desactivados.", "desactivado")
    amount = parse_int(amount, "número de tokens")
    if not recipient or not recipient.active:
        raise WalletError("El destinatario no existe o está desactivado.", "usuario_inactivo")
    if recipient.id == sender.id:
        raise WalletError("No puedes enviarte tokens a ti mismo.", "mismo_usuario")
    expire_due(sender.id)
    source = db.session.get(Pocket, int(pocket_id)) if pocket_id else paid_pocket(sender.id)
    if not source or source.user_id != sender.id or source.expired:
        raise WalletError("Ese contenedor no existe.", "dato_invalido")
    if not source.transferable:
        raise WalletError(f"Los tokens de «{source.name}» no se pueden traspasar.", "no_transferible")
    sender_id, recipient_id, source_id = sender.id, recipient.id, source.id
    s_kind, s_name, s_exp, s_pkg = source.kind, source.name, source.expires_at, source.package_id
    note = (concept or "").strip()[:200]

    def run():
        moves = _debit(sender_id, amount, _live_pockets(sender_id, pocket_id=source_id))
        if moves is None:
            db.session.rollback()
            raise WalletError(f"No tienes suficientes tokens en «{s_name}».", "sin_saldo")
        if s_kind == POCKET_PAGO:
            target = paid_pocket(recipient_id)
        else:
            target = package_pocket(recipient_id, s_name, s_exp, True, s_pkg)
        out = Transaction(kind=TRASPASO_OUT, user_id=sender_id, operator_id=sender_id, counterpart_id=recipient_id,
                          amount=-amount, balance_after=_balance(sender_id),
                          concept=f"A {recipient.name}" + (f": {note}" if note else ""))
        out.moves = moves
        db.session.add(out)
        db.session.flush()
        in_moves = []
        _credit(in_moves, recipient_id, target.id, amount)
        inc = Transaction(kind=TRASPASO_IN, user_id=recipient_id, operator_id=sender_id, counterpart_id=sender_id,
                          amount=amount, balance_after=_balance(recipient_id), ref_id=out.id,
                          concept=f"De {sender.name}" + (f": {note}" if note else ""))
        inc.moves = in_moves
        db.session.add(inc)
        db.session.flush()
        out.ref_id = inc.id
        db.session.commit()
        return out
    return _retrying(run)


# ---------------------------------------------------------------- administración

def adjust(operator, user, delta, concept, pocket_id=None):
    """Ajuste manual (+/-) desde administración sobre un contenedor (por defecto, «Saldo»)."""
    try:
        delta = int(str(delta).strip())
    except (TypeError, ValueError):
        raise WalletError("El ajuste debe ser un número entero (positivo o negativo).", "dato_invalido")
    if delta == 0 or abs(delta) > MAX_AMOUNT:
        raise WalletError("El ajuste no es válido.", "dato_invalido")
    if not (concept or "").strip():
        raise WalletError("Indica el motivo del ajuste.", "dato_invalido")
    pocket = db.session.get(Pocket, int(pocket_id)) if pocket_id else paid_pocket(user.id)
    if not pocket or pocket.user_id != user.id or pocket.expired:
        raise WalletError("Ese contenedor no existe o ha caducado.", "dato_invalido")
    user_id, pocket_id = user.id, pocket.id

    def run():
        if delta > 0:
            moves = []
            _credit(moves, user_id, pocket_id, delta)
        else:
            moves = _debit(user_id, -delta, _live_pockets(user_id, pocket_id=pocket_id))
            if moves is None:
                db.session.rollback()
                raise WalletError("Ese contenedor no tiene saldo suficiente para el ajuste.", "sin_saldo")
        tx = Transaction(kind=AJUSTE, user_id=user_id, operator_id=operator.id, amount=delta,
                         balance_after=_balance(user_id), concept=concept.strip()[:255])
        tx.moves = moves
        _record(tx)
        db.session.commit()
        return tx
    return _retrying(run)


def _reverse(operator, tx, reason):
    """Contramovimiento de tx usando su reparto entre contenedores. No hace commit."""
    moves = list(tx.moves)
    if not moves:  # movimientos anteriores a los contenedores: se tratan como «Saldo»
        moves = [PocketMove(pocket_id=paid_pocket(tx.user_id).id, amount=tx.amount)]
    new_moves = []
    for m in moves:
        if m.amount < 0:
            _credit(new_moves, tx.user_id, m.pocket_id, -m.amount)
        else:
            res = db.session.execute(update(Pocket).where(Pocket.id == m.pocket_id, Pocket.balance >= m.amount)
                                     .values(balance=Pocket.balance - m.amount))
            ok = res.rowcount == 1 and db.session.execute(
                update(User).where(User.id == tx.user_id, User.balance >= m.amount)
                .values(balance=User.balance - m.amount)).rowcount == 1
            if not ok:
                db.session.rollback()
                raise WalletError(f"{tx.user.name} ya ha gastado esos tokens: no hay saldo suficiente para anular.",
                                  "sin_saldo")
            new_moves.append(PocketMove(pocket_id=m.pocket_id, amount=-m.amount))
    tx.annulled = True
    reverse = Transaction(
        kind=ANULACION, user_id=tx.user_id, operator_id=operator.id, amount=-tx.amount,
        balance_after=_balance(tx.user_id), ref_id=tx.id, units=-tx.units if tx.kind == VENTA else 0,
        money=-tx.money if tx.money is not None else None, payment_method=tx.payment_method,
        concept=f"Anulación de {tx.kind_label.lower()} #{tx.id}" + (f": {reason.strip()}" if reason.strip() else ""),
    )
    reverse.moves = new_moves
    db.session.add(reverse)
    return reverse


def annul(operator, tx, reason=""):
    """Deshace un movimiento con un contramovimiento (el original queda marcado como anulado).

    En los traspasos se anulan las dos mitades (primero se retira lo recibido, luego se devuelve lo enviado).
    """
    if not tx.can_annul:
        raise WalletError("Este movimiento no se puede anular.", "dato_invalido")
    if tx.kind in (TRASPASO_OUT, TRASPASO_IN):
        out = tx if tx.kind == TRASPASO_OUT else tx.ref
        inc = out.ref if out else None
        if not out or not inc or out.annulled or inc.annulled:
            raise WalletError("No se encuentra la otra mitad del traspaso.", "dato_invalido")
        _reverse(operator, inc, reason)
        result = _reverse(operator, out, reason)
    else:
        result = _reverse(operator, tx, reason)
    db.session.commit()
    return result
