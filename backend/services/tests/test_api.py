"""
Tests de l'API géospatiale GeoNearby.

Exécution :
    pytest                        # depuis backend/ (nécessite PostGIS)
    python manage.py test         # alternative intégrée

Ces tests vérifient les points critiques du cahier des charges :
  * tri par distance et filtrage par rayon (``dwithin`` + ``Distance``) ;
  * isolation stricte des favoris par utilisateur ;
  * idempotence de l'import GeoJSON.
"""

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from services.models import Category, Favorite, Service
from services.tasks import _upsert_features, import_geojson_file

User = get_user_model()

# Point de référence : centre de Paris.
PARIS = Point(2.3522, 48.8566, srid=4326)


class GeoTestCase(TestCase):
    """Socle commun : crée un référentiel minimal de catégories et services."""

    @classmethod
    def setUpTestData(cls):
        cls.pharmacie = Category.objects.create(name="Pharmacie", slug="pharmacie", icon="capsule")
        cls.restaurant = Category.objects.create(name="Restaurant", slug="restaurant", icon="cup-hot")

        # Services placés à des distances connues du centre de Paris.
        cls.proche = Service.objects.create(
            name="Pharmacie proche",
            category=cls.pharmacie,
            location=Point(2.3530, 48.8570, srid=4326),  # ~70 m
            city="Paris",
        )
        cls.moyen = Service.objects.create(
            name="Restaurant moyen",
            category=cls.restaurant,
            location=Point(2.3600, 48.8600, srid=4326),  # ~700 m
            city="Paris",
        )
        cls.loin = Service.objects.create(
            name="Pharmacie lointaine",
            category=cls.pharmacie,
            location=Point(2.5000, 48.9500, srid=4326),  # ~13 km
            city="Loin",
        )

        cls.user = User.objects.create_user(username="alice", password="motdepasse123")
        cls.other_user = User.objects.create_user(username="bob", password="motdepasse123")
        cls.token = Token.objects.create(user=cls.user)


