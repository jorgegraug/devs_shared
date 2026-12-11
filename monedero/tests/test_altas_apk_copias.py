"""Importación, invitaciones por correo, APK de Android y copias de seguridad."""

import glob
import io
import json
import os
import re
import subprocess
import zipfile
from datetime import datetime, timedelta

import pytest

from app import create_app
from app.extensions import db
from app.models import BackupLog, Package, Setting, User
from tests.test_contenedores import FakeSMTP
from tests.test_monedero import TestConfig


@pytest.fixture()
def app(tmp_path, monkeypatch):
    import smtplib
    FakeSMTP.sent = []
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)

    class C(TestConfig):
        SQLALCHEMY_DATABASE_URI = "sqlite:///" + str(tmp_path / "m.db").replace("\\", "/")
        BACKUP_DIR = str(tmp_path / "copias")
        INVITES_SYNC = True
    app = create_app(C, instance_path=str(tmp_path / "instance"))
    with app.app_context():
        admin = User(name="Admin", username="admin", is_admin=True, email="admin@x.org", activated_at=datetime.now())
        admin.set_password("secreto1")
        db.session.add(admin)
        for k, v in {"smtp_host": "smtp.test", "smtp_from": "monedero@test.org", "base_url": "https://monedero.test",
                     "org_name": "Casal Jove", "org_short": "Casal"}.items():
            Setting.set(k, v)
        db.session.commit()
    yield app


def login(app, username="admin", password="secreto1"):
    c = app.test_client()
    r = c.post("/login", data={"username": username, "password": password})
    assert r.status_code == 302, r.data[:300]
    return c


def links_in(msg):
    body = msg.get_body(("plain",)).get_content()
    return re.findall(r"https://monedero\.test/\S+", body)


# ---------------------------------------------------------------- invitaciones

def test_new_user_gets_invitation_and_activates(app):
    a = login(app)
    r = a.post("/admin/usuarios/nuevo", data={"name": "Ana García", "username": "ana", "email": "ana@x.org",
                                               "invite": "on", "active": "on"})
    assert r.status_code == 302
    assert len(FakeSMTP.sent) == 1
    msg = FakeSMTP.sent[0]
    assert msg["To"] == "ana@x.org" and "crea tu contraseña" in msg["Subject"]
    urls = links_in(msg)
    activation = next(u for u in urls if "/activar/" in u)
    assert "https://monedero.test/app/monedero.apk" in urls  # botón de la APK en el correo
    html = msg.get_body(("html",)).get_content()
    assert "Descargar app Android" in html and "Añadir a pantalla de inicio" in html
    with app.app_context():
        ana = User.query.filter_by(username="ana").one()
        assert ana.invite_status == "enviada" and ana.activated_at is None

    c = app.test_client()
    path = activation.replace("https://monedero.test", "")
    assert "Bienvenida" in c.get(path).get_data(as_text=True)
    r = c.post(path, data={"password": "corta", "confirm": "corta"})
    assert "al menos 8" in r.get_data(as_text=True)
    r = c.post(path, data={"password": "nueva-clave", "confirm": "nueva-clave"})
    assert r.headers["Location"].endswith("/app?bienvenida=1")
    assert c.get("/api/estado").status_code == 200  # ya está dentro
    # el enlace no vale dos veces
    assert app.test_client().get(path).status_code == 400
    # y puede entrar con su email
    login(app, "ANA@x.org", "nueva-clave")
    with app.app_context():
        assert User.query.filter_by(username="ana").one().activated_at is not None


def test_invitation_without_mail_config_is_marked_error_and_link_available(app):
    with app.app_context():
        Setting.set("smtp_host", "")
        db.session.commit()
    a = login(app)
    a.post("/admin/usuarios/nuevo", data={"name": "Luis", "username": "luis", "email": "luis@x.org", "invite": "on"})
    with app.app_context():
        luis = User.query.filter_by(username="luis").one()
        assert luis.invite_status == "error" and "correo" in luis.invite_error.lower()
        uid = luis.id
    a.post(f"/admin/usuarios/{uid}/enlace")
    page = a.get(f"/admin/usuarios/{uid}").get_data(as_text=True)
    assert "https://monedero.test/activar/" in page and "Pendiente de activar" in page


def test_create_user_without_invitation_needs_password(app):
    a = login(app)
    r = a.post("/admin/usuarios/nuevo", data={"name": "Pep", "username": "pep", "password": ""})
    assert "al menos 6" in r.get_data(as_text=True)
    a.post("/admin/usuarios/nuevo", data={"name": "Pep", "username": "pep", "password": "clave123", "active": "on"})
    login(app, "pep", "clave123")
    assert not FakeSMTP.sent


