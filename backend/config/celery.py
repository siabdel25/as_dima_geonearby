"""
Instance Celery de GeoNearby.

Démarrage du worker :
    celery -A config worker -l info

Démarrage du planificateur (tâches périodiques, ex. rafraîchissement Overpass) :
    celery -A config beat -l info
"""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

# Le nom sert de namespace pour les clés de résultat dans Redis.
app = Celery("geonearby")

# Toute la configuration Celery vit dans settings.py sous le préfixe CELERY_.
app.config_from_object("django.conf:settings", namespace="CELERY")

# Découvre automatiquement les tâches dans les modules `tasks.py` des apps.
app.autodiscover_tasks()


@app.task(bind=True, ignore_result=True)
def debug_task(self):
    """Tâche de diagnostic : journalise les informations de la requête."""
    print(f"Request: {self.request!r}")
