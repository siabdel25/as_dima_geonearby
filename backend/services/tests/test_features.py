"""
Tests des évolutions : proximité enrichie, étiquettes, parking et historique.

Couvre :
  * liens Google Maps / Waze et durée de marche dans les réponses ;
  * recherche texte, tri, ``facets`` et ``nearest`` ;
  * étiquettes personnelles (création à la volée, filtre, isolation) ;
  * « Je me gare ici » : un seul parking actif, ancien parking archivé ;
  * archivage / restauration et historique.
"""

from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from services.models import Favorite, Tag
from services.tests.test_api import GeoTestCase

User = get_user_model()

PARIS = {"lat": 48.8566, "lon": 2.3522}


class ProximityEvolutionTests(GeoTestCase):
    """``GET /api/services/`` et actions dérivées."""

    def setUp(self):
        self.client = APIClient()

    def _near(self, **extra):
        return self.client.get("/api/services/", {**PARIS, "radius": 20000, **extra})

    def test_links_and_walking_minutes(self):
        """Chaque service expose ses liens de carte et une durée de marche."""
        first = self._near().json()["results"][0]
        self.assertEqual(first["name"], "Pharmacie proche")
        self.assertIn("https://www.google.com/maps/search/?api=1&query=48.857000,2.353000", first["links"]["google_maps"])
        self.assertIn("destination=48.857000,2.353000", first["links"]["google_directions"])
        self.assertIn("travelmode=driving", first["links"]["google_directions_driving"])
        self.assertTrue(first["links"]["waze"].startswith("https://waze.com/ul?"))
        self.assertGreaterEqual(first["walking_minutes"], 1)

    def test_walking_minutes_scales_with_distance(self):
        """~700 m à 80 m/min : une dizaine de minutes."""
        by_name = {s["name"]: s for s in self._near().json()["results"]}
        self.assertLessEqual(by_name["Pharmacie proche"]["walking_minutes"], 2)
        self.assertTrue(7 <= by_name["Restaurant moyen"]["walking_minutes"] <= 11)

    def test_text_search_runs_inside_radius(self):
        """``q`` filtre sur le nom parmi les services du rayon."""
        names = [s["name"] for s in self._near(q="lointaine").json()["results"]]
        self.assertEqual(names, ["Pharmacie lointaine"])

    def test_ordering_by_name(self):
        names = [s["name"] for s in self._near(ordering="name").json()["results"]]
        self.assertEqual(names, sorted(names))

    def test_facets_count_by_category_within_radius(self):
        """Les compteurs portent sur le rayon, pas sur toute la table."""
        small = self.client.get("/api/services/facets/", {**PARIS, "radius": 2000}).json()
        counts = {row["slug"]: row["count"] for row in small["results"]}
        self.assertEqual(counts, {"pharmacie": 1, "restaurant": 1})
        self.assertEqual(small["total"], 2)

        large = self.client.get("/api/services/facets/", {**PARIS, "radius": 20000}).json()
        counts = {row["slug"]: row["count"] for row in large["results"]}
        self.assertEqual(counts["pharmacie"], 2)

    def test_nearest_per_category(self):
        """Un seul service par catégorie par défaut, du plus proche au plus loin."""
        data = self.client.get("/api/services/nearest/", {**PARIS, "radius": 20000}).json()
        self.assertEqual([s["name"] for s in data], ["Pharmacie proche", "Restaurant moyen"])

        data = self.client.get(
            "/api/services/nearest/", {**PARIS, "radius": 20000, "per_category": 2}
        ).json()
        self.assertEqual(len(data), 3)
        self.assertEqual(data[0]["name"], "Pharmacie proche")

    def test_nearest_can_be_limited_to_a_category(self):
        data = self.client.get(
            "/api/services/nearest/", {**PARIS, "radius": 20000, "category": "restaurant"}
        ).json()
        self.assertEqual([s["name"] for s in data], ["Restaurant moyen"])

    def test_detail_with_point_returns_distance(self):
        """Le détail accepte lat/lon (auparavant : erreur sur queryset tranché)."""
        response = self.client.get(f"/api/services/{self.moyen.pk}/", PARIS)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(500 < response.json()["distance"] < 900)

    def test_invalid_coordinates_are_rejected(self):
        response = self.client.get("/api/services/facets/", {"lat": "abc", "lon": 2})
        self.assertEqual(response.status_code, 400)


