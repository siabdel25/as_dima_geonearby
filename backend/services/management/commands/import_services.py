"""
Commande ``import_services`` — lance un import de services depuis la CLI.

Deux modes :
    # Fichier GeoJSON local
    python manage.py import_services --geojson ./data/poi.geojson --category pharmacie

    # Overpass API sur une emprise
    python manage.py import_services --overpass --bbox 48.80,2.25,48.90,2.45 --preset pharmacie

L'option ``--sync`` exécute l'import dans le processus courant (utile en
développement ou en CI) au lieu de le déléguer à un worker Celery.
"""

from django.core.management.base import BaseCommand, CommandError

from services.tasks import import_geojson_file, import_overpass_bbox


class Command(BaseCommand):
    """Déclenche un import de services (GeoJSON ou Overpass)."""

    help = "Importe des services depuis un fichier GeoJSON ou via l'API Overpass."

    def add_arguments(self, parser):
        source = parser.add_mutually_exclusive_group(required=True)
        source.add_argument("--geojson", metavar="CHEMIN", help="Chemin d'un fichier GeoJSON à importer.")
        source.add_argument("--overpass", action="store_true", help="Importe via l'API Overpass.")

        parser.add_argument("--category", default="", help="Slug de la catégorie cible.")
        parser.add_argument(
            "--bbox",
            help="Emprise « sud,ouest,nord,est » en degrés décimaux (mode --overpass).",
        )
        parser.add_argument("--preset", default="", help="Preset Overpass (ex. pharmacie, restaurant).")
        parser.add_argument("--amenity", default="", help="Filtre OSM brut (ex. amenity=pharmacy).")
        parser.add_argument(
            "--sync",
            action="store_true",
            help="Exécute l'import immédiatement au lieu de le déléguer à Celery.",
        )

    def handle(self, *args, **options):
        category = options["category"]

        if options["geojson"]:
            task = import_geojson_file
            kwargs = {"file_path": options["geojson"], "category_slug": category}
        else:
            if not options["bbox"]:
                raise CommandError("L'option --bbox est obligatoire avec --overpass.")
            try:
                bbox = [float(value) for value in options["bbox"].split(",")]
            except ValueError as exc:
                raise CommandError("--bbox doit contenir 4 nombres : « sud,ouest,nord,est ».") from exc
            if len(bbox) != 4:
                raise CommandError("--bbox doit contenir exactement 4 valeurs.")

            task = import_overpass_bbox
            kwargs = {
                "bbox": bbox,
                "amenity": options["amenity"],
                "category_slug": category,
                "preset": options["preset"],
            }

        if options["sync"]:
            self.stdout.write(self.style.WARNING("Exécution synchrone (sans worker Celery)..."))
            result = task(**kwargs)
            self.stdout.write(self.style.SUCCESS(f"Résultat : {result}"))
            return

        async_result = task.delay(**kwargs)
        self.stdout.write(
            self.style.SUCCESS(f"Tâche envoyée à Celery — id : {async_result.id}")
        )
        self.stdout.write(f"Suivi : GET /api/tasks/{async_result.id}/")
