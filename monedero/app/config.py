import os
import secrets
from datetime import timedelta

from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _secret_key():
    """SECRET_KEY del entorno o, si no hay, una generada y guardada en instance/ (firma sesiones y QR)."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    os.makedirs(INSTANCE_DIR, exist_ok=True)
    path = os.path.join(INSTANCE_DIR, "secret_key")
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(secrets.token_hex(32))
    with open(path, encoding="utf-8") as fh:
        return fh.read().strip()


class Config:
    SECRET_KEY = _secret_key()
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL") or "sqlite:///" + os.path.join(INSTANCE_DIR, "monedero.db")
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    # Sesión larga: en el móvil la app instalada debe seguir abierta sin pedir contraseña cada vez.
    REMEMBER_COOKIE_DURATION = timedelta(days=60)
    PERMANENT_SESSION_LIFETIME = timedelta(days=60)
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("COOKIE_SECURE") == "1"
    REMEMBER_COOKIE_SECURE = os.environ.get("COOKIE_SECURE") == "1"
    WTF_CSRF_TIME_LIMIT = None
    MAX_CONTENT_LENGTH = 64 * 1024 * 1024  # subida de logo, listados y copias de seguridad
    # Carpeta de las copias de seguridad (por defecto, «copias» junto a la carpeta instance/)
    BACKUP_DIR = os.environ.get("BACKUP_DIR")

    # Validez del QR de pago (segundos). La app lo renueva antes de que caduque.
    QR_TTL = int(os.environ.get("QR_TTL", 120))
    # Número de proxies inversos delante (Caddy/nginx/túnel que pone el HTTPS). 0 = acceso directo.
    PROXY_COUNT = int(os.environ.get("PROXY_COUNT", 0))