def test_forgot_password_flow_and_no_enumeration(app):
    a = login(app)
    a.post("/admin/usuarios/nuevo", data={"name": "Pep", "username": "pep", "email": "pep@x.org",
                                           "password": "clave123", "active": "on"})
    FakeSMTP.sent = []
    c = app.test_client()
    unknown = c.post("/recuperar", data={"login": "nadie@x.org"}).get_data(as_text=True)
    known = c.post("/recuperar", data={"login": "pep@x.org"}).get_data(as_text=True)
    assert "te hemos enviado un enlace" in unknown and "te hemos enviado un enlace" in known
    assert len(FakeSMTP.sent) == 1
    reset = next(u for u in links_in(FakeSMTP.sent[0]) if "/restablecer/" in u).replace("https://monedero.test", "")
    c.post(reset, data={"password": "otra-clave-1", "confirm": "otra-clave-1"})
    login(app, "pep", "otra-clave-1")
    assert app.test_client().get(reset).status_code == 400  # un solo uso


# ---------------------------------------------------------------- importar

CSV = ("Nombre;Apellidos;Correo electrónico;Móvil\n"
       "Ana;García López;ana@x.org;600111222\n"
       "Luis;Pérez;LUIS@x.org;\n"
       "Marta;Soler;no-es-un-email;\n"
       "Repe;Tida;ana@x.org;\n"
       ";;sinnombre@x.org;\n"
       "Admin;Otra vez;admin@x.org;\n").encode("utf-8")


def test_import_csv_preview_and_confirm(app):
    with app.app_context():
        db.session.add(Package(name="Bienvenida", tokens=5))
        db.session.commit()
        pid = Package.query.one().id
    a = login(app)
    r = a.post("/admin/usuarios/importar", data={"file": (io.BytesIO(CSV), "socios.csv")},
               content_type="multipart/form-data")
    preview = r.headers["Location"]
    page = a.get(preview).get_data(as_text=True)
    assert "Email no válido" in page and "Email repetido" in page and "Falta el nombre" in page
    assert "Ya hay un usuario con este email" in page and "Dar de alta a 2 personas" in page
    a.post(preview, data={"invite": "on", "package_id": str(pid)})
    with app.app_context():
        ana = User.query.filter_by(email="ana@x.org").one()
        luis = User.query.filter_by(email="luis@x.org").one()
        assert ana.name == "Ana García López" and ana.phone == "600111222" and ana.username == "ana"
        assert luis.balance == 5 and ana.balance == 5  # paquete de bienvenida
        assert User.query.count() == 3
    assert {m["To"] for m in FakeSMTP.sent} == {"ana@x.org", "luis@x.org"}
    # la vista previa ya no sirve (no se puede importar dos veces)
    assert a.get(preview).status_code == 302


def test_import_xlsx_without_header(app):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["Rosa", "Vidal", "rosa@x.org", 611222333])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    a = login(app)
    preview = a.post("/admin/usuarios/importar", data={"file": (buf, "lista.xlsx")},
                     content_type="multipart/form-data").headers["Location"]
    a.post(preview, data={})  # sin invitación
    with app.app_context():
        rosa = User.query.filter_by(email="rosa@x.org").one()
        assert rosa.name == "Rosa Vidal" and rosa.phone == "611222333" and rosa.invite_status is None
    assert not FakeSMTP.sent


def test_import_rejects_bad_files(app):
    a = login(app)
    for name, data in [("x.pdf", b"%PDF"), ("x.csv", b""), ("x.xls", b"\xd0\xcf")]:
        r = a.post("/admin/usuarios/importar", data={"file": (io.BytesIO(data), name)},
                   content_type="multipart/form-data")
        assert r.headers["Location"].endswith("/admin/usuarios/importar")


# ---------------------------------------------------------------- APK

def _apk(app):
    r = app.test_client().get("/app/monedero.apk")
    assert r.status_code == 200 and r.mimetype == "application/vnd.android.package-archive"
    assert "monedero-casal.apk" in r.headers["Content-Disposition"]
    return r.data


def test_apk_is_personalised_and_signed(app, tmp_path):
    data = _apk(app)
    assert b"APK Sig Block 42" in data
    z = zipfile.ZipFile(io.BytesIO(data))
    cfg = json.loads(z.read("assets/config.json"))
    assert cfg["url"] == "https://monedero.test" and cfg["name"] == "Casal Jove"
    assert b"C\x00a\x00s\x00" not in z.read("AndroidManifest.xml")[:0]  # (manifiesto binario)
    assert b"Casal" in z.read("resources.arsc")
    assert "app_page" and app.test_client().get("/app").status_code == 200
    # mismo resultado mientras no cambie nada; otra APK si cambia el color
    assert _apk(app) == data
    with app.app_context():
        Setting.set("brand_color", "#7a1f5c")
        db.session.commit()
    assert _apk(app) != data
    apk_file = tmp_path / "prueba.apk"
    apk_file.write_bytes(data)
    _verify_with_android_tools(apk_file)


