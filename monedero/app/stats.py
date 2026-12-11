"""Estadísticas de uso del monedero para el panel de administración.

Las ventas y recargas anuladas no cuentan (ni su contramovimiento), así que las cifras reflejan lo que de verdad ocurrió.
"""

from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func
from sqlalchemy.orm import aliased

from .extensions import db
from .models import ASIGNACION, CADUCIDAD, RECARGA, TRASPASO_OUT, VENTA, Pocket, PocketMove, SaleItem, Transaction, User

PERIODS = {"hoy": "Hoy", "7d": "7 días", "30d": "30 días", "mes": "Este mes", "todo": "Todo", "rango": "Rango"}


def resolve_period(period, desde=None, hasta=None):
    """Devuelve (inicio, fin_exclusivo, etiqueta) con fechas; None = sin límite."""
    today = date.today()
    if period == "hoy":
        start, end = today, today
    elif period == "7d":
        start, end = today - timedelta(days=6), today
    elif period == "mes":
        start, end = today.replace(day=1), today
    elif period == "todo":
        start, end = None, None
    elif period == "rango":
        try:
            start = datetime.strptime(desde, "%Y-%m-%d").date() if desde else None
            end = datetime.strptime(hasta, "%Y-%m-%d").date() if hasta else None
        except ValueError:
            start, end = today - timedelta(days=29), today
    else:
        start, end = today - timedelta(days=29), today
    to_dt = lambda d: datetime.combine(d, datetime.min.time()) if d else None  # noqa: E731
    return to_dt(start), to_dt(end + timedelta(days=1)) if end else None


def _scoped(query, start, end):
    if start:
        query = query.filter(Transaction.created_at >= start)
    if end:
        query = query.filter(Transaction.created_at < end)
    return query


