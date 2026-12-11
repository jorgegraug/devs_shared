"""Logo e icono personalizables."""

import io

import pytest
from PIL import Image

from app import create_app
from app.extensions import db
from app.models import Setting, User
from tests.test_monedero import TestConfig


@pytest.fixture()
def app(tmp_path):
    app = create_app(TestConfig, instance_path=str(tmp_path))
    with app.app_context():
        u = User(name="Admin", username="admin", is_admin=True)
        u.set_password("secreto1")
        db.session.add(u)
        db.session.commit()
    yield app


@pytest.fixture()
def admin(app):
    c = app.test_client()
    c.post("/login", data={"username": "admin", "password": "secreto1"})
    return c


def png(w=400, h=200, color=(200, 30, 30, 255), fmt="PNG"):
    img = Image.new("RGBA" if fmt == "PNG" else "RGB", (w, h), color if fmt == "PNG" else color[:3])
    buf = io.BytesIO()
    img.save(buf, fmt)
    buf.seek(0)
    return buf


def upload(admin, **fields):
    data = {"icon_mode": "initials", "icon_bg": "brand"}
    for k, v in fields.items():
        data[k] = (v, f"{k}.png") if isinstance(v, io.BytesIO) else v
    return admin.post("/admin/ajustes/marca", data=data, content_type="multipart/form-data")


def icon_bytes(admin, name="icon-512.png"):
    m = admin.get("/manifest.webmanifest").get_json()
    src = next(i["src"] for i in m["icons"] if name in i["src"])
    r = admin.get(src)
    assert r.status_code == 200 and r.mimetype == "image/png"
    return Image.open(io.BytesIO(r.data)).convert("RGB"), src


def test_upload_logo_shows_everywhere(app, admin):
    assert upload(admin, logo=png()).status_code == 302
    with app.app_context():
        version = Setting.get("logo_version")
    assert version
    assert admin.get(f"/marca/logo.png?v={version}").status_code == 200
    for url in ["/", "/admin/", "/admin/cartel", "/admin/ajustes"]:
        assert f"/marca/logo.png?v={version}" in admin.get(url).get_data(as_text=True), url
    assert f"/marca/logo.png?v={version}" in app.test_client().get("/login").get_data(as_text=True)


def test_logo_as_icon_changes_icons_and_url(app, admin):
    before, src_before = icon_bytes(admin)
    upload(admin, logo=png(color=(255, 0, 0, 255)), icon_mode="logo", icon_bg="white")
    after, src_after = icon_bytes(admin)
    assert src_before != src_after  # cambia la URL: los navegadores no usan la caché vieja
    # fondo blanco en la esquina superior izquierda (dentro de la zona redondeada) y logo rojo en el centro
    assert after.getpixel((256, 256))[0] > 200 and after.getpixel((256, 256))[1] < 50
    assert after.getpixel((150, 120)) == (255, 255, 255) or after.getpixel((256, 100)) == (255, 255, 255)


def test_own_icon_image(app, admin):
    upload(admin, icon=png(600, 600, (0, 0, 255, 255)), icon_mode="image")
    img, _ = icon_bytes(admin, "maskable-512.png")
    assert img.getpixel((10, 10)) == (0, 0, 255)  # imagen recortada a pantalla completa
    apple = admin.get(admin.get("/").get_data(as_text=True).split('rel="apple-touch-icon" href="')[1].split('"')[0])
    assert Image.open(io.BytesIO(apple.data)).mode == "RGB"  # iOS: sin transparencia


def test_logo_mode_without_logo_falls_back(app, admin):
    upload(admin, icon_mode="logo")
    with app.app_context():
        assert Setting.get("icon_mode") == "initials"


def test_rejects_svg_and_garbage(app, admin):
    svg = io.BytesIO(b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')
    r = upload(admin, logo=svg)
    assert r.status_code == 302
    with app.app_context():
        assert not Setting.get("logo_version")
    page = admin.get("/admin/ajustes").get_data(as_text=True)
    assert "No se ha podido leer la imagen" in page or "Formato no admitido" in page


def test_jpeg_is_reencoded_as_png_without_metadata(app, admin):
    upload(admin, logo=png(3000, 1000, fmt="JPEG"))
    with app.app_context():
        version = Setting.get("logo_version")
    data = admin.get(f"/marca/logo.png?v={version}").data
    img = Image.open(io.BytesIO(data))
    assert img.format == "PNG" and max(img.size) <= 1024 and not img.info.get("exif")


def test_remove_logo(app, admin):
    upload(admin, logo=png(), icon_mode="logo")
    upload(admin, logo_remove="on")
    with app.app_context():
        assert not Setting.get("logo_version") and Setting.get("icon_mode") == "initials"
    assert "/marca/logo.png" not in admin.get("/").get_data(as_text=True)
    assert app.test_client().get("/marca/logo.png").status_code == 404


def test_report_email_includes_absolute_logo(app, admin):
    upload(admin, logo=png())
    with app.app_context():
        Setting.set("base_url", "https://monedero.ejemplo.org")
        db.session.commit()
        from datetime import datetime, timedelta
        from app.reports import build_report, render_report
        html, _ = render_report(build_report(datetime.now() - timedelta(days=1), datetime.now()))
        assert "https://monedero.ejemplo.org/marca/logo.png?v=" in html
