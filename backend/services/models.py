"""
Modèles géospatiaux de GeoNearby.

Trois entités :
  * ``Category`` : référentiel des catégories de services (pharmacie, hôtel...).
  * ``Service``  : point d'intérêt géolocalisé, rattaché à une catégorie.
  * ``Favorite`` : point d'intérêt personnel appartenant à un utilisateur.

Règle d'architecture (voir CLAUDE.md) : toute localisation est stockée dans un
``PointField(srid=4326, geography=True, spatial_index=True)``. On ne stocke
jamais latitude et longitude dans deux champs séparés — cela rendrait les
requêtes ``ST_DWithin`` impossibles à indexer.
"""

from django.conf import settings
from django.contrib.gis.db import models as gis_models
from django.core.validators import MinLengthValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

# SRID 4326 = WGS84, le système de coordonnées du GPS et d'OpenStreetMap.
WGS84_SRID = 4326


class TimeStampedModel(models.Model):
    """Base abstraite ajoutant les horodatages de création et de modification."""

    created_at = models.DateTimeField("créé le", auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField("modifié le", auto_now=True)

    class Meta:
        abstract = True


class CategoryQuerySet(models.QuerySet):
    """QuerySet des catégories, avec annotations d'usage."""

    def with_service_counts(self) -> "CategoryQuerySet":
        """Annote chaque catégorie du nombre de services qu'elle contient."""
        return self.annotate(service_count=models.Count("services", distinct=True))

    def ordered(self) -> "CategoryQuerySet":
        """Ordre d'affichage stable (utilisé par l'API et l'admin)."""
        return self.order_by("display_order", "name")


class Category(TimeStampedModel):
    """
    Catégorie de service (ex. « Pharmacie », « Restaurant »).

    Le champ ``slug`` sert de filtre d'API (`?category=pharmacie`) et
    ``icon`` fournit au frontend un nom d'icône (Bootstrap Icons) à afficher
    sur les marqueurs et dans les filtres.
    """

    name = models.CharField("nom", max_length=100, unique=True)
    slug = models.SlugField(
        "identifiant",
        max_length=120,
        unique=True,
        db_index=True,
        help_text="Identifiant utilisé dans les filtres d'API (ex. « pharmacie »).",
    )
    icon = models.CharField(
        "icône",
        max_length=50,
        blank=True,
        default="geo-alt",
        help_text="Nom d'icône Bootstrap Icons, ex. « hospital ». ",
    )
    color = models.CharField(
        "couleur",
        max_length=7,
        blank=True,
        default="#0d6efd",
        help_text="Couleur hexadécimale du marqueur (ex. « #0d6efd »).",
    )
    description = models.TextField("description", blank=True)
    display_order = models.PositiveSmallIntegerField(
        "ordre d'affichage", default=100, help_text="Les plus petits nombres apparaissent en premier."
    )
    is_active = models.BooleanField(
        "active", default=True, help_text="Désactiver pour masquer la catégorie côté client."
    )

    objects = CategoryQuerySet.as_manager()

    class Meta:
        verbose_name = "catégorie"
        verbose_name_plural = "catégories"
        ordering = ("display_order", "name")
        indexes = [
            models.Index(fields=["is_active", "display_order"], name="category_active_order_idx"),
        ]

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        """Génère le slug automatiquement s'il n'a pas été fourni."""
        if not self.slug:
            self.slug = slugify(self.name)[:120]
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        return reverse("category-detail", kwargs={"slug": self.slug})


class ServiceQuerySet(gis_models.QuerySet):
    """
    QuerySet géospatial des services.

    Les méthodes de proximité encapsulent la règle de performance du projet :
    on borne TOUJOURS le rayon avec ``dwithin`` (qui génère un ``ST_DWithin``
    indexable) avant de trier sur ``Distance``. Un ``order_by('distance')``
    sans filtre spatial préalable déclencherait un parcours complet de table.
    """

    def active(self) -> "ServiceQuerySet":
        """Ne conserve que les services publiés."""
        return self.filter(is_active=True)

    def in_category(self, slug: str | None) -> "ServiceQuerySet":
        """Filtre sur le slug d'une catégorie (ignoré si ``slug`` est vide)."""
        if not slug:
            return self
        # Accepte un slug unique ou une liste séparée par des virgules.
        slugs = [s.strip() for s in str(slug).split(",") if s.strip()]
        if not slugs:
            return self
        return self.filter(category__slug__in=slugs, category__is_active=True)

    def search(self, text: str | None) -> "ServiceQuerySet":
        """
        Recherche textuelle dans le nom, l'adresse et la ville.

        À appeler APRÈS ``nearby`` : le filtre texte (``ILIKE``) ne s'exécute
        alors que sur les services du rayon, jamais sur toute la table.
        """
        text = (text or "").strip()
        if not text:
            return self
        return self.filter(
            models.Q(name__icontains=text)
            | models.Q(address__icontains=text)
            | models.Q(city__icontains=text)
        )

    def nearby(self, point, radius_m: int) -> "ServiceQuerySet":
        """
        Restreint aux services situés à moins de ``radius_m`` mètres de ``point``.

        ``dwithin`` sur un champ ``geography`` interprète la distance en mètres
        et exploite l'index spatial GiST créé par ``spatial_index=True``.
        """
        from django.contrib.gis.measure import D

        return self.filter(location__dwithin=(point, D(m=radius_m)))

    def annotate_distance(self, point) -> "ServiceQuerySet":
        """
        Annote chaque ligne d'un champ ``distance`` en mètres.

        ``geography=True`` sur le PointField garantit que ``ST_Distance``
        renvoie des mètres (et non des degrés).
        """
        from django.contrib.gis.db.models.functions import Distance

        return self.annotate(distance=Distance("location", point))

    def closest_first(self) -> "ServiceQuerySet":
        """Trie par distance croissante (nécessite ``annotate_distance``)."""
        return self.order_by("distance", "name")


class Service(TimeStampedModel):
    """
    Service de proximité géolocalisé (pharmacie, hôtel, garage...).

    Le champ ``location`` est un ``PointField`` en géographie :
      * ``geography=True``  -> calculs de distance en mètres, sans reprojection ;
      * ``spatial_index=True`` -> index GiST, indispensable pour ``ST_DWithin``.
    """

    name = models.CharField("nom", max_length=200, db_index=True)
    category = models.ForeignKey(
        Category,
        verbose_name="catégorie",
        on_delete=models.CASCADE,
        related_name="services",
    )
    location = gis_models.PointField(
        "localisation",
        srid=WGS84_SRID,
        geography=True,
        spatial_index=True,
        help_text="Point WGS84 (longitude, latitude).",
    )
    address = models.CharField("adresse", max_length=255, blank=True)
    city = models.CharField("ville", max_length=120, blank=True, db_index=True)
    postal_code = models.CharField("code postal", max_length=20, blank=True)
    phone = models.CharField("téléphone", max_length=32, blank=True)
    website = models.URLField("site web", max_length=255, blank=True)
    opening_hours = models.CharField("horaires", max_length=255, blank=True)
    description = models.TextField("description", blank=True)

    # --- Traçabilité de l'import ------------------------------------------
    # Identifiant stable côté source (ex. « node/123456 » pour OSM) : permet
    # des imports idempotents via update_or_create.
    external_id = models.CharField(
        "identifiant source",
        max_length=100,
        blank=True,
        db_index=True,
        help_text="Identifiant dans la source de données (OSM, GeoJSON...).",
    )
    source = models.CharField(
        "source",
        max_length=50,
        blank=True,
        default="manual",
        help_text="Origine de la donnée : manual, geojson, overpass...",
    )
    is_active = models.BooleanField(
        "actif", default=True, db_index=True, help_text="Décocher pour retirer le service de l'API."
    )

    objects = ServiceQuerySet.as_manager()

    class Meta:
        verbose_name = "service"
        verbose_name_plural = "services"
        ordering = ("name",)
        indexes = [
            # Pas d'Index(location) explicite : ``spatial_index=True`` crée déjà
            # l'index GiST (un second doublait le coût d'écriture sans gain).
            # Filtres combinés les plus fréquents de l'API de proximité.
            models.Index(fields=["category", "is_active"], name="service_cat_active_idx"),
            # Idempotence des imports : un external_id unique par source.
            models.Index(fields=["source", "external_id"], name="service_source_extid_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["source", "external_id"],
                condition=models.Q(external_id__gt=""),
                name="unique_service_source_external_id",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.category.name})"

    @property
    def latitude(self) -> float:
        """Latitude du service (lecture seule, pour la sérialisation GeoJSON)."""
        return self.location.y

    @property
    def longitude(self) -> float:
        """Longitude du service."""
        return self.location.x


class TagQuerySet(models.QuerySet):
    """QuerySet des étiquettes personnelles."""

    def for_user(self, user) -> "TagQuerySet":
        """Étiquettes de ``user`` uniquement (même garde-fou que les favoris)."""
        if user is None or not user.is_authenticated:
            return self.none()
        return self.filter(user=user)

    def with_favorite_counts(self) -> "TagQuerySet":
        """Annote le nombre de favoris *actifs* portant chaque étiquette."""
        return self.annotate(
            favorite_count=models.Count(
                "favorites",
                filter=models.Q(favorites__archived_at__isnull=True),
                distinct=True,
            )
        )


class Tag(TimeStampedModel):
    """
    Étiquette personnelle d'un utilisateur (ex. « boulot », « week-end »).

    Contrairement à ``Category`` (référentiel partagé de services), une étiquette
    appartient à un seul utilisateur et sert à retrouver *ses* lieux.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="utilisateur",
        on_delete=models.CASCADE,
        related_name="tags",
    )
    name = models.CharField("nom", max_length=40)
    slug = models.SlugField("identifiant", max_length=50, allow_unicode=True)
    color = models.CharField("couleur", max_length=7, blank=True, default="#0b6e75")

    objects = TagQuerySet.as_manager()

    class Meta:
        verbose_name = "étiquette"
        verbose_name_plural = "étiquettes"
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(fields=["user", "slug"], name="unique_tag_slug_per_user"),
        ]

    def __str__(self) -> str:
        return self.name

    @staticmethod
    def make_slug(name: str) -> str:
        """Identifiant normalisé d'un nom d'étiquette (accents conservés)."""
        return slugify(name, allow_unicode=True)[:50]


class FavoriteQuerySet(gis_models.QuerySet):
    """QuerySet des favoris — toujours filtré par utilisateur dans les vues."""

    def for_user(self, user) -> "FavoriteQuerySet":
        """
        Restreint aux favoris appartenant à ``user``.

        C'est le garde-fou central d'isolation des données : aucune vue ne doit
        interroger ``Favorite.objects`` sans passer par cette méthode.
        """
        if user is None or not user.is_authenticated:
            return self.none()
        return self.filter(user=user)

    def active(self) -> "FavoriteQuerySet":
        """Favoris courants (non archivés)."""
        return self.filter(archived_at__isnull=True)

    def archived(self) -> "FavoriteQuerySet":
        """Favoris archivés : l'historique (« traces ») de l'utilisateur."""
        return self.filter(archived_at__isnull=False)

    def of_kind(self, kinds) -> "FavoriteQuerySet":
        """Filtre sur un ou plusieurs types de lieu (liste ou « a,b »)."""
        if isinstance(kinds, str):
            kinds = [k.strip() for k in kinds.split(",") if k.strip()]
        return self.filter(kind__in=kinds) if kinds else self

    def with_tags(self, slugs) -> "FavoriteQuerySet":
        """Favoris portant au moins une des étiquettes données (slugs)."""
        if isinstance(slugs, str):
            slugs = [s.strip() for s in slugs.split(",") if s.strip()]
        if not slugs:
            return self
        return self.filter(tags__slug__in=slugs).distinct()

    def search(self, text: str) -> "FavoriteQuerySet":
        """Recherche textuelle dans le libellé, les notes et l'adresse."""
        text = (text or "").strip()
        if not text:
            return self
        return self.filter(
            models.Q(label__icontains=text)
            | models.Q(notes__icontains=text)
            | models.Q(address__icontains=text)
        )

    def annotate_distance(self, point) -> "FavoriteQuerySet":
        """Annote la distance (mètres) depuis ``point``, si un point est fourni."""
        from django.contrib.gis.db.models.functions import Distance

        if point is None:
            return self
        return self.annotate(distance=Distance("location", point))


class Favorite(TimeStampedModel):
    """
    Lieu personnel d'un utilisateur (ex. « Ma voiture est garée ici »).

    Chaque favori appartient à un seul utilisateur ; l'API filtre
    systématiquement sur ``request.user`` (voir ``FavoriteQuerySet.for_user``).

    Historique : un favori n'est pas supprimé quand on n'en a plus besoin, il est
    *archivé* (``archived_at``). Les parkings archivés forment ainsi la « trace »
    des endroits où l'on s'est garé. Un seul parking peut être actif à la fois
    (contrainte d'unicité partielle en base).
    """

    class Kind(models.TextChoices):
        PLACE = "place", "Lieu"
        PARKING = "parking", "Parking"
        HOME = "home", "Domicile"
        WORK = "work", "Travail"
        OTHER = "other", "Autre"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="utilisateur",
        on_delete=models.CASCADE,
        related_name="favorites",
    )
    label = models.CharField(
        "libellé",
        max_length=100,
        validators=[MinLengthValidator(1)],
        help_text="Nom donné par l'utilisateur, ex. « Ma voiture ».",
    )
    kind = models.CharField(
        "type de lieu", max_length=10, choices=Kind.choices, default=Kind.PLACE, db_index=True
    )
    category = models.ForeignKey(
        Category,
        verbose_name="catégorie de service",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="favorites",
        help_text="Nature du lieu quand il correspond à un service (ex. une pharmacie).",
    )
    tags = models.ManyToManyField(
        Tag, verbose_name="étiquettes", blank=True, related_name="favorites"
    )
    location = gis_models.PointField(
        "localisation",
        srid=WGS84_SRID,
        geography=True,
        spatial_index=True,
    )
    address = models.CharField("adresse", max_length=255, blank=True)
    accuracy_m = models.FloatField(
        "précision GPS (m)", null=True, blank=True, help_text="Précision du relevé, si connue."
    )
    notes = models.TextField("notes", blank=True)
    color = models.CharField("couleur", max_length=7, blank=True, default="#dc3545")
    expires_at = models.DateTimeField(
        "échéance",
        null=True,
        blank=True,
        help_text="Fin du stationnement payé (parking) : sert de rappel.",
    )
    archived_at = models.DateTimeField("archivé le", null=True, blank=True, db_index=True)

    objects = FavoriteQuerySet.as_manager()

    class Meta:
        verbose_name = "favori"
        verbose_name_plural = "favoris"
        ordering = ("-created_at",)
        indexes = [
            # Requête principale : les favoris d'un utilisateur, du plus récent au plus ancien.
            models.Index(fields=["user", "-created_at"], name="favorite_user_created_idx"),
            # Liste courante / historique, filtrée par type.
            models.Index(fields=["user", "archived_at", "kind"], name="favorite_user_state_idx"),
        ]
        constraints = [
            # Un seul parking actif par utilisateur : le précédent doit être archivé.
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(kind="parking", archived_at__isnull=True),
                name="one_active_parking_per_user",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.label} — {self.user}"

    @property
    def is_active(self) -> bool:
        """Vrai tant que le favori n'est pas archivé."""
        return self.archived_at is None

    def archive(self) -> None:
        """Range le favori dans l'historique (idempotent)."""
        if self.archived_at is None:
            self.archived_at = timezone.now()
            self.save(update_fields=["archived_at", "updated_at"])

    def restore(self) -> None:
        """Sort le favori de l'historique (idempotent)."""
        if self.archived_at is not None:
            self.archived_at = None
            self.save(update_fields=["archived_at", "updated_at"])
