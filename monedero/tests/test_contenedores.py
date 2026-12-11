"""Contenedores con caducidad, paquetes, traspasos, migración e informes por email."""

import sqlite3
from datetime import datetime, timedelta

import pytest

from app import create_app
from app.extensions import db
from app.models import CADUCIDAD, Package, Pocket, ReportLog, Setting, Transaction, User
from tests.test_monedero import TestConfig


@pytest.fixture()
def app():
    app = create_app(TestConfig)
    with app.app_context():
        for username, flags in (("admin", {"is_admin": True}), ("vende", {"can_sell": True}),
                                ("recarga", {"can_topup": True}), ("ana", {"email": "ana@x.org"}), ("luis", {})):
            u = User(name=username.capitalize(), username=username, **flags)
            u.set_password("secreto1")
            db.session.add(u)
        db.session.commit()
    yield app


def login(app, username):
    c = app.test_client()
    assert c.post("/login", data={"username": username, "password": "secreto1"}).status_code == 302
    return c


def uid(app, username):
    with app.app_context():
        return User.query.filter_by(username=username).one().id


def pockets(app, username):
    with app.app_context():
        u = User.query.filter_by(username=username).one()
        return u.balance, {p.name: p.balance for p in u.live_pockets(include_empty=True)}


def topup(app, username, coins):
    r = login(app, "recarga").post("/api/recarga", json={"user_id": uid(app, username), "coins": coins}).get_json()
    assert r["ok"], r


def qr(app, username):
    return login(app, username).get("/api/qr").get_json()["token"]


def assign_custom(app, ids, name, tokens, **extra):
    data = {"package_id": "custom", "name": name, "tokens": str(tokens), "user_ids": [str(i) for i in ids],
            "scope": "marcados", **extra}
    return login(app, "admin").post("/admin/usuarios/asignar", data=data)


def test_every_user_has_paid_pocket(app):
    bal, pk = pockets(app, "ana")
    assert bal == 0 and pk == {"Saldo": 0}


