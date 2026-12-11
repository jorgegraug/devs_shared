"""Copias de seguridad automáticas, verificadas y con rotación; restauración segura.

Qué lleva cada copia (un .zip en la carpeta de copias, fuera de la web):
  - monedero.db: instantánea coherente de la base SQLite (API de copia de SQLite: segura aunque haya cobros en curso)
    comprobada con PRAGMA integrity_check
  - datos.json: exportación de todas las tablas (sirve también con MySQL y para inspeccionar los datos)
  - secret_key, branding/ (logo e icono) y android/ (clave de firma de la app)
  - manifiesto.json: versión, recuento de filas y huella SHA-256 de cada fichero
Después de escribirla se vuelve a abrir y se verifica entera. Si algo falla, se avisa por correo.

Rotación: todas las copias de los últimos N días, la más reciente de cada semana (8 semanas) y de cada mes (12 meses);
nunca se borran las 3 más recientes. Opcionalmente se envía por correo una copia CIFRADA (AES-256-GCM, clave derivada
con scrypt de una contraseña) para tener una copia fuera del servidor.
"""

import hashlib
import io
import json
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import threading
import zipfile
from datetime import date, datetime, timedelta
from decimal import Decimal

from flask import current_app, g
from sqlalchemy import inspect, text, update

from .extensions import db
from .models import BackupLog, Setting, now

PREFIX = "monedero-copia-"
NAME_RE = re.compile(r"^monedero-copia-(\d{8}-\d{6})(?:-([a-z0-9-]+))?\.zip$")
ENC_MAGIC = b"MONEDERO-CIFRADO-1\n"
FREQUENCIES = {"6h": "Cada 6 horas", "12h": "Cada 12 horas", "diaria": "Diaria", "semanal": "Semanal"}
KEEP_NEWEST, KEEP_WEEKS, KEEP_MONTHS = 3, 8, 12
OFFSITE_MAX = 20 * 1024 * 1024
_lock = threading.Lock()


class BackupError(Exception):
    pass


def backup_dir(app=None):
    app = app or current_app
    folder = app.config.get("BACKUP_DIR")
    if not folder:
        base = app.instance_path
        folder = os.path.join(os.path.dirname(base), "copias") if os.path.basename(base) == "instance" \
            else os.path.join(base, "copias")
    os.makedirs(folder, exist_ok=True)
    return folder


def _sqlite_path():
    url = db.engine.url
    return url.database if url.get_backend_name() == "sqlite" and url.database not in (None, "", ":memory:") else None


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _json_default(v):
    if isinstance(v, (datetime,)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, bytes):
        return v.hex()
    return str(v)


# ---------------------------------------------------------------- crear

def _export_tables():
    """Todas las tablas tal como están en la base (columnas reales, aunque el esquema sea antiguo)."""
    insp = inspect(db.engine)
    data, counts = {}, {}
    with db.engine.connect() as conn:
        for table in insp.get_table_names():
            cols = [c["name"] for c in insp.get_columns(table)]
            rows = conn.execute(text(f'SELECT {", ".join(cols)} FROM {table}')).all()
            data[table] = {"columns": cols, "rows": [list(r) for r in rows]}
            counts[table] = len(rows)
    return data, counts


def _snapshot_sqlite(path, dest):
    src = sqlite3.connect(path, timeout=30)
    dst = sqlite3.connect(dest)
    try:
        src.backup(dst)  # copia coherente aunque otra petición esté escribiendo
        result = dst.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        dst.close()
        src.close()
    if result != "ok":
        raise BackupError(f"La base de datos no supera la comprobación de integridad: {result}")


def _instance_files(app):
    """(ruta en la copia, ruta real) de la clave, el logo/icono y la clave de firma de la app."""
    out = []
    key = os.path.join(app.instance_path, "secret_key")
    if os.path.exists(key):
        out.append(("secret_key", key))
    for sub in ("branding", "android"):
        folder = os.path.join(app.instance_path, sub)
        for root, _, files in os.walk(folder):
            for f in files:
                if sub == "android" and f.endswith(".apk"):
                    continue  # las APK se regeneran solas
                full = os.path.join(root, f)
                out.append((sub + "/" + os.path.relpath(full, folder).replace(os.sep, "/"), full))
    return out


