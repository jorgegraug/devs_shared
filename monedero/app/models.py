import hashlib
from datetime import datetime
from decimal import Decimal

from flask import g, has_app_context
from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db

# Tipos de movimiento del monedero. El importe (amount) va con signo: + suma monedas, - las resta.
RECARGA = "recarga"
VENTA = "venta"
AJUSTE = "ajuste"
ANULACION = "anulacion"
ASIGNACION = "asignacion"
TRASPASO_OUT = "traspaso_enviado"
TRASPASO_IN = "traspaso_recibido"
CADUCIDAD = "caducidad"
KIND_LABELS = {
    RECARGA: "Recarga", VENTA: "Venta", AJUSTE: "Ajuste", ANULACION: "Anulación", ASIGNACION: "Paquete asignado",
    TRASPASO_OUT: "Traspaso enviado", TRASPASO_IN: "Traspaso recibido", CADUCIDAD: "Caducidad",
}

PAYMENT_METHODS = {"efectivo": "Efectivo", "tarjeta": "Tarjeta", "bizum": "Bizum", "transferencia": "Transferencia",
                   "invitacion": "Invitación (sin cobro)"}

# Tipos de contenedor (bolsa) de un monedero
POCKET_PAGO = "pago"        # lo recargado pagando: nunca caduca
POCKET_PAQUETE = "paquete"  # paquetes asignados: pueden caducar
PAID_POCKET_NAME = "Saldo"


def now():
    return datetime.now()


def session_stamp(password_hash):
    return hashlib.sha256((password_hash or "").encode()).hexdigest()[:16]


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(160))
    phone = db.Column(db.String(40))
    password_hash = db.Column(db.String(255), nullable=False)
    is_admin = db.Column(db.Boolean, default=False, nullable=False)
    can_topup = db.Column(db.Boolean, default=False, nullable=False)  # cobra dinero y recarga monederos
    can_sell = db.Column(db.Boolean, default=False, nullable=False)   # registra ventas leyendo el QR
    active = db.Column(db.Boolean, default=True, nullable=False)
    balance = db.Column(db.Integer, default=0, nullable=False)        # suma de sus contenedores vigentes
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    last_login = db.Column(db.DateTime)
    # Invitación por correo para que el usuario cree su contraseña
    invite_status = db.Column(db.String(12))       # pendiente | enviando | enviada | error
    invite_error = db.Column(db.String(255))
    invited_at = db.Column(db.DateTime)
    activated_at = db.Column(db.DateTime)          # cuando creó su contraseña (o el alta, si la puso el admin)

    pockets = db.relationship("Pocket", back_populates="user", lazy="dynamic")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def get_id(self):
        """Identificador de sesión: incluye una huella de la contraseña, así que al cambiarla se cierran
        las sesiones abiertas en otros dispositivos (por ejemplo, un móvil perdido)."""
        return f"{self.id}:{session_stamp(self.password_hash)}"

    @property
    def is_active(self):
        return self.active

    @property
    def roles(self):
        out = []
        if self.is_admin:
            out.append("Administrador")
        if self.can_topup:
            out.append("Recarga")
        if self.can_sell:
            out.append("Venta")
        return out or ["Usuario"]

    def live_pockets(self, include_empty=False):
        """Contenedores vigentes, en el orden en que se gastan (primero lo que caduca antes, lo pagado al final)."""
        q = self.pockets.filter(Pocket.expired.is_(False))
        if not include_empty:
            q = q.filter(Pocket.balance > 0)
        return sorted(q.all(), key=Pocket.spend_order)


@db.event.listens_for(User, "after_insert")
def _create_paid_pocket(mapper, connection, user):
    """Todo usuario nace con su contenedor «Saldo» (lo pagado, sin caducidad)."""
    connection.execute(Pocket.__table__.insert().values(
        user_id=user.id, kind=POCKET_PAGO, slot=POCKET_PAGO, name=PAID_POCKET_NAME, balance=user.balance or 0,
        transferable=True, expired=False, created_at=now()))


class Package(db.Model):
    """Paquete de tokens que el administrador asigna a usuarios (bonos, invitaciones, promociones...)."""
    __tablename__ = "packages"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.String(255))
    tokens = db.Column(db.Integer, nullable=False)
    expiry_mode = db.Column(db.String(10), default="none", nullable=False)  # none | days | date
    expiry_days = db.Column(db.Integer)
    expiry_date = db.Column(db.Date)
    transferable = db.Column(db.Boolean, default=False, nullable=False)
    active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=now, nullable=False)

    @property
    def expiry_label(self):
        if self.expiry_mode == "days" and self.expiry_days:
            return f"{self.expiry_days} días desde la asignación"
        if self.expiry_mode == "date" and self.expiry_date:
            return f"hasta el {self.expiry_date.strftime('%d/%m/%Y')}"
        return "sin caducidad"


