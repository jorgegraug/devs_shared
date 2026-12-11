"""Tareas programadas para cron: caducidades y envío del informe si toca.

Uso (cada hora, por ejemplo):  python scripts/tareas.py
En cPanel → Trabajos de cron:  cd ~/monedero && ~/virtualenv/monedero/3.11/bin/python scripts/tareas.py
(la ruta del python la muestra «Setup Python App» al crear la aplicación)
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import create_app  # noqa: E402
from app.reports import run_tasks  # noqa: E402

if __name__ == "__main__":
    app = create_app()
    with app.app_context():
        print(run_tasks())
