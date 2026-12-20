"""
Enregistrement des modèles dans l'administration Django.

L'admin sert de back-office pour le référentiel des services et des catégories
(cf. acteur « Administrateur » du cahier des charges). Les champs géographiques
utilisent le widget cartographique OpenLayers fourni par GeoDjango.
"""

from django.contrib import admin
from django.contrib.gis.admin import GISModelAdmin
from django.utils.html import format_html

from .models import Category, Favorite, Service, Tag


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    """Administration des catégories de services."""

    list_display = ("name", "slug", "icon", "color_badge", "service_total", "display_order", "is_active")
    list_editable = ("display_order", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "slug", "description")
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("created_at", "updated_at")

    @admin.display(description="couleur")
    def color_badge(self, obj) -> str:
        """Pastille colorée reflétant la couleur du marqueur."""
        return format_html(
            '<span style="display:inline-block;width:1rem;height:1rem;'
            'border-radius:50%;background:{};border:1px solid #999;"></span> {}',
            obj.color,
            obj.color,
        )

    @admin.display(description="services", ordering="service_total")
    def service_total(self, obj) -> int:
        """Nombre de services rattachés (annoté par le queryset de l'admin)."""
        return getattr(obj, "service_total", obj.services.count())

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(service_total=admin.models.Count("services"))


@admin.register(Service)
class ServiceAdmin(GISModelAdmin):
    """Administration des services géolocalisés, avec carte de saisie."""

    list_display = ("name", "category", "city", "source", "is_active", "created_at")
    list_filter = ("category", "is_active", "source", "city")
    list_select_related = ("category",)
    search_fields = ("name", "address", "city", "external_id", "description")
    readonly_fields = ("external_id", "source", "created_at", "updated_at")
    date_hierarchy = "created_at"
    # Nombre de résultats par page dans le sélecteur cartographique.
    default_lon = 2.3522  # Paris — centre par défaut de la carte de saisie.
    default_lat = 48.8566
    default_zoom = 12

    fieldsets = (
        ("Identité", {"fields": ("name", "category", "description", "is_active")}),
        ("Localisation", {"fields": ("location", "address", "city", "postal_code")}),
        ("Contact", {"fields": ("phone", "website", "opening_hours")}),
        ("Traçabilité", {"fields": ("source", "external_id", "created_at", "updated_at")}),
    )


@admin.register(Favorite)
class FavoriteAdmin(GISModelAdmin):
    """Administration des favoris — consultation et modération."""

    list_display = ("label", "user", "kind", "category", "archived_at", "created_at")
    list_filter = ("kind", "category", "created_at")
    list_select_related = ("user", "category")
    search_fields = ("label", "notes", "address", "user__username")
    readonly_fields = ("created_at", "updated_at")
    autocomplete_fields = ("user",)
    filter_horizontal = ("tags",)
    default_lon = 2.3522
    default_lat = 48.8566
    default_zoom = 12