class ProximityAPITests(GeoTestCase):
    """Vérifie le comportement de ``GET /api/services/?lat&lon&radius``."""

    def setUp(self):
        self.client = APIClient()

    def test_services_sorted_by_distance(self):
        """Les services doivent être renvoyés du plus proche au plus lointain."""
        response = self.client.get(
            "/api/services/", {"lat": 48.8566, "lon": 2.3522, "radius": 20000}
        )
        self.assertEqual(response.status_code, 200)

        payload = response.json()
        self.assertIn("results", payload)
        results = payload["results"]
        self.assertEqual(len(results), 3)

        distances = [item["distance"] for item in results]
        self.assertEqual(distances, sorted(distances), "Les services ne sont pas triés par distance.")
        self.assertEqual(results[0]["name"], "Pharmacie proche")

    def test_radius_filters_out_distant_services(self):
        """Un rayon de 1 km doit exclure le service situé à ~13 km."""
        response = self.client.get(
            "/api/services/", {"lat": 48.8566, "lon": 2.3522, "radius": 1000}
        )
        payload = response.json()
        names = [item["name"] for item in payload["results"]]

        self.assertIn("Pharmacie proche", names)
        self.assertNotIn("Pharmacie lointaine", names)

    def test_distance_is_in_meters(self):
        """``distance`` doit être exprimée en mètres (champ geography)."""
        response = self.client.get(
            "/api/services/", {"lat": 48.8566, "lon": 2.3522, "radius": 1000}
        )
        # Le service le plus proche est à quelques dizaines de mètres.
        distance = response.json()["results"][0]["distance"]
        self.assertGreater(distance, 0)
        self.assertLess(distance, 200)

    def test_category_filter(self):
        """Le filtre ``category`` doit restreindre à la catégorie demandée."""
        response = self.client.get(
            "/api/services/",
            {"lat": 48.8566, "lon": 2.3522, "radius": 20000, "category": "pharmacie"},
        )
        results = response.json()["results"]
        self.assertEqual(len(results), 2)
        for item in results:
            self.assertEqual(item["category"]["slug"], "pharmacie")

    def test_multiple_categories_filter(self):
        """Le filtre accepte plusieurs slugs séparés par des virgules."""
        response = self.client.get(
            "/api/services/",
            {"lat": 48.8566, "lon": 2.3522, "radius": 20000, "category": "pharmacie,restaurant"},
        )
        self.assertEqual(len(response.json()["results"]), 3)

    def test_radius_above_maximum_is_rejected(self):
        """Un rayon supérieur au plafond configuré doit être refusé (400)."""
        response = self.client.get(
            "/api/services/", {"lat": 48.8566, "lon": 2.3522, "radius": 999999}
        )
        self.assertEqual(response.status_code, 400)

    def test_missing_coordinates_returns_list_mode(self):
        """Sans lat/lon, l'API retombe sur une liste paginée classique."""
        response = self.client.get("/api/services/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 3)

    def test_inactive_service_is_excluded(self):
        """Un service désactivé ne doit jamais apparaître dans les résultats."""
        self.loin.is_active = False
        self.loin.save(update_fields=["is_active"])

        response = self.client.get(
            "/api/services/", {"lat": 48.8566, "lon": 2.3522, "radius": 20000}
        )
        names = [item["name"] for item in response.json()["results"]]
        self.assertNotIn("Pharmacie lointaine", names)


class FavoriteAPITests(GeoTestCase):
    """Vérifie le CRUD des favoris et l'isolation par utilisateur."""

    def setUp(self):
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")

    def test_authentication_is_required(self):
        """Un client anonyme doit recevoir 401."""
        anonymous = APIClient()
        response = anonymous.get("/api/favorites/")
        self.assertEqual(response.status_code, 401)

    def test_create_favorite_assigns_request_user(self):
        """Le propriétaire est forcé à ``request.user`` (anti-usurpation)."""
        response = self.client.post(
            "/api/favorites/",
            {"label": "Ma voiture", "latitude": 48.8566, "longitude": 2.3522},
            format="json",
        )
        self.assertEqual(response.status_code, 201)

        favorite = Favorite.objects.get(label="Ma voiture")
        self.assertEqual(favorite.user, self.user)
        self.assertAlmostEqual(favorite.location.y, 48.8566, places=4)
        self.assertAlmostEqual(favorite.location.x, 2.3522, places=4)

    def test_favorites_are_isolated_per_user(self):
        """Un utilisateur ne voit jamais les favoris d'un autre."""
        Favorite.objects.create(user=self.other_user, label="Voiture de Bob", location=PARIS)
        Favorite.objects.create(user=self.user, label="Voiture d'Alice", location=PARIS)

        response = self.client.get("/api/favorites/")
        labels = [item["label"] for item in response.json()["results"]]

        self.assertEqual(labels, ["Voiture d'Alice"])

    def test_cannot_access_other_user_favorite(self):
        """L'accès direct à un favori tiers doit renvoyer 404."""
        other = Favorite.objects.create(user=self.other_user, label="Privé", location=PARIS)
        response = self.client.get(f"/api/favorites/{other.id}/")
        self.assertEqual(response.status_code, 404)

    def test_update_and_delete_favorite(self):
        """L'utilisateur peut modifier puis supprimer son propre favori."""
        favorite = Favorite.objects.create(user=self.user, label="Initial", location=PARIS)

        patch = self.client.patch(
            f"/api/favorites/{favorite.id}/", {"label": "Modifié"}, format="json"
        )
        self.assertEqual(patch.status_code, 200)
        favorite.refresh_from_db()
        self.assertEqual(favorite.label, "Modifié")

        delete = self.client.delete(f"/api/favorites/{favorite.id}/")
        self.assertEqual(delete.status_code, 204)
        self.assertFalse(Favorite.objects.filter(id=favorite.id).exists())

    def test_geojson_location_is_accepted(self):
        """Un point GeoJSON envoyé par Leaflet doit être accepté."""
        response = self.client.post(
            "/api/favorites/",
            {
                "label": "Point Leaflet",
                "coordinate_source": {"type": "Point", "coordinates": [2.3522, 48.8566]},
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)

    def test_invalid_latitude_is_rejected(self):
        """Une latitude hors bornes doit être refusée."""
        response = self.client.post(
            "/api/favorites/",
            {"label": "Invalide", "latitude": 120, "longitude": 2.35},
            format="json",
        )
        self.assertEqual(response.status_code, 400)


class AuthenticationTests(GeoTestCase):
    """Vérifie l'émission et l'invalidation des tokens."""

    def setUp(self):
        self.client = APIClient()

    def test_login_returns_token(self):
        response = self.client.post(
            "/api/auth/login/", {"username": "alice", "password": "motdepasse123"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("token", response.json())

    def test_login_with_bad_password_fails(self):
        response = self.client.post(
            "/api/auth/login/", {"username": "alice", "password": "faux"}, format="json"
        )
        self.assertEqual(response.status_code, 401)

    def test_logout_invalidates_token(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")
        response = self.client.post("/api/auth/logout/")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Token.objects.filter(user=self.user).exists())


class CategoryAPITests(GeoTestCase):
    """Vérifie le référentiel des catégories."""

    def setUp(self):
        self.client = APIClient()

    def test_categories_include_service_count(self):
        response = self.client.get("/api/categories/")
        self.assertEqual(response.status_code, 200)

        by_slug = {item["slug"]: item for item in response.json()}
        self.assertEqual(by_slug["pharmacie"]["service_count"], 2)
        self.assertEqual(by_slug["restaurant"]["service_count"], 1)

    def test_inactive_category_is_hidden(self):
        self.pharmacie.is_active = False
        self.pharmacie.save(update_fields=["is_active"])

        slugs = [item["slug"] for item in self.client.get("/api/categories/").json()]
        self.assertNotIn("pharmacie", slugs)


class ImportTaskTests(GeoTestCase):
    """Vérifie l'import GeoJSON et son idempotence."""

    def _write_geojson(self, features) -> str:
        payload = {"type": "FeatureCollection", "features": features}
        handle = tempfile.NamedTemporaryFile(mode="w", suffix=".geojson", delete=False, encoding="utf-8")
        json.dump(payload, handle)
        handle.close()
        return handle.name

    def test_import_creates_services(self):
        """Un import GeoJSON doit créer les services attendus."""
        path = self._write_geojson(
            [
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [2.36, 48.86]},
                    "properties": {"name": "Nouvelle pharmacie", "amenity": "pharmacy", "@id": "node/1"},
                }
            ]
        )
        report = import_geojson_file.run(path, category_slug="pharmacie")

        self.assertEqual(report["created"], 1)
        self.assertTrue(Service.objects.filter(name="Nouvelle pharmacie").exists())
        Path(path).unlink()

    def test_import_is_idempotent(self):
        """Relancer le même import ne doit pas créer de doublon."""
        features = [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [2.37, 48.87]},
                "properties": {"name": "POI unique", "@id": "node/42"},
            }
        ]
        path = self._write_geojson(features)

        first = import_geojson_file.run(path, category_slug="pharmacie")
        second = import_geojson_file.run(path, category_slug="pharmacie")

        self.assertEqual(first["created"], 1)
        self.assertEqual(second["created"], 0)
        self.assertEqual(second["updated"], 1)
        self.assertEqual(Service.objects.filter(name="POI unique").count(), 1)
        Path(path).unlink()

    def test_polygon_geometry_uses_centroid(self):
        """Une entité polygonale doit être importée via son centroïde."""
        report = _upsert_features(
            [
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [[2.35, 48.85], [2.36, 48.85], [2.36, 48.86], [2.35, 48.86], [2.35, 48.85]]
                        ],
                    },
                    "properties": {"name": "Hôpital polygonal", "@id": "way/7"},
                }
            ],
            source="geojson",
            category_slug="pharmacie",
        )
        self.assertEqual(report["created"], 1)
        service = Service.objects.get(name="Hôpital polygonal")
        self.assertAlmostEqual(service.location.y, 48.855, places=2)

    def test_invalid_geometry_is_skipped(self):
        """Une entité sans géométrie valide doit être ignorée, sans erreur fatale."""
        report = _upsert_features(
            [{"type": "Feature", "geometry": None, "properties": {"name": "Sans géométrie"}}],
            source="geojson",
        )
        self.assertEqual(report["skipped"], 1)
        self.assertEqual(report["created"], 0)


