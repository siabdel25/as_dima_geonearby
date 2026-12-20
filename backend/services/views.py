"""
Vues DRF de GeoNearby.

Endpoints principaux :
  * ``GET  /api/categories/``            — référentiel des catégories ;
  * ``GET  /api/services/?lat&lon&radius&category`` — proximité triée ;
  * ``CRUD /api/favorites/``             — favoris de l'utilisateur connecté ;
  * ``POST /api/auth/login/``            — obtention d'un token ;
  * ``POST /api/services/import/``       — déclenchement d'une tâche Celery.

Performance : la logique de proximité vit dans ``ServiceViewSet.get_queryset``
et s'appuie sur ``dwithin`` (index GiST) puis ``Distance`` pour le tri.
"""

import logging

from django.conf import settings
from django.contrib.auth import authenticate
from django.db import transaction
from django.db.models import Count, F, Window
from django.db.models.functions import RowNumber
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .models import Category, Favorite, Service, Tag
from .pagination import StandardResultsPagination
from .permissions import IsAdminOrReadOnly, IsOwner
from .serializers import (
    CategorySerializer,
    FavoriteSerializer,
    ImportRequestSerializer,
    LoginSerializer,
    ProximityQuerySerializer,
    ReferencePointSerializer,
    ServiceSerializer,
    TagSerializer,
    UserSerializer,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Authentification
# ---------------------------------------------------------------------------
class LoginView(APIView):
    """
    ``POST /api/auth/login/`` — échange identifiants contre token DRF.

    Renvoie le token et le profil utilisateur. Le frontend stocke le token et
    l'envoie dans l'en-tête ``Authorization: Token <clé>``.
    """

    permission_classes = [AllowAny]
    authentication_classes = []
    serializer_class = LoginSerializer

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = authenticate(
            request,
            username=serializer.validated_data["username"],
            password=serializer.validated_data["password"],
        )
        if user is None:
            return Response(
                {"detail": "Identifiants invalides."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        if not user.is_active:
            return Response(
                {"detail": "Ce compte est désactivé."},
                status=status.HTTP_403_FORBIDDEN,
            )

        token, _ = Token.objects.get_or_create(user=user)
        logger.info("Connexion réussie pour %s", user.username)
        return Response({"token": token.key, "user": UserSerializer(user).data})


class LogoutView(APIView):
    """``POST /api/auth/logout/`` — invalide le token courant."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        # Supprime le token : l'utilisateur devra se reconnecter.
        Token.objects.filter(user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    """``GET /api/auth/me/`` — profil de l'utilisateur authentifié."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)


class RegisterView(APIView):
    """
    ``POST /api/auth/register/`` — création de compte.

    Ouvre l'application aux nouveaux utilisateurs tout en leur fournissant
    immédiatement un token, pour éviter un aller-retour de connexion.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        from django.contrib.auth import get_user_model

        username = (request.data.get("username") or "").strip()
        password = request.data.get("password") or ""
        email = (request.data.get("email") or "").strip()

        if not username or not password:
            raise ValidationError({"detail": "« username » et « password » sont obligatoires."})
        if len(password) < 8:
            raise ValidationError({"password": "Le mot de passe doit contenir au moins 8 caractères."})

        User = get_user_model()
        if User.objects.filter(username=username).exists():
            raise ValidationError({"username": "Ce nom d'utilisateur est déjà pris."})

        with transaction.atomic():
            user = User.objects.create_user(username=username, email=email, password=password)
            token = Token.objects.create(user=user)

        return Response(
            {"token": token.key, "user": UserSerializer(user).data},
            status=status.HTTP_201_CREATED,
        )


# ---------------------------------------------------------------------------
# Catégories
# ---------------------------------------------------------------------------
class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    """
    ``/api/categories/`` — lecture du référentiel des catégories.

    Lecture seule côté API : les catégories sont gérées via l'admin Django ou
    les fixtures. Le compteur ``service_count`` alimente les badges du frontend.
    """

    serializer_class = CategorySerializer
    permission_classes = [AllowAny]
    lookup_field = "slug"
    pagination_class = None  # référentiel court : pas de pagination nécessaire

    def get_queryset(self):
        queryset = Category.objects.with_service_counts().ordered()
        # Par défaut on masque les catégories désactivées (sauf demande explicite).
        if self.request.query_params.get("include_inactive") not in ("1", "true", "True"):
            queryset = queryset.filter(is_active=True)
        return queryset


# ---------------------------------------------------------------------------
# Services — cœur géospatial
# ---------------------------------------------------------------------------
class ServiceViewSet(viewsets.ModelViewSet):
    """
    ``/api/services/`` — services de proximité.

    Comportement de ``list`` :
      * si ``lat`` et ``lon`` sont fournis -> recherche spatiale ;
      * sinon -> liste paginée classique (usage administrateur / debug).

    La recherche spatiale suit exactement l'ordre recommandé :
    ``dwithin`` (filtre indexé) PUIS ``Distance`` (annotation) PUIS tri.
    """

    serializer_class = ServiceSerializer
    permission_classes = [IsAdminOrReadOnly]
    pagination_class = StandardResultsPagination
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "proximity"

    # Actions qui réalisent une recherche spatiale quand lat/lon sont fournis.
    PROXIMITY_ACTIONS = ("list", "near")

    def _proximity_params(self):
        """
        Valide les paramètres de proximité et retourne ``(données, point)``.

        Le serializer borne les entrées (rayon max, plafond de résultats) : une
        valeur invalide produit un 400 explicite, jamais une erreur SQL.
        """
        query = ProximityQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        return query.validated_data, query.to_point()

    def _proximity_base(self, data, point):
        """
        Services actifs du rayon demandé, sans tri ni annotation.

        Étape commune à ``list``, ``facets`` et ``nearest`` : le filtre spatial
        ``dwithin`` (index GiST) passe TOUJOURS en premier.
        """
        radius = data.get("radius", settings.GEONEARBY["DEFAULT_SEARCH_RADIUS_M"])
        return (
            Service.objects.select_related("category")
            .nearby(point, radius)
            .active()
            .filter(category__is_active=True)
            .search(data.get("q"))
        )

    def get_queryset(self):
        """
        Construit le QuerySet selon les paramètres de la requête.

        Trois cas :
          1. ``list`` / ``near`` avec ``lat`` + ``lon`` : ``dwithin`` puis
             ``Distance`` puis tri ;
          2. ``retrieve`` avec ``lat`` + ``lon`` : distance annotée, sans filtre
             (le détail d'un service reste accessible hors rayon) ;
          3. sinon : liste d'attributs (usage administrateur).
        """
        queryset = Service.objects.select_related("category")
        params = self.request.query_params

        lat, lon = params.get("lat"), params.get("lon")
        has_point = lat not in (None, "") and lon not in (None, "")

        if has_point and self.action == "retrieve":
            reference = ReferencePointSerializer(data=params)
            reference.is_valid(raise_exception=True)
            return queryset.annotate_distance(reference.to_point())

        if has_point and self.action in self.PROXIMITY_ACTIONS:
            data, point = self._proximity_params()

            # 1) Filtre spatial indexé : réduit drastiquement le jeu de candidats.
            # 2) Annotation de la distance en mètres (champ geography).
            queryset = self._proximity_base(data, point).annotate_distance(point)
            # 3) Filtre par catégorie.
            queryset = queryset.in_category(data.get("category"))
            # 4) Tri — désormais sur un jeu déjà restreint.
            queryset = queryset.order_by("name") if data.get("ordering") == "name" else queryset.closest_first()
            # 5) Plafond de résultats.
            limit = data.get("limit", settings.GEONEARBY["MAX_SERVICES_PER_REQUEST"])
            return queryset[:limit]

        if self.action != "list":
            return queryset

        # --- Mode liste (sans coordonnées) --------------------------------
        category = params.get("category")
        if category:
            queryset = queryset.in_category(category)

        if params.get("is_active") not in (None, ""):
            queryset = queryset.filter(is_active=params.get("is_active") in ("1", "true", "True"))
        if params.get("city"):
            queryset = queryset.filter(city__iexact=params["city"])
        if params.get("source"):
            queryset = queryset.filter(source=params["source"])
        if params.get("search"):
            queryset = queryset.filter(name__icontains=params["search"])

        return queryset.order_by("name")

    @action(detail=False, methods=["get"], permission_classes=[AllowAny])
    def near(self, request):
        """
        ``GET /api/services/near/?lat&lon&radius`` — alias explicite de la proximité.

        Pratique pour l'auto-documentation : l'intention est lisible dans l'URL
        et le endpoint ne dépend pas de la présence de ``lat``/``lon``.
        """
        if "lat" not in request.query_params or "lon" not in request.query_params:
            raise ValidationError({"detail": "Les paramètres « lat » et « lon » sont obligatoires."})

        queryset = self.get_queryset()
        page = self.paginate_queryset(queryset)
        serializer = self.get_serializer(page if page is not None else queryset, many=True)
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    @action(detail=False, methods=["get"], permission_classes=[AllowAny])
    def stats(self, request):
        """``GET /api/services/stats/`` — volumétrie par catégorie (tableau de bord)."""
        rows = (
            Service.objects.active()
            .values("category__name", "category__slug", "category__color")
            .annotate(total=Count("id"))
            .order_by("-total")
        )
        return Response(
            {
                "total_services": Service.objects.active().count(),
                "total_categories": Category.objects.filter(is_active=True).count(),
                "by_category": list(rows),
            }
        )

    @action(detail=False, methods=["get"], permission_classes=[AllowAny])
    def facets(self, request):
        """
        ``GET /api/services/facets/?lat&lon&radius&q`` — décompte par catégorie.

        Contrairement à ``stats`` (global), ces compteurs portent sur le rayon
        demandé : ils alimentent les filtres (« Pharmacie · 12 ») et ne changent
        pas quand l'utilisateur coche une catégorie.
        """
        data, point = self._proximity_params()
        rows = (
            self._proximity_base(data, point)
            .order_by()
            .values(
                "category__slug",
                "category__name",
                "category__icon",
                "category__color",
                "category__display_order",
            )
            .annotate(count=Count("id"))
            .order_by("category__display_order", "category__name")
        )
        results = [
            {
                "slug": row["category__slug"],
                "name": row["category__name"],
                "icon": row["category__icon"],
                "color": row["category__color"],
                "count": row["count"],
            }
            for row in rows
        ]
        return Response(
            {
                "radius": data.get("radius", settings.GEONEARBY["DEFAULT_SEARCH_RADIUS_M"]),
                "total": sum(item["count"] for item in results),
                "results": results,
            }
        )

    @action(detail=False, methods=["get"], permission_classes=[AllowAny])
    def nearest(self, request):
        """
        ``GET /api/services/nearest/?lat&lon&per_category=1`` — le plus proche, par catégorie.

        Répond à « où est la pharmacie / l'hôpital / le garage le plus proche ? »
        en une requête : un classement par distance est calculé *par catégorie*
        (fonction de fenêtre), puis seuls les ``per_category`` premiers sont gardés.
        Non paginé : au plus 5 résultats par catégorie.
        """
        data, point = self._proximity_params()
        queryset = (
            self._proximity_base(data, point)
            .annotate_distance(point)
            .in_category(data.get("category"))
            .annotate(
                rank=Window(
                    expression=RowNumber(),
                    partition_by=[F("category_id")],
                    order_by=F("distance").asc(),
                )
            )
            .filter(rank__lte=data.get("per_category", 1))
            .order_by("distance", "name")
        )
        return Response(self.get_serializer(queryset, many=True).data)

    @action(detail=False, methods=["post"], permission_classes=[IsAuthenticated])
    def import_data(self, request):
        """
        ``POST /api/services/import/`` — lance un import asynchrone (Celery).

        Accepte un fichier GeoJSON téléversé ou une emprise pour Overpass. La
        tâche est exécutée par un worker : la réponse est immédiate et contient
        l'identifiant de tâche à interroger via ``/api/tasks/<id>/``.
        """
        if not request.user.is_staff:
            return Response(
                {"detail": "Seuls les administrateurs peuvent lancer un import."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = ImportRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        # Import différé pour éviter une dépendance circulaire au chargement.
        from .tasks import import_geojson_file, import_overpass_bbox

        if data["source"] == "geojson":
            uploaded = data["file"]
            # Le fichier est écrit dans MEDIA_ROOT : Celery n'accède pas à la requête HTTP.
            from django.core.files.storage import default_storage

            path = default_storage.save(f"imports/{uploaded.name}", uploaded)
            task = import_geojson_file.delay(
                default_storage.path(path),
                category_slug=data.get("category_slug") or "",
            )
        else:
            bbox = [float(v) for v in str(data["bbox"]).split(",")]
            if len(bbox) != 4:
                raise ValidationError({"bbox": "Format attendu : « sud,ouest,nord,est »."})
            task = import_overpass_bbox.delay(
                bbox=bbox,
                amenity=data.get("amenity") or "",
                category_slug=data.get("category_slug") or "",
            )

        return Response(
            {"task_id": task.id, "status": "queued", "source": data["source"]},
            status=status.HTTP_202_ACCEPTED,
        )


# ---------------------------------------------------------------------------
# Favoris — CRUD personnel
# ---------------------------------------------------------------------------
class FavoriteViewSet(viewsets.ModelViewSet):
    """
    ``/api/favorites/`` — CRUD des favoris de l'utilisateur connecté.

    Trois garanties d'isolation :
      1. ``get_queryset`` filtre sur ``request.user`` (aucune fuite possible) ;
      2. ``perform_create`` force ``user=request.user`` (pas d'usurpation) ;
      3. ``IsOwner`` vérifie la propriété sur les actions objet (update/delete).
    """

    serializer_class = FavoriteSerializer
    permission_classes = [IsAuthenticated, IsOwner]
    pagination_class = StandardResultsPagination

    # Actions portant sur un favori précis : il doit rester accessible même archivé.
    DETAIL_ACTIONS = ("retrieve", "update", "partial_update", "destroy", "archive", "restore")
    ORDERINGS = {
        "recent": "-created_at",
        "oldest": "created_at",
        "label": "label",
        "distance": "distance",
    }

    def _reference_point(self):
        """Point ``lat``/``lon`` validé de la requête, ou ``None`` s'il est absent."""
        params = self.request.query_params
        if params.get("lat") in (None, "") and params.get("lon") in (None, ""):
            return None
        reference = ReferencePointSerializer(data=params)
        reference.is_valid(raise_exception=True)
        return reference.to_point()

    def get_queryset(self):
        """
        Favoris du seul utilisateur courant (``for_user``), avec filtres.

        Paramètres : ``status`` (active | archived | all), ``kind``, ``tag``,
        ``q``, ``ordering`` (recent | oldest | label | distance) et un point de
        référence ``lat``/``lon`` qui annote la distance.
        """
        params = self.request.query_params
        queryset = (
            Favorite.objects.for_user(self.request.user)
            .select_related("category")
            .prefetch_related("tags")
        )

        # --- État : courants, archivés (historique) ou tous ---------------
        state = "archived" if self.action == "history" else params.get("status", "active")
        if params.get("include_inactive") in ("1", "true", "True"):  # ancien paramètre
            state = "all"
        if self.action in self.DETAIL_ACTIONS:
            state = "all"
        if state == "active":
            queryset = queryset.active()
        elif state == "archived":
            queryset = queryset.archived()

        queryset = (
            queryset.of_kind(params.get("kind"))
            .with_tags(params.get("tag"))
            .search(params.get("q"))
        )

        # --- Distance et tri ----------------------------------------------
        point = self._reference_point()
        queryset = queryset.annotate_distance(point)

        ordering = params.get("ordering")
        if ordering == "distance" and point is None:
            ordering = None  # pas de point de référence : tri par défaut
        if ordering in self.ORDERINGS:
            return queryset.order_by(self.ORDERINGS[ordering], "-id")
        if point is not None:
            return queryset.order_by("distance", "-id")
        if state == "archived":
            return queryset.order_by("-archived_at", "-id")
        return queryset.order_by("-created_at", "-id")

    def _archive_active_parking(self, exclude_pk=None) -> int:
        """
        Archive le parking actif de l'utilisateur (il n'en existe qu'un).

        Appelée avant d'enregistrer un nouveau parking : l'ancien rejoint
        l'historique au lieu d'être écrasé, ce qui préserve la « trace ».
        """
        queryset = Favorite.objects.for_user(self.request.user).active().of_kind(["parking"])
        if exclude_pk is not None:
            queryset = queryset.exclude(pk=exclude_pk)
        now = timezone.now()
        return queryset.update(archived_at=now, updated_at=now)

    @transaction.atomic
    def perform_create(self, serializer):
        """Impose le propriétaire ; un nouveau parking archive le précédent."""
        if serializer.validated_data.get("kind") == Favorite.Kind.PARKING:
            self._archive_active_parking()
        serializer.save(user=self.request.user)

    @transaction.atomic
    def perform_update(self, serializer):
        """Passer un lieu en « parking » archive le parking courant."""
        instance = serializer.instance
        kind = serializer.validated_data.get("kind", instance.kind)
        if kind == Favorite.Kind.PARKING and instance.is_active:
            self._archive_active_parking(exclude_pk=instance.pk)
        serializer.save()

    @action(detail=False, methods=["get"])
    def count(self, request):
        """``GET /api/favorites/count/`` — nombre de favoris actifs (badge UI)."""
        return Response({"count": Favorite.objects.for_user(request.user).active().count()})

    @action(detail=False, methods=["post"])
    def park(self, request):
        """
        ``POST /api/favorites/park/`` — « Je me gare ici ».

        Corps minimal : ``{"latitude": .., "longitude": ..}``. Le libellé par
        défaut est « Ma voiture » ; ``expires_at`` (fin du stationnement payé),
        ``notes`` (« niveau -2, place 42 »), ``address`` et ``tag_names`` sont
        facultatifs. Le parking précédent est archivé automatiquement.
        """
        data = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
        data["kind"] = Favorite.Kind.PARKING
        if not str(data.get("label") or "").strip():
            data["label"] = "Ma voiture"

        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["get"])
    def parking(self, request):
        """
        ``GET /api/favorites/parking/`` — le parking actif (204 s'il n'y en a pas).

        Accepte ``lat``/``lon`` pour annoter la distance de retour à la voiture.
        """
        queryset = (
            Favorite.objects.for_user(request.user)
            .active()
            .of_kind(["parking"])
            .select_related("category")
            .prefetch_related("tags")
            .annotate_distance(self._reference_point())
        )
        favorite = queryset.first()
        if favorite is None:
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response(self.get_serializer(favorite).data)

    @action(detail=False, methods=["get"])
    def history(self, request):
        """
        ``GET /api/favorites/history/`` — l'historique (favoris archivés).

        Du plus récemment archivé au plus ancien ; mêmes filtres que la liste
        (``kind=parking`` pour ne voir que les anciens stationnements).
        """
        return self.list(request)

    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        """``POST /api/favorites/<id>/archive/`` — range le favori dans l'historique."""
        favorite = self.get_object()
        favorite.archive()
        return Response(self.get_serializer(favorite).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def restore(self, request, pk=None):
        """``POST /api/favorites/<id>/restore/`` — sort le favori de l'historique."""
        favorite = self.get_object()
        if favorite.kind == Favorite.Kind.PARKING:
            self._archive_active_parking(exclude_pk=favorite.pk)
        favorite.restore()
        return Response(self.get_serializer(favorite).data)


# ---------------------------------------------------------------------------
# Étiquettes personnelles
# ---------------------------------------------------------------------------
class TagViewSet(viewsets.ModelViewSet):
    """
    ``/api/tags/`` — étiquettes de l'utilisateur connecté.

    Même isolation que les favoris : queryset filtré par ``Tag.objects.for_user``
    et propriétaire imposé à la création. Non paginé (liste courte).
    """

    serializer_class = TagSerializer
    permission_classes = [IsAuthenticated, IsOwner]
    pagination_class = None

    def get_queryset(self):
        return Tag.objects.for_user(self.request.user).with_favorite_counts()

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


# ---------------------------------------------------------------------------
# Géocodage d'adresse (Nominatim, via le backend)
# ---------------------------------------------------------------------------
class GeocodeView(APIView):
    """
    ``GET /api/geocode/?q=<adresse>`` — convertit une adresse en coordonnées.

    Le géocodage est **délégué au backend** pour deux raisons :
      1. la politique d'usage de Nominatim impose un User-Agent identifiable et
         une cadence d'une requête par seconde — impossible à garantir depuis un
         navigateur, dont l'adresse IP serait de toute façon bloquée ;
      2. les résultats sont mis en cache (Redis, 24 h), ce qui évite de
         solliciter l'instance publique pour des adresses répétées.

    Complète l'exigence F1 du cahier des charges (« saisie manuelle d'adresse »).
    """

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "proximity"

    def get(self, request):
        query = (request.query_params.get("q") or "").strip()
        if len(query) < 3:
            raise ValidationError(
                {"q": "Saisissez au moins 3 caractères pour lancer une recherche d'adresse."}
            )

        from .tasks import geocode_address

        # Appel synchrone : la réponse Nominatim est rapide et mise en cache.
        # Pour un usage massif, passer par `geocode_address.delay(...)`.
        result = geocode_address(query)

        # Le service de géocodage est injoignable ou nous refuse : 503,
        # pour que le client propose la saisie manuelle plutôt qu'une erreur.
        if result.get("error"):
            return Response(
                {
                    "detail": result.get("message", "Service de géocodage indisponible."),
                    "query": query,
                    "code": result["error"],
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        if not result.get("found"):
            return Response(
                {"detail": "Adresse introuvable.", "query": query},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(result)


# ---------------------------------------------------------------------------
# Suivi des tâches Celery
# ---------------------------------------------------------------------------
class TaskStatusView(APIView):
    """
    ``GET /api/tasks/<task_id>/`` — état d'une tâche Celery.

    Permet au frontend d'afficher la progression d'un import sans exposer Redis.
    Réservé au personnel : les imports sont une opération d'administration.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, task_id: str):
        if not request.user.is_staff:
            return Response(
                {"detail": "Accès réservé aux administrateurs."},
                status=status.HTTP_403_FORBIDDEN,
            )

        from celery.result import AsyncResult

        from config.celery import app as celery_app

        result = AsyncResult(task_id, app=celery_app)
        payload = {"task_id": task_id, "status": result.status, "ready": result.ready()}

        if result.successful():
            payload["result"] = result.result
        elif result.failed():
            payload["error"] = str(result.result)

        return Response(payload)
