"""Crea dist/monedero-<versión>.zip, listo para subir al hosting de cualquier asociación.

Uso:  .venv\\Scripts\\python scripts\\empaquetar.py

El paquete NO incluye datos (instance/), entorno virtual ni tests: al abrirlo en el servidor arranca el asistente
de instalación, que pide el nombre de la asociación, el dominio y el administrador.
"""

import os
import re
import sys
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
INCLUDE = ["app", "scripts/tareas.py", "scripts/copia_seguridad.py", "INSTALACION.md", "MANUAL.md",
           "COPIA-Y-RESTAURACION.md", "passenger_wsgi.py", "run.py", "requirements.txt", "README.md", "iniciar.bat",
           "Dockerfile", "docker-compose.yml"]
SKIP_DIRS = {"__pycache__", ".pytest_cache"}


def version():
    with open(os.path.join(ROOT, "app", "__init__.py"), encoding="utf-8") as fh:
        return re.search(r'APP_VERSION = "([^"]+)"', fh.read()).group(1)


def main():
    out_dir = os.path.join(ROOT, "dist")
    os.makedirs(out_dir, exist_ok=True)
    target = os.path.join(out_dir, f"monedero-{version()}.zip")
    count = 0
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for item in INCLUDE:
            path = os.path.join(ROOT, item)
            if os.path.isfile(path):
                zf.write(path, f"monedero/{item}")
                count += 1
                continue
            for folder, dirs, files in os.walk(path):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                for name in files:
                    if name.endswith((".pyc", ".pyo")):
                        continue
                    full = os.path.join(folder, name)
                    zf.write(full, "monedero/" + os.path.relpath(full, ROOT).replace(os.sep, "/"))
                    count += 1
    print(f"{target}  ({count} ficheros, {os.path.getsize(target) // 1024} KB)")


if __name__ == "__main__":
    sys.exit(main())