class GeocodeAPITests(GeoTestCase):
    """
    Vérifie l'endpoint de géocodage ``GET /api/geocode/``.

    Nominatim est systématiquement simulé : les tests ne doivent jamais
    dépendre du réseau ni solliciter l'instance publique.
    """

    def setUp(self):
        self.client = APIClient()
        # Le cache est vidé pour que chaque test reparte d'un état propre.
        from django.core.cache import cache

        cache.clear()

    @patch("services.tasks.requests.get")
    def test_geocode_returns_coordinates(self, mock_get):
        """Une adresse connue doit renvoyer latitude et longitude."""
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = [
            {"lat": "48.8566", "lon": "2.3522", "display_name": "Paris, France"}
        ]

        response = self.client.get("/api/geocode/", {"q": "Paris"})
        self.assertEqual(response.status_code, 200)

        payload = response.json()
        self.assertTrue(payload["found"])
        self.assertAlmostEqual(payload["latitude"], 48.8566, places=4)
        self.assertAlmostEqual(payload["longitude"], 2.3522, places=4)
        # Attribution OSM obligatoire dans la réponse.
        self.assertIn("OpenStreetMap", payload["attribution"])

    def test_geocode_rejects_short_query(self):
        """Une requête trop courte doit être refusée sans appel réseau."""
        response = self.client.get("/api/geocode/", {"q": "Pa"})
        self.assertEqual(response.status_code, 400)

    @patch("services.tasks.requests.get")
    def test_geocode_returns_404_when_not_found(self, mock_get):
        """Une adresse inconnue doit renvoyer 404."""
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = []

        response = self.client.get("/api/geocode/", {"q": "zzzz-adresse-inexistante"})
        self.assertEqual(response.status_code, 404)

    @patch("services.tasks.requests.get")
    def test_geocode_result_is_cached(self, mock_get):
        """Un second appel identique doit être servi par le cache (pas de réseau)."""
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = [{"lat": "48.85", "lon": "2.35", "display_name": "Paris"}]

        self.client.get("/api/geocode/", {"q": "Paris"})
        self.client.get("/api/geocode/", {"q": "Paris"})

        # Nominatim ne doit avoir été contacté qu'une seule fois.
        self.assertEqual(mock_get.call_count, 1)

    @patch("services.tasks.requests.get")
    def test_geocode_handles_provider_rejection(self, mock_get):
        """
        Un refus de Nominatim (403/429) doit produire un 503 exploitable,
        jamais une erreur 500.
        """
        import requests

        error_response = requests.Response()
        error_response.status_code = 403
        mock_get.return_value.raise_for_status.side_effect = requests.HTTPError(
            "403 Client Error", response=error_response
        )

        response = self.client.get("/api/geocode/", {"q": "Adresse quelconque"})
        self.assertEqual(response.status_code, 503)

        payload = response.json()
        self.assertEqual(payload["code"], "service_unavailable")

    @patch("services.tasks.requests.get")
    def test_geocode_handles_network_failure(self, mock_get):
        """Une panne réseau doit produire un 503 et non une exception non gérée."""
        import requests

        mock_get.side_effect = requests.ConnectionError("réseau injoignable")

        response = self.client.get("/api/geocode/", {"q": "Adresse quelconque"})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "network_error")
