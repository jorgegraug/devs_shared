"""Importación de personas desde CSV o Excel (nombre, apellidos, email y, opcionalmente, teléfono).

Se reconocen las columnas por su cabecera (sin importar mayúsculas ni tildes: «Nombre», «Apellidos», «Email»,
«Correo electrónico», «Teléfono», «Móvil»…). Si el fichero no tiene cabecera, se toman en ese orden.
"""

import csv
import io
import json
import os
import re
import secrets
import time
import unicodedata

from sqlalchemy import func

from .models import User

MAX_ROWS = 5000
EMAIL_RE = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]{2,}$")
ALIASES = {
    "nombre": ("nombre", "name", "nom", "nombre de pila", "first name"),
    "apellidos": ("apellidos", "apellido", "apellido(s)", "cognoms", "surname", "last name", "apellido 1"),
    "apellido2": ("apellido 2", "segundo apellido"),
    "email": ("email", "e-mail", "correo", "correo electronico", "mail", "correu", "correu electronic"),
    "telefono": ("telefono", "movil", "tel", "tlf", "phone", "telefon", "mobil", "celular"),
    "completo": ("nombre y apellidos", "nombre completo", "nom i cognoms", "full name"),
}


class ImportError_(Exception):
    pass


def _norm(text):
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", text.replace("_", " ").replace(".", " ")).strip()


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)  # teléfonos leídos de Excel como número
    return " ".join(str(v).split())


def read_rows(filename, data):
    """Filas del fichero como listas de textos."""
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".xlsm")):
        try:
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception:  # noqa: BLE001
            raise ImportError_("No se ha podido leer el Excel. Guárdalo como .xlsx o como CSV.")
        rows = [[_cell(c) for c in row] for row in wb.worksheets[0].iter_rows(values_only=True)]
    elif name.endswith((".csv", ".txt")):
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        sample = text[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
        except csv.Error:
            class dialect(csv.excel):  # noqa: N801
                delimiter = ";" if sample.count(";") >= sample.count(",") else ","
        rows = [[_cell(c) for c in r] for r in csv.reader(io.StringIO(text), dialect)]
    elif name.endswith(".xls"):
        raise ImportError_("El formato .xls (Excel antiguo) no se admite: guárdalo como .xlsx o CSV.")
    else:
        raise ImportError_("Sube un fichero .csv o .xlsx.")
    rows = [r for r in rows if any(c for c in r)]
    if not rows:
        raise ImportError_("El fichero está vacío.")
    if len(rows) > MAX_ROWS + 1:
        raise ImportError_(f"Como máximo {MAX_ROWS} personas por importación.")
    return rows


def map_columns(header):
    """{campo: índice} a partir de la cabecera; None si la primera fila no parece una cabecera."""
    mapping = {}
    for i, h in enumerate(header):
        n = _norm(h)
        for field, aliases in ALIASES.items():
            if field not in mapping and (n in aliases or any(n.startswith(a + " ") for a in aliases if len(a) > 4)):
                mapping[field] = i
                break
    if "email" in mapping and ("nombre" in mapping or "completo" in mapping):
        return mapping
    return None


def _username_base(email, name):
    base = email.split("@")[0] if email else name
    base = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9._-]+", "", base.replace(" ", ".")).strip("._-")
    return (base or "socio")[:30]


def parse(filename, data):
    """Analiza el fichero y devuelve las filas con su estado: nueva | existe | error."""
    rows = read_rows(filename, data)
    mapping = map_columns(rows[0])
    has_header = mapping is not None
    if has_header:
        rows = rows[1:]
    else:
        mapping = {"nombre": 0, "apellidos": 1, "email": 2, "telefono": 3}

    def get(r, field):
        i = mapping.get(field)
        return r[i].strip() if i is not None and i < len(r) else ""

    existing_emails = {e.lower() for (e,) in User.query.with_entities(User.email).filter(User.email.isnot(None))}
    taken = {u for (u,) in User.query.with_entities(User.username)}
    seen, out = set(), []
    for n, r in enumerate(rows, start=2 if has_header else 1):
        first, last = get(r, "nombre"), " ".join(x for x in (get(r, "apellidos"), get(r, "apellido2")) if x)
        full = get(r, "completo") or " ".join(x for x in (first, last) if x)
        email = get(r, "email").lower().strip("<>")
        phone = get(r, "telefono")
        row = {"line": n, "name": full[:120], "email": email[:160], "phone": phone[:40], "status": "nueva",
               "reason": "", "username": ""}
        if not full:
            row.update(status="error", reason="Falta el nombre")
        elif not email:
            row.update(status="error", reason="Falta el email")
        elif not EMAIL_RE.match(email):
            row.update(status="error", reason="Email no válido")
        elif email in seen:
            row.update(status="error", reason="Email repetido en el fichero")
        elif email in existing_emails:
            row.update(status="existe", reason="Ya hay un usuario con este email")
        if row["status"] == "nueva":
            base = candidate = _username_base(email, full)
            k = 2
            while candidate in taken:
                candidate = f"{base}{k}"
                k += 1
            taken.add(candidate)
            row["username"] = candidate
        if email:
            seen.add(email)
        out.append(row)
    return out


# ---------------------------------------------------------------- análisis pendiente de confirmar

def _folder(instance_path):
    folder = os.path.join(instance_path, "importaciones")
    os.makedirs(folder, exist_ok=True)
    for f in os.listdir(folder):  # las vistas previas sin confirmar caducan en un día
        path = os.path.join(folder, f)
        if time.time() - os.path.getmtime(path) > 86400:
            os.remove(path)
    return folder


def save_preview(instance_path, rows):
    token = secrets.token_urlsafe(16)
    with open(os.path.join(_folder(instance_path), f"{token}.json"), "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False)
    return token


def load_preview(instance_path, token):
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,40}", token or ""):
        return None
    path = os.path.join(_folder(instance_path), f"{token}.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def drop_preview(instance_path, token):
    try:
        os.remove(os.path.join(_folder(instance_path), f"{token}.json"))
    except OSError:
        pass


def emails_taken(emails):
    """Emails que ya existen ahora mismo (por si alguien se ha dado de alta entre la vista previa y la confirmación)."""
    if not emails:
        return set()
    return {e.lower() for (e,) in User.query.with_entities(User.email)
            .filter(func.lower(User.email).in_([e.lower() for e in emails]))}
