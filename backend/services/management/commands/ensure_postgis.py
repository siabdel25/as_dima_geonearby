"""
Commande ``ensure_postgis`` — garantit que PostGIS est disponible.

Pourquoi cette commande ? Le script ``backend/scripts/init-db.sql`` monté dans
``/docker-entrypoint-initdb.d/`` n'est exécuté par l'image PostgreSQL que lors
de la **création** du volume de données. Il est donc inopérant dans deux cas
courants :

  * le volume ``postgres_data`` existe déjà (redémarrage, reprise de projet) ;
  * les permissions du fichier hôte empêchent sa lecture par le conteneur.

Cette commande rend le démarrage idempotent et autonome : elle vérifie la
présence de l'extension ``postgis`` et la crée si nécessaire. Elle est appelée
automatiquement par ``docker-compose.yml`` avant les migrations.

Usage :
    python manage.py ensure_postgis
"""

from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    """Active l'extension PostGIS si elle ne l'est pas déjà."""

    help = "Crée l'extension PostGIS si nécessaire (idempotent)."

    # Extensions utilisées par l'application.
    #   postgis    : types geography/geometry + ST_DWithin/ST_Distance
    #   pg_trgm    : recherche floue sur les noms (index trigramme)
    EXTENSIONS = ("postgis", "pg_trgm")

    def add_arguments(self, parser):
        parser.add_argument(
            "--check",
            action="store_true",
            help="Vérifie seulement la présence de PostGIS, sans rien modifier.",
        )

    def handle(self, *args, **options):
        check_only = options["check"]

        # `connection.vendor` vaut 'postgresql' avec le backend PostGIS.
        if connection.vendor != "postgresql":
            self.stdout.write(
                self.style.WARNING(
                    f"Backend « {connection.vendor} » détecté : PostGIS non requis."
                )
            )
            return

        with connection.cursor() as cursor:
            cursor.execute("SELECT extname FROM pg_extension;")
            installed = {row[0] for row in cursor.fetchall()}

            if "postgis" in installed:
                cursor.execute("SELECT postgis_version();")
                version = cursor.fetchone()[0]
                self.stdout.write(self.style.SUCCESS(f"PostGIS déjà installé : {version}"))
            elif check_only:
                self.stdout.write(
                    self.style.ERROR("PostGIS est absent de la base (mode --check).")
                )
                return
            else:
                self.stdout.write("PostGIS absent : installation en cours...")
                cursor.execute("CREATE EXTENSION IF NOT EXISTS postgis;")
                cursor.execute("SELECT postgis_version();")
                version = cursor.fetchone()[0]
                self.stdout.write(self.style.SUCCESS(f"PostGIS installé : {version}"))

            # Extensions secondaires (facultatives : on n'échoue pas si refusées).
            for extension in self.EXTENSIONS:
                if extension in installed:
                    continue
                if check_only:
                    continue
                try:
                    cursor.execute(f"CREATE EXTENSION IF NOT EXISTS {extension};")
                    self.stdout.write(f"  extension « {extension} » activée.")
                except Exception as exc:  # pragma: no cover - dépend des droits
                    # Nécessite souvent le rôle superutilisateur : non bloquant.
                    self.stdout.write(
                        self.style.WARNING(f"  extension « {extension} » ignorée ({exc}).")
                    )

        self.stdout.write(self.style.SUCCESS("Base de données prête."))
