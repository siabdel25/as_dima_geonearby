"""
Serializers DRF de GeoNearby.

Contraintes clés :
  * les entrées/sorties géographiques sont en ``lat``/``lon`` explicites dans le
    JSON (le frontend ne manipule jamais de WKT ni de GeoJSON brut) ;
  * ``distance`` est en lecture seule, calculée côté serveur par PostGIS ;
  * le champ ``user`` d'un favori ou d'une étiquette n'est jamais accepté en
    écriture : il est toujours déduit de ``request.user`` dans la vue ;
  * chaque service et favori expose ``links`` (Google Maps, Waze, Apple Plans…).
"""

import re

from django.contrib.gis.geos import Point
from django.db import transaction
from rest_framework import serializers

from .links import map_links, walking_minutes
from .models import Category, Favorite, Service, Tag

HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


# ---------------------------------------------------------------------------
# Mixin géographique
# ---------------------------------------------------------------------------
class DistanceMixin:
    """
    Convertit l'annotation PostGIS ``distance`` en mètre flottant.

    ``Distance()`` renvoie un objet ``django.contrib.gis.measure.Distance``
    (et non un nombre) : DRF ne sait pas le sérialiser et lève
    ``TypeError: float() argument must be ... not 'Distance'``. On normalise
    donc la valeur en extrayant la composante ``m`` (mètres).
    """

    @staticmethod
    def serialize_distance(value):
        """Retourne la distance en mètres sous forme de ``float`` (ou ``None``)."""
        if value is None:
            return None
        # Objet Distance de GeoDjango -> on lit la composante mètres.
        meter_value = getattr(value, "m", None)
        if meter_value is not None:
            return round(float(meter_value), 2)
        try:
            return round(float(value), 2)
        except (TypeError, ValueError):
            return None


class GeoPointSerializerMixin(DistanceMixin):
    """
    Mixin exposant une géométrie ``PointField`` sous forme de ``latitude`` et
    ``longitude`` décimales, avec distance, durée de marche et liens de carte.

    Pourquoi des champs d'écriture explicites ? ``SerializerMethodField`` est
    **en lecture seule** : DRF retire alors ces clés de ``validated_data`` et
    toute écriture serait impossible. On déclare donc sur chaque serializer :
      * ``latitude`` / ``longitude``  -> champs ``FloatField`` en écriture,
        exposés en lecture via ``to_representation`` ;
      * ``coordinate_source``         -> champ virtuel d'écriture seule
        acceptant un objet GeoJSON ``{"type": "Point", "coordinates": [lon, lat]}``
        tel que produit par Leaflet.

    Note : ces champs sont déclarés explicitement sur chaque serializer final,
    car DRF ne collecte pas les champs déclarés dans une classe mixin
    non-serializer. Les méthodes ``get_*`` en revanche sont bien résolues.
    """

    @staticmethod
    def build_point(latitude: float, longitude: float) -> Point:
        """Construit un ``Point`` WGS84 à partir de lat/lon décimales."""
        return Point(float(longitude), float(latitude), srid=4326)

    def validate_latitude(self, value: float) -> float:
        """Vérifie les bornes de la latitude."""
        if not -90 <= value <= 90:
            raise serializers.ValidationError("La latitude doit être comprise entre -90 et 90.")
        return value

    def validate_longitude(self, value: float) -> float:
        """Vérifie les bornes de la longitude."""
        if not -180 <= value <= 180:
            raise serializers.ValidationError("La longitude doit être comprise entre -180 et 180.")
        return value

    def get_distance(self, instance) -> float | None:
        """Distance en mètres depuis le point de référence (``None`` hors proximité)."""
        return self.serialize_distance(getattr(instance, "distance", None))

    def get_walking_minutes(self, instance) -> int | None:
        """Durée de marche estimée jusqu'au lieu (``None`` hors proximité)."""
        return walking_minutes(self.serialize_distance(getattr(instance, "distance", None)))

    def get_links(self, instance) -> dict[str, str]:
        """Liens d'ouverture dans Google Maps, Waze, Apple Plans…"""
        return map_links(instance.location.y, instance.location.x) if instance.location else {}

    def to_representation(self, instance):
        """Ajoute ``latitude`` / ``longitude`` aux champs déclarés."""
        data = super().to_representation(instance)
        data["latitude"] = instance.location.y if instance.location else None
        data["longitude"] = instance.location.x if instance.location else None
        return data

    def validate(self, attrs: dict) -> dict:
        """
        Construit le ``Point`` final à partir des coordonnées reçues.

        Trois entrées acceptées, par ordre de priorité :
          1. ``coordinate_source`` (GeoJSON) ;
          2. ``latitude`` + ``longitude`` ;
          3. ``location`` (GeoJSON, déjà converti par un champ natif).

        En mise à jour partielle (``PATCH``), l'absence de coordonnées est
        autorisée : la géométrie existante est conservée.
        """
        attrs = super().validate(attrs)

        latitude = attrs.pop("latitude", None)
        longitude = attrs.pop("longitude", None)
        geojson = attrs.pop("coordinate_source", None)

        # 1) Objet GeoJSON transmis par Leaflet.
        if geojson is not None:
            if isinstance(geojson, str):
                import json

                try:
                    geojson = json.loads(geojson)
                except json.JSONDecodeError as exc:
                    raise serializers.ValidationError(
                        {"coordinate_source": "Objet GeoJSON illisible."}
                    ) from exc

            coords = geojson.get("coordinates") if isinstance(geojson, dict) else None
            if not coords or len(coords) != 2:
                raise serializers.ValidationError(
                    {"coordinate_source": "Format attendu : « Point » [longitude, latitude]."}
                )
            longitude, latitude = coords

        # 2) Coordonnées explicites.
        if latitude is not None and longitude is not None:
            latitude = self.validate_latitude(float(latitude))
            longitude = self.validate_longitude(float(longitude))
            attrs["location"] = self.build_point(latitude, longitude)
            return attrs

        # 3) Aucune coordonnée : requis en création, toléré en modification.
        if not self.partial and self.instance is None:
            raise serializers.ValidationError(
                {"latitude": "Coordonnées obligatoires : fournir « latitude » et « longitude »."}
            )

        return attrs


