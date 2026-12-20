"""
Configuration ASGI de GeoNearby.

Expose l'application ASGI pour un serveur type uvicorn/daphne. Le point
d'entrée ASGI permet aussi de brancher plus tard des vues asynchrones ou
des websockets (ex. progression d'import en temps réel).
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = get_asgi_application()