def _write_backup(app, trigger):
    from . import APP_VERSION

    stamp = datetime.now()
    slug = re.sub(r"[^a-z0-9-]+", "-", trigger.lower()).strip("-")[:40]
    name = f"{PREFIX}{stamp:%Y%m%d-%H%M%S}-{slug}.zip"
    folder = backup_dir(app)
    final = os.path.join(folder, name)
    if os.path.exists(final):
        name = name.replace(".zip", f"-{secrets.token_hex(2)}.zip")
        final = os.path.join(folder, name)
    files = {}
    with tempfile.TemporaryDirectory() as tmp:
        sqlite_path = _sqlite_path()
        if sqlite_path:
            snap = os.path.join(tmp, "monedero.db")
            _snapshot_sqlite(sqlite_path, snap)
            with open(snap, "rb") as fh:
                files["monedero.db"] = fh.read()
        data, counts = _export_tables()
        files["datos.json"] = json.dumps(data, default=_json_default, ensure_ascii=False).encode("utf-8")
        for arc, real in _instance_files(app):
            with open(real, "rb") as fh:
                files[arc] = fh.read()
        manifest = {
            "app": "monedero", "version": APP_VERSION, "created": stamp.isoformat(timespec="seconds"),
            "trigger": trigger, "engine": db.engine.url.get_backend_name(),
            "schema_version": Setting.get("schema_version"), "org_name": Setting.get("org_name"),
            "counts": counts, "files": {k: _sha256(v) for k, v in files.items()},
        }
        tmp_zip = os.path.join(folder, f".{name}.tmp")
        with zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifiesto.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            for arc, content in files.items():
                zf.writestr(arc, content)
        with open(tmp_zip, "rb") as fh:
            raw = fh.read()
        verify_zip(raw)  # se vuelve a leer y comprobar antes de darla por buena
        os.replace(tmp_zip, final)
    return final, raw


