"""Arranque para hostings con cPanel «Setup Python App» (Passenger): Raiola, etc.

En cPanel: Application startup file = passenger_wsgi.py · Application entry point = application
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from app import create_app  # noqa: E402

application = create_app()