def test_spend_expiring_first_then_paid(app):
    topup(app, "ana", 10)
    soon = (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d")
    later = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
    assign_custom(app, [uid(app, "ana")], "Bono tarde", 4, expiry_mode="date", expiry_date=later)
    assign_custom(app, [uid(app, "ana")], "Bono pronto", 3, expiry_mode="date", expiry_date=soon)
    assert pockets(app, "ana")[0] == 17
    r = login(app, "vende").post("/api/venta", json={"token": qr(app, "ana"), "free_amount": 5}).get_json()
    assert r["ok"] and r["balance"] == 12
    bal, pk = pockets(app, "ana")
    assert pk == {"Bono pronto": 0, "Bono tarde": 2, "Saldo": 10} or pk == {"Bono tarde": 2, "Saldo": 10, "Bono pronto": 0}
    with app.app_context():
        sale = Transaction.query.filter_by(kind="venta").one()
        assert sorted(m.amount for m in sale.moves) == [-3, -2]


def test_expiry_removes_tokens(app):
    assign_custom(app, [uid(app, "ana")], "Promo", 6, expiry_mode="days", expiry_days="1")
    topup(app, "ana", 2)
    with app.app_context():
        p = Pocket.query.filter_by(name="Promo").one()
        p.expires_at = datetime.now() - timedelta(minutes=1)
        db.session.commit()
    # la venta no puede usar lo caducado
    r = login(app, "vende").post("/api/venta", json={"token": qr(app, "ana"), "free_amount": 5}).get_json()
    assert r["code"] == "sin_saldo" and r["balance"] == 2
    bal, pk = pockets(app, "ana")
    assert bal == 2 and "Promo" not in pk
    with app.app_context():
        exp = Transaction.query.filter_by(kind=CADUCIDAD).one()
        assert exp.amount == -6 and exp.balance_after == 2


def test_paid_topup_never_expires(app):
    topup(app, "ana", 5)
    with app.app_context():
        p = Pocket.query.filter_by(user_id=uid(app, "ana"), slot="pago").one()
        assert p.expires_at is None


def test_bulk_assign_saved_package_and_filter_scope(app):
    with app.app_context():
        pkg = Package(name="Cuota socio", tokens=10, expiry_mode="days", expiry_days=30, transferable=True)
        db.session.add(pkg)
        db.session.commit()
        pid = pkg.id
    a = login(app, "admin")
    r = a.post("/admin/usuarios/asignar", data={"package_id": str(pid), "scope": "marcados",
                                                 "user_ids": [str(uid(app, "ana")), str(uid(app, "luis"))]})
    assert r.status_code == 302
    assert pockets(app, "ana")[1]["Cuota socio"] == 10 and pockets(app, "luis")[1]["Cuota socio"] == 10
    # mismo paquete y misma caducidad: se acumula en el mismo contenedor
    a.post("/admin/usuarios/asignar", data={"package_id": str(pid), "scope": "marcados", "user_ids": [str(uid(app, "ana"))]})
    assert pockets(app, "ana")[1]["Cuota socio"] == 20
    # a todos los del filtro «pueden vender»
    a.post("/admin/usuarios/asignar", data={"package_id": "custom", "name": "Staff", "tokens": "3", "scope": "filtro",
                                             "rol": "venta"})
    assert pockets(app, "vende")[1].get("Staff") == 3 and "Staff" not in pockets(app, "ana")[1]


def test_transfer_paid_tokens_by_username(app):
    topup(app, "ana", 10)
    c = login(app, "ana")
    who = c.post("/api/destinatario", json={"username": "@Luis"}).get_json()
    assert who["ok"] and who["user"]["name"] == "Luis"
    r = c.post("/api/traspaso", json={"recipient_id": who["user"]["id"], "amount": 4, "concept": "cena"}).get_json()
    assert r["ok"] and r["balance"] == 6
    assert pockets(app, "luis") == (4, {"Saldo": 4})
    assert c.post("/api/traspaso", json={"recipient_id": who["user"]["id"], "amount": 50}).get_json()["code"] == "sin_saldo"
    assert c.post("/api/traspaso", json={"recipient_id": uid(app, "ana"), "amount": 1}).get_json()["code"] == "mismo_usuario"


def test_transfer_package_keeps_expiry_and_respects_non_transferable(app):
    later = (datetime.now() + timedelta(days=10)).strftime("%Y-%m-%d")
    assign_custom(app, [uid(app, "ana")], "Regalo", 5, expiry_mode="date", expiry_date=later, transferable="on")
    assign_custom(app, [uid(app, "ana")], "Personal", 5)
    with app.app_context():
        regalo = Pocket.query.filter_by(name="Regalo").one()
        personal = Pocket.query.filter_by(name="Personal").one()
        regalo_id, personal_id, exp = regalo.id, personal.id, regalo.expires_at
    c = login(app, "ana")
    luis = uid(app, "luis")
    r = c.post("/api/traspaso", json={"recipient_id": luis, "amount": 2, "pocket_id": regalo_id}).get_json()
    assert r["ok"]
    with app.app_context():
        got = Pocket.query.filter_by(user_id=luis, name="Regalo").one()
        assert got.balance == 2 and got.expires_at == exp
    r = c.post("/api/traspaso", json={"recipient_id": luis, "amount": 1, "pocket_id": personal_id}).get_json()
    assert r["code"] == "no_transferible"


def test_receive_qr_identifies_but_cannot_pay(app):
    topup(app, "luis", 10)
    receive_svg = login(app, "luis").get("/api/qr-recibir").get_json()
    assert receive_svg["ok"]
    with app.app_context():
        from app.wallet import make_receive_token
        token = make_receive_token(db.session.get(User, uid(app, "luis")))
    who = login(app, "ana").post("/api/destinatario", json={"token": token}).get_json()
    assert who["ok"] and who["user"]["username"] == "luis"
    r = login(app, "vende").post("/api/venta", json={"token": token, "free_amount": 1}).get_json()
    assert r["code"] == "qr_invalido" and pockets(app, "luis")[0] == 10


def test_transfers_can_be_disabled(app):
    topup(app, "ana", 5)
    with app.app_context():
        Setting.set("transfers_enabled", "0")
        db.session.commit()
    c = login(app, "ana")
    assert c.get("/enviar").status_code == 404
    assert c.post("/api/traspaso", json={"recipient_id": uid(app, "luis"), "amount": 1}).get_json()["code"] == "desactivado"


def test_annul_transfer_reverses_both_sides(app):
    topup(app, "ana", 10)
    login(app, "ana").post("/api/traspaso", json={"recipient_id": uid(app, "luis"), "amount": 4})
    with app.app_context():
        out_id = Transaction.query.filter_by(kind="traspaso_enviado").one().id
    login(app, "admin").post(f"/admin/movimientos/{out_id}/anular", data={"reason": "error"})
    assert pockets(app, "ana")[0] == 10 and pockets(app, "luis")[0] == 0
    with app.app_context():
        assert Transaction.query.filter_by(annulled=True).count() == 2


def test_admin_adjust_specific_pocket(app):
    assign_custom(app, [uid(app, "ana")], "Promo", 5)
    with app.app_context():
        pid = Pocket.query.filter_by(name="Promo").one().id
    login(app, "admin").post(f"/admin/usuarios/{uid(app, 'ana')}/ajustar",
                             data={"delta": "-2", "concept": "corrección", "pocket_id": str(pid)})
    assert pockets(app, "ana") == (3, {"Promo": 3, "Saldo": 0})


def test_admin_pages_render(app):
    with app.app_context():
        db.session.add(Package(name="Bono", tokens=5))
        db.session.commit()
    a = login(app, "admin")
    for url in ["/admin/paquetes", "/admin/paquetes?editar=1", "/admin/informes", "/admin/informes/vista-previa",
                f"/admin/usuarios/{uid(app, 'ana')}", "/admin/usuarios", "/admin/", "/admin/ajustes"]:
        assert a.get(url).status_code == 200, url
    assert login(app, "ana").get("/enviar").status_code == 200


# ---------------------------------------------------------------- migración

def test_migration_from_v1_database(tmp_path):
    path = tmp_path / "v1.db"
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE users (id INTEGER PRIMARY KEY, name VARCHAR(120) NOT NULL, username VARCHAR(80) NOT NULL UNIQUE,
            email VARCHAR(160), phone VARCHAR(40), password_hash VARCHAR(255) NOT NULL, is_admin BOOLEAN NOT NULL,
            can_topup BOOLEAN NOT NULL, can_sell BOOLEAN NOT NULL, active BOOLEAN NOT NULL, balance INTEGER NOT NULL,
            created_at DATETIME NOT NULL, last_login DATETIME);
        CREATE TABLE transactions (id INTEGER PRIMARY KEY, kind VARCHAR(20) NOT NULL, user_id INTEGER NOT NULL,
            operator_id INTEGER, amount INTEGER NOT NULL, balance_after INTEGER NOT NULL, units INTEGER NOT NULL,
            concept VARCHAR(255), payment_method VARCHAR(20), money NUMERIC(10,2), qr_nonce VARCHAR(40) UNIQUE,
            ref_id INTEGER, annulled BOOLEAN NOT NULL, created_at DATETIME NOT NULL);
        CREATE TABLE settings (key VARCHAR(60) PRIMARY KEY, value VARCHAR(255));
        INSERT INTO users VALUES (1,'Ana','ana','', '', 'x', 0, 0, 0, 1, 25, '2026-01-01 10:00:00', NULL);
        INSERT INTO transactions VALUES (1,'recarga',1,1,25,25,0,NULL,'efectivo',25,NULL,NULL,0,'2026-01-01 10:00:00');
        INSERT INTO settings VALUES ('org_name','Ateneo');
    """)
    con.commit()
    con.close()

    class Old(TestConfig):
        SQLALCHEMY_DATABASE_URI = "sqlite:///" + str(path)
        BACKUP_DIR = str(tmp_path / "copias")
    app = create_app(Old, instance_path=str(tmp_path))
    with app.app_context():
        ana = db.session.get(User, 1)
        assert ana.balance == 25
        assert {p.name: p.balance for p in ana.live_pockets()} == {"Saldo": 25}
        assert Setting.get("schema_version") == "3" and Setting.get("cron_token") and Setting.get("install_id")
        assert ana.activated_at is not None  # quien ya existía cuenta como activado
    # antes de actualizar se hizo una copia de la base antigua
    import os
    assert any(f.startswith("monedero-copia-") and "antes-de-actualizar" in f
               for f in os.listdir(tmp_path / "copias"))
    with app.app_context():
        ana = db.session.get(User, 1)
        # un movimiento antiguo (sin reparto entre contenedores) se puede anular
        from app.wallet import annul
        annul(ana, db.session.get(Transaction, 1))
        assert db.session.get(User, 1).balance == 0


# ---------------------------------------------------------------- informes

def test_schedule_slots():
    from app.reports import latest_slot, previous_slot
    at = datetime(2026, 10, 20, 9, 30)  # martes
    s = {"report_frequency": "diaria", "report_hour": "8"}
    assert latest_slot(s, at) == datetime(2026, 10, 20, 8)
    s["report_hour"] = "10"
    assert latest_slot(s, at) == datetime(2026, 10, 19, 10)
    s = {"report_frequency": "semanal", "report_weekday": "0", "report_hour": "8"}
    slot = latest_slot(s, at)
    assert slot == datetime(2026, 10, 19, 8) and previous_slot(slot, "semanal") == datetime(2026, 10, 12, 8)
    s = {"report_frequency": "mensual", "report_monthday": "25", "report_hour": "8"}
    slot = latest_slot(s, at)
    assert slot == datetime(2026, 9, 25, 8) and previous_slot(slot, "mensual") == datetime(2026, 8, 25, 8)


class FakeSMTP:
    sent = []

    def __init__(self, host, port, timeout=None, context=None):
        self.host = host

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, context=None):
        pass

    def login(self, user, password):
        pass

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)


def configure_mail(app, enabled="1"):
    with app.app_context():
        for k, v in {"smtp_host": "smtp.test", "smtp_port": "587", "smtp_from": "monedero@test.org",
                     "report_recipients": "tesoreria@test.org, junta@test.org", "report_enabled": enabled,
                     "report_frequency": "diaria", "report_hour": "0"}.items():
            Setting.set(k, v)
        db.session.commit()


def test_scheduled_report_sent_once(app, monkeypatch):
    import smtplib
    FakeSMTP.sent = []
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    configure_mail(app)
    topup(app, "ana", 10)
    with app.app_context():
        from app.reports import run_tasks
        assert run_tasks()["report"] == "enviado"
        assert run_tasks()["report"] is None  # no se repite en el mismo periodo
        log = ReportLog.query.one()
        assert log.ok and log.trigger == "programado"
    msg = FakeSMTP.sent[0]
    assert msg["To"] == "tesoreria@test.org, junta@test.org"
    body = msg.get_body(("html",)).get_content()
    assert "Ingresos" in body and "En circulación" in body


def test_report_disabled_or_without_smtp(app, monkeypatch):
    configure_mail(app, enabled="0")
    with app.app_context():
        from app.reports import run_tasks, send_report
        assert run_tasks()["report"] is None
        Setting.set("smtp_host", "")
        db.session.commit()
        log = send_report(datetime.now() - timedelta(days=1), datetime.now())
        assert not log.ok and "SMTP" in log.error


def test_manual_send_and_cron_url(app, monkeypatch):
    import smtplib
    FakeSMTP.sent = []
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    configure_mail(app, enabled="0")
    a = login(app, "admin")
    assert a.post("/admin/informes/enviar", data={"desde": "2026-10-01", "hasta": "2026-10-20"}).status_code == 302
    assert len(FakeSMTP.sent) == 1
    with app.app_context():
        token = Setting.get("cron_token")
    c = app.test_client()
    assert c.get("/tareas/no-es-el-token").status_code == 404
    assert c.get(f"/tareas/{token}").get_json()["ok"]


def test_save_report_settings_keeps_password(app):
    a = login(app, "admin")
    base = {"report_frequency": "semanal", "report_weekday": "4", "report_hour": "9", "report_enabled": "on",
            "report_recipients": "a@b.org; mal-email, c@d.org", "smtp_host": "smtp.x", "smtp_port": "465",
            "smtp_security": "ssl", "smtp_user": "u", "smtp_from": "m@x.org"}
    a.post("/admin/informes", data={**base, "smtp_password": "clave"})
    a.post("/admin/informes", data=base)  # sin contraseña: se conserva la guardada
    with app.app_context():
        assert Setting.get("smtp_password") == "clave"
        assert Setting.get("report_recipients") == "a@b.org, c@d.org"
        assert Setting.get("report_last_slot")  # el primer envío será el próximo, no inmediato
        from app.reports import run_tasks
        assert run_tasks()["report"] is None