def compute(start, end):
    s = db.session
    valid = lambda kind: _scoped(  # noqa: E731
        s.query(Transaction).filter(Transaction.kind == kind, Transaction.annulled.is_(False)), start, end)

    sales_n, sales_coins, sales_units, buyers = (
        valid(VENTA).with_entities(func.count(Transaction.id), func.coalesce(-func.sum(Transaction.amount), 0),
                                   func.coalesce(func.sum(Transaction.units), 0),
                                   func.count(func.distinct(Transaction.user_id))).one())
    top_n, top_coins, top_money = (
        valid(RECARGA).with_entities(func.count(Transaction.id), func.coalesce(func.sum(Transaction.amount), 0),
                                     func.coalesce(func.sum(Transaction.money), 0)).one())

    circulating, wallets_with_balance = s.query(func.coalesce(func.sum(User.balance), 0),
                                                func.count(User.id)).filter(User.balance > 0).one()
    users_total = s.query(func.count(User.id)).filter(User.active.is_(True)).scalar()

    day = func.date(Transaction.created_at)
    sales_by_day = dict(valid(VENTA).with_entities(day, -func.sum(Transaction.amount)).group_by(day).all())
    top_by_day = dict(valid(RECARGA).with_entities(day, func.sum(Transaction.amount)).group_by(day).all())

    # serie diaria continua (si el periodo es acotado y razonable)
    days = []
    if start and end and (end - start).days <= 92:
        d = start.date()
        while d < end.date():
            key = d.isoformat()
            days.append({"date": key, "label": d.strftime("%d/%m"),
                         "sales": int(sales_by_day.get(key) or sales_by_day.get(d) or 0),
                         "topups": int(top_by_day.get(key) or top_by_day.get(d) or 0)})
            d += timedelta(days=1)
    else:
        for key in sorted(set(map(str, sales_by_day)) | set(map(str, top_by_day))):
            days.append({"date": key, "label": key[8:10] + "/" + key[5:7] + "/" + key[2:4],
                         "sales": int(sales_by_day.get(key) or 0), "topups": int(top_by_day.get(key) or 0)})

    Op = aliased(User)
    by_seller = (valid(VENTA).join(Op, Op.id == Transaction.operator_id)
                 .with_entities(Op.name, func.count(Transaction.id), func.sum(Transaction.units),
                                -func.sum(Transaction.amount))
                 .group_by(Op.id, Op.name).order_by(-func.sum(Transaction.amount).desc()).all())
    by_topper = (valid(RECARGA).join(Op, Op.id == Transaction.operator_id)
                 .with_entities(Op.name, func.count(Transaction.id), func.sum(Transaction.amount),
                                func.coalesce(func.sum(Transaction.money), 0))
                 .group_by(Op.id, Op.name).order_by(func.sum(Transaction.amount).desc()).all())
    by_method = (valid(RECARGA).with_entities(Transaction.payment_method, func.count(Transaction.id),
                                              func.sum(Transaction.amount),
                                              func.coalesce(func.sum(Transaction.money), 0))
                 .group_by(Transaction.payment_method).order_by(func.sum(Transaction.amount).desc()).all())
    by_product = (_scoped(s.query(SaleItem).join(Transaction)
                          .filter(Transaction.kind == VENTA, Transaction.annulled.is_(False)), start, end)
                  .with_entities(SaleItem.name, func.sum(SaleItem.quantity),
                                 func.sum(SaleItem.quantity * SaleItem.unit_price), func.count(func.distinct(Transaction.id)))
                  .group_by(SaleItem.name).order_by(func.sum(SaleItem.quantity).desc()).all())
    top_buyers = (valid(VENTA).join(User, User.id == Transaction.user_id)
                  .with_entities(User.name, func.count(Transaction.id), -func.sum(Transaction.amount))
                  .group_by(User.id, User.name).order_by(-func.sum(Transaction.amount).desc()).limit(10).all())
    hour = func.extract("hour", Transaction.created_at)
    by_hour = dict(valid(VENTA).with_entities(hour, func.count(Transaction.id)).group_by(hour).all())
    annulled = _scoped(s.query(func.count(Transaction.id)).filter(Transaction.annulled.is_(True)), start, end).scalar()

    assigned_n, assigned_coins, assigned_users = (
        valid(ASIGNACION).with_entities(func.count(Transaction.id), func.coalesce(func.sum(Transaction.amount), 0),
                                        func.count(func.distinct(Transaction.user_id))).one())
    by_package = (valid(ASIGNACION).join(PocketMove, PocketMove.transaction_id == Transaction.id)
                  .join(Pocket, Pocket.id == PocketMove.pocket_id)
                  .with_entities(Pocket.name, func.count(Transaction.id), func.sum(PocketMove.amount))
                  .group_by(Pocket.name).order_by(func.sum(PocketMove.amount).desc()).all())
    transfers_n, transfers_coins = (
        valid(TRASPASO_OUT).with_entities(func.count(Transaction.id),
                                          func.coalesce(-func.sum(Transaction.amount), 0)).one())
    expired_coins = _scoped(s.query(func.coalesce(-func.sum(Transaction.amount), 0))
                            .filter(Transaction.kind == CADUCIDAD), start, end).scalar()

    return {
        "sales_n": sales_n, "sales_coins": int(sales_coins), "sales_units": int(sales_units), "buyers": buyers,
        "avg_ticket": round(sales_coins / sales_n, 1) if sales_n else 0,
        "topups_n": top_n, "topups_coins": int(top_coins), "topups_money": Decimal(top_money or 0),
        "circulating": int(circulating), "wallets_with_balance": wallets_with_balance, "users_total": users_total,
        "annulled": annulled, "days": days,
        "assigned_n": assigned_n, "assigned_coins": int(assigned_coins), "assigned_users": assigned_users,
        "by_package": by_package, "transfers_n": transfers_n, "transfers_coins": int(transfers_coins),
        "expired_coins": int(expired_coins or 0),
        "by_seller": by_seller, "by_topper": by_topper, "by_method": by_method, "by_product": by_product,
        "top_buyers": top_buyers,
        "by_hour": [{"hour": h, "count": int(by_hour.get(h) or by_hour.get(float(h)) or 0)} for h in range(24)],
    }
