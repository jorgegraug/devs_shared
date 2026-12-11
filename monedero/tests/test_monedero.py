import tempfile
import time

import pytest

from app import create_app
from app.config import Config
from app.extensions import db
from app.models import Product, Transaction, User


class TestConfig(Config):
    TESTING = True
    BACKUP_DIR = tempfile.mkdtemp(prefix="monedero-test-copias-")
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    WTF_CSRF_ENABLED = False
    QR_TTL = 120
    SECRET_KEY = "test"


@pytest.fixture()
def app():
    app = create_app(TestConfig)
    with app.app_context():
        for username, flags in (("admin", {"is_admin": True}), ("vende", {"can_sell": True}),
                                ("recarga", {"can_topup": True}), ("ana", {}), ("luis", {})):
            u = User(name=username.capitalize(), username=username, **flags)
            u.set_password("secreto1")
            db.session.add(u)
        db.session.add(Product(name="Café", price=2))
        db.session.commit()
    yield app


def client_for(app, username):
    c = app.test_client()
    r = c.post("/login", data={"username": username, "password": "secreto1"})
    assert r.status_code == 302
    return c


def qr_of(app, username):
    return client_for(app, username).get("/api/qr").get_json()["token"]


def balance(username):
    with ctx():
        return User.query.filter_by(username=username).one().balance


def user_id(username):
    with ctx():
        return User.query.filter_by(username=username).one().id


def product_id():
    with ctx():
        return Product.query.first().id


_app = None


def ctx():
    return _app.app_context()


@pytest.fixture(autouse=True)
def _bind(app):
    global _app
    _app = app


def test_login_wrong_password(app):
    r = app.test_client().post("/login", data={"username": "ana", "password": "x"})
    assert r.status_code == 401


def test_home_shows_balance_and_qr(app):
    c = client_for(app, "ana")
    assert "Saldo disponible" in c.get("/").get_data(as_text=True)
    data = c.get("/api/qr").get_json()
    assert data["ok"] and data["token"].startswith("MON1:") and "<svg" in data["svg"]


def test_topup_by_qr_then_sell(app):
    rc = client_for(app, "recarga")
    token = qr_of(app, "ana")
    ident = rc.post("/api/identificar", json={"token": token}).get_json()
    assert ident["ok"] and ident["user"]["name"] == "Ana"
    r = rc.post("/api/recarga", json={"token": token, "coins": 10, "money": "10", "payment_method": "efectivo"}).get_json()
    assert r["ok"] and r["balance"] == 10
    # el mismo QR ya no sirve
    r = rc.post("/api/recarga", json={"token": token, "coins": 10}).get_json()
    assert not r["ok"] and r["code"] == "qr_usado"

    vc = client_for(app, "vende")
    r = vc.post("/api/venta", json={"token": qr_of(app, "ana"), "items": [{"product_id": product_id(), "quantity": 2}],
                                    "free_amount": 3}).get_json()
    assert r["ok"] and r["total"] == 7 and r["balance"] == 3 and r["units"] == 3
    assert balance("ana") == 3


def test_sell_without_balance_is_rejected(app):
    vc = client_for(app, "vende")
    r = vc.post("/api/venta", json={"token": qr_of(app, "luis"), "free_amount": 5})
    assert r.status_code == 409
    data = r.get_json()
    assert data["code"] == "sin_saldo" and "no puede comprar" in data["message"]
    assert balance("luis") == 0
    with ctx():
        assert Transaction.query.count() == 0


def test_qr_cannot_be_reused_for_two_sales(app):
    rc = client_for(app, "recarga")
    rc.post("/api/recarga", json={"user_id": user_id("ana"), "coins": 20})
    vc = client_for(app, "vende")
    token = qr_of(app, "ana")
    assert vc.post("/api/venta", json={"token": token, "free_amount": 5}).get_json()["ok"]
    r = vc.post("/api/venta", json={"token": token, "free_amount": 5}).get_json()
    assert r["code"] == "qr_usado"
    assert balance("ana") == 15


def test_expired_and_forged_qr(app):
    app.config["QR_TTL"] = 1
    token = qr_of(app, "ana")
    time.sleep(2.1)
    vc = client_for(app, "vende")
    assert vc.post("/api/venta", json={"token": token, "free_amount": 1}).get_json()["code"] == "qr_caducado"
    assert vc.post("/api/venta", json={"token": "MON1:abc", "free_amount": 1}).get_json()["code"] == "qr_invalido"
    assert vc.post("/api/venta", json={"token": "https://otra.cosa", "free_amount": 1}).get_json()["code"] == "qr_invalido"


def test_seller_cannot_charge_self(app):
    vc = client_for(app, "vende")
    r = vc.post("/api/venta", json={"token": qr_of(app, "vende"), "free_amount": 1}).get_json()
    assert r["code"] == "mismo_usuario"


def test_permissions(app):
    ana = client_for(app, "ana")
    assert ana.get("/vender").status_code == 403
    assert ana.get("/recargar").status_code == 403
    assert ana.get("/admin/").status_code == 403
    assert ana.post("/api/venta", json={}).status_code == 403
    assert ana.post("/api/recarga", json={}).status_code == 403
    vende = client_for(app, "vende")
    assert vende.get("/vender").status_code == 200
    assert vende.post("/api/recarga", json={}).status_code == 403
    assert app.test_client().get("/api/estado").status_code == 401