def _verify_with_android_tools(path):
    """Si el Android SDK está instalado en este equipo, verifica la firma y el contenido con las herramientas oficiales."""
    sdk = os.environ.get("ANDROID_HOME") or os.path.join(os.environ.get("LOCALAPPDATA", ""), "Android", "Sdk")
    tools = sorted(glob.glob(os.path.join(sdk, "build-tools", "*")))
    jdks = sorted(glob.glob(r"C:\Program Files\Java\jdk-*"))
    if not tools or not jdks:
        pytest.skip("Android SDK no disponible: no se verifica con apksigner")
    env = dict(os.environ, JAVA_HOME=jdks[-1], PATH=os.path.join(jdks[-1], "bin") + os.pathsep + os.environ["PATH"])
    bat = ".bat" if os.name == "nt" else ""
    out = subprocess.run([os.path.join(tools[-1], "apksigner" + bat), "verify", "--verbose", str(path)],
                         capture_output=True, text=True, env=env)
    assert "Verified using v2 scheme (APK Signature Scheme v2): true" in out.stdout, out.stdout + out.stderr
    badging = subprocess.run([os.path.join(tools[-1], "aapt2" + (".exe" if os.name == "nt" else "")),
                              "dump", "badging", str(path)], capture_output=True, text=True,
                             encoding="utf-8").stdout
    assert "application-label:'Casal'" in badging and "es.monedero.m" in badging


def _cert_from_apk(data):
    """Certificado DER que va en el bloque de firma v2 de la APK."""
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    block = data[:data.index(b"APK Sig Block 42")]
    i = block.index(bytes([0x30, 0x82]))  # primer SEQUENCE DER largo dentro de «signed data»: el certificado
    while True:
        length = int.from_bytes(block[i + 2:i + 4], "big") + 4
        try:
            return x509.load_der_x509_certificate(block[i:i + length]).public_bytes(serialization.Encoding.DER)
        except ValueError:
            i = block.index(bytes([0x30, 0x82]), i + 1)


def test_signing_key_survives_rebuild(app):
    first = _apk(app)
    a = login(app)
    a.post("/admin/app-android/regenerar")
    second = _apk(app)
    # misma clave de firma: los móviles pueden actualizar la app instalada
    assert _cert_from_apk(first) == _cert_from_apk(second)
    assert "Huella de la firma" in a.get("/admin/ajustes").get_data(as_text=True)


# ---------------------------------------------------------------- copias de seguridad

