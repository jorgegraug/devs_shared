"""APK de Android de cada asociación, generada en el propio servidor a partir de app/android/plantilla.apk.

La plantilla (ver android/construir_plantilla.py) es una app mínima que abre la web del monedero. Aquí se personaliza:
  - paquete único por instalación (es.monedero.m<16 hex>), mismo largo que la marca de la plantilla
  - nombre bajo el icono (nombre corto de la asociación), versionCode creciente
  - assets/config.json (dirección y color) e iconos (los mismos que la app web)
y se firma con el esquema de firma APK v2 (Android 7+) usando una clave propia de la instalación, guardada en
instance/android/. Todo en Python: no hace falta Java ni el SDK de Android en el servidor.

Importante: la clave de firma debe conservarse (va en las copias de seguridad). Con otra clave, los móviles no
pueden actualizar la app instalada y habría que desinstalarla primero.
"""

import hashlib
import io
import json
import os
import struct
import time
import zipfile
import zlib
from datetime import datetime, timedelta, timezone

from PIL import Image

TEMPLATE = os.path.join(os.path.dirname(__file__), "android", "plantilla.apk")
PKG_MARK = "es.monedero.mxxxxxxxxxxxxxxxx"
LABEL_MARK = "MONEDEROETIQUETAxxxxxxxxxxxxxxxx"
VERSION_MARK = 2071111111
EPOCH = 1735689600  # 2025-01-01: el versionCode cuenta minutos desde aquí


class ApkError(Exception):
    pass


# ---------------------------------------------------------------- clave de firma

def signing_material(folder, org_name):
    """(clave privada, certificado DER) de la instalación; se crean la primera vez."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    os.makedirs(folder, exist_ok=True)
    key_path, cert_path = os.path.join(folder, "firma.pem"), os.path.join(folder, "firma.crt")
    if os.path.exists(key_path) and os.path.exists(cert_path):
        with open(key_path, "rb") as fh:
            key = serialization.load_pem_private_key(fh.read(), password=None)
        with open(cert_path, "rb") as fh:
            cert = x509.load_pem_x509_certificate(fh.read())
        return key, cert.public_bytes(serialization.Encoding.DER)

    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Monedero {org_name}"[:64]),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, (org_name or "Monedero")[:64])])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=365 * 40)).sign(key, hashes.SHA256()))
    with open(key_path, "wb") as fh:
        fh.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                   serialization.NoEncryption()))
    with open(cert_path, "wb") as fh:
        fh.write(cert.public_bytes(serialization.Encoding.PEM))
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass
    return key, cert.public_bytes(serialization.Encoding.DER)


def certificate_fingerprint(folder):
    """Huella SHA-256 del certificado (para comprobar que una APK es auténtica)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    path = os.path.join(folder, "firma.crt")
    if not os.path.exists(path):
        return None
    with open(path, "rb") as fh:
        der = x509.load_pem_x509_certificate(fh.read()).public_bytes(serialization.Encoding.DER)
    digest = hashlib.sha256(der).hexdigest().upper()
    return ":".join(digest[i:i + 2] for i in range(0, len(digest), 2))


# ---------------------------------------------------------------- parches de la plantilla

def package_name(install_id):
    pkg = "es.monedero.m" + install_id[:16].lower()
    if len(pkg) != len(PKG_MARK):
        raise ApkError("Identificador de instalación no válido.")
    return pkg


def _replace_utf16(data, old, new):
    a, b = old.encode("utf-16-le"), new.encode("utf-16-le")
    if len(a) != len(b) or data.count(a) != 1:
        raise ApkError("La plantilla de la APK no es la esperada (paquete).")
    return data.replace(a, b)


def _fit_label(label):
    label = " ".join((label or "Monedero").split()) or "Monedero"
    while len(label.encode("utf-8")) > len(LABEL_MARK):
        label = label[:-1]
    return label.strip() or "Monedero"


def _replace_label(arsc, label):
    """Sustituye la cadena app_name en el «string pool» UTF-8 de resources.arsc (mismo hueco, longitudes nuevas)."""
    mark = LABEL_MARK.encode()
    i = arsc.find(mark)
    if i < 2 or arsc.count(mark) != 1 or arsc[i - 2] != len(LABEL_MARK) or arsc[i - 1] != len(mark):
        raise ApkError("La plantilla de la APK no es la esperada (nombre).")
    new = label.encode("utf-8")
    chars = len(label.encode("utf-16-le")) // 2
    if chars > 127 or len(new) > len(mark):
        raise ApkError("Nombre demasiado largo.")
    slot = bytes([chars, len(new)]) + new + b"\x00"
    slot += b"\x00" * (2 + len(mark) + 1 - len(slot))
    return arsc[:i - 2] + slot + arsc[i + len(mark) + 1:]


def _replace_version(manifest, code):
    mark = struct.pack("<I", VERSION_MARK)
    if manifest.count(mark) != 1:
        raise ApkError("La plantilla de la APK no es la esperada (versión).")
    return manifest.replace(mark, struct.pack("<I", code))


def _png(img, size):
    out = io.BytesIO()
    img.convert("RGBA").resize((size, size), Image.LANCZOS).save(out, "PNG", optimize=True)
    return out.getvalue()