class FavoriteFeatureTests(GeoTestCase):
    """Étiquettes, parking et historique des favoris."""

    def setUp(self):
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")

    def _create(self, **extra):
        payload = {"label": "Café", "latitude": 48.857, "longitude": 2.353, **extra}
        return self.client.post("/api/favorites/", payload, format="json")

    # --- Étiquettes ---------------------------------------------------------
    def test_tags_are_created_on_the_fly_and_reused(self):
        first = self._create(tag_names=["Boulot", "week-end"])
        self.assertEqual(first.status_code, 201, first.content)
        self.assertEqual({t["slug"] for t in first.json()["tags"]}, {"boulot", "week-end"})

        self._create(label="Bureau", tag_names=["boulot"])
        self.assertEqual(Tag.objects.filter(user=self.user, slug="boulot").count(), 1)

    def test_tag_names_are_deduplicated_and_validated(self):
        response = self._create(tag_names=["Boulot", " boulot ", "BOULOT"])
        self.assertEqual(len(response.json()["tags"]), 1)

        bad = self._create(tag_names=["!!!"])
        self.assertEqual(bad.status_code, 400)

    def test_patch_replaces_tags(self):
        favorite_id = self._create(tag_names=["a", "b"]).json()["id"]
        response = self.client.patch(
            f"/api/favorites/{favorite_id}/", {"tag_names": ["c"]}, format="json"
        )
        self.assertEqual([t["slug"] for t in response.json()["tags"]], ["c"])

    def test_filter_by_tag_kind_and_text(self):
        self._create(label="Resto", tag_names=["famille"])
        self._create(label="Salle de sport", kind="other", tag_names=["sport"])

        by_tag = self.client.get("/api/favorites/", {"tag": "famille"}).json()["results"]
        self.assertEqual([f["label"] for f in by_tag], ["Resto"])

        by_kind = self.client.get("/api/favorites/", {"kind": "other"}).json()["results"]
        self.assertEqual([f["label"] for f in by_kind], ["Salle de sport"])

        by_text = self.client.get("/api/favorites/", {"q": "sport"}).json()["results"]
        self.assertEqual(len(by_text), 1)

    def test_favorite_exposes_map_links(self):
        links = self._create().json()["links"]
        self.assertIn("google.com/maps/search", links["google_maps"])
        self.assertTrue(links["geo"].startswith("geo:48.857000,2.353000"))

    def test_tag_api_is_isolated_and_counts_favorites(self):
        self._create(tag_names=["boulot"])
        mine = self.client.get("/api/tags/").json()
        self.assertEqual([(t["slug"], t["favorite_count"]) for t in mine], [("boulot", 1)])

        other = APIClient()
        other.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.create(user=self.other_user).key}")
        self.assertEqual(other.get("/api/tags/").json(), [])
        tag_id = mine[0]["id"]
        self.assertEqual(other.delete(f"/api/tags/{tag_id}/").status_code, 404)

    def test_duplicate_tag_name_is_refused(self):
        self.client.post("/api/tags/", {"name": "Boulot"}, format="json")
        again = self.client.post("/api/tags/", {"name": "boulot"}, format="json")
        self.assertEqual(again.status_code, 400)

    # --- Parking & historique ----------------------------------------------
    def test_park_uses_default_label(self):
        response = self.client.post(
            "/api/favorites/park/", {"latitude": 48.85, "longitude": 2.35}, format="json"
        )
        self.assertEqual(response.status_code, 201, response.content)
        body = response.json()
        self.assertEqual(body["kind"], "parking")
        self.assertEqual(body["label"], "Ma voiture")

    def test_new_parking_archives_the_previous_one(self):
        first = self.client.post(
            "/api/favorites/park/", {"latitude": 48.85, "longitude": 2.35, "notes": "niveau -2"}, format="json"
        ).json()
        second = self.client.post(
            "/api/favorites/park/", {"latitude": 48.86, "longitude": 2.36}, format="json"
        ).json()

        current = self.client.get("/api/favorites/parking/").json()
        self.assertEqual(current["id"], second["id"])

        history = self.client.get("/api/favorites/history/", {"kind": "parking"}).json()["results"]
        self.assertEqual([h["id"] for h in history], [first["id"]])
        self.assertIsNotNone(history[0]["archived_at"])
        self.assertFalse(history[0]["is_active"])

        # Une seule ligne « parking actif » en base (contrainte d'unicité partielle).
        self.assertEqual(
            Favorite.objects.filter(user=self.user, kind="parking", archived_at__isnull=True).count(), 1
        )

    def test_parking_is_204_when_none(self):
        response = self.client.get("/api/favorites/parking/")
        self.assertEqual(response.status_code, 204)

    def test_current_parking_reports_distance(self):
        self.client.post("/api/favorites/park/", {"latitude": 48.8570, "longitude": 2.3530}, format="json")
        current = self.client.get("/api/favorites/parking/", PARIS).json()
        self.assertTrue(0 < current["distance"] < 200)

    def test_creating_parking_through_generic_endpoint_also_archives(self):
        self._create(label="P1", kind="parking")
        self._create(label="P2", kind="parking")
        active = Favorite.objects.filter(user=self.user, kind="parking", archived_at__isnull=True)
        self.assertEqual([f.label for f in active], ["P2"])

    def test_turning_a_place_into_parking_archives_current_parking(self):
        self._create(label="P1", kind="parking")
        place_id = self._create(label="Lieu").json()["id"]
        response = self.client.patch(f"/api/favorites/{place_id}/", {"kind": "parking"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        active = Favorite.objects.filter(user=self.user, kind="parking", archived_at__isnull=True)
        self.assertEqual([f.pk for f in active], [place_id])

    def test_archive_and_restore(self):
        favorite_id = self._create().json()["id"]

        archived = self.client.post(f"/api/favorites/{favorite_id}/archive/").json()
        self.assertIsNotNone(archived["archived_at"])
        self.assertEqual(self.client.get("/api/favorites/").json()["results"], [])
        listed = self.client.get("/api/favorites/", {"status": "archived"}).json()["results"]
        self.assertEqual(len(listed), 1)
        # Un favori archivé reste consultable par son identifiant.
        self.assertEqual(self.client.get(f"/api/favorites/{favorite_id}/").status_code, 200)
        self.assertEqual(self.client.get("/api/favorites/count/").json()["count"], 0)

        restored = self.client.post(f"/api/favorites/{favorite_id}/restore/").json()
        self.assertIsNone(restored["archived_at"])
        self.assertEqual(self.client.get("/api/favorites/count/").json()["count"], 1)

    def test_restoring_an_old_parking_archives_the_current_one(self):
        old = self.client.post("/api/favorites/park/", {"latitude": 48.85, "longitude": 2.35}, format="json").json()
        new = self.client.post("/api/favorites/park/", {"latitude": 48.86, "longitude": 2.36}, format="json").json()
        self.client.post(f"/api/favorites/{old['id']}/restore/")
        self.assertEqual(self.client.get("/api/favorites/parking/").json()["id"], old["id"])
        self.assertIsNotNone(Favorite.objects.get(pk=new["id"]).archived_at)

    def test_history_is_isolated_per_user(self):
        favorite_id = self._create().json()["id"]
        self.client.post(f"/api/favorites/{favorite_id}/archive/")

        other = APIClient()
        other.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.create(user=self.other_user).key}")
        self.assertEqual(other.get("/api/favorites/history/").json()["results"], [])
        self.assertEqual(other.post(f"/api/favorites/{favorite_id}/restore/").status_code, 404)

    def test_invalid_reference_point_is_a_400_not_a_500(self):
        response = self.client.get("/api/favorites/", {"lat": "abc", "lon": "2"})
        self.assertEqual(response.status_code, 400)

    def test_ordering_by_distance_requires_point_but_is_tolerated(self):
        self._create(label="Loin", latitude=48.95, longitude=2.5)
        self._create(label="Près", latitude=48.8567, longitude=2.3523)
        ordered = self.client.get("/api/favorites/", {**PARIS, "ordering": "distance"}).json()["results"]
        self.assertEqual([f["label"] for f in ordered], ["Près", "Loin"])
        # Sans point : repli sur le tri par défaut, pas d'erreur.
        self.assertEqual(self.client.get("/api/favorites/", {"ordering": "distance"}).status_code, 200)
