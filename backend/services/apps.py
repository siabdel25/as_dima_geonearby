"""Configuration de l'application ``services``."""

from django.apps import AppConfig


class ServicesConfig(AppConfig):
    """Application métier de GeoNearby (services, catégories, favoris)."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "services"
    verbose_name = "Services de proximité"

    def ready(self) -> None:
        """Branche les signaux de l'application au démarrage."""
        # Import volontairement tardif : évite les imports circulaires au chargement.
        from . import signals  # noqa: F401