def test_admin_create_user_with_initial_balance_and_stats(app):
    ac = client_for(app, "admin")
    r = ac.post("/admin/usuarios/nuevo", data={"name": "Marta", "username": "marta", "password": "secreto1",
                                               "can_sell": "on", "active": "on", "initial": "15",
                                               "initial_money": "15", "payment_method": "bizum"})
    assert r.status_code == 302
    with ctx():
        marta = User.query.filter_by(username="marta").one()
        assert marta.can_sell and not marta.can_topup and marta.balance == 15

    vc = client_for(app, "vende")
    vc.post("/api/venta", json={"token": qr_of(app, "marta"), "items": [{"product_id": product_id(),
                                                                        "quantity": 3}]})
    page = ac.get("/admin/?periodo=hoy").get_data(as_text=True)
    assert "Café" in page and "Ventas unitarias" in page
    csv = ac.get("/admin/movimientos.csv").get_data(as_text=True)
    assert "Marta" in csv and "3x Café" in csv


def test_annul_sale_refunds(app):
    rc = client_for(app, "recarga")
    rc.post("/api/recarga", json={"user_id": user_id("ana"), "coins": 10})
    vc = client_for(app, "vende")
    sale_id = vc.post("/api/venta", json={"token": qr_of(app, "ana"), "free_amount": 4}).get_json()["id"]
    assert balance("ana") == 6
    ac = client_for(app, "admin")
    ac.post(f"/admin/movimientos/{sale_id}/anular", data={"reason": "error"})
    assert balance("ana") == 10
    with ctx():
        assert db.session.get(Transaction, sale_id).annulled
    # una anulación no se puede repetir
    ac.post(f"/admin/movimientos/{sale_id}/anular", data={})
    assert balance("ana") == 10


def test_adjust_cannot_go_negative(app):
    ac = client_for(app, "admin")
    ac.post(f"/admin/usuarios/{user_id('ana')}/ajustar", data={"delta": "-5", "concept": "prueba"})
    assert balance("ana") == 0


def test_pwa_files(app):
    c = app.test_client()
    m = c.get("/manifest.webmanifest")
    assert m.status_code == 200 and m.get_json()["display"] == "standalone"
    sw = c.get("/sw.js")
    assert sw.status_code == 200 and sw.headers["Service-Worker-Allowed"] == "/"
    for icon in m.get_json()["icons"]:
        assert c.get(icon["src"]).status_code == 200


def test_install_wizard(tmp_path):
    class Fresh(TestConfig):
        TESTING = False
    Fresh.SQLALCHEMY_DATABASE_URI = "sqlite:///" + str(tmp_path / "w.db")
    app = create_app(Fresh, instance_path=str(tmp_path))
    code = (tmp_path / "codigo_instalacion.txt").read_text().strip()
    c = app.test_client()
    assert "/instalar" in c.get("/").headers["Location"]
    assert "/instalar" in c.get("/admin/").headers["Location"]
    # sin código no se puede saltar al paso 2 ni al 3
    assert c.get("/instalar/asociacion").status_code == 302
    assert c.post("/instalar/administrador", data={}).status_code == 302
    assert c.post("/instalar/", data={"code": "MAL"}).status_code == 200
    assert c.post("/instalar/", data={"code": code.lower()}).status_code == 302
    r = c.post("/instalar/asociacion", data={"org_name": "Casal Jove", "org_short": "", "base_url": "monedero.casal.org",
                                              "brand_color": "#ffee00", "coin_name": "fitxes", "coin_price": "0,50"})
    assert r.headers["Location"].endswith("/instalar/administrador")
    r = c.post("/instalar/administrador", data={"name": "Pep", "username": "pep", "password": "12345678",
                                                 "confirm": "12345678"})
    assert r.headers["Location"].endswith("/instalar/listo")
    assert "instalado" in c.get("/instalar/listo").get_data(as_text=True)
    assert not (tmp_path / "codigo_instalacion.txt").exists()
    # ya instalado: el asistente no vuelve a abrirse
    assert "/login" in c.get("/instalar/").headers["Location"]
    with app.app_context():
        from app.models import Setting
        assert Setting.get("base_url") == "https://monedero.casal.org"
        assert Setting.get("coin_price") == "0.50"
        assert Setting.get("org_short") == "Casal Jove"
    m = c.get("/manifest.webmanifest").get_json()
    assert m["short_name"] == "Casal Jove" and m["theme_color"] != "#ffee00"  # color claro oscurecido
    icon = c.get(m["icons"][0]["src"])
    assert icon.status_code == 200 and icon.mimetype == "image/png"
    poster = c.get("/admin/cartel").get_data(as_text=True)
    assert "https://monedero.casal.org" in poster and "<svg" in poster


def test_initials():
    from app.branding import initials
    assert initials("Ateneo Mercantil") == "AM"
    assert initials("Asociación Cultural El Puente") == "CP"
    assert initials("Valbit") == "V"
    assert initials("") == "M"


def test_password_change_and_deactivation_close_other_sessions(app):
    phone = client_for(app, "ana")          # sesión abierta en un móvil
    assert phone.get("/api/estado").status_code == 200
    admin = client_for(app, "admin")
    with app.app_context():
        ana_id = User.query.filter_by(username="ana").one().id
    admin.post(f"/admin/usuarios/{ana_id}/editar", data={"name": "Ana", "username": "ana", "password": "nueva123",
                                                           "active": "on"})
    assert phone.get("/api/estado").status_code == 401   # el móvil perdido ya no entra
    phone2 = app.test_client()
    assert phone2.post("/login", data={"username": "ana", "password": "nueva123"}).status_code == 302
    admin.post(f"/admin/usuarios/{ana_id}/editar", data={"name": "Ana", "username": "ana"})  # sin «Activo»
    assert phone2.get("/api/estado").status_code == 401


def test_own_password_change_keeps_current_session(app):
    c = client_for(app, "ana")
    other = client_for(app, "ana")
    c.post("/cuenta", data={"current": "secreto1", "new": "otra1234", "confirm": "otra1234"})
    assert c.get("/api/estado").status_code == 200
    assert other.get("/api/estado").status_code == 401
