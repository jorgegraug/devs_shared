"""Carga datos de demostración (usuarios, productos, paquetes y 30 días de movimientos) en una base VACÍA.

Uso:  .venv\\Scripts\\python scripts\\demo.py
Usuarios creados (contraseña «demo1234»): admin, caja (recarga), barra y barra2 (venden), y socios ana, luis, marta…
"""

import os
import random
import sys
import unicodedata
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import Package, Product, Setting, Transaction, User  # noqa: E402
from app.wallet import (WalletError, assign_package, make_qr_token, package_expiry, sell, topup,  # noqa: E402
                        transfer)

PASSWORD = "demo1234"


def main():
    app = create_app()
    app.config["DISABLE_AUTO_TASKS"] = True
    with app.app_context():
        if User.query.first():
            sys.exit("La base de datos ya tiene usuarios: el script de demo solo se ejecuta sobre una base vacía.")
        rnd = random.Random(7)
        Setting.set("org_name", "Ateneo de demostración")
        Setting.set("installed_at", datetime.now().isoformat(timespec="seconds"))
        staff = {
            "admin": User(name="Administración", username="admin", is_admin=True, can_topup=True, can_sell=True,
                          email="admin@example.org"),
            "caja": User(name="Carmen (caja)", username="caja", can_topup=True),
            "barra": User(name="Bruno (barra)", username="barra", can_sell=True),
            "barra2": User(name="Lucía (barra)", username="barra2", can_sell=True),
        }
        names = ["Ana García", "Luis Pérez", "Marta Soler", "Pau Ribera", "Elena Martí", "Jordi Climent",
                 "Sara López", "Vicent Ferrer", "Nuria Gil", "Toni Blasco", "Rosa Vidal", "Andrés Navarro"]
        clients = [User(name=n, username=unicodedata.normalize("NFKD", n.split()[0].lower()).encode("ascii", "ignore").decode())
                   for n in names]
        for u in list(staff.values()) + clients:
            u.set_password(PASSWORD)
            db.session.add(u)
        db.session.add_all([Product(name=n, price=p, position=i) for i, (n, p) in
                            enumerate([("Café", 1), ("Refresco", 2), ("Cerveza", 2), ("Bocadillo", 4), ("Entrada", 5)])])
        cuota = Package(name="Cuota de socio", tokens=10, expiry_mode="days", expiry_days=60, transferable=False,
                        description="Se asigna a cada socio al pagar la cuota")
        fiestas = Package(name="Bono fiestas", tokens=5, expiry_mode="days", expiry_days=10, transferable=True)
        db.session.add_all([cuota, fiestas])
        db.session.commit()
        products = Product.query.all()
        caja, barras, admin = staff["caja"], [staff["barra"], staff["barra2"]], staff["admin"]

        start = datetime.now() - timedelta(days=30)
        events = [(start, "cuota", None)]
        events.append((start + timedelta(days=2), "promo", None))
        events.append((start + timedelta(days=25), "fiestas", None))
        for c in clients:
            for _ in range(rnd.randint(1, 3)):
                events.append((start + timedelta(days=rnd.uniform(0, 29)), "topup", c))
            for _ in range(rnd.randint(4, 14)):
                events.append((start + timedelta(days=rnd.uniform(0.5, 30)), "sale", c))
            if rnd.random() < 0.5:
                events.append((start + timedelta(days=rnd.uniform(2, 30)), "transfer", c))
        events.sort(key=lambda e: e[0])
        promo_at = start

        for when, kind, c in events:
            when = when.replace(hour=rnd.choice([11, 12, 13, 18, 19, 20, 21, 22]), minute=rnd.randint(0, 59))
            if when > datetime.now():
                when = datetime.now() - timedelta(minutes=5)
            before = db.session.query(db.func.max(Transaction.id)).scalar() or 0
            try:
                if kind == "cuota":
                    assign_package(admin, clients, cuota.name, cuota.tokens,
                                   package_expiry("days", cuota.expiry_days, start=when), False, cuota.id)
                elif kind == "promo":
                    assign_package(admin, clients[6:], "Promo inauguración", 25, datetime.now() + timedelta(hours=1))
                    promo_at = when
                elif kind == "fiestas":
                    assign_package(admin, clients[:6], fiestas.name, fiestas.tokens,
                                   package_expiry("days", fiestas.expiry_days, start=when), True, fiestas.id)
                elif kind == "topup":
                    coins = rnd.choice([10, 20, 20, 30, 50])
                    topup(caja, c, coins, money=coins, payment_method=rnd.choice(["efectivo", "tarjeta", "bizum"]))
                elif kind == "sale":
                    items = [{"product_id": p.id, "quantity": rnd.randint(1, 2)}
                             for p in rnd.sample(products, rnd.randint(1, 2))]
                    sell(rnd.choice(barras), make_qr_token(c), items=items)
                else:
                    other = rnd.choice([x for x in clients if x.id != c.id])
                    transfer(c, other, rnd.choice([2, 3, 5]), concept=rnd.choice(["", "invitación", "la cena"]))
            except WalletError:
                db.session.rollback()
                continue
            # fechamos los movimientos recién creados en el momento simulado
            for tx in Transaction.query.filter(Transaction.id > before).all():
                tx.created_at = when
            db.session.commit()

        # La promo de inauguración caducó a los 7 días: lo que no se gastó se da de baja
        from app.models import Pocket
        from app.wallet import expire_due
        for pocket in Pocket.query.filter_by(name="Promo inauguración").all():
            pocket.expires_at = promo_at + timedelta(days=7)
        db.session.commit()
        before = db.session.query(db.func.max(Transaction.id)).scalar() or 0
        expire_due()
        for tx in Transaction.query.filter(Transaction.id > before).all():
            tx.created_at = promo_at + timedelta(days=7)
        db.session.commit()

        try:
            os.remove(os.path.join(app.instance_path, "codigo_instalacion.txt"))
        except OSError:
            pass
        print(f"Demo cargada: {len(clients)} socios, {Transaction.query.count()} movimientos. Contraseña: {PASSWORD}")


if __name__ == "__main__":
    main()