# ---------------------------------------------------------------------------
# Catégories
# ---------------------------------------------------------------------------
class CategorySerializer(serializers.ModelSerializer):
    """Représentation d'une catégorie, avec compteur de services optionnel."""

    service_count = serializers.IntegerField(read_only=True, required=False)

    class Meta:
        model = Category
        fields = (
            "id",
            "name",
            "slug",
            "icon",
            "color",
            "description",
            "display_order",
            "is_active",
            "service_count",
        )
        read_only_fields = ("id",)


# ---------------------------------------------------------------------------
# Services
# ---------------------------------------------------------------------------
class ServiceSerializer(GeoPointSerializerMixin, serializers.ModelSerializer):
    """
    Service exposé par l'API.

    ``distance`` est un champ calculé (annoté par PostGIS) exprimé en mètres ;
    il vaut ``null`` hors requête de proximité, tout comme ``walking_minutes``.
    """

    category = CategorySerializer(read_only=True)
    category_id = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(), source="category", write_only=True, required=True
    )
    # Coordonnées en écriture (lecture assurée par to_representation).
    latitude = serializers.FloatField(required=False, write_only=True)
    longitude = serializers.FloatField(required=False, write_only=True)
    # Alternative GeoJSON produite directement par Leaflet.
    coordinate_source = serializers.JSONField(write_only=True, required=False)
    distance = serializers.SerializerMethodField()
    walking_minutes = serializers.SerializerMethodField()
    links = serializers.SerializerMethodField()

    class Meta:
        model = Service
        fields = (
            "id",
            "name",
            "category",
            "category_id",
            "address",
            "city",
            "postal_code",
            "phone",
            "website",
            "opening_hours",
            "description",
            "latitude",
            "longitude",
            "coordinate_source",
            "location",
            "distance",
            "walking_minutes",
            "links",
            "source",
            "external_id",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "location", "source", "external_id", "created_at", "updated_at")


