"""
Commande ``seed_categories`` — initialise le référentiel des catégories.

Reprend les catégories citées dans le cahier des charges (§ 1.3, F1) avec une
icône Bootstrap Icons et une couleur de marqueur cohérentes pour le frontend.

Usage :
    python manage.py seed_categories
    python manage.py seed_categories --with-services   # ajoute des POI de démo
"""

from django.contrib.gis.geos import Point
from django.core.management.base import BaseCommand
from django.db import transaction

from services.models import Category, Service

# Référentiel de base : slug -> (nom, icône Bootstrap, couleur, ordre).
DEFAULT_CATEGORIES = [
    ("commerce", "Commerce de proximité", "basket", "#198754", 10),
    ("restaurant", "Restaurant", "cup-hot", "#fd7e14", 20),
    ("pharmacie", "Pharmacie", "capsule", "#20c997", 30),
    ("hopital", "Clinique / Hôpital", "hospital", "#dc3545", 40),
    ("garage", "Garage", "tools", "#6c757d", 50),
    ("hotel", "Hôtel", "building", "#6f42c1", 60),
    ("stade", "Stade", "trophy", "#0dcaf0", 70),
    ("police", "Police", "shield-check", "#0d6efd", 80),
    ("banque", "Banque", "cash-coin", "#ffc107", 90),
    ("ecole", "École", "mortarboard", "#d63384", 100),
    ("station-service", "Station-service", "fuel-pump", "#212529", 110),
    ("parking", "Parking", "parking", "#495057", 120),
]

# Jeu de démonstration : quelques POI autour de Paris (coordonnées réelles).
DEMO_SERVICES = [
    ("Pharmacie de la Bastille", "pharmacie", 2.3697, 48.8532, "5 Bd Richard Lenoir", "Paris", "75011"),
    ("Hôpital Saint-Antoine", "hopital", 2.3810, 48.8489, "184 Rue du Faubourg Saint-Antoine", "Paris", "75012"),
    ("Restaurant Le Petit Marché", "restaurant", 2.3627, 48.8578, "9 Rue de Béarn", "Paris", "75003"),
    ("Garage du Marais", "garage", 2.3590, 48.8600, "12 Rue de Turenne", "Paris", "75004"),
    ("Monoprix Bastille", "commerce", 2.3690, 48.8527, "17 Rue de la Roquette", "Paris", "75011"),
    ("Hôtel de Nice", "hotel", 2.3565, 48.8565, "42 Bis Rue de Rivoli", "Paris", "75004"),
    ("Stade Charlety", "stade", 2.3440, 48.8190, "99 Bd Kellermann", "Paris", "75013"),
    ("Commissariat du 11e", "police", 2.3750, 48.8580, "12 Rue Auger", "Paris", "75011"),
    ("BNP Paribas Bastille", "banque", 2.3685, 48.8535, "1 Bd Beaumarchais", "Paris", "75011"),
    ("Station Total République", "station-service", 2.3660, 48.8670, "12 Bd Voltaire", "Paris", "75011"),
]


class Command(BaseCommand):
    """Crée les catégories par défaut et, en option, des services de démonstration."""

    help = "Initialise le référentiel des catégories (et des services de démo avec --with-services)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--with-services",
            action="store_true",
            help="Crée également un jeu de services de démonstration autour de Paris.",
        )
        parser.add_argument(
            "--flush-services",
            action="store_true",
            help="Supprime les services de démonstration existants avant de recréer.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        created_categories = 0
        for slug, name, icon, color, order in DEFAULT_CATEGORIES:
            _, created = Category.objects.update_or_create(
                slug=slug,
                defaults={
                    "name": name,
                    "icon": icon,
                    "color": color,
                    "display_order": order,
                    "is_active": True,
                },
            )
            created_categories += int(created)

        self.stdout.write(
            self.style.SUCCESS(
                f"Catégories : {created_categories} créées, "
                f"{len(DEFAULT_CATEGORIES) - created_categories} mises à jour."
            )
        )

        if not options["with_services"]:
            return

        if options["flush_services"]:
            deleted, _ = Service.objects.filter(source="demo").delete()
            self.stdout.write(self.style.WARNING(f"{deleted} service(s) de démo supprimé(s)."))

        created_services = 0
        for name, slug, lon, lat, address, city, postal in DEMO_SERVICES:
            category = Category.objects.filter(slug=slug).first()
            if category is None:
                continue
            _, created = Service.objects.update_or_create(
                source="demo",
                external_id=f"demo/{slug}/{name.lower().replace(' ', '-')[:50]}",
                defaults={
                    "name": name,
                    "category": category,
                    "location": Point(lon, lat, srid=4326),
                    "address": address,
                    "city": city,
                    "postal_code": postal,
                    "is_active": True,
                },
            )
            created_services += int(created)

        self.stdout.write(self.style.SUCCESS(f"Services de démo : {created_services} créé(s)."))
