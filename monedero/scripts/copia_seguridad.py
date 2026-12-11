"""Copia de seguridad del Monedero desde la línea de comandos (o desde un cron).

Uso:  python scripts/copia_seguridad.py            (copia + rotación + envío externo si está configurado)
      python scripts/copia_seguridad.py --sin-envio  (sin enviar la copia cifrada por correo)

Hace exactamente lo mismo que el botón «Hacer copia ahora» de Administración → Copias de seguridad: instantánea
segura de la base de datos (aunque la web esté funcionando), verificación, rotación y registro en el historial.
Normalmente no hace falta: las copias automáticas se programan desde el panel.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import create_app  # noqa: E402
from app.backups import backup_dir, create_backup  # noqa: E402


def main():
    app = create_app()
    app.config["DISABLE_AUTO_TASKS"] = True
    with app.app_context():
        log = create_backup(app, trigger="manual", offsite="--sin-envio" not in sys.argv)
        if not log.ok:
            print(f"ERROR: {log.error}")
            sys.exit(1)
        print(f"Copia creada y verificada: {os.path.join(backup_dir(app), log.filename)} ({log.size // 1024} KB)")
        if log.offsite:
            print(f"Copia externa: {log.offsite}")


if __name__ == "__main__":
    main()
