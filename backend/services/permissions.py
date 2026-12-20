"""
Permissions DRF personnalisées de GeoNearby.
"""

from rest_framework import permissions


class IsOwner(permissions.BasePermission):
    """
    Autorise l'accès uniquement au propriétaire de l'objet.

    Utilisée sur le CRUD des favoris : même si un utilisateur devine l'identifiant
    d'un favori qui ne lui appartient pas, l'accès est refusé (404/403).
    """

    message = "Vous ne pouvez accéder qu'à vos propres favoris."

    def has_object_permission(self, request, view, obj) -> bool:
        return getattr(obj, "user_id", None) == getattr(request.user, "id", None)


class IsAdminOrReadOnly(permissions.BasePermission):
    """
    Lecture ouverte à tous, écriture réservée aux administrateurs.

    Utilisée pour le CRUD des services et des catégories : les données de
    référence sont alimentées par l'admin ou par les tâches Celery.
    """

    message = "Seuls les administrateurs peuvent modifier le référentiel."

    def has_permission(self, request, view) -> bool:
        if request.method in permissions.SAFE_METHODS:
            return True
        return bool(request.user and request.user.is_staff)
