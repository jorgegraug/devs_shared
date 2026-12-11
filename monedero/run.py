"""Punto de entrada.

Desarrollo:   python run.py            (http://localhost:8765)
Producción:   waitress-serve --listen=0.0.0.0:8765 --call app:create_app
"""

import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 8765)),
            debug=os.environ.get("FLASK_DEBUG") == "1")