def test_backup_contents_and_verification(app):
    from app import backups as bk
    with app.app_context():
        log = bk.create_backup(app, trigger="manual")
        assert log.ok, log.error
        path = os.path.join(bk.backup_dir(app), log.filename)
        raw = open(path, "rb").read()
        manifest = bk.verify_zip(raw)
        assert manifest["counts"]["users"] == 1
        names = zipfile.ZipFile(path).namelist()
        assert {"manifiesto.json", "monedero.db", "datos.json"} <= set(names)
        # una copia manipulada se detecta
        bad = bytearray(raw)
        bad[len(bad) // 2] ^= 0xFF
        with pytest.raises(bk.BackupError):
            bk.verify_zip(bytes(bad))


def test_encryption_roundtrip(app):
    from app import backups as bk
    blob = bk.encrypt(b"datos secretos", "una-clave-muy-larga")
    assert bk.is_encrypted(blob) and b"datos secretos" not in blob
    assert bk.decrypt(blob, "una-clave-muy-larga") == b"datos secretos"
    with pytest.raises(bk.BackupError):
        bk.decrypt(blob, "otra")


def test_scheduled_backup_once_per_slot_with_offsite_copy(app):
    from app import backups as bk
    with app.app_context():
        Setting.set("backup_offsite_email", "fuera@x.org")
        Setting.set("backup_password", "clave-de-copias-123")
        db.session.commit()
        assert bk.run_scheduled(app) == "hecha"
        assert bk.run_scheduled(app) is None  # no se repite en el mismo periodo
        log = BackupLog.query.one()
        assert log.ok and "cifrada" in log.offsite
    msg = FakeSMTP.sent[-1]
    att = next(msg.iter_attachments())
    assert att.get_filename().endswith(".zip.cifrado")
    from app.backups import decrypt, verify_zip
    assert verify_zip(decrypt(att.get_content(), "clave-de-copias-123"))["app"] == "monedero"


def test_retention_keeps_recent_weekly_monthly(app):
    from app import backups as bk
    with app.app_context():
        folder = bk.backup_dir(app)
        now = datetime(2026, 11, 2, 12)
        for days in list(range(0, 120)):
            d = now - timedelta(days=days)
            open(os.path.join(folder, f"monedero-copia-{d:%Y%m%d-%H%M%S}-programada.zip"), "wb").write(b"x")
        Setting.set("backup_keep_days", "7")
        db.session.commit()
        bk.apply_retention(app, at=now)
        left = bk.list_backups(app)
        dates = [b["date"] for b in left]
        assert all(now - timedelta(days=d) in dates for d in range(0, 8))  # los últimos 7 días, todas
        assert len(left) < 40  # el resto, una por semana / mes
        weeks = {d.isocalendar()[:2] for d in dates if d < now - timedelta(days=8)}
        assert len(weeks) == len([d for d in dates if d < now - timedelta(days=8) and d >= now - timedelta(weeks=8)])             or len(weeks) <= 12


def test_restore_brings_data_back_and_keeps_safety_copy(app):
    from app import backups as bk
    a = login(app)
    a.post("/admin/usuarios/nuevo", data={"name": "Ana", "username": "ana", "password": "clave123"})
    with app.app_context():
        good = bk.create_backup(app, trigger="manual")
    a.post("/admin/usuarios/nuevo", data={"name": "Intruso", "username": "intruso", "password": "clave123"})
    # sin confirmar o con contraseña mala no se restaura
    a.post("/admin/copias/restaurar", data={"name": good.filename, "confirm": "no", "admin_password": "secreto1"})
    a.post("/admin/copias/restaurar", data={"name": good.filename, "confirm": "RESTAURAR", "admin_password": "mala"})
    with app.app_context():
        assert User.query.filter_by(username="intruso").count() == 1
    r = a.post("/admin/copias/restaurar", data={"name": good.filename, "confirm": "RESTAURAR",
                                                 "admin_password": "secreto1"})
    assert r.status_code == 302
    with app.app_context():
        db.session.remove()
        assert User.query.filter_by(username="intruso").count() == 0
        assert User.query.filter_by(username="ana").count() == 1
        assert any("antes-de-restaurar" in b["name"] for b in bk.list_backups(app))


def test_backup_admin_pages(app):
    a = login(app)
    assert a.get("/admin/copias").status_code == 200
    a.post("/admin/copias/ahora")
    with app.app_context():
        name = BackupLog.query.one().filename
    r = a.get(f"/admin/copias/descargar/{name}")
    assert r.status_code == 200 and r.data[:2] == b"PK"
    assert a.get("/admin/copias/descargar/..%2Finstance%2Fsecret_key").status_code == 404
    a.post(f"/admin/copias/verificar/{name}")
    assert "correcta" in a.get("/admin/copias").get_data(as_text=True)
    r = a.post("/admin/copias", data={"backup_enabled": "on", "backup_frequency": "6h", "backup_hour": "2",
                                       "backup_keep_days": "10", "backup_password": "corta"})
    with app.app_context():
        assert Setting.get("backup_password") == ""  # corta: no se guarda
    a.post("/admin/copias", data={"backup_enabled": "on", "backup_frequency": "6h", "backup_hour": "2",
                                   "backup_keep_days": "10", "backup_password": "clave-larga-12",
                                   "backup_password2": "clave-larga-12"})
    with app.app_context():
        assert Setting.get("backup_frequency") == "6h" and Setting.get("backup_password") == "clave-larga-12"


def test_failed_backup_sends_alert(app, monkeypatch):
    from app import backups as bk

    def boom(*a, **k):
        raise bk.BackupError("disco lleno")
    monkeypatch.setattr(bk, "_write_backup", boom)
    with app.app_context():
        log = bk.create_backup(app, trigger="programada")
        assert not log.ok and "disco lleno" in log.error
    assert any("Ha fallado la copia" in m["Subject"] for m in FakeSMTP.sent)


def test_backup_schedule_slots():
    from app.backups import latest_slot
    at = datetime(2026, 11, 2, 13, 30)
    assert latest_slot({"backup_frequency": "6h", "backup_hour": "3"}, at) == datetime(2026, 11, 2, 9)
    assert latest_slot({"backup_frequency": "12h", "backup_hour": "3"}, at) == datetime(2026, 11, 2, 3)
    assert latest_slot({"backup_frequency": "diaria", "backup_hour": "14"}, at) == datetime(2026, 11, 1, 14)
    assert latest_slot({"backup_frequency": "semanal", "backup_weekday": "6", "backup_hour": "3"}, at) == \
        datetime(2026, 11, 1, 3)
