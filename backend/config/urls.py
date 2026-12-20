"""
URLs racine de GeoNearby.

Toutes les routes métier sont exposées sous ``/api/``. La documentation
OpenAPI interactive est disponible sur ``/api/docs/``.
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView


def health_check(_request):
    """``GET /health/`` — sonde de disponibilité pour Docker/orchestrateur."""
    return JsonResponse({"status": "ok", "service": "geonearby-api"})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", health_check, name="health-check"),
    # --- API ---------------------------------------------------------------
    path("api/", include("services.urls", namespace="services")),
    # --- Documentation OpenAPI --------------------------------------------
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="schema"),
        name="swagger-ui",
    ),
    # --- Authentification DRF (utile pour le développement) ----------------
    path("api/auth/", include("rest_framework.urls")),
]

# En développement uniquement : service des fichiers médias par Django.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