class Pocket(db.Model):
    """Contenedor de tokens de un usuario. Su saldo total (User.balance) es la suma de sus contenedores vigentes."""
    __tablename__ = "pockets"
    __table_args__ = (db.UniqueConstraint("user_id", "slot", name="uq_pocket_slot"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    kind = db.Column(db.String(10), nullable=False)          # pago | paquete
    slot = db.Column(db.String(10))                          # "pago" en el de pago (uno por usuario), NULL en el resto
    name = db.Column(db.String(120), nullable=False)
    package_id = db.Column(db.Integer, db.ForeignKey("packages.id"))
    balance = db.Column(db.Integer, default=0, nullable=False)
    expires_at = db.Column(db.DateTime, index=True)          # NULL = no caduca
    transferable = db.Column(db.Boolean, default=True, nullable=False)
    expired = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=now, nullable=False)

    user = db.relationship("User", back_populates="pockets")
    package = db.relationship("Package")

    @property
    def is_paid(self):
        return self.kind == POCKET_PAGO

    def spend_order(self):
        # 1) lo que caduca, de antes a después; 2) paquetes sin caducidad; 3) lo pagado
        if self.expires_at:
            return (0, self.expires_at, self.id)
        return (1 if not self.is_paid else 2, datetime.max, self.id)


class PocketMove(db.Model):
    """Reparto de un movimiento entre contenedores (una venta puede gastar de varios)."""
    __tablename__ = "pocket_moves"

    id = db.Column(db.Integer, primary_key=True)
    transaction_id = db.Column(db.Integer, db.ForeignKey("transactions.id"), nullable=False, index=True)
    pocket_id = db.Column(db.Integer, db.ForeignKey("pockets.id"), nullable=False, index=True)
    amount = db.Column(db.Integer, nullable=False)

    pocket = db.relationship("Pocket")


class Product(db.Model):
    """Productos predefinidos para que el vendedor marque la venta con un toque."""
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    price = db.Column(db.Integer, nullable=False)  # en monedas
    active = db.Column(db.Boolean, default=True, nullable=False)
    position = db.Column(db.Integer, default=0, nullable=False)


class Transaction(db.Model):
    __tablename__ = "transactions"

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(20), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)       # dueño del monedero
    operator_id = db.Column(db.Integer, db.ForeignKey("users.id"), index=True)                   # quien lo registra
    counterpart_id = db.Column(db.Integer, db.ForeignKey("users.id"))                            # traspasos: la otra parte
    amount = db.Column(db.Integer, nullable=False)
    balance_after = db.Column(db.Integer, nullable=False)
    units = db.Column(db.Integer, default=0, nullable=False)       # unidades vendidas (ventas)
    concept = db.Column(db.String(255))
    payment_method = db.Column(db.String(20))                      # recargas: cómo se cobró
    money = db.Column(db.Numeric(10, 2))                           # recargas: euros cobrados
    qr_nonce = db.Column(db.String(40), unique=True)               # un QR solo sirve una vez
    ref_id = db.Column(db.Integer, db.ForeignKey("transactions.id"))  # anulación -> anulado; traspaso -> la otra mitad
    annulled = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=now, nullable=False, index=True)

    user = db.relationship("User", foreign_keys=[user_id])
    operator = db.relationship("User", foreign_keys=[operator_id])
    counterpart = db.relationship("User", foreign_keys=[counterpart_id])
    items = db.relationship("SaleItem", backref="transaction", cascade="all, delete-orphan")
    moves = db.relationship("PocketMove", backref="transaction", cascade="all, delete-orphan")
    ref = db.relationship("Transaction", remote_side=[id])

    @property
    def kind_label(self):
        return KIND_LABELS.get(self.kind, self.kind)

    @property
    def payment_label(self):
        return PAYMENT_METHODS.get(self.payment_method or "", self.payment_method or "")

    @property
    def can_annul(self):
        return self.kind in (VENTA, RECARGA, AJUSTE, ASIGNACION, TRASPASO_OUT, TRASPASO_IN) and not self.annulled

    @property
    def pocket_names(self):
        return ", ".join(sorted({m.pocket.name for m in self.moves if m.pocket}))