# ---------------------------------------------------------------------------
# Étiquettes personnelles
# ---------------------------------------------------------------------------
class TagSerializer(serializers.ModelSerializer):
    """
    Étiquette personnelle.

    Le ``slug`` est déduit du nom (jamais saisi) et reste unique par utilisateur.
    ``favorite_count`` (favoris actifs) est annoté par la vue de liste.
    """

    favorite_count = serializers.IntegerField(read_only=True, required=False)

    class Meta:
        model = Tag
        fields = ("id", "name", "slug", "color", "favorite_count")
        read_only_fields = ("id", "slug")

    def validate_name(self, value: str) -> str:
        """Refuse les noms vides et les doublons (insensibles à la casse/accents)."""
        value = value.strip()
        slug = Tag.make_slug(value)
        if not slug:
            raise serializers.ValidationError("Le nom doit contenir au moins une lettre ou un chiffre.")

        user = self.context["request"].user
        duplicates = Tag.objects.for_user(user).filter(slug=slug)
        if self.instance is not None:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise serializers.ValidationError("Vous avez déjà une étiquette de ce nom.")
        return value

    def validate_color(self, value: str) -> str:
        """Couleur hexadécimale sur 6 chiffres (ex. « #0b6e75 »)."""
        if value and not HEX_COLOR_RE.match(value):
            raise serializers.ValidationError("Couleur attendue au format « #rrggbb ».")
        return value

    def create(self, validated_data):
        validated_data["slug"] = Tag.make_slug(validated_data["name"])
        return super().create(validated_data)

    def update(self, instance, validated_data):
        if "name" in validated_data:
            validated_data["slug"] = Tag.make_slug(validated_data["name"])
        return super().update(instance, validated_data)