# ---------------------------------------------------------------- zip alineado

def _build_zip(entries):
    """entries: [(nombre, datos, comprimir)]. Los ficheros sin comprimir quedan alineados a 4 bytes (Android 11+)."""
    body, central = bytearray(), bytearray()
    for name, data, compress in entries:
        nb = name.encode("utf-8")
        crc = zlib.crc32(data) & 0xFFFFFFFF
        if compress:
            c = zlib.compressobj(9, zlib.DEFLATED, -15)
            payload, method = c.compress(data) + c.flush(), 8
        else:
            payload, method = data, 0
        offset = len(body)
        extra = b""
        if method == 0:  # campo extra de alineación de Android (0xD935)
            pad = (-(offset + 30 + len(nb) + 6)) % 4
            extra = struct.pack("<HHH", 0xD935, 2 + pad, 4) + b"\x00" * pad
        body += struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, 0, method, 0, 0x21, crc, len(payload), len(data),
                            len(nb), len(extra)) + nb + extra + payload
        central += struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, 20, 20, 0, method, 0, 0x21, crc, len(payload),
                               len(data), len(nb), 0, 0, 0, 0, 0, offset) + nb
    return bytes(body), bytes(central)


def _eocd(count, cd_size, cd_offset):
    return struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, count, count, cd_size, cd_offset, 0)


# ---------------------------------------------------------------- firma APK v2

def _lp(b):
    return struct.pack("<I", len(b)) + b


def _chunked_digest(sections):
    chunks = []
    for sec in sections:
        for i in range(0, len(sec), 1 << 20):
            part = sec[i:i + (1 << 20)]
            chunks.append(hashlib.sha256(b"\xa5" + struct.pack("<I", len(part)) + part).digest())
    return hashlib.sha256(b"\x5a" + struct.pack("<I", len(chunks)) + b"".join(chunks)).digest()


def _sign_v2(body, central, count, key, cert_der):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    algo = struct.pack("<I", 0x0103)  # RSASSA-PKCS1-v1_5 con SHA2-256
    digest = _chunked_digest([body, central, _eocd(count, len(central), len(body))])
    signed_data = _lp(_lp(algo + _lp(digest))) + _lp(_lp(cert_der)) + _lp(b"")
    signature = key.sign(signed_data, padding.PKCS1v15(), hashes.SHA256())
    public = key.public_key().public_bytes(serialization.Encoding.DER,
                                           serialization.PublicFormat.SubjectPublicKeyInfo)
    signer = _lp(signed_data) + _lp(_lp(algo + _lp(signature))) + _lp(public)
    value = _lp(_lp(signer))
    pair = struct.pack("<Q", 4 + len(value)) + struct.pack("<I", 0x7109871A) + value
    size = len(pair) + 8 + 16
    block = struct.pack("<Q", size) + pair + struct.pack("<Q", size) + b"APK Sig Block 42"
    return body + block + central + _eocd(count, len(central), len(body) + len(block))


# ---------------------------------------------------------------- APK completa

def build_apk(*, install_id, org_name, label, url, color, icon_192, icon_maskable, key_folder, version_name,
              version_code=None):
    """Devuelve los bytes de la APK firmada para esta asociación."""
    if not os.path.exists(TEMPLATE):
        raise ApkError("Falta la plantilla de la APK (app/android/plantilla.apk).")
    pkg = package_name(install_id)
    code = version_code or max(1, int((time.time() - EPOCH) // 60))
    key, cert_der = signing_material(key_folder, org_name)
    config = json.dumps({"url": url.rstrip("/"), "color": color, "name": org_name}, ensure_ascii=False).encode()

    entries = []
    with zipfile.ZipFile(TEMPLATE) as tpl:
        for item in tpl.infolist():
            name = item.filename
            if name.startswith("META-INF/"):
                continue
            data = tpl.read(name)
            if name == "AndroidManifest.xml":
                data = _replace_version(_replace_utf16(data, PKG_MARK, pkg), code)
            elif name == "resources.arsc":
                data = _replace_label(_replace_utf16(data, PKG_MARK, pkg), _fit_label(label))
            elif name == "assets/config.json":
                data = config
            elif name.endswith("/ic_launcher.png"):
                data = _png(icon_192, 192)
            elif name.endswith("/ic_launcher_bg.png"):
                data = _png(icon_maskable, 432)
            compress = not (name == "resources.arsc" or name.endswith(".png"))
            entries.append((name, data, compress))
    body, central = _build_zip(entries)
    return _sign_v2(body, central, len(entries), key, cert_der)


def apk_signature(s, icons_signature, version_name):
    """Huella de todo lo que cambia la APK: si no cambia, se reutiliza la ya generada."""
    template_hash = ""
    if os.path.exists(TEMPLATE):
        with open(TEMPLATE, "rb") as fh:
            template_hash = hashlib.sha1(fh.read()).hexdigest()[:8]
    raw = "|".join([s.get("install_id") or "", s.get("org_name") or "", s.get("org_short") or "",
                    s.get("base_url") or "", s.get("brand_color") or "", icons_signature, version_name,
                    template_hash])
    return hashlib.sha1(raw.encode()).hexdigest()[:12]
