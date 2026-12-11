"""Actualiza bases de datos de versiones anteriores al arrancar (sin herramientas externas).

- Crea las tablas nuevas (db.create_all) y añade las columnas que falten en las existentes.
- Versión 2: los saldos de antes de existir los contenedores pasan al contenedor «Saldo» de cada usuario.
- Versión 3: invitaciones por correo, copias de seguridad y app Android (identificador de instalación).

Antes de actualizar una base de datos con datos se hace una copia de seguridad automática.
"""

import secrets

from sqlalchemy import inspect, text

from .extensions import db

SCHEMA_VERSION = 3


def _add_missing_columns():
    engine = db.engine
    insp = inspect(engine)
    for table in db.metadata.sorted_tables:
        if not insp.has_table(table.name):
            continue
        existing = {c["name"] for c in insp.get_columns(table.name)}
        for col in table.columns:
            if col.name in existing:
                continue
            ddl = f"ALTER TABLE {table.name} ADD COLUMN {col.name} {col.type.compile(dialect=engine.dialect)}"
            if not col.nullable:
                default = "0" if col.type.python_type in (int, bool) else "''"
                ddl += f" NOT NULL DEFAULT {default}"
            with engine.begin() as conn:
                conn.execute(text(ddl))
    if engine.dialect.name == "mysql":  # ajustes con valores largos (destinatarios, contraseñas)
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE settings MODIFY value VARCHAR(1000)"))


def migrate(app):
    from .models import POCKET_PAGO, Pocket, Setting, User
    from .wallet import paid_pocket

    db.create_all()
    current = int(Setting.get("schema_version") or 1)
    if current >= SCHEMA_VERSION:
        return
    has_data = db.session.execute(text("SELECT COUNT(*) FROM users")).scalar()
    if has_data:
        from .backups import safety_copy
        safety_copy(app, f"antes-de-actualizar-v{current}-a-v{SCHEMA_VERSION}")
    _add_missing_columns()
    if current < 2:
        for user in User.query.all():
            if not Pocket.query.filter_by(user_id=user.id, slot=POCKET_PAGO).first():
                pocket = paid_pocket(user.id)
                pocket.balance = user.balance
        if not Setting.get("cron_token"):
            Setting.set("cron_token", secrets.token_urlsafe(24))
    if current < 3:
        if not Setting.get("install_id"):
            Setting.set("install_id", secrets.token_hex(8))
        # quien ya existía tenía contraseña: cuenta como activado
        db.session.execute(text("UPDATE users SET activated_at = COALESCE(last_login, created_at) "
                                "WHERE activated_at IS NULL"))
    Setting.set("schema_version", str(SCHEMA_VERSION))
    db.session.commit()
    app.logger.info("Base de datos actualizada a la versión %s", SCHEMA_VERSION)