# ---------------------------------------------------------------------------
# Favoris
# ---------------------------------------------------------------------------
class FavoriteSerializer(GeoPointSerializerMixin, serializers.ModelSerializer):
    """
    Favori personnel.

    Le propriétaire (``user``) est injecté par la vue via ``perform_create`` :
    il n'est ni lisible ni modifiable par le client, ce qui empêche toute
    usurpation ou fuite de données entre utilisateurs.

    Les étiquettes s'écrivent par leurs noms (``tag_names``) : celles qui
    n'existent pas encore sont créées à la volée pour l'utilisateur courant. Elles
    se lisent via ``tags`` (objets complets).
    """

    category = CategorySerializer(read_only=True)
    category_id = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(),
        source="category",
        write_only=True,
        required=False,
        allow_null=True,
    )
    tags = TagSerializer(many=True, read_only=True)
    tag_names = serializers.ListField(
        child=serializers.CharField(max_length=40, allow_blank=False),
        write_only=True,
        required=False,
        max_length=10,
        help_text="Noms des étiquettes (10 max). Remplace les étiquettes actuelles.",
    )
    # Coordonnées en écriture (lecture assurée par to_representation).
    latitude = serializers.FloatField(required=False, write_only=True)
    longitude = serializers.FloatField(required=False, write_only=True)
    # Alternative GeoJSON produite directement par Leaflet.
    coordinate_source = serializers.JSONField(write_only=True, required=False)
    distance = serializers.SerializerMethodField()
    walking_minutes = serializers.SerializerMethodField()
    links = serializers.SerializerMethodField()
    is_active = serializers.BooleanField(read_only=True)

    class Meta:
        model = Favorite
        fields = (
            "id",
            "label",
            "kind",
            "category",
            "category_id",
            "tags",
            "tag_names",
            "address",
            "accuracy_m",
            "notes",
            "color",
            "expires_at",
            "latitude",
            "longitude",
            "coordinate_source",
            "location",
            "distance",
            "walking_minutes",
            "links",
            "is_active",
            "archived_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "location", "archived_at", "created_at", "updated_at")

    def validate_color(self, value: str) -> str:
        """Couleur hexadécimale sur 6 chiffres (ex. « #dc3545 »)."""
        if value and not HEX_COLOR_RE.match(value):
            raise serializers.ValidationError("Couleur attendue au format « #rrggbb ».")
        return value

    def validate_tag_names(self, names: list[str]) -> list[str]:
        """Nettoie la liste : espaces retirés, doublons fusionnés, noms vides refusés."""
        cleaned: dict[str, str] = {}
        for raw in names:
            name = raw.strip()
            slug = Tag.make_slug(name)
            if not slug:
                raise serializers.ValidationError(
                    f"« {raw} » n'est pas un nom d'étiquette valide."
                )
            cleaned.setdefault(slug, name)
        return list(cleaned.values())

    @staticmethod
    def _apply_tags(instance: Favorite, tag_names: list[str] | None) -> None:
        """Remplace les étiquettes du favori (les inconnues sont créées)."""
        if tag_names is None:
            return
        tags = []
        for name in tag_names:
            tag, _ = Tag.objects.get_or_create(
                user=instance.user, slug=Tag.make_slug(name), defaults={"name": name}
            )
            tags.append(tag)
        instance.tags.set(tags)

    @transaction.atomic
    def create(self, validated_data):
        tag_names = validated_data.pop("tag_names", None)
        instance = super().create(validated_data)
        self._apply_tags(instance, tag_names)
        return instance

    @transaction.atomic
    def update(self, instance, validated_data):
        tag_names = validated_data.pop("tag_names", None)
        instance = super().update(instance, validated_data)
        self._apply_tags(instance, tag_names)
        return instance


# ---------------------------------------------------------------------------
# Authentification
# ---------------------------------------------------------------------------
class UserSerializer(serializers.Serializer):
    """Représentation minimale de l'utilisateur courant."""

    id = serializers.IntegerField(read_only=True)
    username = serializers.CharField(read_only=True)
    email = serializers.EmailField(read_only=True)
    first_name = serializers.CharField(read_only=True)
    last_name = serializers.CharField(read_only=True)


class LoginSerializer(serializers.Serializer):
    """Entrée de ``POST /api/auth/login/``."""

    username = serializers.CharField()
    password = serializers.CharField(style={"input_type": "password"}, trim_whitespace=False)


# ---------------------------------------------------------------------------
# Recherche de proximité
# ---------------------------------------------------------------------------
class ReferencePointSerializer(serializers.Serializer):
    """Point de référence ``lat`` / ``lon`` (WGS84) d'une requête spatiale."""

    lat = serializers.FloatField(min_value=-90, max_value=90)
    lon = serializers.FloatField(min_value=-180, max_value=180)

    def to_point(self) -> Point:
        """Point GEOS (lon, lat) prêt pour ``dwithin`` / ``Distance``."""
        return Point(self.validated_data["lon"], self.validated_data["lat"], srid=4326)


class ProximityQuerySerializer(ReferencePointSerializer):
    """
    Valide les paramètres de ``GET /api/services/`` et dérivés.

    Les bornes (rayon max, nombre de résultats) sont appliquées ici pour
    protéger la base : une requête ``ST_DWithin`` sur 5 000 km serait coûteuse
    et inutile pour une application de proximité.
    """

    ORDERING_CHOICES = ("distance", "name")

    radius = serializers.IntegerField(
        required=False, min_value=100, max_value=1_000_000, help_text="Rayon de recherche en mètres."
    )
    category = serializers.CharField(required=False, allow_blank=True)
    q = serializers.CharField(
        required=False, allow_blank=True, max_length=100, help_text="Texte cherché dans nom, adresse, ville."
    )
    ordering = serializers.ChoiceField(choices=ORDERING_CHOICES, required=False)
    limit = serializers.IntegerField(required=False, min_value=1, max_value=500)
    per_category = serializers.IntegerField(
        required=False, min_value=1, max_value=5, help_text="Résultats par catégorie (``nearest``)."
    )

    def validate_radius(self, value: int) -> int:
        """Applique le plafond configuré (``MAX_SEARCH_RADIUS_M``)."""
        from django.conf import settings as django_settings

        max_radius = django_settings.GEONEARBY["MAX_SEARCH_RADIUS_M"]
        if value > max_radius:
            raise serializers.ValidationError(
                f"Le rayon ne peut pas dépasser {max_radius} mètres ({max_radius // 1000} km)."
            )
        return value

    def validate_limit(self, value: int) -> int:
        """Applique le plafond configuré de résultats."""
        from django.conf import settings as django_settings

        return min(value, django_settings.GEONEARBY["MAX_SERVICES_PER_REQUEST"])


# ---------------------------------------------------------------------------
# Import de données
# ---------------------------------------------------------------------------
class ImportRequestSerializer(serializers.Serializer):
    """Entrée de ``POST /api/services/import/`` (déclenche une tâche Celery)."""

    SOURCE_CHOICES = (("geojson", "Fichier GeoJSON"), ("overpass", "Overpass API"))

    source = serializers.ChoiceField(choices=SOURCE_CHOICES)
    # --- GeoJSON ---
    file = serializers.FileField(required=False)
    # --- Overpass ---
    bbox = serializers.CharField(
        required=False,
        help_text="Emprise « sud,ouest,nord,est » en degrés décimaux (source overpass).",
    )
    amenity = serializers.CharField(required=False, allow_blank=True)
    category_slug = serializers.SlugField(required=False, allow_blank=True)

    def validate(self, attrs):
        """Vérifie la cohérence des champs selon la source choisie."""
        if attrs["source"] == "geojson" and not attrs.get("file"):
            raise serializers.ValidationError({"file": "Un fichier GeoJSON est requis pour cette source."})
        if attrs["source"] == "overpass" and not attrs.get("bbox"):
            raise serializers.ValidationError({"bbox": "Une emprise « bbox » est requise pour Overpass."})
        return attrs
