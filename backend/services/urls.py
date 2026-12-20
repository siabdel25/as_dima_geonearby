"""
Routage de l'application ``services``.

Les routes sont enregistrées par un routeur DRF, ce qui produit
automatiquement le CRUD complet pour les favoris et les services.
"""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    CategoryViewSet,
    FavoriteViewSet,
    GeocodeView,
    LoginView,
    LogoutView,
    MeView,
    RegisterView,
    ServiceViewSet,
    TagViewSet,
    TaskStatusView,
)

app_name = "services"

router = DefaultRouter()
router.register(r"categories", CategoryViewSet, basename="category")
router.register(r"services", ServiceViewSet, basename="service")
router.register(r"favorites", FavoriteViewSet, basename="favorite")
router.register(r"tags", TagViewSet, basename="tag")

urlpatterns = [
    # --- Authentification -------------------------------------------------
    path("auth/login/", LoginView.as_view(), name="auth-login"),
    path("auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("auth/register/", RegisterView.as_view(), name="auth-register"),
    path("auth/me/", MeView.as_view(), name="auth-me"),
    # --- Suivi des tâches Celery ------------------------------------------
    path("tasks/<str:task_id>/", TaskStatusView.as_view(), name="task-status"),
    # --- Géocodage d'adresse (Nominatim, côté serveur) ---------------------
    path("geocode/", GeocodeView.as_view(), name="geocode"),
    # --- Ressources --------------------------------------------------------
    path("", include(router.urls)),
]
