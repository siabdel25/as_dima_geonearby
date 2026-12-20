"""
Signaux de l'application ``services``.

Ils garantissent la cohérence des données géographiques quel que soit le point
d'entrée (API, admin, tâche Celery, shell).
"""

import logging

from django.contrib.gis.geos import Point
from django.db.models.signals import pre_save
from django.dispatch import receiver

from .models import Favorite, Service

logger = logging.getLogger(__name__)


def _ensure_srid(instance) -> None:
    """
    Force le SRID 4326 sur toute géométrie entrante.

    Une géométrie sans SRID provoquerait une erreur de calcul de distance
    (``ST_Distance`` entre systèmes de coordonnées différents). On la corrige
    silencieusement plutôt que de faire échouer l'enregistrement.
    """
    location = getattr(instance, "location", None)
    if location is None:
        return

    if isinstance(location, Point):
        if location.srid is None:
            location.srid = 4326
        elif location.srid != 4326:
            location.transform(4326)
            logger.debug("Géométrie reprojetée en 4326 pour %s.", instance)


@receiver(pre_save, sender=Service)
def service_pre_save(sender, instance, **kwargs) -> None:
    """Normalise la géométrie d'un service avant enregistrement."""
    _ensure_srid(instance)


@receiver(pre_save, sender=Favorite)
def favorite_pre_save(sender, instance, **kwargs) -> None:
    """Normalise la géométrie d'un favori avant enregistrement."""
    _ensure_srid(instance)