def verify_zip(raw):
    """Comprueba una copia (bytes del zip): integridad del zip, huellas del manifiesto y de la base SQLite."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise BackupError("El fichero no es una copia válida (zip dañado).")
    with zf:
        if zf.testzip() is not None:
            raise BackupError("La copia está dañada (error de CRC).")
        try:
            manifest = json.loads(zf.read("manifiesto.json"))
        except KeyError:
            raise BackupError("No es una copia del Monedero (falta el manifiesto).")
        for arc, digest in manifest.get("files", {}).items():
            if _sha256(zf.read(arc)) != digest:
                raise BackupError(f"La copia está dañada: «{arc}» no coincide con su huella.")
        if "monedero.db" in manifest.get("files", {}):
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "check.db")
                with open(path, "wb") as fh:
                    fh.write(zf.read("monedero.db"))
                con = sqlite3.connect(path)
                try:
                    result = con.execute("PRAGMA integrity_check").fetchone()[0]
                finally:
                    con.close()
                if result != "ok":
                    raise BackupError(f"La base de datos de la copia no está íntegra: {result}")
    return manifest


def create_backup(app=None, trigger="manual", offsite=True):
    """Crea, verifica y registra una copia; aplica la rotación y la envía fuera si está configurado."""
    app = app or current_app._get_current_object()
    log = BackupLog(trigger=trigger)
    with _lock:
        try:
            path, raw = _write_backup(app, trigger)
            log.ok = True
            log.filename = os.path.basename(path)
            log.size = len(raw)
            log.sha256 = _sha256(raw)
            if offsite:
                log.offsite = _send_offsite(raw, log.filename)
            apply_retention(app)
        except Exception as err:  # noqa: BLE001 - cualquier fallo se registra y se avisa
            db.session.rollback()
            log.ok = False
            log.error = str(err)[:500]
            app.logger.exception("Fallo en la copia de seguridad")
    db.session.add(log)
    db.session.commit()
    if not log.ok:
        _alert(log)
    return log


def safety_copy(app, reason):
    """Copia rápida del fichero SQLite antes de una operación delicada (actualizar o restaurar)."""
    path = _sqlite_path()
    if not path or not os.path.exists(path):
        return None
    dest = os.path.join(backup_dir(app), f"{PREFIX}{datetime.now():%Y%m%d-%H%M%S}-{reason}.db")
    src, dst = sqlite3.connect(path, timeout=30), sqlite3.connect(dest)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    app.logger.warning("Copia de seguridad previa: %s", dest)
    return dest


# ---------------------------------------------------------------- cifrado (copias que salen del servidor)

def encrypt(raw, password):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

    salt, nonce = os.urandom(16), os.urandom(12)
    key = Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(password.encode("utf-8"))
    return ENC_MAGIC + salt + nonce + AESGCM(key).encrypt(nonce, raw, ENC_MAGIC)


def decrypt(blob, password):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

    if not blob.startswith(ENC_MAGIC):
        return blob
    if not password:
        raise BackupError("La copia está cifrada: indica la contraseña de las copias.")
    body = blob[len(ENC_MAGIC):]
    salt, nonce, ct = body[:16], body[16:28], body[28:]
    key = Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(password.encode("utf-8"))
    try:
        return AESGCM(key).decrypt(nonce, ct, ENC_MAGIC)
    except InvalidTag:
        raise BackupError("Contraseña incorrecta o copia cifrada dañada.")


def is_encrypted(blob):
    return blob.startswith(ENC_MAGIC)


def _send_offsite(raw, filename):
    from . import mailer

    s = Setting.all()
    to = (s.get("backup_offsite_email") or "").strip()
    if not to:
        return None
    if not s.get("backup_password"):
        return "no enviada: falta la contraseña de cifrado"
    blob = encrypt(raw, s["backup_password"])
    if len(blob) > OFFSITE_MAX:
        return f"no enviada: la copia ocupa {len(blob) // 1048576} MB (máximo 20 MB por correo)"
    html = render_mail("email/copia.html", filename=filename)
    txt = render_mail("email/copia.txt", filename=filename)
    try:
        mailer.send([to], f"Copia de seguridad del monedero · {s.get('org_name')} · {datetime.now():%d/%m/%Y %H:%M}",
                    html, txt, attachments=[(filename + ".cifrado", blob, "application/octet-stream")])
        return f"enviada cifrada a {to}"
    except mailer.MailError as err:
        return f"error al enviar: {err}"[:255]


def render_mail(template, **ctx):
    from flask import render_template
    return render_template(template, **ctx)


def _alert(log):
    """Aviso por correo a la administración cuando falla una copia."""
    from . import mailer
    from .models import User
    from .reports import recipients

    if Setting.get("backup_alert") != "1" or not mailer.configured():
        return
    to = set(recipients())
    to |= {u.email for u in User.query.filter(User.is_admin.is_(True), User.active.is_(True)).all() if u.email}
    if not to:
        return
    try:
        mailer.send(sorted(to), f"⚠ Ha fallado la copia de seguridad del monedero · {Setting.get('org_name')}",
                    render_mail("email/copia_fallo.html", log=log), render_mail("email/copia_fallo.txt", log=log))
    except Exception:  # noqa: BLE001
        current_app.logger.exception("No se pudo enviar el aviso de copia fallida")


# ---------------------------------------------------------------- listado y rotación

def list_backups(app=None):
    """Copias del disco, de la más reciente a la más antigua: [{name, path, size, date}]."""
    folder = backup_dir(app)
    out = []
    for f in os.listdir(folder):
        m = NAME_RE.match(f)
        if not m:
            continue
        path = os.path.join(folder, f)
        out.append({"name": f, "path": path, "size": os.path.getsize(path),
                    "date": datetime.strptime(m.group(1), "%Y%m%d-%H%M%S"),
                    "kind": (m.group(2) or "copia").replace("-", " ")})
    return sorted(out, key=lambda b: b["date"], reverse=True)


def apply_retention(app=None, at=None):
    """Borra las copias sobrantes según la rotación. Devuelve los nombres borrados."""
    at = at or datetime.now()
    try:
        keep_days = max(1, int(Setting.get("backup_keep_days") or 14))
    except ValueError:
        keep_days = 14
    backups = list_backups(app)
    keep = {b["name"] for b in backups[:KEEP_NEWEST]}
    keep |= {b["name"] for b in backups if b["date"] >= at - timedelta(days=keep_days)}
    weeks, months = {}, {}
    for b in backups:  # de la más reciente a la más antigua: la primera de cada semana/mes es la más nueva
        wk = b["date"].isocalendar()[:2]
        mo = (b["date"].year, b["date"].month)
        if b["date"] >= at - timedelta(weeks=KEEP_WEEKS):
            weeks.setdefault(wk, b["name"])
        if b["date"] >= at - timedelta(days=31 * KEEP_MONTHS):
            months.setdefault(mo, b["name"])
    keep |= set(weeks.values()) | set(months.values())
    removed = []
    for b in backups:
        if b["name"] not in keep:
            os.remove(b["path"])
            removed.append(b["name"])
    # copias previas a actualizaciones (.db): se conservan 90 días
    folder = backup_dir(app)
    for f in os.listdir(folder):
        if f.startswith(PREFIX) and f.endswith(".db"):
            path = os.path.join(folder, f)
            if datetime.fromtimestamp(os.path.getmtime(path)) < at - timedelta(days=90):
                os.remove(path)
                removed.append(f)
    return removed


# ---------------------------------------------------------------- programación

def latest_slot(s=None, at=None):
    s = s or Setting.all()
    at = at or now()
    hour = min(max(int(s.get("backup_hour") or 3), 0), 23)
    freq = s.get("backup_frequency") or "diaria"
    base = at.replace(minute=0, second=0, microsecond=0)
    if freq in ("6h", "12h"):
        step = 6 if freq == "6h" else 12
        return base - timedelta(hours=(base.hour - hour) % step)
    day = base.replace(hour=hour)
    if freq == "semanal":
        wd = int(s.get("backup_weekday") or 0) % 7
        slot = day - timedelta(days=(at.weekday() - wd) % 7)
        return slot if slot <= at else slot - timedelta(days=7)
    return day if day <= at else day - timedelta(days=1)


def next_slot(s=None):
    s = s or Setting.all()
    slot = latest_slot(s)
    step = {"6h": timedelta(hours=6), "12h": timedelta(hours=12), "semanal": timedelta(days=7)}.get(
        s.get("backup_frequency"), timedelta(days=1))
    return slot + step


def describe_schedule(s=None):
    s = s or Setting.all()
    from .reports import WEEKDAYS
    hour = int(s.get("backup_hour") or 3)
    freq = s.get("backup_frequency")
    if freq in ("6h", "12h"):
        step = 6 if freq == "6h" else 12
        hours = sorted((hour + k * step) % 24 for k in range(24 // step))
        return f"Cada {step} horas ({', '.join(f'{h:02d}:00' for h in hours)})"
    if freq == "semanal":
        return f"Cada {WEEKDAYS[int(s.get('backup_weekday') or 0) % 7]} a las {hour:02d}:00"
    return f"Cada día a las {hour:02d}:00"


def reset_schedule():
    Setting.set("backup_last_slot", latest_slot().isoformat())


def run_scheduled(app=None):
    """Hace la copia programada si toca. Devuelve el resultado o None."""
    s = Setting.all()
    if s.get("backup_enabled") != "1":
        return None
    slot = latest_slot(s).isoformat()
    last = s.get("backup_last_slot") or ""
    if last >= slot:
        return None
    if db.session.get(Setting, "backup_last_slot") is None:
        Setting.set("backup_last_slot", last)
        db.session.commit()
    res = db.session.execute(update(Setting).where(Setting.key == "backup_last_slot", Setting.value == last)
                             .values(value=slot))
    db.session.commit()
    g.pop("_settings", None)
    if res.rowcount != 1:
        return None  # otro proceso se ha adelantado
    log = create_backup(app, trigger="programada")
    return "hecha" if log.ok else f"error: {log.error}"


def last_success():
    return BackupLog.query.filter_by(ok=True).order_by(BackupLog.id.desc()).first()


def health():
    """None si todo va bien; si no, un aviso para la administración."""
    s = Setting.all()
    if s.get("backup_enabled") != "1":
        return "Las copias de seguridad automáticas están desactivadas."
    last = last_success()
    limit = {"6h": timedelta(hours=14), "12h": timedelta(hours=26), "semanal": timedelta(days=8)}.get(
        s.get("backup_frequency"), timedelta(days=2))
    if last is None:
        installed = s.get("installed_at") or ""
        if installed and installed < (now() - limit).isoformat():
            return "Todavía no se ha hecho ninguna copia de seguridad."
        return None
    if last.created_at < now() - limit:
        return f"La última copia de seguridad correcta es del {last.created_at:%d/%m/%Y %H:%M}."
    failed = BackupLog.query.order_by(BackupLog.id.desc()).first()
    if failed and not failed.ok:
        return f"La última copia de seguridad ha fallado: {failed.error}"
    return None


# ---------------------------------------------------------------- restaurar

def _convert(value, col_type):
    """Valor de datos.json -> tipo de la columna (las fechas van como texto ISO)."""
    if value is None:
        return None
    try:
        py = col_type.python_type
    except NotImplementedError:
        return value
    if py is datetime and isinstance(value, str):
        return datetime.fromisoformat(value)
    if py is date and isinstance(value, str):
        return date.fromisoformat(value[:10])
    if py is Decimal:
        return Decimal(str(value))
    if py is bool:
        return bool(value)
    return value


def _restore_json(data):
    """Restaura desde datos.json (bases que no son SQLite, p. ej. MySQL): vacía las tablas y vuelve a cargarlas."""
    tables = [t for t in db.metadata.sorted_tables if t.name in data]
    with db.engine.begin() as conn:
        for table in reversed(tables):
            conn.execute(table.delete())
        for table in tables:
            cols = [c for c in data[table.name]["columns"] if c in table.c]
            idx = [data[table.name]["columns"].index(c) for c in cols]
            rows = []
            for r in data[table.name]["rows"]:
                row = {}
                for c, i in zip(cols, idx):
                    row[c] = _convert(r[i], table.c[c].type)
                rows.append(row)
            if rows:
                conn.execute(table.insert(), rows)


def restore(app, blob, password=None):
    """Restaura una copia (bytes de .zip o .zip.cifrado). Antes hace una copia del estado actual."""
    from .migrations import migrate

    raw = decrypt(blob, password)
    manifest = verify_zip(raw)
    pre = create_backup(app, trigger="antes-de-restaurar", offsite=False)
    if not pre.ok:
        raise BackupError(f"No se ha podido hacer la copia previa, así que no se restaura nada: {pre.error}")
    zf = zipfile.ZipFile(io.BytesIO(raw))
    sqlite_path = _sqlite_path()
    db.session.remove()
    db.engine.dispose()
    with tempfile.TemporaryDirectory() as tmp:
        if sqlite_path and "monedero.db" in zf.namelist():
            src_path = os.path.join(tmp, "restaurar.db")
            with open(src_path, "wb") as fh:
                fh.write(zf.read("monedero.db"))
            src = sqlite3.connect(src_path)
            dst = sqlite3.connect(sqlite_path, timeout=60)
            try:
                src.backup(dst)  # escribe sobre la base en uso, con bloqueo: los demás procesos ven los datos nuevos
            finally:
                dst.close()
                src.close()
        else:
            _restore_json(json.loads(zf.read("datos.json")))
    restart_needed = False
    for arc in zf.namelist():
        if arc == "secret_key" or arc.startswith(("branding/", "android/")):
            dest = os.path.join(app.instance_path, *arc.split("/"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            content = zf.read(arc)
            if arc == "secret_key" and os.path.exists(dest):
                with open(dest, "rb") as fh:
                    restart_needed = fh.read() != content
            with open(dest, "wb") as fh:
                fh.write(content)
    shutil.rmtree(os.path.join(app.instance_path, "icons"), ignore_errors=True)  # se regeneran
    g.pop("_settings", None)
    migrate(app)  # por si la copia es de una versión anterior
    if restart_needed:
        request_restart(app)
    return manifest, restart_needed


def request_restart(app):
    """Pide a Passenger (cPanel) que recargue la aplicación en la siguiente petición."""
    root = os.path.dirname(app.root_path)
    try:
        os.makedirs(os.path.join(root, "tmp"), exist_ok=True)
        with open(os.path.join(root, "tmp", "restart.txt"), "w") as fh:
            fh.write(datetime.now().isoformat())
    except OSError:
        pass
