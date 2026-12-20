"""Utilitaires en ligne de commande de GeoNearby."""

import os
import sys


def main() -> None:
    """Lance une commande d'administration Django."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:  # pragma: no cover - erreur d'environnement
        raise ImportError(
            "Django est introuvable. Avez-vous activé l'environnement virtuel "
            "et installé les dépendances (pip install -r requirements.txt) ?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