class SaleItem(db.Model):
    """Líneas de una venta (ventas unitarias por producto)."""
    __tablename__ = "sale_items"

    id = db.Column(db.Integer, primary_key=True)
    transaction_id = db.Column(db.Integer, db.ForeignKey("transactions.id"), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"))
    name = db.Column(db.String(120), nullable=False)
    unit_price = db.Column(db.Integer, nullable=False)
    quantity = db.Column(db.Integer, nullable=False)

    @property
    def total(self):
        return self.unit_price * self.quantity


class BackupLog(db.Model):
    """Historial de copias de seguridad."""
    __tablename__ = "backup_logs"

    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    trigger = db.Column(db.String(20))          # programada | manual | antes-de-restaurar | antes-de-actualizar
    filename = db.Column(db.String(255))
    size = db.Column(db.Integer)
    sha256 = db.Column(db.String(64))
    ok = db.Column(db.Boolean, default=False, nullable=False)
    error = db.Column(db.String(500))
    offsite = db.Column(db.String(255))         # resultado del envío fuera del servidor


class ReportLog(db.Model):
    """Historial de informes enviados por email."""
    __tablename__ = "report_logs"

    id = db.Column(db.Integer, primary_key=True)
    sent_at = db.Column(db.DateTime, default=now, nullable=False)
    period_start = db.Column(db.DateTime)
    period_end = db.Column(db.DateTime)
    recipients = db.Column(db.String(500))
    trigger = db.Column(db.String(20))  # programado | manual | prueba
    ok = db.Column(db.Boolean, default=False, nullable=False)
    error = db.Column(db.String(500))


class Setting(db.Model):
    __tablename__ = "settings"

    key = db.Column(db.String(60), primary_key=True)
    value = db.Column(db.String(1000))

    DEFAULTS = {
        "org_name": "Mi asociación",
        "org_short": "",           # nombre corto bajo el icono del móvil (vacío = nombre completo)
        "base_url": "",            # dirección pública, p. ej. https://monedero.miasociacion.org
        "brand_color": "#0f3d3e",
        "logo_version": "",        # huella del logo subido (vacío = sin logo)
        "icon_mode": "initials",   # initials | logo | image
        "icon_bg": "brand",        # fondo del icono con logo: brand | white
        "icon_version": "",        # huella de la imagen de icono propia
        "coin_name": "monedas",
        "coin_price": "1.00",      # euros por moneda: sugiere el importe a cobrar en las recargas
        "installed_at": "",
        "transfers_enabled": "1",  # los usuarios pueden traspasarse tokens
        # informe periódico
        "report_enabled": "0",
        "report_frequency": "semanal",  # diaria | semanal | mensual
        "report_weekday": "0",          # 0 = lunes
        "report_monthday": "1",
        "report_hour": "8",
        "report_recipients": "",
        "report_last_slot": "",
        "tasks_last_run": "",
        "cron_token": "",
        "install_id": "",           # identificador de la instalación (paquete de la app Android)
        # copias de seguridad automáticas
        "backup_enabled": "1",
        "backup_frequency": "diaria",   # 6h | 12h | diaria | semanal
        "backup_hour": "3",
        "backup_weekday": "0",
        "backup_keep_days": "14",       # todas las de los últimos N días, + 1 por semana (8) y 1 por mes (12)
        "backup_last_slot": "",
        "backup_offsite_email": "",     # enviar copia cifrada a esta dirección
        "backup_password": "",          # contraseña para cifrar las copias que salen del servidor
        "backup_alert": "1",            # avisar por correo si una copia falla
        # correo saliente
        "smtp_host": "",
        "smtp_port": "587",
        "smtp_security": "starttls",    # starttls | ssl | none
        "smtp_user": "",
        "smtp_password": "",
        "smtp_from": "",
        "schema_version": "1",
    }

    @classmethod
    def all(cls):
        """Todos los ajustes (con sus valores por defecto), leídos una vez por petición."""
        cache = g.get("_settings") if has_app_context() else None
        if cache is None:
            cache = dict(cls.DEFAULTS)
            cache.update({row.key: row.value for row in cls.query.all() if row.value is not None})
            if has_app_context():
                g._settings = cache
        return cache

    @classmethod
    def get(cls, key):
        return cls.all().get(key)

    @classmethod
    def flag(cls, key):
        return cls.get(key) == "1"

    @classmethod
    def set(cls, key, value):
        row = db.session.get(cls, key) or cls(key=key)
        row.value = value
        db.session.add(row)
        if has_app_context():
            g.pop("_settings", None)

    @classmethod
    def coin_price(cls):
        try:
            return Decimal(cls.get("coin_price"))
        except Exception:
            return Decimal("1.00")
